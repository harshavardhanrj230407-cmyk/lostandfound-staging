"""Automatic Lost & Found Matching Engine.

Pipeline:
1. Hard-filter by:
   - same category
   - active status ('open', 'potential_match', 'verification_pending') and not merged
   - different users (prevents self-match gaming)
   - time window: found_at >= lost_at
   - geo distance (Haversine km <= search_radius_km)
2. Score components:
   - text (default 0.40): semantic embedding cosine similarity + token/keyword overlap
   - image (default 0.30): CLIP/visual embedding cosine similarity (when both sides have photos;
     otherwise weight is re-normalized across active non-image signals)
   - location (default 0.15): spatial proximity decay within radius
   - time (default 0.10): temporal proximity decay after loss timestamp
   - attributes (default 0.05): brand, color, and distinguishing-marks match
3. Threshold check (default >= 0.70) -> creates/updates `matches` with explainable reasons
   and creates blind notifications for both parties WITHOUT leaking identity or secrets.
"""

from __future__ import annotations

import json
import math
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from app.core.container import AppContainer
from app.core.security import utcnow
from app.services.embeddings import cosine_similarity, normalize_tokens


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0088
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))


def _parse_dt(iso_str: str) -> datetime:
    dt = datetime.fromisoformat(iso_str)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt


def _token_jaccard(a: str, b: str) -> float:
    ta = set(normalize_tokens(a))
    tb = set(normalize_tokens(b))
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


def _attr_value_match(a: str | None, b: str | None) -> float | None:
    if not a or not b:
        return None
    sa = set(normalize_tokens(a))
    sb = set(normalize_tokens(b))
    if not sa or not sb:
        return None
    if sa == sb:
        return 1.0
    if sa & sb:
        return 0.75
    return 0.0


CATEGORY_THRESHOLDS: dict[str, float] = {
    "documents": 0.65,
    "wallet": 0.68,
    "phone": 0.70,
    "keys": 0.68,
    "bag": 0.68,
}


def threshold_for_category(category: str, default_threshold: float) -> float:
    return CATEGORY_THRESHOLDS.get(category.strip().lower(), default_threshold)


def classify_strength(score_total: float) -> str:
    if score_total >= 0.85:
        return "Strong"
    if score_total >= 0.70:
        return "Possible"
    return "Weak"


@dataclass(frozen=True)
class MatchScoreBreakdown:
    score_total: float
    score_text: float
    score_image: float
    score_location: float
    score_time: float
    score_attributes: float
    distance_km: float
    explanation: list[str]
    strength_label: str = "Possible"


