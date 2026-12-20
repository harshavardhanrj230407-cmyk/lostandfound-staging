"""Verification, private encrypted chat, handover code, and rating endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request

from app.api.dependencies import (
    Actor,
    enforce_rate_limit,
    enforce_user_rate_limit,
    get_client_ip,
    get_container,
    get_current_user,
    require_csrf,
)
from app.schemas.models import (
    ChatMessageCreate,
    ClaimStartRequest,
    ClaimVerifySubmitRequest,
    ContactOptInRequest,
    FinderConfirmRequest,
    HandoverConfirmRequest,
    HandoverGenerateRequest,
    RatingCreateRequest,
)
from app.services.chat_handover import (
    RECOMMENDED_SAFE_SPOTS,
    SAFETY_TIPS,
    ChatHandoverError,
    ChatHandoverService,
)
from app.services.verification import VerificationError, VerificationService

router = APIRouter(prefix="/api/v1", tags=["verification-chat-handover"])


@router.post("/claims/start", status_code=201)
def start_claim(
    payload: ClaimStartRequest,
    request: Request,
    actor: Actor = Depends(enforce_user_rate_limit("claims.start", limit=10, window_seconds=3600)),
) -> dict:
    svc = VerificationService(get_container(request))
    try:
        return svc.start_claim(
            payload.match_id, actor.user_id, payload.captcha_token, get_client_ip(request)
        )
    except VerificationError as exc:
        headers = (
            {"Retry-After": str(exc.extra["retry_after_seconds"])}
            if exc.extra.get("retry_after_seconds")
            else {}
        )
        raise HTTPException(
            status_code=exc.status_code, detail=exc.message, headers=headers
        ) from exc


@router.get("/claims/{claim_id}", dependencies=[Depends(enforce_rate_limit("claims.get", 60, 60))])
def get_claim(claim_id: str, request: Request, actor: Actor = Depends(get_current_user)) -> dict:
    svc = VerificationService(get_container(request))
    try:
        return svc.get_claim(claim_id, actor.user_id, actor.role)
    except VerificationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.post("/claims/{claim_id}/verify")
def submit_verification(
    claim_id: str,
    payload: ClaimVerifySubmitRequest,
    request: Request,
    actor: Actor = Depends(enforce_user_rate_limit("claims.verify", limit=5, window_seconds=3600)),
) -> dict:
    svc = VerificationService(get_container(request))
    try:
        return svc.submit_verification_answers(
            claim_id, actor.user_id, payload.answers, get_client_ip(request)
        )
    except VerificationError as exc:
        headers = (
            {"Retry-After": str(exc.extra["retry_after_seconds"])}
            if exc.extra.get("retry_after_seconds")
            else {}
        )
        raise HTTPException(
            status_code=exc.status_code, detail=exc.message, headers=headers
        ) from exc


@router.post(
    "/claims/{claim_id}/finder-confirm",
    dependencies=[Depends(enforce_rate_limit("claims.finder_confirm", 20, 3600))],
)
def finder_confirm(
    claim_id: str,
    payload: FinderConfirmRequest,
    request: Request,
    actor: Actor = Depends(require_csrf),
) -> dict:
    svc = VerificationService(get_container(request))
    try:
        return svc.finder_confirm(
            claim_id, actor.user_id, payload.confirm, payload.note, get_client_ip(request)
        )
    except VerificationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.get("/chats/mine", dependencies=[Depends(enforce_rate_limit("chats.mine", 60, 60))])
def list_my_chats(request: Request, actor: Actor = Depends(get_current_user)) -> dict:
    svc = ChatHandoverService(get_container(request))
    return {"threads": svc.list_my_threads(actor.user_id)}


@router.get("/chats/{thread_id}", dependencies=[Depends(enforce_rate_limit("chats.read", 120, 60))])
def get_chat_thread(
    thread_id: str, request: Request, actor: Actor = Depends(get_current_user)
) -> dict:
    svc = ChatHandoverService(get_container(request))
    try:
        return svc.get_thread_messages(thread_id, actor.user_id, actor.role)
    except ChatHandoverError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.post("/chats/{thread_id}/messages", status_code=201)
def send_chat_message(
    thread_id: str,
    payload: ChatMessageCreate,
    request: Request,
    actor: Actor = Depends(enforce_user_rate_limit("chats.send", limit=60, window_seconds=300)),
) -> dict:
    svc = ChatHandoverService(get_container(request))
    try:
        return svc.send_message(thread_id, actor.user_id, actor.role, payload.message)
    except ChatHandoverError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.post(
    "/chats/{thread_id}/contact-opt-in",
    dependencies=[Depends(enforce_rate_limit("chats.optin", 20, 300))],
)
def toggle_contact_opt_in(
    thread_id: str,
    payload: ContactOptInRequest,
    request: Request,
    actor: Actor = Depends(require_csrf),
) -> dict:
    svc = ChatHandoverService(get_container(request))
    try:
        return svc.set_contact_opt_in(thread_id, actor.user_id, payload.opt_in)
    except ChatHandoverError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.get(
    "/handovers/safe-spots", dependencies=[Depends(enforce_rate_limit("handovers.spots", 60, 60))]
)
def get_safe_spots() -> dict:
    return {"recommended_spots": RECOMMENDED_SAFE_SPOTS, "safety_tips": SAFETY_TIPS}


@router.post(
    "/claims/{claim_id}/handover/generate",
    dependencies=[Depends(enforce_rate_limit("handover.gen", 10, 3600))],
)
def generate_handover_code(
    claim_id: str,
    payload: HandoverGenerateRequest,
    request: Request,
    actor: Actor = Depends(require_csrf),
) -> dict:
    svc = ChatHandoverService(get_container(request))
    try:
        return svc.generate_handover_code(
            claim_id, actor.user_id, payload.recommended_spot, get_client_ip(request)
        )
    except ChatHandoverError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.post(
    "/claims/{claim_id}/handover/confirm",
    dependencies=[Depends(enforce_rate_limit("handover.confirm", 10, 300))],
)
def confirm_handover_return(
    claim_id: str,
    payload: HandoverConfirmRequest,
    request: Request,
    actor: Actor = Depends(require_csrf),
) -> dict:
    svc = ChatHandoverService(get_container(request))
    try:
        return svc.confirm_handover_return(
            claim_id, actor.user_id, payload.code, get_client_ip(request)
        )
    except ChatHandoverError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.post(
    "/claims/{claim_id}/rating",
    status_code=201,
    dependencies=[Depends(enforce_rate_limit("claims.rate", 10, 3600))],
)
def rate_handover(
    claim_id: str,
    payload: RatingCreateRequest,
    request: Request,
    actor: Actor = Depends(require_csrf),
) -> dict:
    svc = ChatHandoverService(get_container(request))
    try:
        return svc.submit_rating(claim_id, actor.user_id, payload.score, payload.comment)
    except ChatHandoverError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
