"""Append-only tamper-evident audit logging service."""

from __future__ import annotations

import hashlib
import json
import threading
import uuid
from datetime import UTC, datetime
from typing import Any, ClassVar

from app.db.database import Database


class AuditService:
    """Writes hash-chained append-only records to `audit_logs`."""

    GENESIS_HASH = "0" * 64
    SAFE_METADATA_KEYS: ClassVar[set[str]] = {
        "attempts",
        "attempt_number",
        "matches_processed",
        "mfa_verified",
        "passed",
        "purged_access_tokens",
        "purged_chats",
        "purged_found_reports",
        "purged_lost_reports",
        "question_count",
        "locked",
    }

    def __init__(self, db: Database) -> None:
        self._db = db
        self._lock = threading.Lock()

    def log(
        self,
        action: str,
        resource_type: str,
        resource_id: str,
        actor_user_id: str | None = None,
        actor_role: str = "system",
        ip_address: str | None = None,
        user_agent: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> str:
        entry_id = str(uuid.uuid4())
        created_at = datetime.now(UTC).isoformat()
        safe_metadata = {
            key: value
            for key, value in (metadata or {}).items()
            if key in self.SAFE_METADATA_KEYS and isinstance(value, (bool, int))
        }
        safe_meta = json.dumps(safe_metadata, separators=(",", ":"), sort_keys=True)

        with self._lock:
            prev_row = self._db.fetchone(
                "SELECT entry_hash FROM audit_logs ORDER BY created_at DESC, rowid DESC LIMIT 1"
                if not self._db.is_postgres
                else "SELECT entry_hash FROM audit_logs ORDER BY created_at DESC LIMIT 1"
            )
            prev_hash = str(prev_row["entry_hash"]) if prev_row else self.GENESIS_HASH
            chain_input = "|".join(
                [
                    prev_hash,
                    entry_id,
                    actor_user_id or "",
                    actor_role,
                    action,
                    resource_type,
                    resource_id,
                    safe_meta,
                    created_at,
                ]
            )
            entry_hash = hashlib.sha256(chain_input.encode("utf-8")).hexdigest()

            self._db.execute(
                """
                INSERT INTO audit_logs (
                    id, actor_user_id, actor_role, action, resource_type, resource_id,
                    ip_address, user_agent, metadata_json, prev_hash, entry_hash, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    entry_id,
                    actor_user_id,
                    actor_role,
                    action,
                    resource_type,
                    resource_id,
                    None,
                    None,
                    safe_meta,
                    prev_hash,
                    entry_hash,
                    created_at,
                ),
            )
        return entry_id

    def verify_chain(self) -> tuple[bool, int]:
        rows = self._db.fetchall(
            "SELECT * FROM audit_logs ORDER BY created_at ASC, rowid ASC"
            if not self._db.is_postgres
            else "SELECT * FROM audit_logs ORDER BY created_at ASC"
        )
        expected_prev = self.GENESIS_HASH
        for row in rows:
            if row["prev_hash"] != expected_prev:
                return False, len(rows)
            chain_input = "|".join(
                [
                    row["prev_hash"],
                    row["id"],
                    row["actor_user_id"] or "",
                    row["actor_role"],
                    row["action"],
                    row["resource_type"],
                    row["resource_id"],
                    row["metadata_json"]
                    if isinstance(row["metadata_json"], str)
                    else json.dumps(row["metadata_json"], separators=(",", ":"), sort_keys=True),
                    str(row["created_at"]),
                ]
            )
            calc = hashlib.sha256(chain_input.encode("utf-8")).hexdigest()
            if calc != row["entry_hash"]:
                return False, len(rows)
            expected_prev = row["entry_hash"]
        return True, len(rows)
