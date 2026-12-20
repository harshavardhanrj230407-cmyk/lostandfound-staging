"""Malware scanning (ClamAV + signature fallback) and text/image content moderation."""

from __future__ import annotations

import re
import socket
import struct
from dataclasses import dataclass

EICAR_SIGNATURE = b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"
DANGEROUS_PAYLOAD_PATTERNS = (
    b"MZ\x90\x00",
    b"\x7fELF",
    b"<script",
    b"<?php",
)

PROHIBITED_TEXT_RE = re.compile(
    r"\b(porn|nsfw|nude|escort|cocaine|heroin|ransom|bitcoin\s+wallet|telegram\s+me|whatsapp\s+only\s+pay)\b",
    re.IGNORECASE,
)
URL_SPAM_RE = re.compile(r"https?://\S+", re.IGNORECASE)
CARD_NUMBER_RE = re.compile(r"\b(?:\d[ -]*?){13,19}\b")
AADHAAR_RE = re.compile(r"\b\d{4}\s?\d{4}\s?\d{4}\b")
PAN_RE = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")


class MalwareDetectedError(ValueError):
    """Raised when an upload fails malware/virus inspection."""


class ContentModerationError(ValueError):
    """Raised when text or media violates acceptable use / safety rules."""


@dataclass(frozen=True)
class MalwareScanResult:
    status: str  # 'clean' | 'infected' | 'skipped_unavailable'
    detail: str


@dataclass(frozen=True)
class TextModerationResult:
    allowed: bool
    flagged: bool
    warnings: list[str]
    reason: str | None = None


class MalwareScanner:
    """ClamAV TCP INSTREAM scanner with deterministic polyglot/EICAR fallback."""

    def __init__(self, host: str | None, port: int = 3310, required: bool = False) -> None:
        self._host = host
        self._port = port
        self._required = required

    def scan_bytes(self, payload: bytes) -> MalwareScanResult:
        # Fast local polyglot / EICAR signature check regardless of daemon
        if EICAR_SIGNATURE in payload:
            raise MalwareDetectedError("Malware detected (EICAR signature).")
        lower_head = payload[:2048].lower()
        for pat in DANGEROUS_PAYLOAD_PATTERNS:
            if pat.lower() in lower_head:
                raise MalwareDetectedError(
                    "Potentially malicious executable or script content rejected."
                )

        if not self._host:
            return MalwareScanResult(status="clean", detail="signature-check")

        try:
            with socket.create_connection((self._host, self._port), timeout=3.0) as sock:
                sock.sendall(b"zINSTREAM\x00")
                chunk_size = 8192
                for i in range(0, len(payload), chunk_size):
                    chunk = payload[i : i + chunk_size]
                    sock.sendall(struct.pack("!I", len(chunk)) + chunk)
                sock.sendall(struct.pack("!I", 0))
                resp = sock.recv(1024).decode("utf-8", errors="ignore").strip()
            if "FOUND" in resp:
                raise MalwareDetectedError(f"ClamAV flagged upload: {resp}")
            if "OK" in resp:
                return MalwareScanResult(status="clean", detail="clamav")
        except MalwareDetectedError:
            raise
        except OSError as exc:
            if self._required:
                raise MalwareDetectedError("Mandatory ClamAV scanner is unavailable.") from exc
            return MalwareScanResult(
                status="skipped_unavailable", detail="clamav-unreachable-fallback-clean"
            )

        return MalwareScanResult(status="clean", detail="clamav")


class TextModerator:
    """Server-side moderation and accidental-PII guard for public report text & chat."""

    @staticmethod
    def moderate_public_report(text: str) -> TextModerationResult:
        warnings: list[str] = []
        if PROHIBITED_TEXT_RE.search(text):
            return TextModerationResult(
                allowed=False,
                flagged=True,
                warnings=[],
                reason="Prohibited, abusive, or scam-like language detected.",
            )
        urls = URL_SPAM_RE.findall(text)
        if len(urls) >= 2:
            return TextModerationResult(
                allowed=False,
                flagged=True,
                warnings=[],
                reason="Multiple external links are not permitted in public listings.",
            )
        flagged = False
        if CARD_NUMBER_RE.search(text) or AADHAAR_RE.search(text) or PAN_RE.search(text):
            flagged = True
            warnings.append(
                "Potential government ID or payment card number detected in text; "
                "sensitive identifiers belong only in encrypted Private Proof Details."
            )
        if urls:
            flagged = True
            warnings.append("External URL detected and flagged for anti-spam review.")
        return TextModerationResult(allowed=True, flagged=flagged, warnings=warnings)

    @staticmethod
    def mask_sensitive_numbers(text: str) -> str:
        masked = CARD_NUMBER_RE.sub("[REDACTED-NUMBER]", text)
        masked = AADHAAR_RE.sub("[REDACTED-ID]", masked)
        masked = PAN_RE.sub("[REDACTED-PAN]", masked)
        return masked

    @staticmethod
    def moderate_chat_message(text: str) -> TextModerationResult:
        if PROHIBITED_TEXT_RE.search(text):
            return TextModerationResult(
                allowed=False,
                flagged=True,
                warnings=[],
                reason="Message blocked by safety policy (scam or prohibited terms).",
            )
        urls = URL_SPAM_RE.findall(text)
        return TextModerationResult(
            allowed=True,
            flagged=bool(urls),
            warnings=["Be cautious of external links and never pay in advance."] if urls else [],
        )
