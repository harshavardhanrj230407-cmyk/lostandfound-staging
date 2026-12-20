-- Rollback for 003_public_platform.sql (PostgreSQL 16)
-- Removes public-platform tables and columns added in 003 while preserving core reports/users.

DROP INDEX IF EXISTS idx_found_city_locality;
DROP INDEX IF EXISTS idx_lost_city_locality;

ALTER TABLE found_reports
    DROP COLUMN IF EXISTS venue_id,
    DROP COLUMN IF EXISTS landmark,
    DROP COLUMN IF EXISTS locality_id,
    DROP COLUMN IF EXISTS city,
    DROP COLUMN IF EXISTS state,
    DROP COLUMN IF EXISTS country;

ALTER TABLE lost_reports
    DROP COLUMN IF EXISTS venue_id,
    DROP COLUMN IF EXISTS landmark,
    DROP COLUMN IF EXISTS locality_id,
    DROP COLUMN IF EXISTS city,
    DROP COLUMN IF EXISTS state,
    DROP COLUMN IF EXISTS country;

DROP TABLE IF EXISTS venue_inventory;
DROP TABLE IF EXISTS venue_verification_history;
DROP TABLE IF EXISTS venue_staff;
DROP TABLE IF EXISTS venues;

ALTER TABLE users DROP CONSTRAINT IF EXISTS users_role_check;
ALTER TABLE users ADD CONSTRAINT users_role_check
    CHECK (role IN ('user', 'moderator', 'admin'));

DROP TABLE IF EXISTS localities;
DROP TABLE IF EXISTS regions;
