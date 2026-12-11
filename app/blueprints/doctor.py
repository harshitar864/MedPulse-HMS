"""Doctor Blueprint: appointments, clinical records, and readmission risk prediction."""

import json
from flask import (
    Blueprint,
    abort,
    flash,
    g,
    jsonify,
    redirect,
    render_template,
    request,
    url_for,
)

from app.auth.decorators import role_required
from app.db import db
from app.models import Appointment, MedicalRecord, Patient, ReadmissionPrediction
from app.services.analytics_service import get_doctor_kpis
from app.services.drive_service import get_drive_status
from app.services.ml_service import predict_readmission
from ml.generate_sample_data import DEPARTMENTS, DISCHARGE_DISPOSITIONS

doctor_bp = Blueprint("doctor", __name__, url_prefix="/doctor")


@doctor_bp.route("/dashboard")
@role_required("doctor")
def dashboard():
    """Render Doctor's clinical schedule, patient roster, and workload KPIs."""
    doctor = g.current_user.doctor_profile
    if doctor is None:
        abort(403)

    kpis = get_doctor_kpis(doctor.id)
    status_filter = request.args.get("status", "").strip()
    search_q = request.args.get("q", "").strip().lower()

    appt_query = Appointment.query.filter_by(doctor_id=doctor.id)
    if status_filter in {"Scheduled", "Completed", "Cancelled"}:
        appt_query = appt_query.filter(Appointment.status == status_filter)
    appointments = appt_query.order_by(Appointment.appointment_date.desc()).all()
    if search_q:
        appointments = [
            a
            for a in appointments
            if search_q in a.patient.user.full_name.lower()
            or search_q in a.reason.lower()
        ]

    patients = Patient.query.order_by(Patient.id.asc()).all()
    if search_q:
        patients = [
            p
            for p in patients
            if search_q in p.user.full_name.lower()
            or search_q in p.user.email.lower()
        ]

    return render_template(
        "doctor/dashboard.html",
        doctor=doctor,
        kpis=kpis,
        appointments=appointments,
        patients=patients,
        status_filter=status_filter,
        search_q=request.args.get("q", "").strip(),
    )


@doctor_bp.route("/appointments/<int:appt_id>/status", methods=["POST"])
@role_required("doctor")
def update_appointment_status(appt_id: int):
    """Update status of an appointment assigned to the logged-in doctor."""
    doctor = g.current_user.doctor_profile
    appt = db.get_or_404(Appointment, appt_id)
    if doctor is None or appt.doctor_id != doctor.id:
        abort(403)

    new_status = request.form.get("status", "").strip()
    notes = request.form.get("notes", "").strip()
    if new_status not in {"Scheduled", "Completed", "Cancelled"}:
        flash("Invalid appointment status.", "danger")
        return redirect(url_for("doctor.dashboard"))

    appt.status = new_status
    if notes:
        appt.notes = notes
    db.session.commit()
    flash(f"Appointment #{appt.id} updated to {new_status}.", "success")
    return redirect(url_for("doctor.dashboard"))


@doctor_bp.route("/patients/<int:patient_id>")
@role_required("doctor")
def patient_detail(patient_id: int):
    """View a patient's clinical history, predictions, documents, and record entry form."""
    doctor = g.current_user.doctor_profile
    if doctor is None:
        abort(403)

    patient = db.get_or_404(Patient, patient_id)
    records = (
        MedicalRecord.query.filter_by(patient_id=patient.id)
        .order_by(MedicalRecord.visit_date.desc())
        .all()
    )
    predictions = (
        ReadmissionPrediction.query.filter_by(patient_id=patient.id)
        .order_by(ReadmissionPrediction.predicted_at.desc())
        .all()
    )
    appointments = (
        Appointment.query.filter_by(patient_id=patient.id, doctor_id=doctor.id)
        .order_by(Appointment.appointment_date.desc())
        .all()
    )
    drive_status = get_drive_status()

    return render_template(
        "doctor/patient_detail.html",
        doctor=doctor,
        patient=patient,
        records=records,
        predictions=predictions,
        appointments=appointments,
        documents=patient.documents,
        departments=DEPARTMENTS,
        dispositions=DISCHARGE_DISPOSITIONS,
        drive_status=drive_status,
    )


