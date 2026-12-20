"""SMS OTP delivery adapter selectable via FINDIT_SMS_PROVIDER."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

logger = logging.getLogger("findit.sms")


class SmsDeliveryError(RuntimeError):
    """Raised when an SMS provider cannot deliver an OTP."""


@dataclass
class MockSmsRecord:
    recipient: str
    code: str


class SmsSender:
    """Provider adapter for phone OTP delivery.

    Supported providers:
    - ``mock`` / ``dev``: records sent OTPs in memory for local dev/testing (no network).
    - ``none``: disables SMS delivery explicitly.
    - ``webhook``: sends to a configured HTTPS SMS gateway (requires URL + API key).
    """

    def __init__(
        self,
        provider: str = "dev",
        sender_id: str = "FINDIT",
        webhook_url: str | None = None,
        api_key: str | None = None,
    ) -> None:
        self._provider = provider.strip().lower()
        self._sender_id = sender_id
        self._webhook_url = webhook_url
        self._api_key = api_key
        self.sent_messages: list[MockSmsRecord] = []

    @property
    def provider(self) -> str:
        return self._provider

    def send_otp(self, phone: str, code: str) -> None:
        if self._provider in {"dev", "mock"}:
            self.sent_messages.append(MockSmsRecord(recipient=phone, code=code))
            logger.info("SMS OTP recorded via %s adapter (number redacted).", self._provider)
            return
        if self._provider == "none":
            raise SmsDeliveryError("SMS OTP delivery is disabled (FINDIT_SMS_PROVIDER=none).")
        if self._provider == "webhook":
            if not self._webhook_url or not self._api_key:
                raise SmsDeliveryError("SMS webhook provider requires URL and API key.")
            import httpx

            try:
                resp = httpx.post(
                    self._webhook_url,
                    headers={"Authorization": f"Bearer {self._api_key}"},
                    json={
                        "sender_id": self._sender_id,
                        "to": phone,
                        "message": f"Your FindIt verification code is {code}. It expires in 10 minutes.",
                    },
                    timeout=10.0,
                )
                resp.raise_for_status()
            except httpx.HTTPError as exc:
                raise SmsDeliveryError("SMS gateway failed to deliver the OTP.") from exc
            return
        raise SmsDeliveryError(f"Unsupported SMS provider: {self._provider!r}")


@dataclass
class SmsDeliveryResult:
    delivered: bool
    provider: str
    sent_count: int = field(default=0)
