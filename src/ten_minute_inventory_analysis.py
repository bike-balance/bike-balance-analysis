from __future__ import annotations

import argparse
from datetime import datetime
from typing import Sequence

from src.data.ten_minute_inventory_reader import (
    read_ten_minute_inventory_evaluation,
)
from src.models.ten_minute_inventory_model import (
    add_ten_minute_inventory_predictions,
    evaluate_ten_minute_inventory_predictions,
    summarize_ten_minute_evaluation,
)


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="Evaluate fixed-boundary ten-minute bike inventory forecasts."
    )
    parser.add_argument("--training-start", type=datetime.fromisoformat, required=True)
    parser.add_argument("--test-start", type=datetime.fromisoformat, required=True)
    parser.add_argument("--test-end", type=datetime.fromisoformat, required=True)
    arguments = parser.parse_args(argv)

    evaluation = read_ten_minute_inventory_evaluation(
        training_start=arguments.training_start,
        test_start=arguments.test_start,
        test_end=arguments.test_end,
    )
    if evaluation.empty:
        raise RuntimeError(
            "No complete ten-minute evaluation rows are available for the period."
        )

    predicted = add_ten_minute_inventory_predictions(evaluation)
    summary = summarize_ten_minute_evaluation(predicted)
    metrics = evaluate_ten_minute_inventory_predictions(predicted)

    print("Ten-minute inventory evaluation summary")
    print(summary.to_string())
    print("\nModel metrics")
    print(metrics.to_string(index=False))


if __name__ == "__main__":
    main()
