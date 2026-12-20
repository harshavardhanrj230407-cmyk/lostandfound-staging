"""Profile (DPDP/GDPR) and Admin/Moderation endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from app.api.dependencies import (
    Actor,
    enforce_rate_limit,
    get_client_ip,
    get_container,
    get_current_user,
    require_csrf,
    require_roles,
)
from app.schemas.models import (
    AdminFlagResolveRequest,
    AdminMatchOverrideRequest,
    AdminMergeReportsRequest,
    AdminUserActionRequest,
    FlagCreateRequest,
    ProfileUpdateRequest,
)
from app.services.admin_service import AdminError, AdminRetentionService

router = APIRouter(prefix="/api/v1", tags=["profile-and-admin"])


# ------------------------------------------------------------------
# User Profile, DPDP Export / Erasure, User Flagging
# ------------------------------------------------------------------
@router.get("/profile", dependencies=[Depends(enforce_rate_limit("profile.get", 60, 60))])
def get_profile(request: Request, actor: Actor = Depends(get_current_user)) -> dict:
    svc = AdminRetentionService(get_container(request))
    try:
        return svc.get_profile(actor.user_id)
    except AdminError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.patch("/profile", dependencies=[Depends(enforce_rate_limit("profile.update", 20, 60))])
def update_profile(
    payload: ProfileUpdateRequest,
    request: Request,
    actor: Actor = Depends(require_csrf),
) -> dict:
    svc = AdminRetentionService(get_container(request))
    try:
        return svc.update_profile(
            actor.user_id,
            payload.full_name,
            payload.phone,
            payload.address,
            payload.marketing_consent,
        )
    except AdminError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.get(
    "/profile/export", dependencies=[Depends(enforce_rate_limit("profile.export", 5, 3600))]
)
def export_my_data(request: Request, actor: Actor = Depends(get_current_user)) -> dict:
    svc = AdminRetentionService(get_container(request))
    try:
        return svc.export_user_data(actor.user_id, get_client_ip(request))
    except AdminError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.delete("/profile", dependencies=[Depends(enforce_rate_limit("profile.delete", 3, 3600))])
def delete_my_account(request: Request, actor: Actor = Depends(require_csrf)) -> dict:
    svc = AdminRetentionService(get_container(request))
    try:
        return svc.delete_user_account(actor.user_id, get_client_ip(request))
    except AdminError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.post(
    "/flags", status_code=201, dependencies=[Depends(enforce_rate_limit("flags.create", 15, 3600))]
)
def create_flag(
    payload: FlagCreateRequest,
    request: Request,
    actor: Actor = Depends(require_csrf),
) -> dict:
    svc = AdminRetentionService(get_container(request))
    return svc.create_user_flag(
        actor.user_id, payload.target_type, payload.target_id, payload.reason
    )


# ------------------------------------------------------------------
# Admin & Moderator Endpoints (RBAC + Admin MFA enforced)
# ------------------------------------------------------------------
@router.get("/admin/moderation", dependencies=[Depends(enforce_rate_limit("admin.mod", 60, 60))])
def moderation_queue(
    request: Request,
    actor: Actor = Depends(require_roles("moderator", "admin")),
) -> dict:
    return AdminRetentionService(get_container(request)).get_moderation_queue()


@router.post(
    "/admin/flags/{flag_id}/resolve",
    dependencies=[Depends(enforce_rate_limit("admin.flag", 60, 60))],
)
def resolve_flag(
    flag_id: str,
    payload: AdminFlagResolveRequest,
    request: Request,
    actor: Actor = Depends(require_roles("moderator", "admin")),
) -> dict:
    svc = AdminRetentionService(get_container(request))
    try:
        return svc.resolve_flag(
            flag_id, actor.user_id, actor.role, payload.status, payload.resolution_note
        )
    except AdminError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.post(
    "/admin/users/{user_id}/status",
    dependencies=[Depends(enforce_rate_limit("admin.user", 30, 60))],
)
def set_user_status(
    user_id: str,
    payload: AdminUserActionRequest,
    request: Request,
    actor: Actor = Depends(require_roles("admin")),
) -> dict:
    svc = AdminRetentionService(get_container(request))
    try:
        return svc.set_user_status(
            user_id, payload.status, payload.reason, actor.user_id, get_client_ip(request)
        )
    except AdminError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.post(
    "/admin/reports/merge", dependencies=[Depends(enforce_rate_limit("admin.merge", 30, 60))]
)
def merge_duplicates(
    payload: AdminMergeReportsRequest,
    request: Request,
    actor: Actor = Depends(require_roles("admin")),
) -> dict:
    svc = AdminRetentionService(get_container(request))
    try:
        return svc.merge_duplicate_reports(
            payload.report_type,
            payload.primary_id,
            payload.duplicate_id,
            payload.reason,
            actor.user_id,
            get_client_ip(request),
        )
    except AdminError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.post(
    "/admin/matches/{match_id}/override",
    dependencies=[Depends(enforce_rate_limit("admin.match", 30, 60))],
)
def override_match(
    match_id: str,
    payload: AdminMatchOverrideRequest,
    request: Request,
    actor: Actor = Depends(require_roles("admin")),
) -> dict:
    svc = AdminRetentionService(get_container(request))
    try:
        return svc.override_match(
            match_id, payload.action, payload.reason, actor.user_id, get_client_ip(request)
        )
    except AdminError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.get("/admin/audit-logs", dependencies=[Depends(enforce_rate_limit("admin.audit", 60, 60))])
def get_audit_logs(
    request: Request,
    limit: int = Query(default=100, ge=1, le=500),
    actor: Actor = Depends(require_roles("admin")),
) -> dict:
    return AdminRetentionService(get_container(request)).get_audit_logs(limit=limit)


@router.get(
    "/admin/analytics", dependencies=[Depends(enforce_rate_limit("admin.analytics", 60, 60))]
)
def get_analytics(
    request: Request,
    actor: Actor = Depends(require_roles("admin")),
) -> dict:
    return AdminRetentionService(get_container(request)).get_analytics()


@router.post(
    "/admin/retention/purge", dependencies=[Depends(enforce_rate_limit("admin.purge", 10, 3600))]
)
def purge_retention(
    request: Request,
    actor: Actor = Depends(require_roles("admin")),
) -> dict:
    res = AdminRetentionService(get_container(request)).purge_expired_retention()
    get_container(request).audit.log(
        action="admin.retention.purge",
        resource_type="retention",
        resource_id="batch",
        actor_user_id=actor.user_id,
        actor_role="admin",
        ip_address=get_client_ip(request),
        metadata=res,
    )
    return res
