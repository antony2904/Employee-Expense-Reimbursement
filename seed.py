"""
Database setup & realistic 25-person company seed script.

Run `python seed.py` to initialize the SQLite database, populate 25 employees
(including Employee, Manager, and Finance test users), sample receipt files,
sample expense claims across all 5 statuses, and generate `reports/sample_expense_report.csv`.
"""

from __future__ import annotations

import argparse
import os
from datetime import date, timedelta

from config import Config
from db import get_connection, init_db
from services import (
    build_report,
    create_claim,
    create_employee,
    export_claims_csv,
    get_employee,
    mark_claim_paid,
    review_claim,
)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

SAMPLE_EMPLOYEES = [
    # Core test accounts featured on Login page
    ("EMP-001", "Maya Lin", "Engineering", "maya.lin@northstar.io", "employee"),
    ("EMP-002", "Marcus Vance", "Engineering", "marcus.vance@northstar.io", "manager"),
    ("EMP-003", "Elena Rostova", "Finance", "elena.rostova@northstar.io", "finance"),
    # Remaining 22 staff in the 25-person company
    ("EMP-004", "Liam O'Connor", "Sales", "liam.oconnor@northstar.io", "manager"),
    ("EMP-005", "Priya Nair", "Sales", "priya.nair@northstar.io", "employee"),
    ("EMP-006", "Noah Bennett", "Sales", "noah.bennett@northstar.io", "employee"),
    ("EMP-007", "Sofia Alvarez", "Operations", "sofia.alvarez@northstar.io", "manager"),
    ("EMP-008", "Daniel Kim", "Operations", "daniel.kim@northstar.io", "employee"),
    ("EMP-009", "Hannah Brooks", "Finance", "hannah.brooks@northstar.io", "finance"),
    ("EMP-010", "Lucas Weber", "Engineering", "lucas.weber@northstar.io", "employee"),
    ("EMP-011", "Chloe Martin", "Product", "chloe.martin@northstar.io", "employee"),
    ("EMP-012", "Ethan Patel", "Product", "ethan.patel@northstar.io", "employee"),
    ("EMP-013", "Zoe Campbell", "People & HR", "zoe.campbell@northstar.io", "employee"),
    ("EMP-014", "Owen Price", "Engineering", "owen.price@northstar.io", "employee"),
    ("EMP-015", "Aria Chen", "Engineering", "aria.chen@northstar.io", "employee"),
    ("EMP-016", "Caleb Wright", "Sales", "caleb.wright@northstar.io", "employee"),
    ("EMP-017", "Nora Foster", "Operations", "nora.foster@northstar.io", "employee"),
    ("EMP-018", "Leo Diaz", "Sales", "leo.diaz@northstar.io", "employee"),
    ("EMP-019", "Grace Howard", "People & HR", "grace.howard@northstar.io", "employee"),
    ("EMP-020", "Isaac Reed", "Product", "isaac.reed@northstar.io", "employee"),
    ("EMP-021", "Ruby Sullivan", "Operations", "ruby.sullivan@northstar.io", "employee"),
    ("EMP-022", "Julian Ross", "Engineering", "julian.ross@northstar.io", "employee"),
    ("EMP-023", "Clara Hughes", "Finance", "clara.hughes@northstar.io", "employee"),
    ("EMP-024", "Theo Sanders", "Sales", "theo.sanders@northstar.io", "employee"),
    ("EMP-025", "Amelia Cole", "Product", "amelia.cole@northstar.io", "employee"),
]


def _ensure_sample_receipts() -> None:
    receipt_dir = os.path.join(BASE_DIR, "sample_receipts")
    os.makedirs(receipt_dir, exist_ok=True)
    receipts = {
        "flight_chicago.txt": "Northstar Air Receipt #NA-88412 | Roundtrip SFO-ORD | $642.50",
        "team_lunch_acme.txt": "Bistro Verde Receipt #BV-1042 | Client Lunch (4 attendees) | $148.00",
        "ergonomic_keyboard.txt": "OfficeMart Invoice #OM-5591 | Mechanical Keyboard + Mouse | $189.99",
        "hotel_austin.txt": "Harbor Suites Folio #HS-7712 | 2 Nights Lodging | $490.00",
        "saas_figma_addon.txt": "Figma Seat Add-on Receipt #FG-3190 | Monthly Pro Seat | $45.00",
        "conference_uber.txt": "RideShare Trip #RS-4410 | Airport Transfer | $68.40",
        "unapproved_gadget.txt": "TechStore Receipt #TS-9001 | Noise Canceling Headphones | $349.00",
        "sales_dinner_nyc.txt": "Osteria NYC Receipt #ON-2204 | Prospect Dinner | $435.00",
        "ops_supplies.txt": "SupplyDepot #SD-1180 | Printer Toner & Labels | $112.75",
    }
    for name, body in receipts.items():
        with open(os.path.join(receipt_dir, name), "w", encoding="utf-8") as f:
            f.write(body + "\n")


