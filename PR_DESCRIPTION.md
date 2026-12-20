# Final Verification: T1–T10 Playwright, Date Filter Fix, Coverage 88% & Demo Runbook

## Summary

- **Real app bug fixed**: `list_public_found` and `list_public_lost` in `backend/app/services/report_service.py` now treat bare `YYYY-MM-DD` `date_to` values as inclusive end-of-day (`T23:59:59.999999+00:00`), so same-day public search filters return matching reports instead of silently excluding them.
- **Dedicated Playwright T1–T10 suite (`frontend/e2e/findit.spec.ts`)**: Expanded from 1 combined test per viewport to **5 independent tests per viewport (10 total)**:
  - `T1`: Register, 60s email resend cooldown verified disabled, verify email, login, keyboard `Tab` nav, no tokens in `localStorage`/`sessionStorage`, `X-CSRF-Token` header present on every state-changing request.
  - `T2, T3, T4, T5, T10`: Required-field rejection, Lost report submission, normal user denied `/admin`, admin approves with MFA, public search with keyword/category/campus-area/inclusive date filters, status history timeline.
  - `T6 & T7`: Possible match shown as lead only (no finder identity or private proof), claim passes automated ownership questions and disables inputs once complete.
  - `T7 lockout`: 3 failed verification attempts lock the claim with countdown and disable submit.
  - `T8 & T9`: Admin declines claim with stored reason (item returns to `Approved/Published`), approves claim, and records handover (`Returned to Owner/Closed`).
- **Browser config (`frontend/playwright.config.ts`)**: Uses installed Google Chrome only when `FINDIT_E2E_CHROME=1` is set; defaults to Playwright's bundled Chromium (including CI). Documented in `README.md`.
- **Frontend error messages (`frontend/src/lib/api.ts`)**: Clear status-specific fallbacks for `401`, `403`, and `429` (including `Retry-After` seconds when provided).
- **Backend coverage & security tests (`backend/tests/test_security_and_coverage.py`)**: Added unit tests for `CaptchaVerifier`, `MalwareScanner` (signature + mocked ClamAV TCP), `TextModerator`, `SmsSender` webhook, security headers/strict CORS, and `EmbeddingService`. Coverage rose from **86% → 88%** (**41 passed**).
- **All 14 screenshots visually inspected (`docs/screenshots/`)**: Caught and fixed sticky-header overlap in `fig_7_4_report_submission.png` / `_mobile.png` (`window.scrollTo(0, 0)`) and recaptured `fig_7_7_claim_form_mobile.png` on a fresh `pending_verification` claim.
- **Docs & hygiene**: Added `frontend/AGENTS.md` to `.gitignore`, fixed stale `README.md` lines (resend button + phone OTP adapter + `FINDIT_E2E_CHROME=1`), added `docs/DEMO.md` (Windows PowerShell runbook without Docker), and updated `docs/TEST_RESULTS.md`, `docs/REPORT_FACTS.md`, and `PROGRESS.md`.

## Verified Results (2026-12-19)

- Backend pytest: **41 passed in 10.36s**, **88% coverage** (3,455 statements, 421 missed)
- Playwright E2E: **10 passed** (5 `desktop` 1280×800 + 5 `mobile` 375×812)
- `ruff check`, `ruff format --check` (`line-ending='auto'` on Windows), `mypy backend/app` (33 files), `bandit -r backend/app -q -ll`, `npm run lint`, `npx tsc --noEmit`, `npm run build` (15 routes): all **Pass**

## Known Limitations

- Docker is not installed on this machine: Compose, PostgreSQL/PostGIS/pgvector migrations, Redis/Celery workers, and ClamAV runtime checks were not executed.
- Gitleaks and Playwright's bundled Chromium are blocked locally by Windows Application Control; both run in GitHub Actions CI.

## Branch

`feature/final-verification` → `main`
