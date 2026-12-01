import os
import re
import sqlite3
import time
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

try:
    import psycopg
    from psycopg.rows import dict_row
    HAS_PSYCOPG = True
except ImportError:
    psycopg = None
    dict_row = None
    HAS_PSYCOPG = False

BASE_DIR = Path(__file__).resolve().parents[2]
SQLITE_DB_PATH = BASE_DIR / "genomics.db"
DB_PATH = SQLITE_DB_PATH
DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()
IS_POSTGRES = DATABASE_URL.startswith(("postgresql://", "postgres://"))

ACTIVE_SCHEMA_VERSION = "uninitialized"


class HybridRow(dict):
    """Supports both dict-style row['col'] and tuple-style row[0] indexing like sqlite3.Row."""

    def __getitem__(self, key):
        if isinstance(key, int):
            return list(self.values())[key]
        return super().__getitem__(key)


def hybrid_row_factory(cursor):
    make_dict = dict_row(cursor)

    def make_row(values):
        return HybridRow(make_dict(values))

    return make_row


class PostgresCursorWrapper:
    def __init__(self, cursor, inserted_row: dict | None = None):
        self._cursor = cursor
        self._inserted_row = inserted_row
        self.rowcount = cursor.rowcount
        self.lastrowid = None
        if inserted_row:
            first_val = next(iter(inserted_row.values()), None)
            if isinstance(first_val, int):
                self.lastrowid = first_val

    def fetchone(self):
        return self._inserted_row if self._inserted_row is not None else self._cursor.fetchone()

    def fetchall(self):
        return self._cursor.fetchall()


class PostgresConnectionWrapper:
    def __init__(self, raw_conn):
        self._conn = raw_conn

    def _adapt_sql(self, sql: str) -> tuple[str, bool]:
        cleaned = sql.strip().rstrip(";")
        adapted = cleaned.replace("?", "%s")
        adapted = re.sub(r"(?i)^INSERT\s+OR\s+IGNORE\s+INTO\s+", "INSERT INTO ", adapted)
        if re.search(r"(?i)^INSERT\s+OR\s+IGNORE\s+INTO\s+", cleaned) and "ON CONFLICT" not in adapted.upper():
            adapted += " ON CONFLICT DO NOTHING"

        is_insert = bool(re.match(r"(?i)^INSERT\s+INTO\s+", adapted))
        has_returning = "RETURNING" in adapted.upper()
        has_conflict = "ON CONFLICT" in adapted.upper()

        should_return = is_insert and not has_returning and not has_conflict
        if should_return:
            adapted += " RETURNING *"
        return adapted, should_return

    def execute(self, sql: str, params: tuple | list = ()) -> PostgresCursorWrapper:
        adapted_sql, should_return = self._adapt_sql(sql)
        try:
            cur = self._conn.execute(adapted_sql, params)
            inserted_row = cur.fetchone() if should_return else None
            return PostgresCursorWrapper(cur, inserted_row=inserted_row)
        except Exception as exc:
            if HAS_PSYCOPG and isinstance(exc, psycopg.IntegrityError):
                raise sqlite3.IntegrityError(str(exc)) from exc
            raise

    def executescript(self, script: str) -> None:
        for stmt in script.split(";"):
            stmt_clean = stmt.strip()
            if stmt_clean and not stmt_clean.upper().startswith("PRAGMA"):
                self._conn.execute(stmt_clean)

    def commit(self) -> None:
        self._conn.commit()

    def rollback(self) -> None:
        self._conn.rollback()

    def close(self) -> None:
        self._conn.close()

    def __enter__(self):
        self._conn.__enter__()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        res = self._conn.__exit__(exc_type, exc_val, exc_tb)
        self._conn.close()
        return res


def get_db_connection(retries: int = 6, delay: float = 2.0):
    """Returns a transactional database connection with startup retry resilience."""
    if IS_POSTGRES:
        if not HAS_PSYCOPG:
            raise RuntimeError("DATABASE_URL is set to PostgreSQL, but 'psycopg' is not installed.")
        last_err = None
        for attempt in range(retries):
            try:
                raw_conn = psycopg.connect(DATABASE_URL, row_factory=hybrid_row_factory)
                return PostgresConnectionWrapper(raw_conn)
            except psycopg.OperationalError as exc:
                last_err = exc
                if attempt < retries - 1:
                    time.sleep(delay)
        raise last_err

    conn = sqlite3.connect(SQLITE_DB_PATH, timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


get_connection = get_db_connection


def init_db() -> str:
    global ACTIVE_SCHEMA_VERSION
    from app.database.migrations import run_migrations

    ACTIVE_SCHEMA_VERSION = run_migrations()
    return ACTIVE_SCHEMA_VERSION
