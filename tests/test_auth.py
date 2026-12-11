"""Tests for authentication, patient self-registration, and role-based access control."""

from app.models import User
from tests.conftest import login_as


def test_unauthenticated_redirect(client):
    res = client.get("/admin/dashboard")
    assert res.status_code == 302
    assert "/login" in res.location


def test_role_login_redirects(client):
    res_admin = login_as(client, "admin@hospital.local", "Admin@123")
    assert res_admin.status_code == 302
    assert "/admin/dashboard" in res_admin.location
    client.post("/logout")

    res_doc = login_as(client, "priya.sharma@hospital.local", "Doctor@123")
    assert res_doc.status_code == 302
    assert "/doctor/dashboard" in res_doc.location
    client.post("/logout")

    res_pat = login_as(client, "patient1@hospital.local", "Patient@123")
    assert res_pat.status_code == 302
    assert "/patient/dashboard" in res_pat.location


def test_rbac_blocks_cross_role_access(client):
    login_as(client, "patient1@hospital.local", "Patient@123")
    assert client.get("/admin/dashboard").status_code == 403
    assert client.get("/doctor/dashboard").status_code == 403
    assert client.get("/patient/dashboard").status_code == 200


def test_patient_self_registration_creates_patient_only(client, app):
    res = client.post(
        "/register",
        data={
            "full_name": "New Demo Patient",
            "email": "newpatient@hospital.local",
            "password": "Password123",
            "confirm_password": "Password123",
            "date_of_birth": "1990-05-15",
            "gender": "Female",
            "blood_group": "B+",
            "phone": "555-8888",
        },
        follow_redirects=False,
    )
    assert res.status_code == 302
    with app.app_context():
        user = User.query.filter_by(email="newpatient@hospital.local").first()
        assert user is not None
        assert user.role == "patient"
        assert user.patient_profile is not None
        assert user.check_password("Password123")
