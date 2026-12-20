"""Phase 4 tests: Admin RBAC + MFA enforcement, moderation, analytics, DPDP export/delete, 90-day retention, rate limits, security headers."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pyotp

from app.db.database import DatabaseUnavailable
from tests.conftest import make_sample_jpeg_with_exif, register_and_login


def test_admin_rbac_mfa_moderation_merge_suspend_and_analytics(app_ctx):
    _, client, container = app_ctx
    regular = register_and_login(client, "user1@example.com")
    admin_session = register_and_login(client, "admin@example.com", enable_mfa=False)

    # Regular user cannot access admin routes (403)
    assert client.get("/api/v1/admin/moderation", headers=regular["headers"]).status_code == 403
    assert client.get("/api/v1/admin/analytics", headers=regular["headers"]).status_code == 403

    # Promote admin@example.com to admin in DB, but session does NOT yet have MFA verified
    container.db.execute(
        "UPDATE users SET role = 'admin' WHERE id = ?", (admin_session["user"]["id"],)
    )
    fresh_no_mfa_login = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@example.com", "password": "StrongPass123!"},
    ).json()
    no_mfa_headers = {"Authorization": f"Bearer {fresh_no_mfa_login['access_token']}"}
    assert fresh_no_mfa_login["requires_mfa_enrollment"] is True
    assert client.get("/api/v1/admin/analytics", headers=no_mfa_headers).status_code == 403

    # Enable TOTP MFA on admin account -> now admin endpoints succeed
    setup = client.post("/api/v1/auth/mfa/setup", headers=no_mfa_headers).json()
    code = pyotp.TOTP(setup["secret"]).now()
    enabled = client.post(
        "/api/v1/auth/mfa/enable", json={"code": code}, headers=no_mfa_headers
    ).json()
    admin_headers = {"Authorization": f"Bearer {enabled['access_token']}"}

    # Regular user creates two duplicate lost reports & flags one
    now = datetime.now(UTC)
    r1 = client.post(
        "/api/v1/reports/lost",
        headers=regular["headers"],
        json={
            "category": "wallet",
            "title": "Brown wallet",
            "description": "Brown leather wallet lost near Koramangala 4th block",
            "lost_at": (now - timedelta(hours=2)).isoformat(),
            "latitude": 12.9352,
            "longitude": 77.6245,
            "approx_area_name": "Koramangala",
            "private_proof": {"bag_contents": "Metro card"},
            "captcha_token": "valid-token",
        },
    ).json()["id"]
    r2 = client.post(
        "/api/v1/reports/lost",
        headers=regular["headers"],
        json={
            "category": "wallet",
            "title": "Brown wallet",
            "description": "Brown leather wallet lost near Koramangala 4th block",
            "lost_at": (now - timedelta(hours=2)).isoformat(),
            "latitude": 12.9352,
            "longitude": 77.6245,
            "approx_area_name": "Koramangala",
            "private_proof": {"bag_contents": "Metro card"},
            "captcha_token": "valid-token",
        },
    ).json()["id"]

    # Moderation queue contains auto-flagged duplicate
    queue = client.get("/api/v1/admin/moderation", headers=admin_headers).json()
    assert len(queue["flags"]) >= 1
    flag_id = queue["flags"][0]["id"]
    assert (
        client.post(
            f"/api/v1/admin/flags/{flag_id}/resolve",
            headers=admin_headers,
            json={"status": "resolved_action", "resolution_note": "Merged duplicate report"},
        ).status_code
        == 200
    )

    # Merge duplicate report
    merge = client.post(
        "/api/v1/admin/reports/merge",
        headers=admin_headers,
        json={
            "report_type": "lost",
            "primary_id": r1,
            "duplicate_id": r2,
            "reason": "Exact duplicate",
        },
    )
    assert merge.status_code == 200

    # Suspend regular user -> their tokens immediately fail subsequent auth
    susp = client.post(
        f"/api/v1/admin/users/{regular['user']['id']}/status",
        headers=admin_headers,
        json={"status": "suspended", "reason": "Spam reports"},
    )
    assert susp.status_code == 200
    assert client.get("/api/v1/reports/mine", headers=regular["headers"]).status_code == 401

    # Audit logs verify cryptographic chain & analytics return category breakdown
    audit = client.get("/api/v1/admin/audit-logs", headers=admin_headers).json()
    assert audit["chain_valid"] is True
    analytics = client.get("/api/v1/admin/analytics", headers=admin_headers).json()
    assert analytics["total_lost_reports"] == 2
    assert analytics["lost_by_category"]["wallet"] == 2


def test_dpdp_export_account_deletion_retention_purge_rate_limits_and_headers(app_ctx):
    _, client, container = app_ctx
    u = register_and_login(client, "dpdp@example.com")
    admin = register_and_login(client, "dpdp.admin@example.com", enable_mfa=True)
    container.db.execute("UPDATE users SET role = 'admin' WHERE id = ?", (admin["user"]["id"],))
    admin_tok = client.post(
        "/api/v1/auth/login",
        json={
            "email": "dpdp.admin@example.com",
            "password": "StrongPass123!",
            "totp_code": pyotp.TOTP(admin["totp_secret"]).now(),
        },
    ).json()["access_token"]
    admin_headers = {"Authorization": f"Bearer {admin_tok}"}

    # Security headers present on responses
    h_resp = client.get("/health")
    assert h_resp.headers["X-Content-Type-Options"] == "nosniff"
    assert h_resp.headers["X-Frame-Options"] == "DENY"
    assert "Strict-Transport-Security" in h_resp.headers
    assert "Content-Security-Policy" in h_resp.headers
    ready = client.get("/ready", headers={"X-Request-ID": "safe-request-id"})
    assert ready.status_code == 200
    assert ready.headers["X-Request-ID"] == "safe-request-id"

    # Create report + image, export DPDP JSON, then delete account
    now = datetime.now(UTC)
    lost_id = client.post(
        "/api/v1/reports/lost",
        headers=u["headers"],
        json={
            "category": "keys",
            "title": "Car keys",
            "description": "Silver Honda key fob lost in HSR Layout sector 2",
            "lost_at": (now - timedelta(hours=1)).isoformat(),
            "latitude": 12.9121,
            "longitude": 77.6446,
            "approx_area_name": "HSR Layout",
            "private_proof": {"engraved_text": "HSR-22"},
            "captcha_token": "valid-token",
        },
    ).json()["id"]
    img_res = client.post(
        f"/api/v1/reports/lost/{lost_id}/images",
        headers=u["headers"],
        files={"file": ("keys.jpg", make_sample_jpeg_with_exif(), "image/jpeg")},
    )
    assert img_res.status_code == 201

    export = client.get("/api/v1/profile/export", headers=u["headers"])
    assert export.status_code == 200
    assert export.json()["profile"]["email"] == "dpdp@example.com"
    assert len(export.json()["lost_reports"]) == 1

    # Account deletion erases PII, reports, and stored media
    delete_resp = client.delete("/api/v1/profile", headers=u["headers"])
    assert delete_resp.status_code == 200
    assert client.get("/api/v1/profile", headers=u["headers"]).status_code == 401
    assert container.db.fetchone("SELECT id FROM lost_reports WHERE id = ?", (lost_id,)) is None

    # Test 90-day retention purge on expired closed reports
    u2 = register_and_login(client, "retain@example.com")
    old_lost = client.post(
        "/api/v1/reports/lost",
        headers=u2["headers"],
        json={
            "category": "other",
            "title": "Old closed item",
            "description": "Umbrella lost and returned 95 days ago",
            "lost_at": (now - timedelta(days=95)).isoformat(),
            "latitude": 12.9716,
            "longitude": 77.5946,
            "approx_area_name": "MG Road",
            "private_proof": {"custom_facts": ["Wood handle"]},
            "captcha_token": "valid-token",
        },
    ).json()["id"]
    past_expiry = (now - timedelta(days=1)).isoformat()
    container.db.execute(
        "UPDATE lost_reports SET status = 'returned_closed', retention_expires_at = ? WHERE id = ?",
        (past_expiry, old_lost),
    )
    purge = client.post("/api/v1/admin/retention/purge", headers=admin_headers)
    assert purge.status_code == 200
    assert purge.json()["purged_lost_reports"] == 1
    assert container.db.fetchone("SELECT id FROM lost_reports WHERE id = ?", (old_lost,)) is None

    # Rate limit enforcement check on /auth/signup (10/min per IP)
    container.rate_limiter.reset()
    statuses = []
    for i in range(12):
        r = client.post(
            "/api/v1/auth/signup",
            json={
                "email": f"rl{i}@example.com",
                "password": "StrongPassword123",
                "full_name": "RL User",
                "dpdp_consent": True,
                "captcha_token": "valid-token",
            },
        )
        statuses.append(r.status_code)
    assert 429 in statuses


def test_untrusted_forwarded_for_cannot_bypass_ip_rate_limit(app_ctx):
    _, client, _ = app_ctx
    for index in range(60):
        response = client.get(
            "/api/v1/auth/csrf",
            headers={"X-Forwarded-For": f"198.51.100.{index + 1}"},
        )
        assert response.status_code == 200

    limited = client.get(
        "/api/v1/auth/csrf",
        headers={"X-Forwarded-For": "203.0.113.99"},
    )
    assert limited.status_code == 429


def test_readiness_returns_service_unavailable_when_database_fails(app_ctx, monkeypatch):
    _, client, container = app_ctx

    def fail_connection():
        raise DatabaseUnavailable("database unavailable")

    monkeypatch.setattr(container.db, "check_connection", fail_connection)
    response = client.get("/ready")

    assert response.status_code == 503
    assert response.json()["detail"] == "Database is unavailable."
