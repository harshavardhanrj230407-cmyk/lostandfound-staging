"""Centralized deny-by-default authorization, CSRF, and rate-limiting dependencies."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

import jwt
from fastapi import Depends, HTTPException, Request, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.container import AppContainer
from app.core.security import AccessTokenClaims

bearer_scheme = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class Actor:
    user_id: str
    email: str
    role: str
    mfa_verified: bool
    auth_via_cookie: bool


def get_container(request: Request) -> AppContainer:
    return request.app.state.container


def get_client_ip(request: Request) -> str:
    # Uvicorn only rewrites this field from forwarding headers for configured
    # trusted proxies; never trust a client-supplied X-Forwarded-For directly.
    return request.client.host if request.client else "127.0.0.1"


def enforce_rate_limit(
    bucket: str,
    ip_limit: int,
    window_seconds: int = 60,
    user_limit: int | None = None,
) -> Callable[..., None]:
    def _dep(request: Request, response: Response) -> None:
        container = get_container(request)
        ip = get_client_ip(request)
        ip_res = container.rate_limiter.check(f"{bucket}:ip:{ip}", ip_limit, window_seconds)
        response.headers["X-RateLimit-Limit"] = str(ip_res.limit)
        response.headers["X-RateLimit-Remaining"] = str(ip_res.remaining)
        if not ip_res.allowed:
            raise HTTPException(
                status_code=429,
                detail="Rate limit exceeded. Please retry later.",
                headers={"Retry-After": str(ip_res.retry_after_seconds)},
            )
        if user_limit is not None and hasattr(request.state, "actor") and request.state.actor:
            uid = request.state.actor.user_id
            u_res = container.rate_limiter.check(f"{bucket}:user:{uid}", user_limit, window_seconds)
            if not u_res.allowed:
                raise HTTPException(
                    status_code=429,
                    detail="User rate limit exceeded. Please retry later.",
                    headers={"Retry-After": str(u_res.retry_after_seconds)},
                )

    return _dep


def get_current_user(
    request: Request,
    creds: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> Actor:
    container = get_container(request)
    token: str | None = None
    auth_via_cookie = False

    if creds and creds.credentials:
        token = creds.credentials
    elif request.cookies.get("findit_access"):
        token = request.cookies.get("findit_access")
        auth_via_cookie = True

    if not token:
        raise HTTPException(status_code=401, detail="Authentication required.")

    try:
        claims: AccessTokenClaims = container.jwt.decode_access_token(token)
    except jwt.InvalidTokenError as exc:
        raise HTTPException(status_code=401, detail="Invalid or expired access token.") from exc

    revoked = container.db.fetchone(
        "SELECT jti FROM revoked_access_tokens WHERE jti = ? AND expires_at > ?",
        (claims.jti, datetime.now(UTC).isoformat()),
    )
    if revoked:
        raise HTTPException(status_code=401, detail="Session has been logged out.")

    user = container.db.fetchone(
        "SELECT id, email, role, status, email_verified FROM users WHERE id = ?",
        (claims.user_id,),
    )
    if not user or user["status"] != "active" or not user["email_verified"]:
        raise HTTPException(status_code=401, detail="Account inactive or unverified.")

    actor = Actor(
        user_id=user["id"],
        email=user["email"],
        role=user["role"],
        mfa_verified=claims.mfa_verified,
        auth_via_cookie=auth_via_cookie,
    )
    request.state.actor = actor
    return actor


def require_csrf(request: Request, actor: Actor = Depends(get_current_user)) -> Actor:
    """Enforce CSRF token when authenticated via browser cookies."""
    if actor.auth_via_cookie and request.method in {"POST", "PUT", "PATCH", "DELETE"}:
        container = get_container(request)
        cookie_csrf = request.cookies.get("findit_csrf")
        header_csrf = request.headers.get("X-CSRF-Token")
        if not container.csrf.verify_token(cookie_csrf, header_csrf, session_binding=actor.user_id):
            raise HTTPException(status_code=403, detail="CSRF token missing or invalid.")
    return actor


def require_cookie_csrf_only(request: Request) -> None:
    """Enforce CSRF token on cookie-based endpoints like /auth/refresh and /auth/logout."""
    if request.cookies.get("findit_refresh") or request.cookies.get("findit_access"):
        container = get_container(request)
        cookie_csrf = request.cookies.get("findit_csrf")
        header_csrf = request.headers.get("X-CSRF-Token")
        uid = "anon"
        access_tok = request.cookies.get("findit_access")
        if access_tok:
            try:
                uid = container.jwt.decode_access_token(access_tok).user_id
            except jwt.InvalidTokenError:
                uid = "anon"
        if uid == "anon" and request.cookies.get("findit_refresh"):
            from app.core.security import sha256_hex

            rec = container.db.fetchone(
                "SELECT user_id FROM refresh_tokens WHERE token_hash = ?",
                (sha256_hex(request.cookies["findit_refresh"]),),
            )
            if rec:
                uid = rec["user_id"]
        if not container.csrf.verify_token(cookie_csrf, header_csrf, session_binding=uid):
            raise HTTPException(status_code=403, detail="CSRF token missing or invalid.")


def require_roles(
    *allowed_roles: str, require_mfa_for_admin: bool = True
) -> Callable[[Actor], Actor]:
    def _dep(actor: Actor = Depends(require_csrf)) -> Actor:
        if actor.role not in allowed_roles:
            raise HTTPException(status_code=403, detail="Insufficient permissions.")
        if require_mfa_for_admin and actor.role == "admin" and not actor.mfa_verified:
            raise HTTPException(status_code=403, detail="Admin access requires MFA verification.")
        return actor

    return _dep


def enforce_user_rate_limit(
    bucket: str, limit: int, window_seconds: int = 3600
) -> Callable[[Request, Response, Actor], Actor]:
    def _dep(request: Request, response: Response, actor: Actor = Depends(require_csrf)) -> Actor:
        container = get_container(request)
        ip = get_client_ip(request)
        u_res = container.rate_limiter.check(
            f"{bucket}:user:{actor.user_id}", limit, window_seconds
        )
        ip_res = container.rate_limiter.check(
            f"{bucket}:ip:{ip}", max(limit, limit + 5), window_seconds
        )
        response.headers["X-RateLimit-Limit"] = str(u_res.limit)
        response.headers["X-RateLimit-Remaining"] = str(u_res.remaining)
        if not u_res.allowed or not ip_res.allowed:
            retry = max(u_res.retry_after_seconds, ip_res.retry_after_seconds, 1)
            raise HTTPException(
                status_code=429,
                detail="Rate limit exceeded. Please try again later.",
                headers={"Retry-After": str(retry)},
            )
        return actor

    return _dep
