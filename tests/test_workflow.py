"""
Automated workflow and acceptance criteria tests for ExpenseFlow.
"""

from __future__ import annotations

import csv
import io
import os
import tempfile
import unittest
from datetime import date, timedelta

from app import create_app
from seed import seed_database


class ExpenseWorkflowTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp_dir.name, "test_expense.db")
        self.upload_dir = os.path.join(self.tmp_dir.name, "uploads")
        seed_database(self.db_path, reset=True)
        self.app = create_app(
            {
                "TESTING": True,
                "DATABASE_PATH": self.db_path,
                "UPLOAD_FOLDER": self.upload_dir,
            }
        )
        self.client = self.app.test_client()

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def login_as(self, identifier: str, password: str = "password123") -> None:
        res = self.client.post(
            "/api/auth/login",
            json={"identifier": identifier, "password": password},
        )
        self.assertEqual(res.status_code, 200, res.get_json())

    def test_validation_rejects_non_positive_amount_and_future_date(self) -> None:
        self.login_as("EMP-001")
        today = date.today().isoformat()
        tomorrow = (date.today() + timedelta(days=1)).isoformat()

        # Zero amount
        res_zero = self.client.post(
            "/api/claims",
            json={
                "expense_date": today,
                "category": "Meals",
                "description": "Invalid zero meal",
                "amount": 0,
                "payment_method": "Personal Card",
                "receipt_reference": "r1.pdf",
                "submit": True,
            },
        )
        self.assertEqual(res_zero.status_code, 400)
        self.assertIn("greater than zero", res_zero.get_json()["error"])

        # Negative amount
        res_neg = self.client.post(
            "/api/claims",
            json={
                "expense_date": today,
                "category": "Meals",
                "description": "Invalid negative meal",
                "amount": -15.5,
                "payment_method": "Personal Card",
                "receipt_reference": "r1.pdf",
                "submit": True,
            },
        )
        self.assertEqual(res_neg.status_code, 400)

        # Future date
        res_future = self.client.post(
            "/api/claims",
            json={
                "expense_date": tomorrow,
                "category": "Meals",
                "description": "Future dinner",
                "amount": 25.0,
                "payment_method": "Personal Card",
                "receipt_reference": "r1.pdf",
                "submit": True,
            },
        )
        self.assertEqual(res_future.status_code, 400)
        self.assertIn("future", res_future.get_json()["error"].lower())

        # Missing receipt on submit
        res_no_receipt = self.client.post(
            "/api/claims",
            json={
                "expense_date": today,
                "category": "Meals",
                "description": "No receipt lunch",
                "amount": 25.0,
                "payment_method": "Personal Card",
                "receipt_reference": "",
                "submit": True,
            },
        )
        self.assertEqual(res_no_receipt.status_code, 400)

    def test_draft_excluded_from_manager_approval_queue(self) -> None:
        self.login_as("EMP-001")
        today = date.today().isoformat()
        create_res = self.client.post(
            "/api/claims",
            json={
                "expense_date": today,
                "category": "Travel",
                "description": "Private unsubmitted draft train ticket",
                "amount": 95.0,
                "payment_method": "Personal Card",
                "receipt_reference": "",
                "submit": False,
            },
        )
        self.assertEqual(create_res.status_code, 201)
        draft_id = create_res.get_json()["claim"]["id"]

        self.login_as("EMP-002")  # Manager
        queue_res = self.client.get("/api/approvals/queue")
        self.assertEqual(queue_res.status_code, 200)
        queue_ids = [c["id"] for c in queue_res.get_json()["claims"]]
        self.assertNotIn(draft_id, queue_ids)

        # Manager cannot approve a Draft directly either
        approve_draft = self.client.post(
            f"/api/claims/{draft_id}/review",
            json={"decision": "Approved", "decision_note": "Trying to approve draft"},
        )
        self.assertEqual(approve_draft.status_code, 409)

    def test_cannot_self_approve_own_claim(self) -> None:
        # Manager EMP-002 submits own claim and attempts to approve it
        self.login_as("EMP-002")
        today = date.today().isoformat()
        res = self.client.post(
            "/api/claims",
            json={
                "expense_date": today,
                "category": "Travel",
                "description": "Manager cab ride",
                "amount": 42.0,
                "payment_method": "Personal Card",
                "receipt_reference": "cab_receipt.pdf",
                "submit": True,
            },
        )
        self.assertEqual(res.status_code, 201)
        claim_id = res.get_json()["claim"]["id"]

        self_approve = self.client.post(
            f"/api/claims/{claim_id}/review",
            json={"decision": "Approved", "decision_note": "Approving my own claim"},
        )
        self.assertEqual(self_approve.status_code, 403)
        self.assertIn("own claims", self_approve.get_json()["error"].lower())

        # Employee EMP-001 also cannot approve own claim
        self.login_as("EMP-001")
        emp_res = self.client.post(
            "/api/claims",
            json={
                "expense_date": today,
                "category": "Meals",
                "description": "Team coffee",
                "amount": 18.0,
                "payment_method": "Cash",
                "receipt_reference": "coffee.jpg",
                "submit": True,
            },
        )
        emp_claim_id = emp_res.get_json()["claim"]["id"]
        emp_self = self.client.post(
            f"/api/claims/{emp_claim_id}/review",
            json={"decision": "Approved", "decision_note": "Self approve"},
        )
        self.assertEqual(emp_self.status_code, 403)

    def test_rejection_requires_reason_and_remains_in_history(self) -> None:
        self.login_as("EMP-001")
        today = date.today().isoformat()
        res = self.client.post(
            "/api/claims",
            json={
                "expense_date": today,
                "category": "Miscellaneous",
                "description": "Souvenir purchase",
                "amount": 55.0,
                "payment_method": "Personal Card",
                "receipt_reference": "souvenir.png",
                "submit": True,
            },
        )
        claim_id = res.get_json()["claim"]["id"]

        self.login_as("EMP-002")  # Manager
        # Missing note -> 400
        no_note = self.client.post(
            f"/api/claims/{claim_id}/review",
            json={"decision": "Rejected", "decision_note": "   "},
        )
        self.assertEqual(no_note.status_code, 400)

        # Valid rejection -> 200 and preserved in history
        rej = self.client.post(
            f"/api/claims/{claim_id}/review",
            json={"decision": "Rejected", "decision_note": "Non-business personal item."},
        )
        self.assertEqual(rej.status_code, 200)
        rejected_claim = rej.get_json()["claim"]
        self.assertEqual(rejected_claim["status"], "Rejected")
        self.assertEqual(rejected_claim["decision_note"], "Non-business personal item.")

        # Finance cannot mark Rejected claim as Paid
        self.login_as("EMP-003")
        pay_rej = self.client.post(
            f"/api/claims/{claim_id}/pay",
            json={"payment_date": today, "payment_reference": "ACH-999"},
        )
        self.assertEqual(pay_rej.status_code, 409)

        # Rejected claim remains visible in reports
        rep = self.client.get("/api/reports?status=Rejected").get_json()
        self.assertIn(claim_id, [c["id"] for c in rep["claims"]])

    def test_end_to_end_draft_submit_approve_pay_and_audit_trail(self) -> None:
        today = date.today().isoformat()

        # 1. Employee creates Draft, updates it, then submits
        self.login_as("EMP-001")
        draft = self.client.post(
            "/api/claims",
            json={
                "expense_date": today,
                "category": "Software & Subscriptions",
                "description": "Cloud IDE license",
                "amount": 50.0,
                "payment_method": "Personal Card",
                "receipt_reference": "",
                "submit": False,
            },
        ).get_json()["claim"]
        claim_id = draft["id"]

        updated = self.client.put(
            f"/api/claims/{claim_id}",
            json={
                "expense_date": today,
                "category": "Software & Subscriptions",
                "description": "Cloud IDE annual add-on",
                "amount": 75.0,
                "payment_method": "Personal Card",
                "receipt_reference": "receipt_ide.pdf",
                "submit": False,
            },
        ).get_json()["claim"]
        self.assertEqual(updated["amount"], 75.0)

        submitted = self.client.post(f"/api/claims/{claim_id}/submit").get_json()["claim"]
        self.assertEqual(submitted["status"], "Submitted")

        # 2. Manager approves with mandatory note
        self.login_as("EMP-002")
        approved = self.client.post(
            f"/api/claims/{claim_id}/review",
            json={"decision": "Approved", "decision_note": "Approved for engineering tooling."},
        ).get_json()["claim"]
        self.assertEqual(approved["status"], "Approved")

        # Non-finance user cannot mark Paid
        self.assertEqual(
            self.client.post(
                f"/api/claims/{claim_id}/pay",
                json={"payment_date": today, "payment_reference": "ACH-BAD"},
            ).status_code,
            403,
        )

        # 3. Finance marks Paid with payment_date and payment_reference
        self.login_as("EMP-003")
        paid_res = self.client.post(
            f"/api/claims/{claim_id}/pay",
            json={"payment_date": today, "payment_reference": "ACH-2026-888"},
        )
        self.assertEqual(paid_res.status_code, 200)
        paid = paid_res.get_json()["claim"]
        self.assertEqual(paid["status"], "Paid")
        self.assertEqual(paid["payment_date"], today)
        self.assertEqual(paid["payment_reference"], "ACH-2026-888")

        actions = [log["action"] for log in paid["audit_logs"]]
        self.assertEqual(actions, ["CREATED", "UPDATED", "SUBMITTED", "APPROVED", "PAID"])

    def test_department_date_filters_and_csv_totals_reconcile(self) -> None:
        self.login_as("EMP-003")  # Finance
        date_from = (date.today() - timedelta(days=30)).isoformat()
        date_to = date.today().isoformat()
        qs = f"department=Sales&date_from={date_from}&date_to={date_to}"

        report = self.client.get(f"/api/reports?{qs}").get_json()
        displayed_claims = report["claims"]
        self.assertGreater(len(displayed_claims), 0)
        for c in displayed_claims:
            self.assertEqual(c["department"], "Sales")

        csv_res = self.client.get(f"/api/reports/csv?{qs}")
        self.assertEqual(csv_res.status_code, 200)
        rows = list(csv.reader(io.StringIO(csv_res.data.decode("utf-8"))))
        data_rows = rows[1:-1]
        total_row = rows[-1]

        self.assertEqual(len(data_rows), report["summary"]["total_count"])
        csv_sum = round(sum(float(r[7]) for r in data_rows), 2)
        self.assertEqual(csv_sum, report["summary"]["total_amount"])
        self.assertEqual(total_row[0], "TOTAL")
        self.assertEqual(float(total_row[7]), report["summary"]["total_amount"])

    def test_monthly_limit_warning_and_printable_summary(self) -> None:
        # EMP-005 (Priya) already has $583.00 of Meals this month in seeded data (cap is $400)
        self.login_as("EMP-005")
        today = date.today().isoformat()
        limit_res = self.client.post(
            "/api/claims/limit-check",
            json={"category": "Meals", "expense_date": today, "amount": 50.0},
        ).get_json()
        self.assertTrue(limit_res["exceeded"])
        self.assertEqual(limit_res["monthly_limit"], 400.0)

        # Printable summary loads cleanly for own profile
        print_res = self.client.get("/reports/employee/EMP-005/print")
        self.assertEqual(print_res.status_code, 200)
        self.assertIn(b"Priya Nair", print_res.data)

        # Employee cannot view another employee's printable summary
        other_res = self.client.get("/api/reports/employee/EMP-001")
        self.assertEqual(other_res.status_code, 403)

    def test_web_ui_pages_render_for_roles(self) -> None:
        # Unauthenticated redirects to login
        self.assertEqual(self.client.get("/dashboard").status_code, 302)
        self.assertEqual(self.client.get("/login").status_code, 200)

        # Employee UI pages
        self.login_as("EMP-001")
        self.assertEqual(self.client.get("/dashboard").status_code, 200)
        self.assertEqual(self.client.get("/claims/new").status_code, 200)
        self.assertEqual(self.client.get("/reports").status_code, 200)

        # Manager UI pages
        self.login_as("EMP-002")
        self.assertEqual(self.client.get("/approvals").status_code, 200)
        self.assertEqual(self.client.get("/employees").status_code, 200)

        # Finance UI pages
        self.login_as("EMP-003")
        self.assertEqual(self.client.get("/finance").status_code, 200)
        self.assertEqual(self.client.get("/reports").status_code, 200)


if __name__ == "__main__":
    unittest.main()
