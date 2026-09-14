from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

import numpy as np
import pandas as pd
from sklearn.ensemble import (
    HistGradientBoostingClassifier,
    HistGradientBoostingRegressor,
)


TARGET_COLUMNS = ("rental_count", "return_count")
PROFILE_COLUMNS = (
    "profile_rental_prediction",
    "profile_return_prediction",
)
LAG_COLUMNS = (
    "same_week_rental_prediction",
    "same_week_return_prediction",
    "same_week_available",
)
FORECAST_WEATHER_COLUMNS = (
    "temperature_c",
    "precipitation_mm",
    "precipitation_probability_pct",
    "humidity_pct",
    "wind_speed_mps",
    "snowfall_cm",
    "sky_condition_code",
    "precipitation_type_code",
)
DERIVED_FEATURE_COLUMNS = {
    "slot_number",
    "weekday_number",
    "is_weekend",
    "days_since_training_start",
    "day_of_year_sin",
    "day_of_year_cos",
}
BASE_FEATURE_COLUMNS = (
    "slot_number",
    "weekday_number",
    "is_weekend",
    "days_since_training_start",
    "day_of_year_sin",
    "day_of_year_cos",
    *PROFILE_COLUMNS,
    *LAG_COLUMNS,
)


@dataclass
class TenMinuteDemandModels:
    feature_columns: tuple[str, ...]
    training_start: datetime
    rental_model: HistGradientBoostingRegressor
    return_model: HistGradientBoostingRegressor
    training_row_count: int


@dataclass
class HurdleTargetModels:
    occurrence_model: HistGradientBoostingClassifier
    positive_count_model: HistGradientBoostingRegressor


@dataclass
class TenMinuteHurdleModels:
    feature_columns: tuple[str, ...]
    training_start: datetime
    rental_models: HurdleTargetModels
    return_models: HurdleTargetModels
    training_row_count: int