@doctor_bp.route("/patients/<int:patient_id>/records", methods=["POST"])
@role_required("doctor")
def add_medical_record(patient_id: int):
    """Create a new medical encounter record for a patient."""
    doctor = g.current_user.doctor_profile
    if doctor is None:
        abort(403)

    patient = db.get_or_404(Patient, patient_id)
    diagnosis = request.form.get("diagnosis", "").strip()
    prescription = request.form.get("prescription", "").strip()
    treatment_notes = request.form.get("treatment_notes", "").strip()
    discharge_disposition = request.form.get("discharge_disposition", "Home").strip()
    appointment_id_raw = request.form.get("appointment_id", "").strip()

    if not diagnosis or not prescription:
        flash("Diagnosis and prescription are required.", "danger")
        return redirect(url_for("doctor.patient_detail", patient_id=patient.id))

    def _safe_int(val: str, default: int, minimum: int = 0) -> int:
        try:
            return max(minimum, int(val))
        except (TypeError, ValueError):
            return default

    los = _safe_int(request.form.get("length_of_stay_days", "1"), 1, minimum=1)
    labs = _safe_int(request.form.get("num_lab_procedures", "2"), 2)
    meds = _safe_int(request.form.get("num_medications", "2"), 2, minimum=1)
    prior = _safe_int(request.form.get("prior_inpatient_visits", "0"), 0)

    linked_appt = None
    if appointment_id_raw:
        linked_appt = Appointment.query.filter_by(
            id=_safe_int(appointment_id_raw, 0),
            patient_id=patient.id,
            doctor_id=doctor.id,
        ).first()
        if linked_appt is not None:
            if linked_appt.medical_record is not None:
                flash("That appointment already has a linked medical record.", "warning")
                return redirect(url_for("doctor.patient_detail", patient_id=patient.id))
            linked_appt.status = "Completed"

    record = MedicalRecord(
        appointment_id=linked_appt.id if linked_appt else None,
        patient_id=patient.id,
        doctor_id=doctor.id,
        diagnosis=diagnosis,
        prescription=prescription,
        treatment_notes=treatment_notes or None,
        length_of_stay_days=los,
        num_lab_procedures=labs,
        num_medications=meds,
        prior_inpatient_visits=prior,
        discharge_disposition=(
            discharge_disposition
            if discharge_disposition in DISCHARGE_DISPOSITIONS
            else "Home"
        ),
    )
    db.session.add(record)
    db.session.commit()

    flash("Medical record saved successfully.", "success")
    return redirect(url_for("doctor.patient_detail", patient_id=patient.id))


@doctor_bp.route("/patients/<int:patient_id>/chronic", methods=["POST"])
@role_required("doctor")
def update_patient_chronic(patient_id: int):
    """Update a patient's baseline chronic conditions count."""
    doctor = g.current_user.doctor_profile
    if doctor is None:
        abort(403)
    patient = db.get_or_404(Patient, patient_id)
    try:
        count = max(0, min(20, int(request.form.get("chronic_conditions_count", "0"))))
    except ValueError:
        flash("Chronic conditions count must be a valid integer.", "danger")
        return redirect(url_for("doctor.patient_detail", patient_id=patient.id))

    patient.chronic_conditions_count = count
    db.session.commit()
    flash("Patient chronic conditions count updated.", "success")
    return redirect(url_for("doctor.patient_detail", patient_id=patient.id))


