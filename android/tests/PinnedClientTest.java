package sk.sivak.meteosk;
import java.lang.reflect.Field;
import java.net.*;
import java.nio.charset.StandardCharsets;
import javax.net.ssl.*;
import java.util.Arrays;

public final class PinnedClientTest {
    static void yes(boolean condition){if(!condition)throw new AssertionError();}
    static void rejected(String origin) throws Exception {
        try{PinnedClient.normalizeOrigin(origin);throw new AssertionError("accepted "+origin);}catch(IllegalArgumentException|URISyntaxException expected){}
    }
    static PinnedClient fixture(String address,String pin)throws Exception{
        PinnedClient p=new PinnedClient("192.168.10.2:8080",pin);
        // Only this test swaps the validated address for its loopback fixture.
        // Production never accepts or modifies a non-private server address.
        Field f=PinnedClient.class.getDeclaredField("origin");f.setAccessible(true);f.set(p,address);
        return p;
    }
    public static void main(String[] args)throws Exception{
        yes(PinnedClient.normalizeOrigin("192.168.0.1:8080").equals("https://192.168.0.1:8080"));
        yes(PinnedClient.normalizeOrigin("https://10.1.2.3/").equals("https://10.1.2.3:8080"));
        rejected("http://192.168.0.1:8080");rejected("https://example.com");
        rejected("https://127.0.0.1");rejected("https://172.32.0.1");rejected("https://192.168.0.1/evil");
        rejected("https://user@192.168.0.1");rejected("https://192.168.00.1");
        yes(!PinnedClient.getAllowed("/api/settings"));yes(!PinnedClient.getAllowed("/api/portal/30/../../settings"));
        yes(PinnedClient.jsonGetAllowed("/api/portal"));yes(PinnedClient.jsonGetAllowed("/api/portal/16?hours=168"));
        yes(PinnedClient.jsonGetAllowed("/api/portal/15/detail?index=1"));yes(!PinnedClient.jsonGetAllowed("/api/portal/13/image"));
        yes(!PinnedClient.jsonGetAllowed("/api/settings"));yes(!PinnedClient.jsonGetAllowed("/api/portal/1/../../settings"));
        yes(PinnedClient.getAllowed("/api/photos/1"));yes(PinnedClient.getAllowed("/api/portal/13/image?hd=3"));
        yes(PinnedClient.getAllowed("/api/timelapse/"+"a".repeat(32)+"/clip?download=1"));
        yes(PinnedClient.postAllowed("/api/portal/29"));yes(!PinnedClient.postAllowed("/api/settings"));
        PinnedClient p=fixture(args[0],args[1]);
        HttpsURLConnection c=p.connect("POST","/api/login","{\"password\":\"fake-test-password\"}".getBytes(StandardCharsets.UTF_8),null);
        yes(c.getResponseCode()==200);c.disconnect();yes(p.session.equals("a".repeat(43)));
        c=p.connect("GET","/api/portal",null,null);yes(c.getResponseCode()==200);
        yes(new String(PinnedClient.read(c.getInputStream(),100),StandardCharsets.UTF_8).equals("{}"));c.disconnect();
        c=p.connect("POST","/api/portal/29","{}".getBytes(StandardCharsets.UTF_8),null);
        yes(c.getResponseCode()==200);c.disconnect();
        c=p.connect("GET","/api/timelapse/"+"a".repeat(32)+"/clip",null,"bytes=0-9");
        yes(c.getResponseCode()==206);yes(PinnedClient.read(c.getInputStream(),100).length==10);c.disconnect();
        c=p.connect("GET","/portal.js",null,null);yes(c.getResponseCode()==302);c.disconnect();
        PinnedClient wrong=fixture(args[0],"0".repeat(64));
        try{wrong.connect("POST","/api/login","{\"password\":\"must-not-arrive\"}".getBytes(StandardCharsets.UTF_8),null);throw new AssertionError("Wrong pin accepted");}
        catch(SSLException expected){}
        c=p.connect("POST","/api/logout","{}".getBytes(StandardCharsets.UTF_8),null);yes(c.getResponseCode()==200);c.disconnect();yes(p.session.isEmpty());
        System.out.println("Pinned TLS, cookie, origin, JSON POST, Range, redirects, refusal of wrong cert, and logout passed.");
    }
}
