import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


class Config:
    SECRET_KEY = os.environ.get("EXPENSE_SECRET_KEY", "dev-finance-ops-secret-key-2026")
    DATABASE_PATH = os.environ.get(
        "EXPENSE_DB_PATH", os.path.join(BASE_DIR, "expense_reimbursement.db")
    )
    UPLOAD_FOLDER = os.environ.get(
        "EXPENSE_UPLOAD_FOLDER", os.path.join(BASE_DIR, "uploads", "receipts")
    )
    MAX_CONTENT_LENGTH = 10 * 1024 * 1024  # 10 MB max receipt upload
    ALLOWED_EXTENSIONS = {"pdf", "png", "jpg", "jpeg", "webp", "txt"}
    COMPANY_NAME = "Northstar Operations Ltd. (25-Person Finance Ops)"
