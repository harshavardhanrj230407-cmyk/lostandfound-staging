"""Application settings and strict secret validation for FindIt.

Never hard-codes production secrets. In production mode, startup fails fast if
required cryptographic keys, database URL, or security flags are missing/weak.
In development/test mode (when FINDIT_ALLOW_EPHEMERAL_DEV_SECRETS=true), random
256-bit keys are generated dynamically at runtime (and optionally cached in an
untracked local dev keyfile for server restarts).
"""

from __future__ import annotations

import base64
import json
import logging
import os
import secrets
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

logger = logging.getLogger("findit.config")


def _parse_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _parse_csv(value: str | None, default: list[str]) -> list[str]:
    if not value:
        return default
    return [item.strip() for item in value.split(",") if item.strip()]


def _load_or_create_dev_keys(keyfile: Path) -> dict[str, str]:
    """Generate random 256-bit dev keys without embedding literal secrets in code."""
    if os.environ.get("FINDIT_ENV", "development").lower() == "test":
        # Per-process fresh random keys in automated test runs unless explicitly provided
        return {
            "FINDIT_JWT_SECRET": secrets.token_urlsafe(48),
            "FINDIT_CSRF_SECRET": secrets.token_urlsafe(48),
            "FINDIT_PII_HMAC_KEY": secrets.token_urlsafe(48),
            "FINDIT_KMS_MASTER_KEY_B64": base64.b64encode(os.urandom(32)).decode("ascii"),
            "FINDIT_MEDIA_SIGNING_SECRET": secrets.token_urlsafe(48),
            "FINDIT_HANDOVER_PEPPER": secrets.token_urlsafe(48),
        }

    if keyfile.exists():
        try:
            data = json.loads(keyfile.read_text(encoding="utf-8"))
            if isinstance(data, dict) and all(
                k in data
                for k in [
                    "FINDIT_JWT_SECRET",
                    "FINDIT_CSRF_SECRET",
                    "FINDIT_PII_HMAC_KEY",
                    "FINDIT_KMS_MASTER_KEY_B64",
                    "FINDIT_MEDIA_SIGNING_SECRET",
                    "FINDIT_HANDOVER_PEPPER",
                ]
            ):
                return {k: str(v) for k, v in data.items()}
        except (OSError, ValueError):
            pass

    keys = {
        "FINDIT_JWT_SECRET": secrets.token_urlsafe(48),
        "FINDIT_CSRF_SECRET": secrets.token_urlsafe(48),
        "FINDIT_PII_HMAC_KEY": secrets.token_urlsafe(48),
        "FINDIT_KMS_MASTER_KEY_B64": base64.b64encode(os.urandom(32)).decode("ascii"),
        "FINDIT_MEDIA_SIGNING_SECRET": secrets.token_urlsafe(48),
        "FINDIT_HANDOVER_PEPPER": secrets.token_urlsafe(48),
    }
    try:
        keyfile.parent.mkdir(parents=True, exist_ok=True)
        keyfile.write_text(json.dumps(keys, indent=2), encoding="utf-8")
        try:
            os.chmod(keyfile, 0o600)
        except OSError:
            pass
    except OSError:
        pass
    return keys


@dataclass(frozen=True)
class Settings:
    env: str
    app_name: str
    frontend_origin: str
    cors_origins: list[str]
    api_base_url: str
    database_url: str
    redis_url: str | None
    celery_broker_url: str | None
    celery_result_backend: str | None

    jwt_secret: str
    csrf_secret: str
    pii_hmac_key: str
    kms_master_key: bytes
    media_signing_secret: str
    handover_pepper: str

    access_token_ttl_minutes: int
    refresh_token_ttl_days: int
    cookie_secure: bool
    cookie_samesite: str

    storage_backend: str
    local_storage_dir: Path
    s3_bucket: str | None
    s3_endpoint_url: str | None
    s3_region: str
    s3_access_key_id: str | None
    s3_secret_access_key: str | None
    signed_url_ttl_seconds: int

    captcha_provider: str
    captcha_secret: str | None
    email_provider: str
    email_from: str
    smtp_host: str | None
    smtp_port: int
    smtp_username: str | None
    smtp_password: str | None
    smtp_starttls: bool
    sms_provider: str
    sms_sender_id: str
    sms_webhook_url: str | None
    sms_api_key: str | None
    clamav_host: str | None
    clamav_port: int
    clamav_required: bool

    require_admin_approval: bool

    match_threshold: float
    match_radius_km: float
    weight_text: float
    weight_image: float
    weight_location: float
    weight_time: float
    weight_attributes: float
    embedding_backend: str

    llm_provider: str

    retention_days: int
    verification_max_attempts: int
    verification_lockout_hours: int
    handover_code_ttl_hours: int
    expose_debug_tokens: bool = field(default=False)
    cookie_domain: str | None = field(default=None)
    default_country: str = field(default="India")
    default_state: str = field(default="Karnataka")
    default_city: str = field(default="Bengaluru")

    @property
    def is_production(self) -> bool:
        return self.env == "production"


