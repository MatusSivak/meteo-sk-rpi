from io import BytesIO
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from aiohttp.test_utils import AioHTTPTestCase
from PIL import Image

from meteo_sk import admin
from meteo_sk.config import load_config, merge
from meteo_sk.constants import VIEW_FRAME, VIEW_HOME
from meteo_sk.hardware.touch import TouchEvent
from meteo_sk.services.frame import PhotoFrame, MAX_UPLOAD, prepare_photo
from meteo_sk.state import AppState
from meteo_sk.ui.renderer import UIController


def jpeg(color="red", size=(180, 300)):
    raw = BytesIO()
    photo = Image.new("RGB", size, color)
    exif = photo.getexif()
    exif[270] = "private description"
    exif[274] = 6
    photo.save(raw, format="JPEG", exif=exif)
    return raw.getvalue()


class FrameTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.path = self.root / "config.json"
        self.frame = PhotoFrame(self.root)

    def test_validation_orientation_and_metadata(self):
        for raw in (b"not an image", jpeg(size=(1600, 20)), b"x" * (MAX_UPLOAD + 1)):
            with self.assertRaises(ValueError):
                prepare_photo(raw)
        ident = self.frame.add(jpeg())
        stored = self.frame.jpeg(ident)
        self.assertNotIn(b"private description", stored)
        with Image.open(BytesIO(stored)) as photo:
            self.assertEqual(photo.size, (300, 180))
            self.assertFalse(photo.getexif())
        self.assertEqual(self.frame.path.parent.stat().st_mode & 0o777, 0o700)

    def test_selection_persistence_and_limits(self):
        f = self.frame
        a, b, c = (f.add(jpeg(color)) for color in ("red", "blue", "green"))
        with patch("meteo_sk.services.frame.MAX_PHOTOS", 3), self.assertRaises(OverflowError):
            f.add(jpeg())
        for data in ({"ids": [a, a]}, {"ids": [False]}, {"ids": [8]}, {"ids": []}):
            with self.assertRaises(ValueError):
                f.change("show", data)
        f.change("settings", {"interval": 5, "widget": True, "fill": True})
        f.change("show", {"ids": [c, a]})
        self.assertTrue(f.tick(f.deadline, False, True))
        self.assertEqual(f.mode.current, a)
        self.assertTrue(f.tick(f.deadline, True, False))
        self.assertEqual(f.mode.current, c)
        f.change("pause")
        self.assertFalse(f.tick(f.deadline + 30, True, False))
        self.assertEqual(PhotoFrame(self.root).status(), f.status())
        f.change("delete", {"id": c})
        self.assertEqual(f.mode.current, a)
        self.assertFalse(f.mode.playing)
        with self.assertRaises(ValueError):
            f.jpeg(c)
        f.change("show", {"ids": [b]})
        self.assertFalse(f.mode.playing)
        f.change("delete", {"id": a})
        f.change("delete", {"id": b})
        self.assertIsNone(PhotoFrame(self.root).mode.current)

    def test_menu_upgrade_and_explicit_hiding(self):
        merge(self.path, {"display.views": list(range(24)), "display.menu_version": 3})
        self.assertIn(VIEW_FRAME, load_config(self.path).display.views)
        merge(self.path, {"display.menu_version": 4})
        self.assertNotIn(VIEW_FRAME, load_config(self.path).display.views)
        merge(self.path, {"display.views": [VIEW_HOME, 4], "display.menu_version": 3})
        self.assertEqual(load_config(self.path).display.views, [VIEW_HOME, 4])

    def test_touch_and_widget(self):
        s = AppState(start_view=VIEW_HOME)
        s.frame = self.frame
        ui = UIController(load_config(self.path).display, s)
        self.assertNotIn(VIEW_FRAME, ui.cycle)
        a, b = s.frame.add(jpeg()), s.frame.add(jpeg("blue"))
        s.frame.change("show", {"ids": [a, b]})
        s.frame.change("settings", {"widget": True})
        ui.render()
        ui.handle_event(TouchEvent("tap", 400, 131))
        self.assertEqual(s.view_id, VIEW_FRAME)
        self.assertEqual(ui.render().size, (480, 320))
        ui.handle_event(TouchEvent("tap", 220, 150))
        ui.render()
        ui.handle_event(TouchEvent("tap", 220, 280))
        self.assertFalse(s.frame.mode.playing)
        ui.handle_event(TouchEvent("swipe_left", 200, 100))
        self.assertEqual(s.frame.mode.current, b)
        ui.render()
        ui.handle_event(TouchEvent("tap", 423, 280))
        self.assertTrue(s.frame.mode.fill)
        s.frame.controls_until = 1
        self.assertTrue(ui.tick()[0])
        self.assertEqual(s.frame.controls_until, 0)
        ui.handle_event(TouchEvent("swipe_down", 50, 140))
        self.assertTrue(s.launcher_open)
        ui.handle_event(TouchEvent("swipe_up", 50, 140))
        ui.render()
        ui.handle_event(TouchEvent("tap", 220, 150))
        ui.render()
        ui.handle_event(TouchEvent("tap", 420, 30))
        self.assertEqual(s.view_id, VIEW_HOME)


class FrameAdminTest(AioHTTPTestCase):
    async def get_application(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "config.json"
        self.state = AppState()
        with patch("getpass.getpass", return_value="test-password-local"), patch("builtins.print"):
            admin.setup(self.path)
        return admin.application(self.path, self.state, load_config(self.path).display)

    async def test_authenticated_upload_and_display(self):
        headers = {"X-Meteo": "1", "Origin": f"https://127.0.0.1:{self.server.port}"}
        upload = "/api/photos/upload"
        photo = {"Content-Type": "image/jpeg"}
        for url in ("/api/photos", "/api/photos/1"):
            self.assertEqual((await self.client.get(url)).status, 401)
        self.assertEqual(
            (await self.client.post(upload, headers={**headers, **photo}, data=jpeg())).status, 401
        )
        login = await self.client.post(
            "/api/login", headers=headers, json={"password": "test-password-local"}
        )
        headers["Cookie"] = admin.COOKIE + "=" + login.cookies[admin.COOKIE].value
        binary = {**headers, **photo}
        self.assertEqual(
            (await self.client.post(upload, headers={**binary, "Origin": "http://x"}, data=jpeg())).status,
            403,
        )
        self.assertEqual((await self.client.post(upload, headers=binary, data=b"bad")).status, 400)
        self.assertEqual(
            (await self.client.post(upload, headers=binary, data=BytesIO(b"x" * (MAX_UPLOAD + 1)))).status, 413
        )
        self.assertEqual(
            (await self.client.post("/api/photos", headers=headers, json={"foo": "x" * 26000})).status, 413
        )
        response = await self.client.post(upload, headers=binary, data=jpeg())
        ident = (await response.json())["id"]
        url = "/api/photos/" + str(ident)
        thumb = await self.client.get(url, headers=headers)
        self.assertEqual(thumb.headers["Cache-Control"], "no-store")
        self.assertEqual(Image.open(BytesIO(await thumb.read())).size, (216, 144))
        show = await self.client.post("/api/photos", headers=headers, json={"action": "show", "ids": [ident]})
        self.assertEqual((await show.json())["current"], ident)
        self.assertEqual(self.state.pending_app, VIEW_FRAME)
        self.assertEqual(
            (
                await self.client.post(
                    "/api/photos", headers=headers, json={"action": "settings", "interval": -1}
                )
            ).status,
            400,
        )
        await self.client.post("/api/photos", headers=headers, json={"action": "delete", "id": ident})
        self.assertEqual((await self.client.get(url, headers=headers)).status, 404)
