"""Verified Hamuliakovo regular hours, seasonal transition, portal and native display."""
import datetime as dt
import unittest
from unittest.mock import patch

from PIL import Image

from meteo_sk import constants as c, portal
from meteo_sk.services.waste import yard_hours, YARD_SOURCE, rebuild_waste_offline
from meteo_sk.state import AppState
from meteo_sk.ui.views.waste_view import render_waste


class WasteYardTest(unittest.TestCase):
    def test_hours_change_at_local_clock_transition(self):
        utc = dt.timezone.utc
        for at, summer in [(dt.datetime(2027, 1, 2, tzinfo=utc), False),
                           (dt.datetime(2027, 3, 28, 0, 59, tzinfo=utc), False),
                           (dt.datetime(2027, 3, 28, 1, 0, tzinfo=utc), True),
                           (dt.datetime(2027, 7, 2, tzinfo=utc), True),
                           (dt.datetime(2027, 10, 31, 0, 59, tzinfo=utc), True),
                           (dt.datetime(2027, 10, 31, 1, 0, tzinfo=utc), False)]:
            info = yard_hours(at)
            self.assertEqual(info['days'], 'Streda a sobota')
            self.assertEqual(info['morning'], '08:00–12:00')
            self.assertEqual(info['afternoon'], '13:00–18:00' if summer else '13:00–16:00')
            self.assertEqual(info['source'], YARD_SOURCE)

    def test_portal_includes_yard_and_existing_collection(self):
        s = AppState()
        rebuild_waste_offline(s)
        overview = portal.overview(s, c.VIEW_WASTE, c.DEFAULT_ORDER)
        self.assertTrue(overview['waste'])
        self.assertEqual(overview['cycle'], 14)
        self.assertEqual(overview['yard']['source'], YARD_SOURCE)
        s.waste.events.clear()
        overview = portal.overview(s, c.VIEW_WASTE, c.DEFAULT_ORDER)
        self.assertEqual(overview['waste'], [])
        self.assertIn('morning', overview['yard'])

    def test_native_renders_yard_with_and_without_collection(self):
        s = AppState()
        rebuild_waste_offline(s)
        for clear in (False, True):
            if clear:
                s.waste.events.clear()
            canvas = Image.new('RGBA', (480, 320))
            hits = []
            with patch('meteo_sk.ui.views.waste_view.draw_text') as draw:
                render_waste(canvas, s, hits)
            labels = [str(x.args[2]) for x in draw.call_args_list]
            self.assertIn('Zberný dvor • Hamuliakovo', labels)
            self.assertIn('Streda a sobota', labels)
            self.assertTrue(any('08:00–12:00' in text for text in labels))
            self.assertIn('Odvoz odpadu', labels)
            self.assertTrue(any(h.action == 'waste_toggle_zko' for h in hits))
