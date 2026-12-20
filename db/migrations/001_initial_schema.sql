-- FindIt Production Database Schema (PostgreSQL 16 + PostGIS + pgvector)
-- Migration: 001_initial_schema.sql

CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE EXTENSION IF NOT EXISTS postgis;
CREATE EXTENSION IF NOT EXISTS vector;

-- ============================================================================
-- 1. USERS & AUTHENTICATION
-- ============================================================================
CREATE TABLE IF NOT EXISTS users (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email TEXT NOT NULL UNIQUE,
    email_verified BOOLEAN NOT NULL DEFAULT FALSE,
    password_hash TEXT NOT NULL, -- Argon2id PHC string
    full_name TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'user' CHECK (role IN ('user', 'moderator', 'admin')),

    -- Column-level AES-256-GCM encrypted PII
    phone_ciphertext BYTEA,
    phone_iv BYTEA,
    phone_tag BYTEA,
    phone_key_version INTEGER NOT NULL DEFAULT 1,
    phone_hmac TEXT, -- Blind index for uniqueness/rate-checks
    phone_verified BOOLEAN NOT NULL DEFAULT FALSE,

    address_ciphertext BYTEA,
    address_iv BYTEA,
    address_tag BYTEA,
    address_key_version INTEGER NOT NULL DEFAULT 1,

    -- Encrypted TOTP secret for MFA
    totp_secret_ciphertext BYTEA,
    totp_secret_iv BYTEA,
    totp_secret_tag BYTEA,
    totp_enabled BOOLEAN NOT NULL DEFAULT FALSE,

    -- Lockout & trust metrics
    failed_login_attempts INTEGER NOT NULL DEFAULT 0,
    locked_until TIMESTAMPTZ,
    trust_score NUMERIC(3, 2) NOT NULL DEFAULT 5.00 CHECK (trust_score >= 0 AND trust_score <= 5),
    rating_count INTEGER NOT NULL DEFAULT 0,

    -- Account status & DPDP/GDPR consent
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'suspended', 'deleted')),
    dpdp_consent_at TIMESTAMPTZ,
    marketing_consent BOOLEAN NOT NULL DEFAULT FALSE,
    deleted_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_users_email ON users (email);
CREATE INDEX IF NOT EXISTS idx_users_status ON users (status);
CREATE INDEX IF NOT EXISTS idx_users_phone_hmac ON users (phone_hmac) WHERE phone_hmac IS NOT NULL;