@doctor_bp.route("/records/<int:record_id>/edit", methods=["POST"])
@role_required("doctor")
def edit_medical_record(record_id: int):
    """Allow the authoring doctor to update an existing clinical encounter record."""
    doctor = g.current_user.doctor_profile
    record = db.get_or_404(MedicalRecord, record_id)
    if doctor is None or record.doctor_id != doctor.id:
        abort(403)

    diagnosis = request.form.get("diagnosis", "").strip()
    prescription = request.form.get("prescription", "").strip()
    treatment_notes = request.form.get("treatment_notes", "").strip()
    discharge_disposition = request.form.get("discharge_disposition", "Home").strip()

    if not diagnosis or not prescription:
        flash("Diagnosis and prescription are required.", "danger")
        return redirect(url_for("doctor.patient_detail", patient_id=record.patient_id))

    def _safe_int(val: str, default: int, minimum: int = 0) -> int:
        try:
            return max(minimum, int(val))
        except (TypeError, ValueError):
            return default

    record.diagnosis = diagnosis
    record.prescription = prescription
    record.treatment_notes = treatment_notes or None
    record.length_of_stay_days = _safe_int(
        request.form.get("length_of_stay_days", str(record.length_of_stay_days)), 1, 1
    )
    record.num_lab_procedures = _safe_int(
        request.form.get("num_lab_procedures", str(record.num_lab_procedures)), 2, 0
    )
    record.num_medications = _safe_int(
        request.form.get("num_medications", str(record.num_medications)), 2, 1
    )
    record.prior_inpatient_visits = _safe_int(
        request.form.get("prior_inpatient_visits", str(record.prior_inpatient_visits)), 0, 0
    )
    if discharge_disposition in DISCHARGE_DISPOSITIONS:
        record.discharge_disposition = discharge_disposition

    db.session.commit()
    flash("Medical record updated successfully.", "success")
    return redirect(url_for("doctor.patient_detail", patient_id=record.patient_id))


def _persist_prediction(patient: Patient, result: dict, medical_record_id: int | None = None) -> ReadmissionPrediction:
    """Save a readmission prediction snapshot in SQLite."""
    feats = result["features"]
    pred = ReadmissionPrediction(
        patient_id=patient.id,
        medical_record_id=medical_record_id,
        predicted_by_user_id=g.current_user.id,
        age_at_prediction=feats["age"],
        length_of_stay_days=feats["length_of_stay_days"],
        num_lab_procedures=feats["num_lab_procedures"],
        num_medications=feats["num_medications"],
        prior_inpatient_visits=feats["prior_inpatient_visits"],
        chronic_conditions_count=feats["chronic_conditions_count"],
        department=feats["department"],
        discharge_disposition=feats["discharge_disposition"],
        risk_probability=result["risk_probability"],
        risk_level=result["risk_level"],
        model_version=result["model_version"],
        top_factors_json=json.dumps(result["top_factors"]),
    )
    db.session.add(pred)
    db.session.commit()
    return pred


