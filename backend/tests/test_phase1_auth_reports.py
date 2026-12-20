"""Phase 1 tests: Authentication, MFA, CSRF, Reports, EXIF Stripping, Encryption, IDOR, Audit Logs."""

from __future__ import annotations

import io
import sqlite3
from datetime import UTC, datetime, timedelta

import pyotp
import pytest
from PIL import Image

from app.core.email import EmailDeliveryError
from tests.conftest import make_sample_jpeg_with_exif, register_and_login


def test_signup_argon2_email_otp_and_login(app_ctx):
    _, client, container = app_ctx
    # Reject invalid CAPTCHA
    bad_cap = client.post(
        "/api/v1/auth/signup",
        json={
            "email": "alice@example.com",
            "password": "StrongPassword123",
            "full_name": "Alice",
            "dpdp_consent": True,
            "captcha_token": "invalid-bot",
        },
    )
    assert bad_cap.status_code == 400

    # Reject missing DPDP consent
    no_consent = client.post(
        "/api/v1/auth/signup",
        json={
            "email": "alice@example.com",
            "password": "StrongPassword123",
            "full_name": "Alice",
            "dpdp_consent": False,
            "captcha_token": "valid-token",
        },
    )
    assert no_consent.status_code == 422

    # Valid signup
    r = client.post(
        "/api/v1/auth/signup",
        json={
            "email": "Alice@Example.com",
            "password": "StrongPassword123",
            "full_name": "Alice Sharma",
            "phone": "+919900112233",
            "dpdp_consent": True,
            "captcha_token": "valid-token",
        },
    )
    assert r.status_code == 201
    data = r.json()
    assert data["email"] == "alice@example.com"

    # Verify Argon2id hash and encrypted phone in DB (plaintext phone never stored)
    row = container.db.fetchone("SELECT * FROM users WHERE id = ?", (data["user_id"],))
    assert row["password_hash"].startswith("$argon2id$")
    assert row["phone_ciphertext"] is not None
    assert b"9900112233" not in bytes(row["phone_ciphertext"])

    # Cannot login before email verification
    pre_login = client.post(
        "/api/v1/auth/login",
        json={"email": "alice@example.com", "password": "StrongPassword123"},
    )
    assert pre_login.status_code == 403

    # Verify email OTP
    ver = client.post(
        "/api/v1/auth/verify-email",
        json={"email": "alice@example.com", "otp_code": data["debug_email_otp"]},
    )
    assert ver.status_code == 200

    login_ok = client.post(
        "/api/v1/auth/login",
        json={"email": "alice@example.com", "password": "StrongPassword123"},
    )
    assert login_ok.status_code == 200
    assert "findit_access" in login_ok.cookies
    assert "findit_refresh" in login_ok.cookies
    set_cookies = login_ok.headers.get_list("set-cookie")
    access_cookie = next(cookie for cookie in set_cookies if cookie.startswith("findit_access="))
    assert "HttpOnly" in access_cookie
    assert "SameSite=strict" in access_cookie


def test_email_delivery_failure_is_explicit_and_does_not_create_account(app_ctx, monkeypatch):
    _, client, container = app_ctx

    def fail_delivery(_recipient: str, _code: str) -> None:
        raise EmailDeliveryError("provider unavailable")

    monkeypatch.setattr(container.email, "send_verification_code", fail_delivery)
    response = client.post(
        "/api/v1/auth/signup",
        json={
            "email": "delivery@example.com",
            "password": "StrongPassword123",
            "full_name": "Email Delivery",
            "dpdp_consent": True,
            "captcha_token": "valid-token",
        },
    )

    assert response.status_code == 503
    assert (
        container.db.fetchone("SELECT id FROM users WHERE email = ?", ("delivery@example.com",))
        is None
    )


def test_invalid_access_token_is_rejected_as_unauthorized(app_ctx):
    _, client, _ = app_ctx
    response = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": "Bearer not-a-valid-jwt"},
    )
    assert response.status_code == 401


