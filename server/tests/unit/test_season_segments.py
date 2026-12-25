import asyncio
import random

from PIL import Image, ImageChops, ImageDraw

from app.models import MediaFile
from app.models.segments import Analysis
from scripts.v9 import audio, season, video
from scripts.v9 import detector as queue


def test_cut_to_still_preserves_card_but_not_a_flash():
    light = bytes([210]) * video.PIXELS
    dark = bytes([23]) * video.PIXELS
    assert season.before_card(light * 12 + dark * 12, 105000) == 101500
    assert season.before_card(light * 12 + dark * 11 + light, 105000) == 105000
    assert season.before_card(light * 24, 105000) == 105000


def animation():
    images = [bytes(video.PIXELS)] * 4
    for i in range(18):
        image = Image.new("L", video.SIZE)
        draw = ImageDraw.Draw(image)
        w, h = 12 + i * 4, 2 + i * 2
        draw.rectangle((160 - w, 90 - h, 160 + w, 90 + h), fill=110)
        images.append(image.tobytes())
    return b"".join(im * 2 for im in images + [bytes(video.PIXELS)] * 4)


async def test_short_title_requires_three_distinct_episodes_and_reuses_matches(monkeypatch):
    raw = animation()
    assert not season.titles(bytes(len(raw)), 0)
    assert not season.titles(raw[8 * video.PIXELS :], 0)
    assert not season.titles(
        raw[: 4 * video.PIXELS] + raw[24 * video.PIXELS : 25 * video.PIXELS] * 32 + raw[-4 * video.PIXELS :], 0
    )

    async def keys(*args):
        await asyncio.sleep(0)
        return [video.Preview(17, True, False, title=True)]

    async def sample(*args):
        await asyncio.sleep(0)
        return raw

    monkeypatch.setattr(video, "keyframes", keys)
    monkeypatch.setattr(video, "sample", sample)
    rows = [Analysis(file_id=i, episode=i, segments=[]) for i in range(4)]
    sources = {i: MediaFile(file_path=str(i), duration=1500) for i in range(4)}
    await season.short_intro([rows[0], rows[0], rows[1]], sources, None)
    assert not any(r.segments for r in rows)
    await season.short_intro(rows[:3], sources, None)
    await season.short_intro([rows[3], rows[0], rows[1]], sources, None)
    assert all(r.segments and not r.segments[0]["automatic"] for r in rows)


