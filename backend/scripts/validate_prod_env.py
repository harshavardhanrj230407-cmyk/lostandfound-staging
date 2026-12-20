"""Validate a FindIt production/staging environment file WITHOUT printing secret values.

Usage:
    python backend/scripts/validate_prod_env.py --file .env.production
    python backend/scripts/validate_prod_env.py --from-process-env
"""

from __future__ import annotations

import argparse
import base64
import binascii
import os
from pathlib import Path

REQUIRED_SECRETS = (
    ("FINDIT_JWT_SECRET", 32),
    ("FINDIT_CSRF_SECRET", 32),
    ("FINDIT_PII_HMAC_KEY", 32),
    ("FINDIT_MEDIA_SIGNING_SECRET", 32),
    ("FINDIT_HANDOVER_PEPPER", 32),
)

PLACEHOLDER_MARKERS = (
    "replace-with-",
    "change_me",
    "changeme",
    "your-secret",
    "example.org",
    "example.com",
    "example.test",
)


def _parse_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        values[key.strip()] = val.strip().strip('"').strip("'")
    return values


def _is_true(val: str | None) -> bool:
    return (val or "").strip().lower() in {"1", "true", "yes", "on"}


def _looks_like_placeholder(val: str) -> bool:
    low = val.lower()
    return any(marker in low for marker in PLACEHOLDER_MARKERS)


