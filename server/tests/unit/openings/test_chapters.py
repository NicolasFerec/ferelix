import json
from unittest.mock import AsyncMock

import numpy as np
import pytest

from app.models import MediaFile
from app.models.segments import Analysis
from app.services.segments import queue
from app.services.segments.credits.cues import nearby
from app.services.segments.openings import season


def test_recap_chapter_cannot_override_music_or_create_a_marker():
    rng = np.random.default_rng(42)
    tracks = rng.normal(size=(4, 600, 16, 16)).astype("f")
    tracks[1:3, 100:300] = tracks[0, 330:530]
    markers = [[165, 265], [50, 150], [50, 150], None]
    recap = [4.5, 55.25]
    assert season.refine_cues(markers, [recap, None, None, recap], tracks) == markers
    markers[0] = None
    cues = [[165, 265], None, None, None]
    assert season.refine_cues(markers, cues, tracks)[0] == pytest.approx([165, 265], abs=1)
    markers[2] = None
    assert season.refine_cues(markers, cues, tracks)[0] is None


def test_truncated_chapter_requires_matching_tail(monkeypatch):
    audio = [np.zeros(60 * 8000, dtype="i2")]
    spectra = [season.spectrum(audio[0])]
    limits = [60]
    monkeypatch.setattr(season, "read", lambda x: np.zeros((x[2] - x[1]) * 8000, dtype="i2"))
    markers = [[34, 59]]
    cues = [[32, 90]]
    season.extend_truncated([{"path": "episode", "duration": 900}], markers, cues, limits, spectra, audio)
    assert limits == [93] and len(audio[0]) == 93 * 8000
    assert season.refine_cues(markers, cues, spectra) == markers


async def test_audit_identifies_old_recap_and_handles_failed_probe(monkeypatch):
    file = MediaFile(duration=3600)
    job = Analysis(segments=[{"start_ms": 4500, "end_ms": 55250}])
    probe = AsyncMock(return_value=([(4.5, "Intro"), (55.25, "Part 02")], {}))
    monkeypatch.setattr(queue.timing, "embedded", probe)
    assert await queue.legacy_chapter(job, file)
    job.segments = [{"start_ms": 165000, "end_ms": 269000}]
    assert not await queue.legacy_chapter(job, file)
    probe.side_effect = RuntimeError()
    assert await queue.legacy_chapter(job, file)


def test_credits_require_visual_evidence():
    assert not nearby([], [(12, "Credits")], [10, 15])
    assert nearby([(15, 50)], [(12, "Credits")], [10, 15]) == [(15, 50)]


def test_migration_only_requeues_plausible_automatic_chapters(monkeypatch):
    import importlib.util
    from pathlib import Path

    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from sqlalchemy import create_engine

    path = Path(__file__).parents[3] / "alembic/versions/1798600000_verify_chapters.py"
    spec = importlib.util.spec_from_file_location("chapter_migration", path)
    assert spec and spec.loader
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    with create_engine("sqlite://").begin() as db:
        monkeypatch.setattr(migration, "op", Operations(MigrationContext.configure(db)))
        db.exec_driver_sql(
            "CREATE TABLE segment_analysis(kind TEXT,version TEXT,state TEXT,segments JSON,priority INTEGER)"
        )
        for kind, automatic, end in [
            ("intro", True, 55250),
            ("intro", False, 55250),
            ("credits", True, 55250),
            ("intro", True, 9200),
        ]:
            data = json.dumps([{"start_ms": 4500, "end_ms": end, "automatic": automatic}])
            db.exec_driver_sql("INSERT INTO segment_analysis VALUES (?,'23:a','done',?,1)", (kind, data))
        migration.upgrade()
        assert db.exec_driver_sql("SELECT state,priority,check_chapter FROM segment_analysis ORDER BY rowid").all() == [
            ("pending", 0, 1),
            ("done", 1, 0),
            ("done", 1, 0),
            ("done", 1, 0),
        ]
        migration.downgrade()
        assert db.exec_driver_sql("SELECT count(*) FROM segment_analysis WHERE state='pending'").scalar() == 0


async def test_only_chapter_matches_require_full_reanalysis(db_session, monkeypatch):
    from sqlalchemy.ext.asyncio import async_sessionmaker

    from app.models.segments import DetectionSettings
    from app.services import activity

    db = db_session
    monkeypatch.setattr(queue, "async_session_maker", async_sessionmaker(db.bind, expire_on_commit=False))
    monkeypatch.setattr(activity, "segment_progress", {"segment_intro": (0, 2)})
    db.add(DetectionSettings(id=1, config={}, activated=0, generation=2))
    rows = []
    for i, (start, end) in enumerate([(4500, 55250), (165000, 269000)], 1):
        file = MediaFile(
            file_name=f"{i}.mkv", file_path=f"/media/{i}.mkv", file_size=10, file_extension="mkv", duration=3600
        )
        db.add(file)
        await db.flush()
        job = Analysis(
            file_id=file.id,
            kind="intro",
            season="1/1",
            episode=i,
            version=queue.stamp(file, "intro"),
            check_chapter=True,
            state="pending",
            priority=0,
            elapsed=4,
            segments=[{"kind": "intro", "start_ms": start, "end_ms": end, "automatic": True}],
        )
        db.add(job)
        rows.append((job, file))
    await db.commit()
    monkeypatch.setattr(queue.timing, "embedded", AsyncMock(return_value=([(4.5, "Intro"), (55.25, "Part 02")], {})))
    await queue.audit_chapters(rows, 1)
    assert activity.segment_progress["segment_intro"] == (0, 2)
    await queue.audit_chapters(rows, 2)
    for job, _ in rows:
        await db.refresh(job)
        assert not job.check_chapter
    suspect, clean = [job for job, _ in rows]
    assert suspect.state == "pending" and not suspect.segments
    assert clean.state == "done" and clean.segments[0]["start_ms"] == 165000 and clean.elapsed == 4
    assert activity.segment_progress["segment_intro"] == (1, 2)
