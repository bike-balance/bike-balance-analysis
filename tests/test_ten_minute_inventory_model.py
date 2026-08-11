from __future__ import annotations

import unittest
from datetime import datetime, timezone

import pandas as pd

from src.data.ten_minute_inventory_reader import (
    _fill_observed_zero_profile_slots,
)
from src.models.ten_minute_inventory_model import (
    add_ten_minute_inventory_predictions,
    calculate_inventory,
    evaluate_ten_minute_inventory_predictions,
    next_ten_minute_boundary,
)


class NextTenMinuteBoundaryTest(unittest.TestCase):
    def test_moves_request_inside_bucket_to_next_boundary(self) -> None:
        current_at = datetime(2026, 8, 11, 14, 5, 37)

        self.assertEqual(
            next_ten_minute_boundary(current_at),
            datetime(2026, 8, 11, 14, 10),
        )

    def test_moves_exact_boundary_to_following_boundary(self) -> None:
        current_at = datetime(2026, 8, 11, 14, 10)

        self.assertEqual(
            next_ten_minute_boundary(current_at),
            datetime(2026, 8, 11, 14, 20),
        )

    def test_rolls_over_to_next_hour(self) -> None:
        current_at = datetime(2026, 8, 11, 14, 59, 59)

        self.assertEqual(
            next_ten_minute_boundary(current_at),
            datetime(2026, 8, 11, 15, 0),
        )

    def test_preserves_timezone(self) -> None:
        current_at = datetime(2026, 8, 11, 14, 11, tzinfo=timezone.utc)

        self.assertEqual(
            next_ten_minute_boundary(current_at).tzinfo,
            timezone.utc,
        )


class InventoryCalculationTest(unittest.TestCase):
    def test_applies_rental_and_return_decomposition(self) -> None:
        self.assertEqual(calculate_inventory(13, 6, 2), 9)

    def test_does_not_return_negative_inventory(self) -> None:
        self.assertEqual(calculate_inventory(2, 5, 1), 0)

    def test_evaluates_baseline_and_flow_predictions(self) -> None:
        frame = pd.DataFrame(
            {
                "station_id": ["ST-1", "ST-2"],
                "prediction_issued_at": pd.to_datetime(
                    ["2026-08-11 14:00", "2026-08-11 14:00"]
                ),
                "forecast_target_at": pd.to_datetime(
                    ["2026-08-11 14:10", "2026-08-11 14:10"]
                ),
                "current_bike_count": [13, 2],
                "actual_target_bike_count": [9, 0],
                "actual_rental_count": [6, 3],
                "actual_return_count": [2, 1],
                "profile_rental_prediction": [6.0, 3.0],
                "profile_return_prediction": [2.0, 1.0],
                "same_week_rental_prediction": [None, None],
                "same_week_return_prediction": [None, None],
            }
        )

        predicted = add_ten_minute_inventory_predictions(frame)
        metrics = evaluate_ten_minute_inventory_predictions(predicted)
        by_model = metrics.set_index("model_name")

        self.assertEqual(predicted["profile_inventory_prediction"].tolist(), [9, 0])
        self.assertEqual(
            by_model.loc["weekday_slot_profile", "inventory_mae"],
            0,
        )
        self.assertEqual(
            by_model.loc["current_value_baseline", "inventory_mae"],
            3,
        )
        self.assertEqual(by_model.loc["same_week_flow", "row_count"], 0)


class ProfileCompletionTest(unittest.TestCase):
    def test_fills_zero_only_when_station_has_training_history(self) -> None:
        frame = pd.DataFrame(
            {
                "station_id": ["KNOWN", "KNOWN", "UNKNOWN"],
                "prediction_issued_at": pd.to_datetime(
                    [
                        "2026-08-03 14:00",
                        "2026-08-03 14:10",
                        "2026-08-03 14:00",
                    ]
                ),
                "profile_day_count": [4.0, None, None],
                "profile_rental_prediction": [1.5, None, None],
                "profile_return_prediction": [0.5, None, None],
            }
        )

        completed = _fill_observed_zero_profile_slots(frame)

        self.assertEqual(completed.loc[1, "profile_rental_prediction"], 0)
        self.assertEqual(completed.loc[1, "profile_return_prediction"], 0)
        self.assertTrue(
            pd.isna(completed.loc[2, "profile_rental_prediction"])
        )


if __name__ == "__main__":
    unittest.main()
