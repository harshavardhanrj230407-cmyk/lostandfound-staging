# FindIt Test Results (T1–T10)

All **Pass** results below were executed and verified on **2026-12-20** against the real backend and frontend on branch `feature/final-gaps`.

- **Backend pytest**: `python -m pytest -x -q tests/ --cov=app --cov-report=term-missing` — **54 passed in 13.61s**, **87% coverage** (4,065 statements, 520 missed).
- **Synthetic matching eval (`python backend/scripts/eval_matching.py`)**: **120** pairs (60 positive, 30 hard negative, 30 easy negative) → TP `60`, FP `0` (`hard_fp: 0`), TN `60`, FN `0`, precision `1.0`, recall `1.0`, F1 `1.0`, false-match rate `0.0`.
- **Playwright E2E (`findit.spec.ts` baseline + `public_platform_and_a11y.spec.ts`)**: `FINDIT_E2E_CHROME=1 npx playwright test --reporter=list` — **10 passed** (T1–T10) + **4 passed** (`public_platform_and_a11y.spec.ts`: WCAG 2A/2AA axe-core audit with 0 serious/critical issues on `/`, `/venues`, `/safety`, `/privacy`, `/terms`, plus 6-step Jayanagar black wallet demo on desktop & 375px mobile).

| ID | Scenario | Status | Exact Test Name / Command | Date |
| --- | --- | --- | --- | --- |
| T1 | Register, email verification resend 60s cooldown, verify email, log in, keyboard nav, no tokens in storage, `X-CSRF-Token` on mutations | **Pass** | `backend/tests/test_phase1_auth_reports.py::test_signup_argon2_email_otp_and_login`; `frontend/e2e/findit.spec.ts` → `T1: register, email resend cooldown, verify email, login, keyboard nav, storage safety & CSRF` (desktop & mobile) | 2026-12-19 |
| T2 | Submit Lost report (starts as `Submitted/Pending Review`) | **Pass** | `backend/tests/test_campus_features.py::test_full_campus_review_search_claim_decline_approve_handover_history`; `frontend/e2e/findit.spec.ts` → `T2, T3, T4, T5, T10` (desktop & mobile) | 2026-12-19 |
| T3 | Required field empty rejected (422 backend / inline alert frontend) | **Pass** | `backend/tests/test_campus_features.py::test_full_campus_review_search_claim_decline_approve_handover_history`; `frontend/e2e/findit.spec.ts` → `T2, T3, T4, T5, T10` (desktop & mobile) | 2026-12-19 |
| T4 | Admin approves report with MFA and it appears in public search | **Pass** | `backend/tests/test_campus_features.py::test_full_campus_review_search_claim_decline_approve_handover_history`; `frontend/e2e/findit.spec.ts` → `T2, T3, T4, T5, T10` (desktop & mobile) | 2026-12-19 |
| T5 | Keyword search with category, campus-area, and inclusive `date_from`/`date_to` filters | **Pass** | `backend/tests/test_campus_features.py::test_full_campus_review_search_claim_decline_approve_handover_history`; `frontend/e2e/findit.spec.ts` → `T2, T3, T4, T5, T10` (desktop & mobile) | 2026-12-19 |
| T6 | Possible match shown as a lead only (no finder identity or private proof exposed) | **Pass** | `backend/tests/test_campus_features.py::test_full_campus_review_search_claim_decline_approve_handover_history`; `frontend/e2e/findit.spec.ts` → `T6 & T7: possible match shown as lead only (no identity/proof), claim passes automated questions` (desktop & mobile) | 2026-12-19 |
| T7 | Claim passes automated questions and moves status to `Claim Submitted/Verification in Progress` | **Pass** | `frontend/e2e/findit.spec.ts` → `T6 & T7` (desktop & mobile) | 2026-12-19 |
| T7 (lockout) | 3 failed verification attempts lock the claim with countdown and disabled submit button | **Pass** | `backend/tests/test_phase3_verification_chat_handover.py::test_verification_3_attempt_lockout_and_idor`; `frontend/e2e/findit.spec.ts` → `T7 lockout: 3 failed verification attempts lock the claim with countdown` (desktop & mobile) | 2026-12-19 |
| T8 | Admin declines claim with recorded reason (item returns to `Approved/Published`) | **Pass** | `backend/tests/test_campus_features.py::test_full_campus_review_search_claim_decline_approve_handover_history`; `frontend/e2e/findit.spec.ts` → `T8 & T9` (desktop & mobile) | 2026-12-19 |
| T9 | Admin approves claim and records handover (`Returned to Owner/Closed`), status history timeline | **Pass** | `backend/tests/test_campus_features.py::test_full_campus_review_search_claim_decline_approve_handover_history`; `frontend/e2e/findit.spec.ts` → `T8 & T9` & `T2, T3, T4, T5, T10` (desktop & mobile) | 2026-12-19 |
| T10 | Normal user denied the admin dashboard (403 Forbidden / `Access denied`) | **Pass** | `backend/tests/test_campus_features.py::test_full_campus_review_search_claim_decline_approve_handover_history`; `frontend/e2e/findit.spec.ts` → `T2, T3, T4, T5, T10` (desktop & mobile) | 2026-12-19 |

