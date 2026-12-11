"""Google Drive OAuth 2.0 integration with automatic local storage fallback."""

import io
import uuid
from pathlib import Path

from flask import current_app
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import Flow
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseDownload, MediaIoBaseUpload
from werkzeug.utils import secure_filename

DRIVE_SCOPES = ["https://www.googleapis.com/auth/drive.file"]


def _get_credentials_paths() -> tuple[Path, Path]:
    client_secret = Path(current_app.config["GOOGLE_CLIENT_SECRET_FILE"])
    token_file = Path(current_app.config["GOOGLE_TOKEN_FILE"])
    return client_secret, token_file


def get_drive_status() -> dict:
    """Return safe status metadata for Google Drive OAuth without exposing secrets."""
    client_secret, token_file = _get_credentials_paths()
    has_client_secret = client_secret.exists()
    has_token = token_file.exists()

    connected = False
    if has_client_secret and has_token:
        creds = load_drive_credentials()
        connected = creds is not None and creds.valid

    return {
        "has_client_secret": has_client_secret,
        "has_token": has_token,
        "connected": connected,
        "mode": "google_drive" if connected else "local_fallback",
    }


def load_drive_credentials() -> Credentials | None:
    """Load cached OAuth credentials and refresh if expired."""
    _, token_file = _get_credentials_paths()
    if not token_file.exists():
        return None

    try:
        creds = Credentials.from_authorized_user_file(str(token_file), DRIVE_SCOPES)
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
            token_file.parent.mkdir(parents=True, exist_ok=True)
            token_file.write_text(creds.to_json(), encoding="utf-8")
        if creds and creds.valid:
            return creds
    except Exception:
        return None
    return None


def create_oauth_flow(redirect_uri: str, state: str | None = None) -> Flow:
    """Create a Google OAuth 2.0 web flow from client_secret.json."""
    client_secret, _ = _get_credentials_paths()
    if not client_secret.exists():
        raise FileNotFoundError(
            "Google OAuth client_secret.json not found. Using local storage fallback."
        )
    return Flow.from_client_secrets_file(
        str(client_secret),
        scopes=DRIVE_SCOPES,
        state=state,
        redirect_uri=redirect_uri,
    )


def save_oauth_credentials(creds: Credentials) -> None:
    """Persist OAuth credentials securely to token.json."""
    _, token_file = _get_credentials_paths()
    token_file.parent.mkdir(parents=True, exist_ok=True)
    token_file.write_text(creds.to_json(), encoding="utf-8")


def disconnect_drive() -> bool:
    """Remove cached OAuth token.json to revert to local fallback storage."""
    _, token_file = _get_credentials_paths()
    if token_file.exists():
        token_file.unlink()
        return True
    return False


def _get_or_create_folder(service, folder_name: str, parent_id: str | None = None) -> str:
    """Find or create a folder in Google Drive and return its folder ID."""
    safe_name = folder_name.replace("'", "\\'")
    query = (
        f"name = '{safe_name}' and "
        "mimeType = 'application/vnd.google-apps.folder' and trashed = false"
    )
    if parent_id:
        query += f" and '{parent_id}' in parents"

    results = (
        service.files()
        .list(q=query, spaces="drive", fields="files(id, name)", pageSize=1)
        .execute()
    )
    files = results.get("files", [])
    if files:
        return files[0]["id"]

    metadata = {
        "name": folder_name,
        "mimeType": "application/vnd.google-apps.folder",
    }
    if parent_id:
        metadata["parents"] = [parent_id]

    created = service.files().create(body=metadata, fields="id").execute()
    return created["id"]


