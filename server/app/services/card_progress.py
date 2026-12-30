"""One projection for file cards and editorial items, including split episodes."""

from typing import NamedTuple


class CardProgress(NamedTuple):
    active: bool
    percent: float
    remaining: float | None


def card_progress(
    position: float,
    duration: float | None,
    active: bool,
    start: float | None = None,
    end: float | None = None,
    links: int = 1,
) -> CardProgress:
    if start is not None and end is not None and start < end:
        active = active and start <= position < end
        position -= start
        duration = end - start
    elif links > 1:
        active = False
    if not active or not duration or duration <= 0:
        return CardProgress(active, 0, None)
    return CardProgress(True, min(100, max(0, 100 * position / duration)), max(0, duration - position))
