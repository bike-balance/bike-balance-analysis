from __future__ import annotations

from datetime import datetime
from typing import Any, Mapping

import pandas as pd
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from src.data.postgres_reader import create_database_engine


HOURLY_WEATHER_QUERY = text(
    """
    SELECT
        weather_at,
        weather_station_id,
        temperature_c,
        precipitation_mm,
        humidity_pct,
        wind_speed_mps,
        snowfall_cm,
        weather_condition
    FROM mart.seoul_weather_hourly
    WHERE weather_at >= :start_at
      AND weather_at < :end_at
      AND weather_station_id = :weather_station_id
    ORDER BY weather_at
    """
)


HOURLY_FORECAST_AS_OF_QUERY = text(
    """
    WITH target_hours AS (
        SELECT GENERATE_SERIES(
            CAST(:start_at AS TIMESTAMP),
            CAST(:end_at AS TIMESTAMP) - INTERVAL '1 hour',
            INTERVAL '1 hour'
        ) AS forecast_at
    )
    SELECT
        target_hours.forecast_at,
        target_hours.forecast_at
            - MAKE_INTERVAL(hours => :lead_hours) AS prediction_issued_at,
        forecast.forecast_issued_at,
        forecast.grid_x,
        forecast.grid_y,
        forecast.temperature_c,
        forecast.precipitation_mm,
        forecast.precipitation_probability_pct,
        forecast.humidity_pct,
        forecast.wind_speed_mps,
        forecast.snowfall_cm,
        forecast.sky_condition_code,
        forecast.precipitation_type_code,
        forecast.source_category_count,
        EXTRACT(
            EPOCH FROM (
                target_hours.forecast_at - forecast.forecast_issued_at
            )
        ) / 3600 AS forecast_lead_hours
    FROM target_hours
    LEFT JOIN LATERAL (
        SELECT source.*
        FROM mart.seoul_weather_forecast_hourly AS source
        WHERE source.forecast_at = target_hours.forecast_at
          AND source.forecast_issued_at
              <= target_hours.forecast_at
                 - MAKE_INTERVAL(hours => :lead_hours)
          AND source.grid_x = :grid_x
          AND source.grid_y = :grid_y
        ORDER BY source.forecast_issued_at DESC
        LIMIT 1
    ) AS forecast ON TRUE
    ORDER BY target_hours.forecast_at
    """
)

CITYWIDE_HOURLY_DEMAND_WEATHER_QUERY = text(
    """
    WITH complete_dates AS (
        SELECT demand_at::DATE AS demand_date
        FROM mart.station_demand_5min
        WHERE demand_at >= :start_at
          AND demand_at < :end_at
        GROUP BY demand_at::DATE
        HAVING COUNT(DISTINCT demand_at) = 288
    ),
    hourly_demand AS (
        SELECT
            DATE_TRUNC('hour', demand.demand_at) AS demand_at,
            SUM(demand.rental_count)::BIGINT AS rental_count,
            SUM(demand.return_count)::BIGINT AS return_count,
            COUNT(DISTINCT demand.station_id) AS station_count
        FROM mart.station_demand_5min AS demand
        INNER JOIN complete_dates
          ON demand.demand_at::DATE = complete_dates.demand_date
        WHERE demand.demand_at >= :start_at
          AND demand.demand_at < :end_at
          AND BTRIM(demand.station_id) NOT IN ('', 'X')
        GROUP BY DATE_TRUNC('hour', demand.demand_at)
    )
    SELECT
        hourly_demand.demand_at,
        hourly_demand.rental_count,
        hourly_demand.return_count,
        hourly_demand.station_count,
        weather.weather_at,
        weather.weather_station_id,
        weather.temperature_c,
        weather.precipitation_mm,
        weather.humidity_pct,
        weather.wind_speed_mps,
        weather.snowfall_cm
    FROM hourly_demand
    INNER JOIN mart.seoul_weather_hourly AS weather
      ON hourly_demand.demand_at = weather.weather_at
     AND weather.weather_station_id = :weather_station_id
    ORDER BY hourly_demand.demand_at
    """
)


def read_seoul_hourly_weather(
    start_at: datetime,
    end_at: datetime,
    weather_station_id: str = "108",
) -> pd.DataFrame:
    if start_at >= end_at:
        raise ValueError("start_at must be earlier than end_at.")
    if not weather_station_id.strip():
        raise ValueError("weather_station_id must not be empty.")

    return _read_weather_dataframe(
        HOURLY_WEATHER_QUERY,
        {
            "start_at": start_at,
            "end_at": end_at,
            "weather_station_id": weather_station_id,
        },
    )


def read_seoul_hourly_forecast_as_of(
    start_at: datetime,
    end_at: datetime,
    lead_hours: int,
    grid_x: int = 60,
    grid_y: int = 127,
) -> pd.DataFrame:
    if start_at >= end_at:
        raise ValueError("start_at must be earlier than end_at.")
    if lead_hours <= 0:
        raise ValueError("lead_hours must be greater than zero.")
    if grid_x <= 0 or grid_y <= 0:
        raise ValueError("grid_x and grid_y must be greater than zero.")

    return _read_weather_dataframe(
        HOURLY_FORECAST_AS_OF_QUERY,
        {
            "start_at": start_at,
            "end_at": end_at,
            "lead_hours": lead_hours,
            "grid_x": grid_x,
            "grid_y": grid_y,
        },
        source_name="mart.seoul_weather_forecast_hourly",
    )


def read_citywide_hourly_demand_weather(
    start_at: datetime,
    end_at: datetime,
    weather_station_id: str = "108",
) -> pd.DataFrame:
    if start_at >= end_at:
        raise ValueError("start_at must be earlier than end_at.")
    if not weather_station_id.strip():
        raise ValueError("weather_station_id must not be empty.")

    return _read_weather_dataframe(
        CITYWIDE_HOURLY_DEMAND_WEATHER_QUERY,
        {
            "start_at": start_at,
            "end_at": end_at,
            "weather_station_id": weather_station_id,
        },
    )


def _read_weather_dataframe(
    query,
    parameters: Mapping[str, Any],
    source_name: str = "mart.seoul_weather_hourly",
) -> pd.DataFrame:
    try:
        with create_database_engine().connect() as connection:
            return pd.read_sql_query(query, connection, params=parameters)
    except SQLAlchemyError as exc:
        raise RuntimeError(
            f"Failed to read {source_name}. "
            "Check whether PostgreSQL is running and the .env values are correct."
        ) from exc
