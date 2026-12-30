#!/usr/bin/env bash
# Run against a local image, without network, GPU access or persistent data.
set -euo pipefail
image=${1:?Usage: docker/test-runtime.sh IMAGE [PORT]}
port=${2:-8000}

# Check the files before the entrypoint ever runs.
docker run --rm -i --pull=never --network none --read-only --user ferelix \
    --entrypoint python "$image" - <<'PY'
import importlib.util
import shutil
import sqlite3
import sys
from pathlib import Path

import asyncpg
import fastapi
import numpy
import uvloop
from PIL import Image

assert sys.dont_write_bytecode
assert sqlite3.sqlite_version_info == (3, 55, 0)
assert not shutil.which("uv") and not shutil.which("uvx")
assert importlib.util.find_spec("fastapi_cli") is None
for source in ("app/main.py", "alembic/env.py", fastapi.__file__):
    assert Path(importlib.util.cache_from_source(source)).is_file(), source
assert (numpy.eye(2) @ numpy.ones(2)).sum() == 2
assert Image.new("RGB", (1, 1)).size == (1, 1)
PY

container=$(docker run --pull=never -d --network none --tmpfs /config -e PORT="${2:-}" -e PUID=99 -e PGID=100 "$image")
cleanup() {
    if (( $? != 0 )); then docker logs "$container"; fi
    docker rm -fv "$container" >/dev/null
}
trap cleanup EXIT
for _ in {1..60}; do
    if docker exec "$container" curl -fs --max-time 2 "http://localhost:$port/health" >/dev/null; then
        docker exec "$container" test -s /config/ferelix.db
        docker exec "$container" curl -fs "http://localhost:$port/" | grep -i '<!doctype html>'
        exit 0
    fi
    sleep 1
done
exit 1
