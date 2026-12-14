"""Does fine-tuning Chronos-2 on our own page-view history beat the pretrained (zero-shot) model?

Leak-free split:
  - test:     6 rolling cutoffs, 14 days apart, each forecasting the next 28 days (22 cities each).
  - training: only data that ends 28 days before the FIRST test cutoff; the last 28 days before the
              first cutoff are validation, used to watch for overfitting. No test day is ever trained on.
At forecast time every model sees the same history up to the cutoff (that is in-context, not training).

    .\\venv\\Scripts\\python.exe -m evals.eval_finetune --steps 300 --lr 1e-5
"""
import argparse
import json
import logging
import shutil
import time
from datetime import timedelta
from pathlib import Path

import numpy as np

from evals.eval_surge import HORIZON, _actuals, _scores, _seasonal_naive
from surge.catalog import DESTINATIONS
from surge.features import history
from surge.fetch_data import DATA_DIR

RESULT_PATH = DATA_DIR / "finetune_eval.json"
TEST_CUTOFFS = 6
CUTOFF_STEP_DAYS = 14


def test_cutoffs(last_day):
    return [last_day - timedelta(days=HORIZON + CUTOFF_STEP_DAYS * k) for k in range(TEST_CUTOFFS)][::-1]


def training_series(end):
    """log(share) per city, ending at `end` (inclusive): the format Chronos2Pipeline.fit takes."""
    data = history()
    data = data[data["date"] <= end]
    return [np.log(group.sort_values("date")["share"].to_numpy()).astype("float32")
            for _, group in data.groupby("dest")]


def fine_tune(base, train_end, steps, lr, context, batch, output_dir):
    started = time.perf_counter()
    every = max(1, steps // 5)  # validate (and keep the best checkpoint by validation loss) 5 times
    tuned = base.fit(training_series(train_end - timedelta(days=HORIZON)), prediction_length=HORIZON,
                     validation_inputs=training_series(train_end), finetune_mode="full",
                     context_length=context, learning_rate=lr, num_steps=steps, batch_size=batch,
                     output_dir=str(output_dir), logging_steps=max(1, steps // 10),
                     eval_steps=every, save_steps=every, save_total_limit=1, report_to="none")
    return tuned, time.perf_counter() - started


def backtest(pipelines, cutoffs):
    from surge.forecaster import forecast
    data = history()
    rows = {"Seasonal naive (repeat last week)": [], **{label: [] for label in pipelines}}
    per_city = {label: {code: [] for code in DESTINATIONS} for label in pipelines}
    for cutoff in cutoffs:
        runs = {label: forecast(cutoff=cutoff.date(), horizon=HORIZON, covariates=False, pipeline=p)
                for label, p in pipelines.items()}
        for code in DESTINATIONS:
            past, actual = _actuals(data, code, cutoff)
            if len(actual) < HORIZON:
                continue
            rows["Seasonal naive (repeat last week)"].append(_scores(past, actual, _seasonal_naive(past)))
            for label, results in runs.items():
                frame = results[code]
                score = _scores(past, actual, {0.1: frame["q10"].to_numpy(), 0.5: frame["q50"].to_numpy(),
                                               0.9: frame["q90"].to_numpy()})
                rows[label].append(score)
                per_city[label][code].append(score["mase"])
    summary = {label: {m: float(np.mean([r[m] for r in scores])) for m in ("mase", "wql", "coverage")}
               | {"windows": len(scores)} for label, scores in rows.items()}
    cities = {label: {code: float(np.mean(v)) for code, v in by_city.items()} for label, by_city in per_city.items()}
    return summary, cities


def load():
    return json.loads(RESULT_PATH.read_text(encoding="utf-8")) if RESULT_PATH.exists() else None


def to_markdown(result: dict) -> str:
    s = result["settings"]
    lines = [f"Full fine-tune of all weights on page-view history up to {s['train_data_end']} "
             f"(validation to {s['validation_end']}; best checkpoint by validation loss kept): "
             f"{s['steps']} steps, learning rate {s['lr']:g}, batch {s['batch']}, context {s['context']} days, "
             f"{s['fine_tune_seconds'] // 60} min on CPU. Tested on {len(result['test_cutoffs'])} later cutoffs "
             f"({result['test_cutoffs'][0]} to {result['test_cutoffs'][-1]}) x 22 cities, {result['horizon']}-day horizon; "
             "no test day was trained on.", "",
             "| Model | MASE (lower is better) | Weighted quantile loss | 80% interval coverage | Windows |",
             "|---|---|---|---|---|"]
    for label, scores in result["models"].items():
        coverage = "n/a (no interval)" if label.startswith("Seasonal") else f"{scores['coverage']:.0%}"
        lines.append(f"| {label} | {scores['mase']:.3f} | {scores['wql']:.4f} | {coverage} | {scores['windows']} |")
    zero = result["mase_by_city"]["Chronos-2 pretrained (zero-shot)"]
    worst = sorted(zero.items(), key=lambda item: -item[1])[:3]
    best = sorted(zero.items(), key=lambda item: item[1])[:3]
    lines += ["", "Pretrained model, hardest cities (MASE): " + ", ".join(f"{c} {v:.2f}" for c, v in worst)
              + "; easiest: " + ", ".join(f"{c} {v:.2f}" for c, v in best) + ".",
              "Saved run (about 20 minutes); re-run with `python -m evals.eval_finetune`."]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--steps", type=int, default=300)
    parser.add_argument("--lr", type=float, default=1e-5)
    parser.add_argument("--context", type=int, default=512)
    parser.add_argument("--batch", type=int, default=16)
    parser.add_argument("--work-dir", default=None, help="where the trainer writes (deleted afterwards)")
    args = parser.parse_args()

    from surge.forecaster import get_pipeline
    base = get_pipeline()
    last_day = history()["date"].max()
    cutoffs = test_cutoffs(last_day)
    work_dir = Path(args.work_dir or DATA_DIR / "finetune_tmp")
    tuned, seconds = fine_tune(base, cutoffs[0], args.steps, args.lr, args.context, args.batch, work_dir)
    shutil.rmtree(work_dir, ignore_errors=True)  # the trainer's files; the tuned model stays in memory

    summary, cities = backtest({"Chronos-2 pretrained (zero-shot)": base, "Chronos-2 fine-tuned": tuned}, cutoffs)
    settings = {k: v for k, v in vars(args).items() if k != "work_dir"}  # local paths stay out of the repo
    result = {"settings": settings | {"train_data_end": (cutoffs[0] - timedelta(days=HORIZON)).date().isoformat(),
                                        "validation_end": cutoffs[0].date().isoformat(),
                                        "fine_tune_seconds": round(seconds)},
              "test_cutoffs": [c.date().isoformat() for c in cutoffs], "horizon": HORIZON,
              "data_through": last_day.date().isoformat(), "models": summary, "mase_by_city": cities}
    RESULT_PATH.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps({k: result[k] for k in ("settings", "test_cutoffs", "models")}, indent=2))


if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING)
    main()
