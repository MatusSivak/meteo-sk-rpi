import ssl
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree as ET
from aiohttp.test_utils import TestClient,TestServer
from aiohttp import TCPConnector, CookieJar
from meteo_sk import admin
from meteo_sk.state import AppState
from meteo_sk.services.hikvision_nas import NasClient,NasError,NAS,ITEM,Digest,parse_list,parse_item,private_ipv4,permitted_camera

NS='http://www.hikvision.com/ver20/XMLSchema'
# Reported legacy-camera XML schema, with synthetic IPs/share/account and no passwords.
LIST=b'<nasList xmlns="http://www.hikvision.com/ver20/XMLSchema" version="2.0"><nas xmlns="http://www.hikvision.com/ver20/XMLSchema" version="2.0"><id>1</id><addressingFormatType>ipaddress</addressingFormatType><ipAddress>10.1.1.31</ipAddress><portNo>0</portNo><nasType>NFS</nasType><path>/example-share</path><status>offline</status><capacity>0</capacity><freeSpace>0</freeSpace><property>RW</property><mountType>SMB/CIFS</mountType><userName>nasuser</userName></nas><supportMountType opt="NFS,SMB/CIFS"/><authentication opt="SMB/CIFS"/></nasList>'
ITEM_XML=LIST[LIST.index(b'<nas '):LIST.index(b'</nas>')+6]
OLD='10.1.1.31';NEW='192.168.50.76'
STATUS=b'<ResponseStatus xmlns="http://www.hikvision.com/ver20/XMLSchema" version="2.0"><statusCode>1</statusCode><statusString>OK</statusString></ResponseStatus>'
FORMAT_ERROR=b'<ResponseStatus xmlns="http://www.hikvision.com/ver20/XMLSchema" version="2.0"><requestURL>/ISAPI/ContentMgmt/Storage/nas/1</requestURL><statusCode>5</statusCode><statusString>Invalid Format</statusString><subStatusCode>badXmlFormat</subStatusCode></ResponseStatus>'
CHALLENGE=[('WWW-Authenticate','Digest realm="Hikvision", nonce="test-nonce", qop="auth", algorithm=MD5, opaque="opaque"')]


class WireTest(unittest.TestCase):
    def test_exact_schema_requires_share_password_preserves_settings(self):
        item=parse_list(LIST)
        self.assertEqual(item.configuration,parse_item(ITEM_XML).configuration)
        self.assertEqual(item.preview(),{'id':1,'ip':OLD,'path':'/example-share','nas_type':'NFS','mount_type':'SMB/CIFS','username':'nasuser','status':'offline','needs_password':True})
        with self.assertRaises(NasError):item.update_xml(NEW,'')
        root=ET.fromstring(item.update_xml(NEW,'share-&<>password'))
        self.assertEqual(root.tag,'{'+NS+'}nas');self.assertEqual(root.get('version'),'2.0')
        fields={x.tag.split('}')[1]:x.text for x in root}
        self.assertEqual(fields,{'id':'1','addressingFormatType':'ipaddress','ipAddress':NEW,'portNo':'0','nasType':'NFS','path':'/example-share','property':'RW','mountType':'SMB/CIFS','userName':'nasuser','password':'share-&<>password'})
        self.assertNotIn('status',fields);self.assertNotIn('capacity',fields);self.assertNotIn('freeSpace',fields)
        self.assertNotIn('password',item.preview())

    def test_manual_camera_requires_same_lan_and_not_pi_or_browser(self):
        self.assertEqual(permitted_camera('192.168.50.19','192.168.50.123','192.168.50.5','192.168.50.8'),'192.168.50.19')
        for target in ('192.168.51.19','192.168.50.5','192.168.50.8','192.168.50.255','1.1.1.1'):
            with self.assertRaises(NasError):permitted_camera(target,'192.168.50.123','192.168.50.5','192.168.50.8')
        self.assertEqual(permitted_camera('192.168.50.123','192.168.50.123','127.0.0.1','127.0.0.1'),'192.168.50.123')

    def test_refuse_unknown_xml_addresses_basic_digest(self):
        for ip in ('http://192.168.0.1','192.168.0.01','127.0.0.1','1.1.1.1','192.168.0.1:80','192.168.0.1/a','169.254.169.254','::1'):
            with self.assertRaises(NasError):private_ipv4(ip)
        with self.assertRaises(NasError):parse_list(LIST.replace(b'<property>',b'<unknown>new</unknown><property>'))
        with self.assertRaises(NasError):parse_list(b'<!DOCTYPE nasList [<!ENTITY x "a">]>'+LIST)
        with self.assertRaises(NasError):parse_item(ITEM_XML.replace(b'<mountType>SMB/CIFS</mountType>',b''))
        digest=Digest('admin','camera-secret')
        with self.assertRaises(NasError):digest.challenge([('WWW-Authenticate','Basic realm="camera"')])
        digest.challenge(CHALLENGE)
        h=digest.header('PUT',ITEM)
        self.assertIn('Digest username="admin"',h);self.assertIn('opaque="opaque"',h)
        self.assertIn('uri="'+ITEM+'"',h);self.assertNotIn('camera-secret',h)
        with self.assertRaises(NasError):NasClient('192.168.50.123',80,'admin','camera-secret')._exchange('PUT',ITEM+'/format',b'secret')
        with self.assertRaises(NasError):NasClient('192.168.50.123',80,'admin','camera-secret')._exchange('DELETE',ITEM)
        with self.assertRaises(NasError):NasClient('192.168.50.123',80,'admin','camera-secret')._exchange('PUT',ITEM,b'secret')
        client=NasClient('192.168.50.123',80,'admin','camera-secret');client.auth.challenge(CHALLENGE)
        with self.assertRaises(NasError):client._exchange('PUT',NAS,b'secret') # No authorized preview.


