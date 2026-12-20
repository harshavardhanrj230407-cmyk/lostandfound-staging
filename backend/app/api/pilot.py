"""Pilot metrics, CSV export, feedback, and optional anonymous survey endpoints.

Strictly separates demo/seed records (`@example.test`) from pilot user records
in every computed metric. Contains zero fabricated numbers.
"""

from __future__ import annotations

import csv
import io
import os
import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field

from app.api.dependencies import (
    Actor,
    enforce_rate_limit,
    get_container,
    require_csrf,
    require_roles,
)

router = APIRouter(prefix="/api/v1", tags=["pilot-and-feedback"])


class FeedbackRequest(BaseModel):
    rating: int = Field(..., ge=1, le=5)
    comment: str = Field(default="", max_length=600)
    category: str = Field(default="general", max_length=40)


class AnonymousSurveyRequest(BaseModel):
    age_band: str = Field(..., max_length=32)
    primary_role: str = Field(..., max_length=64)
    city: str = Field(..., max_length=64)
    lost_item_recently: str = Field(..., max_length=16)
    would_use_findit: str = Field(..., max_length=32)
    trust_strangers: int = Field(..., ge=1, le=5)


def _compute_cohort_metrics(db: Any, *, is_demo: bool) -> dict[str, Any]:
    op = "LIKE" if is_demo else "NOT LIKE"
    lost_row = db.fetchone(
        f"SELECT COUNT(*) AS cnt FROM lost_reports l JOIN users u ON u.id = l.user_id WHERE u.email {op} '%@example.test'"  # nosec B608 - fixed literal op.
    )
    found_row = db.fetchone(
        f"SELECT COUNT(*) AS cnt FROM found_reports f JOIN users u ON u.id = f.user_id WHERE u.email {op} '%@example.test'"  # nosec B608 - fixed literal op.
    )
    matches_row = db.fetchone(
        f"SELECT COUNT(*) AS cnt FROM matches m JOIN lost_reports l ON l.id = m.lost_report_id JOIN users u ON u.id = l.user_id WHERE u.email {op} '%@example.test'"  # nosec B608 - fixed literal op.
    )
    rec_rows = db.fetchall(
        f"SELECT l.created_at, l.closed_at FROM lost_reports l JOIN users u ON u.id = l.user_id WHERE l.status = 'returned_closed' AND u.email {op} '%@example.test'"  # nosec B608 - fixed literal op.
    )
    durations: list[float] = []
    for r in rec_rows:
        if r.get("created_at") and r.get("closed_at"):
            try:
                t0 = datetime.fromisoformat(str(r["created_at"]))
                t1 = datetime.fromisoformat(str(r["closed_at"]))
                if t0.tzinfo is None:
                    t0 = t0.replace(tzinfo=UTC)
                if t1.tzinfo is None:
                    t1 = t1.replace(tzinfo=UTC)
                durations.append(max(0.0, (t1 - t0).total_seconds() / 3600.0))
            except ValueError:
                continue

    rev_total = db.fetchone(
        f"SELECT COUNT(*) AS cnt FROM matches m JOIN lost_reports l ON l.id = m.lost_report_id JOIN users u ON u.id = l.user_id WHERE m.review_state IN ('confirmed', 'dismissed', 'wrong') AND u.email {op} '%@example.test'"  # nosec B608 - fixed literal op.
    )
    rev_false = db.fetchone(
        f"SELECT COUNT(*) AS cnt FROM matches m JOIN lost_reports l ON l.id = m.lost_report_id JOIN users u ON u.id = l.user_id WHERE m.review_state IN ('dismissed', 'wrong') AND u.email {op} '%@example.test'"  # nosec B608 - fixed literal op.
    )
    total_r = int(rev_total["cnt"]) if rev_total else 0
    false_r = int(rev_false["cnt"]) if rev_false else 0

    rating_row = db.fetchone(
        f"SELECT AVG(score) AS avg_s, COUNT(*) AS cnt FROM ratings rt JOIN users u ON u.id = rt.rater_id WHERE u.email {op} '%@example.test'"  # nosec B608 - fixed literal op.
    )
    return {
        "cohort": "demo_seed" if is_demo else "pilot_real",
        "lost_reports": int(lost_row["cnt"]) if lost_row else 0,
        "found_reports": int(found_row["cnt"]) if found_row else 0,
        "matches_generated": int(matches_row["cnt"]) if matches_row else 0,
        "successful_recoveries": len(rec_rows),
        "avg_time_to_recovery_hours": round(sum(durations) / len(durations), 2)
        if durations
        else None,
        "false_match_rate": round(false_r / total_r, 4) if total_r > 0 else None,
        "avg_satisfaction": round(float(rating_row["avg_s"]), 2)
        if rating_row and rating_row["avg_s"] is not None
        else None,
        "rating_count": int(rating_row["cnt"]) if rating_row else 0,
    }


