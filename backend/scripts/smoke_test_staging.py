"""Post-deploy HTTP smoke test for a FindIt staging URL (read-only checks + headers).

Uses no real personal data and does not modify production records.

Usage:
    python backend/scripts/smoke_test_staging.py --base-url https://findit-staging.example.org
"""

from __future__ import annotations

import argparse
import sys

import httpx


def run_smoke_test(base_url: str, timeout: float = 10.0) -> list[str]:
    failures: list[str] = []
    base = base_url.rstrip("/")

    with httpx.Client(timeout=timeout, follow_redirects=True) as client:
        # 1. Health & readiness
        for path in ("/health", "/ready"):
            try:
                r = client.get(f"{base}{path}")
                if r.status_code != 200:
                    failures.append(f"{path} returned {r.status_code} (expected 200)")
                else:
                    print(f"OK: {path} -> 200")
            except httpx.HTTPError as exc:
                failures.append(f"{path} request failed: {exc}")

        # 2. Security headers on /ready
        try:
            r = client.get(f"{base}/ready")
            if r.headers.get("x-content-type-options", "").lower() != "nosniff":
                failures.append("Missing X-Content-Type-Options: nosniff")
            if r.headers.get("x-frame-options", "").upper() not in {"DENY", "SAMEORIGIN"}:
                failures.append("Missing X-Frame-Options: DENY/SAMEORIGIN")
            if "content-security-policy" not in {k.lower() for k in r.headers}:
                failures.append("Missing Content-Security-Policy header")
            if base.startswith("https://") and "strict-transport-security" not in {
                k.lower() for k in r.headers
            }:
                failures.append("Missing Strict-Transport-Security header on HTTPS")
            print("OK: security headers checked")
        except httpx.HTTPError as exc:
            failures.append(f"Header check failed: {exc}")

        # 3. CSRF cookie flags
        try:
            r = client.get(f"{base}/api/v1/auth/csrf")
            if r.status_code != 200:
                failures.append(f"/api/v1/auth/csrf returned {r.status_code}")
            else:
                set_cookie = r.headers.get("set-cookie", "").lower()
                if "samesite=strict" not in set_cookie:
                    failures.append("CSRF cookie missing SameSite=Strict")
                if base.startswith("https://") and "secure" not in set_cookie:
                    failures.append("CSRF cookie missing Secure flag on HTTPS")
                print("OK: /api/v1/auth/csrf cookie flags checked")
        except httpx.HTTPError as exc:
            failures.append(f"CSRF check failed: {exc}")

        # 4. Public search endpoints
        for path in ("/api/v1/categories", "/api/v1/locations", "/api/v1/reports/found/public"):
            try:
                r = client.get(f"{base}{path}")
                if r.status_code != 200:
                    failures.append(f"{path} returned {r.status_code}")
                else:
                    print(f"OK: {path} -> 200")
            except httpx.HTTPError as exc:
                failures.append(f"{path} request failed: {exc}")

    return failures


def main() -> int:
    parser = argparse.ArgumentParser(description="Run read-only smoke tests against a FindIt URL.")
    parser.add_argument("--base-url", required=True, help="Base URL of deployed staging site.")
    args = parser.parse_args()

    failures = run_smoke_test(args.base_url)
    if failures:
        for f in failures:
            print(f"FAIL: {f}", file=sys.stderr)
        return 1
    print("ALL STAGING SMOKE CHECKS PASSED.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
