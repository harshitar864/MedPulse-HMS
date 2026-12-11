"""Tests for Pandas analytics aggregations and Power BI CSV exports."""

from pathlib import Path
import pandas as pd

from app.services.analytics_service import get_admin_kpis
from app.services.export_service import export_all_powerbi_csvs


def test_admin_kpis_populated(app):
    with app.app_context():
        kpis = get_admin_kpis()
        assert kpis["total_patients"] >= 6
        assert kpis["total_doctors"] >= 4
        assert kpis["appointments"]["Total"] >= 6
        assert len(kpis["department_stats"]) >= 1


def test_powerbi_csv_exports_created_and_clean(app):
    with app.app_context():
        exports_dir = Path(app.config["EXPORTS_DIR"])
        generated = export_all_powerbi_csvs(exports_dir)
        expected_files = {
            "patients_dim.csv",
            "doctors_dim.csv",
            "appointments_fact.csv",
            "visits_fact.csv",
            "readmission_predictions_fact.csv",
            "department_kpis_summary.csv",
        }
        assert {item["name"] for item in generated} == expected_files

        patients_df = pd.read_csv(exports_dir / "patients_dim.csv")
        assert not patients_df.empty
        # Ensure sensitive columns are excluded from Power BI analytics export
        assert "password_hash" not in patients_df.columns
        assert "email" not in patients_df.columns