def validate_env(env: dict[str, str]) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []

    if env.get("FINDIT_ENV", "").strip().lower() != "production":
        errors.append("FINDIT_ENV must be 'production'.")

    if _is_true(env.get("FINDIT_ALLOW_EPHEMERAL_DEV_SECRETS")):
        errors.append("FINDIT_ALLOW_EPHEMERAL_DEV_SECRETS must be false.")

    if _is_true(env.get("FINDIT_EXPOSE_DEBUG_TOKENS")):
        errors.append("FINDIT_EXPOSE_DEBUG_TOKENS must be false.")

    if not _is_true(env.get("FINDIT_COOKIE_SECURE")):
        errors.append("FINDIT_COOKIE_SECURE must be true.")

    for name, min_len in REQUIRED_SECRETS:
        val = env.get(name, "")
        if not val:
            errors.append(f"{name} is missing.")
        elif _looks_like_placeholder(val):
            errors.append(f"{name} still contains a placeholder value.")
        elif len(val) < min_len:
            errors.append(f"{name} must be at least {min_len} characters long.")

    kms_b64 = env.get("FINDIT_KMS_MASTER_KEY_B64", "")
    if not kms_b64:
        errors.append("FINDIT_KMS_MASTER_KEY_B64 is missing.")
    elif _looks_like_placeholder(kms_b64):
        errors.append("FINDIT_KMS_MASTER_KEY_B64 still contains a placeholder value.")
    else:
        try:
            decoded = base64.b64decode(kms_b64, validate=True)
            if len(decoded) != 32:
                errors.append("FINDIT_KMS_MASTER_KEY_B64 must decode to exactly 32 bytes.")
        except (ValueError, binascii.Error):
            errors.append("FINDIT_KMS_MASTER_KEY_B64 is not valid base64.")

    db_url = env.get("FINDIT_DATABASE_URL", "")
    if not db_url:
        errors.append("FINDIT_DATABASE_URL is missing.")
    elif db_url.lower().startswith("sqlite"):
        errors.append("FINDIT_DATABASE_URL cannot use SQLite in production.")
    elif not db_url.lower().startswith(("postgresql://", "postgres://")):
        errors.append("FINDIT_DATABASE_URL must use postgresql:// scheme.")
    elif _looks_like_placeholder(db_url):
        errors.append("FINDIT_DATABASE_URL still contains a placeholder value.")

    frontend_origin = env.get("FINDIT_FRONTEND_ORIGIN", "")
    if not frontend_origin.startswith("https://"):
        errors.append("FINDIT_FRONTEND_ORIGIN must start with https://.")
    elif _looks_like_placeholder(frontend_origin):
        errors.append("FINDIT_FRONTEND_ORIGIN still contains a placeholder value.")

    captcha = env.get("FINDIT_CAPTCHA_PROVIDER", "").strip().lower()
    if captcha not in {"turnstile", "recaptcha"}:
        errors.append("FINDIT_CAPTCHA_PROVIDER must be 'turnstile' or 'recaptcha'.")
    captcha_sec = env.get("FINDIT_CAPTCHA_SECRET", "")
    if not captcha_sec or _looks_like_placeholder(captcha_sec):
        errors.append("FINDIT_CAPTCHA_SECRET is missing or still a placeholder.")

    email_provider = env.get("FINDIT_EMAIL_PROVIDER", "").strip().lower()
    if email_provider != "smtp":
        errors.append("FINDIT_EMAIL_PROVIDER must be 'smtp' in production.")
    if not _is_true(env.get("FINDIT_SMTP_STARTTLS")):
        errors.append("FINDIT_SMTP_STARTTLS must be true in production.")
    for field in ("FINDIT_SMTP_HOST", "FINDIT_EMAIL_FROM"):
        val = env.get(field, "")
        if not val or _looks_like_placeholder(val):
            errors.append(f"{field} is missing or still a placeholder.")

    sms_provider = env.get("FINDIT_SMS_PROVIDER", "none").strip().lower()
    if sms_provider not in {"none", "webhook"}:
        errors.append("FINDIT_SMS_PROVIDER must be 'none' or 'webhook' in production.")
    if sms_provider == "webhook":
        for field in ("FINDIT_SMS_WEBHOOK_URL", "FINDIT_SMS_API_KEY"):
            val = env.get(field, "")
            if not val or _looks_like_placeholder(val):
                errors.append(f"{field} is missing or still a placeholder.")

    if env.get("FINDIT_LLM_PROVIDER", "none").strip().lower() != "none":
        errors.append("FINDIT_LLM_PROVIDER must remain 'none'.")

    storage = env.get("FINDIT_STORAGE_BACKEND", "s3").strip().lower()
    if storage != "s3":
        warnings.append(
            "FINDIT_STORAGE_BACKEND is not 's3'; local disk is not durable on ephemeral hosts."
        )
    else:
        bucket = env.get("FINDIT_S3_BUCKET", "")
        if not bucket or _looks_like_placeholder(bucket):
            errors.append("FINDIT_S3_BUCKET is missing or still a placeholder.")

    clamav_req = _is_true(env.get("FINDIT_CLAMAV_REQUIRED"))
    allow_staging_no_clam = _is_true(env.get("FINDIT_ALLOW_STAGING_WITHOUT_CLAMAV"))
    if not clamav_req:
        if not allow_staging_no_clam:
            errors.append(
                "FINDIT_CLAMAV_REQUIRED must be true (or set FINDIT_ALLOW_STAGING_WITHOUT_CLAMAV=true for staging only)."
            )
        else:
            warnings.append(
                "ClamAV requirement is disabled for staging (FINDIT_ALLOW_STAGING_WITHOUT_CLAMAV=true)."
            )

    if not env.get("FINDIT_REDIS_URL"):
        warnings.append("FINDIT_REDIS_URL is not set; rate limits will be process-local in-memory.")

    return errors, warnings


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Validate production env vars without printing values."
    )
    parser.add_argument("--file", type=Path, help="Path to env file to validate.")
    parser.add_argument(
        "--from-process-env", action="store_true", help="Validate current process environment."
    )
    args = parser.parse_args()

    if args.from_process_env:
        env = dict(os.environ)
    elif args.file:
        if not args.file.is_file():
            print(f"ERROR: env file not found: {args.file}")
            return 2
        env = _parse_env_file(args.file)
    else:
        parser.error("Pass either --file <path> or --from-process-env.")
        return 2

    errors, warnings = validate_env(env)
    for w in warnings:
        print(f"WARNING: {w}")
    for e in errors:
        print(f"ERROR: {e}")

    if errors:
        print(f"FAILED: {len(errors)} error(s), {len(warnings)} warning(s).")
        return 1
    print(f"OK: production environment configuration passed ({len(warnings)} warning(s)).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
