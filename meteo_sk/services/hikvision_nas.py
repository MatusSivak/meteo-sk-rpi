"""Bounded ISAPI NAS #1 endpoint, not a generic camera proxy.

Hikvision's RaCM ISAPI guide §§20.5–20.6 documents GET/PUT of a <nasList>
and an individual <nas> resource, marking status/capacity/freeSpace read-only.
The list-write fallback is restricted to exactly one existing NAS #1, only
when an authenticated individual GET returns the observed format error. Modern cameras also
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


class _UnsupportedItem(NasError):
    """The specific authenticated legacy firmware per-item format error."""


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

    def _updated_element(self, new_ip, password, namespace=True):
        new_ip=private_ipv4(new_ip)
        smb=self.fields['mountType']=='SMB/CIFS'
        if smb and not _text(password,256):
            raise NasError('Pri SMB/CIFS zadaj existujúce heslo zdieľania NAS.')
        if not smb and password:
            raise NasError('NFS nevyžaduje SMB heslo.')
        attributes={'version':self.version}
        if namespace:attributes['xmlns']=self.namespace
        element=ET.Element('nas',attributes)
        for name,value in self.values:
            ET.SubElement(element,name).text=new_ip if name=='ipAddress' else value
            if smb and name=='userName':
                ET.SubElement(element,'password').text=password
        return element

    def update_xml(self,new_ip,password):
        return ET.tostring(self._updated_element(new_ip,password),encoding='utf-8',xml_declaration=True)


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
    status=seen.get('status')
    known_status=('ok','unformatted','error','idle','mismatch','offline','smartFailed','reparing','formating','notexist')
    return NasItem(ns,version,tuple(values),status if status in known_status else 'neznámy')


@dataclass(frozen=True)
class _Collection:
    namespace: str
    version: str
    item: NasItem
    count: int
    strict: bool

    def single(self):
        if self.count!=1 or not self.strict:
            raise NasError('Starší režim vyžaduje presne jeden existujúci NAS č. 1 a známy formát zoznamu. Nič nemením.')
        return NasRead(self.item,'list',self.namespace,self.version)


@dataclass(frozen=True)
class NasRead:
    item: NasItem
    mode: str
    list_namespace: str = ''
    list_version: str = ''

    @property
    def fields(self):return self.item.fields

    @property
    def configuration(self):
        # Binds the exact supported endpoint/schema to the preview token.
        return self.mode,self.list_namespace,self.list_version,self.item.configuration

    def preview(self):return {**self.item.preview(),'access_mode':self.mode}

    def update_xml(self,new_ip,password):
        if self.mode=='item':return self.item.update_xml(new_ip,password)
        if self.mode!='list' or self.item.namespace!=self.list_namespace:
            raise NasError('Neznámy režim zápisu NAS.')
        root=ET.Element('nasList',{'xmlns':self.list_namespace,'version':self.list_version})
        root.append(self.item._updated_element(new_ip,password,namespace=False))
        return ET.tostring(root,encoding='utf-8',xml_declaration=True)


def _whitespace(value):return not value or not value.strip()


def _strict_item(item,prefix):
    if set(item.attrib)!={'version'} or not _whitespace(item.text) or not _whitespace(item.tail):return False
    for field in item:
        name=field.tag[len(prefix):] if isinstance(field.tag,str) and field.tag.startswith(prefix) else ''
        if not name or not _whitespace(field.tail) or len(field):return False
        if name in ('supportMountType','authentication'):
            if set(field.attrib)-{'opt'}:return False
        elif field.attrib:return False
    return True


def _parse_collection(raw):
    root=_root(raw);ns,version=_ns(root,'nasList');prefix='{'+ns+'}'
    found=[];count=0;capabilities=set()
    strict=set(root.attrib)=={'version'} and _whitespace(root.text) and _whitespace(root.tail)
    for item in root:
        if item.tag == prefix+'nas':
            count+=1
            ids=item.findall(prefix+'id')
            if len(ids)==1 and ids[0].text=='1':
                found.append(_parse_item(item))
                strict=strict and _strict_item(item,prefix)
        elif item.tag in (prefix+'supportMountType',prefix+'authentication'):
            # Firmware capabilities are read-only; never echo them in a PUT.
            strict=(strict and item.tag not in capabilities and not len(item)
                    and not (set(item.attrib)-{'opt'}) and _whitespace(item.text) and _whitespace(item.tail))
            capabilities.add(item.tag)
        else:
            raise NasError('Kamera vrátila neznámy zoznam NAS.')
    if len(found)!=1:
        raise NasError('Existujúci NAS č. 1 sa nepodarilo jednoznačne nájsť.')
    return _Collection(ns,version,found[0],count,strict)


def parse_list(raw):return _parse_collection(raw).item


def parse_item(raw):
    return _parse_item(_root(raw))


# Deliberately allowlist known standard codes and the single observed legacy
# error. Neither a remote response body nor arbitrary remote strings are shown.
_STATUS_CODES=frozenset(str(n) for n in range(1,8))
_SUBSTATUS=frozenset(('ok','badXmlFormat','badXmlContent','invalidOperation','notSupport','noPermission','deviceBusy','deviceError'))
_FORMAT_HTTP=frozenset((400,404,405,422,500,501))


def _response_status(raw):
    try:
        root=_root(raw);ns,_=_ns(root,'ResponseStatus');prefix='{'+ns+'}'
    except NasError:return None
    keys=('statusCode','statusString','subStatusCode','requestURL')
    out={}
    for key in keys:
        fields=root.findall(prefix+key)
        if len(fields)>1 or (fields and len(fields[0])):return None
        out[key]=(fields[0].text or '') if fields else ''
    return out


def _unsupported_item(status,raw):
    if status!=200 and status not in _FORMAT_HTTP:return False
    code=_response_status(raw)
    if not code or code['statusCode']!='5' or code['subStatusCode']!='badXmlFormat':return False
    if status==200:
        # Some legacy firmware reports its application-layer error with HTTP
        # 200. Require the exact reported string and item URL, not a generic
        # success/error payload or an omitted request URL.
        return code['statusString']=='Invalid Format' and code['requestURL']==ITEM
    return code['statusString'] in ('Invalid Format','Invalid XML Format') and code['requestURL'] in ('',ITEM)


def _endpoint(path):return 'zoznam NAS' if path==NAS else 'detail NAS č. 1'


def _diagnostic(method,path,status,raw):
    code=_response_status(raw)
    label=f'{method} {_endpoint(path)}: HTTP {status}'
    if code and code['statusCode'] in _STATUS_CODES:
        label+=' · ISAPI '+code['statusCode']
        if code['subStatusCode'] in _SUBSTATUS:label+=' ('+code['subStatusCode']+')'
    return label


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
        self._write_authorized=None

    def _exchange(self,method,path,body=None):
        # No proxy, redirects, DNS, ad-hoc URL, or user-controlled method.
        if (method,path) not in (('GET',NAS),('GET',ITEM),('PUT',ITEM),('PUT',NAS)):
            raise NasError('Nepovolená operácia NAS.')
        headers={'Connection':'close','Accept':'application/xml','User-Agent':'MeteoSK-NAS/1'}
        auth=self.auth.header(method,path)
        if auth:headers['Authorization']=auth
        if method=='PUT':
            if not auth or body is None or self._write_authorized!=path:
                raise NasError('Zmena NAS vyžaduje overený prístup a potvrdenú konfiguráciu.')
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
        try:
            status,headers,data=self._exchange('GET',path)
            if status==401:
                self.auth.challenge(headers)
                status,headers,data=self._exchange('GET',path)
        except NasError as e:
            raise NasError(f'GET {_endpoint(path)}: {e}') from None
        if status in (401,403,407):
            raise NasError(_diagnostic('GET',path,status,data)+'. Skontroluj Digest heslo a oprávnenia kamery.')
        if self.auth.params is None:
            raise NasError('Kamera nevyžiadala Digest overenie; zmenu neumožním.')
        if status!=200:
            if path==ITEM and _unsupported_item(status,data):
                raise _UnsupportedItem(_diagnostic('GET',path,status,data))
            raise NasError(_diagnostic('GET',path,status,data)+'. Kamera odmietla čítanie NAS.')
        if _response_status(data) is not None:
            if path==ITEM and _unsupported_item(status,data):
                raise _UnsupportedItem(_diagnostic('GET',path,status,data))
            raise NasError(_diagnostic('GET',path,status,data)+'. Chýba požadovaná konfigurácia NAS.')
        return data

    def _read_list(self):
        raw=self._get(NAS)
        try:return _parse_collection(raw)
        except NasError as e:raise NasError(f'GET {_endpoint(NAS)}: {e}') from None

    def read(self):
        listed=self._read_list()
        try:
            raw=self._get(ITEM)
        except _UnsupportedItem as e:
            try:return listed.single()
            except NasError as reject:raise NasError(f'{e}. {reject}') from None
        try:detail=parse_item(raw)
        except NasError as e:raise NasError(f'GET {_endpoint(ITEM)}: {e}') from None
        if listed.item.configuration!=detail.configuration:
            raise NasError('Zoznam a detail NAS sa nezhodujú. Nič nemením.')
        return NasRead(detail,'item')

    def apply(self,before,new_ip,password):
        # Re-read immediately before the sole write, including the endpoint
        # mode. A changed firmware response never upgrades the preview to a
        # collection-wide write behind the user's back.
        current=self.read()
        if current.configuration!=before:
            raise NasError('Konfigurácia alebo spôsob prístupu sa od náhľadu zmenili; načítaj nový náhľad.')
        if current.fields['ipAddress']==new_ip:
            raise NasError('NAS už má zadanú IP adresu; nič nemením.')
        xml=current.update_xml(new_ip,password)
        path=NAS if current.mode=='list' else ITEM
        acknowledged=False;write_issue=''
        self._write_authorized=path
        try:
            status,_,raw=self._exchange('PUT',path,xml)
            code=_response_status(raw)
            acknowledged=status==200 and bool(code and code['statusCode']=='1')
            if not acknowledged:write_issue=_diagnostic('PUT',path,status,raw)
        except NasError as e:
            write_issue=f'PUT {_endpoint(path)}: {e}'
        finally:self._write_authorized=None
        # A timeout may happen after a write. Read back; never retry the PUT.
        try:
            after=self._read_list().single() if current.mode=='list' else self.read()
        except NasError as e:
            return {'verified':False,'acknowledged':acknowledged,'message':
                    ((write_issue+'. ') if write_issue else '')+f'Zmenu neviem overiť. {e} Pred ďalším pokusom načítaj aktuálny stav NAS.'}
        expected=current.fields;expected['ipAddress']=new_ip
        verified=(after.fields==expected and after.mode==current.mode
                  and after.item.namespace==current.item.namespace and after.item.version==current.item.version
                  and after.list_namespace==current.list_namespace and after.list_version==current.list_version)
        message=('IP uložená a overená; stav úložiska over ešte po pripojení.' if verified else
                 'Po zápise sa konfigurácia nezhoduje s náhľadom. Nič ďalšie nemením; skontroluj aktuálny stav.')
        if write_issue and not verified:message=write_issue+'. '+message
        return {'verified':verified,'acknowledged':acknowledged,'current':after.preview(),'message':message}
