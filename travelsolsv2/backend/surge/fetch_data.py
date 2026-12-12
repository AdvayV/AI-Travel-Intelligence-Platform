"""Fetch and cache the surge simulator's inputs.

    .\\venv\\Scripts\\python.exe -m surge.fetch_data          # update to yesterday

- Wikipedia daily page views (Wikimedia REST API; data released CC0).
- Daily max temperature and precipitation (Open-Meteo historical archive; CC BY 4.0).

Both are cached as CSV under data/surge/ so forecasting and evals run offline. Re-running
only fetches the days that are missing.
"""
import csv
import logging
import os
import time
from datetime import date, timedelta
from pathlib import Path

import httpx

from surge.catalog import DESTINATIONS, HISTORY_START
from tls_config import enable_system_trust_store

enable_system_trust_store()
logger = logging.getLogger(__name__)

DATA_DIR = Path(__file__).resolve().parents[1] / "data" / "surge"
PAGEVIEWS_CSV = DATA_DIR / "pageviews.csv"
WEATHER_CSV = DATA_DIR / "weather_history.csv"
# Wikimedia asks API clients to identify themselves; no personal details by default.
USER_AGENT = os.getenv("WIKIMEDIA_USER_AGENT", "TravelSolsSurgeDemo/1.0 (personal forecasting demo)")
PAGEVIEWS_URL = ("https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article/en.wikipedia/"
                 "all-access/user/{article}/daily/{start}/{end}")
ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
TOTAL_URL = ("https://wikimedia.org/api/rest_v1/metrics/pageviews/aggregate/en.wikipedia/"
             "all-access/user/daily/{start}/{end}")
TOTAL_CODE = "_TOTAL"  # all English Wikipedia user page views: used to remove site-wide dips


def _read(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def _write(path: Path, rows: list[dict], fields: list[str]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    rows = sorted(rows, key=lambda row: (row["dest"], row["date"]))
    temporary = path.with_suffix(".tmp")
    with temporary.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    temporary.replace(path)


def _get(client: httpx.Client, url: str, params: dict | None = None, attempts: int = 5) -> httpx.Response:
    """GET with polite backoff on 429/5xx, honouring Retry-After when the server sends it."""
    for attempt in range(attempts):
        response = client.get(url, params=params)
        if response.status_code not in (429, 500, 502, 503, 504):
            response.raise_for_status()
            return response
        wait = float(response.headers.get("Retry-After") or 2 ** (attempt + 2))
        logger.info("%s returned %s; retrying in %.0fs", url.split("?")[0], response.status_code, wait)
        time.sleep(min(wait, 60))
    response.raise_for_status()
    return response


def _last_dates(rows: list[dict]) -> dict[str, str]:
    last = {}
    for row in rows:
        last[row["dest"]] = max(last.get(row["dest"], ""), row["date"])
    return last


def fetch_pageviews(client: httpx.Client, end: date) -> int:
    rows = _read(PAGEVIEWS_CSV)
    last = _last_dates(rows)
    added = 0
    targets = [(code, article) for code, (_, article, _) in DESTINATIONS.items()] + [(TOTAL_CODE, None)]
    for code, article in targets:
        start = date.fromisoformat(last[code]) + timedelta(days=1) if code in last else date.fromisoformat(HISTORY_START)
        if start > end:
            continue
        span = {"start": start.strftime("%Y%m%d") + ("00" if article is None else ""), "end": end.strftime("%Y%m%d") + ("00" if article is None else "")}
        url = PAGEVIEWS_URL.format(article=article, **span) if article else TOTAL_URL.format(**span)
        response = _get(client, url)
        for item in response.json().get("items", []):
            stamp = item["timestamp"]
            rows.append({"dest": code, "date": f"{stamp[:4]}-{stamp[4:6]}-{stamp[6:8]}", "views": int(item["views"])})
            added += 1
        _write(PAGEVIEWS_CSV, rows, ["dest", "date", "views"])  # keep progress if a later city fails
        time.sleep(1.5)
    return added


def fetch_weather(client: httpx.Client, end: date) -> int:
    from weather_client import AIRPORT_COORDS
    rows = _read(WEATHER_CSV)
    last = _last_dates(rows)
    added = 0
    for code in DESTINATIONS:
        start = date.fromisoformat(last[code]) + timedelta(days=1) if code in last else date.fromisoformat(HISTORY_START)
        if start > end:
            continue
        latitude, longitude = AIRPORT_COORDS[code]
        response = _get(client, ARCHIVE_URL, params={
            "latitude": latitude, "longitude": longitude, "start_date": start.isoformat(),
            "end_date": end.isoformat(), "daily": "temperature_2m_max,precipitation_sum", "timezone": "auto"})
        daily = response.json().get("daily", {})
        for day, tmax, rain in zip(daily.get("time", []), daily.get("temperature_2m_max", []),
                                   daily.get("precipitation_sum", [])):
            if tmax is None and rain is None:
                continue  # the archive lags a few days; leave those days for the next update
            rows.append({"dest": code, "date": day, "tmax_c": "" if tmax is None else tmax,
                         "precip_mm": "" if rain is None else rain})
            added += 1
        _write(WEATHER_CSV, rows, ["dest", "date", "tmax_c", "precip_mm"])
        time.sleep(1.0)
    return added


def update(end: date | None = None) -> dict:
    end = end or date.today() - timedelta(days=1)
    with httpx.Client(timeout=30, headers={"User-Agent": USER_AGENT}) as client:
        return {"pageview_rows_added": fetch_pageviews(client, end),
                "weather_rows_added": fetch_weather(client, end)}


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    print(update())
