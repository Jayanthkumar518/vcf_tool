import sqlite3
from app.database.connection import get_db_connection


class DuplicateUserError(Exception):
    """Raised when a unique constraint on users.username is violated."""


def create_user(
    username: str,
    full_name: str,
    password_hash: str,
    role: str,
    created_at: str,
) -> dict:
    try:
        with get_db_connection() as conn:
            cursor = conn.execute(
                """
                INSERT INTO users (username, full_name, role, password_hash, is_active, created_at)
                VALUES (?, ?, ?, ?, 1, ?)
                """,
                (username, full_name, role, password_hash, created_at),
            )
            user_id = cursor.lastrowid
            row = conn.execute(
                """
                SELECT user_id, username, full_name, role, is_active, created_at
                FROM users WHERE user_id = ?
                """,
                (user_id,),
            ).fetchone()
            return dict(row)
    except sqlite3.IntegrityError as exc:
        raise DuplicateUserError("User already exists.") from exc


def get_user_by_username(username: str) -> dict | None:
    with get_db_connection() as conn:
        row = conn.execute(
            """
            SELECT user_id, username, full_name, role, password_hash, is_active, created_at
            FROM users WHERE username = ?
            """,
            (username,),
        ).fetchone()
        return dict(row) if row else None


def get_user_by_id(user_id: int) -> dict | None:
    with get_db_connection() as conn:
        row = conn.execute(
            """
            SELECT user_id, username, full_name, role, is_active, created_at
            FROM users WHERE user_id = ?
            """,
            (user_id,),
        ).fetchone()
        return dict(row) if row else None


def create_session(
    session_id: str,
    user_id: int,
    token_hash: str,
    expires_at: str,
    created_at: str,
) -> dict:
    with get_db_connection() as conn:
        conn.execute(
            """
            INSERT INTO sessions (session_id, user_id, token_hash, revoked, expires_at, created_at)
            VALUES (?, ?, ?, 0, ?, ?)
            """,
            (session_id, user_id, token_hash, expires_at, created_at),
        )
        return {
            "session_id": session_id,
            "user_id": user_id,
            "revoked": 0,
            "expires_at": expires_at,
            "created_at": created_at,
        }


def get_session_by_id(session_id: str) -> dict | None:
    with get_db_connection() as conn:
        row = conn.execute(
            """
            SELECT session_id, user_id, token_hash, revoked, expires_at, created_at
            FROM sessions WHERE session_id = ?
            """,
            (session_id,),
        ).fetchone()
        return dict(row) if row else None


def revoke_session(session_id: str) -> bool:
    with get_db_connection() as conn:
        cursor = conn.execute(
            "UPDATE sessions SET revoked = 1 WHERE session_id = ? AND revoked = 0",
            (session_id,),
        )
        return cursor.rowcount > 0