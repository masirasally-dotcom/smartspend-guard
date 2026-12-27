"""Standalone SQLite store for security audit logs and revoked JWT identifiers."""

from datetime import datetime, timezone
import sqlite3
from typing import Optional


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def init_security_tables(conn: sqlite3.Connection) -> None:
    """Create audit_events and revoked_tokens tables if they do not exist."""
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS audit_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL,
            event_type TEXT NOT NULL,
            user_id INTEGER,
            username TEXT,
            ip_address TEXT,
            detail TEXT
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS revoked_tokens (
            jti TEXT PRIMARY KEY,
            expires_at INTEGER NOT NULL,
            revoked_at TEXT NOT NULL
        )
        """
    )
    conn.commit()


def log_audit_event(
    conn: sqlite3.Connection,
    event_type: str,
    user_id: Optional[int] = None,
    username: Optional[str] = None,
    ip_address: Optional[str] = None,
    detail: Optional[str] = None,
) -> None:
    """Append a security event. Never pass plaintext passwords, OTPs, or JWTs."""
    conn.execute(
        """
        INSERT INTO audit_events (created_at, event_type, user_id, username, ip_address, detail)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (_utc_now_iso(), event_type, user_id, username, ip_address, detail),
    )
    conn.commit()


def revoke_token_jti(conn: sqlite3.Connection, jti: str, expires_at: int) -> None:
    """Mark a JWT jti as revoked until its original expiry epoch timestamp."""
    conn.execute(
        """
        INSERT OR IGNORE INTO revoked_tokens (jti, expires_at, revoked_at)
        VALUES (?, ?, ?)
        """,
        (jti, expires_at, _utc_now_iso()),
    )
    conn.commit()


def is_token_revoked(conn: sqlite3.Connection, jti: str) -> bool:
    """Return True if the JWT jti has been revoked."""
    row = conn.execute(
        "SELECT 1 FROM revoked_tokens WHERE jti = ?",
        (jti,),
    ).fetchone()
    return row is not None


def prune_expired_revocations(conn: sqlite3.Connection, now_epoch: Optional[int] = None) -> int:
    """Delete revoked_tokens rows whose original JWT expiry has already passed."""
    cutoff = now_epoch if now_epoch is not None else int(datetime.now(timezone.utc).timestamp())
    cursor = conn.execute(
        "DELETE FROM revoked_tokens WHERE expires_at <= ?",
        (cutoff,),
    )
    conn.commit()
    return cursor.rowcount
