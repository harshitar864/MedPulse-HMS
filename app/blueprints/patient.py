"""Patient Blueprint: personal dashboard, appointment booking/rescheduling, profile, and documents."""

import json
from datetime import datetime
from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from app.auth.decorators import role_required
from app.db import db
from app.models import Appointment, Doctor, MedicalRecord, ReadmissionPrediction
from app.services.drive_service import get_drive_status
from app.services.ml_service import ACADEMIC_DISCLAIMER
from ml.generate_sample_data import DEPARTMENTS

patient_bp = Blueprint("patient", __name__, url_prefix="/patient")

BLOOD_GROUPS = ["A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"]


def _parse_appointment_dt(date_raw: str) -> datetime:
    """Parse HTML datetime-local or YYYY-MM-DD HH:MM string."""
    try:
        return datetime.strptime(date_raw, "%Y-%m-%dT%H:%M")
    except ValueError:
        return datetime.strptime(date_raw, "%Y-%m-%d %H:%M")


@patient_bp.route("/dashboard")
@role_required("patient")
def dashboard():
    """Render Patient personal health overview, appointments, and records."""
    patient = g.current_user.patient_profile
    if patient is None:
        abort(403)

    appointments = (
        Appointment.query.filter_by(patient_id=patient.id)
        .order_by(Appointment.appointment_date.desc())
        .all()
    )
    records = (
        MedicalRecord.query.filter_by(patient_id=patient.id)
        .order_by(MedicalRecord.visit_date.desc())
        .all()
    )
    latest_prediction = (
        ReadmissionPrediction.query.filter_by(patient_id=patient.id)
        .order_by(ReadmissionPrediction.predicted_at.desc())
        .first()
    )

    latest_factors: list[str] = []
    if latest_prediction and latest_prediction.top_factors_json:
        try:
            parsed = json.loads(latest_prediction.top_factors_json)
            if isinstance(parsed, list):
                latest_factors = [str(item) for item in parsed]
        except ValueError:
            latest_factors = []

    return render_template(
        "patient/dashboard.html",
        patient=patient,
        appointments=appointments,
        records=records,
        latest_prediction=latest_prediction,
        latest_factors=latest_factors,
        documents=patient.documents,
        blood_groups=BLOOD_GROUPS,
        disclaimer=ACADEMIC_DISCLAIMER,
    )


@patient_bp.route("/book", methods=["GET", "POST"])
@role_required("patient")
def book_appointment():
    """Allow a patient to book an appointment with an active doctor."""
    patient = g.current_user.patient_profile
    if patient is None:
        abort(403)

    dept_filter = request.args.get("department", "").strip()
    doctors_query = Doctor.query.join(Doctor.user).filter_by(is_active=True)
    if dept_filter:
        doctors_query = doctors_query.filter(Doctor.department == dept_filter)
    doctors = doctors_query.order_by(Doctor.department.asc()).all()

    if request.method == "POST":
        doctor_id_raw = request.form.get("doctor_id", "").strip()
        date_raw = request.form.get("appointment_date", "").strip()
        reason = request.form.get("reason", "").strip()

        if not doctor_id_raw or not date_raw or not reason:
            flash("Doctor, date/time, and reason are required.", "danger")
            return (
                render_template(
                    "patient/book_appointment.html",
                    doctors=doctors,
                    departments=DEPARTMENTS,
                    dept_filter=dept_filter,
                ),
                400,
            )

        try:
            doctor_id = int(doctor_id_raw)
        except ValueError:
            flash("Invalid doctor selection.", "danger")
            return (
                render_template(
                    "patient/book_appointment.html",
                    doctors=doctors,
                    departments=DEPARTMENTS,
                    dept_filter=dept_filter,
                ),
                400,
            )

        doctor = db.session.get(Doctor, doctor_id)
        if doctor is None or not doctor.user.is_active:
            flash("Selected doctor is unavailable.", "danger")
            return (
                render_template(
                    "patient/book_appointment.html",
                    doctors=doctors,
                    departments=DEPARTMENTS,
                    dept_filter=dept_filter,
                ),
                404,
            )

        try:
            appt_dt = _parse_appointment_dt(date_raw)
        except ValueError:
            flash("Invalid appointment date/time format.", "danger")
            return (
                render_template(
                    "patient/book_appointment.html",
                    doctors=doctors,
                    departments=DEPARTMENTS,
                    dept_filter=dept_filter,
                ),
                400,
            )

        if appt_dt <= datetime.now():
            flash("Appointment date and time must be in the future.", "danger")
            return (
                render_template(
                    "patient/book_appointment.html",
                    doctors=doctors,
                    departments=DEPARTMENTS,
                    dept_filter=dept_filter,
                ),
                400,
            )

        existing_slot = Appointment.query.filter_by(
            doctor_id=doctor.id,
            appointment_date=appt_dt,
            status="Scheduled",
        ).first()
        if existing_slot is not None:
            flash("That doctor already has a scheduled appointment at this date and time.", "warning")
            return (
                render_template(
                    "patient/book_appointment.html",
                    doctors=doctors,
                    departments=DEPARTMENTS,
                    dept_filter=dept_filter,
                ),
                409,
            )

        appt = Appointment(
            patient_id=patient.id,
            doctor_id=doctor.id,
            appointment_date=appt_dt,
            reason=reason,
            status="Scheduled",
        )
        db.session.add(appt)
        db.session.commit()
        flash("Appointment booked successfully.", "success")
        return redirect(url_for("patient.dashboard"))

    return render_template(
        "patient/book_appointment.html",
        doctors=doctors,
        departments=DEPARTMENTS,
        dept_filter=dept_filter,
    )


