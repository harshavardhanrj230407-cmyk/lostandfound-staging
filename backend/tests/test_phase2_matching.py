"""Phase 2 tests: Automatic matching engine, hard filters, weighted scoring, images, edits, blind notifications."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from tests.conftest import make_sample_jpeg_with_exif, register_and_login


def test_matching_hard_filters_and_blind_notifications(app_ctx):
    _, client, _container = app_ctx
    owner = register_and_login(client, "owner.m@example.com")
    finder = register_and_login(client, "finder.m@example.com")

    now = datetime.now(UTC)
    lost_at = (now - timedelta(hours=5)).isoformat()
    found_after = (now - timedelta(hours=2)).isoformat()
    found_before = (now - timedelta(hours=10)).isoformat()

    # 1. Owner reports lost black Fossil leather wallet near MG Road
    l_resp = client.post(
        "/api/v1/reports/lost",
        headers=owner["headers"],
        json={
            "category": "wallet",
            "title": "Black Fossil leather wallet",
            "description": "Lost my black Fossil bifold leather wallet with metro card near MG Road",
            "brand": "Fossil",
            "color": "Black",
            "distinguishing_marks": "Silver corner scuff",
            "lost_at": lost_at,
            "latitude": 12.9756,
            "longitude": 77.6066,
            "search_radius_km": 10.0,
            "approx_area_name": "MG Road",
            "private_proof": {"bag_contents": "3 HDFC cards, metro card, photo ID"},
            "captcha_token": "valid-token",
        },
    )
    assert l_resp.status_code == 201
    l_resp.json()["id"]

    # Hard filter A: Wrong category -> 0 matches
    f_cat = client.post(
        "/api/v1/reports/found",
        headers=finder["headers"],
        json={
            "category": "keys",
            "description": "Black Fossil leather keychain found near MG Road",
            "brand": "Fossil",
            "color": "Black",
            "found_at": found_after,
            "latitude": 12.9757,
            "longitude": 77.6067,
            "approx_area_name": "MG Road",
            "held_at_type": "finder",
            "captcha_token": "valid-token",
        },
    )
    assert f_cat.status_code == 201
    assert f_cat.json()["matches_found"] == 0

    # Hard filter B: found_at < lost_at -> 0 matches
    f_time = client.post(
        "/api/v1/reports/found",
        headers=finder["headers"],
        json={
            "category": "wallet",
            "description": "Black Fossil leather bifold wallet found near MG Road",
            "brand": "Fossil",
            "color": "Black",
            "found_at": found_before,
            "latitude": 12.9757,
            "longitude": 77.6067,
            "approx_area_name": "MG Road",
            "held_at_type": "finder",
            "captcha_token": "valid-token",
        },
    )
    assert f_time.status_code == 201
    assert f_time.json()["matches_found"] == 0

    # Hard filter C: > 10 km away (~25 km north) -> 0 matches
    f_geo = client.post(
        "/api/v1/reports/found",
        headers=finder["headers"],
        json={
            "category": "wallet",
            "description": "Black Fossil leather bifold wallet found near Airport",
            "brand": "Fossil",
            "color": "Black",
            "found_at": found_after,
            "latitude": 13.1986,
            "longitude": 77.7066,
            "approx_area_name": "Kempegowda Airport",
            "held_at_type": "security_desk",
            "captcha_token": "valid-token",
        },
    )
    assert f_geo.status_code == 201
    assert f_geo.json()["matches_found"] == 0

    # Valid match: same category, found >= lost, within ~0.3 km, strong text & attribute match
    f_good = client.post(
        "/api/v1/reports/found",
        headers=finder["headers"],
        json={
            "category": "wallet",
            "description": "Found a black Fossil leather bifold wallet near MG Road metro exit",
            "brand": "Fossil",
            "color": "Black",
            "distinguishing_marks": "Silver corner scuff",
            "found_at": found_after,
            "latitude": 12.9760,
            "longitude": 77.6070,
            "approx_area_name": "MG Road",
            "held_at_type": "security_desk",
            "held_at_details": "MG Road Security Booth",
            "inspection_notes": "Contains 3 cards and a metro pass",
            "captcha_token": "valid-token",
        },
    )
    assert f_good.status_code == 201
    assert f_good.json()["matches_found"] == 1

    # Check owner & finder match list and blind notifications (no PII or private proof!)
    owner_matches = client.get("/api/v1/matches/mine", headers=owner["headers"]).json()["matches"]
    assert len(owner_matches) == 1
    m = owner_matches[0]
    assert m["score_total"] >= 0.70
    assert m["distance_km"] < 0.2
    assert any("category" in e for e in m["explanation"])
    assert "Security Booth" not in str(m)
    assert "3 cards" not in str(m)

    finder_matches = client.get("/api/v1/matches/mine", headers=finder["headers"]).json()["matches"]
    assert len(finder_matches) == 1
    assert "3 HDFC cards" not in str(finder_matches[0])
    assert "owner.m@example.com" not in str(finder_matches[0])

    owner_notifs = client.get("/api/v1/notifications", headers=owner["headers"]).json()[
        "notifications"
    ]
    finder_notifs = client.get("/api/v1/notifications", headers=finder["headers"]).json()[
        "notifications"
    ]
    assert len(owner_notifs) == 1
    assert len(finder_notifs) == 1
    assert "finder.m@example.com" not in owner_notifs[0]["body"]
    assert "owner.m@example.com" not in finder_notifs[0]["body"]


def test_matching_with_images_and_edit_rematch(app_ctx):
    _, client, _ = app_ctx
    owner = register_and_login(client, "owner.img@example.com")
    finder = register_and_login(client, "finder.img@example.com")

    now = datetime.now(UTC)
    lost_resp = client.post(
        "/api/v1/reports/lost",
        headers=owner["headers"],
        json={
            "category": "bag",
            "title": "Blue backpack",
            "description": "Generic backpack lost on bus route",
            "color": "Blue",
            "lost_at": (now - timedelta(hours=3)).isoformat(),
            "latitude": 12.9716,
            "longitude": 77.5946,
            "approx_area_name": "Cubbon Park",
            "private_proof": {"bag_contents": "Python textbook and red umbrella"},
            "captcha_token": "valid-token",
        },
    )
    lost_id = lost_resp.json()["id"]

    # Initially vague found report that lacks brand/matching text enough to stay below 0.70
    found_resp = client.post(
        "/api/v1/reports/found",
        headers=finder["headers"],
        json={
            "category": "bag",
            "description": "Found a blue Samsonite laptop rucksack with zipper pocket near Cubbon Park",
            "brand": "Samsonite",
            "color": "Blue",
            "found_at": (now - timedelta(hours=1)).isoformat(),
            "latitude": 12.9720,
            "longitude": 77.5950,
            "approx_area_name": "Cubbon Park",
            "held_at_type": "finder",
            "captcha_token": "valid-token",
        },
    )
    found_id = found_resp.json()["id"]

    # Attach similar blue photos to both lost and found reports
    blue_jpg = make_sample_jpeg_with_exif(color=(25, 65, 190))
    assert (
        client.post(
            f"/api/v1/reports/lost/{lost_id}/images",
            headers=owner["headers"],
            files={"file": ("lost_bag.jpg", blue_jpg, "image/jpeg")},
        ).status_code
        == 201
    )
    assert (
        client.post(
            f"/api/v1/reports/found/{found_id}/images",
            headers=finder["headers"],
            files={"file": ("found_bag.jpg", blue_jpg, "image/jpeg")},
        ).status_code
        == 201
    )

    # Owner edits report adding brand + fuller description -> automatic rematch runs
    edit_resp = client.patch(
        f"/api/v1/reports/lost/{lost_id}",
        headers=owner["headers"],
        json={
            "brand": "Samsonite",
            "description": "Lost my blue Samsonite laptop rucksack backpack with zipper pocket near Cubbon Park",
        },
    )
    assert edit_resp.status_code == 200
    assert edit_resp.json()["matches_found"] >= 1

    matches = client.get("/api/v1/matches/mine", headers=owner["headers"]).json()["matches"]
    assert len(matches) == 1
    assert matches[0]["breakdown"]["image"] > 0.90
    assert matches[0]["score_total"] >= 0.70
