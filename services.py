"""
Domain services for the Employee Expense Reimbursement workflow.

All business rules, state transitions, role checks, audit trail logging,
monthly category limit checks, reporting aggregations, and CSV exports live
here so both the Web UI and JSON API share one authoritative source of truth.
"""

from __future__ import annotations

import csv
import io
import sqlite3
from datetime import date, datetime
from typing import Any
from werkzeug.security import check_password_hash, generate_password_hash

from db import CLAIM_STATUSES, DEPARTMENTS, PAYMENT_METHODS, utc_now_iso


# ---------------------------------------------------------------------------
# Domain Exceptions
# ---------------------------------------------------------------------------

class DomainError(Exception):
    """Base error for domain rule violations."""

    status_code = 400


class ValidationError(DomainError):
    status_code = 400


class PermissionDeniedError(DomainError):
    status_code = 403


class NotFoundError(DomainError):
    status_code = 404


class WorkflowStateError(DomainError):
    status_code = 409


# ---------------------------------------------------------------------------
# Validation Helpers
# ---------------------------------------------------------------------------

def parse_iso_date(value: str, field_name: str = "date") -> date:
    if not value or not isinstance(value, str):
        raise ValidationError(f"{field_name} is required (YYYY-MM-DD).")
    try:
        return datetime.strptime(value.strip(), "%Y-%m-%d").date()
    except ValueError as exc:
        raise ValidationError(f"{field_name} must be a valid date in YYYY-MM-DD format.") from exc


def validate_expense_date(expense_date_str: str, today: date | None = None) -> str:
    parsed = parse_iso_date(expense_date_str, "Expense date")
    ref_today = today or date.today()
    if parsed > ref_today:
        raise ValidationError("Expense date cannot be in the future.")
    return parsed.isoformat()


def validate_payment_date(payment_date_str: str, today: date | None = None) -> str:
    parsed = parse_iso_date(payment_date_str, "Payment date")
    ref_today = today or date.today()
    if parsed > ref_today:
        raise ValidationError("Payment date cannot be in the future.")
    return parsed.isoformat()


def validate_amount(raw_amount: Any) -> float:
    if raw_amount is None or raw_amount == "":
        raise ValidationError("Amount is required.")
    try:
        amount = round(float(raw_amount), 2)
    except (TypeError, ValueError) as exc:
        raise ValidationError("Amount must be a valid number.") from exc
    if amount <= 0:
        raise ValidationError("Amount must be greater than zero.")
    return amount


def validate_non_empty(value: Any, label: str) -> str:
    text = (str(value) if value is not None else "").strip()
    if not text:
        raise ValidationError(f"{label} is required.")
    return text


def get_valid_categories(conn: sqlite3.Connection) -> list[str]:
    rows = conn.execute("SELECT category FROM category_limits ORDER BY category").fetchall()
    return [row["category"] for row in rows]


# ---------------------------------------------------------------------------
# Audit Trail Helper
# ---------------------------------------------------------------------------

