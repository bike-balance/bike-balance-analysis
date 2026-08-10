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
FEATURE_COLUMNS = (
    "station_code",
    "hour_of_day",
    "weekday_number",
    "days_since_training_start",
    "day_of_year_sin",
    "day_of_year_cos",
    *LAG_COLUMNS,
)
WEATHER_COLUMNS = (
    "temperature_c",
    "precipitation_mm",
    "humidity_pct",
    "wind_speed_mps",
    "snowfall_cm",
)

FORECAST_WEATHER_COLUMNS = (
    "temperature_c",
    "precipitation_mm",
    "precipitation_probability_pct",
    "humidity_pct",
    "wind_speed_mps",
    "snowfall_cm",
)


@dataclass
class HourlyDemandModels:
    station_categories: tuple[str, ...]
    training_start: datetime
    rental_model: HistGradientBoostingRegressor
    return_model: HistGradientBoostingRegressor
    training_row_count: int
    additional_feature_columns: tuple[str, ...] = ()


@dataclass
class WeatherHourlyDemandModels:
    station_categories: tuple[str, ...]
    weather_feature_columns: tuple[str, ...]
    training_start: datetime
    rental_model: HistGradientBoostingRegressor
    return_model: HistGradientBoostingRegressor
    training_row_count: int


def fit_hourly_demand_models(
    training_frame: pd.DataFrame,
    random_state: int = 42,
) -> HourlyDemandModels:
    return _fit_hourly_demand_models(training_frame, random_state)


def fit_peak_weighted_hourly_demand_models(
    training_frame: pd.DataFrame,
    peak_quantile: float = 0.9,
    peak_weight: float = 2.0,
    random_state: int = 42,
) -> HourlyDemandModels:
    if not 0 < peak_quantile < 1:
        raise ValueError("peak_quantile must be between 0 and 1.")
    if peak_weight <= 1:
        raise ValueError("peak_weight must be greater than 1.")

    return _fit_hourly_demand_models(
        training_frame,
        random_state,
        peak_quantile=peak_quantile,
        peak_weight=peak_weight,
    )


def fit_holiday_hourly_demand_models(
    training_frame: pd.DataFrame,
    random_state: int = 42,
) -> HourlyDemandModels:
    _require_binary_column(training_frame, "is_public_holiday")
    return _fit_hourly_demand_models(
        training_frame,
        random_state,
        additional_feature_columns=("is_public_holiday",),
    )


def _fit_hourly_demand_models(
    training_frame: pd.DataFrame,
    random_state: int,
    peak_quantile: float | None = None,
    peak_weight: float = 1.0,
    additional_feature_columns: tuple[str, ...] = (),
) -> HourlyDemandModels:
    _require_columns(
        training_frame,
        {
            "station_id",
            "demand_at",
            *TARGET_COLUMNS,
            *LAG_COLUMNS,
            *additional_feature_columns,
        },
    )

    prepared = training_frame.dropna(
        subset=[*TARGET_COLUMNS, *LAG_COLUMNS, *additional_feature_columns]
    ).copy()
    if prepared.empty:
        raise ValueError("No complete rows are available for model training.")

    station_categories = tuple(sorted(prepared["station_id"].unique()))
    if len(station_categories) > 255:
        raise ValueError(
            "This first model supports at most 255 station categories. "
            "Reduce the station set before training."
        )

    training_start = pd.to_datetime(prepared["demand_at"]).min().to_pydatetime()
    features = _build_features(
        prepared,
        station_categories,
        training_start,
        additional_feature_columns,
    )
    model_parameters = {
        "loss": "poisson",
        "learning_rate": 0.08,
        "max_iter": 150,
        "max_leaf_nodes": 31,
        "min_samples_leaf": 100,
        "l2_regularization": 1.0,
        "categorical_features": [
            "station_code",
            "hour_of_day",
            "weekday_number",
        ],
        "early_stopping": False,
        "random_state": random_state,
    }

    rental_model = HistGradientBoostingRegressor(**model_parameters)
    return_model = HistGradientBoostingRegressor(**model_parameters)
    rental_sample_weight = _build_peak_sample_weight(
        prepared["rental_count"],
        peak_quantile,
        peak_weight,
    )
    return_sample_weight = _build_peak_sample_weight(
        prepared["return_count"],
        peak_quantile,
        peak_weight,
    )
    rental_model.fit(
        features,
        prepared["rental_count"],
        sample_weight=rental_sample_weight,
    )
    return_model.fit(
        features,
        prepared["return_count"],
        sample_weight=return_sample_weight,
    )

    return HourlyDemandModels(
        station_categories=station_categories,
        training_start=training_start,
        rental_model=rental_model,
        return_model=return_model,
        training_row_count=len(prepared),
        additional_feature_columns=additional_feature_columns,
    )


