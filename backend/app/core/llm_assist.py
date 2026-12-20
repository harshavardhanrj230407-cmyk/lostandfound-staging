"""Optional LLM verification assist with strict redaction guard.

External LLM verification stays OFF by default (FINDIT_LLM_PROVIDER=none).
This module provides a redaction layer ensuring no private proof text, serial
numbers, emails, phone numbers, or government IDs can leave the process.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b")
_PHONE_RE = re.compile(r"(?:\+?\d[\d\s\-]{7,}\d)")
_AADHAAR_RE = re.compile(r"\b\d{4}[\s\-]?\d{4}[\s\-]?\d{4}\b")
_PAN_RE = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b", re.IGNORECASE)
_ALNUM_CODE_RE = re.compile(r"\b(?=[A-Za-z0-9]*\d)(?=[A-Za-z0-9]*[A-Za-z])[A-Za-z0-9]{4,12}\b")
_NUMBER_RUN_RE = re.compile(r"\b\d{4,}\b")


@dataclass(frozen=True)
class RedactedPayload:
    text: str
    redaction_count: int
    blocked_private_terms: int


def redact_private_text(
    text: str,
    private_values: list[str] | None = None,
) -> RedactedPayload:
    """Redact PII and private proof tokens before any external processing."""
    if not text:
        return RedactedPayload(text="", redaction_count=0, blocked_private_terms=0)

    redacted = text
    count = 0
    blocked_terms = 0

    for val in private_values or []:
        cleaned = (val or "").strip()
        if len(cleaned) >= 2:
            pattern = re.compile(re.escape(cleaned), re.IGNORECASE)
            redacted, n = pattern.subn("[REDACTED_PROOF]", redacted)
            if n:
                blocked_terms += n
                count += n

    for regex, token in (
        (_EMAIL_RE, "[REDACTED_EMAIL]"),
        (_AADHAAR_RE, "[REDACTED_ID]"),
        (_PAN_RE, "[REDACTED_ID]"),
        (_PHONE_RE, "[REDACTED_PHONE]"),
        (_ALNUM_CODE_RE, "[REDACTED_CODE]"),
        (_NUMBER_RUN_RE, "[REDACTED_NUM]"),
    ):
        redacted, n = regex.subn(token, redacted)
        count += n

    return RedactedPayload(
        text=redacted, redaction_count=count, blocked_private_terms=blocked_terms
    )


class LlmAssistAdapter:
    """No-op LLM assist adapter when FINDIT_LLM_PROVIDER=none."""

    def __init__(self, provider: str = "none") -> None:
        self._provider = provider.strip().lower()

    @property
    def enabled(self) -> bool:
        return self._provider != "none"

    def evaluate_similarity(
        self,
        expected_prompt_label: str,
        claimant_answer: str,
        private_values: list[str] | None = None,
    ) -> dict[str, object]:
        """Never sends private proof text outside the process.

        When ``provider == 'none'`` (default), returns ``disabled=True`` with no
        outbound network calls.
        """
        redacted = redact_private_text(claimant_answer, private_values=private_values)
        if not self.enabled:
            return {
                "enabled": False,
                "provider": "none",
                "score": None,
                "redaction_count": redacted.redaction_count,
                "blocked_private_terms": redacted.blocked_private_terms,
                "external_call_made": False,
            }
        raise RuntimeError(
            "External LLM verification calls are blocked until a reviewed, "
            "data-processing-agreement provider is enabled."
        )