def fit_ten_minute_demand_models(
    training_frame: pd.DataFrame,
    random_state: int = 42,
) -> TenMinuteDemandModels:
    weather_columns = tuple(
        column
        for column in FORECAST_WEATHER_COLUMNS
        if column in training_frame and training_frame[column].notna().any()
    )
    required_columns = {
        "station_id",
        "demand_at",
        *TARGET_COLUMNS,
        *PROFILE_COLUMNS,
        *LAG_COLUMNS,
    }
    _require_columns(training_frame, required_columns)

    prepared = training_frame.dropna(subset=[*TARGET_COLUMNS, *PROFILE_COLUMNS]).copy()
    if prepared.empty:
        raise ValueError("No complete rows are available for model training.")

    for target_column in TARGET_COLUMNS:
        target = pd.to_numeric(prepared[target_column], errors="raise")
        if (target < 0).any():
            raise ValueError(f"{target_column} must not contain negative values.")

    training_start = pd.to_datetime(prepared["demand_at"]).min().to_pydatetime()
    feature_columns = (*BASE_FEATURE_COLUMNS, *weather_columns)
    features = _build_features(prepared, training_start, feature_columns)
    sample_weight = _read_sample_weight(prepared)

    model_parameters = {
        "loss": "poisson",
        "learning_rate": 0.07,
        "max_iter": 180,
        "max_leaf_nodes": 31,
        "min_samples_leaf": 120,
        "l2_regularization": 1.5,
        "categorical_features": ["slot_number", "weekday_number", "is_weekend"],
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

    return TenMinuteDemandModels(
        feature_columns=feature_columns,
        training_start=training_start,
        rental_model=rental_model,
        return_model=return_model,
        training_row_count=len(prepared),
    )


def fit_ten_minute_hurdle_models(
    training_frame: pd.DataFrame,
    random_state: int = 42,
) -> TenMinuteHurdleModels:
    weather_columns = tuple(
        column
        for column in FORECAST_WEATHER_COLUMNS
        if column in training_frame and training_frame[column].notna().any()
    )
    _require_columns(
        training_frame,
        {
            "station_id",
            "demand_at",
            *TARGET_COLUMNS,
            *PROFILE_COLUMNS,
            *LAG_COLUMNS,
        },
    )
    prepared = training_frame.dropna(subset=[*TARGET_COLUMNS, *PROFILE_COLUMNS]).copy()
    if prepared.empty:
        raise ValueError("No complete rows are available for hurdle model training.")

    for target_column in TARGET_COLUMNS:
        target = pd.to_numeric(prepared[target_column], errors="raise")
        if (target < 0).any():
            raise ValueError(f"{target_column} must not contain negative values.")
        if target.eq(0).all() or target.gt(0).all():
            raise ValueError(
                f"{target_column} must contain both zero and positive values."
            )

    training_start = pd.to_datetime(prepared["demand_at"]).min().to_pydatetime()
    feature_columns = (*BASE_FEATURE_COLUMNS, *weather_columns)
    features = _build_features(prepared, training_start, feature_columns)
    sample_weight = _read_sample_weight(prepared)

    return TenMinuteHurdleModels(
        feature_columns=feature_columns,
        training_start=training_start,
        rental_models=_fit_hurdle_target(
            features,
            prepared["rental_count"],
            sample_weight,
            random_state,
        ),
        return_models=_fit_hurdle_target(
            features,
            prepared["return_count"],
            sample_weight,
            random_state + 1,
        ),
        training_row_count=len(prepared),
    )


def add_ten_minute_demand_predictions(
    frame: pd.DataFrame,
    models: TenMinuteDemandModels,
) -> pd.DataFrame:
    source_columns = set(models.feature_columns).difference(DERIVED_FEATURE_COLUMNS)
    _require_columns(frame, {"demand_at", *source_columns})
    features = _build_features(
        frame,
        models.training_start,
        models.feature_columns,
    )

    predicted = add_ten_minute_demand_baselines(frame)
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


def add_ten_minute_hurdle_predictions(
    frame: pd.DataFrame,
    models: TenMinuteHurdleModels,
    occurrence_threshold: float = 0.5,
) -> pd.DataFrame:
    if not 0 < occurrence_threshold < 1:
        raise ValueError("occurrence_threshold must be between 0 and 1.")
    source_columns = set(models.feature_columns).difference(DERIVED_FEATURE_COLUMNS)
    _require_columns(frame, {"demand_at", *source_columns})
    features = _build_features(
        frame,
        models.training_start,
        models.feature_columns,
    )

    predicted = add_ten_minute_demand_baselines(frame)
    for target_name, target_models in (
        ("rental", models.rental_models),
        ("return", models.return_models),
    ):
        occurrence_probability = target_models.occurrence_model.predict_proba(
            features
        )[:, 1]
        positive_count = np.clip(
            target_models.positive_count_model.predict(features),
            a_min=1,
            a_max=None,
        )
        predicted[f"hurdle_{target_name}_probability"] = occurrence_probability
        predicted[f"hurdle_{target_name}_positive_count"] = positive_count
        predicted[f"hurdle_expected_{target_name}_prediction"] = (
            occurrence_probability * positive_count
        )
        predicted[f"hurdle_threshold_{target_name}_prediction"] = np.where(
            occurrence_probability >= occurrence_threshold,
            positive_count,
            0.0,
        )
    return predicted


def add_ten_minute_demand_baselines(
    frame: pd.DataFrame,
    lag_weight: float = 0.25,
    guard_threshold: float = 5.0,
) -> pd.DataFrame:
    if not 0 <= lag_weight <= 1:
        raise ValueError("lag_weight must be between 0 and 1.")
    if guard_threshold < 0:
        raise ValueError("guard_threshold must not be negative.")
    _require_columns(frame, {*PROFILE_COLUMNS, *LAG_COLUMNS})

    predicted = frame.copy()
    predicted["zero_rental_baseline"] = 0.0
    predicted["zero_return_baseline"] = 0.0
    lag_available = predicted["same_week_available"].fillna(False).astype(bool)
    for target_name in ("rental", "return"):
        profile = pd.to_numeric(
            predicted[f"profile_{target_name}_prediction"],
            errors="coerce",
        ).fillna(0.0)
        lag = pd.to_numeric(
            predicted[f"same_week_{target_name}_prediction"],
            errors="coerce",
        ).fillna(0.0)
        blended = lag * lag_weight + profile * (1 - lag_weight)
        predicted[f"profile_{target_name}_baseline"] = profile
        predicted[f"lag_profile_{target_name}_baseline"] = np.where(
            ~lag_available,
            profile,
            np.where(lag >= guard_threshold, lag, blended),
        )
    return predicted


def evaluate_ten_minute_demand_predictions(
    frame: pd.DataFrame,
    peak_threshold: int = 3,
) -> pd.DataFrame:
    if peak_threshold <= 0:
        raise ValueError("peak_threshold must be greater than zero.")
    _require_columns(frame, {"rental_count", "return_count"})

    model_columns = {
        "zero_flow_current_value": (
            "zero_rental_baseline",
            "zero_return_baseline",
        ),
        "weekday_slot_profile": (
            "profile_rental_baseline",
            "profile_return_baseline",
        ),
        "lag_profile_blend": (
            "lag_profile_rental_baseline",
            "lag_profile_return_baseline",
        ),
        "poisson_gradient_boosting": (
            "model_rental_prediction",
            "model_return_prediction",
        ),
        "hurdle_expected_value": (
            "hurdle_expected_rental_prediction",
            "hurdle_expected_return_prediction",
        ),
        "hurdle_probability_threshold": (
            "hurdle_threshold_rental_prediction",
            "hurdle_threshold_return_prediction",
        ),
    }
    actual_rental = pd.to_numeric(frame["rental_count"], errors="coerce")
    actual_return = pd.to_numeric(frame["return_count"], errors="coerce")
    actual_total = actual_rental + actual_return
    active_mask = actual_total > 0
    peak_mask = actual_total >= peak_threshold
    metrics: list[dict[str, float | int | str]] = []

    for model_name, (rental_column, return_column) in model_columns.items():
        if rental_column not in frame or return_column not in frame:
            continue
        available = frame[[rental_column, return_column]].notna().all(axis=1)
        if not available.any():
            continue
        rental_prediction = pd.to_numeric(
            frame.loc[available, rental_column], errors="raise"
        )
        return_prediction = pd.to_numeric(
            frame.loc[available, return_column], errors="raise"
        )
        rental_error = (
            actual_rental.loc[available] - rental_prediction
        ).abs()
        return_error = (
            actual_return.loc[available] - return_prediction
        ).abs()
        combined_error = (rental_error + return_error) / 2
        actual_net_change = (
            actual_return.loc[available] - actual_rental.loc[available]
        )
        predicted_net_change = return_prediction - rental_prediction
        net_change_error = (actual_net_change - predicted_net_change).abs()
        available_active = active_mask.loc[available]
        available_peak = peak_mask.loc[available]
        actual_volume = actual_total.loc[available].sum()
        absolute_volume_error = (rental_error + return_error).sum()

        metrics.append(
            {
                "model_name": model_name,
                "row_count": int(available.sum()),
                "rental_mae": float(rental_error.mean()),
                "return_mae": float(return_error.mean()),
                "combined_mae": float(combined_error.mean()),
                "net_change_mae": float(net_change_error.mean()),
                "active_interval_mae": _masked_mean(
                    combined_error,
                    available_active,
                ),
                "active_net_change_mae": _masked_mean(
                    net_change_error,
                    available_active,
                ),
                "peak_interval_mae": _masked_mean(
                    combined_error,
                    available_peak,
                ),
                "peak_net_change_mae": _masked_mean(
                    net_change_error,
                    available_peak,
                ),
                "volume_wape": (
                    float(absolute_volume_error / actual_volume)
                    if actual_volume > 0
                    else np.nan
                ),
                "predicted_volume_bias": float(
                    (
                        rental_prediction.sum()
                        + return_prediction.sum()
                        - actual_volume
                    )
                    / max(actual_volume, 1)
                ),
            }
        )

    return pd.DataFrame(metrics).sort_values(
        ["combined_mae", "model_name"]
    ).reset_index(drop=True)


def evaluate_hurdle_probability_thresholds(
    frame: pd.DataFrame,
    thresholds: tuple[float, ...] = (0.1, 0.2, 0.3, 0.4, 0.5),
    peak_threshold: int = 3,
) -> pd.DataFrame:
    _require_columns(
        frame,
        {
            "hurdle_rental_probability",
            "hurdle_return_probability",
            "hurdle_rental_positive_count",
            "hurdle_return_positive_count",
        },
    )
    if not thresholds:
        raise ValueError("thresholds must contain at least one value.")

    threshold_metrics = []
    for threshold in thresholds:
        if not 0 < threshold < 1:
            raise ValueError("Every threshold must be between 0 and 1.")
        candidate = frame.copy()
        for target_name in ("rental", "return"):
            candidate[f"hurdle_threshold_{target_name}_prediction"] = np.where(
                candidate[f"hurdle_{target_name}_probability"] >= threshold,
                candidate[f"hurdle_{target_name}_positive_count"],
                0.0,
            )
        metrics = evaluate_ten_minute_demand_predictions(
            candidate,
            peak_threshold=peak_threshold,
        )
        selected = metrics.loc[
            metrics["model_name"] == "hurdle_probability_threshold"
        ].iloc[0].to_dict()
        selected["occurrence_threshold"] = threshold
        threshold_metrics.append(selected)

    columns = [
        "occurrence_threshold",
        "row_count",
        "rental_mae",
        "return_mae",
        "combined_mae",
        "net_change_mae",
        "active_interval_mae",
        "active_net_change_mae",
        "peak_interval_mae",
        "peak_net_change_mae",
        "volume_wape",
        "predicted_volume_bias",
    ]
    return pd.DataFrame(threshold_metrics).loc[:, columns]


def evaluate_hurdle_profile_blends(
    frame: pd.DataFrame,
    model_weights: tuple[float, ...] = (0.25, 0.5, 0.75, 1.0),
    peak_threshold: int = 3,
) -> pd.DataFrame:
    _require_columns(
        frame,
        {
            "profile_rental_baseline",
            "profile_return_baseline",
            "hurdle_expected_rental_prediction",
            "hurdle_expected_return_prediction",
        },
    )
    if not model_weights:
        raise ValueError("model_weights must contain at least one value.")

    blend_metrics = []
    for model_weight in model_weights:
        if not 0 <= model_weight <= 1:
            raise ValueError("Every model weight must be between 0 and 1.")
        candidate = frame.copy()
        for target_name in ("rental", "return"):
            candidate[f"model_{target_name}_prediction"] = (
                candidate[f"hurdle_expected_{target_name}_prediction"]
                * model_weight
                + candidate[f"profile_{target_name}_baseline"]
                * (1 - model_weight)
            )
        metrics = evaluate_ten_minute_demand_predictions(
            candidate,
            peak_threshold=peak_threshold,
        )
        selected = metrics.loc[
            metrics["model_name"] == "poisson_gradient_boosting"
        ].iloc[0].to_dict()
        selected["model_weight"] = model_weight
        blend_metrics.append(selected)

    columns = [
        "model_weight",
        "row_count",
        "rental_mae",
        "return_mae",
        "combined_mae",
        "net_change_mae",
        "active_interval_mae",
        "active_net_change_mae",
        "peak_interval_mae",
        "peak_net_change_mae",
        "volume_wape",
        "predicted_volume_bias",
    ]
    return pd.DataFrame(blend_metrics).loc[:, columns]


def evaluate_hurdle_profile_gates(
    frame: pd.DataFrame,
    gate_thresholds: tuple[float, ...] = (0.3, 0.4, 0.5),
    model_weights: tuple[float, ...] = (0.5, 1.0),
    peak_threshold: int = 3,
) -> pd.DataFrame:
    _require_columns(
        frame,
        {
            "profile_rental_baseline",
            "profile_return_baseline",
            "hurdle_rental_probability",
            "hurdle_return_probability",
            "hurdle_expected_rental_prediction",
            "hurdle_expected_return_prediction",
        },
    )
    if not gate_thresholds or not model_weights:
        raise ValueError("Gate thresholds and model weights must not be empty.")

    gate_metrics = []
    for gate_threshold in gate_thresholds:
        if not 0 < gate_threshold < 1:
            raise ValueError("Every gate threshold must be between 0 and 1.")
        for model_weight in model_weights:
            if not 0 <= model_weight <= 1:
                raise ValueError("Every model weight must be between 0 and 1.")
            candidate = frame.copy()
            for target_name in ("rental", "return"):
                profile = candidate[f"profile_{target_name}_baseline"]
                model_prediction = (
                    candidate[f"hurdle_expected_{target_name}_prediction"]
                    * model_weight
                    + profile * (1 - model_weight)
                )
                candidate[f"model_{target_name}_prediction"] = np.where(
                    candidate[f"hurdle_{target_name}_probability"]
                    >= gate_threshold,
                    model_prediction,
                    profile,
                )
            metrics = evaluate_ten_minute_demand_predictions(
                candidate,
                peak_threshold=peak_threshold,
            )
            selected = metrics.loc[
                metrics["model_name"] == "poisson_gradient_boosting"
            ].iloc[0].to_dict()
            selected["gate_threshold"] = gate_threshold
            selected["model_weight"] = model_weight
            gate_metrics.append(selected)

    columns = [
        "gate_threshold",
        "model_weight",
        "row_count",
        "rental_mae",
        "return_mae",
        "combined_mae",
        "net_change_mae",
        "active_interval_mae",
        "active_net_change_mae",
        "peak_interval_mae",
        "peak_net_change_mae",
        "volume_wape",
        "predicted_volume_bias",
    ]
    return pd.DataFrame(gate_metrics).loc[:, columns]


def _fit_hurdle_target(
    features: pd.DataFrame,
    target: pd.Series,
    sample_weight: np.ndarray | None,
    random_state: int,
) -> HurdleTargetModels:
    categorical_features = ["slot_number", "weekday_number", "is_weekend"]
    occurrence_model = HistGradientBoostingClassifier(
        loss="log_loss",
        learning_rate=0.07,
        max_iter=160,
        max_leaf_nodes=31,
        min_samples_leaf=120,
        l2_regularization=1.5,
        categorical_features=categorical_features,
        early_stopping=False,
        random_state=random_state,
    )
    occurrence_target = pd.to_numeric(target, errors="raise").gt(0)
    occurrence_model.fit(
        features,
        occurrence_target,
        sample_weight=sample_weight,
    )

    positive_mask = occurrence_target.to_numpy()
    positive_sample_weight = (
        sample_weight[positive_mask] if sample_weight is not None else None
    )
    positive_count_model = HistGradientBoostingRegressor(
        loss="poisson",
        learning_rate=0.07,
        max_iter=160,
        max_leaf_nodes=31,
        min_samples_leaf=80,
        l2_regularization=1.5,
        categorical_features=categorical_features,
        early_stopping=False,
        random_state=random_state,
    )
    positive_count_model.fit(
        features.loc[positive_mask],
        pd.to_numeric(target.loc[positive_mask], errors="raise"),
        sample_weight=positive_sample_weight,
    )
    return HurdleTargetModels(
        occurrence_model=occurrence_model,
        positive_count_model=positive_count_model,
    )


def _build_features(
    frame: pd.DataFrame,
    training_start: datetime,
    feature_columns: tuple[str, ...],
) -> pd.DataFrame:
    demand_at = pd.to_datetime(frame["demand_at"])
    weekday_number = demand_at.dt.isocalendar().day.astype(int)
    day_of_year = demand_at.dt.dayofyear
    slot_number = demand_at.dt.hour * 6 + demand_at.dt.minute // 10
    features = pd.DataFrame(
        {
            "slot_number": pd.Categorical(slot_number, categories=range(144)),
            "weekday_number": pd.Categorical(
                weekday_number,
                categories=range(1, 8),
            ),
            "is_weekend": pd.Categorical(
                (weekday_number >= 6).astype(int),
                categories=(0, 1),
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
    source_columns = set(feature_columns).difference(DERIVED_FEATURE_COLUMNS)
    for column in source_columns:
        features[column] = pd.to_numeric(frame[column], errors="coerce")
    return features.loc[:, feature_columns]


def _read_sample_weight(frame: pd.DataFrame) -> np.ndarray | None:
    if "sample_weight" not in frame:
        return None
    sample_weight = pd.to_numeric(frame["sample_weight"], errors="raise").to_numpy(
        dtype=float
    )
    if not np.isfinite(sample_weight).all() or (sample_weight <= 0).any():
        raise ValueError("sample_weight must contain finite positive values.")
    return sample_weight


def _masked_mean(values: pd.Series, mask: pd.Series) -> float:
    selected = values.loc[mask]
    return float(selected.mean()) if not selected.empty else np.nan


def _require_columns(frame: pd.DataFrame, required_columns: set[str]) -> None:
    missing_columns = required_columns.difference(frame.columns)
    if missing_columns:
        missing = ", ".join(sorted(missing_columns))
        raise ValueError(f"Required columns are missing: {missing}")
