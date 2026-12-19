"""Authenticated reporting, anonymous public projections and administrator inbox."""

import re
from collections import defaultdict
from datetime import datetime, timedelta
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import defer

from app.database import get_session
from app.dependencies import get_current_active_user, require_admin
from app.models import AudioTrack, MediaFile, MediaItem, MediaItemFile, PlaybackSession, SubtitleTrack, User, VideoTrack
from app.models.community import Announcement as Notice
from app.models.community import AnnouncementReceipt as Receipt
from app.models.community import AnnouncementRecipient as Recipient
from app.models.community import MediaIssue as Issue
from app.models.community import MediaIssueEvent as Event
from app.models.community import MediaIssueRead as Seen
from app.models.community import MediaIssueReport as Report
from app.services.catalogue import visible_media_filter
from app.services.community import ACTIVE, GRACE, changed, commit, now, record, stamp, version
from app.services.item_catalogue import require_item, visible_item_filter

router = APIRouter(prefix="/api/v1", tags=["community"])
Viewer = Annotated[User, Depends(get_current_active_user)]
Admin = Annotated[User, Depends(require_admin)]
DB = Annotated[AsyncSession, Depends(get_session)]

REASONS = {
    "audio": ["silent", "delay", "language", "noise", "volume", "missing"],
    "video": ["black", "artifacts", "quality", "colors", "stutter", "crop"],
    "subtitles": ["missing", "delay", "language", "translation", "encoding"],
    "playback": ["failed", "loading", "stopped", "transcode"],
    "content": ["movie", "episode", "incomplete", "edition"],
    "metadata": ["title", "poster", "summary", "order", "mapping"],
    "other": [],
}
TRACKS = {"audio": AudioTrack, "subtitles": SubtitleTrack, "video": VideoTrack}


class Feedback(BaseModel):
    comment: str = Field(default="", max_length=1500)
    position: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    track: int | None = Field(default=None, ge=0)
    session_id: str | None = Field(default=None, max_length=64)
    device: str = Field(default="", max_length=256)
    error: str = Field(default="", max_length=500)
    corrected: bool = False
    generation: int | None = None
    file_id: int | None = None


class NewIssue(Feedback):
    item_id: int
    category: str
    reason: str
    distinct: bool = False


class PublicIssue(BaseModel):
    generation: int
    id: int
    title: str
    item_id: int | None
    file_id: int | None
    category: str
    reason: str
    track: int | None
    label: str
    status: str
    count: int
    updated: int | None
    expires: int | None
    comments: list[str]
    position: float | None
    reply: str


class Edition(BaseModel):
    id: int
    label: str
    tracks: dict[str, dict[int, str]]


class IssuePage(BaseModel):
    issues: list[PublicIssue]
    editions: list[Edition]
    reasons: dict[str, list[str]]


def label(track):
    return " · ".join(str(s) for s in (track.language, track.codec, track.title) if s) or str(track.stream_index)


async def editions(db: AsyncSession, item: int):
    return list(
        await db.scalars(
            select(MediaFile)
            .join(MediaItemFile)
            .where(MediaItemFile.item_id == item, visible_media_filter())
            .order_by(MediaFile.id)
        )
    )


def visible():
    return (
        select(Issue)
        .join(MediaItem, MediaItem.id == Issue.item_id)
        .where(
            visible_item_filter(),
            Issue.private.is_(False),
            select(MediaItemFile.item_id)
            .join(MediaFile)
            .where(
                MediaItemFile.item_id == Issue.item_id,
                MediaItemFile.media_file_id == Issue.file_id,
                visible_media_filter(),
            )
            .exists(),
        )
    )


def project(i: Issue, reports: list[Report]):
    current = [r for r in reports if not r.corrected and r.generation == i.generation]
    return PublicIssue(
        generation=i.generation,
        id=i.id,
        title=i.title,
        item_id=i.item_id,
        file_id=i.file_id,
        category=i.category,
        reason=i.reason,
        status=i.status,
        track=i.track,
        label=i.label,
        count=len({r.user_id for r in current if r.user_id}),
        updated=stamp(i.updated),
        expires=stamp(i.obsolete_at + GRACE if i.obsolete_at else None),
        comments=[
            r.comment
            for r in reports
            if r.comment
            and not r.hidden
            and not r.corrected
            and (r.generation == i.generation or i.status == "obsolete")
        ],
        position=next((r.position for r in current if r.position is not None), None),
        reply=i.reply,
    )


