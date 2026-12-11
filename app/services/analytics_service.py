"""Pandas-powered analytics service for Admin and Doctor dashboards."""

import pandas as pd

from app.db import db
from app.models import Appointment, Doctor, Document, MedicalRecord, Patient, ReadmissionPrediction, User


def get_admin_kpis() -> dict:
    """Compute hospital-wide KPIs and department breakdown using Pandas."""
    total_patients = Patient.query.count()
    total_doctors = Doctor.query.count()
    active_doctors = (
        Doctor.query.join(Doctor.user).filter(User.is_active.is_(True)).count()
    )
    total_users = User.query.count()
    total_documents = Document.query.count()

    appts = Appointment.query.all()
    appt_df = pd.DataFrame(
        [{"status": a.status, "date": a.appointment_date} for a in appts]
    )
    if appt_df.empty:
        appt_counts = {"Total": 0, "Scheduled": 0, "Completed": 0, "Cancelled": 0}
    else:
        status_counts = appt_df["status"].value_counts().to_dict()
        appt_counts = {
            "Total": int(len(appt_df)),
            "Scheduled": int(status_counts.get("Scheduled", 0)),
            "Completed": int(status_counts.get("Completed", 0)),
            "Cancelled": int(status_counts.get("Cancelled", 0)),
        }

    records = MedicalRecord.query.all()
    if records:
        rec_df = pd.DataFrame(
            [
                {
                    "department": r.doctor.department if r.doctor else "Unknown",
                    "los": r.length_of_stay_days,
                    "labs": r.num_lab_procedures,
                    "meds": r.num_medications,
                }
                for r in records
            ]
        )
        avg_los = round(float(rec_df["los"].mean()), 2)
        dept_df = (
            rec_df.groupby("department", as_index=False)
            .agg(
                visits=("los", "count"),
                avg_los=("los", "mean"),
                avg_meds=("meds", "mean"),
            )
            .round(2)
        )
        department_stats = dept_df.to_dict(orient="records")
    else:
        avg_los = 0.0
        department_stats = []

    preds = ReadmissionPrediction.query.all()
    if preds:
        pred_df = pd.DataFrame(
            [
                {"risk_level": p.risk_level, "risk_probability": p.risk_probability}
                for p in preds
            ]
        )
        risk_counts = pred_df["risk_level"].value_counts().to_dict()
        avg_risk_pct = round(float(pred_df["risk_probability"].mean() * 100), 1)
    else:
        risk_counts = {}
        avg_risk_pct = 0.0

    return {
        "total_users": total_users,
        "total_patients": total_patients,
        "total_doctors": total_doctors,
        "active_doctors": active_doctors,
        "total_documents": total_documents,
        "appointments": appt_counts,
        "avg_length_of_stay": avg_los,
        "avg_readmission_risk_pct": avg_risk_pct,
        "risk_breakdown": {
            "High": int(risk_counts.get("High", 0)),
            "Medium": int(risk_counts.get("Medium", 0)),
            "Low": int(risk_counts.get("Low", 0)),
        },
        "department_stats": department_stats,
    }


def get_doctor_kpis(doctor_id: int) -> dict:
    """Compute workload and prediction metrics scoped to a specific doctor."""
    appts = Appointment.query.filter_by(doctor_id=doctor_id).all()
    if appts:
        df = pd.DataFrame([{"status": a.status} for a in appts])
        counts = df["status"].value_counts().to_dict()
    else:
        counts = {}

    records_count = MedicalRecord.query.filter_by(doctor_id=doctor_id).count()
    doctor = db.session.get(Doctor, doctor_id)
    high_risk_count = 0
    if doctor:
        high_risk_count = ReadmissionPrediction.query.filter_by(
            predicted_by_user_id=doctor.user_id, risk_level="High"
        ).count()

    return {
        "total_appointments": len(appts),
        "scheduled": int(counts.get("Scheduled", 0)),
        "completed": int(counts.get("Completed", 0)),
        "cancelled": int(counts.get("Cancelled", 0)),
        "records_created": records_count,
        "high_risk_predictions": high_risk_count,
    }
