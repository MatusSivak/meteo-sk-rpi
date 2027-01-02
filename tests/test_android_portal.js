const fs=require('fs'),vm=require('vm'),assert=require('assert'),path=require('path');
const obj={addEventListener(){},querySelector(){return null},insertAdjacentHTML(){},style:{},open:false,hidden:true};
const elements={'#offline':{hidden:true},'#connection-error':{textContent:''},'#content':{...obj}};
const calls=[],posts=[],events={},timers=new Map();let serial=0;
const ctx={console,assert,calls,posts,events,AbortController,DOMException,timers,
 document:{hidden:false,querySelector(q){return elements[q]??(q.includes(':active')?null:obj)},addEventListener(n,f){events[n]=f}},
 window:{devicePixelRatio:3,addEventListener(){}},location:{reload(){posts.push(['reload'])}},setInterval(){},
 setTimeout(fn){timers.set(++serial,fn);return serial},clearTimeout(i){timers.delete(i)},
 fetch:async(url,params)=>{calls.push([url,params]);return {ok:true,status:200,json:async()=>({ok:true})}}};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(path.join(__dirname,'../meteo_sk/portal.js'),'utf8').replace(/start\(\);\s*$/,''),ctx);
(async()=>{await vm.runInContext(`
(async()=>{
 lightning=true;assert(image(13,2).includes('hd=3'));
 await api('portal/29',{action:'scan'});assert(calls[0][1].method==='POST');
 window.MeteoNative={post(seq,path,body){posts.push([seq,path,body]);window.meteoNativeResponse(seq,200,'{"ok":true}')},settings(){posts.push(['settings'])}};
 const reply=await api('portal/29',{action:'scan'});
 assert(reply.ok&&posts[0][1]==='/api/portal/29'&&JSON.parse(posts[0][2]).action==='scan');
 assert(calls.length===1);
 await api('portal/29');assert(calls.length===2); // Backward compatible v1.0.
 window.MeteoNative.get=(seq,path)=>{posts.push([seq,path]);window.meteoNativeResponse(seq,200,'{"ok":true}')};
 const native=await api('portal/29');
 assert(native.ok&&posts[1][1]==='/api/portal/29'&&calls.length===2);
 await api('portal/15/detail?index=2');
 assert(posts[2][1]==='/api/portal/15/detail?index=2');
 events.click({target:{closest(q){return q==='a[href]'?{getAttribute(){return '/'},dataset:{mobileSettings:'1'}}:null}},preventDefault(){}});
 assert(posts[3][0]==='settings');
 window.MeteoNative.get=(seq,path)=>window.meteoNativeResponse(seq,503,'{"error":"Pi neodpovedá."}');
 await assert.rejects(api('portal/19'),/Pi neodpovedá/);
 window.MeteoNative.get=(seq,path)=>window.meteoNativeResponse(seq,200,'{"sample":NaN}');
 await assert.rejects(api('portal/19'),/neplatné údaje/);
 let late;
 window.MeteoNative.get=(seq,path)=>{late=seq};
 const ctrl=new AbortController(),pending=api('portal/19',null,ctrl.signal);ctrl.abort();
 await assert.rejects(pending,/Prerušené/);assert(nativePending.size===0);
 window.meteoNativeResponse(late,200,'{"ok":true}'); // stale response ignored.
 const timeout=api('portal/19');[...timers.values()].pop()();
 await assert.rejects(timeout,/časovom limite/);assert(nativePending.size===0);
 // Initial transport error, then successful refresh -> clear banner.
 view=19;data=null;
 window.MeteoNative.get=(seq,path)=>window.meteoNativeResponse(seq,503,'{"error":"Pi neodpovedá."}');
 await refresh();assert(!$('#offline').hidden&&$('#connection-error').textContent.includes('Pi neodpovedá'));
 let rendered=0;paint=()=>{rendered++};
 window.MeteoNative.get=(seq,path)=>window.meteoNativeResponse(seq,200,'{"at":1}');
 await refresh();assert($('#offline').hidden&&rendered===1);
 paint=()=>{throw Error('render error')};
 await refresh();assert(!$('#offline').hidden&&$('#connection-error').textContent.includes('vykresliť'));
 window.MeteoNative.reload=()=>posts.push(['native-reload']);
 events.click({target:{closest(q){return q==='#connection-retry'?{}:null}},preventDefault(){}});
 assert(posts[4][0]==='native-reload');
 console.log('Android native JSON GET/POST, v1 fallback, timeout/recovery, rendering errors, native settings, high-DPI radar passed.');
})()
`,ctx)})().catch(err=>{console.error(err);process.exit(1)});
