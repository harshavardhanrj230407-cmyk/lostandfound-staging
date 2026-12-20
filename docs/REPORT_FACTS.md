# FindIt Report Facts (Generated strictly from source code)

No survey results, personal names, or invented dates are included in this document.

## 1. Tech Stack & Versions (from `requirements.txt`, `package.json`, and Docker/CI)

- **Backend**: Python 3.11+ (3.13.15 locally, 3.12 in CI), FastAPI (`>=0.115.0`), Uvicorn (`>=0.32.0`), Pydantic (`>=2.9.0`).
- **Auth & Crypto**: `argon2-cffi` (`>=23.1.0`), `PyJWT` (`>=2.9.0`), `pyotp` (`>=2.9.0`), `cryptography` (`>=43.0.0`).
- **Media & Matching**: `pillow` (`>=10.4.0`), `numpy` (`>=1.26.0`), `scikit-learn` (`>=1.5.0`), `rank-bm25` (`>=0.2.2`), `sentence-transformers` (`>=3.0.0`), `transformers` (`>=4.44.0`), `torch` (`>=2.4.0`).
- **Data & Async**: SQLite (local dev/test), PostgreSQL 16 + PostGIS + pgvector (production schema in `db/migrations/`), `psycopg[binary]` (`>=3.2.0`), `redis` (`>=5.1.0`), `celery` (`>=5.4.0`), `boto3` (`>=1.35.0`).
- **Frontend**: Next.js (`^16.5.1`), React (`^19.0.0`), TypeScript (`^5.7.2`), Tailwind CSS (`^3.4.17`), `lucide-react` (`^0.468.0`), ESLint (`^9.39.0`).

## 2. Backend Modules

- **API routers (`backend/app/api/`)**: `auth.py`, `reports.py`, `matches.py`, `claims_chat_handover.py`, `admin_profile.py`, `campus.py`, `dependencies.py`.
- **Core (`backend/app/core/`)**: `config.py`, `container.py`, `crypto.py`, `security.py`, `captcha.py`, `email.py`, `sms.py`, `llm_assist.py`, `images.py`, `moderation.py`, `middleware.py`, `storage.py`.
- **Services (`backend/app/services/`)**: `auth_service.py`, `report_service.py`, `campus_service.py`, `matching.py`, `embeddings.py`, `verification.py`, `chat_handover.py`, `admin_service.py`, `audit.py`.
- **Workers (`backend/app/workers/`)**: `celery_app.py`, `tasks.py`.

## 3. Database Tables

Defined in `backend/app/db/database.py` (SQLite) and `db/migrations/001_initial_schema.sql` + `002_campus_features.sql` (PostgreSQL):

1. `users`
2. `refresh_tokens`
3. `revoked_access_tokens`
4. `otp_challenges`
5. `categories` (seeded with 8 standard item categories)
6. `campus_locations` (seeded with 7 KSIT areas: `classrooms`, `laboratories`, `library`, `corridors`, `canteen`, `sports_ground`, `security_desk`)
7. `report_status_history` (tracks report transitions with date, actor role/id, and reason)
8. `lost_reports`
9. `found_reports`
10. `report_images`
11. `private_proofs`
12. `matches`
13. `claims`
14. `verification_attempts`
15. `chat_threads`
16. `chat_messages`
17. `handover_codes`
18. `ratings`
19. `flags`
20. `notifications`
21. `audit_logs` (append-only via DB triggers, SHA-256 hash-chained)

## 4. Roles & Permissions

- `user`: Register, verify email/phone, enable TOTP MFA, submit lost/found reports, view own reports & status history, search approved public listings, view match leads for own reports, submit claims/verification, use encrypted chat after approval, generate/confirm handover codes, export/delete own data, submit flags.
- `moderator`: All `user` permissions plus review pending reports, inspect moderation queue, resolve flags, view/decide claims, record handovers.
- `admin`: All `moderator` permissions plus mandatory MFA enforcement, categories/locations CRUD, user status management, duplicate merging, manual match override, audit log & hash-chain verification, analytics, retention purge.

