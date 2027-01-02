package sk.sivak.meteosk;

import android.app.*;
import android.content.*;
import android.graphics.*;
import android.net.Uri;
import android.net.*;
import java.net.InetAddress;
import java.net.Inet4Address;
import java.net.NetworkInterface;
import android.os.*;
import android.text.InputType;
import android.view.*;
import android.webkit.*;
import android.widget.*;
import com.chaquo.python.Python;
import com.chaquo.python.PyObject;
import com.chaquo.python.android.AndroidPlatform;
import java.io.*;
import java.util.*;
import java.util.concurrent.*;
import org.json.*;

/** Self-contained display. Python providers run in this Android process.
 * No LAN server or Pi connection is created. All document/script bytes come
 * from the signed APK, and the only bridge is the local data dispatcher. */
public final class StandaloneActivity extends Activity {
    private static final String ORIGIN="https://dashboard.meteosk.invalid";
    private static final int PICK_PHOTO=91, SAVE_CLIP=92;
    private static final int BG=0xff0a111c, TEXT=0xfff0f7ff;
    private final ExecutorService io=Executors.newFixedThreadPool(3);
    private FrameLayout root;
    private WebView web;
    private View video;
    private WebChromeClient.CustomViewCallback videoCallback;
    private volatile PyObject backend;
    private volatile long epoch;
    private final ScheduledExecutorService radar=Executors.newSingleThreadScheduledExecutor();
    private volatile long radarNetwork=0;
    private volatile long lastScan=0;
    private volatile boolean scanBusy=false;
    private android.content.SharedPreferences prefs;
    private String pendingDownload;
    private File localRoot;
    private static final String CSP="default-src 'none'; script-src 'self'; style-src 'unsafe-inline'; img-src 'self' data: blob:; media-src 'self' blob:; connect-src 'self'; frame-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none'";