@router.get(
    "/admin/pilot/metrics",
    dependencies=[Depends(enforce_rate_limit("admin.pilot", 60, 60))],
)
def get_pilot_metrics(
    request: Request,
    actor: Actor = Depends(require_roles("admin")),
) -> dict[str, Any]:
    db = get_container(request).db
    return {
        "pilot_real": _compute_cohort_metrics(db, is_demo=False),
        "demo_seed": _compute_cohort_metrics(db, is_demo=True),
    }


@router.get(
    "/admin/pilot/metrics.csv",
    response_class=PlainTextResponse,
    dependencies=[Depends(enforce_rate_limit("admin.pilot", 30, 60))],
)
def export_pilot_metrics_csv(
    request: Request,
    actor: Actor = Depends(require_roles("admin")),
) -> PlainTextResponse:
    db = get_container(request).db
    rows = [
        _compute_cohort_metrics(db, is_demo=False),
        _compute_cohort_metrics(db, is_demo=True),
    ]
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=list(rows[0].keys()))
    writer.writeheader()
    writer.writerows(rows)
    return PlainTextResponse(
        content=buf.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="findit_pilot_metrics.csv"'},
    )


@router.post(
    "/feedback",
    status_code=201,
    dependencies=[Depends(enforce_rate_limit("feedback.create", 10, 3600))],
)
def submit_feedback(
    payload: FeedbackRequest,
    request: Request,
    actor: Actor = Depends(require_csrf),
) -> dict[str, Any]:
    fid = str(uuid.uuid4())
    now_iso = datetime.now(UTC).isoformat()
    get_container(request).db.execute(
        """
        INSERT INTO pilot_feedback (id, user_id, rating, category, comment, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            fid,
            actor.user_id,
            payload.rating,
            payload.category.strip(),
            payload.comment.strip(),
            now_iso,
        ),
    )
    return {"id": fid, "received": True}


@router.post(
    "/survey/anonymous",
    status_code=201,
    dependencies=[Depends(enforce_rate_limit("survey.anon", 5, 3600))],
)
def submit_anonymous_survey(
    payload: AnonymousSurveyRequest,
    request: Request,
) -> dict[str, Any]:
    enabled = os.environ.get("FINDIT_ENABLE_ANONYMOUS_SURVEY", "false").strip().lower() in {
        "1",
        "true",
        "yes",
    }
    if not enabled:
        raise HTTPException(status_code=404, detail="Anonymous survey is disabled.")
    sid = str(uuid.uuid4())
    now_iso = datetime.now(UTC).isoformat()
    get_container(request).db.execute(
        """
        INSERT INTO anonymous_survey_responses (
            id, age_band, primary_role, city, lost_item_recently,
            would_use_findit, trust_strangers, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            sid,
            payload.age_band.strip(),
            payload.primary_role.strip(),
            payload.city.strip(),
            payload.lost_item_recently.strip(),
            payload.would_use_findit.strip(),
            payload.trust_strangers,
            now_iso,
        ),
    )
    return {"received": True}
