from __future__ import annotations

import pyotp

from app.core.geo import fuzz_coordinates, haversine_km


def _register_and_login(client, email: str, name: str, role: str = "user") -> dict[str, str]:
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
    assert signup.status_code == 201, signup.text
    uid = signup.json()["user_id"]
    otp = signup.json()["debug_email_otp"]

    ver = client.post("/api/v1/auth/verify-email", json={"email": email, "otp_code": otp})
    assert ver.status_code == 200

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

    login_payload = {"email": email, "password": "StrongPassword!2026"}
    if totp_secret:
        login_payload["totp_code"] = pyotp.TOTP(totp_secret).now()
    login = client.post("/api/v1/auth/login", json=login_payload)
    assert login.status_code == 200, login.text
    csrf = client.cookies.get("findit_csrf", "")
    return {"user_id": uid, "csrf": csrf}


def test_regions_localities_and_geo_fuzzing(app_ctx) -> None:
    _, client, _ = app_ctx
    reg = client.get("/api/v1/regions")
    assert reg.status_code == 200
    regions = reg.json()["regions"]
    assert any(r["id"] == "bengaluru" and r["is_default"] for r in regions)

    locs = client.get("/api/v1/localities?region_id=bengaluru")
    assert locs.status_code == 200
    names = {loc["name"] for loc in locs.json()["localities"]}
    assert {
        "Jayanagar",
        "Koramangala",
        "Indiranagar",
        "Majestic",
        "MG Road",
        "Whitefield",
    }.issubset(names)

    # Haversine distance between Jayanagar and Koramangala is ~3-4 km
    d = haversine_km(12.9250, 77.5938, 12.9352, 77.6245)
    assert 2.5 < d < 4.5

    flat, flng = fuzz_coordinates(12.925678, 77.593812, is_verified_venue=False)
    assert (flat, flng) == (12.93, 77.59)
    elat, elng = fuzz_coordinates(12.925678, 77.593812, is_verified_venue=True)
    assert (elat, elng) == (12.925678, 77.593812)


