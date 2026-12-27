import hashlib
import hmac
import os
import re
import secrets
import sqlite3
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import Depends, FastAPI, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import InvalidTokenError
from pydantic import BaseModel, Field

from audit_store import (
    is_token_revoked,
    log_audit_event,
    prune_expired_revocations,
    revoke_token_jti,
)
from database import (
    DEFAULT_CURRENT_DAY,
    get_conn,
    init_db,
    recalculate_budget,
    reset_user_data,
    seed_user_data,
)
from math_engine import (
    STATE_COLORS,
    VALID_CATEGORIES,
    build_daily_array,
    calculate_health_score,
    categorize_transaction,
    forecast_spend_series,
    markov_month_end_probabilities,
    run_monte_carlo_simulation,
)
from rate_limit import FailedAttemptTracker, SlidingWindowRateLimiter
from security import (
    create_access_token,
    get_secret_key_bytes,
    hash_password,
    verify_access_token,
    verify_dummy_password,
    verify_password,
)
from security_headers import SecurityHeadersMiddleware


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db(force_reset=False)
    with get_conn() as conn:
        prune_expired_revocations(conn)
    yield


app = FastAPI(title="SmartSpend Guard API", version="3.0.0", lifespan=lifespan)

# Register SecurityHeadersMiddleware BEFORE CORSMiddleware so CORS runs outermost.
app.add_middleware(
    SecurityHeadersMiddleware,
    enable_hsts=os.getenv("SMARTSPEND_ENABLE_HSTS", "0") == "1",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)

bearer_scheme = HTTPBearer(auto_error=False)
USERNAME_RE = re.compile(r"^[a-z0-9._-]{3,32}$")
OTP_MAX_ATTEMPTS = 3

# Rate limiters & brute-force lockout trackers
register_limiter = SlidingWindowRateLimiter(max_requests=5, window_seconds=600)
login_limiter = SlidingWindowRateLimiter(max_requests=10, window_seconds=60)
login_lockout = FailedAttemptTracker(max_failures=5, window_seconds=300, lockout_seconds=300)
otp_request_limiter = SlidingWindowRateLimiter(max_requests=3, window_seconds=300)
otp_verify_limiter = SlidingWindowRateLimiter(max_requests=5, window_seconds=300)


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={"detail": "An unexpected server error occurred."},
    )


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _hash_otp(user_id: int, code: str) -> str:
    message = f"{user_id}:{code.strip()}".encode("utf-8")
    return hmac.new(get_secret_key_bytes(), message, hashlib.sha256).hexdigest()


class AuthRegisterInput(BaseModel):
    username: str = Field(..., min_length=3, max_length=32)
    password: str = Field(..., min_length=8, max_length=128)


class AuthLoginInput(BaseModel):
    username: str = Field(..., min_length=1, max_length=32)
    password: str = Field(..., min_length=1, max_length=128)


class TransactionInput(BaseModel):
    merchant: str = Field(..., min_length=2)
    mcc: str = Field(..., min_length=4, max_length=4)
    amount: float = Field(..., gt=0)
    day_of_month: int = Field(default=DEFAULT_CURRENT_DAY, ge=1, le=30)


class BudgetUpdateInput(BaseModel):
    monthly_limit: float = Field(..., gt=0)
    enforcement_level: int = Field(..., ge=1, le=3)


class RecategorizeInput(BaseModel):
    new_category: str


class ResolvePendingInput(BaseModel):
    action: str  # "approve" or "cancel"


class OtpRequestInput(BaseModel):
    merchant: str
    mcc: str
    amount: float = Field(..., gt=0)
    day_of_month: int = Field(default=DEFAULT_CURRENT_DAY, ge=1, le=30)


class OverrideVerifyInput(BaseModel):
    otp_code: str
    rationale: str = Field(..., min_length=8)


class VaultDivertInput(BaseModel):
    amount: Optional[float] = Field(default=None, gt=0)


class SimulationInput(BaseModel):
    num_accounts: int = Field(default=1000, ge=100, le=5000)
    seed: int = 42


