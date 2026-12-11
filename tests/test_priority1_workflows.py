"""Tests for Priority 1 Admin, Doctor, Patient, Document, and Export workflows."""

import io
import zipfile
from pathlib import Path

from app.db import db
from app.models import Appointment, Document, MedicalRecord, Patient, User
from tests.conftest import login_as


def test_admin_active_doctor_kpi_edit_user_and_zip_export(client, app):
    login_as(client, "admin@hospital.local", "Admin@123")

    # Deactivate one seeded doctor (user id=2 is Dr. Priya Sharma)
    with app.app_context():
        doc_user = User.query.filter_by(email="priya.sharma@hospital.local").first()
        doc_id = doc_user.id

    toggle = client.post(f"/admin/users/{doc_id}/toggle", follow_redirects=False)
    assert toggle.status_code == 302

    dash = client.get("/admin/dashboard")
    assert dash.status_code == 200
    html = dash.get_data(as_text=True)
    assert "3</strong>" in html
    assert "4 total registered" in html

    # Edit user & reset password
    edit_res = client.post(
        f"/admin/users/{doc_id}/edit",
        data={
            "full_name": "Dr. Priya S. Updated",
            "department": "Cardiology",
            "specialization": "Heart Failure",
            "consultation_fee": "150",
            "new_password": "NewDocPass123",
        },
        follow_redirects=False,
    )
    assert edit_res.status_code == 302
    with app.app_context():
        updated = db.session.get(User, doc_id)
        assert updated.full_name == "Dr. Priya S. Updated"
        assert updated.doctor_profile.consultation_fee == 150.0
        assert updated.check_password("NewDocPass123")

    # Download ZIP export (auto-generates CSVs if empty)
    zip_res = client.get("/admin/exports/download-zip")
    assert zip_res.status_code == 200
    assert zip_res.mimetype == "application/zip"
    with zipfile.ZipFile(io.BytesIO(zip_res.data)) as zf:
        assert "patients_dim.csv" in zf.namelist()
        assert "department_kpis_summary.csv" in zf.namelist()
        assert len(zf.namelist()) == 6

    # Admin documents page
    docs_page = client.get("/admin/documents")
    assert docs_page.status_code == 200


def test_document_preview_delete_and_record_summary(client, app):
    # Patient 1 uploads a text file
    login_as(client, "patient1@hospital.local", "Patient@123")
    client.post(
        "/documents/upload",
        data={
            "doc_type": "Lab Report",
            "notes": "CBC",
            "file": (io.BytesIO(b"WBC normal"), "cbc.txt"),
        },
        content_type="multipart/form-data",
        follow_redirects=False,
    )

    with app.app_context():
        doc = Document.query.filter_by(file_name="cbc.txt").first()
        assert doc is not None
        doc_id = doc.id
        local_file = Path(doc.local_path)
        assert local_file.exists()

    # Inline preview
    prev = client.get(f"/documents/{doc_id}/preview")
    assert prev.status_code == 200
    assert b"WBC normal" in prev.data
    assert "inline" in prev.headers.get("Content-Disposition", "")

    # Patient 1 can view printable summary for own record (#1), Patient 2 cannot
    rec1_own = client.get("/documents/records/1/summary")
    assert rec1_own.status_code == 200
    assert "Clinical Encounter" in rec1_own.get_data(as_text=True)
    client.post("/logout")

    login_as(client, "patient2@hospital.local", "Patient@123")
    assert client.get(f"/documents/{doc_id}/preview").status_code == 403
    assert client.post(f"/documents/{doc_id}/delete").status_code == 403
    assert client.get("/documents/records/1/summary").status_code == 403
    client.post("/logout")

    # Patient 1 deletes own document -> DB row & local file removed
    login_as(client, "patient1@hospital.local", "Patient@123")
    del_res = client.post(f"/documents/{doc_id}/delete", follow_redirects=False)
    assert del_res.status_code == 302
    with app.app_context():
        assert db.session.get(Document, doc_id) is None
        assert not local_file.exists()


