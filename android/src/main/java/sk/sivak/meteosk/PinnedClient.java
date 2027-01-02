package sk.sivak.meteosk;

import java.io.*;
import java.net.*;
import java.security.*;
import java.security.cert.*;
import java.util.*;
import javax.net.ssl.*;

/** Direct, pinned TLS to one explicitly paired private IPv4 address.
 * No global trust override, proxy, redirects, or plaintext connections. */
final class PinnedClient {
    final String origin;
    final byte[] pin;
    private final SSLSocketFactory factory;
    volatile String session = "";
    PinnedClient(String input, String fingerprint) throws Exception {
        origin = normalizeOrigin(input);
        pin = parsePin(fingerprint);
        SSLContext ssl = SSLContext.getInstance("TLS");
        ssl.init(null, new TrustManager[]{new X509TrustManager() {
            public X509Certificate[] getAcceptedIssuers() { return new X509Certificate[0]; }
            public void checkClientTrusted(X509Certificate[] chain,String auth) throws CertificateException {
                throw new CertificateException("Client certificates not supported");
            }
            public void checkServerTrusted(X509Certificate[] chain,String auth) throws CertificateException {
                if (chain == null || chain.length == 0) throw new CertificateException("Missing certificate");
                verify(chain[0],pin);
            }
        }}, new SecureRandom());
        factory = ssl.getSocketFactory();
    }
    static String normalizeOrigin(String input) throws Exception {
        String value=input.trim();
        if (!value.contains("://")) value="https://"+value;
        URI u=new URI(value);
        if (!"https".equals(u.getScheme()) || u.getUserInfo()!=null || u.getHost()==null ||
            u.getRawQuery()!=null || u.getRawFragment()!=null ||
            !(u.getPath().isEmpty() || "/".equals(u.getPath())))
            throw new IllegalArgumentException("Zadaj HTTPS adresu Pi bez cesty.");
        String h=u.getHost();
        String[] parts=h.split("\\.",-1);
        if(parts.length!=4) throw new IllegalArgumentException("Zadaj lokálnu IPv4 adresu Pi.");
        int[] a=new int[4];
        for(int i=0;i<4;i++){if(!parts[i].matches("0|[1-9][0-9]{0,2}"))throw new IllegalArgumentException("Neplatná IP.");
            a[i]=Integer.parseInt(parts[i]);if(a[i]>255)throw new IllegalArgumentException("Neplatná IP.");}
        if(!(a[0]==10 || a[0]==172&&a[1]>=16&&a[1]<=31 || a[0]==192&&a[1]==168))
            throw new IllegalArgumentException("Povolená je len súkromná domáca sieť.");
        int port=u.getPort()==-1?8080:u.getPort();
        if(port<1||port>65535)throw new IllegalArgumentException("Neplatný port.");
        return "https://"+h+":"+port;
    }
    static byte[] parsePin(String value) {
        String hex=value.replace(":","").replaceAll("\\s","").toLowerCase(Locale.ROOT);
        if(!hex.matches("[0-9a-f]{64}"))throw new IllegalArgumentException("Vlož celý SHA-256 párovací kód (64 znakov).");
        byte[] b=new byte[32];for(int i=0;i<b.length;i++)b[i]=(byte)Integer.parseInt(hex.substring(i*2,i*2+2),16);return b;
    }
    static void verify(X509Certificate cert,byte[] pin) throws CertificateException {
        cert.checkValidity();
        try { if(!MessageDigest.isEqual(pin,MessageDigest.getInstance("SHA-256").digest(cert.getEncoded())))
            throw new CertificateException("Odtlačok certifikátu sa nezhoduje.");
        } catch(NoSuchAlgorithmException e){throw new CertificateException(e);}
    }
    static boolean getAllowed(String path) {
        String p=path.split("\\?",2)[0];
        return p.equals("/portal")||p.equals("/portal.js")||p.equals("/api/portal")||
            p.matches("/api/portal/[0-9]{1,2}(/(image|detail|tmdb-logo))?")||
            p.matches("/api/comics/[a-f0-9]{20}")||
            p.matches("/api/timelapse/[a-f0-9]{32}/(poster|clip)")||
            p.matches("/api/photos(/[0-9]{1,10})?");
    }
    static boolean jsonGetAllowed(String path) {
        String p=path.split("\\?",2)[0];
        return p.equals("/api/portal")||p.matches("/api/portal/[0-9]{1,2}(/detail)?");
    }
    static boolean postAllowed(String path) {
        return path.equals("/api/login")||path.equals("/api/logout")||path.equals("/api/open")||
            path.equals("/api/photos")||path.matches("/api/portal/[0-9]{1,2}");
    }
    HttpsURLConnection connect(String method,String path,byte[] body,String range) throws Exception {
        if(path.indexOf('\\')>=0||path.indexOf('\r')>=0||path.indexOf('\n')>=0||
            !(method.equals("GET")&&getAllowed(path)||method.equals("POST")&&postAllowed(path)))
            throw new SecurityException("Nepovolená cesta.");
        HttpsURLConnection con=(HttpsURLConnection)new URL(origin+path).openConnection(Proxy.NO_PROXY);
        try {
        con.setSSLSocketFactory(factory);
        // The exact externally-verified certificate identifies this Pi even
        // after DHCP changes its LAN address. Never accept another leaf.
        con.setHostnameVerifier((hostname,ssl)->{
            try{verify((X509Certificate)ssl.getPeerCertificates()[0],pin);return true;}
            catch(Exception e){return false;}
        });
        con.setInstanceFollowRedirects(false);
        con.setConnectTimeout(7000);con.setReadTimeout(15000);
        con.setUseCaches(false);con.setRequestMethod(method);
        con.setRequestProperty("Accept-Encoding","identity");
        con.setRequestProperty("User-Agent","MeteoSK-Android/1.1");
        if(!session.isEmpty())con.setRequestProperty("Cookie","__Host-meteo="+session);
        if(range!=null&&range.matches("bytes=[0-9]*-[0-9]*"))con.setRequestProperty("Range",range);
        if(method.equals("POST")){
            if(body==null||body.length>24576)throw new IllegalArgumentException("Príliš veľká požiadavka.");
            con.setRequestProperty("Origin",origin);con.setRequestProperty("X-Meteo","1");
            con.setRequestProperty("Content-Type","application/json");
            con.setDoOutput(true);con.setFixedLengthStreamingMode(body.length);
            try(OutputStream out=con.getOutputStream()){out.write(body);}
        }
        int status=con.getResponseCode();
        if(path.equals("/api/login")&&status==200){
            for(Map.Entry<String,List<String>> h:con.getHeaderFields().entrySet()){
                if(h.getKey()!=null&&h.getKey().equalsIgnoreCase("Set-Cookie")){
                    for(String value:h.getValue()){
                        for(HttpCookie cookie:HttpCookie.parse(value)){
                            if(cookie.getName().equals("__Host-meteo")&&cookie.getValue().matches("[A-Za-z0-9_-]{43}"))session=cookie.getValue();
                        }
                    }
                }
            }
        }
        if(path.equals("/api/logout")&&status==200)session="";
        return con;
        }catch(Exception e){con.disconnect();throw e;}
    }
    static byte[] read(InputStream in,int max) throws IOException {
        if(in==null)return new byte[0];
        try(InputStream source=in;ByteArrayOutputStream out=new ByteArrayOutputStream()){
            byte[] buf=new byte[8192];int n;while((n=source.read(buf))!=-1){if(out.size()+n>max)throw new IOException("Odpoveď príliš veľká.");out.write(buf,0,n);}return out.toByteArray();
        }
    }
    String message(Exception e){
        if(e instanceof SSLException)return "Certifikát Pi sa nezhoduje alebo vypršal. Skontroluj párovací kód.";
        return "Pi neodpovedá. Skontroluj Wi-Fi, adresu a port.";
    }
}
