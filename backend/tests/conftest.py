"""Shared pytest fixtures for FindIt backend tests."""

from __future__ import annotations

import io
import os
import sys
from pathlib import Path

import pyotp
import pytest
from fastapi.testclient import TestClient
from PIL import Image

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))


def pytest_sessionfinish(session, exitstatus) -> None:
    from app.main import app

    app.state.container.db.close()


# Configure test mode before importing the application module (which creates
# its ASGI app at import time) so collection never opens Redis or a dev DB.
os.environ.setdefault("FINDIT_ENV", "test")
os.environ.setdefault("FINDIT_DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("FINDIT_ALLOW_EPHEMERAL_DEV_SECRETS", "true")
os.environ.setdefault("FINDIT_REDIS_URL", "")
os.environ.setdefault("FINDIT_CELERY_BROKER_URL", "memory://")
os.environ.setdefault("FINDIT_CELERY_RESULT_BACKEND", "cache+memory://")
os.environ.setdefault("FINDIT_CAPTCHA_PROVIDER", "dev")
os.environ.setdefault("FINDIT_CLAMAV_REQUIRED", "false")
os.environ.setdefault("FINDIT_EMBEDDING_BACKEND", "deterministic")
os.environ.setdefault("FINDIT_LLM_PROVIDER", "none")


@pytest.fixture()
def app_ctx(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    from app.core.config import build_settings
    from app.main import create_app

    db_file = tmp_path / "test_findit.db"
    upload_dir = tmp_path / "private_uploads"
    monkeypatch.setenv("FINDIT_ENV", "test")
    monkeypatch.setenv("FINDIT_DATABASE_URL", f"sqlite:///{db_file.as_posix()}")
    monkeypatch.setenv("FINDIT_LOCAL_STORAGE_DIR", str(upload_dir))
    monkeypatch.setenv("FINDIT_ALLOW_EPHEMERAL_DEV_SECRETS", "true")
    monkeypatch.setenv("FINDIT_COOKIE_SECURE", "false")
    monkeypatch.setenv("FINDIT_CAPTCHA_PROVIDER", "dev")
    monkeypatch.setenv("FINDIT_EMBEDDING_BACKEND", "deterministic")
    monkeypatch.setenv("FINDIT_EXPOSE_DEBUG_TOKENS", "true")
    monkeypatch.setenv("FINDIT_REQUIRE_ADMIN_APPROVAL", "false")
    monkeypatch.setenv("FINDIT_SMS_PROVIDER", "mock")

    settings = build_settings()
    app = create_app(settings)
    client = TestClient(app)
    yield app, client, app.state.container
    app.state.container.db.close()


def register_and_login(
    client: TestClient,
    email: str,
    password: str = "StrongPass123!",
    full_name: str = "Test User",
    phone: str | None = "+919876543210",
    enable_mfa: bool = False,
) -> dict:
    signup_resp = client.post(
        "/api/v1/auth/signup",
        json={
            "email": email,
            "password": password,
            "full_name": full_name,
            "phone": phone,
            "dpdp_consent": True,
            "marketing_consent": False,
            "captcha_token": "valid-test-token",
        },
    )
    assert signup_resp.status_code == 201, signup_resp.text
    sdata = signup_resp.json()

    ver_resp = client.post(
        "/api/v1/auth/verify-email",
        json={"email": email, "otp_code": sdata["debug_email_otp"]},
    )
    assert ver_resp.status_code == 200, ver_resp.text

    login_resp = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
    )
    assert login_resp.status_code == 200, login_resp.text
    ldata = login_resp.json()
    headers = {"Authorization": f"Bearer {ldata['access_token']}"}
    totp_secret = None
    if enable_mfa:
        setup_resp = client.post("/api/v1/auth/mfa/setup", headers=headers)
        assert setup_resp.status_code == 200
        totp_secret = setup_resp.json()["secret"]
        code = pyotp.TOTP(totp_secret).now()
        en_resp = client.post("/api/v1/auth/mfa/enable", json={"code": code}, headers=headers)
        assert en_resp.status_code == 200
        ldata["access_token"] = en_resp.json()["access_token"]
        headers = {"Authorization": f"Bearer {ldata['access_token']}"}

    return {
        "user": ldata["user"],
        "access_token": ldata["access_token"],
        "csrf_token": ldata["csrf_token"],
        "headers": headers,
        "totp_secret": totp_secret,
    }


def make_sample_jpeg_with_exif(color: tuple[int, int, int] = (20, 20, 25)) -> bytes:
    img = Image.new("RGB", (180, 140), color=color)
    exif = Image.Exif()
    # Standard EXIF tags: Make (271), Model (272), GPSInfo-like string (270 ImageDescription)
    exif[271] = "Apple"
    exif[272] = "iPhone 15 Pro"
    exif[270] = "GPS 12.9716 N, 77.5946 E"
    buf = io.BytesIO()
    img.save(buf, format="JPEG", exif=exif.tobytes())
    return buf.getvalue()
