from pathlib import Path

import pytest
from sqlalchemy import select

from app.models import MediaFile, MediaItem, MediaItemFile, MediaView
from app.services.item_discovery import attach_file
from app.services.local_trailers import trailer_targets
from app.services.scanner import scan_library_path


def test_flat_library_and_ambiguous_names():
    root = Path("/media")
    first = root / "One.mkv"
    second = root / "Two.mkv"
    trailer = root / "One-trailer.mp4"
    other = root / "trailer.mp4"
    assert trailer_targets([first, trailer, second, other], root, False) == {trailer: str(first), other: ""}


@pytest.mark.parametrize("series", [True, False])
async def test_local_trailers_are_playable_extras(
    client, db_session, test_library, auth_headers, tmp_path, monkeypatch, series
):
    test_library.path = str(tmp_path)
    test_library.library_type = "show" if series else "movie"
    await db_session.commit()
    folder = tmp_path / "Test"
    (folder / "Trailers").mkdir(parents=True)
    main = folder / ("Season 01/Test S01E01.mkv" if series else "Test.mkv")
    main.parent.mkdir(exist_ok=True)
    extra = folder / "Test-trailer.mp4"
    second = folder / "Trailers" / "Preview.mp4"
    for path in [main, extra, second]:
        path.write_bytes(b"test")
    monkeypatch.setattr(
        "app.services.scanner.extract_video_metadata",
        lambda _: {"duration": 90, "width": 1280, "height": 720, "codec": "h264"},
    )
    await scan_library_path(db_session, test_library)
    files = {f.file_path: f for f in await db_session.scalars(select(MediaFile))}
    for path in (extra, second):
        assert not await attach_file(db_session, files[str(path)], [test_library])
    await attach_file(db_session, files[str(main)], [test_library])
    item = await db_session.scalar(select(MediaItem).where(MediaItem.kind == ("series" if series else "movie")))
    item.provider_ids = {"tmdb": "1"}
    item.provider_data = {
        **item.provider_data,
        "trailer": {"tmdb": "1", "locale": item.metadata_locale, "site": "YouTube", "key": "8xx91zoASLY"},
    }
    await db_session.commit()
    url = f"/api/v1/items/{item.id}"
    data = (await client.get(url, headers=auth_headers)).json()
    file_id = files[str(extra)].id
    assert data["trailer"] == {"media_file_id": file_id}
    assert data["trailers"][1] == {"media_file_id": files[str(second)].id}
    assert data["trailers"][2]["site"] == "YouTube"
    assert file_id not in data["file_ids"]
    assert (
        await client.patch(f"/api/v1/media/{file_id}/view", headers=auth_headers, json={"watched": True})
    ).status_code == 404
    assert (
        await client.post(
            "/api/v1/playback-sessions", headers=auth_headers, json={"media_file_id": file_id, "item_id": item.id}
        )
    ).status_code == 422
    session = await client.post("/api/v1/playback-sessions", headers=auth_headers, json={"media_file_id": file_id})
    assert session.status_code == 200
    heartbeat = await client.post(
        f"/api/v1/playback-sessions/{session.json()['id']}/heartbeat",
        headers=auth_headers,
        json={"position_seconds": 90, "duration_seconds": 90},
    )
    assert heartbeat.status_code == 200
    assert (
        await client.delete(f"/api/v1/playback-sessions/{session.json()['id']}", headers=auth_headers)
    ).status_code == 204
    assert await db_session.scalar(select(MediaView)) is None
    # A previous Ferelix version indexed this file as a movie before trailer detection.
    files[str(extra)].trailer_for = None
    legacy = MediaItem(kind="movie", title="Old extra", metadata_library_id=test_library.id)
    db_session.add(legacy)
    await db_session.flush()
    db_session.add(MediaItemFile(item_id=legacy.id, media_file_id=file_id))
    await db_session.commit()
    await scan_library_path(db_session, test_library)
    assert files[str(extra)].trailer_for
    assert (await client.get(f"/api/v1/items/{legacy.id}", headers=auth_headers)).status_code == 404
    assert (await client.get(f"/api/v1/media/{file_id}", headers=auth_headers)).json()["item_id"] is None
    extra.unlink()
    second.unlink()
    await scan_library_path(db_session, test_library)
    assert (await client.get(url, headers=auth_headers)).json()["trailer"]["site"] == "YouTube"
