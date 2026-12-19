"""Issue history survives purges of files, items and accounts."""

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base


def account():
    return mapped_column(ForeignKey("user.id", ondelete="SET NULL"), index=True)


class MediaIssue(Base):
    __tablename__ = "media_issue"
    id: Mapped[int] = mapped_column(primary_key=True)
    item_id: Mapped[int | None] = mapped_column(ForeignKey("media_item.id", ondelete="SET NULL"), index=True)
    file_id: Mapped[int | None] = mapped_column(ForeignKey("mediafile.id", ondelete="SET NULL"), index=True)
    title: Mapped[str]
    version: Mapped[dict[str, Any]] = mapped_column(JSON)
    generation: Mapped[int] = mapped_column(default=1)
    category: Mapped[str]
    reason: Mapped[str]
    track: Mapped[int | None]
    label: Mapped[str]
    status: Mapped[str] = mapped_column(default="open", index=True)
    priority: Mapped[str]
    private: Mapped[bool] = mapped_column(default=False)
    ambiguous: Mapped[bool] = mapped_column(default=False)
    assignee: Mapped[int | None] = account()
    reply: Mapped[str] = mapped_column(default="")
    created: Mapped[datetime]
    updated: Mapped[datetime] = mapped_column(index=True)
    attention: Mapped[datetime]
    obsolete_at: Mapped[datetime | None]


class MediaIssueReport(Base):
    __tablename__ = "media_issue_report"
    id: Mapped[int] = mapped_column(primary_key=True)
    issue_id: Mapped[int] = mapped_column(ForeignKey("media_issue.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int | None] = account()
    generation: Mapped[int]
    created: Mapped[datetime]
    comment: Mapped[str]
    hidden: Mapped[bool] = mapped_column(default=False)
    corrected: Mapped[bool] = mapped_column(default=False)
    position: Mapped[float | None]
    diagnostic: Mapped[dict[str, Any]] = mapped_column(JSON)


class MediaIssueEvent(Base):
    __tablename__ = "media_issue_event"
    id: Mapped[int] = mapped_column(primary_key=True)
    issue_id: Mapped[int] = mapped_column(ForeignKey("media_issue.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int | None] = account()
    created: Mapped[datetime]
    action: Mapped[str]
    detail: Mapped[dict[str, Any]] = mapped_column(JSON)


class MediaIssueRead(Base):
    __tablename__ = "media_issue_read"
    issue_id: Mapped[int] = mapped_column(ForeignKey("media_issue.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("user.id", ondelete="CASCADE"), primary_key=True)
    seen: Mapped[datetime]


class Announcement(Base):
    __tablename__ = "announcement"
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str]
    title: Mapped[str]
    message: Mapped[str]
    starts: Mapped[datetime]
    expires: Mapped[datetime | None]
    maintenance: Mapped[datetime | None]
    receipt: Mapped[bool]
    reminder: Mapped[bool]
    archived: Mapped[bool]
    targeted: Mapped[bool]
    revision: Mapped[int] = mapped_column(default=1)


class AnnouncementRecipient(Base):
    __tablename__ = "announcement_recipient"
    announcement_id: Mapped[int] = mapped_column(ForeignKey("announcement.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("user.id", ondelete="CASCADE"), primary_key=True)


class AnnouncementReceipt(Base):
    __tablename__ = "announcement_receipt"
    announcement_id: Mapped[int] = mapped_column(ForeignKey("announcement.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("user.id", ondelete="CASCADE"), primary_key=True)
    revision: Mapped[int] = mapped_column(primary_key=True)
    seen: Mapped[datetime]
