import os
import sys
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("AGENT_MODE", "deterministic")

import pandas as pd  # noqa: E402

from surge import features, pricing, service  # noqa: E402

TODAY = date(2026, 12, 12)


def fake_forecasts(index_by_offset):
    days = []
    for offset, index in index_by_offset.items():
        day = TODAY + timedelta(days=offset)
        days.append({"date": day.isoformat(), "share_q10": 9 * index, "share_q50": 10 * index,
                     "share_q90": 11 * index, "index_q10": index * 0.9, "index_q50": index, "index_q90": index * 1.1})
    return {"DXB": {"baseline_share": 10.0, "days": days}}


class PricingTests(unittest.TestCase):
    def test_fares_rise_as_departure_nears(self):
        prices = [pricing.fare_multiplier(1.0, days) for days in (60, 30, 14, 3, 0)]
        self.assertEqual(prices, sorted(prices))
        self.assertLess(prices[0], prices[-1])

    def test_higher_demand_never_lowers_the_fare(self):
        for days in (45, 20, 5):
            self.assertLessEqual(pricing.fare_multiplier(0.8, days), pricing.fare_multiplier(1.4, days))

    def test_multiplier_stays_within_contract(self):
        for demand in (0.01, 1.0, 50.0):
            for days in (0, 1, 90):
                self.assertTrue(0.75 <= pricing.fare_multiplier(demand, days) <= 2.5)

    def test_base_fare_grows_with_distance(self):
        self.assertLess(pricing.base_fare_inr("BOM", "DXB"), pricing.base_fare_inr("BOM", "JFK"))

    def test_quote_band_is_ordered(self):
        quote = pricing.quote("BOM", "DXB", TODAY + timedelta(days=5), TODAY, {"q10": 0.8, "q50": 1.0, "q90": 1.3})
        self.assertLessEqual(quote["multiplier_low"], quote["multiplier"])
        self.assertLessEqual(quote["multiplier"], quote["multiplier_high"])
        self.assertEqual(quote["days_before"], 5)


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.state = patch.dict(service._state, {"forecasts": fake_forecasts({1: 0.9, 10: 1.6, 20: 1.0})})
        self.state.start()

    def tearDown(self):
        self.state.stop()

    def test_surge_uses_forecast_demand_for_the_travel_date(self):
        busy = service.surge_multiplier("bom", "dxb", (TODAY + timedelta(days=10)).isoformat(), today=TODAY)
        quiet = service.surge_multiplier("BOM", "DXB", (TODAY + timedelta(days=20)).isoformat(), today=TODAY)
        self.assertEqual(busy["demand_index"], 1.6)
        self.assertGreaterEqual(busy["multiplier"], quiet["multiplier"])

    def test_dates_outside_the_forecast_assume_normal_demand(self):
        result = service.surge_multiplier("BOM", "DXB", (TODAY + timedelta(days=200)).isoformat(), today=TODAY)
        self.assertEqual(result["demand_index"], 1.0)

    def test_uncovered_routes_and_bad_dates_return_none(self):
        self.assertIsNone(service.surge_multiplier("XXX", "DXB", "2027-01-01"))
        self.assertIsNone(service.surge_multiplier("BOM", "LHR", "2027-01-01"))
        self.assertIsNone(service.surge_multiplier("BOM", "DXB", "not-a-date"))

    def test_route_view_defaults_to_the_busiest_departure(self):
        history = pd.DataFrame({"dest": ["DXB"], "date": [pd.Timestamp(TODAY)], "views": [1000.0], "share": [10.0]})
        with patch.object(service, "history", return_value=history):
            view = service.route_view("BOM", "DXB", today=TODAY)
        self.assertEqual(view["selected_departure"], (TODAY + timedelta(days=10)).isoformat())
        self.assertEqual(len(view["booking_curve"]), 61)
        self.assertEqual(view["booking_curve"][-1]["days_before"], 0)
        self.assertIn("page views", view["provenance"]["demand"])

    def test_unknown_route_and_missing_forecast_raise(self):
        with self.assertRaises(KeyError):
            service.route_view("BOM", "XXX")
        with self.assertRaises(LookupError):
            service.route_view("BOM", "LHR")


class FeatureTests(unittest.TestCase):
    def test_calendar_marks_indian_and_destination_holidays(self):
        dates = pd.date_range("2026-12-24", "2026-12-26", freq="D")
        frame = features.calendar("LHR", dates)
        self.assertEqual(frame.loc["2026-12-25", "holiday_in"], 1.0)   # Christmas, India
        self.assertEqual(frame.loc["2026-12-26", "holiday_dest"], 1.0)  # Boxing Day, UK
        self.assertEqual(list(frame.columns), features.KNOWN_FUTURE)


if __name__ == "__main__":
    unittest.main()