async def grouped(db: AsyncSession, issues):
    groups = defaultdict(list)
    if issues:
        for report in await db.scalars(
            select(Report)
            .options(defer(Report.diagnostic))
            .where(Report.issue_id.in_([i.id for i in issues]))
            .order_by(Report.id)
        ):
            groups[report.issue_id].append(report)
    return groups


@router.get("/items/{item_id}/issues")
async def item_issues(item_id: int, user: Viewer, db: DB) -> IssuePage:
    item = await require_item(db, item_id)
    scope = MediaItem.id == item.id
    if item.kind == "series":
        scope = or_(scope, MediaItem.series_id == item.id)
    if item.kind == "season":
        scope = or_(scope, MediaItem.parent_id == item.id)
    issues = list(
        await db.scalars(
            visible()
            .where(scope, Issue.status.in_(ACTIVE), or_(Issue.obsolete_at.is_(None), Issue.obsolete_at > now() - GRACE))
            .order_by(Issue.updated.desc())
        )
    )
    groups = await grouped(db, issues)
    files = await editions(db, item.id) if item.kind in ("episode", "movie") else []
    tracks = defaultdict(lambda: defaultdict(dict))
    if files:
        for k, model in TRACKS.items():
            for track in await db.scalars(select(model).where(model.media_file_id.in_([f.id for f in files]))):
                tracks[track.media_file_id][k][track.stream_index] = label(track)
    return IssuePage(
        issues=[project(i, groups[i.id]) for i in issues],
        editions=[
            Edition(
                id=f.id,
                label=f"#{f.id} · {f.height or '?'}p · {f.codec or '?'} · {f.file_size / 1e6:.0f} MB",
                tracks=dict(tracks[f.id]),
            )
            for f in files
        ],
        reasons={k: [*v, "other"] for k, v in REASONS.items()},
    )


@router.get("/users/me/issues")
async def personal(user: Viewer, db: DB) -> list[PublicIssue]:
    rows = list(
        await db.scalars(
            visible()
            .where(Issue.id.in_(select(Report.issue_id).where(Report.user_id == user.id)))
            .order_by(Issue.updated.desc())
        )
    )
    reports = await grouped(db, rows)
    return [project(i, reports[i.id]) for i in rows]


async def submit(db: AsyncSession, user: User, i: Issue, b: Feedback, file: MediaFile | None, action: str):
    if not b.corrected and b.track is not None and i.category in TRACKS:
        model = TRACKS[i.category]
        track = await db.scalar(select(model).where(model.media_file_id == i.file_id, model.stream_index == b.track))
        if not track:
            raise HTTPException(422, "Unknown track")
        if action == "created" or i.status == "obsolete":
            i.track = b.track
            i.label = label(track)
        elif i.track != b.track:
            raise HTTPException(409, "Different track")
    elif i.status == "obsolete" and not b.corrected:
        i.track = None
        i.label = ""
    # Player errors may embed scoped media URLs. Do not retain URL parameters or credentials.
    error = re.sub(r"(?i)(https?://|/api/|bearer\s+|(?:token|api_key)=)\S+", "[redacted]", b.error)
    diagnostic: dict[str, Any] = {"device": b.device, "error": error, "version": i.version, "track": i.label}
    if file:
        diagnostic.update(duration=file.duration, width=file.width, height=file.height, bitrate=file.bitrate)
    if b.session_id:
        playback = await db.get(PlaybackSession, b.session_id)
        if (
            not playback
            or playback.user_id != user.id
            or playback.device_session_id != db.info.get("sid")
            or playback.media_file_id != i.file_id
            or playback.item_id not in (None, i.item_id)
        ):
            raise HTTPException(404, "Unknown playback")
        diagnostic.update(method=playback.play_method, transcoding=playback.transcoding_type)
        for key, model in TRACKS.items():
            index = getattr(playback, ("subtitle" if key == "subtitles" else key) + "_stream_index")
            if index is not None:
                selected = await db.scalar(
                    select(model).where(model.media_file_id == i.file_id, model.stream_index == index)
                )
                diagnostic[key] = {"index": index, "label": label(selected) if selected else None}
    if i.status == "obsolete" and not b.corrected:
        i.status = "open"
        i.reply = ""
        i.obsolete_at = None
        action = "reopened"
    record(db, i, action, user.id)
    if not b.corrected:
        i.attention = i.updated
    db.add(
        Report(
            issue_id=i.id,
            user_id=user.id,
            generation=i.generation,
            created=i.updated,
            comment=b.comment.strip(),
            position=b.position,
            corrected=b.corrected,
            diagnostic=diagnostic,
        )
    )
    await commit(db)
    return i.id