@doctor_bp.route("/predict", methods=["GET", "POST"])
@role_required("doctor")
def predict():
    """Interactive 30-day patient readmission risk prediction tool."""
    doctor = g.current_user.doctor_profile
    patients = Patient.query.order_by(Patient.id.asc()).all()
    prediction_result = None
    selected_patient = None

    latest_records_map = {}
    for p in patients:
        latest_rec = (
            MedicalRecord.query.filter_by(patient_id=p.id)
            .order_by(MedicalRecord.visit_date.desc())
            .first()
        )
        if latest_rec is not None:
            latest_records_map[str(p.id)] = {
                "length_of_stay_days": latest_rec.length_of_stay_days,
                "num_lab_procedures": latest_rec.num_lab_procedures,
                "num_medications": latest_rec.num_medications,
                "prior_inpatient_visits": latest_rec.prior_inpatient_visits,
                "discharge_disposition": latest_rec.discharge_disposition,
                "department": latest_rec.doctor.department if latest_rec.doctor else "General Medicine",
            }

    if request.method == "GET":
        preselect_raw = request.args.get("patient_id", "").strip()
        if preselect_raw:
            try:
                selected_patient = db.session.get(Patient, int(preselect_raw))
            except ValueError:
                selected_patient = None

    if request.method == "POST":
        patient_id_raw = request.form.get("patient_id", "").strip()
        if patient_id_raw:
            try:
                selected_patient = db.session.get(Patient, int(patient_id_raw))
            except ValueError:
                flash("Invalid patient selection.", "danger")
                return (
                    render_template(
                        "doctor/predict_readmission.html",
                        doctor=doctor,
                        patients=patients,
                        departments=DEPARTMENTS,
                        dispositions=DISCHARGE_DISPOSITIONS,
                        prediction_result=None,
                        selected_patient=None,
                        latest_records_map=latest_records_map,
                    ),
                    400,
                )

        raw_features = {
            "age": request.form.get("age", selected_patient.age if selected_patient else 45),
            "gender": request.form.get("gender", selected_patient.gender if selected_patient else "Other"),
            "department": request.form.get("department", doctor.department if doctor else "General Medicine"),
            "length_of_stay_days": request.form.get("length_of_stay_days", 3),
            "num_lab_procedures": request.form.get("num_lab_procedures", 6),
            "num_medications": request.form.get("num_medications", 4),
            "prior_inpatient_visits": request.form.get("prior_inpatient_visits", 0),
            "chronic_conditions_count": request.form.get(
                "chronic_conditions_count",
                selected_patient.chronic_conditions_count if selected_patient else 1,
            ),
            "discharge_disposition": request.form.get("discharge_disposition", "Home"),
        }
        try:
            prediction_result = predict_readmission(raw_features)
        except ValueError as exc:
            flash(str(exc), "danger")
            return (
                render_template(
                    "doctor/predict_readmission.html",
                    doctor=doctor,
                    patients=patients,
                    departments=DEPARTMENTS,
                    dispositions=DISCHARGE_DISPOSITIONS,
                    prediction_result=None,
                    selected_patient=selected_patient,
                    latest_records_map=latest_records_map,
                ),
                400,
            )

        if selected_patient is not None and request.form.get("save_to_record") == "on":
            latest_record = (
                MedicalRecord.query.filter_by(patient_id=selected_patient.id)
                .order_by(MedicalRecord.visit_date.desc())
                .first()
            )
            _persist_prediction(
                selected_patient,
                prediction_result,
                medical_record_id=latest_record.id if latest_record else None,
            )
            flash(f"Prediction saved to {selected_patient.user.full_name}'s record.", "success")

    return render_template(
        "doctor/predict_readmission.html",
        doctor=doctor,
        patients=patients,
        departments=DEPARTMENTS,
        dispositions=DISCHARGE_DISPOSITIONS,
        prediction_result=prediction_result,
        selected_patient=selected_patient,
        latest_records_map=latest_records_map,
    )


@doctor_bp.route("/api/predict", methods=["POST"])
@role_required("doctor")
def api_predict():
    """JSON endpoint for async readmission risk prediction from the UI."""
    payload = request.get_json(silent=True) or {}
    try:
        result = predict_readmission(payload)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    patient_id = payload.get("patient_id")
    if patient_id and payload.get("save_to_record"):
        try:
            parsed_patient_id = int(patient_id)
        except (TypeError, ValueError):
            return jsonify({"error": "Invalid patient_id."}), 400

        patient = db.session.get(Patient, parsed_patient_id)
        if patient is not None:
            latest_record = (
                MedicalRecord.query.filter_by(patient_id=patient.id)
                .order_by(MedicalRecord.visit_date.desc())
                .first()
            )
            saved = _persist_prediction(
                patient,
                result,
                medical_record_id=latest_record.id if latest_record else None,
            )
            result["saved_prediction_id"] = saved.id

    return jsonify(result), 200