def test_venue_registration_verification_idor_and_nearby_search(app_ctx) -> None:
    _, client, container = app_ctx

    # 1. Public user A registers a high-trust venue name -> duplicate/keyword flag set
    user_a = _register_and_login(client, "venuea@example.test", "Venue Owner A")
    reg_a = client.post(
        "/api/v1/venues/register",
        headers={"X-CSRF-Token": user_a["csrf"]},
        json={
            "legal_name": "Jayanagar Metro Lost & Found Desk",
            "venue_type": "railway_metro",
            "address": "Jayanagar 4th Block, Bengaluru",
            "locality_id": "blr-jayanagar",
            "latitude": 12.9250,
            "longitude": 77.5938,
            "official_email": "lostfound@jayanagar-metro.example.test",
            "registration_ref": "REG-METRO-001",
            "hours": "08:00 - 20:00",
            "handover_instructions": "Visit Platform 1 Security Counter with claim code.",
            "captcha_token": "dev-valid-token",
        },
    )
    assert reg_a.status_code == 201, reg_a.text
    venue_a_id = reg_a.json()["id"]
    assert reg_a.json()["verification_status"] == "submitted"
    assert reg_a.json()["duplicate_flag"] is True
    assert any("high_trust_keyword" in f for f in reg_a.json()["flag_reasons"])

    # Unverified venue has NO venue powers (403)
    unver_inv = client.post(
        f"/api/v1/venues/{venue_a_id}/inventory",
        headers={"X-CSRF-Token": user_a["csrf"]},
        json={
            "item_summary": "Black wallet",
            "category": "wallet",
            "storage_location": "Locker 1",
            "received_by_name": "Front Desk",
        },
    )
    assert unver_inv.status_code == 403

    # Unverified venue does NOT appear in public directory
    pub = client.get("/api/v1/venues/public")
    assert all(v["id"] != venue_a_id for v in pub.json()["venues"])

    # Regular user cannot reach admin venue endpoints
    assert client.get("/api/v1/admin/venues").status_code == 403

    # 2. Admin reviews venue A -> missing checklist item rejected, full checklist verifies
    admin = _register_and_login(client, "adminv@example.test", "Platform Admin", role="admin")
    bad_review = client.post(
        f"/api/v1/admin/venues/{venue_a_id}/review",
        headers={"X-CSRF-Token": admin["csrf"]},
        json={
            "decision": "verified",
            "reason": "Missing callback check.",
            "email_domain_verified": True,
            "document_reviewed": True,
            "callback_confirmed": False,
        },
    )
    assert bad_review.status_code == 400

    ok_review = client.post(
        f"/api/v1/admin/venues/{venue_a_id}/review",
        headers={"X-CSRF-Token": admin["csrf"]},
        json={
            "decision": "verified",
            "reason": "Verified domain, document, and callback.",
            "email_domain_verified": True,
            "document_reviewed": True,
            "callback_confirmed": True,
        },
    )
    assert ok_review.status_code == 200
    assert ok_review.json()["verification_status"] == "verified"

    # Public profile now shows verified badge and no private email/phone
    prof = client.get(f"/api/v1/venues/{venue_a_id}/public")
    assert prof.status_code == 200
    assert prof.json()["verified"] is True
    assert "official_email" not in prof.json()
    assert "registration_ref" not in prof.json()

    # 3. Verified venue A logs in and manages inventory & staff
    client.post(
        "/api/v1/auth/login",
        json={"email": "venuea@example.test", "password": "StrongPassword!2026"},
    )
    csrf_a = client.cookies.get("findit_csrf", "")
    add_inv = client.post(
        f"/api/v1/venues/{venue_a_id}/inventory",
        headers={"X-CSRF-Token": csrf_a},
        json={
            "item_summary": "Black leather wallet",
            "category": "wallet",
            "storage_location": "Vault B2",
            "received_by_name": "Desk Officer",
        },
    )
    assert add_inv.status_code == 201

    invite = client.post(
        f"/api/v1/venues/{venue_a_id}/staff",
        headers={"X-CSRF-Token": csrf_a},
        json={"invited_email": "staffv@example.test", "staff_role": "front_desk"},
    )
    assert invite.status_code == 201
    staff_id = invite.json()["id"]
    rem = client.delete(
        f"/api/v1/venues/{venue_a_id}/staff/{staff_id}",
        headers={"X-CSRF-Token": csrf_a},
    )
    assert rem.status_code == 200

    # 4. Different user B CANNOT access venue A's inventory or staff (IDOR blocked)
    _register_and_login(client, "userb@example.test", "Other User")
    assert client.get(f"/api/v1/venues/{venue_a_id}/inventory").status_code == 403
    assert client.get(f"/api/v1/venues/{venue_a_id}/staff").status_code == 403

    # 5. Nearby search returns fuzzed coordinates for private report & filters by radius
    container.db.execute(
        """
        INSERT INTO found_reports (
            id, user_id, category, public_summary, description, color, found_at,
            latitude, longitude, approx_area_name, held_at_type, status,
            country, state, city, locality_id, landmark, created_at, updated_at
        ) VALUES (?, ?, 'wallet', 'Black wallet near Jayanagar', 'Found wallet', 'Black',
                  '2026-12-20T09:00:00+00:00', 12.925678, 77.593812, 'Jayanagar',
                  'finder', 'open', 'India', 'Karnataka', 'Bengaluru', 'blr-jayanagar',
                  '4th Block Complex', '2026-12-20T09:00:00+00:00', '2026-12-20T09:00:00+00:00')
        """,
        ("found-jayanagar-1", user_a["user_id"]),
    )
    near = client.get(
        "/api/v1/search/nearby?report_type=found&lat=12.9250&lng=77.5938&radius_km=2&category=wallet"
    )
    assert near.status_code == 200
    items = near.json()["items"]
    assert len(items) == 1
    assert items[0]["pin_exact"] is False
    assert items[0]["latitude"] == 12.93
    assert items[0]["longitude"] == 77.59

    far = client.get(
        "/api/v1/search/nearby?report_type=found&lat=12.9698&lng=77.7499&radius_km=3&category=wallet"
    )
    assert far.status_code == 200
    assert len(far.json()["items"]) == 0
