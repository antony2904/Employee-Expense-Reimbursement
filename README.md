# ExpenseFlow — Employee Expense Reimbursement System

**Project 03 · Finance Operations / Approval Workflow**

**Live App:** https://employee-expense-reimbursement-j6h5.onrender.com

A clean, modular, full-stack web application built with **Python, Flask, SQLite, and vanilla HTML/CSS/JS** to replace informal chat-based expense requests with a transparent, auditable reimbursement workflow.

---

## Architecture & Code Guide

The codebase is intentionally structured into small, single-responsibility modules so every rule is easy to read, test, and explain:

```text
employee-expense-reimbursement/
├── app.py              # Flask application factory & blueprint wiring
├── config.py           # Centralized paths, upload rules, and settings
├── schema.sql          # Relational SQLite tables, constraints, and indexes
├── db.py               # Connection helper & schema/limit initialization
├── auth.py             # Session login & role-based access decorators
├── services.py         # Core business rules, state machine, audit logs, CSV & reporting
├── routes_web.py       # Server-rendered HTML UI routes
├── routes_api.py       # JSON REST API endpoints
├── seed.py             # Sets up 25-person company data, sample claims & sample CSV
├── templates/          # Jinja2 HTML pages (including printable summary)
├── static/             # Theme stylesheet (animations + print CSS) & live JS helpers
├── sample_receipts/    # Sample receipt attachments for seeded claims
├── reports/            # Generated sample_expense_report.csv
└── tests/              # Automated workflow & acceptance criteria tests
```

### Workflow State Machine

```mermaid
flowchart LR
    D[Draft] -->|Submit with receipt| S[Submitted]
    S -->|Manager approves + note| A[Approved]
    S -->|Manager rejects + reason| R[Rejected - Preserved in History]
    A -->|Finance marks paid + date & ref| P[Paid]
```

---

## Quick Start

1. **Initialize & Seed the Database (25-person company + sample claims + sample CSV):**
   ```bash
   python seed.py
   ```

2. **Run the Web Application:**
   ```bash
   python app.py
   ```
   Open `http://127.0.0.1:5000` in your browser.

3. **Run the Automated Workflow & Acceptance Tests:**
   ```bash
   python -m unittest discover -s tests -v
   ```

---

## Test Accounts (Password: `password123`)

| Role | Employee ID | Name | Department | Email | Capabilities |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Employee** | `EMP-001` | Maya Lin | Engineering | `maya.lin@northstar.io` | Create/edit drafts, submit claims, view own history & printable summary |
| **Manager** | `EMP-002` | Marcus Vance | Engineering | `marcus.vance@northstar.io` | Review approval queue, approve/reject others' submitted claims with mandatory notes, manage directory |
| **Finance** | `EMP-003` | Elena Rostova | Finance | `elena.rostova@northstar.io` | Mark approved claims as Paid with payment date & reference, export CSV reports |

*(22 additional staff profiles `EMP-004` through `EMP-025` are also seeded across Sales, Operations, Finance, Product, Engineering, and People & HR.)*

---

## Cloud Deployment (Railway / Render)

- **Live Deployment (Render):** https://employee-expense-reimbursement-j6h5.onrender.com

The repository is ready for zero-config Python PaaS hosting using **Gunicorn** (`Procfile`, `render.yaml`, and WSGI entrypoint `app:app` which automatically initializes and seeds the SQLite database if empty on first boot):

- **Render:** Create a new Web Service or Blueprint from `https://github.com/antony2904/Employee-Expense-Reimbursement` (`render.yaml` configures `pip install -r requirements.txt` and `gunicorn app:app --bind 0.0.0.0:$PORT`).
- **Railway:** Connect the GitHub repository; Railway detects `requirements.txt` and `Procfile` automatically.

---

## Business Rules & Acceptance Criteria

- **Validation:** Amount must be strictly `> 0`; expense date cannot be in the future; submitting requires a receipt file or attachment reference.
- **No Self-Approval:** Employees (including managers and finance users) cannot approve or reject their own claims (`403 Forbidden`).
- **Draft Isolation:** `Draft` claims remain private and are strictly excluded from the manager approval queue.
- **Mandatory Decision Notes:** Both approvals and rejections require a non-empty `decision_note`; rejected claims are never deleted and remain visible in history and reports.
- **Strict State Transitions:** Only `Submitted` claims can be `Approved`/`Rejected`; only `Approved` claims can be marked `Paid` (requiring `payment_date` and `payment_reference`).
- **Audit Trail:** Every creation, edit, submission, approval, rejection, and payout appends an immutable record to `claim_audit_logs`.
- **Reconciled Reporting & CSV:** Filters by employee, department, category, status, and date range produce exact totals matching the exported CSV rows and trailing `TOTAL` row.
- **Stretch Goals Implemented:**
  1. **Monthly Category Spending Limits** with live warning banner on submission and warning badges in the approval queue.
  2. **Printable Employee Expense Summary** (`/reports/employee/<employee_id>/print`) with `@media print` formatting.
  3. **Session Login & Role-Based Permissions** across both the Web UI and `/api/*` endpoints.
