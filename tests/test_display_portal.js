const fs=require('fs'),vm=require('vm'),assert=require('assert'),path=require('path');
const fixture=JSON.parse(fs.readFileSync(process.argv[2],'utf8'));
const cls=new Set(), remembered=[], events={};
const stub={addEventListener(){},querySelector(){return null},insertAdjacentHTML(){},style:{},open:false,hidden:true,classList:{toggle(name,on){on?cls.add(name):cls.delete(name)}},setAttribute(name,val){this[name]=val}};
const content={...stub};
const window={innerWidth:800,innerHeight:360,devicePixelRatio:3,addEventListener(){},scrollTo(){},
 MeteoNative:{displayMode(){return true},rememberView(hash){remembered.push(hash)}}};
const ctx={fixture,console,assert,remembered,cls,events,window,location:{hash:'#19'},
 document:{body:stub,querySelector(q){return q==='#content'?content:stub},addEventListener(n,f){events[n]=f}},
 setInterval(){},setTimeout(){},clearTimeout(){}};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(path.join(__dirname,'../meteo_sk/portal.js'),'utf8').replace(/start\(\);\s*$/,''),ctx);
vm.runInContext(`
menu=fixture.menu;ids=menu.pages.flatMap(p=>p[1]);view=19;data=fixture.views[19];tab=0;
assert(render(data).value.includes('display-home'));
assert(render(data).value.includes('data-clock'));
shell();paint();
assert(cls.has('display-mode'));assert(content['data-display-view']==='19');
assert(!content.innerHTML.includes('Zobraziť na Pi'));
for(let i=0;i<fixture.menu.names.length;i++){
 view=i;tab=0;data=fixture.views[i];radarIndex=0;lightning=true;
 const markup=render(data).value;assert(markup.length>0,'empty '+i);
}
view=12;data=fixture.views[12];shell();paint();
assert(cls.has('display-radar')===Boolean(data.frames?.length));
view=19;data=fixture.views[19];shell();paint();
assert(!cls.has('display-radar'));
events.click({target:{closest(q){return q==='[data-display-next]'?{}:null}},preventDefault(){}});
assert(String(location.hash)===String(ids[(ids.indexOf(19)+1)%ids.length]));
refresh=()=>{};location.hash='#29';navigate();assert(remembered.pop()==='#29');
window.MeteoNative=undefined;view=19;data=fixture.views[19];shell();paint();
assert(!cls.has('display-mode'));assert(content.innerHTML.includes('home-hero'));assert(content.innerHTML.includes('Zobraziť na Pi'));
console.log('All display pages, dashboard home, radar grid, previous/next, view persistence, ordinary browser unchanged passed.');
`,ctx);
