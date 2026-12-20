# FindIt Deployment Reference

This document describes the recommended staging/production architecture, every
required environment variable, secret generation commands, external service
requirements, backup/restore, and monitoring options.

> [!NOTE]
> Provider free-tier limits and pricing change frequently. Before provisioning
> accounts, confirm current PostGIS/pgvector extension availability, memory
> limits, and TLS/domain features in each provider's live documentation.

## Recommended default architecture (Staging)

- **Backend**: Docker container (`backend/Dockerfile`) on a managed container
  host (e.g. Render Web Service via [`render.yaml`](../render.yaml)).
- **Database**: Managed PostgreSQL 16+ with **PostGIS** and **pgvector** enabled
  (confirm both extensions are supported on your chosen tier).
- **Redis**: Managed Redis (or private Redis container) for shared rate limiting
  and Celery jobs.
- **Frontend**: Next.js Node host (or same VPS behind Caddy).
- **Single-site cookies (critical)**: Cookies use `HttpOnly`, `Secure`, and
  `SameSite=strict`. Use **one domain** via reverse proxy
  ([`deploy/Caddyfile`](../deploy/Caddyfile)) or Next.js rewrites
  (`FINDIT_INTERNAL_API_URL` + empty `NEXT_PUBLIC_API_BASE_URL`), **or** share
  one registrable domain (e.g. `app.example.org` + `api.example.org` with
  `FINDIT_COOKIE_DOMAIN=.example.org`).
- **Alternative**: Single VPS using [`docker-compose.prod.yml`](../docker-compose.prod.yml)
  with Caddy for automatic HTTPS.

## Secret generation commands

Run these locally and paste the output directly into your host's secret manager
(never commit them or paste them into chat):

```bash
# 48-byte URL-safe secret (run separately for each signing key)
python -c "import secrets; print(secrets.token_urlsafe(48))"

# 32-byte base64 KMS master key (AES-256-GCM envelope encryption)
python -c "import os, base64; print(base64.b64encode(os.urandom(32)).decode())"
```

## Required environment variables

See [`.env.production.example`](../.env.production.example) for the complete
placeholder template. Validate any env file before deploy (without printing
values):

```bash
python backend/scripts/validate_prod_env.py --file .env.production
```

