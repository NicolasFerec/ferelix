"""Per-file analysis cache and local skip settings."""

from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy import JSON, ForeignKey, Index
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base

type SegmentKind = Literal["intro", "credits"]
KINDS: tuple[SegmentKind, ...] = ("intro", "credits")

type Mode = Literal["ask", "auto", "off"]


class SkipPreferences(BaseModel):
    intro: Mode = "ask"
    credits: Mode = "ask"


class MediaSegment(BaseModel):
    kind: Literal["intro", "credits"]
    start_ms: int
    end_ms: int
    automatic: bool = False


class AnalysisConfig(BaseModel):
    enabled: bool = True
    paused_kinds: list[SegmentKind] = Field(default_factory=list)
    paused: bool = False
    intros: bool = True
    credits: bool = True
    libraries: list[int] = Field(default_factory=list)
    acceleration: Literal["auto", "cpu"] = "auto"
    workers: int = Field(default=1, ge=1, le=4)
    start: int = Field(default=0, ge=0, le=23)
    end: int = Field(default=0, ge=0, le=23)


class DetectionSettings(Base):
    __tablename__ = "detection_settings"
    id: Mapped[int] = mapped_column(primary_key=True)
    config: Mapped[dict[str, Any]] = mapped_column(JSON)
    activated: Mapped[float]
    expedite: Mapped[bool] = mapped_column(default=False)
    expedite_kind: Mapped[str | None]
    generation: Mapped[int] = mapped_column(default=0)


class SkipProfile(Base):
    __tablename__ = "skip_profile"
    user_id: Mapped[int] = mapped_column(ForeignKey("user.id", ondelete="CASCADE"), primary_key=True)
    preferences: Mapped[dict[str, str]] = mapped_column(JSON)


class Analysis(Base):
    __tablename__ = "segment_analysis"
    file_id: Mapped[int] = mapped_column(ForeignKey("mediafile.id", ondelete="CASCADE"), primary_key=True)
    kind: Mapped[str] = mapped_column(primary_key=True)
    version: Mapped[str]
    season: Mapped[str] = mapped_column(index=True)
    episode: Mapped[int]
    state: Mapped[str] = mapped_column(index=True, default="pending")
    priority: Mapped[int]
    rank: Mapped[int] = mapped_column(default=0)
    __table_args__ = (Index("ix_segment_queue", "state", "kind", "priority", "season", "rank", "episode", "file_id"),)
    check_chapter: Mapped[bool] = mapped_column(default=False, server_default="0")
    recovery_only: Mapped[bool] = mapped_column(default=False, server_default="0")
    fingerprint: Mapped[bytes | None]
    segments: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    error: Mapped[str | None]
    elapsed: Mapped[float] = mapped_column(default=0)
    device: Mapped[str] = mapped_column(default="")
