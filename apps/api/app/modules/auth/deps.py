import uuid
from collections.abc import Callable
from dataclasses import dataclass

import jwt
from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.errors import ForbiddenError, UnauthorizedError
from app.core.security import decode_access_token
from app.modules.auth.models import User
from app.modules.auth.service import AuthService

ACCESS_COOKIE_NAME = "access_token"
REFRESH_COOKIE_NAME = "refresh_token"


def get_current_user(request: Request, db: Session = Depends(get_db)) -> User:
    """Extract and validate the JWT access token from the HttpOnly cookie."""
    token = request.cookies.get(ACCESS_COOKIE_NAME)
    if not token:
        raise UnauthorizedError("Not authenticated")

    try:
        payload = decode_access_token(token)
        user_id = uuid.UUID(str(payload["sub"]))
    except (jwt.PyJWTError, KeyError, ValueError) as exc:
        raise UnauthorizedError("Invalid or expired token") from exc

    return AuthService(db).get_active_user(user_id)


def get_optional_current_user(request: Request, db: Session = Depends(get_db)) -> User | None:
    """Return the current active user if a valid access_token cookie is present, else None."""
    token = request.cookies.get(ACCESS_COOKIE_NAME)
    if not token:
        return None
    try:
        payload = decode_access_token(token)
        user_id = uuid.UUID(str(payload["sub"]))
        return AuthService(db).get_active_user(user_id)
    except (jwt.PyJWTError, KeyError, ValueError, UnauthorizedError):
        return None


def get_current_user_id(current_user: User = Depends(get_current_user)) -> uuid.UUID:
    return current_user.id


def get_optional_user_id(
    current_user: User | None = Depends(get_optional_current_user),
) -> uuid.UUID | None:
    return current_user.id if current_user else None


@dataclass(frozen=True)
class AuthPrincipal:
    id: uuid.UUID
    email: str
    role: str


def get_current_principal(current_user: User = Depends(get_current_user)) -> AuthPrincipal:
    return AuthPrincipal(id=current_user.id, email=current_user.email, role=current_user.role)


def require_role(*roles: str) -> Callable[[User], User]:
    """Dependency factory that enforces user role membership (e.g. require_role('admin'))."""

    def _role_guard(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role not in roles:
            raise ForbiddenError("Insufficient permissions")
        return current_user

    return _role_guard
