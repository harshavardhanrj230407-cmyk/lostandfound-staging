"""Dev-only database seed script for FindIt KSIT Campus demo.

Refuses to run when FINDIT_ENV=production.
Contains NO real personal data — all accounts use synthetic @example.test addresses.
"""

from __future__ import annotations

import os
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

DEMO_PASSWORD = os.environ.get("FINDIT_DEMO_PASSWORD", "FindItDemo!2026")


def seed() -> None:
    env = os.environ.get("FINDIT_ENV", "development").strip().lower()
    if env == "production":
        raise SystemExit("REFUSED: seed_dev.py must NEVER run when FINDIT_ENV=production.")

    os.environ.setdefault("FINDIT_ENV", "development")
    os.environ.setdefault("FINDIT_ALLOW_EPHEMERAL_DEV_SECRETS", "true")
    os.environ.setdefault("FINDIT_EMBEDDING_BACKEND", "deterministic")
    os.environ.setdefault("FINDIT_CAPTCHA_PROVIDER", "dev")
    os.environ.setdefault("FINDIT_SMS_PROVIDER", "mock")
    os.environ.setdefault("FINDIT_LLM_PROVIDER", "none")

    from app.core.config import build_settings
    from app.core.container import build_container
    from app.schemas.models import FoundReportCreate, LostReportCreate, PrivateProofDetails
    from app.services.auth_service import AuthService
    from app.services.campus_service import CampusService
    from app.services.matching import MatchingEngine
    from app.services.report_service import ReportService
    from app.services.verification import VerificationService

    settings = build_settings()
    if settings.is_production:
        raise SystemExit("REFUSED: production settings detected.")

    container = build_container(settings)
    auth = AuthService(container)
    reports = ReportService(container)
    campus = CampusService(container)
    matcher = MatchingEngine(container)
    verifier = VerificationService(container)

    def ensure_user(email: str, full_name: str, role: str) -> str:
        row = container.db.fetchone("SELECT id FROM users WHERE email = ?", (email,))
        if row:
            return str(row["id"])
        res = auth.signup(
            email=email,
            password=DEMO_PASSWORD,
            full_name=full_name,
            phone="+919000000001",
            dpdp_consent=True,
            marketing_consent=False,
            captcha_token="dev-seed-token",
            ip_address="127.0.0.1",
            user_agent="seed-dev",
        )
        uid = str(res["user_id"])
        container.db.execute(
            "UPDATE users SET email_verified = 1, role = ? WHERE id = ?",
            (role, uid),
        )
        return uid

    student_id = ensure_user("student@example.test", "Demo Student", "user")
    staff_id = ensure_user("staff@example.test", "Demo Staff Finder", "user")
    admin_id = ensure_user("admin@example.test", "Demo Campus Admin", "admin")

    # Ensure demo admin has a predictable local-dev-only TOTP secret only when running seed
    admin_row = container.db.fetchone("SELECT totp_enabled FROM users WHERE id = ?", (admin_id,))
    if admin_row and not admin_row["totp_enabled"]:
        secret = "JBSWY3DPEHPK3PXP"
        enc = container.crypto.encrypt_column_text(secret, aad=f"users:totp:{admin_id}")
        container.db.execute(
            """
            UPDATE users
            SET totp_secret_ciphertext = ?, totp_secret_iv = ?, totp_secret_tag = ?, totp_enabled = 1
            WHERE id = ?
            """,
            (enc.ciphertext, enc.iv, enc.auth_tag, admin_id),
        )

    existing_lost = container.db.fetchone("SELECT COUNT(*) AS cnt FROM lost_reports")
    if existing_lost and int(existing_lost["cnt"]) > 0:
        print("Database already contains sample reports; skipping duplicate seed.")
        container.db.close()
        return

    now = datetime.now(UTC)

    # 1. Approved/Published lost + found pair (Library backpack) -> generates a real match!
    l_bag = reports.create_lost_report(
        student_id,
        "user",
        LostReportCreate(
            category="bag",
            title="Black backpack",
            description="Black Wildcraft backpack with laptop charger left near KSIT Library reading table.",
            brand="Wildcraft",
            color="Black",
            distinguishing_marks="Red keychain on front zipper",
            lost_at=now - timedelta(hours=5),
            latitude=12.9050,
            longitude=77.5619,
            approx_area_name="Library",
            campus_location_id="ksit-library",
            private_proof=PrivateProofDetails(
                bag_contents="Blue notebook and Type-C charger",
                scratches="Tiny tear on left strap",
                custom_facts=["Red keychain attached to zipper"],
            ),
            captcha_token="dev-seed-token",
        ),
        "127.0.0.1",
        "seed-dev",
    )
    f_bag = reports.create_found_report(
        staff_id,
        "user",
        FoundReportCreate(
            category="bag",
            description="Found a black Wildcraft backpack near the KSIT Library entrance desk.",
            brand="Wildcraft",
            color="Black",
            distinguishing_marks="Red keychain on front zipper",
            found_at=now - timedelta(hours=3),
            latitude=12.9050,
            longitude=77.5619,
            approx_area_name="Library",
            campus_location_id="ksit-library",
            held_at_type="security_desk",
            held_at_details="Main Gate Security Desk",
            inspection_notes="Blue notebook and Type-C charger inside",
            captcha_token="dev-seed-token",
        ),
        "127.0.0.1",
        "seed-dev",
    )
    if settings.require_admin_approval:
        campus.review_report(
            "lost", l_bag["id"], "approve", "Verified library report.", admin_id, "admin"
        )
        campus.review_report(
            "found", f_bag["id"], "approve", "Held at security desk.", admin_id, "admin"
        )
    matcher.run_for_report("lost", l_bag["id"])
    matcher.run_for_report("found", f_bag["id"])

    # 2. Pending review (Student ID card at Laboratories)
    reports.create_lost_report(
        student_id,
        "user",
        LostReportCreate(
            category="documents",
            title="Student ID card",
            description="Blue lanyard college ID card misplaced inside computer lab.",
            color="Blue",
            lost_at=now - timedelta(hours=2),
            latitude=12.9054,
            longitude=77.5623,
            approx_area_name="Laboratories",
            campus_location_id="ksit-laboratories",
            private_proof=PrivateProofDetails(
                serial_last4="0421", custom_facts=["Lanyard has robotics club badge"]
            ),
            captcha_token="dev-seed-token",
        ),
        "127.0.0.1",
        "seed-dev",
    )

    # 3. Approved/Published (Keys at Sports Ground)
    f_keys = reports.create_found_report(
        staff_id,
        "user",
        FoundReportCreate(
            category="keys",
            description="Silver bike keys with black strap found near the sports ground bench.",
            color="Silver",
            found_at=now - timedelta(days=1),
            latitude=12.9047,
            longitude=77.5617,
            approx_area_name="Sports Ground",
            campus_location_id="ksit-sports-ground",
            held_at_type="security_desk",
            inspection_notes="Two keys with a small compass charm",
            captcha_token="dev-seed-token",
        ),
        "127.0.0.1",
        "seed-dev",
    )
    if settings.require_admin_approval:
        campus.review_report(
            "found", f_keys["id"], "approve", "Verified and logged at gate.", admin_id, "admin"
        )

    # 4. Rejected (Spam/duplicate)
    spam = reports.create_lost_report(
        student_id,
        "user",
        LostReportCreate(
            category="other",
            title="Duplicate water bottle",
            description="Duplicate test report for canteen bottle to demonstrate rejected status.",
            color="Green",
            lost_at=now - timedelta(days=2),
            latitude=12.9049,
            longitude=77.5625,
            approx_area_name="Canteen",
            campus_location_id="ksit-canteen",
            private_proof=PrivateProofDetails(custom_facts=["Stickers on lid"]),
            captcha_token="dev-seed-token",
        ),
        "127.0.0.1",
        "seed-dev",
    )
    campus.review_report("lost", spam["id"], "reject", "Duplicate submission.", admin_id, "admin")

    # 5. Claim + Returned to Owner/Closed example (Wallet at Corridors)
    l_wal = reports.create_lost_report(
        student_id,
        "user",
        LostReportCreate(
            category="wallet",
            title="Brown leather wallet",
            description="Small brown wallet lost along the main building corridor.",
            color="Brown",
            lost_at=now - timedelta(days=3),
            latitude=12.9053,
            longitude=77.5622,
            approx_area_name="Corridors",
            campus_location_id="ksit-corridors",
            private_proof=PrivateProofDetails(bag_contents="Bus pass and coins"),
            captcha_token="dev-seed-token",
        ),
        "127.0.0.1",
        "seed-dev",
    )
    f_wal = reports.create_found_report(
        staff_id,
        "user",
        FoundReportCreate(
            category="wallet",
            description="Found brown leather wallet near main building corridor staircase.",
            color="Brown",
            found_at=now - timedelta(days=3) + timedelta(hours=1),
            latitude=12.9053,
            longitude=77.5622,
            approx_area_name="Corridors",
            campus_location_id="ksit-corridors",
            held_at_type="security_desk",
            inspection_notes="Bus pass inside",
            captcha_token="dev-seed-token",
        ),
        "127.0.0.1",
        "seed-dev",
    )
    if settings.require_admin_approval:
        campus.review_report(
            "lost", l_wal["id"], "approve", "Approved corridor report.", admin_id, "admin"
        )
        campus.review_report(
            "found", f_wal["id"], "approve", "Approved found wallet.", admin_id, "admin"
        )
    matcher.run_for_report("found", f_wal["id"])
    wal_match = container.db.fetchone(
        "SELECT id FROM matches WHERE lost_report_id = ? AND found_report_id = ?",
        (l_wal["id"], f_wal["id"]),
    )
    if wal_match:
        claim = verifier.start_claim(wal_match["id"], student_id, "dev-seed-token", "127.0.0.1")
        campus.admin_decide_claim(
            claim["claim_id"], "approve", "Verified in person with ID.", admin_id, "admin"
        )
        campus.admin_record_handover(
            claim["claim_id"], "Handed over at KSIT Security Desk.", admin_id, "admin"
        )

    print("Seeded KSIT demo data successfully.")
    print("  student@example.test / <FINDIT_DEMO_PASSWORD>")
    print("  staff@example.test   / <FINDIT_DEMO_PASSWORD>")
    print("  admin@example.test   / <FINDIT_DEMO_PASSWORD> (local dev TOTP enabled)")
    container.db.close()


if __name__ == "__main__":
    seed()