-- Rotating refresh tokens with family reuse detection
CREATE TABLE IF NOT EXISTS refresh_tokens (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_family_id UUID NOT NULL,
    token_hash TEXT NOT NULL UNIQUE,
    expires_at TIMESTAMPTZ NOT NULL,
    revoked_at TIMESTAMPTZ,
    replaced_by_id UUID REFERENCES refresh_tokens(id),
    user_agent TEXT,
    ip_address TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_refresh_tokens_user ON refresh_tokens (user_id);
CREATE INDEX IF NOT EXISTS idx_refresh_tokens_family ON refresh_tokens (token_family_id);

CREATE TABLE IF NOT EXISTS revoked_access_tokens (
    jti TEXT PRIMARY KEY,
    expires_at TIMESTAMPTZ NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_revoked_access_expires ON revoked_access_tokens (expires_at);

-- Email verification & optional phone OTP challenges
CREATE TABLE IF NOT EXISTS otp_challenges (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    channel TEXT NOT NULL CHECK (channel IN ('email', 'phone')),
    code_hash TEXT NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0,
    expires_at TIMESTAMPTZ NOT NULL,
    consumed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_otp_user_channel ON otp_challenges (user_id, channel, created_at DESC);

-- ============================================================================
-- 2. LOST & FOUND REPORTS
-- ============================================================================
CREATE TABLE IF NOT EXISTS lost_reports (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    category TEXT NOT NULL CHECK (category IN ('phone', 'wallet', 'keys', 'bag', 'documents', 'jewelry', 'pets', 'other')),
    title TEXT NOT NULL,
    description TEXT NOT NULL,
    brand TEXT,
    color TEXT,
    size TEXT,
    distinguishing_marks TEXT,
    lost_at TIMESTAMPTZ NOT NULL,

    -- Geo coordinates + PostGIS point
    latitude DOUBLE PRECISION NOT NULL CHECK (latitude BETWEEN -90 AND 90),
    longitude DOUBLE PRECISION NOT NULL CHECK (longitude BETWEEN -180 AND 180),
    location_geog GEOGRAPHY(Point, 4326) GENERATED ALWAYS AS (
        ST_SetSRID(ST_MakePoint(longitude, latitude), 4326)::geography
    ) STORED,
    search_radius_km REAL NOT NULL DEFAULT 10.0 CHECK (search_radius_km > 0 AND search_radius_km <= 100),
    approx_area_name TEXT NOT NULL,

    -- Column-encrypted exact street address if provided
    exact_address_ciphertext BYTEA,
    exact_address_iv BYTEA,
    exact_address_tag BYTEA,

    reward_amount NUMERIC(10, 2) CHECK (reward_amount IS NULL OR reward_amount >= 0),
    reward_currency TEXT NOT NULL DEFAULT 'INR',
    contact_preference TEXT NOT NULL DEFAULT 'in_app_only' CHECK (contact_preference IN ('in_app_only', 'opt_in_after_verify')),
    status TEXT NOT NULL DEFAULT 'open' CHECK (status IN (
        'open', 'potential_match', 'verification_pending', 'verified',
        'handover_scheduled', 'returned_closed', 'expired', 'disputed'
    )),

    -- Vector embeddings (384-d sentence-transformers, 512-d CLIP image)
    text_embedding vector(384),
    image_embedding vector(512),

    merged_into_id UUID REFERENCES lost_reports(id),
    retention_expires_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    closed_at TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_lost_status_category ON lost_reports (status, category);
CREATE INDEX IF NOT EXISTS idx_lost_user ON lost_reports (user_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_lost_at ON lost_reports (lost_at);
CREATE INDEX IF NOT EXISTS idx_lost_geog ON lost_reports USING GIST (location_geog);
CREATE INDEX IF NOT EXISTS idx_lost_text_vec ON lost_reports USING ivfflat (text_embedding vector_cosine_ops) WITH (lists = 100);
CREATE INDEX IF NOT EXISTS idx_lost_img_vec ON lost_reports USING ivfflat (image_embedding vector_cosine_ops) WITH (lists = 100);

CREATE TABLE IF NOT EXISTS found_reports (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    category TEXT NOT NULL CHECK (category IN ('phone', 'wallet', 'keys', 'bag', 'documents', 'jewelry', 'pets', 'other')),
    -- Deliberately vague public summary (no secrets)
    public_summary TEXT NOT NULL,
    description TEXT NOT NULL,
    color TEXT,
    brand TEXT,
    distinguishing_marks TEXT,
    found_at TIMESTAMPTZ NOT NULL,

    latitude DOUBLE PRECISION NOT NULL CHECK (latitude BETWEEN -90 AND 90),
    longitude DOUBLE PRECISION NOT NULL CHECK (longitude BETWEEN -180 AND 180),
    location_geog GEOGRAPHY(Point, 4326) GENERATED ALWAYS AS (
        ST_SetSRID(ST_MakePoint(longitude, latitude), 4326)::geography
    ) STORED,
    approx_area_name TEXT NOT NULL,

    held_at_type TEXT NOT NULL CHECK (held_at_type IN ('finder', 'police_station', 'security_desk', 'dropoff_partner')),
    held_at_details_ciphertext BYTEA,
    held_at_details_iv BYTEA,
    held_at_details_tag BYTEA,

    -- Encrypted finder inspection notes used strictly for verification questions
    inspection_notes_ciphertext BYTEA,
    inspection_notes_iv BYTEA,
    inspection_notes_tag BYTEA,

    status TEXT NOT NULL DEFAULT 'open' CHECK (status IN (
        'open', 'potential_match', 'verification_pending', 'verified',
        'handover_scheduled', 'returned_closed', 'expired', 'disputed'
    )),

    text_embedding vector(384),
    image_embedding vector(512),

    merged_into_id UUID REFERENCES found_reports(id),
    retention_expires_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    closed_at TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_found_status_category ON found_reports (status, category);
CREATE INDEX IF NOT EXISTS idx_found_user ON found_reports (user_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_found_at ON found_reports (found_at);
CREATE INDEX IF NOT EXISTS idx_found_geog ON found_reports USING GIST (location_geog);
CREATE INDEX IF NOT EXISTS idx_found_text_vec ON found_reports USING ivfflat (text_embedding vector_cosine_ops) WITH (lists = 100);
CREATE INDEX IF NOT EXISTS idx_found_img_vec ON found_reports USING ivfflat (image_embedding vector_cosine_ops) WITH (lists = 100);

-- ============================================================================
-- 3. REPORT IMAGES & ENCRYPTED PRIVATE PROOFS
-- ============================================================================
CREATE TABLE IF NOT EXISTS report_images (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    report_type TEXT NOT NULL CHECK (report_type IN ('lost', 'found')),
    lost_report_id UUID REFERENCES lost_reports(id) ON DELETE CASCADE,
    found_report_id UUID REFERENCES found_reports(id) ON DELETE CASCADE,
    uploader_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    storage_key TEXT NOT NULL UNIQUE,
    mime_type TEXT NOT NULL CHECK (mime_type IN ('image/jpeg', 'image/png', 'image/webp')),
    byte_size INTEGER NOT NULL CHECK (byte_size > 0 AND byte_size <= 5242880),
    sha256_hex TEXT NOT NULL,
    exif_stripped BOOLEAN NOT NULL DEFAULT TRUE,
    document_masked BOOLEAN NOT NULL DEFAULT FALSE,
    moderation_status TEXT NOT NULL DEFAULT 'approved' CHECK (moderation_status IN ('approved', 'flagged', 'rejected')),
    malware_scan_status TEXT NOT NULL DEFAULT 'clean' CHECK (malware_scan_status IN ('clean', 'infected', 'skipped_unavailable')),
    image_embedding vector(512),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CHECK (
        (report_type = 'lost' AND lost_report_id IS NOT NULL AND found_report_id IS NULL) OR
        (report_type = 'found' AND found_report_id IS NOT NULL AND lost_report_id IS NULL)
    )
);

CREATE INDEX IF NOT EXISTS idx_images_lost ON report_images (lost_report_id) WHERE lost_report_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_images_found ON report_images (found_report_id) WHERE found_report_id IS NOT NULL;

CREATE TABLE IF NOT EXISTS private_proofs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    lost_report_id UUID NOT NULL UNIQUE REFERENCES lost_reports(id) ON DELETE CASCADE,
    ciphertext BYTEA NOT NULL, -- AES-256-GCM encrypted JSON
    iv BYTEA NOT NULL,
    auth_tag BYTEA NOT NULL,
    wrapped_dek BYTEA NOT NULL,
    key_version INTEGER NOT NULL DEFAULT 1,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- ============================================================================
-- 4. MATCHES, CLAIMS & VERIFICATION ATTEMPTS
-- ============================================================================
CREATE TABLE IF NOT EXISTS matches (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    lost_report_id UUID NOT NULL REFERENCES lost_reports(id) ON DELETE CASCADE,
    found_report_id UUID NOT NULL REFERENCES found_reports(id) ON DELETE CASCADE,
    score_total NUMERIC(5, 4) NOT NULL CHECK (score_total BETWEEN 0 AND 1),
    score_text NUMERIC(5, 4) NOT NULL CHECK (score_text BETWEEN 0 AND 1),
    score_image NUMERIC(5, 4) NOT NULL CHECK (score_image BETWEEN 0 AND 1),
    score_location NUMERIC(5, 4) NOT NULL CHECK (score_location BETWEEN 0 AND 1),
    score_time NUMERIC(5, 4) NOT NULL CHECK (score_time BETWEEN 0 AND 1),
    score_attributes NUMERIC(5, 4) NOT NULL CHECK (score_attributes BETWEEN 0 AND 1),
    distance_km NUMERIC(8, 3) NOT NULL,
    explanation JSONB NOT NULL,
    status TEXT NOT NULL DEFAULT 'notified' CHECK (status IN (
        'pending', 'notified', 'claiming', 'verified', 'rejected', 'manual_confirmed', 'manual_rejected'
    )),
    manual_override_by UUID REFERENCES users(id),
    manual_override_reason TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (lost_report_id, found_report_id)
);

CREATE INDEX IF NOT EXISTS idx_matches_status_score ON matches (status, score_total DESC);
CREATE INDEX IF NOT EXISTS idx_matches_lost ON matches (lost_report_id);
CREATE INDEX IF NOT EXISTS idx_matches_found ON matches (found_report_id);

CREATE TABLE IF NOT EXISTS claims (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    match_id UUID NOT NULL REFERENCES matches(id) ON DELETE CASCADE,
    lost_report_id UUID NOT NULL REFERENCES lost_reports(id) ON DELETE CASCADE,
    found_report_id UUID NOT NULL REFERENCES found_reports(id) ON DELETE CASCADE,
    claimant_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    finder_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    status TEXT NOT NULL DEFAULT 'pending_verification' CHECK (status IN (
        'pending_verification', 'locked_out', 'passed_awaiting_finder',
        'verified', 'handover_scheduled', 'returned_closed', 'rejected', 'disputed'
    )),
    questions_ciphertext BYTEA NOT NULL,
    questions_iv BYTEA NOT NULL,
    questions_tag BYTEA NOT NULL,
    questions_wrapped_dek BYTEA NOT NULL,
    attempt_count INTEGER NOT NULL DEFAULT 0 CHECK (attempt_count >= 0),
    locked_until TIMESTAMPTZ,
    finder_confirmed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (match_id, claimant_id)
);

CREATE INDEX IF NOT EXISTS idx_claims_status ON claims (status);
CREATE INDEX IF NOT EXISTS idx_claims_claimant ON claims (claimant_id);
CREATE INDEX IF NOT EXISTS idx_claims_finder ON claims (finder_id);

CREATE TABLE IF NOT EXISTS verification_attempts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    claim_id UUID NOT NULL REFERENCES claims(id) ON DELETE CASCADE,
    attempt_number INTEGER NOT NULL CHECK (attempt_number >= 1),
    answers_ciphertext BYTEA NOT NULL,
    answers_iv BYTEA NOT NULL,
    answers_tag BYTEA NOT NULL,
    score NUMERIC(5, 4) NOT NULL,
    passed BOOLEAN NOT NULL,
    evaluation_summary TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_verif_attempts_claim ON verification_attempts (claim_id, attempt_number);

-- ============================================================================
-- 5. PRIVATE CHAT, HANDOVER CODES & RATINGS
-- ============================================================================
CREATE TABLE IF NOT EXISTS chat_threads (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    claim_id UUID NOT NULL UNIQUE REFERENCES claims(id) ON DELETE CASCADE,
    owner_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    finder_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    owner_contact_opt_in BOOLEAN NOT NULL DEFAULT FALSE,
    finder_contact_opt_in BOOLEAN NOT NULL DEFAULT FALSE,
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'closed', 'locked', 'purged')),
    retention_expires_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    closed_at TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_chat_threads_participants ON chat_threads (owner_id, finder_id);

CREATE TABLE IF NOT EXISTS chat_messages (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    thread_id UUID NOT NULL REFERENCES chat_threads(id) ON DELETE CASCADE,
    sender_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    ciphertext BYTEA NOT NULL,
    iv BYTEA NOT NULL,
    auth_tag BYTEA NOT NULL,
    wrapped_dek BYTEA NOT NULL,
    key_version INTEGER NOT NULL DEFAULT 1,
    moderation_flagged BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_chat_messages_thread_time ON chat_messages (thread_id, created_at ASC);

CREATE TABLE IF NOT EXISTS handover_codes (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    claim_id UUID NOT NULL REFERENCES claims(id) ON DELETE CASCADE,
    issued_to_user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    code_hash TEXT NOT NULL,
    recommended_spot TEXT NOT NULL,
    expires_at TIMESTAMPTZ NOT NULL,
    used_at TIMESTAMPTZ,
    used_by_user_id UUID REFERENCES users(id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_handover_claim ON handover_codes (claim_id, created_at DESC);

CREATE TABLE IF NOT EXISTS ratings (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    claim_id UUID NOT NULL REFERENCES claims(id) ON DELETE CASCADE,
    rater_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    ratee_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    score INTEGER NOT NULL CHECK (score BETWEEN 1 AND 5),
    comment TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (claim_id, rater_id)
);

CREATE INDEX IF NOT EXISTS idx_ratings_ratee ON ratings (ratee_id);

-- ============================================================================
-- 6. FLAGS, NOTIFICATIONS & APPEND-ONLY AUDIT LOGS
-- ============================================================================
CREATE TABLE IF NOT EXISTS flags (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    target_type TEXT NOT NULL CHECK (target_type IN ('lost_report', 'found_report', 'claim', 'user', 'chat_message', 'image')),
    target_id UUID NOT NULL,
    reporter_id UUID REFERENCES users(id) ON DELETE SET NULL,
    reason TEXT NOT NULL,
    severity TEXT NOT NULL DEFAULT 'medium' CHECK (severity IN ('low', 'medium', 'high', 'critical')),
    status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'reviewing', 'resolved_action', 'dismissed')),
    resolved_by UUID REFERENCES users(id),
    resolution_note TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    resolved_at TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_flags_status_sev ON flags (status, severity, created_at DESC);

CREATE TABLE IF NOT EXISTS notifications (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    title TEXT NOT NULL,
    body TEXT NOT NULL,
    link_path TEXT,
    read_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_notifications_user ON notifications (user_id, read_at, created_at DESC);

-- Append-only tamper-evident audit log
CREATE TABLE IF NOT EXISTS audit_logs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    actor_user_id UUID REFERENCES users(id) ON DELETE SET NULL,
    actor_role TEXT NOT NULL,
    action TEXT NOT NULL,
    resource_type TEXT NOT NULL,
    resource_id TEXT NOT NULL,
    ip_address TEXT,
    user_agent TEXT,
    metadata_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    prev_hash TEXT NOT NULL,
    entry_hash TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_audit_created ON audit_logs (created_at DESC);
CREATE INDEX IF NOT EXISTS idx_audit_actor ON audit_logs (actor_user_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_audit_action ON audit_logs (action);

-- Enforce append-only semantics at the database level
CREATE OR REPLACE FUNCTION prevent_audit_log_mutation() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'audit_logs is append-only; % is prohibited', TG_OP;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_audit_logs_immutable ON audit_logs;
CREATE TRIGGER trg_audit_logs_immutable
BEFORE UPDATE OR DELETE ON audit_logs
FOR EACH ROW EXECUTE FUNCTION prevent_audit_log_mutation();
