"""Public requests only queue a notice. Credentials change through accounts.change_password."""

import asyncio
import logging
import os
import secrets
import time
from collections import OrderedDict
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
from sqlalchemy import or_, update
from sqlalchemy.exc import SQLAlchemyError

from app import database
from app.models import User

logger = logging.getLogger(__name__)
_recent: OrderedDict[str, tuple[float, int]] = OrderedDict()


def allow_request(address: str) -> bool:
    # Single API worker. Bound memory even when addresses rotate.
    now = time.monotonic()
    start, count = _recent.pop(address, (now, 0))
    if now - start >= 300:
        start, count = now, 0
    _recent[address] = start, count + 1
    if len(_recent) > 4096:
        _recent.popitem(last=False)
    return count < 10


async def request_recovery(username: str) -> None:
    now = datetime.now(UTC).replace(tzinfo=None)
    try:
        async with database.async_session_maker() as session:
            # One pending notice per user. Ignoring one retains the cooldown.
            created = await session.scalar(
                update(User)
                .where(
                    User.username_normalized == username.strip().casefold(),
                    User.is_active,
                    or_(User.recovery_at.is_(None), User.recovery_at < now - timedelta(minutes=15)),
                    or_(User.recovery_id.is_(None), User.recovery_at < now - timedelta(days=1)),
                )
                .values(recovery_id=secrets.token_hex(16), recovery_at=now)
                .returning(User.id)
            )
            await session.commit()
    except SQLAlchemyError:
        logger.warning("Could not queue recovery notice")
        return
    if created is not None:
        await notify_host()


def is_unraid() -> bool:
    return os.getenv("HOST_OS", "").casefold() == "unraid" or bool(os.getenv("FERELIX_UNRAID_URL"))


async def notify_host() -> None:
    # The marker is only a wake-up signal. Never share account data or a recovery identifier.
    directory = os.getenv("FERELIX_WINDOWS_DATA") if os.name == "nt" else os.getenv("FERELIX_NOTICE_DIR")
    if directory:
        try:
            await asyncio.to_thread((Path(directory) / "admin-notice").touch)
        except OSError:
            logger.warning("Desktop notification unavailable")

    url = os.getenv("FERELIX_UNRAID_URL")
    if not url:
        return
    try:
        endpoint = httpx.URL(url)
        if endpoint.scheme != "https" or not endpoint.host or endpoint.userinfo:
            raise ValueError
        key_path = Path(os.getenv("FERELIX_UNRAID_KEY_FILE", "/run/secrets/unraid_api_key"))
        key = (await asyncio.to_thread(key_path.read_text)).strip()
        if not key:
            raise ValueError
        async with httpx.AsyncClient(timeout=5, trust_env=False) as client:
            response = await client.post(
                endpoint,
                headers={"x-api-key": key},
                json={
                    "query": "mutation($input: NotificationData!) { createNotification(input: $input) { id } }",
                    "variables": {
                        "input": {
                            "title": "Ferelix",
                            "subject": "Ferelix · Account recovery",
                            "description": "Open Ferelix as an administrator to review a password reset request.",
                            "importance": "INFO",
                        }
                    },
                },
            )
            response.raise_for_status()
            body = response.json()
            if body.get("errors") or not body["data"]["createNotification"]["id"]:
                raise ValueError
    except OSError, ValueError, httpx.HTTPError, httpx.InvalidURL, KeyError, TypeError, AttributeError:
        logger.warning("Unraid notification failed. Check HTTPS endpoint and notification key permissions.")
