"""
Server-rendered HTML Web UI routes for the Employee Expense Reimbursement system.
"""

from __future__ import annotations

import os
from datetime import date, datetime

from flask import (
    Blueprint,
    Response,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    send_from_directory,
    session,
    url_for,
)
from werkzeug.utils import secure_filename

from auth import get_current_user, get_db, login_required, roles_required
from db import CLAIM_STATUSES, DEPARTMENTS, PAYMENT_METHODS
from services import (
    DomainError,
    authenticate_employee,
    build_employee_summary,
    build_report,
    create_claim,
    create_employee,
    export_claims_csv,
    get_approval_queue,
    get_claim,
    get_valid_categories,
    list_category_limits,
    list_claims,
    list_employees,
    mark_claim_paid,
    review_claim,
    submit_claim,
    update_draft_claim,
)

web_bp = Blueprint("web", __name__)


def _allowed_file(filename: str) -> bool:
    if "." not in filename:
        return False
    ext = filename.rsplit(".", 1)[1].lower()
    return ext in current_app.config["ALLOWED_EXTENSIONS"]


def _save_uploaded_receipt(file_storage) -> str | None:
    if not file_storage or not file_storage.filename:
        return None
    filename = secure_filename(file_storage.filename)
    if not filename or not _allowed_file(filename):
        raise DomainError(
            "Invalid receipt file type. Allowed: pdf, png, jpg, jpeg, webp, txt."
        )
    os.makedirs(current_app.config["UPLOAD_FOLDER"], exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    stored_name = f"{stamp}_{filename}"
    dest = os.path.join(current_app.config["UPLOAD_FOLDER"], stored_name)
    file_storage.save(dest)
    return f"uploads/receipts/{stored_name}"


@web_bp.get("/")
def index():
    if get_current_user():
        return redirect(url_for("web.dashboard"))
    return redirect(url_for("web.login"))


@web_bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        identifier = request.form.get("identifier", "")
        password = request.form.get("password", "")
        try:
            user = authenticate_employee(get_db(), identifier, password)
            session["employee_id"] = user["employee_id"]
            flash(f"Welcome back, {user['name']} ({user['role'].title()}).", "success")
            next_url = request.args.get("next") or url_for("web.dashboard")
            return redirect(next_url)
        except DomainError as err:
            flash(str(err), "error")
    return render_template("login.html")


@web_bp.post("/logout")
def logout():
    session.clear()
    flash("You have been signed out.", "info")
    return redirect(url_for("web.login"))


@web_bp.get("/dashboard")
@login_required()
def dashboard():
    db = get_db()
    user = get_current_user()
    my_claims = list_claims(db, {"employee_id": user["employee_id"]})
    my_summary = build_report(db, {"employee_id": user["employee_id"]})["summary"]

    pending_approvals = []
    if user["role"] == "manager":
        pending_approvals = [
            c for c in get_approval_queue(db, user["employee_id"]) if c["can_review"]
        ]

    pending_payouts = []
    if user["role"] == "finance":
        pending_payouts = list_claims(db, {"status": "Approved"})

    return render_template(
        "dashboard.html",
        my_claims=my_claims,
        my_summary=my_summary,
        pending_approvals=pending_approvals,
        pending_payouts=pending_payouts,
        category_limits=list_category_limits(db),
    )


@web_bp.route("/claims/new", methods=["GET", "POST"])
@login_required()
def new_claim():
    db = get_db()
    user = get_current_user()
    categories = get_valid_categories(db)
    limits = list_category_limits(db)

    if request.method == "POST":
        action = request.form.get("action", "draft")
        submit = action == "submit"
        try:
            uploaded_ref = _save_uploaded_receipt(request.files.get("receipt_file"))
            receipt_ref = uploaded_ref or request.form.get("receipt_reference", "")
            payload = {
                "expense_date": request.form.get("expense_date", ""),
                "category": request.form.get("category", ""),
                "description": request.form.get("description", ""),
                "amount": request.form.get("amount", ""),
                "payment_method": request.form.get("payment_method", ""),
                "receipt_reference": receipt_ref,
            }
            claim = create_claim(db, user, payload, submit=submit)
            if claim["limit_info"]["exceeded"]:
                flash(
                    f"Claim {claim['claim_number']} saved, but monthly category limit "
                    f"(${claim['limit_info']['monthly_limit']:.2f}) was exceeded.",
                    "warning",
                )
            else:
                flash(
                    f"Claim {claim['claim_number']} {'submitted for approval' if submit else 'saved as Draft'}.",
                    "success",
                )
            return redirect(url_for("web.claim_detail", claim_id=claim["id"]))
        except DomainError as err:
            flash(str(err), "error")

    return render_template(
        "claims_new.html",
        claim=None,
        categories=categories,
        payment_methods=PAYMENT_METHODS,
        category_limits=limits,
        today_iso=date.today().isoformat(),
    )


@web_bp.route("/claims/<int:claim_id>/edit", methods=["GET", "POST"])
@login_required()
def edit_claim(claim_id: int):
    db = get_db()
    user = get_current_user()
    claim = get_claim(db, claim_id)
    if claim["employee_id"] != user["employee_id"]:
        flash("You can only edit your own draft claims.", "error")
        return redirect(url_for("web.claim_detail", claim_id=claim_id))
    if claim["status"] != "Draft":
        flash("Only Draft claims can be edited.", "error")
        return redirect(url_for("web.claim_detail", claim_id=claim_id))

    if request.method == "POST":
        action = request.form.get("action", "draft")
        submit = action == "submit"
        try:
            uploaded_ref = _save_uploaded_receipt(request.files.get("receipt_file"))
            receipt_ref = (
                uploaded_ref
                or request.form.get("receipt_reference", "").strip()
                or claim["receipt_reference"]
            )
            payload = {
                "expense_date": request.form.get("expense_date", ""),
                "category": request.form.get("category", ""),
                "description": request.form.get("description", ""),
                "amount": request.form.get("amount", ""),
                "payment_method": request.form.get("payment_method", ""),
                "receipt_reference": receipt_ref,
            }
            updated = update_draft_claim(db, user, claim_id, payload, submit=submit)
            flash(
                f"Claim {updated['claim_number']} {'submitted for approval' if submit else 'updated'}.",
                "success",
            )
            return redirect(url_for("web.claim_detail", claim_id=claim_id))
        except DomainError as err:
            flash(str(err), "error")

    return render_template(
        "claims_new.html",
        claim=claim,
        categories=get_valid_categories(db),
        payment_methods=PAYMENT_METHODS,
        category_limits=list_category_limits(db),
        today_iso=date.today().isoformat(),
    )


@web_bp.get("/claims/<int:claim_id>")
@login_required()
def claim_detail(claim_id: int):
    db = get_db()
    user = get_current_user()
    try:
        claim = get_claim(db, claim_id)
    except DomainError as err:
        flash(str(err), "error")
        return redirect(url_for("web.dashboard"))

    if user["role"] == "employee" and claim["employee_id"] != user["employee_id"]:
        flash("You do not have permission to view another employee's claim.", "error")
        return redirect(url_for("web.dashboard"))
    if claim["status"] == "Draft" and claim["employee_id"] != user["employee_id"]:
        flash("Draft claims are private until submitted.", "error")
        return redirect(url_for("web.dashboard"))

    return render_template(
        "claim_detail.html",
        claim=claim,
        today_iso=date.today().isoformat(),
    )


@web_bp.post("/claims/<int:claim_id>/submit")
@login_required()
def submit_claim_route(claim_id: int):
    db = get_db()
    user = get_current_user()
    try:
        claim = submit_claim(db, user, claim_id)
        flash(f"Claim {claim['claim_number']} submitted for manager review.", "success")
    except DomainError as err:
        flash(str(err), "error")
    return redirect(url_for("web.claim_detail", claim_id=claim_id))


@web_bp.get("/approvals")
@roles_required("manager")
def approvals():
    db = get_db()
    user = get_current_user()
    queue = get_approval_queue(db, user["employee_id"])
    history = [
        c
        for c in list_claims(db, {"exclude_drafts": True})
        if c["status"] in {"Approved", "Rejected", "Paid"}
    ]
    return render_template("approvals.html", queue=queue, history=history)


@web_bp.post("/claims/<int:claim_id>/review")
@login_required()
def review_claim_route(claim_id: int):
    db = get_db()
    user = get_current_user()
    decision = request.form.get("decision", "")
    decision_note = request.form.get("decision_note", "")
    try:
        claim = review_claim(db, user, claim_id, decision, decision_note)
        flash(f"Claim {claim['claim_number']} marked as {claim['status']}.", "success")
    except DomainError as err:
        flash(str(err), "error")
    next_page = request.form.get("next") or url_for("web.claim_detail", claim_id=claim_id)
    return redirect(next_page)


@web_bp.get("/finance")
@roles_required("finance")
def finance_queue():
    db = get_db()
    approved_claims = list_claims(db, {"status": "Approved"})
    paid_claims = list_claims(db, {"status": "Paid"})
    return render_template(
        "finance.html",
        approved_claims=approved_claims,
        paid_claims=paid_claims,
        today_iso=date.today().isoformat(),
    )


@web_bp.post("/claims/<int:claim_id>/pay")
@login_required()
def pay_claim_route(claim_id: int):
    db = get_db()
    user = get_current_user()
    payment_date = request.form.get("payment_date", "")
    payment_reference = request.form.get("payment_reference", "")
    try:
        claim = mark_claim_paid(db, user, claim_id, payment_date, payment_reference)
        flash(
            f"Claim {claim['claim_number']} marked Paid (Ref: {claim['payment_reference']}).",
            "success",
        )
    except DomainError as err:
        flash(str(err), "error")
    next_page = request.form.get("next") or url_for("web.claim_detail", claim_id=claim_id)
    return redirect(next_page)


@web_bp.get("/reports")
@login_required()
def reports():
    db = get_db()
    user = get_current_user()
    filters = {
        "employee_id": request.args.get("employee_id", "").strip(),
        "department": request.args.get("department", "").strip(),
        "category": request.args.get("category", "").strip(),
        "status": request.args.get("status", "").strip(),
        "date_from": request.args.get("date_from", "").strip(),
        "date_to": request.args.get("date_to", "").strip(),
    }
    if user["role"] == "employee":
        filters["employee_id"] = user["employee_id"]
    elif not filters["status"] and not filters["employee_id"]:
        # Exclude other employees' unsubmitted Drafts from company-wide reports unless viewing own
        filters["exclude_drafts"] = True

    try:
        report = build_report(db, filters)
    except DomainError as err:
        flash(str(err), "error")
        report = build_report(db, {"employee_id": user["employee_id"]} if user["role"] == "employee" else {})

    employees = [user] if user["role"] == "employee" else list_employees(db)
    return render_template(
        "reports.html",
        report=report,
        employees=employees,
        departments=DEPARTMENTS,
        categories=get_valid_categories(db),
        statuses=CLAIM_STATUSES,
        filters=filters,
    )


@web_bp.get("/reports/csv")
@login_required()
def reports_csv():
    db = get_db()
    user = get_current_user()
    filters = {
        "employee_id": request.args.get("employee_id", "").strip(),
        "department": request.args.get("department", "").strip(),
        "category": request.args.get("category", "").strip(),
        "status": request.args.get("status", "").strip(),
        "date_from": request.args.get("date_from", "").strip(),
        "date_to": request.args.get("date_to", "").strip(),
    }
    if user["role"] == "employee":
        filters["employee_id"] = user["employee_id"]
    elif not filters["status"] and not filters["employee_id"]:
        filters["exclude_drafts"] = True

    report = build_report(db, filters)
    csv_text = export_claims_csv(report["claims"], report["summary"])
    return Response(
        csv_text,
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=expense_reimbursement_report.csv"},
    )


@web_bp.get("/reports/employee/<employee_id>/print")
@login_required()
def employee_print_summary(employee_id: str):
    db = get_db()
    user = get_current_user()
    emp_id = employee_id.strip().upper()
    if user["role"] == "employee" and user["employee_id"] != emp_id:
        flash("You can only print your own expense summary.", "error")
        return redirect(url_for("web.reports"))

    summary = build_employee_summary(
        db,
        employee_id=emp_id,
        date_from=request.args.get("date_from") or None,
        date_to=request.args.get("date_to") or None,
        status=request.args.get("status") or None,
    )
    return render_template("employee_print.html", data=summary)


@web_bp.route("/employees", methods=["GET", "POST"])
@roles_required("manager", "finance")
def employees():
    db = get_db()
    if request.method == "POST":
        try:
            emp = create_employee(
                db,
                employee_id=request.form.get("employee_id", ""),
                name=request.form.get("name", ""),
                department=request.form.get("department", ""),
                email=request.form.get("email", ""),
                role=request.form.get("role", "employee"),
                password=request.form.get("password", "password123"),
            )
            flash(f"Employee profile {emp['employee_id']} ({emp['name']}) created.", "success")
            return redirect(url_for("web.employees"))
        except DomainError as err:
            flash(str(err), "error")

    return render_template(
        "employees.html",
        employees=list_employees(db),
        departments=DEPARTMENTS,
    )


@web_bp.get("/files/<path:filepath>")
@login_required()
def serve_receipt_file(filepath: str):
    """Serve uploaded or sample receipt files safely."""
    base_dir = os.path.dirname(os.path.abspath(__file__))
    normalized = filepath.replace("\\", "/").lstrip("/")
    if normalized.startswith("uploads/receipts/"):
        filename = normalized[len("uploads/receipts/"):]
        return send_from_directory(current_app.config["UPLOAD_FOLDER"], filename)
    if normalized.startswith("sample_receipts/"):
        filename = normalized[len("sample_receipts/"):]
        return send_from_directory(os.path.join(base_dir, "sample_receipts"), filename)
    flash("Receipt preview is only available for uploaded or sample receipt files.", "info")
    return redirect(url_for("web.dashboard"))
