from __future__ import annotations

from datetime import datetime
from typing import Any, Literal, Mapping, Sequence

import pandas as pd
from sqlalchemy import bindparam, text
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


def read_station_period_imbalance(
    start_at: datetime,
    end_at: datetime,
    start_hour: int,
    end_hour: int,
    day_type: Literal["all", "weekday", "weekend"] = "weekday",
    min_observed_days: int = 10,
) -> pd.DataFrame:
    _validate_date_range(start_at, end_at)
    _validate_hour_window(start_hour, end_hour)
    _validate_min_observed_days(min_observed_days)
    day_filter = _resolve_day_type_filter(day_type)

    query = text(
        f"""
        WITH daily_station AS (
            SELECT
                demand_at::DATE AS demand_date,
                station_id,
                MAX(station_name) AS station_name,
                SUM(rental_count) AS rental_count,
                SUM(return_count) AS return_count,
                SUM(net_bike_change) AS net_bike_change
            FROM mart.station_demand_5min
            WHERE demand_at >= :start_at
              AND demand_at < :end_at
              AND EXTRACT(HOUR FROM demand_at) >= :start_hour
              AND EXTRACT(HOUR FROM demand_at) < :end_hour
              AND {day_filter}
              AND BTRIM(station_id) NOT IN ('', 'X')
            GROUP BY demand_at::DATE, station_id
        )
        SELECT
            station_id,
            COALESCE(MAX(station_name), station_id) AS station_name,
            AVG(rental_count)::DOUBLE PRECISION AS average_rental_count,
            AVG(return_count)::DOUBLE PRECISION AS average_return_count,
            AVG(net_bike_change)::DOUBLE PRECISION AS average_net_bike_change,
            SUM(net_bike_change) AS total_net_bike_change,
            SUM(rental_count + return_count) AS total_activity_count,
            COUNT(*) AS observed_day_count,
            COUNT(*) FILTER (WHERE net_bike_change < 0)::DOUBLE PRECISION
                / COUNT(*) AS outflow_day_ratio,
            COUNT(*) FILTER (WHERE net_bike_change > 0)::DOUBLE PRECISION
                / COUNT(*) AS inflow_day_ratio
        FROM daily_station
        GROUP BY station_id
        HAVING COUNT(*) >= :min_observed_days
        ORDER BY ABS(AVG(net_bike_change)) DESC, total_activity_count DESC
        """
    )
    return _read_dataframe(
        query,
        {
            "start_at": start_at,
            "end_at": end_at,
            "start_hour": start_hour,
            "end_hour": end_hour,
            "min_observed_days": min_observed_days,
        },
    )


def read_monthly_station_period_imbalance(
    start_at: datetime,
    end_at: datetime,
    start_hour: int,
    end_hour: int,
    day_type: Literal["all", "weekday", "weekend"] = "weekday",
    min_observed_days_per_month: int = 5,
) -> pd.DataFrame:
    _validate_date_range(start_at, end_at)
    _validate_hour_window(start_hour, end_hour)
    _validate_min_observed_days(min_observed_days_per_month)
    day_filter = _resolve_day_type_filter(day_type)

    query = text(
        f"""
        WITH daily_station AS (
            SELECT
                DATE_TRUNC('month', demand_at)::DATE AS month_start,
                demand_at::DATE AS demand_date,
                station_id,
                MAX(station_name) AS station_name,
                SUM(rental_count) AS rental_count,
                SUM(return_count) AS return_count,
                SUM(net_bike_change) AS net_bike_change
            FROM mart.station_demand_5min
            WHERE demand_at >= :start_at
              AND demand_at < :end_at
              AND EXTRACT(HOUR FROM demand_at) >= :start_hour
              AND EXTRACT(HOUR FROM demand_at) < :end_hour
              AND {day_filter}
              AND BTRIM(station_id) NOT IN ('', 'X')
            GROUP BY
                DATE_TRUNC('month', demand_at)::DATE,
                demand_at::DATE,
                station_id
        )
        SELECT
            month_start,
            station_id,
            COALESCE(MAX(station_name), station_id) AS station_name,
            AVG(rental_count)::DOUBLE PRECISION AS average_rental_count,
            AVG(return_count)::DOUBLE PRECISION AS average_return_count,
            AVG(net_bike_change)::DOUBLE PRECISION AS average_net_bike_change,
            SUM(net_bike_change) AS total_net_bike_change,
            SUM(rental_count + return_count) AS total_activity_count,
            COUNT(*) AS observed_day_count,
            COUNT(*) FILTER (WHERE net_bike_change < 0)::DOUBLE PRECISION
                / COUNT(*) AS outflow_day_ratio,
            COUNT(*) FILTER (WHERE net_bike_change > 0)::DOUBLE PRECISION
                / COUNT(*) AS inflow_day_ratio
        FROM daily_station
        GROUP BY month_start, station_id
        HAVING COUNT(*) >= :min_observed_days_per_month
        ORDER BY
            month_start,
            ABS(AVG(net_bike_change)) DESC,
            total_activity_count DESC
        """
    )
    return _read_dataframe(
        query,
        {
            "start_at": start_at,
            "end_at": end_at,
            "start_hour": start_hour,
            "end_hour": end_hour,
            "min_observed_days_per_month": min_observed_days_per_month,
        },
    )


