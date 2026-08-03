from __future__ import annotations

from datetime import datetime
from typing import Any, Literal, Mapping

import pandas as pd
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from src.data.postgres_reader import create_database_engine


DEMAND_AVAILABLE_PERIOD_QUERY = text(
    """
    SELECT
        MIN(demand_at) AS earliest_demand_at,
        MAX(demand_at) AS latest_demand_at,
        COUNT(*) AS row_count
    FROM mart.station_demand_5min
    """
)

DEMAND_QUALITY_SUMMARY_QUERY = text(
    """
    SELECT
        MIN(demand_at) AS earliest_demand_at,
        MAX(demand_at) AS latest_demand_at,
        COUNT(*) AS row_count,
        COUNT(DISTINCT station_id) AS station_count,
        COUNT(*) - COUNT(DISTINCT (station_id, demand_at)) AS duplicate_count,
        COUNT(*) FILTER (WHERE station_id IS NULL OR demand_at IS NULL) AS key_null_count,
        COUNT(*) FILTER (WHERE rental_count < 0 OR return_count < 0) AS negative_count,
        COUNT(*) FILTER (
            WHERE net_bike_change IS DISTINCT FROM return_count - rental_count
        ) AS net_mismatch_count,
        COUNT(*) FILTER (
            WHERE BTRIM(station_id) IN ('', 'X')
        ) AS invalid_station_id_row_count,
        COALESCE(
            SUM(rental_count + return_count) FILTER (
                WHERE BTRIM(station_id) IN ('', 'X')
            ),
            0
        ) AS invalid_station_id_activity_count,
        COUNT(*) FILTER (
            WHERE station_name IS NULL AND BTRIM(station_id) NOT IN ('', 'X')
        ) AS missing_station_name_row_count,
        COALESCE(
            SUM(rental_count + return_count) FILTER (
                WHERE station_name IS NULL AND BTRIM(station_id) NOT IN ('', 'X')
            ),
            0
        ) AS missing_station_name_activity_count,
        SUM(rental_count) AS total_rental_count,
        SUM(return_count) AS total_return_count,
        SUM(net_bike_change) AS total_net_bike_change
    FROM mart.station_demand_5min
    WHERE demand_at >= :start_at
      AND demand_at < :end_at
    """
)

DAILY_DEMAND_COVERAGE_QUERY = text(
    """
    SELECT
        demand_at::DATE AS demand_date,
        COUNT(*) AS row_count,
        COUNT(DISTINCT station_id) AS station_count,
        SUM(rental_count) AS rental_count,
        SUM(return_count) AS return_count
    FROM mart.station_demand_5min
    WHERE demand_at >= :start_at
      AND demand_at < :end_at
    GROUP BY demand_at::DATE
    ORDER BY demand_date
    """
)

DEMAND_SAMPLE_QUERY = text(
    """
    SELECT
        station_id,
        station_name,
        demand_at,
        rental_count,
        return_count,
        net_bike_change
    FROM mart.station_demand_5min
    WHERE demand_at >= :start_at
      AND demand_at < :end_at
    ORDER BY demand_at, station_id
    LIMIT :limit
    """
)

HOURLY_DEMAND_PATTERN_QUERY = text(
    """
    WITH daily_hourly AS (
        SELECT
            demand_at::DATE AS demand_date,
            EXTRACT(HOUR FROM demand_at)::INTEGER AS hour_of_day,
            SUM(rental_count) AS rental_count,
            SUM(return_count) AS return_count,
            SUM(net_bike_change) AS net_bike_change
        FROM mart.station_demand_5min
        WHERE demand_at >= :start_at
          AND demand_at < :end_at
        GROUP BY demand_at::DATE, EXTRACT(HOUR FROM demand_at)
    )
    SELECT
        hour_of_day,
        AVG(rental_count)::DOUBLE PRECISION AS average_rental_count,
        AVG(return_count)::DOUBLE PRECISION AS average_return_count,
        AVG(net_bike_change)::DOUBLE PRECISION AS average_net_bike_change,
        COUNT(*) AS observed_day_count
    FROM daily_hourly
    GROUP BY hour_of_day
    ORDER BY hour_of_day
    """
)

