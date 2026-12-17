"""Run uv run python -m scripts.benchmark_import. Local indexing only, no network or video decoding."""

import asyncio
import json
import tempfile
from pathlib import Path
from time import perf_counter
from unittest.mock import patch

from sqlalchemy import event, func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.database import configure_sqlite
from app.models import Base, Library, MediaFile, MediaItem, MediaItemFile
from app.services import scanner


async def measure():
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        movies, shows = root / "Movies", root / "Shows"
        movies.mkdir()
        for i in range(3000):
            (movies / f"Movie {i:04d} (2021).mkv").touch()
        for i in range(450):
            for season in range(1, 4):
                folder = shows / f"Series {i:03d}" / f"Season {season}"
                folder.mkdir(parents=True)
                for episode in range(1, 21):
                    (folder / f"Series {i:03d} S{season:02d}E{episode:02d}.mkv").touch()
        engine = create_async_engine(f"sqlite+aiosqlite:///{root}/bench.db")
        event.listen(engine.sync_engine, "connect", configure_sqlite)
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        factory = async_sessionmaker(engine, expire_on_commit=False)
        async with factory() as session:
            libraries = [
                Library(name="Films", path=str(movies), library_type="movie"),
                Library(name="Series", path=str(shows), library_type="tv_show"),
            ]
            session.add_all(libraries)
            await session.commit()
            first = []

            async def publish(*args):
                await original(*args)
                if not first:
                    first.append(round(perf_counter() - start, 3))

            original = scanner.index_new_files
            with (
                patch.object(scanner, "index_new_files", publish),
                patch.object(scanner, "extract_video_metadata", side_effect=AssertionError),
            ):
                for library in libraries:
                    first.clear()
                    start = perf_counter()
                    stats = await scanner.scan_library_path(session, library)
                    print(
                        json.dumps({
                            "name": library.name,
                            "first_batch_s": first[0],
                            "total_s": round(perf_counter() - start, 3),
                            "stats": stats,
                        }),
                        flush=True,
                    )
            counts = dict((await session.execute(select(MediaItem.kind, func.count()).group_by(MediaItem.kind))).all())
            pending = await session.scalar(select(func.count(MediaFile.id)).where(MediaFile.pending_probe.is_not(None)))
            links = await session.scalar(select(func.count()).select_from(MediaItemFile))
            print(counts, pending, links)
            assert counts == {"movie": 3000, "series": 450, "season": 1350, "episode": 27000}
            assert pending == links == 30000
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(measure())
