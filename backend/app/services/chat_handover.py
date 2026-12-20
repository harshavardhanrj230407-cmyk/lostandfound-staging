"""Encrypted private chat, optional mutual contact sharing, 6-digit handover codes, and ratings."""

from __future__ import annotations

import hmac
import secrets
import uuid
from datetime import datetime, timedelta
from typing import Any

from app.core.container import AppContainer
from app.core.moderation import TextModerator
from app.core.security import sha256_hex, utcnow
from app.services.campus_service import CampusService

SAFETY_TIPS = [
    "Always meet in a busy, well-lit public place (police help desk, metro security booth, or bank lobby).",
    "Bring a trusted friend or family member with you to the handover.",
    "Never pay any reward, courier fee, or advance transfer before inspecting your item in person.",
    "Only share your 6-digit handover code with the finder once the item is physically in your hands.",
]

RECOMMENDED_SAFE_SPOTS = [
    {"name": "Nearest Metro Station Security Desk", "type": "security_desk"},
    {"name": "Local Police Station Reception / Help Desk", "type": "police_station"},
    {"name": "Shopping Mall Customer Concierge Counter", "type": "dropoff_partner"},
    {"name": "Campus / Office Main Gate Security Office", "type": "security_desk"},
]


class ChatHandoverError(Exception):
    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