def read_station_hourly_imbalance(
    start_at: datetime,
    end_at: datetime,
    station_ids: Sequence[str],
    day_type: Literal["all", "weekday", "weekend"] = "weekday",
) -> pd.DataFrame:
    _validate_date_range(start_at, end_at)
    normalized_station_ids = _normalize_station_ids(station_ids)
    day_filter = _resolve_day_type_filter(day_type)

    query = text(
        f"""
        WITH daily_hourly AS (
            SELECT
                demand_at::DATE AS demand_date,
                EXTRACT(HOUR FROM demand_at)::INTEGER AS hour_of_day,
                station_id,
                MAX(station_name) AS station_name,
                SUM(net_bike_change) AS net_bike_change
            FROM mart.station_demand_5min
            WHERE demand_at >= :start_at
              AND demand_at < :end_at
              AND station_id IN :station_ids
              AND {day_filter}
            GROUP BY demand_at::DATE, EXTRACT(HOUR FROM demand_at), station_id
        )
        SELECT
            station_id,
            COALESCE(MAX(station_name), station_id) AS station_name,
            hour_of_day,
            AVG(net_bike_change)::DOUBLE PRECISION AS average_net_bike_change,
            COUNT(*) AS observed_day_count
        FROM daily_hourly
        GROUP BY station_id, hour_of_day
        ORDER BY station_id, hour_of_day
        """
    ).bindparams(bindparam("station_ids", expanding=True))
    return _read_dataframe(
        query,
        {
            "start_at": start_at,
            "end_at": end_at,
            "station_ids": normalized_station_ids,
        },
    )


def read_monthly_station_activity(
    start_at: datetime,
    end_at: datetime,
) -> pd.DataFrame:
    _validate_date_range(start_at, end_at)

    query = text(
        """
        WITH complete_dates AS (
            SELECT demand_at::DATE AS demand_date
            FROM mart.station_demand_5min
            WHERE demand_at >= :start_at
              AND demand_at < :end_at
            GROUP BY demand_at::DATE
            HAVING COUNT(DISTINCT demand_at) = 288
        )
        SELECT
            DATE_TRUNC('month', demand.demand_at)::DATE AS month_start,
            demand.station_id,
            COALESCE(MAX(demand.station_name), demand.station_id) AS station_name,
            SUM(demand.rental_count)::BIGINT AS rental_count,
            SUM(demand.return_count)::BIGINT AS return_count,
            SUM(demand.rental_count + demand.return_count)::BIGINT
                AS total_activity_count,
            COUNT(DISTINCT demand.demand_at::DATE) AS observed_day_count
        FROM mart.station_demand_5min AS demand
        INNER JOIN complete_dates
          ON demand.demand_at::DATE = complete_dates.demand_date
        WHERE demand.demand_at >= :start_at
          AND demand.demand_at < :end_at
          AND BTRIM(demand.station_id) NOT IN ('', 'X')
        GROUP BY DATE_TRUNC('month', demand.demand_at)::DATE, demand.station_id
        ORDER BY month_start, total_activity_count DESC, demand.station_id
        """
    )
    return _read_dataframe(
        query,
        {"start_at": start_at, "end_at": end_at},
    )


