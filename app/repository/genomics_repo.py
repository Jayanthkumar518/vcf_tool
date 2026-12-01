import json
from datetime import datetime, timezone
from app.database import connection


def _has_v2_genomic_tables(conn) -> bool:
    if connection.IS_POSTGRES:
        row = conn.execute(
            """
            SELECT 1 FROM information_schema.tables
            WHERE table_schema = 'public' AND table_name = 'analysis_jobs'
            """
        ).fetchone()
    else:
        row = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='analysis_jobs'"
        ).fetchone()
    return row is not None


def save_upload_and_variants_tx(
    upload_record: dict,
    job_record: dict,
    variant_rows: list[dict],
) -> None:
    with connection.get_db_connection() as conn:
        conn.execute(
            """
            INSERT INTO uploads (upload_id, original_filename, sha256, size_bytes, storage_uri, uploaded_by, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                upload_record["upload_id"],
                upload_record["original_filename"],
                upload_record["sha256"],
                upload_record["size_bytes"],
                upload_record["storage_uri"],
                upload_record["uploaded_by"],
                upload_record["created_at"],
            ),
        )

        if not _has_v2_genomic_tables(conn):
            return

        conn.execute(
            """
            INSERT INTO analysis_jobs (job_id, upload_id, user_id, status, total_sites, ti_tv_ratio, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                job_record["job_id"],
                job_record["upload_id"],
                job_record["user_id"],
                job_record["status"],
                job_record["total_sites"],
                job_record["ti_tv_ratio"],
                job_record["created_at"],
            ),
        )

        for row in variant_rows:
            alt_joined = ",".join(row["alt"])
            genes_json = json.dumps(row["genes"])

            conn.execute(
                """
                INSERT OR IGNORE INTO variant_loci
                    (chrom, pos, rs_id, ref, alt, variant_type, functional_effect, genes_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    row["chrom"],
                    row["pos"],
                    row["id"],
                    row["ref"],
                    alt_joined,
                    row["variant_type"],
                    row["functional_effect"],
                    genes_json,
                ),
            )

            locus = conn.execute(
                """
                SELECT locus_id FROM variant_loci
                WHERE chrom = ? AND pos = ? AND ref = ? AND alt = ?
                """,
                (row["chrom"], row["pos"], row["ref"], alt_joined),
            ).fetchone()

            if locus:
                conn.execute(
                    """
                    INSERT INTO variant_calls (job_id, locus_id, filter_status, info_raw)
                    VALUES (?, ?, ?, ?)
                    """,
                    (
                        job_record["job_id"],
                        locus["locus_id"],
                        row["filter"],
                        row.get("info_raw", "."),
                    ),
                )


def list_uploads_by_user(user_id: int, limit: int = 25) -> list[dict]:
    with connection.get_db_connection() as conn:
        rows = conn.execute(
            """
            SELECT u.upload_id, u.original_filename, u.sha256, u.size_bytes, u.created_at,
                   j.job_id, j.status AS job_status, j.total_sites, j.ti_tv_ratio
            FROM uploads u
            LEFT JOIN analysis_jobs j ON u.upload_id = j.upload_id
            WHERE u.uploaded_by = ?
            ORDER BY u.created_at DESC
            LIMIT ?
            """,
            (user_id, limit),
        ).fetchall()
        return [dict(r) for r in rows]


def log_audit_event(
    user_id: int,
    action: str,
    resource_type: str,
    resource_id: str,
    details: dict | None = None,
) -> None:
    """Records immutable compliance audit events for HIPAA/GDPR governance."""
    now = datetime.now(timezone.utc).isoformat()
    try:
        with connection.get_db_connection() as conn:
            conn.execute(
                """
                INSERT INTO audit_logs (user_id, action, resource_type, resource_id, details_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    user_id,
                    action,
                    resource_type,
                    resource_id,
                    json.dumps(details or {}, default=str),
                    now,
                ),
            )
    except Exception:
        pass


def list_audit_logs(user_id: int, limit: int = 50) -> list[dict]:
    with connection.get_db_connection() as conn:
        rows = conn.execute(
            """
            SELECT audit_id, user_id, action, resource_type, resource_id, details_json, created_at
            FROM audit_logs
            WHERE user_id = ?
            ORDER BY audit_id DESC
            LIMIT ?
            """,
            (user_id, limit),
        ).fetchall()
        out = []
        for r in rows:
            item = dict(r)
            try:
                item["details"] = json.loads(item.pop("details_json", "{}"))
            except Exception:
                item["details"] = {}
            out.append(item)
        return out
