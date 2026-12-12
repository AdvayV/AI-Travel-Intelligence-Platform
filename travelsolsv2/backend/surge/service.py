"""Cached Chronos-2 forecasts and the surge responses built from them.

Forecasts are computed in a background thread (startup, then every 12 hours) and persisted
to data/surge/forecast_cache.json so a restart is instant. Requests never wait on the model.
"""
import json
import logging
import threading
from datetime import date, datetime, timedelta, timezone

import pandas as pd

from surge import pricing
from surge.catalog import DESTINATIONS, ORIGINS
from surge.features import history, holidays_between
from surge.fetch_data import DATA_DIR

logger = logging.getLogger(__name__)
CACHE_PATH = DATA_DIR / "forecast_cache.json"
REFRESH_HOURS = 12
HORIZON_DAYS = 56
CALENDAR_LEAD_DAYS = 14
_state = {"forecasts": {}, "generated_at": None, "data_through": None, "running": False, "error": None}
_lock = threading.Lock()
_timer = None


def _load_cache() -> None:
    if not CACHE_PATH.exists():
        return
    try:
        cached = json.loads(CACHE_PATH.read_text(encoding="utf-8"))
        _state.update(forecasts=cached["forecasts"], generated_at=cached["generated_at"],
                      data_through=cached["data_through"])
    except (OSError, ValueError, KeyError) as error:
        logger.warning("Ignoring unreadable surge forecast cache: %s", error)


def refresh(fetch: bool = True) -> bool:
    """Update data (best effort), forecast every destination, swap the cache atomically."""
    from surge import forecaster
    if not _lock.acquire(blocking=False):
        return False
    _state.update(running=True, error=None)
    try:
        if fetch:
            try:
                from surge.fetch_data import update
                update()
                history.cache_clear()
            except Exception as error:  # stale data still forecasts; say so in status
                logger.warning("Surge data update failed; using cached history: %s", error)
                _state["error"] = f"data update failed ({type(error).__name__}); using cached history"
        results = forecaster.forecast(horizon=HORIZON_DAYS, covariates=forecaster.PRODUCTION_COVARIATES)
        forecasts = {}
        for code, frame in results.items():
            level = forecaster.baseline_level(code)
            forecasts[code] = {"baseline_share": level, "days": [
                {"date": row.date.isoformat(), "share_q10": round(row.q10, 2), "share_q50": round(row.q50, 2),
                 "share_q90": round(row.q90, 2), "index_q10": round(row.q10 / level, 4),
                 "index_q50": round(row.q50 / level, 4), "index_q90": round(row.q90 / level, 4)}
                for row in frame.itertuples()]}
        data_through = history()["date"].max().date().isoformat()
        generated = datetime.now(timezone.utc).isoformat(timespec="seconds")
        _state.update(forecasts=forecasts, generated_at=generated, data_through=data_through)
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        CACHE_PATH.write_text(json.dumps({"forecasts": forecasts, "generated_at": generated,
                                          "data_through": data_through}), encoding="utf-8")
        return True
    except Exception as error:
        logger.exception("Surge forecast refresh failed; previous forecasts kept")
        _state["error"] = type(error).__name__
        return False
    finally:
        _state["running"] = False
        _lock.release()


def _schedule() -> None:
    global _timer
    refresh()
    _timer = threading.Timer(REFRESH_HOURS * 3600, _schedule)
    _timer.daemon = True
    _timer.start()


def start() -> None:
    _load_cache()
    threading.Thread(target=_schedule, name="surge-refresh", daemon=True).start()


def stop() -> None:
    if _timer:
        _timer.cancel()


def status() -> dict:
    from surge.forecaster import STATUS
    backtest_path = DATA_DIR / "backtest.json"
    backtest = json.loads(backtest_path.read_text(encoding="utf-8")) if backtest_path.exists() else None
    return {"model": STATUS, "backtest": backtest, "generated_at": _state["generated_at"], "data_through": _state["data_through"],
            "running": _state["running"], "error": _state["error"], "destinations": len(_state["forecasts"]),
            "horizon_days": HORIZON_DAYS}


