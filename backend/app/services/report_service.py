"""Lost & Found report creation, image sanitization, public privacy masking, and IDOR-safe reads."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from app.core.captcha import CaptchaVerificationError
from app.core.container import AppContainer
from app.core.images import ImageValidationError, process_uploaded_image
from app.core.moderation import MalwareDetectedError, TextModerator
from app.core.security import utcnow
from app.core.storage import StorageAccessError
from app.schemas.models import (
    FoundReportCreate,
    FoundReportUpdate,
    LostReportCreate,
    LostReportUpdate,
)
from app.services.campus_service import CampusService, status_label
from app.services.embeddings import average_vectors


class ReportError(Exception):
    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _coarse_time_bucket(dt_iso: str) -> str:
    """Coarsen exact timestamps for public listings to protect finder/owner privacy."""
    dt = datetime.fromisoformat(dt_iso)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    bucket_hour = (dt.hour // 4) * 4
    return f"{dt.strftime('%Y-%m-%d')} ({bucket_hour:02d}:00-{bucket_hour + 4:02d}:00 UTC)"


REPORT_TABLES = {"lost": "lost_reports", "found": "found_reports"}
REPORT_IMAGE_FK_COLUMNS = {"lost": "lost_report_id", "found": "found_report_id"}


class ReportService:
    def __init__(self, container: AppContainer) -> None:
        self._c = container

    def _check_duplicate_or_spam(
        self,
        table: str,
        user_id: str,
        category: str,
        marker_text: str,
        report_id: str,
    ) -> list[str]:
        if table not in REPORT_TABLES.values():
            raise ValueError("Invalid report table.")
        warnings: list[str] = []
        now = utcnow()
        one_hour_ago = (now - timedelta(hours=1)).isoformat()
        recent_count_row = self._c.db.fetchone(
            f"SELECT COUNT(*) AS cnt FROM {table} WHERE user_id = ? AND created_at >= ?",  # nosec B608 - validated against REPORT_TABLES.
            (user_id, one_hour_ago),
        )
        if recent_count_row and int(recent_count_row["cnt"]) >= 4:
            self._create_auto_flag(
                target_type="lost_report" if table == "lost_reports" else "found_report",
                target_id=report_id,
                reason="High report submission velocity (>4 reports in 1 hour).",
                severity="high",
            )
            warnings.append("Account submission velocity flagged for moderation review.")

        day_ago = (now - timedelta(hours=24)).isoformat()
        existing = self._c.db.fetchall(
            f"SELECT id, description FROM {table} WHERE user_id = ? AND category = ? AND created_at >= ? AND id != ?",  # nosec B608 - validated against REPORT_TABLES.
            (user_id, category, day_ago, report_id),
        )
        normalized_marker = marker_text.strip().lower()[:120]
        for row in existing:
            if row["description"].strip().lower()[:120] == normalized_marker:
                self._create_auto_flag(
                    target_type="lost_report" if table == "lost_reports" else "found_report",
                    target_id=report_id,
                    reason=f"Potential duplicate report matching {row['id']}.",
                    severity="medium",
                )
                warnings.append("Similar active report detected; flagged for duplicate review.")
                break
        return warnings

    def _create_auto_flag(
        self, target_type: str, target_id: str, reason: str, severity: str
    ) -> None:
        self._c.db.execute(
            """
            INSERT INTO flags (id, target_type, target_id, reporter_id, reason, severity, status, created_at)
            VALUES (?, ?, ?, NULL, ?, ?, 'open', ?)
            """,
            (str(uuid.uuid4()), target_type, target_id, reason, severity, utcnow().isoformat()),
        )

    def create_lost_report(
        self,
        user_id: str,
        role: str,
        payload: LostReportCreate,
        ip_address: str | None,
        user_agent: str | None,
    ) -> dict[str, Any]:
        try:
            self._c.captcha.verify(payload.captcha_token, ip_address)
        except CaptchaVerificationError as exc:
            raise ReportError(str(exc), status_code=400) from exc

        mod = TextModerator.moderate_public_report(
            f"{payload.title} {payload.description} {payload.distinguishing_marks or ''}"
        )
        if not mod.allowed:
            raise ReportError(
                mod.reason or "Report rejected by content moderation.", status_code=400
            )

        safe_desc = TextModerator.mask_sensitive_numbers(payload.description)
        lost_id = str(uuid.uuid4())
        now_iso = utcnow().isoformat()
        initial_status = "pending_review" if self._c.settings.require_admin_approval else "open"

        exact_ct = exact_iv = exact_tag = None
        if payload.exact_address:
            enc_addr = self._c.crypto.encrypt_column_text(
                payload.exact_address,
                aad=f"lost_reports:exact_address:{lost_id}:{user_id}",
            )
            exact_ct, exact_iv, exact_tag = enc_addr.ciphertext, enc_addr.iv, enc_addr.auth_tag

        embed_source = " ".join(
            p
            for p in [
                payload.category,
                payload.title,
                safe_desc,
                payload.brand or "",
                payload.color or "",
                payload.size or "",
                payload.distinguishing_marks or "",
                payload.approx_area_name,
            ]
            if p
        )
        text_vec = self._c.embeddings.embed_text(embed_source)

        self._c.db.execute(
            """
            INSERT INTO lost_reports (
                id, user_id, category, title, description, brand, color, size, distinguishing_marks,
                lost_at, latitude, longitude, search_radius_km, approx_area_name, campus_location_id,
                exact_address_ciphertext, exact_address_iv, exact_address_tag,
                reward_amount, reward_currency, contact_preference, status, text_embedding,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                lost_id,
                user_id,
                payload.category,
                payload.title,
                safe_desc,
                payload.brand,
                payload.color,
                payload.size,
                payload.distinguishing_marks,
                payload.lost_at.astimezone(UTC).isoformat(),
                payload.latitude,
                payload.longitude,
                payload.search_radius_km,
                payload.approx_area_name,
                payload.campus_location_id,
                exact_ct,
                exact_iv,
                exact_tag,
                payload.reward_amount,
                payload.reward_currency.upper(),
                payload.contact_preference,
                initial_status,
                json.dumps(text_vec),
                now_iso,
                now_iso,
            ),
        )
        CampusService(self._c).record_status_history(
            report_type="lost",
            report_id=lost_id,
            from_status=None,
            to_status=initial_status,
            actor_user_id=user_id,
            actor_role=role,
            reason="Lost report submitted."
            if initial_status == "pending_review"
            else "Lost report published.",
        )

        # Envelope-encrypt Private Proof Details (AES-256-GCM + KMS-wrapped DEK)
        proof_dict = payload.private_proof.model_dump()
        sealed = self._c.crypto.encrypt_envelope_json(
            proof_dict,
            aad=f"private_proofs:{lost_id}:{user_id}",
        )
        self._c.db.execute(
            """
            INSERT INTO private_proofs (
                id, lost_report_id, ciphertext, iv, auth_tag, wrapped_dek, key_version, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(uuid.uuid4()),
                lost_id,
                sealed.ciphertext,
                sealed.iv,
                sealed.auth_tag,
                sealed.wrapped_dek,
                sealed.key_version,
                now_iso,
                now_iso,
            ),
        )

        warnings = list(mod.warnings)
        warnings.extend(
            self._check_duplicate_or_spam(
                "lost_reports", user_id, payload.category, safe_desc, lost_id
            )
        )
        if mod.flagged:
            self._create_auto_flag(
                "lost_report", lost_id, "Content moderation alert (URL or ID pattern).", "low"
            )

        self._c.audit.log(
            action="report.lost.create",
            resource_type="lost_report",
            resource_id=lost_id,
            actor_user_id=user_id,
            actor_role=role,
            ip_address=ip_address,
            user_agent=user_agent,
            metadata={"category": payload.category, "approx_area": payload.approx_area_name},
        )
        return {
            "id": lost_id,
            "status": initial_status,
            "status_label": status_label(initial_status),
            "warnings": warnings,
            "private_proof_encrypted": True,
        }

    def create_found_report(
        self,
        user_id: str,
        role: str,
        payload: FoundReportCreate,
        ip_address: str | None,
        user_agent: str | None,
    ) -> dict[str, Any]:
        try:
            self._c.captcha.verify(payload.captcha_token, ip_address)
        except CaptchaVerificationError as exc:
            raise ReportError(str(exc), status_code=400) from exc

        mod = TextModerator.moderate_public_report(
            f"{payload.description} {payload.distinguishing_marks or ''} {payload.inspection_notes or ''}"
        )
        if not mod.allowed:
            raise ReportError(
                mod.reason or "Report rejected by content moderation.", status_code=400
            )

        safe_desc = TextModerator.mask_sensitive_numbers(payload.description)
        found_id = str(uuid.uuid4())
        now_iso = utcnow().isoformat()
        initial_status = "pending_review" if self._c.settings.require_admin_approval else "open"

        color_prefix = f"{payload.color.strip().capitalize()} " if payload.color else ""
        public_summary = f"{color_prefix}{payload.category} found near {payload.approx_area_name}"

        held_ct = held_iv = held_tag = None
        if payload.held_at_details:
            enc_held = self._c.crypto.encrypt_column_text(
                payload.held_at_details,
                aad=f"found_reports:held:{found_id}:{user_id}",
            )
            held_ct, held_iv, held_tag = enc_held.ciphertext, enc_held.iv, enc_held.auth_tag

        insp_ct = insp_iv = insp_tag = None
        if payload.inspection_notes:
            enc_insp = self._c.crypto.encrypt_column_text(
                payload.inspection_notes,
                aad=f"found_reports:inspection:{found_id}:{user_id}",
            )
            insp_ct, insp_iv, insp_tag = enc_insp.ciphertext, enc_insp.iv, enc_insp.auth_tag

        embed_source = " ".join(
            p
            for p in [
                payload.category,
                safe_desc,
                payload.brand or "",
                payload.color or "",
                payload.distinguishing_marks or "",
                payload.approx_area_name,
            ]
            if p
        )
        text_vec = self._c.embeddings.embed_text(embed_source)

        self._c.db.execute(
            """
            INSERT INTO found_reports (
                id, user_id, category, public_summary, description, color, brand, distinguishing_marks,
                found_at, latitude, longitude, approx_area_name, campus_location_id, held_at_type,
                held_at_details_ciphertext, held_at_details_iv, held_at_details_tag,
                inspection_notes_ciphertext, inspection_notes_iv, inspection_notes_tag,
                status, text_embedding, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                found_id,
                user_id,
                payload.category,
                public_summary,
                safe_desc,
                payload.color,
                payload.brand,
                payload.distinguishing_marks,
                payload.found_at.astimezone(UTC).isoformat(),
                payload.latitude,
                payload.longitude,
                payload.approx_area_name,
                payload.campus_location_id,
                payload.held_at_type,
                held_ct,
                held_iv,
                held_tag,
                insp_ct,
                insp_iv,
                insp_tag,
                initial_status,
                json.dumps(text_vec),
                now_iso,
                now_iso,
            ),
        )
        CampusService(self._c).record_status_history(
            report_type="found",
            report_id=found_id,
            from_status=None,
            to_status=initial_status,
            actor_user_id=user_id,
            actor_role=role,
            reason="Found report submitted."
            if initial_status == "pending_review"
            else "Found report published.",
        )

        warnings = list(mod.warnings)
        warnings.extend(
            self._check_duplicate_or_spam(
                "found_reports", user_id, payload.category, safe_desc, found_id
            )
        )
        if mod.flagged:
            self._create_auto_flag(
                "found_report", found_id, "Content moderation alert (URL or ID pattern).", "low"
            )

        self._c.audit.log(
            action="report.found.create",
            resource_type="found_report",
            resource_id=found_id,
            actor_user_id=user_id,
            actor_role=role,
            ip_address=ip_address,
            user_agent=user_agent,
            metadata={"category": payload.category, "approx_area": payload.approx_area_name},
        )
        return {
            "id": found_id,
            "public_summary": public_summary,
            "status": initial_status,
            "status_label": status_label(initial_status),
            "warnings": warnings,
        }

    def upload_image(
        self,
        report_type: str,
        report_id: str,
        actor_user_id: str,
        actor_role: str,
        raw_bytes: bytes,
        mask_sensitive_document: bool,
        ip_address: str | None,
    ) -> dict[str, Any]:
        if report_type not in {"lost", "found"}:
            raise ReportError("Invalid report_type.", status_code=400)

        table = REPORT_TABLES[report_type]
        report = self._c.db.fetchone(
            f"SELECT id, user_id, category FROM {table} WHERE id = ?",  # nosec B608 - report_type validated above.
            (report_id,),
        )
        if not report:
            raise ReportError("Report not found.", status_code=404)
        if report["user_id"] != actor_user_id:
            raise ReportError("You can only upload images to your own report.", status_code=403)

        fk_col = REPORT_IMAGE_FK_COLUMNS[report_type]
        existing = self._c.db.fetchall(
            f"SELECT id, image_embedding FROM report_images WHERE {fk_col} = ?",  # nosec B608 - report_type validated above.
            (report_id,),
        )
        if len(existing) >= 5:
            raise ReportError("Maximum of 5 photos allowed per report.", status_code=400)

        try:
            scan_res = self._c.malware_scanner.scan_bytes(raw_bytes)
        except MalwareDetectedError as exc:
            self._create_auto_flag(
                "user", actor_user_id, f"Malware upload rejected: {exc}", "critical"
            )
            raise ReportError(str(exc), status_code=400) from exc

        try:
            processed = process_uploaded_image(
                raw_bytes,
                category=report["category"],
                mask_sensitive_document=mask_sensitive_document,
            )
        except ImageValidationError as exc:
            raise ReportError(str(exc), status_code=400) from exc

        ext_map = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}
        storage_key = self._c.storage.put_object(
            prefix=f"{report_type}/{report_id}",
            ext=ext_map[processed.mime_type],
            data=processed.clean_bytes,
        )
        img_vec = self._c.embeddings.embed_image_bytes(processed.clean_bytes)
        image_id = str(uuid.uuid4())
        now_iso = utcnow().isoformat()

        self._c.db.execute(
            """
            INSERT INTO report_images (
                id, report_type, lost_report_id, found_report_id, uploader_id,
                storage_key, mime_type, byte_size, sha256_hex,
                exif_stripped, document_masked, moderation_status, malware_scan_status,
                image_embedding, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'approved', ?, ?, ?)
            """,
            (
                image_id,
                report_type,
                report_id if report_type == "lost" else None,
                report_id if report_type == "found" else None,
                actor_user_id,
                storage_key,
                processed.mime_type,
                len(processed.clean_bytes),
                processed.sha256_hex,
                1 if processed.exif_stripped else 0,
                1 if processed.document_masked else 0,
                scan_res.status,
                json.dumps(img_vec),
                now_iso,
            ),
        )

        all_vecs = [
            json.loads(r["image_embedding"]) for r in existing if r.get("image_embedding")
        ] + [img_vec]
        avg_vec = average_vectors(all_vecs)
        if avg_vec is not None:
            self._c.db.execute(
                f"UPDATE {table} SET image_embedding = ?, updated_at = ? WHERE id = ?",  # nosec B608 - report_type validated above.
                (json.dumps(avg_vec), now_iso, report_id),
            )

        self._c.audit.log(
            action="report.image.upload",
            resource_type="report_image",
            resource_id=image_id,
            actor_user_id=actor_user_id,
            actor_role=actor_role,
            ip_address=ip_address,
            metadata={
                "report_type": report_type,
                "report_id": report_id,
                "exif_stripped": processed.exif_stripped,
                "document_masked": processed.document_masked,
            },
        )
        return {
            "image_id": image_id,
            "mime_type": processed.mime_type,
            "byte_size": len(processed.clean_bytes),
            "exif_stripped": processed.exif_stripped,
            "document_masked": processed.document_masked,
            "malware_scan_status": scan_res.status,
            "warning": processed.warning,
            "signed_url": self._c.storage.sign_media_url(image_id, actor_user_id),
        }

    def list_public_found(
        self,
        category: str | None = None,
        q: str | None = None,
        area: str | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
        limit: int = 30,
    ) -> list[dict[str, Any]]:
        limit = max(1, min(100, limit))
        clauses = [
            "status IN ('open', 'potential_match', 'verification_pending')",
            "merged_into_id IS NULL",
        ]
        params: list[Any] = []
        if category:
            clauses.append("category = ?")
            params.append(category.strip().lower())
        if q:
            like = f"%{q.strip().lower()}%"
            clauses.append(
                "(LOWER(public_summary) LIKE ? OR LOWER(category) LIKE ? OR LOWER(COALESCE(color, '')) LIKE ? OR LOWER(approx_area_name) LIKE ?)"
            )
            params.extend([like, like, like, like])
        if area:
            area_clean = area.strip().lower()
            clauses.append(
                "(LOWER(approx_area_name) LIKE ? OR LOWER(COALESCE(campus_location_id, '')) = ?)"
            )
            params.extend([f"%{area_clean}%", area_clean])
        if date_from:
            clauses.append("found_at >= ?")
            params.append(date_from.strip())
        if date_to:
            end_val = date_to.strip()
            if len(end_val) == 10:
                end_val = f"{end_val}T23:59:59.999999+00:00"
            clauses.append("found_at <= ?")
            params.append(end_val)
        params.append(limit)
        where_sql = " AND ".join(clauses)
        rows = self._c.db.fetchall(
            f"""
            SELECT id, category, public_summary, color, approx_area_name, campus_location_id,
                   held_at_type, found_at, status
            FROM found_reports
            WHERE {where_sql}
            ORDER BY created_at DESC LIMIT ?
            """,  # nosec B608 - clauses are fixed parameterized SQL fragments.
            params,
        )
        return [
            {
                "id": r["id"],
                "category": r["category"],
                "public_summary": r["public_summary"],
                "color": r["color"],
                "approx_area_name": r["approx_area_name"],
                "campus_location_id": r["campus_location_id"],
                "held_at_type": r["held_at_type"],
                "time_window": _coarse_time_bucket(r["found_at"]),
                "status": r["status"],
                "status_label": status_label(r["status"]),
            }
            for r in rows
        ]

    def list_public_lost(
        self,
        category: str | None = None,
        q: str | None = None,
        area: str | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
        limit: int = 30,
    ) -> list[dict[str, Any]]:
        limit = max(1, min(100, limit))
        clauses = [
            "status IN ('open', 'potential_match', 'verification_pending')",
            "merged_into_id IS NULL",
        ]
        params: list[Any] = []
        if category:
            clauses.append("category = ?")
            params.append(category.strip().lower())
        if q:
            like = f"%{q.strip().lower()}%"
            clauses.append(
                "(LOWER(title) LIKE ? OR LOWER(category) LIKE ? OR LOWER(COALESCE(color, '')) LIKE ? OR LOWER(approx_area_name) LIKE ?)"
            )
            params.extend([like, like, like, like])
        if area:
            area_clean = area.strip().lower()
            clauses.append(
                "(LOWER(approx_area_name) LIKE ? OR LOWER(COALESCE(campus_location_id, '')) = ?)"
            )
            params.extend([f"%{area_clean}%", area_clean])
        if date_from:
            clauses.append("lost_at >= ?")
            params.append(date_from.strip())
        if date_to:
            end_val = date_to.strip()
            if len(end_val) == 10:
                end_val = f"{end_val}T23:59:59.999999+00:00"
            clauses.append("lost_at <= ?")
            params.append(end_val)
        params.append(limit)
        where_sql = " AND ".join(clauses)
        rows = self._c.db.fetchall(
            f"""
            SELECT id, category, title, color, approx_area_name, campus_location_id,
                   lost_at, reward_amount, reward_currency, status
            FROM lost_reports
            WHERE {where_sql}
            ORDER BY created_at DESC LIMIT ?
            """,  # nosec B608 - clauses are fixed parameterized SQL fragments.
            params,
        )
        return [
            {
                "id": r["id"],
                "category": r["category"],
                "public_summary": f"{r['title']} near {r['approx_area_name']}",
                "color": r["color"],
                "approx_area_name": r["approx_area_name"],
                "campus_location_id": r["campus_location_id"],
                "time_window": _coarse_time_bucket(r["lost_at"]),
                "has_reward": bool(r["reward_amount"] and float(r["reward_amount"]) > 0),
                "status": r["status"],
                "status_label": status_label(r["status"]),
            }
            for r in rows
        ]

    def list_my_reports(self, user_id: str) -> dict[str, list[dict[str, Any]]]:
        lost = self._c.db.fetchall(
            """
            SELECT id, category, title, brand, color, approx_area_name, lost_at, status, reward_amount, created_at
            FROM lost_reports WHERE user_id = ? ORDER BY created_at DESC
            """,
            (user_id,),
        )
        found = self._c.db.fetchall(
            """
            SELECT id, category, public_summary, brand, color, approx_area_name, held_at_type, found_at, status, created_at
            FROM found_reports WHERE user_id = ? ORDER BY created_at DESC
            """,
            (user_id,),
        )
        return {"lost_reports": lost, "found_reports": found}

    def get_lost_report_detail(
        self, report_id: str, actor_user_id: str, actor_role: str
    ) -> dict[str, Any]:
        row = self._c.db.fetchone("SELECT * FROM lost_reports WHERE id = ?", (report_id,))
        if not row:
            raise ReportError("Lost report not found.", status_code=404)
        if row["user_id"] != actor_user_id and actor_role not in {"moderator", "admin"}:
            raise ReportError(
                "Forbidden: cannot access another user's lost report.", status_code=403
            )

        exact_addr = None
        if row["exact_address_ciphertext"]:
            exact_addr = self._c.crypto.decrypt_column_text(
                row["exact_address_ciphertext"],
                row["exact_address_iv"],
                row["exact_address_tag"],
                aad=f"lost_reports:exact_address:{report_id}:{row['user_id']}",
            )

        # Private proof is decrypted ONLY for owner (never implicitly exposed even in admin listings without audit)
        private_proof = None
        if row["user_id"] == actor_user_id:
            proof_row = self._c.db.fetchone(
                "SELECT * FROM private_proofs WHERE lost_report_id = ?", (report_id,)
            )
            if proof_row:
                private_proof = self._c.crypto.decrypt_envelope_json(
                    proof_row["ciphertext"],
                    proof_row["iv"],
                    proof_row["auth_tag"],
                    proof_row["wrapped_dek"],
                    proof_row["key_version"],
                    aad=f"private_proofs:{report_id}:{row['user_id']}",
                )

        imgs = self._c.db.fetchall(
            "SELECT id, mime_type, exif_stripped, document_masked, created_at FROM report_images WHERE lost_report_id = ?",
            (report_id,),
        )
        return {
            "id": row["id"],
            "user_id": row["user_id"],
            "category": row["category"],
            "title": row["title"],
            "description": row["description"],
            "brand": row["brand"],
            "color": row["color"],
            "size": row["size"],
            "distinguishing_marks": row["distinguishing_marks"],
            "lost_at": row["lost_at"],
            "latitude": row["latitude"],
            "longitude": row["longitude"],
            "search_radius_km": row["search_radius_km"],
            "approx_area_name": row["approx_area_name"],
            "exact_address": exact_addr,
            "reward_amount": row["reward_amount"],
            "reward_currency": row["reward_currency"],
            "contact_preference": row["contact_preference"],
            "status": row["status"],
            "private_proof": private_proof,
            "images": [
                {
                    "id": img["id"],
                    "mime_type": img["mime_type"],
                    "exif_stripped": bool(img["exif_stripped"]),
                    "document_masked": bool(img["document_masked"]),
                    "signed_url": self._c.storage.sign_media_url(img["id"], actor_user_id),
                }
                for img in imgs
            ],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def get_found_report_detail(
        self, report_id: str, actor_user_id: str, actor_role: str
    ) -> dict[str, Any]:
        row = self._c.db.fetchone("SELECT * FROM found_reports WHERE id = ?", (report_id,))
        if not row:
            raise ReportError("Found report not found.", status_code=404)
        if row["user_id"] != actor_user_id and actor_role not in {"moderator", "admin"}:
            raise ReportError(
                "Forbidden: cannot access another user's found report.", status_code=403
            )

        held_details = None
        if row["held_at_details_ciphertext"]:
            held_details = self._c.crypto.decrypt_column_text(
                row["held_at_details_ciphertext"],
                row["held_at_details_iv"],
                row["held_at_details_tag"],
                aad=f"found_reports:held:{report_id}:{row['user_id']}",
            )
        inspection_notes = None
        if row["inspection_notes_ciphertext"] and row["user_id"] == actor_user_id:
            inspection_notes = self._c.crypto.decrypt_column_text(
                row["inspection_notes_ciphertext"],
                row["inspection_notes_iv"],
                row["inspection_notes_tag"],
                aad=f"found_reports:inspection:{report_id}:{row['user_id']}",
            )
        imgs = self._c.db.fetchall(
            "SELECT id, mime_type, exif_stripped, document_masked, created_at FROM report_images WHERE found_report_id = ?",
            (report_id,),
        )
        return {
            "id": row["id"],
            "user_id": row["user_id"],
            "category": row["category"],
            "public_summary": row["public_summary"],
            "description": row["description"],
            "color": row["color"],
            "brand": row["brand"],
            "distinguishing_marks": row["distinguishing_marks"],
            "found_at": row["found_at"],
            "latitude": row["latitude"],
            "longitude": row["longitude"],
            "approx_area_name": row["approx_area_name"],
            "held_at_type": row["held_at_type"],
            "held_at_details": held_details,
            "inspection_notes": inspection_notes,
            "status": row["status"],
            "images": [
                {
                    "id": img["id"],
                    "mime_type": img["mime_type"],
                    "exif_stripped": bool(img["exif_stripped"]),
                    "document_masked": bool(img["document_masked"]),
                    "signed_url": self._c.storage.sign_media_url(img["id"], actor_user_id),
                }
                for img in imgs
            ],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def update_lost_report(
        self,
        report_id: str,
        actor_user_id: str,
        actor_role: str,
        payload: LostReportUpdate,
        ip_address: str | None,
    ) -> dict[str, Any]:
        row = self._c.db.fetchone("SELECT * FROM lost_reports WHERE id = ?", (report_id,))
        if not row:
            raise ReportError("Lost report not found.", status_code=404)
        if row["user_id"] != actor_user_id:
            raise ReportError("Forbidden: only the owner can edit this report.", status_code=403)
        if row["status"] in {"returned_closed", "expired"}:
            raise ReportError("Closed or expired reports cannot be modified.", status_code=400)

        fields = payload.model_dump(exclude_none=True, exclude={"private_proof"})
        if fields:
            combined_text = " ".join(str(v) for v in fields.values())
            mod = TextModerator.moderate_public_report(combined_text)
            if not mod.allowed:
                raise ReportError(mod.reason or "Updated text failed moderation.", status_code=400)
            if "description" in fields:
                fields["description"] = TextModerator.mask_sensitive_numbers(fields["description"])

        title = fields.get("title", row["title"])
        description = fields.get("description", row["description"])
        brand = fields.get("brand", row["brand"])
        color = fields.get("color", row["color"])
        size = fields.get("size", row["size"])
        marks = fields.get("distinguishing_marks", row["distinguishing_marks"])
        radius = fields.get("search_radius_km", row["search_radius_km"])
        reward = fields.get("reward_amount", row["reward_amount"])
        now_iso = utcnow().isoformat()

        embed_source = " ".join(
            p
            for p in [
                row["category"],
                title,
                description,
                brand or "",
                color or "",
                size or "",
                marks or "",
                row["approx_area_name"],
            ]
            if p
        )
        text_vec = self._c.embeddings.embed_text(embed_source)

        self._c.db.execute(
            """
            UPDATE lost_reports
            SET title = ?, description = ?, brand = ?, color = ?, size = ?,
                distinguishing_marks = ?, search_radius_km = ?, reward_amount = ?,
                text_embedding = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                title,
                description,
                brand,
                color,
                size,
                marks,
                radius,
                reward,
                json.dumps(text_vec),
                now_iso,
                report_id,
            ),
        )

        if payload.private_proof is not None:
            sealed = self._c.crypto.encrypt_envelope_json(
                payload.private_proof.model_dump(),
                aad=f"private_proofs:{report_id}:{row['user_id']}",
            )
            self._c.db.execute(
                """
                UPDATE private_proofs
                SET ciphertext = ?, iv = ?, auth_tag = ?, wrapped_dek = ?, key_version = ?, updated_at = ?
                WHERE lost_report_id = ?
                """,
                (
                    sealed.ciphertext,
                    sealed.iv,
                    sealed.auth_tag,
                    sealed.wrapped_dek,
                    sealed.key_version,
                    now_iso,
                    report_id,
                ),
            )

        self._c.audit.log(
            action="report.lost.edit",
            resource_type="lost_report",
            resource_id=report_id,
            actor_user_id=actor_user_id,
            actor_role=actor_role,
            ip_address=ip_address,
            metadata={
                "updated_fields": list(fields.keys())
                + (["private_proof"] if payload.private_proof else [])
            },
        )
        return {"id": report_id, "updated": True}

    def update_found_report(
        self,
        report_id: str,
        actor_user_id: str,
        actor_role: str,
        payload: FoundReportUpdate,
        ip_address: str | None,
    ) -> dict[str, Any]:
        row = self._c.db.fetchone("SELECT * FROM found_reports WHERE id = ?", (report_id,))
        if not row:
            raise ReportError("Found report not found.", status_code=404)
        if row["user_id"] != actor_user_id:
            raise ReportError("Forbidden: only the finder can edit this report.", status_code=403)
        if row["status"] in {"returned_closed", "expired"}:
            raise ReportError("Closed or expired reports cannot be modified.", status_code=400)

        desc = payload.description if payload.description is not None else row["description"]
        color = payload.color if payload.color is not None else row["color"]
        brand = payload.brand if payload.brand is not None else row["brand"]
        held_type = (
            payload.held_at_type if payload.held_at_type is not None else row["held_at_type"]
        )

        mod = TextModerator.moderate_public_report(f"{desc} {payload.inspection_notes or ''}")
        if not mod.allowed:
            raise ReportError(mod.reason or "Updated text failed moderation.", status_code=400)
        desc = TextModerator.mask_sensitive_numbers(desc)

        color_prefix = f"{color.strip().capitalize()} " if color else ""
        public_summary = f"{color_prefix}{row['category']} found near {row['approx_area_name']}"
        now_iso = utcnow().isoformat()

        held_ct, held_iv, held_tag = (
            row["held_at_details_ciphertext"],
            row["held_at_details_iv"],
            row["held_at_details_tag"],
        )
        if payload.held_at_details is not None:
            enc = self._c.crypto.encrypt_column_text(
                payload.held_at_details, aad=f"found_reports:held:{report_id}:{row['user_id']}"
            )
            held_ct, held_iv, held_tag = enc.ciphertext, enc.iv, enc.auth_tag

        insp_ct, insp_iv, insp_tag = (
            row["inspection_notes_ciphertext"],
            row["inspection_notes_iv"],
            row["inspection_notes_tag"],
        )
        if payload.inspection_notes is not None:
            enc_i = self._c.crypto.encrypt_column_text(
                payload.inspection_notes,
                aad=f"found_reports:inspection:{report_id}:{row['user_id']}",
            )
            insp_ct, insp_iv, insp_tag = enc_i.ciphertext, enc_i.iv, enc_i.auth_tag

        embed_source = " ".join(
            p
            for p in [
                row["category"],
                desc,
                brand or "",
                color or "",
                row["distinguishing_marks"] or "",
                row["approx_area_name"],
            ]
            if p
        )
        text_vec = self._c.embeddings.embed_text(embed_source)

        self._c.db.execute(
            """
            UPDATE found_reports
            SET public_summary = ?, description = ?, color = ?, brand = ?, held_at_type = ?,
                held_at_details_ciphertext = ?, held_at_details_iv = ?, held_at_details_tag = ?,
                inspection_notes_ciphertext = ?, inspection_notes_iv = ?, inspection_notes_tag = ?,
                text_embedding = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                public_summary,
                desc,
                color,
                brand,
                held_type,
                held_ct,
                held_iv,
                held_tag,
                insp_ct,
                insp_iv,
                insp_tag,
                json.dumps(text_vec),
                now_iso,
                report_id,
            ),
        )
        self._c.audit.log(
            action="report.found.edit",
            resource_type="found_report",
            resource_id=report_id,
            actor_user_id=actor_user_id,
            actor_role=actor_role,
            ip_address=ip_address,
        )
        return {"id": report_id, "updated": True}

    def get_authorized_media(
        self,
        image_id: str,
        exp: int,
        sig: str,
        actor_user_id: str,
        actor_role: str,
    ) -> tuple[bytes, str]:
        if not self._c.storage.verify_media_signature(image_id, actor_user_id, exp, sig):
            raise ReportError("Invalid or expired signed media URL.", status_code=403)

        img = self._c.db.fetchone("SELECT * FROM report_images WHERE id = ?", (image_id,))
        if not img:
            raise ReportError("Image not found.", status_code=404)

        authorized = img["uploader_id"] == actor_user_id or actor_role in {"moderator", "admin"}
        if not authorized and img["found_report_id"]:
            # Only verified/handover claims allow the claimant to view found item photos
            claim = self._c.db.fetchone(
                """
                SELECT id FROM claims
                WHERE found_report_id = ? AND claimant_id = ?
                  AND status IN ('verified', 'handover_scheduled', 'returned_closed')
                """,
                (img["found_report_id"], actor_user_id),
            )
            authorized = claim is not None
        elif not authorized and img["lost_report_id"]:
            claim = self._c.db.fetchone(
                """
                SELECT id FROM claims
                WHERE lost_report_id = ? AND finder_id = ?
                  AND status IN ('verified', 'handover_scheduled', 'returned_closed')
                """,
                (img["lost_report_id"], actor_user_id),
            )
            authorized = claim is not None

        if not authorized:
            raise ReportError(
                "Forbidden: not authorized to access this private image.", status_code=403
            )

        try:
            data = self._c.storage.get_object(img["storage_key"])
        except StorageAccessError as exc:
            raise ReportError(str(exc), status_code=404) from exc
        return data, img["mime_type"]
