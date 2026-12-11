"""SQLAlchemy ORM models for the Hospital Management & Patient Analytics System."""

from datetime import date, datetime, timezone
from werkzeug.security import check_password_hash, generate_password_hash

from app.db import db


def utc_now() -> datetime:
    """Return current UTC timestamp (naive-compatible for SQLite storage)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class User(db.Model):
    """Core user account with role-based access control (admin, doctor, patient)."""

    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    full_name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(150), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(256), nullable=False)
    role = db.Column(db.String(20), nullable=False, index=True)  # admin | doctor | patient
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime, default=utc_now, nullable=False)

    patient_profile = db.relationship(
        "Patient", back_populates="user", uselist=False, cascade="all, delete-orphan"
    )
    doctor_profile = db.relationship(
        "Doctor", back_populates="user", uselist=False, cascade="all, delete-orphan"
    )

    def set_password(self, raw_password: str) -> None:
        """Hash and store a user's password securely."""
        self.password_hash = generate_password_hash(raw_password)

    def check_password(self, raw_password: str) -> bool:
        """Verify a candidate password against the stored hash."""
        return check_password_hash(self.password_hash, raw_password)

    def __repr__(self) -> str:
        return f"<User id={self.id} email={self.email!r} role={self.role!r}>"


class Patient(db.Model):
    """Patient demographic and baseline clinical profile."""

    __tablename__ = "patients"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), unique=True, nullable=False)
    date_of_birth = db.Column(db.Date, nullable=True)
    gender = db.Column(db.String(20), nullable=False, default="Other")
    blood_group = db.Column(db.String(10), nullable=True)
    phone = db.Column(db.String(30), nullable=True)
    address = db.Column(db.String(250), nullable=True)
    emergency_contact = db.Column(db.String(120), nullable=True)
    chronic_conditions_count = db.Column(db.Integer, default=0, nullable=False)
    created_at = db.Column(db.DateTime, default=utc_now, nullable=False)

    user = db.relationship("User", back_populates="patient_profile")
    appointments = db.relationship(
        "Appointment", back_populates="patient", cascade="all, delete-orphan"
    )
    medical_records = db.relationship(
        "MedicalRecord", back_populates="patient", cascade="all, delete-orphan"
    )
    readmission_predictions = db.relationship(
        "ReadmissionPrediction", back_populates="patient", cascade="all, delete-orphan"
    )
    documents = db.relationship(
        "Document", back_populates="patient", cascade="all, delete-orphan"
    )

    @property
    def age(self) -> int:
        """Compute patient age in years from date_of_birth (defaults to 35 if unset)."""
        if not self.date_of_birth:
            return 35
        today = date.today()
        years = today.year - self.date_of_birth.year
        if (today.month, today.day) < (self.date_of_birth.month, self.date_of_birth.day):
            years -= 1
        return max(0, years)

    def __repr__(self) -> str:
        return f"<Patient id={self.id} user_id={self.user_id}>"


class Doctor(db.Model):
    """Doctor department, specialization, and scheduling profile."""

    __tablename__ = "doctors"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), unique=True, nullable=False)
    department = db.Column(db.String(80), nullable=False, index=True)
    specialization = db.Column(db.String(120), nullable=False)
    license_number = db.Column(db.String(60), unique=True, nullable=False)
    phone = db.Column(db.String(30), nullable=True)
    consultation_fee = db.Column(db.Float, default=50.0, nullable=False)
    created_at = db.Column(db.DateTime, default=utc_now, nullable=False)

    user = db.relationship("User", back_populates="doctor_profile")
    appointments = db.relationship(
        "Appointment", back_populates="doctor", cascade="all, delete-orphan"
    )
    medical_records = db.relationship(
        "MedicalRecord", back_populates="doctor", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return f"<Doctor id={self.id} dept={self.department!r}>"


class Appointment(db.Model):
    """Patient-Doctor appointment booking and status tracking."""

    __tablename__ = "appointments"

    id = db.Column(db.Integer, primary_key=True)
    patient_id = db.Column(db.Integer, db.ForeignKey("patients.id"), nullable=False, index=True)
    doctor_id = db.Column(db.Integer, db.ForeignKey("doctors.id"), nullable=False, index=True)
    appointment_date = db.Column(db.DateTime, nullable=False, index=True)
    reason = db.Column(db.String(250), nullable=False)
    status = db.Column(db.String(30), default="Scheduled", nullable=False, index=True)
    notes = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=utc_now, nullable=False)

    patient = db.relationship("Patient", back_populates="appointments")
    doctor = db.relationship("Doctor", back_populates="appointments")
    medical_record = db.relationship(
        "MedicalRecord", back_populates="appointment", uselist=False
    )

    def __repr__(self) -> str:
        return f"<Appointment id={self.id} status={self.status!r}>"


