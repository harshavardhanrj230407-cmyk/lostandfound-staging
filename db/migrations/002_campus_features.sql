-- FindIt Campus Features Migration (PostgreSQL 16 + PostGIS + pgvector)
-- Migration: 002_campus_features.sql

-- 1. Admin-managed categories
CREATE TABLE IF NOT EXISTS categories (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    description TEXT NOT NULL DEFAULT '',
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 2. Admin-managed KSIT campus locations
CREATE TABLE IF NOT EXISTS campus_locations (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    area_type TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    latitude DOUBLE PRECISION NOT NULL DEFAULT 12.9052,
    longitude DOUBLE PRECISION NOT NULL DEFAULT 77.5621,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 3. Per-report status history
CREATE TABLE IF NOT EXISTS report_status_history (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    report_type TEXT NOT NULL CHECK (report_type IN ('lost', 'found')),
    report_id UUID NOT NULL,
    from_status TEXT,
    to_status TEXT NOT NULL,
    actor_user_id UUID REFERENCES users(id) ON DELETE SET NULL,
    actor_role TEXT NOT NULL,
    reason TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_status_history_report ON report_status_history (report_type, report_id, created_at);

-- 4. Review & campus location columns on lost_reports / found_reports
ALTER TABLE lost_reports
    ADD COLUMN IF NOT EXISTS campus_location_id TEXT REFERENCES campus_locations(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS review_note TEXT,
    ADD COLUMN IF NOT EXISTS reviewed_by UUID REFERENCES users(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS reviewed_at TIMESTAMPTZ;

ALTER TABLE found_reports
    ADD COLUMN IF NOT EXISTS campus_location_id TEXT REFERENCES campus_locations(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS review_note TEXT,
    ADD COLUMN IF NOT EXISTS reviewed_by UUID REFERENCES users(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS reviewed_at TIMESTAMPTZ;

ALTER TABLE lost_reports DROP CONSTRAINT IF EXISTS lost_reports_status_check;
ALTER TABLE lost_reports ADD CONSTRAINT lost_reports_status_check CHECK (status IN (
    'pending_review', 'open', 'potential_match', 'verification_pending', 'verified',
    'handover_scheduled', 'returned_closed', 'rejected', 'expired', 'disputed'
));

ALTER TABLE found_reports DROP CONSTRAINT IF EXISTS found_reports_status_check;
ALTER TABLE found_reports ADD CONSTRAINT found_reports_status_check CHECK (status IN (
    'pending_review', 'open', 'potential_match', 'verification_pending', 'verified',
    'handover_scheduled', 'returned_closed', 'rejected', 'expired', 'disputed'
));

-- 5. Admin decision & handover recording columns on claims
ALTER TABLE claims
    ADD COLUMN IF NOT EXISTS admin_decision_reason TEXT,
    ADD COLUMN IF NOT EXISTS admin_decided_by UUID REFERENCES users(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS admin_decided_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS handover_recorded_by UUID REFERENCES users(id) ON DELETE SET NULL;

ALTER TABLE claims DROP CONSTRAINT IF EXISTS claims_status_check;
ALTER TABLE claims ADD CONSTRAINT claims_status_check CHECK (status IN (
    'pending_verification', 'locked_out', 'passed_awaiting_finder', 'passed_awaiting_admin',
    'admin_declined', 'verified', 'handover_scheduled', 'returned_closed', 'rejected', 'disputed'
));

-- 6. Seed default categories (no personal data)
INSERT INTO categories (id, name, description, is_active) VALUES
    ('phone', 'Phone & Electronics', 'Mobile phones, laptops, chargers, earphones', TRUE),
    ('wallet', 'Wallet & Cards', 'Wallets, purses, ATM/metro cards', TRUE),
    ('keys', 'Keys', 'Room, locker, bike, and car keys', TRUE),
    ('bag', 'Bag & Backpack', 'Backpacks, laptop bags, pouches', TRUE),
    ('documents', 'Documents & ID', 'Student ID cards, notebooks, certificates', TRUE),
    ('jewelry', 'Jewelry & Watches', 'Watches, rings, bracelets, spectacles', TRUE),
    ('pets', 'Pets', 'Lost or found pets near campus', TRUE),
    ('other', 'Other', 'Bottles, umbrellas, stationery, and misc items', TRUE)
ON CONFLICT (id) DO NOTHING;

-- 7. Seed KSIT campus areas (no personal data)
INSERT INTO campus_locations (id, name, area_type, description, latitude, longitude, is_active) VALUES
    ('ksit-classrooms', 'Classrooms', 'classrooms', 'KSIT academic lecture halls and classrooms', 12.9052, 77.5621, TRUE),
    ('ksit-laboratories', 'Laboratories', 'laboratories', 'Computer, electronics, and science labs', 12.9054, 77.5623, TRUE),
    ('ksit-library', 'Library', 'library', 'KSIT central library and reading room', 12.9050, 77.5619, TRUE),
    ('ksit-corridors', 'Corridors', 'corridors', 'Main building corridors and staircases', 12.9053, 77.5622, TRUE),
    ('ksit-canteen', 'Canteen', 'canteen', 'Campus canteen and food court area', 12.9049, 77.5625, TRUE),
    ('ksit-sports-ground', 'Sports Ground', 'sports_ground', 'Outdoor playground and sports area', 12.9047, 77.5617, TRUE),
    ('ksit-security-desk', 'Security Desk', 'security_desk', 'Main gate security office and lost-and-found desk', 12.9056, 77.5620, TRUE)
ON CONFLICT (id) DO NOTHING;
