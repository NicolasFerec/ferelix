"""Compatibility with persisted detector versions across filesystem remounts."""

import re

# detector:st_dev:st_ino:size:mtime:duration. Keep opaque identities exact.
_FILE_STAMP = re.compile(r"([0-9]+):[0-9]+:([1-9][0-9]*:[0-9]+:.+)")


def same_version(saved: str, current: str) -> bool:
    """Compare stamps for the same mediafile ID, ignoring only a numeric device change."""
    if saved == current:
        return True
    old = _FILE_STAMP.fullmatch(saved)
    new = _FILE_STAMP.fullmatch(current)
    return old is not None and new is not None and old.groups() == new.groups()
