# FindIt

FindIt is a privacy-first lost-and-found application. The backend is FastAPI
with SQLite support for local development and PostgreSQL/PostGIS/pgvector
schema support for deployment. The mobile-first Next.js frontend communicates
with the API using HttpOnly cookie sessions and CSRF tokens.

## What is implemented

- Argon2id password hashing, mandatory email verification, optional phone OTP,
  TOTP MFA, account lockout, short-lived JWT access tokens, rotating refresh
  tokens, and cookie-based CSRF checks.
- Lost/found reports, AES-256-GCM encrypted private proof, private image
  storage, image validation/EXIF stripping, malware scanner integration, and
  vague public found listings.
- Weighted explainable matching, claim verification with attempt lockout,
  encrypted chat, one-time handover codes, ratings, moderation, audit logging,
  data export/deletion, and retention jobs.
- Role checks, rate limits, CAPTCHA adapter, security headers, OpenAPI docs,
  and a PWA manifest.

See [`docs/SECURITY.md`](docs/SECURITY.md) for the control map and threat model.

## Windows local setup (without Docker)

Use Python 3.11+ and Node.js 20+. From PowerShell:

```powershell
py -m venv backend\venv
.\backend\venv\Scripts\Activate.ps1
python -m pip install -r backend\requirements.txt
$env:FINDIT_ENV = "development"
$env:FINDIT_DATABASE_URL = "sqlite:///./backend/findit_dev.db"
$env:FINDIT_EMBEDDING_BACKEND = "deterministic"
$env:FINDIT_CAPTCHA_PROVIDER = "dev"
python -m uvicorn app.main:app --app-dir backend --reload
```

In another PowerShell window:

```powershell
Set-Location frontend
npm ci
$env:NEXT_PUBLIC_API_BASE_URL = "http://localhost:8000"
npm run dev
```

The API is at <http://localhost:8000>, docs at <http://localhost:8000/docs>,
readiness at <http://localhost:8000/ready>, and frontend at <http://localhost:3000>.
Development-only ephemeral keys are
generated locally; never copy them to production or commit
`backend/.dev_runtime_keys.json`. SQLite and uploaded files are local runtime
state.

The `dev` CAPTCHA adapter accepts a non-empty development token and is rejected
as a production provider. Test-only verification codes may be exposed by the
API in development/test mode; do not enable that setting in production.

## Docker setup

1. Copy `.env.example` to `.env` and replace blank cryptographic keys and all
   `replace-with-*` placeholders with locally generated random values. Do not
   commit `.env`.
2. Leave its development defaults for local testing over HTTP. For production,
   set `FINDIT_ENV=production`, `FINDIT_ALLOW_EPHEMERAL_DEV_SECRETS=false`,
   `FINDIT_COOKIE_SECURE=true`, configure a real CAPTCHA provider, and place a
   TLS reverse proxy in front of the frontend/API before enabling secure
   cookies.
3. Build and start:

```powershell
docker compose up --build
```

Compose provisions PostgreSQL with PostGIS and pgvector, Redis/Celery worker
and beat, MinIO private object storage, ClamAV, the API, and frontend. ClamAV's
first signature database download may take several minutes. Production use
requires TLS termination, managed secrets, backups, and private networking;
do not expose database, Redis, or MinIO administration ports.
The pinned MinIO community repositories were archived in 2026; this Compose
service is for local integration only. For production storage, use a maintained
S3-compatible service such as AWS S3, Cloudflare R2, Backblaze B2, SeaweedFS, or Garage.

## Environment variables

See [`.env.example`](.env.example). Important values:

