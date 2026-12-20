# Venue Registration, Verification & Threat Model

Verified Venues are FindIt's key differentiator for city-level lost & found:
metro stations, bus terminals, malls, colleges, offices, hotels, restaurants,
and event organisers can hold and return lost items safely.

## Verification workflow

States: `submitted` → `under_review` → `verified` (or `rejected` / `suspended`).

- **Zero powers before verification**: A newly registered venue account gets
  `403 Forbidden` on inventory, staff, and claim-review endpoints until a
  **Platform Admin** (with MFA) marks it `verified`.
- **Duplicate & impersonation checks**: Every registration automatically runs:
  1. High-trust keyword check (`railway`, `metro`, `airport`, `bus terminal`,
     `police`, `government`, `bmtc`, `bmrc`, `ksrtc`, `mall`, `international`).
  2. Legal name similarity check (`SequenceMatcher >= 0.80` against existing venues).
  3. Official email domain reuse check.
  4. Registration reference reuse check.
  Any hit sets `duplicate_flag=true` and attaches `flag_reasons` for extra
  admin scrutiny.
- **Rate limit & CAPTCHA**: `POST /api/v1/venues/register` is rate-limited
  (5/hour/IP) and requires CAPTCHA verification.

## Mandatory admin checklist

`POST /api/v1/admin/venues/{id}/review` refuses `decision='verified'` unless
**all three** checks are explicitly confirmed:

1. `email_domain_verified`: Official email matches the real organisation's domain.
2. `document_reviewed`: Authorisation/registration document reviewed privately.
3. `callback_confirmed`: Out-of-band phone or in-person confirmation completed.

Every transition records actor ID, role, checklist JSON, timestamp, and reason
in `venue_verification_history` and `audit_logs`.

## Authorised staff & object-level isolation

- Venue owners invite staff (`manager` or `front_desk`) by email and can revoke
  them at any time (`DELETE /api/v1/venues/{id}/staff/{staff_id}`).
- Staff actions are attributed individually in `audit_logs`.
- Strict object-level authorization blocks cross-venue access (IDOR): a venue
  cannot read or modify another venue's inventory or staff (`403 Forbidden`).

## Threat model

| Threat | Mitigation |
| --- | --- |
| Fake venue claiming to be a metro station or mall | High-trust keyword + similarity + domain/ref reuse flags; zero powers until admin checklist passes. |
| Compromised venue staff account | Limited staff roles, owner revoke button, full audit trail; MFA enforced on admin and recommended for venue staff. |
| Insider abuse / theft at a venue desk | Custody log records `storage_location`, `received_by_name`, `received_at`; handover requires one-time claim code. |
| Private data exposure | Public venue profiles (`/venues/{id}`) expose only name, type, locality, verified badge, hours, and handover instructions — never official email, phone, registration ref, or private docs. |
