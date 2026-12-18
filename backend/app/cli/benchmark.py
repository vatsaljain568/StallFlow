"""Run the FCFS vs CP-SAT benchmark for some seeds and save the raw results. No database needed."""

import argparse
import csv
import json
from pathlib import Path

from app.core.config import Settings
from app.modules.analytics import benchmark


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seeds", type=int, nargs="+", default=[1, 2, 3, 4, 5])
    parser.add_argument("--scenario", default="DEFAULT")
    parser.add_argument(
        "--time-limit", type=float, default=Settings.model_fields["solver_time_limit_s"].default
    )
    parser.add_argument("--out", type=Path, required=True, help="folder for the JSON and CSV files")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    rows = []
    for seed in args.seeds:
        run = benchmark.simulate(seed, args.scenario, args.time_limit)
        (args.out / f"seed-{seed}.json").write_text(
            json.dumps(run, indent=1, sort_keys=True) + "\n"
        )
        for line in run["comparison"]:
            rows.append({"seed": seed, **line})
        verdict = {line["metric"]: line["better"] for line in run["comparison"]}
        print(f"seed {seed}: " + ", ".join(f"{k}={v}" for k, v in verdict.items()))
    with (args.out / "summary.csv").open("w", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            ["seed", "metric", "fcfs", "cp_sat", "better", "lower_is_better"],
            lineterminator="\n",
        )
        writer.writeheader()
        writer.writerows(rows)
    print(f"saved to {args.out}")


if __name__ == "__main__":
    main()
