import io
import time
import unittest
from unittest.mock import patch

from meteo_sk.config import MediaConfig
from meteo_sk.services.media import MAX_AGE, clean_title, fetch_chart, refresh_media
from meteo_sk.state import AppState, MediaTitle


def row(category, title):
    return (f'<tr><td><a href="/browse/{category}">Category</a></td>'
            f'<td><a href="/torrent/1/">{title}</a></td><td>Today</td></tr>')


def response(rows, path="/top/48h200"):
    data = io.BytesIO(('<table id="searchResult">' + rows + '</table>').encode())
    data.geturl = lambda: "https://example.org" + path
    return data


class MediaTests(unittest.TestCase):
    @patch("meteo_sk.services.media.urlopen")
    def test_site_order_categories_and_duplicate_editions(self, get):
        rows = (row(211, "Zeta.In-Law.2026.2160p") + row(212, "Two.S02E06.1080p") +
                row(207, "Zeta In Law (2026) 720p") + row(201, "A &amp; B (2011)") +
                row(205, "Two S02E01") + row(208, "Alpha.S01E03") +
                row(203, "Music") + row(501, "Other") + row(202, "Zeta In Law 1997"))
        get.return_value = response(rows)
        films, shows = fetch_chart("https://example.org/")
        self.assertEqual(get.call_count, 1)
        self.assertEqual(get.call_args.args[0].full_url, "https://example.org/top/48h200")
        self.assertEqual(films, [MediaTitle("Zeta In-Law", "2026",video_quality="2160p / 4K"), MediaTitle("A & B", "2011"),
                                 MediaTitle("Zeta In Law", "1997")])
        self.assertEqual(shows, [MediaTitle("Two", "S02E06",video_quality="1080p"), MediaTitle("Alpha", "S01E03")])

    @patch("meteo_sk.services.media.urlopen")
    def test_limit_and_refresh(self, get):
        state = AppState()
        get.return_value = response("".join(row(201, f"Story {n}") for n in range(14)))
        self.assertTrue(refresh_media(MediaConfig(), state))
        self.assertEqual(len(state.media[0]), 10)
        state.media_page = 1
        get.return_value = response(row(207, "1917.2019.1080p"))
        self.assertTrue(refresh_media(MediaConfig(), state))
        self.assertEqual(state.media_page, 0)
        self.assertEqual(state.media[0], [MediaTitle("1917", "2019",video_quality="1080p")])
        self.assertEqual(clean_title("Dark S01E02 WEB-DL", True), MediaTitle("Dark", "S01E02"))

    @patch("meteo_sk.services.media.urlopen")
    def test_error_stale_and_expiry(self, get):
        state = AppState()
        get.return_value = response(row(201, "Example"))
        self.assertTrue(refresh_media(MediaConfig(), state))
        for invalid in [response(""), response(row(201, "Wrong"), "/top/200")]:
            get.return_value = invalid
            self.assertFalse(refresh_media(MediaConfig(), state))
            self.assertTrue(state.media_status)
            self.assertEqual(state.media[0][0].title, "Example")
        get.side_effect = TimeoutError()
        state.media_updated = time.time() - MAX_AGE - 1
        self.assertFalse(refresh_media(MediaConfig(), state))
        self.assertEqual(state.media, ([], []))
        self.assertFalse(state.media_updated)

    @patch("meteo_sk.services.media.urlopen")
    def test_release_metadata_no_links_no_guessing(self, get):
        data = ('<tr><td><a href="/browse/201">Video</a></td><td>'
                '<a href="/torrent/111/">Film.2026.2160p.WEB-DL.HDR10+.H265.DDP5.1.Atmos</a>'
                '<a href="magnet:?xt=private">Get</a></td><td>Today</td><td>3 GiB</td>'
                '<td>128</td><td>0</td></tr>')
        get.return_value=response(data+row(201,"Other.2026"))
        movie, other = fetch_chart("https://example.org/")[0]
        self.assertEqual((movie.seeders,movie.leechers),(128,0))
        self.assertEqual(movie.video_quality,"2160p / 4K · WEB-DL · HEVC · HDR10+")
        self.assertEqual(movie.audio_quality,"Dolby Atmos · Dolby Digital+ · 5.1")
        self.assertNotIn("magnet",repr(movie))
        self.assertIsNone(other.seeders)
        self.assertEqual(other.audio_quality,"")
