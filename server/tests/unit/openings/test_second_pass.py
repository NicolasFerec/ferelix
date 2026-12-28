import importlib.util
from unittest.mock import AsyncMock, Mock

import numpy as np
import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine

from app.models import MediaFile
from app.models.segments import Analysis, AnalysisConfig, MediaSegment
from app.services.segments import engine, queue
from app.services.segments.openings import second_pass as sp


def words(n, seed=1):
    return np.random.default_rng(seed).integers(0, 2**32, n, dtype=np.uint32)


def test_long_late_opening_needs_two_independent_matches(monkeypatch, tmp_path):
    theme = words(1360)
    bank = {i: np.r_[words(5300 + i * 50, 10 + i), theme, words(200, 20 + i)] for i in range(6)}
    bank[3] = words(6800, 4)
    items = [{"episode": i, "premiere": False, "marker": None} for i in bank]
    monkeypatch.setattr(sp, "fingerprint", lambda e: bank[e["episode"]])
    assert not sp.rescue([items[i] for i in (0, 1, 3)], tmp_path)
    found = sp.rescue(items, tmp_path)
    assert set(found) == {0, 1, 2, 4, 5}
    assert found[0] == pytest.approx([656.35, 825.78], abs=0.2)


def test_reject_silence_repeated_cues_and_overlong_matches():
    assert not sp.match(np.zeros(500, dtype="u4"), np.zeros(500, dtype="u4"))
    assert not sp.match(words(2100), words(2100))
    cue = words(300)
    assert not sp.match(np.r_[cue, words(100, 2), cue], cue, True)


def test_visual_only_for_unresolved_targets(monkeypatch, tmp_path):
    items = [{"episode": i, "premiere": False, "marker": [10, 40] if i < 2 else None} for i in range(4)]
    monkeypatch.setattr(sp, "fingerprint", lambda e: words(225, 1 if e["episode"] != 3 else 3))

    def recover(group, results, *args, targeted):
        assert targeted and [x["episode"] for x in group] == [0, 1, 3]
        results[3] = ([44, 74], "variant", 0)

    monkeypatch.setattr(sp, "recover", recover)
    hits = sp.rescue(items, tmp_path)
    assert hits[3] == [44, 74] and set(hits) == {2, 3}


async def test_recovery_keeps_confirmed_markers_and_never_automatically_skips(monkeypatch, tmp_path):
    path = tmp_path / "episode"
    path.touch()
    rows = []
    marker = MediaSegment(kind="intro", start_ms=2000, end_ms=52000, automatic=True)
    for i in range(3):
        file = MediaFile(id=i, duration=1200, file_path=str(path))
        job = Analysis(
            file_id=i,
            season="1/2",
            episode=i + 1,
            kind="intro",
            recovery_only=i == 2,
            state="pending" if i == 2 else "done",
            segments=[marker.model_dump()] if i < 2 else [],
        )
        rows.append((job, file))
    monkeypatch.setattr(engine, "analyze", Mock(side_effect=AssertionError))
    monkeypatch.setattr(engine, "_worker", AsyncMock(return_value={"0": [1, 2], "2": [130, 180]}))
    results = await queue.analyze_batch(rows, rows[-1][0], None, AnalysisConfig())
    assert results[0].segments == results[1].segments == [marker]
    assert results[2].segments == [MediaSegment(kind="intro", start_ms=130000, end_ms=180000, automatic=False)]


def test_requeue_only_current_empty_intro_results(monkeypatch):
    from pathlib import Path

    path = Path(__file__).parents[3] / "alembic/versions/1798500000_intro_recovery.py"
    spec = importlib.util.spec_from_file_location("intro_migration", path)
    assert spec and spec.loader
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    with create_engine("sqlite://").begin() as db:
        monkeypatch.setattr(migration, "op", Operations(MigrationContext.configure(db)))
        db.exec_driver_sql(
            "CREATE TABLE segment_analysis(kind TEXT,version TEXT,state TEXT,segments JSON,priority INTEGER)"
        )
        db.exec_driver_sql("""INSERT INTO segment_analysis VALUES
            ('intro','23:a','done','[]',1),('intro','23:b','done','[{}]',1),
            ('credits','22:c','done','[]',1),('intro','23:d','pending','[]',2),('intro','22:e','done','[]',1)""")
        migration.upgrade()
        assert db.exec_driver_sql("SELECT state,priority,recovery_only FROM segment_analysis ORDER BY rowid").all() == [
            ("pending", 0, 1),
            ("done", 1, 0),
            ("done", 1, 0),
            ("pending", 2, 0),
            ("done", 1, 0),
        ]
        migration.downgrade()
        assert db.exec_driver_sql("SELECT count(*) FROM segment_analysis WHERE state='pending'").scalar() == 1


