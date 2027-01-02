"""Bounded ISAPI NAS #1 endpoint, not a generic camera proxy.

Hikvision's RaCM ISAPI guide documents GET/PUT of an individual NAS <nas>
resource and marks status/capacity/freeSpace read-only. Modern cameras also
return mountType: preserve it exactly as observed in the GET representation.
Refuse unknown schemas rather than guessing firmware-specific fields.
"""
from dataclasses import dataclass
import hashlib
import http.client
import ipaddress
import re
import secrets
import ssl
from urllib.request import parse_http_list, parse_keqv_list
from xml.etree import ElementTree as ET

NAS = '/ISAPI/ContentMgmt/Storage/nas'
ITEM = NAS + '/1'
MAX_XML = 65536
LOCAL = tuple(ipaddress.ip_network(n) for n in ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16'))
NAMESPACES = ('http://www.hikvision.com/ver20/XMLSchema','http://www.isapi.org/ver20/XMLSchema')
WRITE = frozenset(('id','addressingFormatType','ipAddress','portNo','nasType','path','property','group','mountType','userName'))
READ = frozenset(('status','capacity','freeSpace','password','supportMountType','authentication'))
REQUIRED = WRITE - {'group','userName'}


class NasError(Exception):
    """Only a fixed safe, localised message; never include a remote body."""


def private_ipv4(raw):
    try:
        address = ipaddress.IPv4Address(raw) if isinstance(raw,str) else None
        if address is not None and str(address)==raw and any(address in net for net in LOCAL):
            return str(address)
    except ValueError:
        pass
    raise NasError('Použi konkrétnu privátnu IPv4 adresu domácej siete.')


def permitted_camera(ip, configured, server_ip, browser_ip):
    """An alternate camera must share the actual Pi and browser /24 LAN.
    Configured cameras may be on a deliberately routed private subnet.
    Never allow a manual override of Pi/browser addresses or broadcast.
    """
    target=private_ipv4(ip)
    if target==configured:
        return target
    try:
        local=ipaddress.IPv4Address(private_ipv4(server_ip))
        remote=ipaddress.IPv4Address(private_ipv4(browser_ip))
        address=ipaddress.IPv4Address(target)
        net=ipaddress.IPv4Network(f'{local}/24',strict=False)
        if remote in net and address in net and address not in (local,remote,net.network_address,net.broadcast_address):
            return target
    except (ValueError,NasError):
        pass
    raise NasError('Iná kamera musí byť v rovnakej privátnej /24 sieti ako Pi a prehliadač.')


def _text(value, limit):
    if not isinstance(value,str) or len(value)>limit or any(ord(ch)<32 or ord(ch)==127 for ch in value):
        raise NasError('Nepodporovaný formát hodnoty.')
    return value


def _root(raw):
    if not isinstance(raw,bytes) or len(raw)>MAX_XML or b'\x00' in raw:
        raise NasError('Kamera vrátila nepodporované XML.')
    try:
        text = raw.decode('utf-8-sig')
        if re.search(r'<!\s*(?:DOCTYPE|ENTITY)',text,re.I):
            raise ValueError()
        return ET.fromstring(text)
    except (ValueError,UnicodeError,ET.ParseError):
        raise NasError('Kamera vrátila nepodporované XML.') from None


def _ns(element, name):
    for ns in NAMESPACES:
        if element.tag == '{'+ns+'}'+name and element.get('version') in ('1.0','2.0'):
            return ns,element.get('version')
    raise NasError('Kamera nepodporuje očakávanú verziu NAS ISAPI.')


@dataclass(frozen=True)
class NasItem:
    namespace: str
    version: str
    values: tuple
    status: str

    @property
    def fields(self):
        return dict(self.values)

    def preview(self):
        x=self.fields
        return {'id':1,'ip':x['ipAddress'],'path':x['path'],'nas_type':x['nasType'],
                'mount_type':x['mountType'],'username':x.get('userName',''),
                'status':self.status,'needs_password':x['mountType']=='SMB/CIFS'}

    @property
    def configuration(self):
        return self.namespace,self.version,tuple(sorted(self.values))

    def update_xml(self, new_ip, password):
        new_ip=private_ipv4(new_ip)
        smb=self.fields['mountType']=='SMB/CIFS'
        if smb and not _text(password,256):
            raise NasError('Pri SMB/CIFS zadaj existujúce heslo zdieľania NAS.')
        if not smb and password:
            raise NasError('NFS nevyžaduje SMB heslo.')
        element=ET.Element('nas',{'xmlns':self.namespace,'version':self.version})
        for name,value in self.values:
            ET.SubElement(element,name).text=new_ip if name=='ipAddress' else value
            if smb and name=='userName':
                ET.SubElement(element,'password').text=password
        return ET.tostring(element,encoding='utf-8',xml_declaration=True)


def _parse_item(element):
    ns,version=_ns(element,'nas')
    prefix='{'+ns+'}'
    seen={}; values=[]
    for sub in element:
        if not isinstance(sub.tag,str) or not sub.tag.startswith(prefix):
            raise NasError('Kamera má neznáme polia NAS; konfiguráciu nemením.')
        name=sub.tag[len(prefix):]
        if name in seen or name not in WRITE|READ or len(sub):
            raise NasError('Kamera má neznáme polia NAS; konfiguráciu nemením.')
        value=_text(sub.text or '',1024)
        seen[name]=value
        if name in WRITE:
            values.append((name,value))
    if not REQUIRED.issubset(seen) or seen['id']!='1' or seen['addressingFormatType']!='ipaddress':
        raise NasError('Kamera nevrátila úplné údaje existujúceho NAS č. 1.')
    private_ipv4(seen['ipAddress'])
    if (seen['nasType'] not in ('NFS','iSCSI') or seen['mountType'] not in ('NFS','SMB/CIFS')
            or not seen['path'] or len(seen['path'])>512 or seen['property'] not in ('RW','RO','RDD','Redund')
            or not seen['portNo'].isdigit() or int(seen['portNo'])>65535):
        raise NasError('Tento typ konfigurácie NAS nepodporujem; nič nemením.')
    if seen['mountType']=='SMB/CIFS' and not seen.get('userName'):
        raise NasError('SMB/CIFS zdieľanie nemá známe používateľské meno; nič nemením.')
    return NasItem(ns,version,tuple(values),seen.get('status') or 'neznámy')


def parse_list(raw):
    root=_root(raw);ns,_=_ns(root,'nasList');prefix='{'+ns+'}'
    found=[]
    for item in root:
        if item.tag == prefix+'nas':
            ids=item.findall(prefix+'id')
            if len(ids)==1 and ids[0].text=='1':
                found.append(_parse_item(item))
        elif item.tag not in (prefix+'supportMountType',prefix+'authentication'):
            raise NasError('Kamera vrátila neznámy zoznam NAS.')
    if len(found)!=1:
        raise NasError('Existujúci NAS č. 1 sa nepodarilo jednoznačne nájsť.')
    return found[0]


def parse_item(raw):
    return _parse_item(_root(raw))


def _quoted(value):
    if not isinstance(value,str) or not value.isascii() or not value.isprintable() or len(value)>1024:
        raise NasError('Kamera vrátila nepodporovanú autentifikáciu HTTP Digest.')
    return '"'+value.replace('\\','\\\\').replace('"','\\"')+'"'


class Digest:
    def __init__(self,user,password):
        if not isinstance(user,str) or not re.fullmatch(r'[A-Za-z0-9_.@-]{1,64}',user) or not _text(password,256):
            raise NasError('Zadaj používateľa a heslo kamery.')
        self.user,self.password=user,password
        self.params=None;self.nc=0

    def challenge(self, headers):
        for k,v in headers:
            if k.lower()!='www-authenticate' or not v.lower().startswith('digest '):continue
            try:
                p={k.lower():v for k,v in parse_keqv_list(parse_http_list(v[7:])).items()}
                algorithm=p.get('algorithm','MD5').upper()
                if algorithm not in ('MD5','SHA-256'):continue
                if p.get('qop') and 'auth' not in [q.strip() for q in p['qop'].split(',')]:continue
                if not p.get('realm') or not p.get('nonce'):continue
                for field in ('realm','nonce','opaque'):
                    if field in p:_quoted(p[field])
                p['algorithm']=algorithm
                self.params=p;self.nc=0;return
            except (ValueError,TypeError,NasError):
                continue
        raise NasError('Kamera neponúka podporované Digest overenie. Basic cez HTTP nepoužívam.')

    def header(self,method,uri):
        if self.params is None:return None
        p=self.params
        hashfn=hashlib.md5 if p['algorithm']=='MD5' else hashlib.sha256
        def h(s):return hashfn(s.encode('utf-8')).hexdigest()
        a1=h(f"{self.user}:{p['realm']}:{self.password}")
        a2=h(f'{method}:{uri}')
        auth=[f'username={_quoted(self.user)}',f'realm={_quoted(p["realm"])}',f'nonce={_quoted(p["nonce"])}',
              f'uri={_quoted(uri)}',f'algorithm={p["algorithm"]}']
        if 'opaque' in p:auth.append('opaque='+_quoted(p['opaque']))
        if p.get('qop'):
            self.nc+=1;nc=f'{self.nc:08x}';cnonce=secrets.token_hex(8)
            result=h(f'{a1}:{p["nonce"]}:{nc}:{cnonce}:auth:{a2}')
            auth.extend(('qop=auth',f'nc={nc}',f'cnonce={_quoted(cnonce)}'))
        else:
            result=h(f'{a1}:{p["nonce"]}:{a2}')
        auth.append('response='+_quoted(result))
        return 'Digest '+', '.join(auth)


class NasClient:
    def __init__(self, ip, port, user, password, scheme="http"):
        self.ip=private_ipv4(ip)
        if scheme not in ("http","https"):
            raise NasError("Neplatný protokol kamery.")
        self.scheme=scheme
        if type(port) is not int or not 1<=port<=65535:
            raise NasError('Neplatný lokálny port kamery.')
        self.port=port
        self.auth=Digest(user,password)

    def _exchange(self,method,path,body=None):
        # No proxy, redirects, DNS, ad-hoc URL, or user-controlled method.
        if (method,path) not in (('GET',NAS),('GET',ITEM),('PUT',ITEM)):
            raise NasError('Nepovolená operácia NAS.')
        headers={'Connection':'close','Accept':'application/xml','User-Agent':'MeteoSK-NAS/1'}
        auth=self.auth.header(method,path)
        if auth:headers['Authorization']=auth
        if method=='PUT':
            if not auth or body is None:raise NasError('Zmena NAS vyžaduje overený Digest prístup.')
            headers['Content-Type']='application/xml; charset=utf-8'
        conn=(http.client.HTTPSConnection(self.ip,self.port,timeout=4,context=ssl.create_default_context())
              if self.scheme=="https" else http.client.HTTPConnection(self.ip,self.port,timeout=4))
        try:
            conn.request(method,path,body=body,headers=headers)
            res=conn.getresponse();data=res.read(MAX_XML+1)
            if len(data)>MAX_XML:raise NasError('Odpoveď kamery je príliš veľká.')
            return res.status,res.getheaders(),data
        except ssl.SSLCertVerificationError:
            raise NasError("Certifikát HTTPS kamery sa nepodarilo overiť. Automaticky na HTTP neprepínam.") from None
        except (OSError,ValueError,http.client.HTTPException):
            raise NasError('Kamera neodpovedala alebo spojenie zlyhalo.') from None
        finally:conn.close()

    def _get(self,path):
        status,headers,data=self._exchange('GET',path)
        if status==401:
            self.auth.challenge(headers)
            status,headers,data=self._exchange('GET',path)
        if status!=200:
            raise NasError('Kamera odmietla čítanie NAS. Skontroluj Digest heslo a podporu ISAPI.')
        if self.auth.params is None:
            raise NasError('Kamera nevyžiadala Digest overenie; zmenu neumožním.')
        return data

    def read(self):
        listed=parse_list(self._get(NAS))
        detail=parse_item(self._get(ITEM))
        if listed.configuration!=detail.configuration:
            raise NasError('Zoznam a detail NAS sa nezhodujú. Nič nemením.')
        return detail

    def apply(self,before,new_ip,password):
        # Re-read immediately before the sole write, never overwrite a stale preview.
        current=self.read()
        if current.configuration!=before:
            raise NasError('Konfigurácia sa od náhľadu zmenila; načítaj nový náhľad.')
        if current.fields['ipAddress']==new_ip:
            raise NasError('NAS už má zadanú IP adresu; nič nemením.')
        xml=current.update_xml(new_ip,password)
        acknowledged=False
        try:
            status,_,raw=self._exchange('PUT',ITEM,xml)
            if status==200:
                root=_root(raw);ns,_=_ns(root,'ResponseStatus')
                acknowledged=root.findtext('{'+ns+'}statusCode')=='1'
        except NasError:
            pass # A timeout may happen after a write. Read back; never retry the PUT.
        try:
            after=self.read()
        except NasError:
            return {'verified':False,'acknowledged':acknowledged,'message':'Zmenu neviem overiť. Pred ďalším pokusom načítaj aktuálny stav NAS.'}
        expected=current.fields;expected['ipAddress']=new_ip
        verified=after.fields==expected and after.namespace==current.namespace and after.version==current.version
        return {'verified':verified,'acknowledged':acknowledged,'current':after.preview(),
                'message':('IP uložená a overená; stav úložiska over ešte po pripojení.' if verified else
                           'Po zápise sa konfigurácia nezhoduje s náhľadom. Nič ďalšie nemením; skontroluj aktuálny stav.')}
