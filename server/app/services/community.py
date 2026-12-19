"""Reconcile reported editions after scans, independently of catalogue metadata refreshes."""

import asyncio
import logging
from datetime import UTC, datetime, timedelta
from time import monotonic
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import async_session_maker
from app.models import MediaFile, MediaItemFile
from app.models.community import MediaIssue as Issue
from app.models.community import MediaIssueEvent
from app.services import activity

ACTIVE = ("open", "working", "obsolete")
GRACE = timedelta(days=7)


def now():
    return datetime.now(UTC).replace(tzinfo=None)


def stamp(value: datetime | None):
    return int(value.replace(tzinfo=UTC).timestamp() * 1000) if value else None


def version(file: MediaFile) -> dict[str, Any]:
    return {
        "id": file.id,
        "identity": file.file_identity,
        "size": file.file_size,
        "modified": file.file_modified_at.isoformat() if file.file_modified_at else None,
        "path": file.file_path,
        "resolution": file.height,
        "codec": file.codec,
    }


def changed(old: dict, file: MediaFile):
    current = version(file)
    return any(
        old.get(k) != current[k] and old.get(k) is not None and current[k] is not None
        for k in ("size", "identity", "modified")
    )


def record(session: AsyncSession, issue: Issue, action: str, user: int | None = None, **detail):
    issue.updated = now()
    session.add(MediaIssueEvent(issue_id=issue.id, user_id=user, created=issue.updated, action=action, detail=detail))


async def commit(session: AsyncSession):
    await session.commit()
    activity.community_revision += 1


async def reconcile(session: AsyncSession):
    instant = now()
    if not await session.scalar(select(Issue.id).where(Issue.status.in_(ACTIVE)).limit(1)):
        return
    # Ensure an admin resolution or a concurrent confirmation cannot be overwritten by this pass.
    await session.execute(update(Issue).where(Issue.id == -1).values(updated=Issue.updated))
    issues = list(
        await session.scalars(select(Issue).where(Issue.status.in_(ACTIVE)).execution_options(populate_existing=True))
    )
    editions: dict[int, list[MediaFile]] = {}
    links = (
        select(MediaItemFile.item_id, MediaFile)
        .join(MediaFile, MediaFile.id == MediaItemFile.media_file_id)
        .where(
            MediaItemFile.item_id.in_(select(Issue.item_id).where(Issue.status.in_(ACTIVE))),
            MediaFile.deleted_at.is_(None),
            MediaFile.trailer_for.is_(None),
        )
    )
    for item_id, file in await session.execute(links):
        editions.setdefault(item_id, []).append(file)
    for issue in issues:
        if issue.obsolete_at and issue.obsolete_at + GRACE <= instant:
            issue.status = "closed"
            record(session, issue, "expired")
            continue
        files = editions.get(issue.item_id or 0, [])
        current = next((f for f in files if f.id == issue.file_id), None)
        if current is None:
            # Never mistake an existing alternate edition for the replacement.
            candidates = [f for f in files if f.id not in issue.version.get("alternates", [])]
            current = candidates[0] if len(candidates) == 1 else None
        ambiguous = current is None
        if ambiguous != issue.ambiguous:
            issue.ambiguous = ambiguous
            record(session, issue, "check_file" if ambiguous else "linked")
            if ambiguous:
                issue.attention = issue.updated
        if not current or current.scan_error or current.pending_probe:
            continue
        old = issue.version
        moved = current.id != issue.file_id
        same_identity = old.get("identity") and old["identity"] == current.file_identity
        if issue.category != "metadata" and (changed(old, current) or (moved and not same_identity)):
            issue.status = "obsolete"
            issue.obsolete_at = instant
            issue.generation += 1
            record(session, issue, "replaced", previous=old, current=version(current))
            issue.attention = issue.updated
        if moved or issue.version.get("path") != current.file_path:
            issue.file_id = current.id
        new = dict(version(current), alternates=sorted(f.id for f in files if f.id != current.id))
        if new != old:
            issue.version = new
    if session.new or session.dirty:
        await commit(session)
    else:
        await session.commit()


async def monitor_issues():
    """Coalesce scanner events and catch up on expiry at startup and at least hourly."""
    last_scan = -1
    next_expiry = 0.0
    while True:
        revision = activity.revision
        if revision != last_scan or monotonic() >= next_expiry:
            try:
                async with async_session_maker() as session:
                    await reconcile(session)
                last_scan = revision
                next_expiry = monotonic() + 3600
            except SQLAlchemyError:
                logging.getLogger(__name__).exception("Could not reconcile media reports")
                await asyncio.sleep(50)
        await asyncio.sleep(10)
