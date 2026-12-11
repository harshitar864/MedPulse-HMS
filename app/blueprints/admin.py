"""Admin Blueprint: user management, hospital KPIs, ML retraining, Power BI exports, and Drive OAuth."""

import io
import os
import zipfile
from pathlib import Path

from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    g,
    redirect,
    render_template,
    request,
    send_file,
    session,
    url_for,
)

from app.auth.decorators import role_required
from app.db import db
from app.models import Doctor, Document, Patient, ReadmissionPrediction, User
from app.services.analytics_service import get_admin_kpis
from app.services.drive_service import (
    create_oauth_flow,
    disconnect_drive,
    get_drive_status,
    save_oauth_credentials,
)
from app.services.export_service import export_all_powerbi_csvs
from app.services.ml_service import get_model_metrics, retrain_model
from ml.generate_sample_data import DEPARTMENTS

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")


@admin_bp.route("/dashboard")
@role_required("admin")
def dashboard():
    """Render Admin operational & patient analytics overview."""
    kpis = get_admin_kpis()
    model_metrics = get_model_metrics()
    drive_status = get_drive_status()
    recent_predictions = (
        ReadmissionPrediction.query.order_by(ReadmissionPrediction.predicted_at.desc())
        .limit(8)
        .all()
    )
    recent_documents = (
        Document.query.order_by(Document.uploaded_at.desc()).limit(6).all()
    )
    return render_template(
        "admin/dashboard.html",
        kpis=kpis,
        model_metrics=model_metrics,
        drive_status=drive_status,
        recent_predictions=recent_predictions,
        recent_documents=recent_documents,
    )


