"""Phase 3 tests: Verification questions, 3-attempt lockout, finder confirmation, encrypted chat, opt-in contact, 6-digit handover, ratings."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from tests.conftest import register_and_login


def _create_matched_pair(client):
    owner = register_and_login(client, "owner.v@example.com", phone="+919811111111")
    finder = register_and_login(client, "finder.v@example.com", phone="+919822222222")
    attacker = register_and_login(client, "attacker.v@example.com", phone="+919833333333")
    now = datetime.now(UTC)

    l_resp = client.post(
        "/api/v1/reports/lost",
        headers=owner["headers"],
        json={
            "category": "phone",
            "title": "Black iPhone 15 Pro",
            "description": "Black iPhone 15 Pro in clear protective case lost near Indiranagar metro",
            "brand": "Apple",
            "color": "Black",
            "distinguishing_marks": "Small crack on camera ring",
            "lost_at": (now - timedelta(hours=4)).isoformat(),
            "latitude": 12.9784,
            "longitude": 77.6408,
            "approx_area_name": "Indiranagar",
            "private_proof": {
                "wallpaper": "Mountain sunset photo with golden sky",
                "serial_last4": "8K4M",
                "scratches": "Scratch near charging port",
                "custom_facts": ["Blue metro sticker under clear case"],
            },
            "captcha_token": "valid-token",
        },
    )
    assert l_resp.status_code == 201
    lost_id = l_resp.json()["id"]

    f_resp = client.post(
        "/api/v1/reports/found",
        headers=finder["headers"],
        json={
            "category": "phone",
            "description": "Found a black Apple iPhone 15 Pro in clear case near Indiranagar metro gate",
            "brand": "Apple",
            "color": "Black",
            "distinguishing_marks": "Small crack around camera ring",
            "found_at": (now - timedelta(hours=1)).isoformat(),
            "latitude": 12.9786,
            "longitude": 77.6410,
            "approx_area_name": "Indiranagar",
            "held_at_type": "security_desk",
            "held_at_details": "Indiranagar Station Security Desk",
            "inspection_notes": "Sunset mountain lockscreen; blue metro sticker behind cover",
            "captcha_token": "valid-token",
        },
    )
    assert f_resp.status_code == 201
    match_id = client.get("/api/v1/matches/mine", headers=owner["headers"]).json()["matches"][0][
        "match_id"
    ]
    return owner, finder, attacker, lost_id, f_resp.json()["id"], match_id


def test_verification_3_attempt_lockout_and_idor(app_ctx):
    _, client, container = app_ctx
    owner, _finder, attacker, _, _, match_id = _create_matched_pair(client)

    # Attacker cannot claim someone else's match (IDOR)
    bad_start = client.post(
        "/api/v1/claims/start",
        headers=attacker["headers"],
        json={"match_id": match_id, "captcha_token": "valid-token"},
    )
    assert bad_start.status_code == 403

    # Owner starts verification -> gets 3-5 questions WITHOUT expected answers
    start = client.post(
        "/api/v1/claims/start",
        headers=owner["headers"],
        json={"match_id": match_id, "captcha_token": "valid-token"},
    )
    assert start.status_code == 201
    cdata = start.json()
    assert 3 <= len(cdata["questions"]) <= 5
    assert "8K4M" not in str(cdata)
    assert "Mountain sunset" not in str(cdata)

    claim_id = cdata["claim_id"]
    wrong_answers = [
        {"question_id": q["question_id"], "answer": "completely wrong guess xyz"}
        for q in cdata["questions"]
    ]

    # 3 wrong attempts trigger 24h lockout + moderation flag
    for attempt_idx in (1, 2, 3):
        r = client.post(
            f"/api/v1/claims/{claim_id}/verify",
            headers=owner["headers"],
            json={"answers": wrong_answers},
        )
        assert r.status_code == 200
        assert r.json()["passed"] is False
        assert (
            r.json()["attempt_count" if "attempt_count" in r.json() else "attempt_number"]
            == attempt_idx
        )

    # 4th attempt is locked out (423 Locked)
    r4 = client.post(
        f"/api/v1/claims/{claim_id}/verify",
        headers=owner["headers"],
        json={"answers": wrong_answers},
    )
    assert r4.status_code == 423
    flags = container.db.fetchall(
        "SELECT * FROM flags WHERE target_type = 'claim' AND target_id = ?", (claim_id,)
    )
    assert len(flags) == 1


def test_full_verification_encrypted_chat_opt_in_handover_and_rating(app_ctx):
    _, client, container = app_ctx
    owner, finder, attacker, _lost_id, _found_id, match_id = _create_matched_pair(client)

    start = client.post(
        "/api/v1/claims/start",
        headers=owner["headers"],
        json={"match_id": match_id, "captcha_token": "valid-token"},
    ).json()
    claim_id = start["claim_id"]

    # Map correct answers matching stored private proof + inspection cues
    answer_lookup = {
        "q_wallpaper": "A mountain sunset photo with golden sky on lock screen",
        "q_serial": "8K4M",
        "q_marks": "Scratch near charging port and crack on camera ring",
        "q_fact_1": "Blue metro sticker tucked inside the clear protective case",
    }
    answers = [
        {
            "question_id": q["question_id"],
            "answer": answer_lookup.get(q["question_id"], "Apple Black"),
        }
        for q in start["questions"]
    ]
    ver = client.post(
        f"/api/v1/claims/{claim_id}/verify", headers=owner["headers"], json={"answers": answers}
    )
    assert ver.status_code == 200
    assert ver.json()["passed"] is True
    assert ver.json()["status"] == "passed_awaiting_finder"

    # Owner cannot confirm on behalf of finder
    assert (
        client.post(
            f"/api/v1/claims/{claim_id}/finder-confirm",
            headers=owner["headers"],
            json={"confirm": True},
        ).status_code
        == 403
    )

    # Finder confirms -> verified & private encrypted chat opens
    conf = client.post(
        f"/api/v1/claims/{claim_id}/finder-confirm",
        headers=finder["headers"],
        json={"confirm": True},
    )
    assert conf.status_code == 200
    assert conf.json()["status"] == "verified"
    thread_id = conf.json()["thread_id"]

    # Attacker cannot read or send messages to chat thread (IDOR)
    assert client.get(f"/api/v1/chats/{thread_id}", headers=attacker["headers"]).status_code == 403
    assert (
        client.post(
            f"/api/v1/chats/{thread_id}/messages",
            headers=attacker["headers"],
            json={"message": "Hey give it to me"},
        ).status_code
        == 403
    )

    # Send encrypted message & verify ciphertext at rest in DB
    msg_resp = client.post(
        f"/api/v1/chats/{thread_id}/messages",
        headers=owner["headers"],
        json={"message": "Can we meet at Indiranagar Metro Security Desk at 5 PM?"},
    )
    assert msg_resp.status_code == 201
    raw_msg = container.db.fetchone(
        "SELECT ciphertext FROM chat_messages WHERE id = ?", (msg_resp.json()["id"],)
    )
    assert b"Indiranagar" not in bytes(raw_msg["ciphertext"])

    # Contact info is NOT shared when only one side opts in
    client.post(
        f"/api/v1/chats/{thread_id}/contact-opt-in", headers=owner["headers"], json={"opt_in": True}
    )
    thread_half = client.get(f"/api/v1/chats/{thread_id}", headers=owner["headers"]).json()
    assert thread_half["contact_shared"] is False
    assert thread_half["counterpart_contact"] is None

    # Contact info IS shared once BOTH opt in
    client.post(
        f"/api/v1/chats/{thread_id}/contact-opt-in",
        headers=finder["headers"],
        json={"opt_in": True},
    )
    thread_both = client.get(f"/api/v1/chats/{thread_id}", headers=owner["headers"]).json()
    assert thread_both["contact_shared"] is True
    assert thread_both["counterpart_contact"]["email"] == "finder.v@example.com"
    assert thread_both["counterpart_contact"]["phone"] == "+919822222222"

    # Safe spots + safety tips
    spots = client.get("/api/v1/handovers/safe-spots").json()
    assert len(spots["safety_tips"]) >= 3

    # Owner generates 6-digit handover code
    hc_resp = client.post(
        f"/api/v1/claims/{claim_id}/handover/generate",
        headers=owner["headers"],
        json={"recommended_spot": "Indiranagar Metro Security Desk"},
    )
    assert hc_resp.status_code == 200
    expired_code = hc_resp.json()["handover_code"]
    assert len(expired_code) == 6 and expired_code.isdigit()

    # Wrong code fails; valid code marks returned_closed + sets 90-day retention
    bad_hc = client.post(
        f"/api/v1/claims/{claim_id}/handover/confirm",
        headers=finder["headers"],
        json={"code": "000000" if expired_code != "000000" else "111111"},
    )
    assert bad_hc.status_code == 400

    expired_at = (datetime.now(UTC) - timedelta(minutes=1)).isoformat()
    container.db.execute(
        "UPDATE handover_codes SET expires_at = ? WHERE claim_id = ?",
        (expired_at, claim_id),
    )
    expired_hc = client.post(
        f"/api/v1/claims/{claim_id}/handover/confirm",
        headers=finder["headers"],
        json={"code": expired_code},
    )
    assert expired_hc.status_code == 400

    regenerated = client.post(
        f"/api/v1/claims/{claim_id}/handover/generate",
        headers=owner["headers"],
        json={"recommended_spot": "Indiranagar Metro Security Desk"},
    )
    assert regenerated.status_code == 200
    code = regenerated.json()["handover_code"]

    ok_hc = client.post(
        f"/api/v1/claims/{claim_id}/handover/confirm",
        headers=finder["headers"],
        json={"code": code},
    )
    assert ok_hc.status_code == 200
    assert ok_hc.json()["status"] == "returned_closed"
    assert ok_hc.json()["retention_expires_at"] is not None
    reused_hc = client.post(
        f"/api/v1/claims/{claim_id}/handover/confirm",
        headers=finder["headers"],
        json={"code": code},
    )
    assert reused_hc.status_code == 400

    # Ratings update trust score
    rate_resp = client.post(
        f"/api/v1/claims/{claim_id}/rating",
        headers=owner["headers"],
        json={"score": 5, "comment": "Very honest and prompt handover at metro desk."},
    )
    assert rate_resp.status_code == 201
    assert rate_resp.json()["ratee_trust_score"] == 5.0

    # Ten bad confirmation attempts within the rate window are capped.
    for _ in range(6):
        throttled_attempt = client.post(
            f"/api/v1/claims/{claim_id}/handover/confirm",
            headers=finder["headers"],
            json={"code": "000000"},
        )
        assert throttled_attempt.status_code == 400
    blocked_attempt = client.post(
        f"/api/v1/claims/{claim_id}/handover/confirm",
        headers=finder["headers"],
        json={"code": "000000"},
    )
    assert blocked_attempt.status_code == 429