def test_account_lockout_exponential_backoff_and_mfa(app_ctx):
    _, client, _container = app_ctx
    session = register_and_login(client, "bob@example.com", enable_mfa=True)

    # Login without MFA code fails with X-MFA-Required
    no_mfa = client.post(
        "/api/v1/auth/login",
        json={"email": "bob@example.com", "password": "StrongPass123!"},
    )
    assert no_mfa.status_code == 401
    assert no_mfa.headers.get("X-MFA-Required") == "true"

    # Login with valid TOTP succeeds
    code = pyotp.TOTP(session["totp_secret"]).now()
    with_mfa = client.post(
        "/api/v1/auth/login",
        json={"email": "bob@example.com", "password": "StrongPass123!", "totp_code": code},
    )
    assert with_mfa.status_code == 200

    # 5 consecutive wrong passwords trigger exponential lockout (423 Locked)
    for _ in range(5):
        resp = client.post(
            "/api/v1/auth/login",
            json={"email": "bob@example.com", "password": "WrongPassword999"},
        )
        assert resp.status_code == 401

    locked_resp = client.post(
        "/api/v1/auth/login",
        json={"email": "bob@example.com", "password": "StrongPass123!", "totp_code": code},
    )
    assert locked_resp.status_code == 423
    assert int(locked_resp.headers["Retry-After"]) >= 50


def test_refresh_token_rotation_reuse_detection_and_csrf(app_ctx):
    _, client, _container = app_ctx
    register_and_login(client, "carol@example.com")

    # Cookie-authenticated POST without X-CSRF-Token must be blocked (403)
    no_csrf = client.post(
        "/api/v1/reports/lost",
        json={
            "category": "wallet",
            "title": "Black leather wallet",
            "description": "Black bifold leather wallet lost near MG Road metro station",
            "lost_at": datetime.now(UTC).isoformat(),
            "latitude": 12.9756,
            "longitude": 77.6066,
            "approx_area_name": "MG Road",
            "private_proof": {"bag_contents": "Metro card"},
            "captcha_token": "valid-token",
        },
    )
    assert no_csrf.status_code == 403

    old_refresh = client.cookies.get("findit_refresh")
    old_csrf = client.cookies.get("findit_csrf")
    assert old_refresh and old_csrf

    # Valid refresh rotates token
    ref1 = client.post("/api/v1/auth/refresh", headers={"X-CSRF-Token": old_csrf})
    assert ref1.status_code == 200
    new_refresh = client.cookies.get("findit_refresh")
    assert new_refresh and new_refresh != old_refresh

    # Replay of already-rotated old refresh token triggers family revocation
    client.cookies.clear()
    csrf_token = ref1.json()["csrf_token"]
    client.cookies.set("findit_refresh", old_refresh)
    client.cookies.set("findit_csrf", csrf_token)
    replay = client.post(
        "/api/v1/auth/refresh",
        headers={"X-CSRF-Token": csrf_token},
    )
    assert replay.status_code == 401

    # Even the previously valid rotated token is now revoked as part of the compromised family
    client.cookies.set("findit_refresh", new_refresh)
    client.cookies.set("findit_csrf", csrf_token)
    after_revocation = client.post(
        "/api/v1/auth/refresh",
        headers={"X-CSRF-Token": csrf_token},
    )
    assert after_revocation.status_code == 401


def test_logout_revokes_access_and_refresh_tokens(app_ctx):
    _, client, _ = app_ctx
    session = register_and_login(client, "logout@example.com")
    old_refresh = client.cookies.get("findit_refresh")
    csrf = client.cookies.get("findit_csrf")
    assert old_refresh and csrf

    response = client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf})
    assert response.status_code == 200
    assert response.json()["logged_out"] is True
    assert client.get("/api/v1/auth/me", headers=session["headers"]).status_code == 401

    client.cookies.set("findit_refresh", old_refresh)
    client.cookies.set("findit_csrf", csrf)
    replay = client.post("/api/v1/auth/refresh", headers={"X-CSRF-Token": csrf})
    assert replay.status_code == 401