async def test_adjacent_seasons_only_use_valid_independent_references(db_session, test_library, tmp_path, monkeypatch):
    from sqlalchemy.ext.asyncio import async_sessionmaker

    from app.models import MediaItem, MediaItemFile

    db = db_session
    monkeypatch.setattr(queue, "async_session_maker", async_sessionmaker(db.bind, expire_on_commit=False))
    test_library.path = str(tmp_path)
    test_library.library_type = "tv_show"
    show = MediaItem(kind="series", metadata_library_id=test_library.id)
    db.add(show)
    await db.flush()
    marker = MediaSegment(kind="intro", start_ms=2000, end_ms=52000, automatic=True)
    rows = []
    for i, (sn, ep) in enumerate([(1, 2), (1, 3), (1, 4), (2, 2), (3, 2), (4, 1)]):
        path = tmp_path / f"{i}.mkv"
        path.touch()
        file = MediaFile(file_name=str(i), file_path=str(path), file_size=10, file_extension="mkv", duration=1800.0)
        episode = MediaItem(
            kind="episode", metadata_library_id=test_library.id, series_id=show.id, season_number=sn, episode_number=ep
        )
        db.add_all([file, episode])
        await db.flush()
        db.add(MediaItemFile(media_file_id=file.id, item_id=episode.id))
        job = Analysis(
            file_id=file.id,
            episode=ep,
            kind="intro",
            season=f"{show.id}/{sn}",
            version="stale" if i == 1 else queue.stamp(file, "intro"),
            priority=0,
            state="done" if sn != 2 else "pending",
            recovery_only=sn == 2,
            segments=[] if sn == 2 else [marker.model_copy(update={"automatic": i != 2}).model_dump()],
        )
        db.add(job)
        rows.append((job, file))
    await db.commit()
    recover = AsyncMock(return_value={})
    monkeypatch.setattr(engine, "recover_intros", recover)
    await queue.analyze_batch([rows[3]], rows[3][0], None, AnalysisConfig())
    assert recover.await_args
    targets, refs, _ = recover.await_args.args
    assert [r[0].id for r in targets] == [rows[3][1].id]
    assert [r[0].id for r in refs] == [rows[0][1].id, rows[4][1].id]


def test_fading_edges_only_retain_the_common_interval():
    assert sp.consensus([[430, 581], [432, 584], [431, 582]]) == [432, 581]
    assert sp.consensus([[15, 35], [17, 37]]) is None
    assert sp.consensus([[15, 165], [20, 170]]) is None


def test_blind_search_stops_after_four_empty_probes(monkeypatch, tmp_path):
    probe = Mock(return_value=np.zeros(0, dtype="u4"))
    monkeypatch.setattr(sp, "fingerprint", probe)
    items = [{"episode": i, "premiere": i == 1, "marker": None} for i in range(1, 21)]
    assert not sp.rescue(items, tmp_path)
    assert sorted(call.args[0]["episode"] for call in probe.call_args_list) == [2, 3, 4, 5]
    assert all(call.args[0]["limit"] == 1200 for call in probe.call_args_list)


async def test_real_worker_with_shifted_synthetic_signals(tmp_path):
    import shutil
    import wave

    if not shutil.which("ffmpeg") or not await engine.chromaprint_available():
        pytest.skip("FFmpeg with Chromaprint required")
    rng = np.random.default_rng(42)
    burst = np.repeat(rng.uniform(100, 2400, 160), 1600)
    signal = np.sin(np.cumsum(burst * (2 * np.pi / 8000))) * 12000
    targets = []
    for i in range(4):
        path = tmp_path / f"{i}.wav"
        background = np.repeat(rng.uniform(100, 2400, 900), 1600)
        samples = np.sin(np.cumsum(background * (2 * np.pi / 8000))) * 9000
        start = (4 + 4 * i) * 8000
        samples[start : start + len(signal)] = signal
        with wave.open(str(path), "wb") as stream:
            stream.setparams((1, 2, 8000, 0, "NONE", ""))
            stream.writeframes(samples.astype("<i2").tobytes())
        targets.append((MediaFile(id=i, file_path=str(path), duration=180), False, None))
    results = await engine.recover_intros(targets, [], None)
    assert len(results) == 4
    for i, result in results.items():
        (marker,) = result.segments
        assert marker.start_ms == pytest.approx(4000 + 4000 * i, abs=2000)
        assert marker.end_ms == pytest.approx(36000 + 4000 * i, abs=2000)


async def test_incremental_arrival_recovers_earlier_empty_episodes(db_session, monkeypatch, tmp_path):
    from sqlalchemy.ext.asyncio import async_sessionmaker

    monkeypatch.setattr(queue, "async_session_maker", async_sessionmaker(db_session.bind, expire_on_commit=False))
    rows = []
    for i in range(1, 5):
        path = tmp_path / f"{i}.mkv"
        path.touch()
        file = MediaFile(id=i, duration=1800, file_path=str(path))
        job = Analysis(
            file_id=i, season="1/1", episode=i, kind="intro", state="pending" if i == 4 else "done", segments=[]
        )
        rows.append((job, file))
    monkeypatch.setattr(engine, "analyze", AsyncMock(return_value={i: engine.Result([]) for i in range(1, 5)}))
    worker = AsyncMock(return_value={"2": [20, 180], "4": [35, 195]})
    monkeypatch.setattr(engine, "_worker", worker)
    results = await queue.analyze_batch(rows, rows[-1][0], None, AnalysisConfig())
    assert results[2].segments and results[4].segments
    assert not results[1].segments and not results[3].segments
