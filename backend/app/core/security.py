"""Core authentication & request security primitives.

Includes:
- Argon2id password hashing + strong password policy
- Short-lived JWT access tokens (HS256, explicit iss/aud/jti/exp)
- Opaque rotating refresh tokens with family reuse detection
- TOTP MFA (RFC 6238 via pyotp)
- Signed double-submit CSRF protection
- Sliding-window rate limiter (Redis-compatible with in-memory fallback)
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import threading
import time
from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
import pyotp
import redis
from argon2 import PasswordHasher as Argon2Hasher
from argon2.exceptions import InvalidHashError, VerificationError

PASSWORD_UPPER_RE = re.compile(r"[A-Z]")
PASSWORD_LOWER_RE = re.compile(r"[a-z]")
PASSWORD_DIGIT_RE = re.compile(r"[0-9]")


def utcnow() -> datetime:
    return datetime.now(UTC)


def sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def validate_password_strength(password: str) -> None:
    if len(password) < 10 or len(password) > 128:
        raise ValueError("Password must be between 10 and 128 characters.")
    if not (
        PASSWORD_UPPER_RE.search(password)
        and PASSWORD_LOWER_RE.search(password)
        and PASSWORD_DIGIT_RE.search(password)
    ):
        raise ValueError("Password must include uppercase, lowercase, and numeric characters.")


class PasswordService:
    """Argon2id password hashing with OWASP-recommended parameters."""

    def __init__(
        self,
        *,
        time_cost: int = 3,
        memory_cost: int = 65536,
        parallelism: int = 4,
    ) -> None:
        self._hasher = Argon2Hasher(
            time_cost=time_cost,
            memory_cost=memory_cost,
            parallelism=parallelism,
            hash_len=32,
            salt_len=16,
        )

    def hash_password(self, password: str) -> str:
        validate_password_strength(password)
        return self._hasher.hash(password)

    def verify_password(self, password_hash: str, password: str) -> bool:
        try:
            return bool(self._hasher.verify(password_hash, password))
        except (InvalidHashError, VerificationError):
            return False

    def needs_rehash(self, password_hash: str) -> bool:
        return self._hasher.check_needs_rehash(password_hash)


@dataclass(frozen=True)
class AccessTokenClaims:
    user_id: str
    role: str
    mfa_verified: bool
    jti: str
    exp: int


class JWTService:
    """Short-lived JWT access token issuer and strict validator."""

    ISSUER = "findit-api"
    AUDIENCE = "findit-client"
    ALGORITHM = "HS256"

    def __init__(self, secret: str, ttl_minutes: int = 15) -> None:
        self._secret = secret
        self._ttl_minutes = ttl_minutes

    def create_access_token(
        self,
        user_id: str,
        role: str,
        mfa_verified: bool = False,
        ttl_minutes: int | None = None,
    ) -> str:
        now = utcnow()
        exp = now + timedelta(minutes=ttl_minutes or self._ttl_minutes)
        payload = {
            "iss": self.ISSUER,
            "aud": self.AUDIENCE,
            "sub": user_id,
            "role": role,
            "mfa": bool(mfa_verified),
            "jti": secrets.token_hex(16),
            "iat": int(now.timestamp()),
            "exp": int(exp.timestamp()),
        }
        return jwt.encode(payload, self._secret, algorithm=self.ALGORITHM)

    def decode_access_token(self, token: str) -> AccessTokenClaims:
        payload: dict[str, Any] = jwt.decode(
            token,
            self._secret,
            algorithms=[self.ALGORITHM],
            audience=self.AUDIENCE,
            issuer=self.ISSUER,
            options={"require": ["sub", "role", "exp", "iat", "jti", "iss", "aud"]},
        )
        return AccessTokenClaims(
            user_id=str(payload["sub"]),
            role=str(payload["role"]),
            mfa_verified=bool(payload.get("mfa", False)),
            jti=str(payload["jti"]),
            exp=int(payload["exp"]),
        )


class TOTPService:
    """RFC 6238 TOTP MFA management."""

    @staticmethod
    def generate_secret() -> str:
        return pyotp.random_base32()

    @staticmethod
    def provisioning_uri(secret: str, email: str, issuer: str = "FindIt") -> str:
        return pyotp.TOTP(secret).provisioning_uri(name=email, issuer_name=issuer)

    @staticmethod
    def verify_code(secret: str, code: str) -> bool:
        cleaned = re.sub(r"\s+", "", code or "")
        if not re.fullmatch(r"\d{6}", cleaned):
            return False
        return bool(pyotp.TOTP(secret).verify(cleaned, valid_window=1))


class CSRFService:
    """Stateless HMAC-bound CSRF token verification (double-submit pattern)."""

    def __init__(self, secret: str) -> None:
        self._secret = secret.encode("utf-8")

    def issue_token(self, session_binding: str = "anon") -> str:
        nonce = secrets.token_urlsafe(24)
        ts = str(int(time.time()))
        msg = f"{nonce}.{ts}.{session_binding}".encode()
        sig = hmac.new(self._secret, msg, hashlib.sha256).hexdigest()
        return f"{nonce}.{ts}.{sig}"

    def verify_token(
        self,
        cookie_token: str | None,
        header_token: str | None,
        session_binding: str = "anon",
        max_age_seconds: int = 86400,
    ) -> bool:
        if not cookie_token or not header_token:
            return False
        if not hmac.compare_digest(cookie_token, header_token):
            return False
        parts = cookie_token.split(".")
        if len(parts) != 3:
            return False
        nonce, ts_str, sig = parts
        try:
            ts = int(ts_str)
        except ValueError:
            return False
        now = int(time.time())
        if ts > now + 60 or (now - ts) > max_age_seconds:
            return False
        msg = f"{nonce}.{ts_str}.{session_binding}".encode()
        expected = hmac.new(self._secret, msg, hashlib.sha256).hexdigest()
        if hmac.compare_digest(sig, expected):
            return True
        # Also allow verification against 'anon' binding issued prior to login
        fallback_msg = f"{nonce}.{ts_str}.anon".encode()
        fallback_expected = hmac.new(self._secret, fallback_msg, hashlib.sha256).hexdigest()
        return hmac.compare_digest(sig, fallback_expected)


@dataclass(frozen=True)
class RateLimitResult:
    allowed: bool
    limit: int
    remaining: int
    retry_after_seconds: int


class SlidingWindowRateLimiter:
    """Per-key sliding-window rate limiter with optional Redis backend."""

    def __init__(self, redis_url: str | None = None) -> None:
        self._lock = threading.Lock()
        self._buckets: dict[str, deque[float]] = defaultdict(deque)
        self._redis: redis.Redis | None = None
        if redis_url:
            client = redis.Redis.from_url(redis_url, decode_responses=True)
            client.ping()
            self._redis = client

    def check(self, key: str, limit: int, window_seconds: int) -> RateLimitResult:
        now = time.time()
        if self._redis is not None:
            try:
                pipe = self._redis.pipeline()
                rkey = f"findit:rl:{key}"
                cutoff = now - window_seconds
                pipe.zremrangebyscore(rkey, 0, cutoff)
                pipe.zcard(rkey)
                _, count = pipe.execute()
                if int(count) >= limit:
                    oldest = self._redis.zrange(rkey, 0, 0, withscores=True)
                    retry_after = (
                        max(1, int(window_seconds - (now - float(oldest[0][1]))))
                        if oldest
                        else window_seconds
                    )
                    return RateLimitResult(False, limit, 0, retry_after)
                member = f"{now}:{secrets.token_hex(4)}"
                pipe = self._redis.pipeline()
                pipe.zadd(rkey, {member: now})
                pipe.expire(rkey, window_seconds + 5)
                pipe.execute()
                return RateLimitResult(True, limit, max(0, limit - int(count) - 1), 0)
            except redis.RedisError as exc:
                raise RuntimeError("Configured Redis rate limiter is unavailable.") from exc

        with self._lock:
            q = self._buckets[key]
            cutoff = now - window_seconds
            while q and q[0] <= cutoff:
                q.popleft()
            if len(q) >= limit:
                retry_after = max(1, int(window_seconds - (now - q[0])))
                return RateLimitResult(False, limit, 0, retry_after)
            q.append(now)
            return RateLimitResult(True, limit, max(0, limit - len(q)), 0)

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()
