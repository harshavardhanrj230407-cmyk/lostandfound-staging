# FindIt Local Demo Runbook (Windows PowerShell, no Docker)

This guide runs the full FindIt KSIT Campus Lost & Found application locally on
Windows using SQLite and deterministic offline embeddings (no Docker required).

> [!CAUTION]
> All seeded accounts and passwords below are **development-only** synthetic
> `@example.test` records. Never run `seed_dev.py` or use these defaults in
> production.

## Prerequisites

- Python 3.11+ (`python --version`)
- Node.js 20+ and npm (`node --version`, `npm --version`)

## 1. Install dependencies

From the repository root (`C:\Projects\Lostandfound`):

```powershell
python -m pip install -r backend\requirements.txt -r backend\requirements-dev.txt
Push-Location frontend
npm install
Pop-Location
```

## 2. Create `.env` from `.env.example` (dev mode)

```powershell
Copy-Item .env.example .env
```

Edit `.env` to comment out the PostgreSQL URL and enable the local SQLite and
deterministic embedding defaults:

```dotenv
# FINDIT_DATABASE_URL=postgresql://findit:change_me_in_prod@postgres:5432/findit
FINDIT_DATABASE_URL=sqlite:///./backend/findit_dev.db
FINDIT_EMBEDDING_BACKEND=deterministic
FINDIT_ALLOW_EPHEMERAL_DEV_SECRETS=true
FINDIT_COOKIE_SECURE=false
FINDIT_CAPTCHA_PROVIDER=dev
FINDIT_EMAIL_PROVIDER=dev
FINDIT_SMS_PROVIDER=mock
FINDIT_LLM_PROVIDER=none
```

(`.env`, `backend/.dev_runtime_keys.json`, and `*.db` are all git-ignored.)

## 3. Seed the local dev database

```powershell
$env:FINDIT_ENV = "development"
$env:FINDIT_DATABASE_URL = "sqlite:///./backend/findit_dev.db"
$env:FINDIT_ALLOW_EPHEMERAL_DEV_SECRETS = "true"
python backend\scripts\seed_dev.py
```

### Seeded dev-only demo logins

The default password comes from `FINDIT_DEMO_PASSWORD` (default dev value
printed in `backend/scripts/seed_dev.py`).

| Role | Email | Notes |
| --- | --- | --- |
| Student (owner) | `student@example.test` | Has seeded lost backpack, match lead, and closed wallet example |
| Staff (finder) | `staff@example.test` | Has seeded found backpack and keys |
| Campus Admin | `admin@example.test` | Admin MFA (TOTP) enabled in local dev (`seed_dev.py` sets dev-only TOTP secret) |

## 4. Start backend and frontend

**Terminal 1 (FastAPI backend):**

```powershell
$env:FINDIT_ENV = "development"
$env:FINDIT_DATABASE_URL = "sqlite:///./backend/findit_dev.db"
$env:FINDIT_EMBEDDING_BACKEND = "deterministic"
$env:FINDIT_CAPTCHA_PROVIDER = "dev"
$env:FINDIT_ALLOW_EPHEMERAL_DEV_SECRETS = "true"
python -m uvicorn app.main:app --app-dir backend --reload
```

- API health: <http://localhost:8000/health>
- API readiness: <http://localhost:8000/ready>
- OpenAPI docs: <http://localhost:8000/docs>

**Terminal 2 (Next.js frontend):**

```powershell
Set-Location frontend
$env:NEXT_PUBLIC_API_BASE_URL = "http://localhost:8000"
npm run dev
```

- App URL: <http://localhost:3000>

## 5. Demo script (end-to-end campus workflow)

1. **Report a lost item**: Sign in as `student@example.test` → **Report Lost** →
   select category and campus area (e.g. `Library`), enter title/description and
   private proof details → submit. Status starts as **`Submitted/Pending Review`**.
2. **Admin approves**: Sign out, sign in as `admin@example.test` (with current
   6-digit TOTP code for the local dev secret) → **Admin** → click
   **Approve & Publish** on the pending report.
3. **Public search**: Open **Search** → switch to **Lost items** → filter by
   keyword, category, campus area, and date range (`From date` / `To date`) →
   confirm the approved report appears with no private proof or reporter identity.
4. **Possible match**: Sign in as `student@example.test` → **Matches** → verify
   the seeded Library **Black backpack** appears as a **match lead only** (no
   finder email or private notes).
5. **Claim & automated verification**: Click **Start Claim & Verification** →
   answer the automated ownership questions generated from encrypted proof →
   verify status updates to **`Claim Submitted/Verification in Progress`** (note:
   3 wrong answers trigger a 24-hour lockout with countdown).
6. **Admin approves claim**: Sign in as `admin@example.test` → **Admin** →
   **Claims** tab → enter a reason (optionally test **Decline** first to confirm
   the item returns to **`Approved/Published`**) → click **Approve claim**.
7. **Handover**: On the approved claim card, click **Record handover** → status
   moves to **`Returned to Owner/Closed`**.
8. **Status history**: Click **Status history** on the report card (or open
   `/reports/lost/<id>`) to view the complete timeline with dates, actor roles,
   and recorded reasons.

## 6. Running Playwright E2E locally (Windows)

```powershell
Push-Location frontend
$env:FINDIT_E2E_CHROME = "1"   # Use signed system Google Chrome on Windows
npx playwright test
Pop-Location
```

CI omits `FINDIT_E2E_CHROME` so Playwright uses its bundled Chromium.
