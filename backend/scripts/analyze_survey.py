"""Analyze exported FindIt user survey CSV into aggregate counts and percentages.

Contains NO invented or embedded survey data. Pass a real exported CSV path.

Usage:
    python backend/scripts/analyze_survey.py --csv path/to/survey_responses.csv
"""

from __future__ import annotations

import argparse
import csv
import json
from collections import Counter
from pathlib import Path
from typing import Any

SUMMARIZED_COLUMNS = (
    "age_band",
    "primary_role",
    "city",
    "lost_item_recently",
    "item_category",
    "where_lost",
    "trust_strangers",
    "would_use_findit",
)


def analyze_csv(csv_path: Path) -> dict[str, Any]:
    with csv_path.open("r", encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.DictReader(fh))

    total = len(rows)
    summary: dict[str, Any] = {"total_responses": total, "columns": {}}
    if total == 0:
        return summary

    for col in SUMMARIZED_COLUMNS:
        if col not in rows[0]:
            continue
        counts = Counter((r.get(col) or "").strip() or "(blank)" for r in rows)
        summary["columns"][col] = {
            k: {"count": v, "percent": round((v / total) * 100.0, 1)}
            for k, v in counts.most_common()
        }
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description="Compute counts & percentages from a survey CSV.")
    parser.add_argument("--csv", required=True, type=Path, help="Path to exported survey CSV.")
    args = parser.parse_args()

    if not args.csv.is_file():
        print(f"ERROR: CSV file not found: {args.csv}")
        return 2

    print(json.dumps(analyze_csv(args.csv), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
