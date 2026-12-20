"""Public platform regions, localities, nearby search, and verified venue API routes."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field

from app.api.dependencies import (
    Actor,
    enforce_rate_limit,
    get_client_ip,
    get_container,
    get_current_user,
    require_csrf,
    require_roles,
)
from app.services.venue_service import VenueError, VenueService

router = APIRouter(prefix="/api/v1", tags=["public-platform-and-venues"])


class VenueRegisterRequest(BaseModel):
    legal_name: str = Field(..., min_length=3, max_length=160)
    venue_type: Literal[
        "railway_metro",
        "bus_terminal",
        "mall",
        "college",
        "restaurant",
        "hotel",
        "office",
        "event_organiser",
        "other",
    ]
    address: str = Field(..., min_length=5, max_length=300)
    locality_id: str | None = Field(default=None, max_length=64)
    city: str = Field(default="Bengaluru", max_length=80)
    state: str = Field(default="Karnataka", max_length=80)
    country: str = Field(default="India", max_length=80)
    latitude: float = Field(..., ge=-90.0, le=90.0)
    longitude: float = Field(..., ge=-180.0, le=180.0)
    official_email: str = Field(..., min_length=5, max_length=160)
    official_phone: str | None = Field(default=None, max_length=32)
    website: str | None = Field(default=None, max_length=200)
    registration_ref: str | None = Field(default=None, max_length=120)
    hours: str = Field(default="", max_length=200)
    handover_instructions: str = Field(default="", max_length=400)
    captcha_token: str = Field(..., min_length=1, max_length=2048)


class VenueInventoryCreateRequest(BaseModel):
    item_summary: str = Field(..., min_length=3, max_length=160)
    category: str = Field(..., min_length=2, max_length=40)
    storage_location: str = Field(..., min_length=2, max_length=120)
    received_by_name: str = Field(..., min_length=2, max_length=100)
    found_report_id: str | None = Field(default=None, max_length=64)
    notes: str = Field(default="", max_length=400)


class VenueStaffInviteRequest(BaseModel):
    invited_email: str = Field(..., min_length=5, max_length=160)
    staff_role: Literal["manager", "front_desk"]


class AdminVenueReviewRequest(BaseModel):
    decision: Literal["under_review", "verified", "rejected", "suspended"]
    reason: str = Field(..., min_length=3, max_length=400)
    email_domain_verified: bool = False
    document_reviewed: bool = False
    callback_confirmed: bool = False


# ------------------------------------------------------------------
# Public Regions, Localities & Nearby Search
# ------------------------------------------------------------------
@router.get("/regions", dependencies=[Depends(enforce_rate_limit("platform.regions", 120, 60))])
def list_regions(request: Request) -> dict:
    return {"regions": VenueService(get_container(request)).list_regions()}


@router.get(
    "/localities", dependencies=[Depends(enforce_rate_limit("platform.localities", 120, 60))]
)
def list_localities(
    request: Request,
    region_id: str | None = Query(default=None, max_length=64),
) -> dict:
    return {"localities": VenueService(get_container(request)).list_localities(region_id=region_id)}


@router.get("/search/nearby", dependencies=[Depends(enforce_rate_limit("platform.nearby", 60, 60))])
def search_nearby(
    request: Request,
    report_type: str = Query(default="found"),
    lat: float | None = Query(default=None, ge=-90.0, le=90.0),
    lng: float | None = Query(default=None, ge=-180.0, le=180.0),
    radius_km: float = Query(default=10.0, ge=0.5, le=100.0),
    category: str | None = Query(default=None, max_length=40),
    locality: str | None = Query(default=None, max_length=120),
    landmark: str | None = Query(default=None, max_length=120),
    q: str | None = Query(default=None, max_length=120),
    date_from: str | None = Query(default=None, max_length=40),
    date_to: str | None = Query(default=None, max_length=40),
    limit: int = Query(default=40, ge=1, le=100),
) -> dict:
    svc = VenueService(get_container(request))
    try:
        items = svc.search_nearby(
            report_type=report_type,
            lat=lat,
            lng=lng,
            radius_km=radius_km,
            category=category,
            locality=locality,
            landmark=landmark,
            q=q,
            date_from=date_from,
            date_to=date_to,
            limit=limit,
        )
        return {"items": items, "count": len(items)}
    except VenueError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


# ------------------------------------------------------------------
# Public Venue Directory & Registration
# ------------------------------------------------------------------
@router.get("/venues/public", dependencies=[Depends(enforce_rate_limit("venues.public", 120, 60))])
def list_public_venues(
    request: Request,
    city: str | None = Query(default=None, max_length=80),
    venue_type: str | None = Query(default=None, max_length=40),
) -> dict:
    return {
        "venues": VenueService(get_container(request)).list_public_venues(
            city=city, venue_type=venue_type
        )
    }


@router.get(
    "/venues/{venue_id}/public",
    dependencies=[Depends(enforce_rate_limit("venues.public", 120, 60))],
)
def get_public_venue(venue_id: str, request: Request) -> dict:
    try:
        return VenueService(get_container(request)).get_public_venue(venue_id)
    except VenueError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.post(
    "/venues/register",
    status_code=201,
    dependencies=[Depends(enforce_rate_limit("venues.register", 5, 3600))],
)
def register_venue(
    payload: VenueRegisterRequest,
    request: Request,
    actor: Actor = Depends(require_csrf),
) -> dict:
    svc = VenueService(get_container(request))
    try:
        return svc.register_venue(
            owner_user_id=actor.user_id,
            legal_name=payload.legal_name,
            venue_type=payload.venue_type,
            address=payload.address,
            locality_id=payload.locality_id,
            latitude=payload.latitude,
            longitude=payload.longitude,
            official_email=payload.official_email,
            official_phone=payload.official_phone,
            website=payload.website,
            registration_ref=payload.registration_ref,
            hours=payload.hours,
            handover_instructions=payload.handover_instructions,
            city=payload.city,
            state=payload.state,
            country=payload.country,
            captcha_token=payload.captcha_token,
            ip_address=get_client_ip(request),
        )
    except VenueError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


# ------------------------------------------------------------------
# Verified Venue Workspace (strict object-level + verified checks)
# ------------------------------------------------------------------
@router.get("/venues/mine", dependencies=[Depends(enforce_rate_limit("venues.mine", 60, 60))])
def list_my_venues(request: Request, actor: Actor = Depends(get_current_user)) -> dict:
    return {"venues": VenueService(get_container(request)).list_my_venues(actor.user_id)}


@router.get(
    "/venues/{venue_id}/inventory",
    dependencies=[Depends(enforce_rate_limit("venues.inv", 60, 60))],
)
def list_venue_inventory(
    venue_id: str,
    request: Request,
    actor: Actor = Depends(get_current_user),
) -> dict:
    try:
        return {
            "items": VenueService(get_container(request)).list_inventory(
                venue_id, actor.user_id, actor.role
            )
        }
    except VenueError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.post(
    "/venues/{venue_id}/inventory",
    status_code=201,
    dependencies=[Depends(enforce_rate_limit("venues.inv.write", 30, 60))],
)
def add_venue_inventory(
    venue_id: str,
    payload: VenueInventoryCreateRequest,
    request: Request,
    actor: Actor = Depends(require_csrf),
) -> dict:
    try:
        return VenueService(get_container(request)).add_inventory_item(
            venue_id=venue_id,
            actor_user_id=actor.user_id,
            actor_role=actor.role,
            item_summary=payload.item_summary,
            category=payload.category,
            storage_location=payload.storage_location,
            received_by_name=payload.received_by_name,
            found_report_id=payload.found_report_id,
            notes=payload.notes,
            ip_address=get_client_ip(request),
        )
    except VenueError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.get(
    "/venues/{venue_id}/staff",
    dependencies=[Depends(enforce_rate_limit("venues.staff", 60, 60))],
)
def list_venue_staff(
    venue_id: str,
    request: Request,
    actor: Actor = Depends(get_current_user),
) -> dict:
    try:
        return {
            "staff": VenueService(get_container(request)).list_staff(
                venue_id, actor.user_id, actor.role
            )
        }
    except VenueError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.post(
    "/venues/{venue_id}/staff",
    status_code=201,
    dependencies=[Depends(enforce_rate_limit("venues.staff.write", 20, 60))],
)
def invite_venue_staff(
    venue_id: str,
    payload: VenueStaffInviteRequest,
    request: Request,
    actor: Actor = Depends(require_csrf),
) -> dict:
    try:
        return VenueService(get_container(request)).invite_staff(
            venue_id=venue_id,
            actor_user_id=actor.user_id,
            actor_role=actor.role,
            invited_email=payload.invited_email,
            staff_role=payload.staff_role,
            ip_address=get_client_ip(request),
        )
    except VenueError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.delete(
    "/venues/{venue_id}/staff/{staff_id}",
    dependencies=[Depends(enforce_rate_limit("venues.staff.write", 20, 60))],
)
def remove_venue_staff(
    venue_id: str,
    staff_id: str,
    request: Request,
    actor: Actor = Depends(require_csrf),
) -> dict:
    try:
        return VenueService(get_container(request)).remove_staff(
            venue_id=venue_id,
            staff_id=staff_id,
            actor_user_id=actor.user_id,
            actor_role=actor.role,
            ip_address=get_client_ip(request),
        )
    except VenueError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


# ------------------------------------------------------------------
# Admin Venue Verification (Admin + MFA required)
# ------------------------------------------------------------------
@router.get("/admin/venues", dependencies=[Depends(enforce_rate_limit("admin.venues", 60, 60))])
def admin_list_venues(
    request: Request,
    status: str | None = Query(default=None, max_length=40),
    actor: Actor = Depends(require_roles("admin")),
) -> dict:
    return {"venues": VenueService(get_container(request)).admin_list_venues(status=status)}


@router.post(
    "/admin/venues/{venue_id}/review",
    dependencies=[Depends(enforce_rate_limit("admin.venues.review", 30, 60))],
)
def admin_review_venue(
    venue_id: str,
    payload: AdminVenueReviewRequest,
    request: Request,
    actor: Actor = Depends(require_roles("admin")),
) -> dict:
    try:
        return VenueService(get_container(request)).admin_review_venue(
            venue_id=venue_id,
            decision=payload.decision,
            reason=payload.reason,
            checklist={
                "email_domain_verified": payload.email_domain_verified,
                "document_reviewed": payload.document_reviewed,
                "callback_confirmed": payload.callback_confirmed,
            },
            actor_user_id=actor.user_id,
            actor_role=actor.role,
            ip_address=get_client_ip(request),
        )
    except VenueError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
