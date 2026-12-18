"""First-run setup service for admin account creation."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import Field, field_validator
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import async_session_maker, get_session
from app.models import User
from app.services.devices import Installation, TokenResponse, issue_tokens

router = APIRouter(prefix="/api/v1/setup", tags=["setup"])


class AdminSetupRequest(Installation):
    """Request schema for first-run admin setup."""

    device_info: str | None = Field(default=None, max_length=128)

    username: str = Field(min_length=1, max_length=255)
    password: str = Field(min_length=1, max_length=1024)
    language: str = "en"

    @field_validator("username", mode="before")
    @classmethod
    def strip_username(cls, value: str) -> str:
        return value.strip() if isinstance(value, str) else value


async def is_setup_complete() -> bool:
    """Check if initial setup has been completed.

    Returns:
        True if at least one user exists, False otherwise
    """
    async with async_session_maker() as session:
        result = await session.execute(select(User).limit(1))
        user = result.scalar_one_or_none()
        return user is not None


@router.get("/status")
async def get_setup_status() -> dict[str, bool]:
    """Check if initial setup is required.

    Returns:
        Dictionary with setup_complete status
    """
    return {"setup_complete": await is_setup_complete()}


@router.post("/admin", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
async def create_first_admin(
    admin_data: AdminSetupRequest,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> TokenResponse:
    """Create the first admin account (only works if no users exist).

    Args:
        admin_data: Admin account credentials
        session: Database session

    Returns:
        Access token, refresh token, and user info

    Raises:
        HTTPException: If setup already complete or validation fails
    """
    # Serialize first-run account creation across requests and worker processes.
    if session.get_bind().dialect.name == "sqlite":
        await session.execute(text("BEGIN IMMEDIATE"))
    else:
        await session.execute(text("SELECT pg_advisory_xact_lock(761984203)"))
    if await session.scalar(select(User.id).limit(1)) is not None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Setup already complete. Use the admin dashboard to create additional users.",
        )

    # Create first admin user
    admin_user = User(
        username=admin_data.username,
        password=admin_data.password,
        is_admin=True,
        is_active=True,
        language=admin_data.language,
    )

    session.add(admin_user)
    await session.flush()

    return await issue_tokens(admin_user, session, admin_data.device_info, admin_data)
