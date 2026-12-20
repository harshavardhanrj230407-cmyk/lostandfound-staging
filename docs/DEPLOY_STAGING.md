# Staging Deployment Runbook (Step-by-Step)

This runbook deploys FindIt as a **STAGING** site using **seeded fake data
only**. Do not enter real personal data until college administration approves
live use and reviews the draft Privacy Notice and Terms of Use.

## 1. Create accounts & provision services

1. **Managed PostgreSQL 16+**: Confirm **both** `postgis` and `vector`
   (pgvector) extensions are available on your chosen plan. Enable them and save
   the connection URI as `FINDIT_DATABASE_URL`.
2. **Redis**: Provision a Redis instance for shared rate limits and Celery jobs.
   Save its TLS URI (`rediss://...`).
3. **Private S3-compatible bucket**: Create a private bucket (e.g. on Cloudflare
   R2, Backblaze B2, or AWS S3). Block all public access and public listing.
   Create a scoped API key with `GetObject`, `PutObject`, `DeleteObject` only.
4. **SMTP email**: Create an SMTP sender account (e.g. Brevo, Resend SMTP, or
   Postmark) with STARTTLS on port 587 and verify `FINDIT_EMAIL_FROM`.
5. **Cloudflare Turnstile (or reCAPTCHA)**: Create a widget for your staging
   hostname and copy the server-side secret key.
6. **Hosting**: Connect the GitHub repo to your backend Docker host (e.g. Render
   using `render.yaml`) and frontend host (or use `docker-compose.prod.yml` +
   `deploy/Caddyfile` on a single VPS).

## 2. Generate secrets & configure environment

Generate each secret locally (do **not** commit or paste into chat):

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
python -c "import os, base64; print(base64.b64encode(os.urandom(32)).decode())"
```

Populate all variables from [`.env.production.example`](../.env.production.example)
in your host's secret manager. Keep `NEXT_PUBLIC_STAGING_BANNER=true`,
`FINDIT_LLM_PROVIDER=none`, `FINDIT_SMS_PROVIDER=none`, and
`FINDIT_EMBEDDING_BACKEND=deterministic`.

Validate locally before deploy (never prints secret values):

```bash
python backend/scripts/validate_prod_env.py --file .env.production
```

## 3. Configure DNS & same-site origins

- **Single domain (recommended)**: Point `findit-staging.example.org` to Caddy
  (or your proxy), which forwards `/api/*`, `/health`, and `/ready` to the
  backend and everything else to the frontend. Leave `FINDIT_COOKIE_DOMAIN` and
  `NEXT_PUBLIC_API_BASE_URL` blank.
- **Subdomains**: Point `app.example.org` to the frontend and `api.example.org`
  to the backend. Set `FINDIT_COOKIE_DOMAIN=.example.org`,
  `FINDIT_FRONTEND_ORIGIN=https://app.example.org`, and
  `NEXT_PUBLIC_API_BASE_URL=https://api.example.org`.

## 4. Run database migrations

From a console with `FINDIT_DATABASE_URL` set:

```bash
python backend/scripts/run_migrations.py
```

This applies `db/migrations/001_initial_schema.sql` and
`db/migrations/002_campus_features.sql` and tracks them in `schema_migrations`.

## 5. Create the first admin account (no default passwords)

```bash
python backend/scripts/bootstrap_admin.py --email admin@your-domain.org --name "Staging Admin"
```

Enter a strong password (12+ chars) when prompted, and scan/import the printed
`otpauth://` URI into your authenticator app immediately. Never run
`seed_dev.py` in production (`seed_dev.py` refuses to run when
`FINDIT_ENV=production`).

## 6. Run the post-deploy smoke test

```bash
python backend/scripts/smoke_test_staging.py --base-url https://findit-staging.example.org
```

Manual checklist on the live staging URL (fake data only):

- [ ] Staging warning banner is visible at the top of the page.
- [ ] HTTPS active; HTTP redirects to HTTPS.
- [ ] Security headers present (`CSP`, `HSTS`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`).
- [ ] Auth cookies have `HttpOnly`, `Secure`, and `SameSite=Strict`.
- [ ] Sign up with a test email; verification email arrives via SMTP.
- [ ] Resend button enforces 60-second cooldown.
- [ ] Submit a Lost report; starts as `Submitted/Pending Review`.
- [ ] Admin logs in with MFA and approves; report appears in public search.
- [ ] Claim flow, admin approve/decline with reason, handover, and status history work.
- [ ] Privacy Notice (`/privacy`) and Terms (`/terms`) pages load cleanly.

## 7. Rollback procedure

1. **Managed host (e.g. Render)**: Open **Deploys** → select the last known
   green deployment → click **Rollback**.
2. **GitHub Actions manual workflow**: Run **Manual Deploy / Rollback** with
   `action=rollback` and the target `environment`.
3. **Single VPS (`docker-compose.prod.yml`)**: Checkout the previous git tag/SHA
   and run `docker compose -f docker-compose.prod.yml --env-file .env.production up -d --build`.
4. **Database**: If a bad migration occurred, restore the pre-deploy backup
   created with `backend/scripts/backup_postgres.sh` (test restores first with
   `restore_test_postgres.sh`).
