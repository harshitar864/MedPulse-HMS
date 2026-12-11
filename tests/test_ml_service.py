"""Tests for synthetic dataset generation and Scikit-learn readmission prediction."""

from app.services.ml_service import get_model_metrics, predict_readmission


def test_model_metrics_exist():
    metrics = get_model_metrics()
    assert metrics["dataset_rows"] >= 1000
    assert 0.5 <= metrics["roc_auc"] <= 1.0


def test_predict_readmission_risk_tiers():
    low_risk = predict_readmission(
        {
            "age": 26,
            "gender": "Female",
            "department": "General Medicine",
            "length_of_stay_days": 1,
            "num_lab_procedures": 2,
            "num_medications": 1,
            "prior_inpatient_visits": 0,
            "chronic_conditions_count": 0,
            "discharge_disposition": "Home",
        }
    )
    high_risk = predict_readmission(
        {
            "age": 81,
            "gender": "Male",
            "department": "Cardiology",
            "length_of_stay_days": 14,
            "num_lab_procedures": 28,
            "num_medications": 16,
            "prior_inpatient_visits": 5,
            "chronic_conditions_count": 5,
            "discharge_disposition": "Rehab",
        }
    )

    assert 0.0 <= low_risk["risk_probability"] <= 1.0
    assert 0.0 <= high_risk["risk_probability"] <= 1.0
    assert high_risk["risk_probability"] > low_risk["risk_probability"]
    assert high_risk["risk_level"] in {"Medium", "High"}
    assert "Academic demonstration" in low_risk["disclaimer"]
