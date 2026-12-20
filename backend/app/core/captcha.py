"""CAPTCHA verification adapter (Turnstile / reCAPTCHA / test-safe dev mode).

In production, FINDIT_CAPTCHA_PROVIDER must be 'turnstile' or 'recaptcha' and
requests are verified server-side against the provider's siteverify endpoint.
In development/test mode ('dev'), tokens starting with 'invalid' or empty tokens
are rejected so anti-bot controls remain testable without external internet calls.
"""

from __future__ import annotations

import httpx


class CaptchaVerificationError(ValueError):
    """Raised when CAPTCHA verification fails."""


class CaptchaVerifier:
    def __init__(self, provider: str, secret: str | None) -> None:
        self._provider = provider
        self._secret = secret

    def verify(self, token: str | None, remote_ip: str | None = None) -> None:
        if not token or not token.strip():
            raise CaptchaVerificationError("CAPTCHA token is required.")

        cleaned = token.strip()
        if self._provider == "dev":
            if (
                cleaned.lower().startswith("invalid")
                or cleaned.lower() == "bot"
                or len(cleaned) < 4
            ):
                raise CaptchaVerificationError("CAPTCHA verification failed.")
            return

        if not self._secret:
            raise CaptchaVerificationError("CAPTCHA secret is not configured.")

        if self._provider == "turnstile":
            url = "https://challenges.cloudflare.com/turnstile/v0/siteverify"
        elif self._provider == "recaptcha":
            url = "https://www.google.com/recaptcha/api/siteverify"
        else:
            raise CaptchaVerificationError(f"Unsupported CAPTCHA provider: {self._provider}")

        payload = {"secret": self._secret, "response": cleaned}
        if remote_ip:
            payload["remoteip"] = remote_ip
        try:
            resp = httpx.post(url, data=payload, timeout=5.0)
            resp.raise_for_status()
            data = resp.json()
        except Exception as exc:
            raise CaptchaVerificationError("CAPTCHA service unreachable.") from exc

        if not data.get("success"):
            raise CaptchaVerificationError("CAPTCHA challenge failed.")