class MatchingEngine:
    def __init__(self, container: AppContainer) -> None:
        self._c = container

    def score_pair(self, lost: dict[str, Any], found: dict[str, Any]) -> MatchScoreBreakdown | None:
        cfg = self._c.settings

        # 1. Hard filters
        if lost["category"] != found["category"]:
            return None
        if lost["user_id"] == found["user_id"]:
            return None
        if lost.get("merged_into_id") or found.get("merged_into_id"):
            return None

        lost_dt = _parse_dt(lost["lost_at"])
        found_dt = _parse_dt(found["found_at"])
        if found_dt < lost_dt:
            return None

        distance_km = haversine_km(
            float(lost["latitude"]),
            float(lost["longitude"]),
            float(found["latitude"]),
            float(found["longitude"]),
        )
        radius_km = float(lost.get("search_radius_km") or cfg.match_radius_km)
        if distance_km > radius_km:
            return None

        # 2. Text similarity (embedding cosine + lexical/BM25-style overlap)
        lost_text_vec = json.loads(lost["text_embedding"]) if lost.get("text_embedding") else []
        found_text_vec = json.loads(found["text_embedding"]) if found.get("text_embedding") else []
        emb_sim = cosine_similarity(lost_text_vec, found_text_vec)

        lost_lexical = " ".join(
            p
            for p in [
                lost.get("title"),
                lost.get("description"),
                lost.get("brand"),
                lost.get("color"),
                lost.get("distinguishing_marks"),
            ]
            if p
        )
        found_lexical = " ".join(
            p
            for p in [
                found.get("description"),
                found.get("brand"),
                found.get("color"),
                found.get("distinguishing_marks"),
            ]
            if p
        )
        lex_sim = _token_jaccard(lost_lexical, found_lexical)
        score_text = min(1.0, 0.65 * emb_sim + 0.35 * lex_sim)

        # 3. Image similarity (only active when both sides have images)
        lost_img_vec = json.loads(lost["image_embedding"]) if lost.get("image_embedding") else None
        found_img_vec = (
            json.loads(found["image_embedding"]) if found.get("image_embedding") else None
        )
        has_both_images = bool(lost_img_vec and found_img_vec)
        score_image = (
            cosine_similarity(lost_img_vec, found_img_vec)
            if has_both_images and lost_img_vec is not None and found_img_vec is not None
            else 0.0
        )

        # 4. Location score (smooth distance decay inside search radius)
        score_location = max(0.0, 1.0 - (distance_km / max(radius_km, 0.5)) ** 0.85)

        # 5. Time proximity (exponential decay with 7-day characteristic window)
        delta_hours = max(0.0, (found_dt - lost_dt).total_seconds() / 3600.0)
        score_time = math.exp(-delta_hours / 168.0)

        # 6. Attribute overlap (brand, color, distinguishing marks)
        attr_scores: list[float] = []
        brand_match = _attr_value_match(lost.get("brand"), found.get("brand"))
        color_match = _attr_value_match(lost.get("color"), found.get("color"))
        marks_match = _attr_value_match(
            lost.get("distinguishing_marks"), found.get("distinguishing_marks")
        )
        for m in (brand_match, color_match, marks_match):
            if m is not None:
                attr_scores.append(m)
        score_attributes = sum(attr_scores) / len(attr_scores) if attr_scores else 0.5

        # Weighted aggregation (re-normalize cleanly if photos are absent on one/both sides)
        if has_both_images:
            total = (
                cfg.weight_text * score_text
                + cfg.weight_image * score_image
                + cfg.weight_location * score_location
                + cfg.weight_time * score_time
                + cfg.weight_attributes * score_attributes
            )
        else:
            active_weight = (
                cfg.weight_text + cfg.weight_location + cfg.weight_time + cfg.weight_attributes
            )
            total = (
                cfg.weight_text * score_text
                + cfg.weight_location * score_location
                + cfg.weight_time * score_time
                + cfg.weight_attributes * score_attributes
            ) / max(active_weight, 1e-6)

        # Build human-readable, privacy-safe explainable breakdown
        reasons = [f"matched on: category ({lost['category']})"]
        if color_match is not None and color_match >= 0.75:
            reasons.append(f"color ({found.get('color')})")
        if brand_match is not None and brand_match >= 0.75:
            reasons.append(f"brand ({found.get('brand')})")
        if marks_match is not None and marks_match >= 0.5:
            reasons.append("distinguishing marks overlap")
        reasons.append(f"location within {distance_km:.1f} km")
        if delta_hours <= 48:
            reasons.append(f"time window (+{delta_hours:.0f}h)")
        if score_text >= 0.55:
            reasons.append(f"description similarity ({round(score_text * 100)}%)")
        if has_both_images and score_image >= 0.65:
            reasons.append(f"visual photo similarity ({round(score_image * 100)}%)")

        rounded_total = round(min(1.0, total), 4)
        return MatchScoreBreakdown(
            score_total=rounded_total,
            score_text=round(score_text, 4),
            score_image=round(score_image, 4),
            score_location=round(score_location, 4),
            score_time=round(score_time, 4),
            score_attributes=round(score_attributes, 4),
            distance_km=round(distance_km, 3),
            explanation=reasons,
            strength_label=classify_strength(rounded_total),
        )

    def run_for_report(self, report_type: str, report_id: str) -> int:
        """Run matching for one newly created or edited lost/found report."""
        active_statuses = ("open", "potential_match", "verification_pending")
        created_or_updated = 0

        if report_type == "lost":
            lost = self._c.db.fetchone(
                "SELECT * FROM lost_reports WHERE id = ? AND status IN (?, ?, ?)",
                (report_id, *active_statuses),
            )
            if not lost:
                return 0
            candidates = self._c.db.fetchall(
                """
                SELECT * FROM found_reports
                WHERE category = ? AND status IN (?, ?, ?) AND merged_into_id IS NULL
                """,
                (lost["category"], *active_statuses),
            )
            for found_report in candidates:
                if self._evaluate_and_persist(lost, found_report):
                    created_or_updated += 1
        elif report_type == "found":
            found = self._c.db.fetchone(
                "SELECT * FROM found_reports WHERE id = ? AND status IN (?, ?, ?)",
                (report_id, *active_statuses),
            )
            if not found:
                return 0
            candidates = self._c.db.fetchall(
                """
                SELECT * FROM lost_reports
                WHERE category = ? AND status IN (?, ?, ?) AND merged_into_id IS NULL
                """,
                (found["category"], *active_statuses),
            )
            for lost in candidates:
                if self._evaluate_and_persist(lost, found):
                    created_or_updated += 1
        return created_or_updated

    def run_all_open(self) -> int:
        """Periodic batch re-matching across all open reports."""
        lost_rows = self._c.db.fetchall(
            """
            SELECT * FROM lost_reports
            WHERE status IN ('open', 'potential_match', 'verification_pending')
              AND merged_into_id IS NULL
            """
        )
        total = 0
        for lost in lost_rows:
            total += self.run_for_report("lost", lost["id"])
        return total

    def _evaluate_and_persist(self, lost: dict[str, Any], found: dict[str, Any]) -> bool:
        breakdown = self.score_pair(lost, found)
        min_thresh = threshold_for_category(lost["category"], self._c.settings.match_threshold)
        if breakdown is None or breakdown.score_total < min_thresh:
            return False

        now_iso = utcnow().isoformat()
        existing = self._c.db.fetchone(
            "SELECT id, status FROM matches WHERE lost_report_id = ? AND found_report_id = ?",
            (lost["id"], found["id"]),
        )
        if existing:
            # Never overwrite manual admin rejection/confirmation or already-verified matches
            if existing["status"] in {
                "verified",
                "manual_confirmed",
                "manual_rejected",
                "rejected",
            }:
                return False
            self._c.db.execute(
                """
                UPDATE matches
                SET score_total = ?, score_text = ?, score_image = ?, score_location = ?,
                    score_time = ?, score_attributes = ?, distance_km = ?, explanation = ?,
                    strength_label = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    breakdown.score_total,
                    breakdown.score_text,
                    breakdown.score_image,
                    breakdown.score_location,
                    breakdown.score_time,
                    breakdown.score_attributes,
                    breakdown.distance_km,
                    json.dumps(breakdown.explanation),
                    breakdown.strength_label,
                    now_iso,
                    existing["id"],
                ),
            )
            return True

        match_id = str(uuid.uuid4())
        self._c.db.execute(
            """
            INSERT INTO matches (
                id, lost_report_id, found_report_id, score_total, score_text, score_image,
                score_location, score_time, score_attributes, distance_km, explanation,
                strength_label, review_state, status, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', 'notified', ?, ?)
            """,
            (
                match_id,
                lost["id"],
                found["id"],
                breakdown.score_total,
                breakdown.score_text,
                breakdown.score_image,
                breakdown.score_location,
                breakdown.score_time,
                breakdown.score_attributes,
                breakdown.distance_km,
                json.dumps(breakdown.explanation),
                breakdown.strength_label,
                now_iso,
                now_iso,
            ),
        )

        # Advance open statuses -> potential_match
        self._c.db.execute(
            "UPDATE lost_reports SET status = 'potential_match', updated_at = ? WHERE id = ? AND status = 'open'",
            (now_iso, lost["id"]),
        )
        self._c.db.execute(
            "UPDATE found_reports SET status = 'potential_match', updated_at = ? WHERE id = ? AND status = 'open'",
            (now_iso, found["id"]),
        )

        # Blind notifications (ZERO PII, ZERO identity, ZERO private proof leaked)
        self._notify_blind(
            user_id=lost["user_id"],
            kind="potential_match",
            title="Potential match detected",
            body=(
                f"A found {lost['category']} near {found['approx_area_name']} matched your report "
                f"({round(breakdown.score_total * 100)}% confidence). Start ownership verification to proceed."
            ),
            link_path=f"/matches?matchId={match_id}",
        )
        self._notify_blind(
            user_id=found["user_id"],
            kind="potential_match",
            title="Possible owner matched",
            body=(
                f"A lost {found['category']} report matched your found item "
                f"({round(breakdown.score_total * 100)}% confidence). No contact details are shared until verified."
            ),
            link_path=f"/matches?matchId={match_id}",
        )
        return True

    def _notify_blind(self, user_id: str, kind: str, title: str, body: str, link_path: str) -> None:
        self._c.db.execute(
            """
            INSERT INTO notifications (id, user_id, kind, title, body, link_path, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (str(uuid.uuid4()), user_id, kind, title, body, link_path, utcnow().isoformat()),
        )

    def list_matches_for_user(self, user_id: str) -> list[dict[str, Any]]:
        rows = self._c.db.fetchall(
            """
            SELECT m.*, l.user_id AS owner_id, l.title AS lost_title, l.category,
                   l.approx_area_name AS lost_area,
                   f.user_id AS finder_id, f.public_summary AS found_summary,
                   f.approx_area_name AS found_area, f.held_at_type
            FROM matches m
            JOIN lost_reports l ON l.id = m.lost_report_id
            JOIN found_reports f ON f.id = m.found_report_id
            WHERE (l.user_id = ? OR f.user_id = ?)
              AND m.status NOT IN ('rejected', 'manual_rejected')
            ORDER BY m.score_total DESC, m.created_at DESC
            """,
            (user_id, user_id),
        )
        out: list[dict[str, Any]] = []
        for r in rows:
            role_in_match = "owner" if r["owner_id"] == user_id else "finder"
            out.append(
                {
                    "match_id": r["id"],
                    "role": role_in_match,
                    "lost_report_id": r["lost_report_id"],
                    "found_report_id": r["found_report_id"],
                    "category": r["category"],
                    "lost_title": r["lost_title"]
                    if role_in_match == "owner"
                    else f"Lost {r['category']} near {r['lost_area']}",
                    "found_summary": r["found_summary"],
                    "held_at_type": r["held_at_type"],
                    "score_total": float(r["score_total"]),
                    "breakdown": {
                        "text": float(r["score_text"]),
                        "image": float(r["score_image"]),
                        "location": float(r["score_location"]),
                        "time": float(r["score_time"]),
                        "attributes": float(r["score_attributes"]),
                    },
                    "distance_km": float(r["distance_km"]),
                    "explanation": json.loads(r["explanation"])
                    if isinstance(r["explanation"], str)
                    else r["explanation"],
                    "strength_label": r.get("strength_label")
                    or classify_strength(float(r["score_total"])),
                    "review_state": r.get("review_state") or "pending",
                    "status": r["status"],
                    "created_at": r["created_at"],
                }
            )
        return out

    def record_match_outcome(
        self,
        *,
        match_id: str,
        actor_user_id: str,
        actor_role: str,
        outcome: str,
        note: str = "",
    ) -> dict[str, Any]:
        """Record human review outcome (confirmed/dismissed/wrong) for a match lead."""
        clean_outcome = outcome.strip().lower()
        if clean_outcome not in {"confirmed", "dismissed", "wrong"}:
            raise ValueError("outcome must be 'confirmed', 'dismissed', or 'wrong'.")
        row = self._c.db.fetchone(
            """
            SELECT m.id, l.user_id AS owner_id, f.user_id AS finder_id
            FROM matches m
            JOIN lost_reports l ON l.id = m.lost_report_id
            JOIN found_reports f ON f.id = m.found_report_id
            WHERE m.id = ?
            """,
            (match_id,),
        )
        if not row:
            raise LookupError("Match not found.")
        if actor_role not in {"moderator", "admin"} and actor_user_id not in {
            row["owner_id"],
            row["finder_id"],
        }:
            raise PermissionError("Forbidden: you are not part of this match.")
        now_iso = utcnow().isoformat()
        new_status = "manual_rejected" if clean_outcome in {"dismissed", "wrong"} else "notified"
        self._c.db.execute(
            """
            UPDATE matches
            SET review_state = ?, reviewed_by = ?, reviewed_at = ?, review_note = ?,
                status = ?, updated_at = ?
            WHERE id = ?
            """,
            (clean_outcome, actor_user_id, now_iso, note.strip(), new_status, now_iso, match_id),
        )
        return {
            "match_id": match_id,
            "review_state": clean_outcome,
            "reviewed_at": now_iso,
        }
