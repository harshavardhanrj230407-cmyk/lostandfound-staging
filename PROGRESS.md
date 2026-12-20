# FindIt verification checkpoint

## Repository setup

- Branch: `feature/complete-findit` (based on `main` at `eab22e0`).
- Protected runtime paths (`.env`, `.dev_runtime_keys.json`, `*.db`, `private_uploads/`, `test.db`) remain ignored and untracked.
- Added `.gitleaks.toml` allowlist for synthetic `@example.test` seed data, placeholders, and test fixtures.

## Verified in this pass (2026-12-19)

1. **Playwright E2E (`frontend/playwright.config.ts`, `frontend/e2e/findit.spec.ts`, `backend/scripts/run_e2e_server.py`)**
   - Installed `@playwright/test` and configured `desktop` (1280×800) and `mobile` (375×812) projects.
   - Local Windows runs use system-installed signed Google Chrome (`channel: "chrome"`) because Windows Application Control blocked Playwright's unsigned `chrome-headless-shell.exe`. CI uses bundled Chromium.
   - **2 passed in 18.5s**: signup/email verify/login, keyboard `Tab` nav, no tokens in `localStorage`/`sessionStorage`, no horizontal scroll at 375px, admin access denied for regular user, empty required field rejected, submit Lost report, admin approves with MFA, public search with keyword/category/campus-area filters, possible match shown as lead only, claim automated questions pass, admin declines with reason (item returns to Published), admin approves & records handover (`Returned to Owner/Closed`), status history timeline.
   - **Real UI bug fixed during E2E**: `frontend/src/app/verification/page.tsx` now disables inputs and the submit button once verification is already complete/verified/closed, displaying a clear status notice.

2. **Screenshots (`docs/screenshots/`)**
   - Captured all 7 desktop + 7 `_mobile` (375px) PNGs from real Playwright runs using seeded `@example.test` data only.
   - Visually inspected 5 images (`fig_7_3`, `fig_7_5`, `fig_7_6`, `fig_7_8`, `fig_7_9_mobile`): all render cleanly with no secrets or error states.

3. **Docker & Config Hardening**
   - Fixed `db/Dockerfile` to copy `migrations/002_campus_features.sql` into `/docker-entrypoint-initdb.d/`.
   - Added archived-MinIO warning comment in `docker-compose.yml` (local integration only).
   - Added tests in `backend/tests/test_adapters_config.py` confirming production refuses `FINDIT_SMS_PROVIDER=mock` and `FINDIT_SMS_PROVIDER=dev`.
   - Updated `.github/workflows/ci.yml` so Playwright always runs and uploads `docs/screenshots/`, `frontend/playwright-report/`, and `frontend/test-results/`.

4. **Quality & Security Gates**
   - Backend: **32 passed in 10.24s**, **86% coverage**; `ruff format --check`, `ruff check`, `mypy backend/app`, `bandit -r backend/app -q` passed.
   - Frontend: `npm run lint` (0 errors/warnings), `npx tsc --noEmit` (0 errors), `npm run build` (15 routes), `npm audit --audit-level=high` (0 vulnerabilities).

## Unverified / Manual items

- **Docker / PostgreSQL (PostGIS + pgvector) / Redis / Celery / ClamAV**: Docker is not installed on this machine.
- **Gitleaks binary**: Blocked locally by Windows Application Control (configured to run in GitHub Actions CI with `.gitleaks.toml`).
- **Owner GitHub steps**: Set `main` as default branch, enable branch protection requiring CI checks, and open PR `feature/complete-findit` → `main` using `PR_DESCRIPTION.md`.

## Final verification branch (`feature/final-verification`, 2026-12-19)