| Variable | Purpose |
| --- | --- |
| `FINDIT_ENV` | `development`, `test`, or `production` |
| `FINDIT_DATABASE_URL` | SQLite locally; PostgreSQL for deployment |
| `FINDIT_JWT_SECRET`, `FINDIT_CSRF_SECRET` | Session and CSRF signing keys |
| `FINDIT_KMS_MASTER_KEY_B64` | Base64-encoded 32-byte envelope-encryption key |
| `FINDIT_PII_HMAC_KEY`, `FINDIT_MEDIA_SIGNING_SECRET`, `FINDIT_HANDOVER_PEPPER` | Blind indexes, signed media links, and handover-code hashing |
| `FINDIT_REDIS_URL`, `FINDIT_CELERY_BROKER_URL` | Rate-limit and task infrastructure |
| `FINDIT_STORAGE_BACKEND`, `FINDIT_S3_*` | Private local or S3-compatible media storage |
| `FINDIT_EMAIL_PROVIDER`, `FINDIT_SMTP_*`, `FINDIT_EMAIL_FROM` | Local development stub or SMTP verification-code delivery (with resend endpoint) |
| `FINDIT_SMS_PROVIDER`, `FINDIT_SMS_*` | Phone OTP adapter (`mock`/`dev` locally; `none`/`webhook` in production) |
| `FINDIT_REQUIRE_ADMIN_APPROVAL` | Campus moderation workflow (`true` holds new reports in `pending_review`) |
| `FINDIT_CAPTCHA_PROVIDER`, `FINDIT_CAPTCHA_SECRET` | Server-side CAPTCHA verification |
| `FINDIT_CLAMAV_HOST`, `FINDIT_CLAMAV_REQUIRED` | Malware scanning behavior |
| `FINDIT_MATCH_THRESHOLD`, `FINDIT_MATCH_RADIUS_KM`, `FINDIT_WEIGHT_*` | Matching decision configuration |
| `FINDIT_LLM_PROVIDER` | Must remain `none`; external LLM evaluation is disabled to avoid sending private claim text |
| `FINDIT_RETENTION_DAYS` | Default data retention window |

Production startup validates required cryptographic secrets and security flags.
Use a secret manager/KMS rather than writing production keys to disk.
When deploying behind a reverse proxy, configure Uvicorn's
`--forwarded-allow-ips` with only the trusted proxy addresses; the application
does not trust arbitrary client-supplied `X-Forwarded-For` values.

## Tests and checks

```powershell
Push-Location backend
python -m pytest -x -s -o faulthandler_timeout=10 tests/
Pop-Location
python -m ruff check backend
python -m ruff format --check backend
python -m mypy backend/app
python -m pip_audit -r backend/requirements.txt

Push-Location frontend
npm run lint
npx tsc --noEmit
npm run build
npm audit --audit-level=high
Pop-Location
```

Pytest enforces a 30-second per-test timeout. Test mode uses in-memory SQLite,
an in-memory Celery broker and rate limiter, deterministic embeddings,
development CAPTCHA, and reduced-cost Argon2id. Production Argon2id parameters
remain unchanged.

For Playwright end-to-end tests (`cd frontend && npx playwright test`),
Playwright uses its bundled Chromium by default (including in CI). On Windows
machines where Application Control blocks Playwright's unsigned headless shell,
set `$env:FINDIT_E2E_CHROME = "1"` before running `npx playwright test` to use
system-installed signed Google Chrome.

## API notes

Every route is under `/api/v1`; interactive OpenAPI is available at `/docs`.
Browser mutations must include the CSRF cookie value in `X-CSRF-Token`.
Access/refresh tokens are HttpOnly cookies; do not store tokens in localStorage.
Limited routes return rate-limit headers and `Retry-After` on throttling.

| Endpoint group | Example routes | Limit |
| --- | --- | --- |
| Auth | `POST /auth/signup`, `/auth/login` | 10/min signup; 15/min login |
| Email/phone verification | `POST /auth/verify-email`, `/auth/phone/*` | 15/min email; 5-10 per 5 min phone |
| Reports | `POST /reports/lost`, `/reports/found`; `GET /reports/mine` | Per-IP and per-user limits; report writes require CAPTCHA |
| Public listings | `GET /reports/found/public`, `/reports/lost/public` | 60/min |
| Matches | `GET /matches/mine`, `POST /matches/rerun` | 60/min for match listing |
| Claims | `POST /claims/start`, `/claims/{id}/verify` | 10/hour start; 5/hour verification, per-IP and user |
| Chat/handover | `/chats/*`, `/claims/{id}/handover/*` | Route-specific and stricter on handover code operations |
| Profile/privacy | `GET/PATCH/DELETE /profile`, `GET /profile/export` | Up to 60/min; 3/hour for deletion |
| Admin | `/admin/moderation`, `/admin/analytics`, `/admin/audit-logs` | Role/MFA gated; route-specific limits |

