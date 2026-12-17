"""Resolve initial preferences once; explicit per-playback selections win."""

from app.models.media_file import AudioTrack, MediaFile, SubtitleTrack
from app.models.user import SubtitleMode, User
from app.services.languages import normalize_language
from app.services.transcoding.codecs import TEXT_SUBTITLE_CODECS


def _preferred_audio(tracks: list[AudioTrack], language: str | None) -> AudioTrack | None:
    preferred = normalize_language(language)
    matching = [track for track in tracks if preferred and track.effective_language == preferred]
    return min(matching or tracks, key=lambda track: (not bool(track.is_default), track.stream_index), default=None)


def _preferred_subtitle(tracks: list[SubtitleTrack], user: User) -> int | None:
    candidates = [(track, track.presentation) for track in tracks]
    if user.subtitle_mode == SubtitleMode.FORCED:
        candidates = [(track, info) for track, info in candidates if info.forced]
    if not candidates:
        return None
    language = normalize_language(user.preferred_subtitle_language)
    matching = [
        (track, info) for track, info in candidates if language and normalize_language(info.language) == language
    ]
    if not matching:
        # Keep the default language when no preference matches, even if a different
        # language has a cheaper text track.
        default = min(candidates, key=lambda pair: (pair[1].commentary, not pair[0].is_default, pair[0].stream_index))
        language = normalize_language(default[1].language)
        matching = [(track, info) for track, info in candidates if normalize_language(info.language) == language]
    preferred = (user.preferred_subtitle_language or "").lower().replace("_", "-")
    region = preferred.split("-")[-1] if "-" in preferred else None
    track, _ = min(
        matching,
        key=lambda pair: (
            pair[1].commentary,
            pair[1].forced,
            bool(region and not (pair[1].language or "").lower().endswith(f"-{region}")),
            pair[1].sdh != bool(user.prefer_sdh),
            pair[0].codec.lower() not in TEXT_SUBTITLE_CODECS,
            not pair[0].is_default,
            pair[0].stream_index,
        ),
    )
    return track.stream_index


def resolve_playback_tracks(
    media: MediaFile,
    user: User,
    audio_stream_index: int | None = None,
    subtitle_stream_index: int | None = None,
) -> tuple[int | None, int | None]:
    """Return absolute indexes, with None for no track and -1 as explicit subtitle-off.

    Forced mode considers only forced tracks. Always prefers full dialogue.
    For equivalent tracks prefer the requested region, accessibility and text delivery.
    This helper never modifies a session or persists an implicit preference.
    """
    if audio_stream_index is not None:
        if not any(track.stream_index == audio_stream_index for track in media.audio_tracks):
            raise ValueError(f"Audio stream index {audio_stream_index} does not exist")
    else:
        audio = _preferred_audio(media.audio_tracks, user.preferred_audio_language)
        audio_stream_index = audio.stream_index if audio is not None else None

    if subtitle_stream_index == -1:
        return audio_stream_index, None
    if subtitle_stream_index is not None:
        if not any(track.stream_index == subtitle_stream_index for track in media.subtitle_tracks):
            raise ValueError(f"Subtitle stream index {subtitle_stream_index} does not exist")
        return audio_stream_index, subtitle_stream_index

    mode = user.subtitle_mode or SubtitleMode.OFF
    if mode == SubtitleMode.OFF:
        return audio_stream_index, None
    return audio_stream_index, _preferred_subtitle(media.subtitle_tracks, user)