@router.post("/issues")
async def create_issue(b: NewIssue, user: Viewer, db: DB) -> int:
    if (
        b.corrected
        or (b.track is not None and b.category not in TRACKS)
        or b.category not in REASONS
        or b.reason not in [*REASONS[b.category], "other"]
        or (b.reason == "other" and not b.comment.strip())
    ):
        raise HTTPException(422, "Invalid reason")
    # Take the SQLite write lock before reading the edition and testing for duplicates.
    await db.execute(update(Issue).where(Issue.id == -1).values(updated=Issue.updated))
    item = await require_item(db, b.item_id)
    files = await editions(db, item.id)
    file = next((f for f in files if f.id == b.file_id), None)
    if item.kind not in ("movie", "episode") or not file:
        raise HTTPException(422, "Select a movie or episode and edition")
    title = item.title
    if item.kind == "episode":
        series = await db.get(MediaItem, item.series_id) if item.series_id else None
        title = (
            f"{series.title if series else ''} S{item.season_number or 0:02}E{item.episode_number or 0:02} · {title}"
        )
    instant = now()
    i = Issue(
        item_id=item.id,
        file_id=file.id,
        title=title,
        priority="high" if b.category == "content" or b.reason == "failed" else "normal",
        category=b.category,
        reason=b.reason,
        created=instant,
        updated=instant,
        attention=instant,
        label="",
        version=dict(version(file), alternates=sorted(f.id for f in files if f != file)),
    )
    if not b.distinct:
        match = await db.scalar(
            select(Issue.id).where(
                Issue.item_id == item.id,
                Issue.file_id == file.id,
                Issue.private.is_(False),
                Issue.category == b.category,
                Issue.reason == b.reason,
                Issue.track == b.track,
                Issue.status.in_(ACTIVE),
            )
        )
        if match:
            raise HTTPException(409, str(match))
    db.add(i)
    await db.flush()
    return await submit(db, user, i, b, file, "created")


@router.post("/issues/{issue_id}/verify")
@router.post("/issues/{issue_id}/confirm")
async def respond(issue_id: int, b: Feedback, user: Viewer, db: DB) -> int:
    # Serialize concurrent confirmations before testing the cooldown on SQLite.
    await db.execute(update(Issue).where(Issue.id == issue_id).values(updated=Issue.updated))
    i = await db.scalar(visible().where(Issue.id == issue_id, Issue.status.in_(ACTIVE)))
    if not i:
        raise HTTPException(404)
    if (i.obsolete_at and i.obsolete_at + GRACE <= now()) or (b.corrected and i.status != "obsolete"):
        raise HTTPException(409)
    if i.file_id != b.file_id or (b.generation is not None and b.generation != i.generation):
        raise HTTPException(409)
    file = await db.get(MediaFile, i.file_id) if i.file_id else None
    if not file or (i.category != "metadata" and changed(i.version, file)):
        raise HTTPException(409)
    last = await db.scalar(
        select(Report.id).where(
            Report.issue_id == i.id,
            Report.generation == i.generation,
            Report.user_id == user.id,
            Report.corrected == b.corrected,
            Report.created > now() - timedelta(days=1),
        )
    )
    if last:
        raise HTTPException(429, "Already reported")
    return await submit(db, user, i, b, file, "corrected" if b.corrected else "confirmed")


class Account(BaseModel):
    id: int
    username: str
    admin: bool


@router.get("/dashboard/community/accounts")
async def accounts(user: Admin, db: DB) -> list[Account]:
    return [
        Account(id=u.id, username=u.username, admin=u.is_admin)
        for u in await db.scalars(select(User).where(User.is_active).order_by(User.username))
    ]


class InboxRow(PublicIssue):
    unread: bool
    priority: str
    private: bool
    ambiguous: bool
    assignee: int | None
    library: int | None
    created: int | None


