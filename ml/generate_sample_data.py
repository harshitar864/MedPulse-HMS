"""Generate a synthetic clinical dataset for 30-day hospital readmission prediction.

Academic demonstration only — all records are synthetically generated.
"""

from pathlib import Path
import numpy as np
import pandas as pd

DEPARTMENTS = [
    "Cardiology",
    "General Medicine",
    "Endocrinology",
    "Orthopedics",
    "Pulmonology",
]
GENDERS = ["Male", "Female", "Other"]
DISCHARGE_DISPOSITIONS = ["Home", "Home Health", "Rehab", "Transferred"]

DEFAULT_DATA_PATH = Path(__file__).resolve().parent / "data" / "synthetic_readmission_data.csv"


def generate_synthetic_dataset(
    n_samples: int = 1800,
    random_state: int = 42,
    output_path: Path | None = DEFAULT_DATA_PATH,
) -> pd.DataFrame:
    """Create a reproducible synthetic clinical dataset and optionally save to CSV."""
    rng = np.random.default_rng(random_state)

    age = rng.integers(18, 90, size=n_samples)
    gender = rng.choice(GENDERS, size=n_samples, p=[0.48, 0.49, 0.03])
    department = rng.choice(DEPARTMENTS, size=n_samples, p=[0.24, 0.28, 0.18, 0.14, 0.16])

    chronic_conditions_count = np.clip(
        rng.poisson(lam=1.2 + (age - 18) / 45.0), 0, 6
    )
    prior_inpatient_visits = np.clip(
        rng.poisson(lam=0.4 + 0.35 * chronic_conditions_count), 0, 6
    )
    length_of_stay_days = np.clip(
        rng.poisson(lam=2.0 + 0.6 * chronic_conditions_count) + 1, 1, 21
    )
    num_lab_procedures = np.clip(
        rng.integers(2, 12, size=n_samples) + length_of_stay_days + chronic_conditions_count * 2,
        1,
        40,
    )
    num_medications = np.clip(
        rng.integers(1, 6, size=n_samples) + chronic_conditions_count * 2 + (length_of_stay_days // 3),
        1,
        25,
    )

    discharge_disposition = rng.choice(
        DISCHARGE_DISPOSITIONS, size=n_samples, p=[0.60, 0.20, 0.12, 0.08]
    )

    # Compute realistic synthetic risk logit for 30-day readmission
    disp_risk = np.where(
        discharge_disposition == "Home",
        0.0,
        np.where(discharge_disposition == "Home Health", 0.55, 0.95),
    )
    dept_risk = np.where(np.isin(department, ["Cardiology", "Pulmonology"]), 0.35, 0.0)

    logit = (
        -3.4
        + 0.024 * (age - 45)
        + 0.16 * length_of_stay_days
        + 0.52 * prior_inpatient_visits
        + 0.38 * chronic_conditions_count
        + 0.06 * num_medications
        + 0.02 * num_lab_procedures
        + disp_risk
        + dept_risk
        + rng.normal(0.0, 0.45, size=n_samples)
    )
    prob = 1.0 / (1.0 + np.exp(-logit))
    readmitted_30_days = rng.binomial(1, prob)

    df = pd.DataFrame(
        {
            "age": age,
            "gender": gender,
            "department": department,
            "length_of_stay_days": length_of_stay_days,
            "num_lab_procedures": num_lab_procedures,
            "num_medications": num_medications,
            "prior_inpatient_visits": prior_inpatient_visits,
            "chronic_conditions_count": chronic_conditions_count,
            "discharge_disposition": discharge_disposition,
            "readmitted_30_days": readmitted_30_days,
        }
    )

    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        df.to_csv(output_path, index=False)

    return df


if __name__ == "__main__":
    generated = generate_synthetic_dataset()
    pos_rate = generated["readmitted_30_days"].mean()
    print(f"Generated {len(generated)} synthetic rows at {DEFAULT_DATA_PATH} (readmission rate: {pos_rate:.2%})")
