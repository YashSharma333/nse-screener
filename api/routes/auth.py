"""Server-side Google OAuth 2.0 routes (PKCE + state, signed HttpOnly session cookie)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import secrets
from typing import Annotated, Any
from urllib.parse import urlencode

import requests
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from api import user_db
from api.schemas import (
    AuthUserResponse,
    EmailLoginRequest,
    EmailRegisterRequest,
    ErrorResponse,
)
from config import settings

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/auth", tags=["auth"])

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
AUTH_REQUIRED = "Sign in with Google to continue."
AUTH_NOT_CONFIGURED = "Google sign-in is not configured on this server."


def _serializer() -> URLSafeTimedSerializer:
    if not settings.SESSION_SECRET:
        raise HTTPException(status_code=503, detail=AUTH_NOT_CONFIGURED)
    return URLSafeTimedSerializer(settings.SESSION_SECRET, salt="nse-screener-auth")


def _pkce_challenge(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def _safe_next(raw: str | None) -> str:
    if not raw or not raw.startswith("/") or raw.startswith("//"):
        return "/dashboard"
    return raw


def _redirect_uri(request: Request) -> str:
    if settings.GOOGLE_REDIRECT_URI:
        return settings.GOOGLE_REDIRECT_URI
    return str(request.url_for("google_callback"))


def _require_oauth_config() -> None:
    if not (
        settings.GOOGLE_CLIENT_ID and settings.GOOGLE_CLIENT_SECRET and settings.SESSION_SECRET
    ):
        raise HTTPException(status_code=503, detail=AUTH_NOT_CONFIGURED)


def _exchange_code(code: str, verifier: str, redirect_uri: str) -> dict[str, Any]:
    response = requests.post(
        GOOGLE_TOKEN_URL,
        data={
            "code": code,
            "client_id": settings.GOOGLE_CLIENT_ID,
            "client_secret": settings.GOOGLE_CLIENT_SECRET,
            "redirect_uri": redirect_uri,
            "grant_type": "authorization_code",
            "code_verifier": verifier,
        },
        timeout=15,
    )
    if response.status_code != 200:
        raise HTTPException(status_code=401, detail="Google token exchange failed.")
    return dict(response.json())


def _verify_google_id_token(token: str) -> dict[str, Any]:
    # Imported lazily so cold-starting api.main and offline tests stay light.
    from google.auth.transport import requests as google_requests
    from google.oauth2 import id_token as google_id_token

    try:
        claims = google_id_token.verify_oauth2_token(
            token, google_requests.Request(), settings.GOOGLE_CLIENT_ID
        )
    except ValueError as exc:
        raise HTTPException(status_code=401, detail="Invalid Google ID token.") from exc
    if not claims.get("email_verified"):
        raise HTTPException(status_code=401, detail="Google email address is not verified.")
    return dict(claims)


def get_current_user(request: Request) -> user_db.AuthUser | None:
    """Return the signed-in user from the HttpOnly session cookie, or ``None`` for guests."""
    raw = request.cookies.get(settings.SESSION_COOKIE_NAME)
    if not raw or not settings.SESSION_SECRET:
        return None
    try:
        payload = URLSafeTimedSerializer(settings.SESSION_SECRET, salt="nse-screener-auth").loads(
            raw, max_age=settings.SESSION_MAX_AGE_SECONDS
        )
    except (BadSignature, SignatureExpired):
        return None
    user_id = payload.get("uid") if isinstance(payload, dict) else None
    if not isinstance(user_id, int):
        return None
    return user_db.get_user_by_id(user_id)


def require_user(
    user: Annotated[user_db.AuthUser | None, Depends(get_current_user)],
) -> user_db.AuthUser:
    """FastAPI dependency rejecting unauthenticated callers with HTTP 401."""
    if user is None:
        raise HTTPException(status_code=401, detail=AUTH_REQUIRED)
    return user


def require_owner(
    user: Annotated[user_db.AuthUser, Depends(require_user)],
) -> user_db.AuthUser:
    """FastAPI dependency restricting admin endpoints to ``role == 'owner'`` (HTTP 403)."""
    if user.role != "owner":
        raise HTTPException(status_code=403, detail="Admin access required.")
    return user


def _set_session_cookie(response: Response, user_id: int) -> None:
    session_token = _serializer().dumps({"uid": user_id})
    response.set_cookie(
        key=settings.SESSION_COOKIE_NAME,
        value=session_token,
        max_age=settings.SESSION_MAX_AGE_SECONDS,
        httponly=True,
        secure=settings.AUTH_COOKIE_SECURE,
        samesite="lax",
        path="/",
    )


@router.post(
    "/register",
    response_model=AuthUserResponse,
    status_code=201,
    responses={code: {"model": ErrorResponse} for code in (409, 422, 503)},
)
def register(body: EmailRegisterRequest, response: Response) -> AuthUserResponse:
    """Create a built-in email/password account and sign the user in."""
    if not settings.SESSION_SECRET:
        raise HTTPException(status_code=503, detail=AUTH_NOT_CONFIGURED)
    email = body.email.strip().lower()
    if "@" not in email or "." not in email.split("@")[-1]:
        raise HTTPException(status_code=422, detail="Enter a valid email address.")
    if len(body.password) < 8:
        raise HTTPException(status_code=422, detail="Password must be at least 8 characters.")
    try:
        user = user_db.create_email_user(
            email=email,
            password=body.password,
            name=body.name,
            owner_email=settings.OWNER_EMAIL,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=409, detail="An account with that email already exists."
        ) from exc
    _set_session_cookie(response, user.id)
    return AuthUserResponse(
        id=user.id,
        email=user.email,
        name=user.name,
        avatar_url=user.avatar_url,
        role=user.role,
    )


@router.post(
    "/login",
    response_model=AuthUserResponse,
    responses={code: {"model": ErrorResponse} for code in (401, 422, 503)},
)
def login(body: EmailLoginRequest, response: Response) -> AuthUserResponse:
    """Sign in with email and password."""
    if not settings.SESSION_SECRET:
        raise HTTPException(status_code=503, detail=AUTH_NOT_CONFIGURED)
    user = user_db.authenticate_email_user(email=body.email, password=body.password)
    if user is None:
        raise HTTPException(status_code=401, detail="Invalid email or password.")
    _set_session_cookie(response, user.id)
    return AuthUserResponse(
        id=user.id,
        email=user.email,
        name=user.name,
        avatar_url=user.avatar_url,
        role=user.role,
    )


@router.get(
    "/google",
    name="google_login",
    responses={code: {"model": ErrorResponse} for code in (422, 503)},
)
def google_login(request: Request, next: str | None = None) -> RedirectResponse:
    """Start Google OAuth 2.0 authorization code flow with PKCE and CSRF state."""
    _require_oauth_config()
    state = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(48)
    params = {
        "client_id": settings.GOOGLE_CLIENT_ID,
        "redirect_uri": _redirect_uri(request),
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
        "code_challenge": _pkce_challenge(verifier),
        "code_challenge_method": "S256",
        "prompt": "select_account",
    }
    signed_state = _serializer().dumps(
        {"state": state, "verifier": verifier, "next": _safe_next(next)}
    )
    redirect = RedirectResponse(url=f"{GOOGLE_AUTH_URL}?{urlencode(params)}", status_code=302)
    redirect.set_cookie(
        key=settings.OAUTH_STATE_COOKIE_NAME,
        value=signed_state,
        max_age=settings.OAUTH_STATE_MAX_AGE_SECONDS,
        httponly=True,
        secure=settings.AUTH_COOKIE_SECURE,
        samesite="lax",
        path="/",
    )
    return redirect


@router.get(
    "/google/callback",
    name="google_callback",
    responses={code: {"model": ErrorResponse} for code in (401, 422, 503)},
)
def google_callback(
    request: Request,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
) -> RedirectResponse:
    """Handle Google OAuth callback, verify ID token, upsert user, and set session cookie."""
    _require_oauth_config()
    if error is not None or not code or not state:
        raise HTTPException(status_code=401, detail="Google sign-in was cancelled or incomplete.")
    state_cookie = request.cookies.get(settings.OAUTH_STATE_COOKIE_NAME)
    if not state_cookie:
        raise HTTPException(status_code=401, detail="Missing OAuth state cookie.")
    try:
        saved = _serializer().loads(state_cookie, max_age=settings.OAUTH_STATE_MAX_AGE_SECONDS)
    except (BadSignature, SignatureExpired) as exc:
        raise HTTPException(status_code=401, detail="Expired or invalid OAuth state.") from exc
    if not isinstance(saved, dict) or not hmac.compare_digest(str(saved.get("state", "")), state):
        raise HTTPException(status_code=401, detail="OAuth state mismatch.")

    token_data = _exchange_code(code, str(saved["verifier"]), _redirect_uri(request))
    raw_id_token = token_data.get("id_token")
    if not isinstance(raw_id_token, str) or not raw_id_token:
        raise HTTPException(status_code=401, detail="Google response missing ID token.")
    claims = _verify_google_id_token(raw_id_token)
    user = user_db.upsert_google_user(
        google_sub=str(claims["sub"]),
        email=str(claims["email"]),
        name=str(claims.get("name") or claims["email"]),
        avatar_url=str(claims["picture"]) if claims.get("picture") else None,
        owner_email=settings.OWNER_EMAIL,
    )
    session_token = _serializer().dumps({"uid": user.id})
    redirect = RedirectResponse(url=_safe_next(saved.get("next")), status_code=302)
    redirect.delete_cookie(settings.OAUTH_STATE_COOKIE_NAME, path="/")
    redirect.set_cookie(
        key=settings.SESSION_COOKIE_NAME,
        value=session_token,
        max_age=settings.SESSION_MAX_AGE_SECONDS,
        httponly=True,
        secure=settings.AUTH_COOKIE_SECURE,
        samesite="lax",
        path="/",
    )
    return redirect


@router.get(
    "/me",
    response_model=AuthUserResponse,
    responses={401: {"model": ErrorResponse}},
)
def get_me(user: Annotated[user_db.AuthUser, Depends(require_user)]) -> AuthUserResponse:
    """Return the signed-in user profile, or 401 when logged out."""
    return AuthUserResponse(
        id=user.id,
        email=user.email,
        name=user.name,
        avatar_url=user.avatar_url,
        role=user.role,
    )


@router.post("/logout")
def logout(response: Response) -> dict[str, bool]:
    """Clear the session cookie."""
    response.delete_cookie(settings.SESSION_COOKIE_NAME, path="/")
    return {"ok": True}