- Added `frontend/AGENTS.md` to `.gitignore`.
- Recreated ignored local-only files in dev mode: `.env`, `backend/.dev_runtime_keys.json`, and `backend/findit_dev.db` via `backend/scripts/seed_dev.py`. Verified none are tracked.
- **Section 1 (Playwright T1–T10)**: Expanded `frontend/e2e/findit.spec.ts` to 5 independent tests per viewport (**10 passed**: 5 desktop + 5 mobile) covering register, 60s email resend cooldown, verify, login, keyboard nav, storage safety, `X-CSRF-Token` header on every mutation, required-field rejection, admin denied/approve, search with keyword/category/campus-area/date filters, possible match lead-only, claim pass, 3-attempt lockout countdown, admin decline with reason, admin approve + handover, and status history.
- **Real app bug fixed**: `list_public_found` and `list_public_lost` in `backend/app/services/report_service.py` now treat bare `YYYY-MM-DD` `date_to` values as inclusive end-of-day (`T23:59:59.999999+00:00`).
- **Section 2 (Browser config)**: `frontend/playwright.config.ts` uses system Chrome only when `FINDIT_E2E_CHROME=1`; defaults to bundled Chromium. Documented in `README.md`.
- **Section 3 (Resend button)**: Verified `frontend/src/app/signup/page.tsx` wires the "Resend verification code" button with a 60s cooldown backed by `POST /api/v1/auth/verify-email/resend`; covered by Playwright T1; updated `README.md`.
- **Section 4 (Screenshots & TEST_RESULTS)**: Visually inspected all 14 PNGs in `docs/screenshots/`. Fixed sticky-header overlap in `fig_7_4_report_submission.png` / `_mobile.png` (`window.scrollTo(0, 0)`) and recaptured `fig_7_7_claim_form_mobile.png` on a fresh `pending_verification` claim. Rewrote `docs/TEST_RESULTS.md`.
- **Section 5 (Backend tests & coverage)**: Added `backend/tests/test_security_and_coverage.py`. **41 passed in 10.36s**, **88% coverage** (`captcha.py` 100%, `sms.py` 100%, `moderation.py` 99%, `embeddings.py` 76%).
- **Section 6 (Hardening & docs)**: Added clear status-specific `401`/`403`/`429` fallback messages in `frontend/src/lib/api.ts`; verified `docs/SECURITY.md` and `middleware.py` headers/request IDs/strict CORS.
- **Section 7 (Docker & Postgres)**: Confirmed Docker is not installed (`Get-Command docker` empty); reviewed `db/Dockerfile`, `backend/Dockerfile`, `frontend/Dockerfile` (non-root users, pinned base images, `002_campus_features.sql` copied).
- **Section 8 (CI)**: Verified `.github/workflows/ci.yml` and `.gitleaks.toml` (only allowlists `@example.test`/dev placeholders and test fixtures).
- **Section 9 (Demo & report facts)**: Created `docs/DEMO.md` (Windows PowerShell, no Docker) and updated `docs/REPORT_FACTS.md` and `PR_DESCRIPTION.md`.
## Production readiness & staging deployment (`feature/production-deploy`, 2026-12-19)

- **Section 1 (Same-site cookies, origins & proxy IP)**: Added optional `FINDIT_COOKIE_DOMAIN` across `config.py` and `auth.py` (`set_cookie`/`delete_cookie`); added optional Next.js `/api/v1/:path*` rewrite support (`FINDIT_INTERNAL_API_URL`) and empty `NEXT_PUBLIC_API_BASE_URL` support in `frontend/next.config.ts` and `frontend/src/lib/api.ts`; configured `backend/Dockerfile` Uvicorn `--proxy-headers --forwarded-allow-ips=${FINDIT_TRUSTED_PROXIES:-127.0.0.1}`.
- **Section 2 (Production config & validator)**: Hardened `config.py` to refuse SQLite, `FINDIT_EXPOSE_DEBUG_TOKENS=true`, invalid `FINDIT_COOKIE_DOMAIN`, and `FINDIT_CLAMAV_REQUIRED=false` (unless `FINDIT_ALLOW_STAGING_WITHOUT_CLAMAV=true` is set, logging a warning). Added `.env.production.example` and `backend/scripts/validate_prod_env.py` (never prints secret values). Added tests in `backend/tests/test_adapters_config.py`.
- **Section 3 (Real service adapters & docs)**: Documented SMTP, Turnstile/reCAPTCHA, private S3-compatible bucket policy/CORS, ClamAV fail-closed behavior, SMS webhook, `deterministic` embeddings trade-off for small servers, and `FINDIT_LLM_PROVIDER=none` in `docs/DEPLOYMENT.md`.
- **Section 4 (Docker & PostgreSQL)**: Docker is not installed on this machine (unverified runtime). Added `HEALTHCHECK` to `backend/Dockerfile` and idempotent migration runner `backend/scripts/run_migrations.py`.
- **Section 5 (Privacy, terms & staging banner)**: Added draft `/privacy` and `/terms` pages linked from `/signup` and footer; verified `users.dpdp_consent_at` timestamp stored on signup; added `NEXT_PUBLIC_STAGING_BANNER=true` banner in `AppShell.tsx`.
- **Section 6 (Operations)**: Added `backend/scripts/bootstrap_admin.py` (no default passwords, fresh 160-bit TOTP), `backend/scripts/backup_postgres.sh`, and `backend/scripts/restore_test_postgres.sh`. Documented free-tier uptime/monitoring options.
- **Section 7 (Deployment files)**: Added `render.yaml`, `docker-compose.prod.yml`, `deploy/Caddyfile`, and manual `.github/workflows/deploy.yml` (`workflow_dispatch` deploy/rollback, runs gates first, never auto-deploys).
- **Section 8 (Staging runbook & smoke test)**: Added `docs/DEPLOYMENT.md`, `docs/DEPLOY_STAGING.md`, and `backend/scripts/smoke_test_staging.py`.
- **Section 9–10 (Gates, PR & manual steps)**: Updated `README.md` and `docs/SECURITY.md`; merged into `main` at `2455e8d`.

