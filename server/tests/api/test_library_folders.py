"""One catalogue and one scan across several independent folders."""

from pathlib import Path

from sqlalchemy import select

from app.models import Library, MediaFile, MediaItem
from app.models.library import LibraryFolder
from app.routers.v1.dashboard import get_libraries
from app.services import scanner
from app.services.catalogue import available_file_filter
from app.services.item_discovery import attach_file


async def test_multiple_folder_crud(client, admin_auth_headers, tmp_path):
    api = "/api/v1/dashboard/libraries"
    paths = [str(tmp_path / name) for name in ("films", "archive", "4K")]
    response = await client.post(api, headers=admin_auth_headers, json={"name": "Movies", "paths": paths})
    assert response.status_code == 201
    data = response.json()
    assert data["paths"] == paths
    assert data["path"] == paths[0]
    url = f"{api}/{data['id']}"
    for invalid in [[], [" "], [paths[0], paths[0] + "/"], [paths[0], paths[0] + "/child"]]:
        assert (await client.patch(url, headers=admin_auth_headers, json={"paths": invalid})).status_code == 422
    response = await client.post(api, headers=admin_auth_headers, json={"name": "Copy", "path": paths[1]})
    assert response.status_code == 409
    updated = (await client.patch(url, headers=admin_auth_headers, json={"path": str(tmp_path / "new")})).json()
    assert updated["paths"] == [str(tmp_path / "new"), *paths[1:]]
    response = await client.patch(url, headers=admin_auth_headers, json={"paths": paths[1:]})
    assert response.json()["paths"] == paths[1:]
    listing = (await client.get(api, headers=admin_auth_headers)).json()
    assert listing[0]["paths"] == paths[1:]
    assert (await client.delete(url, headers=admin_auth_headers)).status_code == 204
    assert (
        await client.post(api, headers=admin_auth_headers, json={"name": "Again", "path": paths[2]})
    ).status_code == 201


async def test_scan_multiple_series_folders(db_session, tmp_path: Path, monkeypatch):
    first, second = tmp_path / "one", tmp_path / "T_V%"
    library = Library(
        name="Shows", library_type="tv_show", path=str(first), folders=[LibraryFolder(path=str(second), position=0)]
    )
    db_session.add(library)
    await db_session.commit()
    monkeypatch.setattr(scanner, "extract_video_metadata", lambda path: {"duration": 120, "codec": "h264"})
    episodes = []
    for index, folder in enumerate((first, second), 1):
        path = folder / "Happy!" / f"Season {index}" / f"Happy! S0{index}E01.mkv"
        path.parent.mkdir(parents=True)
        path.write_bytes(b"video")
        episodes.append(path)
    stats = await scanner.scan_library_path(db_session, library)
    assert stats["new"] == 2
    query = select(MediaFile).where(available_file_filter(library.id))
    files = list(await db_session.scalars(query))
    assert {row.file_path for row in files} == set(map(str, episodes))
    for file in files:
        await attach_file(db_session, file, [library])
    await db_session.commit()
    shows = list(await db_session.scalars(select(MediaItem).where(MediaItem.kind == "series")))
    assert len(shows) == 1
    assert shows[0].title.startswith("Happy")
    first.rename(tmp_path / "offline")
    episodes[1].unlink()
    stats = await scanner.scan_library_path(db_session, library)
    assert stats["deleted"] == 1
    assert [row.file_path for row in await db_session.scalars(query)] == [str(episodes[0])]


async def test_removed_root_excludes_files_without_deleting_history(db_session, tmp_path):
    library = Library(
        name="Movies", path=str(tmp_path / "main"), folders=[LibraryFolder(path=str(tmp_path / "more"), position=0)]
    )
    media = MediaFile(
        file_path=str(tmp_path / "more" / "test.mkv"), file_name="test.mkv", file_size=2, file_extension=".mkv"
    )
    db_session.add_all([library, media])
    await db_session.commit()
    query = select(MediaFile.id).where(available_file_filter(library.id))
    assert await db_session.scalar(query) == media.id
    await attach_file(db_session, media, [library])
    await db_session.commit()
    assert (await get_libraries(db_session))[0].title_count == 1
    library.folders.clear()
    await db_session.commit()
    assert await db_session.scalar(query) is None
    assert (await get_libraries(db_session))[0].title_count == 0
    await db_session.refresh(media)
    assert media.deleted_at is None
