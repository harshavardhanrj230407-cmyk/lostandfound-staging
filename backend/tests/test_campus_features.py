"""Tests for KSIT campus features, approval workflow, status history, email resend, phone OTP, and LLM redaction."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pyotp
import pytest
from fastapi.testclient import TestClient

from app.core.config import build_settings
from app.core.llm_assist import LlmAssistAdapter, redact_private_text
from app.core.sms import SmsDeliveryError, SmsSender
from app.main import create_app
from tests.conftest import register_and_login


@pytest.fixture()
def campus_ctx(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_file = tmp_path / "campus_findit.db"
    upload_dir = tmp_path / "campus_uploads"
    monkeypatch.setenv("FINDIT_ENV", "test")
    monkeypatch.setenv("FINDIT_DATABASE_URL", f"sqlite:///{db_file.as_posix()}")
    monkeypatch.setenv("FINDIT_LOCAL_STORAGE_DIR", str(upload_dir))
    monkeypatch.setenv("FINDIT_ALLOW_EPHEMERAL_DEV_SECRETS", "true")
    monkeypatch.setenv("FINDIT_COOKIE_SECURE", "false")
    monkeypatch.setenv("FINDIT_CAPTCHA_PROVIDER", "dev")
    monkeypatch.setenv("FINDIT_EMBEDDING_BACKEND", "deterministic")
    monkeypatch.setenv("FINDIT_EXPOSE_DEBUG_TOKENS", "true")
    monkeypatch.setenv("FINDIT_REQUIRE_ADMIN_APPROVAL", "true")
    monkeypatch.setenv("FINDIT_SMS_PROVIDER", "mock")
    monkeypatch.setenv("FINDIT_LLM_PROVIDER", "none")

    settings = build_settings()
    app = create_app(settings)
    client = TestClient(app)
    yield app, client, app.state.container
    app.state.container.db.close()


def _make_admin(client: TestClient, container, email: str = "ksit.admin@example.com") -> dict:
    session = register_and_login(client, email, full_name="Campus Admin", enable_mfa=True)
    container.db.execute("UPDATE users SET role = 'admin' WHERE id = ?", (session["user"]["id"],))
    resp = client.post(
        "/api/v1/auth/login",
        json={
            "email": email,
            "password": "StrongPass123!",
            "totp_code": pyotp.TOTP(session["totp_secret"]).now(),
        },
    )
    assert resp.status_code == 200
    tok = resp.json()["access_token"]
    return {
        "user": resp.json()["user"],
        "headers": {"Authorization": f"Bearer {tok}"},
        "csrf_token": resp.json()["csrf_token"],
    }


def test_seeded_categories_and_ksit_locations_crud(campus_ctx):
    _, client, container = campus_ctx
    student = register_and_login(client, "student.cat@example.com")
    admin = _make_admin(client, container)

    cats = client.get("/api/v1/categories")
    assert cats.status_code == 200
    cat_ids = {c["id"] for c in cats.json()["categories"]}
    assert {"phone", "wallet", "keys", "bag", "documents"}.issubset(cat_ids)

    locs = client.get("/api/v1/locations")
    assert locs.status_code == 200
    area_types = {loc["area_type"] for loc in locs.json()["locations"]}
    assert {
        "classrooms",
        "laboratories",
        "library",
        "corridors",
        "canteen",
        "sports_ground",
        "security_desk",
    }.issubset(area_types)

    # Normal user denied admin CRUD
    assert (
        client.post(
            "/api/v1/admin/categories",
            headers=student["headers"],
            json={"id": "books", "name": "Books", "description": "Textbooks"},
        ).status_code
        == 403
    )

    # Admin CRUD category
    c_create = client.post(
        "/api/v1/admin/categories",
        headers=admin["headers"],
        json={"id": "books", "name": "Books", "description": "Textbooks and notes"},
    )
    assert c_create.status_code == 201
    assert (
        client.patch(
            "/api/v1/admin/categories/books",
            headers=admin["headers"],
            json={"name": "Books & Notebooks"},
        ).status_code
        == 200
    )
    assert (
        client.delete("/api/v1/admin/categories/books", headers=admin["headers"]).status_code == 200
    )
    assert client.get("/api/v1/admin/categories", headers=admin["headers"]).status_code == 200

    # Admin CRUD campus location
    l_create = client.post(
        "/api/v1/admin/locations",
        headers=admin["headers"],
        json={
            "name": "Auditorium",
            "area_type": "auditorium",
            "description": "KSIT main auditorium",
        },
    )
    assert l_create.status_code == 201
    loc_id = l_create.json()["id"]
    assert (
        client.patch(
            f"/api/v1/admin/locations/{loc_id}",
            headers=admin["headers"],
            json={"description": "KSIT seminar auditorium"},
        ).status_code
        == 200
    )
    assert (
        client.delete(f"/api/v1/admin/locations/{loc_id}", headers=admin["headers"]).status_code
        == 200
    )
    assert client.get("/api/v1/admin/locations", headers=admin["headers"]).status_code == 200


def test_full_campus_review_search_claim_decline_approve_handover_history(campus_ctx):
    _, client, container = campus_ctx
    owner = register_and_login(client, "owner.ksit@example.com", full_name="Demo Owner")
    finder = register_and_login(client, "finder.ksit@example.com", full_name="Demo Finder")
    admin = _make_admin(client, container)
    now = datetime.now(UTC)

    # T3: Required field missing rejected
    bad_lost = client.post(
        "/api/v1/reports/lost",
        headers=owner["headers"],
        json={"category": "bag", "title": "", "captcha_token": "valid-token"},
    )
    assert bad_lost.status_code == 422

    # T2: Submit lost report -> starts as Submitted/Pending Review, hidden from public search
    lost_resp = client.post(
        "/api/v1/reports/lost",
        headers=owner["headers"],
        json={
            "category": "bag",
            "title": "Black backpack",
            "description": "Black Wildcraft backpack with laptop charger left near library reading room",
            "brand": "Wildcraft",
            "color": "Black",
            "distinguishing_marks": "Red keychain on front zipper",
            "lost_at": (now - timedelta(hours=3)).isoformat(),
            "latitude": 12.9050,
            "longitude": 77.5619,
            "approx_area_name": "Library",
            "campus_location_id": "ksit-library",
            "private_proof": {
                "bag_contents": "Blue notebook and Type-C charger",
                "scratches": "Tiny tear on left strap",
                "custom_facts": ["Red keychain attached to zipper"],
            },
            "captcha_token": "valid-token",
        },
    )
    assert lost_resp.status_code == 201
    lost_id = lost_resp.json()["id"]
    assert lost_resp.json()["status"] == "pending_review"
    assert lost_resp.json()["status_label"] == "Submitted/Pending Review"

    # Hidden from public search until approved
    assert len(client.get("/api/v1/reports/lost/public").json()["items"]) == 0

    # Found report also starts pending_review
    found_resp = client.post(
        "/api/v1/reports/found",
        headers=finder["headers"],
        json={
            "category": "bag",
            "description": "Found a black Wildcraft backpack near KSIT library reading room",
            "brand": "Wildcraft",
            "color": "Black",
            "distinguishing_marks": "Red keychain on front zipper",
            "found_at": (now - timedelta(hours=1)).isoformat(),
            "latitude": 12.9050,
            "longitude": 77.5619,
            "approx_area_name": "Library",
            "campus_location_id": "ksit-library",
            "held_at_type": "security_desk",
            "held_at_details": "KSIT Main Gate Security Desk",
            "inspection_notes": "Blue notebook and Type-C charger inside",
            "captcha_token": "valid-token",
        },
    )
    assert found_resp.status_code == 201
    found_id = found_resp.json()["id"]
    assert found_resp.json()["status"] == "pending_review"

    # Pending queue shows both
    pending = client.get("/api/v1/admin/reports/pending", headers=admin["headers"]).json()
    assert len(pending["lost_reports"]) == 1
    assert len(pending["found_reports"]) == 1

    # T4: Admin approves both -> Approved/Published and visible in public search
    rev_l = client.post(
        f"/api/v1/admin/reports/lost/{lost_id}/review",
        headers=admin["headers"],
        json={"decision": "approve", "reason": "Verified campus submission."},
    )
    assert rev_l.status_code == 200
    assert rev_l.json()["status_label"] == "Approved/Published"

    rev_f = client.post(
        f"/api/v1/admin/reports/found/{found_id}/review",
        headers=admin["headers"],
        json={"decision": "approve", "reason": "Verified found item at security desk."},
    )
    assert rev_f.status_code == 200

    # Spam report rejected by admin stays hidden
    spam_id = client.post(
        "/api/v1/reports/lost",
        headers=owner["headers"],
        json={
            "category": "other",
            "title": "Duplicate test entry",
            "description": "This is a duplicate test entry to be rejected by admin",
            "lost_at": now.isoformat(),
            "latitude": 12.9052,
            "longitude": 77.5621,
            "approx_area_name": "Canteen",
            "private_proof": {"custom_facts": ["None"]},
            "captcha_token": "valid-token",
        },
    ).json()["id"]
    rej = client.post(
        f"/api/v1/admin/reports/lost/{spam_id}/review",
        headers=admin["headers"],
        json={"decision": "reject", "reason": "Duplicate submission"},
    )
    assert rej.status_code == 200
    assert rej.json()["status"] == "rejected"

    # T5: Keyword search with category, campus area, and date filters
    search_hit = client.get(
        "/api/v1/reports/lost/public",
        params={"q": "backpack", "category": "bag", "area": "library"},
    ).json()["items"]
    assert len(search_hit) == 1
    assert search_hit[0]["id"] == lost_id
    assert "private_proof" not in search_hit[0]

    search_miss = client.get(
        "/api/v1/reports/lost/public",
        params={"q": "backpack", "category": "bag", "area": "canteen"},
    ).json()["items"]
    assert len(search_miss) == 0

    # T6: Possible match shown as a lead only (no owner/finder identity)
    matches = client.get("/api/v1/matches/mine", headers=owner["headers"]).json()["matches"]
    assert len(matches) >= 1
    match_id = matches[0]["match_id"]
    assert "email" not in str(matches[0])

    # T7: Start claim -> moves status to verification_pending (Claim Submitted/Verification in Progress)
    start = client.post(
        "/api/v1/claims/start",
        headers=owner["headers"],
        json={"match_id": match_id, "captcha_token": "valid-token"},
    ).json()
    claim_id = start["claim_id"]
    answers = []
    lookup = {
        "q_contents": "Blue notebook and Type-C charger inside",
        "q_marks": "Tiny tear on left strap and red keychain on front zipper",
        "q_fact_1": "Red keychain attached to zipper",
    }
    for q in start["questions"]:
        answers.append(
            {
                "question_id": q["question_id"],
                "answer": lookup.get(q["question_id"], "Wildcraft Black"),
            }
        )
    ver = client.post(
        f"/api/v1/claims/{claim_id}/verify",
        headers=owner["headers"],
        json={"answers": answers},
    )
    assert ver.status_code == 200
    assert ver.json()["passed"] is True
    assert ver.json()["status"] == "passed_awaiting_admin"

    # Admin claims queue lists it
    admin_claims = client.get("/api/v1/admin/claims", headers=admin["headers"]).json()["claims"]
    assert any(c["id"] == claim_id for c in admin_claims)

    # T8: Admin declines claim with reason -> item returns to Published ('open')
    declined = client.post(
        f"/api/v1/admin/claims/{claim_id}/decision",
        headers=admin["headers"],
        json={"decision": "decline", "reason": "Insufficient photo proof provided."},
    )
    assert declined.status_code == 200
    assert declined.json()["status"] == "admin_declined"
    assert declined.json()["report_status"] == "open"
    assert len(client.get("/api/v1/reports/found/public").json()["items"]) == 1

    # T9: Admin approves claim & records handover -> Returned to Owner/Closed
    approved = client.post(
        f"/api/v1/admin/claims/{claim_id}/decision",
        headers=admin["headers"],
        json={"decision": "approve", "reason": "Owner verified at security desk with ID."},
    )
    assert approved.status_code == 200
    assert approved.json()["status"] == "verified"

    handover = client.post(
        f"/api/v1/admin/claims/{claim_id}/handover",
        headers=admin["headers"],
        json={"note": "Handed over at KSIT Main Gate Security Desk."},
    )
    assert handover.status_code == 200
    assert handover.json()["status"] == "returned_closed"
    assert handover.json()["status_label"] == "Returned to Owner/Closed"

    # Status history shows full timeline with actor_role and reasons
    hist = client.get(f"/api/v1/reports/lost/{lost_id}/history", headers=owner["headers"]).json()
    assert hist["current_status"] == "returned_closed"
    statuses = [h["to_status"] for h in hist["history"]]
    assert "pending_review" in statuses
    assert "open" in statuses
    assert "verification_pending" in statuses
    assert "returned_closed" in statuses
    assert any("Insufficient photo proof" in h["reason"] for h in hist["history"])

    # T10: Normal user denied admin dashboard routes
    assert client.get("/api/v1/admin/reports/pending", headers=owner["headers"]).status_code == 403
    assert client.get("/api/v1/admin/claims", headers=owner["headers"]).status_code == 403


def test_email_verification_resend_and_phone_otp_adapter(campus_ctx):
    _, client, container = campus_ctx
    signup = client.post(
        "/api/v1/auth/signup",
        json={
            "email": "resend@example.com",
            "password": "StrongPassword123!",
            "full_name": "Resend User",
            "dpdp_consent": True,
            "captcha_token": "valid-token",
        },
    )
    assert signup.status_code == 201
    old_otp = signup.json()["debug_email_otp"]

    # Immediate resend is rate-limited by 60s cooldown
    cooldown = client.post("/api/v1/auth/verify-email/resend", json={"email": "resend@example.com"})
    assert cooldown.status_code == 429

    # Backdate previous OTP creation to simulate waiting 61s
    past = (datetime.now(UTC) - timedelta(seconds=65)).isoformat()
    container.db.execute("UPDATE otp_challenges SET created_at = ?", (past,))
    resent = client.post("/api/v1/auth/verify-email/resend", json={"email": "resend@example.com"})
    assert resent.status_code == 200
    new_otp = resent.json()["debug_email_otp"]

    # Old OTP no longer works if different; new OTP works
    if old_otp != new_otp:
        assert (
            client.post(
                "/api/v1/auth/verify-email",
                json={"email": "resend@example.com", "otp_code": old_otp},
            ).status_code
            == 400
        )
    assert (
        client.post(
            "/api/v1/auth/verify-email",
            json={"email": "resend@example.com", "otp_code": new_otp},
        ).status_code
        == 200
    )

    # Unknown email returns generic 200 (no account enumeration)
    unk = client.post("/api/v1/auth/verify-email/resend", json={"email": "ghost@example.com"})
    assert unk.status_code == 200

    # Login and test phone OTP via mock adapter
    login = client.post(
        "/api/v1/auth/login",
        json={"email": "resend@example.com", "password": "StrongPassword123!"},
    )
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    req_phone = client.post(
        "/api/v1/auth/phone/request-otp",
        headers=headers,
        json={"phone": "+919876500001"},
    )
    assert req_phone.status_code == 200
    assert req_phone.json()["provider"] == "mock"
    assert len(container.sms.sent_messages) == 1
    phone_otp = req_phone.json()["debug_phone_otp"]

    # Immediate re-request hits 60s cooldown
    assert (
        client.post(
            "/api/v1/auth/phone/request-otp",
            headers=headers,
            json={"phone": "+919876500001"},
        ).status_code
        == 429
    )

    # Verify with valid OTP
    assert (
        client.post(
            "/api/v1/auth/phone/verify-otp",
            headers=headers,
            json={"otp_code": phone_otp},
        ).status_code
        == 200
    )

    # Disabled SMS provider raises explicitly
    disabled_sms = SmsSender(provider="none")
    with pytest.raises(SmsDeliveryError):
        disabled_sms.send_otp("+919876500001", "123456")

    # Webhook SMS provider without URL/key raises explicitly
    bad_wh = SmsSender(provider="webhook")
    with pytest.raises(SmsDeliveryError):
        bad_wh.send_otp("+919876500001", "123456")


def test_llm_assist_stays_off_and_redacts_private_proof():
    payload = (
        "My secret serial is 9F2K88, phone +91 9876543210, email alice@example.com, "
        "PAN ABCDE1234F, wallpaper has golden retriever puppy"
    )
    redacted = redact_private_text(payload, private_values=["golden retriever puppy", "9F2K88"])
    assert "golden retriever puppy" not in redacted.text
    assert "9F2K88" not in redacted.text
    assert "alice@example.com" not in redacted.text
    assert "9876543210" not in redacted.text
    assert "ABCDE1234F" not in redacted.text
    assert redacted.blocked_private_terms >= 2
    assert redacted.redaction_count >= 5

    adapter = LlmAssistAdapter(provider="none")
    res = adapter.evaluate_similarity(
        "wallpaper", payload, private_values=["golden retriever puppy"]
    )
    assert res["enabled"] is False
    assert res["external_call_made"] is False
    assert res["blocked_private_terms"] >= 1

    with pytest.raises(RuntimeError):
        LlmAssistAdapter(provider="openai").evaluate_similarity("wallpaper", "test")
