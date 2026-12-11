"""Tests for Priority 2 UI enhancements, edge cases, and mocked Google Drive OAuth/API."""

import io
from pathlib import Path
from unittest.mock import MagicMock, patch

from app.db import db
from app.models import Appointment, Document, User
from app.services.drive_service import get_drive_status
from tests.conftest import login_as


def test_navigation_responsiveness_and_workflow_links(client):
    login_as(client, "admin@hospital.local", "Admin@123")
    admin_dash = client.get("/admin/dashboard")
    admin_html = admin_dash.get_data(as_text=True)
    assert admin_dash.status_code == 200
    assert 'class="active"' in admin_html
    assert "nav-toggle" in admin_html
    assert "Operational &amp; Risk Distribution Charts" not in admin_html

    users_page = client.get("/admin/users?role=patient")
    assert users_page.status_code == 200
    assert "/admin/documents?patient_id=" in users_page.get_data(as_text=True)
    client.post("/logout")

    login_as(client, "priya.sharma@hospital.local", "Doctor@123")
    doc_dash = client.get("/doctor/dashboard")
    doc_html = doc_dash.get_data(as_text=True)
    assert doc_dash.status_code == 200
    assert 'class="active"' in doc_html
    assert "Workload Breakdown" not in doc_html
    assert 'data-table-filter="doctor-patient-tbody"' in doc_html

    # Doctor viewing patient chart sees already-recorded appointments marked disabled
    chart_html = client.get("/doctor/patients/1").get_data(as_text=True)
    assert "Recorded" in chart_html

    # Doctor viewing record summary gets "Back to Patient Chart" link
    summary_html = client.get("/documents/records/1/summary").get_data(as_text=True)
    assert "Back to Patient Chart" in summary_html
    assert "/doctor/patients/1" in summary_html
    client.post("/logout")

    # Patient navigation active link
    login_as(client, "patient1@hospital.local", "Patient@123")
    pat_dash = client.get("/patient/dashboard")
    assert pat_dash.status_code == 200
    assert 'class="active"' in pat_dash.get_data(as_text=True)

    # Responsive CSS media queries present
    css_res = client.get("/static/css/style.css")
    css_text = css_res.get_data(as_text=True)
    assert "@media (max-width: 768px)" in css_text
    assert "@media (max-width: 520px)" in css_text
    assert ".chart-bars" not in css_text


def test_admin_user_creation_validation_self_toggle_and_ml_retrain(client, app):
    login_as(client, "admin@hospital.local", "Admin@123")

    # Create a new Doctor via Admin UI
    create_doc = client.post(
        "/admin/users",
        data={
            "role": "doctor",
            "full_name": "Dr. Kavita Rao",
            "email": "kavita.rao@hospital.local",
            "password": "DoctorPass99",
            "department": "Orthopedics",
            "specialization": "Joint Replacement",
            "license_number": "MED-ORT-9901",
            "consultation_fee": "130",
        },
        follow_redirects=False,
    )
    assert create_doc.status_code == 302
    with app.app_context():
        created = User.query.filter_by(email="kavita.rao@hospital.local").first()
        assert created is not None
        assert created.role == "doctor"
        assert created.doctor_profile.department == "Orthopedics"

    # Admin cannot deactivate themselves
    with app.app_context():
        admin_id = User.query.filter_by(email="admin@hospital.local").first().id
    self_toggle = client.post(f"/admin/users/{admin_id}/toggle", follow_redirects=False)
    assert self_toggle.status_code == 302
    with app.app_context():
        assert db.session.get(User, admin_id).is_active is True

    # Retrain ML model endpoint
    retrain = client.post("/admin/ml/retrain", follow_redirects=False)
    assert retrain.status_code == 302


def test_cross_doctor_appointment_update_forbidden_and_bad_uploads(client, app):
    login_as(client, "arjun.mehta@hospital.local", "Doctor@123")

    # Find an appointment assigned to Dr. Priya Sharma (doctor_id=1)
    with app.app_context():
        priya_appt = Appointment.query.filter_by(doctor_id=1).first()
        assert priya_appt is not None
        appt_id = priya_appt.id

    res = client.post(
        f"/doctor/appointments/{appt_id}/status",
        data={"status": "Completed"},
    )
    assert res.status_code == 403
    client.post("/logout")

    # Authorized doctor updates status + notes and cannot duplicate-link same appointment to two records
    login_as(client, "priya.sharma@hospital.local", "Doctor@123")
    upd_res = client.post(
        f"/doctor/appointments/{appt_id}/status",
        data={"status": "Completed", "notes": "Vitals stable on review"},
        follow_redirects=False,
    )
    assert upd_res.status_code == 302
    with app.app_context():
        assert db.session.get(Appointment, appt_id).notes == "Vitals stable on review"

    # Attempt duplicate record link to appointment #1 (which already has MedicalRecord #1)
    dup_rec = client.post(
        "/doctor/patients/1/records",
        data={
            "appointment_id": "1",
            "diagnosis": "Duplicate attempt",
            "prescription": "None",
        },
        follow_redirects=False,
    )
    assert dup_rec.status_code == 302
    with app.app_context():
        from app.models import MedicalRecord
        assert MedicalRecord.query.filter_by(diagnosis="Duplicate attempt").first() is None

    # Unsupported file extension (.exe) & empty file rejected cleanly
    bad_ext = client.post(
        "/documents/upload",
        data={
            "patient_id": "1",
            "doc_type": "Other",
            "file": (io.BytesIO(b"MZ"), "malware.exe"),
        },
        content_type="multipart/form-data",
        follow_redirects=False,
    )
    assert bad_ext.status_code == 302
    with app.app_context():
        assert Document.query.filter_by(file_name="malware.exe").first() is None

    empty_file = client.post(
        "/documents/upload",
        data={
            "patient_id": "1",
            "doc_type": "Other",
            "file": (io.BytesIO(b""), "empty.txt"),
        },
        content_type="multipart/form-data",
        follow_redirects=False,
    )
    assert empty_file.status_code == 302
    with app.app_context():
        assert Document.query.filter_by(file_name="empty.txt").first() is None


