from __future__ import annotations

import pyotp

from app.core.trust_safety import (
    evaluate_account_signals,
    evaluate_venue_reliability,
    list_safe_meeting_points,
)


def _register_and_login(client, email: str, name: str, role: str = "user") -> tuple[str, str]:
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


def test_fraud_signals_and_venue_reliability_are_advisory_only() -> None:
    signals = evaluate_account_signals(
        email="throwaway@mailinator.com",
        recent_claims_count=6,
        failed_claims_count=3,
        duplicate_reports_count=2,
    )
    codes = {s.code for s in signals}
    assert codes == {
        "disposable_email_domain",
        "high_claim_velocity",
        "repeated_failed_claims",
        "possible_duplicate_listings",
    }
    assert all(s.requires_human_review for s in signals)

    rel = evaluate_venue_reliability(
        handovers_completed=6, disputes_count=3, avg_response_hours=4.2
    )
    assert rel["human_review_recommended"] is True
    assert rel["dispute_rate"] == 0.333

    pts = list_safe_meeting_points("Bengaluru")
    assert len(pts) >= 4
    assert list_safe_meeting_points("UnknownCity") == []


def test_meeting_points_and_admin_trust_signals_never_auto_ban(app_ctx) -> None:
    _, client, container = app_ctx

    res = client.get("/api/v1/safety/meeting-points?city=Bengaluru")
    assert res.status_code == 200
    assert len(res.json()["meeting_points"]) >= 4
    assert len(res.json()["safety_tips"]) >= 3

    target_id, _ = _register_and_login(client, "suspicious@mailinator.com", "Test User")
    # Regular user cannot view admin trust signals
    assert client.get(f"/api/v1/admin/trust/signals/{target_id}").status_code == 403

    _register_and_login(client, "modadmin@example.test", "Mod Admin", role="admin")
    sig_res = client.get(f"/api/v1/admin/trust/signals/{target_id}")
    assert sig_res.status_code == 200
    body = sig_res.json()
    assert body["auto_ban_applied"] is False
    assert body["account_status"] == "active"
    assert any(s["code"] == "disposable_email_domain" for s in body["signals"])

    # Verify DB user status was NOT mutated to suspended/banned
    row = container.db.fetchone("SELECT status FROM users WHERE id = ?", (target_id,))
    assert row is not None and row["status"] == "active"
