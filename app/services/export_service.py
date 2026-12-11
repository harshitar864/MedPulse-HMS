"""Power BI-compatible CSV export service built with Pandas."""

from pathlib import Path
import pandas as pd

from app.models import Appointment, Doctor, MedicalRecord, Patient, ReadmissionPrediction

DATE_FORMAT = "%Y-%m-%d %H:%M:%S"


def _write_powerbi_csv(df: pd.DataFrame, target_path: Path) -> Path:
    """Write a DataFrame as UTF-8 with BOM for seamless Power BI Desktop import."""
    target_path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(target_path, index=False, encoding="utf-8-sig")
    return target_path


def export_all_powerbi_csvs(exports_dir: Path) -> list[dict]:
    """Export star-schema dimension, fact, and KPI CSV files for Power BI.

    Returns metadata for each generated CSV file. Excludes sensitive auth/contact fields.
    """
    exports_dir.mkdir(parents=True, exist_ok=True)
    generated: list[dict] = []

    # 1. Patients Dimension (anonymized/non-credential analytics columns)
    patients = Patient.query.all()
    patients_df = pd.DataFrame(
        [
            {
                "patient_id": p.id,
                "patient_name": p.user.full_name if p.user else f"Patient #{p.id}",
                "age": p.age,
                "gender": p.gender,
                "blood_group": p.blood_group or "Unknown",
                "chronic_conditions_count": p.chronic_conditions_count,
                "registered_at": p.created_at.strftime(DATE_FORMAT),
            }
            for p in patients
        ],
        columns=[
            "patient_id",
            "patient_name",
            "age",
            "gender",
            "blood_group",
            "chronic_conditions_count",
            "registered_at",
        ],
    )
    p_path = _write_powerbi_csv(patients_df, exports_dir / "patients_dim.csv")
    generated.append({"name": p_path.name, "rows": len(patients_df), "path": str(p_path)})

    # 2. Doctors Dimension
    doctors = Doctor.query.all()
    doctors_df = pd.DataFrame(
        [
            {
                "doctor_id": d.id,
                "doctor_name": d.user.full_name if d.user else f"Doctor #{d.id}",
                "department": d.department,
                "specialization": d.specialization,
                "consultation_fee": d.consultation_fee,
            }
            for d in doctors
        ],
        columns=[
            "doctor_id",
            "doctor_name",
            "department",
            "specialization",
            "consultation_fee",
        ],
    )
    d_path = _write_powerbi_csv(doctors_df, exports_dir / "doctors_dim.csv")
    generated.append({"name": d_path.name, "rows": len(doctors_df), "path": str(d_path)})

    # 3. Appointments Fact
    appointments = Appointment.query.all()
    appts_df = pd.DataFrame(
        [
            {
                "appointment_id": a.id,
                "patient_id": a.patient_id,
                "doctor_id": a.doctor_id,
                "department": a.doctor.department if a.doctor else "Unknown",
                "appointment_date": a.appointment_date.strftime(DATE_FORMAT),
                "status": a.status,
                "reason": a.reason,
            }
            for a in appointments
        ],
        columns=[
            "appointment_id",
            "patient_id",
            "doctor_id",
            "department",
            "appointment_date",
            "status",
            "reason",
        ],
    )
    a_path = _write_powerbi_csv(appts_df, exports_dir / "appointments_fact.csv")
    generated.append({"name": a_path.name, "rows": len(appts_df), "path": str(a_path)})

    # 4. Clinical Visits Fact
    records = MedicalRecord.query.all()
    visits_df = pd.DataFrame(
        [
            {
                "record_id": r.id,
                "appointment_id": r.appointment_id if r.appointment_id is not None else "",
                "patient_id": r.patient_id,
                "doctor_id": r.doctor_id,
                "department": r.doctor.department if r.doctor else "Unknown",
                "visit_date": r.visit_date.strftime(DATE_FORMAT),
                "diagnosis": r.diagnosis,
                "length_of_stay_days": r.length_of_stay_days,
                "num_lab_procedures": r.num_lab_procedures,
                "num_medications": r.num_medications,
                "prior_inpatient_visits": r.prior_inpatient_visits,
                "discharge_disposition": r.discharge_disposition,
            }
            for r in records
        ],
        columns=[
            "record_id",
            "appointment_id",
            "patient_id",
            "doctor_id",
            "department",
            "visit_date",
            "diagnosis",
            "length_of_stay_days",
            "num_lab_procedures",
            "num_medications",
            "prior_inpatient_visits",
            "discharge_disposition",
        ],
    )
    v_path = _write_powerbi_csv(visits_df, exports_dir / "visits_fact.csv")
    generated.append({"name": v_path.name, "rows": len(visits_df), "path": str(v_path)})

    # 5. Readmission Predictions Fact
    predictions = ReadmissionPrediction.query.all()
    preds_df = pd.DataFrame(
        [
            {
                "prediction_id": pr.id,
                "patient_id": pr.patient_id,
                "medical_record_id": pr.medical_record_id if pr.medical_record_id is not None else "",
                "department": pr.department,
                "age_at_prediction": pr.age_at_prediction,
                "length_of_stay_days": pr.length_of_stay_days,
                "num_lab_procedures": pr.num_lab_procedures,
                "num_medications": pr.num_medications,
                "prior_inpatient_visits": pr.prior_inpatient_visits,
                "chronic_conditions_count": pr.chronic_conditions_count,
                "discharge_disposition": pr.discharge_disposition,
                "risk_probability": round(pr.risk_probability, 4),
                "risk_level": pr.risk_level,
                "model_version": pr.model_version,
                "predicted_at": pr.predicted_at.strftime(DATE_FORMAT),
            }
            for pr in predictions
        ],
        columns=[
            "prediction_id",
            "patient_id",
            "medical_record_id",
            "department",
            "age_at_prediction",
            "length_of_stay_days",
            "num_lab_procedures",
            "num_medications",
            "prior_inpatient_visits",
            "chronic_conditions_count",
            "discharge_disposition",
            "risk_probability",
            "risk_level",
            "model_version",
            "predicted_at",
        ],
    )
    pr_path = _write_powerbi_csv(preds_df, exports_dir / "readmission_predictions_fact.csv")
    generated.append({"name": pr_path.name, "rows": len(preds_df), "path": str(pr_path)})

    # 6. Aggregated Department KPIs Summary
    if not visits_df.empty:
        kpi_df = (
            visits_df.groupby("department", as_index=False)
            .agg(
                total_visits=("record_id", "count"),
                avg_length_of_stay=("length_of_stay_days", "mean"),
                avg_lab_procedures=("num_lab_procedures", "mean"),
                avg_medications=("num_medications", "mean"),
            )
            .round(2)
        )
        if not preds_df.empty:
            pred_summary = (
                preds_df.assign(is_high_risk=(preds_df["risk_level"] == "High").astype(int))
                .groupby("department", as_index=False)
                .agg(
                    total_predictions=("prediction_id", "count"),
                    high_risk_count=("is_high_risk", "sum"),
                    avg_risk_probability=("risk_probability", "mean"),
                )
                .round(4)
            )
            kpi_df = kpi_df.merge(pred_summary, on="department", how="left").fillna(0)
    else:
        kpi_df = pd.DataFrame(
            columns=[
                "department",
                "total_visits",
                "avg_length_of_stay",
                "avg_lab_procedures",
                "avg_medications",
                "total_predictions",
                "high_risk_count",
                "avg_risk_probability",
            ]
        )

    k_path = _write_powerbi_csv(kpi_df, exports_dir / "department_kpis_summary.csv")
    generated.append({"name": k_path.name, "rows": len(kpi_df), "path": str(k_path)})

    return generated
