"""Admin moderation, analytics, audit queries, DPDP/GDPR export/deletion, and 90-day retention purge."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from app.core.container import AppContainer
from app.core.security import utcnow


class AdminError(Exception):
    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


class AdminRetentionService:
    def __init__(self, container: AppContainer) -> None:
        self._c = container

    # ------------------------------------------------------------------
    # Profile & DPDP / GDPR Compliance
    # ------------------------------------------------------------------
    def get_profile(self, user_id: str) -> dict[str, Any]:
        u = self._c.db.fetchone("SELECT * FROM users WHERE id = ?", (user_id,))
        if not u:
            raise AdminError("User not found.", status_code=404)
        phone = None
        if u["phone_ciphertext"]:
            phone = self._c.crypto.decrypt_column_text(
                u["phone_ciphertext"], u["phone_iv"], u["phone_tag"], aad=f"users:phone:{user_id}"
            )
        address = None
        if u["address_ciphertext"]:
            address = self._c.crypto.decrypt_column_text(
                u["address_ciphertext"],
                u["address_iv"],
                u["address_tag"],
                aad=f"users:address:{user_id}",
            )
        return {
            "id": u["id"],
            "email": u["email"],
            "full_name": u["full_name"],
            "role": u["role"],
            "email_verified": bool(u["email_verified"]),
            "phone": phone,
            "phone_verified": bool(u["phone_verified"]),
            "address": address,
            "totp_enabled": bool(u["totp_enabled"]),
            "trust_score": float(u["trust_score"]),
            "rating_count": int(u["rating_count"]),
            "dpdp_consent_at": u["dpdp_consent_at"],
            "marketing_consent": bool(u["marketing_consent"]),
            "created_at": u["created_at"],
        }

    def update_profile(
        self,
        user_id: str,
        full_name: str | None,
        phone: str | None,
        address: str | None,
        marketing_consent: bool | None,
    ) -> dict[str, Any]:
        u = self._c.db.fetchone("SELECT * FROM users WHERE id = ?", (user_id,))
        if not u:
            raise AdminError("User not found.", status_code=404)
        now_iso = utcnow().isoformat()

        new_name = full_name.strip() if full_name else u["full_name"]
        new_mkt = (
            (1 if marketing_consent else 0)
            if marketing_consent is not None
            else u["marketing_consent"]
        )

        p_ct, p_iv, p_tag, p_hmac = (
            u["phone_ciphertext"],
            u["phone_iv"],
            u["phone_tag"],
            u["phone_hmac"],
        )
        if phone is not None:
            cleaned = phone.strip()
            if cleaned:
                enc = self._c.crypto.encrypt_column_text(cleaned, aad=f"users:phone:{user_id}")
                p_ct, p_iv, p_tag = enc.ciphertext, enc.iv, enc.auth_tag
                p_hmac = self._c.crypto.blind_index(cleaned)
            else:
                p_ct = p_iv = p_tag = p_hmac = None

        a_ct, a_iv, a_tag = u["address_ciphertext"], u["address_iv"], u["address_tag"]
        if address is not None:
            cleaned_a = address.strip()
            if cleaned_a:
                enc_a = self._c.crypto.encrypt_column_text(
                    cleaned_a, aad=f"users:address:{user_id}"
                )
                a_ct, a_iv, a_tag = enc_a.ciphertext, enc_a.iv, enc_a.auth_tag
            else:
                a_ct = a_iv = a_tag = None

        self._c.db.execute(
            """
            UPDATE users
            SET full_name = ?, phone_ciphertext = ?, phone_iv = ?, phone_tag = ?, phone_hmac = ?,
                address_ciphertext = ?, address_iv = ?, address_tag = ?, marketing_consent = ?, updated_at = ?
            WHERE id = ?
            """,
            (new_name, p_ct, p_iv, p_tag, p_hmac, a_ct, a_iv, a_tag, new_mkt, now_iso, user_id),
        )
        return self.get_profile(user_id)

    def export_user_data(self, user_id: str, ip_address: str | None) -> dict[str, Any]:
        profile = self.get_profile(user_id)
        lost = self._c.db.fetchall(
            "SELECT id, category, title, description, brand, color, size, approx_area_name, lost_at, status, created_at FROM lost_reports WHERE user_id = ?",
            (user_id,),
        )
        found = self._c.db.fetchall(
            "SELECT id, category, public_summary, description, brand, color, approx_area_name, held_at_type, found_at, status, created_at FROM found_reports WHERE user_id = ?",
            (user_id,),
        )
        claims = self._c.db.fetchall(
            "SELECT id, match_id, status, attempt_count, created_at FROM claims WHERE claimant_id = ? OR finder_id = ?",
            (user_id, user_id),
        )
        ratings = self._c.db.fetchall(
            "SELECT claim_id, score, comment, created_at FROM ratings WHERE rater_id = ?",
            (user_id,),
        )
        self._c.audit.log(
            action="privacy.data.export",
            resource_type="user",
            resource_id=user_id,
            actor_user_id=user_id,
            actor_role=profile["role"],
            ip_address=ip_address,
        )
        return {
            "exported_at": utcnow().isoformat(),
            "profile": profile,
            "lost_reports": lost,
            "found_reports": found,
            "claims": claims,
            "ratings_given": ratings,
        }

    def delete_user_account(self, user_id: str, ip_address: str | None) -> dict[str, Any]:
        u = self._c.db.fetchone("SELECT id, role FROM users WHERE id = ?", (user_id,))
        if not u:
            raise AdminError("User not found.", status_code=404)
        now_iso = utcnow().isoformat()

        # Delete physical uploaded images from private storage
        imgs = self._c.db.fetchall(
            "SELECT storage_key FROM report_images WHERE uploader_id = ?", (user_id,)
        )
        for img in imgs:
            self._c.storage.delete_object(img["storage_key"])

        # Remove user reports & private proofs (cascades report_images)
        self._c.db.execute("DELETE FROM lost_reports WHERE user_id = ?", (user_id,))
        self._c.db.execute("DELETE FROM found_reports WHERE user_id = ?", (user_id,))
        self._c.db.execute("DELETE FROM notifications WHERE user_id = ?", (user_id,))
        self._c.db.execute(
            "UPDATE refresh_tokens SET revoked_at = ? WHERE user_id = ? AND revoked_at IS NULL",
            (now_iso, user_id),
        )

        # Anonymize user row while retaining referential integrity for append-only audit logs
        anon_email = f"deleted+{user_id}@erased.local"
        self._c.db.execute(
            """
            UPDATE users
            SET email = ?, full_name = 'Deleted User', email_verified = 0,
                phone_ciphertext = NULL, phone_iv = NULL, phone_tag = NULL, phone_hmac = NULL, phone_verified = 0,
                address_ciphertext = NULL, address_iv = NULL, address_tag = NULL,
                totp_secret_ciphertext = NULL, totp_secret_iv = NULL, totp_secret_tag = NULL, totp_enabled = 0,
                status = 'deleted', deleted_at = ?, updated_at = ?
            WHERE id = ?
            """,
            (anon_email, now_iso, now_iso, user_id),
        )
        self._c.audit.log(
            action="privacy.account.delete",
            resource_type="user",
            resource_id=user_id,
            actor_user_id=user_id,
            actor_role=u["role"],
            ip_address=ip_address,
        )
        return {"deleted": True, "erased_at": now_iso}

    def purge_expired_retention(self) -> dict[str, int]:
        """Auto-delete closed reports, images, private proofs, and chats past retention_expires_at."""
        now_iso = utcnow().isoformat()
        purged_chats = 0
        purged_lost = 0
        purged_found = 0
        purged_access_tokens = self._c.db.execute(
            "DELETE FROM revoked_access_tokens WHERE expires_at <= ?", (now_iso,)
        )

        expired_threads = self._c.db.fetchall(
            "SELECT id FROM chat_threads WHERE retention_expires_at IS NOT NULL AND retention_expires_at <= ? AND status != 'purged'",
            (now_iso,),
        )
        for th in expired_threads:
            self._c.db.execute("DELETE FROM chat_messages WHERE thread_id = ?", (th["id"],))
            self._c.db.execute(
                "UPDATE chat_threads SET status = 'purged' WHERE id = ?", (th["id"],)
            )
            purged_chats += 1

        expired_lost = self._c.db.fetchall(
            "SELECT id FROM lost_reports WHERE retention_expires_at IS NOT NULL AND retention_expires_at <= ?",
            (now_iso,),
        )
        for lr in expired_lost:
            imgs = self._c.db.fetchall(
                "SELECT storage_key FROM report_images WHERE lost_report_id = ?", (lr["id"],)
            )
            for img in imgs:
                self._c.storage.delete_object(img["storage_key"])
            self._c.db.execute("DELETE FROM lost_reports WHERE id = ?", (lr["id"],))
            purged_lost += 1

        expired_found = self._c.db.fetchall(
            "SELECT id FROM found_reports WHERE retention_expires_at IS NOT NULL AND retention_expires_at <= ?",
            (now_iso,),
        )
        for fr in expired_found:
            imgs = self._c.db.fetchall(
                "SELECT storage_key FROM report_images WHERE found_report_id = ?", (fr["id"],)
            )
            for img in imgs:
                self._c.storage.delete_object(img["storage_key"])
            self._c.db.execute("DELETE FROM found_reports WHERE id = ?", (fr["id"],))
            purged_found += 1

        return {
            "purged_chats": purged_chats,
            "purged_lost_reports": purged_lost,
            "purged_found_reports": purged_found,
            "purged_access_tokens": purged_access_tokens,
        }

    # ------------------------------------------------------------------
    # Moderation & Admin Controls
    # ------------------------------------------------------------------
    def create_user_flag(
        self, reporter_id: str, target_type: str, target_id: str, reason: str
    ) -> dict[str, Any]:
        flag_id = str(uuid.uuid4())
        self._c.db.execute(
            """
            INSERT INTO flags (id, target_type, target_id, reporter_id, reason, severity, status, created_at)
            VALUES (?, ?, ?, ?, ?, 'medium', 'open', ?)
            """,
            (flag_id, target_type, target_id, reporter_id, reason.strip(), utcnow().isoformat()),
        )
        return {"flag_id": flag_id, "status": "open"}

    def get_moderation_queue(self) -> dict[str, Any]:
        flags = self._c.db.fetchall(
            "SELECT * FROM flags WHERE status IN ('open', 'reviewing') ORDER BY created_at DESC LIMIT 100"
        )
        disputed_claims = self._c.db.fetchall(
            "SELECT id, match_id, lost_report_id, found_report_id, claimant_id, finder_id, status, attempt_count, updated_at FROM claims WHERE status IN ('disputed', 'locked_out') ORDER BY updated_at DESC LIMIT 50"
        )
        suspicious_users = self._c.db.fetchall(
            "SELECT id, email, full_name, role, status, failed_login_attempts, trust_score, created_at FROM users WHERE status = 'suspended' OR failed_login_attempts >= 3 ORDER BY updated_at DESC LIMIT 50"
        )
        return {
            "flags": flags,
            "disputed_or_locked_claims": disputed_claims,
            "flagged_accounts": suspicious_users,
        }

    def resolve_flag(
        self, flag_id: str, moderator_id: str, moderator_role: str, status: str, note: str
    ) -> dict[str, Any]:
        flag = self._c.db.fetchone("SELECT id FROM flags WHERE id = ?", (flag_id,))
        if not flag:
            raise AdminError("Flag not found.", status_code=404)
        now_iso = utcnow().isoformat()
        self._c.db.execute(
            "UPDATE flags SET status = ?, resolved_by = ?, resolution_note = ?, resolved_at = ? WHERE id = ?",
            (status, moderator_id, note, now_iso, flag_id),
        )
        self._c.audit.log(
            action="admin.flag.resolve",
            resource_type="flag",
            resource_id=flag_id,
            actor_user_id=moderator_id,
            actor_role=moderator_role,
            metadata={"status": status, "note": note},
        )
        return {"flag_id": flag_id, "status": status}

    def set_user_status(
        self,
        target_user_id: str,
        new_status: str,
        reason: str,
        admin_id: str,
        ip_address: str | None,
    ) -> dict[str, Any]:
        target = self._c.db.fetchone("SELECT id, status FROM users WHERE id = ?", (target_user_id,))
        if not target:
            raise AdminError("User not found.", status_code=404)
        if target["status"] == "deleted":
            raise AdminError("Cannot modify a deleted user.", status_code=400)
        if target_user_id == admin_id and new_status == "suspended":
            raise AdminError("Admins cannot suspend themselves.", status_code=400)

        now_iso = utcnow().isoformat()
        self._c.db.execute(
            "UPDATE users SET status = ?, updated_at = ? WHERE id = ?",
            (new_status, now_iso, target_user_id),
        )
        if new_status == "suspended":
            self._c.db.execute(
                "UPDATE refresh_tokens SET revoked_at = ? WHERE user_id = ? AND revoked_at IS NULL",
                (now_iso, target_user_id),
            )
        self._c.audit.log(
            action=f"admin.user.{new_status}",
            resource_type="user",
            resource_id=target_user_id,
            actor_user_id=admin_id,
            actor_role="admin",
            ip_address=ip_address,
            metadata={"reason": reason},
        )
        return {"user_id": target_user_id, "status": new_status}

    def merge_duplicate_reports(
        self,
        report_type: str,
        primary_id: str,
        duplicate_id: str,
        reason: str,
        admin_id: str,
        ip_address: str | None,
    ) -> dict[str, Any]:
        if primary_id == duplicate_id:
            raise AdminError("primary_id and duplicate_id must differ.", status_code=400)
        tables = {"lost": "lost_reports", "found": "found_reports"}
        if report_type not in tables:
            raise AdminError("Invalid report_type.", status_code=400)
        table = tables[report_type]
        p = self._c.db.fetchone(
            f"SELECT id FROM {table} WHERE id = ?",  # nosec B608 - allow-listed identifier.
            (primary_id,),
        )
        d = self._c.db.fetchone(
            f"SELECT id FROM {table} WHERE id = ?",  # nosec B608 - allow-listed identifier.
            (duplicate_id,),
        )
        if not p or not d:
            raise AdminError("Primary or duplicate report not found.", status_code=404)
        now_iso = utcnow().isoformat()
        self._c.db.execute(
            f"UPDATE {table} SET merged_into_id = ?, status = 'expired', closed_at = ?, updated_at = ? WHERE id = ?",  # nosec B608 - allow-listed identifier.
            (primary_id, now_iso, now_iso, duplicate_id),
        )
        self._c.audit.log(
            action="admin.report.merge",
            resource_type=f"{report_type}_report",
            resource_id=duplicate_id,
            actor_user_id=admin_id,
            actor_role="admin",
            ip_address=ip_address,
            metadata={"primary_id": primary_id, "reason": reason},
        )
        return {"merged_duplicate_id": duplicate_id, "primary_id": primary_id}

    def override_match(
        self,
        match_id: str,
        action: str,
        reason: str,
        admin_id: str,
        ip_address: str | None,
    ) -> dict[str, Any]:
        m = self._c.db.fetchone("SELECT * FROM matches WHERE id = ?", (match_id,))
        if not m:
            raise AdminError("Match not found.", status_code=404)
        now_iso = utcnow().isoformat()
        self._c.db.execute(
            """
            UPDATE matches
            SET status = ?, manual_override_by = ?, manual_override_reason = ?, updated_at = ?
            WHERE id = ?
            """,
            (action, admin_id, reason, now_iso, match_id),
        )
        if action == "manual_confirmed":
            self._c.db.execute(
                "UPDATE lost_reports SET status = 'potential_match', updated_at = ? WHERE id = ? AND status = 'open'",
                (now_iso, m["lost_report_id"]),
            )
            self._c.db.execute(
                "UPDATE found_reports SET status = 'potential_match', updated_at = ? WHERE id = ? AND status = 'open'",
                (now_iso, m["found_report_id"]),
            )
        self._c.audit.log(
            action="admin.match.override",
            resource_type="match",
            resource_id=match_id,
            actor_user_id=admin_id,
            actor_role="admin",
            ip_address=ip_address,
            metadata={"action": action, "reason": reason},
        )
        return {"match_id": match_id, "status": action}

    def get_audit_logs(self, limit: int = 100) -> dict[str, Any]:
        limit = max(1, min(500, limit))
        rows = self._c.db.fetchall(
            "SELECT * FROM audit_logs ORDER BY created_at DESC LIMIT ?",
            (limit,),
        )
        chain_ok, total_entries = self._c.audit.verify_chain()
        return {"chain_valid": chain_ok, "total_entries": total_entries, "logs": rows}

    def get_analytics(self) -> dict[str, Any]:
        lost_cats = self._c.db.fetchall(
            "SELECT category, COUNT(*) AS count FROM lost_reports GROUP BY category"
        )
        found_cats = self._c.db.fetchall(
            "SELECT category, COUNT(*) AS count FROM found_reports GROUP BY category"
        )
        total_lost = sum(int(r["count"]) for r in lost_cats)
        total_found = sum(int(r["count"]) for r in found_cats)

        matched_lost = self._c.db.fetchone(
            "SELECT COUNT(DISTINCT lost_report_id) AS cnt FROM matches WHERE status != 'rejected' AND status != 'manual_rejected'"
        )
        returned = self._c.db.fetchall(
            "SELECT created_at, closed_at FROM lost_reports WHERE status = 'returned_closed' AND closed_at IS NOT NULL"
        )

        durations_hours: list[float] = []
        for r in returned:
            c1 = datetime.fromisoformat(r["created_at"])
            c2 = datetime.fromisoformat(r["closed_at"])
            durations_hours.append(max(0.0, (c2 - c1).total_seconds() / 3600.0))
        avg_return_hours = (
            round(sum(durations_hours) / len(durations_hours), 2) if durations_hours else 0.0
        )

        open_flags = self._c.db.fetchone(
            "SELECT COUNT(*) AS cnt FROM flags WHERE status IN ('open', 'reviewing')"
        )
        total_flags = self._c.db.fetchone("SELECT COUNT(*) AS cnt FROM flags")

        return {
            "total_lost_reports": total_lost,
            "total_found_reports": total_found,
            "lost_by_category": {r["category"]: int(r["count"]) for r in lost_cats},
            "found_by_category": {r["category"]: int(r["count"]) for r in found_cats},
            "match_rate": round((int(matched_lost["cnt"]) / total_lost), 4)
            if total_lost > 0 and matched_lost
            else 0.0,
            "returned_count": len(returned),
            "avg_time_to_return_hours": avg_return_hours,
            "open_fraud_flags": int(open_flags["cnt"]) if open_flags else 0,
            "total_fraud_flags": int(total_flags["cnt"]) if total_flags else 0,
        }
