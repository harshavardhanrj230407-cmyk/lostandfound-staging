"""Cross-platform launcher for Playwright E2E backend server (isolated temp SQLite DB)."""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))


def main() -> None:
    tmp_dir = Path(tempfile.gettempdir()) / "findit_e2e"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    db_file = tmp_dir / "findit_e2e.db"
    upload_dir = tmp_dir / "private_uploads"
    cookie_cache = tmp_dir / "role_cookies.json"
    if cookie_cache.exists():
        cookie_cache.unlink()
    if db_file.exists():
        db_file.unlink()
    for suffix in ("-wal", "-shm"):
        sidecar = Path(f"{db_file}{suffix}")
        if sidecar.exists():
            sidecar.unlink()

    os.environ["FINDIT_ENV"] = "development"
    os.environ["FINDIT_DATABASE_URL"] = f"sqlite:///{db_file.as_posix()}"
    os.environ["FINDIT_LOCAL_STORAGE_DIR"] = str(upload_dir)
    os.environ["FINDIT_ALLOW_EPHEMERAL_DEV_SECRETS"] = "true"
    os.environ["FINDIT_COOKIE_SECURE"] = "false"
    os.environ["FINDIT_CAPTCHA_PROVIDER"] = "dev"
    os.environ["FINDIT_EMAIL_PROVIDER"] = "dev"
    os.environ["FINDIT_SMS_PROVIDER"] = "mock"
    os.environ["FINDIT_EMBEDDING_BACKEND"] = "deterministic"
    os.environ["FINDIT_LLM_PROVIDER"] = "none"
    os.environ["FINDIT_REQUIRE_ADMIN_APPROVAL"] = "true"
    os.environ["FINDIT_EXPOSE_DEBUG_TOKENS"] = "true"
    os.environ["FINDIT_CORS_ORIGINS"] = "http://localhost:3000,http://127.0.0.1:3000"
    os.environ["FINDIT_FRONTEND_ORIGIN"] = "http://localhost:3000"

    from scripts.seed_dev import seed

    seed()

    import uvicorn

    uvicorn.run("app.main:app", host="127.0.0.1", port=8000, log_level="warning")


if __name__ == "__main__":
    main()
