"""Unit tests for thumbnail helper behavior."""

from pathlib import Path

import pytest

from app.services.thumbnails import screenshot_timestamp, thumbnail_path_for_media


def test_screenshot_timestamp_uses_middle_frame_for_short_media() -> None:
    assert screenshot_timestamp(20.0) == pytest.approx(7.0)


def test_screenshot_timestamp_avoids_start_and_credits_for_long_media() -> None:
    assert screenshot_timestamp(7200.0) == pytest.approx(1440.0)


def test_thumbnail_path_is_deterministic(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("FERELIX_THUMBNAIL_DIR", str(tmp_path))

    first_path = thumbnail_path_for_media("/media/movie.mkv")
    second_path = thumbnail_path_for_media("/media/movie.mkv")

    assert first_path == second_path
    assert first_path.parent == tmp_path
    assert first_path.suffix == ".webp"


def test_lossless_art_and_bounded_noisy_previews():
    import io
    import random

    from PIL import Image

    from app.services.thumbnails import crop_bars, encode_preview

    art = Image.new("RGB", (480, 270), "#cc3311")
    assert Image.open(io.BytesIO(encode_preview(art))).tobytes() == art.tobytes()
    noisy = Image.frombytes("RGB", art.size, random.Random(1).randbytes(480 * 270 * 3))
    assert len(encode_preview(noisy)) < len(noisy.tobytes())
    dark = Image.new("RGB", art.size, "black")
    assert crop_bars(dark).size == art.size
    dark.paste(art, (0, 40))
    assert crop_bars(dark).size == art.size
