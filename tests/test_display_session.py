import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from aiohttp.test_utils import AioHTTPTestCase, TestClient, TestServer
from main import _populate_demo_state
from meteo_sk import admin, constants as c
from meteo_sk.display_session import DisplaySession, TTL, TOUCH_INTERVAL
from meteo_sk.config import load_config
from meteo_sk.state import AppState


class CredentialTest(unittest.TestCase):
    def test_hash_rotation_renewal_expiry_and_revoke(self):
        with tempfile.TemporaryDirectory() as root:
            path=Path(root)/"config.json";(path.parent/".meteo-admin").mkdir()
            key=DisplaySession(path,b"record")
            now=time.time()
            with patch("meteo_sk.display_session.time.time",return_value=now):
                first=key.issue()
                self.assertNotIn(first,key.path.read_text())
                self.assertEqual(os.stat(key.path).st_mode & 0o777, 0o600)
                self.assertTrue(key.valid(first))
                self.assertFalse(DisplaySession(path,b"new record").valid(first))
                second=key.issue()
                self.assertFalse(key.valid(first));self.assertTrue(key.valid(second))
            with patch("meteo_sk.display_session.time.time",return_value=now+TOUCH_INTERVAL+1):
                self.assertTrue(DisplaySession(path,b"record").valid(second))
            with patch("meteo_sk.display_session.time.time",return_value=now+TTL-1):
                self.assertTrue(key.valid(second)) # refreshed during active use
            with patch("meteo_sk.display_session.time.time",return_value=now+2*TTL):
                self.assertFalse(key.valid(second))
            key.revoke();self.assertFalse(key.path.exists())


class DisplayPortalTest(AioHTTPTestCase):
    async def get_application(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name)/"config.json"
        with patch("getpass.getpass",return_value="example-test-password"),patch("builtins.print"):
            admin.setup(self.path)
        self.state=AppState();_populate_demo_state(self.state)
        self.display=load_config(self.path).display
        return admin.application(self.path,self.state,self.display)

    def headers(self,client,token=None):
        h={"Origin":str(client.make_url("/")).replace("http:","https:").rstrip("/"),"X-Meteo":"1"}
        if token:h["Cookie"]=admin.COOKIE+"="+token
        return h

    async def sign_in(self,client,display=False):
        response=await client.post("/api/login",headers=self.headers(client),
                                  json={"password":"example-test-password","display":display})
        self.assertEqual(response.status,200)
        return response.cookies[admin.COOKIE].value

    async def test_persistent_display_scope_after_restart(self):
        token=await self.sign_in(self.client,True)
        private=(self.path.parent/".meteo-admin"/"display-session.json")
        self.assertNotIn(token,private.read_text())
        self.assertTrue(admin.settings(self.path)["android_display_paired"])
        # Fresh server session table proves the physically persistent credential
        # works across a Pi restart, while ordinary browser session expires.
        ordinary=await self.sign_in(self.client)
        second=TestClient(TestServer(admin.application(self.path,self.state,self.display)))
        await second.start_server()
        try:
            h=self.headers(second,token)
            for url in ("/portal","/portal.js","/api/portal","/api/portal/19","/api/portal/29"):
                response=await second.get(url,headers=h)
                self.assertEqual(response.status,200,url)
                await response.read()
            self.assertEqual((await second.get("/api/settings",headers=self.headers(second,ordinary))).status,401)
            for url in ("/api/settings","/api/status","/api/screen.jpg","/api/photos"):
                self.assertEqual((await second.get(url,headers=h)).status,401,url)
            for url in ("/api/settings","/api/update","/api/restart","/api/open","/api/touch",
                        "/api/display/revoke","/api/photos","/api/photos/upload"):
                self.assertEqual((await second.post(url,headers=h,json={})).status,401 if url!="/api/photos/upload" else 403,url)
            # Existing dashboard actions remain authorized; unknown action
            # rejects as 400 rather than bypassing authorization.
            self.assertNotEqual((await second.post("/api/portal/19",headers=h,json={"action":"invalid"})).status,401)
            # Cannot revoke via a forged cross-site request.
            self.assertEqual((await second.post("/api/logout",headers={**h,"Origin":"https://other.invalid"},json={})).status,403)
            admin_token=await self.sign_in(second)
            admin_h=self.headers(second,admin_token)
            self.assertEqual((await second.get("/api/settings",headers=admin_h)).status,200)
            self.assertEqual((await second.post("/api/display/revoke",headers=admin_h,json={})).status,200)
            self.assertFalse(private.exists())
            self.assertEqual((await second.get("/api/portal",headers=h)).status,401)
            self.assertEqual((await second.get("/api/settings",headers=admin_h)).status,200)
        finally:
            await second.close()

    async def test_display_logout_and_headless_setting(self):
        token=await self.sign_in(self.client,True)
        h=self.headers(self.client,token)
        self.assertEqual((await self.client.post("/api/logout",headers=h,json={})).status,200)
        self.assertEqual((await self.client.get("/api/portal",headers=h)).status,401)
        token=await self.sign_in(self.client)
        h=self.headers(self.client,token)
        values=(await (await self.client.get("/api/settings",headers=h)).json())["values"]
        self.assertEqual(values["display.backend"],"auto")
        values["display.backend"]="headless"
        self.assertEqual((await self.client.post("/api/settings",headers=h,json=values)).status,200)
        self.assertEqual(load_config(self.path).display.backend,"headless")
        from meteo_sk.hardware.display import HeadlessDisplay,create_display
        self.assertIsInstance(create_display(load_config(self.path).display),HeadlessDisplay)