## Phase 1: Public City-Level Platform — Bengaluru (`feature/phase1-public-platform`, 2026-12-20)

- **Migration & Schema (`db/migrations/003_public_platform.sql` + `_down.sql`, `backend/app/db/database.py`, `db/Dockerfile`)**: Added `regions` (Bengaluru default), `localities` (10 seeded Bengaluru localities), `venues`, `venue_staff`, `venue_verification_history`, `venue_inventory`, expanded `users.role` to include `'venue'`, and added idempotent `country`/`state`/`city`/`locality_id`/`landmark`/`venue_id` columns on `lost_reports`/`found_reports`.
- **Geo & Nearby Search (`backend/app/core/geo.py`, `backend/app/services/venue_service.py`, `backend/app/api/venues.py`)**: Implemented Haversine distance, privacy-preserving coordinate fuzzing (~1.1 km for non-venue reports, exact pins only for verified venues), and `GET /api/v1/search/nearby`.
- **Venue Verification & RBAC**: Implemented venue registration with duplicate/impersonation flags (high-trust keywords, name similarity, domain/ref reuse), mandatory 3-item admin checklist before verifying, zero powers before verification, staff invite/remove, inventory tracking, and strict cross-venue IDOR protection.
- **Frontend**: Installed `leaflet` + `@types/leaflet`; added `MapView.tsx` (OSM tiles, no tracking/paid key, graceful offline fallback), `/venues`, `/venues/[id]`, `/venue-dashboard`; updated `AppShell.tsx` to Bengaluru public platform wording and added `Venues` nav link.
- **Docs**: Added `docs/PUBLIC_PLATFORM_MIGRATION.md` and `docs/VENUE_VERIFICATION.md`.
- **Tests**: Added `backend/tests/test_phase1_public_platform.py`. **48 passed in 10.66s**, **87% coverage** (`geo.py` 100%, `venues.py` 88%).

## Phase 2: Explainable Matching & Notifications (`feature/phase2-matching`, 2026-12-20)

- **Migration (`db/migrations/004_matching_notifications.sql` + `_down.sql`, `db/Dockerfile`, `database.py`)**: Added `strength_label`, `review_state`, `reviewed_by`, `reviewed_at`, `review_note` to `matches` and created `notification_preferences`.
- **Matching engine (`backend/app/services/matching.py`, `backend/app/api/matches.py`)**: Added per-category thresholds (`CATEGORY_THRESHOLDS`), strength labels (`Strong`/`Possible`/`Weak`), human review outcome endpoint `POST /api/v1/matches/{match_id}/review` (owner/finder/moderator/admin only, IDOR blocked), and notification preference endpoints `GET/PUT /api/v1/notifications/preferences`.
- **Evaluation harness (`backend/scripts/eval_matching.py`, `docs/MATCHING.md`)**: 10-pair synthetic Bengaluru dataset scored precision `1.0`, recall `1.0`, F1 `1.0`, false-match rate `0.0` (weaknesses documented honestly).
- **Frontend (`frontend/src/app/notifications/page.tsx`, `AppShell.tsx`)**: Added Notification Centre page with read/unread state and email preference toggles; added `Alerts` nav link.

## Phase 3: Trust & Safety (`feature/phase3-trust`, 2026-12-20)