Use `/docs` for exact schemas and route details. Authorization is enforced by
the backend; hiding a frontend control is not an access-control mechanism.

## Deployment and known limitations

- Deploy Celery worker and beat for scheduled rematching and retention. Report
  create/edit triggers matching in-process; configure persistent broker/result
  backend values for scheduled and asynchronous jobs.
- Production email uses the SMTP adapter; set host, sender, and credentials as
  required. Email delivery failure is surfaced, and signup creates the account
  before attempting delivery; users can retry verification codes via the
  "Resend verification code" button on the signup verification screen (with a
  60-second cooldown) backed by `POST /api/v1/auth/verify-email/resend`. Phone
  OTP uses the `FINDIT_SMS_PROVIDER` adapter (`mock`/`dev` locally,
  `none`/`webhook` in production with `FINDIT_SMS_WEBHOOK_URL` and
  `FINDIT_SMS_API_KEY`), with API endpoints at `/api/v1/auth/phone/request-otp`
  and `/api/v1/auth/phone/verify-otp`.
- `/health` is a liveness endpoint; `/ready` checks database availability.
  Request logs include a validated request ID, method, path, status, and
  duration, but exclude request bodies, IP addresses, and user-agent values.
- The frontend provides secure forms and JSON results; replace development
  CAPTCHA text inputs with the provider's browser widget and add production
  email/SMS delivery UX.
- Configure and verify PostgreSQL migrations, object-store bucket policy,
  reverse-proxy TLS, monitoring, backups and incident response before launch.
  See [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md) and
  [`docs/DEPLOY_STAGING.md`](docs/DEPLOY_STAGING.md) for deployment configs,
  same-site cookie options (`FINDIT_COOKIE_DOMAIN` / single-domain proxy),
  admin bootstrap (`backend/scripts/bootstrap_admin.py`), env validation
  (`backend/scripts/validate_prod_env.py`), backup/restore scripts, and smoke
  checks (`backend/scripts/smoke_test_staging.py`).
- Draft Privacy Notice (`/privacy`) and Terms of Use (`/terms`) pages are linked
  from signup and footer for institutional review. Set
  `NEXT_PUBLIC_STAGING_BANNER=true` on staging builds to display a visible
  "do not enter real personal data" banner.
- Production mode refuses SQLite, ephemeral secrets, insecure cookies,
  `FINDIT_EXPOSE_DEBUG_TOKENS=true`, `FINDIT_CAPTCHA_PROVIDER=dev`,
  `FINDIT_SMS_PROVIDER=mock|dev`, and `FINDIT_CLAMAV_REQUIRED=false` (unless
  `FINDIT_ALLOW_STAGING_WITHOUT_CLAMAV=true` is explicitly set with a logged
  warning).
- Docker, PostgreSQL/PostGIS/pgvector, Redis/Celery and browser end-to-end
  flows have not been verified in this environment. See `PROGRESS.md`.

## Production checklist

- Set production cryptographic keys through a secret manager; set ephemeral
  secrets off, secure cookies on, a real CAPTCHA provider, SMTP, private S3,
  ClamAV-required mode, PostgreSQL and shared Redis.
- Apply and verify PostgreSQL extensions/migrations, TLS, backups and restore
  drills, least-privilege DB/object-store permissions, trusted proxy settings,
  monitoring and alerting.
- Run backend/frontend quality gates and security scans; review dependency
  advisories and privacy/legal obligations before launch.
- Configure branch protection and review the pull request before deployment.
