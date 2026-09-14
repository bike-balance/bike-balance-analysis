from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor


NUMERIC_FEATURE_COLUMNS = (
    "current_bike_count",
    "rack_count",
    "rack_rate",
    "recent_bike_change",
    "previous_bike_change",
)
FEATURE_COLUMNS = (
    "hour_of_day",
    "weekday_number",
    *NUMERIC_FEATURE_COLUMNS,
)


@dataclass
class DirectInventoryModel:
    estimator: HistGradientBoostingRegressor
    training_start: datetime
    training_row_count: int
    target_clip: float


def fit_direct_inventory_model(
    training_frame: pd.DataFrame,
    target_clip: float = 10.0,
    random_state: int = 42,
) -> DirectInventoryModel:
    if target_clip <= 0:
        raise ValueError("target_clip must be greater than zero.")
    _require_columns(
        training_frame,
        {
            "prediction_issued_at",
            "actual_bike_change",
            *NUMERIC_FEATURE_COLUMNS,
        },
    )
    prepared = training_frame.dropna(
        subset=["prediction_issued_at", "actual_bike_change", *NUMERIC_FEATURE_COLUMNS]
    ).copy()
    if prepared.empty:
        raise ValueError("No complete rows are available for inventory model training.")

    training_start = pd.to_datetime(
        prepared["prediction_issued_at"]
    ).min().to_pydatetime()
    features = _build_features(prepared)
    target = np.clip(
        pd.to_numeric(prepared["actual_bike_change"], errors="raise"),
        a_min=-target_clip,
        a_max=target_clip,
    )
    estimator = HistGradientBoostingRegressor(
        loss="squared_error",
        learning_rate=0.06,
        max_iter=180,
        max_leaf_nodes=31,
        min_samples_leaf=100,
        l2_regularization=2.0,
        categorical_features=["hour_of_day", "weekday_number"],
        early_stopping=False,
        random_state=random_state,
    )
    estimator.fit(features, target)
    return DirectInventoryModel(
        estimator=estimator,
        training_start=training_start,
        training_row_count=len(prepared),
        target_clip=target_clip,
    )


def add_direct_inventory_predictions(
    frame: pd.DataFrame,
    model: DirectInventoryModel,
) -> pd.DataFrame:
    _require_columns(
        frame,
        {
            "prediction_issued_at",
            "current_bike_count",
            "recent_bike_change",
            *NUMERIC_FEATURE_COLUMNS,
        },
    )
    predicted = frame.copy()
    predicted_change = np.clip(
        model.estimator.predict(_build_features(predicted)),
        a_min=-model.target_clip,
        a_max=model.target_clip,
    )
    predicted["current_value_prediction"] = pd.to_numeric(
        predicted["current_bike_count"], errors="raise"
    )
    predicted["momentum_prediction"] = np.maximum(
        predicted["current_value_prediction"]
        + pd.to_numeric(predicted["recent_bike_change"], errors="raise"),
        0,
    )
    predicted["model_bike_change_prediction"] = predicted_change
    predicted["direct_model_prediction"] = np.maximum(
        predicted["current_value_prediction"] + predicted_change,
        0,
    )
    return predicted


def evaluate_direct_inventory_predictions(
    frame: pd.DataFrame,
    change_thresholds: tuple[float, ...] = (0.0, 0.25, 0.5, 0.75, 1.0),
    low_bike_threshold: int = 2,
) -> pd.DataFrame:
    if low_bike_threshold < 0:
        raise ValueError("low_bike_threshold must not be negative.")
    _require_columns(
        frame,
        {
            "actual_target_bike_count",
            "current_bike_count",
            "actual_bike_change",
            "current_value_prediction",
            "momentum_prediction",
            "direct_model_prediction",
            "model_bike_change_prediction",
        },
    )

    candidates = {
        "current_value": frame["current_value_prediction"],
        "recent_momentum": frame["momentum_prediction"],
        "direct_gradient_boosting": frame["direct_model_prediction"],
    }
    for threshold in change_thresholds:
        if threshold < 0:
            raise ValueError("Change thresholds must not be negative.")
        threshold_name = str(threshold).replace(".", "_")
        gated_change = np.where(
            frame["model_bike_change_prediction"].abs() >= threshold,
            frame["model_bike_change_prediction"],
            0.0,
        )
        candidates[f"direct_model_gate_{threshold_name}"] = np.maximum(
            np.rint(frame["current_bike_count"] + gated_change),
            0,
        )

    actual_inventory = pd.to_numeric(
        frame["actual_target_bike_count"], errors="raise"
    )
    current_inventory = pd.to_numeric(frame["current_bike_count"], errors="raise")
    actual_change = pd.to_numeric(frame["actual_bike_change"], errors="raise")
    changed = actual_change.ne(0)
    actual_low = actual_inventory <= low_bike_threshold
    metrics = []
    for model_name, prediction in candidates.items():
        prediction = pd.to_numeric(prediction, errors="raise")
        absolute_error = (actual_inventory - prediction).abs()
        predicted_change = prediction - current_inventory
        predicted_low = prediction <= low_bike_threshold
        metrics.append(
            {
                "model_name": model_name,
                "row_count": len(frame),
                "inventory_mae": float(absolute_error.mean()),
                "changed_inventory_mae": _masked_mean(absolute_error, changed),
                "bike_change_mae": float((actual_change - predicted_change).abs().mean()),
                "low_bike_recall": (
                    float((actual_low & predicted_low).sum() / actual_low.sum())
                    if actual_low.any()
                    else np.nan
                ),
                "prediction_bias": float((prediction - actual_inventory).mean()),
                "predicted_change_ratio": float(predicted_change.ne(0).mean()),
            }
        )
    return pd.DataFrame(metrics).sort_values(
        ["inventory_mae", "model_name"]
    ).reset_index(drop=True)


def _build_features(frame: pd.DataFrame) -> pd.DataFrame:
    prediction_issued_at = pd.to_datetime(frame["prediction_issued_at"])
    return pd.DataFrame(
        {
            "hour_of_day": pd.Categorical(
                prediction_issued_at.dt.hour,
                categories=range(24),
            ),
            "weekday_number": pd.Categorical(
                prediction_issued_at.dt.isocalendar().day.astype(int),
                categories=range(1, 8),
            ),
            **{
                column: pd.to_numeric(frame[column], errors="coerce")
                for column in NUMERIC_FEATURE_COLUMNS
            },
        },
        index=frame.index,
    ).loc[:, FEATURE_COLUMNS]


def _masked_mean(values: pd.Series, mask: pd.Series) -> float:
    selected = values.loc[mask]
    return float(selected.mean()) if not selected.empty else np.nan


def _require_columns(frame: pd.DataFrame, required_columns: set[str]) -> None:
    missing_columns = required_columns.difference(frame.columns)
    if missing_columns:
        missing = ", ".join(sorted(missing_columns))
        raise ValueError(f"Required columns are missing: {missing}")
