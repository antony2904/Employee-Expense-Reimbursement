"""
JSON REST API endpoints for the Employee Expense Reimbursement system.

Delegates all validation and state transitions to `services.py`.
"""

from __future__ import annotations

from flask import Blueprint, Response, jsonify, request, session

from auth import get_current_user, get_db, login_required, roles_required
from services import (
    DomainError,
    authenticate_employee,
    build_employee_summary,
    build_report,
    check_monthly_category_limit,
    create_claim,
    create_employee,
    export_claims_csv,
    get_approval_queue,
    get_claim,
    list_category_limits,
    list_claims,
    list_employees,
    mark_claim_paid,
    review_claim,
    submit_claim,
    update_draft_claim,
)

api_bp = Blueprint("api", __name__, url_prefix="/api")


@api_bp.errorhandler(DomainError)
def handle_domain_error(err: DomainError):
    return jsonify({"error": str(err)}), err.status_code


@api_bp.post("/auth/login")
def api_login():
    payload = request.get_json(silent=True) or {}
    user = authenticate_employee(
        get_db(),
        payload.get("identifier", ""),
        payload.get("password", ""),
    )
    session["employee_id"] = user["employee_id"]
    return jsonify({"user": user})


@api_bp.post("/auth/logout")
def api_logout():
    session.clear()
    return jsonify({"ok": True})


@api_bp.get("/auth/me")
@login_required(is_api=True)
def api_me():
    return jsonify({"user": get_current_user()})


@api_bp.get("/employees")
@login_required(is_api=True)
def api_list_employees():
    user = get_current_user()
    if user["role"] == "employee":
        return jsonify({"employees": [user]})
    return jsonify({"employees": list_employees(get_db())})


@api_bp.post("/employees")
@roles_required("manager", "finance", is_api=True)
def api_create_employee():
    payload = request.get_json(silent=True) or {}
    employee = create_employee(
        get_db(),
        employee_id=payload.get("employee_id", ""),
        name=payload.get("name", ""),
        department=payload.get("department", ""),
        email=payload.get("email", ""),
        role=payload.get("role", "employee"),
        password=payload.get("password", "password123"),
    )
    return jsonify({"employee": employee}), 201


@api_bp.get("/category-limits")
@login_required(is_api=True)
def api_category_limits():
    return jsonify({"limits": list_category_limits(get_db())})


@api_bp.post("/claims/limit-check")
@login_required(is_api=True)
def api_limit_check():
    user = get_current_user()
    payload = request.get_json(silent=True) or {}
    try:
        amount = float(payload.get("amount") or 0)
    except (TypeError, ValueError):
        amount = 0.0
    category = (payload.get("category") or "").strip()
    expense_date = (payload.get("expense_date") or "").strip()
    exclude_id = payload.get("exclude_claim_id")
    if not category or len(expense_date) < 7 or amount <= 0:
        return jsonify({"has_limit": False, "exceeded": False})
    result = check_monthly_category_limit(
        get_db(),
        employee_id=user["employee_id"],
        category=category,
        expense_date_str=expense_date,
        amount=amount,
        exclude_claim_id=int(exclude_id) if exclude_id else None,
    )
    return jsonify(result)


@api_bp.get("/claims")
@login_required(is_api=True)
def api_list_claims():
    user = get_current_user()
    filters = {
        "employee_id": request.args.get("employee_id"),
        "department": request.args.get("department"),
        "category": request.args.get("category"),
        "status": request.args.get("status"),
        "date_from": request.args.get("date_from"),
        "date_to": request.args.get("date_to"),
        "search": request.args.get("search"),
    }
    if user["role"] == "employee":
        filters["employee_id"] = user["employee_id"]
    claims = list_claims(get_db(), filters)
    return jsonify({"claims": claims})


@api_bp.post("/claims")
@login_required(is_api=True)
def api_create_claim():
    user = get_current_user()
    payload = request.get_json(silent=True) or {}
    submit = bool(payload.get("submit", False))
    claim = create_claim(get_db(), user, payload, submit=submit)
    return jsonify({"claim": claim}), 201


