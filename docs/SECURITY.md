# Security controls and threat model

This maps current controls to the OWASP Top 10 (2021) and records FindIt's main
threat scenarios. It describes code in this workspace; provider operations and
deployment controls must be configured by the operator.

## OWASP Top 10 control map

| Risk | Controls and location |
| --- | --- |
| A01 Broken Access Control | Central dependencies in `backend/app/api/dependencies.py`; ownership checks in report/claim/chat services; moderator/admin gates and admin MFA in `backend/app/api/admin_profile.py`. |
| A02 Cryptographic Failures | AES-GCM envelope encryption and key-version support in `backend/app/core/crypto.py`; strict secret validation in `backend/app/core/config.py`; Argon2id, signed JWTs, refresh-token rotation and CSRF HMAC in `backend/app/core/security.py`. |
| A03 Injection | Pydantic request schemas in `backend/app/schemas/models.py`; parameterized SQL in `backend/app/db/database.py` and service methods. Never interpolate user-controlled SQL or identifiers. |
| A04 Insecure Design | Vague public listings, private proof separation, claim attempt limits, identity-blind notifications, safe-handover guidance and consent handling in report/verification/chat services. |
| A05 Security Misconfiguration | Security response headers in `backend/app/core/middleware.py`; strict CORS allow-list and production validation in `backend/app/core/config.py` and `backend/app/main.py`. |
| A06 Vulnerable and Outdated Components | Dependency lower bounds in `backend/requirements.txt` and `frontend/package.json`; CI runs `pip-audit` and `npm audit`. Review advisories before release. |
| A07 Identification and Authentication Failures | Argon2id, email verification, TOTP, lockout, refresh rotation/reuse detection, HttpOnly cookies and MFA role checks in `backend/app/services/auth_service.py` and `backend/app/core/security.py`. |
| A08 Software and Data Integrity Failures | Hash-linked audit events in `backend/app/services/audit.py`; image MIME/magic-byte checks and malware scanning in `backend/app/core/images.py` and `backend/app/core/moderation.py`; CI secret scanning. |
| A09 Security Logging and Monitoring Failures | Hash-linked append-only audit logs, request-ID middleware with body/IP/UA redaction, readiness checks, moderation queue and flags. Operators still need centralized alerting, retention and access review. |
| A10 Server-Side Request Forgery | CAPTCHA adapter uses fixed provider endpoints and bounded timeouts in `backend/app/core/captcha.py`; S3 endpoints are configuration-controlled. Restrict outbound access and reject arbitrary fetch URLs. |

### Upload and privacy controls

Images are size/type/magic-byte checked, decoded and re-encoded to strip EXIF,
scanned when ClamAV is configured, and stored outside the public web root.
Signed media URLs expire. Mask ID/card images and do not use sensitive
identifiers as public proof. Found listings are deliberately vague; inspection
notes, exact handover location and ownership proof are not returned publicly.

## STRIDE threat model

| Threat | Example | Mitigations | Remaining concern |
| --- | --- | --- | --- |
| Spoofing | A fake claimant registers to claim another person's item. | Verified email, optional phone OTP, MFA, CAPTCHA adapter, claim limits, encrypted proof questions, capped attempts and lockout. | Enable real email/SMS and CAPTCHA providers; development adapters are not production controls. |
| Tampering | A user edits someone else's report or an audit record. | Object ownership checks, role gates, parameterized SQL, append-only audit trigger in PostgreSQL schema. | Review production database roles so app users cannot bypass audit protections. |
| Repudiation | A moderator denies changing a claim or user state. | Hash-linked audit events record actor, action, resource and request context. | Export logs to independently controlled append-only storage for high assurance. |
| Information disclosure | A listing leaks exact location, private proof, contact details or image metadata. | Encrypted private fields, EXIF removal, vague public summaries, owner-scoped access, encrypted in-app chat and HttpOnly sessions. | Configure TLS, private object storage, backups, database encryption and log redaction. |
| Denial of service | Bots flood signup, claims or verification attempts. | IP/user sliding-window limits, verification/handover caps, CAPTCHA adapter and request validation. | In-memory limits are process-local; use shared Redis and edge protection in multi-instance deployments. |
| Elevation of privilege | A user invokes admin actions or an admin without MFA accesses the queue. | Deny-by-default dependencies, explicit role checks, admin MFA requirement and audit trail. | Protect admin enrollment and production signing keys operationally. |

