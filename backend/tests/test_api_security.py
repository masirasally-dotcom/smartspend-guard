from pathlib import Path

from fastapi.testclient import TestClient
import pytest

import database
import main


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    test_db = tmp_path / "test_smartspend.db"
    monkeypatch.setattr(database, "DB_PATH", test_db)
    database.init_db(force_reset=True)

    # Reset in-memory limiters between tests
    main.register_limiter.reset()
    main.login_limiter.reset()
    main.login_lockout.reset_all()
    main.otp_request_limiter.reset()
    main.otp_verify_limiter.reset()

    with TestClient(main.app) as c:
        yield c


def _register(client: TestClient, username: str, password: str = "StrongPass123!"):
    res = client.post(
        "/api/auth/register",
        json={"username": username, "password": password},
    )
    assert res.status_code == 201
    return res.json()


def test_unauthenticated_access_rejected_and_headers_present(client: TestClient):
    res = client.get("/api/dashboard")
    assert res.status_code == 401
    assert res.headers["X-Content-Type-Options"] == "nosniff"
    assert res.headers["X-Frame-Options"] == "DENY"
    assert res.headers["Cache-Control"] == "no-store"


def test_logout_revokes_jwt_immediately(client: TestClient):
    auth = _register(client, "alice_logout")
    headers = {"Authorization": f"Bearer {auth['access_token']}"}

    assert client.get("/api/auth/me", headers=headers).status_code == 200
    assert client.post("/api/auth/logout", headers=headers).status_code == 200
    # Same token must now be rejected
    assert client.get("/api/auth/me", headers=headers).status_code == 401


def test_login_lockout_after_repeated_failures(client: TestClient):
    _register(client, "bob_lock")
    for _ in range(5):
        r = client.post(
            "/api/auth/login",
            json={"username": "bob_lock", "password": "WrongPassword!"},
        )
        assert r.status_code == 401

    locked = client.post(
        "/api/auth/login",
        json={"username": "bob_lock", "password": "StrongPass123!"},
    )
    assert locked.status_code == 429
    assert "Retry-After" in locked.headers


def test_cross_user_isolation(client: TestClient):
    alice = _register(client, "alice_iso")
    bob = _register(client, "bob_iso")

    alice_headers = {"Authorization": f"Bearer {alice['access_token']}"}
    bob_headers = {"Authorization": f"Bearer {bob['access_token']}"}

    bob_dash = client.get("/api/dashboard", headers=bob_headers).json()
    bob_tx_id = bob_dash["transactions"][0]["id"]

    res = client.post(
        f"/api/transactions/{bob_tx_id}/recategorize",
        json={"new_category": "Other"},
        headers=alice_headers,
    )
    assert res.status_code == 404


def test_otp_is_hashed_single_use_and_capped(client: TestClient):
    auth = _register(client, "carol_otp")
    headers = {"Authorization": f"Bearer {auth['access_token']}"}

    otp_res = client.post(
        "/api/override/request-otp",
        json={"merchant": "Steak House", "mcc": "5812", "amount": 250.0, "day_of_month": 10},
        headers=headers,
    )
    assert otp_res.status_code == 200
    demo_otp = otp_res.json()["demo_otp"]

    # Confirm DB does NOT store plaintext OTP
    with database.get_conn() as conn:
        stored_code = conn.execute("SELECT code FROM otp_codes ORDER BY id DESC LIMIT 1").fetchone()["code"]
    assert stored_code != demo_otp
    assert len(stored_code) == 64  # SHA-256 hex digest

    # Valid OTP works once
    ok = client.post(
        "/api/override/verify",
        json={"otp_code": demo_otp, "rationale": "Client dinner approved"},
        headers=headers,
    )
    assert ok.status_code == 200
    assert ok.json()["status"] == "OVERRIDE_APPROVED"

    # Reusing the same OTP must fail
    reuse = client.post(
        "/api/override/verify",
        json={"otp_code": demo_otp, "rationale": "Trying to reuse OTP"},
        headers=headers,
    )
    assert reuse.status_code == 400