## 5. Status Cycle

Mapped in `backend/app/services/campus_service.py` (`STATUS_LABELS`):

| Internal status | Campus display label |
| --- | --- |
| `pending_review` | Submitted/Pending Review |
| `open`, `potential_match` | Approved/Published |
| `verification_pending`, `passed_awaiting_finder`, `passed_awaiting_admin`, `verified`, `handover_scheduled` | Claim Submitted/Verification in Progress |
| `returned_closed` | Returned to Owner/Closed |
| `rejected`, `admin_declined` | Rejected |
| `expired` | Expired |
| `disputed` | Disputed |

## 6. Implemented Security Features

- Argon2id password hashing, mandatory email verification with rate-limited resend, optional phone OTP adapter with expiry/attempt limits/cooldown, TOTP MFA (mandatory for admins).
- Short-lived JWT access tokens + rotating refresh tokens with family reuse detection + logout revocation (`revoked_access_tokens`).
- HttpOnly `SameSite=Strict` cookies and HMAC CSRF token header check (`X-CSRF-Token`). Zero tokens stored in `localStorage`.
- AES-256-GCM envelope encryption for private proof, chat messages, and verification questions; column encryption for phone, address, TOTP secret, exact address, held-at details, and inspection notes.
- EXIF stripping & re-encoding for uploads, magic-byte/MIME checks, optional document masking, ClamAV TCP scanner adapter with EICAR/polyglot fallback.
- Weighted explainable matching (`0.40` text, `0.30` image, `0.15` location, `0.10` time, `0.05` attributes).
- Append-only SHA-256 hash-chained `audit_logs` omitting IP addresses, user agents, and free-form metadata.
- Production startup validation rejecting ephemeral dev secrets, insecure cookies, dev CAPTCHA, mock/dev SMS, and non-SMTP email.
- `FINDIT_LLM_PROVIDER=none` by default with redaction layer (`backend/app/core/llm_assist.py`).

## 7. Test Counts & Coverage

- Backend unit/API suite: **54 tests passed in 13.61s**, **87% coverage** across `backend/app` (4,065 statements, 520 missed; exceeds 86% goal).
- Synthetic matching evaluation (`python backend/scripts/eval_matching.py`): **120** synthetic Bengaluru pairs (60 positive, 30 hard negative, 30 easy negative) → TP `60`, FP `0` (`hard_fp: 0`), TN `60`, FN `0`, precision `1.0`, recall `1.0`, F1 `1.0`, false-match rate `0.0` (synthetic only; not real pilot data).
- Playwright E2E suite: **14 tests** across `findit.spec.ts` (10 passed T1–T10 baseline) and `public_platform_and_a11y.spec.ts` (4 passed: axe-core WCAG 2A/2AA on `/`, `/venues`, `/safety`, `/privacy`, `/terms` with 0 serious/critical violations + 6-step Jayanagar black wallet demo on desktop & 375px mobile).
- Static checks: `ruff check`, `ruff format --check` (`line-ending='auto'` on Windows), `mypy backend/app` (0 issues in 39 source files), `bandit -r backend/app -q -ll`, `npm run lint`, `npx tsc --noEmit`, `npm run build` (**25 routes** with `/help` merged). `pip-audit`, `npm audit`, and `gitleaks` run in GitHub Actions CI.

## 8. Limitations (What the App Still Does NOT Do)

- Docker/PostgreSQL/PostGIS/pgvector/Redis/Celery/ClamAV runtime integration has **not** been executed in this environment because Docker is unavailable.
- Real production SMTP, SMS gateway (`webhook`), and third-party CAPTCHA widgets are not connected to live credentials.
- External LLM verification evaluation is intentionally disabled (`FINDIT_LLM_PROVIDER=none`).
- Gitleaks binary is blocked locally by Windows Application Control (configured to run in GitHub Actions CI).
- Native mobile apps (iOS/Android) are not included; the web app is a responsive PWA.
- Automated SMS/push notifications and physical barcode/QR scanning at the security desk are not implemented.