## Security assumptions and response

- Inject production secrets from a secret manager/KMS, never source control.
- Set `FINDIT_COOKIE_SECURE=true`, strict CORS origins, TLS, non-dev CAPTCHA,
  required malware scanning, Redis-backed rate limiting and private object
  storage in production. Configure Uvicorn's trusted proxy list narrowly;
  client-supplied forwarding headers are not used directly for rate limits.
- `FINDIT_LLM_PROVIDER` must remain `none` by default. An explicit redaction layer
  (`backend/app/core/llm_assist.py`) strips private proof values, emails, phone
  numbers, government IDs, and alphanumeric codes before any external processing,
  and external LLM calls are blocked until a reviewed provider is enabled.
- Phone OTP delivery uses the configurable SMS adapter (`backend/app/core/sms.py`)
  with `FINDIT_SMS_PROVIDER=mock|dev` blocked in production, 10-minute expiry,
  5-attempt limits, and 60-second resend cooldowns.
- Campus moderation (`FINDIT_REQUIRE_ADMIN_APPROVAL=true` by default) holds all
  new lost and found reports in `pending_review` until approved by an admin.
  Declined claims record a reason and return items to `open` (`Approved/Published`).
- Production object storage should use a maintained S3-compatible service (such as
  AWS S3, Cloudflare R2, Backblaze B2, SeaweedFS, or Garage). MinIO community
  repositories were archived in 2026 and should not be recommended for production.
  Local development continues to use private disk storage (`FINDIT_STORAGE_BACKEND=local`).
- Audit entries omit IP addresses, user agents, and free-form metadata; a
  limited allow-list of numeric/boolean counters is retained. Internal actor
  and resource identifiers remain in the audit table for traceability and
  should be treated as pseudonymous personal data with restricted access.
- If `.dev_runtime_keys.json` may have been exposed, rotate related signing
  and encryption keys, invalidate refresh-token families, and re-encrypt data
  with a new key version.
- Production startup validates required secrets and security flags, refusing
  ephemeral secrets, insecure cookies, `FINDIT_EXPOSE_DEBUG_TOKENS=true`,
  SQLite databases, `FINDIT_CAPTCHA_PROVIDER=dev`,
  `FINDIT_SMS_PROVIDER=mock|dev`, non-SMTP email, and
  `FINDIT_CLAMAV_REQUIRED=false` (unless `FINDIT_ALLOW_STAGING_WITHOUT_CLAMAV=true`
  is explicitly set for staging with a logged startup warning).
- Same-site cookie deployment supports either a single domain reverse proxy
  (`deploy/Caddyfile` or Next.js rewrites via `FINDIT_INTERNAL_API_URL`) or
  shared registrable domain subdomains via `FINDIT_COOKIE_DOMAIN`.
- First production admin creation uses `backend/scripts/bootstrap_admin.py`
  with no default or seeded passwords and a fresh 160-bit TOTP secret.
- Draft Privacy Notice (`/privacy`) and Terms of Use (`/terms`) pages are
  provided for college review prior to live campus use; DPDP consent timestamps
  are persisted in `users.dpdp_consent_at`.
- Fraud and abuse signals (`backend/app/core/trust_safety.py`,
  `GET /api/v1/admin/trust/signals/{user_id}`) are strictly **advisory** for
  human moderators. No automated signal ever bans, suspends, or rejects an
  account. Suspensions and claim dispute decisions (`POST /api/v1/claims/{id}/dispute`)
  are recorded human actions with audit log entries.
- Safe handover guidance and public Bengaluru meeting points are served from
  `GET /api/v1/safety/meeting-points` and `/safety`.
- This checklist is not a substitute for deployment-specific testing, privacy
  review or legal advice under DPDP/GDPR.
