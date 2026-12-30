"""These examples are also consumed by Vitest and JUnit."""

import json
import math
from datetime import UTC, datetime
from pathlib import Path

import pytest

from app.models import AudioTrack, MediaCardSchema, MediaFile, SubtitleTrack, User
from app.models.media_view import MediaViewSchema
from app.services.card_progress import card_progress
from app.services.playback_preferences import resolve_playback_tracks

ROOT = Path(__file__).resolve().parents[3] / "contracts"


@pytest.mark.parametrize("case", json.loads((ROOT / "scenarios/viewing.json").read_text()), ids=lambda c: c["name"])
def test_card_projection(case):
    position, duration, active = case["position"], case["duration"], case["active"]
    result = card_progress(position, duration, active, case.get("start"), case.get("end"), case.get("links", 1))
    assert result.active == case.get("projectedActive", active)
    assert result.percent == case["percent"]
    assert math.ceil((result.remaining or 0) / 60) == case["minutes"]
    if "links" not in case:
        now = datetime.now(UTC)
        card = MediaCardSchema(id=1, file_name="test.mkv", file_extension="mkv", duration=duration, created_at=now)
        assert card.progress_percent == 0
        card.user_view = MediaViewSchema(
            id=1,
            user_id=1,
            media_file_id=1,
            position_seconds=position,
            watched=case["watched"],
            resume_active=active,
            play_count=1,
            first_viewed_at=now,
            last_viewed_at=now,
        )
        assert card.model_dump()["progress_percent"] == case["percent"]


@pytest.mark.parametrize("case", json.loads((ROOT / "scenarios/tracks.json").read_text()))
def test_resolved_tracks(case):
    tracks = json.loads((ROOT / "fixtures/tracks.json").read_text())
    media = MediaFile(
        audio_tracks=[AudioTrack(**track) for track in tracks["audio_tracks"]],
        subtitle_tracks=[SubtitleTrack(**track) for track in tracks["subtitle_tracks"]],
    )
    user = User(
        preferred_audio_language=case["language"],
        preferred_subtitle_language=case["language"],
        subtitle_mode=case["mode"],
    )
    audio, subtitle = resolve_playback_tracks(media, user)
    assert audio == case["audio"]
    assert (subtitle if subtitle is not None else -1) == case["subtitle"]


@pytest.mark.parametrize("case", json.loads((ROOT / "scenarios/preferences.json").read_text()), ids=lambda c: c["name"])
def test_playback_preference_changes(case):
    from app.models.user import PlaybackPreferences, PlaybackPreferencesPatch

    user = User(**case["initial"])
    PlaybackPreferencesPatch.model_validate(case["changes"]).apply_playback(user)
    assert PlaybackPreferences.model_validate(user).model_dump(mode="json") == case["expected"]
