from __future__ import annotations

import argparse
from datetime import datetime
from pathlib import Path
from typing import Sequence

import joblib

from src.data.ten_minute_demand_reader import (
    read_ten_minute_demand_model_frame,
)
from src.models.ten_minute_demand_model import (
    add_ten_minute_hurdle_predictions,
    add_ten_minute_demand_predictions,
    evaluate_hurdle_probability_thresholds,
    evaluate_hurdle_profile_blends,
    evaluate_hurdle_profile_gates,
    evaluate_ten_minute_demand_predictions,
    fit_ten_minute_demand_models,
    fit_ten_minute_hurdle_models,
)


def main(argv: Sequence[str] | None = None) -> None:
    arguments = _build_parser().parse_args(argv)
    _validate_periods(arguments)

    if arguments.model_input is not None:
        models = joblib.load(arguments.model_input)
        print(f"Loaded model artifact: {arguments.model_input}")
    else:
        print("Reading sampled ten-minute training data...")
        training = read_ten_minute_demand_model_frame(
            profile_start=arguments.profile_start,
            profile_end=arguments.training_start,
            start_at=arguments.training_start,
            end_at=arguments.training_end,
            sample_percent=arguments.training_sample_percent,
            always_include_total_count=arguments.always_include_total_count,
        )
        if training.empty:
            raise RuntimeError("No ten-minute training rows are available.")
        print(
            f"Training rows: {len(training):,}, "
            f"stations: {training['station_id'].nunique():,}"
        )

        if arguments.model_kind == "hurdle":
            models = fit_ten_minute_hurdle_models(training)
        else:
            models = fit_ten_minute_demand_models(training)
        print("Model training completed.")

    print("Reading complete future test data...")
    test = read_ten_minute_demand_model_frame(
        profile_start=arguments.profile_start,
        profile_end=arguments.training_end,
        start_at=arguments.test_start,
        end_at=arguments.test_end,
        sample_percent=100,
        always_include_total_count=arguments.always_include_total_count,
    )
    if test.empty:
        raise RuntimeError("No complete ten-minute test rows are available.")
    print(
        f"Test rows: {len(test):,}, "
        f"stations: {test['station_id'].nunique():,}"
    )

    if arguments.model_kind == "hurdle":
        predicted = add_ten_minute_hurdle_predictions(
            test,
            models,
            occurrence_threshold=arguments.occurrence_threshold,
        )
    else:
        predicted = add_ten_minute_demand_predictions(test, models)
    metrics = evaluate_ten_minute_demand_predictions(
        predicted,
        peak_threshold=arguments.peak_threshold,
    )
    print("\nTen-minute demand model metrics")
    print(metrics.to_string(index=False))
    if arguments.model_kind == "hurdle":
        threshold_metrics = evaluate_hurdle_probability_thresholds(
            predicted,
            thresholds=arguments.threshold_grid,
            peak_threshold=arguments.peak_threshold,
        )
        print("\nHurdle occurrence threshold metrics")
        print(threshold_metrics.to_string(index=False))
        blend_metrics = evaluate_hurdle_profile_blends(
            predicted,
            model_weights=arguments.blend_grid,
            peak_threshold=arguments.peak_threshold,
        )
        print("\nHurdle and profile blend metrics")
        print(blend_metrics.to_string(index=False))
        gate_metrics = evaluate_hurdle_profile_gates(
            predicted,
            gate_thresholds=arguments.gate_grid,
            model_weights=arguments.blend_grid,
            peak_threshold=arguments.peak_threshold,
        )
        print("\nProbability-gated hurdle and profile metrics")
        print(gate_metrics.to_string(index=False))

    if arguments.model_output is not None:
        arguments.model_output.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump(models, arguments.model_output)
        print(f"\nModel artifact: {arguments.model_output}")
    if arguments.metrics_output is not None:
        arguments.metrics_output.parent.mkdir(parents=True, exist_ok=True)
        metrics.to_csv(arguments.metrics_output, index=False)
        print(f"Metrics CSV: {arguments.metrics_output}")


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Train and evaluate ten-minute station rental and return models "
            "without modifying pipeline tables."
        )
    )
    parser.add_argument("--profile-start", type=datetime.fromisoformat, required=True)
    parser.add_argument("--training-start", type=datetime.fromisoformat, required=True)
    parser.add_argument("--training-end", type=datetime.fromisoformat, required=True)
    parser.add_argument("--test-start", type=datetime.fromisoformat, required=True)
    parser.add_argument("--test-end", type=datetime.fromisoformat, required=True)
    parser.add_argument("--training-sample-percent", type=int, default=2)
    parser.add_argument("--always-include-total-count", type=int, default=3)
    parser.add_argument("--peak-threshold", type=int, default=3)
    parser.add_argument("--occurrence-threshold", type=float, default=0.5)
    parser.add_argument(
        "--threshold-grid",
        type=_parse_threshold_grid,
        default=(0.1, 0.2, 0.3, 0.4, 0.5),
    )
    parser.add_argument(
        "--blend-grid",
        type=_parse_model_weight_grid,
        default=(0.25, 0.5, 0.75, 1.0),
    )
    parser.add_argument(
        "--gate-grid",
        type=_parse_threshold_grid,
        default=(0.3, 0.4, 0.5),
    )
    parser.add_argument(
        "--model-kind",
        choices=("poisson", "hurdle"),
        default="hurdle",
    )
    parser.add_argument("--model-output", type=Path)
    parser.add_argument("--model-input", type=Path)
    parser.add_argument("--metrics-output", type=Path)
    return parser


def _validate_periods(arguments: argparse.Namespace) -> None:
    if not (
        arguments.profile_start
        < arguments.training_start
        < arguments.training_end
        <= arguments.test_start
        < arguments.test_end
    ):
        raise ValueError(
            "Periods must satisfy profile_start < training_start < training_end "
            "<= test_start < test_end."
        )


def _parse_threshold_grid(value: str) -> tuple[float, ...]:
    try:
        thresholds = tuple(float(item.strip()) for item in value.split(","))
    except ValueError as exc:
        raise argparse.ArgumentTypeError(
            "threshold-grid must contain comma-separated numbers."
        ) from exc
    if not thresholds or any(not 0 < threshold < 1 for threshold in thresholds):
        raise argparse.ArgumentTypeError(
            "Every threshold-grid value must be between 0 and 1."
        )
    return thresholds


def _parse_model_weight_grid(value: str) -> tuple[float, ...]:
    try:
        weights = tuple(float(item.strip()) for item in value.split(","))
    except ValueError as exc:
        raise argparse.ArgumentTypeError(
            "blend-grid must contain comma-separated numbers."
        ) from exc
    if not weights or any(not 0 <= weight <= 1 for weight in weights):
        raise argparse.ArgumentTypeError(
            "Every blend-grid value must be between 0 and 1."
        )
    return weights


if __name__ == "__main__":
    main()
