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
) -> pd.DataFrame:
    try:
        with create_database_engine().connect() as connection:
            return pd.read_sql_query(query, connection, params=parameters)
    except SQLAlchemyError as exc:
        raise RuntimeError(
            "Failed to read mart.seoul_weather_hourly. "
            "Check whether PostgreSQL is running and the .env values are correct."
        ) from exc