def _demand(code: str, day: date) -> dict:
    """Demand indices for a date; outside the forecast window demand is assumed normal."""
    for entry in _state["forecasts"].get(code, {}).get("days", []):
        if entry["date"] == day.isoformat():
            return {"q10": entry["index_q10"], "q50": entry["index_q50"], "q90": entry["index_q90"]}
    return {"q10": 1.0, "q50": 1.0, "q90": 1.0}


def surge_multiplier(origin: str, dest: str, travel_date: str, today: date | None = None) -> dict | None:
    """Demo surge for a booking-agent estimate. None when the route is not covered."""
    origin, dest = origin.upper(), dest.upper()
    if origin not in ORIGINS or dest not in _state["forecasts"]:
        return None
    try:
        departure = date.fromisoformat(travel_date)
    except (TypeError, ValueError):
        return None
    result = pricing.quote(origin, dest, departure, today or date.today(), _demand(dest, departure))
    return {**result, "tier": result["bucket"]}


def routes() -> dict:
    return {"origins": [{"code": code, "name": name} for code, name in ORIGINS.items()],
            "destinations": [{"code": code, "name": DESTINATIONS[code][0], "ready": code in _state["forecasts"]}
                             for code in DESTINATIONS]}


def route_view(origin: str, dest: str, departure: str | None = None, today: date | None = None) -> dict:
    origin, dest = origin.upper(), dest.upper()
    if origin not in ORIGINS or dest not in DESTINATIONS:
        raise KeyError("Unsupported route")
    forecast = _state["forecasts"].get(dest)
    if not forecast:
        raise LookupError("Forecast not ready yet")
    today = today or date.today()
    window = [date.fromisoformat(day["date"]) for day in forecast["days"]]
    upcoming = [day for day in window if day > today] or window
    chosen = date.fromisoformat(departure) if departure else max(upcoming, key=lambda day: _demand(dest, day)["q50"])
    # Every departure priced at the same lead time, so date-to-date differences come from demand.
    calendar = [pricing.quote(origin, dest, day, max(today, day - timedelta(days=CALENDAR_LEAD_DAYS)), _demand(dest, day))
                for day in upcoming]
    curve = [pricing.quote(origin, dest, chosen, chosen - timedelta(days=offset), _demand(dest, chosen))
             for offset in range(60, -1, -1)]
    cheapest = min(calendar, key=lambda quote: quote["price_inr"])
    data = history()
    tail = data[(data["dest"] == dest) & (data["date"] > pd.Timestamp(today - timedelta(days=120)))]
    city = DESTINATIONS[dest][0]
    return {
        "origin": origin, "destination": dest, "origin_name": ORIGINS[origin], "destination_name": city,
        "distance_km": round(pricing.distance_km(origin, dest)), "base_fare_inr": pricing.base_fare_inr(origin, dest),
        "baseline_share": forecast["baseline_share"], "unit": "views per million English Wikipedia page views",
        "history": [{"date": row.date.date().isoformat(), "share": round(row.share, 2), "views": round(row.views)}
                    for row in tail.itertuples()],
        "forecast": forecast["days"], "holidays": holidays_between(dest, window[0], window[-1]),
        "surge_calendar": calendar, "calendar_lead_days": CALENDAR_LEAD_DAYS, "booking_curve": curve, "selected_departure": chosen.isoformat(),
        "cheapest_departure": cheapest, "peak_departure": max(calendar, key=lambda quote: (quote["demand_index"], quote["multiplier"])),
        "status": status(),
        "provenance": {
            "demand": f"{city}'s daily share of all English Wikipedia page views (Wikimedia, CC0): real interest, not bookings. Using the share removes site-wide dips such as Christmas.",
            "model": "Chronos-2 (local CPU) forecasting from page-view history. Holiday and weather covariates were tested and made the backtest slightly worse, so they are shown as context only.",
            "pricing": "Simulated fare buckets and booking curve; base fares are illustrative, not market prices.",
        },
    }
