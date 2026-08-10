from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor


TARGET_COLUMNS = ("rental_count", "return_count")
LAG_COLUMNS = (
    "same_week_rental_prediction",
    "same_week_return_prediction",
)
PROFILE_COLUMNS = (
    "profile_rental_prediction",
    "profile_return_prediction",
)
PROFILE_MODEL_COLUMNS = (
    "profile_model_rental_prediction",
    "profile_model_return_prediction",
)
FORECAST_WEATHER_COLUMNS = (
    "temperature_c",
    "precipitation_mm",
    "precipitation_probability_pct",
    "humidity_pct",
    "wind_speed_mps",
    "snowfall_cm",
)
BASE_FEATURE_COLUMNS = (
    "hour_of_day",
    "weekday_number",
    "days_since_training_start",
    "day_of_year_sin",
    "day_of_year_cos",
    *LAG_COLUMNS,
    *PROFILE_MODEL_COLUMNS,
)
DERIVED_FEATURE_COLUMNS = {
    "hour_of_day",
    "weekday_number",
    "days_since_training_start",
    "day_of_year_sin",
    "day_of_year_cos",
}


@dataclass
class AllStationDemandModels:
    feature_columns: tuple[str, ...]
    training_start: datetime
    rental_model: HistGradientBoostingRegressor
    return_model: HistGradientBoostingRegressor
    training_row_count: int


def add_peak_safe_profile_predictions(
    frame: pd.DataFrame,
    lag_weight: float = 0.25,
    guard_threshold: float = 5.0,
) -> pd.DataFrame:
    if not 0 <= lag_weight <= 1:
        raise ValueError("lag_weight must be between 0 and 1.")
    if guard_threshold < 0:
        raise ValueError("guard_threshold must be zero or greater.")
    _require_columns(frame, {*LAG_COLUMNS, *PROFILE_COLUMNS})

    predicted = frame.copy()
    for prefix in ("rental", "return"):
        lag_prediction = pd.to_numeric(
            predicted[f"same_week_{prefix}_prediction"],
            errors="coerce",
        )
        profile_prediction = pd.to_numeric(
            predicted[f"profile_{prefix}_prediction"],
            errors="coerce",
        )
        blended_prediction = (
            lag_prediction * lag_weight
            + profile_prediction * (1 - lag_weight)
        )
        predicted[f"profile_model_{prefix}_prediction"] = np.where(
            lag_prediction >= guard_threshold,
            lag_prediction,
            blended_prediction,
        )
    return predicted


def fit_all_station_profile_learning_models(
    training_frame: pd.DataFrame,
    random_state: int = 42,
) -> AllStationDemandModels:
    return _fit_models(training_frame, (), random_state)


def fit_all_station_forecast_models(
    training_frame: pd.DataFrame,
    random_state: int = 42,
) -> AllStationDemandModels:
    available_weather_columns = tuple(
        column
        for column in FORECAST_WEATHER_COLUMNS
        if column in training_frame and training_frame[column].notna().any()
    )
    if not available_weather_columns:
        raise ValueError("At least one forecast weather feature must contain a value.")
    return _fit_models(training_frame, available_weather_columns, random_state)


def add_profile_learning_model_predictions(
    frame: pd.DataFrame,
    models: AllStationDemandModels,
) -> pd.DataFrame:
    return _add_predictions(
        frame,
        models,
        rental_prediction_column="learned_model_rental_prediction",
        return_prediction_column="learned_model_return_prediction",
    )


def add_all_station_forecast_model_predictions(
    frame: pd.DataFrame,
    models: AllStationDemandModels,
) -> pd.DataFrame:
    return _add_predictions(
        frame,
        models,
        rental_prediction_column="forecast_model_rental_prediction",
        return_prediction_column="forecast_model_return_prediction",
    )


def predict_all_station_demand(
    frame: pd.DataFrame,
    models: AllStationDemandModels,
) -> tuple[np.ndarray, np.ndarray]:
    source_feature_columns = set(models.feature_columns).difference(
        DERIVED_FEATURE_COLUMNS
    )
    _require_columns(frame, {"demand_at", *source_feature_columns})
    features = _build_features(
        frame,
        models.training_start,
        models.feature_columns,
    )
    rental_prediction = np.clip(
        models.rental_model.predict(features),
        a_min=0,
        a_max=None,
    )
    return_prediction = np.clip(
        models.return_model.predict(features),
        a_min=0,
        a_max=None,
    )
    return rental_prediction, return_prediction


