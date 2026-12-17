"""Resolve editorial titles without modifying stored metadata or manual locks."""

from sqlalchemy import func

from app.models import MediaItem

# SQLite trim defaults to ASCII space only. Some translations contain invisible text.
_PADDING = " \t\r\n\v\f\xa0\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u200b\u202f\u3000\ufeff"


def clean_title(value: str | None) -> str:
    return (value or "").strip(_PADDING)


def display_title(title: str | None, original: str | None) -> str:
    return clean_title(title) or clean_title(original)


def _nonblank(column):
    return func.nullif(func.trim(column, _PADDING), "")


display_title_sql = func.coalesce(_nonblank(MediaItem.title), _nonblank(MediaItem.original_title), MediaItem.title)
sort_title_sql = func.coalesce(_nonblank(MediaItem.sort_title), display_title_sql)