def _decode_and_validate_credentials(
    credentials: Optional[HTTPAuthorizationCredentials],
) -> tuple[dict, dict]:
    if not credentials or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
        )
    try:
        payload = verify_access_token(credentials.credentials)
        user_id = int(payload["sub"])
        jti = payload["jti"]
    except (InvalidTokenError, KeyError, ValueError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired session token. Please log in again.",
        )

    with get_conn() as conn:
        if is_token_revoked(conn, jti):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Session token has been revoked. Please log in again.",
            )
        row = conn.execute(
            "SELECT id, username FROM users WHERE id = ?", (user_id,)
        ).fetchone()
    if not row:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Account no longer exists.",
        )
    return {"id": int(row["id"]), "username": row["username"]}, payload


def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
) -> dict:
    user, _ = _decode_and_validate_credentials(credentials)
    return user


def _get_current_day(conn, user_id: int) -> int:
    row = conn.execute(
        "SELECT COALESCE(MAX(day_of_month), ?) AS d FROM transactions WHERE user_id = ?",
        (DEFAULT_CURRENT_DAY, user_id),
    ).fetchone()
    return max(DEFAULT_CURRENT_DAY, int(row["d"]))


@app.post("/api/auth/register", status_code=status.HTTP_201_CREATED)
def register_user(payload: AuthRegisterInput, request: Request):
    ip = _client_ip(request)
    limit = register_limiter.check(f"reg:{ip}")
    if not limit.allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many registration attempts. Please try again later.",
            headers={"Retry-After": str(limit.retry_after)},
        )

    username = payload.username.strip().lower()
    if not USERNAME_RE.match(username):
        raise HTTPException(
            status_code=400,
            detail="Username must be 3–32 characters (letters, numbers, '.', '_', or '-').",
        )
    pw_hash = hash_password(payload.password)
    now = datetime.now(timezone.utc).isoformat()
    with get_conn() as conn:
        try:
            cur = conn.execute(
                "INSERT INTO users (username, password_hash, created_at) VALUES (?, ?, ?)",
                (username, pw_hash, now),
            )
            user_id = int(cur.lastrowid)
            seed_user_data(conn, user_id)
            log_audit_event(conn, "REGISTER", user_id=user_id, username=username, ip_address=ip)
            conn.commit()
        except sqlite3.IntegrityError:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="That username is already taken.",
            )

    token = create_access_token(user_id, username)
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {"id": user_id, "username": username},
    }


@app.post("/api/auth/login")
def login_user(payload: AuthLoginInput, request: Request):
    ip = _client_ip(request)
    rate = login_limiter.check(f"login:{ip}")
    if not rate.allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many login requests. Please slow down.",
            headers={"Retry-After": str(rate.retry_after)},
        )

    username = payload.username.strip().lower()
    lock_key = f"{ip}:{username}"
    lock_status = login_lockout.is_locked(lock_key)
    if not lock_status.allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Account temporarily locked due to repeated failed attempts.",
            headers={"Retry-After": str(lock_status.retry_after)},
        )

    with get_conn() as conn:
        row = conn.execute(
            "SELECT id, username, password_hash FROM users WHERE username = ?",
            (username,),
        ).fetchone()

        if not row:
            verify_dummy_password(payload.password)
            attempt = login_lockout.record_failure(lock_key)
            log_audit_event(
                conn,
                "LOCKOUT_TRIGGERED" if not attempt.allowed else "LOGIN_FAILED",
                username=username,
                ip_address=ip,
                detail="Unknown username",
            )
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid username or password.",
            )

        if not verify_password(payload.password, row["password_hash"]):
            attempt = login_lockout.record_failure(lock_key)
            log_audit_event(
                conn,
                "LOCKOUT_TRIGGERED" if not attempt.allowed else "LOGIN_FAILED",
                user_id=int(row["id"]),
                username=row["username"],
                ip_address=ip,
                detail="Invalid password",
            )
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid username or password.",
            )

        login_lockout.clear(lock_key)
        user_id = int(row["id"])
        log_audit_event(
            conn, "LOGIN_SUCCESS", user_id=user_id, username=row["username"], ip_address=ip
        )

    token = create_access_token(user_id, row["username"])
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {"id": user_id, "username": row["username"]},
    }


@app.post("/api/auth/logout")
def logout_user(
    request: Request,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
):
    user, payload = _decode_and_validate_credentials(credentials)
    with get_conn() as conn:
        revoke_token_jti(conn, payload["jti"], int(payload["exp"]))
        log_audit_event(
            conn,
            "LOGOUT",
            user_id=user["id"],
            username=user["username"],
            ip_address=_client_ip(request),
        )
    return {"message": "Logged out successfully."}