def test_doctor_clinical_workflows_and_predict_prefill(client, app):
    login_as(client, "priya.sharma@hospital.local", "Doctor@123")

    # Filter appointments
    filtered = client.get("/doctor/dashboard?status=Scheduled&q=Aarav")
    assert filtered.status_code == 200
    assert "Aarav Patel" in filtered.get_data(as_text=True)

    # Update chronic conditions
    chr_res = client.post(
        "/doctor/patients/1/chronic",
        data={"chronic_conditions_count": "5"},
        follow_redirects=False,
    )
    assert chr_res.status_code == 302
    with app.app_context():
        assert db.session.get(Patient, 1).chronic_conditions_count == 5

    # Edit own medical record (#1 authored by Priya Sharma)
    edit_rec = client.post(
        "/doctor/records/1/edit",
        data={
            "diagnosis": "Updated Hypertension",
            "prescription": "Lisinopril 20mg daily",
            "treatment_notes": "Adjusted dose",
            "length_of_stay_days": "4",
            "num_lab_procedures": "10",
            "num_medications": "6",
            "prior_inpatient_visits": "2",
            "discharge_disposition": "Home",
        },
        follow_redirects=False,
    )
    assert edit_rec.status_code == 302
    with app.app_context():
        rec1 = db.session.get(MedicalRecord, 1)
        assert rec1.diagnosis == "Updated Hypertension"

    # Cannot edit another doctor's medical record (#2 authored by Arjun Mehta)
    other_edit = client.post(
        "/doctor/records/2/edit",
        data={"diagnosis": "Hack", "prescription": "None"},
    )
    assert other_edit.status_code == 403

    # Pre-select patient on predict page
    pred_get = client.get("/doctor/predict?patient_id=1")
    assert pred_get.status_code == 200
    assert "Aarav Patel" in pred_get.get_data(as_text=True)


def test_patient_reschedule_profile_registration_preserve_and_password_change(client, app):
    # Registration preserves input on password mismatch
    bad_reg = client.post(
        "/register",
        data={
            "full_name": "Preserved Name",
            "email": "preserve@hospital.local",
            "password": "Password1",
            "confirm_password": "Mismatch2",
        },
    )
    assert bad_reg.status_code == 400
    assert "Preserved Name" in bad_reg.get_data(as_text=True)

    login_as(client, "patient1@hospital.local", "Patient@123")

    # Book a future appointment then reschedule it
    client.post(
        "/patient/book",
        data={
            "doctor_id": "1",
            "appointment_date": "2027-05-01T09:00",
            "reason": "Initial follow-up",
        },
        follow_redirects=False,
    )
    with app.app_context():
        appt = Appointment.query.filter_by(reason="Initial follow-up").first()
        appt_id = appt.id

    resched = client.post(
        f"/patient/appointments/{appt_id}/reschedule",
        data={"appointment_date": "2027-05-02T14:30"},
        follow_redirects=False,
    )
    assert resched.status_code == 302
    with app.app_context():
        updated_appt = db.session.get(Appointment, appt_id)
        assert updated_appt.appointment_date.strftime("%Y-%m-%d %H:%M") == "2027-05-02 14:30"

    # Update profile including DOB & blood group
    prof = client.post(
        "/patient/profile",
        data={
            "full_name": "Aarav Patel Jr",
            "date_of_birth": "1960-06-15",
            "gender": "Male",
            "blood_group": "AB-",
            "phone": "555-7777",
            "address": "999 New St",
            "emergency_contact": "Sister (555-0000)",
        },
        follow_redirects=False,
    )
    assert prof.status_code == 302
    with app.app_context():
        pat = db.session.get(Patient, 1)
        assert pat.user.full_name == "Aarav Patel Jr"
        assert pat.blood_group == "AB-"

    # Change own password & verify login with new password
    cp = client.post(
        "/change-password",
        data={
            "current_password": "Patient@123",
            "new_password": "NewPatient@456",
            "confirm_password": "NewPatient@456",
        },
        follow_redirects=False,
    )
    assert cp.status_code == 302
    client.post("/logout")

    relogin = login_as(client, "patient1@hospital.local", "NewPatient@456")
    assert relogin.status_code == 302
    assert "/patient/dashboard" in relogin.location