def read_top_station_activity(
    start_at: datetime,
    end_at: datetime,
    limit: int = 200,
) -> pd.DataFrame:
    _validate_date_range(start_at, end_at)
    _validate_limit(limit)

    query = text(
        """
        SELECT
            station_id,
            COALESCE(MAX(station_name), station_id) AS station_name,
            SUM(rental_count + return_count) AS total_activity_count
        FROM mart.station_demand_5min
        WHERE demand_at >= :start_at
          AND demand_at < :end_at
          AND BTRIM(station_id) NOT IN ('', 'X')
        GROUP BY station_id
        ORDER BY total_activity_count DESC, station_id
        LIMIT :limit
        """
    )
    return _read_dataframe(
        query,
        {"start_at": start_at, "end_at": end_at, "limit": limit},
    )


def read_station_hourly_demand_series(
    start_at: datetime,
    end_at: datetime,
    station_ids: Sequence[str],
) -> pd.DataFrame:
    _validate_date_range(start_at, end_at)
    normalized_station_ids = _normalize_station_ids(station_ids)

    query = text(
        """
        WITH complete_dates AS (
            SELECT demand_at::DATE AS demand_date
            FROM mart.station_demand_5min
            WHERE demand_at >= :start_at
              AND demand_at < :end_at
            GROUP BY demand_at::DATE
            HAVING COUNT(DISTINCT demand_at) = 288
        ),
        station_names AS (
            SELECT
                station_id,
                COALESCE(MAX(station_name), station_id) AS station_name
            FROM mart.station_demand_5min
            WHERE demand_at >= :start_at
              AND demand_at < :end_at
              AND station_id IN :station_ids
            GROUP BY station_id
        ),
        hourly_demand AS (
            SELECT
                station_id,
                DATE_TRUNC('hour', demand_at) AS demand_at,
                SUM(rental_count) AS rental_count,
                SUM(return_count) AS return_count
            FROM mart.station_demand_5min
            WHERE demand_at >= :start_at
              AND demand_at < :end_at
              AND station_id IN :station_ids
            GROUP BY station_id, DATE_TRUNC('hour', demand_at)
        ),
        hourly_grid AS (
            SELECT
                station_names.station_id,
                station_names.station_name,
                complete_dates.demand_date
                    + MAKE_INTERVAL(hours => hours.hour_of_day) AS demand_at
            FROM station_names
            CROSS JOIN complete_dates
            CROSS JOIN GENERATE_SERIES(0, 23) AS hours(hour_of_day)
        )
        SELECT
            hourly_grid.station_id,
            hourly_grid.station_name,
            hourly_grid.demand_at,
            COALESCE(hourly_demand.rental_count, 0)::BIGINT AS rental_count,
            COALESCE(hourly_demand.return_count, 0)::BIGINT AS return_count
        FROM hourly_grid
        LEFT JOIN hourly_demand
          ON hourly_grid.station_id = hourly_demand.station_id
         AND hourly_grid.demand_at = hourly_demand.demand_at
        ORDER BY hourly_grid.demand_at, hourly_grid.station_id
        """
    ).bindparams(bindparam("station_ids", expanding=True))
    return _read_dataframe(
        query,
        {
            "start_at": start_at,
            "end_at": end_at,
            "station_ids": normalized_station_ids,
        },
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


def _validate_hour_window(start_hour: int, end_hour: int) -> None:
    if not 0 <= start_hour < end_hour <= 24:
        raise ValueError(
            "The hour window must satisfy 0 <= start_hour < end_hour <= 24."
        )


def _validate_min_observed_days(min_observed_days: int) -> None:
    if min_observed_days <= 0:
        raise ValueError("min_observed_days must be greater than zero.")


def _resolve_day_type_filter(
    day_type: Literal["all", "weekday", "weekend"],
) -> str:
    day_filters = {
        "all": "TRUE",
        "weekday": "EXTRACT(ISODOW FROM demand_at) BETWEEN 1 AND 5",
        "weekend": "EXTRACT(ISODOW FROM demand_at) IN (6, 7)",
    }
    try:
        return day_filters[day_type]
    except KeyError as exc:
        raise ValueError(
            "day_type must be one of 'all', 'weekday', or 'weekend'."
        ) from exc


def _normalize_station_ids(station_ids: Sequence[str]) -> list[str]:
    normalized_station_ids = list(dict.fromkeys(station_ids))
    if not normalized_station_ids:
        raise ValueError("station_ids must contain at least one station ID.")
    if any(not station_id or station_id == "X" for station_id in normalized_station_ids):
        raise ValueError("station_ids must contain valid station IDs.")
    return normalized_station_ids