def _fit_models(
    training_frame: pd.DataFrame,
    additional_feature_columns: tuple[str, ...],
    random_state: int,
) -> AllStationDemandModels:
    _require_columns(
        training_frame,
        {
            "demand_at",
            *TARGET_COLUMNS,
            *LAG_COLUMNS,
            *PROFILE_MODEL_COLUMNS,
            *additional_feature_columns,
        },
    )

    prepared = training_frame.dropna(
        subset=[*TARGET_COLUMNS, *LAG_COLUMNS, *PROFILE_MODEL_COLUMNS]
    ).copy()
    if prepared.empty:
        raise ValueError("No complete rows are available for model training.")

    training_start = pd.to_datetime(prepared["demand_at"]).min().to_pydatetime()
    feature_columns = (*BASE_FEATURE_COLUMNS, *additional_feature_columns)
    features = _build_features(prepared, training_start, feature_columns)
    sample_weight = None
    if "sample_weight" in prepared:
        sample_weight = pd.to_numeric(
            prepared["sample_weight"],
            errors="raise",
        ).to_numpy(dtype=float)
        if not np.isfinite(sample_weight).all() or (sample_weight <= 0).any():
            raise ValueError("sample_weight must contain finite positive values.")

    model_parameters = {
        "loss": "poisson",
        "learning_rate": 0.08,
        "max_iter": 120,
        "max_leaf_nodes": 31,
        "min_samples_leaf": 100,
        "l2_regularization": 1.0,
        "categorical_features": ["hour_of_day", "weekday_number"],
        "early_stopping": False,
        "random_state": random_state,
    }
    rental_model = HistGradientBoostingRegressor(**model_parameters)
    return_model = HistGradientBoostingRegressor(**model_parameters)
    rental_model.fit(
        features,
        prepared["rental_count"],
        sample_weight=sample_weight,
    )
    return_model.fit(
        features,
        prepared["return_count"],
        sample_weight=sample_weight,
    )

    return AllStationDemandModels(
        feature_columns=feature_columns,
        training_start=training_start,
        rental_model=rental_model,
        return_model=return_model,
        training_row_count=len(prepared),
    )


def _add_predictions(
    frame: pd.DataFrame,
    models: AllStationDemandModels,
    rental_prediction_column: str,
    return_prediction_column: str,
) -> pd.DataFrame:
    rental_prediction, return_prediction = predict_all_station_demand(
        frame,
        models,
    )

    predicted = frame.copy()
    predicted[rental_prediction_column] = rental_prediction
    predicted[return_prediction_column] = return_prediction
    return predicted


def _build_features(
    frame: pd.DataFrame,
    training_start: datetime,
    feature_columns: tuple[str, ...],
) -> pd.DataFrame:
    demand_at = pd.to_datetime(frame["demand_at"])
    day_of_year = demand_at.dt.dayofyear
    features = pd.DataFrame(
        {
            "hour_of_day": pd.Categorical(
                demand_at.dt.hour,
                categories=range(24),
            ),
            "weekday_number": pd.Categorical(
                demand_at.dt.isocalendar().day.astype(int),
                categories=range(1, 8),
            ),
            "days_since_training_start": (
                demand_at - pd.Timestamp(training_start)
            ).dt.total_seconds()
            / 86_400,
            "day_of_year_sin": np.sin(2 * np.pi * day_of_year / 365.25),
            "day_of_year_cos": np.cos(2 * np.pi * day_of_year / 365.25),
        },
        index=frame.index,
    )
    numeric_columns = set(feature_columns).difference(DERIVED_FEATURE_COLUMNS)
    for column in numeric_columns:
        features[column] = pd.to_numeric(frame[column], errors="coerce")
    return features.loc[:, feature_columns]


def _require_columns(frame: pd.DataFrame, required_columns: set[str]) -> None:
    missing_columns = required_columns.difference(frame.columns)
    if missing_columns:
        missing = ", ".join(sorted(missing_columns))
        raise ValueError(f"Required columns are missing: {missing}")
