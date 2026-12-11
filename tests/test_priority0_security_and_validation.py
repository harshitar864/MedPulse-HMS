"""Tests for Priority 0 security, CSRF, input validation, and error handlers."""

import io
import re

from app import create_app
from app.config import TestConfig
from app.db import db
from database.seed import seed_database
from tests.conftest import login_as


def test_security_headers_and_post_only_logout(client):
    res = client.get("/login")
    assert res.status_code == 200
    assert res.headers.get("X-Content-Type-Options") == "nosniff"
    assert res.headers.get("X-Frame-Options") == "SAMEORIGIN"
    assert res.headers.get("Referrer-Policy") == "strict-origin-when-cross-origin"

    # GET logout must be rejected (POST-only)
    assert client.get("/logout").status_code == 405


def test_csrf_enforced_when_enabled(tmp_path):
    class CsrfTestConfig(TestConfig):
        WTF_CSRF_ENABLED = True
        INSTANCE_DIR = tmp_path / "instance"
        EXPORTS_DIR = tmp_path / "exports"
        CREDENTIALS_DIR = tmp_path / "credentials"
        LOCAL_STORAGE_DIR = tmp_path / "local_documents"

    csrf_app = create_app(CsrfTestConfig)
    with csrf_app.app_context():
        seed_database()

    csrf_client = csrf_app.test_client()
    # POST without CSRF token must fail with 400
    no_token = csrf_client.post(
        "/login",
        data={"email": "admin@hospital.local", "password": "Admin@123"},
    )
    assert no_token.status_code == 400

    # POST with rendered CSRF token must succeed
    login_page = csrf_client.get("/login")
    match = re.search(r'name="csrf_token"\s+value="([^"]+)"', login_page.get_data(as_text=True))
    assert match is not None
    with_token = csrf_client.post(
        "/login",
        data={
            "csrf_token": match.group(1),
            "email": "admin@hospital.local",
            "password": "Admin@123",
        },
        follow_redirects=False,
    )
    assert with_token.status_code == 302
    assert "/admin/dashboard" in with_token.location

    with csrf_app.app_context():
        db.session.remove()
        db.drop_all()


def test_appointment_booking_validation_and_double_booking(client):
    login_as(client, "patient1@hospital.local", "Patient@123")

    # Non-numeric doctor_id -> 400 instead of 500
    bad_doc = client.post(
        "/patient/book",
        data={
            "doctor_id": "not-an-id",
            "appointment_date": "2027-02-10T10:00",
            "reason": "Checkup",
        },
    )
    assert bad_doc.status_code == 400

    # Past appointment date -> 400
    past_date = client.post(
        "/patient/book",
        data={
            "doctor_id": "1",
            "appointment_date": "2020-01-10T10:00",
            "reason": "Old date",
        },
    )
    assert past_date.status_code == 400

    # Valid future booking -> 302
    ok_book = client.post(
        "/patient/book",
        data={
            "doctor_id": "1",
            "appointment_date": "2027-03-10T11:00",
            "reason": "Cardiology consult",
        },
        follow_redirects=False,
    )
    assert ok_book.status_code == 302

    # Double booking same doctor & exact slot -> 409
    dup_book = client.post(
        "/patient/book",
        data={
            "doctor_id": "1",
            "appointment_date": "2027-03-10T11:00",
            "reason": "Duplicate slot",
        },
    )
    assert dup_book.status_code == 409


def test_ml_api_and_document_malformed_inputs(client, app):
    login_as(client, "priya.sharma@hospital.local", "Doctor@123")

    # Non-numeric ML input -> 400 JSON error (no 500)
    bad_ml = client.post(
        "/doctor/api/predict",
        json={"age": "invalid", "department": "Cardiology"},
    )
    assert bad_ml.status_code == 400
    assert "error" in bad_ml.get_json()

    # Unsupported department -> 400 JSON error
    bad_dept = client.post(
        "/doctor/api/predict",
        json={"age": 50, "department": "UnknownDept"},
    )
    assert bad_dept.status_code == 400

    # Invalid patient_id on document upload -> 400 instead of 500
    bad_upload = client.post(
        "/documents/upload",
        data={
            "patient_id": "abc",
            "doc_type": "Lab Report",
            "file": (io.BytesIO(b"hello"), "report.txt"),
        },
        content_type="multipart/form-data",
    )
    assert bad_upload.status_code == 400

    # Oversized upload -> 413 handled cleanly
    app.config["MAX_CONTENT_LENGTH"] = 50
    oversized = client.post(
        "/documents/upload",
        data={
            "patient_id": "1",
            "doc_type": "Lab Report",
            "file": (io.BytesIO(b"x" * 200), "large.txt"),
        },
        content_type="multipart/form-data",
    )
    assert oversized.status_code == 413


def test_admin_drive_oauth_cancel_and_404_json(client):
    login_as(client, "admin@hospital.local", "Admin@123")
    oauth_denied = client.get("/admin/drive/callback?error=access_denied", follow_redirects=False)
    assert oauth_denied.status_code == 302
    assert "/admin/dashboard" in oauth_denied.location

    json_404 = client.get("/api/nonexistent", headers={"Accept": "application/json"})
    assert json_404.status_code == 404
    assert json_404.get_json()["error"] == "Resource not found."
