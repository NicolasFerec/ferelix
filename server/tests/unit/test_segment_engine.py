import asyncio
import random
import shutil
import subprocess
from unittest.mock import AsyncMock

import pytest

from app.models import MediaFile
from app.models.segments import MediaSegment
from app.services.segments import chapters, engine
from app.services.segments.skipper14 import cards, fingerprint, movie, rolls, scan, timing, video
from app.services.transcoding.hardware import HardwareDevice


def frame_log(*points):
    return "".join(f"frame:0 pts:0 pts_time:{time}\nlavfi.signalstats.YHIGH={high}\n" for time, high in points)


@pytest.mark.parametrize(
    ("points", "delay"),
    [
        ([(-1.35, 155), (0.358, 3), (0.65, 3)], 358),
        ([(-1.35, 155), (1.1, 3), (1.4, 3)], 0),
        ([(0.2, 145), (0.898, 3), (1.398, 3)], 898),
        ([(-0.45, 47), (0.738, 3), (1.28, 3)], 738),
        ([(-0.4, 3), (0.738, 3), (1.28, 3)], 0),
        ([(-0.4, 155), (0.738, 3), (1.28, 100)], 0),
        ([(-0.4, 155), (1.7, 3), (2, 3)], 0),
        ([(-2, 155), (0.3, 3), (1, 3)], 0),
        ([(-0.4, 155), (0.6, 3)], 0),
        ([], 0),
    ],
)
def test_chapter_cut_requires_confirmed_transition(points, delay):
    assert chapters.chapter_cut(frame_log(*points)) == delay


async def test_real_chapter_until_black_cut(tmp_path):
    if not shutil.which("ffmpeg"):
        pytest.skip("Requires FFmpeg")
    video = tmp_path / "test cut.mkv"
    await asyncio.to_thread(
        subprocess.run,
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=white:size=160x90:rate=24:duration=3[a];color=black:size=160x90:rate=24:duration=5[b];[a][b]concat=n=2:v=1:a=0",
            "-c:v",
            "mpeg4",
            "-g",
            "24",
            "-r",
            "24",
            str(video),
        ],
        check=True,
    )
    assert await chapters.delay(str(video), 2550) == 450


def test_reordered_gpu_statistics_do_not_move_a_cut():
    raw = b"2 96000 91200 16 16 16 183 0 0 12\n1 96000 92000 16 16 16 184 0 450000 11\n"
    result = video.timeline(video.cuda_pages(raw, 960))
    assert [(p.time, p.change) for p in result] == [(1, 0), (2, 0)]
    with pytest.raises(ValueError):
        video.cuda_pages(raw + b"3 1 4 0 0 0 0 0 0 0\n", 960)


def page(t, rows=12):
    return video.Page(t, 94, 16, 16, 16, 190, 2, 7, rows)


def test_animation_inside_credits_keeps_side_with_most_dense_pages():
    pages = [page(t) for t in range(0, 120, 5)]
    pages[10] = video.Page(50, 92, 16, 16, 29, 220, 4, 8, 4)
    assert rolls.guard(pages, 0, [rolls.Part(0, 115)]) == [rolls.Part(55, 115)]


async def test_bad_cuda_output_retries_the_window_on_cpu(tmp_path, monkeypatch):
    monkeypatch.setattr(video, "CUDA", tmp_path / "tool")
    video.CUDA.touch()
    monkeypatch.delenv("FERELIX_CUDA_STATS", raising=False)
    monkeypatch.setattr(
        video, "probe", AsyncMock(return_value={"streams": [{"codec_name": "hevc", "pix_fmt": "yuv420p10le"}]})
    )
    monkeypatch.setattr(video, "_run", AsyncMock(return_value=b"broken"))
    decode = AsyncMock(side_effect=[RuntimeError("busy"), [page(5)]])
    monkeypatch.setattr(video, "raw_pages", decode)
    reader = video.Reader("file", 1000, True, HardwareDevice("nvidia:0", "nvidia", "GPU", decoders={"hevc"}))
    assert await reader.keys() == [page(5)]
    assert "-hwaccel" not in decode.call_args.args[0]


async def test_chaptered_season_skips_audio_and_bad_file_is_isolated(monkeypatch):
    files = [MediaFile(id=i, file_path=str(i), duration=800) for i in range(3)]
    monkeypatch.setattr(
        timing,
        "embedded",
        AsyncMock(
            side_effect=[([(10, "OP"), (70, "Story")], {}), ValueError("broken"), ([(10, "OP"), (70, "Story")], {})]
        ),
    )
    sample = AsyncMock()
    monkeypatch.setattr(fingerprint, "sample", sample)
    results = await engine.analyze(files, "intro", "season", None)
    sample.assert_not_awaited()
    assert results[1].error
    assert (
        results[0].segments
        == results[2].segments
        == [MediaSegment(kind="intro", start_ms=10000, end_ms=70000, automatic=True)]
    )


