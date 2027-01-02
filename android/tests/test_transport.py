"""Run real Java TLS transport against a local self-signed HTTPS fixture."""
import datetime, hashlib, http.server, json, os, pathlib, ssl, subprocess, tempfile, threading
from cryptography import x509
from cryptography.hazmat.primitives import hashes,serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

root=pathlib.Path(__file__).resolve().parents[1]
seen=[]
class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self,*a):pass
    def do_GET(self):
        assert self.headers.get("Cookie")=="__Host-meteo="+"a"*43
        if self.path=="/portal.js":
            self.send_response(302);self.send_header("Location","https://example.invalid/");self.end_headers();return
        if self.path.startswith("/api/timelapse/"):
            assert self.headers.get("Range")=="bytes=0-9"
            self.send_response(206);self.end_headers();self.wfile.write(b"0123456789");return
        assert self.path=="/api/portal"
        self.send_response(200);self.end_headers();self.wfile.write(b"{}")
    def do_POST(self):
        body=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        assert self.headers["Origin"]=="https://127.0.0.1:"+str(self.server.server_port)
        assert self.headers["X-Meteo"]=="1"
        seen.append((self.path,body))
        self.send_response(200)
        if self.path=="/api/login":
            assert body=={"password":"fake-test-password"}
            self.send_header("Set-Cookie","__Host-meteo="+"a"*43+"; Path=/; Max-Age=3600; Secure; HttpOnly; SameSite=Strict")
        else:assert self.headers.get("Cookie")=="__Host-meteo="+"a"*43
        self.end_headers();self.wfile.write(b"{}")

with tempfile.TemporaryDirectory() as d:
    p=pathlib.Path(d);key=ec.generate_private_key(ec.SECP256R1())
    name=x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,"Test Pi")]);now=datetime.datetime.now(datetime.timezone.utc)
    cert=x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key()).serial_number(1).not_valid_before(now-datetime.timedelta(days=1)).not_valid_after(now+datetime.timedelta(days=1)).sign(key,hashes.SHA256())
    pem=p/"cert.pem";pem.write_bytes(cert.public_bytes(serialization.Encoding.PEM)+key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
    server=http.server.ThreadingHTTPServer(("127.0.0.1",0),Handler)
    context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);context.load_cert_chain(pem)
    server.socket=context.wrap_socket(server.socket,server_side=True)
    t=threading.Thread(target=server.serve_forever,daemon=True);t.start()
    try:
        sources=[str(root/"src/main/java/sk/sivak/meteosk/PinnedClient.java"),str(root/"tests/PinnedClientTest.java")]
        ecj=os.environ.get("ECJ_JAR")
        compiler=["java","-jar",ecj,"-17"] if ecj else ["javac","--release","17"]
        subprocess.run(compiler+["-d",str(p)]+sources,check=True)
        subprocess.run(["java","-Dsun.net.http.allowRestrictedHeaders=true","-cp",str(p),"sk.sivak.meteosk.PinnedClientTest",f"https://127.0.0.1:{server.server_port}",cert.fingerprint(hashes.SHA256()).hex()],check=True)
        assert [x[0] for x in seen]==["/api/login","/api/portal/29","/api/logout"],seen
    finally:server.shutdown();server.server_close()
