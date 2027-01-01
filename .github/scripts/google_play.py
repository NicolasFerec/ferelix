"""Publish a Ferelix preview to the default Google Play closed test."""

import hashlib
import json
import os
import sys
from pathlib import Path
from urllib.parse import quote
from urllib.request import Request, urlopen

from release import android_code, version_key

API = "https://androidpublisher.googleapis.com"
EDITS = "/androidpublisher/v3/applications/app.ferelix/edits"
CLOSED_TRACK = "alpha"


def inputs(version, publish):
    key = version_key(version)
    if "-" not in version or publish not in ("true", "false"):
        raise ValueError("Expected a preview version and explicit publication mode")
    return android_code(key)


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


def distribute(version, publish, bundle):
    code = inputs(version, publish)
    digest = hashlib.sha256(bundle).hexdigest()
    edit = request("POST", EDITS, {})
    path = EDITS + "/" + quote(edit["id"], safe="")
    committed = False
    try:
        tracks = request("GET", path + "/tracks").get("tracks", [])
        target = next((t for t in tracks if t["track"] == CLOSED_TRACK), None)
        if target is None:
            raise ValueError("Configure the default closed test in Play Console first")
        for release in target.get("releases", []):
            if release["status"] != "completed":
                raise ValueError("Resolve the pending release in Play Console first")
            if any(int(v) >= code for v in release.get("versionCodes", [])):
                raise ValueError(
                    "This track already contains this version or a newer one"
                )

        # A retry may reuse a bundle already uploaded to Play.
        bundles = request("GET", path + "/bundles").get("bundles", [])
        existing = next((b for b in bundles if b["versionCode"] == code), None)
        if existing is None:
            existing = request(
                "POST", "/upload" + path + "/bundles?uploadType=media", bundle
            )
        if existing["versionCode"] != code or existing["sha256"].lower() != digest:
            raise ValueError(
                "Play bundle does not match the GitHub version and SHA-256"
            )

        release = {"name": version, "versionCodes": [str(code)], "status": "completed"}
        request(
            "PUT", path + "/tracks/" + CLOSED_TRACK, {"track": CLOSED_TRACK, "releases": [release]}
        )
        request("POST", path + ":validate")
        if publish == "true":
            request("POST", path + ":commit")
            committed = True
    finally:
        if not committed:
            request("DELETE", path)
    print(
        f"{'Committed' if committed else 'Validated and discarded'} {version} ({code}) on {CLOSED_TRACK}"
    )


if __name__ == "__main__":
    version = os.environ["VERSION"]
    publish = os.environ["PUBLISH"]
    inputs(version, publish)
    if sys.argv[1:] != ["--check-inputs"]:
        distribute(
            version, publish, Path(f"ferelix-android-{version}.aab").read_bytes()
        )
