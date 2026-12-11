"""Idempotent seed script for demo Admin, Doctors, Patients, Appointments, and Records."""

from datetime import date, datetime, timedelta

from app.db import db
from app.models import (
    Appointment,
    Doctor,
    MedicalRecord,
    Patient,
    ReadmissionPrediction,
    User,
)


def seed_database() -> bool:
    """Populate initial demo data if the database has no users yet.

    Returns True if seeding was performed, False if data already existed.
    """
    if User.query.first() is not None:
        return False

    # 1. Admin user
    admin = User(
        full_name="System Administrator",
        email="admin@hospital.local",
        role="admin",
        is_active=True,
    )
    admin.set_password("Admin@123")
    db.session.add(admin)

    # 2. Doctors
    doctor_specs = [
        ("Dr. Priya Sharma", "priya.sharma@hospital.local", "Cardiology", "Interventional Cardiology", "MED-CAR-1001", "555-0101", 120.0),
        ("Dr. Arjun Mehta", "arjun.mehta@hospital.local", "General Medicine", "Internal Medicine", "MED-GEN-1002", "555-0102", 80.0),
        ("Dr. Elena Rostova", "elena.rostova@hospital.local", "Endocrinology", "Diabetes & Metabolism", "MED-END-1003", "555-0103", 100.0),
        ("Dr. Marcus Vance", "marcus.vance@hospital.local", "Pulmonology", "Respiratory Care", "MED-PUL-1004", "555-0104", 110.0),
    ]
    doctors: list[Doctor] = []
    for name, email, dept, spec, lic, phone, fee in doctor_specs:
        user = User(full_name=name, email=email, role="doctor", is_active=True)
        user.set_password("Doctor@123")
        db.session.add(user)
        db.session.flush()
        doc = Doctor(
            user_id=user.id,
            department=dept,
            specialization=spec,
            license_number=lic,
            phone=phone,
            consultation_fee=fee,
        )
        db.session.add(doc)
        doctors.append(doc)

    # 3. Patients (synthetic demo profiles)
    patient_specs = [
        ("Aarav Patel", "patient1@hospital.local", date(1958, 4, 12), "Male", "O+", "555-0201", "101 Oak Ave", "Meera Patel (555-0901)", 3),
        ("Sophia Chen", "patient2@hospital.local", date(1987, 9, 23), "Female", "A+", "555-0202", "204 Pine St", "David Chen (555-0902)", 1),
        ("Robert Johnson", "patient3@hospital.local", date(1951, 11, 5), "Male", "B+", "555-0203", "309 Maple Rd", "Linda Johnson (555-0903)", 4),
        ("Ananya Iyer", "patient4@hospital.local", date(1974, 2, 18), "Female", "AB+", "555-0204", "412 Cedar Ln", "Vikram Iyer (555-0904)", 2),
        ("Daniel Kim", "patient5@hospital.local", date(1995, 7, 30), "Male", "O-", "555-0205", "520 Birch Ct", "Grace Kim (555-0905)", 0),
        ("Maria Garcia", "patient6@hospital.local", date(1963, 12, 14), "Female", "A-", "555-0206", "633 Elm Blvd", "Carlos Garcia (555-0906)", 3),
    ]
    patients: list[Patient] = []
    for name, email, dob, gender, blood, phone, addr, contact, chronic in patient_specs:
        user = User(full_name=name, email=email, role="patient", is_active=True)
        user.set_password("Patient@123")
        db.session.add(user)
        db.session.flush()
        pat = Patient(
            user_id=user.id,
            date_of_birth=dob,
            gender=gender,
            blood_group=blood,
            phone=phone,
            address=addr,
            emergency_contact=contact,
            chronic_conditions_count=chronic,
        )
        db.session.add(pat)
        patients.append(pat)

    db.session.flush()

    # 4. Appointments & Medical Records
    now = datetime.now().replace(minute=0, second=0, microsecond=0)
    sample_encounters = [
        (0, 0, now - timedelta(days=18), "Chest discomfort & hypertension follow-up", "Completed",
         "Hypertensive heart disease", "Lisinopril 10mg daily, Aspirin 81mg", 5, 14, 7, 2, "Home Health"),
        (1, 1, now - timedelta(days=12), "Persistent fever and fatigue", "Completed",
         "Acute viral bronchitis", "Rest, fluids, Acetaminophen 500mg PRN", 1, 4, 2, 0, "Home"),
        (2, 0, now - timedelta(days=9), "Shortness of breath & edema", "Completed",
         "Congestive heart failure exacerbation", "Furosemide 40mg daily, Carvedilol 12.5mg", 8, 22, 11, 3, "Rehab"),
        (3, 2, now - timedelta(days=6), "Elevated fasting blood glucose", "Completed",
         "Type 2 Diabetes Mellitus", "Metformin 500mg BID, dietary counseling", 3, 9, 5, 1, "Home"),
        (4, 1, now - timedelta(days=3), "Annual wellness screening", "Completed",
         "Healthy baseline checkup", "Vitamin D3 supplement", 1, 3, 1, 0, "Home"),
        (5, 3, now - timedelta(days=2), "Chronic cough & wheezing", "Completed",
         "COPD moderate exacerbation", "Tiotropium inhaler, Prednisone taper", 6, 16, 8, 2, "Home Health"),
    ]

    for pat_idx, doc_idx, appt_dt, reason, status, diag, rx, los, labs, meds, prior, disp in sample_encounters:
        appt = Appointment(
            patient_id=patients[pat_idx].id,
            doctor_id=doctors[doc_idx].id,
            appointment_date=appt_dt,
            reason=reason,
            status=status,
            notes="Initial demo encounter.",
        )
        db.session.add(appt)
        db.session.flush()

        rec = MedicalRecord(
            appointment_id=appt.id,
            patient_id=patients[pat_idx].id,
            doctor_id=doctors[doc_idx].id,
            diagnosis=diag,
            prescription=rx,
            treatment_notes="Academic demonstration record only.",
            length_of_stay_days=los,
            num_lab_procedures=labs,
            num_medications=meds,
            prior_inpatient_visits=prior,
            discharge_disposition=disp,
            visit_date=appt_dt,
        )
        db.session.add(rec)
        db.session.flush()

        # Seed a matching readmission prediction snapshot for dashboards/exports
        score = min(0.95, round(0.10 + 0.12 * prior + 0.05 * patients[pat_idx].chronic_conditions_count + 0.03 * los, 4))
        level = "High" if score >= 0.60 else ("Medium" if score >= 0.35 else "Low")
        pred = ReadmissionPrediction(
            patient_id=patients[pat_idx].id,
            medical_record_id=rec.id,
            predicted_by_user_id=doctors[doc_idx].user_id,
            age_at_prediction=patients[pat_idx].age,
            length_of_stay_days=los,
            num_lab_procedures=labs,
            num_medications=meds,
            prior_inpatient_visits=prior,
            chronic_conditions_count=patients[pat_idx].chronic_conditions_count,
            department=doctors[doc_idx].department,
            discharge_disposition=disp,
            risk_probability=score,
            risk_level=level,
            model_version="v1.0-seed",
            top_factors_json='["prior_inpatient_visits", "length_of_stay_days", "chronic_conditions_count"]',
            predicted_at=appt_dt + timedelta(hours=2),
        )
        db.session.add(pred)

    # Upcoming scheduled appointments
    upcoming = [
        (0, 0, now + timedelta(days=2, hours=10), "Blood pressure medication review", "Scheduled"),
        (1, 2, now + timedelta(days=3, hours=11), "Thyroid panel follow-up", "Scheduled"),
        (2, 3, now + timedelta(days=4, hours=14), "Pulmonary function check", "Scheduled"),
        (4, 1, now + timedelta(days=1, hours=9), "Travel vaccination consultation", "Cancelled"),
    ]
    for pat_idx, doc_idx, appt_dt, reason, status in upcoming:
        db.session.add(
            Appointment(
                patient_id=patients[pat_idx].id,
                doctor_id=doctors[doc_idx].id,
                appointment_date=appt_dt,
                reason=reason,
                status=status,
            )
        )

    db.session.commit()
    return True
