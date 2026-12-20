"""Cryptographic primitives: KMS Envelope Encryption (AES-256-GCM) and Column PII encryption.

Design choices:
- Every encrypted payload uses a fresh 96-bit CSPRNG nonce (`os.urandom(12)`).
- AES-256-GCM authenticated encryption binds Associated Authenticated Data (AAD)
  such as `table:record_id:owner_id` so ciphertexts cannot be swapped between records.
- High-sensitivity blobs (private proofs, verification questions, chat messages)
  use envelope encryption: a per-record 256-bit Data Encryption Key (DEK) wrapped
  by the KMS Key Encryption Key (KEK), supporting future key rotation via key_version.
- Column-level PII (phone, exact address, held-at details) uses AES-256-GCM + optional
  HMAC-SHA256 blind indexing for lookup without storing plaintext.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
from dataclasses import dataclass
from typing import Any, Protocol

from cryptography.hazmat.primitives.ciphers.aead import AESGCM


class KMSProvider(Protocol):
    """Abstract KMS key-wrapping interface (local envelope or cloud KMS)."""

    current_key_version: int

    def wrap_dek(self, plaintext_dek: bytes, context: bytes) -> tuple[bytes, int]:
        """Encrypt/wrap a 32-byte DEK under the master KEK."""
        ...

    def unwrap_dek(self, wrapped_dek: bytes, key_version: int, context: bytes) -> bytes:
        """Decrypt/unwrap a wrapped DEK."""
        ...


class LocalEnvelopeKMS:
    """AES-256-GCM key wrapper simulating KMS wrap/unwrap using an env master key."""

    def __init__(self, master_keys_by_version: dict[int, bytes], current_version: int = 1) -> None:
        if current_version not in master_keys_by_version:
            raise ValueError("current_version missing from master_keys_by_version")
        for ver, key in master_keys_by_version.items():
            if len(key) != 32:
                raise ValueError(f"Master key v{ver} must be 32 bytes")
        self._keys = master_keys_by_version
        self.current_key_version = current_version

    def wrap_dek(self, plaintext_dek: bytes, context: bytes) -> tuple[bytes, int]:
        ver = self.current_key_version
        kek = AESGCM(self._keys[ver])
        iv = os.urandom(12)
        wrapped = iv + kek.encrypt(iv, plaintext_dek, context)
        return wrapped, ver

    def unwrap_dek(self, wrapped_dek: bytes, key_version: int, context: bytes) -> bytes:
        if key_version not in self._keys:
            raise ValueError(f"Unknown KEK key_version={key_version}")
        if len(wrapped_dek) < 28:
            raise ValueError("Invalid wrapped DEK length")
        iv = wrapped_dek[:12]
        ct = wrapped_dek[12:]
        kek = AESGCM(self._keys[key_version])
        return kek.decrypt(iv, ct, context)


@dataclass(frozen=True)
class EnvelopeCiphertext:
    ciphertext: bytes
    iv: bytes
    auth_tag: bytes
    wrapped_dek: bytes
    key_version: int


@dataclass(frozen=True)
class ColumnCiphertext:
    ciphertext: bytes
    iv: bytes
    auth_tag: bytes
    key_version: int


class CryptoService:
    """Unified envelope + column-level AES-256-GCM encryption service."""

    def __init__(self, kms: KMSProvider, pii_hmac_key: str, column_master_key: bytes) -> None:
        if len(column_master_key) != 32:
            raise ValueError("column_master_key must be 32 bytes")
        self._kms = kms
        self._pii_hmac_key = pii_hmac_key.encode("utf-8")
        self._column_key = column_master_key

    def encrypt_envelope_json(
        self, payload: dict[str, Any] | list[Any], aad: str
    ) -> EnvelopeCiphertext:
        aad_bytes = aad.encode("utf-8")
        dek = AESGCM.generate_key(bit_length=256)
        wrapped_dek, key_version = self._kms.wrap_dek(dek, aad_bytes)

        iv = os.urandom(12)
        plaintext = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
        sealed = AESGCM(dek).encrypt(iv, plaintext, aad_bytes)
        # AESGCM returns ciphertext || 16-byte tag
        ciphertext, auth_tag = sealed[:-16], sealed[-16:]
        return EnvelopeCiphertext(
            ciphertext=ciphertext,
            iv=iv,
            auth_tag=auth_tag,
            wrapped_dek=wrapped_dek,
            key_version=key_version,
        )

    def decrypt_envelope_json(
        self,
        ciphertext: bytes,
        iv: bytes,
        auth_tag: bytes,
        wrapped_dek: bytes,
        key_version: int,
        aad: str,
    ) -> Any:
        aad_bytes = aad.encode("utf-8")
        dek = self._kms.unwrap_dek(wrapped_dek, key_version, aad_bytes)
        plaintext = AESGCM(dek).decrypt(iv, ciphertext + auth_tag, aad_bytes)
        return json.loads(plaintext.decode("utf-8"))

    def encrypt_column_text(self, plaintext: str, aad: str) -> ColumnCiphertext:
        aad_bytes = aad.encode("utf-8")
        iv = os.urandom(12)
        sealed = AESGCM(self._column_key).encrypt(iv, plaintext.encode("utf-8"), aad_bytes)
        return ColumnCiphertext(
            ciphertext=sealed[:-16],
            iv=iv,
            auth_tag=sealed[-16:],
            key_version=self._kms.current_key_version,
        )

    def decrypt_column_text(
        self,
        ciphertext: bytes,
        iv: bytes,
        auth_tag: bytes,
        aad: str,
    ) -> str:
        aad_bytes = aad.encode("utf-8")
        plaintext = AESGCM(self._column_key).decrypt(iv, ciphertext + auth_tag, aad_bytes)
        return plaintext.decode("utf-8")

    def blind_index(self, value: str) -> str:
        normalized = value.strip().lower()
        return hmac.new(self._pii_hmac_key, normalized.encode("utf-8"), hashlib.sha256).hexdigest()
