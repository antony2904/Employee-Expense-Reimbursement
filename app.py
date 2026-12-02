"""
Application factory and entrypoint for the Employee Expense Reimbursement system.
"""

from __future__ import annotations

import os

from flask import Flask

from auth import close_db, get_current_user
from config import Config
from db import init_db
from routes_api import api_bp
from routes_web import web_bp
from seed import seed_database


def create_app(config_overrides: dict | None = None) -> Flask:
    application = Flask(__name__)
    application.config.from_object(Config)
    if config_overrides:
        application.config.update(config_overrides)

    db_path = application.config["DATABASE_PATH"]
    init_db(db_path)

    # Ensure fresh cloud deployments start with the 25-person demo dataset
    if not application.config.get("TESTING"):
        seed_database(db_path, reset=False)

    application.teardown_appcontext(close_db)

    @application.context_processor
    def inject_globals():
        return {
            "current_user": get_current_user(),
            "company_name": application.config["COMPANY_NAME"],
        }

    application.register_blueprint(web_bp)
    application.register_blueprint(api_bp)
    return application


# WSGI entrypoint for Gunicorn / Railway / Render (`gunicorn app:app`)
app = create_app()


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "5000"))
    app.run(host="0.0.0.0", port=port, debug=os.environ.get("FLASK_DEBUG", "1") == "1")
