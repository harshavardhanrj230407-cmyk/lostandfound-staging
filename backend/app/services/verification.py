"""Ownership verification question generator & fuzzy/semantic answer evaluator.

Security guarantees:
- Expected proof answers are encrypted at rest inside `claims.questions_ciphertext`
  and NEVER returned to the claimant.
- Claimants are limited to 3 verification attempts per claim, followed by a 24h
  lockout and automatic moderation flag.
- Claimants who fail verification cannot see any additional found-item details.
- Answer evaluation stays in-process; private proof and claimant answers are
  never sent to an external LLM.
"""

from __future__ import annotations

import difflib
import json
import re
import uuid
from datetime import datetime, timedelta
from typing import Any

from app.core.captcha import CaptchaVerificationError
from app.core.container import AppContainer
from app.core.security import utcnow
from app.schemas.models import ClaimAnswerItem
from app.services.campus_service import CampusService, status_label
from app.services.embeddings import cosine_similarity, normalize_tokens


class VerificationError(Exception):
    def __init__(
        self, message: str, status_code: int = 400, extra: dict[str, Any] | None = None
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.extra = extra or {}


def _clean_alnum(val: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (val or "").lower())


class VerificationService:
    def __init__(self, container: AppContainer) -> None:
        self._c = container

    def start_claim(
        self,
        match_id: str,
        claimant_user_id: str,
        captcha_token: str,
        ip_address: str | None,
    ) -> dict[str, Any]:
        try:
            self._c.captcha.verify(captcha_token, ip_address)
        except CaptchaVerificationError as exc:
            raise VerificationError(str(exc), status_code=400) from exc

        match = self._c.db.fetchone("SELECT * FROM matches WHERE id = ?", (match_id,))
        if not match:
            raise VerificationError("Match not found.", status_code=404)

        lost = self._c.db.fetchone(
            "SELECT * FROM lost_reports WHERE id = ?", (match["lost_report_id"],)
        )
        found = self._c.db.fetchone(
            "SELECT * FROM found_reports WHERE id = ?", (match["found_report_id"],)
        )
        if not lost or not found:
            raise VerificationError("Linked reports not found.", status_code=404)

        # Object-level ownership: only the owner of the lost report in this match can claim it
        if lost["user_id"] != claimant_user_id:
            raise VerificationError(
                "Forbidden: you can only verify ownership for your own lost report match.",
                status_code=403,
            )

        # Anti-abuse check: detect one account claiming many distinct items in 24h
        day_ago = (utcnow() - timedelta(hours=24)).isoformat()
        recent_claims = self._c.db.fetchone(
            "SELECT COUNT(*) AS cnt FROM claims WHERE claimant_id = ? AND created_at >= ?",
            (claimant_user_id, day_ago),
        )
        if recent_claims and int(recent_claims["cnt"]) >= 5:
            self._c.db.execute(
                """
                INSERT INTO flags (id, target_type, target_id, reporter_id, reason, severity, status, created_at)
                VALUES (?, 'user', ?, NULL, ?, 'high', 'open', ?)
                """,
                (
                    str(uuid.uuid4()),
                    claimant_user_id,
                    "Suspicious spike: >=5 verification claims started within 24h.",
                    utcnow().isoformat(),
                ),
            )

        existing = self._c.db.fetchone(
            "SELECT * FROM claims WHERE match_id = ? AND claimant_id = ?",
            (match_id, claimant_user_id),
        )
        if existing:
            self._check_lockout(existing)
            q_data = self._c.crypto.decrypt_envelope_json(
                existing["questions_ciphertext"],
                existing["questions_iv"],
                existing["questions_tag"],
                existing["questions_wrapped_dek"],
                1,
                aad=f"claims:questions:{existing['id']}:{claimant_user_id}",
            )
            return self._public_claim_view(existing, q_data)

        # Decrypt owner's private proof & finder's inspection notes to generate 3-5 questions
        proof_row = self._c.db.fetchone(
            "SELECT * FROM private_proofs WHERE lost_report_id = ?", (lost["id"],)
        )
        proof_dict: dict[str, Any] = {}
        if proof_row:
            proof_dict = self._c.crypto.decrypt_envelope_json(
                proof_row["ciphertext"],
                proof_row["iv"],
                proof_row["auth_tag"],
                proof_row["wrapped_dek"],
                proof_row["key_version"],
                aad=f"private_proofs:{lost['id']}:{lost['user_id']}",
            )

        inspection_notes = ""
        if found["inspection_notes_ciphertext"]:
            inspection_notes = self._c.crypto.decrypt_column_text(
                found["inspection_notes_ciphertext"],
                found["inspection_notes_iv"],
                found["inspection_notes_tag"],
                aad=f"found_reports:inspection:{found['id']}:{found['user_id']}",
            )

        questions = self._generate_questions(lost, found, proof_dict, inspection_notes)
        claim_id = str(uuid.uuid4())
        now_iso = utcnow().isoformat()

        sealed = self._c.crypto.encrypt_envelope_json(
            questions,
            aad=f"claims:questions:{claim_id}:{claimant_user_id}",
        )
        self._c.db.execute(
            """
            INSERT INTO claims (
                id, match_id, lost_report_id, found_report_id, claimant_id, finder_id,
                status, questions_ciphertext, questions_iv, questions_tag, questions_wrapped_dek,
                attempt_count, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, 'pending_verification', ?, ?, ?, ?, 0, ?, ?)
            """,
            (
                claim_id,
                match_id,
                lost["id"],
                found["id"],
                claimant_user_id,
                found["user_id"],
                sealed.ciphertext,
                sealed.iv,
                sealed.auth_tag,
                sealed.wrapped_dek,
                now_iso,
                now_iso,
            ),
        )
        self._c.db.execute(
            "UPDATE matches SET status = 'claiming', updated_at = ? WHERE id = ?",
            (now_iso, match_id),
        )
        self._c.db.execute(
            "UPDATE lost_reports SET status = 'verification_pending', updated_at = ? WHERE id = ?",
            (now_iso, lost["id"]),
        )
        self._c.db.execute(
            "UPDATE found_reports SET status = 'verification_pending', updated_at = ? WHERE id = ?",
            (now_iso, found["id"]),
        )
        campus = CampusService(self._c)
        campus.record_status_history(
            "lost",
            lost["id"],
            lost["status"],
            "verification_pending",
            claimant_user_id,
            "user",
            "Claim submitted; ownership verification started.",
        )
        campus.record_status_history(
            "found",
            found["id"],
            found["status"],
            "verification_pending",
            claimant_user_id,
            "user",
            "Claim submitted; ownership verification started.",
        )

        self._c.audit.log(
            action="claim.start",
            resource_type="claim",
            resource_id=claim_id,
            actor_user_id=claimant_user_id,
            actor_role="user",
            ip_address=ip_address,
            metadata={"match_id": match_id, "question_count": len(questions)},
        )
        claim_row = self._c.db.fetchone("SELECT * FROM claims WHERE id = ?", (claim_id,))
        if claim_row is None:
            raise VerificationError("Claim not found.", status_code=404)
        return self._public_claim_view(claim_row, questions)

    def _generate_questions(
        self,
        lost: dict[str, Any],
        found: dict[str, Any],
        proof: dict[str, Any],
        inspection_notes: str,
    ) -> list[dict[str, Any]]:
        questions: list[dict[str, Any]] = []

        if proof.get("wallpaper"):
            questions.append(
                {
                    "question_id": "q_wallpaper",
                    "prompt": "Describe the lock-screen or home-screen wallpaper/theme on the item.",
                    "expected": f"{proof['wallpaper']} {inspection_notes}".strip(),
                    "mode": "semantic",
                }
            )
        if proof.get("bag_contents"):
            questions.append(
                {
                    "question_id": "q_contents",
                    "prompt": "List the specific contents, cards, cash, or accessories inside the item.",
                    "expected": f"{proof['bag_contents']} {inspection_notes}".strip(),
                    "mode": "semantic",
                }
            )
        if proof.get("serial_last4"):
            questions.append(
                {
                    "question_id": "q_serial",
                    "prompt": "Enter the last 4 characters of the serial/IMEI/ID number you registered.",
                    "expected": str(proof["serial_last4"]).strip(),
                    "mode": "exact_code",
                }
            )
        if proof.get("engraved_text"):
            questions.append(
                {
                    "question_id": "q_engraved",
                    "prompt": "What engraved text, initials, or custom label appears on the item?",
                    "expected": str(proof["engraved_text"]).strip(),
                    "mode": "semantic",
                }
            )
        if (
            proof.get("scratches")
            or lost.get("distinguishing_marks")
            or found.get("distinguishing_marks")
        ):
            expected_marks = " ".join(
                p
                for p in [
                    proof.get("scratches"),
                    lost.get("distinguishing_marks"),
                    found.get("distinguishing_marks"),
                ]
                if p
            )
            questions.append(
                {
                    "question_id": "q_marks",
                    "prompt": "Describe any scratches, dents, stickers, or distinguishing marks on the item.",
                    "expected": expected_marks.strip(),
                    "mode": "semantic",
                }
            )
        for idx, fact in enumerate(proof.get("custom_facts") or []):
            if len(questions) >= 5:
                break
            questions.append(
                {
                    "question_id": f"q_fact_{idx + 1}",
                    "prompt": f"Confirm private identifying detail #{idx + 1} (sticker, hidden pocket, charm, or case detail).",
                    "expected": f"{fact} {inspection_notes}".strip(),
                    "mode": "semantic",
                }
            )

        # Ensure at least 3 questions by adding finder inspection / brand-color / loss-context prompts
        if len(questions) < 3 and inspection_notes:
            questions.append(
                {
                    "question_id": "q_inspection",
                    "prompt": "Describe a physical detail observed inside or on the found item that only the owner knows.",
                    "expected": inspection_notes,
                    "mode": "semantic",
                }
            )
        if len(questions) < 3:
            questions.append(
                {
                    "question_id": "q_brand_color",
                    "prompt": "Confirm the exact brand, model/size, and color of your item.",
                    "expected": " ".join(
                        p for p in [lost.get("brand"), lost.get("size"), lost.get("color")] if p
                    )
                    or lost["title"],
                    "mode": "semantic",
                }
            )
        if len(questions) < 3:
            questions.append(
                {
                    "question_id": "q_location_context",
                    "prompt": "Which neighborhood or landmark did you lose the item near?",
                    "expected": lost["approx_area_name"],
                    "mode": "semantic",
                }
            )
        return questions[:5]

    def _check_lockout(self, claim: dict[str, Any]) -> None:
        if claim["status"] == "locked_out" and claim["locked_until"]:
            locked_until = datetime.fromisoformat(claim["locked_until"])
            now = utcnow()
            if locked_until > now:
                retry_secs = max(1, int((locked_until - now).total_seconds()))
                raise VerificationError(
                    "Maximum verification attempts (3) exceeded. Claim is locked for 24 hours and flagged for review.",
                    status_code=423,
                    extra={"retry_after_seconds": retry_secs},
                )

    def get_claim(self, claim_id: str, actor_user_id: str, actor_role: str) -> dict[str, Any]:
        claim = self._c.db.fetchone("SELECT * FROM claims WHERE id = ?", (claim_id,))
        if not claim:
            raise VerificationError("Claim not found.", status_code=404)
        if actor_user_id not in {claim["claimant_id"], claim["finder_id"]} and actor_role not in {
            "moderator",
            "admin",
        }:
            raise VerificationError("Forbidden: not a party to this claim.", status_code=403)

        q_data = self._c.crypto.decrypt_envelope_json(
            claim["questions_ciphertext"],
            claim["questions_iv"],
            claim["questions_tag"],
            claim["questions_wrapped_dek"],
            1,
            aad=f"claims:questions:{claim['id']}:{claim['claimant_id']}",
        )
        view = self._public_claim_view(claim, q_data)
        if actor_user_id == claim["finder_id"] and claim["status"] in {
            "passed_awaiting_finder",
            "verified",
            "handover_scheduled",
            "returned_closed",
        }:
            # Show finder only the sanitized verification result + latest submitted answers to inspect against item
            last_attempt = self._c.db.fetchone(
                "SELECT * FROM verification_attempts WHERE claim_id = ? ORDER BY attempt_number DESC LIMIT 1",
                (claim_id,),
            )
            if last_attempt:
                answers = self._c.crypto.decrypt_column_text(
                    last_attempt["answers_ciphertext"],
                    last_attempt["answers_iv"],
                    last_attempt["answers_tag"],
                    aad=f"claims:attempts:{claim_id}:{last_attempt['attempt_number']}",
                )
                view["claimant_submitted_answers"] = json.loads(answers)
                view["verification_summary"] = last_attempt["evaluation_summary"]
        return view

    def _public_claim_view(
        self, claim: dict[str, Any], questions: list[dict[str, Any]]
    ) -> dict[str, Any]:
        max_attempts = self._c.settings.verification_max_attempts
        return {
            "claim_id": claim["id"],
            "match_id": claim["match_id"],
            "lost_report_id": claim["lost_report_id"],
            "found_report_id": claim["found_report_id"],
            "status": claim["status"],
            "attempt_count": int(claim["attempt_count"]),
            "attempts_remaining": max(0, max_attempts - int(claim["attempt_count"])),
            "locked_until": claim["locked_until"],
            # NEVER return expected answers here
            "questions": [
                {"question_id": q["question_id"], "prompt": q["prompt"]} for q in questions
            ],
        }

    def _score_single_answer(self, q: dict[str, Any], answer: str) -> float:
        expected = str(q["expected"])
        ans = (answer or "").strip()
        if not ans:
            return 0.0

        if q["mode"] == "exact_code":
            c_exp = _clean_alnum(expected)
            c_ans = _clean_alnum(ans)
            if not c_exp:
                return 0.0
            if c_exp == c_ans or (len(c_exp) >= 3 and c_exp in c_ans):
                return 1.0
            return difflib.SequenceMatcher(None, c_exp, c_ans).ratio() * 0.4

        # Fuzzy + semantic comparison
        exp_tokens = set(normalize_tokens(expected))
        ans_tokens = set(normalize_tokens(ans))
        overlap = len(exp_tokens & ans_tokens) / max(1, len(exp_tokens))
        recall_on_ans = len(exp_tokens & ans_tokens) / max(1, len(ans_tokens))
        seq_ratio = difflib.SequenceMatcher(None, expected.lower(), ans.lower()).ratio()
        emb_sim = cosine_similarity(
            self._c.embeddings.embed_text(expected),
            self._c.embeddings.embed_text(ans),
        )
        heuristic_score = min(
            1.0, 0.35 * emb_sim + 0.35 * max(overlap, recall_on_ans) + 0.30 * seq_ratio
        )

        return heuristic_score

    def submit_verification_answers(
        self,
        claim_id: str,
        claimant_user_id: str,
        answers: list[ClaimAnswerItem],
        ip_address: str | None,
    ) -> dict[str, Any]:
        claim = self._c.db.fetchone("SELECT * FROM claims WHERE id = ?", (claim_id,))
        if not claim:
            raise VerificationError("Claim not found.", status_code=404)
        if claim["claimant_id"] != claimant_user_id:
            raise VerificationError(
                "Forbidden: only the claimant can submit verification answers.", status_code=403
            )
        self._check_lockout(claim)

        if claim["status"] in {
            "passed_awaiting_finder",
            "verified",
            "handover_scheduled",
            "returned_closed",
        }:
            raise VerificationError(
                "Ownership verification has already passed for this claim.", status_code=400
            )

        questions = self._c.crypto.decrypt_envelope_json(
            claim["questions_ciphertext"],
            claim["questions_iv"],
            claim["questions_tag"],
            claim["questions_wrapped_dek"],
            1,
            aad=f"claims:questions:{claim['id']}:{claimant_user_id}",
        )
        ans_map = {a.question_id: a.answer for a in answers}
        per_q_scores: list[float] = []
        matched_count = 0
        for q in questions:
            s = self._score_single_answer(q, ans_map.get(q["question_id"], ""))
            per_q_scores.append(s)
            if s >= 0.48:
                matched_count += 1

        avg_score = sum(per_q_scores) / max(1, len(per_q_scores))
        min_required_matches = max(2, (len(questions) + 1) // 2)
        passed = avg_score >= 0.55 and matched_count >= min_required_matches

        now = utcnow()
        now_iso = now.isoformat()
        attempt_num = int(claim["attempt_count"]) + 1
        summary = f"{matched_count} of {len(questions)} verification checks matched."

        # Encrypt submitted answers at rest
        enc_ans = self._c.crypto.encrypt_column_text(
            json.dumps([a.model_dump() for a in answers]),
            aad=f"claims:attempts:{claim_id}:{attempt_num}",
        )
        self._c.db.execute(
            """
            INSERT INTO verification_attempts (
                id, claim_id, attempt_number, answers_ciphertext, answers_iv, answers_tag,
                score, passed, evaluation_summary, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(uuid.uuid4()),
                claim_id,
                attempt_num,
                enc_ans.ciphertext,
                enc_ans.iv,
                enc_ans.auth_tag,
                round(avg_score, 4),
                1 if passed else 0,
                summary,
                now_iso,
            ),
        )

        locked_until_iso = None
        new_status = claim["status"]
        if passed:
            new_status = (
                "passed_awaiting_admin"
                if self._c.settings.require_admin_approval
                else "passed_awaiting_finder"
            )
            # Notify finder to confirm match before chat opens
            notif_body = (
                f"An owner passed ownership verification ({summary}). Awaiting admin review."
                if self._c.settings.require_admin_approval
                else f"An owner passed ownership verification ({summary}). Review and confirm to open private chat."
            )
            self._c.db.execute(
                """
                INSERT INTO notifications (id, user_id, kind, title, body, link_path, created_at)
                VALUES (?, ?, 'verification_passed', 'Claimant passed verification', ?, ?, ?)
                """,
                (
                    str(uuid.uuid4()),
                    claim["finder_id"],
                    notif_body,
                    f"/verification/{claim_id}",
                    now_iso,
                ),
            )
        else:
            if attempt_num >= self._c.settings.verification_max_attempts:
                new_status = "locked_out"
                locked_until_iso = (
                    now + timedelta(hours=self._c.settings.verification_lockout_hours)
                ).isoformat()
                self._c.db.execute(
                    """
                    INSERT INTO flags (id, target_type, target_id, reporter_id, reason, severity, status, created_at)
                    VALUES (?, 'claim', ?, NULL, ?, 'high', 'open', ?)
                    """,
                    (
                        str(uuid.uuid4()),
                        claim_id,
                        f"Claimant failed {attempt_num} verification attempts; 24h lockout triggered.",
                        now_iso,
                    ),
                )

        self._c.db.execute(
            """
            UPDATE claims
            SET attempt_count = ?, status = ?, locked_until = ?, updated_at = ?
            WHERE id = ?
            """,
            (attempt_num, new_status, locked_until_iso, now_iso, claim_id),
        )
        self._c.audit.log(
            action="claim.verify.attempt",
            resource_type="claim",
            resource_id=claim_id,
            actor_user_id=claimant_user_id,
            actor_role="user",
            ip_address=ip_address,
            metadata={"attempt_number": attempt_num, "passed": passed, "status": new_status},
        )
        return {
            "claim_id": claim_id,
            "attempt_number": attempt_num,
            "passed": passed,
            "status": new_status,
            "status_label": status_label(new_status),
            "summary": summary,
            "attempts_remaining": max(0, self._c.settings.verification_max_attempts - attempt_num),
            "locked_until": locked_until_iso,
        }

    def finder_confirm(
        self,
        claim_id: str,
        finder_user_id: str,
        confirm: bool,
        note: str | None,
        ip_address: str | None,
    ) -> dict[str, Any]:
        claim = self._c.db.fetchone("SELECT * FROM claims WHERE id = ?", (claim_id,))
        if not claim:
            raise VerificationError("Claim not found.", status_code=404)
        if claim["finder_id"] != finder_user_id:
            raise VerificationError(
                "Forbidden: only the finder can confirm or dispute this claim.", status_code=403
            )
        if claim["status"] != "passed_awaiting_finder":
            raise VerificationError("Claim is not awaiting finder confirmation.", status_code=400)

        now_iso = utcnow().isoformat()
        if confirm:
            self._c.db.execute(
                "UPDATE claims SET status = 'verified', finder_confirmed_at = ?, updated_at = ? WHERE id = ?",
                (now_iso, now_iso, claim_id),
            )
            self._c.db.execute(
                "UPDATE matches SET status = 'verified', updated_at = ? WHERE id = ?",
                (now_iso, claim["match_id"]),
            )
            self._c.db.execute(
                "UPDATE lost_reports SET status = 'verified', updated_at = ? WHERE id = ?",
                (now_iso, claim["lost_report_id"]),
            )
            self._c.db.execute(
                "UPDATE found_reports SET status = 'verified', updated_at = ? WHERE id = ?",
                (now_iso, claim["found_report_id"]),
            )

            thread_id = str(uuid.uuid4())
            self._c.db.execute(
                """
                INSERT INTO chat_threads (id, claim_id, owner_id, finder_id, status, created_at)
                VALUES (?, ?, ?, ?, 'active', ?)
                """,
                (thread_id, claim_id, claim["claimant_id"], claim["finder_id"], now_iso),
            )
            self._c.db.execute(
                """
                INSERT INTO notifications (id, user_id, kind, title, body, link_path, created_at)
                VALUES (?, ?, 'chat_opened', 'Ownership verified - chat opened', ?, ?, ?)
                """,
                (
                    str(uuid.uuid4()),
                    claim["claimant_id"],
                    "The finder confirmed your ownership. Use encrypted in-app chat to schedule a safe public handover.",
                    f"/chat/{thread_id}",
                    now_iso,
                ),
            )
            self._c.audit.log(
                action="claim.finder.confirm",
                resource_type="claim",
                resource_id=claim_id,
                actor_user_id=finder_user_id,
                actor_role="user",
                ip_address=ip_address,
                metadata={"thread_id": thread_id},
            )
            return {"claim_id": claim_id, "status": "verified", "thread_id": thread_id}

        # Finder disputes -> flag for moderation
        self._c.db.execute(
            "UPDATE claims SET status = 'disputed', updated_at = ? WHERE id = ?",
            (now_iso, claim_id),
        )
        self._c.db.execute(
            "UPDATE lost_reports SET status = 'disputed', updated_at = ? WHERE id = ?",
            (now_iso, claim["lost_report_id"]),
        )
        self._c.db.execute(
            "UPDATE found_reports SET status = 'disputed', updated_at = ? WHERE id = ?",
            (now_iso, claim["found_report_id"]),
        )
        self._c.db.execute(
            """
            INSERT INTO flags (id, target_type, target_id, reporter_id, reason, severity, status, created_at)
            VALUES (?, 'claim', ?, ?, ?, 'high', 'open', ?)
            """,
            (
                str(uuid.uuid4()),
                claim_id,
                finder_user_id,
                note or "Finder rejected claim after verification.",
                now_iso,
            ),
        )
        self._c.audit.log(
            action="claim.finder.dispute",
            resource_type="claim",
            resource_id=claim_id,
            actor_user_id=finder_user_id,
            actor_role="user",
            ip_address=ip_address,
        )
        return {"claim_id": claim_id, "status": "disputed"}
