from datetime import datetime, timezone
from app.database import connection, schema


def _reconcile_postgres_v2_tables(conn) -> None:
    """Ensures schema_migrations has description and genomic tables match v2 column layout."""
    conn.execute("ALTER TABLE IF EXISTS schema_migrations ADD COLUMN IF NOT EXISTS description TEXT NOT NULL DEFAULT ''")

    has_old_jobs = conn.execute(
        """
        SELECT 1 FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = 'analysis_jobs' AND column_name = 'analysis_id'
        """
    ).fetchone()
    if has_old_jobs:
        conn.executescript("DROP TABLE IF EXISTS variant_calls, variant_loci, analysis_jobs, reports CASCADE;")


def run_migrations() -> str:
    """Applies v2 unified schema with automatic fallback to v1 schema if a migration error occurs."""
    now = datetime.now(timezone.utc).isoformat()
    v2_ddl = (
        schema.POSTGRES_V2_UNIFIED_SCHEMA
        if connection.IS_POSTGRES
        else schema.SQLITE_V2_UNIFIED_SCHEMA
    )
    v1_ddl = (
        schema.POSTGRES_V1_FALLBACK_SCHEMA
        if connection.IS_POSTGRES
        else schema.SQLITE_V1_FALLBACK_SCHEMA
    )

    try:
        with connection.get_db_connection() as conn:
            if connection.IS_POSTGRES:
                _reconcile_postgres_v2_tables(conn)
            conn.executescript(v2_ddl)
            conn.execute(
                """
                INSERT INTO schema_migrations (version, description, is_fallback, applied_at)
                VALUES (?, ?, 0, ?)
                ON CONFLICT (version) DO NOTHING
                """,
                (
                    schema.CURRENT_SCHEMA_VERSION,
                    "Unified auth, session revocation, upload provenance, and normalized variant tables",
                    now,
                ),
            )
        return schema.CURRENT_SCHEMA_VERSION
    except Exception as exc:
        with connection.get_db_connection() as conn:
            conn.executescript(v1_ddl)
            conn.execute(
                """
                INSERT INTO schema_migrations (version, description, is_fallback, applied_at)
                VALUES (?, ?, 1, ?)
                ON CONFLICT (version) DO NOTHING
                """,
                (
                    schema.FALLBACK_SCHEMA_VERSION,
                    f"Versioned fallback schema activated after migration error: {exc}",
                    now,
                ),
            )
        return schema.FALLBACK_SCHEMA_VERSION
