"""Authentication, email/phone verification, MFA (TOTP), and token rotation endpoints."""

from __future__ import annotations

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request, Response

from app.api.dependencies import (
    Actor,
    enforce_rate_limit,
    get_client_ip,
    get_container,
    get_current_user,
    require_cookie_csrf_only,
    require_csrf,
)
from app.schemas.models import (
    LoginRequest,
    PhoneOTPRequest,
    PhoneOTPVerifyRequest,
    ResendVerificationEmailRequest,
    SignupRequest,
    TOTPVerifyRequest,
    VerifyEmailRequest,
)
from app.services.auth_service import AuthError, AuthService

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


def _set_auth_cookies(
    response: Response, request: Request, access_token: str, refresh_token: str, csrf_token: str
) -> None:
    cfg = get_container(request).settings
    response.set_cookie(
        key="findit_access",
        value=access_token,
        httponly=True,
        secure=cfg.cookie_secure,
        samesite="strict",
        domain=cfg.cookie_domain,
        max_age=cfg.access_token_ttl_minutes * 60,
        path="/",
    )
    response.set_cookie(
        key="findit_refresh",
        value=refresh_token,
        httponly=True,
        secure=cfg.cookie_secure,
        samesite="strict",
        domain=cfg.cookie_domain,
        max_age=cfg.refresh_token_ttl_days * 86400,
        path="/api/v1/auth",
    )
    response.set_cookie(
        key="findit_csrf",
        value=csrf_token,
        httponly=False,  # Readable by frontend JS to echo in X-CSRF-Token header
        secure=cfg.cookie_secure,
        samesite="strict",
        domain=cfg.cookie_domain,
        max_age=cfg.refresh_token_ttl_days * 86400,
        path="/",
    )


def _clear_auth_cookies(response: Response, domain: str | None = None) -> None:
    response.delete_cookie("findit_access", path="/", domain=domain)
    response.delete_cookie("findit_refresh", path="/api/v1/auth", domain=domain)
    response.delete_cookie("findit_csrf", path="/", domain=domain)


@router.get("/csrf", dependencies=[Depends(enforce_rate_limit("auth.csrf", 60, 60))])
def get_csrf_token(request: Request, response: Response) -> dict[str, str]:
    container = get_container(request)
    token = container.csrf.issue_token("anon")
    response.set_cookie(
        key="findit_csrf",
        value=token,
        httponly=False,
        secure=container.settings.cookie_secure,
        samesite="strict",
        domain=container.settings.cookie_domain,
        max_age=86400,
        path="/",
    )
    return {"csrf_token": token}


@router.post(
    "/signup",
    status_code=201,
    dependencies=[Depends(enforce_rate_limit("auth.signup", 10, 60))],
)
def signup(payload: SignupRequest, request: Request) -> dict:
    svc = AuthService(get_container(request))
    try:
        return svc.signup(
            email=payload.email,
            password=payload.password,
            full_name=payload.full_name,
            phone=payload.phone,
            dpdp_consent=payload.dpdp_consent,
            marketing_consent=payload.marketing_consent,
            captcha_token=payload.captcha_token,
            ip_address=get_client_ip(request),
            user_agent=request.headers.get("User-Agent"),
        )
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.post(
    "/verify-email",
    dependencies=[Depends(enforce_rate_limit("auth.verify_email", 15, 60))],
)
def verify_email(payload: VerifyEmailRequest, request: Request) -> dict:
    svc = AuthService(get_container(request))
    try:
        return svc.verify_email(
            email=payload.email,
            otp_code=payload.otp_code,
            ip_address=get_client_ip(request),
            user_agent=request.headers.get("User-Agent"),
        )
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.post(
    "/verify-email/resend",
    dependencies=[Depends(enforce_rate_limit("auth.verify_email_resend", 5, 900))],
)
def resend_email_verification(payload: ResendVerificationEmailRequest, request: Request) -> dict:
    svc = AuthService(get_container(request))
    try:
        return svc.resend_email_verification(
            email=payload.email,
            ip_address=get_client_ip(request),
            user_agent=request.headers.get("User-Agent"),
        )
    except AuthError as exc:
        headers = (
            {"Retry-After": str(exc.extra["retry_after_seconds"])}
            if exc.extra.get("retry_after_seconds")
            else {}
        )
        raise HTTPException(
            status_code=exc.status_code, detail=exc.message, headers=headers
        ) from exc


@router.post(
    "/login",
    dependencies=[Depends(enforce_rate_limit("auth.login", 15, 60))],
)
def login(payload: LoginRequest, request: Request, response: Response) -> dict:
    svc = AuthService(get_container(request))
    try:
        result = svc.login(
            email=payload.email,
            password=payload.password,
            totp_code=payload.totp_code,
            ip_address=get_client_ip(request),
            user_agent=request.headers.get("User-Agent"),
        )
    except AuthError as exc:
        headers = {}
        if exc.extra.get("retry_after_seconds"):
            headers["Retry-After"] = str(exc.extra["retry_after_seconds"])
        if exc.extra.get("mfa_required"):
            headers["X-MFA-Required"] = "true"
        raise HTTPException(
            status_code=exc.status_code, detail=exc.message, headers=headers
        ) from exc

    _set_auth_cookies(
        response,
        request,
        result["access_token"],
        result["refresh_token"],
        result["csrf_token"],
    )
    return {
        "access_token": result["access_token"],
        "token_type": "bearer",  # nosec B105 - OAuth bearer token type, not a credential.
        "csrf_token": result["csrf_token"],
        "user": result["user"],
        "requires_mfa_enrollment": result["requires_mfa_enrollment"],
    }