def test_lost_found_reports_encryption_exif_masking_malware_and_idor(app_ctx):
    _, client, container = app_ctx
    alice = register_and_login(client, "alice.owner@example.com")
    bob = register_and_login(client, "bob.other@example.com")

    lost_time = (datetime.now(UTC) - timedelta(hours=4)).isoformat()
    found_time = (datetime.now(UTC) - timedelta(hours=1)).isoformat()

    # Alice creates lost report with sensitive private proof & exact address
    lost_resp = client.post(
        "/api/v1/reports/lost",
        headers=alice["headers"],
        json={
            "category": "phone",
            "title": "Black iPhone 15 Pro",
            "description": "Lost my black iPhone 15 Pro in a matte case near Church Street.",
            "brand": "Apple",
            "color": "Black",
            "size": "6.1 inch",
            "distinguishing_marks": "Small chip on bottom-left corner",
            "lost_at": lost_time,
            "latitude": 12.9750,
            "longitude": 77.6040,
            "search_radius_km": 10.0,
            "approx_area_name": "Church Street",
            "exact_address": "House 42, Rest House Crescent, Bengaluru",
            "private_proof": {
                "wallpaper": "Golden retriever puppy on blue blanket",
                "serial_last4": "9F2K",
                "scratches": "Scratch near USB-C port",
                "custom_facts": ["Has yellow UPI sticker inside case"],
            },
            "reward_amount": 2000,
            "contact_preference": "in_app_only",
            "captcha_token": "valid-token",
        },
    )
    assert lost_resp.status_code == 201, lost_resp.text
    lost_id = lost_resp.json()["id"]

    # Confirm private_proof and exact_address are encrypted at rest in DB
    proof_row = container.db.fetchone(
        "SELECT * FROM private_proofs WHERE lost_report_id = ?", (lost_id,)
    )
    assert proof_row is not None
    assert b"Golden retriever" not in bytes(proof_row["ciphertext"])
    assert b"9F2K" not in bytes(proof_row["ciphertext"])
    lost_row = container.db.fetchone("SELECT * FROM lost_reports WHERE id = ?", (lost_id,))
    assert b"House 42" not in bytes(lost_row["exact_address_ciphertext"])

    # Bob creates a found report
    found_resp = client.post(
        "/api/v1/reports/found",
        headers=bob["headers"],
        json={
            "category": "phone",
            "description": "Found a black smartphone inside a matte protective case near MG Road metro.",
            "color": "Black",
            "brand": "Apple",
            "distinguishing_marks": "Small chip near bottom corner",
            "found_at": found_time,
            "latitude": 12.9756,
            "longitude": 77.6066,
            "approx_area_name": "MG Road",
            "held_at_type": "security_desk",
            "held_at_details": "MG Road Metro East Entrance Security Counter #2",
            "inspection_notes": "Lock screen shows a puppy photo; yellow sticker inside cover",
            "captcha_token": "valid-token",
        },
    )
    assert found_resp.status_code == 201, found_resp.text
    found_resp.json()["id"]
    assert "MG Road" in found_resp.json()["public_summary"]

    # Public listings NEVER leak private proof, exact address, inspection notes, or user_id
    pub_found = client.get("/api/v1/reports/found/public").json()["items"]
    assert len(pub_found) == 1
    serialized = str(pub_found[0])
    assert "Security Counter" not in serialized
    assert "puppy" not in serialized
    assert "user_id" not in pub_found[0]

    # IDOR tests: Bob cannot read Alice's lost report detail or edit it
    assert client.get(f"/api/v1/reports/lost/{lost_id}", headers=bob["headers"]).status_code == 403
    assert (
        client.patch(
            f"/api/v1/reports/lost/{lost_id}",
            headers=bob["headers"],
            json={"title": "Hijacked title"},
        ).status_code
        == 403
    )

    # Alice can read her own lost report including decrypted private proof
    alice_detail = client.get(f"/api/v1/reports/lost/{lost_id}", headers=alice["headers"])
    assert alice_detail.status_code == 200
    assert alice_detail.json()["private_proof"]["serial_last4"] == "9F2K"

    # Upload JPEG with EXIF/GPS -> verify EXIF is completely stripped in stored file
    raw_exif_jpg = make_sample_jpeg_with_exif()
    up_resp = client.post(
        f"/api/v1/reports/lost/{lost_id}/images",
        headers=alice["headers"],
        files={"file": ("phone.jpg", raw_exif_jpg, "image/jpeg")},
    )
    assert up_resp.status_code == 201, up_resp.text
    up_data = up_resp.json()
    assert up_data["exif_stripped"] is True

    signed_url = up_data["signed_url"]
    img_fetch = client.get(signed_url, headers=alice["headers"])
    assert img_fetch.status_code == 200
    with Image.open(io.BytesIO(img_fetch.content)) as cleaned:
        assert len(cleaned.getexif()) == 0

    # Bob cannot use Alice's signed media URL (bound to viewer_user_id + object auth)
    assert client.get(signed_url, headers=bob["headers"]).status_code == 403

    # Reject spoofed executable disguised as JPEG
    fake_exe = client.post(
        f"/api/v1/reports/lost/{lost_id}/images",
        headers=alice["headers"],
        files={"file": ("evil.jpg", b"MZ\x90\x00notanimage", "image/jpeg")},
    )
    assert fake_exe.status_code == 400

    wrong_type = client.post(
        f"/api/v1/reports/lost/{lost_id}/images",
        headers=alice["headers"],
        files={"file": ("notes.txt", b"plain text is not an image", "text/plain")},
    )
    assert wrong_type.status_code == 400

    oversized = client.post(
        f"/api/v1/reports/lost/{lost_id}/images",
        headers=alice["headers"],
        files={"file": ("oversized.jpg", b"\xff\xd8\xff" + b"x" * (5 * 1024 * 1024), "image/jpeg")},
    )
    assert oversized.status_code == 400

    for image_number in range(4):
        extra_image = client.post(
            f"/api/v1/reports/lost/{lost_id}/images",
            headers=alice["headers"],
            files={"file": (f"extra-{image_number}.jpg", raw_exif_jpg, "image/jpeg")},
        )
        assert extra_image.status_code == 201
    sixth_image = client.post(
        f"/api/v1/reports/lost/{lost_id}/images",
        headers=alice["headers"],
        files={"file": ("sixth.jpg", raw_exif_jpg, "image/jpeg")},
    )
    assert sixth_image.status_code == 400

    # Document category auto-applies blur mask and warning
    doc_lost = client.post(
        "/api/v1/reports/lost",
        headers=alice["headers"],
        json={
            "category": "documents",
            "title": "Lost PAN Card",
            "description": "Lost my PAN card near Indiranagar 100ft road",
            "lost_at": lost_time,
            "latitude": 12.9784,
            "longitude": 77.6408,
            "approx_area_name": "Indiranagar",
            "private_proof": {"serial_last4": "123K"},
            "captcha_token": "valid-token",
        },
    ).json()["id"]
    doc_img = client.post(
        f"/api/v1/reports/lost/{doc_lost}/images",
        headers=alice["headers"],
        files={"file": ("doc.jpg", raw_exif_jpg, "image/jpeg")},
    )
    assert doc_img.status_code == 201
    assert doc_img.json()["document_masked"] is True
    assert "Never upload unmasked" in doc_img.json()["warning"]

    # Audit log is append-only and hash-chain verifies
    ok, count = container.audit.verify_chain()
    assert ok and count >= 4
    with pytest.raises(sqlite3.DatabaseError):
        container.db.execute("DELETE FROM audit_logs")
    with pytest.raises(sqlite3.DatabaseError):
        container.db.execute("UPDATE audit_logs SET action = 'tampered'")


def test_audit_log_omits_contact_details_and_request_identifiers(app_ctx):
    _, _, container = app_ctx
    entry_id = container.audit.log(
        action="test.redaction",
        resource_type="user",
        resource_id="resource-id",
        ip_address="203.0.113.8",
        user_agent="private-user-agent",
        metadata={"email": "person@example.com", "phone": "+15551234567", "reason": "home address"},
    )

    row = container.db.fetchone("SELECT * FROM audit_logs WHERE id = ?", (entry_id,))
    assert row["ip_address"] is None
    assert row["user_agent"] is None
    assert row["metadata_json"] == "{}"
    assert "person@example.com" not in row["metadata_json"]
    assert "+15551234567" not in row["metadata_json"]
