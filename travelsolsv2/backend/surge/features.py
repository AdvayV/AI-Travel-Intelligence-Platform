"""Turn cached page views, weather and holidays into Chronos-2 input frames.

- target:       log of the destination's share of all English Wikipedia views (per million).
                Raw views dip whenever the whole site does (e.g. Christmas); the share does not.
- past-only:    tmax_c, precip_mm (weather is only known for days that have happened).
- known future: holiday_in (India, the origin market), holiday_dest, weekend.
"""
import csv
from datetime import date, timedelta
from functools import lru_cache

import holidays
import numpy as np
import pandas as pd

from surge.catalog import DESTINATIONS
from surge.fetch_data import PAGEVIEWS_CSV, TOTAL_CODE, WEATHER_CSV

KNOWN_FUTURE = ["holiday_in", "holiday_dest", "weekend"]
PAST_ONLY = ["tmax_c", "precip_mm"]


def _load(path, value_columns):
    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    frame = pd.DataFrame(rows)
    frame["date"] = pd.to_datetime(frame["date"])
    for column in value_columns:
        frame[column] = pd.to_numeric(frame[column], errors="coerce")
    return frame


@lru_cache(maxsize=1)
def history() -> pd.DataFrame:
    """One row per destination per day: views, weather; gaps filled so dates are regular."""
    views = _load(PAGEVIEWS_CSV, ["views"])
    weather = _load(WEATHER_CSV, ["tmax_c", "precip_mm"])
    total = views[views["dest"] == TOTAL_CODE].set_index("date")["views"]
    frames = []
    for code in DESTINATIONS:
        series = views[views["dest"] == code].set_index("date")[["views"]]
        if series.empty:
            continue
        index = pd.date_range(series.index.min(), series.index.max(), freq="D")
        series = series.reindex(index).interpolate(limit_direction="both")
        local = weather[weather["dest"] == code].set_index("date")[PAST_ONLY].reindex(index)
        local = local.interpolate(limit_direction="both").fillna({"tmax_c": 25.0, "precip_mm": 0.0})
        frame = series.join(local)
        site = total.reindex(index).interpolate(limit_direction="both")
        frame["share"] = frame["views"] / site * 1e6  # views per million English Wikipedia views
        frame["dest"] = code
        frames.append(frame.rename_axis("date").reset_index())
    return pd.concat(frames, ignore_index=True)


@lru_cache(maxsize=64)
def _holiday_dates(country: str, first_year: int, last_year: int) -> frozenset:
    try:
        return frozenset(holidays.country_holidays(country, years=range(first_year, last_year + 1)))
    except NotImplementedError:
        return frozenset()


def calendar(code: str, dates: pd.DatetimeIndex) -> pd.DataFrame:
    years = (dates.min().year, dates.max().year)
    india = _holiday_dates("IN", *years)
    local = _holiday_dates(DESTINATIONS[code][2], *years)
    days = [day.date() for day in dates]
    return pd.DataFrame({
        "holiday_in": [float(day in india) for day in days],
        "holiday_dest": [float(day in local) for day in days],
        "weekend": [float(day.weekday() >= 5) for day in days],
    }, index=dates)


def holidays_between(code: str, start: date, end: date) -> list[dict]:
    """Named holidays in the forecast window, for the UI."""
    found = []
    for label, country in (("India", "IN"), (DESTINATIONS[code][0], DESTINATIONS[code][2])):
        try:
            names = holidays.country_holidays(country, years=range(start.year, end.year + 1))
        except NotImplementedError:
            continue
        found += [{"date": day.isoformat(), "name": name, "where": label}
                  for day, name in sorted(names.items()) if start <= day <= end]
    return found


def build_frames(codes, cutoff: date | None = None, horizon: int = 56, covariates: bool = True,
                 weather: bool = True):
    """Context (history up to and including `cutoff`) and future covariate frames."""
    data = history()
    context, future = [], []
    for code in codes:
        frame = data[data["dest"] == code].set_index("date")
        if cutoff is not None:
            frame = frame[frame.index <= pd.Timestamp(cutoff)]
        if frame.empty:
            continue
        ctx = pd.DataFrame({"item_id": code, "timestamp": frame.index, "target": np.log(frame["share"].to_numpy())})
        if covariates:
            ctx = ctx.join(calendar(code, frame.index).reset_index(drop=True))
            if weather:
                for column in PAST_ONLY:
                    ctx[column] = frame[column].to_numpy()
        context.append(ctx)
        if covariates:
            dates = pd.date_range(frame.index.max() + timedelta(days=1), periods=horizon, freq="D")
            fut = calendar(code, dates).reset_index(names="timestamp")
            fut.insert(0, "item_id", code)
            future.append(fut)
    return pd.concat(context, ignore_index=True), (pd.concat(future, ignore_index=True) if future else None)
