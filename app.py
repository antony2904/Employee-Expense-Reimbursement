"""
Application factory and entrypoint for the Employee Expense Reimbursement system.
"""

from __future__ import annotations

from flask import Flask

from auth import close_db, get_current_user
from config import Config
from db import init_db
from routes_api import api_bp
from routes_web import web_bp


def create_app(config_overrides: dict | None = None) -> Flask:
    app = Flask(__name__)
    app.config.from_object(Config)
    if config_overrides:
        app.config.update(config_overrides)

    init_db(app.config["DATABASE_PATH"])

    app.teardown_appcontext(close_db)

    @app.context_processor
    def inject_globals():
        return {
            "current_user": get_current_user(),
            "company_name": app.config["COMPANY_NAME"],
        }

    app.register_blueprint(web_bp)
    app.register_blueprint(api_bp)
    return app


if __name__ == "__main__":
    application = create_app()
    application.run(debug=True, port=5000)
