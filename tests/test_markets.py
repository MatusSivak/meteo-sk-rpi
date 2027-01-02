"""Commodity feed parsing, unavailable/stale isolation, and Pi/portal integration."""
import datetime as dt
import math
import unittest
from unittest.mock import patch

from meteo_sk import constants as c, portal
from meteo_sk.config import DisplayConfig
from meteo_sk.state import AppState
from meteo_sk.services import markets, fuel
from meteo_sk.ui.renderer import UIController
from meteo_sk.hardware.touch import TouchEvent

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

    def test_real_daily_history_and_explicit_gold_fallback_filter(self):
        csv="observation_date,DCOILBRENTEU\n2026-12-29,88.02\n2026-12-30,\n2026-12-23,91.13\n2027-01-03,1000"
        self.assertEqual(markets.parse_brent_history(csv,NOW.date()),
                         [markets.Quote(91.13,"2026-12-23"),markets.Quote(88.02,"2026-12-29")])
        observed=lambda d,p,**kw:dict(date=d,average=p,isCalculatedFallback=False,isMarketClosed=False)|kw
        samples=[observed("2026-12-20",3310.), observed("2026-12-25",3330.,isMarketClosed=True),
                 observed("2026-12-28",3550.,isCalculatedFallback=True), observed("2027-01-01",3470.),
                 observed("2027-01-02",3500.), observed("2027-01-03",3600.)]
        payload=dict(symbol="XAU",currency="USD",unit="troy_ounce",interval="daily",
                     priceType="historical_spot_reference",data=samples)
        self.assertEqual(markets.parse_gold_history(payload,NOW.date()),
                         [markets.Quote(3310.,"2026-12-20"),markets.Quote(3470.,"2027-01-01")])
        with self.assertRaises(ValueError):markets.parse_gold_history(dict(payload,currency="EUR"),NOW.date())
        with self.assertRaises(ValueError):markets.parse_gold_history(dict(payload,data=[samples[1],samples[2]]),NOW.date())

    def test_history_errors_keep_previous_observations_and_separate_spot(self):
        s=AppState();gold=markets.Quote(3401.21,"2027-01-02T17:00:00+00:00")
        markets.refresh(s,"gold",lambda:gold)
        history=[markets.Quote(3310.,"2026-12-20"),markets.Quote(3470.,"2027-01-01")]
        self.assertEqual(markets.refresh_history(s,"gold",lambda:history),21600)
        self.assertEqual(s.market_prices["gold"],gold)
        with patch("meteo_sk.services.markets.fetch_gold_history",side_effect=TimeoutError):
            self.assertEqual(markets.refresh_history(s,"gold",markets.fetch_gold_history),1800)
        self.assertEqual(s.market_history["gold"],history)
        self.assertFalse(s.market_errors)
        chart=markets.historical_snapshot(s.market_history,s.market_history_errors,now=NOW.timestamp())["gold"]
        self.assertTrue(chart["stale"]);self.assertEqual(chart["points"][-1],("2027-01-01",3470.))
        brent=[markets.Quote(88.02,"2026-12-29")]
        self.assertEqual(markets.refresh_history(s,"brent",lambda:brent),21600)
        self.assertEqual(s.market_prices["brent"],brent[-1])

    def test_native_market_tap_range_cursor_and_back(self):
        s=AppState();today=dt.date.today()
        s.fuel_data=[(today-dt.timedelta(days=i*7),1.534+i*.002,1.642+i*.001) for i in reversed(range(52))]
        s.market_history={key:[markets.Quote(i+100,(today-dt.timedelta(days=10-i)).isoformat()) for i in range(10)]
                          for key in ("brent","gold")}
        for key in ("brent","gold"):
            s.market_prices[key]=markets.Quote(110.,today.isoformat() if key=="brent" else dt.datetime.now(dt.timezone.utc).isoformat())
        ui=UIController(DisplayConfig(),s);ui.switch_to_view(c.VIEW_FUEL)
        def tap(action,payload=None):
            ui.render()
            hit=next(h for h in ui.hits if h.action==action and (payload is None or h.payload==payload))
            ui.handle_event(TouchEvent("tap",(hit.x0+hit.x1)//2,(hit.y0+hit.y1)//2))
            return ui.render()
        for key in ("brent","gold","petrol","diesel"):
            tap("market_open",key);self.assertEqual(s.market_selected,key)
            self.assertTrue(any(h.action=="chart_select" and h.payload[0]=="market-"+key for h in ui.hits))
            tap("chart_select")
            self.assertIn("market-"+key,s.chart_selection)
            old=s.market_days;tap("market_range");self.assertNotEqual(s.market_days,old)
            self.assertNotIn("market-"+key,s.chart_selection)
            tap("market_back");self.assertIsNone(s.market_selected)
        d=portal.overview(s,c.VIEW_FUEL,c.DEFAULT_ORDER)
        self.assertEqual(len(d["marketHistory"]["brent"]["points"]),10)
        self.assertEqual(d["marketHistory"]["gold"]["label"],"Denný priemer spotu (Gold API)")
        for key,index in (("petrol",1),("diesel",2)):
            chart=d["marketHistory"][key]
            self.assertEqual(len(chart["points"]),52)
            self.assertEqual(chart["points"][-1],(today.isoformat(),s.fuel_data[-1][index]))
            self.assertEqual(chart["decimals"],3)
            self.assertEqual(chart["unit"],"€/l")
            self.assertEqual(chart["gap_days"],14)

    def test_weekly_fuel_history_fresh_stale_and_missing(self):
        rows=[(NOW.date()-dt.timedelta(days=i),1.521,1.453) for i in (371,28,21)]
        data=fuel.historical_snapshot(rows,now=NOW.timestamp())
        self.assertEqual(len(data["petrol"]["points"]),2)
        self.assertEqual(data["petrol"]["points"][-1][1],1.521)
        self.assertTrue(data["diesel"]["stale"])
        data=fuel.historical_snapshot([],error="offline",now=NOW.timestamp())
        self.assertEqual(data["petrol"]["status"],"Nedostupné")
        self.assertEqual(data["diesel"]["points"],[])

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
