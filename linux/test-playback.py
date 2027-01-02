"""Run only inside a freshly installed disposable package test container."""

import json
import secrets
import subprocess
import sys
import time
from pathlib import Path
from urllib.request import Request, urlopen

api = "http://127.0.0.1:8659/api/v1"
headers = {}
session = Path("/tmp/ferelix-test.json")


def call(path, body=None, method=None):
    data = json.dumps(body).encode() if body is not None else None
    request = Request(api + path, data=data, headers={"Content-Type": "application/json", **headers}, method=method)
    with urlopen(request, timeout=10) as response:
        return json.loads(response.read() or "null")


if sys.argv[1] == "start":
    auth = call("/setup/admin", {"username": "tester", "password": secrets.token_hex(18)})
    headers["Authorization"] = "Bearer " + auth["access_token"]
    media = Path("/srv/test")
    media.mkdir(parents=True)
    file = media / "Cinéma (2024).mp4"
    subprocess.run(
        [
            "/opt/ferelix/bin/ffmpeg",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=size=320x240",
            "-frames:v",
            "2",
            "-c:v",
            "libx264",
            str(file),
        ],
        check=True,
    )
    subprocess.run(["/opt/ferelix/bin/ffprobe", "-v", "error", str(file)], check=True)
    call("/dashboard/libraries", {"name": "Films", "path": str(media)})
    for _ in range(45):
        if call("/dashboard/libraries")[0]["title_count"] == 1:
            break
        time.sleep(1)
    else:
        raise RuntimeError("Movie not indexed")
    playback = call("/playback-sessions", {"media_file_id": 1})["id"]
    session.write_text(json.dumps([headers, playback]))
else:
    headers, playback = json.loads(session.read_text())
    if sys.argv[1] == "start-again":
        playback = call("/playback-sessions", {"media_file_id": 1})["id"]
        session.write_text(json.dumps([headers, playback]))
        sys.exit()
    if sys.argv[1] == "end":
        call(f"/playback-sessions/{playback}", method="DELETE")
        sys.exit()
    if sys.argv[1] == "activity":
        sys.path.insert(0, "/opt/ferelix/packages")
        from websockets.sync.client import connect

        with connect("ws://127.0.0.1:8659/api/v1/activity/live") as socket:
            socket.send(headers["Authorization"].removeprefix("Bearer "))
            socket.recv(timeout=5)
            Path("/tmp/activity-connected").touch()
            for _ in socket:
                pass
        sys.exit()
    if sys.argv[1] == "startup":
        assert call("/dashboard/startup") == {"enabled": True}
        for enabled in (False, True):
            assert call("/dashboard/startup", {"enabled": enabled}, "PUT") == {"enabled": enabled}
            assert call("/dashboard/startup") == {"enabled": enabled}
        sys.exit()
    if sys.argv[1] == "verify":
        assert call("/dashboard/libraries")[0]["title_count"] == 1
        sys.exit()
request = Request(f"{api}/stream/1?session_id={playback}", headers={**headers, "Range": "bytes=0-63"})
with urlopen(request, timeout=10) as response:
    assert response.status == 206 and len(response.read()) == 64
