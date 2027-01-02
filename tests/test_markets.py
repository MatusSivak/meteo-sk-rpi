"""Commodity feed parsing, unavailable/stale isolation, and Pi/portal integration."""
import datetime as dt
import math
import unittest
from unittest.mock import patch

from meteo_sk import constants as c, portal
from meteo_sk.config import DisplayConfig
from meteo_sk.state import AppState
from meteo_sk.services import markets
from meteo_sk.ui.renderer import UIController

NOW = dt.datetime(2027, 1, 2, 18, 30, tzinfo=dt.timezone.utc)


class MarketTests(unittest.TestCase):
    def test_brent_latest_observation(self):
        csv = "observation_date,DCOILBRENTEU\n2026-12-29,88.02\n2027-01-03,1000\n2026-12-30,\n2026-12-28,NaN\n2026-12-23,91.13\n"
        self.assertEqual(markets.parse_brent(csv, NOW.date()), markets.Quote(88.02, "2026-12-29"))
        with self.assertRaises(ValueError):
            markets.parse_brent("observation_date,WRONG\n2026-12-29,88.02", NOW.date())
        with self.assertRaises(ValueError):
            markets.parse_brent("observation_date,DCOILBRENTEU\n2026-12-29,inf", NOW.date())

    def test_gold_units_and_timestamp(self):
        payload = dict(symbol="XAU", currency="USD", price=3500.25, updatedAt="2027-01-02T18:20:00Z")
        self.assertEqual(markets.parse_gold(payload, NOW), markets.Quote(3500.25, "2027-01-02T18:20:00+00:00"))
        for changes in (dict(currency="EUR"),dict(symbol="BTC"),dict(price=math.inf),dict(price=True),
                        dict(price=0),dict(updatedAt="2027-01-02T18:20:00"),dict(updatedAt="2027-01-03T00:00:00Z")):
            with self.assertRaises(ValueError):
                markets.parse_gold({**payload, **changes}, NOW)

    def test_independent_refresh_failure_retains_price(self):
        s = AppState()
        brent = markets.Quote(91.08, "2026-12-29")
        gold = markets.Quote(3401.21, "2027-01-02T17:00:00+00:00")
        self.assertEqual(markets.refresh(s, "brent", lambda:brent), 21600)
        self.assertEqual(markets.refresh(s, "gold", lambda:gold), 900)
        with patch("meteo_sk.services.markets.fetch_brent",side_effect=TimeoutError):
            self.assertEqual(markets.refresh(s, "brent", markets.fetch_brent), 900)
        self.assertEqual(s.market_prices, {"brent":brent,"gold":gold})
        self.assertEqual(s.market_errors, {"brent":True})
        # A response with an older observation cannot replace the last known price.
        self.assertEqual(markets.refresh(s, "brent", lambda:markets.Quote(90,"2026-12-28")), 900)
        self.assertEqual(s.market_prices["brent"],brent)
        markets.refresh(s, "brent", lambda:brent)
        self.assertFalse(s.market_errors)

    def test_snapshot_never_fabricates_values_and_marks_stale(self):
        empty = markets.snapshot({}, {"gold":True}, now=NOW.timestamp())
        self.assertEqual([q["value"] for q in empty],[None,None])
        self.assertEqual([q["status"] for q in empty],["Načítavam…","Nedostupné"])
        data = {"brent":markets.Quote(90,"2026-12-20"),
                "gold":markets.Quote(3421.5,"2027-01-01T22:30:00+00:00")}
        snapshot = markets.snapshot(data, {}, now=NOW.timestamp())
        self.assertEqual([q["stale"] for q in snapshot],[True,False])
        self.assertEqual(snapshot[0]["stamp"],"20.12.2026")
        self.assertEqual(snapshot[1]["unit"],"USD/tr. oz")
        self.assertEqual(snapshot[1]["stamp"],"01.01.2027 23:30")
        self.assertTrue(markets.snapshot(data, {"gold":True}, now=NOW.timestamp())[1]["stale"])

    def test_native_renders_and_portal_exposes_market_even_without_fuel(self):
        s=AppState()
        ui=UIController(DisplayConfig(),s)
        ui.switch_to_view(c.VIEW_FUEL)
        before=ui.render().tobytes()
        s.market_prices={"brent":markets.Quote(90,"2026-12-29")}
        s.bump()
        self.assertNotEqual(before,ui.render().tobytes())
        result=portal.overview(s,c.VIEW_FUEL,c.DEFAULT_ORDER)
        self.assertEqual(result["fuel"],[])
        self.assertEqual(result["markets"][0]["value"],90)
        self.assertIsNone(result["markets"][1]["value"])
        self.assertTrue(result["markets"][1]["unavailable"])
        self.assertEqual(ui.render().size,(480,320))
