-- FindIt Public Platform Migration (PostgreSQL 16 + PostGIS + pgvector)
-- Migration: 003_public_platform.sql
-- Evolves FindIt from a single-campus tool into a city-level public platform (Bengaluru launch).
-- Reversible via 003_public_platform_down.sql.

-- 1. Configurable launch regions
CREATE TABLE IF NOT EXISTS regions (
    id TEXT PRIMARY KEY,
    country TEXT NOT NULL,
    state TEXT NOT NULL,
    city TEXT NOT NULL,
    center_lat DOUBLE PRECISION NOT NULL,
    center_lng DOUBLE PRECISION NOT NULL,
    default_radius_km DOUBLE PRECISION NOT NULL DEFAULT 10.0,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    is_default BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 2. Editable city localities & landmarks (replaces campus-only assumption)
CREATE TABLE IF NOT EXISTS localities (
    id TEXT PRIMARY KEY,
    region_id TEXT REFERENCES regions(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    locality_type TEXT NOT NULL DEFAULT 'locality',
    landmark_hint TEXT NOT NULL DEFAULT '',
    latitude DOUBLE PRECISION NOT NULL,
    longitude DOUBLE PRECISION NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (region_id, name)
);
CREATE INDEX IF NOT EXISTS idx_localities_region ON localities (region_id, is_active);

-- 3. Expand users.role to support 'venue' accounts
ALTER TABLE users DROP CONSTRAINT IF EXISTS users_role_check;
ALTER TABLE users ADD CONSTRAINT users_role_check
    CHECK (role IN ('user', 'venue', 'moderator', 'admin'));

-- 4. Verified venue registration & verification tables
CREATE TABLE IF NOT EXISTS venues (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    legal_name TEXT NOT NULL,
    venue_type TEXT NOT NULL CHECK (venue_type IN (
        'railway_metro', 'bus_terminal', 'mall', 'college', 'restaurant',
        'hotel', 'office', 'event_organiser', 'other'
    )),
    address TEXT NOT NULL,
    country TEXT NOT NULL DEFAULT 'India',
    state TEXT NOT NULL DEFAULT 'Karnataka',
    city TEXT NOT NULL DEFAULT 'Bengaluru',
    locality_id TEXT REFERENCES localities(id) ON DELETE SET NULL,
    latitude DOUBLE PRECISION NOT NULL,
    longitude DOUBLE PRECISION NOT NULL,
    official_email TEXT NOT NULL,
    official_phone TEXT,
    website TEXT,
    registration_ref TEXT,
    doc_storage_key TEXT,
    hours TEXT NOT NULL DEFAULT '',
    handover_instructions TEXT NOT NULL DEFAULT '',
    verification_status TEXT NOT NULL DEFAULT 'submitted' CHECK (verification_status IN (
        'submitted', 'under_review', 'verified', 'rejected', 'suspended'
    )),
    duplicate_flag BOOLEAN NOT NULL DEFAULT FALSE,
    flag_reasons TEXT NOT NULL DEFAULT '',
    verified_by UUID REFERENCES users(id) ON DELETE SET NULL,
    verified_at TIMESTAMPTZ,
    verification_note TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_venues_status ON venues (verification_status, city);
CREATE INDEX IF NOT EXISTS idx_venues_owner ON venues (owner_user_id);

CREATE TABLE IF NOT EXISTS venue_staff (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    venue_id UUID NOT NULL REFERENCES venues(id) ON DELETE CASCADE,
    user_id UUID REFERENCES users(id) ON DELETE SET NULL,
    invited_email TEXT NOT NULL,
    staff_role TEXT NOT NULL CHECK (staff_role IN ('manager', 'front_desk')),
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('invited', 'active', 'removed')),
    invited_by UUID REFERENCES users(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_venue_staff_venue ON venue_staff (venue_id, status);

CREATE TABLE IF NOT EXISTS venue_verification_history (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    venue_id UUID NOT NULL REFERENCES venues(id) ON DELETE CASCADE,
    from_status TEXT,
    to_status TEXT NOT NULL,
    actor_user_id UUID REFERENCES users(id) ON DELETE SET NULL,
    actor_role TEXT NOT NULL,
    checklist_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    reason TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_venue_hist_venue ON venue_verification_history (venue_id, created_at);

CREATE TABLE IF NOT EXISTS venue_inventory (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    venue_id UUID NOT NULL REFERENCES venues(id) ON DELETE CASCADE,
    found_report_id UUID REFERENCES found_reports(id) ON DELETE SET NULL,
    item_summary TEXT NOT NULL,
    category TEXT NOT NULL,
    storage_location TEXT NOT NULL,
    received_by_name TEXT NOT NULL,
    received_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    status TEXT NOT NULL DEFAULT 'in_custody' CHECK (status IN ('in_custody', 'claim_pending', 'handed_over', 'disposed')),
    notes TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_venue_inv_venue ON venue_inventory (venue_id, status);

-- 5. Add city/locality/landmark/venue columns to lost_reports and found_reports
ALTER TABLE lost_reports
    ADD COLUMN IF NOT EXISTS country TEXT NOT NULL DEFAULT 'India',
    ADD COLUMN IF NOT EXISTS state TEXT NOT NULL DEFAULT 'Karnataka',
    ADD COLUMN IF NOT EXISTS city TEXT NOT NULL DEFAULT 'Bengaluru',
    ADD COLUMN IF NOT EXISTS locality_id TEXT REFERENCES localities(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS landmark TEXT,
    ADD COLUMN IF NOT EXISTS venue_id UUID REFERENCES venues(id) ON DELETE SET NULL;

ALTER TABLE found_reports
    ADD COLUMN IF NOT EXISTS country TEXT NOT NULL DEFAULT 'India',
    ADD COLUMN IF NOT EXISTS state TEXT NOT NULL DEFAULT 'Karnataka',
    ADD COLUMN IF NOT EXISTS city TEXT NOT NULL DEFAULT 'Bengaluru',
    ADD COLUMN IF NOT EXISTS locality_id TEXT REFERENCES localities(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS landmark TEXT,
    ADD COLUMN IF NOT EXISTS venue_id UUID REFERENCES venues(id) ON DELETE SET NULL;

CREATE INDEX IF NOT EXISTS idx_lost_city_locality ON lost_reports (city, locality_id);
CREATE INDEX IF NOT EXISTS idx_found_city_locality ON found_reports (city, locality_id);

-- 6. Seed Bengaluru launch region and editable localities
INSERT INTO regions (id, country, state, city, center_lat, center_lng, default_radius_km, is_active, is_default)
VALUES ('bengaluru', 'India', 'Karnataka', 'Bengaluru', 12.9716, 77.5946, 10.0, TRUE, TRUE)
ON CONFLICT (id) DO NOTHING;

INSERT INTO localities (id, region_id, name, locality_type, landmark_hint, latitude, longitude, is_active) VALUES
    ('blr-jayanagar', 'bengaluru', 'Jayanagar', 'locality', 'Jayanagar 4th Block Complex / Metro', 12.9250, 77.5938, TRUE),
    ('blr-koramangala', 'bengaluru', 'Koramangala', 'locality', 'Forum / Sony World Signal', 12.9352, 77.6245, TRUE),
    ('blr-indiranagar', 'bengaluru', 'Indiranagar', 'locality', '100 Feet Road / Indiranagar Metro', 12.9784, 77.6408, TRUE),
    ('blr-majestic', 'bengaluru', 'Majestic', 'transit_hub', 'KSR Bengaluru Railway / Kempegowda Bus Stand', 12.9767, 77.5713, TRUE),
    ('blr-mg-road', 'bengaluru', 'MG Road', 'commercial', 'MG Road Metro / Church Street', 12.9756, 77.6066, TRUE),
    ('blr-whitefield', 'bengaluru', 'Whitefield', 'locality', 'ITPL / Phoenix Marketcity', 12.9698, 77.7499, TRUE),
    ('blr-hsr-layout', 'bengaluru', 'HSR Layout', 'locality', 'BDA Complex / Agara Lake', 12.9121, 77.6446, TRUE),
    ('blr-malleshwaram', 'bengaluru', 'Malleshwaram', 'locality', 'Orion Mall / 8th Cross', 13.0031, 77.5643, TRUE),
    ('blr-electronic-city', 'bengaluru', 'Electronic City', 'locality', 'Phase 1 Toll Gate / Tech Parks', 12.8399, 77.6770, TRUE),
    ('blr-hebbal', 'bengaluru', 'Hebbal', 'transit_hub', 'Hebbal Flyover / Esteem Mall', 13.0358, 77.5970, TRUE)
ON CONFLICT (id) DO NOTHING;