@api_bp.get("/claims/<int:claim_id>")
@login_required(is_api=True)
def api_get_claim(claim_id: int):
    user = get_current_user()
    claim = get_claim(get_db(), claim_id)
    if user["role"] == "employee" and claim["employee_id"] != user["employee_id"]:
        return jsonify({"error": "You can only view your own claims."}), 403
    if claim["status"] == "Draft" and claim["employee_id"] != user["employee_id"]:
        return jsonify({"error": "Draft claims are private to the submitter."}), 403
    return jsonify({"claim": claim})


@api_bp.put("/claims/<int:claim_id>")
@login_required(is_api=True)
def api_update_claim(claim_id: int):
    user = get_current_user()
    payload = request.get_json(silent=True) or {}
    submit = bool(payload.get("submit", False))
    claim = update_draft_claim(get_db(), user, claim_id, payload, submit=submit)
    return jsonify({"claim": claim})


@api_bp.post("/claims/<int:claim_id>/submit")
@login_required(is_api=True)
def api_submit_claim(claim_id: int):
    user = get_current_user()
    claim = submit_claim(get_db(), user, claim_id)
    return jsonify({"claim": claim})


@api_bp.get("/approvals/queue")
@roles_required("manager", is_api=True)
def api_approval_queue():
    user = get_current_user()
    queue = get_approval_queue(get_db(), user["employee_id"])
    return jsonify({"claims": queue})


@api_bp.post("/claims/<int:claim_id>/review")
@login_required(is_api=True)
def api_review_claim(claim_id: int):
    user = get_current_user()
    payload = request.get_json(silent=True) or {}
    claim = review_claim(
        get_db(),
        actor=user,
        claim_id=claim_id,
        decision=payload.get("decision", ""),
        decision_note=payload.get("decision_note", ""),
    )
    return jsonify({"claim": claim})


@api_bp.post("/claims/<int:claim_id>/pay")
@login_required(is_api=True)
def api_pay_claim(claim_id: int):
    user = get_current_user()
    payload = request.get_json(silent=True) or {}
    claim = mark_claim_paid(
        get_db(),
        actor=user,
        claim_id=claim_id,
        payment_date=payload.get("payment_date", ""),
        payment_reference=payload.get("payment_reference", ""),
    )
    return jsonify({"claim": claim})


@api_bp.get("/reports")
@login_required(is_api=True)
def api_reports():
    user = get_current_user()
    filters = {
        "employee_id": request.args.get("employee_id"),
        "department": request.args.get("department"),
        "category": request.args.get("category"),
        "status": request.args.get("status"),
        "date_from": request.args.get("date_from"),
        "date_to": request.args.get("date_to"),
    }
    if user["role"] == "employee":
        filters["employee_id"] = user["employee_id"]
    elif user["role"] == "manager" and not filters.get("status"):
        # Managers & Finance do not need other people's private Drafts in global reports unless explicitly owned
        pass
    report = build_report(get_db(), filters)
    return jsonify(report)


@api_bp.get("/reports/csv")
@login_required(is_api=True)
def api_reports_csv():
    user = get_current_user()
    filters = {
        "employee_id": request.args.get("employee_id"),
        "department": request.args.get("department"),
        "category": request.args.get("category"),
        "status": request.args.get("status"),
        "date_from": request.args.get("date_from"),
        "date_to": request.args.get("date_to"),
    }
    if user["role"] == "employee":
        filters["employee_id"] = user["employee_id"]
    report = build_report(get_db(), filters)
    csv_text = export_claims_csv(report["claims"], report["summary"])
    return Response(
        csv_text,
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=expense_report.csv"},
    )


@api_bp.get("/reports/employee/<employee_id>")
@login_required(is_api=True)
def api_employee_summary(employee_id: str):
    user = get_current_user()
    if user["role"] == "employee" and user["employee_id"] != employee_id.upper():
        return jsonify({"error": "You can only view your own expense summary."}), 403
    summary = build_employee_summary(
        get_db(),
        employee_id=employee_id.upper(),
        date_from=request.args.get("date_from"),
        date_to=request.args.get("date_to"),
        status=request.args.get("status"),
    )
    return jsonify(summary)
