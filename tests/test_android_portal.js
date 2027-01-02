const fs=require('fs'),vm=require('vm'),assert=require('assert'),path=require('path');
const obj={addEventListener(){},querySelector(){return null},insertAdjacentHTML(){},style:{},open:false};
const calls=[],posts=[],events={};
const ctx={console,assert,calls,posts,events,document:{querySelector(){return obj},addEventListener(n,f){events[n]=f}},
window:{devicePixelRatio:3,addEventListener(){}},setInterval(){},setTimeout(){return 1},clearTimeout(){},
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
 await api('portal/29');assert(calls.length===2);
 events.click({target:{closest(){return {getAttribute(){return '/'},dataset:{mobileSettings:'1'}}}},preventDefault(){}});
 assert(posts[1][0]==='settings');
 console.log('Android bridge POST, ordinary GET/browser POST, native settings, high-DPI radar passed.');
})()
`,ctx)})().catch(err=>{console.error(err);process.exit(1)});