def seed_database(db_path: str = Config.DATABASE_PATH, reset: bool = True) -> None:
    if reset and os.path.exists(db_path):
        os.remove(db_path)

    init_db(db_path)
    _ensure_sample_receipts()
    conn = get_connection(db_path)

    try:
        # Avoid duplicating if called without reset on an already-seeded DB
        existing_count = conn.execute("SELECT COUNT(*) AS cnt FROM employees").fetchone()["cnt"]
        if existing_count > 0:
            return

        for emp_id, name, dept, email, role in SAMPLE_EMPLOYEES:
            create_employee(conn, emp_id, name, dept, email, role, password="password123")

        maya = get_employee(conn, "EMP-001")
        marcus = get_employee(conn, "EMP-002")
        elena = get_employee(conn, "EMP-003")
        liam = get_employee(conn, "EMP-004")
        priya = get_employee(conn, "EMP-005")
        daniel = get_employee(conn, "EMP-008")
        chloe = get_employee(conn, "EMP-011")

        today = date.today()
        d = lambda days_ago: (today - timedelta(days=days_ago)).isoformat()

        # 1. Paid claims (full lifecycle: Created -> Submitted -> Approved -> Paid)
        c1 = create_claim(
            conn,
            maya,
            {
                "expense_date": d(22),
                "category": "Travel",
                "description": "Roundtrip flight to Chicago for customer architecture workshop",
                "amount": 642.50,
                "payment_method": "Personal Card",
                "receipt_reference": "sample_receipts/flight_chicago.txt",
            },
            submit=True,
            today=today,
        )
        review_claim(conn, marcus, c1["id"], "Approved", "Approved for Q4 architecture workshop.")
        mark_claim_paid(conn, elena, c1["id"], d(15), "ACH-2026-00101", today=today)

        c2 = create_claim(
            conn,
            priya,
            {
                "expense_date": d(19),
                "category": "Lodging",
                "description": "2-night hotel stay during Austin enterprise summit",
                "amount": 490.00,
                "payment_method": "Personal Card",
                "receipt_reference": "sample_receipts/hotel_austin.txt",
            },
            submit=True,
            today=today,
        )
        review_claim(conn, liam, c2["id"], "Approved", "Within summit travel policy.")
        mark_claim_paid(conn, elena, c2["id"], d(12), "ACH-2026-00102", today=today)

        # 2. Approved claims (awaiting Finance reimbursement)
        c3 = create_claim(
            conn,
            maya,
            {
                "expense_date": d(10),
                "category": "Office Purchases",
                "description": "Ergonomic keyboard and wireless mouse for home workstation",
                "amount": 189.99,
                "payment_method": "Personal Card",
                "receipt_reference": "sample_receipts/ergonomic_keyboard.txt",
            },
            submit=True,
            today=today,
        )
        review_claim(conn, marcus, c3["id"], "Approved", "Approved under WFH equipment stipend.")

        c4 = create_claim(
            conn,
            daniel,
            {
                "expense_date": d(8),
                "category": "Office Purchases",
                "description": "Warehouse label rolls and thermal printer toner",
                "amount": 112.75,
                "payment_method": "Cash",
                "receipt_reference": "sample_receipts/ops_supplies.txt",
            },
            submit=True,
            today=today,
        )
        review_claim(conn, marcus, c4["id"], "Approved", "Essential warehouse consumables.")

        # 3. Submitted claims (awaiting Manager approval — includes over-limit Meals demo in current month)
        month_start = today.replace(day=1).isoformat()
        create_claim(
            conn,
            priya,
            {
                "expense_date": month_start,
                "category": "Meals",
                "description": "Client working lunch with Acme procurement leads",
                "amount": 148.00,
                "payment_method": "Personal Card",
                "receipt_reference": "sample_receipts/team_lunch_acme.txt",
            },
            submit=True,
            today=today,
        )
        create_claim(
            conn,
            priya,
            {
                "expense_date": today.isoformat(),
                "category": "Meals",
                "description": "Enterprise renewal dinner in NYC (exceeds $400/mo Meals cap)",
                "amount": 435.00,
                "payment_method": "Personal Card",
                "receipt_reference": "sample_receipts/sales_dinner_nyc.txt",
            },
            submit=True,
            today=today,
        )
        create_claim(
            conn,
            marcus,
            {
                "expense_date": d(4),
                "category": "Travel",
                "description": "Airport shuttle transfer for engineering offsite",
                "amount": 68.40,
                "payment_method": "Personal Card",
                "receipt_reference": "sample_receipts/conference_uber.txt",
            },
            submit=True,
            today=today,
        )

        # 4. Rejected claim (preserved in history with mandatory decision note)
        c_rej = create_claim(
            conn,
            chloe,
            {
                "expense_date": d(14),
                "category": "Office Purchases",
                "description": "Personal noise-canceling headphones without pre-approval",
                "amount": 349.00,
                "payment_method": "Personal Card",
                "receipt_reference": "sample_receipts/unapproved_gadget.txt",
            },
            submit=True,
            today=today,
        )
        review_claim(
            conn,
            marcus,
            c_rej["id"],
            "Rejected",
            "Headphones above $150 require prior IT/Manager pre-approval.",
        )

        # 5. Draft claims (private to submitter, excluded from manager approval queue)
        create_claim(
            conn,
            maya,
            {
                "expense_date": d(1),
                "category": "Software & Subscriptions",
                "description": "Temporary Figma collaborator seat for Q4 launch",
                "amount": 45.00,
                "payment_method": "Corporate Card",
                "receipt_reference": "sample_receipts/saas_figma_addon.txt",
            },
            submit=False,
            today=today,
        )

        # Export reconciled sample CSV report for the submission package
        reports_dir = os.path.join(BASE_DIR, "reports")
        os.makedirs(reports_dir, exist_ok=True)
        report = build_report(conn, {"exclude_drafts": True})
        csv_content = export_claims_csv(report["claims"], report["summary"])
        with open(os.path.join(reports_dir, "sample_expense_report.csv"), "w", encoding="utf-8", newline="") as f:
            f.write(csv_content)
    finally:
        conn.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Initialize and seed ExpenseFlow database.")
    parser.add_argument("--no-reset", action="store_true", help="Do not delete existing DB before seeding.")
    args = parser.parse_args()
    seed_database(reset=not args.no_reset)
    print(f"Database initialized and seeded at: {Config.DATABASE_PATH}")
    print("Sample CSV exported to: reports/sample_expense_report.csv")
