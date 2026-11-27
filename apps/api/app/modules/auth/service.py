import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import ConflictError, UnauthorizedError
from app.core.logging import get_logger
from app.core.security import (
    create_access_token,
    generate_refresh_token,
    hash_password,
    hash_token,
    verify_password,
)
from app.modules.auth.models import User
from app.modules.auth.repo import AuthRepository

logger = get_logger(__name__)


@dataclass(frozen=True)
class AuthTokensResult:
    user: User
    access_token: str
    refresh_token: str


class AuthService:
    """Auth business rules (no HTTP/FastAPI concepts inside this layer)."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.repo = AuthRepository(db)

    def _issue_session_tokens(
        self,
        user: User,
        *,
        family_id: uuid.UUID | None = None,
        user_agent: str | None = None,
        ip_address: str | None = None,
    ) -> tuple[str, str, uuid.UUID]:
        settings = get_settings()
        raw_refresh = generate_refresh_token()
        expires_at = datetime.now(UTC) + timedelta(days=settings.refresh_token_ttl_days)
        token_row = self.repo.create_refresh_token(
            user_id=user.id,
            token_hash=hash_token(raw_refresh),
            family_id=family_id or uuid.uuid4(),
            expires_at=expires_at,
            user_agent=user_agent,
            ip_address=ip_address,
        )
        access_token = create_access_token(user.id, user.role)
        return access_token, raw_refresh, token_row.id

    def register(
        self,
        *,
        email: str,
        password: str,
        full_name: str,
        user_agent: str | None = None,
        ip_address: str | None = None,
    ) -> AuthTokensResult:
        existing = self.repo.get_user_by_email(email)
        if existing is not None:
            raise ConflictError(code="EMAIL_TAKEN", message="An account with this email already exists")

        user = self.repo.create_user(
            email=email,
            password_hash=hash_password(password),
            full_name=full_name.strip(),
        )
        access_token, raw_refresh, _ = self._issue_session_tokens(
            user,
            user_agent=user_agent,
            ip_address=ip_address,
        )
        self.db.commit()
        self.db.refresh(user)
        return AuthTokensResult(user=user, access_token=access_token, refresh_token=raw_refresh)

    def login(
        self,
        *,
        email: str,
        password: str,
        user_agent: str | None = None,
        ip_address: str | None = None,
    ) -> AuthTokensResult:
        user = self.repo.get_user_by_email(email)
        if user is None or not verify_password(password, user.password_hash):
            raise UnauthorizedError("Invalid email or password")

        if not user.is_active:
            raise UnauthorizedError("Account is disabled")

        user.last_login_at = datetime.now(UTC)
        access_token, raw_refresh, _ = self._issue_session_tokens(
            user,
            user_agent=user_agent,
            ip_address=ip_address,
        )
        self.db.commit()
        self.db.refresh(user)
        return AuthTokensResult(user=user, access_token=access_token, refresh_token=raw_refresh)

    def refresh(
        self,
        *,
        raw_refresh_token: str | None,
        user_agent: str | None = None,
        ip_address: str | None = None,
    ) -> AuthTokensResult:
        if not raw_refresh_token:
            raise UnauthorizedError("Missing refresh token")

        token_row = self.repo.get_refresh_token_by_hash(hash_token(raw_refresh_token), for_update=True)
        if token_row is None:
            raise UnauthorizedError("Invalid refresh token")

        # ADR-005 reuse detection: presenting a previously revoked token revokes the whole family.
        if token_row.revoked_at is not None:
            logger.warning(
                "refresh_token_reuse_detected",
                user_id=str(token_row.user_id),
                family_id=str(token_row.family_id),
            )
            self.repo.revoke_refresh_family(token_row.family_id)
            self.db.commit()
            raise UnauthorizedError("Refresh token reuse detected; please log in again")

        if token_row.expires_at <= datetime.now(UTC):
            token_row.revoked_at = datetime.now(UTC)
            self.db.commit()
            raise UnauthorizedError("Refresh token expired")

        user = self.repo.get_user_by_id(token_row.user_id)
        if user is None or not user.is_active:
            raise UnauthorizedError("Account is unavailable")

        access_token, new_raw_refresh, new_token_id = self._issue_session_tokens(
            user,
            family_id=token_row.family_id,
            user_agent=user_agent,
            ip_address=ip_address,
        )
        token_row.revoked_at = datetime.now(UTC)
        token_row.replaced_by_id = new_token_id
        self.db.commit()
        return AuthTokensResult(user=user, access_token=access_token, refresh_token=new_raw_refresh)

    def logout(self, raw_refresh_token: str | None) -> None:
        if not raw_refresh_token:
            return
        token_row = self.repo.get_refresh_token_by_hash(hash_token(raw_refresh_token), for_update=True)
        if token_row is not None and token_row.revoked_at is None:
            token_row.revoked_at = datetime.now(UTC)
            self.db.commit()

    def get_active_user(self, user_id: uuid.UUID) -> User:
        user = self.repo.get_user_by_id(user_id)
        if user is None or not user.is_active:
            raise UnauthorizedError("Invalid or inactive user")
        return user
