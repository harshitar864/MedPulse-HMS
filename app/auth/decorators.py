"""Role-based access control (RBAC) decorators for Flask routes."""

from functools import wraps
from flask import abort, flash, g, jsonify, redirect, request, session, url_for


def _wants_json() -> bool:
    return request.path.startswith("/api/") or "/api/" in request.path or request.accept_mimetypes.best == "application/json"


def login_required(view_func):
    """Require an authenticated, active user session."""

    @wraps(view_func)
    def wrapped(*args, **kwargs):
        if g.get("current_user") is None:
            if _wants_json():
                return jsonify({"error": "Authentication required."}), 401
            flash("Please log in to continue.", "warning")
            return redirect(url_for("auth.login"))
        if not g.current_user.is_active:
            session.clear()
            if _wants_json():
                return jsonify({"error": "Account is deactivated."}), 403
            flash("Your account has been deactivated. Contact an administrator.", "danger")
            return redirect(url_for("auth.login"))
        return view_func(*args, **kwargs)

    return wrapped


def role_required(*allowed_roles: str):
    """Restrict route access to users with one of the specified roles."""

    def decorator(view_func):
        @wraps(view_func)
        @login_required
        def wrapped(*args, **kwargs):
            if g.current_user.role not in allowed_roles:
                if _wants_json():
                    return jsonify({"error": "Access denied for your role."}), 403
                abort(403)
            return view_func(*args, **kwargs)

        return wrapped

    return decorator
