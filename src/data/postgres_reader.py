import pandas as pd
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

from src.config.settings import settings


LATEST_STATION_STATUS_QUERY = text(
    """
    SELECT
        station_id,
        station_name,
        parking_bike_count,
        rack_count,
        rack_rate,
        latitude,
        longitude,
        collected_at
    FROM mart.latest_station_status
    ORDER BY parking_bike_count ASC NULLS LAST
    LIMIT :limit
    """
)


def create_database_engine() -> Engine:
    return create_engine(settings.database_url, pool_pre_ping=True)


def read_latest_station_status(limit: int = 1000) -> pd.DataFrame:
    if limit <= 0:
        raise ValueError("limit must be greater than zero.")

    try:
        with create_database_engine().connect() as connection:
            return pd.read_sql_query(
                LATEST_STATION_STATUS_QUERY,
                connection,
                params={"limit": limit},
            )
    except SQLAlchemyError as exc:
        raise RuntimeError(
            "Failed to read mart.latest_station_status. "
            "Check whether PostgreSQL is running and the .env values are correct."
        ) from exc
