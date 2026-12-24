import random
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from database import DEFAULT_CURRENT_DAY, get_conn, init_db, recalculate_budget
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


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db(force_reset=False)
    yield


app = FastAPI(title="SmartSpend Guard API", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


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


def _get_current_day(conn) -> int:
    row = conn.execute("SELECT COALESCE(MAX(day_of_month), ?) AS d FROM transactions", (DEFAULT_CURRENT_DAY,)).fetchone()
    return max(DEFAULT_CURRENT_DAY, int(row["d"]))


@app.get("/api/dashboard")
def get_dashboard():
    with get_conn() as conn:
        current_day = _get_current_day(conn)
        budget_rows = [dict(r) for r in conn.execute("SELECT * FROM budgets ORDER BY id").fetchall()]
        tx_rows = [dict(r) for r in conn.execute("SELECT * FROM transactions ORDER BY id DESC LIMIT 40").fetchall()]
        approved_rows = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM transactions WHERE status IN ('APPROVED', 'OVERRIDE_APPROVED')"
            ).fetchall()
        ]
        vault_balance = float(conn.execute("SELECT balance FROM savings_vault WHERE id = 1").fetchone()["balance"])
        vault_logs = [dict(r) for r in conn.execute("SELECT * FROM vault_logs ORDER BY id DESC LIMIT 10").fetchall()]
        override_logs = [dict(r) for r in conn.execute("SELECT * FROM override_ledger ORDER BY id DESC LIMIT 10").fetchall()]

        total_limit = sum(b["monthly_limit"] for b in budget_rows)
        alerts = []
        enriched_budgets = []

        for b in budget_rows:
            cat_txs = [t for t in approved_rows if t["category"] == b["category"]]
            fc = forecast_spend_series(cat_txs, b["monthly_limit"], current_day)
            daily_arr = build_daily_array(cat_txs, current_day)
            markov = markov_month_end_probabilities(daily_arr, b["monthly_limit"], current_day)
            pct = round((b["spent"] / b["monthly_limit"]) * 100.0, 1) if b["monthly_limit"] > 0 else 0.0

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
                alerts.append({"level": "red", "text": f"{b['category']} is RESTRICTED ({pct}% used, Level {b['enforcement_level']})."})
            elif b["state"] == "WARNING":
                alerts.append({"level": "yellow", "text": f"{b['category']} is at {pct}% — approaching your limit."})
            elif fc["breach_day"] and fc["breach_day"] <= 30:
                alerts.append({"level": "yellow", "text": f"{b['category']}: {fc['warning_message']}"})

        overall_forecast = forecast_spend_series(approved_rows, total_limit, current_day)
        health = calculate_health_score(enriched_budgets, tx_rows, vault_balance)
        pending = [t for t in tx_rows if t["status"] == "PENDING_24H"]

        surplus = 0.0
        for b in enriched_budgets:
            allowed_so_far = (b["monthly_limit"] / 30.0) * current_day
            if b["spent"] < allowed_so_far:
                surplus += allowed_so_far - b["spent"]

        return {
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
def simulate_transaction(payload: TransactionInput):
    with get_conn() as conn:
        overrides = {
            r["merchant_lower"]: r["category"]
            for r in conn.execute("SELECT merchant_lower, category FROM merchant_overrides").fetchall()
        }
        category, source = categorize_transaction(payload.merchant, payload.mcc, overrides)
        budget = dict(conn.execute("SELECT * FROM budgets WHERE category = ?", (category,)).fetchone())

        projected = budget["spent"] + payload.amount
        ratio = projected / budget["monthly_limit"] if budget["monthly_limit"] > 0 else 999
        level = int(budget["enforcement_level"])

        if ratio < 0.8:
            status = "APPROVED"
            reason = f"Authorized within {category} budget ({ratio*100:.0f}% projected)."
        elif ratio < 1.0:
            status = "APPROVED"
            reason = f"Level 1 Alert: {category} reaches {ratio*100:.0f}% of monthly limit."
        else:
            if level == 1:
                status = "APPROVED"
                reason = f"Level 1 Soft Alert: {category} exceeded ({ratio*100:.0f}%)."
            elif level == 2:
                status = "PENDING_24H"
                reason = f"Level 2 Impulse Friction: held for 24-hour approval ({category} at {ratio*100:.0f}%)."
            else:
                status = "BLOCKED"
                reason = f"Level 3 Hard Lock: {category} card spend frozen ({ratio*100:.0f}% projected)."

        now = datetime.now(timezone.utc).isoformat()
        cur = conn.execute(
            """
            INSERT INTO transactions (merchant, mcc, category, amount, status, day_of_month, reason, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (payload.merchant.strip(), payload.mcc, category, round(payload.amount, 2), status, payload.day_of_month, reason, now),
        )
        if status == "APPROVED":
            recalculate_budget(conn, category)
        conn.commit()

        return {
            "transaction_id": cur.lastrowid,
            "category": category,
            "categorization_source": source,
            "status": status,
            "reason": reason,
            "enforcement_level": level,
        }


@app.put("/api/budgets/{category}")
def update_budget(category: str, payload: BudgetUpdateInput):
    with get_conn() as conn:
        exists = conn.execute("SELECT 1 FROM budgets WHERE category = ?", (category,)).fetchone()
        if not exists:
            raise HTTPException(status_code=404, detail="Budget category not found.")
        conn.execute(
            "UPDATE budgets SET monthly_limit = ?, enforcement_level = ? WHERE category = ?",
            (round(payload.monthly_limit, 2), payload.enforcement_level, category),
        )
        recalculate_budget(conn, category)
        conn.commit()
    return {"message": f"Updated {category}."}


@app.post("/api/transactions/{tx_id}/recategorize")
def recategorize_transaction(tx_id: int, payload: RecategorizeInput):
    if payload.new_category not in VALID_CATEGORIES:
        raise HTTPException(status_code=400, detail="Invalid category.")
    with get_conn() as conn:
        tx = conn.execute("SELECT * FROM transactions WHERE id = ?", (tx_id,)).fetchone()
        if not tx:
            raise HTTPException(status_code=404, detail="Transaction not found.")
        old_cat = tx["category"]
        conn.execute("UPDATE transactions SET category = ? WHERE id = ?", (payload.new_category, tx_id))
        conn.execute(
            """
            INSERT INTO merchant_overrides (merchant_lower, category)
            VALUES (?, ?)
            ON CONFLICT(merchant_lower) DO UPDATE SET category = excluded.category
            """,
            (tx["merchant"].strip().lower(), payload.new_category),
        )
        recalculate_budget(conn, old_cat)
        recalculate_budget(conn, payload.new_category)
        conn.commit()
    return {"message": f"Moved '{tx['merchant']}' from {old_cat} to {payload.new_category} and saved merchant rule."}


@app.post("/api/transactions/{tx_id}/resolve-pending")
def resolve_pending(tx_id: int, payload: ResolvePendingInput):
    if payload.action not in ("approve", "cancel"):
        raise HTTPException(status_code=400, detail="Action must be 'approve' or 'cancel'.")
    with get_conn() as conn:
        tx = conn.execute("SELECT * FROM transactions WHERE id = ?", (tx_id,)).fetchone()
        if not tx or tx["status"] != "PENDING_24H":
            raise HTTPException(status_code=404, detail="Pending transaction not found.")
        new_status = "APPROVED" if payload.action == "approve" else "BLOCKED"
        note = "Approved after friction review." if payload.action == "approve" else "Cancelled during cooling-off period."
        conn.execute("UPDATE transactions SET status = ?, reason = ? WHERE id = ?", (new_status, note, tx_id))
        if new_status == "APPROVED":
            recalculate_budget(conn, tx["category"])
        conn.commit()
    return {"status": new_status, "note": note}


@app.post("/api/override/request-otp")
def request_override_otp(payload: OtpRequestInput):
    with get_conn() as conn:
        overrides = {
            r["merchant_lower"]: r["category"]
            for r in conn.execute("SELECT merchant_lower, category FROM merchant_overrides").fetchall()
        }
        category, _ = categorize_transaction(payload.merchant, payload.mcc, overrides)
        otp = f"{random.randint(100000, 999999)}"
        expires = (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat()
        conn.execute(
            """
            INSERT INTO otp_codes (code, merchant, mcc, category, amount, day_of_month, expires_at, used)
            VALUES (?, ?, ?, ?, ?, ?, ?, 0)
            """,
            (otp, payload.merchant.strip(), payload.mcc, category, round(payload.amount, 2), payload.day_of_month, expires),
        )
        conn.commit()
    return {"demo_otp": otp, "expires_in_seconds": 300, "category": category}


@app.post("/api/override/verify")
def verify_override(payload: OverrideVerifyInput):
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM otp_codes WHERE code = ? AND used = 0 ORDER BY id DESC LIMIT 1",
            (payload.otp_code.strip(),),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=400, detail="Invalid or already used OTP code.")
        if datetime.fromisoformat(row["expires_at"]) < datetime.now(timezone.utc):
            raise HTTPException(status_code=400, detail="OTP code expired. Request a new code.")

        now = datetime.now(timezone.utc).isoformat()
        cur = conn.execute(
            """
            INSERT INTO transactions (merchant, mcc, category, amount, status, day_of_month, reason, created_at)
            VALUES (?, ?, ?, ?, 'OVERRIDE_APPROVED', ?, ?, ?)
            """,
            (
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
            "INSERT INTO override_ledger (transaction_id, rationale, otp_verified, created_at) VALUES (?, ?, 1, ?)",
            (cur.lastrowid, payload.rationale.strip(), now),
        )
        recalculate_budget(conn, row["category"])
        conn.commit()
    return {"status": "OVERRIDE_APPROVED", "transaction_id": cur.lastrowid}


@app.post("/api/vault/divert")
def divert_to_vault(payload: VaultDivertInput):
    with get_conn() as conn:
        current_day = _get_current_day(conn)
        budgets = conn.execute("SELECT monthly_limit, spent FROM budgets").fetchall()
        surplus = sum(max(0.0, (b["monthly_limit"] / 30.0) * current_day - b["spent"]) for b in budgets)
        surplus = round(surplus, 2)
        if surplus <= 0:
            raise HTTPException(status_code=400, detail="No daily budget surplus available to divert.")
        amount = round(min(payload.amount, surplus), 2) if payload.amount else surplus
        now = datetime.now(timezone.utc).isoformat()
        conn.execute("UPDATE savings_vault SET balance = ROUND(balance + ?, 2) WHERE id = 1", (amount,))
        conn.execute(
            "INSERT INTO vault_logs (amount, note, created_at) VALUES (?, ?, ?)",
            (amount, f"Auto-diverted unused budget pace surplus (Day {current_day})", now),
        )
        conn.commit()
        new_bal = conn.execute("SELECT balance FROM savings_vault WHERE id = 1").fetchone()["balance"]
    return {"diverted": amount, "new_vault_balance": round(float(new_bal), 2)}


@app.post("/api/simulation/run")
def run_simulation(payload: SimulationInput):
    return run_monte_carlo_simulation(num_accounts=payload.num_accounts, seed=payload.seed)


@app.post("/api/reset")
def reset_demo():
    init_db(force_reset=True)
    return {"message": "Demo database reset to initial state."}