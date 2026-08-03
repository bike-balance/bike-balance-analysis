from __future__ import annotations

from collections.abc import Mapping

import numpy as np
import pandas as pd


TARGET_COLUMNS = ("rental_count", "return_count")


def add_calendar_features(frame: pd.DataFrame) -> pd.DataFrame:
    _require_columns(frame, {"station_id", "demand_at", *TARGET_COLUMNS})

    featured = frame.copy()
    featured["demand_at"] = pd.to_datetime(featured["demand_at"])
    if featured.duplicated(["station_id", "demand_at"]).any():
        raise ValueError("station_id and demand_at must be unique.")

    featured["weekday_number"] = featured["demand_at"].dt.isocalendar().day.astype(int)
    featured["hour_of_day"] = featured["demand_at"].dt.hour
    return featured.sort_values(["demand_at", "station_id"]).reset_index(drop=True)


def add_same_week_predictions(frame: pd.DataFrame) -> pd.DataFrame:
    _require_columns(frame, {"station_id", "demand_at", *TARGET_COLUMNS})

    prepared = frame.copy()
    prepared["demand_at"] = pd.to_datetime(prepared["demand_at"])
    history = prepared[["station_id", "demand_at", *TARGET_COLUMNS]].copy()
    history["demand_at"] = history["demand_at"] + pd.Timedelta(days=7)
    history = history.rename(
        columns={
            "rental_count": "same_week_rental_prediction",
            "return_count": "same_week_return_prediction",
        }
    )
    return prepared.merge(
        history,
        on=["station_id", "demand_at"],
        how="left",
        validate="one_to_one",
    )


def fit_weekday_hour_profile(training_frame: pd.DataFrame) -> pd.DataFrame:
    _require_columns(
        training_frame,
        {"station_id", "weekday_number", "hour_of_day", *TARGET_COLUMNS},
    )

    return (
        training_frame.groupby(
            ["station_id", "weekday_number", "hour_of_day"],
            as_index=False,
        )
        .agg(
            weekday_hour_rental_prediction=("rental_count", "mean"),
            weekday_hour_return_prediction=("return_count", "mean"),
        )
    )


def add_weekday_hour_predictions(
    frame: pd.DataFrame,
    profile: pd.DataFrame,
) -> pd.DataFrame:
    join_columns = ["station_id", "weekday_number", "hour_of_day"]
    _require_columns(frame, set(join_columns))
    _require_columns(
        profile,
        {
            *join_columns,
            "weekday_hour_rental_prediction",
            "weekday_hour_return_prediction",
        },
    )
    return frame.merge(profile, on=join_columns, how="left", validate="many_to_one")


def evaluate_predictions(
    frame: pd.DataFrame,
    model_name: str,
    prediction_columns: Mapping[str, str],
) -> pd.DataFrame:
    records = []
    for target_column in TARGET_COLUMNS:
        prediction_column = prediction_columns[target_column]
        _require_columns(frame, {target_column, prediction_column})
        valid_rows = frame[[target_column, prediction_column]].dropna()
        if valid_rows.empty:
            raise ValueError(f"No rows can be evaluated for {model_name}.")

        actual = valid_rows[target_column].to_numpy(dtype=float)
        predicted = valid_rows[prediction_column].to_numpy(dtype=float)
        error = predicted - actual
        absolute_error = np.abs(error)
        actual_total = np.abs(actual).sum()

        records.append(
            {
                "model": model_name,
                "target": target_column,
                "mae": absolute_error.mean(),
                "rmse": np.sqrt(np.mean(np.square(error))),
                "wape": absolute_error.sum() / actual_total if actual_total else np.nan,
                "mean_error": error.mean(),
                "evaluated_row_count": len(valid_rows),
            }
        )

    return pd.DataFrame.from_records(records)


def _require_columns(frame: pd.DataFrame, required_columns: set[str]) -> None:
    missing_columns = required_columns.difference(frame.columns)
    if missing_columns:
        missing = ", ".join(sorted(missing_columns))
        raise ValueError(f"Required columns are missing: {missing}")