class Inbox(BaseModel):
    rows: list[InboxRow]
    unread: int
    totals: dict[str, int]


@router.get("/dashboard/issues")
async def inbox(
    user: Admin,
    db: DB,
    search: str = "",
    status: str = "",
    category: str = "",
    priority: str = "",
    library: int = 0,
    assignee: int = 0,
    sort: Literal["recent", "old", "count"] = "recent",
    skip: int = 0,
    limit: int = 50,
) -> Inbox:
    unseen = (
        ~select(Seen.issue_id)
        .where(Seen.issue_id == Issue.id, Seen.user_id == user.id, Seen.seen >= Issue.attention)
        .exists()
    )
    totals = dict((await db.execute(select(Issue.status, func.count()).group_by(Issue.status))).tuples().all())
    unread = await db.scalar(select(func.count()).select_from(Issue).where(unseen, Issue.status.in_(ACTIVE)))
    q = select(Issue, MediaItem.metadata_library_id, unseen).outerjoin(MediaItem, MediaItem.id == Issue.item_id)
    if search:
        authors = select(Report.issue_id).join(User).where(User.username.icontains(search, autoescape=True))
        q = q.where(or_(Issue.title.icontains(search, autoescape=True), Issue.id.in_(authors)))
    if library:
        q = q.where(MediaItem.metadata_library_id == library)
    if assignee:
        q = q.where(Issue.assignee == assignee)
    if priority:
        q = q.where(Issue.priority == priority)
    if category:
        q = q.where(Issue.category == category)
    if status == "unread":
        q = q.where(unseen, Issue.status.in_(ACTIVE))
    elif status != "all":
        q = q.where(Issue.status == status if status else Issue.status.in_(ACTIVE))
    if sort == "count":
        count = (
            select(func.count(func.distinct(Report.user_id)))
            .where(Report.issue_id == Issue.id, Report.generation == Issue.generation, Report.corrected.is_(False))
            .scalar_subquery()
        )
        q = q.order_by(count.desc())
    rows = (
        await db.execute(
            q
            .order_by(Issue.created if sort == "old" else Issue.updated.desc(), Issue.id)
            .offset(max(0, skip))
            .limit(max(1, min(100, limit)))
        )
    ).all()
    groups = await grouped(db, [i for i, _, _ in rows])
    return Inbox(
        rows=[
            InboxRow(
                **project(i, groups[i.id]).model_dump(),
                unread=bool(new),
                priority=i.priority,
                private=i.private,
                ambiguous=i.ambiguous,
                assignee=i.assignee,
                library=lib,
                created=stamp(i.created),
            )
            for i, lib, new in rows
        ],
        unread=unread or 0,
        totals=totals,
    )


class HistoryEntry(BaseModel):
    created: int
    author: str | None
    report: int | None = None
    generation: int | None = None
    comment: str | None = None
    diagnostic: dict[str, Any] | None = None
    hidden: bool | None = None
    position: float | None = None
    action: str | None = None
    detail: dict[str, Any] | None = None


class IssueDetail(PublicIssue):
    priority: Literal["high", "normal", "low"]
    private: bool
    ambiguous: bool
    assignee: int | None
    version: dict[str, Any]
    attention: int
    history: list[HistoryEntry]


@router.get("/dashboard/issues/{issue_id}", response_model=IssueDetail)
async def detail(issue_id: int, user: Admin, db: DB) -> dict[str, Any]:
    i = await db.get(Issue, issue_id)
    if not i:
        raise HTTPException(404)
    reports = (await db.execute(select(Report, User.username).outerjoin(User).where(Report.issue_id == i.id))).all()
    events = (await db.execute(select(Event, User.username).outerjoin(User).where(Event.issue_id == i.id))).all()
    actions = {e.created: e.action for e, _ in events}
    return dict(
        **project(i, [r for r, _ in reports]).model_dump(),
        priority=i.priority,
        private=i.private,
        ambiguous=i.ambiguous,
        assignee=i.assignee,
        version=i.version,
        attention=stamp(i.attention),
        history=sorted(
            [
                *[
                    {
                        "report": r.id,
                        "generation": r.generation,
                        "author": name,
                        "action": actions.get(r.created, "confirmed"),
                        "comment": r.comment,
                        "hidden": r.hidden,
                        "diagnostic": r.diagnostic,
                        "position": r.position,
                        "created": stamp(r.created),
                    }
                    for r, name in reports
                ],
                *[
                    {"action": e.action, "author": name, "detail": e.detail, "created": stamp(e.created)}
                    for e, name in events
                    if e.action not in {"created", "confirmed", "reopened", "corrected"}
                ],
            ],
            key=lambda e: str(e["created"]),
            reverse=True,
        ),
    )