class FakeCamera:
    def __init__(self):self.current=OLD;self.calls=[];self.fail=False
    def exchange(self,client,method,path,body=None):
        self.calls.append((method,path,body))
        if method=='GET':
            if client.auth.params is None:return 401,CHALLENGE,b''
            data=(LIST if path==NAS else ITEM_XML).replace(OLD.encode(),self.current.encode())
            return 200,[],data
        if method=='PUT' and path==ITEM:
            root=ET.fromstring(body)
            self.current=root.findtext('{'+NS+'}ipAddress')
            if self.fail:raise NasError('Odpoveď sa stratila.')
            return 200,[],STATUS
        raise AssertionError('Unexpected endpoint')


class LegacyCamera(FakeCamera):
    def __init__(self):
        super().__init__();self.list_xml=LIST;self.item_status=400;self.item_error=FORMAT_ERROR
        self.fail_list=False;self.reject_write=False
    def exchange(self,client,method,path,body=None):
        self.calls.append((method,path,body))
        if method=='GET':
            if client.auth.params is None:return 401,CHALLENGE,b''
            if path==NAS:
                if self.fail_list:return 401,CHALLENGE,b'private-remote-body'
                return 200,[],self.list_xml.replace(OLD.encode(),self.current.encode())
            if path==ITEM:
                if self.item_status==200 and self.item_error is None:
                    return 200,[],ITEM_XML.replace(OLD.encode(),self.current.encode())
                return self.item_status,CHALLENGE if self.item_status==401 else [],self.item_error
        if method=='PUT' and path in (NAS,ITEM):
            if self.reject_write:return 400,[],FORMAT_ERROR
            root=ET.fromstring(body)
            item=root.find('{'+NS+'}nas') if path==NAS else root
            self.current=item.findtext('{'+NS+'}ipAddress')
            if self.fail:raise NasError('Odpoveď sa stratila.')
            return 200,[],STATUS
        raise AssertionError('Unexpected endpoint')


