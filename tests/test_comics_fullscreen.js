// Run with node tests/test_comics_fullscreen.js; no browser or network required.
const fs=require('fs'),vm=require('vm'),assert=require('assert'),path=require('path');
const classes=new Set(),handlers={},stageHandlers={};
const img={src:'',alt:'',removeAttribute(k){delete this[k]}};
const stage={hidden:true,scrollTop:0,querySelector(){return img},focus(){},addEventListener(n,f){stageHandlers[n]=f}};
const content={innerHTML:'',addEventListener(){},querySelector(){return null},insertAdjacentHTML(){}};
const dummy={addEventListener(){},querySelector(){return null},open:false,hidden:true,style:{}};
const doc={querySelector(q){return q==='#comic-fullscreen'?stage:q==='#content'?content:dummy},addEventListener(n,f){handlers[n]=f},
 body:{classList:{add(x){classes.add(x)},remove(x){classes.delete(x)}}},fullscreenElement:null};
const ctx={console,document:doc,window:{addEventListener(){}},setInterval(){},setTimeout(){},clearTimeout(){},fetch:async()=>({}),assert,stage,classes,stageHandlers,img,handlers,Date};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(path.join(__dirname,'../meteo_sk/portal.js'),'utf8').replace(/start\(\);\s*$/,''),ctx);
vm.runInContext(`
view=30;tab=0;ids=[30]; data={comics:[{name:'Test',short:'Test',author:'Author',url:'https://example.com/',checked:1,error:false,entries:[
{id:'a'.repeat(20),title:'<One>',url:'https://example.com/1',at:10,ready:true,image:true},{id:'b'.repeat(20),title:'Two',url:'https://example.com/2',at:9,ready:true,image:true}]}]};
assert(render(data).value.includes('data-comic-full'));
assert(!render(data).value.includes('<One>'));
openComicFull();assert(comicReading&&!stage.hidden&&classes.has('comic-reading'));
assert(img.src==='/api/comics/'+'a'.repeat(20));
stageHandlers.touchstart({touches:[{clientX:200,clientY:100}]});
stageHandlers.touchend({changedTouches:[{clientX:80,clientY:105}],preventDefault(){}});
assert(!comicReading&&stage.hidden&&!classes.has('comic-reading')&&comicId==='b'.repeat(20));
openComicFull();assert(img.src==='/api/comics/'+'b'.repeat(20));
stageHandlers.touchstart({touches:[{clientX:20,clientY:250}]});
stageHandlers.touchend({changedTouches:[{clientX:20,clientY:20}],preventDefault(){}});
assert(comicReading);stageHandlers.click();assert(comicReading);
comicIgnoreClick=0;stageHandlers.click();assert(!comicReading&&stage.hidden);
openComicFull();handlers.keydown({key:'Escape',preventDefault(){}});assert(!comicReading);
// A native fullscreen exit (Android Back/Esc) restores the app controls.
openComicFull();document.fullscreenElement=stage;handlers.fullscreenchange();
document.fullscreenElement=null;handlers.fullscreenchange();assert(!comicReading&&stage.hidden);
ids=[20,30];view=20;
const alert={target:30,comic_source:3,comic_id:'a'.repeat(20),title:'Nový komiks',body:'<script>',at:10,unread:true};
let inbox=render({notices:[alert]}).value;
assert(inbox.includes('href="#30/3/'+'a'.repeat(20)+'"'));
assert(inbox.includes('data-comic-notice'));
assert(!inbox.includes('<script>'));
assert(!render({notices:[{...alert,comic_id:'invalid'}]}).value.includes('data-comic-notice'));
globalThis.location={hash:'#30/3/'+'a'.repeat(20)};
window.scrollTo=()=>{};menu={names:{30:'Komiksy'},place:'Test'};
refresh=()=>{};
navigate();assert(view===30&&tab===3&&comicId==='a'.repeat(20));
console.log('Comic notice link, escaping and source/issue selection passed.');
console.log('Fullscreen fallback, swipes, scrolling, tap, Escape and external exit passed.');
`,ctx);
