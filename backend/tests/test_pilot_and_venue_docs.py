from __future__ import annotations

import pyotp


def _signup_and_login(client, email: str, name: str, role: str = "user") -> tuple[str, str]:
    signup = client.post(
        "/api/v1/auth/signup",
        json={
            "email": email,
            "full_name": name,
            "password": "StrongPassword!2026",
            "dpdp_consent": True,
            "captcha_token": "dev-valid-token",
        },
    )
    assert signup.status_code == 201
    uid = signup.json()["user_id"]
    otp = signup.json()["debug_email_otp"]
    client.post("/api/v1/auth/verify-email", json={"email": email, "otp_code": otp})

    container = client.app.state.container
    totp_secret = None
    if role == "admin":
        totp_secret = pyotp.random_base32(length=32)
        enc = container.crypto.encrypt_column_text(totp_secret, aad=f"users:totp:{uid}")
        container.db.execute(
            "UPDATE users SET role = 'admin', totp_enabled = 1, "
            "totp_secret_ciphertext = ?, totp_secret_iv = ?, totp_secret_tag = ? WHERE id = ?",
            (enc.ciphertext, enc.iv, enc.auth_tag, uid),
        )
    payload = {"email": email, "password": "StrongPassword!2026"}
    if totp_secret:
        payload["totp_code"] = pyotp.TOTP(totp_secret).now()
    login = client.post("/api/v1/auth/login", json=payload)
    assert login.status_code == 200
    return uid, client.cookies.get("findit_csrf", "")


def test_pilot_metrics_separates_demo_and_pilot_and_exports_csv(app_ctx, monkeypatch) -> None:
    _, client, container = app_ctx

    # Anonymous survey is disabled by default (404)
    monkeypatch.delenv("FINDIT_ENABLE_ANONYMOUS_SURVEY", raising=False)
    assert (
        client.post(
            "/api/v1/survey/anonymous",
            json={
                "age_band": "18-24",
                "primary_role": "Student",
                "city": "Bengaluru",
                "lost_item_recently": "Yes",
                "would_use_findit": "Probably yes",
                "trust_strangers": 3,
            },
        ).status_code
        == 404
    )

    # Enabled anonymous survey accepts submission (201)
    monkeypatch.setenv("FINDIT_ENABLE_ANONYMOUS_SURVEY", "true")
    assert (
        client.post(
            "/api/v1/survey/anonymous",
            json={
                "age_band": "25-34",
                "primary_role": "Commuter",
                "city": "Bengaluru",
                "lost_item_recently": "Yes",
                "would_use_findit": "Definitely yes",
                "trust_strangers": 2,
            },
        ).status_code
        == 201
    )

    demo_id, _ = _signup_and_login(client, "demouser@example.test", "Demo User")
    real_id, real_csrf = _signup_and_login(client, "realpilot@bengaluru.invalid", "Pilot User")

    # Regular user cannot access admin pilot metrics
    assert client.get("/api/v1/admin/pilot/metrics").status_code == 403

    # Feedback works for signed-in user with CSRF
    fb = client.post(
        "/api/v1/feedback",
        headers={"X-CSRF-Token": real_csrf},
        json={"rating": 5, "category": "handover", "comment": "Smooth process."},
    )
    assert fb.status_code == 201

    now = "2026-12-20T09:00:00+00:00"
    container.db.execute(
        """
        INSERT INTO lost_reports (
            id, user_id, category, title, description, color, lost_at,
            latitude, longitude, approx_area_name, status, created_at, updated_at
        ) VALUES ('demo-l1', ?, 'wallet', 'Demo wallet', 'Demo lost wallet', 'Black', ?, 12.92, 77.59, 'Jayanagar', 'open', ?, ?)
        """,
        (demo_id, now, now, now),
    )
    container.db.execute(
        """
        INSERT INTO lost_reports (
            id, user_id, category, title, description, color, lost_at,
            latitude, longitude, approx_area_name, status, created_at, updated_at
        ) VALUES ('pilot-l1', ?, 'wallet', 'Pilot wallet', 'Real pilot lost wallet', 'Brown', ?, 12.93, 77.62, 'Koramangala', 'open', ?, ?)
        """,
        (real_id, now, now, now),
    )

    _signup_and_login(client, "pilotadmin@example.test", "Pilot Admin", role="admin")
    m = client.get("/api/v1/admin/pilot/metrics")
    assert m.status_code == 200
    data = m.json()
    assert data["demo_seed"]["lost_reports"] == 1
    assert data["pilot_real"]["lost_reports"] == 1

    csv_res = client.get("/api/v1/admin/pilot/metrics.csv")
    assert csv_res.status_code == 200
    assert "text/csv" in csv_res.headers.get("content-type", "")
    assert "pilot_real" in csv_res.text and "demo_seed" in csv_res.text