def test_v14_chapter_order_and_adjacent_titles():
    chapters = [(0, "OP"), (20, "Opening"), (70, "Story"), (300, "ED"), (360, "Ending")]
    assert timing.chapter(chapters, 420, "intro") == rolls.Part(20, 70, "chapter")
    assert timing.chapter(chapters, 420, "credits") == rolls.Part(300, 360, "chapter")


def test_v14_combiner_uses_chapter_caps_and_distinct_movie_reach():
    a, b = rolls.Part(10, 30, "chapter"), rolls.Part(40, 85)
    assert rolls.combine([a, b], 90) == [a, rolls.Part(40, 90)]
    assert rolls.combine([b], 90, movie=True) == [b]
    assert rolls.combine([rolls.Part(0, 20), rolls.Part(40, 85)], 90) == [rolls.Part(0, 90, "combined")]


@pytest.mark.parametrize("pattern", [(42,), (42, 43, 44)])
def test_long_repetitive_audio_cannot_mask_a_real_intro(pattern):
    rng = random.Random(193)
    repeated = (pattern * 500)[:500]
    theme = tuple(rng.getrandbits(32) for _ in range(180))

    def signature(ending):
        points = repeated + tuple(rng.getrandbits(32) for _ in range(300)) + ending
        return fingerprint.Print(points, {v: i for i, v in enumerate(points)})

    assert fingerprint.compare(signature(()), signature(())) is None
    assert fingerprint.compare(signature(theme), signature(theme)) == pytest.approx(
        (800 * fingerprint.STEP, 979 * fingerprint.STEP) * 2
    )


def test_fingerprint_alignment_keeps_first_shift_and_snaps_first_five_seconds():
    rng = random.Random(714)
    shared = [rng.getrandbits(32) for _ in range(180)]

    def signature(n):
        points = tuple([rng.getrandbits(32) for _ in range(n)] + shared)
        return fingerprint.Print(points, {v: i for i, v in enumerate(points)})

    assert fingerprint.compare(signature(20), signature(80)) == pytest.approx((
        0,
        199 * fingerprint.STEP,
        80 * fingerprint.STEP,
        259 * fingerprint.STEP,
    ))


async def test_sparse_scene_probe_uses_interval_and_normalized_threshold():
    reader = AsyncMock()
    reader.duration = 1000
    reader.offset = 100
    reader.intervals.return_value = [(110, 145)]
    result = await scan.scenes(reader, [page(20), page(36)], 85, 95)
    assert result == [scan.Scene(0, 1, 10, 45)]
    reader.intervals.assert_awaited_once_with(105, 151, 85)


async def test_two_editions_of_one_episode_are_not_independent(monkeypatch):
    files = [MediaFile(id=i, file_path=str(i), duration=800) for i in (1, 2)]
    monkeypatch.setattr(timing, "embedded", AsyncMock(return_value=([], {})))
    sample = AsyncMock()
    monkeypatch.setattr(fingerprint, "sample", sample)
    result = await engine.analyze(files, "intro", "season", None, {1: 5, 2: 5})
    assert all(not x.segments and x.error is None for x in result.values())
    sample.assert_not_awaited()


async def test_long_audio_tail_keeps_gpu_keys_and_only_reads_missing_prefix(monkeypatch):
    reader = video.Reader("film", 2100, True, None)
    gpu = AsyncMock(side_effect=[[page(2), page(716)], [page(2), page(180)]])
    reader.stream = {"codec_name": "hevc"}
    monkeypatch.setattr(reader, "cuda", gpu)
    monkeypatch.setattr(movie, "video_end", AsyncMock(return_value=1920))
    pages = await movie.tail(reader)
    assert [p.time + reader.offset for p in pages] == [1022, 1202, 1916]
    assert reader.duration == 1920 and gpu.await_count == 2
    args = gpu.await_args_list[1].args[0]
    assert float(args[args.index("-ss") + 1]) == pytest.approx(1020)
    assert float(args[args.index("-t") + 1]) == pytest.approx(180)


