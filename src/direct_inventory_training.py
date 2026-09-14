from __future__ import annotations

import argparse
from datetime import datetime
from pathlib import Path
from typing import Sequence

import joblib

from src.data.ten_minute_status_reader import read_ten_minute_status_model_frame
from src.models.direct_inventory_model import (
    add_direct_inventory_predictions,
    evaluate_direct_inventory_predictions,
    fit_direct_inventory_model,
)


def main(argv: Sequence[str] | None = None) -> None:
    arguments = _build_parser().parse_args(argv)
    if not (
        arguments.training_start
        < arguments.training_end
        <= arguments.test_start
        < arguments.test_end
    ):
        raise ValueError(
            "Periods must satisfy training_start < training_end "
            "<= test_start < test_end."
        )

    if arguments.model_input is not None:
        model = joblib.load(arguments.model_input)
        print(f"Loaded model artifact: {arguments.model_input}")
    else:
        print("Reading ten-minute status training sequences...")
        training = read_ten_minute_status_model_frame(
            arguments.training_start,
            arguments.training_end,
        )
        if training.empty:
            raise RuntimeError("No complete status sequences are available for training.")
        print(
            f"Training rows: {len(training):,}, "
            f"stations: {training['station_id'].nunique():,}, "
            f"dates: {training['prediction_issued_at'].dt.date.nunique():,}"
        )
        model = fit_direct_inventory_model(
            training,
            target_clip=arguments.target_clip,
        )
        print("Direct inventory model training completed.")

    print("Reading future status test sequences...")
    test = read_ten_minute_status_model_frame(
        arguments.test_start,
        arguments.test_end,
    )
    if test.empty:
        raise RuntimeError("No complete status sequences are available for testing.")
    print(
        f"Test rows: {len(test):,}, "
        f"stations: {test['station_id'].nunique():,}, "
        f"dates: {test['prediction_issued_at'].dt.date.nunique():,}"
    )
    predicted = add_direct_inventory_predictions(test, model)
    metrics = evaluate_direct_inventory_predictions(
        predicted,
        change_thresholds=arguments.change_thresholds,
    )
    print("\nDirect ten-minute inventory model metrics")
    print(metrics.to_string(index=False))

    if arguments.model_output is not None:
        arguments.model_output.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump(model, arguments.model_output)
        print(f"\nModel artifact: {arguments.model_output}")
    if arguments.metrics_output is not None:
        arguments.metrics_output.parent.mkdir(parents=True, exist_ok=True)
        metrics.to_csv(arguments.metrics_output, index=False)
        print(f"Metrics CSV: {arguments.metrics_output}")


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Train and evaluate a direct ten-minute station inventory model."
    )
    parser.add_argument("--training-start", type=datetime.fromisoformat, required=True)
    parser.add_argument("--training-end", type=datetime.fromisoformat, required=True)
    parser.add_argument("--test-start", type=datetime.fromisoformat, required=True)
    parser.add_argument("--test-end", type=datetime.fromisoformat, required=True)
    parser.add_argument("--target-clip", type=float, default=10.0)
    parser.add_argument(
        "--change-thresholds",
        type=_parse_float_grid,
        default=(0.0, 0.25, 0.5, 0.75, 1.0),
    )
    parser.add_argument("--model-output", type=Path)
    parser.add_argument("--model-input", type=Path)
    parser.add_argument("--metrics-output", type=Path)
    return parser


def _parse_float_grid(value: str) -> tuple[float, ...]:
    try:
        values = tuple(float(item.strip()) for item in value.split(","))
    except ValueError as exc:
        raise argparse.ArgumentTypeError(
            "The value must contain comma-separated numbers."
        ) from exc
    if not values or any(item < 0 for item in values):
        raise argparse.ArgumentTypeError("Every value must be zero or greater.")
    return values


if __name__ == "__main__":
    main()
