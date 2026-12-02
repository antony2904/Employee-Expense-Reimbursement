PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS employees (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    employee_id TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    department TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    role TEXT NOT NULL CHECK (role IN ('employee', 'manager', 'finance')),
    password_hash TEXT NOT NULL,
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS category_limits (
    category TEXT PRIMARY KEY,
    monthly_limit REAL NOT NULL CHECK (monthly_limit > 0),
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS expense_claims (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    claim_number TEXT NOT NULL UNIQUE,
    employee_id TEXT NOT NULL,
    expense_date TEXT NOT NULL,
    category TEXT NOT NULL,
    description TEXT NOT NULL,
    amount REAL NOT NULL CHECK (amount > 0),
    payment_method TEXT NOT NULL,
    receipt_reference TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('Draft', 'Submitted', 'Approved', 'Rejected', 'Paid')),
    decision_note TEXT,
    reviewed_by_employee_id TEXT,
    reviewed_at TEXT,
    payment_date TEXT,
    payment_reference TEXT,
    paid_by_employee_id TEXT,
    paid_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    submitted_at TEXT,
    FOREIGN KEY (employee_id) REFERENCES employees(employee_id) ON UPDATE CASCADE,
    FOREIGN KEY (reviewed_by_employee_id) REFERENCES employees(employee_id) ON UPDATE CASCADE,
    FOREIGN KEY (paid_by_employee_id) REFERENCES employees(employee_id) ON UPDATE CASCADE
);

CREATE TABLE IF NOT EXISTS claim_audit_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    claim_id INTEGER NOT NULL,
    actor_employee_id TEXT NOT NULL,
    action TEXT NOT NULL,
    from_status TEXT,
    to_status TEXT NOT NULL,
    note TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY (claim_id) REFERENCES expense_claims(id) ON DELETE CASCADE,
    FOREIGN KEY (actor_employee_id) REFERENCES employees(employee_id) ON UPDATE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_claims_employee ON expense_claims(employee_id);
CREATE INDEX IF NOT EXISTS idx_claims_status ON expense_claims(status);
CREATE INDEX IF NOT EXISTS idx_claims_expense_date ON expense_claims(expense_date);
CREATE INDEX IF NOT EXISTS idx_claims_category ON expense_claims(category);
CREATE INDEX IF NOT EXISTS idx_audit_claim_id ON claim_audit_logs(claim_id);