def record_audit_log(
    conn: sqlite3.Connection,
    claim_id: int,
    actor_employee_id: str,
    action: str,
    from_status: str | None,
    to_status: str,
    note: str = "",
) -> None:
    conn.execute(
        """
        INSERT INTO claim_audit_logs (
            claim_id, actor_employee_id, action, from_status, to_status, note, created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (claim_id, actor_employee_id, action, from_status, to_status, note.strip(), utc_now_iso()),
    )


# ---------------------------------------------------------------------------
# Employee & Authentication Services
# ---------------------------------------------------------------------------

def row_to_employee(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if row is None:
        return None
    return {
        "id": row["id"],
        "employee_id": row["employee_id"],
        "name": row["name"],
        "department": row["department"],
        "email": row["email"],
        "role": row["role"],
        "is_active": bool(row["is_active"]),
        "created_at": row["created_at"],
    }


def get_employee(conn: sqlite3.Connection, employee_id: str) -> dict[str, Any]:
    row = conn.execute(
        "SELECT * FROM employees WHERE employee_id = ?",
        (employee_id.strip(),),
    ).fetchone()
    if not row:
        raise NotFoundError(f"Employee '{employee_id}' was not found.")
    return row_to_employee(row)  # type: ignore[return-value]


def list_employees(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT * FROM employees ORDER BY department, employee_id"
    ).fetchall()
    return [row_to_employee(r) for r in rows if r is not None]


def create_employee(
    conn: sqlite3.Connection,
    employee_id: str,
    name: str,
    department: str,
    email: str,
    role: str = "employee",
    password: str = "password123",
) -> dict[str, Any]:
    emp_id = validate_non_empty(employee_id, "Employee ID").upper()
    full_name = validate_non_empty(name, "Name")
    dept = validate_non_empty(department, "Department")
    email_clean = validate_non_empty(email, "Email").lower()
    role_clean = validate_non_empty(role, "Role").lower()
    pwd = validate_non_empty(password, "Password")

    if "@" not in email_clean:
        raise ValidationError("Please enter a valid email address.")
    if role_clean not in {"employee", "manager", "finance"}:
        raise ValidationError("Role must be one of: employee, manager, finance.")
    if dept not in DEPARTMENTS:
        raise ValidationError(f"Department must be one of: {', '.join(DEPARTMENTS)}.")

    existing = conn.execute(
        "SELECT employee_id, email FROM employees WHERE employee_id = ? OR email = ?",
        (emp_id, email_clean),
    ).fetchone()
    if existing:
        if existing["employee_id"] == emp_id:
            raise ValidationError(f"Employee ID '{emp_id}' already exists.")
        raise ValidationError(f"Email '{email_clean}' is already registered.")

    now = utc_now_iso()
    conn.execute(
        """
        INSERT INTO employees (
            employee_id, name, department, email, role, password_hash, is_active, created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, 1, ?)
        """,
        (emp_id, full_name, dept, email_clean, role_clean, generate_password_hash(pwd), now),
    )
    conn.commit()
    return get_employee(conn, emp_id)


def authenticate_employee(
    conn: sqlite3.Connection, identifier: str, password: str
) -> dict[str, Any]:
    ident = validate_non_empty(identifier, "Email or Employee ID")
    pwd = validate_non_empty(password, "Password")

    row = conn.execute(
        """
        SELECT * FROM employees
        WHERE (LOWER(email) = LOWER(?) OR UPPER(employee_id) = UPPER(?))
          AND is_active = 1
        """,
        (ident, ident),
    ).fetchone()

    if not row or not check_password_hash(row["password_hash"], pwd):
        raise PermissionDeniedError("Invalid credentials. Please check your email/ID and password.")
    return row_to_employee(row)  # type: ignore[return-value]


# ---------------------------------------------------------------------------
# Category Monthly Limits (Stretch Goal)
# ---------------------------------------------------------------------------

def list_category_limits(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT category, monthly_limit, updated_at FROM category_limits ORDER BY category"
    ).fetchall()
    return [dict(r) for r in rows]


def check_monthly_category_limit(
    conn: sqlite3.Connection,
    employee_id: str,
    category: str,
    expense_date_str: str,
    amount: float,
    exclude_claim_id: int | None = None,
) -> dict[str, Any]:
    """
    Calculate the employee's cumulative spend in the same month & category
    (excluding Rejected claims) and return a warning payload if exceeded.
    """
    limit_row = conn.execute(
        "SELECT monthly_limit FROM category_limits WHERE category = ?",
        (category,),
    ).fetchone()
    if not limit_row:
        return {
            "has_limit": False,
            "monthly_limit": None,
            "existing_spend": 0.0,
            "projected_spend": round(amount, 2),
            "exceeded": False,
            "excess_amount": 0.0,
            "month": expense_date_str[:7],
        }

    month_prefix = expense_date_str[:7]  # YYYY-MM
    query = """
        SELECT COALESCE(SUM(amount), 0.0) AS total
        FROM expense_claims
        WHERE employee_id = ?
          AND category = ?
          AND substr(expense_date, 1, 7) = ?
          AND status != 'Rejected'
    """
    params: list[Any] = [employee_id, category, month_prefix]
    if exclude_claim_id is not None:
        query += " AND id != ?"
        params.append(exclude_claim_id)

    existing_spend = round(float(conn.execute(query, params).fetchone()["total"]), 2)
    monthly_limit = round(float(limit_row["monthly_limit"]), 2)
    projected_spend = round(existing_spend + amount, 2)
    exceeded = projected_spend > monthly_limit
    excess_amount = round(max(0.0, projected_spend - monthly_limit), 2)

    return {
        "has_limit": True,
        "monthly_limit": monthly_limit,
        "existing_spend": existing_spend,
        "projected_spend": projected_spend,
        "exceeded": exceeded,
        "excess_amount": excess_amount,
        "month": month_prefix,
    }


# ---------------------------------------------------------------------------
# Claim Number Generation & Mapping
# ---------------------------------------------------------------------------

def _next_claim_number(conn: sqlite3.Connection, expense_date_str: str) -> str:
    year = expense_date_str[:4]
    row = conn.execute(
        "SELECT COALESCE(MAX(id), 0) + 1 AS next_seq FROM expense_claims"
    ).fetchone()
    seq = int(row["next_seq"])
    return f"EXP-{year}-{seq:04d}"


def _enrich_claim_row(conn: sqlite3.Connection, row: sqlite3.Row) -> dict[str, Any]:
    claim = dict(row)
    claim["amount"] = round(float(claim["amount"]), 2)
    # Compute monthly limit context for transparency in UI/API
    limit_info = check_monthly_category_limit(
        conn,
        employee_id=claim["employee_id"],
        category=claim["category"],
        expense_date_str=claim["expense_date"],
        amount=0.0 if claim["status"] != "Rejected" else claim["amount"],
        exclude_claim_id=None if claim["status"] != "Rejected" else claim["id"],
    )
    # Note: for non-rejected existing claims, existing_spend already includes this claim
    if claim["status"] != "Rejected" and limit_info["has_limit"]:
        limit_info["exceeded"] = limit_info["existing_spend"] > limit_info["monthly_limit"]
        limit_info["excess_amount"] = round(
            max(0.0, limit_info["existing_spend"] - limit_info["monthly_limit"]), 2
        )
    claim["limit_info"] = limit_info
    return claim


def get_claim(conn: sqlite3.Connection, claim_id: int) -> dict[str, Any]:
    row = conn.execute(
        """
        SELECT
            c.*,
            e.name AS employee_name,
            e.department AS department,
            e.email AS employee_email,
            r.name AS reviewed_by_name,
            p.name AS paid_by_name
        FROM expense_claims c
        JOIN employees e ON e.employee_id = c.employee_id
        LEFT JOIN employees r ON r.employee_id = c.reviewed_by_employee_id
        LEFT JOIN employees p ON p.employee_id = c.paid_by_employee_id
        WHERE c.id = ?
        """,
        (claim_id,),
    ).fetchone()
    if not row:
        raise NotFoundError(f"Expense claim #{claim_id} was not found.")
    claim = _enrich_claim_row(conn, row)
    claim["audit_logs"] = get_claim_audit_logs(conn, claim_id)
    return claim


def get_claim_audit_logs(conn: sqlite3.Connection, claim_id: int) -> list[dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT
            a.*,
            e.name AS actor_name,
            e.role AS actor_role
        FROM claim_audit_logs a
        JOIN employees e ON e.employee_id = a.actor_employee_id
        WHERE a.claim_id = ?
        ORDER BY a.id ASC
        """,
        (claim_id,),
    ).fetchall()
    return [dict(r) for r in rows]