@router.post(
    "/refresh",
    dependencies=[
        Depends(enforce_rate_limit("auth.refresh", 30, 60)),
        Depends(require_cookie_csrf_only),
    ],
)
def refresh_tokens(request: Request, response: Response) -> dict:
    svc = AuthService(get_container(request))
    raw_refresh = request.cookies.get("findit_refresh")
    try:
        result = svc.refresh_session(
            raw_refresh_token=raw_refresh,
            ip_address=get_client_ip(request),
            user_agent=request.headers.get("User-Agent"),
        )
    except AuthError as exc:
        _clear_auth_cookies(response, domain=get_container(request).settings.cookie_domain)
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    _set_auth_cookies(
        response,
        request,
        result["access_token"],
        result["refresh_token"],
        result["csrf_token"],
    )
    return {
        "access_token": result["access_token"],
        "token_type": "bearer",  # nosec B105 - OAuth bearer token type, not a credential.
        "csrf_token": result["csrf_token"],
        "user": result["user"],
    }


@router.post(
    "/logout",
    dependencies=[
        Depends(enforce_rate_limit("auth.logout", 30, 60)),
        Depends(require_cookie_csrf_only),
    ],
)
def logout(request: Request, response: Response) -> dict[str, bool]:
    container = get_container(request)
    uid = None
    jti = None
    expires_at = None
    access = request.cookies.get("findit_access")
    if access:
        try:
            claims = container.jwt.decode_access_token(access)
            uid = claims.user_id
            jti = claims.jti
            expires_at = claims.exp
        except jwt.InvalidTokenError:
            uid = None
    svc = AuthService(container)
    svc.logout(
        raw_refresh_token=request.cookies.get("findit_refresh"),
        user_id=uid,
        ip_address=get_client_ip(request),
        access_token_jti=jti,
        access_token_exp=expires_at,
    )
    _clear_auth_cookies(response, domain=get_container(request).settings.cookie_domain)
    return {"logged_out": True}


@router.get("/me", dependencies=[Depends(enforce_rate_limit("auth.me", 60, 60))])
def me(request: Request, actor: Actor = Depends(get_current_user)) -> dict:
    container = get_container(request)
    user = container.db.fetchone("SELECT * FROM users WHERE id = ?", (actor.user_id,))
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")
    return {
        **AuthService._safe_user_summary(user),
        "mfa_session_verified": actor.mfa_verified,
    }


@router.post("/mfa/setup", dependencies=[Depends(enforce_rate_limit("auth.mfa", 10, 60))])
def setup_mfa(request: Request, actor: Actor = Depends(require_csrf)) -> dict:
    svc = AuthService(get_container(request))
    try:
        return svc.setup_mfa(actor.user_id)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.post("/mfa/enable", dependencies=[Depends(enforce_rate_limit("auth.mfa", 10, 60))])
def enable_mfa(
    payload: TOTPVerifyRequest,
    request: Request,
    response: Response,
    actor: Actor = Depends(require_csrf),
) -> dict:
    svc = AuthService(get_container(request))
    try:
        res = svc.enable_mfa(actor.user_id, payload.code, get_client_ip(request))
        cfg = get_container(request).settings
        response.set_cookie(
            key="findit_access",
            value=res["access_token"],
            httponly=True,
            secure=cfg.cookie_secure,
            samesite="strict",
            domain=cfg.cookie_domain,
            max_age=cfg.access_token_ttl_minutes * 60,
            path="/",
        )
        return res
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.post("/mfa/disable", dependencies=[Depends(enforce_rate_limit("auth.mfa", 10, 60))])
def disable_mfa(
    payload: TOTPVerifyRequest, request: Request, actor: Actor = Depends(require_csrf)
) -> dict:
    svc = AuthService(get_container(request))
    try:
        return svc.disable_mfa(actor.user_id, payload.code, get_client_ip(request))
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.post(
    "/phone/request-otp", dependencies=[Depends(enforce_rate_limit("auth.phone_otp", 5, 300))]
)
def request_phone_otp(
    payload: PhoneOTPRequest, request: Request, actor: Actor = Depends(require_csrf)
) -> dict:
    svc = AuthService(get_container(request))
    try:
        return svc.request_phone_otp(actor.user_id, payload.phone)
    except AuthError as exc:
        headers = (
            {"Retry-After": str(exc.extra["retry_after_seconds"])}
            if exc.extra.get("retry_after_seconds")
            else {}
        )
        raise HTTPException(
            status_code=exc.status_code, detail=exc.message, headers=headers
        ) from exc


@router.post(
    "/phone/verify-otp", dependencies=[Depends(enforce_rate_limit("auth.phone_otp", 10, 300))]
)
def verify_phone_otp(
    payload: PhoneOTPVerifyRequest, request: Request, actor: Actor = Depends(require_csrf)
) -> dict:
    svc = AuthService(get_container(request))
    try:
        return svc.verify_phone_otp(actor.user_id, payload.otp_code)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
