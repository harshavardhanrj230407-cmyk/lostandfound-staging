"""Targeted unit and API tests raising coverage above 85% across least-covered modules."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pyotp
import pytest

from app.core.captcha import CaptchaVerificationError, CaptchaVerifier
from app.core.moderation import TextModerator
from app.core.security import SlidingWindowRateLimiter
from app.services.audit import AuditService
from tests.conftest import register_and_login


def test_text_moderator_and_captcha_branches():
    # Blocked prohibited/scam patterns
    assert (
        TextModerator.moderate_public_report("Send bitcoin wallet ransom immediately").allowed
        is False
    )
    assert TextModerator.moderate_public_report("Clean description of black wallet").allowed is True
    flagged = TextModerator.moderate_public_report("Check https://example.com for details")
    assert flagged.flagged is True
    assert flagged.allowed is True

    # Sensitive number masking
    masked = TextModerator.mask_sensitive_numbers("ID 1234 5678 9012 and PAN ABCDE1234F")
    assert "1234 5678 9012" not in masked

    # Chat moderation
    assert (
        TextModerator.moderate_chat_message("Let's meet at security desk at 5 PM.").allowed is True
    )
    assert TextModerator.moderate_chat_message("Send bitcoin wallet ransom").allowed is False

    # Captcha dev mode
    cap = CaptchaVerifier(provider="dev", secret=None)
    cap.verify("valid-token", "127.0.0.1")
    with pytest.raises(CaptchaVerificationError):
        cap.verify("", "127.0.0.1")
    with pytest.raises(CaptchaVerificationError):
        cap.verify("invalid-bot", "127.0.0.1")

    # Unknown provider rejected
    bad_cap = CaptchaVerifier(provider="unsupported", secret="x")
    with pytest.raises(CaptchaVerificationError):
        bad_cap.verify("tok", "127.0.0.1")

    # In-memory rate limiter basics
    rl = SlidingWindowRateLimiter(redis_url=None)
    r1 = rl.check("k1", 2, 60)
    assert r1.allowed and r1.remaining == 1
    r2 = rl.check("k1", 2, 60)
    assert r2.allowed and r2.remaining == 0
    r3 = rl.check("k1", 2, 60)
    assert not r3.allowed and r3.retry_after_seconds >= 1


def test_profile_update_flags_matches_and_mfa_disable(app_ctx):
    _, client, container = app_ctx
    u = register_and_login(client, "prof@example.com", enable_mfa=True)
    headers = u["headers"]

    # GET /auth/me
    me = client.get("/api/v1/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["email"] == "prof@example.com"

    # PATCH /profile
    upd = client.patch(
        "/api/v1/profile",
        headers=headers,
        json={
            "full_name": "Updated Name",
            "phone": "+919988776655",
            "address": "KSIT Hostel Block A",
            "marketing_consent": True,
        },
    )
    assert upd.status_code == 200
    assert upd.json()["full_name"] == "Updated Name"
    assert upd.json()["address"] == "KSIT Hostel Block A"
    assert upd.json()["marketing_consent"] is True

    # GET /profile
    prof = client.get("/api/v1/profile", headers=headers)
    assert prof.status_code == 200

    # Clear phone/address
    clr = client.patch(
        "/api/v1/profile",
        headers=headers,
        json={"phone": "", "address": ""},
    )
    assert clr.status_code == 200
    assert clr.json()["phone"] is None

    # Create lost & found reports + list mine + edit + rerun matches
    now = datetime.now(UTC)
    lost_id = client.post(
        "/api/v1/reports/lost",
        headers=headers,
        json={
            "category": "wallet",
            "title": "Blue wallet",
            "description": "Blue leather wallet lost near library",
            "lost_at": (now - timedelta(hours=2)).isoformat(),
            "latitude": 12.9050,
            "longitude": 77.5619,
            "approx_area_name": "Library",
            "private_proof": {"bag_contents": "Metro card"},
            "captcha_token": "valid-token",
        },
    ).json()["id"]
    found_id = client.post(
        "/api/v1/reports/found",
        headers=headers,
        json={
            "category": "wallet",
            "description": "Found blue leather wallet near library",
            "color": "Blue",
            "found_at": now.isoformat(),
            "latitude": 12.9050,
            "longitude": 77.5619,
            "approx_area_name": "Library",
            "held_at_type": "security_desk",
            "inspection_notes": "Metro card inside",
            "captcha_token": "valid-token",
        },
    ).json()["id"]

    mine = client.get("/api/v1/reports/mine", headers=headers)
    assert mine.status_code == 200
    assert len(mine.json()["lost_reports"]) == 1
    assert len(mine.json()["found_reports"]) == 1

    f_detail = client.get(f"/api/v1/reports/found/{found_id}", headers=headers)
    assert f_detail.status_code == 200
    assert f_detail.json()["inspection_notes"] == "Metro card inside"

    assert (
        client.patch(
            f"/api/v1/reports/lost/{lost_id}",
            headers=headers,
            json={
                "title": "Navy blue wallet",
                "private_proof": {"bag_contents": "Metro card & ID"},
            },
        ).status_code
        == 200
    )
    assert (
        client.patch(
            f"/api/v1/reports/found/{found_id}",
            headers=headers,
            json={"color": "Navy"},
        ).status_code
        == 200
    )

    assert client.post("/api/v1/matches/rerun", headers=headers).status_code == 403
    assert client.get("/api/v1/chats/mine", headers=headers).status_code == 200

    # User creates a flag
    flag = client.post(
        "/api/v1/flags",
        headers=headers,
        json={
            "target_type": "found_report",
            "target_id": found_id,
            "reason": "Suspicious duplicate",
        },
    )
    assert flag.status_code == 201

    # Admin match override & invalid errors
    admin = register_and_login(client, "cov.admin@example.com", enable_mfa=True)
    container.db.execute("UPDATE users SET role = 'admin' WHERE id = ?", (admin["user"]["id"],))
    admin_tok = client.post(
        "/api/v1/auth/login",
        json={
            "email": "cov.admin@example.com",
            "password": "StrongPass123!",
            "totp_code": pyotp.TOTP(admin["totp_secret"]).now(),
        },
    ).json()["access_token"]
    admin_headers = {"Authorization": f"Bearer {admin_tok}"}
    assert client.post("/api/v1/matches/rerun", headers=admin_headers).status_code == 200

    assert (
        client.post(
            "/api/v1/admin/matches/nonexistent/override",
            headers=admin_headers,
            json={"action": "manual_confirmed", "reason": "Test override"},
        ).status_code
        == 404
    )
    matches = client.get("/api/v1/matches/mine", headers=headers).json()["matches"]
    if matches:
        mid = matches[0]["match_id"]
        assert (
            client.post(
                f"/api/v1/admin/matches/{mid}/override",
                headers=admin_headers,
                json={"action": "manual_confirmed", "reason": "Confirmed by admin"},
            ).status_code
            == 200
        )

    # Admin cannot disable own MFA
    assert (
        client.post(
            "/api/v1/auth/mfa/disable",
            headers=admin_headers,
            json={"code": pyotp.TOTP(admin["totp_secret"]).now()},
        ).status_code
        == 403
    )

    # Regular user can disable MFA
    assert (
        client.post(
            "/api/v1/auth/mfa/disable",
            headers=headers,
            json={"code": pyotp.TOTP(u["totp_secret"]).now()},
        ).status_code
        == 200
    )

    # Missing resources return 404
    assert client.get("/api/v1/reports/lost/missing-id", headers=headers).status_code == 404
    assert client.get("/api/v1/reports/found/missing-id", headers=headers).status_code == 404
    assert client.get("/api/v1/claims/missing-id", headers=headers).status_code == 404

    # Audit service chain verification
    audit = AuditService(container.db)
    ok, count = audit.verify_chain()
    assert ok and count > 0