def upload_document(
    file_bytes: bytes,
    original_filename: str,
    mime_type: str,
    patient_id: int,
) -> dict:
    """Upload a document to Google Drive if authorized, otherwise store locally."""
    clean_name = secure_filename(original_filename) or "document.bin"
    stored_filename = f"{uuid.uuid4().hex[:10]}_{clean_name}"
    safe_mime = mime_type or "application/octet-stream"

    creds = load_drive_credentials()
    fallback_reason = None
    if creds is not None:
        try:
            service = build("drive", "v3", credentials=creds, cache_discovery=False)
            root_folder_name = current_app.config.get(
                "GOOGLE_DRIVE_FOLDER_NAME", "Hospital_Management_Documents"
            )
            root_id = _get_or_create_folder(service, root_folder_name)
            patient_folder_id = _get_or_create_folder(
                service, f"Patient_{patient_id}", parent_id=root_id
            )

            media = MediaIoBaseUpload(
                io.BytesIO(file_bytes), mimetype=safe_mime, resumable=False
            )
            file_metadata = {
                "name": stored_filename,
                "parents": [patient_folder_id],
            }
            uploaded = (
                service.files()
                .create(
                    body=file_metadata,
                    media_body=media,
                    fields="id, webViewLink",
                )
                .execute()
            )
            return {
                "storage_backend": "google_drive",
                "stored_filename": stored_filename,
                "drive_file_id": uploaded.get("id"),
                "drive_web_link": uploaded.get("webViewLink"),
                "local_path": None,
                "fallback_reason": None,
            }
        except Exception as exc:
            current_app.logger.warning(
                "Google Drive upload failed; falling back to local storage: %s", exc
            )
            fallback_reason = "Google Drive upload failed; file was saved to local storage fallback."

    # Local storage fallback
    base_local = Path(current_app.config["LOCAL_STORAGE_DIR"]).resolve()
    patient_dir = (base_local / f"patient_{patient_id}").resolve()
    patient_dir.mkdir(parents=True, exist_ok=True)
    target_path = (patient_dir / stored_filename).resolve()
    if not str(target_path).startswith(str(base_local)):
        raise ValueError("Invalid local document storage path.")

    target_path.write_bytes(file_bytes)
    return {
        "storage_backend": "local",
        "stored_filename": stored_filename,
        "drive_file_id": None,
        "drive_web_link": None,
        "local_path": str(target_path),
        "fallback_reason": fallback_reason,
    }


def fetch_document_bytes(doc) -> tuple[bytes, str, str]:
    """Retrieve document bytes from Google Drive or local fallback storage."""
    if doc.storage_backend == "google_drive" and doc.drive_file_id:
        creds = load_drive_credentials()
        if creds is None:
            raise RuntimeError("Google Drive credentials are not active.")
        service = build("drive", "v3", credentials=creds, cache_discovery=False)
        request = service.files().get_media(fileId=doc.drive_file_id)
        buffer = io.BytesIO()
        downloader = MediaIoBaseDownload(buffer, request)
        done = False
        while not done:
            _, done = downloader.next_chunk()
        return buffer.getvalue(), doc.file_name, doc.mime_type

    if not doc.local_path:
        raise FileNotFoundError("Document file path is missing.")

    base_local = Path(current_app.config["LOCAL_STORAGE_DIR"]).resolve()
    resolved = Path(doc.local_path).resolve()
    if not str(resolved).startswith(str(base_local)) or not resolved.exists():
        raise FileNotFoundError("Local document file not found.")

    return resolved.read_bytes(), doc.file_name, doc.mime_type


def delete_stored_document(doc) -> None:
    """Delete a stored document from Google Drive or local fallback storage."""
    if doc.storage_backend == "google_drive" and doc.drive_file_id:
        creds = load_drive_credentials()
        if creds is not None:
            try:
                service = build("drive", "v3", credentials=creds, cache_discovery=False)
                service.files().delete(fileId=doc.drive_file_id).execute()
            except Exception as exc:
                current_app.logger.warning(
                    "Could not delete Google Drive file %s: %s", doc.drive_file_id, exc
                )
        return

    if doc.local_path:
        base_local = Path(current_app.config["LOCAL_STORAGE_DIR"]).resolve()
        resolved = Path(doc.local_path).resolve()
        if str(resolved).startswith(str(base_local)) and resolved.exists():
            resolved.unlink()
