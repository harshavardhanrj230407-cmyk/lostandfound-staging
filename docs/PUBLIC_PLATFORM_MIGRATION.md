# Public Platform Migration Guide (`003_public_platform`)

This document describes the transition of FindIt from a single-campus
lost-and-found app into a **city-level public platform** (launching first in
**Bengaluru, Karnataka, India**), and how to roll back safely.

## What changed

1. **Launch region & multi-city readiness (`regions`)**:
   - Added configurable `FINDIT_DEFAULT_COUNTRY` (`India`),
     `FINDIT_DEFAULT_STATE` (`Karnataka`), and `FINDIT_DEFAULT_CITY`
     (`Bengaluru`) in `backend/app/core/config.py`.
   - Added `regions` table seeded with `bengaluru` as the default active region.
2. **Editable localities & landmarks (`localities`)**:
   - Seeded 10 Bengaluru localities (`Jayanagar`, `Koramangala`, `Indiranagar`,
     `Majestic`, `MG Road`, `Whitefield`, `HSR Layout`, `Malleshwaram`,
     `Electronic City`, `Hebbal`).
   - Added `country`, `state`, `city`, `locality_id`, `landmark`, and `venue_id`
     columns to `lost_reports` and `found_reports` (idempotently on both
     PostgreSQL and SQLite).
   - Existing `campus_locations` rows are preserved untouched for backwards
     compatibility during transition.
3. **Three account types (`users.role`)**:
   - Expanded role constraint to `('user', 'venue', 'moderator', 'admin')`.
   - College is now **one venue category** (`venue_type='college'`) among 9
     categories (`railway_metro`, `bus_terminal`, `mall`, `college`,
     `restaurant`, `hotel`, `office`, `event_organiser`, `other`).
4. **Verified Venue tables**:
   - Added `venues`, `venue_staff`, `venue_verification_history`, and
     `venue_inventory`.
5. **Privacy-safe nearby search & OpenStreetMap**:
   - Added `backend/app/core/geo.py` (`haversine_km`, `fuzz_coordinates`) and
     `GET /api/v1/search/nearby`.
   - Non-venue item pins are rounded (~1.1 km) to avoid exposing private home
     locations; only **verified venues** show exact drop-off pins.
   - Added `frontend/src/components/MapView.tsx` using Leaflet + OpenStreetMap
     tiles (no paid API key, no tracking, graceful fallback to list view).

## Applying the migration

- **PostgreSQL**: Run `python backend/scripts/run_migrations.py` (applies
  `db/migrations/003_public_platform.sql` and records it in `schema_migrations`).
- **SQLite**: Happens automatically and idempotently on startup via
  `Database._apply_sqlite_public_platform_columns()` and
  `Database._seed_public_platform_metadata()`.

## Rolling back (`003_public_platform_down.sql`)

On PostgreSQL, restore from backup first or run:

```bash
psql "$FINDIT_DATABASE_URL" -v ON_ERROR_STOP=1 -f db/migrations/003_public_platform_down.sql
DELETE FROM schema_migrations WHERE version = '003_public_platform.sql';
```

All core `users`, `lost_reports`, `found_reports`, `matches`, `claims`, and
`audit_logs` records are preserved.
