# Privacy Notice (Draft for Legal Review)

> **Status**: Draft plain-language notice prepared for legal and institutional
> review before accepting real personal data. Aligned with India's Digital
> Personal Data Protection (DPDP) Act principles.

The matching in-app page is served at `/privacy`.

## 1. Data we collect
- Account details: name, email address, optional phone number (encrypted), Argon2id password hash, and DPDP consent timestamp (`users.dpdp_consent_at`).
- Lost/found reports: category, description, locality/landmark, rounded coordinates (exact only for verified venues), date/time, and optional photos (EXIF/GPS stripped).
- Private proof details: encrypted at rest with AES-256-GCM.
- Venue verification records: business name, official email/phone, registration reference, and private verification documents.
- Verification, encrypted chat, handover codes, and append-only audit logs (IP addresses, user agents, and free-form PII omitted).

## 2. Purpose of processing
To match lost and found reports, prevent fraudulent claims, notify matched users without leaking identities, enable safe handover at verified venues or public meeting points, and maintain audit accountability.

## 3. Retention & erasure
Default retention window is **90 days** (`FINDIT_RETENTION_DAYS=90`). Signed-in users can export their data (`GET /api/v1/profile/export`) or delete their account (`DELETE /api/v1/profile`) at any time.

## 4. Third-party sharing & AI
- External LLM processing is **disabled** (`FINDIT_LLM_PROVIDER=none`).
- Map tiles use OpenStreetMap with no tracking or paid API key.
- Email/CAPTCHA providers receive only the minimum data needed to verify emails or block bots.
