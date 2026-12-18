"""Reconcile local positions without moving files or rewriting their numbers."""

import re
from collections import defaultdict
from pathlib import Path

from .providers import TMDB, tmdb_proposal
from .types import MetadataProposal

type Positions = dict[tuple[int, int], Path]
type Order = dict[int, dict[int, MetadataProposal]]


def _index(seasons: list[MetadataProposal]) -> Order:
    return {s.fields["season_number"]: {e.fields["episode_number"]: e for e in s.children} for s in seasons}


def _group(data: dict, identifier: str, locale: str) -> Order:
    order: Order = {}
    seen = set()
    for part in data.get("groups") or []:
        season = part.get("order")
        if type(season) != int or season < 0 or season in order:
            return {}
        order[season] = {}
        for entry in part.get("episodes") or []:
            position = entry.get("order")
            key = entry.get("id")
            if (
                type(position) != int
                or position < 0
                or position + 1 in order[season]
                or type(key) != int
                or key <= 0
                or key in seen
                or str(entry.get("show_id")) != identifier
            ):
                return {}
            seen.add(key)
            episode = tmdb_proposal(entry, "episode", locale)
            episode.fields.update(season_number=season, episode_number=position + 1)
            episode.order_confirmed = episode.hierarchy_complete = True
            order[season][position + 1] = episode
        if set(order[season]) != set(range(1, len(order[season]) + 1)):
            return {}
    return order


async def _alternatives(tmdb: TMDB, identifier: str, locale: str) -> list[Order]:
    data = await tmdb.get(f"tv/{identifier}/episode_groups", language=locale)
    groups = data.get("results") or []
    if len(groups) > 10:
        return []
    orders = []
    for group in groups:
        key = group.get("id")
        if isinstance(key, str) and re.fullmatch(r"[a-zA-Z0-9_-]+", key):
            raw = await tmdb.get(f"tv/episode_group/{key}", language=locale)
            if order := _group(raw, identifier, locale):
                orders.append(order)
    return orders


def _choose(local: dict[int, set[int]], orders: list[Order]) -> list[MetadataProposal]:
    # Only use complete seasons. Equivalent language editions have the same ID sequence.
    chosen = []
    used = set()
    for number, positions in sorted(local.items()):
        options = {}
        for order in orders:
            season = order.get(number, {})
            if season.keys() != positions:
                continue
            keys = tuple(season[n].fields["provider_ids"]["tmdb"] for n in sorted(positions))
            options.setdefault(keys, season)
        if len(options) != 1:
            return []
        ids, episodes = options.popitem()
        if used.intersection(ids):
            return []
        used.update(ids)
        chosen.append(
            MetadataProposal(
                "season",
                {"season_number": number},
                children=[episodes[n] for n in sorted(positions)],
                hierarchy_complete=True,
                order_confirmed=True,
            )
        )
    return chosen


async def _mapped(tmdb: TMDB, locale: str, mappings: list[dict], local: dict[int, set[int]]) -> list[MetadataProposal]:
    result = []
    for entry in mappings:
        number = entry["local"]
        if number not in local:
            continue
        source = entry["season"]
        identifier = entry["tmdb"]
        data = await tmdb.get(f"tv/{identifier}/season/{source}", language=locale, append_to_response="translations")
        if data.get("season_number") != source or not data.get("id"):
            continue
        season = tmdb_proposal(data, "season", locale)
        season.fields["season_number"] = number
        episodes = data.get("episodes") or []
        numbers = {ep.get("episode_number") for ep in episodes}
        if (
            len(numbers) != len(episodes)
            or not local[number] <= numbers
            or any(
                str(ep.get("show_id")) != identifier or ep.get("season_number") != source or not ep.get("id")
                for ep in episodes
            )
        ):
            continue
        for ep in episodes:
            episode = tmdb_proposal(ep, "episode", locale)
            episode.fields.update(season_number=number, episode_number=ep["episode_number"])
            episode.hierarchy_complete = episode.order_confirmed = True
            season.children.append(episode)
        season.hierarchy_complete = season.order_confirmed = True
        result.append(season)
    return result


async def arrange(tmdb: TMDB, proposal: MetadataProposal, locale: str, files: Positions, mappings: list[dict]) -> None:
    local: dict[int, set[int]] = defaultdict(set)
    for s, e in files:
        local[s].add(e)
    if not local:
        return
    if mappings:
        proposal.children = await _mapped(tmdb, locale, mappings, local)
        proposal.episode_order = "manual"
    else:
        normal = _index(proposal.children)
        if all(numbers <= normal.get(s, {}).keys() for s, numbers in local.items()):
            return
        identifier = proposal.fields.get("provider_ids", {}).get("tmdb")
        alternatives = await _alternatives(tmdb, identifier, locale) if identifier else []
        proposal.children = _choose(local, [normal, *alternatives])
        proposal.episode_order = "alternate" if proposal.children else None
    if len(proposal.children) != len(local):
        proposal.hierarchy_complete = proposal.order_confirmed = False
        proposal.issue = "numbering"
    else:
        proposal.hierarchy_complete = proposal.order_confirmed = True
