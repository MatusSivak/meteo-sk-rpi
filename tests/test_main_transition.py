"""Synthetic local repositories only; no GitHub or actual Pi writes."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
from meteo_sk import main_transition as mt,updates

LEGACY_UPDATES=Path(updates.__file__).read_bytes()
MAIN_UPDATES=LEGACY_UPDATES.replace(b'BRANCH = "tuya-internet"',b'BRANCH = "main"').replace('Vyžaduje inštaláciu z vetvy tuya-internet'.encode(),'Vyžaduje inštaláciu z vetvy main'.encode())
SMOKE='''import argparse,pathlib
p=argparse.ArgumentParser();p.add_argument('--config');p.add_argument('--render-demo');a=p.parse_args()
assert pathlib.Path(a.config).read_text()=='{"private":"fixture"}'
pathlib.Path(a.render_demo,'view_launcher.png').write_bytes(b'demo')
'''


def git(root,*args):
    return updates.git(root,*args)


class TransitionTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);git(self.root,'init','-b','tuya-internet')
        git(self.root,'config','user.name','Test');git(self.root,'config','user.email','test@example.invalid')
        (self.root/'meteo_sk').mkdir()
        (self.root/'meteo_sk/updates.py').write_bytes(LEGACY_UPDATES)
        for f in ('install.sh','meteo-sk.service','requirements.txt'):(self.root/f).write_text('fixture\n')
        (self.root/'main.py').write_text('print("legacy base")\n')
        (self.root/'.gitignore').write_text('config.json\n.meteo-updates/\n.meteo-admin/\n.history\n')
        self.commit('legacy base');self.base=git(self.root,'rev-parse','HEAD')
        git(self.root,'switch','-c','main');(self.root/'meteo_sk/updates.py').write_bytes(MAIN_UPDATES)
        (self.root/'main.py').write_text(SMOKE);self.commit('approved Main');self.target=git(self.root,'rev-parse','HEAD')
        git(self.root,'switch','tuya-internet');git(self.root,'switch','-c','legacy-test')
        (self.root/'main.py').write_text('print("bridge")\n');self.commit('transition app');self.bridge=git(self.root,'rev-parse','HEAD')
        git(self.root,'switch','tuya-internet')
        self.path=self.root/'config.json';self.path.write_text('{"private":"fixture"}')
        self.folder=updates.directory(self.path);self.folder.mkdir(mode=0o700)
        self.active=self.folder/self.bridge;git(self.root,'worktree','add','--detach',str(self.active),self.bridge)
        self.old={'base':self.base,'active':self.bridge,'message':'bridge ready'}
        updates.save_state(self.path,self.old);self.original=(self.folder/'state.json').read_bytes()
        (self.root/'.meteo-admin').mkdir();(self.root/'.meteo-admin/password').write_bytes(b'auth-fixture')
        (self.root/'.history').write_bytes(b'history-fixture')
        p=patch.object(mt,'APPROVED_MAIN',self.target);p.start();self.addCleanup(p.stop)
        p=patch.dict(os.environ,{'METEO_LAUNCHER':'1'});p.start();self.addCleanup(p.stop)
        p=patch.object(mt,'_fetch',return_value=self.target);p.start();self.addCleanup(p.stop)
        p=patch.object(mt.os,'geteuid',return_value=1000);p.start();self.addCleanup(p.stop)

    def commit(self,message):git(self.root,'add','-A');git(self.root,'commit','-m',message)
    def migrate(self):return mt.migrate(self.path,threading.RLock(),self.active)
    def unchanged(self):
        self.assertEqual(git(self.root,'branch','--show-current'),'tuya-internet')
        self.assertEqual(git(self.root,'rev-parse','HEAD'),self.base)
        self.assertEqual((self.folder/'state.json').read_bytes(),self.original)
    def private_data(self):
        self.assertEqual(self.path.read_text(),'{"private":"fixture"}')
        self.assertEqual((self.root/'.meteo-admin/password').read_bytes(),b'auth-fixture')
        self.assertEqual((self.root/'.history').read_bytes(),b'history-fixture')
        self.assertTrue(self.active.is_dir())
        self.assertEqual(git(self.active,'rev-parse','HEAD'),self.bridge)
        self.assertFalse(any(x.name.startswith('main-transition-') for x in self.folder.iterdir()))

    def test_existing_main_switch_preserves_data_and_runs_real_trial(self):
        self.assertTrue(mt.available(self.path,self.active)['available'])
        r=self.migrate();self.assertEqual(r['target'],self.target[:12])
        self.assertEqual(git(self.root,'branch','--show-current'),'main')
        self.assertEqual(git(self.root,'rev-parse','HEAD'),self.target)
        d=updates.read_state(self.path)
        self.assertEqual((d['base'],d['active'],d['trial']),(self.target,self.bridge,self.target))
        backup=self.folder/mt.BACKUP;self.assertEqual(backup.read_bytes(),self.original)
        self.assertEqual(backup.stat().st_mode&0o777,0o600)
        self.private_data()
        # Confirm using the real production launcher trial function, not a
        # simulated state mutation. Child imitates the normal ready marker.
        r=updates.trial(self.path,d,[sys.executable,'-c','import os,time,pathlib;pathlib.Path(os.environ["METEO_TRIAL_READY"]).touch();time.sleep(2)'],dict(os.environ),timeout=4)
        self.assertEqual(r,0);d=updates.read_state(self.path)
        self.assertEqual((d['active'],d['previous']),(self.target,self.bridge));self.assertNotIn('trial',d)
        self.private_data()

    def test_failed_real_trial_keeps_legacy_and_requires_explicit_retry(self):
        git(self.root,'branch','-D','main') # temporary synthetic fixture only
        self.migrate();d=updates.read_state(self.path)
        r=updates.trial(self.path,d,[sys.executable,'-c','raise SystemExit(3)'],dict(os.environ),timeout=2)
        self.assertIsNone(r);d=updates.read_state(self.path)
        self.assertEqual((d['active'],d['blocked']),(self.bridge,self.target));self.assertNotIn('trial',d)
        self.assertEqual(git(self.root,'branch','--show-current'),'main')
        self.private_data();self.assertTrue(mt.available(self.path,self.active)['available'])
        self.migrate();d=updates.read_state(self.path)
        self.assertEqual(d['trial'],self.target);self.assertEqual(d['active'],self.bridge)
        self.assertEqual((self.folder/mt.BACKUP).read_bytes(),self.original)

    def test_ff_older_local_main_and_precheck_failures(self):
        git(self.root,'branch','-f','main',self.base) # synthetic fixture only
        with patch.object(mt,'_smoke',side_effect=mt.MigrationError('test smoke fail')):
            with self.assertRaises(mt.MigrationError):self.migrate()
        self.unchanged();self.private_data()
        self.assertFalse((self.folder/mt.BACKUP).exists())
        self.migrate();self.assertEqual(git(self.root,'rev-parse','HEAD'),self.target);self.private_data()

    def test_dirty_and_divergent_branch_are_never_reset(self):
        (self.root/'main.py').write_text('dirty')
        with self.assertRaises(mt.MigrationError):self.migrate()
        self.unchanged();self.assertEqual((self.root/'main.py').read_text(),'dirty')
        git(self.root,'restore','main.py')
        git(self.root,'branch','-f','main',self.bridge) # synthetic divergent
        with self.assertRaises(mt.MigrationError):self.migrate()
        self.unchanged();self.assertEqual(git(self.root,'rev-parse','refs/heads/main'),self.bridge)
        self.private_data()

    def test_checkout_failure_restores_state_and_legacy_branch(self):
        # First move local main back so the actual path requires a FF merge.
        git(self.root,'branch','-f','main',self.base)
        real=updates.git
        def fail(root,*args):
            if args[:2]==('merge','--ff-only'):raise subprocess.CalledProcessError(1,['git','merge'])
            return real(root,*args)
        with patch.object(updates,'git',side_effect=fail):
            with self.assertRaises(subprocess.CalledProcessError):self.migrate()
        self.unchanged();self.private_data()
        self.assertEqual(git(self.root,'rev-parse','refs/heads/main'),self.base)

    def test_protected_files_and_approval_pin(self):
        git(self.root,'switch','main');(self.root/'requirements.txt').write_text('different dependencies');self.commit('bad installer')
        bad=git(self.root,'rev-parse','HEAD');git(self.root,'switch','tuya-internet')
        with patch.object(mt,'APPROVED_MAIN',bad),patch.object(mt,'_fetch',return_value=bad):
            with self.assertRaises(mt.MigrationError):self.migrate()
        self.unchanged();self.private_data()


class FetchTest(unittest.TestCase):
    def test_fetch_pinned_main_only(self):
        target='a'*40;tip='b'*40
        with patch.object(mt,'APPROVED_MAIN',target),patch.object(updates,'git',side_effect=['',tip,'']) as mock:
            self.assertEqual(mt._fetch(Path('/synthetic')),target)
            args=mock.call_args_list[0].args
            self.assertIn(updates.REMOTE,args);self.assertIn('refs/heads/main:'+mt.REF,args)
            self.assertEqual(mock.call_args_list[2].args,(Path('/synthetic'),'merge-base','--is-ancestor',target,tip))


class AdminActionTest(unittest.IsolatedAsyncioTestCase):
    async def test_only_authenticated_https_confirmation_starts_once(self):
        import asyncio,ssl
        from aiohttp import TCPConnector,CookieJar
        from aiohttp.test_utils import TestClient,TestServer
        from meteo_sk import admin
        from meteo_sk.state import AppState
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'config.json'
            with patch('getpass.getpass',return_value='example-admin-password'),patch('builtins.print'):
                admin.setup(path)
            state=AppState();ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);ctx.load_cert_chain(path.parent/'.meteo-admin/tls.pem')
            server=TestServer(admin.application(path,state));await server.start_server(ssl=ctx)
            client=TestClient(server,connector=TCPConnector(ssl=False),cookie_jar=CookieJar(unsafe=True));await client.start_server()
            h={'Origin':str(client.make_url('/')).rstrip('/'),'X-Meteo':'1'}
            started=threading.Event();release=threading.Event();calls=[]
            def run(p,lock):calls.append(p);started.set();release.wait(3)
            try:
                with patch.object(mt,'available',return_value={'available':True,'target':'test','message':'ready'}),patch.object(mt,'migrate',side_effect=run):
                    self.assertEqual((await client.post('/api/migrate-main',headers=h,json={'confirm':True})).status,401)
                    r=await client.post('/api/login',headers=h,json={'password':'example-admin-password','display':True})
                    self.assertEqual(r.status,200)
                    self.assertEqual((await client.post('/api/migrate-main',headers=h,json={'confirm':True})).status,401)
                    r=await client.post('/api/login',headers=h,json={'password':'example-admin-password'});self.assertEqual(r.status,200)
                    self.assertEqual((await client.get('/api/status')).status,200)
                    self.assertFalse(started.is_set()) # no migration on status/login
                    self.assertEqual((await client.post('/api/migrate-main',json={'confirm':True})).status,403)
                    self.assertEqual((await client.post('/api/migrate-main',headers=h,json={'confirm':1})).status,400)
                    self.assertEqual((await client.post('/api/update',headers=h,json={'action':'install'})).status,400)
                    self.assertFalse(started.is_set())
                    self.assertEqual((await client.post('/api/migrate-main',headers=h,json={'confirm':True})).status,200)
                    self.assertTrue(await asyncio.to_thread(started.wait,1))
                    s=await (await client.get('/api/status')).json();self.assertTrue(s['migration']['busy']);self.assertFalse(s['migration']['available'])
                    self.assertEqual((await client.post('/api/migrate-main',headers=h,json={'confirm':True})).status,409)
                    self.assertEqual((await client.post('/api/restart',headers=h,json={})).status,409)
                    release.set();self.assertTrue(await asyncio.to_thread(state.update_restart.wait,1))
                    self.assertEqual(calls,[path])
                    self.assertFalse(state.restart.is_set())
            finally:
                release.set();await client.close()
