# MedPulse — Hospital Management & Patient Analytics System

An academic demonstration project built with **Python Flask**, **Flask-SQLAlchemy (SQLite)**, **Pandas**, **Scikit-learn**, **Power BI–compatible CSV exports**, and **Google Drive API (OAuth 2.0 with local fallback)**.

> **Academic Disclaimer:** This software is strictly for educational and demonstration purposes. All patient records and machine learning training datasets are synthetic. It is **not** a certified medical device and must **not** be used for clinical diagnosis or treatment decisions.

---

## Features by Role

- **Admin (`/admin/dashboard`)**
  - Create Doctor and Admin accounts, activate/deactivate users.
  - View Pandas-aggregated operational KPIs and department encounter summaries.
  - Monitor and retrain the Scikit-learn 30-day readmission risk model.
  - Generate and download Power BI–ready star-schema CSV exports.
  - Connect a personal Google Drive account via OAuth 2.0 (or operate with automatic local fallback storage).
- **Doctor (`/doctor/dashboard`)**
  - View assigned appointments and update statuses (`Scheduled`, `Completed`, `Cancelled`).
  - Inspect patient charts, add clinical visit records, and upload documents.
  - Run 30-day readmission risk predictions (form or live AJAX preview) and save snapshots to patient records.
- **Patient (`/patient/dashboard`)**
  - Self-register as a patient, update personal contact details.
  - Book and cancel appointments with active doctors by department.
  - View personal medical records, prescriptions, latest risk summary, and upload/download personal documents.

---

## Quick Start (Windows PowerShell)

### 1. Create & Activate Virtual Environment
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 2. Configure Environment Variables
Copy `.env.example` to `.env` and set a strong `SECRET_KEY`:
```powershell
Copy-Item .env.example .env
```

### 3. Train the Synthetic Readmission ML Model (Optional — auto-trains on first run)
```powershell
python -m ml.train_model
```
This generates `ml/data/synthetic_readmission_data.csv` and saves `ml/artifacts/readmission_model.joblib` + `ml/artifacts/metrics.json`.

### 4. Run the Application
```powershell
python run.py
```
On first startup, `run.py` creates `instance/hospital.db`, seeds demo users/appointments/records, loads the ML model, and starts the server at `http://127.0.0.1:5000`.

---

## Demo Accounts (Seeded for Academic Testing)

| Role | Email | Password |
| :--- | :--- | :--- |
| **Admin** | `admin@hospital.local` | `Admin@123` |
| **Doctor (Cardiology)** | `priya.sharma@hospital.local` | `Doctor@123` |
| **Doctor (General Medicine)** | `arjun.mehta@hospital.local` | `Doctor@123` |
| **Doctor (Endocrinology)** | `elena.rostova@hospital.local` | `Doctor@123` |
| **Doctor (Pulmonology)** | `marcus.vance@hospital.local` | `Doctor@123` |
| **Patient** | `patient1@hospital.local` (through `patient6`) | `Patient@123` |

---

## Google Drive OAuth 2.0 Setup (Optional)

If Google Drive credentials are **not** configured, the system automatically uses **local fallback storage** under `instance/local_documents/` so all upload/download workflows continue working offline.

To enable personal Google Drive uploads:
1. Open [Google Cloud Console](https://console.cloud.google.com/), create a project, and enable the **Google Drive API**.
2. Configure the **OAuth consent screen** (External, Testing mode) and add your Gmail address as a Test User.
3. Create **Credentials → OAuth client ID → Web application** with Authorized redirect URI:
   `http://127.0.0.1:5000/admin/drive/callback`
4. Download the JSON file and save it as `credentials/client_secret.json` (git-ignored).
5. Log in as **Admin**, open the dashboard, and click **Connect Google Drive** to complete OAuth 2.0 authorization (`credentials/token.json` will be saved automatically).

---

## Power BI Integration

1. Log in as **Admin** and open **Power BI Exports** (`/admin/exports`).
2. Click **Generate / Refresh All CSVs**.
3. Six UTF-8 BOM CSV files are written to `exports/`:
   - `patients_dim.csv`
   - `doctors_dim.csv`
   - `appointments_fact.csv`
   - `visits_fact.csv`
   - `readmission_predictions_fact.csv`
   - `department_kpis_summary.csv`
4. In **Power BI Desktop**, use **Get Data → Text/CSV** (or **Folder**) on `exports/` and link `patient_id` / `doctor_id` in Model View.

---

## Running Automated Tests

```powershell
pytest -v
```