def build_settings() -> Settings:
    env = os.environ.get("FINDIT_ENV", "development").strip().lower()
    if env not in {"development", "test", "production"}:
        raise RuntimeError(f"Unsupported FINDIT_ENV={env!r}")

    allow_ephemeral = _parse_bool(
        os.environ.get("FINDIT_ALLOW_EPHEMERAL_DEV_SECRETS"),
        default=(env != "production"),
    )
    if env == "production" and allow_ephemeral:
        raise RuntimeError("FINDIT_ALLOW_EPHEMERAL_DEV_SECRETS must be false in production.")

    backend_root = Path(__file__).resolve().parents[2]
    dev_keys = (
        _load_or_create_dev_keys(backend_root / ".dev_runtime_keys.json") if allow_ephemeral else {}
    )

    def _secret(name: str, min_len: int = 32) -> str:
        val = os.environ.get(name) or dev_keys.get(name) or ""
        if not val or len(val) < min_len:
            raise RuntimeError(
                f"Missing or weak required secret {name} (must be >= {min_len} chars)."
            )
        return val

    jwt_secret = _secret("FINDIT_JWT_SECRET")
    csrf_secret = _secret("FINDIT_CSRF_SECRET")
    pii_hmac_key = _secret("FINDIT_PII_HMAC_KEY")
    kms_b64 = _secret("FINDIT_KMS_MASTER_KEY_B64", min_len=40)
    try:
        kms_master_key = base64.b64decode(kms_b64, validate=True)
    except Exception as exc:
        raise RuntimeError("FINDIT_KMS_MASTER_KEY_B64 must be valid base64.") from exc
    if len(kms_master_key) != 32:
        raise RuntimeError("FINDIT_KMS_MASTER_KEY_B64 must decode to exactly 32 bytes (256 bits).")

    media_signing_secret = _secret("FINDIT_MEDIA_SIGNING_SECRET")
    handover_pepper = _secret("FINDIT_HANDOVER_PEPPER")

    cookie_secure = _parse_bool(
        os.environ.get("FINDIT_COOKIE_SECURE"), default=(env == "production")
    )
    if env == "production" and not cookie_secure:
        raise RuntimeError("FINDIT_COOKIE_SECURE must be true in production.")

    cookie_domain_raw = os.environ.get("FINDIT_COOKIE_DOMAIN", "").strip()
    cookie_domain: str | None = cookie_domain_raw or None
    if cookie_domain and any(ch in cookie_domain for ch in ("/", ":", " ")):
        raise RuntimeError(
            "FINDIT_COOKIE_DOMAIN must be a bare domain (e.g. .example.com) without scheme or path."
        )

    expose_debug_tokens = _parse_bool(
        os.environ.get("FINDIT_EXPOSE_DEBUG_TOKENS"),
        default=(env in {"development", "test"}),
    )
    if env == "production" and expose_debug_tokens:
        raise RuntimeError("FINDIT_EXPOSE_DEBUG_TOKENS must be false in production.")

    captcha_provider = os.environ.get("FINDIT_CAPTCHA_PROVIDER", "dev").strip().lower()
    if env == "production" and captcha_provider == "dev":
        raise RuntimeError("FINDIT_CAPTCHA_PROVIDER cannot be 'dev' in production.")

    email_provider = (
        os.environ.get("FINDIT_EMAIL_PROVIDER", "smtp" if env == "production" else "dev")
        .strip()
        .lower()
    )
    if email_provider not in {"dev", "smtp"}:
        raise RuntimeError("FINDIT_EMAIL_PROVIDER must be 'dev' or 'smtp'.")
    if env == "production" and email_provider != "smtp":
        raise RuntimeError("FINDIT_EMAIL_PROVIDER must be 'smtp' in production.")
    smtp_host = os.environ.get("FINDIT_SMTP_HOST") or None
    email_from = os.environ.get("FINDIT_EMAIL_FROM", "no-reply@findit.invalid").strip()
    smtp_username = os.environ.get("FINDIT_SMTP_USERNAME") or None
    smtp_password = os.environ.get("FINDIT_SMTP_PASSWORD") or None
    smtp_starttls = _parse_bool(os.environ.get("FINDIT_SMTP_STARTTLS"), default=True)
    if email_provider == "smtp" and (not smtp_host or "@" not in email_from):
        raise RuntimeError("SMTP requires FINDIT_SMTP_HOST and a valid FINDIT_EMAIL_FROM.")
    if bool(smtp_username) != bool(smtp_password):
        raise RuntimeError(
            "FINDIT_SMTP_USERNAME and FINDIT_SMTP_PASSWORD must be configured together."
        )
    if env == "production" and not smtp_starttls:
        raise RuntimeError("FINDIT_SMTP_STARTTLS must be true in production.")

    sms_provider = (
        os.environ.get("FINDIT_SMS_PROVIDER", "none" if env == "production" else "mock")
        .strip()
        .lower()
    )
    if sms_provider not in {"dev", "mock", "none", "webhook"}:
        raise RuntimeError("FINDIT_SMS_PROVIDER must be 'dev', 'mock', 'none', or 'webhook'.")
    if env == "production" and sms_provider in {"dev", "mock"}:
        raise RuntimeError("FINDIT_SMS_PROVIDER cannot be 'dev' or 'mock' in production.")
    sms_sender_id = os.environ.get("FINDIT_SMS_SENDER_ID", "FINDIT").strip()
    sms_webhook_url = os.environ.get("FINDIT_SMS_WEBHOOK_URL") or None
    sms_api_key = os.environ.get("FINDIT_SMS_API_KEY") or None
    if sms_provider == "webhook" and (not sms_webhook_url or not sms_api_key):
        raise RuntimeError(
            "FINDIT_SMS_WEBHOOK_URL and FINDIT_SMS_API_KEY are required when FINDIT_SMS_PROVIDER=webhook."
        )

    require_admin_approval = _parse_bool(
        os.environ.get("FINDIT_REQUIRE_ADMIN_APPROVAL"), default=True
    )

    default_db = f"sqlite:///{(backend_root / 'findit_dev.db').as_posix()}"
    database_url = os.environ.get("FINDIT_DATABASE_URL", default_db).strip()
    if env == "production" and database_url.lower().startswith("sqlite"):
        raise RuntimeError(
            "FINDIT_DATABASE_URL cannot use SQLite in production. Use PostgreSQL with PostGIS and pgvector."
        )

    clamav_host = os.environ.get("FINDIT_CLAMAV_HOST") or None
    clamav_port = int(os.environ.get("FINDIT_CLAMAV_PORT", "3310"))
    clamav_required = _parse_bool(os.environ.get("FINDIT_CLAMAV_REQUIRED"), default=False)
    allow_staging_no_clamav = _parse_bool(
        os.environ.get("FINDIT_ALLOW_STAGING_WITHOUT_CLAMAV"), default=False
    )
    if env == "production" and not clamav_required:
        if not allow_staging_no_clamav:
            raise RuntimeError(
                "FINDIT_CLAMAV_REQUIRED must be true in production "
                "(or set FINDIT_ALLOW_STAGING_WITHOUT_CLAMAV=true only for staging)."
            )
        logger.warning(
            "Starting in production mode with FINDIT_CLAMAV_REQUIRED=false because "
            "FINDIT_ALLOW_STAGING_WITHOUT_CLAMAV=true is set. Enable ClamAV before real campus use."
        )

    local_storage = Path(
        os.environ.get("FINDIT_LOCAL_STORAGE_DIR", str(backend_root / "private_uploads"))
    ).resolve()
    storage_backend = os.environ.get("FINDIT_STORAGE_BACKEND", "local").strip().lower()
    if storage_backend not in {"local", "s3"}:
        raise RuntimeError("FINDIT_STORAGE_BACKEND must be 'local' or 's3'.")
    s3_bucket = os.environ.get("FINDIT_S3_BUCKET") or None
    s3_access_key_id = os.environ.get("FINDIT_S3_ACCESS_KEY_ID") or None
    s3_secret_access_key = os.environ.get("FINDIT_S3_SECRET_ACCESS_KEY") or None
    if storage_backend == "s3" and not s3_bucket:
        raise RuntimeError("FINDIT_S3_BUCKET is required when FINDIT_STORAGE_BACKEND=s3.")
    if bool(s3_access_key_id) != bool(s3_secret_access_key):
        raise RuntimeError(
            "FINDIT_S3_ACCESS_KEY_ID and FINDIT_S3_SECRET_ACCESS_KEY must be configured together."
        )

    llm_provider = os.environ.get("FINDIT_LLM_PROVIDER", "none").strip().lower()
    if llm_provider != "none":
        raise RuntimeError(
            "Only FINDIT_LLM_PROVIDER=none is currently supported to prevent private claim data "
            "from being sent to third-party services."
        )

    w_text = float(os.environ.get("FINDIT_WEIGHT_TEXT", "0.40"))
    w_img = float(os.environ.get("FINDIT_WEIGHT_IMAGE", "0.30"))
    w_loc = float(os.environ.get("FINDIT_WEIGHT_LOCATION", "0.15"))
    w_time = float(os.environ.get("FINDIT_WEIGHT_TIME", "0.10"))
    w_attr = float(os.environ.get("FINDIT_WEIGHT_ATTRIBUTES", "0.05"))
    weight_sum = w_text + w_img + w_loc + w_time + w_attr
    if abs(weight_sum - 1.0) > 0.01:
        raise RuntimeError(f"Matching weights must sum to 1.0, got {weight_sum:.4f}")

    return Settings(
        env=env,
        app_name=os.environ.get("FINDIT_APP_NAME", "FindIt"),
        frontend_origin=os.environ.get("FINDIT_FRONTEND_ORIGIN", "http://localhost:3000"),
        cors_origins=_parse_csv(
            os.environ.get("FINDIT_CORS_ORIGINS"),
            ["http://localhost:3000", "http://127.0.0.1:3000"],
        ),
        api_base_url=os.environ.get("FINDIT_API_BASE_URL", "http://localhost:8000"),
        database_url=database_url,
        redis_url=os.environ.get("FINDIT_REDIS_URL") or None,
        celery_broker_url=os.environ.get("FINDIT_CELERY_BROKER_URL") or None,
        celery_result_backend=os.environ.get("FINDIT_CELERY_RESULT_BACKEND") or None,
        jwt_secret=jwt_secret,
        csrf_secret=csrf_secret,
        pii_hmac_key=pii_hmac_key,
        kms_master_key=kms_master_key,
        media_signing_secret=media_signing_secret,
        handover_pepper=handover_pepper,
        access_token_ttl_minutes=int(os.environ.get("FINDIT_ACCESS_TOKEN_TTL_MINUTES", "15")),
        refresh_token_ttl_days=int(os.environ.get("FINDIT_REFRESH_TOKEN_TTL_DAYS", "7")),
        cookie_secure=cookie_secure,
        cookie_samesite="strict",
        cookie_domain=cookie_domain,
        storage_backend=storage_backend,
        local_storage_dir=local_storage,
        s3_bucket=s3_bucket,
        s3_endpoint_url=os.environ.get("FINDIT_S3_ENDPOINT_URL") or None,
        s3_region=os.environ.get("FINDIT_S3_REGION", "ap-south-1"),
        s3_access_key_id=s3_access_key_id,
        s3_secret_access_key=s3_secret_access_key,
        signed_url_ttl_seconds=int(os.environ.get("FINDIT_SIGNED_URL_TTL_SECONDS", "300")),
        captcha_provider=captcha_provider,
        captcha_secret=os.environ.get("FINDIT_CAPTCHA_SECRET") or None,
        email_provider=email_provider,
        email_from=email_from,
        smtp_host=smtp_host,
        smtp_port=int(os.environ.get("FINDIT_SMTP_PORT", "587")),
        smtp_username=smtp_username,
        smtp_password=smtp_password,
        smtp_starttls=smtp_starttls,
        sms_provider=sms_provider,
        sms_sender_id=sms_sender_id,
        sms_webhook_url=sms_webhook_url,
        sms_api_key=sms_api_key,
        clamav_host=clamav_host,
        clamav_port=clamav_port,
        clamav_required=clamav_required,
        require_admin_approval=require_admin_approval,
        match_threshold=float(os.environ.get("FINDIT_MATCH_THRESHOLD", "0.70")),
        match_radius_km=float(os.environ.get("FINDIT_MATCH_RADIUS_KM", "10.0")),
        weight_text=w_text,
        weight_image=w_img,
        weight_location=w_loc,
        weight_time=w_time,
        weight_attributes=w_attr,
        embedding_backend=os.environ.get("FINDIT_EMBEDDING_BACKEND", "auto").strip().lower(),
        llm_provider=llm_provider,
        retention_days=int(os.environ.get("FINDIT_RETENTION_DAYS", "90")),
        verification_max_attempts=int(os.environ.get("FINDIT_VERIFICATION_MAX_ATTEMPTS", "3")),
        verification_lockout_hours=int(os.environ.get("FINDIT_VERIFICATION_LOCKOUT_HOURS", "24")),
        handover_code_ttl_hours=int(os.environ.get("FINDIT_HANDOVER_CODE_TTL_HOURS", "24")),
        expose_debug_tokens=expose_debug_tokens,
        default_country=os.environ.get("FINDIT_DEFAULT_COUNTRY", "India").strip() or "India",
        default_state=os.environ.get("FINDIT_DEFAULT_STATE", "Karnataka").strip() or "Karnataka",
        default_city=os.environ.get("FINDIT_DEFAULT_CITY", "Bengaluru").strip() or "Bengaluru",
    )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return build_settings()
