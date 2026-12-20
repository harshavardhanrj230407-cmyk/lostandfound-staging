"""Trust & safety endpoints: safe meeting points, claim dispute appeals, and advisory fraud signals."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field

from app.api.dependencies import (
    Actor,
    enforce_rate_limit,
    get_container,
    require_csrf,
    require_roles,
)
from app.core.security import utcnow
from app.core.trust_safety import (
    evaluate_account_signals,
    list_safe_meeting_points,
)

router = APIRouter(prefix="/api/v1", tags=["trust-and-safety"])


class DisputeAppealRequest(BaseModel):
    reason: str = Field(..., min_length=10, max_length=500)


@router.get(
    "/safety/meeting-points",
    dependencies=[Depends(enforce_rate_limit("safety.points", 120, 60))],
)
def get_safe_meeting_points(city: str | None = Query(default=None, max_length=80)) -> dict:
    return {
        "meeting_points": list_safe_meeting_points(city=city),
        "safety_tips": [
            "Meet at a verified venue counter or well-lit public location.",
            "Never share your home address, phone number, or bank details in chat.",
            "Never send advance payments or deposits to retrieve an item.",
            "Verify the 6-digit one-time handover code before releasing the item.",
        ],
    }


@router.post(
    "/claims/{claim_id}/dispute",
    dependencies=[Depends(enforce_rate_limit("claims.dispute", 10, 3600))],
)
def open_claim_dispute(
    claim_id: str,
    payload: DisputeAppealRequest,
    request: Request,
    actor: Actor = Depends(require_csrf),
) -> dict:
    container = get_container(request)
    claim = container.db.fetchone(
        """
        SELECT c.id, c.claimant_id, c.status, f.user_id AS finder_id
        FROM claims c
        JOIN matches m ON m.id = c.match_id
        JOIN found_reports f ON f.id = m.found_report_id
        WHERE c.id = ?
        """,
        (claim_id,),
    )
    if not claim:
        raise HTTPException(status_code=404, detail="Claim not found.")
    if actor.user_id not in {claim["claimant_id"], claim["finder_id"]} and actor.role not in {
        "moderator",
        "admin",
    }:
        raise HTTPException(status_code=403, detail="Forbidden: not a party to this claim.")

    now_iso = utcnow().isoformat()
    container.db.execute(
        "UPDATE claims SET status = 'disputed', admin_decision_reason = ?, updated_at = ? WHERE id = ?",
        (payload.reason.strip(), now_iso, claim_id),
    )
    container.audit.log(
        action="claim.dispute_opened",
        resource_type="claim",
        resource_id=claim_id,
        actor_user_id=actor.user_id,
        actor_role=actor.role,
        metadata={},
    )
    return {"claim_id": claim_id, "status": "disputed", "appealed_at": now_iso}


@router.get(
    "/admin/trust/signals/{user_id}",
    dependencies=[Depends(enforce_rate_limit("admin.trust", 60, 60))],
)
def admin_user_trust_signals(
    user_id: str,
    request: Request,
    actor: Actor = Depends(require_roles("moderator", "admin")),
) -> dict:
    """Advisory signals only — NEVER auto-bans or auto-suspends the user."""
    container = get_container(request)
    user = container.db.fetchone("SELECT id, email, status FROM users WHERE id = ?", (user_id,))
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")

    claims_row = container.db.fetchone(
        "SELECT COUNT(*) AS cnt FROM claims WHERE claimant_id = ?", (user_id,)
    )
    failed_row = container.db.fetchone(
        "SELECT COUNT(*) AS cnt FROM claims WHERE claimant_id = ? AND status IN ('locked_out', 'rejected', 'admin_declined')",
        (user_id,),
    )
    reports_row = container.db.fetchone(
        "SELECT COUNT(*) AS cnt FROM lost_reports WHERE user_id = ? AND status IN ('open', 'potential_match')",
        (user_id,),
    )
    signals = evaluate_account_signals(
        email=str(user["email"]),
        recent_claims_count=int(claims_row["cnt"]) if claims_row else 0,
        failed_claims_count=int(failed_row["cnt"]) if failed_row else 0,
        duplicate_reports_count=int(reports_row["cnt"]) if reports_row else 0,
    )
    # Confirm user status is NEVER mutated by this read-only advisory check
    return {
        "user_id": user_id,
        "account_status": user["status"],
        "auto_ban_applied": False,
        "signals": [
            {
                "code": s.code,
                "severity": s.severity,
                "evidence": s.evidence,
                "requires_human_review": s.requires_human_review,
            }
            for s in signals
        ],
    }
