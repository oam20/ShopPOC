import ipaddress

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import get_db
from app.modules.auth.deps import ACCESS_COOKIE_NAME, REFRESH_COOKIE_NAME, get_current_user
from app.modules.auth.models import User
from app.modules.auth.schemas import AuthResponse, LoginRequest, RegisterRequest, UserPublic
from app.modules.auth.service import AuthService

router = APIRouter(prefix="/auth", tags=["auth"])


def _set_auth_cookies(response: Response, *, access_token: str, refresh_token: str) -> None:
    settings = get_settings()
    response.set_cookie(
        key=ACCESS_COOKIE_NAME,
        value=access_token,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        domain=settings.cookie_domain,
        path="/",
        max_age=settings.access_token_ttl_min * 60,
    )
    response.set_cookie(
        key=REFRESH_COOKIE_NAME,
        value=refresh_token,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        domain=settings.cookie_domain,
        path="/api/v1/auth",
        max_age=settings.refresh_token_ttl_days * 24 * 60 * 60,
    )


def _clear_auth_cookies(response: Response) -> None:
    settings = get_settings()
    response.delete_cookie(key=ACCESS_COOKIE_NAME, path="/", domain=settings.cookie_domain)
    response.delete_cookie(key=REFRESH_COOKIE_NAME, path="/api/v1/auth", domain=settings.cookie_domain)


def _client_meta(request: Request) -> tuple[str | None, str | None]:
    user_agent = request.headers.get("user-agent")
    raw_ip = request.client.host if request.client else None
    ip_address: str | None = None
    if raw_ip:
        try:
            ip_address = str(ipaddress.ip_address(raw_ip))
        except ValueError:
            ip_address = None
    return user_agent, ip_address


@router.post("/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
def register(
    payload: RegisterRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> AuthResponse:
    user_agent, ip_address = _client_meta(request)
    result = AuthService(db).register(
        email=str(payload.email),
        password=payload.password,
        full_name=payload.full_name,
        user_agent=user_agent,
        ip_address=ip_address,
    )
    _set_auth_cookies(response, access_token=result.access_token, refresh_token=result.refresh_token)
    return AuthResponse(user=UserPublic.model_validate(result.user))


@router.post("/login", response_model=AuthResponse)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> AuthResponse:
    user_agent, ip_address = _client_meta(request)
    result = AuthService(db).login(
        email=str(payload.email),
        password=payload.password,
        user_agent=user_agent,
        ip_address=ip_address,
    )
    _set_auth_cookies(response, access_token=result.access_token, refresh_token=result.refresh_token)
    return AuthResponse(user=UserPublic.model_validate(result.user))


@router.post("/refresh", response_model=AuthResponse)
def refresh(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> AuthResponse:
    user_agent, ip_address = _client_meta(request)
    raw_refresh = request.cookies.get(REFRESH_COOKIE_NAME)
    result = AuthService(db).refresh(
        raw_refresh_token=raw_refresh,
        user_agent=user_agent,
        ip_address=ip_address,
    )
    _set_auth_cookies(response, access_token=result.access_token, refresh_token=result.refresh_token)
    return AuthResponse(user=UserPublic.model_validate(result.user))


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> None:
    raw_refresh = request.cookies.get(REFRESH_COOKIE_NAME)
    AuthService(db).logout(raw_refresh)
    _clear_auth_cookies(response)


@router.get("/me", response_model=UserPublic)
def me(current_user: User = Depends(get_current_user)) -> UserPublic:
    return UserPublic.model_validate(current_user)
