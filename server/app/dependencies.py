"""FastAPI dependencies for authentication and authorization."""

import re
from datetime import UTC, datetime, timedelta
from typing import Annotated

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from fastapi import Depends, HTTPException, Query, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_session
from app.models import RefreshToken, User
from app.models.refresh_token import DeviceSession
from app.services.auth import verify_token

# HTTP Bearer scheme for JWT tokens
security = HTTPBearer(auto_error=False)


async def migrated_account(session: AsyncSession, user_id: int) -> bool:
    # Old Web access tokens have no session ID. Force their first refresh
    # even if the corresponding installation has since been revoked.
    return (
        await session.scalar(
            select(DeviceSession.id).where(DeviceSession.user_id == user_id, DeviceSession.device_id.is_(None)).limit(1)
        )
        is not None
    )


async def get_current_user(
    session: Annotated[AsyncSession, Depends(get_session)],
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(security)] = None,
    api_key: Annotated[str | None, Query(alias="api_key")] = None,
    *,
    request: Request,
) -> User:
    """Get the current authenticated user from JWT token.

    Supports two authentication methods:
    1. Authorization header: Bearer <token>
    2. Query parameter: ?api_key=<token>

    Args:
        session: Database session
        credentials: HTTP Bearer credentials from header
        api_key: API key from query parameter

    Returns:
        The authenticated user

    Raises:
        HTTPException: If authentication fails
    """
    token = credentials.credentials if credentials else api_key
    return await _authenticate(session, token, request)


async def authenticate_playback_bearer(session: AsyncSession, token: str) -> User:
    # Preserve the restricted scope of the bearer fallback for playback URLs.
    return await _authenticate(session, token, None)


async def authenticate_activity_socket(session: AsyncSession, token: str) -> User:
    return await _authenticate(session, token, None, activity_socket=True)


async def _authenticate(
    session: AsyncSession, token: str | None, request: Request | None, *, activity_socket: bool = False
) -> User:
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )

    if not token:
        raise credentials_exception

    # Verify token
    payload = verify_token(token, token_type="access")
    if payload is None:
        raise credentials_exception

    user_id_str = payload.get("sub")
    if user_id_str is None:
        raise credentials_exception
    user_id = int(user_id_str)

    # Get user from database
    user = await session.get(User, user_id)
    if user is None or payload.get("cv", 0) != user.credentials_version:
        raise credentials_exception

    sid = payload.get("sid")
    session.info.pop("sid", None)
    session.info.pop("viewer", None)
    web_viewer = False
    if sid:
        device = await session.get(DeviceSession, sid)
        if not device or device.user_id != user_id or device.revoked_at or not user.is_active:
            raise credentials_exception
        now = datetime.now(UTC).replace(tzinfo=None)
        if device.last_seen_at < now - timedelta(minutes=5):
            device.last_seen_at = now
            await session.commit()
        session.info["sid"] = sid
        session.info["viewer"] = device.scope == "viewer"
        web_viewer = device.scope == "viewer" and device.device_type == "web"
    elif "tv" not in payload and await migrated_account(session, user_id):
        raise credentials_exception
    if "tv" in payload or session.info.get("viewer"):
        # Only viewer endpoints. Never grant dashboard access via pairing.
        resource = request.url.path.removeprefix("/api/v1/").split("/")[0] if request else ""
        is_logout = request and request.method == "POST" and request.url.path == "/api/v1/auth/logout"
        # Allow viewing data, never account credentials or changes to the account itself.
        viewer_action = request and (
            (request.method == "POST" and re.fullmatch(r"/api/v1/prepare-playback/[0-9]+", request.url.path))
            or (request.method == "DELETE" and request.url.path == "/api/v1/prepare-playback")
            or (request.method == "GET" and request.url.path in {"/api/v1/users/me/issues", "/api/v1/announcements"})
            or (
                request.method == "POST"
                and re.fullmatch(r"/api/v1/issues(/[0-9]+/(confirm|verify))?", request.url.path)
            )
            or (request.method == "PUT" and re.fullmatch(r"/api/v1/announcements/[0-9]+/receipt", request.url.path))
            or (web_viewer and request.method == "GET" and request.url.path == "/api/v1/activity")
            or (request.method in {"GET", "PATCH"} and request.url.path == "/api/v1/users/me/playback")
            or (
                request.method == "PUT"
                and re.fullmatch(r"/api/v1/users/me/followed/(movie|series)/[0-9]+/seen", request.url.path)
            )
            or (
                request.method == "GET"
                and request.url.path
                in {
                    "/api/v1/auth/devices",
                    "/api/v1/users/me/watchlist-page",
                    "/api/v1/users/me/watchlist",
                    "/api/v1/users/me/followed",
                    "/api/v1/profile/activity",
                    "/api/v1/profile/search",
                    "/api/v1/profile/tastes",
                    "/api/v1/profile/skipping",
                    "/api/v1/discovery/search",
                    "/api/v1/discovery/series-status",
                    "/api/v1/users/me/identity",
                    f"/api/v1/users/{user_id}/profile-image",
                }
            )
            or (
                request.method == "GET"
                and re.fullmatch(r"/api/v1/(people|discovery/(movie|series))/[0-9]+", request.url.path)
            )
            or (request.method == "DELETE" and re.fullmatch(r"/api/v1/auth/devices/[0-9a-f]{32}", request.url.path))
            or (request.method == "PUT" and request.url.path in {"/api/v1/profile/tastes", "/api/v1/profile/skipping"})
            or (request.method == "PUT" and re.fullmatch(r"/api/v1/profile/ratings/[0-9]+", request.url.path))
            or (
                request.method in {"PUT", "DELETE"}
                and re.fullmatch(
                    r"/api/v1/users/me/(watchlist/[0-9]+|followed/(movie|series)/[0-9]+)", request.url.path
                )
            )
        )
        if (
            not (activity_socket and web_viewer)
            and not is_logout
            and not viewer_action
            and resource
            not in {
                "items",
                "libraries",
                "homepage",
                "media",
                "media-files",
                "playback-info",
                "start-stream",
                "playback-sessions",
                "hls",
                "stream",
                "subtitle",
            }
        ):
            raise HTTPException(403, "TV credentials are restricted to playback")
        if "tv" in payload and not await session.scalar(
            select(RefreshToken.id).where(
                RefreshToken.user_id == user_id,
                RefreshToken.device_info == payload["tv"],
                RefreshToken.expires_at > datetime.now(UTC),
            )
        ):
            raise credentials_exception
    return user


