"""Public platform regions, localities, nearby search, and verified venue workflows."""

from __future__ import annotations

import json
import uuid
from difflib import SequenceMatcher
from typing import Any

from app.core.container import AppContainer
from app.core.geo import fuzz_coordinates, haversine_km
from app.core.security import utcnow

HIGH_RISK_VENUE_KEYWORDS = (
    "railway",
    "metro",
    "airport",
    "bus stand",
    "bus terminal",
    "police",
    "government",
    "bmtc",
    "bmrc",
    "ksrtc",
    "mall",
    "international",
)

VENUE_TYPES = {
    "railway_metro",
    "bus_terminal",
    "mall",
    "college",
    "restaurant",
    "hotel",
    "office",
    "event_organiser",
    "other",
}

VENUE_STATUSES = {"submitted", "under_review", "verified", "rejected", "suspended"}


class VenueError(Exception):
    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


class VenueService:
    def __init__(self, container: AppContainer) -> None:
        self._c = container

    # ------------------------------------------------------------------
    # Regions & Localities (Bengaluru launch, multi-city ready)
    # ------------------------------------------------------------------
    def list_regions(self, include_inactive: bool = False) -> list[dict[str, Any]]:
        if include_inactive:
            rows = self._c.db.fetchall(
                "SELECT id, country, state, city, center_lat, center_lng, default_radius_km, is_active, is_default "
                "FROM regions ORDER BY is_default DESC, city ASC"
            )
        else:
            rows = self._c.db.fetchall(
                "SELECT id, country, state, city, center_lat, center_lng, default_radius_km, is_active, is_default "
                "FROM regions WHERE is_active = 1 ORDER BY is_default DESC, city ASC"
            )
        return [
            {
                **r,
                "is_active": bool(r["is_active"]),
                "is_default": bool(r["is_default"]),
            }
            for r in rows
        ]

    def list_localities(
        self, region_id: str | None = None, include_inactive: bool = False
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if region_id:
            clauses.append("region_id = ?")
            params.append(region_id.strip().lower())
        if not include_inactive:
            clauses.append("is_active = 1")
        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self._c.db.fetchall(
            f"""
            SELECT id, region_id, name, locality_type, landmark_hint, latitude, longitude, is_active
            FROM localities {where_sql}
            ORDER BY name ASC
            """,  # nosec B608 - clauses are fixed parameterized SQL fragments.
            params,
        )
        return [{**r, "is_active": bool(r["is_active"])} for r in rows]

    # ------------------------------------------------------------------
    # Privacy-safe nearby search (Haversine on SQLite; compatible with PostGIS)
    # ------------------------------------------------------------------
    def search_nearby(
        self,
        *,
        report_type: str = "found",
        lat: float | None = None,
        lng: float | None = None,
        radius_km: float = 10.0,
        category: str | None = None,
        locality: str | None = None,
        landmark: str | None = None,
        q: str | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
        limit: int = 40,
    ) -> list[dict[str, Any]]:
        if report_type not in {"lost", "found"}:
            raise VenueError("report_type must be 'lost' or 'found'.", status_code=400)
        radius_km = max(0.5, min(100.0, float(radius_km)))
        limit = max(1, min(100, int(limit)))

        table = "found_reports" if report_type == "found" else "lost_reports"
        time_col = "found_at" if report_type == "found" else "lost_at"
        summary_col = "public_summary" if report_type == "found" else "title"

        clauses = [
            "status IN ('open', 'potential_match', 'verification_pending')",
            "merged_into_id IS NULL",
        ]
        params: list[Any] = []
        if category:
            clauses.append("category = ?")
            params.append(category.strip().lower())
        if locality:
            like = f"%{locality.strip().lower()}%"
            clauses.append(
                "(LOWER(approx_area_name) LIKE ? OR LOWER(COALESCE(locality_id, '')) LIKE ?)"
            )
            params.extend([like, like])
        if landmark:
            clauses.append("LOWER(COALESCE(landmark, '')) LIKE ?")
            params.append(f"%{landmark.strip().lower()}%")
        if q:
            like_q = f"%{q.strip().lower()}%"
            clauses.append(
                f"(LOWER({summary_col}) LIKE ? OR LOWER(category) LIKE ? "
                "OR LOWER(COALESCE(color, '')) LIKE ? OR LOWER(approx_area_name) LIKE ? "
                "OR LOWER(COALESCE(landmark, '')) LIKE ?)"
            )
            params.extend([like_q, like_q, like_q, like_q, like_q])
        if date_from:
            clauses.append(f"{time_col} >= ?")
            params.append(date_from.strip())
        if date_to:
            end_val = date_to.strip()
            if len(end_val) == 10:
                end_val = f"{end_val}T23:59:59.999999+00:00"
            clauses.append(f"{time_col} <= ?")
            params.append(end_val)

        where_sql = " AND ".join(clauses)
        rows = self._c.db.fetchall(
            f"""
            SELECT id, category, {summary_col} AS summary, color, approx_area_name,
                   landmark, locality_id, city, state, country, latitude, longitude,
                   venue_id, {time_col} AS event_time, status
            FROM {table}
            WHERE {where_sql}
            ORDER BY created_at DESC
            LIMIT 250
            """,  # nosec B608 - table/cols/clauses are fixed allow-listed literals.
            params,
        )

        # Lookup which venue_ids are verified so only verified venues show exact pins
        verified_venues = {
            r["id"]
            for r in self._c.db.fetchall(
                "SELECT id FROM venues WHERE verification_status = 'verified'"
            )
        }

        results: list[dict[str, Any]] = []
        for r in rows:
            dist: float | None = None
            if lat is not None and lng is not None:
                dist = haversine_km(lat, lng, float(r["latitude"]), float(r["longitude"]))
                if dist > radius_km:
                    continue
            is_verified_venue = bool(r.get("venue_id") and r["venue_id"] in verified_venues)
            pub_lat, pub_lng = fuzz_coordinates(
                float(r["latitude"]),
                float(r["longitude"]),
                is_verified_venue=is_verified_venue,
            )
            results.append(
                {
                    "id": r["id"],
                    "report_type": report_type,
                    "category": r["category"],
                    "summary": r["summary"],
                    "color": r["color"],
                    "approx_area_name": r["approx_area_name"],
                    "landmark": r.get("landmark"),
                    "locality_id": r.get("locality_id"),
                    "city": r.get("city") or "Bengaluru",
                    "state": r.get("state") or "Karnataka",
                    "country": r.get("country") or "India",
                    "latitude": pub_lat,
                    "longitude": pub_lng,
                    "pin_exact": is_verified_venue,
                    "distance_km": round(dist, 2) if dist is not None else None,
                    "event_date": str(r["event_time"])[:10],
                    "status": r["status"],
                }
            )

        if lat is not None and lng is not None:
            results.sort(
                key=lambda item: item["distance_km"] if item["distance_km"] is not None else 9999.0
            )
        return results[:limit]

    # ------------------------------------------------------------------
    # Venue Registration + Duplicate / Impersonation Checks
    # ------------------------------------------------------------------
    def _detect_venue_flags(
        self,
        *,
        legal_name: str,
        official_email: str,
        registration_ref: str | None,
    ) -> list[str]:
        flags: list[str] = []
        name_low = legal_name.strip().lower()
        for kw in HIGH_RISK_VENUE_KEYWORDS:
            if kw in name_low:
                flags.append(f"high_trust_keyword:{kw}")
                break

        email_domain = (
            official_email.split("@")[-1].strip().lower() if "@" in official_email else ""
        )
        existing = self._c.db.fetchall(
            "SELECT legal_name, official_email, registration_ref FROM venues"
        )
        for row in existing:
            ratio = SequenceMatcher(None, name_low, str(row["legal_name"]).lower()).ratio()
            if ratio >= 0.80:
                flags.append("similar_legal_name")
                break
        for row in existing:
            other_dom = (
                str(row["official_email"]).split("@")[-1].strip().lower()
                if "@" in str(row["official_email"])
                else ""
            )
            if email_domain and other_dom == email_domain:
                flags.append("email_domain_reused")
                break
        if registration_ref and registration_ref.strip():
            ref_low = registration_ref.strip().lower()
            for row in existing:
                if (
                    row["registration_ref"]
                    and str(row["registration_ref"]).strip().lower() == ref_low
                ):
                    flags.append("registration_ref_reused")
                    break
        return flags

    def register_venue(
        self,
        *,
        owner_user_id: str,
        legal_name: str,
        venue_type: str,
        address: str,
        locality_id: str | None,
        latitude: float,
        longitude: float,
        official_email: str,
        official_phone: str | None,
        website: str | None,
        registration_ref: str | None,
        hours: str,
        handover_instructions: str,
        city: str,
        state: str,
        country: str,
        captcha_token: str,
        ip_address: str,
    ) -> dict[str, Any]:
        self._c.captcha.verify(captcha_token, remote_ip=ip_address)
        vtype = venue_type.strip().lower()
        if vtype not in VENUE_TYPES:
            raise VenueError(f"Unsupported venue_type: {venue_type}", status_code=400)

        flags = self._detect_venue_flags(
            legal_name=legal_name,
            official_email=official_email,
            registration_ref=registration_ref,
        )
        venue_id = str(uuid.uuid4())
        now_iso = utcnow().isoformat()
        self._c.db.execute(
            """
            INSERT INTO venues (
                id, owner_user_id, legal_name, venue_type, address, country, state, city,
                locality_id, latitude, longitude, official_email, official_phone, website,
                registration_ref, hours, handover_instructions, verification_status,
                duplicate_flag, flag_reasons, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'submitted', ?, ?, ?, ?)
            """,
            (
                venue_id,
                owner_user_id,
                legal_name.strip(),
                vtype,
                address.strip(),
                country.strip() or "India",
                state.strip() or "Karnataka",
                city.strip() or "Bengaluru",
                locality_id or None,
                float(latitude),
                float(longitude),
                official_email.strip().lower(),
                official_phone.strip() if official_phone else None,
                website.strip() if website else None,
                registration_ref.strip() if registration_ref else None,
                hours.strip(),
                handover_instructions.strip(),
                1 if flags else 0,
                ",".join(flags),
                now_iso,
                now_iso,
            ),
        )
        self._record_venue_history(
            venue_id=venue_id,
            from_status=None,
            to_status="submitted",
            actor_user_id=owner_user_id,
            actor_role="user",
            checklist={},
            reason="Venue registration submitted."
            + (f" Flags: {', '.join(flags)}" if flags else ""),
        )
        self._c.audit.log(
            actor_user_id=owner_user_id,
            actor_role="user",
            action="venue.register",
            resource_type="venue",
            resource_id=venue_id,
            ip_address=ip_address,
            user_agent="api",
            metadata={"flagged": bool(flags)},
        )
        return {
            "id": venue_id,
            "legal_name": legal_name.strip(),
            "verification_status": "submitted",
            "duplicate_flag": bool(flags),
            "flag_reasons": flags,
        }

    def _record_venue_history(
        self,
        *,
        venue_id: str,
        from_status: str | None,
        to_status: str,
        actor_user_id: str | None,
        actor_role: str,
        checklist: dict[str, Any],
        reason: str,
    ) -> None:
        self._c.db.execute(
            """
            INSERT INTO venue_verification_history (
                id, venue_id, from_status, to_status, actor_user_id, actor_role,
                checklist_json, reason, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(uuid.uuid4()),
                venue_id,
                from_status,
                to_status,
                actor_user_id,
                actor_role,
                json.dumps(checklist),
                reason.strip(),
                utcnow().isoformat(),
            ),
        )

    # ------------------------------------------------------------------
    # Public Venue Directory & Profile (zero private data)
    # ------------------------------------------------------------------
    def list_public_venues(
        self, city: str | None = None, venue_type: str | None = None
    ) -> list[dict[str, Any]]:
        clauses = ["verification_status = 'verified'"]
        params: list[Any] = []
        if city:
            clauses.append("LOWER(city) = ?")
            params.append(city.strip().lower())
        if venue_type:
            clauses.append("venue_type = ?")
            params.append(venue_type.strip().lower())
        where_sql = " AND ".join(clauses)
        rows = self._c.db.fetchall(
            f"""
            SELECT id, legal_name, venue_type, city, state, country, locality_id,
                   latitude, longitude, hours, handover_instructions, verified_at
            FROM venues
            WHERE {where_sql}
            ORDER BY legal_name ASC
            """,  # nosec B608 - clauses are fixed parameterized SQL fragments.
            params,
        )
        return [{**r, "verified": True} for r in rows]

    def get_public_venue(self, venue_id: str) -> dict[str, Any]:
        row = self._c.db.fetchone(
            """
            SELECT id, legal_name, venue_type, city, state, country, locality_id,
                   latitude, longitude, hours, handover_instructions, verified_at
            FROM venues
            WHERE id = ? AND verification_status = 'verified'
            """,
            (venue_id,),
        )
        if not row:
            raise VenueError("Verified venue not found.", status_code=404)
        return {**row, "verified": True}

    # ------------------------------------------------------------------
    # Authorization helper: strictly requires VERIFIED venue + owner/active staff
    # ------------------------------------------------------------------
    def _require_verified_venue_access(
        self, venue_id: str, actor_user_id: str, actor_role: str
    ) -> dict[str, Any]:
        venue = self._c.db.fetchone("SELECT * FROM venues WHERE id = ?", (venue_id,))
        if not venue:
            raise VenueError("Venue not found.", status_code=404)
        if actor_role == "admin":
            return venue
        if venue["verification_status"] != "verified":
            raise VenueError(
                "Venue account has no powers until verified by a platform admin.",
                status_code=403,
            )
        if venue["owner_user_id"] == actor_user_id:
            return venue
        staff = self._c.db.fetchone(
            "SELECT id FROM venue_staff WHERE venue_id = ? AND user_id = ? AND status = 'active'",
            (venue_id, actor_user_id),
        )
        if not staff:
            raise VenueError("Forbidden: you are not authorised for this venue.", status_code=403)
        return venue

    def list_my_venues(self, actor_user_id: str) -> list[dict[str, Any]]:
        rows = self._c.db.fetchall(
            """
            SELECT DISTINCT v.id, v.legal_name, v.venue_type, v.city, v.locality_id,
                   v.verification_status, v.duplicate_flag, v.hours, v.handover_instructions,
                   v.created_at, v.verified_at
            FROM venues v
            LEFT JOIN venue_staff s ON s.venue_id = v.id AND s.status = 'active'
            WHERE v.owner_user_id = ? OR s.user_id = ?
            ORDER BY v.created_at DESC
            """,
            (actor_user_id, actor_user_id),
        )
        return [{**r, "duplicate_flag": bool(r["duplicate_flag"])} for r in rows]

    # ------------------------------------------------------------------
    # Verified Venue Inventory & Authorised Staff
    # ------------------------------------------------------------------
    def list_inventory(
        self, venue_id: str, actor_user_id: str, actor_role: str
    ) -> list[dict[str, Any]]:
        self._require_verified_venue_access(venue_id, actor_user_id, actor_role)
        return self._c.db.fetchall(
            """
            SELECT id, venue_id, found_report_id, item_summary, category, storage_location,
                   received_by_name, received_at, status, notes, created_at, updated_at
            FROM venue_inventory
            WHERE venue_id = ?
            ORDER BY created_at DESC
            """,
            (venue_id,),
        )

    def add_inventory_item(
        self,
        *,
        venue_id: str,
        actor_user_id: str,
        actor_role: str,
        item_summary: str,
        category: str,
        storage_location: str,
        received_by_name: str,
        found_report_id: str | None = None,
        notes: str = "",
        ip_address: str = "127.0.0.1",
    ) -> dict[str, Any]:
        self._require_verified_venue_access(venue_id, actor_user_id, actor_role)
        item_id = str(uuid.uuid4())
        now_iso = utcnow().isoformat()
        self._c.db.execute(
            """
            INSERT INTO venue_inventory (
                id, venue_id, found_report_id, item_summary, category, storage_location,
                received_by_name, received_at, status, notes, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'in_custody', ?, ?, ?)
            """,
            (
                item_id,
                venue_id,
                found_report_id or None,
                item_summary.strip(),
                category.strip().lower(),
                storage_location.strip(),
                received_by_name.strip(),
                now_iso,
                notes.strip(),
                now_iso,
                now_iso,
            ),
        )
        self._c.audit.log(
            actor_user_id=actor_user_id,
            actor_role=actor_role,
            action="venue.inventory.add",
            resource_type="venue_inventory",
            resource_id=item_id,
            ip_address=ip_address,
            user_agent="api",
            metadata={},
        )
        return {
            "id": item_id,
            "venue_id": venue_id,
            "item_summary": item_summary.strip(),
            "status": "in_custody",
        }

    def list_staff(
        self, venue_id: str, actor_user_id: str, actor_role: str
    ) -> list[dict[str, Any]]:
        self._require_verified_venue_access(venue_id, actor_user_id, actor_role)
        return self._c.db.fetchall(
            """
            SELECT id, venue_id, invited_email, staff_role, status, created_at
            FROM venue_staff
            WHERE venue_id = ?
            ORDER BY created_at DESC
            """,
            (venue_id,),
        )

    def invite_staff(
        self,
        *,
        venue_id: str,
        actor_user_id: str,
        actor_role: str,
        invited_email: str,
        staff_role: str,
        ip_address: str = "127.0.0.1",
    ) -> dict[str, Any]:
        venue = self._require_verified_venue_access(venue_id, actor_user_id, actor_role)
        if actor_role != "admin" and venue["owner_user_id"] != actor_user_id:
            raise VenueError("Only the venue owner can invite staff.", status_code=403)
        if staff_role not in {"manager", "front_desk"}:
            raise VenueError("staff_role must be 'manager' or 'front_desk'.", status_code=400)
        email_norm = invited_email.strip().lower()
        existing_user = self._c.db.fetchone("SELECT id FROM users WHERE email = ?", (email_norm,))
        staff_id = str(uuid.uuid4())
        now_iso = utcnow().isoformat()
        self._c.db.execute(
            """
            INSERT INTO venue_staff (
                id, venue_id, user_id, invited_email, staff_role, status, invited_by,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                staff_id,
                venue_id,
                existing_user["id"] if existing_user else None,
                email_norm,
                staff_role,
                "active" if existing_user else "invited",
                actor_user_id,
                now_iso,
                now_iso,
            ),
        )
        self._c.audit.log(
            actor_user_id=actor_user_id,
            actor_role=actor_role,
            action="venue.staff.invite",
            resource_type="venue_staff",
            resource_id=staff_id,
            ip_address=ip_address,
            user_agent="api",
            metadata={},
        )
        return {
            "id": staff_id,
            "venue_id": venue_id,
            "invited_email": email_norm,
            "staff_role": staff_role,
            "status": "active" if existing_user else "invited",
        }

    def remove_staff(
        self,
        *,
        venue_id: str,
        staff_id: str,
        actor_user_id: str,
        actor_role: str,
        ip_address: str = "127.0.0.1",
    ) -> dict[str, Any]:
        venue = self._require_verified_venue_access(venue_id, actor_user_id, actor_role)
        if actor_role != "admin" and venue["owner_user_id"] != actor_user_id:
            raise VenueError("Only the venue owner can remove staff.", status_code=403)
        row = self._c.db.fetchone(
            "SELECT id FROM venue_staff WHERE id = ? AND venue_id = ?", (staff_id, venue_id)
        )
        if not row:
            raise VenueError("Staff member not found.", status_code=404)
        self._c.db.execute(
            "UPDATE venue_staff SET status = 'removed', updated_at = ? WHERE id = ?",
            (utcnow().isoformat(), staff_id),
        )
        self._c.audit.log(
            actor_user_id=actor_user_id,
            actor_role=actor_role,
            action="venue.staff.remove",
            resource_type="venue_staff",
            resource_id=staff_id,
            ip_address=ip_address,
            user_agent="api",
            metadata={},
        )
        return {"id": staff_id, "status": "removed"}

    # ------------------------------------------------------------------
    # Admin Venue Review & Verification Checklist (MFA enforced at router)
    # ------------------------------------------------------------------
    def admin_list_venues(self, status: str | None = None) -> list[dict[str, Any]]:
        if status:
            rows = self._c.db.fetchall(
                "SELECT * FROM venues WHERE verification_status = ? ORDER BY duplicate_flag DESC, created_at DESC",
                (status.strip().lower(),),
            )
        else:
            rows = self._c.db.fetchall(
                "SELECT * FROM venues ORDER BY duplicate_flag DESC, created_at DESC"
            )
        return [{**r, "duplicate_flag": bool(r["duplicate_flag"])} for r in rows]

    def admin_review_venue(
        self,
        *,
        venue_id: str,
        decision: str,
        reason: str,
        checklist: dict[str, bool],
        actor_user_id: str,
        actor_role: str,
        ip_address: str = "127.0.0.1",
    ) -> dict[str, Any]:
        target_status = decision.strip().lower()
        if target_status not in {"under_review", "verified", "rejected", "suspended"}:
            raise VenueError("Invalid venue review decision.", status_code=400)
        venue = self._c.db.fetchone("SELECT * FROM venues WHERE id = ?", (venue_id,))
        if not venue:
            raise VenueError("Venue not found.", status_code=404)

        if target_status == "verified":
            required_checks = ("email_domain_verified", "document_reviewed", "callback_confirmed")
            missing = [k for k in required_checks if not checklist.get(k)]
            if missing:
                raise VenueError(
                    f"All verification checklist items must be confirmed before verifying: {', '.join(missing)}.",
                    status_code=400,
                )

        now_iso = utcnow().isoformat()
        self._c.db.execute(
            """
            UPDATE venues
            SET verification_status = ?,
                verified_by = ?,
                verified_at = ?,
                verification_note = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (
                target_status,
                actor_user_id,
                now_iso if target_status == "verified" else venue.get("verified_at"),
                reason.strip(),
                now_iso,
                venue_id,
            ),
        )
        if target_status == "verified":
            self._c.db.execute(
                "UPDATE users SET role = 'venue', updated_at = ? WHERE id = ? AND role = 'user'",
                (now_iso, venue["owner_user_id"]),
            )
        self._record_venue_history(
            venue_id=venue_id,
            from_status=venue["verification_status"],
            to_status=target_status,
            actor_user_id=actor_user_id,
            actor_role=actor_role,
            checklist=checklist,
            reason=reason,
        )
        self._c.audit.log(
            actor_user_id=actor_user_id,
            actor_role=actor_role,
            action=f"admin.venue.{target_status}",
            resource_type="venue",
            resource_id=venue_id,
            ip_address=ip_address,
            user_agent="api",
            metadata={},
        )
        return {
            "id": venue_id,
            "verification_status": target_status,
            "reason": reason.strip(),
            "verified_at": now_iso if target_status == "verified" else venue.get("verified_at"),
        }