@app.get("/api/auth/me")
def get_me(current_user: dict = Depends(get_current_user)):
    return {"user": current_user}


@app.get("/api/dashboard")
def get_dashboard(current_user: dict = Depends(get_current_user)):
    uid = current_user["id"]
    with get_conn() as conn:
        current_day = _get_current_day(conn, uid)
        budget_rows = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM budgets WHERE user_id = ? ORDER BY id", (uid,)
            ).fetchall()
        ]
        tx_rows = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM transactions WHERE user_id = ? ORDER BY id DESC LIMIT 40",
                (uid,),
            ).fetchall()
        ]
        approved_rows = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM transactions WHERE user_id = ? AND status IN ('APPROVED', 'OVERRIDE_APPROVED')",
                (uid,),
            ).fetchall()
        ]
        vault_row = conn.execute(
            "SELECT balance FROM savings_vault WHERE user_id = ?", (uid,)
        ).fetchone()
        vault_balance = float(vault_row["balance"]) if vault_row else 0.0
        vault_logs = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM vault_logs WHERE user_id = ? ORDER BY id DESC LIMIT 10",
                (uid,),
            ).fetchall()
        ]
        override_logs = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM override_ledger WHERE user_id = ? ORDER BY id DESC LIMIT 10",
                (uid,),
            ).fetchall()
        ]

        total_limit = sum(b["monthly_limit"] for b in budget_rows)
        alerts = []
        enriched_budgets = []

        for b in budget_rows:
            cat_txs = [t for t in approved_rows if t["category"] == b["category"]]
            fc = forecast_spend_series(cat_txs, b["monthly_limit"], current_day)
            daily_arr = build_daily_array(cat_txs, current_day)
            markov = markov_month_end_probabilities(
                daily_arr, b["monthly_limit"], current_day
            )
            pct = (
                round((b["spent"] / b["monthly_limit"]) * 100.0, 1)
                if b["monthly_limit"] > 0
                else 0.0
            )

            b["pct_used"] = pct
            b["color"] = STATE_COLORS.get(b["state"], "green")
            b["forecast"] = {
                "daily_slope": fc["daily_slope"],
                "projected_day_30": fc["projected_day_30"],
                "breach_day": fc["breach_day"],
                "warning_message": fc["warning_message"],
            }
            b["markov"] = markov
            enriched_budgets.append(b)

            if b["state"] == "RESTRICTED":
                alerts.append(
                    {
                        "level": "red",
                        "text": f"{b['category']} is RESTRICTED ({pct}% used, Level {b['enforcement_level']}).",
                    }
                )
            elif b["state"] == "WARNING":
                alerts.append(
                    {
                        "level": "yellow",
                        "text": f"{b['category']} is at {pct}% — approaching your limit.",
                    }
                )
            elif fc["breach_day"] and fc["breach_day"] <= 30:
                alerts.append(
                    {
                        "level": "yellow",
                        "text": f"{b['category']}: {fc['warning_message']}",
                    }
                )

        overall_forecast = forecast_spend_series(approved_rows, total_limit, current_day)
        health = calculate_health_score(enriched_budgets, tx_rows, vault_balance)
        pending = [t for t in tx_rows if t["status"] == "PENDING_24H"]

        surplus = 0.0
        for b in enriched_budgets:
            allowed_so_far = (b["monthly_limit"] / 30.0) * current_day
            if b["spent"] < allowed_so_far:
                surplus += allowed_so_far - b["spent"]

        return {
            "user": current_user,
            "current_day": current_day,
            "total_limit": round(total_limit, 2),
            "total_spent": round(sum(b["spent"] for b in enriched_budgets), 2),
            "budgets": enriched_budgets,
            "transactions": tx_rows,
            "pending_approvals": pending,
            "alerts": alerts,
            "overall_forecast": overall_forecast,
            "health_score": health,
            "vault": {
                "balance": round(vault_balance, 2),
                "eligible_surplus": round(surplus, 2),
                "logs": vault_logs,
            },
            "override_logs": override_logs,
            "categories": VALID_CATEGORIES,
        }