def get_current_active_user(
    current_user: Annotated[User, Depends(get_current_user)],
) -> User:
    """Get the current active user (must be active).

    Args:
        current_user: The current authenticated user

    Returns:
        The current user if active

    Raises:
        HTTPException: If user is inactive
    """
    if not current_user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Inactive user",
        )
    return current_user


async def get_optional_user(
    session: Annotated[AsyncSession, Depends(get_session)],
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(security)] = None,
    api_key: Annotated[str | None, Query(alias="api_key")] = None,
) -> User | None:
    """Get the current user if authenticated, None otherwise.

    This is useful for endpoints that work with or without authentication.

    Args:
        session: Database session
        credentials: HTTP Bearer credentials from header
        api_key: API key from query parameter

    Returns:
        The authenticated user or None
    """
    # Extract token from header or query parameter
    token = None
    if credentials:
        token = credentials.credentials
    elif api_key:
        token = api_key

    if not token:
        return None

    # Verify token
    payload = verify_token(token, token_type="access")
    if payload is None or "tv" in payload or payload.get("viewer"):
        return None

    user_id_str = payload.get("sub")
    if user_id_str is None:
        return None

    # Get user from database
    if payload.get("sid"):
        device = await session.get(DeviceSession, payload["sid"])
        if not device or device.revoked_at or device.user_id != int(user_id_str) or device.scope != "full":
            return None
    elif await migrated_account(session, int(user_id_str)):
        return None
    user = await session.get(User, int(user_id_str))
    return user if user is not None and payload.get("cv", 0) == user.credentials_version else None


def require_admin(
    current_user: Annotated[User, Depends(get_current_active_user)],
) -> User:
    """Require the current user to be an admin.

    Args:
        current_user: The current active user

    Returns:
        The current user if admin

    Raises:
        HTTPException: If user is not an admin
    """
    if not current_user.is_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin privileges required",
        )
    return current_user


# Global scheduler instance (set during app startup)
_scheduler_instance: AsyncIOScheduler | None = None


def set_scheduler(scheduler: AsyncIOScheduler) -> None:
    """Set the global scheduler instance.

    Called during app startup to make scheduler available to dependencies.

    Args:
        scheduler: The scheduler instance
    """
    global _scheduler_instance
    _scheduler_instance = scheduler


def get_scheduler() -> AsyncIOScheduler:
    """Get the scheduler instance.

    Returns:
        The scheduler instance

    Raises:
        HTTPException: If scheduler is not available
    """
    if _scheduler_instance is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Scheduler not available",
        )
    return _scheduler_instance
