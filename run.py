"""Entry point for running the Hospital Management & Patient Analytics System."""

from app import create_app
from app.services.ml_service import load_model
from database.seed import seed_database

app = create_app()

if __name__ == "__main__":
    with app.app_context():
        seeded = seed_database()
        if seeded:
            print("Seeded initial demo users, patients, doctors, and encounters.")
        # Ensure ML artifacts are ready on startup
        load_model()

    app.run(host="127.0.0.1", port=5000, debug=True)