async def test_long_gap_needs_continuous_credits():
    frames = [page(i / 10) for i in range(311)]
    keys = [frames[0], frames[-1]]
    blocks = [movie.Roll(0, 0), movie.Roll(1, 1)]
    inset = video.Page(15, 92, 16, 16, 30, 240, 2, 5, 6)
    reader = AsyncMock()
    reader.detail.side_effect = [frames, frames[:150] + frames[151:], [*frames[:150], inset, *frames[151:]]]
    assert await movie.join_verified(reader, keys, blocks) == [movie.Roll(0, 1)]
    for _ in range(2):
        assert await movie.join_verified(reader, keys, blocks) == blocks


def test_illustrated_title_needs_stable_lettering_after_motion():
    drawing = [video.Page(i / 10, 0, 16, 80, 140, 180, 2, 10, 6) for i in range(10)]
    quiet = [video.Page(i / 10, 0, 16, 80, 140, 180, 2, 0, 2) for i in range(10, 25)]
    names = [video.Page(i / 10, 0, 16, 80, 140, 180, 2, 1, 4) for i in range(25, 34)]
    assert movie.illustrated_start([*drawing, *quiet, *names[:4]]) is None
    assert movie.illustrated_start([*drawing, *quiet, *names]) == pytest.approx(2.5)


def test_refinement_stops_before_post_credit_scene():
    frames = [page(i / 10) for i in range(10)]
    scene = video.Page(1, 20, 16, 65, 98, 210, 14, 12, 0)
    assert movie.last_title([*frames, scene, page(1.1)], frames[0], 1.2) == pytest.approx(0.9)


def test_short_fading_title_requires_high_contrast_and_matching_ink():
    def first(peak):
        return [video.Page(i / 25, 99, 16, 16, 19, peak, 0.2, 0.1, 0) for i in range(9)]

    blank = [video.Page(i / 25, 100, 16, 16, 16, 16, 0, 0, 0) for i in range(9, 24)]
    target = video.Page(1, 99, 16, 16, 16, 140, 0, 0, 0)
    # The gap isolates the earlier card from the ordinary backwards cut.
    blank[4] = video.Page(13 / 25, 99, 16, 16, 17, 75, 0, 0, 0)
    assert movie.card_start(first(136) + blank, target) == pytest.approx(0)
    assert movie.card_start(first(90) + blank, target) > 0.3


def test_final_card_must_be_stable_and_separated_by_black():
    black = [video.Page(i / 10, 100, 16, 16, 16, 16, 0, 0, 0) for i in range(10)]
    card = [video.Page(i / 10, 3, 16, 62, 76, 145, 20, 50 if i == 10 else 0.25, 9) for i in range(10, 41)]
    assert movie.last_title(black + card, page(0), 4) == pytest.approx(4)
    card[10] = video.Page(2, 3, 16, 62, 76, 145, 20, 5, 9)
    assert movie.last_title(black + card, page(0), 4) == pytest.approx(0.9)


def test_montage_keeps_repeated_scenes_out_of_audio_match():
    # The long shared soundtrack masks several shots between short titles.
    intervals = [(10, 15), (18, 20), (22, 26), (30, 70), (75, 120)]
    audio = [rolls.Part(0, 115, "audio")]
    assert rolls.protect_insets([], 0, audio, intervals) == [
        rolls.Part(30, 70, "protected"),
        rolls.Part(75, 115, "protected"),
    ]
    assert rolls.protect_insets([], 0, audio, intervals[:3]) == audio


async def test_dense_card_can_connect_two_rolls_but_a_single_scene_frame_cannot():
    reader = AsyncMock()
    frames = [page(20 + i / 25) for i in range(100)]
    scene = video.Page(22, 9, 16, 42, 90, 150, 20, 12, 0)
    reader.detail.side_effect = [frames, [*frames[:50], scene, *frames[51:]], frames[:40] + frames[45:]]

    def parts():
        return [rolls.Part(0, 20, "protected"), rolls.Part(24, 60, "protected")]

    assert await rolls.join_title_cards(reader, parts()) == [rolls.Part(0, 60, "protected")]
    for _ in range(2):
        assert await rolls.join_title_cards(reader, parts()) == parts()


def test_short_intro_requires_two_distinct_peers_and_varied_audio():
    rng = random.Random(29)
    files = [MediaFile(id=i, duration=1200) for i in range(3)]
    limits = dict.fromkeys(range(3), ())

    def signatures(shared):
        result = {}
        for i in range(3):
            points = tuple([rng.getrandbits(32) for _ in range(100 + i * 30)] + shared)
            result[i] = fingerprint.Print(points, {v: j for j, v in enumerate(points)})
        return result

    prints = signatures([rng.getrandbits(32) for _ in range(70)])
    parts = fingerprint.candidates(files, prints, False, limits, {})
    assert len(parts) == 3
    for i, part in parts.items():
        assert part.start == pytest.approx((100 + i * 30) * fingerprint.STEP + 0.5)
        assert 9 < part.end - part.start < 11
    assert not fingerprint.candidates(files, prints, False, limits, {0: 0, 1: 1, 2: 1})
    assert not fingerprint.candidates(files, signatures([42] * 70), False, limits, {})
    assert not fingerprint.candidates(files, prints, True, limits, {})


