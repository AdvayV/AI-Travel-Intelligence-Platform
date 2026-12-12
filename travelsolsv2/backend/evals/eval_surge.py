"""Backtest the surge simulator's demand forecasts.

Rolling origin: at 3 cutoffs, hide the next 28 days of page views for all 22 destinations,
forecast them, and score against what actually happened. Runs offline on the cached data.

    .\\venv\\Scripts\\python.exe -m evals.eval_surge
"""
import json
import logging
from datetime import timedelta

import numpy as np
import pandas as pd

from surge.catalog import DESTINATIONS
from surge.features import history
from surge.fetch_data import DATA_DIR

BACKTEST_PATH = DATA_DIR / "backtest.json"

HORIZON = 28
CUTOFF_OFFSETS = (28, 56, 84)  # days before the last observed day
QUANTILE_LEVELS = (0.1, 0.5, 0.9)


def _actuals(data, code, cutoff):
    series = data[data["dest"] == code].set_index("date")["share"]
    window = series[(series.index > cutoff) & (series.index <= cutoff + timedelta(days=HORIZON))]
    return series[series.index <= cutoff], window.to_numpy()


def _seasonal_naive(past: pd.Series) -> dict:
    last_week = past.tail(7).to_numpy()
    point = np.resize(last_week, HORIZON)
    return {0.1: point, 0.5: point, 0.9: point}


def _scores(past: pd.Series, actual: np.ndarray, quantiles: dict) -> dict:
    values = past.to_numpy()
    scale = np.mean(np.abs(values[7:] - values[:-7]))  # in-sample seasonal-naive error (lag 7)
    mase = float(np.mean(np.abs(actual - quantiles[0.5])) / scale)
    loss = sum(2 * np.sum(np.maximum(q * (actual - quantiles[q]), (q - 1) * (actual - quantiles[q])))
               for q in QUANTILE_LEVELS)
    wql = float(loss / (len(QUANTILE_LEVELS) * np.sum(np.abs(actual))))
    covered = float(np.mean((actual >= quantiles[0.1]) & (actual <= quantiles[0.9])))
    return {"mase": mase, "wql": wql, "coverage": covered}


def run_surge_eval() -> dict:
    from surge.forecaster import forecast
    data = history()
    last_day = data["date"].max()
    variants = {"Chronos-2, history only (production)": {"covariates": False},
                "Chronos-2 + holidays": {"covariates": True, "weather": False},
                "Chronos-2 + holidays & weather": {"covariates": True, "weather": True}}
    rows = {"Seasonal naive (repeat last week)": [], **{label: [] for label in variants}}
    for offset in CUTOFF_OFFSETS:
        cutoff = last_day - timedelta(days=offset)
        runs = {label: forecast(cutoff=cutoff.date(), horizon=HORIZON, **options) for label, options in variants.items()}
        for code in DESTINATIONS:
            past, actual = _actuals(data, code, cutoff)
            if len(actual) < HORIZON:
                continue
            rows["Seasonal naive (repeat last week)"].append(_scores(past, actual, _seasonal_naive(past)))
            for label, results in runs.items():
                frame = results[code]
                rows[label].append(_scores(past, actual, {0.1: frame["q10"].to_numpy(), 0.5: frame["q50"].to_numpy(),
                                                          0.9: frame["q90"].to_numpy()}))
    summary = {label: {metric: float(np.mean([row[metric] for row in scores])) for metric in ("mase", "wql", "coverage")}
               | {"windows": len(scores)} for label, scores in rows.items()}
    result = {"cutoffs": [(last_day - timedelta(days=o)).date().isoformat() for o in CUTOFF_OFFSETS],
              "destinations": len(DESTINATIONS), "horizon": HORIZON, "data_through": last_day.date().isoformat(),
              "models": summary}
    # The app shows these numbers; saving them here keeps the UI tied to the eval, not hand-typed.
    BACKTEST_PATH.write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


def to_markdown(result: dict) -> str:
    lines = [f"Backtest: {result['destinations']} destinations x {len(result['cutoffs'])} cutoffs "
             f"({', '.join(result['cutoffs'])}), {result['horizon']}-day horizon, data through {result['data_through']}. "
             "Target: each city's daily share of English Wikipedia page views (demand proxy).", "",
             "| Model | MASE (lower is better) | Weighted quantile loss | 80% interval coverage | Windows |",
             "|---|---|---|---|---|"]
    for label, scores in result["models"].items():
        coverage = "n/a (no interval)" if label.startswith("Seasonal") else f"{scores['coverage']:.0%}"
        lines.append(f"| {label} | {scores['mase']:.2f} | {scores['wql']:.3f} | {coverage} | {scores['windows']} |")
    lines += ["", "MASE < 1 means more accurate than the seasonal-naive forecast's typical in-sample error. "
              "80% interval coverage should be near 80% if the q10-q90 band is calibrated."]
    return "\n".join(lines)


if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING)
    print(to_markdown(run_surge_eval()))
