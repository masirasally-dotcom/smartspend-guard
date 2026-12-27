import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from audit_store import init_security_tables

DB_PATH = Path(__file__).parent / "smartspend.db"
DEFAULT_CURRENT_DAY = 10


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def compute_fsm_state(spent: float, monthly_limit: float) -> str:
    if monthly_limit <= 0:
        return "RESTRICTED"
    ratio = spent / monthly_limit
    if ratio >= 1.0:
        return "RESTRICTED"
    if ratio >= 0.8:
        return "WARNING"
    return "NORMAL"


def recalculate_budget(conn: sqlite3.Connection, user_id: int, category: str) -> None:
    row = conn.execute(
        """
        SELECT COALESCE(SUM(amount), 0) AS total
        FROM transactions
        WHERE user_id = ? AND category = ? AND status IN ('APPROVED', 'OVERRIDE_APPROVED')
        """,
        (user_id, category),
    ).fetchone()
    spent = round(float(row["total"]), 2)
    budget = conn.execute(
        "SELECT monthly_limit FROM budgets WHERE user_id = ? AND category = ?",
        (user_id, category),
    ).fetchone()
    if budget:
        state = compute_fsm_state(spent, float(budget["monthly_limit"]))
        conn.execute(
            "UPDATE budgets SET spent = ?, state = ? WHERE user_id = ? AND category = ?",
            (spent, state, user_id, category),
        )