def add_hourly_model_predictions(
    frame: pd.DataFrame,
    models: HourlyDemandModels,
) -> pd.DataFrame:
    _require_columns(
        frame,
        {
            "station_id",
            "demand_at",
            *LAG_COLUMNS,
            *models.additional_feature_columns,
        },
    )
    features = _build_features(
        frame,
        models.station_categories,
        models.training_start,
        models.additional_feature_columns,
    )

    predicted = frame.copy()
    predicted["model_rental_prediction"] = np.clip(
        models.rental_model.predict(features),
        a_min=0,
        a_max=None,
    )
    predicted["model_return_prediction"] = np.clip(
        models.return_model.predict(features),
        a_min=0,
        a_max=None,
    )
    return predicted


def fit_weather_hourly_demand_models(
    training_frame: pd.DataFrame,
    random_state: int = 42,
) -> WeatherHourlyDemandModels:
    return _fit_weather_hourly_demand_models(
        training_frame,
        WEATHER_COLUMNS,
        random_state,
    )


def fit_forecast_weather_hourly_demand_models(
    training_frame: pd.DataFrame,
    random_state: int = 42,
) -> WeatherHourlyDemandModels:
    return _fit_weather_hourly_demand_models(
        training_frame,
        FORECAST_WEATHER_COLUMNS,
        random_state,
    )


def _fit_weather_hourly_demand_models(
    training_frame: pd.DataFrame,
    candidate_feature_columns: tuple[str, ...],
    random_state: int,
) -> WeatherHourlyDemandModels:
    _require_columns(
        training_frame,
        {
            "station_id",
            "demand_at",
            *TARGET_COLUMNS,
            *LAG_COLUMNS,
            *candidate_feature_columns,
        },
    )

    prepared = training_frame.dropna(subset=[*TARGET_COLUMNS, *LAG_COLUMNS]).copy()
    if prepared.empty:
        raise ValueError("No complete rows are available for weather model training.")

    station_categories = tuple(sorted(prepared["station_id"].unique()))
    if len(station_categories) > 255:
        raise ValueError(
            "This weather model supports at most 255 station categories. "
            "Reduce the station set before training."
        )

    weather_feature_columns = tuple(
        column
        for column in candidate_feature_columns
        if prepared[column].notna().any()
    )
    if not weather_feature_columns:
        raise ValueError("At least one weather feature must contain a value.")

    training_start = pd.to_datetime(prepared["demand_at"]).min().to_pydatetime()
    features = _build_weather_features(
        prepared,
        station_categories,
        training_start,
        weather_feature_columns,
    )
    model_parameters = {
        "loss": "poisson",
        "learning_rate": 0.08,
        "max_iter": 150,
        "max_leaf_nodes": 31,
        "min_samples_leaf": 100,
        "l2_regularization": 1.0,
        "categorical_features": [
            "station_code",
            "hour_of_day",
            "weekday_number",
        ],
        "early_stopping": False,
        "random_state": random_state,
    }

    rental_model = HistGradientBoostingRegressor(**model_parameters)
    return_model = HistGradientBoostingRegressor(**model_parameters)
    rental_model.fit(features, prepared["rental_count"])
    return_model.fit(features, prepared["return_count"])

    return WeatherHourlyDemandModels(
        station_categories=station_categories,
        weather_feature_columns=weather_feature_columns,
        training_start=training_start,
        rental_model=rental_model,
        return_model=return_model,
        training_row_count=len(prepared),
    )


def add_weather_model_predictions(
    frame: pd.DataFrame,
    models: WeatherHourlyDemandModels,
) -> pd.DataFrame:
    return _add_weather_model_predictions(
        frame,
        models,
        rental_prediction_column="weather_model_rental_prediction",
        return_prediction_column="weather_model_return_prediction",
    )


def add_forecast_weather_model_predictions(
    frame: pd.DataFrame,
    models: WeatherHourlyDemandModels,
) -> pd.DataFrame:
    return _add_weather_model_predictions(
        frame,
        models,
        rental_prediction_column="forecast_model_rental_prediction",
        return_prediction_column="forecast_model_return_prediction",
    )


