from __future__ import annotations

from app.services.matching import MatchingEngine, classify_strength, threshold_for_category
from scripts.eval_matching import evaluate


def _signup_and_login(client, email: str, name: str) -> tuple[str, str]:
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
    login = client.post(
        "/api/v1/auth/login", json={"email": email, "password": "StrongPassword!2026"}
    )
    assert login.status_code == 200
    return uid, client.cookies.get("findit_csrf", "")


def test_strength_labels_and_category_thresholds() -> None:
    assert classify_strength(0.90) == "Strong"
    assert classify_strength(0.75) == "Possible"
    assert classify_strength(0.55) == "Weak"
    assert threshold_for_category("documents", 0.70) == 0.65
    assert threshold_for_category("other", 0.70) == 0.70


def test_synthetic_matching_evaluation_regression_guard() -> None:
    metrics = evaluate()
    assert metrics["precision"] >= 0.80, metrics
    assert metrics["recall"] >= 0.80, metrics
    assert metrics["false_match_rate"] <= 0.20, metrics


def test_notification_preferences_and_match_review_idor(app_ctx) -> None:
    _, client, container = app_ctx

    owner_id, owner_csrf = _signup_and_login(client, "p2owner@example.test", "P2 Owner")

    # Default preferences & update
    prefs = client.get("/api/v1/notifications/preferences")
    assert prefs.status_code == 200
    assert prefs.json()["email_match_leads"] is True

    upd = client.put(
        "/api/v1/notifications/preferences",
        headers={"X-CSRF-Token": owner_csrf},
        json={
            "email_match_leads": False,
            "email_claims": True,
            "email_handover": True,
            "web_push_enabled": False,
        },
    )
    assert upd.status_code == 200
    assert upd.json()["email_match_leads"] is False

    finder_id, _ = _signup_and_login(client, "p2finder@example.test", "P2 Finder")

    # Insert matching pair + text embeddings
    now = "2026-12-20T09:00:00+00:00"
    import json

    emb = json.dumps(container.embeddings.embed_text("Black leather wallet Jayanagar"))
    container.db.execute(
        """
        INSERT INTO lost_reports (
            id, user_id, category, title, description, color, lost_at,
            latitude, longitude, approx_area_name, text_embedding, status, created_at, updated_at
        ) VALUES ('p2-l1', ?, 'wallet', 'Black wallet', 'Black leather wallet Jayanagar',
                  'Black', ?, 12.9250, 77.5938, 'Jayanagar', ?, 'open', ?, ?)
        """,
        (owner_id, now, emb, now, now),
    )
    container.db.execute(
        """
        INSERT INTO found_reports (
            id, user_id, category, public_summary, description, color, found_at,
            latitude, longitude, approx_area_name, held_at_type, text_embedding, status, created_at, updated_at
        ) VALUES ('p2-f1', ?, 'wallet', 'Black wallet near Jayanagar',
                  'Black leather wallet Jayanagar', 'Black', ?, 12.9251, 77.5939,
                  'Jayanagar', 'finder', ?, 'open', ?, ?)
        """,
        (finder_id, now, emb, now, now),
    )
    engine = MatchingEngine(container)
    assert engine.run_for_report("lost", "p2-l1") == 1

    match_row = container.db.fetchone(
        "SELECT id, strength_label, review_state FROM matches WHERE lost_report_id = 'p2-l1'"
    )
    assert match_row is not None
    assert match_row["strength_label"] in {"Strong", "Possible"}
    assert match_row["review_state"] == "pending"
    match_id = match_row["id"]

    # Non-party user cannot review another user's match (IDOR blocked)
    _, outsider_csrf = _signup_and_login(client, "p2out@example.test", "Outsider")
    bad = client.post(
        f"/api/v1/matches/{match_id}/review",
        headers={"X-CSRF-Token": outsider_csrf},
        json={"outcome": "dismissed", "note": "Should be denied"},
    )
    assert bad.status_code == 403

    # Owner can confirm their match lead
    _, owner_csrf2 = _signup_and_login(client, "p2owner2@example.test", "Ignore")
    assert owner_csrf2
    login = client.post(
        "/api/v1/auth/login",
        json={"email": "p2owner@example.test", "password": "StrongPassword!2026"},
    )
    assert login.status_code == 200
    csrf_now = client.cookies.get("findit_csrf", "")
    ok = client.post(
        f"/api/v1/matches/{match_id}/review",
        headers={"X-CSRF-Token": csrf_now},
        json={"outcome": "confirmed", "note": "Looks like my wallet."},
    )
    assert ok.status_code == 200
    assert ok.json()["review_state"] == "confirmed"