# ---------------------------------------------------------------------------
# Claim Lifecycle Actions
# ---------------------------------------------------------------------------

def _validate_claim_payload(
    conn: sqlite3.Connection,
    data: dict[str, Any],
    require_receipt: bool,
    today: date | None = None,
) -> dict[str, Any]:
    expense_date = validate_expense_date(data.get("expense_date", ""), today=today)
    category = validate_non_empty(data.get("category"), "Category")
    valid_categories = get_valid_categories(conn)
    if category not in valid_categories:
        raise ValidationError(f"Category must be one of: {', '.join(valid_categories)}.")

    description = validate_non_empty(data.get("description"), "Description")
    amount = validate_amount(data.get("amount"))
    payment_method = validate_non_empty(data.get("payment_method"), "Payment method")
    if payment_method not in PAYMENT_METHODS:
        raise ValidationError(f"Payment method must be one of: {', '.join(PAYMENT_METHODS)}.")

    receipt_reference = (str(data.get("receipt_reference") or "")).strip()
    if require_receipt and not receipt_reference:
        raise ValidationError("A receipt file or attachment reference is required to submit a claim.")

    return {
        "expense_date": expense_date,
        "category": category,
        "description": description,
        "amount": amount,
        "payment_method": payment_method,
        "receipt_reference": receipt_reference,
    }


