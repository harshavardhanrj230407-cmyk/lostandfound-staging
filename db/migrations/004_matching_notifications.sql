-- FindIt Phase 2 Migration: Explainable Match Review & Notification Preferences
-- Migration: 004_matching_notifications.sql
-- Reversible via 004_matching_notifications_down.sql.

ALTER TABLE matches
    ADD COLUMN IF NOT EXISTS strength_label TEXT NOT NULL DEFAULT 'Possible'
        CHECK (strength_label IN ('Strong', 'Possible', 'Weak')),
    ADD COLUMN IF NOT EXISTS review_state TEXT NOT NULL DEFAULT 'pending'
        CHECK (review_state IN ('pending', 'confirmed', 'dismissed', 'wrong')),
    ADD COLUMN IF NOT EXISTS reviewed_by UUID REFERENCES users(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS reviewed_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS review_note TEXT;

CREATE INDEX IF NOT EXISTS idx_matches_review_state ON matches (review_state, created_at);

CREATE TABLE IF NOT EXISTS notification_preferences (
    user_id UUID PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    email_match_leads BOOLEAN NOT NULL DEFAULT TRUE,
    email_claims BOOLEAN NOT NULL DEFAULT TRUE,
    email_handover BOOLEAN NOT NULL DEFAULT TRUE,
    web_push_enabled BOOLEAN NOT NULL DEFAULT FALSE,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
