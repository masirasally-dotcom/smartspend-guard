import sqlite3

from audit_store import (
    init_security_tables,
    is_token_revoked,
    log_audit_event,
    prune_expired_revocations,
    revoke_token_jti,
)


def _make_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    init_security_tables(conn)
    return conn


def test_audit_event_logging():
    conn = _make_conn()
    log_audit_event(
        conn,
        event_type="LOGIN_FAILED",
        username="sally_demo",
        ip_address="127.0.0.1",
        detail="Invalid credentials",
    )
    row = conn.execute(
        "SELECT event_type, username, ip_address, detail FROM audit_events"
    ).fetchone()
    assert row == ("LOGIN_FAILED", "sally_demo", "127.0.0.1", "Invalid credentials")


def test_token_revocation_and_pruning():
    conn = _make_conn()
    revoke_token_jti(conn, "jti-expired", expires_at=1000)
    revoke_token_jti(conn, "jti-active", expires_at=9999999999)

    assert is_token_revoked(conn, "jti-expired") is True
    assert is_token_revoked(conn, "jti-active") is True
    assert is_token_revoked(conn, "jti-unknown") is False

    deleted = prune_expired_revocations(conn, now_epoch=2000)
    assert deleted == 1
    assert is_token_revoked(conn, "jti-expired") is False
    assert is_token_revoked(conn, "jti-active") is True
