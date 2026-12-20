# FindIt Bengaluru Pilot Plan (Template — No Results Yet)

> **Status**: Planning template. Do **not** record pilot results here until the
> real Bengaluru pilot executes with written venue permissions and approved
> Privacy Notice / Terms.

## Scope

- **City**: Bengaluru, Karnataka, India (initial localities: Jayanagar, Koramangala, Indiranagar, Majestic, MG Road).
- **Participants**: 3–5 verified participating venues (e.g. a college desk, a cafe/restaurant, a co-working/office desk) + 30–50 opt-in public testers.
- **Data separation**: Clearly tag any seeded/demo rows (`@example.test`) and exclude them from pilot metrics.

## Roles & permissions

| Role | Responsibility |
| --- | --- |
| Platform Admin (MFA required) | Verifies venues using 3-item checklist, handles disputes/appeals, exports anonymised pilot metrics |
| Verified Venue staff | Logs found items held in custody, reviews submitted claims privately, confirms handover with 6-digit code |
| Pilot public user | Submits realistic lost/found reports, reviews match leads, submits claims, rates handover experience |

## Timeline template

- **Week 1**: Finalise legal review of Privacy Notice & Terms; obtain written venue consent; deploy staging with real SMTP, Turnstile, S3, and PostgreSQL.
- **Week 2**: Onboard & verify participating venues; run smoke test; invite opt-in testers.
- **Weeks 3–4**: Operate pilot with daily moderator queue checks and incident response SLA (< 24h).
- **Week 5**: Export pilot metrics CSV, gather anonymous post-pilot feedback, publish honest findings.

## Metrics to measure (real data only — currently empty)

- Total lost reports (excluding demo/seed): `_TBD_`
- Total found reports (excluding demo/seed): `_TBD_`
- Possible matches generated: `_TBD_`
- Successful item recoveries: `_TBD_`
- Average time to recovery (hours): `_TBD_`
- False match rate (from human `wrong`/`dismissed` outcomes): `_TBD_`
- Post-handover user satisfaction rating: `_TBD_`

## Incident response

1. Flagged scam/impersonation → moderator reviews advisory trust signals; human decision recorded in `audit_logs`.
2. Suspected data exposure → revoke affected sessions/tokens, rotate impacted keys, notify affected users and institutional leadership.
3. Physical safety issue during handover → advise stopping handover immediately and contacting local authorities / venue security.