async def test_animated_titles_veto_scene_between_keys():
    keys = [video.Page(t * 5, 0, 16, low, low + 10, 210, 60, 30, 2) for t, low in enumerate([45, 90, 120, 70], 1)]
    frames = [video.Page(i / 10, 0, 16, 41, 55, 210, 60, 2, 2) for i in range(50, 200)]
    reader = video.Reader("film", 500, True, None)
    frames[50] = video.Page(10, 0, 40, 90, 92, 175, 3, 5, 0)
    reader.detail = AsyncMock(return_value=frames)
    assert await cards.preceding(reader, keys, rolls.Part(100, 500)) == [rolls.Part(5, 20, "card")]
    frames[50] = video.Page(10, 80, 16, 20, 80, 200, 5, 50, 0)
    assert not await cards.preceding(reader, keys, rolls.Part(100, 500))


def test_cast_slides_stop_before_return_to_scene():
    blank = video.Page(0, 100, 16, 16, 16, 16, 0, 0, 0)
    frames = [video.Page(i / 10, 25, 16, 18, 135, 180, 25, 30 if i % 30 == 0 else 0, 0) for i in range(1, 151)]
    scene = video.Page(15.1, 70, 16, 18, 60, 180, 8, 30, 0)
    assert cards.slideshow([blank, *frames, scene]) == rolls.Part(0.1, 15, "card")
    assert not cards.slideshow([blank, *frames])
    assert not cards.slideshow([blank, *frames[:50], *frames[60:], scene])


async def test_long_openings_resample_late_and_truncated_matches(monkeypatch):
    files = [MediaFile(id=i, duration=3000) for i in range(4)]
    sample = AsyncMock(return_value=fingerprint.Print((), {}))
    monkeypatch.setattr(fingerprint, "sample", sample)
    early = {0: rolls.Part(20, 90), 1: rolls.Part(30, 95), 2: rolls.Part(340, 387)}
    final = early | {2: rolls.Part(340, 410), 3: rolls.Part(455, 525)}
    monkeypatch.setattr(fingerprint, "candidates", lambda *args: early if sample.await_count == 4 else final)
    parts, errors = await fingerprint.match(files, set(range(4)), False, {}, {})
    assert not errors and parts == final
    assert sorted(call.args[0].id for call in sample.await_args_list if len(call.args) == 2) == [2, 3]


async def test_intro_blackout_rejects_flash_and_missing_frames(monkeypatch):
    file = MediaFile(file_path="show", duration=2400)
    detail = AsyncMock()
    monkeypatch.setattr(video.Reader, "detail", detail)
    detail.return_value = [video.Page(t, 100, 16, 16, 16, 16, 0, 0, 0) for t in (90, 90.1, 91, 91.1)]
    assert await timing.blackout(file, 90, {}, None) is None
    detail.return_value.extend(video.Page(t, 100, 16, 16, 16, 16, 0, 0, 0) for t in (91.2, 91.3, 91.4))
    assert 91.3 <= await timing.blackout(file, 90, {}, None) <= 91.4


async def test_sparse_names_and_final_cards_require_continuous_black_background(monkeypatch):
    def page(t):
        return video.Page(t, 100 if t < 1 else 99, 16, 16, 16, 16 if t < 1 else 140, 0, 0, 2)

    reader = video.Reader("film", 100, True, None)
    keys = [page(t) for t in (0, 3, 5, 95)]
    frames = [page(i / 10) for i in range(100)]
    tail = [page(i / 10) for i in range(900, 1000)]
    detail = AsyncMock(side_effect=[frames, tail, frames, tail])
    monkeypatch.setattr(reader, "detail", detail)
    part = rolls.Part(10, 90)
    await cards.extend(reader, keys, [part])
    assert part == rolls.Part(0, 100)
    assert detail.await_args_list[0].args == (0, 10, 960)
    frames[41] = video.Page(4.1, 20, 16, 18, 120, 190, 4, 12, 0)
    del tail[10:20]
    part = rolls.Part(10, 90)
    await cards.extend(reader, keys, [part])
    assert part == rolls.Part(10, 90)