class LegacyWireTest(unittest.TestCase):
    def setUp(self):
        self.fake=LegacyCamera();fake=self.fake
        p=patch.object(NasClient,'_exchange',lambda client,*a:fake.exchange(client,*a));p.start();self.addCleanup(p.stop)
    def camera(self):return NasClient('192.168.50.123',80,'admin','camera-secret')
    def writes(self):return [call for call in self.fake.calls if call[0]=='PUT']

    def test_exact_error_singleton_list_write_and_readback(self):
        preview=self.camera().read();self.assertEqual(preview.mode,'list')
        self.assertEqual(preview.preview()['access_mode'],'list');self.assertFalse(self.writes())
        r=self.camera().apply(preview.configuration,NEW,'share-&<>password')
        self.assertTrue(r['verified']);self.assertTrue(r['acknowledged']);self.assertEqual(r['current']['ip'],NEW)
        self.assertNotIn('share-&<>password',str(r))
        self.assertEqual(len(self.writes()),1);self.assertEqual(self.writes()[0][1],NAS)
        root=ET.fromstring(self.writes()[0][2]);self.assertEqual(root.tag,'{'+NS+'}nasList');self.assertEqual(root.get('version'),'2.0')
        self.assertEqual(len(root),1);item=root[0];self.assertEqual(item.tag,'{'+NS+'}nas');self.assertEqual(item.get('version'),'2.0')
        self.assertEqual({x.tag.split('}')[1]:x.text for x in item},{'id':'1','addressingFormatType':'ipaddress','ipAddress':NEW,'portNo':'0','nasType':'NFS','path':'/example-share','property':'RW','mountType':'SMB/CIFS','userName':'nasuser','password':'share-&<>password'})
        i=next(i for i,c in enumerate(self.fake.calls) if c[0]=='PUT')
        self.assertEqual([(m,p) for m,p,b in self.fake.calls[i+1:]],[('GET',NAS)])

    def test_http_200_exact_error_is_also_supported(self):
        self.fake.item_status=200
        preview=self.camera().read();self.assertEqual(preview.mode,'list')
        r=self.camera().apply(preview.configuration,NEW,'example-share-secret')
        self.assertTrue(r['verified']);self.assertEqual(len(self.writes()),1);self.assertEqual(self.writes()[0][1],NAS)

    def test_multiple_or_unknown_records_never_list_write(self):
        original=self.fake.list_xml
        for xml in (LIST.replace(b'</nas>',b'</nas>'+ITEM_XML.replace(b'<id>1</id>',b'<id>2</id>')),
                    LIST.replace(b'</nas>',b'</nas>'+b'<nas><id>2</id></nas>'),
                    LIST.replace(b'<mountType>',b'<unknown>new</unknown><mountType>'),
                    LIST.replace(b'<path>',b'<path unknown="metadata">'),
                    LIST.replace(b'<nasList ',b'<nasList unknown="metadata" '),
                    LIST.replace(b'</nasList>',b'<authentication opt="SMB/CIFS"/></nasList>')):
            self.fake.list_xml=xml
            with self.assertRaises(NasError):self.camera().read()
        self.fake.list_xml=original;preview=self.camera().read()
        self.fake.list_xml=LIST.replace(b'</nas>',b'</nas>'+ITEM_XML.replace(b'<id>1</id>',b'<id>2</id>'))
        with self.assertRaises(NasError):self.camera().apply(preview.configuration,NEW,'secret')
        self.assertFalse(self.writes())

    def test_auth_failure_and_other_responses_never_select_list(self):
        for status,data in ((401,FORMAT_ERROR),(403,FORMAT_ERROR),(429,FORMAT_ERROR),
                         (200,FORMAT_ERROR.replace(b'/ISAPI/ContentMgmt/Storage/nas/1',b'')),
                         (200,FORMAT_ERROR.replace(b'Invalid Format',b'Invalid XML Format')),
                         (200,FORMAT_ERROR.replace(b'badXmlFormat',b'badXmlContent')),
                         (400,FORMAT_ERROR.replace(b'badXmlFormat',b'badXmlContent')),
                         (400,FORMAT_ERROR.replace(b'<statusCode>5<',b'<statusCode>4<')),
                         (400,FORMAT_ERROR.replace(b'Invalid Format',b'private-error-text')),
                         (400,FORMAT_ERROR.replace(b'/nas/1',b'/nas/2')),(400,b'private-error-text')):
            self.fake.item_status=status;self.fake.item_error=data
            with self.assertRaises(NasError) as caught:self.camera().read()
            self.assertIn(f'HTTP {status}',str(caught.exception));self.assertIn('detail NAS',str(caught.exception));self.assertNotIn('private-error-text',str(caught.exception))
        self.fake.fail_list=True
        with self.assertRaisesRegex(NasError,'zoznam NAS: HTTP 401'):self.camera().read()
        self.assertFalse(self.writes())

    def test_stale_list_and_changed_mode_no_write(self):
        preview=self.camera().read();self.fake.current='192.168.50.44'
        with self.assertRaises(NasError):self.camera().apply(preview.configuration,NEW,'secret')
        self.fake.current=OLD;preview=self.camera().read();self.fake.item_status=200;self.fake.item_error=None
        with self.assertRaises(NasError):self.camera().apply(preview.configuration,NEW,'secret')
        preview=self.camera().read();self.fake.item_status=400;self.fake.item_error=FORMAT_ERROR
        with self.assertRaises(NasError):self.camera().apply(preview.configuration,NEW,'secret')
        self.assertFalse(self.writes())

    def test_lost_reply_and_rejected_write_never_repeat(self):
        preview=self.camera().read();self.fake.fail=True
        r=self.camera().apply(preview.configuration,NEW,'secret')
        self.assertTrue(r['verified']);self.assertFalse(r['acknowledged']);self.assertEqual(len(self.writes()),1)
        self.fake.fail=False;self.fake.reject_write=True;self.fake.current=OLD;self.fake.calls.clear()
        preview=self.camera().read();r=self.camera().apply(preview.configuration,NEW,'secret')
        self.assertFalse(r['verified']);self.assertFalse(r['acknowledged']);self.assertEqual(len(self.writes()),1)
        self.assertIn('PUT zoznam NAS: HTTP 400 · ISAPI 5 (badXmlFormat)',r['message'])


class AdminTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name)/'config.json'
        with patch('getpass.getpass',return_value='example-admin-password'),patch('builtins.print'):
            admin.setup(self.path)
        admin.merge(self.path,{'camera.ip':'192.168.50.123','camera.user':'admin','camera.password':'saved-camera-secret'})
        ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);ctx.load_cert_chain(self.path.parent/'.meteo-admin/tls.pem')
        self.server=TestServer(admin.application(self.path,AppState()))
        await self.server.start_server(ssl=ctx)
        self.client=TestClient(self.server,connector=TCPConnector(ssl=False),cookie_jar=CookieJar(unsafe=True))
        await self.client.start_server()
        self.addAsyncCleanup(self.client.close)
        self.origin=str(self.client.make_url('/')).rstrip('/')
        self.headers={'Origin':self.origin,'X-Meteo':'1'}
        r=await self.client.post('/api/login',headers=self.headers,json={'password':'example-admin-password'})
        self.assertEqual(r.status,200)
        self.fake=FakeCamera()
        fake=self.fake
        p=patch.object(NasClient,'_exchange',lambda client,*a:fake.exchange(client,*a));p.start();self.addCleanup(p.stop)
        self.data={'saved':True,'camera_ip':'192.168.50.123','scheme':'http','camera_user':'','camera_password':'','new_ip':NEW}

    async def preview(self):
        r=await self.client.post('/api/nas/preview',headers=self.headers,json=self.data)
        self.assertEqual(r.status,200,await r.text())
        return await r.json()

    async def apply(self,token,password='sharesmb-secret',data=None):
        return await self.client.post('/api/nas/apply',headers=self.headers,json={**(data or self.data),'preview':token,'nas_password':password})

    async def test_preview_explicit_confirm_only_one_put_and_readback(self):
        d=await self.preview()
        self.assertEqual(d['current']['ip'],OLD)
        self.assertEqual(d['current']['mount_type'],'SMB/CIFS')
        self.assertEqual(d['current']['nas_type'],'NFS')
        self.assertTrue(all(call[0]=='GET' for call in self.fake.calls))
        self.assertNotIn('saved-camera-secret',str(d))
        r=await self.apply(d['preview'])
        self.assertEqual(r.status,200,await r.text());j=await r.json();self.assertTrue(j['verified'])
        self.assertEqual(j['current']['ip'],NEW);self.assertNotIn('sharesmb-secret',str(j))
        puts=[call for call in self.fake.calls if call[0]=='PUT']
        self.assertEqual(len(puts),1);self.assertEqual(puts[0][1],ITEM)
        root=ET.fromstring(puts[0][2]);self.assertEqual(root.findtext('{'+NS+'}path'),'/example-share')
        self.assertEqual(root.findtext('{'+NS+'}mountType'),'SMB/CIFS');self.assertEqual(root.findtext('{'+NS+'}nasType'),'NFS')
        self.assertEqual((await self.apply(d['preview'])).status,400)
        self.assertEqual(len([c for c in self.fake.calls if c[0]=='PUT']),1)

    async def test_stale_preview_and_missing_password_no_write(self):
        d=await self.preview();self.fake.current='192.168.50.44'
        self.assertEqual((await self.apply(d['preview'])).status,400)
        d=await self.preview()
        self.assertEqual((await self.apply(d['preview'],password='')).status,400)
        self.assertFalse(any(c[0]=='PUT' for c in self.fake.calls))

    async def test_requires_full_session_tls_csrf_and_token(self):
        self.assertEqual((await self.client.post('/api/nas/preview',json=self.data)).status,403)
        self.assertEqual((await self.apply('invented')).status,400)
        self.assertFalse(self.fake.calls)
        d=await self.preview()
        self.assertEqual((await self.apply(d['preview'],data={**self.data,'new_ip':'192.168.50.88'})).status,400)
        self.assertFalse(any(c[0]=='PUT' for c in self.fake.calls))
        # Pairing-only credential can use portal but cannot configure NAS.
        r=await self.client.post('/api/login',headers=self.headers,json={'password':'example-admin-password','display':True})
        self.assertEqual(r.status,200)
        self.assertEqual((await self.client.post('/api/nas/preview',headers=self.headers,json=self.data)).status,401)

    async def test_lost_reply_reads_back_without_repeating_put(self):
        d=await self.preview();self.fake.fail=True
        r=await self.apply(d['preview'])
        j=await r.json();self.assertTrue(j['verified']);self.assertFalse(j['acknowledged'])
        self.assertEqual(len([c for c in self.fake.calls if c[0]=='PUT']),1)