WEEKDAY_DEMAND_PATTERN_QUERY = text(
    """
    WITH daily_demand AS (
        SELECT
            demand_at::DATE AS demand_date,
            EXTRACT(ISODOW FROM demand_at)::INTEGER AS weekday_number,
            SUM(rental_count) AS rental_count,
            SUM(return_count) AS return_count,
            SUM(net_bike_change) AS net_bike_change
        FROM mart.station_demand_5min
        WHERE demand_at >= :start_at
          AND demand_at < :end_at
        GROUP BY demand_at::DATE, EXTRACT(ISODOW FROM demand_at)
    )
    SELECT
        weekday_number,
        AVG(rental_count)::DOUBLE PRECISION AS average_rental_count,
        AVG(return_count)::DOUBLE PRECISION AS average_return_count,
        AVG(net_bike_change)::DOUBLE PRECISION AS average_net_bike_change,
        COUNT(*) AS observed_day_count
    FROM daily_demand
    GROUP BY weekday_number
    ORDER BY weekday_number
    """
)


def read_demand_available_period() -> pd.DataFrame:
    return _read_dataframe(DEMAND_AVAILABLE_PERIOD_QUERY, {})


def read_demand_quality_summary(
    start_at: datetime,
    end_at: datetime,
) -> pd.DataFrame:
    _validate_date_range(start_at, end_at)
    return _read_dataframe(
        DEMAND_QUALITY_SUMMARY_QUERY,
        {"start_at": start_at, "end_at": end_at},
    )


def read_demand_sample(
    start_at: datetime,
    end_at: datetime,
    limit: int = 50,
) -> pd.DataFrame:
    _validate_date_range(start_at, end_at)
    _validate_limit(limit)
    return _read_dataframe(
        DEMAND_SAMPLE_QUERY,
        {"start_at": start_at, "end_at": end_at, "limit": limit},
    )


def read_daily_demand_coverage(
    start_at: datetime,
    end_at: datetime,
) -> pd.DataFrame:
    _validate_date_range(start_at, end_at)
    return _read_dataframe(
        DAILY_DEMAND_COVERAGE_QUERY,
        {"start_at": start_at, "end_at": end_at},
    )


def read_hourly_demand_pattern(
    start_at: datetime,
    end_at: datetime,
) -> pd.DataFrame:
    _validate_date_range(start_at, end_at)
    return _read_dataframe(
        HOURLY_DEMAND_PATTERN_QUERY,
        {"start_at": start_at, "end_at": end_at},
    )


def read_weekday_demand_pattern(
    start_at: datetime,
    end_at: datetime,
) -> pd.DataFrame:
    _validate_date_range(start_at, end_at)
    return _read_dataframe(
        WEEKDAY_DEMAND_PATTERN_QUERY,
        {"start_at": start_at, "end_at": end_at},
    )


def read_station_net_change_candidates(
    start_at: datetime,
    end_at: datetime,
    direction: Literal["decrease", "increase"],
    limit: int = 20,
) -> pd.DataFrame:
    _validate_date_range(start_at, end_at)
    _validate_limit(limit)

    order_by = {
        "decrease": "total_net_bike_change ASC",
        "increase": "total_net_bike_change DESC",
    }.get(direction)
    if order_by is None:
        raise ValueError("direction must be either 'decrease' or 'increase'.")

    query = text(
        f"""
        SELECT
            station_id,
            COALESCE(MAX(station_name), station_id) AS station_name,
            SUM(rental_count) AS total_rental_count,
            SUM(return_count) AS total_return_count,
            SUM(net_bike_change) AS total_net_bike_change,
            SUM(rental_count + return_count) AS total_activity_count,
            COUNT(DISTINCT demand_at::DATE) AS observed_day_count
        FROM mart.station_demand_5min
        WHERE demand_at >= :start_at
          AND demand_at < :end_at
          AND BTRIM(station_id) NOT IN ('', 'X')
        GROUP BY station_id
        ORDER BY {order_by}, total_activity_count DESC
        LIMIT :limit
        """
    )
    return _read_dataframe(
        query,
        {"start_at": start_at, "end_at": end_at, "limit": limit},
    )


def _read_dataframe(query, parameters: Mapping[str, Any]) -> pd.DataFrame:
    try:
        with create_database_engine().connect() as connection:
            return pd.read_sql_query(query, connection, params=parameters)
    except SQLAlchemyError as exc:
        raise RuntimeError(
            "Failed to read mart.station_demand_5min. "
            "Check whether PostgreSQL is running and the .env values are correct."
        ) from exc


def _validate_date_range(start_at: datetime, end_at: datetime) -> None:
    if start_at >= end_at:
        raise ValueError("start_at must be earlier than end_at.")


def _validate_limit(limit: int) -> None:
    if limit <= 0:
        raise ValueError("limit must be greater than zero.")