## Additional Verified Gates (2026-12-19)

| Gate | Status | Result |
| --- | --- | --- |
| `python -m ruff format --check --config "format.line-ending='auto'" backend` | **Pass** | Formatted cleanly (plain check flags CRLF checkout on Windows) |
| `python -m ruff check backend` | **Pass** | All checks passed (verified again before final push) |
| `python -m mypy backend/app` | **Pass** | Success: no issues found in 33 source files |
| `python -m bandit -r backend/app -q -ll` | **Pass** | Exit code 0 |
| `python -m pytest -x -q tests/ --cov=app --cov-report=term-missing` | **Pass** | **41 passed in 10.36s**, **88% coverage** (`captcha.py` 100%, `sms.py` 100%, `moderation.py` 99%, `embeddings.py` 76%) |
| `frontend: npm run lint` | **Pass** | 0 errors, 0 warnings |
| `frontend: npx tsc --noEmit` | **Pass** | 0 errors |
| `frontend: npm run build` | **Pass** | All 15 routes built cleanly |
| `frontend: npx playwright test --reporter=list` | **Pass** | **10 passed** (5 desktop 1280×800 + 5 mobile 375×812), 14 screenshots updated & inspected |

## Screenshots Verified (`docs/screenshots/`)

All 14 files (7 desktop + 7 `_mobile`) were opened and visually inspected on **2026-12-19**:
- `fig_7_3_register_login.png` / `_mobile.png` — Pass (clean login page, no secrets)
- `fig_7_4_report_submission.png` / `_mobile.png` — Retaken with `window.scrollTo(0, 0)` after spotting sticky-header overlap; Pass
- `fig_7_5_search_filters.png` / `_mobile.png` — Pass (shows keyword, category, campus-area, and date-range filters with approved result)
- `fig_7_6_possible_match.png` / `_mobile.png` — Pass (lead-only cards; no finder identity or private proof)
- `fig_7_7_claim_form.png` / `_mobile.png` — Retaken on fresh `pending_verification` claim; Pass (3 automated questions, `Attempts remaining: 3`)
- `fig_7_8_admin_dashboard.png` / `_mobile.png` — Pass (Review Queue with Approve/Reject controls)
- `fig_7_9_status_history.png` / `_mobile.png` — Pass (timeline from `Submitted/Pending Review` to `Approved/Published`)

## Not Verified in This Environment

- **Docker Compose / PostgreSQL (PostGIS + pgvector) / Redis / Celery / ClamAV**: Docker is not installed on this machine (`Get-Command docker` returned nothing). `db/Dockerfile`, `backend/Dockerfile`, `frontend/Dockerfile`, and `docker-compose.yml` were reviewed.
- **Gitleaks binary**: Blocked locally by Windows Application Control; `.gitleaks.toml` and `.github/workflows/ci.yml` run it in GitHub Actions CI.
- **Playwright bundled Chromium**: Blocked locally by Windows Application Control; local runs use `FINDIT_E2E_CHROME=1` (system signed Google Chrome), while CI omits it and uses bundled Chromium.
- **Live `pip-audit` / `npm audit`**: Verified in GitHub Actions CI on the PR (local sandbox has no outbound network).