class LegacyAdminTest(AdminTest):
    async def asyncSetUp(self):
        await super().asyncSetUp();self.fake=LegacyCamera();fake=self.fake
        p=patch.object(NasClient,'_exchange',lambda client,*a:fake.exchange(client,*a));p.start();self.addCleanup(p.stop)

    async def test_preview_explicit_confirm_only_one_put_and_readback(self):
        d=await self.preview();self.assertEqual(d['current']['access_mode'],'list')
        self.assertTrue(all(c[0]=='GET' for c in self.fake.calls))
        r=await self.apply(d['preview']);self.assertEqual(r.status,200,await r.text())
        j=await r.json();self.assertTrue(j['verified']);self.assertEqual(j['current']['ip'],NEW)
        puts=[call for call in self.fake.calls if call[0]=='PUT'];self.assertEqual(len(puts),1);self.assertEqual(puts[0][1],NAS)
        self.assertEqual((await self.apply(d['preview'])).status,400)
        self.assertEqual(len([c for c in self.fake.calls if c[0]=='PUT']),1)

    async def test_http_200_exact_application_error_route(self):
        self.fake.item_status=200
        d=await self.preview();self.assertEqual(d['current']['access_mode'],'list')
        r=await self.apply(d['preview']);self.assertEqual(r.status,200);self.assertTrue((await r.json())['verified'])
        self.assertEqual(len([c for c in self.fake.calls if c[0]=='PUT' and c[1]==NAS]),1)

    async def test_no_list_preview_if_multiple(self):
        self.fake.list_xml=LIST.replace(b'</nas>',b'</nas>'+ITEM_XML.replace(b'<id>1</id>',b'<id>2</id>'))
        r=await self.client.post('/api/nas/preview',headers=self.headers,json=self.data)
        self.assertEqual(r.status,400);j=await r.json();self.assertIn('presne jeden',j['error']);self.assertNotIn('preview',j)
        self.assertFalse(any(c[0]=='PUT' for c in self.fake.calls))
