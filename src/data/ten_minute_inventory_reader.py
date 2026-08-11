from __future__ import annotations

from datetime import datetime

import pandas as pd
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from src.data.postgres_reader import create_database_engine


TEN_MINUTE_INVENTORY_EVALUATION_QUERY = text(
    """
    WITH training_dates AS (
        SELECT demand_at::DATE AS demand_date
        FROM mart.station_demand_5min
        WHERE demand_at >= :training_start
          AND demand_at < :test_start
        GROUP BY demand_at::DATE
        HAVING COUNT(DISTINCT demand_at) = 288
    ),
    evaluation_dates AS (
        SELECT demand_at::DATE AS demand_date
        FROM mart.station_demand_5min
        WHERE demand_at >= :test_start
          AND demand_at < :test_end
        GROUP BY demand_at::DATE
        HAVING COUNT(DISTINCT demand_at) = 288
    ),
    lag_dates AS (
        SELECT demand_at::DATE AS demand_date
        FROM mart.station_demand_5min
        WHERE demand_at >= :lag_start
          AND demand_at < :lag_end
        GROUP BY demand_at::DATE
        HAVING COUNT(DISTINCT demand_at) = 288
    ),
    status_ranked AS (
        SELECT
            station_id,
            station_name,
            parking_bike_count,
            rack_count,
            collected_at,
            DATE_BIN(
                INTERVAL '10 minutes',
                collected_at + INTERVAL '5 minutes',
                TIMESTAMP '2000-01-01'
            ) AS issue_at,
            ROW_NUMBER() OVER (
                PARTITION BY
                    station_id,
                    DATE_BIN(
                        INTERVAL '10 minutes',
                        collected_at + INTERVAL '5 minutes',
                        TIMESTAMP '2000-01-01'
                    )
                ORDER BY
                    ABS(EXTRACT(EPOCH FROM (
                        collected_at - DATE_BIN(
                            INTERVAL '10 minutes',
                            collected_at + INTERVAL '5 minutes',
                            TIMESTAMP '2000-01-01'
                        )
                    ))),
                    collected_at DESC
            ) AS row_number
        FROM staging.bike_station_status_cleaned
        WHERE is_valid
          AND station_id IS NOT NULL
          AND BTRIM(station_id) NOT IN ('', 'X')
          AND collected_at >= :test_start
          AND collected_at < :test_end
    ),
    status_grid AS (
        SELECT
            *,
            ABS(EXTRACT(EPOCH FROM (collected_at - issue_at)))
                AS status_jitter_seconds
        FROM status_ranked
        WHERE row_number = 1
          AND ABS(EXTRACT(EPOCH FROM (collected_at - issue_at)))
                <= :maximum_status_jitter_seconds
    ),
    status_pairs AS (
        SELECT
            current.station_id,
            current.station_name,
            current.issue_at AS prediction_issued_at,
            current.issue_at + INTERVAL '10 minutes' AS forecast_target_at,
            current.collected_at AS source_collected_at,
            target.collected_at AS target_collected_at,
            current.status_jitter_seconds AS source_jitter_seconds,
            target.status_jitter_seconds AS target_jitter_seconds,
            current.parking_bike_count AS current_bike_count,
            target.parking_bike_count AS actual_target_bike_count,
            current.rack_count
        FROM status_grid AS current
        INNER JOIN status_grid AS target
          ON target.station_id = current.station_id
         AND target.issue_at = current.issue_at + INTERVAL '10 minutes'
        WHERE current.issue_at::DATE IN (
            SELECT demand_date FROM evaluation_dates
        )
    ),
    station_scope AS (
        SELECT DISTINCT station_id
        FROM status_pairs
    ),
    first_valid_dates AS (
        SELECT
            demand.station_id,
            MIN(demand.demand_at::DATE) AS first_valid_date
        FROM mart.station_demand_5min AS demand
        INNER JOIN station_scope AS station
          ON station.station_id = demand.station_id
        INNER JOIN training_dates AS dates
          ON dates.demand_date = demand.demand_at::DATE
        WHERE demand.rental_count + demand.return_count > 0
        GROUP BY demand.station_id
    ),
    profile_denominators AS (
        SELECT
            station.station_id,
            EXTRACT(ISODOW FROM dates.demand_date)::INTEGER
                AS weekday_number,
            COUNT(*) AS observed_day_count
        FROM first_valid_dates AS station
        INNER JOIN training_dates AS dates
          ON dates.demand_date >= station.first_valid_date
        GROUP BY station.station_id, EXTRACT(ISODOW FROM dates.demand_date)
    ),
    profile_totals AS (
        SELECT
            demand.station_id,
            EXTRACT(ISODOW FROM demand.demand_at)::INTEGER
                AS weekday_number,
            EXTRACT(HOUR FROM demand.demand_at)::INTEGER * 6
                + FLOOR(EXTRACT(MINUTE FROM demand.demand_at) / 10)::INTEGER
                AS slot_number,
            SUM(demand.rental_count) AS rental_count,
            SUM(demand.return_count) AS return_count
        FROM mart.station_demand_5min AS demand
        INNER JOIN station_scope AS station
          ON station.station_id = demand.station_id
        INNER JOIN training_dates AS dates
          ON dates.demand_date = demand.demand_at::DATE
        WHERE demand.demand_at >= :training_start
          AND demand.demand_at < :test_start
        GROUP BY 1, 2, 3
    ),
    profiles AS (
        SELECT
            totals.station_id,
            totals.weekday_number,
            totals.slot_number,
            totals.rental_count::DOUBLE PRECISION
                / denominator.observed_day_count AS rental_prediction,
            totals.return_count::DOUBLE PRECISION
                / denominator.observed_day_count AS return_prediction,
            denominator.observed_day_count AS profile_day_count
        FROM profile_totals AS totals
        INNER JOIN profile_denominators AS denominator
          ON denominator.station_id = totals.station_id
         AND denominator.weekday_number = totals.weekday_number
    ),
    evaluation_demand AS (
        SELECT
            demand.station_id,
            DATE_BIN(
                INTERVAL '10 minutes',
                demand.demand_at,
                TIMESTAMP '2000-01-01'
            ) AS issue_at,
            SUM(demand.rental_count) AS rental_count,
            SUM(demand.return_count) AS return_count
        FROM mart.station_demand_5min AS demand
        INNER JOIN station_scope AS station
          ON station.station_id = demand.station_id
        WHERE demand.demand_at >= :test_start
          AND demand.demand_at < :test_end
        GROUP BY 1, 2
    ),
    same_week_demand AS (
        SELECT
            demand.station_id,
            DATE_BIN(
                INTERVAL '10 minutes',
                demand.demand_at,
                TIMESTAMP '2000-01-01'
            ) AS issue_at,
            SUM(demand.rental_count) AS rental_count,
            SUM(demand.return_count) AS return_count
        FROM mart.station_demand_5min AS demand
        INNER JOIN station_scope AS station
          ON station.station_id = demand.station_id
        WHERE demand.demand_at >= :lag_start
          AND demand.demand_at < :lag_end
        GROUP BY 1, 2
    )
    SELECT
        pairs.*,
        COALESCE(actual.rental_count, 0)::DOUBLE PRECISION
            AS actual_rental_count,
        COALESCE(actual.return_count, 0)::DOUBLE PRECISION
            AS actual_return_count,
        profile.rental_prediction AS profile_rental_prediction,
        profile.return_prediction AS profile_return_prediction,
        profile.profile_day_count,
        CASE
            WHEN lag_date.demand_date IS NULL THEN NULL
            ELSE COALESCE(same_week.rental_count, 0)::DOUBLE PRECISION
        END AS same_week_rental_prediction,
        CASE
            WHEN lag_date.demand_date IS NULL THEN NULL
            ELSE COALESCE(same_week.return_count, 0)::DOUBLE PRECISION
        END AS same_week_return_prediction,
        lag_date.demand_date IS NOT NULL AS same_week_available
    FROM status_pairs AS pairs
    LEFT JOIN evaluation_demand AS actual
      ON actual.station_id = pairs.station_id
     AND actual.issue_at = pairs.prediction_issued_at
    LEFT JOIN profiles AS profile
      ON profile.station_id = pairs.station_id
     AND profile.weekday_number =
        EXTRACT(ISODOW FROM pairs.prediction_issued_at)::INTEGER
     AND profile.slot_number =
        EXTRACT(HOUR FROM pairs.prediction_issued_at)::INTEGER * 6
        + FLOOR(EXTRACT(MINUTE FROM pairs.prediction_issued_at) / 10)::INTEGER
    LEFT JOIN lag_dates AS lag_date
      ON lag_date.demand_date = pairs.prediction_issued_at::DATE - 7
    LEFT JOIN same_week_demand AS same_week
      ON same_week.station_id = pairs.station_id
     AND same_week.issue_at = pairs.prediction_issued_at - INTERVAL '7 days'
    ORDER BY pairs.prediction_issued_at, pairs.station_id
    """
)