class ChatHandoverService:
    def __init__(self, container: AppContainer) -> None:
        self._c = container

    def _get_authorized_thread(
        self, thread_id: str, actor_user_id: str, actor_role: str
    ) -> dict[str, Any]:
        thread = self._c.db.fetchone("SELECT * FROM chat_threads WHERE id = ?", (thread_id,))
        if not thread:
            raise ChatHandoverError("Chat thread not found.", status_code=404)
        is_party = actor_user_id in {thread["owner_id"], thread["finder_id"]}
        if not is_party and actor_role not in {"moderator", "admin"}:
            raise ChatHandoverError(
                "Forbidden: cannot access another user's private chat.", status_code=403
            )
        return thread

    def get_thread_messages(
        self, thread_id: str, actor_user_id: str, actor_role: str
    ) -> dict[str, Any]:
        thread = self._get_authorized_thread(thread_id, actor_user_id, actor_role)
        if thread["status"] == "purged":
            raise ChatHandoverError(
                "Chat messages have been purged after data retention period.", status_code=410
            )

        rows = self._c.db.fetchall(
            "SELECT * FROM chat_messages WHERE thread_id = ? ORDER BY created_at ASC",
            (thread_id,),
        )
        messages: list[dict[str, Any]] = []
        for r in rows:
            body_obj = self._c.crypto.decrypt_envelope_json(
                r["ciphertext"],
                r["iv"],
                r["auth_tag"],
                r["wrapped_dek"],
                r["key_version"],
                aad=f"chat_messages:{thread_id}:{r['id']}:{r['sender_id']}",
            )
            messages.append(
                {
                    "id": r["id"],
                    "sender_role": "owner" if r["sender_id"] == thread["owner_id"] else "finder",
                    "is_mine": r["sender_id"] == actor_user_id,
                    "message": body_obj["text"],
                    "moderation_flagged": bool(r["moderation_flagged"]),
                    "created_at": r["created_at"],
                }
            )

        # Contact sharing ONLY when BOTH owner and finder explicitly opt in
        both_opted_in = bool(thread["owner_contact_opt_in"] and thread["finder_contact_opt_in"])
        counterpart_contact = None
        if both_opted_in and actor_user_id in {thread["owner_id"], thread["finder_id"]}:
            other_id = (
                thread["finder_id"] if actor_user_id == thread["owner_id"] else thread["owner_id"]
            )
            other = self._c.db.fetchone(
                "SELECT full_name, email, phone_ciphertext, phone_iv, phone_tag FROM users WHERE id = ?",
                (other_id,),
            )
            if other:
                phone = None
                if other["phone_ciphertext"]:
                    phone = self._c.crypto.decrypt_column_text(
                        other["phone_ciphertext"],
                        other["phone_iv"],
                        other["phone_tag"],
                        aad=f"users:phone:{other_id}",
                    )
                counterpart_contact = {
                    "full_name": other["full_name"],
                    "email": other["email"],
                    "phone": phone,
                }

        return {
            "thread_id": thread["id"],
            "claim_id": thread["claim_id"],
            "status": thread["status"],
            "my_role": "owner"
            if actor_user_id == thread["owner_id"]
            else ("finder" if actor_user_id == thread["finder_id"] else actor_role),
            "owner_contact_opt_in": bool(thread["owner_contact_opt_in"]),
            "finder_contact_opt_in": bool(thread["finder_contact_opt_in"]),
            "contact_shared": both_opted_in,
            "counterpart_contact": counterpart_contact,
            "safety_tips": SAFETY_TIPS,
            "messages": messages,
        }

    def send_message(
        self, thread_id: str, sender_user_id: str, sender_role: str, text: str
    ) -> dict[str, Any]:
        thread = self._get_authorized_thread(thread_id, sender_user_id, sender_role)
        if sender_user_id not in {thread["owner_id"], thread["finder_id"]}:
            raise ChatHandoverError("Only thread participants may send messages.", status_code=403)
        if thread["status"] != "active":
            raise ChatHandoverError(f"Chat thread is {thread['status']}.", status_code=400)

        mod = TextModerator.moderate_chat_message(text)
        if not mod.allowed:
            raise ChatHandoverError(
                mod.reason or "Message blocked by safety policy.", status_code=400
            )

        msg_id = str(uuid.uuid4())
        now_iso = utcnow().isoformat()
        sealed = self._c.crypto.encrypt_envelope_json(
            {"text": text.strip()},
            aad=f"chat_messages:{thread_id}:{msg_id}:{sender_user_id}",
        )
        self._c.db.execute(
            """
            INSERT INTO chat_messages (
                id, thread_id, sender_id, ciphertext, iv, auth_tag, wrapped_dek, key_version, moderation_flagged, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                msg_id,
                thread_id,
                sender_user_id,
                sealed.ciphertext,
                sealed.iv,
                sealed.auth_tag,
                sealed.wrapped_dek,
                sealed.key_version,
                1 if mod.flagged else 0,
                now_iso,
            ),
        )
        return {
            "id": msg_id,
            "moderation_flagged": mod.flagged,
            "warnings": mod.warnings,
            "created_at": now_iso,
        }

    def set_contact_opt_in(
        self, thread_id: str, actor_user_id: str, opt_in: bool
    ) -> dict[str, Any]:
        thread = self._get_authorized_thread(thread_id, actor_user_id, "user")
        if actor_user_id == thread["owner_id"]:
            self._c.db.execute(
                "UPDATE chat_threads SET owner_contact_opt_in = ? WHERE id = ?",
                (1 if opt_in else 0, thread_id),
            )
        elif actor_user_id == thread["finder_id"]:
            self._c.db.execute(
                "UPDATE chat_threads SET finder_contact_opt_in = ? WHERE id = ?",
                (1 if opt_in else 0, thread_id),
            )
        else:
            raise ChatHandoverError("Forbidden.", status_code=403)

        updated = self._c.db.fetchone(
            "SELECT owner_contact_opt_in, finder_contact_opt_in FROM chat_threads WHERE id = ?",
            (thread_id,),
        )
        if updated is None:
            raise ChatHandoverError("Chat thread not found.", status_code=404)
        return {
            "owner_contact_opt_in": bool(updated["owner_contact_opt_in"]),
            "finder_contact_opt_in": bool(updated["finder_contact_opt_in"]),
            "contact_shared": bool(
                updated["owner_contact_opt_in"] and updated["finder_contact_opt_in"]
            ),
        }

    def list_my_threads(self, user_id: str) -> list[dict[str, Any]]:
        return self._c.db.fetchall(
            """
            SELECT t.id AS thread_id, t.claim_id, t.status, t.created_at,
                   c.lost_report_id, c.found_report_id, c.status AS claim_status,
                   CASE WHEN t.owner_id = ? THEN 'owner' ELSE 'finder' END AS my_role
            FROM chat_threads t
            JOIN claims c ON c.id = t.claim_id
            WHERE t.owner_id = ? OR t.finder_id = ?
            ORDER BY t.created_at DESC
            """,
            (user_id, user_id, user_id),
        )

    def generate_handover_code(
        self,
        claim_id: str,
        owner_user_id: str,
        recommended_spot: str,
        ip_address: str | None,
    ) -> dict[str, Any]:
        claim = self._c.db.fetchone("SELECT * FROM claims WHERE id = ?", (claim_id,))
        if not claim:
            raise ChatHandoverError("Claim not found.", status_code=404)
        if claim["claimant_id"] != owner_user_id:
            raise ChatHandoverError(
                "Forbidden: only the verified owner can generate a handover code.", status_code=403
            )
        if claim["status"] not in {"verified", "handover_scheduled"}:
            raise ChatHandoverError(
                "Handover code requires verified ownership first.", status_code=400
            )

        code = "".join(str(secrets.randbelow(10)) for _ in range(6))
        now = utcnow()
        expires = now + timedelta(hours=self._c.settings.handover_code_ttl_hours)
        code_hash = sha256_hex(f"{self._c.settings.handover_pepper}:{claim_id}:{code}")

        # Invalidate previous unused handover codes for this claim
        self._c.db.execute(
            "UPDATE handover_codes SET used_at = ? WHERE claim_id = ? AND used_at IS NULL",
            (now.isoformat(), claim_id),
        )
        self._c.db.execute(
            """
            INSERT INTO handover_codes (id, claim_id, issued_to_user_id, code_hash, recommended_spot, expires_at, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(uuid.uuid4()),
                claim_id,
                owner_user_id,
                code_hash,
                recommended_spot.strip(),
                expires.isoformat(),
                now.isoformat(),
            ),
        )

        now_iso = now.isoformat()
        self._c.db.execute(
            "UPDATE claims SET status = 'handover_scheduled', updated_at = ? WHERE id = ?",
            (now_iso, claim_id),
        )
        self._c.db.execute(
            "UPDATE lost_reports SET status = 'handover_scheduled', updated_at = ? WHERE id = ?",
            (now_iso, claim["lost_report_id"]),
        )
        self._c.db.execute(
            "UPDATE found_reports SET status = 'handover_scheduled', updated_at = ? WHERE id = ?",
            (now_iso, claim["found_report_id"]),
        )

        self._c.db.execute(
            """
            INSERT INTO notifications (id, user_id, kind, title, body, link_path, created_at)
            VALUES (?, ?, 'handover_scheduled', 'Handover scheduled', ?, ?, ?)
            """,
            (
                str(uuid.uuid4()),
                claim["finder_id"],
                f"Owner scheduled public handover at: {recommended_spot.strip()}. Ask for the 6-digit code at pickup.",
                f"/handover/{claim_id}",
                now_iso,
            ),
        )
        self._c.audit.log(
            action="handover.code.generate",
            resource_type="claim",
            resource_id=claim_id,
            actor_user_id=owner_user_id,
            actor_role="user",
            ip_address=ip_address,
            metadata={"recommended_spot": recommended_spot.strip()},
        )
        return {
            "claim_id": claim_id,
            "handover_code": code,
            "recommended_spot": recommended_spot.strip(),
            "expires_at": expires.isoformat(),
            "safety_tips": SAFETY_TIPS,
        }

    def confirm_handover_return(
        self,
        claim_id: str,
        finder_user_id: str,
        code: str,
        ip_address: str | None,
    ) -> dict[str, Any]:
        claim = self._c.db.fetchone("SELECT * FROM claims WHERE id = ?", (claim_id,))
        if not claim:
            raise ChatHandoverError("Claim not found.", status_code=404)
        if claim["finder_id"] != finder_user_id:
            raise ChatHandoverError(
                "Forbidden: only the finder can mark the item returned.", status_code=403
            )
        if claim["status"] != "handover_scheduled":
            raise ChatHandoverError("No handover scheduled for this claim.", status_code=400)

        hc = self._c.db.fetchone(
            "SELECT * FROM handover_codes WHERE claim_id = ? AND used_at IS NULL ORDER BY created_at DESC LIMIT 1",
            (claim_id,),
        )
        if not hc:
            raise ChatHandoverError("No active handover code found.", status_code=400)

        now = utcnow()
        if datetime.fromisoformat(hc["expires_at"]) < now:
            raise ChatHandoverError(
                "Handover code expired. Ask owner to regenerate.", status_code=400
            )

        candidate_hash = sha256_hex(f"{self._c.settings.handover_pepper}:{claim_id}:{code.strip()}")
        if not hmac.compare_digest(candidate_hash, hc["code_hash"]):
            raise ChatHandoverError("Invalid 6-digit handover code.", status_code=400)

        now_iso = now.isoformat()
        retention_iso = (now + timedelta(days=self._c.settings.retention_days)).isoformat()

        self._c.db.execute(
            "UPDATE handover_codes SET used_at = ?, used_by_user_id = ? WHERE id = ?",
            (now_iso, finder_user_id, hc["id"]),
        )
        self._c.db.execute(
            "UPDATE claims SET status = 'returned_closed', updated_at = ? WHERE id = ?",
            (now_iso, claim_id),
        )
        self._c.db.execute(
            "UPDATE lost_reports SET status = 'returned_closed', closed_at = ?, retention_expires_at = ?, updated_at = ? WHERE id = ?",
            (now_iso, retention_iso, now_iso, claim["lost_report_id"]),
        )
        self._c.db.execute(
            "UPDATE found_reports SET status = 'returned_closed', closed_at = ?, retention_expires_at = ?, updated_at = ? WHERE id = ?",
            (now_iso, retention_iso, now_iso, claim["found_report_id"]),
        )
        self._c.db.execute(
            "UPDATE chat_threads SET status = 'closed', closed_at = ?, retention_expires_at = ? WHERE claim_id = ?",
            (now_iso, retention_iso, claim_id),
        )
        campus = CampusService(self._c)
        campus.record_status_history(
            "lost",
            claim["lost_report_id"],
            "handover_scheduled",
            "returned_closed",
            finder_user_id,
            "user",
            "Item returned and confirmed via one-time handover code.",
        )
        campus.record_status_history(
            "found",
            claim["found_report_id"],
            "handover_scheduled",
            "returned_closed",
            finder_user_id,
            "user",
            "Item returned and confirmed via one-time handover code.",
        )

        self._c.audit.log(
            action="handover.return.confirmed",
            resource_type="claim",
            resource_id=claim_id,
            actor_user_id=finder_user_id,
            actor_role="user",
            ip_address=ip_address,
            metadata={"retention_expires_at": retention_iso},
        )
        return {
            "claim_id": claim_id,
            "status": "returned_closed",
            "retention_expires_at": retention_iso,
        }

    def submit_rating(
        self, claim_id: str, rater_user_id: str, score: int, comment: str | None
    ) -> dict[str, Any]:
        claim = self._c.db.fetchone("SELECT * FROM claims WHERE id = ?", (claim_id,))
        if not claim:
            raise ChatHandoverError("Claim not found.", status_code=404)
        if claim["status"] != "returned_closed":
            raise ChatHandoverError(
                "Ratings can only be submitted after the item is returned and closed.",
                status_code=400,
            )
        if rater_user_id == claim["claimant_id"]:
            ratee_id = claim["finder_id"]
        elif rater_user_id == claim["finder_id"]:
            ratee_id = claim["claimant_id"]
        else:
            raise ChatHandoverError(
                "Forbidden: only claim participants may submit ratings.", status_code=403
            )

        if comment:
            mod = TextModerator.moderate_chat_message(comment)
            if not mod.allowed:
                raise ChatHandoverError(
                    mod.reason or "Rating comment failed moderation.", status_code=400
                )

        existing = self._c.db.fetchone(
            "SELECT id FROM ratings WHERE claim_id = ? AND rater_id = ?", (claim_id, rater_user_id)
        )
        if existing:
            raise ChatHandoverError("You have already rated this handover.", status_code=409)

        self._c.db.execute(
            """
            INSERT INTO ratings (id, claim_id, rater_id, ratee_id, score, comment, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(uuid.uuid4()),
                claim_id,
                rater_user_id,
                ratee_id,
                score,
                comment,
                utcnow().isoformat(),
            ),
        )
        agg = self._c.db.fetchone(
            "SELECT AVG(score) AS avg_s, COUNT(*) AS cnt FROM ratings WHERE ratee_id = ?",
            (ratee_id,),
        )
        if agg:
            self._c.db.execute(
                "UPDATE users SET trust_score = ?, rating_count = ?, updated_at = ? WHERE id = ?",
                (round(float(agg["avg_s"]), 2), int(agg["cnt"]), utcnow().isoformat(), ratee_id),
            )
        return {"rated": True, "ratee_trust_score": round(float(agg["avg_s"]), 2) if agg else score}
