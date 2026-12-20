-- Rollback for 004_matching_notifications.sql (PostgreSQL 16)

DROP TABLE IF EXISTS notification_preferences;
DROP INDEX IF EXISTS idx_matches_review_state;

ALTER TABLE matches
    DROP COLUMN IF EXISTS review_note,
    DROP COLUMN IF EXISTS reviewed_at,
    DROP COLUMN IF EXISTS reviewed_by,
    DROP COLUMN IF EXISTS review_state,
    DROP COLUMN IF EXISTS strength_label;
