"""Typed advanced catalogue rules. Only explicitly mapped fields can enter SQL."""

import operator
from datetime import date
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import Integer, and_, case, cast, func, or_, select
from sqlalchemy.orm import aliased

from app.models import MediaItem
from app.models.metadata import CollectionMember, ItemRating
from app.services.titles import display_title_sql

RuleField = Literal[
    "title",
    "original_title",
    "sort_title",
    "overview",
    "genre",
    "director",
    "actor",
    "studio",
    "country",
    "collection",
    "year",
    "decade",
    "added_year",
    "release_date",
    "added_date",
    "score",
    "rating",
    "watched",
    "unmatched",
    "duplicates",
]
RuleOperator = Literal["contains", "excludes", "eq", "ne", "starts", "ends", "lt", "lte", "gt", "gte"]
NUMBERS = {"year": (1, 9999), "decade": (10, 9990), "added_year": (1, 9999), "score": (0, 100), "rating": (1, 5)}
DATES = {"release_date", "added_date"}
FLAGS = {"watched", "unmatched", "duplicates"}
LISTS = {"genre", "studio", "actor", "director", "country", "collection"}
COMPARISONS = {
    "eq": operator.eq,
    "ne": operator.ne,
    "lt": operator.lt,
    "lte": operator.le,
    "gt": operator.gt,
    "gte": operator.ge,
}


def field_type(field: RuleField):
    if field in NUMBERS:
        return "year" if field in ("year", "decade", "added_year") else field
    if field in DATES:
        return "date"
    if field in FLAGS:
        return "flag"
    return "text"


class CatalogueRule(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    field: RuleField
    op: RuleOperator
    value: str | int | bool | None = None
    other: RuleField | None = None

    @model_validator(mode="after")
    def validate_rule(self) -> Self:
        kind = field_type(self.field)
        if kind == "flag" and self.op not in ("eq", "ne"):
            raise ValueError("Boolean rules require equality or inequality")
        if kind == "text" and self.op in ("lt", "lte", "gt", "gte"):
            raise ValueError("Text fields do not support numerical comparisons")
        if kind != "text" and self.op not in COMPARISONS:
            raise ValueError("This operator requires a text field")
        if self.other:
            if self.value is not None or self.other == self.field or field_type(self.other) != kind:
                raise ValueError("Choose one compatible comparison field")
            return self
        value = self.value
        if self.field in NUMBERS:
            low, high = NUMBERS[self.field]
            if type(value) is not int or not low <= value <= high or (self.field == "decade" and value % 10):
                raise ValueError("Invalid number")
        elif kind == "flag":
            if not isinstance(value, bool):
                raise ValueError("Expected a boolean")
        elif not isinstance(value, str) or not value.strip() or len(value) > 250:
            raise ValueError("Expected a non-empty value")
        elif kind == "date" and date.fromisoformat(value).isoformat() != value:
            raise ValueError("Expected YYYY-MM-DD")
        return self


class CatalogueGroup(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Literal["and", "or"]
    rules: list[CatalogueRule] = Field(min_length=1, max_length=20)

    def predicate(self, user_id: int, library_id: int | None):
        combine = and_ if self.mode == "and" else or_
        return combine(*[_predicate(rule, user_id, library_id) for rule in self.rules])


def _scalar(field: RuleField, user_id: int, library_id: int | None):
    from app.services.catalogue_filters import duplicate_titles, release_year, tmdb_score, watched_filter

    added = func.coalesce(MediaItem.first_available_at, MediaItem.created_at)
    if field == "watched":
        return watched_filter(user_id)
    if field == "duplicates":
        return duplicate_titles(library_id)
    if field == "rating":
        return (
            select(ItemRating.stars)
            .where(ItemRating.item_id == MediaItem.id, ItemRating.user_id == user_id)
            .correlate(MediaItem)
            .scalar_subquery()
        )
    return {
        "title": display_title_sql,
        "original_title": MediaItem.original_title,
        "sort_title": MediaItem.sort_title,
        "overview": MediaItem.overview,
        "release_date": func.date(MediaItem.release_date),
        "added_date": func.date(added),
        "year": release_year,
        "decade": release_year - release_year % 10,
        "added_year": cast(func.strftime("%Y", added), Integer),
        "score": func.round(tmdb_score() * 10),
        "unmatched": MediaItem.metadata_status == "needs_identification",
    }[field]


def _members(field: RuleField):
    from app.services.catalogue_filters import credit_role

    if field == "collection":
        collection = aliased(MediaItem)
        manual = (
            select(CollectionMember.collection_id).where(CollectionMember.item_id == MediaItem.id).correlate(MediaItem)
        )
        return (
            collection,
            collection.title,
            and_(
                collection.kind == "collection",
                or_(collection.id == MediaItem.collection_id, collection.id.in_(manual)),
            ),
        )
    column = {"studio": MediaItem.studios, "genre": MediaItem.genres, "country": MediaItem.countries}.get(
        field, MediaItem.credits
    )
    rows = func.json_each(column).table_valued("value", "type")
    name = case((rows.c.type == "object", func.json_extract(rows.c.value, "$.name")), else_=rows.c.value)
    condition = credit_role(field, rows) if field in ("director", "actor") else name.is_not(None)
    return rows, name, condition


def _text_match(left, right, op: RuleOperator):
    lhs, rhs = func.ferelix_search_key(left), func.ferelix_search_key(right)
    if op in ("contains", "excludes"):
        test = func.instr(lhs, rhs) > 0
    elif op == "starts":
        test = func.instr(lhs, rhs) == 1
    elif op == "ends":
        test = func.substr(lhs, -func.length(rhs)) == rhs
    else:
        test = lhs == rhs
    return and_(func.length(rhs) > 0, test)


def _predicate(rule: CatalogueRule, user_id: int, library_id: int | None):
    if field_type(rule.field) != "text":
        left = _scalar(rule.field, user_id, library_id)
        right = _scalar(rule.other, user_id, library_id) if rule.other else rule.value
        return COMPARISONS[rule.op](left, right)

    # Negate the whole existential test so one unrelated credit cannot satisfy "doesn't contain".
    query = select(1).correlate(MediaItem)

    def expression(field: RuleField):
        nonlocal query
        if field not in LISTS:
            return _scalar(field, user_id, library_id)
        source, name, condition = _members(field)
        query = query.select_from(source).where(condition)
        return name

    lhs = expression(rule.field)
    rhs = expression(rule.other) if rule.other else rule.value
    test = _text_match(lhs, rhs, rule.op)
    if rule.field in LISTS or rule.other in LISTS:
        test = query.where(test).exists()
    return ~test if rule.op in ("ne", "excludes") else test
