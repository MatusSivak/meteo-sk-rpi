import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from aiohttp.test_utils import AioHTTPTestCase, TestClient, TestServer
from meteo_sk import admin
from meteo_sk.browser_session import BrowserSessions, TTL, MAX_SESSIONS
from meteo_sk.state import AppState


class BrowserCredentialsTest(unittest.TestCase):
    def test_hash_expiry_revoke_and_password_rotation(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / 'config.json'
            (path.parent / '.meteo-admin').mkdir()
            now = time.time()
            with patch('meteo_sk.browser_session.time.time', return_value=now):
                b = BrowserSessions(path, b'record')
                token = b.issue()
                other = b.issue()
                self.assertNotIn(token, b.path.read_text())
                self.assertEqual(os.stat(b.path).st_mode & 0o777, 0o600)
                self.assertTrue(BrowserSessions(path, b'record').valid(token))
                self.assertFalse(BrowserSessions(path, b'new-record').valid(token))
                self.assertFalse(b.valid('invalid'))
                b.revoke(other)
                self.assertFalse(BrowserSessions(path, b'record').valid(other))
                self.assertTrue(BrowserSessions(path, b'record').valid(token))
            with patch('meteo_sk.browser_session.time.time', return_value=now + TTL - 1):
                self.assertTrue(BrowserSessions(path, b'record').valid(token))
            with patch('meteo_sk.browser_session.time.time', return_value=now + TTL + 1):
                self.assertFalse(BrowserSessions(path, b'record').valid(token))

    def test_bounded_credentials_and_bad_state(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / 'config.json'
            (path.parent / '.meteo-admin').mkdir()
            now = time.time()
            b = BrowserSessions(path, b'record')
            tokens = []
            for i in range(MAX_SESSIONS + 2):
                with patch('meteo_sk.browser_session.time.time', return_value=now+i):
                    tokens.append(b.issue())
            with patch('meteo_sk.browser_session.time.time', return_value=now+MAX_SESSIONS+2):
                b = BrowserSessions(path, b'record')
                self.assertFalse(b.valid(tokens[0]))
                self.assertTrue(b.valid(tokens[-1]))
                self.assertEqual(len(b.sessions), MAX_SESSIONS)
            b.path.write_text('{bad json}')
            self.assertFalse(BrowserSessions(path, b'record').valid(tokens[-1]))


class BrowserPortalTest(AioHTTPTestCase):
    async def get_application(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 'config.json'
        self.s = AppState()
        with patch('getpass.getpass', return_value='example-test-password'), patch('builtins.print'):
            admin.setup(self.path)
        return admin.application(self.path, self.s)

    def headers(self, client, token=None):
        h = {'Origin':str(client.make_url('/')).replace('http:', 'https:').rstrip('/'), 'X-Meteo':'1'}
        if token:
            h['Cookie'] = admin.COOKIE + '=' + token
        return h

    async def test_real_browser_form_remains_signed_in_across_server_restart(self):
        html = await (await self.client.get('/?portal=1')).text()
        self.assertIn('name="remember" value="1" checked', html)
        data = {'username':'meteo', 'password':'example-test-password', 'return_to':'/portal', 'remember':'1'}
        r = await self.client.post('/login', headers=self.headers(self.client), data=data, allow_redirects=False)
        self.assertEqual(r.status, 303)
        cookie = r.cookies[admin.COOKIE]
        self.assertEqual(cookie['max-age'], str(TTL))
        self.assertEqual(cookie['samesite'], 'Strict')
        self.assertTrue(cookie['secure'] and cookie['httponly'])
        self.assertNotIn(cookie.value, (self.path.parent / '.meteo-admin/browser-sessions.json').read_text())
        second = TestClient(TestServer(admin.application(self.path, self.s)))
        await second.start_server()
        try:
            h = self.headers(second, cookie.value)
            for url in ('/portal', '/portal.js', '/api/portal', '/api/settings'):
                self.assertEqual((await second.get(url, headers=h)).status, 200, url)
            self.assertIn('autocomplete="on" hidden>', await (await second.get('/', headers=h)).text())
            self.assertEqual((await second.post('/api/logout', json={}, headers={**h,'Origin':'https://other.invalid'})).status,403)
            self.assertEqual((await second.post('/api/logout', json={}, headers=h)).status,200)
        finally:
            await second.close()
        third = TestClient(TestServer(admin.application(self.path, self.s)))
        await third.start_server()
        try:
            self.assertEqual((await third.get('/api/portal', headers=self.headers(third,cookie.value))).status,401)
        finally:
            await third.close()