class MedicalRecord(db.Model):
    """Clinical encounter record used for patient care and analytics/ML features."""

    __tablename__ = "medical_records"

    id = db.Column(db.Integer, primary_key=True)
    appointment_id = db.Column(db.Integer, db.ForeignKey("appointments.id"), nullable=True)
    patient_id = db.Column(db.Integer, db.ForeignKey("patients.id"), nullable=False, index=True)
    doctor_id = db.Column(db.Integer, db.ForeignKey("doctors.id"), nullable=False, index=True)
    diagnosis = db.Column(db.String(200), nullable=False)
    prescription = db.Column(db.Text, nullable=False)
    treatment_notes = db.Column(db.Text, nullable=True)
    length_of_stay_days = db.Column(db.Integer, default=1, nullable=False)
    num_lab_procedures = db.Column(db.Integer, default=2, nullable=False)
    num_medications = db.Column(db.Integer, default=3, nullable=False)
    prior_inpatient_visits = db.Column(db.Integer, default=0, nullable=False)
    discharge_disposition = db.Column(db.String(50), default="Home", nullable=False)
    visit_date = db.Column(db.DateTime, default=utc_now, nullable=False, index=True)
    created_at = db.Column(db.DateTime, default=utc_now, nullable=False)

    appointment = db.relationship("Appointment", back_populates="medical_record")
    patient = db.relationship("Patient", back_populates="medical_records")
    doctor = db.relationship("Doctor", back_populates="medical_records")
    predictions = db.relationship(
        "ReadmissionPrediction", back_populates="medical_record"
    )

    def __repr__(self) -> str:
        return f"<MedicalRecord id={self.id} patient_id={self.patient_id}>"


class ReadmissionPrediction(db.Model):
    """Stored 30-day readmission risk prediction for auditability and Power BI reporting."""

    __tablename__ = "readmission_predictions"

    id = db.Column(db.Integer, primary_key=True)
    patient_id = db.Column(db.Integer, db.ForeignKey("patients.id"), nullable=False, index=True)
    medical_record_id = db.Column(
        db.Integer, db.ForeignKey("medical_records.id"), nullable=True
    )
    predicted_by_user_id = db.Column(
        db.Integer, db.ForeignKey("users.id"), nullable=False
    )
    age_at_prediction = db.Column(db.Integer, nullable=False)
    length_of_stay_days = db.Column(db.Integer, nullable=False)
    num_lab_procedures = db.Column(db.Integer, nullable=False)
    num_medications = db.Column(db.Integer, nullable=False)
    prior_inpatient_visits = db.Column(db.Integer, nullable=False)
    chronic_conditions_count = db.Column(db.Integer, nullable=False)
    department = db.Column(db.String(80), nullable=False)
    discharge_disposition = db.Column(db.String(50), nullable=False)
    risk_probability = db.Column(db.Float, nullable=False)
    risk_level = db.Column(db.String(20), nullable=False, index=True)  # Low | Medium | High
    model_version = db.Column(db.String(40), nullable=False)
    top_factors_json = db.Column(db.Text, nullable=True)
    predicted_at = db.Column(db.DateTime, default=utc_now, nullable=False, index=True)

    patient = db.relationship("Patient", back_populates="readmission_predictions")
    medical_record = db.relationship("MedicalRecord", back_populates="predictions")
    predicted_by = db.relationship("User")

    def __repr__(self) -> str:
        return f"<ReadmissionPrediction id={self.id} risk={self.risk_level!r}>"


class Document(db.Model):
    """Metadata for hospital documents stored on Google Drive or local fallback storage."""

    __tablename__ = "documents"

    id = db.Column(db.Integer, primary_key=True)
    patient_id = db.Column(db.Integer, db.ForeignKey("patients.id"), nullable=False, index=True)
    uploaded_by_user_id = db.Column(
        db.Integer, db.ForeignKey("users.id"), nullable=False
    )
    doc_type = db.Column(db.String(50), nullable=False)
    file_name = db.Column(db.String(255), nullable=False)
    stored_filename = db.Column(db.String(255), nullable=False)
    mime_type = db.Column(db.String(120), nullable=False)
    storage_backend = db.Column(
        db.String(30), nullable=False, default="local"
    )  # google_drive | local
    drive_file_id = db.Column(db.String(150), nullable=True)
    drive_web_link = db.Column(db.String(500), nullable=True)
    local_path = db.Column(db.String(500), nullable=True)
    notes = db.Column(db.String(255), nullable=True)
    uploaded_at = db.Column(db.DateTime, default=utc_now, nullable=False, index=True)

    patient = db.relationship("Patient", back_populates="documents")
    uploaded_by = db.relationship("User")

    def __repr__(self) -> str:
        return f"<Document id={self.id} file={self.file_name!r} backend={self.storage_backend!r}>"
