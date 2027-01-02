package sk.sivak.meteosk;

import android.app.*;
import android.content.*;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.net.Uri;
import android.os.*;
import android.text.InputType;
import android.view.*;
import android.view.autofill.AutofillManager;
import android.webkit.*;
import android.widget.*;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.util.*;
import java.util.concurrent.*;
import javax.net.ssl.HttpsURLConnection;
import org.json.JSONObject;

public final class MainActivity extends Activity {
    private static final String LOCAL="https://dashboard.meteosk.invalid";
    private static final int BG=0xff0a111c,PANEL=0xff152434,MINT=0xff64e4ca,TEXT=0xffeef6ff,MUTED=0xffb9c9dc;
    private static final int SAVE_CLIP=700;
    private final ExecutorService io=Executors.newFixedThreadPool(3);
    private FrameLayout root;
    private volatile PinnedClient client;
    private SharedPreferences prefs;
    private SessionVault vault;
    private WebView web;
    private View video;
    private WebChromeClient.CustomViewCallback videoCallback;
    private String pendingDownload;
    private boolean busy;
    private final Handler reconnect=new Handler(Looper.getMainLooper());
    private volatile long epoch;
    private EditText address, fingerprint, password;
    private TextView status;

    @Override public void onCreate(Bundle state){
        super.onCreate(state);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        prefs=getSharedPreferences("paired-pi",MODE_PRIVATE);vault=new SessionVault(prefs);
        root=new FrameLayout(this);root.setBackgroundColor(BG);
        root.setOnApplyWindowInsetsListener((v,insets)->{
            if(Build.VERSION.SDK_INT>=30){
                // Hide system bars while keeping the display cutout and keyboard safe.
                android.graphics.Insets aSafe=insets.getInsets(WindowInsets.Type.displayCutout());
                android.graphics.Insets keyboard=insets.getInsets(WindowInsets.Type.ime());
                v.setPadding(aSafe.left,aSafe.top,aSafe.right,Math.max(aSafe.bottom,keyboard.bottom));
            }else {
                DisplayCutout cut=Build.VERSION.SDK_INT>=28?insets.getDisplayCutout():null;
                v.setPadding(cut==null?0:cut.getSafeInsetLeft(),cut==null?0:cut.getSafeInsetTop(),
                    cut==null?0:cut.getSafeInsetRight(),cut==null?0:cut.getSafeInsetBottom());
            }
            return insets;
        });
        if(Build.VERSION.SDK_INT>=30)getWindow().setDecorFitsSystemWindows(false);
        getWindow().setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE);
        setContentView(root);immersive();root.requestApplyInsets();
        showSetup("");
        String origin=prefs.getString("origin",""),pin=prefs.getString("fingerprint","");
        if(!origin.isEmpty()&&!pin.isEmpty()){
            try{
                PinnedClient p=new PinnedClient(origin,pin);p.session=vault.load(p);
                if(!p.session.isEmpty())resumeSession(p);
            }catch(Exception ignored){}
        }
    }
    private void immersive(){
        if(Build.VERSION.SDK_INT>=30){
            WindowInsetsController c=getWindow().getInsetsController();
            if(c!=null){c.setSystemBarsBehavior(WindowInsetsController.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE);c.hide(WindowInsets.Type.systemBars());}
        }else getWindow().getDecorView().setSystemUiVisibility(
            View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY|View.SYSTEM_UI_FLAG_FULLSCREEN|View.SYSTEM_UI_FLAG_HIDE_NAVIGATION|
            View.SYSTEM_UI_FLAG_LAYOUT_STABLE|View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN|View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION);
        if(root!=null)root.requestApplyInsets();
    }
    @Override public void onWindowFocusChanged(boolean focused){
        super.onWindowFocusChanged(focused);if(focused)immersive();
    }
    private int dp(float n){return Math.round(getResources().getDisplayMetrics().density*n);}
    private GradientDrawable box(int color,int radius){GradientDrawable d=new GradientDrawable();d.setColor(color);d.setCornerRadius(dp(radius));return d;}
    private TextView label(String t,float size,int color,boolean bold){
        TextView v=new TextView(this);v.setText(t);v.setTextColor(color);v.setTextSize(size);if(bold)v.setTypeface(Typeface.DEFAULT,Typeface.BOLD);return v;
    }
    private void add(LinearLayout layout,View view,int top){
        LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(-1,-2);lp.topMargin=dp(top);layout.addView(view,lp);
    }
    private EditText input(String hint,String value,int type){
        EditText e=new EditText(this);e.setSingleLine(true);e.setInputType(type);e.setHint(hint);e.setText(value);
        e.setTextColor(TEXT);e.setHintTextColor(MUTED);e.setTextSize(15);e.setPadding(dp(13),dp(13),dp(13),dp(13));
        e.setBackground(box(PANEL,13));e.setSelectAllOnFocus(false);return e;
    }
    private void closeWeb(){
        if(video!=null)hideVideo();
        if(web!=null){root.removeView(web);web.removeJavascriptInterface("MeteoNative");web.destroy();web=null;}
    }
    private void showSetup(String error){
        epoch++;reconnect.removeCallbacksAndMessages(null);busy=false;closeWeb();root.removeAllViews();
        ScrollView scroll=new ScrollView(this);scroll.setFillViewport(true);root.addView(scroll,new FrameLayout.LayoutParams(-1,-1));
        LinearLayout page=new LinearLayout(this);page.setOrientation(LinearLayout.VERTICAL);page.setPadding(dp(24),dp(30),dp(24),dp(28));scroll.addView(page,new ScrollView.LayoutParams(-1,-2));
        ImageView mark=new ImageView(this);mark.setImageResource(R.drawable.ic_meteo);LinearLayout.LayoutParams m=new LinearLayout.LayoutParams(dp(82),dp(82));page.addView(mark,m);
        add(page,label("Meteo SK",34,TEXT,true),17);
        add(page,label("Stály domáci displej",17,MINT,true),2);
        add(page,label("Na šírku, bez uspávania. Pri spárovaní sa uloží iba odvolateľný prístup k displeju, nie heslo správy.",15,MUTED,false),9);
        add(page,label("ADRESA RASPBERRY PI",12,MINT,true),25);
        address=input("https://192.168.x.x:8080",prefs.getString("origin",""),InputType.TYPE_CLASS_TEXT|InputType.TYPE_TEXT_VARIATION_URI);add(page,address,8);
        add(page,label("OVERENIE PI · SHA-256",12,MINT,true),20);
        fingerprint=input("Párovací kód z webových nastavení",prefs.getString("fingerprint",""),InputType.TYPE_CLASS_TEXT|InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);add(page,fingerprint,8);
        add(page,label("Vo webovej správe otvor Nastavenia → Android aplikácia. Skopíruj kód z už overeného Pi. Bez zhody sa heslo neodošle.",13,MUTED,false),7);
        add(page,label("HESLO SPRÁVY",12,MINT,true),20);
        password=input("Heslo meteoradaru","",InputType.TYPE_CLASS_TEXT|InputType.TYPE_TEXT_VARIATION_PASSWORD);
        password.setAutofillHints(View.AUTOFILL_HINT_PASSWORD);password.setImportantForAutofill(View.IMPORTANT_FOR_AUTOFILL_YES);add(page,password,8);
        Button connect=new Button(this);connect.setText("Pripojiť a otvoriť");connect.setAllCaps(false);connect.setTextColor(BG);connect.setTypeface(Typeface.DEFAULT,Typeface.BOLD);connect.setTextSize(17);connect.setBackground(box(MINT,15));connect.setMinHeight(dp(54));add(page,connect,24);
        status=label(error,14,error.isEmpty()?MUTED:0xffffb48a,false);add(page,status,12);
        connect.setOnClickListener(v->login(connect));
        password.setOnEditorActionListener((v,a,event)->{login(connect);return true;});
        add(page,label("Iba domáca sieť · šifrované spojenie · žiadny cloud",12,MUTED,false),28);
    }
    private void retry(PinnedClient p,long id){
        reconnect.removeCallbacksAndMessages(null);
        reconnect.postDelayed(()->{if(id==epoch&&!busy&&!p.session.isEmpty())resumeSession(p);},10000L);
    }
    private void reconnectDashboard(PinnedClient p,String message,boolean retry){
        showSetup(message);
        if(retry)retry(p,epoch);
    }
    private void resumeSession(PinnedClient p){
        long id=epoch;busy=true;status.setText("Overujem uložené prihlásenie…");
        io.execute(()->{
            try{
                HttpsURLConnection c=p.connect("GET","/api/portal",null,null);int code=c.getResponseCode();c.disconnect();
                runOnUiThread(()->{if(id!=epoch)return;busy=false;if(code==200){client=p;showDashboard();}else if(code==401||code==302){vault.clear();status.setText("Prihlás sa znova.");}else {status.setText("Pi vrátil chybu HTTP "+code+". Obnovujem…");retry(p,id);}});
            }catch(Exception e){runOnUiThread(()->{if(id==epoch){busy=false;status.setText(p.message(e)+(e instanceof javax.net.ssl.SSLException?"":" Obnovujem…"));if(!(e instanceof javax.net.ssl.SSLException))retry(p,id);}});}
        });
    }
    private void login(Button button){
        if(busy)return;
        final PinnedClient p;final String pass=password.getText().toString();final String fp=fingerprint.getText().toString().trim();
        try{p=new PinnedClient(address.getText().toString(),fp);}catch(Exception e){status.setText(e.getMessage());return;}
        if(pass.length()<12||pass.length()>256){status.setText("Zadaj platné heslo správy.");return;}
        reconnect.removeCallbacksAndMessages(null);busy=true;button.setEnabled(false);status.setText("Overujem Pi a prihlasujem…");long id=++epoch;
        io.execute(()->{
            try{
                byte[] body=new JSONObject().put("password",pass).put("display",true).toString().getBytes(StandardCharsets.UTF_8);
                HttpsURLConnection con=p.connect("POST","/api/login",body,null);
                int code=con.getResponseCode();con.disconnect();
                runOnUiThread(()->{
                    if(id!=epoch)return;busy=false;button.setEnabled(true);
                    if(code==200&&!p.session.isEmpty()){
                        try{AutofillManager manager=getSystemService(AutofillManager.class);if(manager!=null)manager.commit();}catch(Exception ignored){}
                        ((android.view.inputmethod.InputMethodManager)getSystemService(INPUT_METHOD_SERVICE)).hideSoftInputFromWindow(password.getWindowToken(),0);
                        prefs.edit().putString("origin",p.origin).putString("fingerprint",fp).apply();vault.save(p);password.setText("");client=p;showDashboard();
                    }else status.setText(code==429?"Priveľa pokusov. Počkaj minútu.":code==401?"Nesprávne heslo.":"Prihlásenie neprešlo. Skontroluj webovú verziu Pi.");
                });
            }catch(Exception e){runOnUiThread(()->{if(id==epoch){busy=false;button.setEnabled(true);status.setText(p.message(e));}});}
        });
    }
    private void showDashboard(){
        epoch++;reconnect.removeCallbacksAndMessages(null);closeWeb();root.removeAllViews();web=new WebView(this);web.setBackgroundColor(BG);web.setVerticalScrollBarEnabled(false);web.setHorizontalScrollBarEnabled(false);web.setOverScrollMode(View.OVER_SCROLL_NEVER);
        WebSettings s=web.getSettings();s.setJavaScriptEnabled(true);s.setDomStorageEnabled(false);
        s.setAllowFileAccess(false);s.setAllowContentAccess(false);s.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        s.setSupportMultipleWindows(false);s.setJavaScriptCanOpenWindowsAutomatically(false);s.setMediaPlaybackRequiresUserGesture(true);
        s.setCacheMode(WebSettings.LOAD_NO_CACHE);s.setBuiltInZoomControls(false);s.setDisplayZoomControls(false);
        WebView.setWebContentsDebuggingEnabled(false);
        final WebView w=web;final PinnedClient p=client;final long id=epoch;
        web.addJavascriptInterface(new Bridge(w,p,id),"MeteoNative");
        web.setWebViewClient(new WebViewClient(){
            @Override public WebResourceResponse shouldInterceptRequest(WebView v,WebResourceRequest req){return intercept(p,req,id);}
            @Override public boolean shouldOverrideUrlLoading(WebView v,WebResourceRequest req){
                Uri u=req.getUrl();
                if(isLocal(u)&&"/portal".equals(u.getPath()))return false;
                if(req.isForMainFrame()&&req.hasGesture()){
                    if(isLocal(u)&&"/".equals(u.getPath()))openSettings();
                    else if("https".equals(u.getScheme())&&!isLocal(u))openUrl(u.toString());
                }
                return true;
            }
            @Override public void onReceivedSslError(WebView v,SslErrorHandler h,android.net.http.SslError e){h.cancel();}
            @Override public void onReceivedError(WebView v,WebResourceRequest req,WebResourceError e){
                if(req.isForMainFrame()&&id==epoch)reconnectDashboard(p,"Dashboard sa nepodarilo načítať. Obnovujem…",true);
            }
        });
        web.setWebChromeClient(new WebChromeClient(){
            @Override public void onShowCustomView(View view,CustomViewCallback cb){
                if(video!=null){cb.onCustomViewHidden();return;}
                video=view;videoCallback=cb;web.setVisibility(View.GONE);root.addView(video,new FrameLayout.LayoutParams(-1,-1));
                immersive();
            }
            @Override public void onHideCustomView(){hideVideo();}
        });
        web.setDownloadListener((url,ua,disposition,mime,length)->startDownload(url,mime));
        root.addView(web,new FrameLayout.LayoutParams(-1,-1));immersive();String hash=prefs.getString("display-view","");
        web.loadUrl(LOCAL+"/portal"+(validView(hash)?hash:""));
    }
    private static boolean validView(String hash){return hash!=null&&hash.matches("#(?:[0-9]{1,2}|30/[0-4]/[a-f0-9]{20})");}
    private boolean isLocal(Uri u){return "https".equals(u.getScheme())&&"dashboard.meteosk.invalid".equals(u.getHost())&&u.getPort()==-1&&u.getUserInfo()==null;}
    private String path(Uri u){return (u.getEncodedPath()==null?"/":u.getEncodedPath())+(u.getEncodedQuery()==null?"":"?"+u.getEncodedQuery());}
    private WebResourceResponse blocked(int status,String text){
        return new WebResourceResponse("text/plain","UTF-8",status,"Blocked",Collections.emptyMap(),new ByteArrayInputStream(text.getBytes(StandardCharsets.UTF_8)));
    }
    private WebResourceResponse intercept(PinnedClient p,WebResourceRequest request,long id){
        Uri u=request.getUrl();String path=path(u);
        if(!isLocal(u)||!"GET".equals(request.getMethod())||!PinnedClient.getAllowed(path))return blocked(403,"Nepovolená požiadavka");
        HttpsURLConnection con=null;
        try{
            String range=null;for(Map.Entry<String,String> h:request.getRequestHeaders().entrySet())if(h.getKey().equalsIgnoreCase("Range"))range=h.getValue();
            con=p.connect("GET",path,null,range);int code=con.getResponseCode();
            if(code==401||code==302){con.disconnect();expired(id);return blocked(401,"Prihlás sa znova");}
            if(code<200||code>=300){con.disconnect();return blocked(code>=400&&code<=599?code:502,"Údaje nie sú dostupné");}
            String type=con.getContentType();if(type==null)type="application/octet-stream";
            String mime=type.split(";",2)[0].trim();
            Map<String,String> headers=new HashMap<>();
            for(String name:new String[]{"Content-Length","Content-Range","Accept-Ranges","Content-Security-Policy","X-Content-Type-Options"}){String value=con.getHeaderField(name);if(value!=null)headers.put(name,value);}
            headers.put("Cache-Control","no-store");
            final HttpsURLConnection c=con;InputStream stream=new FilterInputStream(c.getInputStream()){
                @Override public void close()throws IOException{try{super.close();}finally{c.disconnect();}}
            };
            return new WebResourceResponse(mime,mime.startsWith("text/")||mime.contains("json")||mime.contains("javascript")?"UTF-8":null,code,code==206?"Partial Content":"OK",headers,stream);
        }catch(Exception e){if(con!=null)con.disconnect();if(request.isForMainFrame())runOnUiThread(()->{if(id==epoch)reconnectDashboard(p,p.message(e)+(e instanceof javax.net.ssl.SSLException?"":" Obnovujem…"),!(e instanceof javax.net.ssl.SSLException));});return blocked(503,"Pi neodpovedá");}
    }
    private void expired(long id){runOnUiThread(()->{if(id==epoch){vault.clear();client=null;showSetup("Prihlásenie vypršalo. Zadaj heslo.");}});}
    private final class Bridge{
        final WebView target;final PinnedClient p;final long id;
        Bridge(WebView target,PinnedClient p,long id){this.target=target;this.p=p;this.id=id;}
        @JavascriptInterface public void get(String seq,String path){
            if(!validSeq(seq)||path==null||path.length()>512||!PinnedClient.jsonGetAllowed(path))return;
            json(seq,"GET",path,null);
        }
        @JavascriptInterface public void post(String seq,String path,String body){
            if(!validSeq(seq)||path==null||!PinnedClient.postAllowed(path)||path.equals("/api/login")||body==null||body.length()>24576)return;
            json(seq,"POST",path,body);
        }
        private boolean validSeq(String seq){return seq!=null&&seq.matches("[0-9]{1,12}");}
        private void json(String seq,String method,String path,String body){
            io.execute(()->{
                int code=503;String result="{}";
                HttpsURLConnection c=null;
                try{
                    c=p.connect(method,path,body==null?null:body.getBytes(StandardCharsets.UTF_8),null);code=c.getResponseCode();
                    result=new String(PinnedClient.read(code>=400?c.getErrorStream():c.getInputStream(),2097152),StandardCharsets.UTF_8);
                    if(path.equals("/api/logout")&&code==200)vault.clear();
                }catch(Exception e){
                    code=503;result="{}";
                    try{result=new JSONObject().put("error",p.message(e)).toString();}catch(Exception ignored){}
                }finally{if(c!=null)c.disconnect();}
                final int response=code;final String data=result;
                runOnUiThread(()->{
                    if(id!=epoch||web!=target)return;
                    if(response==401){expired(id);return;}
                    if(path.equals("/api/logout")&&response==200){client=null;showSetup("Odhlásené.");return;}
                    target.evaluateJavascript("window.meteoNativeResponse("+JSONObject.quote(seq)+","+response+","+JSONObject.quote(data)+")",null);
                });
            });
        }
        @JavascriptInterface public boolean displayMode(){return true;}
        @JavascriptInterface public void rememberView(String hash){if(id==epoch&&validView(hash))prefs.edit().putString("display-view",hash).apply();}
        @JavascriptInterface public void reload(){runOnUiThread(()->{if(id==epoch)showDashboard();});}
        @JavascriptInterface public void settings(){runOnUiThread(()->{if(id==epoch)openSettings();});}
        @JavascriptInterface public void openExternal(String url){runOnUiThread(()->{if(id!=epoch||url==null)return;if(url.startsWith("/")&&!url.startsWith("//"))openUrl(p.origin+url);else if(url.startsWith("https://"))openUrl(url);});}
        @JavascriptInterface public void download(String url,String mime){runOnUiThread(()->{if(id==epoch)startDownload(url,mime);});}
    }
    private void openSettings(){
        new AlertDialog.Builder(this).setTitle("Meteo SK").setItems(new String[]{"Obnoviť dashboard","Webová správa Pi","Zmeniť pripojenie","Odhlásiť"},(d,i)->{
            if(i==0&&web!=null)showDashboard();
            if(i==1&&client!=null)openUrl(client.origin+"/#nastavenia");
            if(i==2){new AlertDialog.Builder(this).setTitle("Zmeniť Pi?")
                .setMessage("Pôvodné párovanie môžeš odvolať vo webovej správe Pi.")
                .setPositiveButton("Zmeniť",(dialog,which)->{vault.clear();client=null;prefs.edit().remove("display-view").apply();showSetup("Zadaj pripojenie k Pi.");})
                .setNegativeButton("Zrušiť",null).show();}
            if(i==3&&client!=null){PinnedClient p=client;vault.clear();client=null;showSetup("Odhlásené.");io.execute(()->{try{p.connect("POST","/api/logout","{}".getBytes(StandardCharsets.UTF_8),null).disconnect();}catch(Exception ignored){}});}
        }).show();
    }
    private void openUrl(String text){
        try{Uri u=Uri.parse(text);if(!"https".equals(u.getScheme())||u.getHost()==null||u.getUserInfo()!=null)return;
            startActivity(new Intent(Intent.ACTION_VIEW,u));}catch(Exception e){Toast.makeText(this,"Odkaz sa nepodarilo otvoriť.",Toast.LENGTH_SHORT).show();}
    }
    private void startDownload(String url,String mime){
        Uri u=Uri.parse(url);if(!isLocal(u)||!u.getPath().matches("/api/timelapse/[a-f0-9]{32}/clip"))return;
        pendingDownload=path(u);Intent i=new Intent(Intent.ACTION_CREATE_DOCUMENT);
        i.addCategory(Intent.CATEGORY_OPENABLE);String type="image/gif".equals(mime)?"image/gif":"video/mp4";i.setType(type);
        i.putExtra(Intent.EXTRA_TITLE,"Meteo-timelapse."+("image/gif".equals(type)?"gif":"mp4"));
        startActivityForResult(i,SAVE_CLIP);
    }
    @Override protected void onActivityResult(int request,int result,Intent data){
        super.onActivityResult(request,result,data);
        if(request!=SAVE_CLIP||result!=RESULT_OK||data==null||data.getData()==null||pendingDownload==null||client==null)return;
        final String path=pendingDownload;pendingDownload=null;final Uri output=data.getData();final PinnedClient p=client;
        io.execute(()->{boolean ok=false;HttpsURLConnection con=null;try{
            con=p.connect("GET",path,null,null);
            if(con.getResponseCode()==200){try(InputStream in=con.getInputStream();OutputStream out=getContentResolver().openOutputStream(output)){if(out!=null){byte[] b=new byte[32768];int n;long size=0;while((n=in.read(b))!=-1){size+=n;if(size>1073741824L)throw new IOException();out.write(b,0,n);}ok=true;}}}
        }catch(Exception ignored){}finally{if(con!=null)con.disconnect();}final boolean saved=ok;runOnUiThread(()->Toast.makeText(this,saved?"Video uložené.":"Video sa nepodarilo uložiť.",Toast.LENGTH_LONG).show());});
    }
    private void hideVideo(){
        if(video==null)return;root.removeView(video);video=null;
        immersive();
        if(web!=null)web.setVisibility(View.VISIBLE);if(videoCallback!=null){videoCallback.onCustomViewHidden();videoCallback=null;}
    }
    @Override public void onBackPressed(){if(video!=null){hideVideo();return;}if(web!=null&&web.canGoBack()){web.goBack();return;}super.onBackPressed();}
    @Override protected void onPause(){super.onPause();if(web!=null)web.onPause();}
    @Override protected void onResume(){super.onResume();immersive();if(web!=null){web.onResume();web.evaluateJavascript("if(typeof window.meteoResume==='function')window.meteoResume()",null);}}
    @Override protected void onDestroy(){epoch++;reconnect.removeCallbacksAndMessages(null);closeWeb();io.shutdownNow();super.onDestroy();}
}
