from fastapi import FastAPI
from fastapi.testclient import TestClient

from rate_limit import FailedAttemptTracker, SlidingWindowRateLimiter
from security_headers import SecurityHeadersMiddleware


def test_rate_limiter_blocks_after_limit_and_resets():
    limiter = SlidingWindowRateLimiter(max_requests=2, window_seconds=60)
    assert limiter.check("ip:127.0.0.1").allowed is True
    assert limiter.check("ip:127.0.0.1").allowed is True

    blocked = limiter.check("ip:127.0.0.1")
    assert blocked.allowed is False
    assert blocked.retry_after >= 1
    assert blocked.remaining == 0

    assert limiter.check("ip:10.0.0.2").allowed is True

    limiter.reset("ip:127.0.0.1")
    assert limiter.check("ip:127.0.0.1").allowed is True


def test_failed_attempt_tracker_locks_and_clears():
    tracker = FailedAttemptTracker(max_failures=3, window_seconds=60, lockout_seconds=120)
    assert tracker.is_locked("alice").allowed is True
    assert tracker.record_failure("alice").allowed is True
    assert tracker.record_failure("alice").allowed is True

    locked = tracker.record_failure("alice")
    assert locked.allowed is False
    assert locked.retry_after >= 1
    assert tracker.is_locked("alice").allowed is False

    tracker.clear("alice")
    assert tracker.is_locked("alice").allowed is True


def test_security_headers_protect_api_and_preserve_docs():
    app = FastAPI()
    app.add_middleware(SecurityHeadersMiddleware, enable_hsts=False)

    @app.get("/api/ping")
    def ping():
        return {"ok": True}

    client = TestClient(app)

    api_res = client.get("/api/ping")
    assert api_res.status_code == 200
    assert api_res.headers["X-Content-Type-Options"] == "nosniff"
    assert api_res.headers["X-Frame-Options"] == "DENY"
    assert api_res.headers["Referrer-Policy"] == "no-referrer"
    assert api_res.headers["Cache-Control"] == "no-store"
    assert api_res.headers["Content-Security-Policy"] == "default-src 'none'; frame-ancestors 'none'"
    assert "Strict-Transport-Security" not in api_res.headers

    docs_res = client.get("/docs")
    assert docs_res.status_code == 200
    assert "Content-Security-Policy" not in docs_res.headers
