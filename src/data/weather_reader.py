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
