FALLBACK_SCHEMA_VERSION = "v1_fallback"
CURRENT_SCHEMA_VERSION = "v3_clinical_enterprise"

POSTGRES_V1_FALLBACK_SCHEMA = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    version TEXT PRIMARY KEY,
    description TEXT NOT NULL DEFAULT '',
    is_fallback INTEGER NOT NULL DEFAULT 0,
    applied_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS users (
    user_id SERIAL PRIMARY KEY,
    username TEXT UNIQUE NOT NULL,
    full_name TEXT NOT NULL DEFAULT '',
    role TEXT NOT NULL DEFAULT 'analyst',
    password_hash TEXT NOT NULL,
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
    session_id TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    token_hash TEXT UNIQUE NOT NULL,
    revoked INTEGER NOT NULL DEFAULT 0,
    expires_at TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS uploads (
    upload_id TEXT PRIMARY KEY,
    original_filename TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    size_bytes BIGINT NOT NULL,
    storage_uri TEXT NOT NULL,
    uploaded_by INTEGER NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    created_at TEXT NOT NULL
);
"""

POSTGRES_V2_UNIFIED_SCHEMA = POSTGRES_V1_FALLBACK_SCHEMA + """
CREATE TABLE IF NOT EXISTS analysis_jobs (
    job_id TEXT PRIMARY KEY,
    upload_id TEXT NOT NULL REFERENCES uploads(upload_id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    status TEXT NOT NULL DEFAULT 'COMPLETED',
    total_sites INTEGER NOT NULL DEFAULT 0,
    ti_tv_ratio DOUBLE PRECISION,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS variant_loci (
    locus_id SERIAL PRIMARY KEY,
    chrom TEXT NOT NULL,
    pos BIGINT NOT NULL,
    rs_id TEXT NOT NULL DEFAULT '.',
    ref TEXT NOT NULL,
    alt TEXT NOT NULL,
    variant_type TEXT NOT NULL,
    functional_effect TEXT NOT NULL,
    genes_json TEXT NOT NULL,
    UNIQUE(chrom, pos, ref, alt)
);

CREATE TABLE IF NOT EXISTS variant_calls (
    call_id SERIAL PRIMARY KEY,
    job_id TEXT NOT NULL REFERENCES analysis_jobs(job_id) ON DELETE CASCADE,
    locus_id INTEGER NOT NULL REFERENCES variant_loci(locus_id) ON DELETE CASCADE,
    filter_status TEXT NOT NULL,
    info_raw TEXT NOT NULL DEFAULT '.'
);

CREATE TABLE IF NOT EXISTS audit_logs (
    audit_id SERIAL PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    action TEXT NOT NULL,
    resource_type TEXT NOT NULL,
    resource_id TEXT NOT NULL,
    details_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_sessions_user_id ON sessions(user_id);
CREATE INDEX IF NOT EXISTS idx_sessions_token_hash ON sessions(token_hash);
CREATE INDEX IF NOT EXISTS idx_uploads_uploaded_by ON uploads(uploaded_by);
CREATE INDEX IF NOT EXISTS idx_jobs_upload_id ON analysis_jobs(upload_id);
CREATE INDEX IF NOT EXISTS idx_calls_job_id ON variant_calls(job_id);
CREATE INDEX IF NOT EXISTS idx_loci_chrom_pos ON variant_loci(chrom, pos);
CREATE INDEX IF NOT EXISTS idx_audit_user_id ON audit_logs(user_id);
"""

SQLITE_V1_FALLBACK_SCHEMA = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS schema_migrations (
    version TEXT PRIMARY KEY,
    description TEXT NOT NULL DEFAULT '',
    is_fallback INTEGER NOT NULL DEFAULT 0,
    applied_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS users (
    user_id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT UNIQUE NOT NULL,
    full_name TEXT NOT NULL DEFAULT '',
    role TEXT NOT NULL DEFAULT 'analyst',
    password_hash TEXT NOT NULL,
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
    session_id TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    token_hash TEXT UNIQUE NOT NULL,
    revoked INTEGER NOT NULL DEFAULT 0,
    expires_at TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS uploads (
    upload_id TEXT PRIMARY KEY,
    original_filename TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    size_bytes INTEGER NOT NULL,
    storage_uri TEXT NOT NULL,
    uploaded_by INTEGER NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    created_at TEXT NOT NULL
);
"""

SQLITE_V2_UNIFIED_SCHEMA = SQLITE_V1_FALLBACK_SCHEMA + """
CREATE TABLE IF NOT EXISTS analysis_jobs (
    job_id TEXT PRIMARY KEY,
    upload_id TEXT NOT NULL REFERENCES uploads(upload_id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    status TEXT NOT NULL DEFAULT 'COMPLETED',
    total_sites INTEGER NOT NULL DEFAULT 0,
    ti_tv_ratio REAL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS variant_loci (
    locus_id INTEGER PRIMARY KEY AUTOINCREMENT,
    chrom TEXT NOT NULL,
    pos INTEGER NOT NULL,
    rs_id TEXT NOT NULL DEFAULT '.',
    ref TEXT NOT NULL,
    alt TEXT NOT NULL,
    variant_type TEXT NOT NULL,
    functional_effect TEXT NOT NULL,
    genes_json TEXT NOT NULL,
    UNIQUE(chrom, pos, ref, alt)
);

CREATE TABLE IF NOT EXISTS variant_calls (
    call_id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id TEXT NOT NULL REFERENCES analysis_jobs(job_id) ON DELETE CASCADE,
    locus_id INTEGER NOT NULL REFERENCES variant_loci(locus_id) ON DELETE CASCADE,
    filter_status TEXT NOT NULL,
    info_raw TEXT NOT NULL DEFAULT '.'
);

CREATE TABLE IF NOT EXISTS audit_logs (
    audit_id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    action TEXT NOT NULL,
    resource_type TEXT NOT NULL,
    resource_id TEXT NOT NULL,
    details_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_sessions_user_id ON sessions(user_id);
CREATE INDEX IF NOT EXISTS idx_sessions_token_hash ON sessions(token_hash);
CREATE INDEX IF NOT EXISTS idx_uploads_uploaded_by ON uploads(uploaded_by);
CREATE INDEX IF NOT EXISTS idx_jobs_upload_id ON analysis_jobs(upload_id);
CREATE INDEX IF NOT EXISTS idx_calls_job_id ON variant_calls(job_id);
CREATE INDEX IF NOT EXISTS idx_loci_chrom_pos ON variant_loci(chrom, pos);
CREATE INDEX IF NOT EXISTS idx_audit_user_id ON audit_logs(user_id);
"""