def _add_weather_model_predictions(
    frame: pd.DataFrame,
    models: WeatherHourlyDemandModels,
    rental_prediction_column: str,
    return_prediction_column: str,
) -> pd.DataFrame:
    _require_columns(
        frame,
        {"station_id", "demand_at", *LAG_COLUMNS, *models.weather_feature_columns},
    )
    features = _build_weather_features(
        frame,
        models.station_categories,
        models.training_start,
        models.weather_feature_columns,
    )

    predicted = frame.copy()
    predicted[rental_prediction_column] = np.clip(
        models.rental_model.predict(features),
        a_min=0,
        a_max=None,
    )
    predicted[return_prediction_column] = np.clip(
        models.return_model.predict(features),
        a_min=0,
        a_max=None,
    )
    return predicted


def build_weather_model_features(
    frame: pd.DataFrame,
    models: WeatherHourlyDemandModels,
) -> pd.DataFrame:
    _require_columns(
        frame,
        {"station_id", "demand_at", *LAG_COLUMNS, *models.weather_feature_columns},
    )
    return _build_weather_features(
        frame,
        models.station_categories,
        models.training_start,
        models.weather_feature_columns,
    )


def build_hourly_model_features(
    frame: pd.DataFrame,
    models: HourlyDemandModels,
) -> pd.DataFrame:
    _require_columns(
        frame,
        {
            "station_id",
            "demand_at",
            *LAG_COLUMNS,
            *models.additional_feature_columns,
        },
    )
    return _build_features(
        frame,
        models.station_categories,
        models.training_start,
        models.additional_feature_columns,
    )


def _build_features(
    frame: pd.DataFrame,
    station_categories: tuple[str, ...],
    training_start: datetime,
    additional_feature_columns: tuple[str, ...] = (),
) -> pd.DataFrame:
    demand_at = pd.to_datetime(frame["demand_at"])
    station_code = pd.Categorical(
        frame["station_id"],
        categories=station_categories,
    )
    if station_code.isna().any():
        unknown_stations = sorted(
            frame.loc[station_code.isna(), "station_id"].unique()
        )
        raise ValueError(f"Unknown station IDs: {unknown_stations[:5]}")

    day_of_year = demand_at.dt.dayofyear
    features = pd.DataFrame(
        {
            "station_code": station_code,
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
            "same_week_rental_prediction": frame[
                "same_week_rental_prediction"
            ].astype(float),
            "same_week_return_prediction": frame[
                "same_week_return_prediction"
            ].astype(float),
        },
        index=frame.index,
    )
    for feature_column in additional_feature_columns:
        features[feature_column] = pd.to_numeric(
            frame[feature_column],
            errors="coerce",
        )
    return features.loc[:, (*FEATURE_COLUMNS, *additional_feature_columns)]


def _build_weather_features(
    frame: pd.DataFrame,
    station_categories: tuple[str, ...],
    training_start: datetime,
    weather_feature_columns: tuple[str, ...],
) -> pd.DataFrame:
    features = _build_features(frame, station_categories, training_start)
    for weather_column in weather_feature_columns:
        features[weather_column] = pd.to_numeric(
            frame[weather_column],
            errors="coerce",
        )
    return features.loc[:, (*FEATURE_COLUMNS, *weather_feature_columns)]


def _build_peak_sample_weight(
    target: pd.Series,
    peak_quantile: float | None,
    peak_weight: float,
) -> np.ndarray | None:
    if peak_quantile is None:
        return None

    peak_threshold = target.quantile(peak_quantile)
    return np.where(target >= peak_threshold, peak_weight, 1.0)


def _require_columns(frame: pd.DataFrame, required_columns: set[str]) -> None:
    missing_columns = required_columns.difference(frame.columns)
    if missing_columns:
        missing = ", ".join(sorted(missing_columns))
        raise ValueError(f"Required columns are missing: {missing}")


def _require_binary_column(frame: pd.DataFrame, column: str) -> None:
    _require_columns(frame, {column})
    numeric_values = pd.to_numeric(frame[column], errors="coerce")
    if numeric_values.isna().any():
        raise ValueError(f"{column} must not contain missing values.")
    values = set(numeric_values.unique())
    if not values.issubset({0, 1}):
        raise ValueError(f"{column} must contain only 0 or 1.")
