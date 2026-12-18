"""Optional, exact-path lookups in Sonarr and Radarr. Never query their databases."""

import asyncio
import json
import logging
import os
import re
import tempfile
import time
from http.client import HTTPException
from pathlib import Path, PurePosixPath
from typing import Any, Literal
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from pydantic import BaseModel, SecretStr

from .files import metadata_directory
from .providers import TMDB
from .types import IdentificationRequired, positive_id

logger = logging.getLogger(__name__)
type Manager = Literal["sonarr", "radarr"]


class Connection(BaseModel):
    url: str
    local_root: str
    remote_root: str


class Credentials(Connection):
    api_key: SecretStr


def _file(manager: Manager) -> Path:
    return metadata_directory() / f".{manager}.json"


def configuration(manager: Manager) -> Credentials | None:
    try:
        return Credentials.model_validate_json(_file(manager).read_bytes())
    except FileNotFoundError:
        return None


def configure(manager: Manager, config: Credentials | None) -> None:
    target = _file(manager)
    if not config:
        target.unlink(missing_ok=True)
    else:
        config.url = config.url.strip().rstrip("/")
        url = urlsplit(config.url)
        if (
            url.scheme not in ("http", "https")
            or not url.hostname
            or url.username is not None
            or url.query
            or url.fragment
            or url.port == 0
            or not config.url.isascii()
            or "\\" in config.url
        ):
            raise ValueError("Invalid URL")
        for root in (config.local_root, config.remote_root):
            if not PurePosixPath(root).is_absolute() or ".." in PurePosixPath(root).parts:
                raise ValueError("Use absolute roots")
        key = config.api_key.get_secret_value().strip()
        if not key:
            current = configuration(manager)
            if not current or current.url != config.url:
                raise ValueError("A new URL requires a key")
            key = current.api_key.get_secret_value()
        if not re.fullmatch(r"[!-~]{1,256}", key):
            raise ValueError("Invalid key")
        target.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as tmp:
            tmp.write(json.dumps({**config.model_dump(), "api_key": key}).encode())
        os.replace(tmp.name, target)
    _cache.pop(manager, None)


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


def _download(manager: Manager, config: Credentials) -> list:
    resource = "series" if manager == "sonarr" else "movie"
    request = Request(f"{config.url}/api/v3/{resource}", headers={"X-Api-Key": config.api_key.get_secret_value()})
    with build_opener(ProxyHandler({}), _NoRedirect()).open(request, timeout=8) as response:
        payload = response.read(64_000_001)
    if len(payload) > 64_000_000 or not isinstance(data := json.loads(payload), list):
        raise ValueError("Invalid catalogue")
    return data


type Index = dict[PurePosixPath, list[dict[str, str]]]
_cache: dict[Manager, tuple[Credentials, float, Index | None]] = {}
_locks = {name: asyncio.Lock() for name in ("sonarr", "radarr")}


def _index(manager: Manager, config: Credentials) -> Index:
    index: Index = {}
    for row in _download(manager, config):
        if not isinstance(row, dict) or not isinstance(path := row.get("path"), str):
            continue
        identifiers = {
            key: str(row[key + "Id"])
            for key in ("tmdb", "imdb", "tvdb")
            if row.get(key + "Id") and (key != "tvdb" or manager == "sonarr")
        }
        index.setdefault(PurePosixPath(path), []).append(identifiers)
    return index


async def lookup(kind: str, path: Path, roots: list[str]) -> dict[str, str]:
    manager: Manager = "sonarr" if kind == "series" else "radarr"
    folder = path if kind == "series" else path.parent
    if folder in map(Path, roots) or ".." in folder.parts:
        return {}
    async with _locks[manager]:
        try:
            config = await asyncio.to_thread(configuration, manager)
        except ValueError, OSError:
            logger.warning("Cannot read %s configuration", manager)
            return {}
        if not config or not folder.is_relative_to(config.local_root) or folder == Path(config.local_root):
            return {}
        remote = PurePosixPath(config.remote_root) / folder.relative_to(config.local_root)
        cached = _cache.get(manager)
        if not cached or cached[0] != config or cached[1] <= time.monotonic():
            try:
                index = await asyncio.to_thread(_index, manager, config)
            except OSError, ValueError, HTTPException:
                logger.warning("%s unavailable, using local identification", manager)
                index = None
            _cache[manager] = (config, time.monotonic() + (300 if index is not None else 30), index)
        else:
            index = cached[2]
        matches = (index or {}).get(remote, [])
        if len(matches) > 1:
            raise IdentificationRequired("Multiple manager entries for the same folder")
        return matches[0].copy() if matches else {}


async def resolve(tmdb: TMDB, ids: dict[str, str], kind: str, locale: str) -> str:
    matches = set()
    if "tmdb" in ids:
        matches.add(positive_id(ids["tmdb"]))
    if imdb := ids.get("imdb"):
        matches.add(await tmdb.find_imdb(imdb, kind, locale))
    if tvdb := ids.get("tvdb"):
        data = await tmdb.get(f"find/{positive_id(tvdb)}", external_source="tvdb_id", language=locale)
        rows = data.get("tv_results", [])
        if len(rows) != 1:
            raise IdentificationRequired("Unresolved TVDB identity")
        matches.add(positive_id(str(rows[0].get("id", ""))))
    if len(matches) != 1:
        raise IdentificationRequired("Conflicting external identities")
    return matches.pop()