def seed_user_data(conn: sqlite3.Connection, user_id: int) -> None:
    now = datetime.now(timezone.utc).isoformat()
    default_budgets = [
        (user_id, "Groceries", 400.0, 1),
        (user_id, "Dining Out", 300.0, 3),     # Level 3 Hard Lock demo
        (user_id, "Entertainment", 150.0, 2),  # Level 2 Impulse Friction demo
        (user_id, "Utilities", 200.0, 1),
        (user_id, "Other", 150.0, 1),
    ]
    conn.executemany(
        """
        INSERT INTO budgets (user_id, category, monthly_limit, enforcement_level)
        VALUES (?, ?, ?, ?)
        """,
        default_budgets,
    )

    seed_txs = [
        ("FreshMart Supermarket", "5411", "Groceries", 68.0, "APPROVED", 1, "Weekly produce"),
        ("City Power Co.", "4900", "Utilities", 62.0, "APPROVED", 2, "Electricity bill"),
        ("Java Bistro", "5812", "Dining Out", 42.0, "APPROVED", 2, "Dinner"),
        ("CineStar Multiplex", "7832", "Entertainment", 38.0, "APPROVED", 3, "Movie night"),
        ("GreenLeaf Grocers", "5411", "Groceries", 55.0, "APPROVED", 4, "Pantry restock"),
        ("Burger Palace", "5814", "Dining Out", 54.0, "APPROVED", 5, "Group lunch"),
        ("StreamBox Monthly", "7922", "Entertainment", 45.0, "APPROVED", 5, "Subscription"),
        ("FiberNet ISP", "4814", "Utilities", 28.0, "APPROVED", 6, "Broadband"),
        ("Corner Pharmacy", "5999", "Other", 32.0, "APPROVED", 7, "Essentials"),
        ("Artisan Roasters", "5812", "Dining Out", 65.0, "APPROVED", 8, "Weekend brunch"),
        ("GameHub Digital", "7991", "Entertainment", 42.0, "APPROVED", 9, "Digital pass"),
        ("Savanna Market", "5411", "Groceries", 62.0, "APPROVED", 9, "Weekly shop"),
        ("Urban Grill", "5812", "Dining Out", 54.0, "APPROVED", 10, "Dinner out"),
    ]
    for merchant, mcc, cat, amt, status, day, reason in seed_txs:
        conn.execute(
            """
            INSERT INTO transactions (user_id, merchant, mcc, category, amount, status, day_of_month, reason, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (user_id, merchant, mcc, cat, amt, status, day, reason, now),
        )

    conn.execute(
        "INSERT OR REPLACE INTO savings_vault (user_id, balance) VALUES (?, 24.50)",
        (user_id,),
    )
    conn.execute(
        "INSERT INTO vault_logs (user_id, amount, note, created_at) VALUES (?, ?, ?, ?)",
        (user_id, 24.50, "Initial daily-budget surplus auto-diverted", now),
    )

    for _, cat, _, _ in default_budgets:
        recalculate_budget(conn, user_id, cat)


def reset_user_data(conn: sqlite3.Connection, user_id: int) -> None:
    for table in (
        "override_ledger",
        "otp_codes",
        "vault_logs",
        "savings_vault",
        "merchant_overrides",
        "transactions",
        "budgets",
    ):
        conn.execute(f"DELETE FROM {table} WHERE user_id = ?", (user_id,))
    seed_user_data(conn, user_id)
    conn.commit()


def init_db(force_reset: bool = False) -> None:
    with get_conn() as conn:
        existing_tables = {
            r["name"]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        needs_migration = False
        if "budgets" in existing_tables:
            cols = {
                r["name"]
                for r in conn.execute("PRAGMA table_info(budgets)").fetchall()
            }
            if "user_id" not in cols:
                needs_migration = True

        if force_reset or needs_migration:
            for table in (
                "override_ledger",
                "otp_codes",
                "vault_logs",
                "savings_vault",
                "merchant_overrides",
                "transactions",
                "budgets",
                "audit_events",
                "revoked_tokens",
                "users",
            ):
                conn.execute(f"DROP TABLE IF EXISTS {table}")

        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS budgets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                category TEXT NOT NULL,
                monthly_limit REAL NOT NULL,
                enforcement_level INTEGER NOT NULL DEFAULT 1,
                spent REAL NOT NULL DEFAULT 0.0,
                state TEXT NOT NULL DEFAULT 'NORMAL',
                UNIQUE(user_id, category)
            );

            CREATE TABLE IF NOT EXISTS transactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                merchant TEXT NOT NULL,
                mcc TEXT NOT NULL,
                category TEXT NOT NULL,
                amount REAL NOT NULL,
                status TEXT NOT NULL,
                day_of_month INTEGER NOT NULL,
                reason TEXT DEFAULT '',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS savings_vault (
                user_id INTEGER PRIMARY KEY,
                balance REAL NOT NULL DEFAULT 0.0
            );

            CREATE TABLE IF NOT EXISTS vault_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                amount REAL NOT NULL,
                note TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS override_ledger (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                transaction_id INTEGER,
                rationale TEXT NOT NULL,
                otp_verified INTEGER NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS merchant_overrides (
                user_id INTEGER NOT NULL,
                merchant_lower TEXT NOT NULL,
                category TEXT NOT NULL,
                PRIMARY KEY (user_id, merchant_lower)
            );

            CREATE TABLE IF NOT EXISTS otp_codes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                code TEXT NOT NULL,
                merchant TEXT NOT NULL,
                mcc TEXT NOT NULL,
                category TEXT NOT NULL,
                amount REAL NOT NULL,
                day_of_month INTEGER NOT NULL,
                expires_at TEXT NOT NULL,
                used INTEGER NOT NULL DEFAULT 0,
                failed_attempts INTEGER NOT NULL DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS payment_intents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    checkout_request_id TEXT UNIQUE NOT NULL,
    phone_number TEXT NOT NULL,
    amount_kes INTEGER NOT NULL,
    category TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'PENDING',
    mpesa_receipt_number TEXT,
    result_code INTEGER,
    result_desc TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
            """
        )

        # Backfill failed_attempts on existing smartspend.db files without wiping data
        otp_cols = {
            r["name"]
            for r in conn.execute("PRAGMA table_info(otp_codes)").fetchall()
        }
        if "failed_attempts" not in otp_cols:
            conn.execute(
                "ALTER TABLE otp_codes ADD COLUMN failed_attempts INTEGER NOT NULL DEFAULT 0"
            )

        init_security_tables(conn)
        conn.commit()

def create_payment_intent(
        conn,
        user_id: int,
        checkout_request_id: str,
        phone_number: str,
        amount_kes: int,
        category: str,
) -> None:
    conn.execute(
        """
        INSERT INTO payment_intents (
            user_id, checkout_request_id, phone_number, amount_kes, category, status
        ) VALUES (?, ?, ?, ?, ?, 'PENDING')
        """,
        (user_id, checkout_request_id, phone_number, amount_kes, category),
    )
    conn.commit()

def update_payment_intent_status(
conn,
checkout_request_id: str,
status: str,
mpesa_receipt_number: str | None = None,
result_code: int | None = None,
result_desc: str | None = None,
) -> None:
    conn.execute(
        """
        UPDATE payment_intents
        SET status = ?,
            mpesa_receipt_number = COALESCE(?, mpesa_receipt_number),
            result_code = ?,
            result_desc = ?,
            updated_at = CURRENT_TIMESTAMP
        WHERE checkout_request_id = ?
        AND status = 'PENDING'
        """,
        (status, mpesa_receipt_number, result_code, result_desc, checkout_request_id),
    )
    conn.commit()

