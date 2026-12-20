# Public User Survey Plan & Form Definition (No Results Yet)

> **Important**: No survey responses have been collected yet. Do **not** fill in
> sample numbers or fabricate results. All fields below stay empty until real
> responses are exported from Google Forms / Microsoft Forms and processed via
> `backend/scripts/analyze_survey.py`.

## Consent & anonymity notice (place at top of form)

> This anonymous survey helps evaluate whether a privacy-preserving, city-level
> lost-and-found platform (FindIt, starting in Bengaluru) solves a real need.
> Participation is voluntary and takes about 3 minutes. Do **not** enter your
> name, phone number, email address, ID number, or exact home address. Responses
> are used solely for aggregated product research in line with India's DPDP Act
> principles. You may stop at any time before submitting.

## Target audience & sampling guidance

- **Minimum recommended sample**: `100` responses before drawing conclusions.
- **Spread across groups** (avoid single-college bias): students, working
  professionals, metro/bus/rail commuters, mall visitors, and event attendees.
- **Record sources**: track distribution channel (e.g. transit commuter group,
  office Slack, neighbourhood RWA, college) without capturing respondent identity.

## Question list (Google Forms / Microsoft Forms compatible)

| # | Column name | Question | Type | Options |
| --- | --- | --- | --- | --- |
| 1 | `consent` | Do you consent to participate anonymously? | Required single choice | Yes, No (exit if No) |
| 2 | `age_band` | Age band | Single choice | Under 18, 18–24, 25–34, 35–44, 45+ |
| 3 | `primary_role` | Primary role | Single choice | Student, Working professional, Commuter, Retail/venue staff, Other |
| 4 | `city` | City | Short text | (default focus: Bengaluru) |
| 5 | `lost_item_recently` | Have you lost an item in a public place in the past 12 months? | Single choice | Yes, No |
| 6 | `item_category` | If yes, what category was it? | Single choice | Phone/electronics, Wallet/cards, Keys, Bag, Documents/ID, Jewelry/watch, Other, N/A |
| 7 | `where_lost` | Where did you lose/find the item? | Single choice | Metro/railway station, Bus/cab/auto, Mall/market, College/office, Restaurant/cafe, Event, Street, N/A |
| 8 | `recovery_method` | How did you try to recover it? | Multi-select | Asked venue desk, Posted on WhatsApp/social media, Police/station complaint, Did not try |
| 9 | `trust_strangers` | How much do you trust strangers directly with found items (1 = low, 5 = high)? | Linear scale | 1–5 |
| 10 | `safety_features` | Which safety features matter most to you? | Multi-select | Verified venues, Hidden contact details, Private proof questions, One-time handover code, In-app encrypted chat |
| 11 | `would_use_findit` | Would you use FindIt if available in Bengaluru? | Single choice | Definitely yes, Probably yes, Unsure, Probably no, Definitely no |
| 12 | `biggest_difficulty` | What was the hardest part of recovering a lost item? | Long text (optional) | Free text (no PII) |

## Analysis command

Export responses as CSV (matching column names above) and run:

```bash
python backend/scripts/analyze_survey.py --csv path/to/responses.csv
```

## Results template (EMPTY until real CSV is analysed)

- Responses collected: `_TBD_`
- Collection dates: `_TBD_`
- Channels / sources: `_TBD_`
- % who lost an item in past 12 months: `_TBD_`
- Top item categories: `_TBD_`
- Top locations: `_TBD_`
- % who would use FindIt (Definitely/Probably yes): `_TBD_`
- Average trust in strangers (1–5): `_TBD_`
