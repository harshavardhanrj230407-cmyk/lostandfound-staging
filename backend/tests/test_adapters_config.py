from __future__ import annotations

import base64
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest

from app.core.config import build_settings
from app.core.email import EmailSender
from app.core.storage import PrivateMediaStorage


def _set_production_secrets(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FINDIT_ENV", "production")
    monkeypatch.setenv("FINDIT_ALLOW_EPHEMERAL_DEV_SECRETS", "false")
    monkeypatch.setenv("FINDIT_DATABASE_URL", "postgresql://findit:secret@db.internal:5432/findit")
    monkeypatch.setenv("FINDIT_JWT_SECRET", "j" * 48)
    monkeypatch.setenv("FINDIT_CSRF_SECRET", "c" * 48)
    monkeypatch.setenv("FINDIT_PII_HMAC_KEY", "p" * 48)
    monkeypatch.setenv("FINDIT_KMS_MASTER_KEY_B64", base64.b64encode(b"k" * 32).decode())
    monkeypatch.setenv("FINDIT_MEDIA_SIGNING_SECRET", "m" * 48)
    monkeypatch.setenv("FINDIT_HANDOVER_PEPPER", "h" * 48)
    monkeypatch.setenv("FINDIT_COOKIE_SECURE", "true")
    monkeypatch.setenv("FINDIT_EXPOSE_DEBUG_TOKENS", "false")
    monkeypatch.setenv("FINDIT_CLAMAV_REQUIRED", "true")
    monkeypatch.setenv("FINDIT_ALLOW_STAGING_WITHOUT_CLAMAV", "false")
    monkeypatch.setenv("FINDIT_CAPTCHA_PROVIDER", "turnstile")
    monkeypatch.setenv("FINDIT_CAPTCHA_SECRET", "captcha-secret")
    monkeypatch.setenv("FINDIT_LLM_PROVIDER", "none")
    monkeypatch.setenv("FINDIT_EMAIL_PROVIDER", "smtp")
    monkeypatch.setenv("FINDIT_EMAIL_FROM", "no-reply@example.com")
    monkeypatch.setenv("FINDIT_SMTP_HOST", "smtp.example.test")
    monkeypatch.setenv("FINDIT_SMTP_STARTTLS", "true")


def test_production_rejects_ephemeral_secrets(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FINDIT_ENV", "production")
    monkeypatch.setenv("FINDIT_ALLOW_EPHEMERAL_DEV_SECRETS", "true")

    with pytest.raises(RuntimeError, match="must be false in production"):
        build_settings()


@pytest.mark.parametrize(
    ("name", "value", "message"),
    [
        ("FINDIT_COOKIE_SECURE", "false", "FINDIT_COOKIE_SECURE must be true"),
        ("FINDIT_COOKIE_DOMAIN", "https://example.org/app", "bare domain"),
        ("FINDIT_EXPOSE_DEBUG_TOKENS", "true", "FINDIT_EXPOSE_DEBUG_TOKENS must be false"),
        ("FINDIT_DATABASE_URL", "sqlite:///./prod.db", "cannot use SQLite in production"),
        ("FINDIT_CLAMAV_REQUIRED", "false", "FINDIT_CLAMAV_REQUIRED must be true"),
        ("FINDIT_CAPTCHA_PROVIDER", "dev", "cannot be 'dev' in production"),
        ("FINDIT_SMTP_STARTTLS", "false", "FINDIT_SMTP_STARTTLS must be true"),
        ("FINDIT_SMS_PROVIDER", "mock", "cannot be 'dev' or 'mock' in production"),
        ("FINDIT_SMS_PROVIDER", "dev", "cannot be 'dev' or 'mock' in production"),
    ],
)
def test_production_rejects_insecure_cookie_and_dev_captcha(
    monkeypatch: pytest.MonkeyPatch, name: str, value: str, message: str
) -> None:
    _set_production_secrets(monkeypatch)
    monkeypatch.setenv(name, value)

    with pytest.raises(RuntimeError, match=message):
        build_settings()


def test_production_allows_no_clamav_only_with_staging_flag_and_logs_warning(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    _set_production_secrets(monkeypatch)
    monkeypatch.setenv("FINDIT_CLAMAV_REQUIRED", "false")
    monkeypatch.setenv("FINDIT_ALLOW_STAGING_WITHOUT_CLAMAV", "true")
    monkeypatch.setenv("FINDIT_COOKIE_DOMAIN", ".example.org")

    with caplog.at_level("WARNING"):
        cfg = build_settings()

    assert cfg.clamav_required is False
    assert cfg.cookie_domain == ".example.org"
    assert any("FINDIT_ALLOW_STAGING_WITHOUT_CLAMAV" in rec.message for rec in caplog.records)


def test_s3_configuration_requires_bucket_and_paired_static_credentials(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("FINDIT_ENV", "test")
    monkeypatch.setenv("FINDIT_STORAGE_BACKEND", "s3")
    monkeypatch.delenv("FINDIT_S3_BUCKET", raising=False)
    monkeypatch.delenv("FINDIT_S3_ACCESS_KEY_ID", raising=False)
    monkeypatch.delenv("FINDIT_S3_SECRET_ACCESS_KEY", raising=False)
    with pytest.raises(RuntimeError, match="FINDIT_S3_BUCKET is required"):
        build_settings()

    monkeypatch.setenv("FINDIT_S3_BUCKET", "findit-private")
    monkeypatch.setenv("FINDIT_S3_ACCESS_KEY_ID", "access")
    with pytest.raises(RuntimeError, match="must be configured together"):
        build_settings()


def test_llm_is_disabled_until_private_text_can_be_safely_redacted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("FINDIT_ENV", "test")
    monkeypatch.setenv("FINDIT_LLM_PROVIDER", "gemini")

    with pytest.raises(RuntimeError, match="Only FINDIT_LLM_PROVIDER=none"):
        build_settings()


def test_smtp_email_adapter_sends_code_over_starttls(monkeypatch: pytest.MonkeyPatch) -> None:
    smtp_session = MagicMock()
    smtp_context = MagicMock()
    smtp_context.__enter__.return_value = smtp_session
    smtp_factory = Mock(return_value=smtp_context)
    monkeypatch.setattr("app.core.email.smtplib.SMTP", smtp_factory)
    sender = EmailSender(
        provider="smtp",
        sender="no-reply@example.com",
        smtp_host="smtp.example.test",
        smtp_username="smtp-user",
        smtp_password="smtp-password",
    )

    sender.send_verification_code("user@example.com", "123456")

    smtp_factory.assert_called_once_with("smtp.example.test", 587, timeout=10)
    smtp_session.starttls.assert_called_once()
    smtp_session.login.assert_called_once_with("smtp-user", "smtp-password")
    message = smtp_session.send_message.call_args.args[0]
    assert message["To"] == "user@example.com"
    assert "123456" in message.get_content()


def test_s3_storage_uses_credentials_and_never_falls_back_to_local(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_client = Mock()
    fake_boto3 = SimpleNamespace(client=Mock(return_value=fake_client))
    monkeypatch.setitem(sys.modules, "boto3", fake_boto3)
    local_dir = tmp_path / "local"
    storage = PrivateMediaStorage(
        backend="s3",
        local_dir=local_dir,
        signing_secret="s" * 32,
        s3_bucket="findit-private",
        s3_endpoint_url="https://s3.example.test",
        s3_access_key_id="access",
        s3_secret_access_key="secret",
    )

    key = storage.put_object("reports", "jpg", b"private image")

    fake_boto3.client.assert_called_once_with(
        "s3",
        endpoint_url="https://s3.example.test",
        region_name="ap-south-1",
        aws_access_key_id="access",
        aws_secret_access_key="secret",
    )
    fake_client.put_object.assert_called_once()
    assert not local_dir.exists()
    fake_client.get_object.return_value = {"Body": SimpleNamespace(read=lambda: b"private image")}
    assert storage.get_object(key) == b"private image"
    storage.delete_object(key)
    fake_client.delete_object.assert_called_once()
