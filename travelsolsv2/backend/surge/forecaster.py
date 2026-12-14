"""Chronos-2 demand forecasts for every destination (local CPU, no runtime download)."""
import logging
import os
import threading
from datetime import date

import numpy as np
import pandas as pd

from surge.catalog import DESTINATIONS
from surge.features import build_frames, history

logger = logging.getLogger(__name__)
MODEL_ID = os.getenv("CHRONOS_MODEL", "amazon/chronos-2")
QUANTILES = [0.1, 0.5, 0.9]
# The backtest (evals/eval_surge.py) found holiday and weather covariates made forecasts slightly
# worse on this demand proxy, so production forecasts from history alone.
PRODUCTION_COVARIATES = False
# Pretrained weights are used as-is: fine-tuning on our 22 series overfit and did not beat them on
# held-out forecasts (evals/eval_finetune.py), so there is no fine-tuned checkpoint to load.
STATUS = {"status": "not_loaded", "model": MODEL_ID, "execution": "local_cpu", "error": None}
_pipeline = None
_lock = threading.RLock()


def get_pipeline():
    global _pipeline
    with _lock:
        if _pipeline is not None:
            return _pipeline
        try:
            import torch
            from chronos import Chronos2Pipeline
            torch.set_num_threads(min(4, os.cpu_count() or 1))
            STATUS.update(status="loading", error=None)
            _pipeline = Chronos2Pipeline.from_pretrained(MODEL_ID, device_map="cpu", local_files_only=True)
            STATUS.update(status="ready")
        except Exception as error:
            STATUS.update(status="unavailable", error=type(error).__name__)
            logger.warning("Chronos-2 unavailable (%s)", error)
        return _pipeline


def forecast(codes=None, cutoff: date | None = None, horizon: int = 56, covariates: bool = True,
             weather: bool = True, pipeline=None) -> dict[str, pd.DataFrame]:
    """Quantile forecasts of attention share (views per million English Wikipedia views)."""
    codes = list(codes or DESTINATIONS)
    pipeline = pipeline or get_pipeline()
    if pipeline is None:
        raise RuntimeError("Chronos-2 is not available; run the one-time model download.")
    context, future = build_frames(codes, cutoff, horizon, covariates, weather)
    with _lock:
        predictions = pipeline.predict_df(context, future_df=future, prediction_length=horizon,
                                          quantile_levels=QUANTILES, id_column="item_id",
                                          timestamp_column="timestamp", target="target")
    results = {}
    for code, group in predictions.groupby("item_id"):
        frame = pd.DataFrame({
            "date": pd.to_datetime(group["timestamp"]).dt.date.to_numpy(),
            **{f"q{int(q * 100)}": np.exp(group[str(q)].to_numpy()) for q in QUANTILES},
        })
        frame[["q10", "q50", "q90"]] = np.sort(frame[["q10", "q50", "q90"]].to_numpy(), axis=1)
        results[code] = frame.reset_index(drop=True)
    return results


def baseline_level(code: str, cutoff: date | None = None) -> float:
    """Typical daily attention share: median of the 365 days up to the cutoff."""
    data = history()
    series = data[data["dest"] == code].set_index("date")["share"]
    if cutoff is not None:
        series = series[series.index <= pd.Timestamp(cutoff)]
    return float(series.tail(365).median())
