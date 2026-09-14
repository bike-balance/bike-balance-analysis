from __future__ import annotations

from datetime import datetime
from typing import Any, Mapping

import pandas as pd
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from src.data.postgres_reader import create_database_engine


TEN_MINUTE_DEMAND_MODEL_QUERY = text(
    """
    WITH profile_dates AS (
        SELECT demand_at::DATE AS demand_date
        FROM mart.station_demand_5min
        WHERE demand_at >= :profile_start
          AND demand_at < :profile_end
        GROUP BY demand_at::DATE
        HAVING COUNT(DISTINCT demand_at) = 288
    ),
    target_dates AS (
        SELECT demand_at::DATE AS demand_date
        FROM mart.station_demand_5min
        WHERE demand_at >= :start_at
          AND demand_at < :end_at
        GROUP BY demand_at::DATE
        HAVING COUNT(DISTINCT demand_at) = 288
    ),
    lag_dates AS (
        SELECT demand_at::DATE + 7 AS target_date
        FROM mart.station_demand_5min
        WHERE demand_at >= :start_at - INTERVAL '7 days'
          AND demand_at < :end_at - INTERVAL '7 days'
        GROUP BY demand_at::DATE
        HAVING COUNT(DISTINCT demand_at) = 288
    ),
    known_stations AS (
        SELECT demand.station_id
        FROM mart.station_demand_5min AS demand
        INNER JOIN profile_dates
          ON demand.demand_at::DATE = profile_dates.demand_date
        WHERE BTRIM(demand.station_id) NOT IN ('', 'X')
        GROUP BY demand.station_id
    ),
    profile_weekday_counts AS (
        SELECT
            EXTRACT(ISODOW FROM demand_date)::INTEGER AS weekday_number,
            COUNT(*) AS observed_day_count
        FROM profile_dates
        GROUP BY EXTRACT(ISODOW FROM demand_date)
    ),
    profile_totals AS (
        SELECT
            demand.station_id,
            EXTRACT(ISODOW FROM demand.demand_at)::INTEGER AS weekday_number,
            EXTRACT(HOUR FROM demand.demand_at)::INTEGER * 6
                + FLOOR(EXTRACT(MINUTE FROM demand.demand_at) / 10)::INTEGER
                AS slot_number,
            SUM(demand.rental_count)::BIGINT AS rental_count,
            SUM(demand.return_count)::BIGINT AS return_count
        FROM mart.station_demand_5min AS demand
        INNER JOIN profile_dates
          ON demand.demand_at::DATE = profile_dates.demand_date
        WHERE BTRIM(demand.station_id) NOT IN ('', 'X')
        GROUP BY 1, 2, 3
    ),
    station_profiles AS (
        SELECT
            stations.station_id,
            weekdays.weekday_number,
            slots.slot_number,
            COALESCE(totals.rental_count, 0)::DOUBLE PRECISION
                / weekdays.observed_day_count AS profile_rental_prediction,
            COALESCE(totals.return_count, 0)::DOUBLE PRECISION
                / weekdays.observed_day_count AS profile_return_prediction
        FROM known_stations AS stations
        CROSS JOIN profile_weekday_counts AS weekdays
        CROSS JOIN GENERATE_SERIES(0, 143) AS slots(slot_number)
        LEFT JOIN profile_totals AS totals
          ON totals.station_id = stations.station_id
         AND totals.weekday_number = weekdays.weekday_number
         AND totals.slot_number = slots.slot_number
    ),
    target_slots AS (
        SELECT
            dates.demand_date
                + MAKE_INTERVAL(mins => slots.slot_number * 10) AS demand_at,
            EXTRACT(ISODOW FROM dates.demand_date)::INTEGER AS weekday_number,
            slots.slot_number
        FROM target_dates AS dates
        CROSS JOIN GENERATE_SERIES(0, 143) AS slots(slot_number)
    ),
    target_demand AS (
        SELECT
            demand.station_id,
            DATE_BIN(
                INTERVAL '10 minutes',
                demand.demand_at,
                TIMESTAMP '2000-01-01'
            ) AS demand_at,
            SUM(demand.rental_count)::INTEGER AS rental_count,
            SUM(demand.return_count)::INTEGER AS return_count
        FROM mart.station_demand_5min AS demand
        INNER JOIN target_dates
          ON demand.demand_at::DATE = target_dates.demand_date
        WHERE BTRIM(demand.station_id) NOT IN ('', 'X')
        GROUP BY 1, 2
    ),
    lag_demand AS (
        SELECT
            demand.station_id,
            DATE_BIN(
                INTERVAL '10 minutes',
                demand.demand_at,
                TIMESTAMP '2000-01-01'
            ) + INTERVAL '7 days' AS demand_at,
            SUM(demand.rental_count)::DOUBLE PRECISION
                AS same_week_rental_prediction,
            SUM(demand.return_count)::DOUBLE PRECISION
                AS same_week_return_prediction
        FROM mart.station_demand_5min AS demand
        WHERE demand.demand_at >= :start_at - INTERVAL '7 days'
          AND demand.demand_at < :end_at - INTERVAL '7 days'
          AND BTRIM(demand.station_id) NOT IN ('', 'X')
        GROUP BY 1, 2
    ),
    weather_as_of AS (
        SELECT
            slots.demand_at,
            forecast.forecast_issued_at,
            forecast.temperature_c,
            forecast.precipitation_mm,
            forecast.precipitation_probability_pct,
            forecast.humidity_pct,
            forecast.wind_speed_mps,
            forecast.snowfall_cm,
            forecast.sky_condition_code,
            forecast.precipitation_type_code,
            EXTRACT(
                EPOCH FROM (
                    DATE_TRUNC('hour', slots.demand_at)
                    - forecast.forecast_issued_at
                )
            ) / 3600 AS forecast_lead_hours
        FROM target_slots AS slots
        LEFT JOIN LATERAL (
            SELECT source.*
            FROM mart.seoul_weather_forecast_hourly AS source
            WHERE source.forecast_at = DATE_TRUNC('hour', slots.demand_at)
              AND source.forecast_issued_at <= slots.demand_at
              AND source.grid_x = :grid_x
              AND source.grid_y = :grid_y
            ORDER BY source.forecast_issued_at DESC
            LIMIT 1
        ) AS forecast ON TRUE
    ),
    candidate_rows AS (
        SELECT
            stations.station_id,
            slots.demand_at,
            slots.weekday_number,
            slots.slot_number,
            COALESCE(actual.rental_count, 0)::INTEGER AS rental_count,
            COALESCE(actual.return_count, 0)::INTEGER AS return_count,
            profiles.profile_rental_prediction,
            profiles.profile_return_prediction,
            COALESCE(lag.same_week_rental_prediction, 0)::DOUBLE PRECISION
                AS same_week_rental_prediction,
            COALESCE(lag.same_week_return_prediction, 0)::DOUBLE PRECISION
                AS same_week_return_prediction,
            lag_date.target_date IS NOT NULL AS same_week_available,
            weather.forecast_issued_at,
            weather.temperature_c,
            weather.precipitation_mm,
            weather.precipitation_probability_pct,
            weather.humidity_pct,
            weather.wind_speed_mps,
            weather.snowfall_cm,
            weather.sky_condition_code,
            weather.precipitation_type_code,
            weather.forecast_lead_hours
        FROM known_stations AS stations
        CROSS JOIN target_slots AS slots
        INNER JOIN station_profiles AS profiles
          ON profiles.station_id = stations.station_id
         AND profiles.weekday_number = slots.weekday_number
         AND profiles.slot_number = slots.slot_number
        LEFT JOIN target_demand AS actual
          ON actual.station_id = stations.station_id
         AND actual.demand_at = slots.demand_at
        LEFT JOIN lag_dates AS lag_date
          ON lag_date.target_date = slots.demand_at::DATE
        LEFT JOIN lag_demand AS lag
          ON lag.station_id = stations.station_id
         AND lag.demand_at = slots.demand_at
        LEFT JOIN weather_as_of AS weather
          ON weather.demand_at = slots.demand_at
    )
    SELECT
        *,
        CASE
            WHEN :sample_percent >= 100 THEN 1.0
            WHEN rental_count + return_count >= :always_include_total_count
                THEN 1.0
            ELSE 100.0 / :sample_percent
        END::DOUBLE PRECISION AS sample_weight
    FROM candidate_rows
    WHERE :sample_percent >= 100
       OR rental_count + return_count >= :always_include_total_count
       OR MOD(
            ABS(HASHTEXT(station_id || '|' || demand_at::TEXT)),
            100
          ) < :sample_percent
    ORDER BY demand_at, station_id
    """
)


