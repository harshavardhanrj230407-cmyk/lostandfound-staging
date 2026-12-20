# FindIt Explainable Matching Engine

FindIt's matching engine produces **leads for human review only**. It never
auto-approves a claim, never reveals private ownership proof, and never shares
either party's identity or contact details.

## Hard filters (applied before scoring)

1. Same item category (`lost.category == found.category`).
2. Different users (prevents self-match gaming).
3. Not merged and in an active status (`open`, `potential_match`, `verification_pending`).
4. Valid date order (`found_at >= lost_at`).
5. Within search radius (`distance_km <= search_radius_km`).

## Weighted scoring & thresholds

| Signal | Default weight | Notes |
| --- | --- | --- |
| Text similarity | `0.40` | 65% embedding cosine + 35% stemmed token Jaccard |
| Image similarity | `0.30` | Cosine similarity when both sides have photos (same category only); re-normalized out when absent |
| Location proximity | `0.15` | Smooth decay within `search_radius_km` (Haversine) |
| Time proximity | `0.10` | Exponential decay with 7-day window |
| Attributes | `0.05` | Brand, colour, and distinguishing marks overlap |

Per-category thresholds (`backend/app/services/matching.py`):
- `documents`: `0.65`
- `wallet`, `keys`, `bag`: `0.68`
- `phone`: `0.70`
- All others: `FINDIT_MATCH_THRESHOLD` (default `0.70`)

Strength labels: **Strong** (`>= 0.85`), **Possible** (`>= 0.70`), **Weak** (`< 0.70`).

## Human-review states & privacy

Matches start with `review_state='pending'`. Owners, finders, moderators, or
admins can record `confirmed`, `dismissed`, or `wrong` via
`POST /api/v1/matches/{match_id}/review` (non-parties receive `403 Forbidden`).

## Embedding backends

- **`deterministic` (recommended default for small servers)**: 384-d synonym-expanded
  hashed text vector + 512-d Pillow RGB histogram / spatial / edge image vector.
  Zero model downloads, zero external licences, minimal RAM.
- **`transformer` (optional on larger servers)**: `all-MiniLM-L6-v2` (384-d, Apache-2.0)
  and `openai/clip-vit-base-patch32` (512-d, MIT) loaded only when pre-cached
  locally (`local_files_only=True`).

## Synthetic evaluation results (2026-12-20)

Run command: `python backend/scripts/eval_matching.py` (**120** deterministic
synthetic Bengaluru lost/found pairs, **not** real pilot data):

- **Total pairs**: `120` (`60` positives, `30` hard negatives sharing category/locality/close date, `30` easy negatives: wrong category, found-before-lost, out-of-radius)
- **TP / FP / TN / FN**: `60 / 0 / 60 / 0` (`hard_fp: 0`)
- **Precision**: `1.0`
- **Recall**: `1.0`
- **F1**: `1.0`
- **False match rate**: `0.0`

### Limits of synthetic data & known weaknesses

- Synthetic pairs are generated from structured English templates; real-world
  Bengaluru reports will contain typos, vague phrasing, Kannada/Hindi/English
  code-switching, and lower-quality or stock photos.
- The `deterministic` text/image backend cannot capture deep visual semantics
  across drastically different lighting angles compared to CLIP.
- Re-run and expand evaluation with anonymised reviewer outcomes (`confirmed` /
  `dismissed` / `wrong`) during the Bengaluru pilot.
