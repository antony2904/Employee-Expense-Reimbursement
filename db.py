import os
import sqlite3
from datetime import datetime, timezone

SCHEMA_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "schema.sql")

DEFAULT_CATEGORY_LIMITS = {
    "Travel": 1500.00,
    "Meals": 400.00,
    "Office Purchases": 500.00,
    "Lodging": 1200.00,
    "Software & Subscriptions": 300.00,
    "Client Entertainment": 600.00,
    "Miscellaneous": 250.00,
}

PAYMENT_METHODS = [
    "Personal Card",
    "Corporate Card",
    "Cash",
    "Bank Transfer",
]

DEPARTMENTS = [
    "Engineering",
    "Sales",
    "Finance",
    "Operations",
    "Product",
    "People & HR",
]

CLAIM_STATUSES = ["Draft", "Submitted", "Approved", "Rejected", "Paid"]


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def get_connection(db_path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db(db_path: str) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
    with open(SCHEMA_PATH, "r", encoding="utf-8") as f:
        schema_sql = f.read()

    conn = get_connection(db_path)
    try:
        conn.executescript(schema_sql)
        now = utc_now_iso()
        for category, limit_val in DEFAULT_CATEGORY_LIMITS.items():
            conn.execute(
                """
                INSERT OR IGNORE INTO category_limits (category, monthly_limit, updated_at)
                VALUES (?, ?, ?)
                """,
                (category, limit_val, now),
            )
        conn.commit()
    finally:
        conn.close()
