"""
Authentication, database request lifecycle, and role-based access helpers.
"""

from __future__ import annotations

from functools import wraps
from typing import Callable

from flask import current_app, g, jsonify, redirect, request, session, url_for

from db import get_connection
from services import NotFoundError, get_employee


def get_db():
    """Return a per-request SQLite connection stored on Flask's `g`."""
    if "db" not in g:
        g.db = get_connection(current_app.config["DATABASE_PATH"])
    return g.db


def close_db(_error=None) -> None:
    db = g.pop("db", None)
    if db is not None:
        db.close()


def get_current_user():
    """Load the logged-in employee profile from the session, or None."""
    if hasattr(g, "current_user"):
        return g.current_user
    emp_id = session.get("employee_id")
    if not emp_id:
        g.current_user = None
        return None
    try:
        user = get_employee(get_db(), emp_id)
        if not user["is_active"]:
            session.clear()
            g.current_user = None
            return None
        g.current_user = user
        return user
    except NotFoundError:
        session.clear()
        g.current_user = None
        return None


def login_required(is_api: bool = False) -> Callable:
    def decorator(fn: Callable) -> Callable:
        @wraps(fn)
        def wrapper(*args, **kwargs):
            user = get_current_user()
            if not user:
                if is_api:
                    return jsonify({"error": "Authentication required."}), 401
                return redirect(url_for("web.login", next=request.path))
            return fn(*args, **kwargs)

        return wrapper

    return decorator


def roles_required(*allowed_roles: str, is_api: bool = False) -> Callable:
    def decorator(fn: Callable) -> Callable:
        @wraps(fn)
        def wrapper(*args, **kwargs):
            user = get_current_user()
            if not user:
                if is_api:
                    return jsonify({"error": "Authentication required."}), 401
                return redirect(url_for("web.login", next=request.path))
            if user["role"] not in allowed_roles:
                msg = f"Access denied. Required role: {', '.join(allowed_roles)}."
                if is_api:
                    return jsonify({"error": msg}), 403
                from flask import flash
                flash(msg, "error")
                return redirect(url_for("web.dashboard"))
            return fn(*args, **kwargs)

        return wrapper

    return decorator