class Edit(BaseModel):
    status: Literal["working", "resolved", "closed"] | None = None
    priority: Literal["high", "normal", "low"] | None = None
    private: bool | None = None
    assignee: int | None = None
    reply: str | None = Field(default=None, max_length=1500)
    note: str = Field(default="", max_length=1500)
    toggle_report: int | None = None
    read: int | None = None


@router.patch("/dashboard/issues/{issue_id}")
async def edit(issue_id: int, b: Edit, user: Admin, db: DB) -> int:
    await db.execute(update(Issue).where(Issue.id == issue_id).values(updated=Issue.updated))
    i = await db.get(Issue, issue_id)
    if not i:
        raise HTTPException(404)
    if b.read is not None and b.read == stamp(i.attention):
        stmt = insert(Seen).values(issue_id=i.id, user_id=user.id, seen=i.attention)
        await db.execute(stmt.on_conflict_do_update(index_elements=["issue_id", "user_id"], set_={"seen": i.attention}))
    changes = b.model_dump(exclude_unset=True, exclude={"read"})
    if changes.get("note") == "":
        changes.pop("note")
    if changes:
        if b.status:
            if i.status not in ACTIVE or (i.status == "obsolete" and b.status == "working"):
                raise HTTPException(409)
            i.status = b.status
            i.obsolete_at = None
        if b.toggle_report:
            report = await db.get(Report, b.toggle_report)
            if not report or report.issue_id != i.id:
                raise HTTPException(404)
            report.hidden = not report.hidden
        if "assignee" in changes:
            if b.assignee is not None and not await db.scalar(
                select(User.id).where(User.id == b.assignee, User.is_admin, User.is_active)
            ):
                raise HTTPException(422)
            i.assignee = b.assignee
        if b.priority:
            i.priority = b.priority
        if b.private is not None:
            i.private = b.private
        if b.reply is not None:
            i.reply = b.reply
        record(db, i, "edited", user.id, **changes)
    await commit(db)
    return i.id


class Message(BaseModel):
    kind: Literal["info", "maintenance", "urgent"]
    title: str = Field(min_length=1, max_length=150)
    message: str = Field(min_length=1, max_length=3000)
    starts: int
    expires: int | None
    maintenance: int | None
    receipt: bool
    reminder: bool


class Publish(Message):
    archived: bool
    recipients: list[int]


class AnnouncementView(Message):
    id: int
    revision: int
    seen: bool


class ManagerNotice(Publish):
    id: int
    revision: int
    seen_by: dict[int, int | None]
    targeted: bool


def message(n: Notice):
    return {
        "id": n.id,
        "kind": n.kind,
        "title": n.title,
        "message": n.message,
        "starts": stamp(n.starts),
        "expires": stamp(n.expires),
        "maintenance": stamp(n.maintenance),
        "receipt": n.receipt,
        "reminder": n.reminder,
        "revision": n.revision,
    }


def active(user: int):
    t = now()
    return select(Notice).where(
        Notice.archived.is_(False),
        Notice.starts <= t,
        or_(Notice.expires.is_(None), Notice.expires > t),
        or_(
            Notice.targeted.is_(False),
            Notice.id.in_(select(Recipient.announcement_id).where(Recipient.user_id == user)),
        ),
    )


@router.get("/announcements")
async def announcements(user: Viewer, db: DB) -> list[AnnouncementView]:
    seen = (
        select(Receipt.user_id)
        .where(Receipt.user_id == user.id, Receipt.announcement_id == Notice.id, Receipt.revision == Notice.revision)
        .exists()
    )
    return [
        AnnouncementView(**message(n), seen=bool(read))
        for n, read in await db.execute(
            active(user.id).add_columns(seen).order_by(Notice.kind.desc(), Notice.starts.desc())
        )
    ]