| Variable | Secret Manager? | Purpose / Production Rule |
| --- | --- | --- |
| `FINDIT_ENV` | No | Must be `production` |
| `FINDIT_ALLOW_EPHEMERAL_DEV_SECRETS` | No | Must be `false` |
| `FINDIT_EXPOSE_DEBUG_TOKENS` | No | Must be `false` |
| `FINDIT_COOKIE_SECURE` | No | Must be `true` (HTTPS only) |
| `FINDIT_COOKIE_DOMAIN` | No | Blank for single-domain proxy; `.example.org` for subdomains |
| `FINDIT_FRONTEND_ORIGIN` | No | Exact HTTPS frontend origin (e.g. `https://findit.example.org`) |
| `FINDIT_API_BASE_URL` | No | Exact HTTPS API origin |
| `FINDIT_CORS_ORIGINS` | No | Strict comma-separated allow-list matching frontend origin |
| `FINDIT_TRUSTED_PROXIES` | No | Proxy IP/hostname passed to Uvicorn `--forwarded-allow-ips` |
| `NEXT_PUBLIC_API_BASE_URL` | No | Empty (`""`) for single-domain proxy/rewrite; or `https://api.example.org` |
| `FINDIT_INTERNAL_API_URL` | No | Optional backend URL for Next.js `/api/v1/:path*` rewrites |
| `NEXT_PUBLIC_STAGING_BANNER` | No | `true` for staging warning banner; `false` only after college approval |
| `FINDIT_DATABASE_URL` | Yes | PostgreSQL URI with PostGIS + pgvector (SQLite is **refused**) |
| `FINDIT_REDIS_URL` | Yes | Redis URI for shared rate limits |
| `FINDIT_CELERY_BROKER_URL` | Yes | Redis DB URI for Celery broker |
| `FINDIT_CELERY_RESULT_BACKEND` | Yes | Redis DB URI for Celery results |
| `FINDIT_JWT_SECRET` | Yes | 48-byte random token (>= 32 chars) |
| `FINDIT_CSRF_SECRET` | Yes | 48-byte random token (>= 32 chars) |
| `FINDIT_PII_HMAC_KEY` | Yes | 48-byte random token for blind indexes |
| `FINDIT_KMS_MASTER_KEY_B64` | Yes | Base64 32-byte key for AES-256-GCM envelope encryption |
| `FINDIT_MEDIA_SIGNING_SECRET` | Yes | 48-byte random token for signed media URLs |
| `FINDIT_HANDOVER_PEPPER` | Yes | 48-byte random token for handover code hashing |
| `FINDIT_STORAGE_BACKEND` | No | `s3` (recommended for production) |
| `FINDIT_S3_BUCKET` | No | Private bucket name (block all public access) |
| `FINDIT_S3_ENDPOINT_URL` | No | S3-compatible endpoint URL |
| `FINDIT_S3_REGION` | No | Bucket region (e.g. `ap-south-1` or `auto`) |
| `FINDIT_S3_ACCESS_KEY_ID` | Yes | Scoped bucket key ID |
| `FINDIT_S3_SECRET_ACCESS_KEY` | Yes | Scoped bucket secret key |
| `FINDIT_EMAIL_PROVIDER` | No | Must be `smtp` in production |
| `FINDIT_EMAIL_FROM` | No | Verified sender address |
| `FINDIT_SMTP_HOST` | No | SMTP server host |
| `FINDIT_SMTP_PORT` | No | Default `587` |
| `FINDIT_SMTP_USERNAME` | Yes | SMTP username |
| `FINDIT_SMTP_PASSWORD` | Yes | SMTP password / API key |
| `FINDIT_SMTP_STARTTLS` | No | Must be `true` in production |
| `FINDIT_CAPTCHA_PROVIDER` | No | `turnstile` or `recaptcha` (`dev` is **refused**) |
| `FINDIT_CAPTCHA_SECRET` | Yes | Server-side siteverify secret |
| `FINDIT_SMS_PROVIDER` | No | `none` or `webhook` (`mock` and `dev` are **refused**) |
| `FINDIT_SMS_WEBHOOK_URL` | Yes | Required only when `FINDIT_SMS_PROVIDER=webhook` |
| `FINDIT_SMS_API_KEY` | Yes | Required only when `FINDIT_SMS_PROVIDER=webhook` |
| `FINDIT_CLAMAV_HOST` | No | ClamAV daemon host (TCP 3310) |
| `FINDIT_CLAMAV_REQUIRED` | No | `true` in production (fail closed) |
| `FINDIT_ALLOW_STAGING_WITHOUT_CLAMAV` | No | `false`; set `true` **only** for staging (logs a warning) |
| `FINDIT_EMBEDDING_BACKEND` | No | `deterministic` recommended for small servers (no large ML downloads) |
| `FINDIT_LLM_PROVIDER` | No | Must remain `none` |

## Real service notes & trade-offs

- **S3-compatible private bucket policy**: Block all public access, disable
  public ACLs/listing, allow `GetObject`/`PutObject`/`DeleteObject` only to the
  app's scoped IAM credential, and restrict CORS `AllowedOrigins` to your exact
  `FINDIT_FRONTEND_ORIGIN`. MinIO community repos were archived in 2026; use a
  maintained service (AWS S3, Cloudflare R2, Backblaze B2, SeaweedFS, or Garage).
- **Embeddings trade-off**: `FINDIT_EMBEDDING_BACKEND=deterministic` produces
  384-d text and 512-d image vectors offline with zero model downloads and tiny
  RAM usage, making it ideal for 512 MB–1 GB staging containers. Switch to
  `transformer` only when running on larger instances with pre-cached weights.
- **ClamAV**: Fails closed in production (`FINDIT_CLAMAV_REQUIRED=true`). On
  small staging tiers where ClamAV cannot run, you must explicitly opt in to
  `FINDIT_ALLOW_STAGING_WITHOUT_CLAMAV=true` (logs a startup warning). EICAR and
  executable signature checks always run regardless.
- **Error monitoring & uptime (free tiers)**: Configure an external uptime
  monitor (e.g. UptimeRobot or Better Stack free tier) to probe `GET /ready`
  every 5 minutes. Forward structured JSON logs (contains `request_id`,
  `method`, `path`, `status_code`, `duration_ms`; no bodies/IPs/PII) to your
  host log drain or Sentry free tier if needed.

## Backup and restore testing

```bash
# Create backup + SHA-256 checksum
FINDIT_DATABASE_URL="postgresql://..." ./backend/scripts/backup_postgres.sh ./backups

# Verify checksum and restore into a temporary database (auto-dropped after check)
FINDIT_ADMIN_DB_URL="postgresql://postgres:...@host:5432/postgres" \
  ./backend/scripts/restore_test_postgres.sh ./backups/findit_XXXX.dump
```
