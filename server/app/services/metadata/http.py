"""Bounded provider requests and a durable cache, without SQL transactions over network I/O."""

import asyncio
import hashlib
import json
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from http.client import HTTPException
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener

from app.database import async_session_maker
from app.models.metadata import MetadataCache

from .types import ProviderPaused, ProviderUnavailable

_HOSTS = frozenset({
    "api.themoviedb.org",
    "image.tmdb.org",
})


def utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def validate_url(url: str) -> None:
    parsed = urlparse(url)
    if parsed.hostname not in _HOSTS or parsed.username or parsed.password:
        raise ValueError("Unsupported metadata source")
    if parsed.scheme != "https":
        raise ValueError("Unsupported metadata protocol")
    if parsed.scheme == "https" and parsed.port not in (None, 443):
        raise ValueError("Unsupported metadata port")


class _Redirects(HTTPRedirectHandler):
    def redirect_request(self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> Any:
        validate_url(newurl)
        if req.has_header("Authorization") and urlparse(req.full_url).hostname != urlparse(newurl).hostname:
            raise ValueError("Authenticated provider requests cannot redirect to another host")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def download(url: str, headers: dict[str, str] | None = None, maximum: int = 20_000_000) -> bytes:
    """Only fixed provider hosts are accepted, including every redirect destination."""
    validate_url(url)
    request = Request(url, headers={"User-Agent": "Ferelix/1 Metadata", **(headers or {})})
    try:
        with build_opener(_Redirects()).open(request, timeout=15) as response:
            content = response.read(maximum + 1)
            if len(content) > maximum:
                raise ProviderUnavailable("Provider response exceeds the supported size")
            return content
    except HTTPError as error:
        raise ProviderUnavailable(f"Provider HTTP {error.code}") from error
    except (URLError, TimeoutError, OSError, HTTPException) as error:
        raise ProviderUnavailable("Provider request failed") from error


class RequestGate:
    """Share a server-requested pause across callers on the same event loop."""

    def __init__(self) -> None:
        self.next_request = 0.0

    async def wait(self) -> None:
        deadline = time.monotonic() + 10
        while (delay := self.next_request - time.monotonic()) > 0:
            if self.next_request > deadline:
                raise ProviderPaused(utcnow() + timedelta(seconds=delay))
            await asyncio.sleep(delay)

    def throttle(self, header: str | None) -> None:
        try:
            delay = int(header or "1")
        except ValueError:
            try:
                delay = parsedate_to_datetime(header or "").timestamp() - time.time()
            except TypeError, ValueError, OverflowError, OSError:
                delay = 1
        self.next_request = max(self.next_request, time.monotonic() + max(1, delay))


_tmdb = {host: RequestGate() for host in ("api.themoviedb.org", "image.tmdb.org")}


async def paced_download(fetch: Callable[..., bytes], url: str, *args: Any) -> bytes:
    gate = _tmdb.get(urlparse(url).hostname or "")
    if gate is None:
        return await asyncio.to_thread(fetch, url, *args)
    retried = False
    while True:
        await gate.wait()
        try:
            return await asyncio.to_thread(fetch, url, *args)
        except ProviderUnavailable as error:
            cause = error.__cause__
            if not isinstance(cause, HTTPError) or cause.code != 429:
                raise
            gate.throttle(cause.headers.get("Retry-After") if cause.headers else None)
            # Leave long waits and repeated refusals to the persistent job retry policy.
            remaining = gate.next_request - time.monotonic()
            if remaining > 10:
                raise ProviderPaused(utcnow() + timedelta(seconds=remaining)) from error
            if retried:
                raise
            retried = True


_cache_writer = asyncio.Lock()


class CachedHTTP:
    def __init__(self, session_factory: Any = async_session_maker, *, fresh: bool = False):
        self.fresh = fresh
        self.sessions = session_factory

    async def cached(self, key: str, *, stale: bool = False) -> Any | None:
        async with self.sessions() as session:
            row = await session.get(MetadataCache, key)
            if row and (stale or row.expires_at > utcnow()):
                return row.payload
        return None

    async def put(self, key: str, provider: str, payload: Any, seconds: int) -> None:
        async with _cache_writer, self.sessions() as session:
            await session.merge(
                MetadataCache(
                    key=key,
                    provider=provider,
                    payload=payload,
                    fetched_at=utcnow(),
                    expires_at=utcnow() + timedelta(seconds=seconds),
                )
            )
            await session.commit()

    async def json(
        self,
        url: str,
        provider: str,
        *,
        headers: dict[str, str] | None = None,
        days: int = 7,
        version: str = "",
        maximum: int = 20_000_000,
    ) -> Any:
        key = f"{provider}:{hashlib.sha256((url + version).encode()).hexdigest()}"
        cached = None if self.fresh and provider == "tmdb" else await self.cached(key)
        if cached is not None:
            return cached
        raw = await paced_download(download, url, headers, maximum)
        try:
            result = json.loads(raw)
        except (ValueError, UnicodeError) as error:
            raise ProviderUnavailable("Provider returned invalid JSON") from error
        await self.put(key, provider, result, days * 86400)
        return result