def read_ten_minute_demand_model_frame(
    profile_start: datetime,
    profile_end: datetime,
    start_at: datetime,
    end_at: datetime,
    sample_percent: int = 100,
    always_include_total_count: int = 3,
    grid_x: int = 60,
    grid_y: int = 127,
) -> pd.DataFrame:
    if not profile_start < profile_end <= start_at < end_at:
        raise ValueError(
            "The date range must satisfy "
            "profile_start < profile_end <= start_at < end_at."
        )
    if not 1 <= sample_percent <= 100:
        raise ValueError("sample_percent must be between 1 and 100.")
    if always_include_total_count <= 0:
        raise ValueError("always_include_total_count must be greater than zero.")
    if grid_x <= 0 or grid_y <= 0:
        raise ValueError("grid_x and grid_y must be greater than zero.")

    return _read_dataframe(
        TEN_MINUTE_DEMAND_MODEL_QUERY,
        {
            "profile_start": profile_start,
            "profile_end": profile_end,
            "start_at": start_at,
            "end_at": end_at,
            "sample_percent": sample_percent,
            "always_include_total_count": always_include_total_count,
            "grid_x": grid_x,
            "grid_y": grid_y,
        },
    )


def _read_dataframe(query, parameters: Mapping[str, Any]) -> pd.DataFrame:
    try:
        with create_database_engine().connect() as connection:
            return pd.read_sql_query(query, connection, params=parameters)
    except SQLAlchemyError as exc:
        raise RuntimeError(
            "Failed to build the ten-minute demand model frame. "
            "Check the demand and forecast weather marts and the .env settings."
        ) from exc
