"""LibraryPath model and schema."""

from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base

if TYPE_CHECKING:
    from .recommendation_row import RecommendationRow


RefreshDays = Literal[-1, 0, 1, 7, 30, 90]
LibraryIcon = Literal["movie", "tv_show", "star", "music", "users", "folder", "globe", "heart"]


class LibraryFolder(Base):
    __tablename__ = "library_folder"

    path: Mapped[str] = mapped_column(String, primary_key=True)
    library_id: Mapped[int] = mapped_column(ForeignKey("library.id", ondelete="CASCADE"), index=True)
    position: Mapped[int] = mapped_column(Integer)


class Library(Base):
    """Configured folders to scan for media files."""

    __tablename__ = "library"

    id: Mapped[int] = mapped_column(primary_key=True)
    position: Mapped[int | None] = mapped_column(Integer)
    name: Mapped[str] = mapped_column(String, nullable=False)
    path: Mapped[str] = mapped_column(String, index=True, unique=True)
    library_type: Mapped[str] = mapped_column(String, default="movie")
    icon: Mapped[str | None]
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    detect_intros: Mapped[bool | None]
    detect_credits: Mapped[bool | None]
    watch_enabled: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1")
    metadata_locale: Mapped[str] = mapped_column(String, default="fr-FR", server_default="fr-FR")
    metadata_refresh_days: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    metadata_export_nfo: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=func.now())

    last_scan_at: Mapped[datetime | None] = mapped_column(DateTime)
    folders: Mapped[list[LibraryFolder]] = relationship(
        order_by=LibraryFolder.position, lazy="selectin", cascade="all, delete-orphan"
    )

    def __init__(self, **kwargs):
        kwargs.setdefault("folders", [])
        super().__init__(**kwargs)

    @property
    def paths(self) -> list[str]:
        return [self.path, *(folder.path for folder in self.folders)]

    def root_for(self, file: Path) -> Path:
        return next((Path(p) for p in self.paths if file.is_relative_to(p)), Path(self.path))

    # Relationship
    recommendation_rows: Mapped[list[RecommendationRow]] = relationship(
        "RecommendationRow", back_populates="library", cascade="all, delete-orphan"
    )


class LibrarySchema(BaseModel):
    """Schema for Library API responses."""

    model_config = ConfigDict(from_attributes=True)

    id: int | None = None
    name: str
    path: str
    paths: list[str]
    library_type: str = "movie"
    icon: LibraryIcon | None = None
    enabled: bool = True
    detect_intros: bool | None = None
    detect_credits: bool | None = None
    watch_enabled: bool = True
    metadata_locale: str = "fr-FR"
    metadata_refresh_days: RefreshDays = 0
    metadata_export_nfo: bool = False
    created_at: datetime
    last_scan_at: datetime | None = None


class LibraryCreate(BaseModel):
    """Schema for creating a library."""

    name: str
    path: str | None = None
    paths: list[str] | None = Field(default=None, min_length=1)
    library_type: str = "movie"
    icon: LibraryIcon | None = None
    enabled: bool = True
    detect_intros: bool | None = None
    detect_credits: bool | None = None
    watch_enabled: bool = True
    metadata_locale: str = Field(default="fr-FR", pattern=r"^[a-z]{2,3}(?:-[A-Z]{2})?$")
    metadata_refresh_days: RefreshDays = 0
    metadata_export_nfo: bool = False


class LibraryUpdate(BaseModel):
    """Schema for updating a library."""

    name: str | None = None
    path: str | None = None
    paths: list[str] | None = Field(default=None, min_length=1)
    library_type: str | None = None
    icon: LibraryIcon | None = None
    enabled: bool | None = None
    detect_intros: bool | None = None
    detect_credits: bool | None = None
    watch_enabled: bool | None = None
    metadata_locale: str | None = Field(default=None, pattern=r"^[a-z]{2,3}(?:-[A-Z]{2})?$")
    metadata_refresh_days: RefreshDays | None = None
    metadata_export_nfo: bool | None = None