@admin_bp.route("/users", methods=["GET", "POST"])
@role_required("admin")
def manage_users():
    """List all users and allow Admin to create Doctor or Admin accounts."""
    if request.method == "POST":
        full_name = request.form.get("full_name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        role = request.form.get("role", "doctor").strip()

        if not full_name or not email or not password:
            flash("Full name, email, and password are required.", "danger")
            return redirect(url_for("admin.manage_users"))

        if len(password) < 6:
            flash("Password must be at least 6 characters long.", "danger")
            return redirect(url_for("admin.manage_users"))

        if role not in {"doctor", "admin"}:
            flash("Admins can create Doctor or Admin accounts here (Patients self-register).", "danger")
            return redirect(url_for("admin.manage_users"))

        if User.query.filter_by(email=email).first() is not None:
            flash("A user with that email already exists.", "warning")
            return redirect(url_for("admin.manage_users"))

        if role == "doctor":
            department = request.form.get("department", "General Medicine").strip()
            specialization = request.form.get("specialization", "General Practice").strip()
            license_number = request.form.get("license_number", "").strip()
            phone = request.form.get("phone", "").strip()
            fee_raw = request.form.get("consultation_fee", "80").strip()

            if not license_number:
                flash("Medical license number is required for Doctor accounts.", "danger")
                return redirect(url_for("admin.manage_users"))

            if Doctor.query.filter_by(license_number=license_number).first() is not None:
                flash("That medical license number is already registered.", "warning")
                return redirect(url_for("admin.manage_users"))

            try:
                fee = max(0.0, float(fee_raw))
            except ValueError:
                fee = 80.0

            user = User(full_name=full_name, email=email, role="doctor", is_active=True)
            user.set_password(password)
            db.session.add(user)
            db.session.flush()

            db.session.add(
                Doctor(
                    user_id=user.id,
                    department=department,
                    specialization=specialization or department,
                    license_number=license_number,
                    phone=phone or None,
                    consultation_fee=fee,
                )
            )
            db.session.commit()
            flash(f"Doctor account created for {full_name}.", "success")
        else:
            user = User(full_name=full_name, email=email, role="admin", is_active=True)
            user.set_password(password)
            db.session.add(user)
            db.session.commit()
            flash(f"Admin account created for {full_name}.", "success")

        return redirect(url_for("admin.manage_users"))

    search_q = request.args.get("q", "").strip().lower()
    role_filter = request.args.get("role", "").strip().lower()

    query = User.query
    if role_filter in {"admin", "doctor", "patient"}:
        query = query.filter(User.role == role_filter)

    users = query.order_by(User.created_at.desc()).all()
    if search_q:
        users = [
            u
            for u in users
            if search_q in u.full_name.lower()
            or search_q in u.email.lower()
            or (u.doctor_profile and search_q in u.doctor_profile.department.lower())
        ]

    return render_template(
        "admin/manage_users.html",
        users=users,
        departments=DEPARTMENTS,
        search_q=request.args.get("q", "").strip(),
        role_filter=role_filter,
    )


@admin_bp.route("/users/<int:user_id>/edit", methods=["POST"])
@role_required("admin")
def edit_user(user_id: int):
    """Update a user's details, doctor metadata, or reset password."""
    user = db.get_or_404(User, user_id)
    full_name = request.form.get("full_name", "").strip()
    new_password = request.form.get("new_password", "")

    if full_name:
        user.full_name = full_name

    if new_password:
        if len(new_password) < 6:
            flash("Reset password must be at least 6 characters.", "danger")
            return redirect(url_for("admin.manage_users"))
        user.set_password(new_password)

    if user.role == "doctor" and user.doctor_profile is not None:
        department = request.form.get("department", "").strip()
        specialization = request.form.get("specialization", "").strip()
        phone = request.form.get("phone", "").strip()
        fee_raw = request.form.get("consultation_fee", "").strip()

        if department in DEPARTMENTS:
            user.doctor_profile.department = department
        if specialization:
            user.doctor_profile.specialization = specialization
        user.doctor_profile.phone = phone or None
        if fee_raw:
            try:
                user.doctor_profile.consultation_fee = max(0.0, float(fee_raw))
            except ValueError:
                pass

    db.session.commit()
    flash(f"Updated account for {user.full_name}.", "success")
    return redirect(url_for("admin.manage_users"))


@admin_bp.route("/users/<int:user_id>/toggle", methods=["POST"])
@role_required("admin")
def toggle_user_status(user_id: int):
    """Activate or deactivate a user account."""
    user = db.get_or_404(User, user_id)
    if user.id == g.current_user.id:
        flash("You cannot deactivate your own active admin account.", "warning")
        return redirect(url_for("admin.manage_users"))

    user.is_active = not user.is_active
    db.session.commit()
    state = "activated" if user.is_active else "deactivated"
    flash(f"User {user.full_name} has been {state}.", "info")
    return redirect(url_for("admin.manage_users"))


@admin_bp.route("/ml/retrain", methods=["POST"])
@role_required("admin")
def retrain_ml_model():
    """Retrain the readmission prediction model on synthetic dataset."""
    metrics = retrain_model()
    flash(
        f"ML model retrained ({metrics['model_version']}) — "
        f"Accuracy: {metrics['accuracy']:.2%}, ROC-AUC: {metrics['roc_auc']:.3f}.",
        "success",
    )
    return redirect(url_for("admin.dashboard"))


@admin_bp.route("/exports")
@role_required("admin")
def exports():
    """Display generated Power BI CSV exports and connection instructions."""
    exports_dir = Path(current_app.config["EXPORTS_DIR"])
    exports_dir.mkdir(parents=True, exist_ok=True)
    csv_files = []
    for f in sorted(exports_dir.glob("*.csv")):
        stat = f.stat()
        csv_files.append(
            {
                "name": f.name,
                "size_kb": round(stat.st_size / 1024, 2),
            }
        )
    return render_template("admin/exports.html", csv_files=csv_files)


@admin_bp.route("/exports/generate", methods=["POST"])
@role_required("admin")
def generate_exports():
    """Run Pandas Power BI CSV export pipeline."""
    exports_dir = Path(current_app.config["EXPORTS_DIR"])
    generated = export_all_powerbi_csvs(exports_dir)
    flash(f"Generated {len(generated)} Power BI-compatible CSV files.", "success")
    return redirect(url_for("admin.exports"))


@admin_bp.route("/exports/download/<path:filename>")
@role_required("admin")
def download_export(filename: str):
    """Download a generated Power BI CSV export safely."""
    if not filename.endswith(".csv") or "/" in filename or "\\" in filename or ".." in filename:
        abort(400)
    exports_dir = Path(current_app.config["EXPORTS_DIR"]).resolve()
    target = (exports_dir / filename).resolve()
    if not str(target).startswith(str(exports_dir)) or not target.exists():
        abort(404)
    return send_file(target, as_attachment=True, download_name=filename, mimetype="text/csv")


@admin_bp.route("/exports/download-zip")
@role_required("admin")
def download_exports_zip():
    """Bundle all Power BI CSV exports into a single downloadable ZIP archive."""
    exports_dir = Path(current_app.config["EXPORTS_DIR"]).resolve()
    csv_paths = sorted(exports_dir.glob("*.csv"))
    if not csv_paths:
        export_all_powerbi_csvs(exports_dir)
        csv_paths = sorted(exports_dir.glob("*.csv"))

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for csv_path in csv_paths:
            zf.write(csv_path, arcname=csv_path.name)
    buffer.seek(0)

    return send_file(
        buffer,
        as_attachment=True,
        download_name="medpulse_powerbi_exports.zip",
        mimetype="application/zip",
    )


@admin_bp.route("/documents")
@role_required("admin")
def documents():
    """Admin document repository across all patients with upload and audit tools."""
    patient_filter = request.args.get("patient_id", "").strip()
    doc_type_filter = request.args.get("doc_type", "").strip()

    query = Document.query
    if patient_filter:
        try:
            query = query.filter(Document.patient_id == int(patient_filter))
        except ValueError:
            pass
    if doc_type_filter:
        query = query.filter(Document.doc_type == doc_type_filter)

    docs = query.order_by(Document.uploaded_at.desc()).all()
    patients = Patient.query.order_by(Patient.id.asc()).all()
    return render_template(
        "admin/documents.html",
        documents=docs,
        patients=patients,
        drive_status=get_drive_status(),
        patient_filter=patient_filter,
        doc_type_filter=doc_type_filter,
    )


@admin_bp.route("/drive/authorize")
@role_required("admin")
def drive_authorize():
    """Start Google Drive OAuth 2.0 authorization flow."""
    try:
        redirect_uri = url_for("admin.drive_callback", _external=True)
        flow = create_oauth_flow(redirect_uri=redirect_uri)
        auth_url, state = flow.authorization_url(
            access_type="offline",
            include_granted_scopes="true",
            prompt="consent",
        )
        session["google_oauth_state"] = state
        return redirect(auth_url)
    except FileNotFoundError as exc:
        flash(str(exc), "warning")
        return redirect(url_for("admin.dashboard"))


@admin_bp.route("/drive/callback")
@role_required("admin")
def drive_callback():
    """Handle Google OAuth 2.0 callback and save credentials securely."""
    expected_state = session.pop("google_oauth_state", None)
    if request.args.get("error"):
        flash("Google Drive authorization was cancelled or denied. Local fallback remains active.", "warning")
        return redirect(url_for("admin.dashboard"))

    if not expected_state or request.args.get("state") != expected_state:
        flash("Invalid OAuth state. Please try connecting Google Drive again.", "danger")
        return redirect(url_for("admin.dashboard"))

    # Allow http://localhost OAuth callback during local academic testing
    if request.url.startswith("http://localhost") or request.url.startswith("http://127.0.0.1"):
        os.environ.setdefault("OAUTHLIB_INSECURE_TRANSPORT", "1")

    try:
        redirect_uri = url_for("admin.drive_callback", _external=True)
        flow = create_oauth_flow(redirect_uri=redirect_uri, state=expected_state)
        flow.fetch_token(authorization_response=request.url)
        save_oauth_credentials(flow.credentials)
        flash("Google Drive connected successfully via OAuth 2.0.", "success")
    except Exception:
        current_app.logger.exception("Google Drive OAuth callback failed.")
        flash("Could not complete Google Drive authorization. Local fallback remains active.", "danger")

    return redirect(url_for("admin.dashboard"))


@admin_bp.route("/drive/disconnect", methods=["POST"])
@role_required("admin")
def drive_disconnect():
    """Disconnect Google Drive OAuth session and revert to local fallback storage."""
    if disconnect_drive():
        flash("Google Drive disconnected. Local storage fallback is now active.", "info")
    else:
        flash("Google Drive was not connected.", "info")
    return redirect(url_for("admin.dashboard"))
