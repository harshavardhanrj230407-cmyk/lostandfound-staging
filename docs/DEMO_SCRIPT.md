# FindIt End-to-End Demo Script (Jayanagar Black Wallet Scenario)

Uses **synthetic dev-only data** (`@example.test`). Works completely offline on
SQLite with `FINDIT_EMBEDDING_BACKEND=deterministic`.

For local setup commands on Windows PowerShell, see [`docs/DEMO.md`](DEMO.md).

## 6-Step Live Demonstration

1. **Owner reports a lost black wallet in Jayanagar**:
   - Sign in as `student@example.test` → **Report Lost**.
   - Category: `Wallet & Cards`, Area/Locality: `Jayanagar`, Title: `Black leather wallet`, Colour: `Black`.
   - Private proof (encrypted, never public): `Metro pass inside`, serial/last-4 `4829`.
   - Submit → starts as **`Submitted/Pending Review`**.
2. **Finder reports a black wallet found nearby (no private contents shown)**:
   - Sign in as `staff@example.test` → **Report Found**.
   - Category: `Wallet & Cards`, Area/Locality: `Jayanagar`, Colour: `Black`.
   - Inspection notes (private): `Metro pass inside`.
   - Submit → starts as **`Submitted/Pending Review`**.
3. **Admin approves both & FindIt detects an explainable match lead**:
   - Sign in as `admin@example.test` (with dev TOTP) → **Admin** → approve both reports.
   - Sign in as `student@example.test` → **Matches**.
   - Point out: **Strength label**, **explainable reasons** (same category, similar colour/description, nearby location, close dates), **fuzzed location**, and **zero** finder identity or private proof revealed.
4. **Owner submits a claim with private ownership answers**:
   - Click **Start Claim & Verification**.
   - Answer the automated ownership questions generated from encrypted proof.
   - Point out: **3-attempt limit** with 24-hour lockout countdown, inputs disabled once passed.
5. **Finder or Verified Venue verifies via safe in-app communication**:
   - Show `/chat` (AES-256-GCM encrypted messages; no phone number or home address exchanged) and `/safety` (Bengaluru staffed meeting points).
   - Admin approves the claim (optionally demonstrate **Decline** with recorded reason returning the item to **`Approved/Published`** first).
6. **One-time handover code confirms return**:
   - Open `/handover` or **Admin → Claims → Record handover**.
   - Confirm handover → status moves to **`Returned to Owner/Closed`**.
   - Open `/reports/lost/<id>` to show the complete **Status History** audit trail with date, actor role, and reason.
