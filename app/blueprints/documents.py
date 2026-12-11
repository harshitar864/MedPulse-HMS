"""Shared Documents Blueprint: role-checked upload, preview, download, delete, and record summary."""

import io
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
    url_for,
)

from app.auth.decorators import login_required
from app.db import db
from app.models import Document, MedicalRecord, Patient
from app.services.drive_service import (
    delete_stored_document,
    fetch_document_bytes,
    upload_document,
)
from app.services.ml_service import ACADEMIC_DISCLAIMER

documents_bp = Blueprint("documents", __name__, url_prefix="/documents")

PREVIEWABLE_MIMES = {
    "application/pdf",
    "image/png",
    "image/jpeg",
    "text/plain",
    "text/csv",
}


def _allowed_file(filename: str) -> bool:
    if "." not in filename:
        return False
    ext = filename.rsplit(".", 1)[1].lower()
    return ext in current_app.config.get("ALLOWED_EXTENSIONS", set())


def _authorize_patient_resource(patient_id: int) -> None:
    """Allow Admin, Doctor, or the owning Patient; abort 403 otherwise."""
    user = g.current_user
    if user.role == "patient":
        if user.patient_profile is None or patient_id != user.patient_profile.id:
            abort(403)
    elif user.role not in {"admin", "doctor"}:
        abort(403)


def _redirect_after_document_action(patient_id: int):
    user = g.current_user
    if user.role == "patient":
        return redirect(url_for("patient.documents"))
    if user.role == "doctor":
        return redirect(url_for("doctor.patient_detail", patient_id=patient_id))
    return redirect(url_for("admin.documents"))


@documents_bp.route("/upload", methods=["POST"])
@login_required
def upload():
    """Upload a hospital document for a patient using Drive OAuth or local fallback."""
    user = g.current_user
    patient_id_raw = request.form.get("patient_id", "").strip()
    doc_type = request.form.get("doc_type", "Other").strip() or "Other"
    notes = request.form.get("notes", "").strip()
    file = request.files.get("file")

    if user.role == "patient":
        patient = user.patient_profile
    else:
        if not patient_id_raw:
            flash("Target patient is required.", "danger")
            return redirect(request.referrer or url_for("auth.login"))
        try:
            patient_id = int(patient_id_raw)
        except ValueError:
            abort(400)
        patient = db.session.get(Patient, patient_id)

    if patient is None:
        abort(404)

    if file is None or not file.filename:
        flash("Please choose a file to upload.", "danger")
        return redirect(request.referrer or url_for("auth.login"))

    if not _allowed_file(file.filename):
        flash("Unsupported file extension.", "danger")
        return redirect(request.referrer or url_for("auth.login"))

    file_bytes = file.read()
    if not file_bytes:
        flash("Uploaded file is empty.", "danger")
        return redirect(request.referrer or url_for("auth.login"))

    storage_result = upload_document(
        file_bytes=file_bytes,
        original_filename=file.filename,
        mime_type=file.mimetype or "application/octet-stream",
        patient_id=patient.id,
    )

    doc = Document(
        patient_id=patient.id,
        uploaded_by_user_id=user.id,
        doc_type=doc_type,
        file_name=file.filename,
        stored_filename=storage_result["stored_filename"],
        mime_type=file.mimetype or "application/octet-stream",
        storage_backend=storage_result["storage_backend"],
        drive_file_id=storage_result["drive_file_id"],
        drive_web_link=storage_result["drive_web_link"],
        local_path=storage_result["local_path"],
        notes=notes or None,
    )
    db.session.add(doc)
    db.session.commit()

    backend_label = (
        "Google Drive" if doc.storage_backend == "google_drive" else "Local Storage Fallback"
    )
    flash(f"Document '{doc.file_name}' uploaded ({backend_label}).", "success")
    if storage_result.get("fallback_reason"):
        flash(storage_result["fallback_reason"], "warning")

    return _redirect_after_document_action(patient.id)


@documents_bp.route("/<int:doc_id>/download")
@login_required
def download(doc_id: int):
    """Download a patient document if the current user is authorized."""
    doc = db.get_or_404(Document, doc_id)
    _authorize_patient_resource(doc.patient_id)

    try:
        data, filename, mime_type = fetch_document_bytes(doc)
    except FileNotFoundError:
        abort(404)
    except RuntimeError as exc:
        flash(str(exc), "danger")
        return redirect(request.referrer or url_for("auth.login"))

    return send_file(
        io.BytesIO(data),
        as_attachment=True,
        download_name=filename,
        mimetype=mime_type,
    )


@documents_bp.route("/<int:doc_id>/preview")
@login_required
def preview(doc_id: int):
    """Preview supported documents inline in the browser (PDF, images, text, CSV)."""
    doc = db.get_or_404(Document, doc_id)
    _authorize_patient_resource(doc.patient_id)

    try:
        data, filename, mime_type = fetch_document_bytes(doc)
    except FileNotFoundError:
        abort(404)
    except RuntimeError as exc:
        flash(str(exc), "danger")
        return redirect(request.referrer or url_for("auth.login"))

    can_inline = (mime_type or "").split(";")[0].strip().lower() in PREVIEWABLE_MIMES
    return send_file(
        io.BytesIO(data),
        as_attachment=not can_inline,
        download_name=filename,
        mimetype=mime_type,
    )


@documents_bp.route("/<int:doc_id>/delete", methods=["POST"])
@login_required
def delete(doc_id: int):
    """Delete a stored document record and remove its underlying file."""
    doc = db.get_or_404(Document, doc_id)
    _authorize_patient_resource(doc.patient_id)

    patient_id = doc.patient_id
    file_name = doc.file_name
    delete_stored_document(doc)
    db.session.delete(doc)
    db.session.commit()

    flash(f"Document '{file_name}' deleted.", "info")
    return _redirect_after_document_action(patient_id)


@documents_bp.route("/records/<int:record_id>/summary")
@login_required
def record_summary(record_id: int):
    """Render a clean printable medical encounter and prescription summary."""
    record = db.get_or_404(MedicalRecord, record_id)
    _authorize_patient_resource(record.patient_id)
    return render_template(
        "documents/record_summary.html",
        record=record,
        disclaimer=ACADEMIC_DISCLAIMER,
    )