@app.post("/api/transactions/simulate")
def simulate_transaction(
    payload: TransactionInput, current_user: dict = Depends(get_current_user)
):
    uid = current_user["id"]
    with get_conn() as conn:
        overrides = {
            r["merchant_lower"]: r["category"]
            for r in conn.execute(
                "SELECT merchant_lower, category FROM merchant_overrides WHERE user_id = ?",
                (uid,),
            ).fetchall()
        }
        category, source = categorize_transaction(
            payload.merchant, payload.mcc, overrides
        )
        budget_row = conn.execute(
            "SELECT * FROM budgets WHERE user_id = ? AND category = ?",
            (uid, category),
        ).fetchone()
        if not budget_row:
            raise HTTPException(status_code=404, detail="Budget category not found.")
        budget = dict(budget_row)

        projected = budget["spent"] + payload.amount
        ratio = projected / budget["monthly_limit"] if budget["monthly_limit"] > 0 else 999
        level = int(budget["enforcement_level"])

        if ratio < 0.8:
            tx_status = "APPROVED"
            reason = f"Authorized within {category} budget ({ratio*100:.0f}% projected)."
        elif ratio < 1.0:
            tx_status = "APPROVED"
            reason = f"Level 1 Alert: {category} reaches {ratio*100:.0f}% of monthly limit."
        else:
            if level == 1:
                tx_status = "APPROVED"
                reason = f"Level 1 Soft Alert: {category} exceeded ({ratio*100:.0f}%)."
            elif level == 2:
                tx_status = "PENDING_24H"
                reason = f"Level 2 Impulse Friction: held for 24-hour approval ({category} at {ratio*100:.0f}%)."
            else:
                tx_status = "BLOCKED"
                reason = f"Level 3 Hard Lock: {category} card spend frozen ({ratio*100:.0f}% projected)."

        now = datetime.now(timezone.utc).isoformat()
        cur = conn.execute(
            """
            INSERT INTO transactions (user_id, merchant, mcc, category, amount, status, day_of_month, reason, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                uid,
                payload.merchant.strip(),
                payload.mcc,
                category,
                round(payload.amount, 2),
                tx_status,
                payload.day_of_month,
                reason,
                now,
            ),
        )
        if tx_status == "APPROVED":
            recalculate_budget(conn, uid, category)
        conn.commit()

        return {
            "transaction_id": cur.lastrowid,
            "category": category,
            "categorization_source": source,
            "status": tx_status,
            "reason": reason,
            "enforcement_level": level,
        }


@app.put("/api/budgets/{category}")
def update_budget(
    category: str,
    payload: BudgetUpdateInput,
    current_user: dict = Depends(get_current_user),
):
    uid = current_user["id"]
    with get_conn() as conn:
        exists = conn.execute(
            "SELECT 1 FROM budgets WHERE user_id = ? AND category = ?",
            (uid, category),
        ).fetchone()
        if not exists:
            raise HTTPException(status_code=404, detail="Budget category not found.")
        conn.execute(
            "UPDATE budgets SET monthly_limit = ?, enforcement_level = ? WHERE user_id = ? AND category = ?",
            (round(payload.monthly_limit, 2), payload.enforcement_level, uid, category),
        )
        recalculate_budget(conn, uid, category)
        conn.commit()
    return {"message": f"Updated {category}."}


@app.post("/api/transactions/{tx_id}/recategorize")
def recategorize_transaction(
    tx_id: int,
    payload: RecategorizeInput,
    current_user: dict = Depends(get_current_user),
):
    if payload.new_category not in VALID_CATEGORIES:
        raise HTTPException(status_code=400, detail="Invalid category.")
    uid = current_user["id"]
    with get_conn() as conn:
        tx = conn.execute(
            "SELECT * FROM transactions WHERE id = ? AND user_id = ?", (tx_id, uid)
        ).fetchone()
        if not tx:
            raise HTTPException(status_code=404, detail="Transaction not found.")
        old_cat = tx["category"]
        conn.execute(
            "UPDATE transactions SET category = ? WHERE id = ? AND user_id = ?",
            (payload.new_category, tx_id, uid),
        )
        conn.execute(
            """
            INSERT INTO merchant_overrides (user_id, merchant_lower, category)
            VALUES (?, ?, ?)
            ON CONFLICT(user_id, merchant_lower) DO UPDATE SET category = excluded.category
            """,
            (uid, tx["merchant"].strip().lower(), payload.new_category),
        )
        recalculate_budget(conn, uid, old_cat)
        recalculate_budget(conn, uid, payload.new_category)
        conn.commit()
    return {
        "message": f"Moved '{tx['merchant']}' from {old_cat} to {payload.new_category} and saved merchant rule."
    }


@app.post("/api/transactions/{tx_id}/resolve-pending")
def resolve_pending(
    tx_id: int,
    payload: ResolvePendingInput,
    current_user: dict = Depends(get_current_user),
):
    if payload.action not in ("approve", "cancel"):
        raise HTTPException(status_code=400, detail="Action must be 'approve' or 'cancel'.")
    uid = current_user["id"]
    with get_conn() as conn:
        tx = conn.execute(
            "SELECT * FROM transactions WHERE id = ? AND user_id = ?", (tx_id, uid)
        ).fetchone()
        if not tx or tx["status"] != "PENDING_24H":
            raise HTTPException(status_code=404, detail="Pending transaction not found.")
        new_status = "APPROVED" if payload.action == "approve" else "BLOCKED"
        note = (
            "Approved after friction review."
            if payload.action == "approve"
            else "Cancelled during cooling-off period."
        )
        conn.execute(
            "UPDATE transactions SET status = ?, reason = ? WHERE id = ? AND user_id = ?",
            (new_status, note, tx_id, uid),
        )
        if new_status == "APPROVED":
            recalculate_budget(conn, uid, tx["category"])
        conn.commit()
    return {"status": new_status, "note": note}


@app.post("/api/override/request-otp")
def request_override_otp(
    payload: OtpRequestInput,
    request: Request,
    current_user: dict = Depends(get_current_user),
):
    uid = current_user["id"]
    limit = otp_request_limiter.check(f"otp_req:{uid}")
    if not limit.allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many OTP requests. Please wait before requesting a new code.",
            headers={"Retry-After": str(limit.retry_after)},
        )

    with get_conn() as conn:
        overrides = {
            r["merchant_lower"]: r["category"]
            for r in conn.execute(
                "SELECT merchant_lower, category FROM merchant_overrides WHERE user_id = ?",
                (uid,),
            ).fetchall()
        }
        category, _ = categorize_transaction(payload.merchant, payload.mcc, overrides)
        otp = f"{secrets.randbelow(1_000_000):06d}"
        otp_digest = _hash_otp(uid, otp)
        expires = (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat()
        # Invalidate any prior unused OTPs for this user
        conn.execute("UPDATE otp_codes SET used = 1 WHERE user_id = ? AND used = 0", (uid,))
        conn.execute(
            """
            INSERT INTO otp_codes (user_id, code, merchant, mcc, category, amount, day_of_month, expires_at, used, failed_attempts)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, 0)
            """,
            (
                uid,
                otp_digest,
                payload.merchant.strip(),
                payload.mcc,
                category,
                round(payload.amount, 2),
                payload.day_of_month,
                expires,
            ),
        )
        log_audit_event(
            conn,
            "OTP_REQUESTED",
            user_id=uid,
            username=current_user["username"],
            ip_address=_client_ip(request),
            detail=f"category={category}",
        )
        conn.commit()
    return {"demo_otp": otp, "expires_in_seconds": 300, "category": category}


@app.post("/api/override/verify")
def verify_override(
    payload: OverrideVerifyInput,
    request: Request,
    current_user: dict = Depends(get_current_user),
):
    uid = current_user["id"]
    ip = _client_ip(request)
    limit = otp_verify_limiter.check(f"otp_ver:{uid}")
    if not limit.allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many OTP verification attempts. Please wait.",
            headers={"Retry-After": str(limit.retry_after)},
        )

    with get_conn() as conn:
        row = conn.execute(
            """
            SELECT * FROM otp_codes
            WHERE user_id = ? AND used = 0
            ORDER BY id DESC LIMIT 1
            """,
            (uid,),
        ).fetchone()
        if not row:
            raise HTTPException(
                status_code=400, detail="Invalid or already used OTP code."
            )
        if datetime.fromisoformat(row["expires_at"]) < datetime.now(timezone.utc):
            conn.execute("UPDATE otp_codes SET used = 1 WHERE id = ?", (row["id"],))
            conn.commit()
            raise HTTPException(
                status_code=400, detail="OTP code expired. Request a new code."
            )

        candidate_digest = _hash_otp(uid, payload.otp_code)
        if not hmac.compare_digest(row["code"], candidate_digest):
            attempts = int(row["failed_attempts"]) + 1
            if attempts >= OTP_MAX_ATTEMPTS:
                conn.execute(
                    "UPDATE otp_codes SET used = 1, failed_attempts = ? WHERE id = ?",
                    (attempts, row["id"]),
                )
                log_audit_event(
                    conn,
                    "OTP_FAILED",
                    user_id=uid,
                    username=current_user["username"],
                    ip_address=ip,
                    detail="OTP invalidated after max failed attempts",
                )
                conn.commit()
                raise HTTPException(
                    status_code=400,
                    detail="Too many failed attempts. OTP invalidated — request a new code.",
                )
            conn.execute(
                "UPDATE otp_codes SET failed_attempts = ? WHERE id = ?",
                (attempts, row["id"]),
            )
            log_audit_event(
                conn,
                "OTP_FAILED",
                user_id=uid,
                username=current_user["username"],
                ip_address=ip,
                detail=f"attempt={attempts}",
            )
            conn.commit()
            raise HTTPException(
                status_code=400,
                detail=f"Invalid OTP code. {OTP_MAX_ATTEMPTS - attempts} attempt(s) remaining.",
            )

        now = datetime.now(timezone.utc).isoformat()
        cur = conn.execute(
            """
            INSERT INTO transactions (user_id, merchant, mcc, category, amount, status, day_of_month, reason, created_at)
            VALUES (?, ?, ?, ?, ?, 'OVERRIDE_APPROVED', ?, ?, ?)
            """,
            (
                uid,
                row["merchant"],
                row["mcc"],
                row["category"],
                row["amount"],
                row["day_of_month"],
                f"Break-Glass Override: {payload.rationale.strip()}",
                now,
            ),
        )
        conn.execute("UPDATE otp_codes SET used = 1 WHERE id = ?", (row["id"],))
        conn.execute(
            """
            INSERT INTO override_ledger (user_id, transaction_id, rationale, otp_verified, created_at)
            VALUES (?, ?, ?, 1, ?)
            """,
            (uid, cur.lastrowid, payload.rationale.strip(), now),
        )
        log_audit_event(
            conn,
            "OTP_VERIFIED",
            user_id=uid,
            username=current_user["username"],
            ip_address=ip,
            detail=f"transaction_id={cur.lastrowid}",
        )
        recalculate_budget(conn, uid, row["category"])
        conn.commit()
    return {"status": "OVERRIDE_APPROVED", "transaction_id": cur.lastrowid}


@app.post("/api/vault/divert")
def divert_to_vault(
    payload: VaultDivertInput, current_user: dict = Depends(get_current_user)
):
    uid = current_user["id"]
    with get_conn() as conn:
        current_day = _get_current_day(conn, uid)
        budgets = conn.execute(
            "SELECT monthly_limit, spent FROM budgets WHERE user_id = ?", (uid,)
        ).fetchall()
        surplus = sum(
            max(0.0, (b["monthly_limit"] / 30.0) * current_day - b["spent"])
            for b in budgets
        )
        surplus = round(surplus, 2)
        if surplus <= 0:
            raise HTTPException(
                status_code=400, detail="No daily budget surplus available to divert."
            )
        amount = round(min(payload.amount, surplus), 2) if payload.amount else surplus
        now = datetime.now(timezone.utc).isoformat()
        conn.execute(
            "UPDATE savings_vault SET balance = ROUND(balance + ?, 2) WHERE user_id = ?",
            (amount, uid),
        )
        conn.execute(
            "INSERT INTO vault_logs (user_id, amount, note, created_at) VALUES (?, ?, ?, ?)",
            (
                uid,
                amount,
                f"Auto-diverted unused budget pace surplus (Day {current_day})",
                now,
            ),
        )
        conn.commit()
        new_bal = conn.execute(
            "SELECT balance FROM savings_vault WHERE user_id = ?", (uid,)
        ).fetchone()["balance"]
    return {"diverted": amount, "new_vault_balance": round(float(new_bal), 2)}


@app.post("/api/simulation/run")
def run_simulation(
    payload: SimulationInput, current_user: dict = Depends(get_current_user)
):
    return run_monte_carlo_simulation(
        num_accounts=payload.num_accounts, seed=payload.seed
    )


@app.post("/api/reset")
def reset_demo(request: Request, current_user: dict = Depends(get_current_user)):
    with get_conn() as conn:
        reset_user_data(conn, current_user["id"])
        log_audit_event(
            conn,
            "RESET",
            user_id=current_user["id"],
            username=current_user["username"],
            ip_address=_client_ip(request),
        )
    return {"message": "Your demo account was reset to the Day 10 seed."}
