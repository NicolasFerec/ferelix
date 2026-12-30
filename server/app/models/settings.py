"""Settings model and schemas for application configuration."""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import JSON, Boolean, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.services.scan_workers import automatic_workers

from .base import Base


class GpuRule(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool = True
    priority: int = Field(default=0, ge=-10, le=10)
    sessions: int = Field(default=0, ge=0, le=128)


class GpuPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid")
    strategy: Literal["balanced", "performance", "energy"] = "balanced"
    order: list[str] = Field(default_factory=list, max_length=128)
    devices: dict[str, GpuRule] = Field(default_factory=dict, max_length=128)


PreloadMode = Literal["off", "read", "transcode"]


class Settings(Base):
    """Application settings (singleton pattern - only one record)."""

    __tablename__ = "settings"
    remote_access: Mapped[dict[str, Any] | None] = mapped_column(JSON)

    id: Mapped[int] = mapped_column(primary_key=True, default=1)
    scan_workers: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    # Library scanner settings
    library_watch_enabled: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1")
    library_scan_interval_minutes: Mapped[int] = mapped_column(Integer, default=120)  # Default: 2 hours
    # Cleanup job settings
    cleanup_schedule_hour: Mapped[int] = mapped_column(Integer, default=3)  # Default: 3 AM
    cleanup_schedule_minute: Mapped[int] = mapped_column(Integer, default=0)
    cleanup_grace_period_days: Mapped[int] = mapped_column(Integer, default=30)
    # Hardware transcoding settings
    gpu_policy: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, server_default="{}")
    hardware_transcoding_device: Mapped[str] = mapped_column(String, default="auto")
    watched_threshold_percent: Mapped[int] = mapped_column(Integer, default=90, server_default="90")
    playback_preload: Mapped[str] = mapped_column(String, default="transcode", server_default="transcode")
    next_up_retention_days: Mapped[int] = mapped_column(Integer, default=90, server_default="90")


class SettingsSchema(BaseModel):
    """Schema for Settings API responses."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    scan_workers: int = 0
    automatic_scan_workers: int = Field(default_factory=automatic_workers)
    library_watch_enabled: bool = True
    library_scan_interval_minutes: int
    cleanup_schedule_hour: int
    cleanup_schedule_minute: int
    cleanup_grace_period_days: int
    gpu_policy: GpuPolicy = Field(default_factory=GpuPolicy)
    hardware_transcoding_device: str
    watched_threshold_percent: int = 90
    playback_preload: PreloadMode = "transcode"
    next_up_retention_days: int = 90


class SettingsUpdate(BaseModel):
    """Schema for updating settings."""

    scan_workers: int | None = Field(default=None, ge=0, le=8)
    library_watch_enabled: bool | None = None
    library_scan_interval_minutes: int | None = None
    cleanup_schedule_hour: int | None = None
    cleanup_schedule_minute: int | None = None
    cleanup_grace_period_days: int | None = None
    gpu_policy: GpuPolicy | None = None
    hardware_transcoding_device: str | None = None
    watched_threshold_percent: int | None = Field(default=None, ge=1, le=100)
    playback_preload: PreloadMode | None = None
    next_up_retention_days: int | None = Field(default=None, ge=0, le=36500)
