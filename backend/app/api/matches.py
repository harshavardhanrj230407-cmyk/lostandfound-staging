"""Matching results, blind notifications, and manual/periodic matching endpoints."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from app.api.dependencies import (
    Actor,
    enforce_rate_limit,
    get_container,
    get_current_user,
    require_csrf,
    require_roles,
)
from app.core.security import utcnow
from app.services.matching import MatchingEngine

router = APIRouter(prefix="/api/v1", tags=["matching"])


class MatchReviewRequest(BaseModel):
    outcome: Literal["confirmed", "dismissed", "wrong"]
    note: str = Field(default="", max_length=300)


class NotificationPreferencesRequest(BaseModel):
    email_match_leads: bool = True
    email_claims: bool = True
    email_handover: bool = True
    web_push_enabled: bool = False


@router.get("/matches/mine", dependencies=[Depends(enforce_rate_limit("matches.mine", 60, 60))])
def list_my_matches(request: Request, actor: Actor = Depends(get_current_user)) -> dict:
    engine = MatchingEngine(get_container(request))
    return {"matches": engine.list_matches_for_user(actor.user_id)}


@router.post(
    "/matches/{match_id}/review",
    dependencies=[Depends(enforce_rate_limit("matches.review", 30, 60))],
)
def review_match_outcome(
    match_id: str,
    payload: MatchReviewRequest,
    request: Request,
    actor: Actor = Depends(require_csrf),
) -> dict:
    container = get_container(request)
    engine = MatchingEngine(container)
    try:
        res = engine.record_match_outcome(
            match_id=match_id,
            actor_user_id=actor.user_id,
            actor_role=actor.role,
            outcome=payload.outcome,
            note=payload.note,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    container.audit.log(
        action=f"matching.review.{payload.outcome}",
        resource_type="match",
        resource_id=match_id,
        actor_user_id=actor.user_id,
        actor_role=actor.role,
        metadata={},
    )
    return res


@router.post("/matches/rerun")
def trigger_rematch_all(
    request: Request,
    actor: Actor = Depends(require_roles("moderator", "admin")),
) -> dict:
    container = get_container(request)
    engine = MatchingEngine(container)
    count = engine.run_all_open()
    container.audit.log(
        action="matching.rerun_all",
        resource_type="matching_job",
        resource_id="batch",
        actor_user_id=actor.user_id,
        actor_role=actor.role,
        metadata={"matches_processed": count},
    )
    return {"matches_processed": count}


@router.get(
    "/notifications", dependencies=[Depends(enforce_rate_limit("notifications.list", 60, 60))]
)
def list_notifications(request: Request, actor: Actor = Depends(get_current_user)) -> dict:
    db = get_container(request).db
    rows = db.fetchall(
        "SELECT id, kind, title, body, link_path, read_at, created_at FROM notifications WHERE user_id = ? ORDER BY created_at DESC LIMIT 50",
        (actor.user_id,),
    )
    return {"notifications": rows}


@router.post(
    "/notifications/{notification_id}/read",
    dependencies=[Depends(enforce_rate_limit("notifications.read", 60, 60))],
)
def mark_notification_read(
    notification_id: str,
    request: Request,
    actor: Actor = Depends(require_csrf),
) -> dict:
    db = get_container(request).db
    db.execute(
        "UPDATE notifications SET read_at = ? WHERE id = ? AND user_id = ?",
        (utcnow().isoformat(), notification_id, actor.user_id),
    )
    return {"read": True}


@router.get(
    "/notifications/preferences",
    dependencies=[Depends(enforce_rate_limit("notifications.prefs", 60, 60))],
)
def get_notification_preferences(
    request: Request, actor: Actor = Depends(get_current_user)
) -> dict:
    db = get_container(request).db
    row = db.fetchone(
        "SELECT email_match_leads, email_claims, email_handover, web_push_enabled "
        "FROM notification_preferences WHERE user_id = ?",
        (actor.user_id,),
    )
    if not row:
        return {
            "email_match_leads": True,
            "email_claims": True,
            "email_handover": True,
            "web_push_enabled": False,
        }
    return {
        "email_match_leads": bool(row["email_match_leads"]),
        "email_claims": bool(row["email_claims"]),
        "email_handover": bool(row["email_handover"]),
        "web_push_enabled": bool(row["web_push_enabled"]),
    }


@router.put(
    "/notifications/preferences",
    dependencies=[Depends(enforce_rate_limit("notifications.prefs", 30, 60))],
)
def update_notification_preferences(
    payload: NotificationPreferencesRequest,
    request: Request,
    actor: Actor = Depends(require_csrf),
) -> dict:
    db = get_container(request).db
    now_iso = utcnow().isoformat()
    existing = db.fetchone(
        "SELECT user_id FROM notification_preferences WHERE user_id = ?", (actor.user_id,)
    )
    if existing:
        db.execute(
            """
            UPDATE notification_preferences
            SET email_match_leads = ?, email_claims = ?, email_handover = ?,
                web_push_enabled = ?, updated_at = ?
            WHERE user_id = ?
            """,
            (
                int(payload.email_match_leads),
                int(payload.email_claims),
                int(payload.email_handover),
                int(payload.web_push_enabled),
                now_iso,
                actor.user_id,
            ),
        )
    else:
        db.execute(
            """
            INSERT INTO notification_preferences (
                user_id, email_match_leads, email_claims, email_handover,
                web_push_enabled, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                actor.user_id,
                int(payload.email_match_leads),
                int(payload.email_claims),
                int(payload.email_handover),
                int(payload.web_push_enabled),
                now_iso,
            ),
        )
    return payload.model_dump()
