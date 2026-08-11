from __future__ import annotations

from datetime import datetime, timedelta

import numpy as np
import pandas as pd


TEN_MINUTE_HORIZON = timedelta(minutes=10)
LOW_BIKE_THRESHOLD = 2

BASE_COLUMNS = {
    "station_id",
    "prediction_issued_at",
    "forecast_target_at",
    "current_bike_count",
    "actual_target_bike_count",
    "actual_rental_count",
    "actual_return_count",
}


def next_ten_minute_boundary(current_at: datetime) -> datetime:
    boundary = current_at.replace(
        minute=(current_at.minute // 10) * 10,
        second=0,
        microsecond=0,
    )
    return boundary + TEN_MINUTE_HORIZON


def calculate_inventory(
    current_bike_count: pd.Series | np.ndarray | float,
    predicted_rental_count: pd.Series | np.ndarray | float,
    predicted_return_count: pd.Series | np.ndarray | float,
) -> pd.Series | np.ndarray | float:
    predicted = (
        current_bike_count
        - predicted_rental_count
        + predicted_return_count
    )
    return np.maximum(predicted, 0)


def add_ten_minute_inventory_predictions(frame: pd.DataFrame) -> pd.DataFrame:
    _require_columns(
        frame,
        {
            *BASE_COLUMNS,
            "profile_rental_prediction",
            "profile_return_prediction",
            "same_week_rental_prediction",
            "same_week_return_prediction",
        },
    )

    predicted = frame.copy()
    predicted["current_value_baseline_prediction"] = predicted[
        "current_bike_count"
    ].astype(float)
    predicted["profile_inventory_prediction"] = calculate_inventory(
        predicted["current_bike_count"].astype(float),
        predicted["profile_rental_prediction"].astype(float),
        predicted["profile_return_prediction"].astype(float),
    )
    predicted["same_week_inventory_prediction"] = calculate_inventory(
        predicted["current_bike_count"].astype(float),
        predicted["same_week_rental_prediction"].astype(float),
        predicted["same_week_return_prediction"].astype(float),
    )
    predicted["observed_flow_oracle_prediction"] = calculate_inventory(
        predicted["current_bike_count"].astype(float),
        predicted["actual_rental_count"].astype(float),
        predicted["actual_return_count"].astype(float),
    )
    predicted["observed_inventory_adjustment"] = (
        predicted["actual_target_bike_count"].astype(float)
        - predicted["observed_flow_oracle_prediction"]
    )
    return predicted


def evaluate_ten_minute_inventory_predictions(
    frame: pd.DataFrame,
    low_bike_threshold: int = LOW_BIKE_THRESHOLD,
) -> pd.DataFrame:
    if low_bike_threshold < 0:
        raise ValueError("low_bike_threshold must not be negative.")
    _require_columns(
        frame,
        {
            *BASE_COLUMNS,
            "current_value_baseline_prediction",
            "profile_inventory_prediction",
            "same_week_inventory_prediction",
            "observed_flow_oracle_prediction",
            "profile_rental_prediction",
            "profile_return_prediction",
            "same_week_rental_prediction",
            "same_week_return_prediction",
        },
    )

    model_columns = {
        "current_value_baseline": (
            "current_value_baseline_prediction",
            None,
            None,
        ),
        "weekday_slot_profile": (
            "profile_inventory_prediction",
            "profile_rental_prediction",
            "profile_return_prediction",
        ),
        "same_week_flow": (
            "same_week_inventory_prediction",
            "same_week_rental_prediction",
            "same_week_return_prediction",
        ),
        "observed_flow_oracle": (
            "observed_flow_oracle_prediction",
            "actual_rental_count",
            "actual_return_count",
        ),
    }
    metrics = []
    total_rows = len(frame)

    for model_name, (
        prediction_column,
        rental_prediction_column,
        return_prediction_column,
    ) in model_columns.items():
        required = [prediction_column, "actual_target_bike_count"]
        if rental_prediction_column is not None:
            required.extend(
                [rental_prediction_column, return_prediction_column]
            )
        available = frame.dropna(subset=required)
        if available.empty:
            metrics.append(
                {
                    "model_name": model_name,
                    "row_count": 0,
                    "coverage_ratio": 0.0,
                    "inventory_mae": np.nan,
                    "changed_inventory_mae": np.nan,
                    "rental_mae": np.nan,
                    "return_mae": np.nan,
                    "low_bike_recall": np.nan,
                    "inventory_bias": np.nan,
                }
            )
            continue

        actual_inventory = available["actual_target_bike_count"].astype(float)
        predicted_inventory = available[prediction_column].astype(float)
        absolute_error = (actual_inventory - predicted_inventory).abs()
        changed = (
            available["actual_target_bike_count"]
            != available["current_bike_count"]
        )
        actual_low = actual_inventory <= low_bike_threshold
        predicted_low = predicted_inventory <= low_bike_threshold
        low_bike_recall = np.nan
        if actual_low.any():
            low_bike_recall = (actual_low & predicted_low).sum() / actual_low.sum()

        rental_mae = np.nan
        return_mae = np.nan
        if rental_prediction_column is not None:
            rental_mae = (
                available["actual_rental_count"].astype(float)
                - available[rental_prediction_column].astype(float)
            ).abs().mean()
            return_mae = (
                available["actual_return_count"].astype(float)
                - available[return_prediction_column].astype(float)
            ).abs().mean()

        metrics.append(
            {
                "model_name": model_name,
                "row_count": len(available),
                "coverage_ratio": len(available) / total_rows,
                "inventory_mae": absolute_error.mean(),
                "changed_inventory_mae": absolute_error[changed].mean(),
                "rental_mae": rental_mae,
                "return_mae": return_mae,
                "low_bike_recall": low_bike_recall,
                "inventory_bias": (predicted_inventory - actual_inventory).mean(),
            }
        )

    return pd.DataFrame(metrics).sort_values(
        ["inventory_mae", "model_name"],
        na_position="last",
    ).reset_index(drop=True)


def summarize_ten_minute_evaluation(frame: pd.DataFrame) -> pd.Series:
    _require_columns(
        frame,
        {
            *BASE_COLUMNS,
            "source_jitter_seconds",
            "target_jitter_seconds",
        },
    )
    return pd.Series(
        {
            "row_count": len(frame),
            "station_count": frame["station_id"].nunique(),
            "issue_count": frame["prediction_issued_at"].nunique(),
            "evaluation_date_count": pd.to_datetime(
                frame["prediction_issued_at"]
            ).dt.date.nunique(),
            "first_prediction_issued_at": frame["prediction_issued_at"].min(),
            "last_prediction_issued_at": frame["prediction_issued_at"].max(),
            "maximum_source_jitter_seconds": frame[
                "source_jitter_seconds"
            ].max(),
            "maximum_target_jitter_seconds": frame[
                "target_jitter_seconds"
            ].max(),
            "changed_inventory_ratio": (
                frame["actual_target_bike_count"]
                != frame["current_bike_count"]
            ).mean(),
            "exact_flow_balance_ratio": (
                frame["observed_inventory_adjustment"].abs() < 1e-9
            ).mean(),
        }
    )


def _require_columns(frame: pd.DataFrame, required_columns: set[str]) -> None:
    missing_columns = required_columns.difference(frame.columns)
    if missing_columns:
        missing = ", ".join(sorted(missing_columns))
        raise ValueError(f"Required columns are missing: {missing}")
