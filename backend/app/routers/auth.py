from typing import Annotated

import jwt
from fastapi import APIRouter, Body, Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.config import settings
from app.dependencies import CurrentUser, DatabaseSession, oauth2_scheme
from app.models import Role, User
from app.schemas.auth import (
    LogoutRequest,
    RefreshRequest,
    RegistrationRequest,
    TokenResponse,
)
from app.schemas.common import Message
from app.schemas.users import UserRead
from app.services.auth_service import (
    create_access_token,
    create_refresh_token,
    decode_access_token,
    decode_refresh_token,
    hash_password,
    revoke_token,
    verify_password,
)
from app.services.normalization_service import resolve_department_id
from app.services.rate_limiter import enforce_rate_limit


router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post("/register", response_model=UserRead, status_code=status.HTTP_201_CREATED)
def register(
    request: Request, payload: RegistrationRequest, db: DatabaseSession
) -> User:
    """Public registration creates REPORTER accounts only."""
    enforce_rate_limit(
        request, "auth_register", limit=settings.auth_rate_limit_register_per_minute
    )
    email = payload.email.lower()
    if db.scalar(select(User).where(func.lower(User.email) == email)):
        raise HTTPException(
            status_code=409, detail="An account with this email already exists."
        )
    dept_id = resolve_department_id(db, department_name=payload.department)
    user = User(
        name=payload.name.strip(),
        email=email,
        password_hash=hash_password(payload.password),
        role=Role.REPORTER,
        department_id=dept_id,
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409, detail="An account with this email already exists."
        ) from None
    db.refresh(user)
    return user


@router.post("/login", response_model=TokenResponse)
def login(
    request: Request,
    form: Annotated[OAuth2PasswordRequestForm, Depends()],
    db: DatabaseSession,
) -> TokenResponse:
    enforce_rate_limit(
        request, "auth_login", limit=settings.auth_rate_limit_login_per_minute
    )
    user = db.scalar(
        select(User).where(func.lower(User.email) == form.username.lower())
    )
    if user is None or not verify_password(form.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    access_token = create_access_token(str(user.user_id), user.role.value)
    refresh_token = create_refresh_token(str(user.user_id), user.role.value)
    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        user=UserRead.model_validate(user),
    )


@router.post("/refresh", response_model=TokenResponse)
def refresh_session(
    request: Request, payload: RefreshRequest, db: DatabaseSession
) -> TokenResponse:
    enforce_rate_limit(
        request, "auth_refresh", limit=settings.auth_rate_limit_login_per_minute
    )
    credentials_error = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or expired refresh token.",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        claims = decode_refresh_token(payload.refresh_token)
        user_id = int(claims.get("sub", ""))
    except (jwt.InvalidTokenError, TypeError, ValueError):
        raise credentials_error from None

    user = db.scalar(select(User).where(User.user_id == user_id))
    if user is None:
        raise credentials_error

    # Rotate refresh token: revoke the used refresh token before issuing a new pair.
    revoke_token(str(claims.get("jti", "")), claims.get("exp"))
    access_token = create_access_token(str(user.user_id), user.role.value)
    refresh_token = create_refresh_token(str(user.user_id), user.role.value)
    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        user=UserRead.model_validate(user),
    )


@router.post("/logout", response_model=Message)
def logout(
    _current_user: CurrentUser,
    token: Annotated[str, Depends(oauth2_scheme)],
    payload: LogoutRequest | None = Body(default=None),
) -> Message:
    try:
        access_claims = decode_access_token(token)
        revoke_token(str(access_claims.get("jti", "")), access_claims.get("exp"))
    except jwt.InvalidTokenError:
        pass

    if payload and payload.refresh_token:
        try:
            refresh_claims = decode_refresh_token(payload.refresh_token)
            revoke_token(
                str(refresh_claims.get("jti", "")), refresh_claims.get("exp")
            )
        except jwt.InvalidTokenError:
            pass

    return Message(message="Logged out successfully.")


@router.get("/me", response_model=UserRead)
def read_current_user(current_user: CurrentUser) -> User:
    return current_user