    @Override public void onCreate(Bundle b){
        super.onCreate(b);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        prefs=getSharedPreferences("standalone-display",MODE_PRIVATE);
        localRoot=new File(getFilesDir(),"standalone");
        root=new FrameLayout(this);root.setBackgroundColor(BG);
        root.setOnApplyWindowInsetsListener((v,insets)->{
            if(Build.VERSION.SDK_INT>=30){
                android.graphics.Insets a=insets.getInsets(WindowInsets.Type.displayCutout());
                android.graphics.Insets k=insets.getInsets(WindowInsets.Type.ime());
                v.setPadding(a.left,a.top,a.right,Math.max(a.bottom,k.bottom));
            }
            return insets;
        });
        setContentView(root);immersive();launch();
        radar.scheduleWithFixedDelay(()->scanLan(false),5,30,TimeUnit.SECONDS);
    }
    private void immersive(){
        if(Build.VERSION.SDK_INT>=30){
            getWindow().setDecorFitsSystemWindows(false);
            WindowInsetsController c=getWindow().getInsetsController();
            if(c!=null){c.hide(WindowInsets.Type.systemBars());c.setSystemBarsBehavior(WindowInsetsController.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE);}
        }else getWindow().getDecorView().setSystemUiVisibility(5894|View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY);
        if(root!=null)root.requestApplyInsets();
    }
    @Override public void onWindowFocusChanged(boolean f){super.onWindowFocusChanged(f);if(f)immersive();}
    private int dp(int x){return Math.round(x*getResources().getDisplayMetrics().density);}
    private void status(String msg,boolean retry){
        root.removeAllViews();
        LinearLayout l=new LinearLayout(this);l.setOrientation(LinearLayout.VERTICAL);l.setGravity(Gravity.CENTER);l.setPadding(dp(18),dp(10),dp(18),dp(10));
        TextView title=new TextView(this);title.setText("Meteo SK 1.4");title.setTextColor(TEXT);title.setTextSize(27);l.addView(title);
        TextView line=new TextView(this);line.setText(msg);line.setTextColor(TEXT);line.setGravity(Gravity.CENTER);line.setTextSize(15);l.addView(line);
        if(retry){Button b=new Button(this);b.setText("Skúsiť znova");b.setOnClickListener(v->launch());l.addView(b);}
        root.addView(l,new FrameLayout.LayoutParams(-1,-1));
    }
    private void launch(){
        status("Spúšťam lokálne služby…",false);
        final long id=++epoch;
        io.execute(()->{
            try{
                if(!Python.isStarted())Python.start(new AndroidPlatform(getApplicationContext()));
                PyObject py=Python.getInstance().getModule("standalone");
                py.callAttr("start",localRoot.getAbsolutePath());backend=py;
                runOnUiThread(()->{if(id==epoch&&!isFinishing())dashboard();});
            }catch(Throwable err){
                android.util.Log.e("MeteoSK","Local backend startup failed",err);
                runOnUiThread(()->{if(id==epoch&&!isFinishing())status("Lokálne služby sa nepodarilo spustiť. "+err.getClass().getSimpleName(),true);});
            }
        });
    }
    private boolean local(Uri u){return "https".equals(u.getScheme())&&"dashboard.meteosk.invalid".equals(u.getHost())&&u.getPort()==-1&&u.getUserInfo()==null;}
    private static boolean jsonGet(String path){
        String p=path.split("\\?",2)[0];return p.equals("/api/portal")||p.matches("/api/portal/[0-9]{1,2}(/detail)?");
    }
    private static boolean dataGet(String path){
        String p=path.split("\\?",2)[0];
        return p.equals("/api/portal")||p.matches("/api/portal/[0-9]{1,2}(/(image|detail|tmdb-logo))?")||
            p.matches("/api/comics/[a-f0-9]{20}")||p.matches("/api/timelapse/[a-f0-9]{32}/(poster|clip)")||p.matches("/api/photos/[0-9]{1,10}");
    }
    private String path(Uri u){return u.getEncodedPath()+(u.getEncodedQuery()==null?"":"?"+u.getEncodedQuery());}
    private boolean viewHash(String h){return h!=null&&h.matches("#(?:[0-9]{1,2}|30/[0-4]/[a-f0-9]{20})");}
    private void closeWeb(){
        if(video!=null)hideVideo();
        if(web!=null){root.removeView(web);web.removeJavascriptInterface("MeteoNative");web.destroy();web=null;}
    }
    private void dashboard(){
        final long id=++epoch;closeWeb();root.removeAllViews();
        web=new WebView(this);web.setBackgroundColor(BG);web.setVerticalScrollBarEnabled(false);web.setHorizontalScrollBarEnabled(false);web.setOverScrollMode(View.OVER_SCROLL_NEVER);
        WebSettings s=web.getSettings();s.setJavaScriptEnabled(true);s.setDomStorageEnabled(false);s.setUseWideViewPort(true);s.setLoadWithOverviewMode(false);s.setTextZoom(100);
        s.setAllowFileAccess(false);s.setAllowContentAccess(false);s.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        s.setSupportMultipleWindows(false);s.setSupportZoom(false);s.setJavaScriptCanOpenWindowsAutomatically(false);s.setMediaPlaybackRequiresUserGesture(true);s.setCacheMode(WebSettings.LOAD_NO_CACHE);
        final WebView w=web;w.addJavascriptInterface(new Bridge(w,id),"MeteoNative");WebView.setWebContentsDebuggingEnabled(false);
        w.setWebViewClient(new WebViewClient(){
            @Override public WebResourceResponse shouldInterceptRequest(WebView v,WebResourceRequest r){return intercept(r);}
            @Override public boolean shouldOverrideUrlLoading(WebView v,WebResourceRequest r){
                Uri u=r.getUrl();
                if(local(u)&&"/portal".equals(u.getPath()))return false;
                if(r.isForMainFrame()&&r.hasGesture()){if(local(u))openLocal(path(u));else openExternal(u.toString());}
                return true;
            }
            @Override public void onReceivedSslError(WebView v,SslErrorHandler h,android.net.http.SslError e){h.cancel();}
            @Override public void onReceivedError(WebView v,WebResourceRequest r,WebResourceError e){if(r.isForMainFrame()&&id==epoch)status("Rozhranie sa nepodarilo načítať.",true);}
        });
        w.setWebChromeClient(new WebChromeClient(){
            @Override public void onShowCustomView(View view,CustomViewCallback cb){
                if(video!=null){cb.onCustomViewHidden();return;}
                video=view;videoCallback=cb;web.setVisibility(View.GONE);root.addView(view,new FrameLayout.LayoutParams(-1,-1));immersive();
            }
            @Override public void onHideCustomView(){hideVideo();}
        });
        w.setDownloadListener((url,ua,disp,mime,len)->download(url));
        root.addView(w,new FrameLayout.LayoutParams(-1,-1));immersive();
        String hash=prefs.getString("view","#19");w.loadUrl(ORIGIN+"/portal"+(viewHash(hash)?hash:"#19"));
    }
    private static WebResourceResponse response(int code,String mime,InputStream stream,Map<String,String> headers){
        String reason=code==200?"OK":code==206?"Partial Content":code==400?"Bad Request":code==403?"Forbidden":code==404?"Not Found":code==416?"Range Not Satisfiable":"Unavailable";
        Map<String,String> h=new HashMap<>(headers);
        h.put("Cache-Control","no-store");h.put("X-Content-Type-Options","nosniff");
        return new WebResourceResponse(mime,mime.startsWith("text/")||mime.contains("json")||mime.contains("javascript")?"UTF-8":null,code,reason,h,stream);
    }
    private static WebResourceResponse blocked(int status){return response(status,"text/plain",new ByteArrayInputStream(new byte[0]),Collections.emptyMap());}
    private PyObject call(String method,String path,String body){PyObject b=backend;return b==null?null:b.callAttr("request",method,path,body);}
    private WebResourceResponse intercept(WebResourceRequest r){
        Uri u=r.getUrl();String p=path(u);
        if(!local(u)||!"GET".equals(r.getMethod()))return blocked(403);
        // These are the only document/script resources. Never ask an external backend.
        if(p.equals("/portal")||p.equals("/portal.js")){
            try{
                String name=p.equals("/portal")?"portal.html":"portal.js";
                Map<String,String> h=new HashMap<>();h.put("Content-Security-Policy",CSP);
                return response(200,p.equals("/portal")?"text/html":"application/javascript",getAssets().open("dashboard/"+name),h);
            }catch(IOException e){return blocked(503);}
        }
        if(!p.startsWith("/api/")||!dataGet(p))return blocked(403);
        try{
            PyObject x=call("GET",p,"");if(x==null)return blocked(503);
            int code=x.get("status").toInt();String mime=x.get("mime").toString();
            if(code!=200)return blocked(code==404?404:code==400?400:503);
            PyObject file=x.get("file");
            if(file!=null)return media(file.toString(),mime,r.getRequestHeaders());
            byte[] data=x.get("body").toJava(byte[].class);
            // Data may be displayed as image/video/JSON, never as an HTML document or script.
            if(!(mime.startsWith("image/")||mime.startsWith("video/")||mime.equals("application/json")))return blocked(403);
            return response(code,mime,new ByteArrayInputStream(data),Collections.emptyMap());
        }catch(Exception e){return blocked(503);}
    }
    private File safeFile(String path)throws IOException{
        File f=new File(path).getCanonicalFile();
        if(!f.getPath().startsWith(localRoot.getCanonicalPath()+File.separator)||!f.isFile())throw new IOException();
        return f;
    }
    private WebResourceResponse media(String path,String mime,Map<String,String> req)throws IOException{
        File file=safeFile(path);long size=file.length(),start=0,end=size-1;
        String range=null;for(Map.Entry<String,String> e:req.entrySet())if(e.getKey().equalsIgnoreCase("range"))range=e.getValue();
        if(range!=null){
            java.util.regex.Matcher m=java.util.regex.Pattern.compile("bytes=(\\d+)-(\\d*)").matcher(range);
            if(!m.matches())return blocked(416);
            try{start=Long.parseLong(m.group(1));if(!m.group(2).isEmpty())end=Math.min(end,Long.parseLong(m.group(2)));}catch(NumberFormatException e){return blocked(416);}
            if(start>end||start<0||start>=size)return blocked(416);
        }
        final long length=end-start+1;
        FileInputStream f=new FileInputStream(file);f.getChannel().position(start);
        InputStream limited=new FilterInputStream(f){
            long left=length;
            @Override public int read()throws IOException{if(left<=0)return -1;int n=super.read();if(n>=0)left--;return n;}
            @Override public int read(byte[] b,int off,int n)throws IOException{if(left<=0)return -1;int k=super.read(b,off,(int)Math.min(n,left));if(k>0)left-=k;return k;}
        };
        Map<String,String> headers=new HashMap<>();headers.put("Accept-Ranges","bytes");headers.put("Content-Length",String.valueOf(length));
        if(range!=null)headers.put("Content-Range","bytes "+start+"-"+end+"/"+size);
        return response(range==null?200:206,mime,limited,headers);
    }
    private final class Bridge{
        final WebView target;final long id;Bridge(WebView w,long i){target=w;id=i;}
        @JavascriptInterface public boolean displayMode(){return true;}
        @JavascriptInterface public boolean standaloneMode(){return true;}
        @JavascriptInterface public void rememberView(String hash){if(id==epoch&&viewHash(hash))prefs.edit().putString("view",hash).apply();}
        @JavascriptInterface public void reload(){runOnUiThread(()->{if(id==epoch)dashboard();});}
        @JavascriptInterface public void settings(){runOnUiThread(()->{if(id==epoch)settingsMenu();});}
        @JavascriptInterface public void openExternal(String u){runOnUiThread(()->{if(id==epoch){if(u.startsWith("/")&&!u.startsWith("//"))openLocal(u);else StandaloneActivity.this.openExternal(u);}});}
        @JavascriptInterface public void download(String u,String type){runOnUiThread(()->{if(id==epoch)StandaloneActivity.this.download(u);});}
        @JavascriptInterface public void get(String seq,String path){if(valid(seq)&&path!=null&&jsonGet(path))json(seq,"GET",path,"");}
        @JavascriptInterface public void post(String seq,String path,String body){
            if(valid(seq)&&path!=null&&path.matches("/api/portal/[0-9]{1,2}")&&body!=null&&body.length()<24576)json(seq,"POST",path,body);
        }
        boolean valid(String seq){return seq!=null&&seq.matches("[0-9]{1,12}");}
        private void json(String seq,String method,String path,String body){
            io.execute(()->{
                int code=503;String raw="{}";
                try{PyObject x=call(method,path,body);if(x!=null){code=x.get("status").toInt();raw=new String(x.get("body").toJava(byte[].class),java.nio.charset.StandardCharsets.UTF_8);
                    if(code==200&&method.equals("POST")&&path.equals("/api/portal/29")){
                        JSONObject q=new JSONObject(body);String action=q.optString("action");
                        if(action.equals("enable")){radarNetwork=0;lastScan=0;if(q.optBoolean("enabled"))radar.execute(()->scanLan(true));}
                        else if(action.equals("scan"))radar.execute(()->scanLan(true));
                    }
                }}catch(Exception ignored){}
                final int result=code;final String data=raw;
                runOnUiThread(()->{if(id==epoch&&target==web)target.evaluateJavascript("window.meteoNativeResponse("+JSONObject.quote(seq)+","+result+","+JSONObject.quote(data)+")",null);});
            });
        }
    }
    private void openLocal(String path){if(path.startsWith("/#fotky"))pickPhoto();else settingsMenu();}
    private void openExternal(String text){
        try{Uri u=Uri.parse(text);if(!"https".equals(u.getScheme())||u.getHost()==null||u.getUserInfo()!=null)return;startActivity(new Intent(Intent.ACTION_VIEW,u));}
        catch(Exception e){toast("Odkaz sa nepodarilo otvoriť.");}
    }
    private void toast(String msg){Toast.makeText(this,msg,Toast.LENGTH_SHORT).show();}
    private static long ip4(InetAddress addr){byte[] b=addr.getAddress();if(b.length!=4)return -1;return ((b[0]&255L)<<24)|((b[1]&255L)<<16)|((b[2]&255L)<<8)|(b[3]&255L);}
    private static String ipText(long a){return ((a>>24)&255)+"."+((a>>16)&255)+"."+((a>>8)&255)+"."+(a&255);}
    private static boolean privateIP(long a){return (a>>>24)==10||(a>>>20)==0xac1||(a>>>16)==0xc0a8;}
    // Opt-in ICMP-style reachability on the active Wi-Fi interface only.
    // Android cannot reliably expose MACs or nearby DHCP hostnames; the
    // persistent inventory uses IP identity and never invents those fields.
    private void scanLan(boolean manual){
        PyObject b=backend;
        if(b==null||scanBusy||(!manual&&SystemClock.elapsedRealtime()-lastScan<300000&&lastScan!=0))return;
        if(manual&&lastScan!=0&&SystemClock.elapsedRealtime()-lastScan<60000)return;
        try{
            if(!b.callAttr("lan_enabled").toBoolean())return;
            ConnectivityManager cm=(ConnectivityManager)getSystemService(CONNECTIVITY_SERVICE);
            Network net=cm.getActiveNetwork();NetworkCapabilities caps=cm.getNetworkCapabilities(net);
            LinkProperties props=cm.getLinkProperties(net);
            if(net==null||caps==null||!caps.hasTransport(NetworkCapabilities.TRANSPORT_WIFI)||props==null){
                b.callAttr("lan_status","Chyba: Wi-Fi nie je dostupná. Zapni radar v domácej sieti.",false,true);radarNetwork=0;return;
            }
            long handle=net.getNetworkHandle();
            if(radarNetwork!=0&&radarNetwork!=handle){b.callAttr("lan_status","Chyba: Wi-Fi sa zmenila, znovu povoľ radar.",false,true);radarNetwork=0;return;}
            long own=-1,gateway=-1;int prefix=0;
            for(LinkAddress la:props.getLinkAddresses())if(la.getAddress() instanceof Inet4Address){own=ip4(la.getAddress());prefix=la.getPrefixLength();break;}
            for(RouteInfo route:props.getRoutes())if(route.isDefaultRoute()&&route.getGateway() instanceof Inet4Address){gateway=ip4(route.getGateway());break;}
            if(prefix<24||prefix>30||!privateIP(own)||!privateIP(gateway)){b.callAttr("lan_status","Chyba: podporovaná je iba súkromná Wi-Fi /24 až /30.",false,true);return;}
            long mask=(0xffffffffL<<(32-prefix))&0xffffffffL,network=own&mask,hi=network|(~mask&0xffffffffL);
            if((gateway&mask)!=network){b.callAttr("lan_status","Chyba: smerovač nie je v lokálnej podsieti.",false,true);return;}
            NetworkInterface nic=NetworkInterface.getByName(props.getInterfaceName());
            if(nic==null){b.callAttr("lan_status","Chyba: lokálne rozhranie nie je dostupné.",false,true);return;}
            radarNetwork=handle;lastScan=SystemClock.elapsedRealtime();scanBusy=true;
            b.callAttr("lan_status","Meriam dostupnosť zariadení…",true,false);
            final long local=own;final NetworkInterface iface=nic;
            ExecutorService workers=Executors.newFixedThreadPool(8);
            ArrayList<Future<JSONObject>> futures=new ArrayList<>();
            for(long a=network+1;a<hi;a++){
                final long ip=a;
                futures.add(workers.submit(()->{try{
                    if(!net.equals(cm.getActiveNetwork())||!b.callAttr("lan_enabled").toBoolean())return null;
                    long start=SystemClock.elapsedRealtime();boolean ok=ip==local||InetAddress.getByName(ipText(ip)).isReachable(iface,1,400);
                    if(!ok)return null;return new JSONObject().put("ip",ipText(ip)).put("ms",SystemClock.elapsedRealtime()-start);
                }catch(Exception e){return null;}}));
            }
            JSONArray found=new JSONArray();
            for(Future<JSONObject> f:futures){try{JSONObject row=f.get(20,TimeUnit.SECONDS);if(row!=null)found.put(row);}catch(Exception ignored){}}
            workers.shutdownNow();
            if(net.equals(cm.getActiveNetwork())&&b.callAttr("lan_enabled").toBoolean())
                b.callAttr("lan_apply",ipText(network)+"/"+prefix,ipText(gateway),found.toString());
            else b.callAttr("lan_status","Chyba: Wi-Fi sa zmenila, znovu povoľ radar.",false,true);
        }catch(Exception e){try{b.callAttr("lan_status","Chyba: sieťové meranie nie je dostupné.",false,true);}catch(Exception ignored){}}
        finally{scanBusy=false;}
    }
    private void settingsMenu(){
        if(backend==null)return;
        io.execute(()->{try{
            JSONArray groups=new JSONArray(backend.callAttr("settings").toString());
            runOnUiThread(()->{
                String[] choices=new String[groups.length()+2];
                for(int i=0;i<groups.length();i++)choices[i]=groups.optJSONObject(i).optString("title");
                choices[groups.length()]="Pridať fotky";choices[groups.length()+1]="Obnoviť dashboard";
                new AlertDialog.Builder(this).setTitle("Meteo SK 1.4 · samostatná aplikácia").setItems(choices,(d,i)->{
                    if(i==groups.length())pickPhoto();else if(i==groups.length()+1)dashboard();else editGroup(groups.optJSONObject(i));
                }).show();
            });
        }catch(Exception e){runOnUiThread(()->toast("Nastavenia nie sú dostupné."));}});
    }
    private void editGroup(JSONObject group){
        ScrollView scroll=new ScrollView(this);LinearLayout l=new LinearLayout(this);l.setOrientation(LinearLayout.VERTICAL);l.setPadding(dp(16),dp(4),dp(16),dp(4));scroll.addView(l);
        JSONArray fields=group.optJSONArray("fields");ArrayList<View> controls=new ArrayList<>();
        for(int i=0;i<fields.length();i++){
            JSONObject field=fields.optJSONObject(i);String kind=field.optString("kind");
            if(kind.equals("bool")){CheckBox c=new CheckBox(this);c.setText(field.optString("label"));c.setChecked(field.optBoolean("value"));l.addView(c);controls.add(c);continue;}
            TextView title=new TextView(this);title.setText(field.optString("label"));l.addView(title);
            EditText e=new EditText(this);e.setSingleLine(!kind.equals("list"));
            e.setInputType(kind.equals("secret")?InputType.TYPE_CLASS_TEXT|InputType.TYPE_TEXT_VARIATION_PASSWORD:kind.equals("int")?InputType.TYPE_CLASS_NUMBER:kind.equals("number")?InputType.TYPE_CLASS_NUMBER|InputType.TYPE_NUMBER_FLAG_DECIMAL|InputType.TYPE_NUMBER_FLAG_SIGNED:InputType.TYPE_CLASS_TEXT);
            String value=field.optString("value");if(kind.equals("list")){JSONArray a=field.optJSONArray("value");ArrayList<String> items=new ArrayList<>();if(a!=null)for(int j=0;j<a.length();j++)items.add(a.optString(j));value=android.text.TextUtils.join(", ",items);}
            e.setText(value);l.addView(e,new LinearLayout.LayoutParams(-1,-2));controls.add(e);
        }
        AlertDialog dialog=new AlertDialog.Builder(this).setTitle(group.optString("title")).setView(scroll).setNegativeButton("Zrušiť",null).setPositiveButton("Uložiť",null).create();
        dialog.setOnShowListener(x->dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(v->{
            try{
                JSONObject changes=new JSONObject();
                for(int i=0;i<fields.length();i++){
                    JSONObject field=fields.optJSONObject(i);String kind=field.optString("kind"),key=field.optString("key");
                    if(kind.equals("bool"))changes.put(key,((CheckBox)controls.get(i)).isChecked());
                    else {String value=((EditText)controls.get(i)).getText().toString().trim();if(kind.equals("list"))changes.put(key,new JSONArray(Arrays.asList(value.split(","))));else changes.put(key,value);}
                }
                dialog.getButton(AlertDialog.BUTTON_POSITIVE).setEnabled(false);
                io.execute(()->{try{backend.callAttr("update",changes.toString());runOnUiThread(()->{dialog.dismiss();dashboard();});}
                    catch(Exception error){runOnUiThread(()->{dialog.getButton(AlertDialog.BUTTON_POSITIVE).setEnabled(true);toast("Nastavenia nie sú platné. Skontroluj zadané hodnoty.");});}});
            }catch(Exception e){toast("Skontroluj hodnoty.");}
        }));dialog.show();
    }
    private void pickPhoto(){Intent i=new Intent(Intent.ACTION_OPEN_DOCUMENT);i.setType("image/*");i.addCategory(Intent.CATEGORY_OPENABLE);i.putExtra(Intent.EXTRA_ALLOW_MULTIPLE,true);startActivityForResult(i,PICK_PHOTO);}
    private void download(String url){
        Uri uri=Uri.parse(url);if(!local(uri)||!uri.getPath().matches("/api/timelapse/[a-f0-9]{32}/clip"))return;
        pendingDownload=path(uri);
        Intent i=new Intent(Intent.ACTION_CREATE_DOCUMENT);i.addCategory(Intent.CATEGORY_OPENABLE);String f=uri.getQueryParameter("format");boolean gif="gif".equals(f);
        i.setType(gif?"image/gif":"video/mp4");i.putExtra(Intent.EXTRA_TITLE,"Meteo-timelapse."+(gif?"gif":"mp4"));startActivityForResult(i,SAVE_CLIP);
    }
    @Override protected void onActivityResult(int request,int result,Intent data){
        super.onActivityResult(request,result,data);if(result!=RESULT_OK||data==null)return;
        if(request==PICK_PHOTO){
            ArrayList<Uri> photos=new ArrayList<>();if(data.getData()!=null)photos.add(data.getData());if(data.getClipData()!=null)for(int j=0;j<data.getClipData().getItemCount()&&j<100;j++)photos.add(data.getClipData().getItemAt(j).getUri());
            io.execute(()->{int added=0;for(Uri u:photos)try{
                BitmapFactory.Options options=new BitmapFactory.Options();options.inJustDecodeBounds=true;try(InputStream in=getContentResolver().openInputStream(u)){BitmapFactory.decodeStream(in,null,options);}
                if(options.outWidth<=0||options.outHeight<=0)continue;int step=1;while(Math.max(options.outWidth,options.outHeight)/step>1600)step*=2;
                options.inJustDecodeBounds=false;options.inSampleSize=step;Bitmap img;try(InputStream in=getContentResolver().openInputStream(u)){img=BitmapFactory.decodeStream(in,null,options);}
                if(img==null)continue;float scale=Math.min(1f,1280f/Math.max(img.getWidth(),img.getHeight()));
                Bitmap small=Bitmap.createScaledBitmap(img,Math.max(1,Math.round(img.getWidth()*scale)),Math.max(1,Math.round(img.getHeight()*scale)),true);
                ByteArrayOutputStream bytes=new ByteArrayOutputStream();small.compress(Bitmap.CompressFormat.JPEG,82,bytes);
                backend.callAttr("add_photo",android.util.Base64.encodeToString(bytes.toByteArray(),android.util.Base64.NO_WRAP));added++;if(img!=small)img.recycle();small.recycle();
            }catch(Exception ignored){}final int n=added;runOnUiThread(()->{toast("Pridané fotky: "+n);dashboard();});});
        }else if(request==SAVE_CLIP&&data.getData()!=null){
            final String p=pendingDownload;pendingDownload=null;Uri dest=data.getData();
            io.execute(()->{try{PyObject x=call("GET",p,"");File file=safeFile(x.get("file").toString());try(InputStream in=new FileInputStream(file);OutputStream out=getContentResolver().openOutputStream(dest)){if(out==null)throw new IOException();byte[] b=new byte[32768];for(int n;(n=in.read(b))>=0;)out.write(b,0,n);}runOnUiThread(()->toast("Časozber uložený."));}catch(Exception e){runOnUiThread(()->toast("Uloženie zlyhalo."));}});
        }
    }
    private void hideVideo(){if(video!=null){root.removeView(video);video=null;if(web!=null)web.setVisibility(View.VISIBLE);if(videoCallback!=null){videoCallback.onCustomViewHidden();videoCallback=null;}immersive();}}
    @Override public void onBackPressed(){if(video!=null){hideVideo();return;}if(web!=null&&web.canGoBack()){web.goBack();return;}super.onBackPressed();}
    @Override protected void onResume(){super.onResume();immersive();if(web!=null){web.onResume();web.evaluateJavascript("if(typeof window.meteoResume==='function')window.meteoResume()",null);}}
    @Override protected void onPause(){super.onPause();if(web!=null)web.onPause();}
    @Override protected void onDestroy(){epoch++;closeWeb();if(isFinishing()&&backend!=null)io.execute(()->{try{backend.callAttr("stop");}catch(Exception ignored){}});radar.shutdownNow();io.shutdown();super.onDestroy();}
}
