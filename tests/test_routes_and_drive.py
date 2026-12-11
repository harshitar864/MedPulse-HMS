"""Integration tests for Admin, Doctor, Patient workflows and local document fallback."""

import io
from app.db import db
from app.models import Appointment, Document, MedicalRecord, Patient, ReadmissionPrediction
from tests.conftest import login_as


def test_patient_books_and_cancels_appointment(client, app):
    login_as(client, "patient1@hospital.local", "Patient@123")
    res = client.post(
        "/patient/book",
        data={
            "doctor_id": "1",
            "appointment_date": "2027-01-15T10:30",
            "reason": "Routine blood pressure check",
        },
        follow_redirects=False,
    )
    assert res.status_code == 302

    with app.app_context():
        appt = Appointment.query.filter_by(reason="Routine blood pressure check").first()
        assert appt is not None
        assert appt.status == "Scheduled"
        appt_id = appt.id

    cancel_res = client.post(f"/patient/appointments/{appt_id}/cancel", follow_redirects=False)
    assert cancel_res.status_code == 302
    with app.app_context():
        assert db.session.get(Appointment, appt_id).status == "Cancelled"


def test_doctor_adds_record_and_runs_prediction(client, app):
    login_as(client, "priya.sharma@hospital.local", "Doctor@123")
    rec_res = client.post(
        "/doctor/patients/1/records",
        data={
            "diagnosis": "Controlled atrial fibrillation",
            "prescription": "Apixaban 5mg BID",
            "length_of_stay_days": "4",
            "num_lab_procedures": "11",
            "num_medications": "6",
            "prior_inpatient_visits": "2",
            "discharge_disposition": "Home",
        },
        follow_redirects=False,
    )
    assert rec_res.status_code == 302

    pred_res = client.post(
        "/doctor/api/predict",
        json={
            "patient_id": 1,
            "age": 68,
            "gender": "Male",
            "department": "Cardiology",
            "length_of_stay_days": 6,
            "num_lab_procedures": 14,
            "num_medications": 8,
            "prior_inpatient_visits": 2,
            "chronic_conditions_count": 3,
            "discharge_disposition": "Home Health",
            "save_to_record": True,
        },
    )
    assert pred_res.status_code == 200
    payload = pred_res.get_json()
    assert "risk_probability" in payload
    assert payload["saved_prediction_id"] is not None

    with app.app_context():
        assert MedicalRecord.query.filter_by(diagnosis="Controlled atrial fibrillation").first() is not None
        assert db.session.get(ReadmissionPrediction, payload["saved_prediction_id"]) is not None


def test_document_upload_local_fallback_and_patient_isolation(client, app):
    # Patient 1 uploads a lab report (falls back to local storage since no Drive credentials)
    login_as(client, "patient1@hospital.local", "Patient@123")
    upload_res = client.post(
        "/documents/upload",
        data={
            "doc_type": "Lab Report",
            "notes": "Lipid panel",
            "file": (io.BytesIO(b"Sample lab report content"), "lipid_panel.txt"),
        },
        content_type="multipart/form-data",
        follow_redirects=False,
    )
    assert upload_res.status_code == 302

    with app.app_context():
        doc = Document.query.filter_by(file_name="lipid_panel.txt").first()
        assert doc is not None
        assert doc.storage_backend == "local"
        doc_id = doc.id

    # Patient 1 can download their own document
    dl_own = client.get(f"/documents/{doc_id}/download")
    assert dl_own.status_code == 200
    assert b"Sample lab report content" in dl_own.data
    client.post("/logout")

    # Patient 2 must be blocked from downloading Patient 1's document
    login_as(client, "patient2@hospital.local", "Patient@123")
    dl_other = client.get(f"/documents/{doc_id}/download")
    assert dl_other.status_code == 403
    client.post("/logout")

    # Admin can generate and download Power BI CSVs
    login_as(client, "admin@hospital.local", "Admin@123")
    gen_res = client.post("/admin/exports/generate", follow_redirects=False)
    assert gen_res.status_code == 302
    csv_res = client.get("/admin/exports/download/patients_dim.csv")
    assert csv_res.status_code == 200
