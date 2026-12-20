"""Synthetic labelled matching evaluation harness for FindIt (120 pairs).

Contains NO real personal data — all pairs are generated deterministically from
invented Bengaluru scenarios, including hard negatives (same locality, category,
colour, and date window with different items/brands/marks).

Usage:
    python backend/scripts/eval_matching.py
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

LOCALITIES = [
    ("Jayanagar", 12.9250, 77.5938),
    ("Koramangala", 12.9352, 77.6245),
    ("Indiranagar", 12.9784, 77.6408),
    ("Majestic", 12.9767, 77.5713),
    ("MG Road", 12.9756, 77.6066),
    ("Whitefield", 12.9698, 77.7499),
    ("HSR Layout", 12.9121, 77.6446),
    ("Malleshwaram", 13.0031, 77.5643),
    ("Electronic City", 12.8399, 77.6770),
    ("Hebbal", 13.0358, 77.5970),
]

TEMPLATES = [
    (
        "wallet",
        "leather wallet",
        "bifold purse",
        "Wildcraft",
        "Fossil",
        "Black",
        "Brown",
        "Red stitching",
        "Brass clasp",
    ),
    (
        "phone",
        "smartphone",
        "mobile handset",
        "Samsung",
        "OnePlus",
        "Blue",
        "Black",
        "Cracked guard",
        "Green bumper",
    ),
    (
        "keys",
        "bike keys",
        "house keyring",
        "Honda",
        "Yamaha",
        "Silver",
        "Black",
        "Bell charm",
        "Plastic tag",
    ),
    (
        "bag",
        "laptop backpack",
        "canvas rucksack",
        "Dell",
        "HP",
        "Grey",
        "Navy",
        "Metal pin",
        "Yellow zip",
    ),
    (
        "documents",
        "metro smart card",
        "office pass holder",
        "Namma Metro",
        "BMRCL",
        "Purple",
        "Blue",
        "Corner notch",
        "Clear sleeve",
    ),
    (
        "jewelry",
        "analog wristwatch",
        "steel strap watch",
        "Titan",
        "Casio",
        "Silver",
        "Gold",
        "Scuffed bezel",
        "Engraved back",
    ),
]


def build_synthetic_pairs() -> list[tuple[bool, str, dict[str, Any], dict[str, Any]]]:
    """Generate 120 labelled pairs: 60 positive, 30 hard negative, 30 easy negative."""
    pairs: list[tuple[bool, str, dict[str, Any], dict[str, Any]]] = []

    # 1. 60 True Matches (10 localities x 6 templates)
    for loc_idx, (loc_name, lat, lng) in enumerate(LOCALITIES):
        for t_idx, (
            cat,
            noun_a,
            _noun_b,
            brand,
            _other_b,
            color,
            _other_c,
            marks,
            _other_m,
        ) in enumerate(TEMPLATES):
            day = 10 + ((loc_idx + t_idx) % 8)
            lost = {
                "id": f"tp-l-{loc_idx}-{t_idx}",
                "user_id": "u-owner",
                "category": cat,
                "title": f"{color} {brand} {noun_a}",
                "description": f"{color} {brand} {noun_a} with {marks} lost near {loc_name} main junction.",
                "brand": brand,
                "color": color,
                "distinguishing_marks": marks,
                "lost_at": f"2026-12-{day:02d}T09:00:00+00:00",
                "latitude": lat,
                "longitude": lng,
                "search_radius_km": 10.0,
            }
            found = {
                "id": f"tp-f-{loc_idx}-{t_idx}",
                "user_id": "u-finder",
                "category": cat,
                "description": f"Found {color} {brand} {noun_a} with {marks} near {loc_name} station desk.",
                "brand": brand,
                "color": color,
                "distinguishing_marks": marks,
                "found_at": f"2026-12-{day:02d}T12:00:00+00:00",
                "latitude": lat + 0.0008,
                "longitude": lng + 0.0006,
            }
            pairs.append((True, "positive", lost, found))

    # 2. 30 Hard Negatives (SAME category, SAME locality, close date, SIMILAR colour — different brand/item/marks)
    for idx in range(30):
        loc_name, lat, lng = LOCALITIES[idx % len(LOCALITIES)]
        cat, noun_a, noun_b, brand, other_b, color, other_c, marks, other_m = TEMPLATES[
            idx % len(TEMPLATES)
        ]
        day = 10 + (idx % 8)
        lost = {
            "id": f"hn-l-{idx}",
            "user_id": "u-owner",
            "category": cat,
            "title": f"{color} {brand} {noun_a}",
            "description": f"{color} {brand} {noun_a} with {marks} lost at {loc_name}.",
            "brand": brand,
            "color": color,
            "distinguishing_marks": marks,
            "lost_at": f"2026-12-{day:02d}T08:00:00+00:00",
            "latitude": lat,
            "longitude": lng,
            "search_radius_km": 10.0,
        }
        # Deliberately reuse category + locality + close time, differ in brand/color/description/marks
        found = {
            "id": f"hn-f-{idx}",
            "user_id": "u-finder",
            "category": cat,
            "description": f"Found {other_c} {other_b} {noun_b} with {other_m} outside {loc_name} market.",
            "brand": other_b,
            "color": other_c,
            "distinguishing_marks": other_m,
            "found_at": f"2026-12-{day + 1:02d}T18:00:00+00:00",
            "latitude": lat + 0.015,
            "longitude": lng + 0.012,
        }
        pairs.append((False, "hard_negative", lost, found))

    # 3. 30 Easy Negatives (10 wrong category, 10 found-before-lost, 10 out-of-radius)
    for idx in range(30):
        loc_name, lat, lng = LOCALITIES[idx % len(LOCALITIES)]
        cat, noun_a, _nb, brand, _ob, color, _oc, marks, _om = TEMPLATES[idx % len(TEMPLATES)]
        day = 12 + (idx % 6)
        lost = {
            "id": f"en-l-{idx}",
            "user_id": "u-owner",
            "category": cat,
            "title": f"{color} {brand} {noun_a}",
            "description": f"{color} {brand} {noun_a} lost in {loc_name}.",
            "brand": brand,
            "color": color,
            "distinguishing_marks": marks,
            "lost_at": f"2026-12-{day:02d}T10:00:00+00:00",
            "latitude": lat,
            "longitude": lng,
            "search_radius_km": 5.0,
        }
        if idx < 10:
            # Wrong category
            found = {
                "id": f"en-f-{idx}",
                "user_id": "u-finder",
                "category": "other",
                "description": f"Found {color} umbrella in {loc_name}.",
                "brand": brand,
                "color": color,
                "found_at": f"2026-12-{day:02d}T12:00:00+00:00",
                "latitude": lat,
                "longitude": lng,
            }
        elif idx < 20:
            # Found before lost
            found = {
                "id": f"en-f-{idx}",
                "user_id": "u-finder",
                "category": cat,
                "description": f"Found {color} {brand} {noun_a} before loss date.",
                "brand": brand,
                "color": color,
                "found_at": f"2026-12-{day - 2:02d}T10:00:00+00:00",
                "latitude": lat,
                "longitude": lng,
            }
        else:
            # Out of search radius (>15 km away)
            found = {
                "id": f"en-f-{idx}",
                "user_id": "u-finder",
                "category": cat,
                "description": f"Found {color} {brand} {noun_a} far across city.",
                "brand": brand,
                "color": color,
                "found_at": f"2026-12-{day:02d}T14:00:00+00:00",
                "latitude": lat + 0.18,
                "longitude": lng + 0.18,
            }
        pairs.append((False, "easy_negative", lost, found))

    return pairs


def evaluate() -> dict[str, Any]:
    os.environ.setdefault("FINDIT_ENV", "test")
    os.environ.setdefault("FINDIT_DATABASE_URL", "sqlite:///:memory:")
    os.environ.setdefault("FINDIT_ALLOW_EPHEMERAL_DEV_SECRETS", "true")
    os.environ.setdefault("FINDIT_EMBEDDING_BACKEND", "deterministic")

    from app.core.config import build_settings
    from app.core.container import build_container
    from app.services.matching import MatchingEngine, threshold_for_category

    cfg = build_settings()
    container = build_container(cfg)
    engine = MatchingEngine(container)

    pairs = build_synthetic_pairs()
    tp = fp = tn = fn = hard_fp = 0
    for expected, bucket, lost, found in pairs:
        l_copy = dict(lost)
        f_copy = dict(found)
        l_copy["text_embedding"] = json.dumps(
            container.embeddings.embed_text(f"{lost['title']} {lost['description']}")
        )
        f_copy["text_embedding"] = json.dumps(container.embeddings.embed_text(found["description"]))
        breakdown = engine.score_pair(l_copy, f_copy)
        thresh = threshold_for_category(lost["category"], cfg.match_threshold)
        predicted = breakdown is not None and breakdown.score_total >= thresh
        if expected and predicted:
            tp += 1
        elif not expected and predicted:
            fp += 1
            if bucket == "hard_negative":
                hard_fp += 1
        elif not expected and not predicted:
            tn += 1
        else:
            fn += 1

    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0
    false_match_rate = fp / (fp + tn) if (fp + tn) else 0.0
    container.db.close()

    return {
        "total_pairs": len(pairs),
        "positive_pairs": 60,
        "hard_negative_pairs": 30,
        "easy_negative_pairs": 30,
        "tp": tp,
        "fp": fp,
        "hard_fp": hard_fp,
        "tn": tn,
        "fn": fn,
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
        "false_match_rate": round(false_match_rate, 4),
    }


def main() -> int:
    print(json.dumps(evaluate(), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
