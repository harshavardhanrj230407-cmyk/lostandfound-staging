"""Campus configuration, report review workflow, status history, and admin claim decisions."""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

from app.core.container import AppContainer
from app.core.security import utcnow

STATUS_LABELS: dict[str, str] = {
    "pending_review": "Submitted/Pending Review",
    "open": "Approved/Published",
    "potential_match": "Approved/Published",
    "verification_pending": "Claim Submitted/Verification in Progress",
    "passed_awaiting_finder": "Claim Submitted/Verification in Progress",
    "passed_awaiting_admin": "Claim Submitted/Verification in Progress",
    "verified": "Claim Submitted/Verification in Progress",
    "handover_scheduled": "Claim Submitted/Verification in Progress",
    "returned_closed": "Returned to Owner/Closed",
    "rejected": "Rejected",
    "admin_declined": "Rejected",
    "expired": "Expired",
    "disputed": "Disputed",
}

REPORT_TABLES = {"lost": "lost_reports", "found": "found_reports"}


def status_label(status: str) -> str:
    return STATUS_LABELS.get(status, status)


class CampusError(Exception):
    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


class CampusService:
    def __init__(self, container: AppContainer) -> None:
        self._c = container

    # ------------------------------------------------------------------
    # Status History
    # ------------------------------------------------------------------
    def record_status_history(
        self,
        report_type: str,
        report_id: str,
        from_status: str | None,
        to_status: str,
        actor_user_id: str | None,
        actor_role: str,
        reason: str = "",
    ) -> str:
        if report_type not in REPORT_TABLES:
            raise CampusError("Invalid report_type.", status_code=400)
        hid = str(uuid.uuid4())
        self._c.db.execute(
            """
            INSERT INTO report_status_history (
                id, report_type, report_id, from_status, to_status,
                actor_user_id, actor_role, reason, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                hid,
                report_type,
                report_id,
                from_status,
                to_status,
                actor_user_id,
                actor_role,
                reason.strip(),
                utcnow().isoformat(),
            ),
        )
        return hid

    def get_status_history(
        self,
        report_type: str,
        report_id: str,
        actor_user_id: str,
        actor_role: str,
    ) -> dict[str, Any]:
        if report_type not in REPORT_TABLES:
            raise CampusError("Invalid report_type.", status_code=400)
        table = REPORT_TABLES[report_type]
        report = self._c.db.fetchone(
            f"SELECT id, user_id, status FROM {table} WHERE id = ?",  # nosec B608 - validated via REPORT_TABLES.
            (report_id,),
        )
        if not report:
            raise CampusError("Report not found.", status_code=404)
        is_public = report["status"] in {
            "open",
            "potential_match",
            "verification_pending",
            "verified",
            "handover_scheduled",
            "returned_closed",
        }
        is_privileged = actor_role in {"moderator", "admin"}
        if not is_public and report["user_id"] != actor_user_id and not is_privileged:
            raise CampusError("Forbidden: cannot view history for this report.", status_code=403)

        rows = self._c.db.fetchall(
            """
            SELECT id, report_type, report_id, from_status, to_status,
                   actor_role, reason, created_at
            FROM report_status_history
            WHERE report_type = ? AND report_id = ?
            ORDER BY created_at ASC
            """,
            (report_type, report_id),
        )
        history = [
            {
                **r,
                "from_status_label": status_label(r["from_status"]) if r["from_status"] else None,
                "to_status_label": status_label(r["to_status"]),
            }
            for r in rows
        ]
        return {
            "report_type": report_type,
            "report_id": report_id,
            "current_status": report["status"],
            "current_status_label": status_label(report["status"]),
            "history": history,
        }

    # ------------------------------------------------------------------
    # Categories CRUD
    # ------------------------------------------------------------------
    def list_categories(self, include_inactive: bool = False) -> list[dict[str, Any]]:
        if include_inactive:
            return self._c.db.fetchall("SELECT * FROM categories ORDER BY name ASC")
        return self._c.db.fetchall("SELECT * FROM categories WHERE is_active = 1 ORDER BY name ASC")

    def create_category(
        self, cat_id: str, name: str, description: str, admin_id: str
    ) -> dict[str, Any]:
        slug = cat_id.strip().lower().replace(" ", "_")
        existing = self._c.db.fetchone(
            "SELECT id FROM categories WHERE id = ? OR LOWER(name) = LOWER(?)",
            (slug, name.strip()),
        )
        if existing:
            raise CampusError("Category ID or name already exists.", status_code=409)
        now_iso = utcnow().isoformat()
        self._c.db.execute(
            """
            INSERT INTO categories (id, name, description, is_active, created_at, updated_at)
            VALUES (?, ?, ?, 1, ?, ?)
            """,
            (slug, name.strip(), description.strip(), now_iso, now_iso),
        )
        self._c.audit.log(
            action="admin.category.create",
            resource_type="category",
            resource_id=slug,
            actor_user_id=admin_id,
            actor_role="admin",
        )
        row = self._c.db.fetchone("SELECT * FROM categories WHERE id = ?", (slug,))
        return row or {"id": slug}

    def update_category(
        self,
        cat_id: str,
        name: str | None,
        description: str | None,
        is_active: bool | None,
        admin_id: str,
    ) -> dict[str, Any]:
        existing = self._c.db.fetchone("SELECT * FROM categories WHERE id = ?", (cat_id,))
        if not existing:
            raise CampusError("Category not found.", status_code=404)
        new_name = name.strip() if name is not None else existing["name"]
        new_desc = description.strip() if description is not None else existing["description"]
        new_active = (1 if is_active else 0) if is_active is not None else existing["is_active"]
        self._c.db.execute(
            """
            UPDATE categories SET name = ?, description = ?, is_active = ?, updated_at = ?
            WHERE id = ?
            """,
            (new_name, new_desc, new_active, utcnow().isoformat(), cat_id),
        )
        self._c.audit.log(
            action="admin.category.update",
            resource_type="category",
            resource_id=cat_id,
            actor_user_id=admin_id,
            actor_role="admin",
        )
        return self._c.db.fetchone("SELECT * FROM categories WHERE id = ?", (cat_id,)) or {}

    def delete_category(self, cat_id: str, admin_id: str) -> dict[str, Any]:
        existing = self._c.db.fetchone("SELECT id FROM categories WHERE id = ?", (cat_id,))
        if not existing:
            raise CampusError("Category not found.", status_code=404)
        self._c.db.execute(
            "UPDATE categories SET is_active = 0, updated_at = ? WHERE id = ?",
            (utcnow().isoformat(), cat_id),
        )
        self._c.audit.log(
            action="admin.category.delete",
            resource_type="category",
            resource_id=cat_id,
            actor_user_id=admin_id,
            actor_role="admin",
        )
        return {"id": cat_id, "deleted": True}

    # ------------------------------------------------------------------
    # Campus Locations CRUD
    # ------------------------------------------------------------------
    def list_locations(self, include_inactive: bool = False) -> list[dict[str, Any]]:
        if include_inactive:
            return self._c.db.fetchall("SELECT * FROM campus_locations ORDER BY name ASC")
        return self._c.db.fetchall(
            "SELECT * FROM campus_locations WHERE is_active = 1 ORDER BY name ASC"
        )

    def create_location(
        self,
        name: str,
        area_type: str,
        description: str,
        latitude: float,
        longitude: float,
        admin_id: str,
    ) -> dict[str, Any]:
        existing = self._c.db.fetchone(
            "SELECT id FROM campus_locations WHERE LOWER(name) = LOWER(?)", (name.strip(),)
        )
        if existing:
            raise CampusError("Campus location name already exists.", status_code=409)
        loc_id = f"ksit-{uuid.uuid4().hex[:8]}"
        now_iso = utcnow().isoformat()
        self._c.db.execute(
            """
            INSERT INTO campus_locations (
                id, name, area_type, description, latitude, longitude, is_active, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, 1, ?, ?)
            """,
            (
                loc_id,
                name.strip(),
                area_type.strip().lower().replace(" ", "_"),
                description.strip(),
                latitude,
                longitude,
                now_iso,
                now_iso,
            ),
        )
        self._c.audit.log(
            action="admin.location.create",
            resource_type="campus_location",
            resource_id=loc_id,
            actor_user_id=admin_id,
            actor_role="admin",
        )
        return self._c.db.fetchone("SELECT * FROM campus_locations WHERE id = ?", (loc_id,)) or {}

    def update_location(
        self,
        loc_id: str,
        name: str | None,
        area_type: str | None,
        description: str | None,
        latitude: float | None,
        longitude: float | None,
        is_active: bool | None,
        admin_id: str,
    ) -> dict[str, Any]:
        existing = self._c.db.fetchone("SELECT * FROM campus_locations WHERE id = ?", (loc_id,))
        if not existing:
            raise CampusError("Campus location not found.", status_code=404)
        self._c.db.execute(
            """
            UPDATE campus_locations
            SET name = ?, area_type = ?, description = ?, latitude = ?, longitude = ?,
                is_active = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                name.strip() if name is not None else existing["name"],
                area_type.strip().lower().replace(" ", "_")
                if area_type is not None
                else existing["area_type"],
                description.strip() if description is not None else existing["description"],
                latitude if latitude is not None else existing["latitude"],
                longitude if longitude is not None else existing["longitude"],
                (1 if is_active else 0) if is_active is not None else existing["is_active"],
                utcnow().isoformat(),
                loc_id,
            ),
        )
        self._c.audit.log(
            action="admin.location.update",
            resource_type="campus_location",
            resource_id=loc_id,
            actor_user_id=admin_id,
            actor_role="admin",
        )
        return self._c.db.fetchone("SELECT * FROM campus_locations WHERE id = ?", (loc_id,)) or {}

    def delete_location(self, loc_id: str, admin_id: str) -> dict[str, Any]:
        existing = self._c.db.fetchone("SELECT id FROM campus_locations WHERE id = ?", (loc_id,))
        if not existing:
            raise CampusError("Campus location not found.", status_code=404)
        self._c.db.execute(
            "UPDATE campus_locations SET is_active = 0, updated_at = ? WHERE id = ?",
            (utcnow().isoformat(), loc_id),
        )
        self._c.audit.log(
            action="admin.location.delete",
            resource_type="campus_location",
            resource_id=loc_id,
            actor_user_id=admin_id,
            actor_role="admin",
        )
        return {"id": loc_id, "deleted": True}

    # ------------------------------------------------------------------
    # Admin Report Review Queue (Approve / Reject)
    # ------------------------------------------------------------------
    def list_pending_reports(self) -> dict[str, list[dict[str, Any]]]:
        lost = self._c.db.fetchall(
            """
            SELECT id, category, title, approx_area_name, campus_location_id,
                   lost_at, status, created_at
            FROM lost_reports WHERE status = 'pending_review'
            ORDER BY created_at ASC LIMIT 100
            """
        )
        found = self._c.db.fetchall(
            """
            SELECT id, category, public_summary, approx_area_name, campus_location_id,
                   found_at, held_at_type, status, created_at
            FROM found_reports WHERE status = 'pending_review'
            ORDER BY created_at ASC LIMIT 100
            """
        )
        return {
            "lost_reports": [{**r, "status_label": status_label(r["status"])} for r in lost],
            "found_reports": [{**r, "status_label": status_label(r["status"])} for r in found],
        }

    def review_report(
        self,
        report_type: str,
        report_id: str,
        decision: str,
        reason: str,
        admin_id: str,
        admin_role: str,
    ) -> dict[str, Any]:
        if report_type not in REPORT_TABLES:
            raise CampusError("Invalid report_type.", status_code=400)
        if decision not in {"approve", "reject"}:
            raise CampusError("Decision must be 'approve' or 'reject'.", status_code=400)
        table = REPORT_TABLES[report_type]
        report = self._c.db.fetchone(
            f"SELECT id, status, user_id FROM {table} WHERE id = ?",  # nosec B608 - validated via REPORT_TABLES.
            (report_id,),
        )
        if not report:
            raise CampusError("Report not found.", status_code=404)
        new_status = "open" if decision == "approve" else "rejected"
        now_iso = utcnow().isoformat()
        self._c.db.execute(
            f"""
            UPDATE {table}
            SET status = ?, review_note = ?, reviewed_by = ?, reviewed_at = ?, updated_at = ?
            WHERE id = ?
            """,  # nosec B608 - validated via REPORT_TABLES.
            (new_status, reason.strip(), admin_id, now_iso, now_iso, report_id),
        )
        self.record_status_history(
            report_type=report_type,
            report_id=report_id,
            from_status=report["status"],
            to_status=new_status,
            actor_user_id=admin_id,
            actor_role=admin_role,
            reason=reason.strip()
            or ("Approved and published by admin." if decision == "approve" else "Rejected."),
        )
        self._c.audit.log(
            action=f"admin.report.{decision}",
            resource_type=f"{report_type}_report",
            resource_id=report_id,
            actor_user_id=admin_id,
            actor_role=admin_role,
        )
        return {
            "report_type": report_type,
            "report_id": report_id,
            "status": new_status,
            "status_label": status_label(new_status),
            "review_note": reason.strip(),
        }

    # ------------------------------------------------------------------
    # Admin Claims Queue, Decision & Handover Recording
    # ------------------------------------------------------------------
    def list_admin_claims(self) -> list[dict[str, Any]]:
        rows = self._c.db.fetchall(
            """
            SELECT c.id, c.match_id, c.lost_report_id, c.found_report_id,
                   c.status, c.attempt_count, c.admin_decision_reason,
                   c.created_at, c.updated_at,
                   l.title AS lost_title, l.approx_area_name AS lost_area,
                   f.public_summary AS found_summary, f.approx_area_name AS found_area
            FROM claims c
            JOIN lost_reports l ON l.id = c.lost_report_id
            JOIN found_reports f ON f.id = c.found_report_id
            ORDER BY c.updated_at DESC LIMIT 100
            """
        )
        return [{**r, "status_label": status_label(r["status"])} for r in rows]

    def admin_decide_claim(
        self,
        claim_id: str,
        decision: str,
        reason: str,
        admin_id: str,
        admin_role: str,
    ) -> dict[str, Any]:
        if decision not in {"approve", "decline"}:
            raise CampusError("Decision must be 'approve' or 'decline'.", status_code=400)
        claim = self._c.db.fetchone("SELECT * FROM claims WHERE id = ?", (claim_id,))
        if not claim:
            raise CampusError("Claim not found.", status_code=404)
        now_iso = utcnow().isoformat()

        if decision == "approve":
            self._c.db.execute(
                """
                UPDATE claims
                SET status = 'verified', admin_decision_reason = ?, admin_decided_by = ?,
                    admin_decided_at = ?, updated_at = ?
                WHERE id = ?
                """,
                (reason.strip(), admin_id, now_iso, now_iso, claim_id),
            )
            self._c.db.execute(
                "UPDATE lost_reports SET status = 'verified', updated_at = ? WHERE id = ?",
                (now_iso, claim["lost_report_id"]),
            )
            self._c.db.execute(
                "UPDATE found_reports SET status = 'verified', updated_at = ? WHERE id = ?",
                (now_iso, claim["found_report_id"]),
            )
            # Ensure encrypted chat thread exists
            existing_thread = self._c.db.fetchone(
                "SELECT id FROM chat_threads WHERE claim_id = ?", (claim_id,)
            )
            if existing_thread:
                thread_id = existing_thread["id"]
            else:
                thread_id = str(uuid.uuid4())
                self._c.db.execute(
                    """
                    INSERT INTO chat_threads (id, claim_id, owner_id, finder_id, status, created_at)
                    VALUES (?, ?, ?, ?, 'active', ?)
                    """,
                    (thread_id, claim_id, claim["claimant_id"], claim["finder_id"], now_iso),
                )
            for rt, rid in (("lost", claim["lost_report_id"]), ("found", claim["found_report_id"])):
                self.record_status_history(
                    rt,
                    rid,
                    "verification_pending",
                    "verified",
                    admin_id,
                    admin_role,
                    reason.strip() or "Admin approved claim after verification.",
                )
            self._c.audit.log(
                action="admin.claim.approve",
                resource_type="claim",
                resource_id=claim_id,
                actor_user_id=admin_id,
                actor_role=admin_role,
            )
            return {
                "claim_id": claim_id,
                "status": "verified",
                "status_label": status_label("verified"),
                "thread_id": thread_id,
                "reason": reason.strip(),
            }

        # Decline claim -> item returns to Published ('open')
        self._c.db.execute(
            """
            UPDATE claims
            SET status = 'admin_declined', admin_decision_reason = ?, admin_decided_by = ?,
                admin_decided_at = ?, updated_at = ?
            WHERE id = ?
            """,
            (reason.strip(), admin_id, now_iso, now_iso, claim_id),
        )
        self._c.db.execute(
            "UPDATE lost_reports SET status = 'open', updated_at = ? WHERE id = ?",
            (now_iso, claim["lost_report_id"]),
        )
        self._c.db.execute(
            "UPDATE found_reports SET status = 'open', updated_at = ? WHERE id = ?",
            (now_iso, claim["found_report_id"]),
        )
        self._c.db.execute(
            "UPDATE matches SET status = 'rejected', updated_at = ? WHERE id = ?",
            (now_iso, claim["match_id"]),
        )
        for rt, rid in (("lost", claim["lost_report_id"]), ("found", claim["found_report_id"])):
            self.record_status_history(
                rt,
                rid,
                "verification_pending",
                "open",
                admin_id,
                admin_role,
                f"Claim declined by admin; returned to Published. Reason: {reason.strip()}",
            )
        self._c.audit.log(
            action="admin.claim.decline",
            resource_type="claim",
            resource_id=claim_id,
            actor_user_id=admin_id,
            actor_role=admin_role,
        )
        return {
            "claim_id": claim_id,
            "status": "admin_declined",
            "status_label": status_label("admin_declined"),
            "report_status": "open",
            "report_status_label": status_label("open"),
            "reason": reason.strip(),
        }

    def admin_record_handover(
        self,
        claim_id: str,
        note: str,
        admin_id: str,
        admin_role: str,
    ) -> dict[str, Any]:
        claim = self._c.db.fetchone("SELECT * FROM claims WHERE id = ?", (claim_id,))
        if not claim:
            raise CampusError("Claim not found.", status_code=404)
        if claim["status"] not in {"verified", "handover_scheduled", "passed_awaiting_admin"}:
            raise CampusError(
                "Handover can only be recorded for a verified or scheduled claim.", status_code=400
            )
        now = utcnow()
        now_iso = now.isoformat()
        retention_iso = (now + timedelta(days=self._c.settings.retention_days)).isoformat()
        self._c.db.execute(
            """
            UPDATE claims
            SET status = 'returned_closed', handover_recorded_by = ?, updated_at = ?
            WHERE id = ?
            """,
            (admin_id, now_iso, claim_id),
        )
        for table, rt, rid in (
            ("lost_reports", "lost", claim["lost_report_id"]),
            ("found_reports", "found", claim["found_report_id"]),
        ):
            prev_row = self._c.db.fetchone(
                f"SELECT status FROM {table} WHERE id = ?",  # nosec B608 - fixed literal.
                (rid,),
            )
            prev_status = prev_row["status"] if prev_row else None
            self._c.db.execute(
                f"""
                UPDATE {table}
                SET status = 'returned_closed', closed_at = ?, retention_expires_at = ?, updated_at = ?
                WHERE id = ?
                """,  # nosec B608 - fixed literal.
                (now_iso, retention_iso, now_iso, rid),
            )
            self.record_status_history(
                rt,
                rid,
                prev_status,
                "returned_closed",
                admin_id,
                admin_role,
                note.strip() or "Handover recorded by admin.",
            )
        self._c.db.execute(
            "UPDATE chat_threads SET status = 'closed', closed_at = ?, retention_expires_at = ? WHERE claim_id = ?",
            (now_iso, retention_iso, claim_id),
        )
        self._c.audit.log(
            action="admin.handover.record",
            resource_type="claim",
            resource_id=claim_id,
            actor_user_id=admin_id,
            actor_role=admin_role,
        )
        return {
            "claim_id": claim_id,
            "status": "returned_closed",
            "status_label": status_label("returned_closed"),
            "retention_expires_at": retention_iso,
        }
