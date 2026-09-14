import unittest

import numpy as np
import pandas as pd

from src.models.ten_minute_demand_model import (
    add_ten_minute_demand_baselines,
    add_ten_minute_demand_predictions,
    add_ten_minute_hurdle_predictions,
    evaluate_hurdle_probability_thresholds,
    evaluate_hurdle_profile_blends,
    evaluate_hurdle_profile_gates,
    evaluate_ten_minute_demand_predictions,
    fit_ten_minute_demand_models,
    fit_ten_minute_hurdle_models,
)


class TenMinuteDemandModelTest(unittest.TestCase):
    def test_baseline_uses_profile_when_same_week_is_unavailable(self) -> None:
        frame = pd.DataFrame(
            {
                "profile_rental_prediction": [2.0],
                "profile_return_prediction": [1.0],
                "same_week_rental_prediction": [10.0],
                "same_week_return_prediction": [10.0],
                "same_week_available": [False],
            }
        )

        predicted = add_ten_minute_demand_baselines(frame)

        self.assertEqual(predicted.loc[0, "lag_profile_rental_baseline"], 2.0)
        self.assertEqual(predicted.loc[0, "lag_profile_return_baseline"], 1.0)

    def test_models_fit_and_return_nonnegative_predictions(self) -> None:
        training = _build_training_frame()

        models = fit_ten_minute_demand_models(training)
        predicted = add_ten_minute_demand_predictions(training, models)

        self.assertEqual(models.training_row_count, len(training))
        self.assertTrue((predicted["model_rental_prediction"] >= 0).all())
        self.assertTrue((predicted["model_return_prediction"] >= 0).all())

    def test_evaluation_returns_all_comparison_models(self) -> None:
        training = _build_training_frame()
        models = fit_ten_minute_demand_models(training)
        predicted = add_ten_minute_demand_predictions(training, models)

        metrics = evaluate_ten_minute_demand_predictions(predicted)

        self.assertEqual(
            set(metrics["model_name"]),
            {
                "zero_flow_current_value",
                "weekday_slot_profile",
                "lag_profile_blend",
                "poisson_gradient_boosting",
            },
        )
        self.assertTrue(np.isfinite(metrics["combined_mae"]).all())

    def test_hurdle_models_predict_probability_and_expected_count(self) -> None:
        training = _build_training_frame()

        models = fit_ten_minute_hurdle_models(training)
        predicted = add_ten_minute_hurdle_predictions(training, models)
        metrics = evaluate_ten_minute_demand_predictions(predicted)

        self.assertTrue(
            predicted["hurdle_rental_probability"].between(0, 1).all()
        )
        self.assertTrue(
            (predicted["hurdle_expected_rental_prediction"] >= 0).all()
        )
        self.assertIn("hurdle_expected_value", set(metrics["model_name"]))
        self.assertIn(
            "hurdle_probability_threshold",
            set(metrics["model_name"]),
        )

        thresholds = evaluate_hurdle_probability_thresholds(
            predicted,
            thresholds=(0.2, 0.5),
        )
        self.assertEqual(list(thresholds["occurrence_threshold"]), [0.2, 0.5])

        blends = evaluate_hurdle_profile_blends(
            predicted,
            model_weights=(0.25, 0.75),
        )
        self.assertEqual(list(blends["model_weight"]), [0.25, 0.75])

        gates = evaluate_hurdle_profile_gates(
            predicted,
            gate_thresholds=(0.3, 0.5),
            model_weights=(0.5,),
        )
        self.assertEqual(list(gates["gate_threshold"]), [0.3, 0.5])

    def test_negative_target_is_rejected(self) -> None:
        training = _build_training_frame()
        training.loc[0, "rental_count"] = -1

        with self.assertRaisesRegex(ValueError, "must not contain negative"):
            fit_ten_minute_demand_models(training)


def _build_training_frame(row_count: int = 500) -> pd.DataFrame:
    demand_at = pd.date_range("2026-01-01", periods=row_count, freq="10min")
    slot = demand_at.hour * 6 + demand_at.minute // 10
    weekday = demand_at.dayofweek
    profile_rental = 0.2 + (slot % 12 == 0).astype(float) * 1.5
    profile_return = 0.1 + (slot % 15 == 0).astype(float) * 1.2
    return pd.DataFrame(
        {
            "station_id": [f"ST-{index % 10:04d}" for index in range(row_count)],
            "demand_at": demand_at,
            "rental_count": np.floor(profile_rental + (weekday < 5) * 0.4),
            "return_count": np.floor(profile_return + (weekday >= 5) * 0.5),
            "profile_rental_prediction": profile_rental,
            "profile_return_prediction": profile_return,
            "same_week_rental_prediction": profile_rental,
            "same_week_return_prediction": profile_return,
            "same_week_available": True,
            "sample_weight": 1.0,
        }
    )


if __name__ == "__main__":
    unittest.main()
