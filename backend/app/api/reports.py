"""Lost & Found report creation, image uploads, public safe browsing, and private signed media."""

from __future__ import annotations

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
)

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
    FoundReportCreate,
    FoundReportUpdate,
    LostReportCreate,
    LostReportUpdate,
)
from app.services.report_service import ReportError, ReportService

router = APIRouter(prefix="/api/v1", tags=["reports"])


@router.post("/reports/lost", status_code=201)
def create_lost_report(
    payload: LostReportCreate,
    request: Request,
    actor: Actor = Depends(
        enforce_user_rate_limit("reports.create", limit=15, window_seconds=3600)
    ),
) -> dict:
    container = get_container(request)
    svc = ReportService(container)
    try:
        res = svc.create_lost_report(
            user_id=actor.user_id,
            role=actor.role,
            payload=payload,
            ip_address=get_client_ip(request),
            user_agent=request.headers.get("User-Agent"),
        )
    except ReportError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    # Phase 2 hook: run matching job automatically when service is available
    if hasattr(request.app.state, "on_report_changed"):
        res["matches_found"] = request.app.state.on_report_changed("lost", res["id"])
    return res


@router.post("/reports/found", status_code=201)
def create_found_report(
    payload: FoundReportCreate,
    request: Request,
    actor: Actor = Depends(
        enforce_user_rate_limit("reports.create", limit=15, window_seconds=3600)
    ),
) -> dict:
    container = get_container(request)
    svc = ReportService(container)
    try:
        res = svc.create_found_report(
            user_id=actor.user_id,
            role=actor.role,
            payload=payload,
            ip_address=get_client_ip(request),
            user_agent=request.headers.get("User-Agent"),
        )
    except ReportError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    if hasattr(request.app.state, "on_report_changed"):
        res["matches_found"] = request.app.state.on_report_changed("found", res["id"])
    return res


@router.post("/reports/{report_type}/{report_id}/images", status_code=201)
async def upload_report_image(
    report_type: str,
    report_id: str,
    request: Request,
    file: UploadFile = File(...),
    mask_sensitive_document: bool = Form(default=False),
    actor: Actor = Depends(
        enforce_user_rate_limit("reports.upload", limit=25, window_seconds=3600)
    ),
) -> dict:
    raw_bytes = await file.read(5 * 1024 * 1024 + 1024)
    svc = ReportService(get_container(request))
    try:
        res = svc.upload_image(
            report_type=report_type,
            report_id=report_id,
            actor_user_id=actor.user_id,
            actor_role=actor.role,
            raw_bytes=raw_bytes,
            mask_sensitive_document=mask_sensitive_document,
            ip_address=get_client_ip(request),
        )
    except ReportError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    if hasattr(request.app.state, "on_report_changed"):
        request.app.state.on_report_changed(report_type, report_id)
    return res


@router.get(
    "/reports/found/public",
    dependencies=[Depends(enforce_rate_limit("reports.public", 60, 60))],
)
def list_public_found(
    request: Request,
    category: str | None = Query(default=None),
    q: str | None = Query(default=None, max_length=120),
    area: str | None = Query(default=None, max_length=120),
    date_from: str | None = Query(default=None, max_length=40),
    date_to: str | None = Query(default=None, max_length=40),
    limit: int = Query(default=30, ge=1, le=100),
) -> dict:
    svc = ReportService(get_container(request))
    return {
        "items": svc.list_public_found(
            category=category,
            q=q,
            area=area,
            date_from=date_from,
            date_to=date_to,
            limit=limit,
        )
    }


@router.get(
    "/reports/lost/public",
    dependencies=[Depends(enforce_rate_limit("reports.public", 60, 60))],
)
def list_public_lost(
    request: Request,
    category: str | None = Query(default=None),
    q: str | None = Query(default=None, max_length=120),
    area: str | None = Query(default=None, max_length=120),
    date_from: str | None = Query(default=None, max_length=40),
    date_to: str | None = Query(default=None, max_length=40),
    limit: int = Query(default=30, ge=1, le=100),
) -> dict:
    svc = ReportService(get_container(request))
    return {
        "items": svc.list_public_lost(
            category=category,
            q=q,
            area=area,
            date_from=date_from,
            date_to=date_to,
            limit=limit,
        )
    }


@router.get("/reports/mine", dependencies=[Depends(enforce_rate_limit("reports.mine", 60, 60))])
def list_my_reports(request: Request, actor: Actor = Depends(get_current_user)) -> dict:
    svc = ReportService(get_container(request))
    return svc.list_my_reports(actor.user_id)


@router.get(
    "/reports/lost/{report_id}",
    dependencies=[Depends(enforce_rate_limit("reports.detail", 60, 60))],
)
def get_lost_report(
    report_id: str, request: Request, actor: Actor = Depends(get_current_user)
) -> dict:
    svc = ReportService(get_container(request))
    try:
        return svc.get_lost_report_detail(report_id, actor.user_id, actor.role)
    except ReportError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.get(
    "/reports/found/{report_id}",
    dependencies=[Depends(enforce_rate_limit("reports.detail", 60, 60))],
)
def get_found_report(
    report_id: str, request: Request, actor: Actor = Depends(get_current_user)
) -> dict:
    svc = ReportService(get_container(request))
    try:
        return svc.get_found_report_detail(report_id, actor.user_id, actor.role)
    except ReportError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.patch(
    "/reports/lost/{report_id}",
    dependencies=[Depends(enforce_rate_limit("reports.edit", 30, 3600))],
)
def update_lost_report(
    report_id: str,
    payload: LostReportUpdate,
    request: Request,
    actor: Actor = Depends(require_csrf),
) -> dict:
    svc = ReportService(get_container(request))
    try:
        res = svc.update_lost_report(
            report_id, actor.user_id, actor.role, payload, get_client_ip(request)
        )
    except ReportError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    if hasattr(request.app.state, "on_report_changed"):
        res["matches_found"] = request.app.state.on_report_changed("lost", report_id)
    return res


@router.patch(
    "/reports/found/{report_id}",
    dependencies=[Depends(enforce_rate_limit("reports.edit", 30, 3600))],
)
def update_found_report(
    report_id: str,
    payload: FoundReportUpdate,
    request: Request,
    actor: Actor = Depends(require_csrf),
) -> dict:
    svc = ReportService(get_container(request))
    try:
        res = svc.update_found_report(
            report_id, actor.user_id, actor.role, payload, get_client_ip(request)
        )
    except ReportError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    if hasattr(request.app.state, "on_report_changed"):
        res["matches_found"] = request.app.state.on_report_changed("found", report_id)
    return res


@router.get("/media/{image_id}", dependencies=[Depends(enforce_rate_limit("media.read", 120, 60))])
def fetch_private_media(
    image_id: str,
    request: Request,
    exp: int = Query(...),
    sig: str = Query(...),
    actor: Actor = Depends(get_current_user),
) -> Response:
    svc = ReportService(get_container(request))
    try:
        data, mime_type = svc.get_authorized_media(image_id, exp, sig, actor.user_id, actor.role)
    except ReportError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return Response(
        content=data, media_type=mime_type, headers={"X-Content-Type-Options": "nosniff"}
    )