def test_mocked_google_drive_oauth_upload_download_delete_and_fallback(client, app):
    login_as(client, "admin@hospital.local", "Admin@123")

    # 1. Mocked OAuth flow callback + disconnect
    with app.app_context():
        secret_path = Path(app.config["GOOGLE_CLIENT_SECRET_FILE"])
        secret_path.parent.mkdir(parents=True, exist_ok=True)
        secret_path.write_text('{"web":{"client_id":"mock","client_secret":"mock"}}', encoding="utf-8")

    fake_creds = MagicMock()
    fake_creds.valid = True
    fake_creds.to_json.return_value = '{"token":"mock-access-token"}'

    fake_flow = MagicMock()
    fake_flow.authorization_url.return_value = ("https://accounts.google.com/o/oauth2/auth", "mock-state")
    fake_flow.credentials = fake_creds

    with patch("app.blueprints.admin.create_oauth_flow", return_value=fake_flow):
        auth_res = client.get("/admin/drive/authorize", follow_redirects=False)
        assert auth_res.status_code == 302
        assert "accounts.google.com" in auth_res.location

        cb_res = client.get("/admin/drive/callback?state=mock-state&code=mock-code", follow_redirects=False)
        assert cb_res.status_code == 302

    with app.app_context():
        with patch("app.services.drive_service.load_drive_credentials", return_value=fake_creds):
            assert get_drive_status()["connected"] is True

    # 2. Mocked Drive upload -> download -> delete
    mock_service = MagicMock()
    mock_service.files.return_value.list.return_value.execute.return_value = {"files": [{"id": "folder-123"}]}
    mock_service.files.return_value.create.return_value.execute.return_value = {
        "id": "drive-file-999",
        "webViewLink": "https://drive.google.com/file/d/drive-file-999/view",
    }
    mock_service.files.return_value.get_media.return_value = MagicMock()

    def fake_downloader(buffer, _request):
        buffer.write(b"Mocked Drive PDF bytes")
        dl = MagicMock()
        dl.next_chunk.return_value = (None, True)
        return dl

    with patch("app.services.drive_service.load_drive_credentials", return_value=fake_creds), \
         patch("app.services.drive_service.build", return_value=mock_service), \
         patch("app.services.drive_service.MediaIoBaseDownload", side_effect=fake_downloader):
        up_res = client.post(
            "/documents/upload",
            data={
                "patient_id": "1",
                "doc_type": "Discharge Summary",
                "file": (io.BytesIO(b"Mocked Drive PDF bytes"), "discharge.pdf"),
            },
            content_type="multipart/form-data",
            follow_redirects=False,
        )
        assert up_res.status_code == 302

        with app.app_context():
            doc = Document.query.filter_by(file_name="discharge.pdf").first()
            assert doc is not None
            assert doc.storage_backend == "google_drive"
            assert doc.drive_file_id == "drive-file-999"
            doc_id = doc.id

        dl_res = client.get(f"/documents/{doc_id}/download")
        assert dl_res.status_code == 200
        assert b"Mocked Drive PDF bytes" in dl_res.data

        del_res = client.post(f"/documents/{doc_id}/delete", follow_redirects=False)
        assert del_res.status_code == 302
        mock_service.files.return_value.delete.assert_called_once_with(fileId="drive-file-999")

    # 3. Simulated Drive API failure falls back to local storage safely
    failing_service = MagicMock()
    failing_service.files.return_value.list.side_effect = RuntimeError("Drive API unreachable")
    with patch("app.services.drive_service.load_drive_credentials", return_value=fake_creds), \
         patch("app.services.drive_service.build", return_value=failing_service):
        fb_res = client.post(
            "/documents/upload",
            data={
                "patient_id": "1",
                "doc_type": "Lab Report",
                "file": (io.BytesIO(b"Fallback payload"), "fallback.txt"),
            },
            content_type="multipart/form-data",
            follow_redirects=False,
        )
        assert fb_res.status_code == 302
        with app.app_context():
            fb_doc = Document.query.filter_by(file_name="fallback.txt").first()
            assert fb_doc is not None
            assert fb_doc.storage_backend == "local"

    # 4. Disconnect Drive clears token.json
    disc = client.post("/admin/drive/disconnect", follow_redirects=False)
    assert disc.status_code == 302
    with app.app_context():
        assert get_drive_status()["connected"] is False
