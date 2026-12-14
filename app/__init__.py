"""Flask application factory for the Hospital Management & Patient Analytics System."""

from pathlib import Path
from flask import Flask, g, jsonify, redirect, render_template, session, url_for
from flask_wtf.csrf import CSRFError, CSRFProtect

from app.auth.decorators import _wants_json
from app.config import Config
from app.db import db

csrf = CSRFProtect()


def create_app(config_class=Config) -> Flask:
    """Create and configure the Flask application instance."""
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_object(config_class)

    # Ensure required runtime directories exist
    for key in ("INSTANCE_DIR", "EXPORTS_DIR", "CREDENTIALS_DIR", "LOCAL_STORAGE_DIR"):
        path = app.config.get(key)
        if path is not None:
            Path(path).mkdir(parents=True, exist_ok=True)

    db.init_app(app)
    csrf.init_app(app)

    # Register models & create tables
    from app import models  # noqa: F401
    from app.models import User

    with app.app_context():
        db.create_all()
        from database.seed import seed_database
        seed_database()
    @app.before_request
    def load_logged_in_user():
        """Load authenticated user into flask.g for templates and RBAC checks."""
        user_id = session.get("user_id")
        g.current_user = db.session.get(User, user_id) if user_id else None

    @app.after_request
    def add_security_headers(response):
        """Attach baseline HTTP security headers to every response."""
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        return response

    @app.context_processor
    def inject_globals():
        """Provide current user and academic disclaimer across all Jinja2 templates."""
        return {
            "current_user": g.get("current_user"),
            "academic_notice": "Academic Demo System — Not for clinical decision-making.",
        }

    # Register Blueprints
    from app.auth.routes import auth_bp, redirect_to_role_dashboard
    from app.blueprints.admin import admin_bp
    from app.blueprints.doctor import doctor_bp
    from app.blueprints.documents import documents_bp
    from app.blueprints.patient import patient_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(doctor_bp)
    app.register_blueprint(patient_bp)
    app.register_blueprint(documents_bp)

    @app.route("/")
    def index():
        if g.get("current_user") is not None:
            return redirect_to_role_dashboard(g.current_user.role)
        return redirect(url_for("auth.login"))

    @app.errorhandler(CSRFError)
    def handle_csrf_error(err):
        if _wants_json():
            return jsonify({"error": err.description or "Invalid or missing CSRF token."}), 400
        return render_template("errors/400.html"), 400

    @app.errorhandler(400)
    def bad_request(_err):
        if _wants_json():
            return jsonify({"error": "Bad request."}), 400
        return render_template("errors/400.html"), 400

    @app.errorhandler(403)
    def forbidden(_err):
        if _wants_json():
            return jsonify({"error": "Access denied."}), 403
        return render_template("errors/403.html"), 403

    @app.errorhandler(404)
    def not_found(_err):
        if _wants_json():
            return jsonify({"error": "Resource not found."}), 404
        return render_template("errors/404.html"), 404

    @app.errorhandler(413)
    def request_entity_too_large(_err):
        if _wants_json():
            return jsonify({"error": "Uploaded file exceeds 10 MB limit."}), 413
        return render_template("errors/413.html"), 413

    @app.errorhandler(500)
    def internal_server_error(_err):
        db.session.rollback()
        if _wants_json():
            return jsonify({"error": "An unexpected server error occurred."}), 500
        return render_template("errors/500.html"), 500

    return app