@router.put("/announcements/{notice_id}/receipt")
async def acknowledge(notice_id: int, revision: int, user: Viewer, db: DB) -> bool:
    if not await db.scalar(active(user.id).where(Notice.id == notice_id, Notice.revision == revision)):
        raise HTTPException(404)
    await db.execute(
        insert(Receipt)
        .values(announcement_id=notice_id, user_id=user.id, revision=revision, seen=now())
        .on_conflict_do_nothing()
    )
    await commit(db)
    return True


@router.get("/dashboard/announcements")
async def messages(user: Admin, db: DB) -> list[ManagerNotice]:
    targets = defaultdict(list)
    reads = defaultdict(dict)
    for r in await db.scalars(select(Recipient)):
        targets[r.announcement_id].append(r.user_id)
    for read in await db.scalars(select(Receipt)):
        reads[read.announcement_id, read.revision][read.user_id] = stamp(read.seen)
    return [
        ManagerNotice(
            **message(n),
            archived=n.archived,
            recipients=targets[n.id],
            seen_by=reads[n.id, n.revision],
            targeted=n.targeted,
        )
        for n in await db.scalars(select(Notice).order_by(Notice.starts.desc()))
    ]


def date(value: int | None):
    if value is None:
        return None
    if not 0 <= value < 253402300800000:
        raise HTTPException(422)
    return datetime(1970, 1, 1) + timedelta(milliseconds=value)


@router.post("/dashboard/announcements")
async def publish(b: Publish, user: Admin, db: DB, notice_id: int | None = None) -> int:
    if (
        (b.maintenance is not None and b.kind != "maintenance")
        or (b.expires is not None and b.expires <= b.starts)
        or (
            b.kind == "maintenance"
            and (not b.maintenance or b.maintenance < b.starts or (b.expires and b.expires < b.maintenance))
        )
        or not b.title.strip()
        or not b.message.strip()
    ):
        raise HTTPException(422)
    ids = set(b.recipients)
    if ids != set(await db.scalars(select(User.id).where(User.id.in_(ids)))):
        raise HTTPException(422)
    if notice_id is not None:
        await db.execute(update(Notice).where(Notice.id == notice_id).values(revision=Notice.revision))
        n = await db.get(Notice, notice_id)
        if not n:
            raise HTTPException(404)
        if (
            n.targeted
            and not ids
            and not await db.scalar(select(Recipient.user_id).where(Recipient.announcement_id == n.id))
        ):
            raise HTTPException(409)
        if (n.title, n.message, n.kind, stamp(n.maintenance), n.receipt) != (
            b.title,
            b.message,
            b.kind,
            b.maintenance,
            b.receipt,
        ):
            n.revision += 1
        await db.execute(delete(Recipient).where(Recipient.announcement_id == n.id))
    else:
        n = Notice()
        db.add(n)
    for field in ("kind", "title", "message", "receipt", "reminder", "archived"):
        setattr(n, field, getattr(b, field))
    n.starts = date(b.starts) or now()
    n.expires = date(b.expires)
    n.maintenance = date(b.maintenance)
    n.targeted = bool(ids)
    await db.flush()
    db.add_all(Recipient(user_id=uid, announcement_id=n.id) for uid in ids)
    await commit(db)
    return n.id


class ReportTarget(BaseModel):
    id: int
    title: str


@router.get("/items/{item_id}/report-targets")
async def report_targets(item_id: int, user: Viewer, db: DB, skip: int = 0) -> list[ReportTarget]:
    parent = await require_item(db, item_id)
    if parent.kind not in ("series", "season"):
        return []
    scope = MediaItem.series_id if parent.kind == "series" else MediaItem.parent_id
    linked = (
        select(MediaItemFile.item_id)
        .join(MediaFile)
        .where(MediaItemFile.item_id == MediaItem.id, visible_media_filter())
        .exists()
    )
    rows = await db.execute(
        select(MediaItem.id, MediaItem.season_number, MediaItem.episode_number, MediaItem.title)
        .where(scope == item_id, MediaItem.kind == "episode", visible_item_filter(), linked)
        .order_by(MediaItem.season_number, MediaItem.episode_number, MediaItem.id)
        .offset(max(0, skip))
        .limit(51)
    )
    return [
        ReportTarget(id=key, title=f"S{season or 0:02}E{number or 0:02} · {title}")
        for key, season, number, title in rows
    ]
