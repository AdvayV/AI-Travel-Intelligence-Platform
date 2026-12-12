"""Simulated fare-bucket pricing driven by forecast demand.

How airlines broadly price: seats are sold in fare buckets; the cheap buckets close as the
flight fills, and fares rise near departure. This module simulates that mechanism. The
demand that drives it is real (forecast page views); the buckets, curve and base fares are
illustrative and must be labelled as such.
"""
import math
from datetime import date

from weather_client import AIRPORT_COORDS

# (share of seats sold, fare multiplier): a bucket opens once sales pass its threshold.
FARE_BUCKETS = [(0.00, 0.75), (0.30, 0.90), (0.50, 1.00), (0.65, 1.20), (0.78, 1.50), (0.88, 1.90), (0.95, 2.40)]
NORMAL_LOAD_FACTOR = 0.80      # final load factor when demand is at its usual level
BOOKING_CURVE_DAYS = 28.0      # e-folding time: ~30% of final sales happen in the last ~10 days
LAST_MINUTE_DAYS = 7
DEMAND_ELASTICITY = 0.5       # in-bucket fare response to demand (square root)
MIN_MULTIPLIER, MAX_MULTIPLIER = 0.75, 2.5


def distance_km(origin: str, dest: str) -> float:
    (lat1, lon1), (lat2, lon2) = AIRPORT_COORDS[origin], AIRPORT_COORDS[dest]
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(a))


def base_fare_inr(origin: str, dest: str) -> int:
    """Illustrative economy base fare: fixed cost plus a per-km rate. Not a market fare."""
    return int(round(2500 + 5.2 * distance_km(origin, dest), -2))


def final_load_factor(demand_index: float) -> float:
    """Higher-than-usual demand fills the plane more; damped so spikes don't saturate it."""
    return min(0.99, max(0.45, NORMAL_LOAD_FACTOR * max(demand_index, 0.05) ** 0.6))


def seats_sold(demand_index: float, days_before: int) -> float:
    return final_load_factor(demand_index) * math.exp(-max(days_before, 0) / BOOKING_CURVE_DAYS)


def fare_multiplier(demand_index: float, days_before: int) -> float:
    sold = seats_sold(demand_index, days_before)
    bucket = max(multiplier for threshold, multiplier in FARE_BUCKETS if sold >= threshold)
    if days_before < LAST_MINUTE_DAYS:
        bucket *= 1 + 0.04 * (LAST_MINUTE_DAYS - days_before)
    # Within an open bucket, fares are nudged by demand (damped by the square root), so busy
    # and quiet dates differ even when they share a bucket.
    adjusted = bucket * max(demand_index, 0.05) ** DEMAND_ELASTICITY
    return round(min(MAX_MULTIPLIER, max(MIN_MULTIPLIER, adjusted)), 3)


def bucket_name(multiplier: float) -> str:
    for limit, name in ((0.8, "Saver"), (0.95, "Value"), (1.1, "Standard"), (1.35, "Flex"),
                        (1.7, "Peak"), (2.1, "High demand")):
        if multiplier < limit:
            return name
    return "Surge"


def quote(origin: str, dest: str, departure: date, booked_on: date, demand: dict) -> dict:
    """Price for one departure booked on one day. `demand` holds q10/q50/q90 demand indices."""
    days_before = (departure - booked_on).days
    base = base_fare_inr(origin, dest)
    mid = fare_multiplier(demand["q50"], days_before)
    low, high = sorted((fare_multiplier(demand["q10"], days_before), fare_multiplier(demand["q90"], days_before)))
    return {"departure": departure.isoformat(), "booked_on": booked_on.isoformat(), "days_before": days_before,
            "demand_index": round(demand["q50"], 3), "seats_sold_pct": round(100 * seats_sold(demand["q50"], days_before), 1),
            "multiplier": mid, "multiplier_low": low, "multiplier_high": high, "bucket": bucket_name(mid),
            "price_inr": int(round(base * mid, -1)), "price_low_inr": int(round(base * low, -1)),
            "price_high_inr": int(round(base * high, -1))}
