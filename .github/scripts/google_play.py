"""Publish a signed Ferelix bundle to a Google Play test track."""

import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import quote
from urllib.request import Request, urlopen

from release import build_code, git, version_key

API = "https://androidpublisher.googleapis.com"
EDITS = "/androidpublisher/v3/applications/app.ferelix/edits"
TRACKS = {"internal": ("internal", "qa"), "alpha": ("alpha",)}


def inputs(version, track, publish):
    if track not in TRACKS or publish not in ("true", "false"):
        raise ValueError("Expected a test track and explicit publication mode")
    if re.fullmatch(r"dev-[0-9a-f]{40}", version):
        if track != "internal":
            raise ValueError("Automatic builds are for internal testing only")
    else:
        version_key(version)


def prepare_internal(commit):
    # Dispatch may have picked up a later main. Never build an arbitrary PR ref.
    if commit not in git("rev-list", "--first-parent", "HEAD").splitlines():
        raise ValueError("Expected a commit on main")
    code = build_code(commit, internal=True)
    subprocess.run(["git", "checkout", "--no-overlay", commit, "--", "clients/android"], check=True)
    return code


def request(method, path, body=None):
    headers = {"Authorization": "Bearer " + os.environ["PLAY_TOKEN"]}
    if isinstance(body, bytes):
        headers["Content-Type"] = "application/octet-stream"
    elif body is not None:
        headers["Content-Type"] = "application/json"
        body = json.dumps(body).encode()
    with urlopen(
        Request(API + path, body, headers, method=method), timeout=300
    ) as response:
        return json.loads(response.read() or b"{}")


def distribute(version, track, publish, bundle, code):
    inputs(version, track, publish)
    if not 0 < code <= 2_100_000_000:
        raise ValueError("Invalid Android version code")
    digest = hashlib.sha256(bundle).hexdigest()
    edit = request("POST", EDITS, {})
    path = EDITS + "/" + quote(edit["id"], safe="")
    committed = False
    try:
        # Use the actual track identifier returned by Play (internal or legacy qa).
        tracks = {
            t["track"]: t for t in request("GET", path + "/tracks").get("tracks", [])
        }
        target = next((name for name in TRACKS[track] if name in tracks), None)
        if not target:
            raise ValueError(f"Configure the {track} test track in Play Console first")
        for release in tracks[target].get("releases", []):
            if release["status"] != "completed":
                raise ValueError("Resolve the pending release in Play Console first")
            if any(int(v) >= code for v in release.get("versionCodes", [])):
                raise ValueError(
                    "This track already contains this version or a newer one"
                )

        # An internal build can subsequently be promoted to closed testing.
        bundles = request("GET", path + "/bundles").get("bundles", [])
        existing = next((b for b in bundles if b["versionCode"] == code), None)
        if existing is None:
            existing = request(
                "POST", "/upload" + path + "/bundles?uploadType=media", bundle
            )
        if existing["versionCode"] != code or existing["sha256"].lower() != digest:
            raise ValueError(
                "Play bundle does not match the expected version and SHA-256"
            )

        release = {"name": version, "versionCodes": [str(code)], "status": "completed"}
        request(
            "PUT", path + "/tracks/" + target, {"track": target, "releases": [release]}
        )
        request("POST", path + ":validate")
        if publish == "true":
            request("POST", path + ":commit")
            committed = True
    finally:
        if not committed:
            request("DELETE", path)
    print(
        f"{'Committed' if committed else 'Validated and discarded'} {version} ({code}) on {target}"
    )


if __name__ == "__main__":
    version = os.environ["VERSION"]
    track = os.environ["TRACK"]
    publish = os.environ["PUBLISH"]
    inputs(version, track, publish)
    if sys.argv[1:] == ["--check-inputs"]:
        if version.startswith("dev-"):
            code = prepare_internal(version.removeprefix("dev-"))
            with open(os.environ["GITHUB_ENV"], "a") as out:
                print(f"VERSION_CODE={code}", file=out)
    else:
        distribute(
            version, track, publish, Path(f"ferelix-android-{version}.aab").read_bytes(),
            int(os.environ["VERSION_CODE"]),
        )