- **Advisory fraud signals & safe meeting points (`backend/app/core/trust_safety.py`, `backend/app/api/trust.py`)**: Disposable email domain, claim velocity, repeated failed claims, and duplicate-listing signals returned read-only for moderator review (`auto_ban_applied: false`). Added venue reliability summary helper and 4 Bengaluru safe public meeting points.
- **Dispute appeal flow**: Added `POST /api/v1/claims/{claim_id}/dispute` (claimant/finder/moderator/admin only, audited).
- **Frontend**: Added `/safety` page and footer link in `AppShell.tsx`.
- **Docs & tests**: Added `backend/tests/test_phase3_trust_safety.py` proving advisory signals never auto-ban accounts; updated `docs/SECURITY.md`.

## Phase 4: UX & Production Artefacts (`feature/phase4-production`, 2026-12-20)

- Added `/help` FAQ & contact page (`frontend/src/app/help/page.tsx`) linked from `AppShell.tsx` footer.
- Added standalone draft legal docs `docs/PRIVACY_NOTICE.md` and `docs/TERMS.md` matching `/privacy` and `/terms`.
- All core Phase 4.2 production-deploy files (`render.yaml`, `docker-compose.prod.yml`, `deploy/Caddyfile`, `.env.production.example`, `validate_prod_env.py`, `run_migrations.py`, `bootstrap_admin.py`, `backup_postgres.sh`, `restore_test_postgres.sh`, `smoke_test_staging.py`, `docs/DEPLOYMENT.md`, `docs/DEPLOY_STAGING.md`, manual deploy workflow) were already merged into `main`.

## Phase 5: Pilot, Survey & Demo Artefacts (`feature/phase5-pilot`, 2026-12-20)

- Added `docs/SURVEY.md` (anonymous Google/Microsoft Forms definition, consent, DPDP handling, empty results template — zero fabricated data).
- Added `backend/scripts/analyze_survey.py` (CSV counts & percentages script; contains no invented data).
- Added `docs/PILOT_PLAN.md` (Bengaluru pilot scope, roles, timeline template, incident response, empty real-data metrics template).
- Added `docs/DEMO_SCRIPT.md` (6-step Jayanagar black wallet end-to-end demo script, offline SQLite fallback).
- Updated `docs/REPORT_FACTS.md` with real Phase 1–5 numbers.

## Final gaps branch (`feature/final-gaps`, 2026-12-20)

- **120-pair matching eval (`backend/scripts/eval_matching.py`, `docs/MATCHING.md`)**: 60 positive, 30 hard negative (same category/locality/close date), 30 easy negative → TP `60`, FP `0` (`hard_fp: 0`), TN `60`, FN `0`, precision `1.0`, recall `1.0`, F1 `1.0`, false-match rate `0.0`. Limits of synthetic data documented honestly.
- **Pilot tooling (`backend/app/api/pilot.py`, `/pilot`, `/feedback`, `/survey`)**: Admin pilot metrics + CSV export strictly separating `demo_seed` (`@example.test`) from `pilot_real`; authenticated feedback form; optional anonymous survey behind `FINDIT_ENABLE_ANONYMOUS_SURVEY` / `NEXT_PUBLIC_ENABLE_SURVEY`. Tested in `backend/tests/test_pilot_and_venue_docs.py`.
- **Playwright & axe-core (`frontend/e2e/public_platform_and_a11y.spec.ts`)**: Installed `@axe-core/playwright`; **4 passed** (desktop & 375px mobile): WCAG 2A/2AA axe audit on `/`, `/venues`, `/safety`, `/privacy`, `/terms` (0 serious/critical issues) + full 6-step Jayanagar black wallet demo end-to-end with screenshots saved to `docs/screenshots/demo_*.png`.
- **Visual audit catch**: Updated stale campus/KSIT landing copy in `frontend/src/app/page.tsx` to Bengaluru city-level copy.
- **Gates**: Backend **54 passed in 13.61s**, **87% coverage**, `ruff`, `mypy` (39 files), `bandit -ll` green; Frontend `eslint` (0 errors/warnings), `tsc --noEmit` (0 errors), `next build` (**24 routes** before merging `/help` from Phase 4).
- **Unverified locally**: Docker / PostgreSQL migrations `001`–`004` / Redis / Celery / ClamAV (Docker not installed); `gh` CLI not installed; Gitleaks blocked by Windows Application Control (CI runs it).
