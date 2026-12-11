"""Application configuration loaded from environment variables."""

import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


class Config:
    """Base configuration for the Hospital Management & Analytics System."""

    SECRET_KEY = os.getenv("SECRET_KEY", "dev-only-insecure-change-me-in-env")
    INSTANCE_DIR = BASE_DIR / "instance"
    EXPORTS_DIR = BASE_DIR / "exports"
    CREDENTIALS_DIR = BASE_DIR / "credentials"
    LOCAL_STORAGE_DIR = INSTANCE_DIR / "local_documents"
    ML_ARTIFACTS_DIR = BASE_DIR / "ml" / "artifacts"
    ML_DATA_DIR = BASE_DIR / "ml" / "data"

    SQLALCHEMY_DATABASE_URI = os.getenv(
        "DATABASE_URL",
        f"sqlite:///{(INSTANCE_DIR / 'hospital.db').as_posix()}",
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # Upload limits (10 MB max per hospital document)
    MAX_CONTENT_LENGTH = 10 * 1024 * 1024
    ALLOWED_EXTENSIONS = {"pdf", "png", "jpg", "jpeg", "txt", "csv", "docx"}

    # Google Drive OAuth 2.0 configuration
    GOOGLE_CLIENT_SECRET_FILE = BASE_DIR / os.getenv(
        "GOOGLE_CLIENT_SECRET_FILE", "credentials/client_secret.json"
    )
    GOOGLE_TOKEN_FILE = BASE_DIR / os.getenv(
        "GOOGLE_TOKEN_FILE", "credentials/token.json"
    )
    GOOGLE_DRIVE_FOLDER_NAME = os.getenv(
        "GOOGLE_DRIVE_FOLDER_NAME", "Hospital_Management_Documents"
    )

    # Cookie security defaults (overridden appropriately in production/testing)
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"


class TestConfig(Config):
    """Testing configuration using isolated in-memory SQLite."""

    TESTING = True
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    WTF_CSRF_ENABLED = False
