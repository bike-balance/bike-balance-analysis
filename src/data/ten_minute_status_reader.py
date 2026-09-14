from __future__ import annotations

from datetime import datetime
from typing import Any, Mapping

import pandas as pd
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from src.data.postgres_reader import create_database_engine


TEN_MINUTE_STATUS_MODEL_QUERY = text(
    """
    WITH status_ranked AS (
        SELECT
            station_id,
            station_name,
            parking_bike_count,
            rack_count,
            rack_rate,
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
          AND collected_at >= :start_at - INTERVAL '30 minutes'
          AND collected_at < :end_at + INTERVAL '20 minutes'
    ),
    status_grid AS (
        SELECT
            *,
            ABS(EXTRACT(EPOCH FROM (collected_at - issue_at)))
                AS jitter_seconds
        FROM status_ranked
        WHERE row_number = 1
          AND ABS(EXTRACT(EPOCH FROM (collected_at - issue_at)))
                <= :maximum_status_jitter_seconds
    )
    SELECT
        current.station_id,
        current.station_name,
        current.issue_at AS prediction_issued_at,
        target.issue_at AS forecast_target_at,
        current.collected_at AS source_collected_at,
        target.collected_at AS target_collected_at,
        current.jitter_seconds AS source_jitter_seconds,
        target.jitter_seconds AS target_jitter_seconds,
        two_steps_back.parking_bike_count AS two_steps_back_bike_count,
        previous.parking_bike_count AS previous_bike_count,
        current.parking_bike_count AS current_bike_count,
        target.parking_bike_count AS actual_target_bike_count,
        current.rack_count,
        current.rack_rate,
        current.parking_bike_count - previous.parking_bike_count
            AS recent_bike_change,
        previous.parking_bike_count - two_steps_back.parking_bike_count
            AS previous_bike_change,
        target.parking_bike_count - current.parking_bike_count
            AS actual_bike_change
    FROM status_grid AS current
    INNER JOIN status_grid AS previous
      ON previous.station_id = current.station_id
     AND previous.issue_at = current.issue_at - INTERVAL '10 minutes'
    INNER JOIN status_grid AS two_steps_back
      ON two_steps_back.station_id = current.station_id
     AND two_steps_back.issue_at = current.issue_at - INTERVAL '20 minutes'
    INNER JOIN status_grid AS target
      ON target.station_id = current.station_id
     AND target.issue_at = current.issue_at + INTERVAL '10 minutes'
    WHERE current.issue_at >= :start_at
      AND current.issue_at < :end_at
    ORDER BY current.issue_at, current.station_id
    """
)


def read_ten_minute_status_model_frame(
    start_at: datetime,
    end_at: datetime,
    maximum_status_jitter_seconds: int = 120,
) -> pd.DataFrame:
    if start_at >= end_at:
        raise ValueError("start_at must be earlier than end_at.")
    if maximum_status_jitter_seconds < 0:
        raise ValueError("maximum_status_jitter_seconds must not be negative.")

    return _read_dataframe(
        TEN_MINUTE_STATUS_MODEL_QUERY,
        {
            "start_at": start_at,
            "end_at": end_at,
            "maximum_status_jitter_seconds": maximum_status_jitter_seconds,
        },
    )


def _read_dataframe(query, parameters: Mapping[str, Any]) -> pd.DataFrame:
    try:
        with create_database_engine().connect() as connection:
            return pd.read_sql_query(query, connection, params=parameters)
    except SQLAlchemyError as exc:
        raise RuntimeError(
            "Failed to read ten-minute station status sequences. "
            "Check staging.bike_station_status_cleaned and the .env settings."
        ) from exc
