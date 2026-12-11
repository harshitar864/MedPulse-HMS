"""Machine Learning service for 30-day patient readmission risk prediction."""

import json
from pathlib import Path

import joblib
import pandas as pd

from ml.generate_sample_data import DEPARTMENTS, DISCHARGE_DISPOSITIONS, GENDERS
from ml.train_model import (
    ARTIFACTS_DIR,
    METRICS_PATH,
    MODEL_PATH,
    MODEL_VERSION,
    train_and_save,
)

ACADEMIC_DISCLAIMER = (
    "Academic demonstration only. This score is generated from synthetic training data "
    "and must not be used for clinical diagnosis or medical decision-making."
)

_cached_pipeline = None
_cached_metrics = None


def _ensure_artifacts(
    model_path: Path = MODEL_PATH,
    metrics_path: Path = METRICS_PATH,
) -> None:
    """Train and persist model artifacts automatically if they do not exist yet."""
    if not model_path.exists() or not metrics_path.exists():
        train_and_save(model_path=model_path, metrics_path=metrics_path)


def load_model(model_path: Path = MODEL_PATH):
    """Load and cache the serialized Scikit-learn pipeline."""
    global _cached_pipeline
    if _cached_pipeline is None:
        _ensure_artifacts(model_path=model_path)
        _cached_pipeline = joblib.load(model_path)
    return _cached_pipeline


def get_model_metrics(metrics_path: Path = METRICS_PATH) -> dict:
    """Return evaluation metrics for the active readmission model."""
    global _cached_metrics
    if _cached_metrics is None:
        _ensure_artifacts(metrics_path=metrics_path)
        _cached_metrics = json.loads(metrics_path.read_text(encoding="utf-8"))
    return _cached_metrics


def retrain_model() -> dict:
    """Retrain the readmission model and refresh in-memory caches."""
    global _cached_pipeline, _cached_metrics
    metrics = train_and_save()
    _cached_pipeline = joblib.load(MODEL_PATH)
    _cached_metrics = metrics
    return metrics


def _derive_contributing_factors(features: dict) -> list[str]:
    """Identify prominent clinical input drivers in plain language."""
    factors: list[str] = []
    if features["prior_inpatient_visits"] >= 2:
        factors.append(f"Multiple prior inpatient visits ({features['prior_inpatient_visits']})")
    if features["chronic_conditions_count"] >= 2:
        factors.append(f"Chronic conditions burden ({features['chronic_conditions_count']})")
    if features["length_of_stay_days"] >= 5:
        factors.append(f"Extended hospital stay ({features['length_of_stay_days']} days)")
    if features["age"] >= 65:
        factors.append(f"Older adult age group ({features['age']} yrs)")
    if features["num_medications"] >= 8:
        factors.append(f"High medication count ({features['num_medications']})")
    if features["discharge_disposition"] != "Home":
        factors.append(f"Non-routine discharge ({features['discharge_disposition']})")
    if not factors:
        factors.append("Baseline demographic & encounter profile")
    return factors[:4]


def _parse_bounded_int(raw_features: dict, key: str, default: int, minimum: int, maximum: int) -> int:
    """Safely parse and clamp an integer feature, raising ValueError on malformed input."""
    if key not in raw_features:
        return default
    raw_val = raw_features[key]
    if raw_val is None or str(raw_val).strip() == "":
        raise ValueError(f"Field '{key}' must be a valid integer.")
    try:
        parsed = int(raw_val)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Field '{key}' must be a valid integer.") from exc
    return max(minimum, min(maximum, parsed))


def _validate_choice(raw_features: dict, key: str, default: str, allowed: list[str]) -> str:
    """Validate a categorical feature against allowed values."""
    if key not in raw_features or raw_features[key] is None or str(raw_features[key]).strip() == "":
        return default
    value = str(raw_features[key]).strip()
    if value not in allowed:
        raise ValueError(f"Unsupported value '{value}' for '{key}'.")
    return value


def predict_readmission(raw_features: dict, model_path: Path = MODEL_PATH) -> dict:
    """Predict 30-day readmission probability and risk tier from patient encounter features."""
    if not isinstance(raw_features, dict):
        raise ValueError("Input features must be a JSON object.")

    cleaned = {
        "age": _parse_bounded_int(raw_features, "age", 40, 0, 120),
        "gender": _validate_choice(raw_features, "gender", "Other", GENDERS),
        "department": _validate_choice(raw_features, "department", "General Medicine", DEPARTMENTS),
        "length_of_stay_days": _parse_bounded_int(raw_features, "length_of_stay_days", 1, 1, 90),
        "num_lab_procedures": _parse_bounded_int(raw_features, "num_lab_procedures", 2, 0, 100),
        "num_medications": _parse_bounded_int(raw_features, "num_medications", 2, 1, 60),
        "prior_inpatient_visits": _parse_bounded_int(raw_features, "prior_inpatient_visits", 0, 0, 30),
        "chronic_conditions_count": _parse_bounded_int(raw_features, "chronic_conditions_count", 0, 0, 20),
        "discharge_disposition": _validate_choice(
            raw_features, "discharge_disposition", "Home", DISCHARGE_DISPOSITIONS
        ),
    }

    pipeline = load_model(model_path=model_path)
    input_df = pd.DataFrame([cleaned])
    probability = float(pipeline.predict_proba(input_df)[0][1])

    if probability >= 0.60:
        risk_level = "High"
    elif probability >= 0.35:
        risk_level = "Medium"
    else:
        risk_level = "Low"

    metrics = get_model_metrics()

    return {
        "features": cleaned,
        "risk_probability": round(probability, 4),
        "risk_percentage": round(probability * 100, 1),
        "risk_level": risk_level,
        "model_version": metrics.get("model_version", MODEL_VERSION),
        "top_factors": _derive_contributing_factors(cleaned),
        "disclaimer": ACADEMIC_DISCLAIMER,
    }
