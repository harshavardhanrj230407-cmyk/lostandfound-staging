"""Private object storage adapter + HMAC-signed expiring media URLs.

Images are NEVER stored under a public static folder. Every retrieval goes through
an authorized API endpoint validating both:
1. A short-lived HMAC-SHA256 signature bound to (image_id, viewer_user_id, expires_at)
2. Server-side object-level authorization (uploader, matched/verified party, or moderator/admin)
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from pathlib import Path


class StorageAccessError(ValueError):
    """Raised when signed URL validation or storage lookup fails."""


class PrivateMediaStorage:
    """Private local disk or S3-compatible bucket storage for sanitized images."""

    def __init__(
        self,
        backend: str,
        local_dir: Path,
        signing_secret: str,
        signed_url_ttl_seconds: int = 300,
        s3_bucket: str | None = None,
        s3_endpoint_url: str | None = None,
        s3_region: str = "ap-south-1",
        s3_access_key_id: str | None = None,
        s3_secret_access_key: str | None = None,
    ) -> None:
        if backend not in {"local", "s3"}:
            raise ValueError("Storage backend must be 'local' or 's3'.")
        if backend == "s3" and not s3_bucket:
            raise ValueError("An S3 bucket is required for S3 storage.")
        self._backend = backend
        self._local_dir = local_dir
        self._signing_secret = signing_secret.encode("utf-8")
        self._ttl = signed_url_ttl_seconds
        self._s3_bucket = s3_bucket
        self._s3_endpoint_url = s3_endpoint_url
        self._s3_region = s3_region
        self._s3_client = None

        if self._backend == "local":
            self._local_dir.mkdir(parents=True, exist_ok=True)
        elif self._backend == "s3":
            import boto3  # type: ignore

            client_options = {
                "endpoint_url": self._s3_endpoint_url,
                "region_name": self._s3_region,
            }
            if s3_access_key_id and s3_secret_access_key:
                client_options.update(
                    {
                        "aws_access_key_id": s3_access_key_id,
                        "aws_secret_access_key": s3_secret_access_key,
                    }
                )
            self._s3_client = boto3.client("s3", **client_options)

    def put_object(self, prefix: str, ext: str, data: bytes) -> str:
        safe_prefix = "".join(c for c in prefix if c.isalnum() or c in {"-", "_", "/"}).strip("/")
        key = f"{safe_prefix}/{secrets.token_hex(16)}.{ext}"
        if self._backend == "s3":
            if self._s3_client is None or self._s3_bucket is None:
                raise StorageAccessError("S3 storage is not configured.")
            self._s3_client.put_object(
                Bucket=self._s3_bucket,
                Key=key,
                Body=data,
                ServerSideEncryption="AES256",
            )
            return key

        target = (self._local_dir / key).resolve()
        if not str(target).startswith(str(self._local_dir)):
            raise StorageAccessError("Path traversal rejected.")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return key

    def get_object(self, key: str) -> bytes:
        if self._backend == "s3":
            if self._s3_client is None or self._s3_bucket is None:
                raise StorageAccessError("S3 storage is not configured.")
            resp = self._s3_client.get_object(Bucket=self._s3_bucket, Key=key)
            return bytes(resp["Body"].read())

        target = (self._local_dir / key).resolve()
        if not str(target).startswith(str(self._local_dir)) or not target.exists():
            raise StorageAccessError("Media object not found.")
        return target.read_bytes()

    def delete_object(self, key: str) -> None:
        if self._backend == "s3":
            if self._s3_client is None or self._s3_bucket is None:
                raise StorageAccessError("S3 storage is not configured.")
            self._s3_client.delete_object(Bucket=self._s3_bucket, Key=key)
            return

        target = (self._local_dir / key).resolve()
        if str(target).startswith(str(self._local_dir)) and target.exists():
            target.unlink()

    def sign_media_url(
        self, image_id: str, viewer_user_id: str, ttl_seconds: int | None = None
    ) -> str:
        exp = int(time.time()) + (ttl_seconds or self._ttl)
        msg = f"{image_id}:{viewer_user_id}:{exp}".encode()
        sig = hmac.new(self._signing_secret, msg, hashlib.sha256).hexdigest()
        return f"/api/v1/media/{image_id}?exp={exp}&sig={sig}"

    def verify_media_signature(
        self, image_id: str, viewer_user_id: str, exp: int, sig: str
    ) -> bool:
        if int(time.time()) > exp:
            return False
        msg = f"{image_id}:{viewer_user_id}:{exp}".encode()
        expected = hmac.new(self._signing_secret, msg, hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected, sig)
