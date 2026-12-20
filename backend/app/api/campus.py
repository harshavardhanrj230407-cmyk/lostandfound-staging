"""Campus configuration, report review workflow, status history, and admin claim decisions."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from app.api.dependencies import (
    Actor,
    enforce_rate_limit,
    get_container,
    get_current_user,
    require_roles,
)
from app.schemas.models import (
    AdminClaimDecisionRequest,
    AdminHandoverRecordRequest,
    AdminReportReviewRequest,
    CampusLocationCreateRequest,
    CampusLocationUpdateRequest,
    CategoryCreateRequest,
    CategoryUpdateRequest,
)
from app.services.campus_service import CampusError, CampusService

router = APIRouter(prefix="/api/v1", tags=["campus-and-workflow"])


# ------------------------------------------------------------------
# Public Campus Metadata (Categories & KSIT Locations)
# ------------------------------------------------------------------
@router.get("/categories", dependencies=[Depends(enforce_rate_limit("campus.categories", 120, 60))])
def list_categories(request: Request) -> dict:
    return {"categories": CampusService(get_container(request)).list_categories()}


@router.get("/locations", dependencies=[Depends(enforce_rate_limit("campus.locations", 120, 60))])
def list_locations(request: Request) -> dict:
    return {"locations": CampusService(get_container(request)).list_locations()}


@router.get(
    "/reports/{report_type}/{report_id}/history",
    dependencies=[Depends(enforce_rate_limit("reports.history", 60, 60))],
)
def get_report_status_history(
    report_type: str,
    report_id: str,
    request: Request,
    actor: Actor = Depends(get_current_user),
) -> dict:
    svc = CampusService(get_container(request))
    try:
        return svc.get_status_history(report_type, report_id, actor.user_id, actor.role)
    except CampusError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


# ------------------------------------------------------------------
# Admin Categories & Campus Locations CRUD
# ------------------------------------------------------------------
@router.get(
    "/admin/categories",
    dependencies=[Depends(enforce_rate_limit("admin.categories", 60, 60))],
)
def admin_list_categories(
    request: Request,
    include_inactive: bool = Query(default=True),
    actor: Actor = Depends(require_roles("admin")),
) -> dict:
    return {
        "categories": CampusService(get_container(request)).list_categories(
            include_inactive=include_inactive
        )
    }


@router.post(
    "/admin/categories",
    status_code=201,
    dependencies=[Depends(enforce_rate_limit("admin.categories", 30, 60))],
)
def admin_create_category(
    payload: CategoryCreateRequest,
    request: Request,
    actor: Actor = Depends(require_roles("admin")),
) -> dict:
    svc = CampusService(get_container(request))
    try:
        return svc.create_category(payload.id, payload.name, payload.description, actor.user_id)
    except CampusError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.patch(
    "/admin/categories/{category_id}",
    dependencies=[Depends(enforce_rate_limit("admin.categories", 30, 60))],
)
def admin_update_category(
    category_id: str,
    payload: CategoryUpdateRequest,
    request: Request,
    actor: Actor = Depends(require_roles("admin")),
) -> dict:
    svc = CampusService(get_container(request))
    try:
        return svc.update_category(
            category_id, payload.name, payload.description, payload.is_active, actor.user_id
        )
    except CampusError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.delete(
    "/admin/categories/{category_id}",
    dependencies=[Depends(enforce_rate_limit("admin.categories", 30, 60))],
)
def admin_delete_category(
    category_id: str,
    request: Request,
    actor: Actor = Depends(require_roles("admin")),
) -> dict:
    svc = CampusService(get_container(request))
    try:
        return svc.delete_category(category_id, actor.user_id)
    except CampusError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.get(
    "/admin/locations",
    dependencies=[Depends(enforce_rate_limit("admin.locations", 60, 60))],
)
def admin_list_locations(
    request: Request,
    include_inactive: bool = Query(default=True),
    actor: Actor = Depends(require_roles("admin")),
) -> dict:
    return {
        "locations": CampusService(get_container(request)).list_locations(
            include_inactive=include_inactive
        )
    }


@router.post(
    "/admin/locations",
    status_code=201,
    dependencies=[Depends(enforce_rate_limit("admin.locations", 30, 60))],
)
def admin_create_location(
    payload: CampusLocationCreateRequest,
    request: Request,
    actor: Actor = Depends(require_roles("admin")),
) -> dict:
    svc = CampusService(get_container(request))
    try:
        return svc.create_location(
            payload.name,
            payload.area_type,
            payload.description,
            payload.latitude,
            payload.longitude,
            actor.user_id,
        )
    except CampusError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.patch(
    "/admin/locations/{location_id}",
    dependencies=[Depends(enforce_rate_limit("admin.locations", 30, 60))],
)
def admin_update_location(
    location_id: str,
    payload: CampusLocationUpdateRequest,
    request: Request,
    actor: Actor = Depends(require_roles("admin")),
) -> dict:
    svc = CampusService(get_container(request))
    try:
        return svc.update_location(
            location_id,
            payload.name,
            payload.area_type,
            payload.description,
            payload.latitude,
            payload.longitude,
            payload.is_active,
            actor.user_id,
        )
    except CampusError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.delete(
    "/admin/locations/{location_id}",
    dependencies=[Depends(enforce_rate_limit("admin.locations", 30, 60))],
)
def admin_delete_location(
    location_id: str,
    request: Request,
    actor: Actor = Depends(require_roles("admin")),
) -> dict:
    svc = CampusService(get_container(request))
    try:
        return svc.delete_location(location_id, actor.user_id)
    except CampusError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


# ------------------------------------------------------------------
# Admin Review Queue & Claim Decisions
# ------------------------------------------------------------------
@router.get(
    "/admin/reports/pending",
    dependencies=[Depends(enforce_rate_limit("admin.review", 60, 60))],
)
def admin_pending_reports(
    request: Request,
    actor: Actor = Depends(require_roles("moderator", "admin")),
) -> dict:
    return CampusService(get_container(request)).list_pending_reports()


@router.post(
    "/admin/reports/{report_type}/{report_id}/review",
    dependencies=[Depends(enforce_rate_limit("admin.review", 60, 60))],
)
def admin_review_report(
    report_type: str,
    report_id: str,
    payload: AdminReportReviewRequest,
    request: Request,
    actor: Actor = Depends(require_roles("moderator", "admin")),
) -> dict:
    svc = CampusService(get_container(request))
    try:
        res = svc.review_report(
            report_type,
            report_id,
            payload.decision,
            payload.reason,
            actor.user_id,
            actor.role,
        )
    except CampusError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    if payload.decision == "approve" and hasattr(request.app.state, "on_report_changed"):
        res["matches_found"] = request.app.state.on_report_changed(report_type, report_id)
    return res


@router.get(
    "/admin/claims",
    dependencies=[Depends(enforce_rate_limit("admin.claims", 60, 60))],
)
def admin_list_claims(
    request: Request,
    actor: Actor = Depends(require_roles("moderator", "admin")),
) -> dict:
    return {"claims": CampusService(get_container(request)).list_admin_claims()}


@router.post(
    "/admin/claims/{claim_id}/decision",
    dependencies=[Depends(enforce_rate_limit("admin.claims", 60, 60))],
)
def admin_decide_claim(
    claim_id: str,
    payload: AdminClaimDecisionRequest,
    request: Request,
    actor: Actor = Depends(require_roles("moderator", "admin")),
) -> dict:
    svc = CampusService(get_container(request))
    try:
        return svc.admin_decide_claim(
            claim_id, payload.decision, payload.reason, actor.user_id, actor.role
        )
    except CampusError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.post(
    "/admin/claims/{claim_id}/handover",
    dependencies=[Depends(enforce_rate_limit("admin.handover", 30, 60))],
)
def admin_record_handover(
    claim_id: str,
    payload: AdminHandoverRecordRequest,
    request: Request,
    actor: Actor = Depends(require_roles("moderator", "admin")),
) -> dict:
    svc = CampusService(get_container(request))
    try:
        return svc.admin_record_handover(claim_id, payload.note, actor.user_id, actor.role)
    except CampusError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