def create_claim(
    conn: sqlite3.Connection,
    actor: dict[str, Any],
    data: dict[str, Any],
    submit: bool = False,
    today: date | None = None,
) -> dict[str, Any]:
    """Create a new expense claim as Draft or immediately Submitted."""
    cleaned = _validate_claim_payload(conn, data, require_receipt=submit, today=today)
    now = utc_now_iso()
    status = "Submitted" if submit else "Draft"
    submitted_at = now if submit else None
    claim_number = _next_claim_number(conn, cleaned["expense_date"])

    cur = conn.execute(
        """
        INSERT INTO expense_claims (
            claim_number, employee_id, expense_date, category, description,
            amount, payment_method, receipt_reference, status,
            created_at, updated_at, submitted_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            claim_number,
            actor["employee_id"],
            cleaned["expense_date"],
            cleaned["category"],
            cleaned["description"],
            cleaned["amount"],
            cleaned["payment_method"],
            cleaned["receipt_reference"],
            status,
            now,
            now,
            submitted_at,
        ),
    )
    claim_id = int(cur.lastrowid)

    if submit:
        record_audit_log(
            conn, claim_id, actor["employee_id"], "CREATED", None, "Draft", "Claim created."
        )
        record_audit_log(
            conn,
            claim_id,
            actor["employee_id"],
            "SUBMITTED",
            "Draft",
            "Submitted",
            "Claim submitted for manager review.",
        )
    else:
        record_audit_log(
            conn, claim_id, actor["employee_id"], "CREATED", None, "Draft", "Saved as draft."
        )

    conn.commit()
    return get_claim(conn, claim_id)


def update_draft_claim(
    conn: sqlite3.Connection,
    actor: dict[str, Any],
    claim_id: int,
    data: dict[str, Any],
    submit: bool = False,
    today: date | None = None,
) -> dict[str, Any]:
    """Edit an existing Draft claim and optionally submit it."""
    existing = get_claim(conn, claim_id)
    if existing["employee_id"] != actor["employee_id"]:
        raise PermissionDeniedError("You can only edit your own draft claims.")
    if existing["status"] != "Draft":
        raise WorkflowStateError(
            f"Only Draft claims can be edited (current status: {existing['status']})."
        )

    cleaned = _validate_claim_payload(conn, data, require_receipt=submit, today=today)
    now = utc_now_iso()
    new_status = "Submitted" if submit else "Draft"
    submitted_at = now if submit else None

    conn.execute(
        """
        UPDATE expense_claims
        SET expense_date = ?, category = ?, description = ?, amount = ?,
            payment_method = ?, receipt_reference = ?, status = ?,
            updated_at = ?, submitted_at = COALESCE(?, submitted_at)
        WHERE id = ?
        """,
        (
            cleaned["expense_date"],
            cleaned["category"],
            cleaned["description"],
            cleaned["amount"],
            cleaned["payment_method"],
            cleaned["receipt_reference"],
            new_status,
            now,
            submitted_at,
            claim_id,
        ),
    )

    record_audit_log(
        conn, claim_id, actor["employee_id"], "UPDATED", "Draft", "Draft", "Draft details updated."
    )
    if submit:
        record_audit_log(
            conn,
            claim_id,
            actor["employee_id"],
            "SUBMITTED",
            "Draft",
            "Submitted",
            "Claim submitted for manager review.",
        )

    conn.commit()
    return get_claim(conn, claim_id)


def submit_claim(
    conn: sqlite3.Connection,
    actor: dict[str, Any],
    claim_id: int,
    today: date | None = None,
) -> dict[str, Any]:
    """Transition a Draft claim into Submitted."""
    claim = get_claim(conn, claim_id)
    if claim["employee_id"] != actor["employee_id"]:
        raise PermissionDeniedError("You can only submit your own claims.")
    if claim["status"] != "Draft":
        raise WorkflowStateError(
            f"Only Draft claims can be submitted (current status: {claim['status']})."
        )

    # Re-validate constraints before submission
    validate_expense_date(claim["expense_date"], today=today)
    validate_amount(claim["amount"])
    validate_non_empty(claim["receipt_reference"], "Receipt reference")

    now = utc_now_iso()
    conn.execute(
        """
        UPDATE expense_claims
        SET status = 'Submitted', submitted_at = ?, updated_at = ?
        WHERE id = ?
        """,
        (now, now, claim_id),
    )
    record_audit_log(
        conn,
        claim_id,
        actor["employee_id"],
        "SUBMITTED",
        "Draft",
        "Submitted",
        "Claim submitted for manager review.",
    )
    conn.commit()
    return get_claim(conn, claim_id)


def review_claim(
    conn: sqlite3.Connection,
    actor: dict[str, Any],
    claim_id: int,
    decision: str,
    decision_note: str,
) -> dict[str, Any]:
    """
    Manager approves or rejects a Submitted claim with a mandatory decision note.
    Self-approval/self-rejection is strictly forbidden.
    """
    if actor["role"] != "manager":
        raise PermissionDeniedError("Only managers are permitted to approve or reject claims.")

    decision_clean = validate_non_empty(decision, "Decision").capitalize()
    if decision_clean not in {"Approved", "Rejected"}:
        raise ValidationError("Decision must be either 'Approved' or 'Rejected'.")

    note_clean = validate_non_empty(
        decision_note,
        "Decision note (reason)" if decision_clean == "Rejected" else "Decision note",
    )

    claim = get_claim(conn, claim_id)
    if claim["employee_id"] == actor["employee_id"]:
        raise PermissionDeniedError("Employees and managers cannot approve or reject their own claims.")

    if claim["status"] != "Submitted":
        raise WorkflowStateError(
            f"Only Submitted claims can be approved or rejected (current status: {claim['status']})."
        )

    now = utc_now_iso()
    conn.execute(
        """
        UPDATE expense_claims
        SET status = ?, decision_note = ?, reviewed_by_employee_id = ?,
            reviewed_at = ?, updated_at = ?
        WHERE id = ?
        """,
        (decision_clean, note_clean, actor["employee_id"], now, now, claim_id),
    )
    action = "APPROVED" if decision_clean == "Approved" else "REJECTED"
    record_audit_log(
        conn,
        claim_id,
        actor["employee_id"],
        action,
        "Submitted",
        decision_clean,
        note_clean,
    )
    conn.commit()
    return get_claim(conn, claim_id)


def mark_claim_paid(
    conn: sqlite3.Connection,
    actor: dict[str, Any],
    claim_id: int,
    payment_date: str,
    payment_reference: str,
    today: date | None = None,
) -> dict[str, Any]:
    """
    Finance user marks an Approved claim as Paid, recording payment date & reference.
    """
    if actor["role"] != "finance":
        raise PermissionDeniedError("Only finance users are permitted to mark claims as paid.")

    pay_date = validate_payment_date(payment_date, today=today)
    pay_ref = validate_non_empty(payment_reference, "Payment reference")

    claim = get_claim(conn, claim_id)
    if claim["status"] != "Approved":
        raise WorkflowStateError(
            f"Only Approved claims can be marked as Paid (current status: {claim['status']})."
        )

    now = utc_now_iso()
    conn.execute(
        """
        UPDATE expense_claims
        SET status = 'Paid', payment_date = ?, payment_reference = ?,
            paid_by_employee_id = ?, paid_at = ?, updated_at = ?
        WHERE id = ?
        """,
        (pay_date, pay_ref, actor["employee_id"], now, now, claim_id),
    )
    record_audit_log(
        conn,
        claim_id,
        actor["employee_id"],
        "PAID",
        "Approved",
        "Paid",
        f"Paid on {pay_date} (Ref: {pay_ref}).",
    )
    conn.commit()
    return get_claim(conn, claim_id)


# ---------------------------------------------------------------------------
# Querying, Queues, Reporting & CSV Export
# ---------------------------------------------------------------------------

def list_claims(
    conn: sqlite3.Connection,
    filters: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    filters = filters or {}
    clauses: list[str] = []
    params: list[Any] = []

    if filters.get("employee_id"):
        clauses.append("c.employee_id = ?")
        params.append(filters["employee_id"].strip().upper())

    if filters.get("department"):
        clauses.append("e.department = ?")
        params.append(filters["department"].strip())

    if filters.get("category"):
        clauses.append("c.category = ?")
        params.append(filters["category"].strip())

    if filters.get("status"):
        status = filters["status"].strip()
        if status not in CLAIM_STATUSES:
            raise ValidationError(f"Invalid status filter: {status}")
        clauses.append("c.status = ?")
        params.append(status)

    if filters.get("exclude_drafts"):
        clauses.append("c.status != 'Draft'")

    if filters.get("exclude_employee_id"):
        clauses.append("c.employee_id != ?")
        params.append(filters["exclude_employee_id"].strip().upper())

    if filters.get("date_from"):
        d_from = parse_iso_date(filters["date_from"], "From date").isoformat()
        clauses.append("c.expense_date >= ?")
        params.append(d_from)

    if filters.get("date_to"):
        d_to = parse_iso_date(filters["date_to"], "To date").isoformat()
        clauses.append("c.expense_date <= ?")
        params.append(d_to)

    if filters.get("search"):
        term = f"%{filters['search'].strip()}%"
        clauses.append(
            "(c.claim_number LIKE ? OR c.description LIKE ? OR e.name LIKE ? OR c.payment_reference LIKE ?)"
        )
        params.extend([term, term, term, term])

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    query = f"""
        SELECT
            c.*,
            e.name AS employee_name,
            e.department AS department,
            e.email AS employee_email,
            r.name AS reviewed_by_name,
            p.name AS paid_by_name
        FROM expense_claims c
        JOIN employees e ON e.employee_id = c.employee_id
        LEFT JOIN employees r ON r.employee_id = c.reviewed_by_employee_id
        LEFT JOIN employees p ON p.employee_id = c.paid_by_employee_id
        {where_sql}
        ORDER BY c.expense_date DESC, c.id DESC
    """
    rows = conn.execute(query, params).fetchall()
    return [_enrich_claim_row(conn, r) for r in rows]


def get_approval_queue(
    conn: sqlite3.Connection,
    manager_employee_id: str | None = None,
) -> list[dict[str, Any]]:
    """
    Return Submitted claims awaiting manager review.
    Draft claims are strictly excluded from the approval queue.
    """
    claims = list_claims(conn, {"status": "Submitted"})
    for claim in claims:
        claim["can_review"] = (
            manager_employee_id is not None and claim["employee_id"] != manager_employee_id
        )
    return claims


def build_report(
    conn: sqlite3.Connection,
    filters: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Generate filtered claims list and exact reconciliation totals by status,
    department, and category.
    """
    clean_filters = {k: v for k, v in (filters or {}).items() if v}
    claims = list_claims(conn, clean_filters)

    total_amount = round(sum(c["amount"] for c in claims), 2)
    by_status: dict[str, dict[str, Any]] = {
        s: {"count": 0, "amount": 0.0} for s in CLAIM_STATUSES
    }
    by_department: dict[str, dict[str, Any]] = {}
    by_category: dict[str, dict[str, Any]] = {}

    for c in claims:
        st = c["status"]
        by_status[st]["count"] += 1
        by_status[st]["amount"] = round(by_status[st]["amount"] + c["amount"], 2)

        dept = c["department"]
        by_department.setdefault(dept, {"count": 0, "amount": 0.0})
        by_department[dept]["count"] += 1
        by_department[dept]["amount"] = round(by_department[dept]["amount"] + c["amount"], 2)

        cat = c["category"]
        by_category.setdefault(cat, {"count": 0, "amount": 0.0})
        by_category[cat]["count"] += 1
        by_category[cat]["amount"] = round(by_category[cat]["amount"] + c["amount"], 2)

    return {
        "filters": clean_filters,
        "claims": claims,
        "summary": {
            "total_count": len(claims),
            "total_amount": total_amount,
            "by_status": by_status,
            "by_department": dict(sorted(by_department.items())),
            "by_category": dict(sorted(by_category.items())),
        },
    }


def export_claims_csv(claims: list[dict[str, Any]], summary: dict[str, Any] | None = None) -> str:
    """
    Export displayed claims to CSV with a trailing reconciliation summary row
    so CSV totals match the UI report exactly.
    """
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(
        [
            "Claim Number",
            "Employee ID",
            "Employee Name",
            "Department",
            "Expense Date",
            "Category",
            "Description",
            "Amount",
            "Payment Method",
            "Receipt Reference",
            "Status",
            "Reviewed By",
            "Decision Note",
            "Payment Date",
            "Payment Reference",
        ]
    )

    running_total = 0.0
    for c in claims:
        amount_val = round(float(c["amount"]), 2)
        running_total = round(running_total + amount_val, 2)
        writer.writerow(
            [
                c["claim_number"],
                c["employee_id"],
                c["employee_name"],
                c["department"],
                c["expense_date"],
                c["category"],
                c["description"],
                f"{amount_val:.2f}",
                c["payment_method"],
                c["receipt_reference"],
                c["status"],
                c.get("reviewed_by_name") or "",
                c.get("decision_note") or "",
                c.get("payment_date") or "",
                c.get("payment_reference") or "",
            ]
        )

    total_amount = summary["total_amount"] if summary else running_total
    total_count = summary["total_count"] if summary else len(claims)
    writer.writerow(
        [
            "TOTAL",
            "",
            f"{total_count} claim(s)",
            "",
            "",
            "",
            "",
            f"{total_amount:.2f}",
            "",
            "",
            "",
            "",
            "",
            "",
            "",
        ]
    )
    return output.getvalue()


def build_employee_summary(
    conn: sqlite3.Connection,
    employee_id: str,
    date_from: str | None = None,
    date_to: str | None = None,
    status: str | None = None,
) -> dict[str, Any]:
    """Prepare data for the printable per-employee expense summary."""
    employee = get_employee(conn, employee_id)
    report = build_report(
        conn,
        {
            "employee_id": employee["employee_id"],
            "date_from": date_from,
            "date_to": date_to,
            "status": status,
        },
    )
    return {
        "employee": employee,
        "claims": report["claims"],
        "summary": report["summary"],
        "filters": report["filters"],
        "generated_at": utc_now_iso(),
    }
