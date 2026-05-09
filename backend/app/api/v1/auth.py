"""
Authentication endpoints:
  POST /auth/register
  POST /auth/login
  POST /auth/refresh
  DELETE /auth/logout
  GET  /auth/me
  PATCH /auth/me
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Cookie, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import (
    create_access_token,
    create_refresh_token,
    get_current_user,
    get_password_hash,
    hash_token,
    verify_password,
    verify_token,
)
from app.models.user import RefreshToken, User
from app.schemas.user import (
    LoginRequest,
    Token,
    TokenWithUser,
    UserCreate,
    UserRead,
    UserUpdate,
)

router = APIRouter(prefix="/auth", tags=["auth"])

_REFRESH_COOKIE_NAME = "refresh_token"
_COOKIE_MAX_AGE = 30 * 24 * 60 * 60  # 30 days in seconds


def _set_refresh_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        key=_REFRESH_COOKIE_NAME,
        value=token,
        httponly=True,
        secure=False,   # Set True in production (HTTPS)
        samesite="lax",
        max_age=_COOKIE_MAX_AGE,
        path="/api/v1/auth",
    )


def _clear_refresh_cookie(response: Response) -> None:
    response.delete_cookie(
        key=_REFRESH_COOKIE_NAME,
        path="/api/v1/auth",
    )


# ── Register ───────────────────────────────────────────────────────────────────

@router.post(
    "/register",
    response_model=UserRead,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new user account",
)
async def register(
    body: UserCreate,
    db: AsyncSession = Depends(get_db),
) -> UserRead:
    # Check email uniqueness
    existing = await db.execute(select(User).where(User.email == body.email))
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A user with this email already exists",
        )

    user = User(
        id=uuid.uuid4(),
        email=body.email,
        hashed_password=get_password_hash(body.password),
        full_name=body.full_name,
        is_active=True,
        is_verified=False,
    )
    db.add(user)
    await db.flush()
    await db.refresh(user)
    return UserRead.model_validate(user)


# ── Login ──────────────────────────────────────────────────────────────────────

@router.post(
    "/login",
    response_model=TokenWithUser,
    summary="Log in and obtain access + refresh tokens",
)
async def login(
    body: LoginRequest,
    response: Response,
    db: AsyncSession = Depends(get_db),
) -> TokenWithUser:
    # Fetch user
    result = await db.execute(select(User).where(User.email == body.email))
    user: User | None = result.scalar_one_or_none()

    if user is None or not verify_password(body.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is disabled",
        )

    access_token = create_access_token(user.id)
    refresh_token_str = create_refresh_token(user.id)

    # Persist hashed refresh token
    token_hash = hash_token(refresh_token_str)
    payload = verify_token(refresh_token_str, expected_type="refresh")
    expires_at = datetime.fromtimestamp(payload["exp"], tz=timezone.utc)

    db_refresh = RefreshToken(
        id=uuid.uuid4(),
        user_id=user.id,
        token_hash=token_hash,
        expires_at=expires_at,
        revoked=False,
    )
    db.add(db_refresh)
    await db.flush()

    # Set HttpOnly cookie
    _set_refresh_cookie(response, refresh_token_str)

    return TokenWithUser(
        access_token=access_token,
        token_type="bearer",
        user=UserRead.model_validate(user),
    )


# ── Refresh ────────────────────────────────────────────────────────────────────

@router.post(
    "/refresh",
    response_model=Token,
    summary="Exchange a refresh token for a new access token",
)
async def refresh_token(
    response: Response,
    refresh_token: str | None = Cookie(default=None, alias=_REFRESH_COOKIE_NAME),
    db: AsyncSession = Depends(get_db),
) -> Token:
    if not refresh_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token not provided",
        )

    # Validate JWT structure
    payload = verify_token(refresh_token, expected_type="refresh")
    user_id = uuid.UUID(payload["sub"])

    # Look up the stored token hash
    token_hash = hash_token(refresh_token)
    result = await db.execute(
        select(RefreshToken).where(
            RefreshToken.token_hash == token_hash,
            RefreshToken.user_id == user_id,
        )
    )
    db_token: RefreshToken | None = result.scalar_one_or_none()

    if db_token is None or db_token.revoked:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token is invalid or has been revoked",
        )

    now = datetime.now(tz=timezone.utc)
    if db_token.expires_at < now:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token has expired",
        )

    # Rotate: revoke old, issue new
    db_token.revoked = True

    new_refresh = create_refresh_token(user_id)
    new_payload = verify_token(new_refresh, expected_type="refresh")
    new_expires = datetime.fromtimestamp(new_payload["exp"], tz=timezone.utc)

    new_db_token = RefreshToken(
        id=uuid.uuid4(),
        user_id=user_id,
        token_hash=hash_token(new_refresh),
        expires_at=new_expires,
        revoked=False,
    )
    db.add(new_db_token)
    await db.flush()

    _set_refresh_cookie(response, new_refresh)

    return Token(access_token=create_access_token(user_id))


# ── Logout ─────────────────────────────────────────────────────────────────────

@router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    response_model=None,
    response_class=Response,
    summary="Revoke the current refresh token and clear the cookie",
)
async def logout(
    response: Response,
    refresh_token: str | None = Cookie(default=None, alias=_REFRESH_COOKIE_NAME),
    db: AsyncSession = Depends(get_db),
) -> None:
    if refresh_token:
        token_hash = hash_token(refresh_token)
        result = await db.execute(
            select(RefreshToken).where(RefreshToken.token_hash == token_hash)
        )
        db_token = result.scalar_one_or_none()
        if db_token and not db_token.revoked:
            db_token.revoked = True
            await db.flush()

    _clear_refresh_cookie(response)


# ── Current user ───────────────────────────────────────────────────────────────

@router.get(
    "/me",
    response_model=UserRead,
    summary="Return the currently authenticated user",
)
async def get_me(
    current_user: User = Depends(get_current_user),
) -> UserRead:
    return UserRead.model_validate(current_user)


@router.patch(
    "/me",
    response_model=UserRead,
    summary="Update the current user's profile",
)
async def update_me(
    body: UserUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> UserRead:
    if body.full_name is not None:
        current_user.full_name = body.full_name
        current_user.updated_at = datetime.now(tz=timezone.utc)

    await db.flush()
    await db.refresh(current_user)
    return UserRead.model_validate(current_user)
