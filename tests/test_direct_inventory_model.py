import unittest

import numpy as np
import pandas as pd

from src.models.direct_inventory_model import (
    add_direct_inventory_predictions,
    evaluate_direct_inventory_predictions,
    fit_direct_inventory_model,
)


class DirectInventoryModelTest(unittest.TestCase):
    def test_model_predicts_nonnegative_inventory_and_compares_baselines(self) -> None:
        training = _build_status_frame()

        model = fit_direct_inventory_model(training)
        predicted = add_direct_inventory_predictions(training, model)
        metrics = evaluate_direct_inventory_predictions(predicted)

        self.assertEqual(model.training_row_count, len(training))
        self.assertTrue((predicted["direct_model_prediction"] >= 0).all())
        self.assertIn("current_value", set(metrics["model_name"]))
        self.assertIn("direct_gradient_boosting", set(metrics["model_name"]))

    def test_invalid_target_clip_is_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "greater than zero"):
            fit_direct_inventory_model(_build_status_frame(), target_clip=0)


def _build_status_frame(row_count: int = 500) -> pd.DataFrame:
    issued_at = pd.date_range("2026-08-01", periods=row_count, freq="10min")
    current = 10 + np.sin(np.arange(row_count) / 10)
    recent_change = np.where(np.arange(row_count) % 8 == 0, -1.0, 0.0)
    previous_change = np.where(np.arange(row_count) % 11 == 0, 1.0, 0.0)
    actual_change = np.where(recent_change < 0, -1.0, 0.0)
    return pd.DataFrame(
        {
            "station_id": [f"ST-{index % 20:04d}" for index in range(row_count)],
            "prediction_issued_at": issued_at,
            "current_bike_count": current,
            "rack_count": 20,
            "rack_rate": current / 20 * 100,
            "recent_bike_change": recent_change,
            "previous_bike_change": previous_change,
            "actual_bike_change": actual_change,
            "actual_target_bike_count": current + actual_change,
        }
    )


if __name__ == "__main__":
    unittest.main()