async def test_tail_consensus_requires_recurring_lettering_and_rejects_scene(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("Credits must not read audio")

    rng = random.Random(44)
    hashes = [rng.getrandbits(96) for _ in range(8)]

    def tail(i):
        return [video.Preview(1450 + i + j * 5, False, False, signature=h) for j, h in enumerate(hashes)]

    assert season.align_tail(season.pack_tail(tail(0)), season.pack_tail(tail(2))) == (1450, 1485, 2)
    assert not season.align_tail(season.pack_tail(tail(0)), season.pack_tail(tail(1)[:3]))
    assert video.visual_hash(Image.new("L", video.SIZE, 100)) == 0

    image = Image.new("L", video.SIZE, 78)
    draw = ImageDraw.Draw(image)
    for i in range(4):
        draw.text((90, 54 + i * 16), "Film Team Names", fill=255)
    assert season.texture(image)
    subtitle = Image.new("L", video.SIZE, 78)
    ImageDraw.Draw(subtitle).text((65, 150), "One line of dialogue on screen", fill=255)
    assert not season.texture(subtitle)
    assert season.recurring_end(image.tobytes() * 50, 0) is None
    second = ImageChops.offset(image, 10, 0)
    scene = True

    async def sample(path, start, length, fps, device=None):
        await asyncio.sleep(0)
        raw = bytearray(b"".join((image if i % 4 < 2 else second).tobytes() for i in range(round(length * fps))))
        if scene and path == "1":
            raw[20 * video.PIXELS : 24 * video.PIXELS] = bytes([200]) * 4 * video.PIXELS
        return bytes(raw)

    monkeypatch.setattr(audio, "fingerprint", forbidden)
    monkeypatch.setattr(queue, "audio_unavailable", True)
    monkeypatch.setattr(video, "sample", sample)
    rows = [Analysis(file_id=i, episode=i + 1, season="s", segments=[]) for i in range(3)]
    sources = {i: MediaFile(file_path=str(i), duration=1500) for i in range(3)}
    for i, r in enumerate(rows):
        await queue.fallback(r, sources[i], rows[:i], sources, None, tail(i))
    assert not any(r.segments for r in rows)
    scene = False
    await queue.fallback(rows[2], sources[2], rows[:2], sources, None, tail(2))
    assert all(r.segments and r.segments[0]["kind"] == "credits" and not r.segments[0]["automatic"] for r in rows)
    assert [r.segments[0]["start_ms"] for r in rows] == [1450000, 1451000, 1452000]
    await queue.fallback(Analysis(season="", segments=[]), sources[0], rows, sources, None, tail(0))


async def test_isolated_title_precedes_long_dark_scene_and_avoids_audio_retry(monkeypatch):
    async def keys(*args):
        await asyncio.sleep(0)
        return [video.Preview(t, True, False, title=True) for t in (40, 49, 58, 67, 180)]

    async def no_chapter(*args):
        await asyncio.sleep(0)

    async def fingerprint(path, length):
        await asyncio.sleep(0)
        assert length == audio.initial_window(1800)
        return random.Random(path).randbytes(800)

    async def sample(path, start, length, fps, device=None):
        await asyncio.sleep(0)
        assert start == 163
        return animation()

    monkeypatch.setattr(video, "keyframes", keys)
    monkeypatch.setattr(video, "sample", sample)
    monkeypatch.setattr(audio, "chapter", no_chapter)
    monkeypatch.setattr(audio, "fingerprint", fingerprint)
    rows = []
    sources = {i: MediaFile(file_path=str(i), duration=1800) for i in range(3)}
    for i, source in sources.items():
        row = Analysis(file_id=i, episode=i + 1, segments=[])
        await queue.intro(row, source, rows, sources)
        rows.append(row)
    assert all(r.segments[0]["start_ms"] == 163000 and r.fingerprint for r in rows)


async def test_peer_gpu_failure_falls_back_to_cpu(monkeypatch):
    attempts = []

    async def sample(path, start, length, fps, device=None):
        await asyncio.sleep(0)
        attempts.append(device)
        if device:
            raise RuntimeError("unsupported codec")
        return b"decoded"

    monkeypatch.setattr(video, "sample", sample)
    gpu = season.HardwareDevice("nvidia:0", "nvidia", "GPU")
    assert await season.sample("peer", 0, 10, 2, gpu) == b"decoded"
    assert attempts == [gpu, None]


def test_temporal_shift_is_allowed_but_unrelated_motion_is_not():
    [title] = season.titles(animation(), 0)
    shift = season.Clip(0, 10, title.signature[1:])
    backwards = season.Clip(0, 10, title.signature[::-1])
    assert season.same_title(title, shift)
    assert not season.same_title(title, backwards)


async def test_animation_extension_requires_two_distinct_peers_and_stays_manual():
    # A title sequence continues after the music stops, then fades to black.
    frames = []
    for i in range(40):
        image = Image.new("L", video.SIZE)
        ImageDraw.Draw(image).rectangle((30 + i * 4, 40, 130 + i * 4, 110), fill=235)
        frames.append(image.tobytes())
    raw = b"".join(frames) + bytes(16 * video.PIXELS)
    clip = season.title_tail(raw, 40000)
    assert clip and clip.end == 44
    assert not season.title_tail(raw[: 40 * video.PIXELS], 40000)
    still = season.title_tail(frames[0] * 40 + bytes(16 * video.PIXELS), 40000)
    assert still and not season.matching_tail(still, still)
    rows = [
        Analysis(episode=i, segments=[{"start_ms": 1000, "end_ms": 40000, "automatic": True}]) for i in (1, 2, 2, 3)
    ]
    await season.confirm_tails([(r, clip) for r in rows[:3]], [], {}, None)
    assert rows[0].segments[0]["end_ms"] == 40000
    different = season.title_tail(b"".join(frames[:30] + [frames[0]] * 10) + bytes(16 * video.PIXELS), 40000)
    assert different and not season.matching_tail(clip, different)
    await season.confirm_tails([(r, clip) for r in rows], [], {}, None)
    assert all(r.segments[0]["end_ms"] == 44000 and not r.segments[0]["automatic"] for r in rows)


def test_tail_alignment_allows_an_adjacent_cut_but_vetoes_an_unrelated_frame():
    frames = [bytes([40 + (i // 4) % 2 * 120]) * 240 for i in range(32)]
    base = season.Clip(0, 8, frames)
    shifted = frames.copy()
    shifted[4] = frames[3]
    assert season.matching_tail(base, season.Clip(5, 13, shifted))
    shifted[20] = bytes(240)
    assert not season.matching_tail(base, season.Clip(5, 13, shifted))
