"""One-time production admin bootstrap script (NO default or seeded passwords).

Creates the initial admin account with a freshly generated 160-bit base32 TOTP
secret and prints the `otpauth://` provisioning URI once for enrollment in an
authenticator app. Refuses to create a second admin unless --allow-additional is passed.

Usage:
    python backend/scripts/bootstrap_admin.py --email admin@your-domain.org --name "Campus Admin"
"""

from __future__ import annotations

import argparse
import getpass
import os
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))


def main() -> int:
    parser = argparse.ArgumentParser(description="Create the first FindIt admin account with MFA.")
    parser.add_argument("--email", required=True, help="Admin email address.")
    parser.add_argument("--name", required=True, help="Admin display name.")
    parser.add_argument(
        "--allow-additional",
        action="store_true",
        help="Allow creating an admin even if one already exists.",
    )
    args = parser.parse_args()

    password = os.environ.get("FINDIT_BOOTSTRAP_ADMIN_PASSWORD") or getpass.getpass(
        "Enter strong admin password (min 12 chars): "
    )
    if len(password) < 12:
        print("ERROR: Admin password must be at least 12 characters.", file=sys.stderr)
        return 2

    import uuid
    from datetime import UTC, datetime

    import pyotp

    from app.core.config import build_settings
    from app.core.container import build_container

    settings = build_settings()
    container = build_container(settings)
    try:
        existing = container.db.fetchone("SELECT COUNT(*) AS cnt FROM users WHERE role = 'admin'")
        if existing and int(existing["cnt"]) > 0 and not args.allow_additional:
            print(
                "REFUSED: An admin account already exists. Pass --allow-additional to create another.",
                file=sys.stderr,
            )
            return 1

        email_norm = args.email.strip().lower()
        if container.db.fetchone("SELECT id FROM users WHERE email = ?", (email_norm,)):
            print(f"REFUSED: User already exists for {email_norm}.", file=sys.stderr)
            return 1

        uid = str(uuid.uuid4())
        now_iso = datetime.now(UTC).isoformat()
        password_hash = container.passwords.hash_password(password)
        # Generate a fresh 160-bit (32-char base32) TOTP secret
        totp_secret = pyotp.random_base32(length=32)
        enc = container.crypto.encrypt_column_text(totp_secret, aad=f"users:totp:{uid}")
        container.db.execute(
            """
            INSERT INTO users (
                id, email, email_verified, password_hash, full_name, role,
                phone_verified, totp_secret_ciphertext, totp_secret_iv, totp_secret_tag,
                totp_enabled, failed_login_attempts, trust_score, rating_count,
                status, dpdp_consent_at, marketing_consent, created_at, updated_at
            ) VALUES (?, ?, 1, ?, ?, 'admin', 0, ?, ?, ?, 1, 0, 5.0, 0, 'active', ?, 0, ?, ?)
            """,
            (
                uid,
                email_norm,
                password_hash,
                args.name.strip(),
                enc.ciphertext,
                enc.iv,
                enc.auth_tag,
                now_iso,
                now_iso,
                now_iso,
            ),
        )
        uri = pyotp.TOTP(totp_secret).provisioning_uri(name=email_norm, issuer_name="FindIt")
        print(f"Admin account created: {email_norm} (user_id={uid})")
        print(
            "Scan/import this TOTP URI into your authenticator app ONCE (it is NOT stored in plaintext):"
        )
        print(uri)
        return 0
    finally:
        container.db.close()


if __name__ == "__main__":
    raise SystemExit(main())
