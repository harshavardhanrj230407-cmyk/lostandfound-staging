"""Authentication, MFA (TOTP), rotating refresh tokens, and account lockout service."""

from __future__ import annotations

import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from app.core.captcha import CaptchaVerificationError
from app.core.container import AppContainer
from app.core.email import EmailDeliveryError
from app.core.security import sha256_hex, utcnow
from app.core.sms import SmsDeliveryError


class AuthError(Exception):
    def __init__(
        self, message: str, status_code: int = 400, extra: dict[str, Any] | None = None
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.extra = extra or {}


def _generate_numeric_otp(digits: int = 6) -> str:
    return "".join(str(secrets.randbelow(10)) for _ in range(digits))


class AuthService:
    def __init__(self, container: AppContainer) -> None:
        self._c = container

    def signup(
        self,
        email: str,
        password: str,
        full_name: str,
        phone: str | None,
        dpdp_consent: bool,
        marketing_consent: bool,
        captcha_token: str,
        ip_address: str | None,
        user_agent: str | None,
    ) -> dict[str, Any]:
        try:
            self._c.captcha.verify(captcha_token, ip_address)
        except CaptchaVerificationError as exc:
            raise AuthError(str(exc), status_code=400) from exc

        if not dpdp_consent:
            raise AuthError("Privacy consent under DPDP Act is required.", status_code=400)

        existing = self._c.db.fetchone("SELECT id FROM users WHERE email = ?", (email,))
        if existing:
            raise AuthError("An account with this email already exists.", status_code=409)

        try:
            password_hash = self._c.passwords.hash_password(password)
        except ValueError as exc:
            raise AuthError(str(exc), status_code=400) from exc

        user_id = str(uuid.uuid4())
        now = utcnow()
        now_iso = now.isoformat()

        phone_ct = phone_iv = phone_tag = phone_hmac = None
        if phone and phone.strip():
            cleaned_phone = phone.strip()
            enc = self._c.crypto.encrypt_column_text(cleaned_phone, aad=f"users:phone:{user_id}")
            phone_ct, phone_iv, phone_tag = enc.ciphertext, enc.iv, enc.auth_tag
            phone_hmac = self._c.crypto.blind_index(cleaned_phone)

        otp_code = _generate_numeric_otp(6)
        otp_id = str(uuid.uuid4())
        expires_iso = (now + timedelta(minutes=15)).isoformat()
        try:
            self._c.email.send_verification_code(email, otp_code)
        except EmailDeliveryError as exc:
            raise AuthError(
                "Verification email could not be sent. Please retry later.", status_code=503
            ) from exc

        self._c.db.execute(
            """
            INSERT INTO users (
                id, email, email_verified, password_hash, full_name, role,
                phone_ciphertext, phone_iv, phone_tag, phone_key_version, phone_hmac, phone_verified,
                totp_enabled, failed_login_attempts, trust_score, rating_count,
                status, dpdp_consent_at, marketing_consent, created_at, updated_at
            ) VALUES (?, ?, 0, ?, ?, 'user', ?, ?, ?, 1, ?, 0, 0, 0, 5.0, 0, 'active', ?, ?, ?, ?)
            """,
            (
                user_id,
                email,
                password_hash,
                full_name.strip(),
                phone_ct,
                phone_iv,
                phone_tag,
                phone_hmac,
                now_iso,
                1 if marketing_consent else 0,
                now_iso,
                now_iso,
            ),
        )

        self._c.db.execute(
            """
            INSERT INTO otp_challenges (id, user_id, channel, code_hash, attempts, expires_at, created_at)
            VALUES (?, ?, 'email', ?, 0, ?, ?)
            """,
            (otp_id, user_id, sha256_hex(f"email:{user_id}:{otp_code}"), expires_iso, now_iso),
        )
        self._c.audit.log(
            action="auth.signup",
            resource_type="user",
            resource_id=user_id,
            actor_user_id=user_id,
            actor_role="user",
            ip_address=ip_address,
            user_agent=user_agent,
            metadata={"email": email},
        )

        resp: dict[str, Any] = {
            "user_id": user_id,
            "email": email,
            "email_verified": False,
            "message": "Account created. Please verify your email using the 6-digit verification code.",
        }
        if self._c.settings.expose_debug_tokens:
            resp["debug_email_otp"] = otp_code
        return resp

    def verify_email(
        self,
        email: str,
        otp_code: str,
        ip_address: str | None,
        user_agent: str | None,
    ) -> dict[str, Any]:
        user = self._c.db.fetchone(
            "SELECT id, email_verified, status FROM users WHERE email = ?", (email.strip().lower(),)
        )
        if not user:
            raise AuthError("Invalid email or verification code.", status_code=400)
        if user["status"] != "active":
            raise AuthError("Account is not active.", status_code=403)
        if user["email_verified"]:
            return {"verified": True, "message": "Email already verified."}

        challenge = self._c.db.fetchone(
            """
            SELECT * FROM otp_challenges
            WHERE user_id = ? AND channel = 'email' AND consumed_at IS NULL
            ORDER BY created_at DESC LIMIT 1
            """,
            (user["id"],),
        )
        if not challenge:
            raise AuthError("No active verification code found.", status_code=400)
        if challenge["attempts"] >= 5:
            raise AuthError("Too many failed OTP attempts. Request a new code.", status_code=429)
        if datetime.fromisoformat(challenge["expires_at"]) < utcnow():
            raise AuthError("Verification code expired.", status_code=400)

        expected_hash = sha256_hex(f"email:{user['id']}:{otp_code.strip()}")
        if expected_hash != challenge["code_hash"]:
            self._c.db.execute(
                "UPDATE otp_challenges SET attempts = attempts + 1 WHERE id = ?",
                (challenge["id"],),
            )
            raise AuthError("Invalid email or verification code.", status_code=400)

        now_iso = utcnow().isoformat()
        self._c.db.execute(
            "UPDATE otp_challenges SET consumed_at = ? WHERE id = ?", (now_iso, challenge["id"])
        )
        self._c.db.execute(
            "UPDATE users SET email_verified = 1, updated_at = ? WHERE id = ?",
            (now_iso, user["id"]),
        )
        self._c.audit.log(
            action="auth.email.verified",
            resource_type="user",
            resource_id=user["id"],
            actor_user_id=user["id"],
            actor_role="user",
            ip_address=ip_address,
            user_agent=user_agent,
        )
        return {"verified": True, "message": "Email verified successfully."}

    def resend_email_verification(
        self,
        email: str,
        ip_address: str | None,
        user_agent: str | None,
    ) -> dict[str, Any]:
        normalized = email.strip().lower()
        generic_msg = (
            "If an unverified account exists for this email, a new verification code has been sent."
        )
        user = self._c.db.fetchone(
            "SELECT id, email_verified, status FROM users WHERE email = ?", (normalized,)
        )
        if not user or user["status"] != "active" or user["email_verified"]:
            return {"sent": True, "message": generic_msg}

        now = utcnow()
        last = self._c.db.fetchone(
            """
            SELECT created_at FROM otp_challenges
            WHERE user_id = ? AND channel = 'email'
            ORDER BY created_at DESC LIMIT 1
            """,
            (user["id"],),
        )
        if last and (now - datetime.fromisoformat(last["created_at"])).total_seconds() < 60:
            raise AuthError(
                "Please wait at least 60 seconds before requesting another verification code.",
                status_code=429,
                extra={"retry_after_seconds": 60},
            )

        otp_code = _generate_numeric_otp(6)
        try:
            self._c.email.send_verification_code(normalized, otp_code)
        except EmailDeliveryError as exc:
            raise AuthError(
                "Verification email could not be sent. Please retry later.", status_code=503
            ) from exc

        now_iso = now.isoformat()
        self._c.db.execute(
            "UPDATE otp_challenges SET consumed_at = ? WHERE user_id = ? AND channel = 'email' AND consumed_at IS NULL",
            (now_iso, user["id"]),
        )
        self._c.db.execute(
            """
            INSERT INTO otp_challenges (id, user_id, channel, code_hash, attempts, expires_at, created_at)
            VALUES (?, ?, 'email', ?, 0, ?, ?)
            """,
            (
                str(uuid.uuid4()),
                user["id"],
                sha256_hex(f"email:{user['id']}:{otp_code}"),
                (now + timedelta(minutes=15)).isoformat(),
                now_iso,
            ),
        )
        self._c.audit.log(
            action="auth.email.resend",
            resource_type="user",
            resource_id=user["id"],
            actor_user_id=user["id"],
            actor_role="user",
            ip_address=ip_address,
            user_agent=user_agent,
        )
        resp: dict[str, Any] = {"sent": True, "message": generic_msg}
        if self._c.settings.expose_debug_tokens:
            resp["debug_email_otp"] = otp_code
        return resp

    def login(
        self,
        email: str,
        password: str,
        totp_code: str | None,
        ip_address: str | None,
        user_agent: str | None,
    ) -> dict[str, Any]:
        normalized_email = email.strip().lower()
        user = self._c.db.fetchone("SELECT * FROM users WHERE email = ?", (normalized_email,))
        if not user:
            self._c.audit.log(
                action="auth.login.failed",
                resource_type="user",
                resource_id="unknown",
                actor_role="anonymous",
                ip_address=ip_address,
                user_agent=user_agent,
                metadata={"reason": "unknown_email"},
            )
            raise AuthError("Invalid email or password.", status_code=401)

        now = utcnow()
        if user["locked_until"]:
            locked_until = datetime.fromisoformat(user["locked_until"])
            if locked_until > now:
                retry_secs = max(1, int((locked_until - now).total_seconds()))
                raise AuthError(
                    f"Account temporarily locked due to repeated failed logins. Retry in {retry_secs}s.",
                    status_code=423,
                    extra={"retry_after_seconds": retry_secs},
                )

        if user["status"] != "active":
            raise AuthError("Account is suspended or deleted.", status_code=403)

        if not self._c.passwords.verify_password(user["password_hash"], password):
            attempts = int(user["failed_login_attempts"]) + 1
            locked_until_iso = None
            if attempts >= 5:
                # Exponential backoff: 60s, 120s, 240s, ... capped at 24h
                backoff = min(86400, 60 * (2 ** (attempts - 5)))
                locked_until_iso = (now + timedelta(seconds=backoff)).isoformat()
            self._c.db.execute(
                "UPDATE users SET failed_login_attempts = ?, locked_until = ?, updated_at = ? WHERE id = ?",
                (attempts, locked_until_iso, now.isoformat(), user["id"]),
            )
            self._c.audit.log(
                action="auth.login.failed",
                resource_type="user",
                resource_id=user["id"],
                actor_user_id=user["id"],
                actor_role=user["role"],
                ip_address=ip_address,
                user_agent=user_agent,
                metadata={"attempts": attempts, "locked": locked_until_iso is not None},
            )
            raise AuthError("Invalid email or password.", status_code=401)

        if not user["email_verified"]:
            raise AuthError("Email verification required before signing in.", status_code=403)

        mfa_verified = False
        if user["totp_enabled"]:
            if not totp_code:
                raise AuthError(
                    "MFA verification code required.", status_code=401, extra={"mfa_required": True}
                )
            secret = self._c.crypto.decrypt_column_text(
                user["totp_secret_ciphertext"],
                user["totp_secret_iv"],
                user["totp_secret_tag"],
                aad=f"users:totp:{user['id']}",
            )
            if not self._c.totp.verify_code(secret, totp_code):
                attempts = int(user["failed_login_attempts"]) + 1
                self._c.db.execute(
                    "UPDATE users SET failed_login_attempts = ?, updated_at = ? WHERE id = ?",
                    (attempts, now.isoformat(), user["id"]),
                )
                self._c.audit.log(
                    action="auth.login.mfa_failed",
                    resource_type="user",
                    resource_id=user["id"],
                    actor_user_id=user["id"],
                    actor_role=user["role"],
                    ip_address=ip_address,
                    user_agent=user_agent,
                )
                raise AuthError("Invalid MFA code.", status_code=401, extra={"mfa_required": True})
            mfa_verified = True

        # Reset lockout counters on successful login
        self._c.db.execute(
            "UPDATE users SET failed_login_attempts = 0, locked_until = NULL, updated_at = ? WHERE id = ?",
            (now.isoformat(), user["id"]),
        )

        tokens = self._issue_session_tokens(
            user_id=user["id"],
            role=user["role"],
            mfa_verified=mfa_verified,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        self._c.audit.log(
            action="auth.login.success",
            resource_type="user",
            resource_id=user["id"],
            actor_user_id=user["id"],
            actor_role=user["role"],
            ip_address=ip_address,
            user_agent=user_agent,
            metadata={"mfa_verified": mfa_verified},
        )
        return {
            **tokens,
            "user": self._safe_user_summary(user),
            "requires_mfa_enrollment": (user["role"] == "admin" and not mfa_verified),
        }

    def _issue_session_tokens(
        self,
        user_id: str,
        role: str,
        mfa_verified: bool,
        ip_address: str | None,
        user_agent: str | None,
        family_id: str | None = None,
    ) -> dict[str, str]:
        now = utcnow()
        access_token = self._c.jwt.create_access_token(
            user_id=user_id,
            role=role,
            mfa_verified=mfa_verified,
        )
        raw_refresh = secrets.token_urlsafe(36)
        refresh_id = str(uuid.uuid4())
        token_family = family_id or str(uuid.uuid4())
        expires_at = (now + timedelta(days=self._c.settings.refresh_token_ttl_days)).isoformat()

        self._c.db.execute(
            """
            INSERT INTO refresh_tokens (
                id, user_id, token_family_id, token_hash, expires_at, user_agent, ip_address, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                refresh_id,
                user_id,
                token_family,
                sha256_hex(raw_refresh),
                expires_at,
                (user_agent or "")[:250] or None,
                ip_address,
                now.isoformat(),
            ),
        )
        csrf_token = self._c.csrf.issue_token(session_binding=user_id)
        return {
            "access_token": access_token,
            "refresh_token": raw_refresh,
            "refresh_token_id": refresh_id,
            "csrf_token": csrf_token,
        }

    def refresh_session(
        self,
        raw_refresh_token: str | None,
        ip_address: str | None,
        user_agent: str | None,
    ) -> dict[str, Any]:
        if not raw_refresh_token:
            raise AuthError("Missing refresh token.", status_code=401)

        token_hash = sha256_hex(raw_refresh_token)
        record = self._c.db.fetchone(
            "SELECT * FROM refresh_tokens WHERE token_hash = ?", (token_hash,)
        )
        if not record:
            raise AuthError("Invalid refresh token.", status_code=401)

        now = utcnow()
        if record["revoked_at"] is not None:
            # Refresh token replay/reuse detected -> revoke entire token family
            self._c.db.execute(
                "UPDATE refresh_tokens SET revoked_at = ? WHERE token_family_id = ? AND revoked_at IS NULL",
                (now.isoformat(), record["token_family_id"]),
            )
            self._c.audit.log(
                action="auth.refresh.reuse_detected",
                resource_type="refresh_token",
                resource_id=record["token_family_id"],
                actor_user_id=record["user_id"],
                actor_role="user",
                ip_address=ip_address,
                user_agent=user_agent,
                metadata={"compromised_token_id": record["id"]},
            )
            raise AuthError(
                "Refresh token reuse detected. Session family revoked.", status_code=401
            )

        if datetime.fromisoformat(record["expires_at"]) < now:
            raise AuthError("Refresh token expired.", status_code=401)

        user = self._c.db.fetchone("SELECT * FROM users WHERE id = ?", (record["user_id"],))
        if not user or user["status"] != "active":
            raise AuthError("Account inactive.", status_code=403)

        new_tokens = self._issue_session_tokens(
            user_id=user["id"],
            role=user["role"],
            mfa_verified=bool(user["totp_enabled"]),
            ip_address=ip_address,
            user_agent=user_agent,
            family_id=record["token_family_id"],
        )
        self._c.db.execute(
            "UPDATE refresh_tokens SET revoked_at = ?, replaced_by_id = ? WHERE id = ?",
            (now.isoformat(), new_tokens["refresh_token_id"], record["id"]),
        )
        return {**new_tokens, "user": self._safe_user_summary(user)}

    def logout(
        self,
        raw_refresh_token: str | None,
        user_id: str | None,
        ip_address: str | None,
        access_token_jti: str | None = None,
        access_token_exp: int | None = None,
    ) -> None:
        now_iso = utcnow().isoformat()
        if access_token_jti and access_token_exp:
            expires_at = datetime.fromtimestamp(access_token_exp, tz=UTC).isoformat()
            self._c.db.execute(
                """
                INSERT INTO revoked_access_tokens (jti, expires_at) VALUES (?, ?)
                ON CONFLICT(jti) DO UPDATE SET expires_at = excluded.expires_at
                """,
                (access_token_jti, expires_at),
            )
        if raw_refresh_token:
            rec = self._c.db.fetchone(
                "SELECT token_family_id, user_id FROM refresh_tokens WHERE token_hash = ?",
                (sha256_hex(raw_refresh_token),),
            )
            if rec:
                self._c.db.execute(
                    "UPDATE refresh_tokens SET revoked_at = ? WHERE token_family_id = ? AND revoked_at IS NULL",
                    (now_iso, rec["token_family_id"]),
                )
                user_id = user_id or rec["user_id"]
        if user_id:
            self._c.audit.log(
                action="auth.logout",
                resource_type="user",
                resource_id=user_id,
                actor_user_id=user_id,
                actor_role="user",
                ip_address=ip_address,
            )

    def setup_mfa(self, user_id: str) -> dict[str, Any]:
        user = self._c.db.fetchone("SELECT id, email, role FROM users WHERE id = ?", (user_id,))
        if not user:
            raise AuthError("User not found.", status_code=404)
        secret = self._c.totp.generate_secret()
        enc = self._c.crypto.encrypt_column_text(secret, aad=f"users:totp:{user_id}")
        self._c.db.execute(
            """
            UPDATE users
            SET totp_secret_ciphertext = ?, totp_secret_iv = ?, totp_secret_tag = ?, totp_enabled = 0, updated_at = ?
            WHERE id = ?
            """,
            (enc.ciphertext, enc.iv, enc.auth_tag, utcnow().isoformat(), user_id),
        )
        uri = self._c.totp.provisioning_uri(secret, user["email"])
        return {"otpauth_uri": uri, "secret": secret}

    def enable_mfa(self, user_id: str, code: str, ip_address: str | None) -> dict[str, Any]:
        user = self._c.db.fetchone("SELECT * FROM users WHERE id = ?", (user_id,))
        if not user or not user["totp_secret_ciphertext"]:
            raise AuthError("Run MFA setup first.", status_code=400)
        secret = self._c.crypto.decrypt_column_text(
            user["totp_secret_ciphertext"],
            user["totp_secret_iv"],
            user["totp_secret_tag"],
            aad=f"users:totp:{user_id}",
        )
        if not self._c.totp.verify_code(secret, code):
            raise AuthError("Invalid TOTP code.", status_code=400)

        self._c.db.execute(
            "UPDATE users SET totp_enabled = 1, updated_at = ? WHERE id = ?",
            (utcnow().isoformat(), user_id),
        )
        self._c.audit.log(
            action="auth.mfa.enabled",
            resource_type="user",
            resource_id=user_id,
            actor_user_id=user_id,
            actor_role=user["role"],
            ip_address=ip_address,
        )
        # Re-issue short-lived JWT reflecting mfa=True
        access_token = self._c.jwt.create_access_token(
            user_id=user_id,
            role=user["role"],
            mfa_verified=True,
        )
        return {"totp_enabled": True, "access_token": access_token}

    def disable_mfa(self, user_id: str, code: str, ip_address: str | None) -> dict[str, Any]:
        user = self._c.db.fetchone("SELECT * FROM users WHERE id = ?", (user_id,))
        if not user or not user["totp_enabled"]:
            raise AuthError("MFA is not enabled.", status_code=400)
        if user["role"] == "admin":
            raise AuthError(
                "MFA is mandatory for admin accounts and cannot be disabled.", status_code=403
            )
        secret = self._c.crypto.decrypt_column_text(
            user["totp_secret_ciphertext"],
            user["totp_secret_iv"],
            user["totp_secret_tag"],
            aad=f"users:totp:{user_id}",
        )
        if not self._c.totp.verify_code(secret, code):
            raise AuthError("Invalid TOTP code.", status_code=400)
        self._c.db.execute(
            """
            UPDATE users
            SET totp_enabled = 0, totp_secret_ciphertext = NULL, totp_secret_iv = NULL, totp_secret_tag = NULL, updated_at = ?
            WHERE id = ?
            """,
            (utcnow().isoformat(), user_id),
        )
        self._c.audit.log(
            action="auth.mfa.disabled",
            resource_type="user",
            resource_id=user_id,
            actor_user_id=user_id,
            actor_role=user["role"],
            ip_address=ip_address,
        )
        return {"totp_enabled": False}

    def request_phone_otp(self, user_id: str, phone: str) -> dict[str, Any]:
        cleaned = phone.strip()
        now = utcnow()
        last = self._c.db.fetchone(
            """
            SELECT created_at FROM otp_challenges
            WHERE user_id = ? AND channel = 'phone'
            ORDER BY created_at DESC LIMIT 1
            """,
            (user_id,),
        )
        if last and (now - datetime.fromisoformat(last["created_at"])).total_seconds() < 60:
            raise AuthError(
                "Please wait at least 60 seconds before requesting another phone OTP.",
                status_code=429,
                extra={"retry_after_seconds": 60},
            )

        otp = _generate_numeric_otp(6)
        try:
            self._c.sms.send_otp(cleaned, otp)
        except SmsDeliveryError as exc:
            raise AuthError(str(exc), status_code=503) from exc

        enc = self._c.crypto.encrypt_column_text(cleaned, aad=f"users:phone:{user_id}")
        phone_hmac = self._c.crypto.blind_index(cleaned)
        now_iso = now.isoformat()
        self._c.db.execute(
            """
            UPDATE users
            SET phone_ciphertext = ?, phone_iv = ?, phone_tag = ?, phone_hmac = ?, phone_verified = 0, updated_at = ?
            WHERE id = ?
            """,
            (enc.ciphertext, enc.iv, enc.auth_tag, phone_hmac, now_iso, user_id),
        )
        self._c.db.execute(
            "UPDATE otp_challenges SET consumed_at = ? WHERE user_id = ? AND channel = 'phone' AND consumed_at IS NULL",
            (now_iso, user_id),
        )
        self._c.db.execute(
            """
            INSERT INTO otp_challenges (id, user_id, channel, code_hash, attempts, expires_at, created_at)
            VALUES (?, ?, 'phone', ?, 0, ?, ?)
            """,
            (
                str(uuid.uuid4()),
                user_id,
                sha256_hex(f"phone:{user_id}:{otp}"),
                (now + timedelta(minutes=10)).isoformat(),
                now_iso,
            ),
        )
        resp: dict[str, Any] = {
            "message": "Phone verification OTP issued.",
            "provider": self._c.sms.provider,
            "expires_in_seconds": 600,
        }
        if self._c.settings.expose_debug_tokens:
            resp["debug_phone_otp"] = otp
        return resp

    def verify_phone_otp(self, user_id: str, otp_code: str) -> dict[str, Any]:
        challenge = self._c.db.fetchone(
            """
            SELECT * FROM otp_challenges
            WHERE user_id = ? AND channel = 'phone' AND consumed_at IS NULL
            ORDER BY created_at DESC LIMIT 1
            """,
            (user_id,),
        )
        if not challenge:
            raise AuthError("No pending phone OTP.", status_code=400)
        if challenge["attempts"] >= 5:
            raise AuthError("Too many failed phone OTP attempts.", status_code=429)
        if datetime.fromisoformat(challenge["expires_at"]) < utcnow():
            raise AuthError("Phone OTP expired.", status_code=400)
        if sha256_hex(f"phone:{user_id}:{otp_code.strip()}") != challenge["code_hash"]:
            self._c.db.execute(
                "UPDATE otp_challenges SET attempts = attempts + 1 WHERE id = ?", (challenge["id"],)
            )
            raise AuthError("Invalid phone OTP.", status_code=400)
        now_iso = utcnow().isoformat()
        self._c.db.execute(
            "UPDATE otp_challenges SET consumed_at = ? WHERE id = ?", (now_iso, challenge["id"])
        )
        self._c.db.execute(
            "UPDATE users SET phone_verified = 1, updated_at = ? WHERE id = ?", (now_iso, user_id)
        )
        return {"phone_verified": True}

    @staticmethod
    def _safe_user_summary(user: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": user["id"],
            "email": user["email"],
            "full_name": user["full_name"],
            "role": user["role"],
            "email_verified": bool(user["email_verified"]),
            "phone_verified": bool(user["phone_verified"]),
            "totp_enabled": bool(user["totp_enabled"]),
            "trust_score": float(user["trust_score"]),
            "rating_count": int(user["rating_count"]),
        }
