import datetime as dt
import unittest
from unittest.mock import patch
from meteo_sk.services.local_info import (Card, upcoming_week, tuli_programme, aupark_events,
                                           _programme_cards, AUPARK, TULI)
from meteo_sk.services import cinema
from meteo_sk.state import MediaTitle

class RpiCinemaTest(unittest.TestCase):
    def test_premiere_window(self):
        dates=[Card(str(i),'',f'2027-01-{i:02}') for i in range(1,13)]
        self.assertEqual([x.title for x in upcoming_week(dates,dt.date(2027,1,2))],
                         [str(x) for x in range(2,10)])

    def test_tuli_programme_date_and_identity(self):
        html='''<div class="program_resp programovaTabulka"><a data-den="1"><span>31.12.</span></a>
        <a data-den="2"><span>2.1.</span></a><a data-den="3"><span>22.1.</span></a>
        <div class="items" id="den_2"><div class="item"><h2><a href="/klient-851/kino-236/stranka-8112/film-123">Film A<small>(Original)</small></a></h2>
        <div class="eventlenght">90&nbsp;min</div><div class="times"><a href="https://invalid">11:00</a>
        <a href="https://invalid">19:00</a></div><!--/item--></div><!--/items-->
        <div class="items" id="den_3"><div class="item"><h2><a href="/klient-851/kino-236/stranka-8112/film-456">Future</a></h2>
        <div class="times"><a href="bad">12:00</a></div><!--/item--></div><!--/items--><!--/program_resp-->'''
        cards=tuli_programme(html,dt.datetime(2027,1,2,12))
        self.assertEqual(len(cards),1)
        self.assertEqual(cards[0].title,"Film A")
        self.assertIn("19:00",cards[0].body)
        self.assertTrue(cards[0].link.startswith(TULI))

    def test_aupark_exact_venue_and_day(self):
        day=dt.date(2027,1,2)
        film=dict(id="a",name="A",length=120,link="https://other.invalid/")
        e=dict(filmId="a",cinemaId="1010",businessDay=day.isoformat(),eventDateTime="2027-01-02T18:00:00")
        events=aupark_events(dict(body=dict(films=[film],events=[e,dict(e,cinemaId="1011"),dict(e,businessDay="2027-01-03")])),day)
        rows=_programme_cards(events,dt.datetime(2027,1,2,12),"Aupark")
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0].link,AUPARK)
        self.assertIn("Aupark",rows[0].body)

    def test_imdb_rating_validation(self):
        self.assertEqual(cinema.valid_rating("8.3"),"8.3")
        self.assertEqual(cinema.valid_rating("NaN"),"")
        self.assertEqual(cinema.valid_rating(11),"")