def read_ten_minute_inventory_evaluation(
    training_start: datetime,
    test_start: datetime,
    test_end: datetime,
    maximum_status_jitter_seconds: int = 120,
) -> pd.DataFrame:
    if not training_start < test_start < test_end:
        raise ValueError(
            "The date range must satisfy training_start < test_start < test_end."
        )
    if maximum_status_jitter_seconds < 0:
        raise ValueError("maximum_status_jitter_seconds must not be negative.")

    parameters = {
        "training_start": training_start,
        "test_start": test_start,
        "test_end": test_end,
        "lag_start": test_start - pd.Timedelta(days=7),
        "lag_end": test_end - pd.Timedelta(days=7),
        "maximum_status_jitter_seconds": maximum_status_jitter_seconds,
    }

    try:
        with create_database_engine().connect() as connection:
            frame = pd.read_sql_query(
                TEN_MINUTE_INVENTORY_EVALUATION_QUERY,
                connection,
                params=parameters,
            )
        return _fill_observed_zero_profile_slots(frame)
    except SQLAlchemyError as exc:
        raise RuntimeError(
            "Failed to build the ten-minute inventory evaluation dataset. "
            "Check PostgreSQL connectivity and source table availability."
        ) from exc


def _fill_observed_zero_profile_slots(frame: pd.DataFrame) -> pd.DataFrame:
    if frame.empty:
        return frame

    completed = frame.copy()
    weekday_number = pd.to_datetime(
        completed["prediction_issued_at"]
    ).dt.isocalendar().day
    group_columns = [completed["station_id"], weekday_number]
    profile_day_count = completed.groupby(group_columns)[
        "profile_day_count"
    ].transform("max")

    completed["profile_day_count"] = completed["profile_day_count"].fillna(
        profile_day_count
    )
    has_training_history = profile_day_count.notna()
    profile_columns = [
        "profile_rental_prediction",
        "profile_return_prediction",
    ]
    completed.loc[has_training_history, profile_columns] = completed.loc[
        has_training_history, profile_columns
    ].fillna(0.0)
    return completed
