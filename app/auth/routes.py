"""Authentication routes: login, patient registration, and logout."""

from datetime import datetime
from flask import Blueprint, flash, g, redirect, render_template, request, session, url_for

from app.auth.decorators import login_required
from app.db import db
from app.models import Patient, User

auth_bp = Blueprint("auth", __name__)


def redirect_to_role_dashboard(role: str):
    """Return redirect response to the dashboard matching a user's role."""
    if role == "admin":
        return redirect(url_for("admin.dashboard"))
    if role == "doctor":
        return redirect(url_for("doctor.dashboard"))
    return redirect(url_for("patient.dashboard"))


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    """Authenticate an Admin, Doctor, or Patient using email and password."""
    if g.get("current_user") is not None:
        return redirect_to_role_dashboard(g.current_user.role)

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        user = User.query.filter_by(email=email).first()
        if user is None or not user.check_password(password):
            flash("Invalid email or password.", "danger")
            return render_template("auth/login.html"), 401

        if not user.is_active:
            flash("Your account is deactivated. Please contact the administrator.", "danger")
            return render_template("auth/login.html"), 403

        session.clear()
        session["user_id"] = user.id
        session["role"] = user.role
        flash(f"Welcome back, {user.full_name}.", "success")
        return redirect_to_role_dashboard(user.role)

    return render_template("auth/login.html")


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    """Self-registration endpoint strictly for new Patient accounts."""
    if g.get("current_user") is not None:
        return redirect_to_role_dashboard(g.current_user.role)

    if request.method == "POST":
        full_name = request.form.get("full_name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")
        dob_raw = request.form.get("date_of_birth", "").strip()
        gender = request.form.get("gender", "Other").strip()
        blood_group = request.form.get("blood_group", "").strip()
        phone = request.form.get("phone", "").strip()
        address = request.form.get("address", "").strip()
        emergency_contact = request.form.get("emergency_contact", "").strip()

        form_data = {
            "full_name": full_name,
            "email": email,
            "date_of_birth": dob_raw,
            "gender": gender,
            "blood_group": blood_group,
            "phone": phone,
            "address": address,
            "emergency_contact": emergency_contact,
        }

        if not full_name or not email or not password:
            flash("Full name, email, and password are required.", "danger")
            return render_template("auth/register.html", form_data=form_data), 400

        if len(password) < 6:
            flash("Password must be at least 6 characters long.", "danger")
            return render_template("auth/register.html", form_data=form_data), 400

        if password != confirm_password:
            flash("Passwords do not match.", "danger")
            return render_template("auth/register.html", form_data=form_data), 400

        if User.query.filter_by(email=email).first() is not None:
            flash("An account with that email already exists.", "warning")
            return render_template("auth/register.html", form_data=form_data), 409

        parsed_dob = None
        if dob_raw:
            try:
                parsed_dob = datetime.strptime(dob_raw, "%Y-%m-%d").date()
            except ValueError:
                flash("Invalid date of birth format (use YYYY-MM-DD).", "danger")
                return render_template("auth/register.html", form_data=form_data), 400

        user = User(full_name=full_name, email=email, role="patient", is_active=True)
        user.set_password(password)
        db.session.add(user)
        db.session.flush()

        patient = Patient(
            user_id=user.id,
            date_of_birth=parsed_dob,
            gender=gender if gender in {"Male", "Female", "Other"} else "Other",
            blood_group=blood_group or None,
            phone=phone or None,
            address=address or None,
            emergency_contact=emergency_contact or None,
        )
        db.session.add(patient)
        db.session.commit()

        flash("Patient account created successfully. Please log in.", "success")
        return redirect(url_for("auth.login"))

    return render_template("auth/register.html", form_data={})


@auth_bp.route("/change-password", methods=["GET", "POST"])
@login_required
def change_password():
    """Allow an authenticated user (Admin, Doctor, or Patient) to change their password."""
    if request.method == "POST":
        current_password = request.form.get("current_password", "")
        new_password = request.form.get("new_password", "")
        confirm_password = request.form.get("confirm_password", "")

        if not g.current_user.check_password(current_password):
            flash("Current password is incorrect.", "danger")
            return render_template("auth/change_password.html"), 400

        if len(new_password) < 6:
            flash("New password must be at least 6 characters long.", "danger")
            return render_template("auth/change_password.html"), 400

        if new_password != confirm_password:
            flash("New passwords do not match.", "danger")
            return render_template("auth/change_password.html"), 400

        g.current_user.set_password(new_password)
        db.session.commit()
        flash("Your password has been updated.", "success")
        return redirect_to_role_dashboard(g.current_user.role)

    return render_template("auth/change_password.html")


@auth_bp.route("/logout", methods=["POST"])
def logout():
    """Clear session and log out the current user."""
    session.clear()
    flash("You have been logged out.", "info")
    return redirect(url_for("auth.login"))