@patient_bp.route("/appointments/<int:appt_id>/reschedule", methods=["POST"])
@role_required("patient")
def reschedule_appointment(appt_id: int):
    """Reschedule a scheduled appointment owned by the logged-in patient."""
    patient = g.current_user.patient_profile
    appt = db.get_or_404(Appointment, appt_id)
    if patient is None or appt.patient_id != patient.id:
        abort(403)

    if appt.status != "Scheduled":
        flash("Only scheduled appointments can be rescheduled.", "warning")
        return redirect(url_for("patient.dashboard"))

    new_date_raw = request.form.get("appointment_date", "").strip()
    if not new_date_raw:
        flash("Please choose a new appointment date and time.", "danger")
        return redirect(url_for("patient.dashboard"))

    try:
        new_dt = _parse_appointment_dt(new_date_raw)
    except ValueError:
        flash("Invalid appointment date/time format.", "danger")
        return redirect(url_for("patient.dashboard"))

    if new_dt <= datetime.now():
        flash("New appointment time must be in the future.", "danger")
        return redirect(url_for("patient.dashboard"))

    conflict = Appointment.query.filter(
        Appointment.id != appt.id,
        Appointment.doctor_id == appt.doctor_id,
        Appointment.appointment_date == new_dt,
        Appointment.status == "Scheduled",
    ).first()
    if conflict is not None:
        flash("Doctor is already booked at the selected date and time.", "warning")
        return redirect(url_for("patient.dashboard"))

    appt.appointment_date = new_dt
    db.session.commit()
    flash("Appointment rescheduled successfully.", "success")
    return redirect(url_for("patient.dashboard"))


@patient_bp.route("/appointments/<int:appt_id>/cancel", methods=["POST"])
@role_required("patient")
def cancel_appointment(appt_id: int):
    """Cancel an appointment owned by the logged-in patient."""
    patient = g.current_user.patient_profile
    appt = db.get_or_404(Appointment, appt_id)
    if patient is None or appt.patient_id != patient.id:
        abort(403)

    if appt.status != "Scheduled":
        flash("Only scheduled appointments can be cancelled.", "warning")
        return redirect(url_for("patient.dashboard"))

    appt.status = "Cancelled"
    db.session.commit()
    flash("Appointment cancelled.", "info")
    return redirect(url_for("patient.dashboard"))


@patient_bp.route("/profile", methods=["POST"])
@role_required("patient")
def update_profile():
    """Update logged-in patient's profile and contact details."""
    patient = g.current_user.patient_profile
    if patient is None:
        abort(403)

    full_name = request.form.get("full_name", "").strip()
    if full_name:
        g.current_user.full_name = full_name

    dob_raw = request.form.get("date_of_birth", "").strip()
    if dob_raw:
        try:
            patient.date_of_birth = datetime.strptime(dob_raw, "%Y-%m-%d").date()
        except ValueError:
            flash("Invalid date of birth format (use YYYY-MM-DD).", "danger")
            return redirect(url_for("patient.dashboard"))

    gender = request.form.get("gender", "").strip()
    if gender in {"Male", "Female", "Other"}:
        patient.gender = gender

    blood_group = request.form.get("blood_group", "").strip()
    if blood_group == "" or blood_group in BLOOD_GROUPS:
        patient.blood_group = blood_group or None

    patient.phone = request.form.get("phone", "").strip() or None
    patient.address = request.form.get("address", "").strip() or None
    patient.emergency_contact = request.form.get("emergency_contact", "").strip() or None
    db.session.commit()
    flash("Profile updated successfully.", "success")
    return redirect(url_for("patient.dashboard"))


@patient_bp.route("/documents")
@role_required("patient")
def documents():
    """View and upload personal hospital documents."""
    patient = g.current_user.patient_profile
    if patient is None:
        abort(403)

    return render_template(
        "patient/documents.html",
        patient=patient,
        documents=patient.documents,
        drive_status=get_drive_status(),
    )
