"""Shared pytest fixtures for isolated Flask, SQLite, export, and storage testing."""

import pytest

from app import create_app
from app.config import TestConfig
from app.db import db
from database.seed import seed_database


@pytest.fixture()
def app(tmp_path):
    """Create a fresh Flask test application with isolated temporary directories."""

    class IsolatedTestConfig(TestConfig):
        INSTANCE_DIR = tmp_path / "instance"
        EXPORTS_DIR = tmp_path / "exports"
        CREDENTIALS_DIR = tmp_path / "credentials"
        LOCAL_STORAGE_DIR = tmp_path / "local_documents"
        GOOGLE_CLIENT_SECRET_FILE = tmp_path / "credentials" / "client_secret.json"
        GOOGLE_TOKEN_FILE = tmp_path / "credentials" / "token.json"

    application = create_app(IsolatedTestConfig)
    with application.app_context():
        seed_database()
        yield application
        db.session.remove()
        db.drop_all()


@pytest.fixture()
def client(app):
    """Return a Flask test client."""
    return app.test_client()


def login_as(client, email: str, password: str):
    """Helper to authenticate a test client."""
    return client.post(
        "/login",
        data={"email": email, "password": password},
        follow_redirects=False,
    )
