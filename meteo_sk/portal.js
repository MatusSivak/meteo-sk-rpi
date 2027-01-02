'use strict';
// Android 10 devices may have an older system WebView. Keep the two
// operations used by the escaped HTML renderer and display pager available.
if(typeof String.prototype.replaceAll!=='function'){
 Object.defineProperty(String.prototype,'replaceAll',{configurable:true,writable:true,value:function(find,value){return String(this).split(String(find)).join(String(value))}});
}
if(typeof Element!=='undefined'&&!Element.prototype.replaceChildren){
 Element.prototype.replaceChildren=function(...nodes){
  const next=document.createDocumentFragment();
  for(const node of nodes)next.appendChild(typeof node==='string'?document.createTextNode(node):node);
  while(this.firstChild)this.removeChild(this.firstChild);
  this.appendChild(next);
 };
}
const $=q=>document.querySelector(q);
const content=$('#content'), dialog=$('#detail'), comicStage=$('#comic-fullscreen');
let menu, ids, view, data, tab, timer, toast, request, radarIndex, lightning, playing, photo, selectedFlight;
let radarProduct="cmax";
let marketFocus=null,marketDays=90;
let chartSelection={}, radarStamp=null, cameraFull=false, touchStart=null, bggFocus=null, chessBusy=false,sokoBusy=false,parkBusy=false,nonoBusy=false,comicId=null,comicReading=false,comicWasFull=false,comicTouch=null,comicIgnoreClick=0,mediaWeek=false,detailSerial=0;
const APPS=99;
let hashiBusy=false;
const displayMode=()=>document.body?.dataset?.packagedDisplay==='1'||(typeof window.MeteoNative?.displayMode==='function'&&window.MeteoNative.displayMode());
const standaloneMode=()=>typeof window.MeteoNative?.standaloneMode==='function'&&window.MeteoNative.standaloneMode();
const landscapeMode=()=>displayMode()&&(window.innerWidth||0)>(window.innerHeight||0);
// The standalone mounted phone optimizes for glanceable content. Browser and
// Pi client keep their familiar navigation. Controls overlay the content and
// never change its measured page size.
const quietDisplay=()=>landscapeMode()&&(standaloneMode()||document.body?.dataset?.packagedDisplay==='1');
let quietTimer=0,quietOpened=false,lastSwipe=0;
function quietChrome(open,hold=false){
 if(!quietDisplay())return;
 quietOpened=Boolean(open)||view===APPS;
 document.body.classList.toggle('quiet-controls-open',quietOpened);
 const toggle=$('#quiet-toggle');if(toggle)toggle.setAttribute('aria-expanded',String(quietOpened));
 clearTimeout(quietTimer);
 if(quietOpened&&view!==APPS&&!hold)quietTimer=setTimeout(()=>{
  if(dialog.open||$('input[type=range]:active'))quietChrome(true);
  else quietChrome(false);
 },6500);
}
function quietTurn(step){
 if(!ids?.length)return;
 const i=ids.indexOf(view);
 location.hash=String(i<0?(has(19)?19:ids[0]):ids[(i+step+ids.length)%ids.length]);
}
function quietPageLabel(){
 const p=$('#quiet-page');if(!p)return;
 p.hidden=!quietDisplay()||displayPages.length<=1;
 p.textContent=p.hidden?'':(displayPage+1)+' / '+displayPages.length;
}

const tz='Europe/Bratislava';
const date=(t,opts={hour:'2-digit',minute:'2-digit'})=>new Date(t*1000).toLocaleString('sk-SK',{timeZone:tz,...opts});
const day=t=>date(t,{weekday:'short',day:'numeric',month:'numeric'});
const short=iso=>new Date(iso+'T12:00:00Z').toLocaleDateString('sk-SK',{timeZone:tz,weekday:'short',day:'numeric',month:'numeric'});
const num=(n,dec=1)=>n==null?'—':Number(n).toLocaleString('sk-SK',{maximumFractionDigits:dec});
const deg=n=>num(n)+'°';
const last=(a,n=1)=>a?.[a.length-n];
const fmtSec=s=>Math.floor(s/60)+':'+String(Math.floor(s%60)).padStart(2,'0');

// Only markup built by this tag is trusted. Service and user text is escaped by default.
class Markup{constructor(value){this.value=value}}
const escapeText=v=>v instanceof Markup?v.value:Array.isArray(v)?v.map(escapeText).join(''):
 String(v??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;').replaceAll("'",'&#39;');
function h(parts,...values){return new Markup(parts.reduce((s,p,i)=>s+(i?escapeText(values[i-1]):'')+p,''))}
const paths=[
 'M3 6h12v12H3z M15 10l6-3v10l-6-3',
 'M3 7l9-5 9 5v10l-9 5-9-5z M3 7l9 5 9-5 M12 12v10',
 'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 6v6l4 2',
 'M3 5h18v16H3zM7 3v5m10-5v5M3 11h18M7 15h2m4 0h2',
 'M22 2L2 10l8 3 4 8zM10 13l6-6',
 'M8 3v6m8-6v6M5 9h14v2a7 7 0 0 1-14 0zM12 18v4',
 'M9 18V5l11-2v13M9 18a3 3 0 1 1-6 0 3 3 0 1 1 6 0M20 16a3 3 0 1 1-6 0 3 3 0 1 1 6 0',
 'M3 6h18M6 6l1 15h10l1-15M9 6V3h6v3m-5 4v7m4-7v7',
 'M6 19a4 4 0 0 1 0-8 6 6 0 0 1 11-2 5 5 0 0 1 0 10z',
 'M3 18l6-8 4 4 8-10M15 4h6v6',
 'M3 5h18v16H3zM7 3v5m10-5v5M3 11h18M7 15h10',
 'M3 8h10a3 3 0 1 0-3-3M2 12h17a2 2 0 1 0-2-2M4 16h10a3 3 0 1 1-3 3',
 'M21 12a9 9 0 1 1-9-9M12 12l8-8M17 12a5 5 0 1 1-5-5',
 'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 12l7-7M3 12h4m10 0h4M12 3v4m0 10v4',
 'M3 12a9 9 0 1 0 18 0 9 9 0 1 0-18 0M12 3q-8 9 0 18 8-9 0-18M3 12h18',
 'M3 5h18v14H3zM3 9h18M8 5L5 9m9-4-3 4m9-4-3 4m-7 3 4 2-4 2z',
 'M3 18a10 10 0 1 1 18 0M12 15l5-6M5 13h1m6-7v1m6 6h1',
 'M5 12a7 7 0 1 0 14 0 7 7 0 1 0-14 0M5 12C-9 27 32 6 19 9',
 'M3 21h11M5 21V3h8v18M6 10h6m1 3h2c4 0 0 6 4 6 3 0 1-10 1-10l-4-5',
 'M3 11l9-8 9 8v10h-6v-7H9v7H3z',
 'M5 10a7 7 0 1 1 14 0v5l2 3H3l2-3zM10 21h4',
 'M3 16v-5l3-6h12l3 6v6H3zM3 11h18M6 14h2m8 0h2M5 17v3m14-3v3',
 'M3 9h18v11H3zM3 9L2 5l18-3 1 4zM8 5l3 3m4-4 3 3',
 'M3 5h18v14H3zM10 9l5 3-5 3z',
 'M3 4h18v16H3zM3 17l6-6 5 5 3-3 4 4M16 8h1',
 'M4 4h16v16H4zM8 8h1m3 4h1m3 4h1',
 'M12 2v10M8 5h8M9 10h6l3 9H6zM4 22h16',
 'M3 3h18v18H3zM4 4l16 16M20 4L4 20',
 'M3 5h18v14H3zM10 9l5 3-5 3z',
 'M3 8a14 14 0 0 1 18 0M6 12a9 9 0 0 1 12 0M9 16a4 4 0 0 1 6 0M12 20h.1',
 'M3 4h18v13H9l-5 4v-4H3zM7 9h10M7 13h7',
 'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',
 'M4 6h4m4 0h8M4 12h10m4 0h2M4 18h4m4 0h8M8 4h4v4H8zM14 10h4v4h-4zM8 16h4v4H8z',
 'M12 22S4 14 4 10a8 8 0 1 1 16 0c0 4-8 12-8 12M15 10a3 3 0 1 1-6 0 3 3 0 1 1 6 0',
 'M15 5l-7 7 7 7',
 'M3 4h18v13H3zM12 17v4M8 21h8',
 'M3 5h18v13H3zM9 21h6M10 9l5 3-5 3z',
 'M3 9h18v6H3zM7 9v6m10-6v6M4 7h3m10 0h3M4 17h3m10 0h3',
 'M7 6h10M6 7v10M6 3a3 3 0 1 1 0 6 3 3 0 1 1 0-6M18 3a3 3 0 1 1 0 6 3 3 0 1 1 0-6M6 15a3 3 0 1 1 0 6 3 3 0 1 1 0-6',
 'M3 3h18v18H3zM9 3v18M15 3v18M3 9h18M3 15h18'
];
const colors=['#68baff','#f8a365','#8ad2ff','#ff988d','#63e1dd','#60e9ad','#58d986','#efbf64','#ffd36b','#76ceff','#fca976','#75e7c4','#70b8ff','#62e1e9','#b5a0fc','#bc9fff','#56dbba','#76cdff','#ffaf70','#64e4ca','#ff9386','#79beff','#c4a3ff','#7ce3af','#6ae4dd','#ffc46b','#62e1ac','#f3c27b','#fca976','#62e1dd','#ff9386','#b5a0fc','#ff9386','#63e1dd','#60e9ad'];
const glyph=(i,n=21,color='currentColor')=>h`<svg width="${n}" height="${n}" viewBox="0 0 24 24" fill="none" stroke="${color}" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${paths[i]}"/></svg>`;
const icon=(i,n=21,color='currentColor')=>glyph(i===APPS?31:i===31?36:i===32?37:i===33?38:i===34?39:i,n,color);
const tile=i=>h`<span class="icon" style="color:${colors[i]}">${icon(i)}</span>`;
const has=i=>ids.includes(i)||(i===2&&ids.includes(19));
const panel=body=>h`<div class="panel">${body}</div>`;
const empty=message=>panel(h`<div class="empty-state" role="status">${message||'Údaje zatiaľ nie sú dostupné.'}</div>`);
const head=(name,id)=>h`<div class="head"><h2>${name}</h2>${has(id)?h`<a href="#${id}">Všetko ›</a>`:''}</div>`;
const row=(title,sub,value='',id=null)=>h`<div class="row">${id==null?'':tile(id)}<div class="grow"><strong>${title}</strong><small>${sub}</small></div><div class="right">${value}</div></div>`;
const link=(v,body)=>has(v)?h`<a href="#${v}">${body}</a>`:body;
const noticeLink=(x,body)=>x.target===30&&has(30)&&Number.isInteger(x.comic_source)&&x.comic_source>=0&&x.comic_source<5&&/^[a-f0-9]{20}$/.test(x.comic_id||'')
 ?h`<a href="#30/${x.comic_source}/${x.comic_id}" data-comic-notice="${x.comic_id}">${body}</a>`:link(x.target,body);
const href=(url,body)=>/^https:\/\/[^/]+\/./i.test(url)?h`<a href="${url}" target="_blank" rel="noopener noreferrer">${body}</a>`:body;
const cards=(list,msg)=>list.length?panel(list.map(x=>href(x.link,row(x.title,x.body,h`<span class="rating">${x.tag}</span>`)))):empty(msg);
const stat=(id,label,value,meta,plot='')=>h`<a class="stat" href="#${id}"><div class="label">${icon(id,16,colors[id])}${label}</div><b>${value}</b><small>${meta}</small>${plot}</a>`;
const stats=items=>h`<div class="stats">${items}</div>`;
const action=(name,label)=>h`<button data-action="${name}">${label}</button>`;
const tabs=labels=>h`<div class="tab">${labels.map((v,i)=>h`<button data-tab="${i}" aria-pressed="${i===tab}" class="${i===tab?'on':''}">${v}</button>`)}</div>`;
const image=(id,index=0)=>'/api/portal/'+id+'/image?index='+index+'&lightning='+Number(lightning)+([12,13].includes(id)?'&hd='+Math.min(3,Math.max(1,Math.ceil(window.devicePixelRatio||1)))+'&product='+radarProduct:'');
const media=(id,desc,version='',cls='photo')=>h`<img class="${cls}" src="${image(id)+'&v='+version}" alt="${desc}">`;
const note=txt=>h`<p class="note">${txt}</p>`;
const external=(url,txt)=>h`<a class="btn" href="${url}">${txt}</a>`;

function sky(daylight,rain){
 const top=rain?'#344d68':daylight?'#2d73a9':'#202958',low=rain?'#81919e':daylight?'#f7c58b':'#82679b';
 return h`<svg viewBox="0 0 400 190" preserveAspectRatio="xMidYMid slice" aria-hidden="true">
 <defs>
 <linearGradient id="sky" x2="0" y2="1"><stop stop-color="${top}"/><stop offset="1" stop-color="${low}"/></linearGradient>
 <linearGradient id="shade"><stop stop-color="#102c48"/><stop offset=".62" stop-color="#132f4d" stop-opacity=".22"/><stop offset="1" stop-color="#1b3654" stop-opacity="0"/></linearGradient>
 <linearGradient id="lake" x2="0" y2="1"><stop stop-color="#6297ac"/><stop offset="1" stop-color="#1d3852"/></linearGradient>
 <radialGradient id="glow"><stop stop-color="#ffdc8c" stop-opacity=".85"/><stop offset="1" stop-color="#ffe2b7" stop-opacity="0"/></radialGradient>
 </defs>
 <path fill="url(#sky)" d="M0 0h400v190H0z"/>
 ${rain?'':daylight?h`<circle cx="305" cy="69" r="85" fill="url(#glow)"/><circle cx="305" cy="69" r="29" fill="#ffebae"/>`:
 h`<path fill="#f3edcd" d="M316 41a22 22 0 1 0 14 30q-28 4-14-30"/><path stroke="white" d="M209 38h2m80 9h2m65-16h2m-11 38h1m-83-14h2m-43-35h1"/>`}
 <path d="M211 69q4-7 18-6 9-20 27-9 18-24 35 1 11 0 15 8l33 4zM327 36q5-6 16-6 22-16 32 1l24 5z" fill="#f5f4e3" opacity=".58"/>
 <path d="M120 105l50-22 37 15 23-5 19 4 25-8 16 5 12-2 20 9 45-18 33-4v53H120" fill="#506d89" opacity=".63"/>
 <path d="M100 133L193 101l65 12 38-4 42 5 62-25v58H100" fill="#335974"/>
 <path d="M0 130h400v60H0" fill="url(#lake)"/>
 <path fill="#1e4057" d="M0 126l124-36 88 39 62 8H0M400 102l-43 18-82 10 125 3z"/>
 <path stroke="#d7e4dc" stroke-linecap="round" opacity=".68" d="M262 140h35m-47 4h29m12 0h12m-27 4h24m-40 6h62m-79 7h30m18 4h61m-54 9h18m-131-24h25m134-11h38"/>
 <path fill="#f9edcf" d="M331 117v31h-15zM333 122l9 25h-9z"/><path d="M313 150h32l-6 5h-20z" fill="#213954"/>
 <path d="M400 147l-11-3-32 19-43 9-40 18h126M0 124l106 19 72 35 82 12H0" fill="#163249"/>
 <path d="M238 82q5-3 11 1 3-6 10-6m-43-39q5-1 8 3 2-4 7-5m119 42q4-3 8 1 1-5 6-5" stroke="#243d55" stroke-width="1.8" fill="none"/>
 <path fill="url(#shade)" d="M0 0h400v190H0z"/></svg>`;
}
function weatherIcon(code){
 return h`<svg width="26" height="26" viewBox="0 0 28 28" aria-hidden="true">
 ${code<=2?h`<circle cx="15" cy="12" r="7" fill="#ffcc5e" stroke="#ffdc81" stroke-width="2"/>`:''}
 ${code>0?h`<path d="M6 20a5 5 0 0 1 0-10 7 7 0 0 1 13 1 5 5 0 1 1 1 9" fill="#dbe9f7"/>`:''}
 ${code>=50?h`<path d="M9 22l-1 3m6-3-1 3m6-3-1 3" stroke="#75ceff" stroke-width="2" stroke-linecap="round"/>`:''}</svg>`;
}
function hero(w){
 if(!w)return empty('Čakám na predpoveď počasia.');
 const today=w.days[0];
 return h`<div class="hero">${link(8,h`<div class="sky">${sky(w.is_day,w.wmo>=45)}
 <div class="temp">${deg(w.temp)}</div><div class="cond">${w.label}</div>
 <small>Pocitovo ${deg(w.feels_like)}</small>
 <div class="high">${today?'↑ '+deg(today.t_max)+'　↓ '+deg(today.t_min):''}</div></div>`)}
 ${w.hours.length?link(9,h`<div class="hours">${w.hours.slice(0,6).map(x=>h`<div><small>${String(x.hour).padStart(2,'0')}:00</small>${weatherIcon(x.wmo)}${deg(Math.round(x.temp))}</div>`)}</div>`):''}</div>`;
}
function chart(points,color='#68e3cb',mini=false,opts=null){
 const vals=points.filter(v=>v!=null&&Number.isFinite(v));
 if(!vals.length)return '';
 const high=Math.max(...vals),low=Math.min(...vals),height=mini?34:opts?.height||95,width=mini?105:opts?.width||340;
 const positions=opts?.positions||points.map((_,i)=>i/Math.max(1,points.length-1));
 const yOf=y=>high===low?height/2:height-5-(height-10)*(y-low)/(high-low);
 let start=true;
 const path=points.map((y,i)=>{
  if(y==null||!Number.isFinite(y)){start=true;return ''}
  const op=start||opts?.breaks?.[i]?'M':'L';start=false;
  return op+(width*positions[i]).toFixed(1)+' '+yOf(y).toFixed(1);
 }).join(' ');
 let selected=null;
 if(opts&&chartSelection[opts.key]!=null){
  const fraction=chartSelection[opts.key];
  selected=positions.reduce((best,p,i)=>Math.abs(p-fraction)<Math.abs(positions[best]-fraction)?i:best,0);
 }
 const px=selected==null?null:width*positions[selected],value=selected==null?null:points[selected];
 const graph=h`<svg class="chart ${opts?'interactive-chart':''}" viewBox="0 0 ${width} ${height}" preserveAspectRatio="${opts?.stretch?'none':'xMidYMid meet'}" role="img"
 ${opts?h`data-chart="${opts.key}"`:''} aria-label="Minimum ${num(low)}, maximum ${num(high)}">
 <path d="M0 5H${width}M0 ${height/2}H${width}M0 ${height-5}H${width}" stroke="#3b5068" fill="none"/>
 ${opts?.axis?[high,(high+low)/2,low].map((v,i)=>h`<text x="${width-4}" y="${[13,height/2-3,height-8][i]}" font-size="9" fill="#b5c3d6" text-anchor="end">${num(v,opts.decimals===3?3:v>500?0:1)}</text>`):''}
 <path d="${path}" stroke="${color}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" fill="none"/>
 ${points.length===1&&points[0]!=null?h`<circle cx="0" cy="${yOf(points[0])}" r="3" fill="${color}"/>`:''}
 ${selected!=null?h`<path d="M${px} 0V${height}" stroke="#dceeff" stroke-dasharray="4 3" fill="none"/>
 ${value!=null?h`<circle cx="${px}" cy="${yOf(value)}" r="4" fill="#121e2e" stroke="${color}" stroke-width="2"/>`:''}`:''}</svg>`;
 if(!opts)return graph;
 const fraction=Math.round((chartSelection[opts.key]??1)*1000);
 return h`<div class="chart-block">${graph}<div class="chart-readout" aria-live="polite">
 ${selected==null?h`<span>Ťukni do grafu alebo posuň jazdec</span>`:h`<span>${opts.labels[selected]}</span><b>${value==null?'Bez údajov':num(value,opts.decimals??1)+' '+opts.unit}</b>`}</div>
 <input class="chart-range" type="range" min="0" max="1000" value="${fraction}" data-chart-range="${opts.key}" aria-label="Vybrať čas v grafe"></div>`;
}

function listEvents(items){
 return items.map(x=>row(x.summary,[day(x.start_ts),x.location].filter(Boolean).join(' · '),
  x.all_day?'Celý deň':date(x.start_ts),3));
}
function waste(items){
 return items.map(x=>row(x.name,'Odvoz odpadu',short(x.date),7));
}
function wasteBoard(d){
 const yard=d.yard;
 return h`<section class="waste-board" aria-label="Odvoz odpadu a zberný dvor">
 <div class="waste-box"><div class="waste-heading"><h2>Najbližšie odvozy</h2><small>ZKO · ${d.cycle} dní</small></div>
 ${d.waste.length?h`<div class="waste-items">${d.waste.map((x,i)=>h`<div class="waste-entry ${i===0?'waste-next':''}"><strong>${x.name}</strong><time datetime="${x.date}">${short(x.date)}</time></div>`)}</div>`:h`<p class="note">Žiadne plánované odvozy.</p>`}</div>
 ${yard?h`<div class="waste-box waste-yard"><div class="waste-heading"><h2>Zberný dvor</h2><small>${yard.season} režim</small></div>
 <small>Hamuliakovo · bežné otváracie hodiny</small><strong class="waste-yard-days">${yard.days}</strong><div class="waste-yard-hours"><b>${yard.morning}</b><b>${yard.afternoon}</b></div>
 ${href(yard.source,h`<small>Obec Hamuliakovo · mimoriadne zmeny ↗</small>`)}</div>`:''}</section>`;
}
function warning(d){
 return d.warning?h`<div class="alert">${icon(20,18)}${d.warning.event} · ${d.warning.level}. stupeň ${d.warning.until}</div>`:'';
}
function homeHero(d){
 const w=d.weather,today=w?.days[0],hours=w?.hours.slice(0,6)||[];
 return h`<section class="home-hero" aria-label="Čas a počasie">
 ${link(2,h`<div class="clock-card"><small>Miestny čas</small>
 <b class="live-time" data-clock>${date(d.at)}</b><small>${date(d.at,{weekday:'short',day:'numeric',month:'numeric'})}</small>
 <span class="nameday">Meniny · ${d.nameday}</span></div>`)}
 ${link(8,h`<div class="weather-card"><small>Počasie</small>
 <div class="weather-value">${w?weatherIcon(w.wmo):''}<b>${w?deg(w.temp):'—'}</b></div>
 <strong>${w?.label||'Čakám na dáta'}</strong>
 <small>${today?'↑ '+deg(today.t_max)+'　↓ '+deg(today.t_min):''}</small></div>`)}
 </section>${hours.length?link(9,h`<div class="home-hours">${hours.map(x=>h`<div><small>${String(x.hour).padStart(2,'0')}:00</small>
 ${weatherIcon(x.wmo)}<b>${deg(Math.round(x.temp))}</b></div>`)}</div>`):''}`;
}
function favorites(){
 const picks=(menu.favorites||[]).filter(has);
 return picks.length?h`<section class="favorites" aria-label="Obľúbené aplikácie">
 <div class="head"><h2>Obľúbené</h2><a href="#${APPS}">Všetky ›</a></div>
 <div class="favorite-grid">${picks.map(i=>h`<a href="#${i}">${tile(i)}<strong>${menu.names[i]}</strong></a>`)}</div></section>`:'';
}
function statusChip(f){
 return f?h`<span class="freshness ${f.tone}" role="status"><i></i>${f.text}</span>`:'';
}
function priorityCards(d){
 const items=d.priorities||[];
 return items.length?h`<section class="priorities" aria-label="Práve dôležité">${items.map(x=>link(x.target,h`<div class="priority ${x.tone}">${tile(x.target)}
 <div class="grow"><strong>${x.title}</strong><small>${x.detail}</small></div><b>›</b></div>`))}</section>`:'';
}
function home(d){
 const speed=last(d.samples),trip=d.routes?.[0];
 const quick=[];
 if(has(21)&&trip)quick.push(stat(21,'Bratislava',trip.tag,trip.live?'S premávkou':'Odhad'));
 if(has(16))quick.push(stat(16,'Internet',d.net?.online===false?'Výpadok':speed?.[1]!=null?num(speed[1]):'—',d.net?.online===false?'Bez spojenia':'Mb/s'));
 if(has(11)&&d.air)quick.push(stat(11,'Ovzdušie',d.air.aqi,d.air.label));
 const agenda=[];
 if(d.events?.length)agenda.push(link(3,listEvents(d.events.slice(0,2))));
 if(d.waste?.length)agenda.push(link(7,waste(d.waste.slice(0,1))));
 if(d.tonight?.[0]?.length)agenda.push(link(23,row('Na večer',d.tonight[0][0].title,d.tonight[0][0].tag,23)));
 const alarm=d.notices?.filter(x=>x.unread).length||0;
 return h`${homeHero(d)}${priorityCards(d)}${!d.priorities?.length?warning(d):''}${favorites()}
 <div class="columns home-columns"><div>
 ${quick.length?h`${head('Aktuálne')}${stats(quick)}`:''}
 ${d.plan?h`${head('Najbližší odchod',21)}${link(21,panel(row(d.plan.city,'Príchod o '+d.plan.arrival,h`<b class="mint val">${d.plan.leave}</b>`,21)))}`:''}
 ${d.printer?.online?h`${head('3D tlač',1)}${link(1,panel(h`${row(d.printer.model,d.printer.filename,num(d.printer.progress,0)+' %',1)}<progress value="${d.printer.progress}" max="100"></progress>`))}`:''}
 </div><div>
 ${agenda.length?h`${head('Na programe',3)}${panel(agenda)}`:''}
 ${alarm?link(20,panel(row('Neprečítané oznamy','Otvoriť schránku',h`<b>${alarm} ›</b>`,20))):''}
 ${d.album?.current?h`${head('Fotorámik',24)}${link(24,h`<img class="photo" src="${image(24,d.album.current)}" alt="Aktuálna fotka">`)}`:''}
 </div></div>`;
}
function displayHome(d){
 const w=d.weather,today=w?.days?.[0],hours=w?.hours?.slice(0,6)||[];
 const trip=d.routes?.[0],speed=last(d.samples);
 const quick=[];
 if(has(21)&&trip)quick.push(stat(21,'Bratislava',trip.tag,trip.live?'Premávka':'Odhad'));
 if(has(16))quick.push(stat(16,'Internet',d.net?.online===false?'Výpadok':speed?.[1]!=null?num(speed[1]):'—','Mb/s'));
 if(has(11)&&d.air)quick.push(stat(11,'Ovzdušie',d.air.aqi,d.air.label));
 const urgent=(d.priorities||[]).slice(0,1);
 return h`<section class="display-home">
 <div class="display-main">
  ${link(2,h`<section class="display-clock"><div class="display-day"><small>${date(d.at,{weekday:'long',day:'numeric',month:'long'})}</small><small>Meniny · ${d.nameday}</small></div><b data-clock>${date(d.at)}</b></section>`)}
  ${link(8,h`<section class="display-weather"><div class="display-weather-now">${w?weatherIcon(w.wmo):''}<b>${w?deg(w.temp):'—'}</b></div><div><strong>${w?.label||'Čakám na dáta'}</strong><small>${today?'↑ '+deg(today.t_max)+'　↓ '+deg(today.t_min):''}</small><small>${w?('Vietor '+num(w.wind_kmh,0)+' km/h'):''}</small></div></section>`)}
  ${hours.length?link(9,h`<div class="home-hours">${hours.map(x=>h`<div><small>${String(x.hour).padStart(2,'0')}:00</small>${weatherIcon(x.wmo)}<b>${deg(Math.round(x.temp))}</b></div>`)}</div>`):''}
 </div>
 <div class="display-side">
  ${urgent.length?priorityCards({...d,priorities:urgent}):warning(d)}
  ${quick.length?stats(quick):''}
  ${favorites()}
 </div></section>`;
}
function quietHome(d){
 const w=d.weather,today=w?.days?.[0],hours=w?.hours?.slice(0,6)||[];
 const trip=d.routes?.[0],speed=last(d.samples),urgent=(d.priorities||[])[0];
 const readings=[];
 if(has(21)&&trip)readings.push(link(21,h`<div class="quiet-reading"><small>Bratislava · ${trip.live?'premávka':'odhad'}</small><b>${trip.tag}</b></div>`));
 if(has(16)&&(speed?.[1]!=null||d.net?.online===false))readings.push(link(16,h`<div class="quiet-reading"><small>Internet</small><b>${d.net?.online===false?'Výpadok':num(speed[1])+' Mb/s'}</b></div>`));
 if(has(11)&&d.air)readings.push(link(11,h`<div class="quiet-reading"><small>Ovzdušie · ${d.air.label}</small><b>${d.air.aqi}</b></div>`));
 const weather=link(8,h`<section class="quiet-weather"><div class="quiet-weather-temp">${w?weatherIcon(w.wmo):''}<b>${w?deg(w.temp):'—'}</b></div>
 <div><strong>${w?.label||'Čakám na počasie'}</strong><small>${today?'↑ '+deg(today.t_max)+'　↓ '+deg(today.t_min):''}</small><small>${w?'Vietor '+num(w.wind_kmh,0)+' km/h':''}</small></div></section>`);
 return h`<section class="quiet-home display-home">
  <div class="quiet-main">
   <div class="quiet-location">${menu.place}</div>
   ${link(2,h`<div class="quiet-clock"><b data-clock>${date(Date.now()/1000)}</b><span>${date(d.at,{weekday:'long',day:'numeric',month:'long'})}</span><small>Meniny · ${d.nameday}</small></div>`)}
  </div>
  <div class="quiet-conditions">${weather}
    ${readings.length?h`<div class="quiet-readings">${readings}</div>`:''}
    ${urgent?link(urgent.target,h`<div class="quiet-alert ${urgent.tone}"><span>${icon(urgent.target,20)}</span><div><strong>${urgent.title}</strong><small>${urgent.detail}</small></div></div>`):warning(d)}
  </div>
  ${hours.length?link(9,h`<div class="quiet-hourly">${hours.map(x=>h`<div><small>${String(x.hour).padStart(2,'0')}:00</small>${weatherIcon(x.wmo)}<b>${deg(Math.round(x.temp))}</b></div>`)}</div>`):h`<div class="quiet-hourly quiet-no-hours"><small>Hodinová predpoveď zatiaľ nie je dostupná.</small></div>`}
 </section>`;
}
function quietClock(d){
 return h`<section class="quiet-clock-screen">
 <small class="quiet-location">${menu.place}</small><b data-clock>${date(Date.now()/1000)}</b>
 <span>${date(d.at,{weekday:'long',day:'numeric',month:'long'})}</span>
 <div class="quiet-clock-facts"><span>Meniny · <b>${d.nameday}</b></span>
 ${d.moon?h`<span>Mesiac · ${d.moon[1]} · <b>${d.moon[0]} %</b></span>`:''}
 ${d.weather?h`<span>Slnko · <b>${d.weather.sunrise} – ${d.weather.sunset}</b></span>`:''}</div>
 ${warning(d)}</section>`;
}
function quietWeatherBoard(d){
 const w=d.weather;if(!w)return empty('Čakám na predpoveď počasia.');
 const days=w.days||[],today=days[0],latests=w.updated_at&&d.at-w.updated_at>3600;
 return h`<section class="quiet-weather-board">
 <div class="quiet-current-weather"><div>${weatherIcon(w.wmo)}<b>${deg(w.temp)}</b></div><strong>${w.label}</strong><small>Pocitovo ${deg(w.feels_like)}${today?' · ↑ '+deg(today.t_max)+' ↓ '+deg(today.t_min):''}</small>${latests?note('Údaje z '+date(w.updated_at)):""}</div>
 <div class="quiet-weather-facts"><div><small>Vietor · ${w.wind}</small><b>${num(w.wind_kmh,0)} km/h</b></div><div><small>Vlhkosť</small><b>${num(w.humidity,0)} %</b></div><div><small>Tlak</small><b>${w.pressure} hPa</b></div><div><small>Slnko</small><b>${w.sunrise} – ${w.sunset}</b></div>${warning(d)}</div>
 ${days.length?link(10,h`<div class="quiet-days">${days.map(x=>h`<div><small>${short(x.date_str)}</small>${weatherIcon(x.wmo)}<b>${deg(x.t_min)} / ${deg(x.t_max)}</b></div>`)}</div>`):''}
 </section>`;
}
function grid(group){
 return h`<div class="grid">${group.map(i=>h`<a class="app" href="#${i}">${tile(i)}<strong>${menu.names[i]}</strong></a>`)}</div>`;
}
function apps(){
 if(landscapeMode()){
  const picks=(menu.favorites||[]).filter(has);
  const pages=quietDisplay()&&picks.length?[['Obľúbené',picks],...menu.pages]:menu.pages;
  const page=pages[tab]||pages[0];
  return h`<section class="display-apps">${tabs(pages.map(p=>p[0]))}${page?grid(page[1]):empty('V menu nie sú aplikácie.')}</section>`;
 }
 return h`${favorites()}${menu.pages.map(([name,group])=>h`${head(name)}${grid(group)}`)}
 ${displayMode()?'':h`${head('Raspberry Pi')}<div class="actions">${external('/#ovladanie','Ovládať displej')}</div>`}`;
}
function airHistory(a){
 const hours=tab===1?168:24, end=a.history_end, start=end-hours*3600;
 const lookup=new Map((a.history||[]).map(p=>[p[0],p]));
 if(!end||!lookup.size)return h`${head('História ovzdušia')}${tabs(['24 hodín','7 dní'])}
 ${empty('História zatiaľ nie je dostupná.')}`;
 const points=Array.from({length:hours+1},(_,i)=>lookup.get(start+i*3600));
 const metrics=[['EAQI','index',1,'#68e3cb'],['PM2,5','µg/m³',2,'#76ceff'],['PM10','µg/m³',3,'#ffd36b']];
 const axis=Array.from({length:5},(_,i)=>date(start+(end-start)*i/4,
     hours===24?{hour:'2-digit',minute:'2-digit'}:{day:'numeric',month:'numeric'}));
 return h`${head('História ovzdušia')}${tabs(['24 hodín','7 dní'])}
 ${metrics.map(([title,unit,k,color])=>{
  const vals=points.map(p=>p?.[k]??null), valid=vals.filter(v=>v!=null);
  return panel(h`${row(title,unit,valid.length?'max '+num(Math.max(...valid)):'—')}
  ${valid.length?chart(vals,color,false,{key:"air",labels:points.map((_,i)=>date(start+i*3600,{day:"numeric",month:"numeric",hour:"2-digit",minute:"2-digit"})),unit}):note('Údaje nedostupné')}
  <div class="history-axis">${axis.map(t=>h`<small>${t}</small>`)}</div>`);
 })}
 ${note('CAMS / Open-Meteo · hodinové modelové údaje'+(a.stale?' · neaktuálne':'')+'. Nie miestne merania.')}`;
}
function forecast(d){
 const w=d.weather;
 if(view===2)return h`${panel(h`<div class="big" data-clock>${date(d.at)}</div>${row('Meniny',d.nameday,'',3)}
 ${row('Mesiac',d.moon[1],d.moon[0]+' %',14)}${w?row('Slnko','Východ a západ',w.sunrise+' – '+w.sunset,8):''}`)}${warning(d)}`;
 if(view===11){
  const a=d.air;
  if(!a)return empty();
  return h`${panel(h`<small>Európsky index kvality ovzdušia</small><div class="big">${a.aqi} · ${a.label}</div>
  ${row('Jemné častice','PM2,5',num(a.pm25)+' µg/m³')}
  ${row('Prach','PM10',num(a.pm10)+' µg/m³')}
  ${row('Ozón','O₃',num(a.o3)+' µg/m³')}
  ${row('Oxid dusičitý','NO₂',num(a.no2)+' µg/m³')}
  ${row('UV index','',num(a.uv))}
  ${row('Peľ',['','Jelša','Breza','Trávy','Palina'][a.pollen_kind],num(a.pollen_max)+' zŕn/m³')}`)}${airHistory(a)}`;
 }
 if(!w)return empty();
 const hourly=w.hours.map(x=>row(String(x.hour).padStart(2,'0')+':00 · '+x.label,'Zrážky '+x.rain_prob+' % · '+num(x.rain_mm)+' mm',deg(x.temp),9));
 const days=w.days.map(x=>row(short(x.date_str),x.label+' · '+x.rain_prob+' %',deg(x.t_min)+' až '+deg(x.t_max),10));
 if(view===9){
  const labels=w.hours.map(x=>String(x.hour).padStart(2,'0')+':00');
  return hourly.length?h`${panel(h`<h2>Teplota</h2>${chart(w.hours.map(x=>x.temp),colors[8],false,{key:'weather',labels,unit:'°C'})}
  <h2>Zrážky</h2>${chart(w.hours.map(x=>x.rain_prob),colors[9],false,{key:'weather',labels,unit:'%',decimals:0})}`)}${head('Po hodinách')}${panel(hourly)}`:empty();
 }
 if(view===10)return days.length?panel(days):empty();
 return h`<div class="columns"><div>${hero(w)}${warning(d)}
 ${head('Aktuálne')}
 ${panel([row('Vietor',w.wind,num(w.wind_kmh)+' km/h',11),row('Vlhkosť','',num(w.humidity)+' %'),row('Tlak','',w.pressure+' hPa'),row('Slnko','Východ a západ',w.sunrise+' – '+w.sunset)])}
 ${note('Aktualizované '+day(w.updated_at)+' o '+date(w.updated_at))}
 </div><div>${head('Predpoveď',10)}${days.length?panel(days):empty()}
 ${head('Ďalšie prehľady')}${grid([9,11,13,12,14,17].filter(has))}</div></div>`;
}
function traffic(d){
 const p=d.plan, diff=d.routes[1].minutes-d.routes[2].minutes;
 return h`${p?panel(h`<small>Cieľ · ${p.city} · príchod o ${p.arrival}</small>
 <div class="big">${p.leave}</div><small>Cesta ${p.duration} · rezerva ${p.buffer} min</small>`):''}
 ${head('Z Hamuliakova')}
 ${panel(d.routes.map(r=>href(r.link,row(r.city,h`${r.via?h`Cez ${r.via}<br>`:''}${r.body.split('  •  ').slice(r.via?1:0).join(' · ')}`,h`<b class="val">${r.tag}</b><small>Mapa ›</small>`,21))))}
 ${note(diff?'Do Rovinky je '+(diff>0?'cez Šamorín a R7':'cez Kalinkovo a Dunajskú Lužnú')+' o '+Math.abs(diff)+' min rýchlejšie.':'Obe trasy do Rovinky trvajú rovnako dlho.')}
 <div class="actions">${action('refresh','Obnoviť dopravu')}${external('/#nastavenia','Nastaviť príchod')}</div>
 ${head('Stav ciest · SSC')}${cards(d.roads,d.roadsAt?'Žiadne hlásenia v okolí.':'Čakám na hlásenia z ciest.')}
 ${note('Živá premávka TomTom · odhady OSRM © OpenStreetMap contributors')}`;
}
function internet(d){
 if(!d.internet)return empty('Meranie internetu je vypnuté.');
 const s=d.net,x=last(d.samples),values=d.samples.filter(x=>d.at-x[0]<[1,6,24,168,720][tab]*3600);
 return h`${stats([stat(16,'Sťahovanie',num(x?.[1]),'Mb/s'),stat(16,'Odosielanie',num(x?.[2]),'Mb/s')])}
 ${tabs(['1 h','6 h','24 h','7 dní','30 dní'])}
 ${values.length?panel([1,2].map((k,i)=>{
 const v=values.map(x=>x[k]),valid=v.filter(y=>y!=null);
 if(!valid.length)return '';
 return h`<div class="between"><strong>${i?'Odosielanie':'Sťahovanie'}</strong><small>${num(Math.min(...valid))} – ${num(Math.max(...valid))} Mb/s</small></div>
 ${chart(v,i?colors[21]:colors[16],false,{key:"net",labels:values.map(x=>day(x[0])+" "+date(x[0])),unit:"Mb/s",positions:values.map(x=>(x[0]-values[0][0])/Math.max(1,last(values)[0]-values[0][0]))})}<div class="between note"><time>${date(values[0][0])} · ${day(values[0][0])}</time><time>${date(last(values)[0])} · ${day(last(values)[0])}</time></div>`;
 })):empty('Za toto obdobie zatiaľ nie sú merania.')}
 ${head('Kvalita pripojenia')}
 ${panel([row('Odozva','Ping',num(s.ping)+' ms'),row('Kolísanie','Jitter',num(s.jitter)+' ms'),row('Strata paketov','',num(s.loss)+' %'),row('Dostupnosť','Za posledných 24 hodín',num(s.uptime,2)+' %'),row('Výpadky','',s.outages??'—')])}
 <div class="actions">${d.measuring?note('Prebieha meranie…'):action('measure','Zmerať teraz')}</div>`;
}

function marketDetail(d){
 const m=d.marketHistory?.[marketFocus],q=(d.markets||[]).find(x=>x.id===marketFocus)||m;
 const decimals=m?.decimals||2, color=({brent:colors[16],gold:"#ffce73",petrol:"#63e1dd",diesel:"#68baff"})[marketFocus];
 if(!q||!m)return h`<button data-market-back>‹ Palivá</button>${empty('História sa načítava…')}`;
 const cutoff=(Math.floor(d.at/86400)-marketDays)*86400000;
 const pts=m.points.filter(p=>Date.parse(p[0]+'T00:00:00Z')>=cutoff);
 const key='market-'+marketFocus, stamps=pts.map(p=>Date.parse(p[0]+'T00:00:00Z'));
 const positions=stamps.map(t=>(t-stamps[0])/Math.max(1,stamps[stamps.length-1]-stamps[0]));
 const selected=pts.length?(chartSelection[key]==null?pts.length-1:positions.reduce((best,p,i)=>Math.abs(p-chartSelection[key])<Math.abs(positions[best]-chartSelection[key])?i:best,0)):null;
 const value=selected==null?null:pts[selected][1];
 const plotWidth=Math.max(240,window.innerWidth-48),plotHeight=Math.max(100,window.innerHeight-210);
 return h`<section class="market-detail-stage"><div class="market-chart-head"><button data-market-back aria-label="Späť na palivá">‹ Palivá</button><div class="grow"><h2>${q.name}</h2><small>${m.label}</small></div>
 <div class="right"><strong>${num(value,decimals)} ${q.unit}</strong><small>${selected==null?'—':short(pts[selected][0])}</small></div></div>
 <div class="tab market-ranges">${[30,90,365].map(n=>h`<button data-market-range="${n}" aria-pressed="${marketDays===n}" class="${marketDays===n?'on':''}">${n===365?'1 rok':n+' dní'}</button>`)}</div>
 ${pts.length?panel(h`${chart(pts.map(p=>p[1]),color,false,{key,labels:pts.map(p=>p[0]),unit:q.unit,decimals,positions,width:plotWidth,height:plotHeight,stretch:true,axis:true,breaks:stamps.map((t,i)=>i>0&&t-stamps[i-1]>(m.gap_days||7)*86400000)})}
 <div class="between note"><time>${pts[0][0]}</time><span>${pts.length} údajov</span><time>${pts[pts.length-1][0]}</time></div>`):empty(m.status==='Načítavam…'?m.status:'V tomto období zatiaľ nie sú údaje.')}
 ${note(h`${href(m.source_url,m.source)} · ${m.status} · Orientačné ceny`)}</section>`;
}
function fuel(d){
 if(marketFocus&&(!standaloneMode()||['petrol','diesel'].includes(marketFocus)))return marketDetail(d);
 const fuels=['petrol','diesel'].map((id,i)=>{
  const m=d.marketHistory?.[id],latest=d.fuel[d.fuel.length-1];
  return {id,name:i===0?'Benzín 95':'Nafta',unit:'€/l',value:latest?.[i+1],decimals:3,source:'Týždenný priemer',stamp:latest?short(latest[0]):'',status:m?.status||'Načítavam…',stale:m?.stale};
 });
 const quotes=[...fuels,...(standaloneMode()?[]:(d.markets||[]))];
 const marketCards=h`<div class="market-summary stats">
 ${quotes.map(q=>h`<button class="stat market-mini" data-market-focus="${q.id}" aria-label="Graf: ${q.name}"><span class="label">${q.name} ›</span><b>${num(q.value,q.decimals||2)} <small>${q.unit}</small></b><small>${q.source} · ${q.stamp||q.status}${q.stale?' · Staršie údaje':''}</small></button>`)}
 </div>`;
 if(!d.fuel.length)return h`${marketCards}${empty('Ceny palív zatiaľ nie sú dostupné.')}`;
 const rows=d.fuel.slice(tab?-52:-12),last=rows[rows.length-1],prev=rows[rows.length-2];
 return h`${marketCards}${tabs(['12 týždňov','52 týždňov'])}
 ${[1,2].map(i=>panel(h`<h2>${i===1?'Benzín 95':'Nafta'}</h2>
 ${chart(rows.map(x=>x[i]),colors[i===1?18:21],false,{key:"fuel",labels:rows.map(x=>short(x[0])),unit:"€/l",decimals:3})}
 ${row('50 litrov',prev?'Týždenná zmena '+num((last[i]-prev[i])*100,2)+' centov/l':'',num(last[i]*50,2)+' €')}`))}
 ${note('Slovenský priemer · '+short(last[0])+' · Oil Bulletin / fuel-prices.eu')}`;
}
function flightPhoto(p){
 if(!p||standaloneMode())return '';
 const f=p.photo;
 if(!p.photo_key)return note('Foto lietadla nie je dostupná.');
 if(!f)return note('Klikni na lietadlo, aby sa načítala fotografia.');
 if(f.status==='pending')return note('Hľadám fotografiu lietadla…');
 if(f.status!=='ok')return note('Fotografia momentálne nie je dostupná.');
 if(!/^[a-f0-9]{20}$/.test(f.id))return '';
 return h`<div class="flight-photo" style="margin-top:8px">
 ${href(f.source,h`<img src="/api/flight-photo/${f.id}" alt="${f.label}" loading="lazy" style="width:100%;max-height:230px;object-fit:contain;display:block;border-radius:8px;background:#0b1522">`)}
 <div class="between"><strong>${f.label}</strong><small>Wikimedia Commons</small></div>
 <small>${f.artist} · ${href(f.licence_url,f.licence)} · ${href(f.source,'Zdroj ↗')}</small></div>`;
}
function flights(d){
 const planes=d.planes;
 const focus=planes.find(x=>(x.icao||x.call)===selectedFlight)||planes[0];
 const point=p=>[160+(p.lon-d.center[1])*111.320*Math.cos(d.center[0]*Math.PI/180)*130/d.range,142-(p.lat-d.center[0])*111.132*130/d.range];
 const inScope=p=>{const [x,y]=point(p);return (x-160)**2+(y-142)**2<=130**2};
 const leg=(p,start,end,dashed)=>{
  if(!start.every(Number.isFinite)||!end.every(Number.isFinite))return '';
  const [x,y]=start,dx=end[0]-x,dy=end[1]-y,length2=dx*dx+dy*dy;
  if(length2<0.01)return '';
  const b=(x-160)*dx+(y-142)*dy,c=(x-160)**2+(y-142)**2-130**2,disc=b*b-length2*c;
  if(disc<0)return '';
  const a=Math.max(0,(-b-Math.sqrt(disc))/length2),t=Math.min(1,(-b+Math.sqrt(disc))/length2);
  if(a>=t)return '';
  const col=focus===p?'#ffcd76':'#72cbff',opacity=focus===p?0.9:0.45;
  return h`<line x1="${x+dx*a}" y1="${y+dy*a}" x2="${x+dx*t}" y2="${y+dy*t}" stroke="${col}" stroke-opacity="${opacity}" stroke-width="${focus===p?2:1}" stroke-dasharray="${dashed?'5 5':'none'}" stroke-linecap="round" data-track-leg="${dashed?'prediction':'observed'}"/>`;
 };
 const trail=p=>{
  if(p.on_ground||!inScope(p))return '';
  const points=(Array.isArray(p.observed)?p.observed:[]).filter(pair=>Array.isArray(pair)&&pair.length===2&&pair.every(Number.isFinite)).map(pair=>point({lat:pair[0],lon:pair[1]}));
  const history=points.slice(1).map((end,i)=>leg(p,points[i],end,false));
  const start=point(p),offset=p.predicted;
  const future=Array.isArray(offset)&&offset.length===2&&offset.every(Number.isFinite)?leg(p,start,[start[0]+offset[0]*130/d.range,start[1]-offset[1]*130/d.range],true):'';
  return [history,future];
 };
 const ordered=planes.filter(p=>p!==focus).concat(focus?[focus]:[]);
 const scope=h`<svg viewBox="0 0 320 286" class="chart" aria-label="Lety v okolí, stopa 5 minút a predpoklad 2 minúty">
 <defs><clipPath id="flight-scope-clip"><circle cx="160" cy="142" r="130"/></clipPath></defs>
 <circle cx="160" cy="142" r="130" fill="#0c1a2a"/>
 <g stroke="#315371" fill="none">${[43,87,130].map(r=>h`<circle cx="160" cy="142" r="${r}"/>`)}
 <path d="M30 142h260M160 12v260M68 50l184 184M68 234L252 50"/></g>
 <circle cx="160" cy="142" r="4" fill="#6ce8cf"/>
 <g fill="#a2c2d7" font-size="10" text-anchor="middle"><text x="160" y="10">N</text><text x="160" y="284">S</text><text x="22" y="145">W</text><text x="298" y="145">E</text></g>
 <g clip-path="url(#flight-scope-clip)" pointer-events="none">${ordered.map(trail)}</g>
 <g clip-path="url(#flight-scope-clip)">${planes.map((p,i)=>{
 const [x,y]=point(p);
 if(!inScope(p))return '';
 return h`<g data-flight="${i}" style="cursor:pointer" transform="translate(${x} ${y})" fill="${focus===p?'#ffcd76':'#72cbff'}"><circle r="13" fill="transparent"/>
 ${!p.on_ground&&Number.isFinite(p.heading)?h`<g transform="rotate(${p.heading})" data-flight-heading="${p.heading}" stroke-linejoin="round"><path stroke="#09121e" stroke-width="1" d="M0-12L1.8-5 1.8-2 8 3 8 5 1.7 3 1.1 6 3.5 7 3.5 8 0 7 -3.5 8 -3.5 7 -1.1 6 -1.7 3 -8 5 -8 3 -1.8-2 -1.8-5Z"/><path fill="#f3f6fb" d="M0-11.5L1.3-5.5 -1.3-5.5Z"/></g>`:h`<circle r="${p.on_ground?3:5}" stroke="#09121e" stroke-width="1"/>`}
 <text text-anchor="middle" font-size="9" y="21">${p.call}</text></g>`;
 })}</g></svg>`;
 return h`${panel(h`<div class="between"><strong>${'Lietadlá · '+planes.length}</strong><small>Okruh ${d.range} km</small></div>${scope}
 <div class="between"><small><span style="color:#ffcd76">━</span> Stopa 5 min</small><small><span style="color:#ffcd76">- - -</span> Predpoklad 2 min</small></div>
 ${focus?row(focus.call||focus.aircraft_type,focus.route?focus.route.origin+' → '+focus.route.dest+' · '+(focus.route.via_airport?'medzipristátie, trasa nejasná':focus.route.airline):[focus.aircraft_type,focus.registration].filter(Boolean).join(' · '),h`<strong>${num(focus.dist_km)} km</strong><small>${focus.heading_source==='true_heading'?'Smer':'Kurz'} ${Number.isFinite(focus.heading)?String(focus.heading).padStart(3,'0')+'°':'—'}</small>`,4):note('V okruhu zatiaľ nie sú žiadne lety.')}
 ${focus&&selectedFlight===(focus.icao||focus.call)?flightPhoto(focus):''}`)}
 ${d.age!=null?note('Aktualizácia pred '+d.age+' s · trasy: ADSBDB'):note('Čakám na údaje ADS-B.')}
 ${planes.length?panel(planes.map((p,i)=>h`<button class="row" data-flight="${i}"><div class="grow"><b>${p.call} · ${p.aircraft_type}</b><small>${num(p.alt_m)} m · ${num(p.speed_kmh)} km/h</small></div><b>${num(p.dist_km)} km</b></button>`)):''}`;
}

function radarFrames(d){return (radarProduct==='precip'?d?.rainFrames:d?.frames)||[]}
function radarSwitch(){
 // RPi feature: standalone mobile has no hourly-accumulation worker.
 return standaloneMode()?'':h`<button data-action="radar-product" class="radar-product" aria-pressed="${radarProduct==='precip'}" title="Prepnúť radarový produkt SHMÚ">${radarProduct==='precip'?'↔ Odrazivosť':'↔ Úhrn 1h'}</button>`
}
function radar(d){
 const frames=radarFrames(d), precip=radarProduct==='precip', label=precip?'Úhrn zrážok za 1h':'Odrazivosť';
 if(!frames.length)return h`${empty(label+' · Radarové snímky SHMÚ zatiaľ nie sú dostupné.')}${radarSwitch()}${grid([13,12,14].filter(i=>has(i)&&i!==view))}`;
 if(!playing&&radarStamp!=null)radarIndex=frames.reduce((best,t,i)=>Math.abs(t-radarStamp)<Math.abs(frames[best]-radarStamp)?i:best,0);
 radarIndex%=frames.length;
 const stamp=frames[radarIndex],stale=d.at-frames[0]>1200||(precip&&d.rainFreshness?.tone==='warning');
 return h`<div class="radar-stage"><img id="map" class="map" src="${image(view,radarIndex)}&v=${stamp}" alt="${label} SHMÚ">
 <div class="radar-caption"><div><b>${label}</b><small>${date(stamp)} · ${day(stamp)} · ${stale?'Neaktuálne':playing?'Prehrávanie':'Pozastavené'}</small></div>${radarSwitch()}</div></div>
 <div class="radar-controls"><button data-action="play" aria-pressed="${playing}" class="${playing?'primary':''}">${playing?'Ⅱ Pauza':'▶ Prehrať'}</button>
 <input type="range" id="radar-range" min="0" max="${frames.length-1}" value="${frames.length-1-radarIndex}" aria-label="Posunúť radarovú snímku" ${frames.length===1?'disabled':''}>
 <button data-action="lightning" aria-pressed="${lightning}" class="${lightning?'primary':''}">ϟ Blesky</button></div>
 <div class="radar-timeline">${frames.map((stamp,i)=>h`<button data-index="${i}" aria-pressed="${i===radarIndex}" class="${i===radarIndex?'on':''}">${date(stamp)}</button>`).reverse()}</div>
 ${note(stale?'Najnovšia snímka nie je aktuálna.':precip?'Kumulovaný úhrn zrážok · mm za poslednú hodinu · SHMÚ':'Odrazivosť a blesky · SHMÚ')}
 ${grid([13,12,14].filter(i=>has(i)&&i!==view))}`;
}

function camera(d){
 const p=d.printer;
 const recordings=has(28)&&view===1?link(28,panel(row('Timelapse',d.timelapse?.status||'Záznamy 3D tlače','›',28))):'';
 const state={idle:'Pripravená',printing:'Tlačí',complete:'Hotovo',paused:'Pozastavená',preparing:'Príprava',error:'Chyba'};
 const warn=d.freshness?.tone!=='good'?statusChip(d.freshness):'';
 return h`${d.camera?h`<div class="camera-stage ${cameraFull?'camera-full':''}" ${cameraFull?h`role="button" tabindex="0" aria-label="Ťuknutím ukončíš celú obrazovku"`:''}>${media(view,menu.names[view],d.at)}${cameraFull?warn?h`<div class="camera-warning">${warn}</div>`:'':h`<div class="camera-controls">${warn}${d.cameraSize?h`<small>${d.cameraSize.join(' × ')}</small>`:''}<button data-action="camera-full" aria-pressed="false">⛶ Celá plocha</button></div>`}</div>`:empty('Čakám na aktuálnu snímku z kamery…')}
 ${p?h`${head(p.model)}${p.online?panel(h`${row(state[p.state]||p.state,p.filename,num(p.progress)+' %',1)}
 <progress value="${p.progress}" max="100"></progress>
 ${row('Zostáva','',num(Math.ceil(p.time_left_s/60))+' min')}
 ${row('Vrstva','',p.layer+' / '+p.total_layers)}${row('Dýza / podložka','',deg(p.nozzle_temp)+' / '+deg(p.bed_temp))}`):empty('Tlačiareň je offline.')}`:''}${recordings}`;
}
function spotify(d){
 const s=d.music;
 if(!s.active)return empty(s.configured?'Čakám na aktívny prehrávač Spotify.':(standaloneMode()?'Pripoj Spotify v nastaveniach aplikácie.':'Najprv pripoj Spotify na Pi.'));
 return panel(h`${s.cover?media(6,'Obal albumu',s.track,'cover'):''}<h2>${s.track}</h2><small>${s.artist} · ${s.album}</small>
 <progress max="${s.duration_ms||1}" value="${s.progress_ms}"></progress>
 <div class="between"><small>${fmtSec(s.progress_ms/1000)}</small><small>${fmtSec(s.duration_ms/1000)}</small></div>
 <div class="actions">${action('prev','‹ Späť')}${action(s.playing?'pause':'play',s.playing?'Pauza':'Prehrať')}${action('next','Ďalej ›')}</div>
 ${s.volume>=0?h`<label>Hlasitosť · ${s.volume} %<input id="volume" type="range" min="0" max="100" step="5" value="${s.volume}"></label>`:''}
 ${row('Náhodné poradie',s.device,action('shuffle',s.shuffle?'Vypnúť':'Zapnúť'))}`);
}
function photos(d){
 const a=d.album;
 if(!a.ids.includes(photo))photo=a.current||a.ids[0];
 return h`${photo?h`<img class="photo" src="${image(24,photo)}" alt="Vybraná fotka">
 <div class="gallery">${a.ids.map(i=>h`<button data-photo="${i}"><img loading="lazy" src="/api/photos/${i}" alt="Fotka ${i}"></button>`)}</div>`:empty('Album je prázdny. V správe fotiek môžeš pridať zábery z mobilu.')}
 <div class="actions">${external('/#fotky','Pridať a spravovať fotky')}</div>`;
}
function gameArt(g,cls='game-cover'){
 return g.cover?h`<img class="${cls}" loading="lazy" src="${image(25,g.id)}" alt="Obal ${g.title}">`:h`<span class="${cls} game-placeholder">${icon(25,34,colors[25])}</span>`;
}
function shopNews(d){
 const s=d.ihrysko||{items:[],at:0,status:'Načítavam novinky…',source:'https://www.ihrysko.sk/novinky'}, stale=s.status==='Zdroj nedostupný', partial=s.status==='Iba prvá strana';
 const source='https://www.ihrysko.sk/novinky';
 return h`<section class="bgg-chart-header bgg-best"><div><small>iHRYsko · Novinky</small><h2>Nové hry skladom</h2><p>Novinky podľa ponuky obchodu</p></div><div class="bgg-chart-meta"><strong>${s.at?'Overené '+day(s.at)+' '+date(s.at):s.status}</strong>${href(source,h`<span class="bgg-source-link">Všetky novinky ↗</span>`)}</div></section>
 ${stale&&s.at?panel(h`<small>Zdroj nedostupný. Zobrazené sú posledné overené ceny a dostupnosť.</small>`):partial?note('Ďalšia strana katalógu nedostupná, zobrazená je prvá.'):''}
 ${s.items.length?h`<div class="game-list shop-list">${s.items.map(x=>href(x.url,h`<div class="game-row shop-row"><div class="game-art-wrap">${x.cover?h`<img class="game-cover" loading="lazy" src="/api/portal/25/ihrysko-cover?id=${x.id}" alt="Obal ${x.title}">`:h`<span class="game-cover game-placeholder">${icon(25,34,colors[25])}</span>`}</div><span class="grow"><strong>${x.title}</strong><small>${[x.players?x.players+' hráči':'',x.duration,x.age].filter(Boolean).join(' · ')}</small><span class="shop-price">${x.price}</span><small class="mint">${stale?'Pri poslednej kontrole: ':''}${x.stock}</small></span><span class="game-arrow" aria-hidden="true">›</span></div>`))}</div>`:empty(s.status!=='OK'&&!partial?s.status:'Medzi skontrolovanými novinkami nie je položka skladom.')}
 ${note('Cena a dostupnosť z verejného katalógu iHRYsko. Overenie každé 3 hodiny. Stlač hru pre detail obchodu.')}`;
}
function games(d){
 const b=d.bgg, list=d.boardgames[tab]||[],g=list.find(x=>x.id===bggFocus);
 const source=tab?'https://boardgamegeek.com/trends/bestsellers':'https://boardgamegeek.com/hotness';
 if(g){
  const stats=[['Hodnotenie',g.rating?num(g.rating,1)+'/10':'—'],['Náročnosť',g.weight?num(g.weight,2)+'/5':'—'],['Hráči',g.players||'—'],['Čas',g.duration||'—']];
  return h`<div class="game-detail"><button data-action="bgg-back">‹ Rebríček</button>
   <div class="game-hero">${gameArt(g,'game-detail-art')}<div class="grow"><small>#${list.indexOf(g)+1} · ${tab?'Bestsellers':'Hotness'}</small><h2>${g.title}</h2><small>${[g.year,g.age?g.age+'+':'',g.rank?'BGG #'+g.rank:''].filter(Boolean).join(' · ')}</small></div></div>
   <div class="game-metrics">${stats.map(([label,value])=>h`<div><small>${label}</small><b>${value}</b></div>`)}</div>
   ${g.detailed?panel(h`<h2>O hre</h2><p class="game-description">${g.description||'Popis nie je dostupný.'}</p>
   ${g.categories?.length?h`<h3>Kategórie</h3><div class="game-tags">${g.categories.map(x=>h`<span>${x}</span>`)}</div>`:''}
   ${g.mechanisms?.length?h`<h3>Mechaniky</h3><div class="game-tags">${g.mechanisms.map(x=>h`<span>${x}</span>`)}</div>`:''}`):empty(g.local_title?'Importovaný názov. Presnú hru vyhľadaj na BGG.':b.configured?b.status==='OK'?'Načítavam detail…':b.status:'Základný údaj z importu. Kompletné informácie sú na BGG.')}
   <div class="actions">${href(b.demo?source:g.link||'https://boardgamegeek.com/thing/'+g.id,h`<span class="btn primary">${b.demo?'Oficiálny rebríček BGG':g.local_title?'Vyhľadať na BoardGameGeek':'Otvoriť v BoardGameGeek'}</span>`)}</div></div>`;
 }
 const stamp=tab?b.best_at:b.hot_at, snapshot=tab||b.hot_manual;
 const heading=tab?'Bestsellers':'The Hotness';
 const provenance=b.demo?'Ukážkové údaje':snapshot?(stamp?'Uložený rebríček · '+day(stamp)+' '+date(stamp):'Bez uloženého rebríčka'):stamp?'BGG XML · '+day(stamp)+' '+date(stamp):'Bez dát';
 const sourceLink=href(source,h`<span class="bgg-source-link">Živý rebríček na BGG ↗</span>`);
 return h`${tabs(['Hotness','Bestsellers'])}<section class="bgg-chart-header ${tab?'bgg-best':''}"><div><small>BoardGameGeek · Trends</small><h2>${heading}</h2><p>${tab?'Týždenný rebríček podľa BGG':'Hry podľa aktuálnej aktivity na BGG'}</p></div><div class="bgg-chart-meta"><strong>${provenance}</strong>${sourceLink}</div></section>
 ${list.length?h`<div class="game-list">${list.map((x,i)=>h`<button data-game="${x.id}" class="game-row"><div class="game-art-wrap">${gameArt(x)}<span class="game-rank">#${i+1}</span></div>
 <span class="grow"><strong>${x.title}</strong><small>${[x.year,x.players?x.players+' hráči':'',x.duration].filter(Boolean).join(' · ')||'Podrobnosti na BGG'}</small>${x.rating?h`<span class="game-rating">★ ${num(x.rating,1)} <small>BGG</small></span>`:''}${x.description?h`<span class="game-snippet">${x.description}</span>`:''}</span><span class="game-arrow" aria-hidden="true">›</span></button>`)}</div>`:panel(h`<div class="bgg-unavailable"><h3>Automatický rebríček nie je dostupný</h3><p>${tab?'BGG Bestsellers nemá dokumentované API.':b.configured?b.status:'BGG Hotness vyžaduje schválený API token.'}</p>${href(source,h`<span class="btn primary">Otvoriť aktuálny rebríček na BGG ↗</span>`)}</div>`)}
 ${!b.demo&&!b.configured&&!tab?note(h`Pre automatický Hotness ${href('https://boardgamegeek.com/applications',h`<span class="mint">požiadaj BGG o token</span>`)}, potom ho vlož do nastavení.`):''}
 ${!b.demo&&snapshot&&list.length?note('Uložené údaje sa neaktualizujú automaticky a nemusia zodpovedať dnešnému poradiu.'):''}
 ${!b.demo&&b.configured&&b.status!=='OK'&&!tab?note(b.status):''}
 ${!b.demo&&!displayMode()&&!standaloneMode()?h`<div class="actions bgg-archive-action">${action('bgg-import','Voliteľne uložiť snímku')}</div>`:''}`;
}

function bggClipboard(raw){
 if(!raw||raw.length>1000000)return '';
 const template=document.createElement('template');template.innerHTML=raw;
 const games=new Map();
 for(const a of template.content.querySelectorAll('a[href]')){
  let u;try{u=new URL(a.getAttribute('href'),'https://boardgamegeek.com')}catch{continue}
  const m=u.pathname.match(/^\/(boardgame|boardgameexpansion|thing)\/([1-9][0-9]{0,8})(?:\/[^/?#]+)?\/?$/);
  if(u.protocol!=='https:'||!['boardgamegeek.com','www.boardgamegeek.com'].includes(u.host)||u.username||u.password||!m)continue;
  const title=(a.textContent||'').trim().replace(/\s+/g,' ').replace(/\|/g,'').slice(0,160);
  if(!games.has(m[2])&&games.size<50)games.set(m[2],{path:u.pathname,title});
  else if(games.has(m[2])&&!games.get(m[2]).title&&title)games.get(m[2]).title=title;
 }
 return [...games.values()].map(g=>'https://boardgamegeek.com'+g.path+(g.title?' | '+g.title:'')).join('\n');
}

// Read only the saved HTML part. No archive bytes, scripts, cookies, user
// profile information, or linked images are sent to Pi or rendered.
const BGG_ARCHIVE_MAX=8*1024*1024;
function bggSourceTab(value){
 let u;try{u=new URL(value)}catch{return -1}
 if(u.protocol!=='https:'||!['boardgamegeek.com','www.boardgamegeek.com'].includes(u.host)||u.username||u.password)return -1;
 const path=u.pathname.replace(/\/$/,'');
 return path==='/hotness'?0:path==='/trends/bestsellers'?1:-1;
}
function bggMimeHeaders(block){
 const fields=Object.create(null);
 for(const line of block.replace(/\n[ \t]+/g,' ').split('\n')){
  const colon=line.indexOf(':');if(colon<1)continue;
  const name=line.slice(0,colon).trim().toLowerCase();
  if(Object.prototype.hasOwnProperty.call(fields,name))throw Error('Súbor obsahuje nejednoznačné MIME hlavičky.');
  fields[name]=line.slice(colon+1).trim();
 }
 return fields;
}
function bggArchive(raw,target){
 if(typeof raw!=='string'||raw.length>BGG_ARCHIVE_MAX)throw Error('Súbor MHT je príliš veľký (max. 8 MB).');
 const normalized=raw.replace(/\r\n/g,'\n');
 const end=normalized.indexOf('\n\n');
 if(end<0||end>16384)throw Error('Neplatný súbor MHT.');
 const headers=bggMimeHeaders(normalized.slice(0,end));
 const source=bggSourceTab(headers['snapshot-content-location']);
 if(source===-1)throw Error('Uložená stránka nie je rebríček BGG Hotness ani Bestsellers.');
 if(source!==target)throw Error('Tento súbor patrí do rebríčka '+(source?'Bestsellers.':'Hotness.'));
 const mt=headers['content-type']||'', boundaryMatch=mt.match(/(?:^|;)[ \t]*boundary[ \t]*=[ \t]*(?:"([^"\r\n]+)"|([^;\s]+))/i);
 const boundary=boundaryMatch&&(boundaryMatch[1]||boundaryMatch[2]);
 if(!/^multipart\/related\b/i.test(mt)||!boundary||boundary.length>150||!/^[ -~]+$/.test(boundary))throw Error('Neplatná MIME hranica MHT.');
 const marker='\n--'+boundary;
 let html=null, cursor=end;
 while(cursor<normalized.length){
  const at=normalized.indexOf(marker,cursor);
  if(at<0)break;
  const partStart=at+marker.length;
  if(normalized.slice(partStart,partStart+2)==='--')break;
  if(normalized[partStart]!=='\n'){cursor=partStart;continue}
  const headEnd=normalized.indexOf('\n\n',partStart+1);
  if(headEnd<0||headEnd-partStart>16384)throw Error('Neplatná časť MHT.');
  const part=bggMimeHeaders(normalized.slice(partStart+1,headEnd));
  const next=normalized.indexOf(marker,headEnd+2);
  if(next<0)throw Error('MHT je neúplný.');
  if(/^text\/html\b/i.test(part['content-type']||'')&&bggSourceTab(part['content-location'])===source){
   if(html!==null)throw Error('MHT obsahuje viac stránok rebríčka.');
   let payload=normalized.slice(headEnd+2,next);
   if(payload.length>2*1024*1024)throw Error('HTML časť je príliš veľká.');
   const encoding=(part['content-transfer-encoding']||'8bit').toLowerCase();
   if(encoding==='quoted-printable'||encoding==='base64'){
    let bytes;
    try{
     if(encoding==='base64')bytes=atob(payload.replace(/\s/g,''));
     else bytes=payload.replace(/=\n/g,'').replace(/=([0-9a-f]{2})/gi,(_,hex)=>String.fromCharCode(parseInt(hex,16)));
     if([...bytes].some(c=>c.charCodeAt(0)>255))throw Error('MIME');
     payload=new TextDecoder('utf-8',{fatal:true}).decode(Uint8Array.from(bytes,c=>c.charCodeAt(0)));
    }catch{throw Error('HTML časť MHT má neplatné kódovanie.')}
   }else if(!['binary','8bit','7bit'].includes(encoding))throw Error('Nepodporované kódovanie MHT.');
   if(payload.length>1000000)throw Error('HTML časť je príliš veľká.');
   html=payload;
  }
  cursor=next;
 }
 if(html===null)throw Error('V súbore chýba uložená HTML stránka rebríčka.');
 // A template stays inert. Do not mount any imported nodes, images, forms or scripts.
 const template=document.createElement('template');template.innerHTML=html;
 const lists=template.content.querySelectorAll('ol.numbered-game-list');
 if(lists.length!==1)throw Error('V uloženej stránke chýba jednoznačný rebríček.');
 const items=Array.from(lists[0].children).filter(el=>el.matches('li.numbered-game-list__item'));
 if(!items.length||items.length>(target?25:50))throw Error('Uložený rebríček nemá platný počet hier.');
 const seen=new Set(),rows=[];
 for(let i=0;i<items.length;i++){
  const position=items[i].querySelector('.numbered-game-list__position');
  const rank=position?.textContent.match(/^\s*Position\s+(\d+)\b/i);
  const links=items[i].querySelectorAll('h3 a.stretched-link[href]');
  if(!rank||Number(rank[1])!==i+1||links.length!==1)throw Error('Rebríček neobsahuje súvislé poradie hier.');
  let u;try{u=new URL(links[0].getAttribute('href'),'https://boardgamegeek.com')}catch{throw Error('Neplatný odkaz hry.')}
  const m=u.pathname.match(/^\/(boardgame|boardgameexpansion)\/([1-9][0-9]{0,8})(?:\/[^/?#]+)?\/?$/);
  const title=(links[0].textContent||'').trim().replace(/\s+/g,' ').replace(/\|/g,'').slice(0,160);
  if(u.protocol!=='https:'||!['boardgamegeek.com','www.boardgamegeek.com'].includes(u.host)||u.username||u.password||!m||!title||seen.has(m[2]))throw Error('Rebríček obsahuje neplatnú alebo duplicitnú hru.');
  seen.add(m[2]);rows.push(m[2]+' | '+title);
 }
 return rows.join('\n');
}
async function bggFileText(file){
 if(!file||file.size>BGG_ARCHIVE_MAX)throw Error('Vyber uloženú stránku MHT (max. 8 MB).');
 if(typeof file.text==='function')return file.text();
 return new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(reader.result);reader.onerror=()=>reject(Error('Súbor sa nepodarilo načítať.'));reader.readAsText(file,'utf-8')});
}
function bggImport(){
 if(displayMode()||standaloneMode())return;
 const target=tab, title=target?'Bestsellers':'Hotness';
 const source=target?'https://boardgamegeek.com/trends/bestsellers':'https://boardgamegeek.com/hotness';
 $('article').innerHTML=h`<h2>Vložiť ${title}</h2><p>Otvor ${href(source,'oficiálny rebríček BGG')}. Ulož stránku do telefónu ako MHT/MHTML a vyber súbor, alebo skopíruj zoznam.</p>
 <div class="panel"><label for="bgg-file">Uložená webstránka (.mht, .mhtml)</label><input id="bgg-file" type="file" style="width:100%;margin-top:8px"><small>Čítam iba poradie hier v prehliadači; súbor sa neposiela na Pi.</small><p id="bgg-file-status" aria-live="polite"></p></div>
 <details id="bgg-manual" open><summary>Ručné vloženie</summary><form id="bgg-import-form"><label>Formát<select id="bgg-format"><option value="links">Odkazy / ID hier</option><option value="titles">Iba názvy – každý na nový riadok</option></select></label>
 <label>Rebríček<textarea id="bgg-text" rows="6" maxlength="16000" required placeholder="Vlož skopírované hry" style="width:100%;font:inherit;background:#101b2a;color:inherit;border:1px solid #42546a;border-radius:10px;padding:8px"></textarea></label>
 <button class="primary" type="submit">Skontrolovať zoznam</button></form></details>
 <button id="bgg-save" class="primary" hidden>Uložiť rebríček</button><div id="bgg-preview" aria-live="polite"></div>`.value;
 const input=$('#bgg-text'),format=$('#bgg-format'),preview=$('#bgg-preview'),save=$('#bgg-save');
 let prepared=null,serial=0;
 function invalidate(){prepared=null;serial++;preview.replaceChildren();save.hidden=true}
 input.addEventListener('input',invalidate);format.addEventListener('change',invalidate);
 input.addEventListener('paste',e=>{
  const parsed=bggClipboard(e.clipboardData?.getData('text/html'));
  if(!parsed)return;
  e.preventDefault();input.value=parsed;format.value='links';invalidate();
 });
 async function previewImport(){
  invalidate();const seq=serial;
  try{
   const result=await api('portal/25',{action:'import_preview',tab:target,text:input.value,titles:format.value==='titles'});
   if(seq!==serial||!dialog.open)return;
   prepared=result.text;
   preview.innerHTML=h`<p>Skontroluj poradie (${result.games.length} hier). Iba názvy budú mať odkaz na vyhľadanie v BGG.</p><ol>${result.games.map(g=>h`<li>${g.title}</li>`)}</ol>`.value;
   save.hidden=false;
  }catch(e){if(seq===serial)preview.textContent=e.message}
 }
 $('#bgg-import-form').onsubmit=e=>{e.preventDefault();previewImport()};
 const chooser=$('#bgg-file'),fileStatus=$('#bgg-file-status');
 chooser.onchange=async()=>{
  const selected=chooser.files?.[0];if(!selected)return;
  invalidate();const seq=serial;
  fileStatus.textContent='Načítavam uloženú stránku…';
  try{
   const extracted=bggArchive(await bggFileText(selected),target);
   if(seq!==serial||!dialog.open)return;
   input.value=extracted;format.value='links';$('#bgg-manual').open=false;
   fileStatus.textContent='Načítané hry: '+extracted.split('\n').length+'. Skontroluj poradie.';
   await previewImport();
  }catch(e){if(seq===serial&&dialog.open)fileStatus.textContent=e.message}
  finally{chooser.value=''}
 };
 save.onclick=async()=>{
  if(!prepared)return;
  save.disabled=true;
  try{await api('portal/25',{action:'import',tab:target,text:prepared});dialog.close();bggFocus=null;await refresh();message(title+' uložený.');}
  catch(e){preview.textContent=e.message;save.disabled=false}
 };
 dialog.showModal();
}

const chessGlyph={p:'♟',n:'♞',b:'♝',r:'♜',q:'♛',k:'♚'};
const chessPiece={p:'pešiak',n:'jazdec',b:'strelec',r:'veža',q:'dáma',k:'kráľ'};
const chessSquare=i=>'abcdefgh'[i%8]+String(Math.floor(i/8)+1);
function chess(d){
 const p=d.chess;
 if(!p?.available)return empty(p?.message||'Načítavam Lichess…');
 const ordered=Array.from({length:64},(_,i)=>p.white?(7-Math.floor(i/8))*8+i%8:Math.floor(i/8)*8+7-i%8);
 const cell=(i,k)=>{
  const piece=p.board[i],white=piece&&piece===piece.toUpperCase();
  const classes=[(Math.floor(k/8)+k%8)%2?'dark':'light',p.last.includes(i)?'last':'',p.hint.includes(i)?'hint':'',p.selected===i?'selected':'',p.wrong===i?'wrong':''].join(' ');
  return h`<button class="chess-square ${classes}" data-chess="square" data-value="${i}" aria-label="${chessSquare(i)}${piece?' '+(white?'biely ':'čierny ')+chessPiece[piece.toLowerCase()]:''}" aria-pressed="${p.selected===i}" ${p.done||chessBusy?'disabled':''}>
  ${piece?h`<span class="chess-piece ${white?'white':'black'}">${chessGlyph[piece.toLowerCase()]}</span>`:''}
  ${p.destinations.includes(i)?h`<i class="${piece?'capture':'destination'}"></i>`:''}
  ${k%8===0?h`<small class="rank-label">${chessSquare(i)[1]}</small>`:''}
  ${k>=56?h`<small class="file-label">${chessSquare(i)[0]}</small>`:''}</button>`;
 };
 return h`<div class="chess-layout"><div><div class="chess-board" aria-label="Šachovnica">${ordered.map(cell)}</div>
 <div class="between"><small>${p.demo?'Ukážková úloha':'Lichess · '+day(p.at)+' '+date(p.at)}</small>
 ${p.demo?'':href('https://lichess.org/training/'+p.id,h`<span class="mint">Lichess ›</span>`)}</div></div>
 <div class="chess-controls"><div class="panel"><div class="between"><h2>Úloha dňa</h2><span class="rating">${p.rating}</span></div>
 <h3 class="chess-turn">${p.done?p.revealed?'Riešenie zobrazené':'Vyriešené!':p.white?'Biely na ťahu':'Čierny na ťahu'}</h3>
 <progress value="${p.played}" max="${p.total}"></progress><small>${p.played}/${p.total} · Chyby ${p.mistakes} · Nápovedy ${p.hints}</small>
 <p class="chess-message ${p.wrong!=null?'wrong-text':''}" role="status">${p.message}</p>
 ${p.promotions.length?h`<div class="chess-promote">${p.promotions.map(x=>h`<button data-chess="promote" data-value="${x}" aria-label="Premeniť na ${chessPiece[x]}">${chessGlyph[x]}</button>`)}</div>`:p.done?'':h`<div class="actions"><button data-chess="hint" ${chessBusy?'disabled':''}>Nápoveda</button><button data-chess="reveal" ${chessBusy?'disabled':''}>Ukáž ťah</button></div>`}
 <div class="actions"><button data-chess="reset" ${chessBusy?'disabled':''}>Skús znova</button></div>
 ${p.error?note(p.error):note(standaloneMode()?'Riešenie sa ukladá lokálne.':'Riešenie sa synchronizuje s displejom Pi.')}</div></div></div>`;
}
async function chessAction(kind,value){
 if(chessBusy||!data?.chess?.available)return;
 const p=data.chess,focus=document.activeElement?.dataset?.value;
 chessBusy=true;content.setAttribute('aria-busy','true');
 try{
  await api('portal/26',{action:'chess',kind,value:kind==='square'?+value:value,id:p.id,revision:p.revision});
 }catch(e){message(e.message)}
 finally{chessBusy=false;content.removeAttribute('aria-busy');if(view===26){await refresh();if(focus!=null)content.querySelector('[data-chess="square"][data-value="'+focus+'"]')?.focus({preventScroll:true})}}
}

function sokoban(d){
 const p=d.sokoban;
 if(!p)return empty('Načítavam Sokoban…');
 const cells=Array.from({length:49},(_,i)=>{
  const wall=p.walls.includes(i),goal=p.goals.includes(i),box=p.boxes.includes(i),player=p.player===i;
  const label=wall?'Stena':player?'Skladník':box?(goal?'Debna na cieli':'Debna'):goal?'Cieľ':'Podlaha';
  return h`<button class="soko-cell ${wall?'wall':''} ${goal?'goal':''}" data-soko="cell" data-value="${i}" aria-label="${label}, riadok ${Math.floor(i/7)+1}, stĺpec ${i%7+1}" ${wall||p.done?'disabled':''}>
  ${goal?h`<span class="soko-goal"></span>`:''}${box?h`<span class="soko-crate ${goal?'placed':''}">${goal?'✓':''}</span>`:''}${player?h`<span class="soko-player">●</span>`:''}</button>`;
 });
 const btn=(label,kind,value='',disabled=false)=>h`<button data-soko="${kind}" data-value="${value}" ${disabled?'disabled':''}>${label}</button>`;
 return h`<div class="soko-layout"><div><div class="soko-board" aria-label="Skladisko">${cells}</div><div class="between"><small>Offline · ${short(p.id)}</small><span class="rating">${p.difficulty}</span></div></div>
 <div class="panel soko-panel"><div class="between"><h2>Úloha dňa</h2><span class="rating">${p.placed}/${p.total}</span></div>
 <div class="soko-score"><b>${p.moves}</b> ťahov</div><small>Minimum: ${p.optimal} · Rekord: ${p.best??'—'}</small>
 <progress value="${p.placed}" max="${p.total}"></progress><p class="chess-message" role="status">${p.message}</p>
 <div class="soko-controls">${btn('Späť','undo','',!p.undo)}${btn('↑','move','u',p.done)}${btn('Znova','reset')}${btn('←','move','l',p.done)}${btn('↓','move','d',p.done)}${btn('→','move','r',p.done)}</div>
 <p class="soko-record">Séria: <b>${p.streak}</b> dní · Vyriešené: <b>${p.solved}</b></p>
 ${note(p.storage_error?'Úložisko nedostupné: záznam sa nemusí uložiť.':(standaloneMode()?'Ťukni na voľné pole, presuň debnu šípkami. Hra sa ukladá lokálne.':'Ťukni na voľné pole, presuň debnu šípkami. Hra sa synchronizuje s displejom Pi.'))}</div></div>`;
}
async function sokoAction(kind,value){
 if(sokoBusy||view!==27||!data?.sokoban)return;
 const p=data.sokoban,focus=document.activeElement?.dataset;
 sokoBusy=true;
 try{await api('portal/27',{action:'sokoban',kind,value:kind==='cell'?+value:value,id:p.id,revision:p.revision})}
 catch(e){message(e.message)}
 finally{sokoBusy=false;if(view===27){await refresh();if(focus?.soko)content.querySelector('[data-soko="'+focus.soko+'"][data-value="'+focus.value+'"]')?.focus({preventScroll:true})}}
}

function parking(d){
 const p=d.parking;
 if(!p)return empty('Načítavam Parkovisko…');
 const byCell=new Map(p.cars.flatMap(car=>car.cells.map(cell=>[cell,car])));
 const cells=Array.from({length:36},(_,i)=>{
  const car=byCell.get(i),target=p.targets.includes(i),label=car?(car.target?'Červené auto':'Auto '+(car.id+1)):target?'Voľný cieľ':'Prázdne políčko';
  return h`<button class="park-cell ${target?'target':''}" style="grid-area:${Math.floor(i/6)+1}/${i%6+1}" data-park="cell" data-value="${i}" aria-label="${label}, riadok ${Math.floor(i/6)+1}, stĺpec ${i%6+1}" ${p.done?'disabled':''}>${target?'●':''}</button>`;
 });
 const cars=p.cars.map(car=>{
  const first=car.cells[0],last=car.cells[car.cells.length-1];
  return h`<span aria-hidden="true" class="park-car ${car.horizontal?'horizontal':'vertical'} ${car.id===p.selected?'selected':''}" style="grid-area:${Math.floor(first/6)+1}/${first%6+1}/${Math.floor(last/6)+2}/${last%6+2};--car:${car.color}"></span>`;
 });
 const btn=(label,kind,disabled=false)=>h`<button data-park="${kind}" ${disabled?'disabled':''}>${label}</button>`;
 return h`<div class="park-layout"><div><div class="park-board" aria-label="Parkovisko, 6 krát 6 políčok">${cells}${cars}<span class="park-exit" aria-label="Východ">›</span></div><div class="between"><small>Offline · ${short(p.id)}</small><span class="rating">${p.difficulty}</span></div></div>
 <div class="panel park-panel"><div class="between"><h2>Parkovisko</h2><span class="rating">6×6</span></div><div class="park-score"><b>${p.moves}</b> ťahov</div><small>Minimum: ${p.optimal} · Rekord: ${p.best??'—'}</small>
 <p class="chess-message" role="status">${p.message}</p><p class="park-help">Vyber auto, potom zelený cieľ. Červené auto musí doprava.</p>
 <div class="park-controls">${btn('‹ Späť','undo',!p.undo)}${btn('Znova','reset')}</div><p class="park-record">Séria: <b>${p.streak}</b> dní · Vyriešené: <b>${p.solved}</b></p>
 ${p.storage_error?note('Úložisko nedostupné: záznam sa nemusí uložiť.'):''}</div></div>`;
}
async function parkAction(kind,value){
 if(parkBusy||view!==32||!data?.parking)return;
 const p=data.parking;
 parkBusy=true;
 try{await api('portal/32',{action:'parking',kind,value:kind==='cell'?+value:value,id:p.id,revision:p.revision})}
 catch(e){message(e.message)}
 finally{parkBusy=false;if(view===32)await refresh()}
}

function hashi(d){
 const p=d.hashi;
 if(!p)return empty('Načítavam Hashi…');
 const pos=i=>[7+86*(i%p.size)/(p.size-1),7+86*Math.floor(i/p.size)/(p.size-1)];
 const lines=p.bridges.map(b=>{
  const [x,y]=pos(b.a),[u,v]=pos(b.b),offsets=b.count===2?[-1.1,1.1]:[0];
  return offsets.map(o=>h`<line x1="${x+(x===u?o:0)}" y1="${y+(y===v?o:0)}" x2="${u+(x===u?o:0)}" y2="${v+(y===v?o:0)}"/>`);
 });
 return h`<div class="hashi-layout"><div><div class="hashi-board" aria-label="Ostrovy a mosty">
 <svg viewBox="0 0 100 100" aria-hidden="true"><g class="hashi-dots">${Array.from({length:p.size*p.size},(_,i)=>{const [x,y]=pos(i);return h`<circle cx="${x}" cy="${y}" r=".35"/>`})}</g><g class="hashi-lines">${lines}</g></svg>
 ${p.islands.map(i=>{const [x,y]=pos(i.cell),full=i.target===i.current;return h`<button class="hashi-island ${full?'full':''} ${p.selected===i.cell?'selected':''}" style="left:${x}%;top:${y}%" data-hashi="island" data-value="${i.cell}" aria-label="Ostrov, riadok ${Math.floor(i.cell/p.size)+1}, stĺpec ${i.cell%p.size+1}: ${i.current} z ${i.target} mostov" aria-pressed="${p.selected===i.cell}" ${p.done?'disabled':''}>${i.target}</button>`})}</div>
 <div class="between hashi-board-meta"><small>Offline · ${short(p.id)}</small><span class="rating">${p.difficulty}</span></div></div>
 <div class="panel hashi-panel"><h2>Úloha dňa</h2><div class="hashi-score"><b>${p.bridge_count}</b> mostov</div>
 <small>Ostrovy ${p.placed}/${p.total} · Ťahy: ${p.moves}</small><progress value="${p.placed}" max="${p.total}"></progress>
 <p class="hashi-message" role="status">${p.message}</p><small class="hashi-rule">Číslo = počet mostov. Spoj všetky ostrovy; mosty sa nesmú krížiť.</small>
 <div class="hashi-controls"><button data-hashi="undo" ${p.undo?'':'disabled'}>‹ Späť</button><button data-hashi="reset">Znova</button></div>
 <small>Rekord: ${p.best??'—'} · Séria: ${p.streak} dní · Vyriešené: ${p.solved}</small>
 ${p.storage_error?note('Úložisko nedostupné.'):''}</div></div>`;
}
async function hashiAction(kind,value){
 if(hashiBusy||view!==33||!data?.hashi)return;
 const p=data.hashi,focus=document.activeElement?.dataset;
 hashiBusy=true;
 try{await api('portal/33',{action:'hashi',kind,value:kind==='island'?+value:value,id:p.id,revision:p.revision})}
 catch(e){message(e.message)}
 finally{hashiBusy=false;if(view===33){await refresh();if(focus?.hashi==='island')content.querySelector('[data-hashi="island"][data-value="'+focus.value+'"]')?.focus({preventScroll:true})}}
}

function nonogram(d){
 const p=d.nonogram;
 if(!p)return empty('Načítavam Nonogram…');
 const rows=p.rows.map((r,i)=>h`<div class="nono-row-clue ${p.row_done[i]?'matched':''}" style="grid-area:${i+2}/1">${r.join(' ')}</div>`);
 const cols=p.cols.map((r,i)=>h`<div class="nono-col-clue ${p.col_done[i]?'matched':''}" style="grid-area:1/${i+2}">${r.map(n=>h`<span>${n}</span>`)}</div>`);
 const cells=p.cells.map((v,i)=>h`<button class="nono-cell ${v===1?'filled':v===2?'cross':''}" style="grid-area:${Math.floor(i/5)+2}/${i%5+2}" data-nono="cell" data-value="${i}" aria-label="Riadok ${Math.floor(i/5)+1}, stĺpec ${i%5+1}: ${v===1?'vyfarbené':v===2?'označené X':'prázdne'}" ${p.done?'disabled':''}>${v===2?'×':''}</button>`);
 const btn=(label,kind,value='',disabled=false,selected=false)=>h`<button data-nono="${kind}" data-value="${value}" class="${selected?'selected':''}" ${kind==='mode'?h`aria-pressed="${selected}"`:''} ${disabled?'disabled':''}>${label}</button>`;
 return h`<div class="nono-layout"><div><div class="nono-board" aria-label="Nonogram, 5 krát 5 políčok"><div class="nono-corner">5×5</div>${rows}${cols}${cells}</div><div class="between"><small>Offline · ${short(p.id)}</small><span class="rating">Jedno riešenie</span></div></div>
 <div class="panel nono-panel"><h2>Úloha dňa</h2><div class="nono-score"><b>${p.filled}/${p.total}</b> políčok</div>
 <small>Ťahy: ${p.moves} · Rekord: ${p.best??'—'}</small><p class="chess-message" role="status">${p.message}</p>
 <small>Čísla sú dĺžky skupín. Medzi skupinami je aspoň jedno prázdne políčko.</small>
 <div class="nono-controls">${btn('■ Vyfarbi','mode',1,p.done,p.mode===1)}${btn('× Označ','mode',2,p.done,p.mode===2)}${btn('‹ Späť','undo','',!p.undo)}${btn('Znova','reset')}</div>
 <small>Séria: ${p.streak} dní · Vyriešené: ${p.solved}</small>
 ${p.storage_error?note('Úložisko nedostupné.'):''}</div></div>`;
}
async function nonoAction(kind,value){
 if(nonoBusy||view!==34||!data?.nonogram)return;
 const p=data.nonogram,focus=document.activeElement?.dataset;
 nonoBusy=true;
 try{await api('portal/34',{action:'nonogram',kind,value:kind==='cell'||kind==='mode'?+value:value,id:p.id,revision:p.revision})}
 catch(e){message(e.message)}
 finally{nonoBusy=false;if(view===34){await refresh();if(focus?.nono)content.querySelector('[data-nono="'+focus.nono+'"][data-value="'+focus.value+'"]')?.focus({preventScroll:true})}}
}

const tlLabels={recording:'Nahrávanie',pending:'Čaká na spracovanie',encoding:'Spracúvam',done:'Hotovo',error:'Nedokončené'};
const tlLength=j=>j.state==='done'?fmtSec(j.duration_s??(j.frames/12)):'—';
const tlLayers=j=>j.layer_frames?' · '+j.layer_frames+' vrstiev': '';
const tlResolution=j=>j.width&&j.height?j.width+' × '+j.height+(Math.max(j.width,j.height)<1920||Math.min(j.width,j.height)<1080?' · Zdroj pod Full HD':''):'';
const tlMedia=(id,kind,download=false)=>'/api/timelapse/'+id+'/'+kind+(download?'?download=1':'');
function timelapse(d){
 const p=d.timelapse;
 if(!p)return empty('Načítavam časozber…');
 const active=p.jobs.find(j=>j.id===p.active);
 return h`<div class="panel tl-summary"><div class="between"><div><h2>Automatický časozber</h2><small>Len počas tlače · podľa vrstvy, záloha 30 s</small></div><button data-tl-toggle="${p.enabled?'off':'on'}" class="${p.enabled?'primary':''}" ${!p.available?'disabled':''}>${p.enabled?'Vypnúť':'Zapnúť'}</button></div>
 <p class="tl-status" role="status">${p.status}</p>${active?h`<div class="between"><b>${active.name}</b><small> ${active.frames} snímok · ${active.capture_mode==='layer'?'Vrstva '+(active.last_layer??'—')+(active.total_layers?'/'+active.total_layers:''):active.capture_mode==='final'?'Záverečný záber':'Časový režim'} · ${tlResolution(active)}</small></div>`:''}
 <progress max="${p.limit}" value="${p.used}"></progress><small>${num(p.used/1048576,0)} / ${num(p.limit/1048576,0)} MB · ${p.jobs.length}/30 záznamov</small>
 ${note('Snímky pri zmene vrstvy, ak ju tlačiareň hlási; pri rýchlych vrstvách môže kamera niektoré preskočiť. Výsledok približne 15–30 s (pri krátkej tlači menej), posledný záber 2 s. Natívne rozlíšenie bez zväčšovania. Pre Xiaomi C100 sa skúsi 2K režim; nižší zdroj uprav v Nastaveniach → API kľúče (HD URL). Záznamy zostávajú v zariadení. Pri plnom úložisku sa nahrávanie zastaví.')}</div>
 ${p.jobs.length?h`<div class="tl-list">${p.jobs.map(j=>h`<div class="panel tl-card">
 <div class="tl-preview">${j.frames?h`<img loading="lazy" src="${tlMedia(j.id,'poster')}" alt="Posledná snímka výtlačku">`:h`<span>▶</span>`}${j.state==='done'?h`<button data-tl-watch="${j.id}" aria-label="Prehrať ${j.name}">▶</button>`:''}</div>
 <div><h3>${j.name}</h3><small>${day(j.start)} ${date(j.start)} · ${j.frames} snímok${tlLayers(j)} · ${tlLength(j)} · ${tlResolution(j)}</small>
 <p class="tl-status">${tlLabels[j.state]||j.state}${j.outcome?' · '+j.outcome:''}${j.partial?' · Čiastočný záznam':''}</p>
 <div class="actions">${j.state==='done'?h`<button data-tl-watch="${j.id}">Prehrať</button><a class="btn" href="${tlMedia(j.id,'clip',true)+'&format='+j.format}" download>Stiahnuť ${j.format.toUpperCase()}</a>`:j.state==='error'&&j.frames?h`<button data-tl-retry="${j.id}">Skúsiť znova</button>`:''}
 ${['done','error'].includes(j.state)?h`<button data-tl-delete="${j.id}" class="secondary">Zmazať</button>`:''}</div></div></div>`)}</div>`:empty('Po dokončení prvého výtlačku sa tu objaví časozber.')}`;
}
function showTimelapse(id){
 const j=data?.timelapse?.jobs.find(x=>x.id===id&&x.state==='done');
 if(!j)return;
 const media=tlMedia(id,'clip');
 $('article').innerHTML=h`<h2>${j.name}</h2><p>${j.frames} snímok${tlLayers(j)} · ${tlLength(j)} · ${tlResolution(j)} · ${j.outcome}${j.partial?' · Čiastočný záznam':''}</p>
 ${j.format==='mp4'?h`<video controls playsinline preload="metadata" poster="${tlMedia(id,'poster')}" src="${media}" class="tl-video"></video>`:h`<img src="${media}" alt="Animovaný časozber" class="tl-video">`}
 <div class="actions"><a class="btn primary" href="${tlMedia(id,'clip',true)+'&format='+j.format}" download>Stiahnuť ${j.format.toUpperCase()}</a></div>`.value;
 dialog.showModal();layoutDetail();
}
async function tlAction(payload){
 try{await api('portal/28',payload);await refresh()}catch(e){message(e.message)}
}
const lanIcon={device:'◉',router:'⌁',phone:'▯',computer:'▱',printer:'▤',camera:'◈',tv:'▣',plug:'⊙'};
const lanIconName={device:'Zariadenie',router:'Router',phone:'Mobil',computer:'Počítač',printer:'Tlačiareň',camera:'Kamera',tv:'TV',plug:'Zásuvka'};
const lanState={online:'Online',missing:'Neodpovedá',unknown:'Neoverené'};
const lanName=r=>r.name||r.hostname||r.ip;
const lanTime=t=>t?day(t)+' '+date(t):'—';
const lanTone=r=>r.new?'new':r.state;
const lanIP=r=>r.ip.split('.').reduce((n,x)=>n*256+Number(x),0);
function lan(d){
 const p=d.lan;if(!p)return empty('Načítavam…');
 const list=[...p.devices].sort((a,b)=>lanIP(a)-lanIP(b)||a.id.localeCompare(b.id));
 return h`${p.status.startsWith('Chyba')||p.status.startsWith('Limit')?h`<div class="alert" role="status">${p.status}</div>`:''}
 ${list.length?h`<div class="lan-grid">${list.map(r=>h`<button class="lan-tile lan-${lanTone(r)}" data-lan-device="${r.id}" title="${lanName(r)} · ${r.new?'Nové · ':''}${lanState[r.state]}" aria-label="${lanName(r)} · ${r.new?'Nové · ':''}${lanState[r.state]}">${lanName(r)}</button>`)}</div>`:empty(p.enabled?p.status:'Radar je vypnutý.')}
 <div class="actions lan-controls"><button data-lan-toggle="${p.enabled?'off':'on'}" ${p.available?'':'disabled'}>${p.enabled?'Vypnúť':'Zapnúť'}</button>
 ${p.enabled?h`<button data-lan-scan ${p.busy?'disabled':''}>${p.busy?'Meriam…':'Obnoviť'}</button>`:h`<button data-lan-reset ${p.available&&p.network?'':'disabled'}>Obnoviť sieť</button>`}
 ${p.new?h`<button data-lan-ack>Označiť známe</button>`:''}</div>`;
}
function showLan(id){
 const r=data?.lan?.devices.find(x=>x.id===id);if(!r)return;
 $('article').innerHTML=h`<h2>${lanName(r)}</h2><p>${lanState[r.state]} · ${r.new?'NOVÉ · ':''}${r.ms==null?'Odozva neznáma':num(r.ms)+' ms'}</p>
 ${panel([row('IP adresa','',r.ip),row('MAC','',r.mac||'—'),row('Výrobca','',r.vendor||'Nezistený'),row('Názov v sieti','',r.hostname||'—'),row('Prvýkrát','',lanTime(r.first)),row('Naposledy online','',lanTime(r.last))])}
 <form id="lan-edit" data-id="${id}"><label>Vlastný názov<input id="lan-name" value="${r.name}" maxlength="48" placeholder="Napr. Tlačiareň"></label><label>Ikona<select id="lan-icon">${Object.entries(lanIconName).map(([v,n])=>h`<option value="${v}" ${v===r.icon?'selected':''}>${n}</option>`)}</select></label><button class="primary" type="submit">Uložiť a označiť ako známe</button></form>
 <h3>História dostupnosti</h3>${r.events.length?panel([...r.events].reverse().map(([t,status])=>row(lanState[status]||status,lanTime(t)))):empty('Bez histórie.')}`.value;
 $('#lan-edit').onsubmit=async e=>{e.preventDefault();try{await api('portal/29',{action:'edit',id,name:$('#lan-name').value,icon:$('#lan-icon').value});dialog.close();await refresh()}catch(e){message(e.message)}};
 dialog.showModal();layoutDetail();
}
async function lanAction(payload){
 try{await api('portal/29',payload);await refresh()}catch(e){message(e.message)}
}
function currentComic(d){
 const src=d?.comics?.[tab];if(!src)return [null,null,0];
 let index=src.entries.findIndex(x=>x.id===comicId);if(index<0)index=0;
 return [src,src.entries[index],index];
}
function openComicFull(){
 const [,item]=currentComic(data);
 if(view!==30||!item?.ready||comicReading)return;
 comicId=item.id;comicReading=true;comicWasFull=false;comicTouch=null;comicIgnoreClick=0;
 const img=comicStage.querySelector('img');img.src='/api/comics/'+item.id;img.alt=item.title;
 comicStage.hidden=false;comicStage.scrollTop=0;document.body.classList.add('comic-reading');
 comicStage.focus({preventScroll:true});
 if(comicStage.requestFullscreen){
  try{Promise.resolve(comicStage.requestFullscreen()).then(()=>{
    if(!comicReading&&document.fullscreenElement===comicStage)document.exitFullscreen?.().catch(()=>{});
  }).catch(()=>{})}catch{}
 }
}
function closeComicFull(direction=0,repaint=true){
 if(!comicReading)return;
 if(direction){
  const [src,,index]=currentComic(data),next=src?.entries[index+direction];
  if(next)comicId=next.id;
 }
 comicReading=false;comicWasFull=false;comicTouch=null;comicStage.hidden=true;
 comicStage.querySelector('img').removeAttribute('src');document.body.classList.remove('comic-reading');
 if(document.fullscreenElement===comicStage)document.exitFullscreen?.().catch(()=>{});
 if(repaint&&view===30){paint();content.querySelector('[data-comic-full]')?.focus({preventScroll:true})}
}
comicStage.addEventListener('touchstart',e=>{
 const t=e.touches[0];comicTouch=e.touches.length===1?{x:t.clientX,y:t.clientY}:null;
},{passive:true});
comicStage.addEventListener('touchend',e=>{
 if(!comicTouch||!e.changedTouches.length){comicIgnoreClick=Date.now()+500;return}
 const t=e.changedTouches[0],dx=t.clientX-comicTouch.x,dy=t.clientY-comicTouch.y;comicTouch=null;
 if(Math.abs(dx)>60&&Math.abs(dx)>Math.abs(dy)*1.5){e.preventDefault();comicIgnoreClick=Date.now()+500;closeComicFull(dx<0?1:-1)}
 else if(Math.abs(dx)>12||Math.abs(dy)>12)comicIgnoreClick=Date.now()+500;
},{passive:false});
comicStage.addEventListener('touchcancel',()=>{comicTouch=null;comicIgnoreClick=Date.now()+500},{passive:true});
comicStage.addEventListener('click',()=>{if(Date.now()>comicIgnoreClick)closeComicFull()});
document.addEventListener('fullscreenchange',()=>{
 if(document.fullscreenElement===comicStage)comicWasFull=true;
 else if(comicReading&&comicWasFull)closeComicFull();
});
function comics(d){
 const [src,item,index]=currentComic(d);
 if(!src)return empty('Načítavam komiksy…');
 const url=item?item.url:src.url, checked=src.checked?day(src.checked)+' '+date(src.checked):'čakám na dáta';
 const label=src.error?'Kanál nedostupný – posledné dostupné údaje':'RSS · '+checked;
 return h`${tabs(d.comics.map(x=>x.short))}
 <div class="panel comic-reader ${item?.ready?'comic-ready':''}"><div class="between"><div><h2>${src.name}</h2><small>${src.author}</small></div><small>${item?date(item.at,{day:"numeric",month:"numeric",year:"numeric"}):''}</small></div>
 ${item?h`<h3>${item.title}</h3>
 ${item.ready?h`<button class="comic-picture" data-comic-full="${item.id}" aria-label="Zväčšiť komiks"><img src="/api/comics/${item.id}" alt="${item.title}"><span>Zväčšiť na celú obrazovku</span></button>`:
 empty(item.failed||!item.image?'Obrázok nedostupný. Otvor originál.':'Načítavam obrázok…')}
 ${tab<2?note("Náhľad z RSS · celý obrázok u vydavateľa"): ''}
 ${item.alt?note(item.alt):''}
 <div class="comic-navigation"><button data-comic-id="${src.entries[index+1]?.id||''}" ${index+1>=src.entries.length?'disabled':''}>‹ Starší</button><small>${index+1} / ${src.entries.length}</small><button data-comic-id="${src.entries[index-1]?.id||''}" ${index===0?'disabled':''}>Novší ›</button></div>`:empty(src.error?'Zdroj teraz neodpovedá.':'Načítavam nové komiksy…')}
 <div class="actions">${href(url,h`<span class="btn">Originál ↗</span>`)}<button data-action="refresh">Obnoviť</button></div>
 <small>${label}</small></div>`;
}
function mediaCharts(d){
 const w=d.weekly,group=mediaWeek?(w?.charts?.[tab]||[]):(d.chart?.[tab]||[]);
 return h`${tabs(['Filmy','Seriály'])}
 <div class="tab media-period"><button data-media-period="48h" class="${mediaWeek?'':'on'}" aria-pressed="${!mediaWeek}">TOP 48 h</button><button data-media-period="week" class="${mediaWeek?'on':''}" aria-pressed="${mediaWeek}">TOP 10 · týždeň</button></div>
 ${note(mediaWeek?'TMDB · Trending za posledných 7 dní (nie rebríček IMDb)':'Rebríček titulov pridaných za 48 hodín')}
 ${group.length?panel(group.map((x,i)=>{
 const previous=mediaWeek?undefined:d.previous?.[tab]?.indexOf(x.title.toLowerCase());
 const diff=previous===undefined?'':previous<0?'Nové':previous===i?'–':previous>i?'↑ '+(previous-i):'↓ '+(i-previous);
 return h`<button class="row" data-film="${i}" ${mediaWeek?h`data-tmdb="${x.tmdb_id}"`:''}><span class="icon weekly-rank">${i+1}</span><div class="grow"><b>${x.title}</b><small>${x.detail}</small></div><small>${mediaWeek?(x.rating?x.rating+' / 10':'—'):diff}　›</small></button>`;
 })):empty(mediaWeek?(w?.status?.[tab]||'Načítavam TMDB…'):'Údaje zatiaľ nie sú dostupné.')}
 ${mediaWeek?h`<div class="actions"><button data-action="weekly_refresh">Obnoviť</button>${href(w?.imdb_charts?.[tab],h`<span class="btn">IMDb rebríček ↗</span>`)}${!w?.configured?external('/#nastavenia','Nastaviť TMDB kľúč'):''}</div>
 ${note(w?.demo?'Ukážkové dáta, nie aktuálny rebríček':w?.at?.[tab]?'Aktualizované '+day(w.at[tab])+' '+date(w.at[tab]):'Zatiaľ bez dát')}
 <div class="tmdb-credit">${href('https://www.themoviedb.org/about/',h`<img src="/api/portal/15/tmdb-logo" alt="TMDB">`)}<div>${note('This product uses the TMDB API but is not endorsed or certified by TMDB.')}${external('https://www.themoviedb.org/','The Movie Database')}</div></div>`:''}`;
}
// Images are fitted, not cropped. Every auxiliary control is still available
// on a tap, while timestamps and stale-data warnings remain truthful.
function quietRadar(d){
 if(!d.frames?.length)return radar(d);
 if(!playing&&radarStamp!=null)radarIndex=d.frames.reduce((best,t,i)=>Math.abs(t-radarStamp)<Math.abs(d.frames[best]-radarStamp)?i:best,0);
 radarIndex%=d.frames.length;
 const stamp=d.frames[radarIndex],stale=d.at-d.frames[0]>1200;
 return h`<section class="quiet-media quiet-radar" tabindex="0" role="group" aria-label="Radar. Ťuknutím zobrazíš ovládanie.">
 <img id="map" src="${image(view,radarIndex)+'&v='+stamp}" alt="Zrážkový radar SHMÚ">
 <div class="quiet-media-caption ${stale?'warning':''}"><b>${date(stamp)} · ${day(stamp)}</b><small>${stale?'Neaktuálne':view===13?'Radar okolia · SHMÚ':'Radar Slovenska · SHMÚ'}</small></div>
 <div class="quiet-dock quiet-radar-dock">
  <div class="quiet-dock-row"><button data-action="play" aria-pressed="${playing}" class="${playing?'primary':''}">${playing?'Ⅱ Pauza':'▶ Prehrať'}</button>
  <input type="range" id="radar-range" min="0" max="${d.frames.length-1}" value="${d.frames.length-1-radarIndex}" aria-label="Čas radaru" ${d.frames.length===1?'disabled':''}>
  <button data-action="lightning" aria-pressed="${lightning}" class="${lightning?'primary':''}">ϟ Blesky</button></div>
  <div class="quiet-dock-row">${d.frames.map((t,i)=>h`<button data-index="${i}" aria-pressed="${i===radarIndex}" class="${i===radarIndex?'primary':''}">${date(t)}</button>`).reverse()}
  ${has(view===13?12:13)?link(view===13?12:13,h`<span class="btn">${view===13?'Slovensko':'Okolie'}</span>`):''}
  ${has(14)?link(14,h`<span class="btn">Satelit</span>`):''}</div>
 </div></section>`;
}
function quietCamera(d){
 if(!d.camera)return d.localHint?h`${camera(d)}${note(d.localHint)}`:camera(d);
 const p=d.printer,printing=view===1&&p?.online&&['printing','paused','preparing'].includes(p.state);
 return h`<section class="quiet-media quiet-camera" tabindex="0" role="group" aria-label="Kamera. Ťuknutím zobrazíš ovládanie.">
 ${media(view,menu.names[view],d.at)}
 <div class="quiet-media-caption">${statusChip(d.freshness)}${printing?h`<b>${num(p.progress,0)} % · ${num(Math.ceil(p.time_left_s/60))} min</b>`:''}</div>
 <div class="quiet-dock quiet-camera-dock"><div class="quiet-dock-row"><strong>${menu.names[view]}</strong>${d.cameraSize?h`<small>${d.cameraSize.join(' × ')}</small>`:''}
 ${view===1&&has(28)?link(28,h`<span class="btn">Časozber</span>`):''}<button data-mobile-settings="1">Nastavenia</button></div>
 ${p?h`<div class="quiet-printer-info"><b>${p.model}</b><small>${p.online?(p.filename||p.state):'Tlačiareň offline'}</small>${p.online?h`<div class="quiet-dock-row"><span>Vrstva ${p.layer} / ${p.total_layers}</span><span>${deg(p.nozzle_temp)} / ${deg(p.bed_temp)}</span><span>${num(p.progress,0)} %</span></div>`:''}</div>`:''}
 </div></section>`;
}
function quietSatellite(d){
 return d.satellite?h`<section class="quiet-media quiet-satellite" tabindex="0" role="group" aria-label="Satelit. Ťuknutím zobrazíš ovládanie.">${media(14,'Oblačnosť zo satelitu',d.satellite)}
 <div class="quiet-media-caption"><b>${date(d.satellite)} · ${day(d.satellite)}</b><small>SHMÚ / EUMETSAT</small></div></section>`:empty();
}
function quietPhotos(d){
 const a=d.album;if(!a?.ids?.length)return photos(d);
 if(!a.ids.includes(photo))photo=a.current||a.ids[0];
 const i=a.ids.indexOf(photo),prev=a.ids[(i-1+a.ids.length)%a.ids.length],next=a.ids[(i+1)%a.ids.length];
 return h`<section class="quiet-media quiet-photo" tabindex="0" role="group" aria-label="Fotografia. Ťuknutím zobrazíš ovládanie.">
 <img class="photo" src="${image(24,photo)}" alt="Vybraná fotka">
 <div class="quiet-dock"><div class="quiet-dock-row"><button data-photo="${prev}" ${a.ids.length<2?'disabled':''}>‹</button><small>${i+1} / ${a.ids.length}</small><button data-photo="${next}" ${a.ids.length<2?'disabled':''}>›</button>${external('/#fotky','Pridať fotky')}</div></div>
 </section>`;
}
function quietComics(d){
 const [src,item,index]=currentComic(d);
 if(!item?.ready)return comics(d);
 return h`<section class="quiet-media quiet-comic" tabindex="0" role="group" aria-label="Komiks. Ťuknutím zobrazíš ovládanie.">
 <img src="/api/comics/${item.id}" alt="${item.title}">
 <div class="quiet-dock quiet-comic-dock">
 <div class="quiet-dock-row">${tabs(d.comics.map(x=>x.short))}</div>
 <div class="quiet-dock-row"><button data-comic-id="${src.entries[index+1]?.id||''}" ${index+1>=src.entries.length?'disabled':''}>‹ Starší</button><div class="grow"><strong>${src.name} · ${item.title}</strong><small>${date(item.at,{day:'numeric',month:'numeric',year:'numeric'})} · ${index+1}/${src.entries.length}${src.error?' · Zdroj nedostupný':''}${tab<2?' · Náhľad RSS':''}</small></div><button data-comic-id="${src.entries[index-1]?.id||''}" ${index===0?'disabled':''}>Novší ›</button>${href(item.url,h`<span class="btn">Originál ↗</span>`)}<button data-action="refresh">Obnoviť</button></div>
 </div></section>`;
}
function quietIsMedia(d){
 return ((view===0||view===1)&&Boolean(d.camera))||((view===12||view===13)&&Boolean(d.frames?.length))||(view===14&&Boolean(d.satellite))||(view===24&&Boolean(d.album?.ids?.length))||(view===30&&Boolean(currentComic(d)[1]?.ready));
}
function tvGuide(d){
 const tv=d.tv,group=tv?.groups?.[tab]||tv?.groups?.[0];
 if(!group)return empty('TV program zatiaľ nie je dostupný.');
 const now=d.at||Date.now()/1000;
 return h`${tabs(tv.groups.map(g=>g.label))}
 ${tv.error?note(tv.error):''}
 <div class="grid tv-grid">${group.rows.map(r=>{
 const current=r.title&&r.start<=now&&now<r.stop;
 const rating=current&&r.rating&&r.rating.value?r.rating:null;
 const score=rating?href(rating.url,h`<span class="tv-rating">${rating.source} ${rating.value}/10</span>`):'';
 return h`<div class="tv-station"><div class="between"><strong>${r.channel}</strong>${score}</div>
 <div class="tv-title">${current?(r.csfd?href(r.csfd,r.title):r.title):'Program nedostupný'}</div>
 ${current?h`<div class="between"><small>${date(r.start)} – ${date(r.stop)}</small><small>${Math.ceil((r.stop-now)/60)} min</small></div>
 <progress max="1" value="${Math.max(0,Math.min(1,(now-r.start)/(r.stop-r.start)))}" aria-label="Priebeh vysielania"></progress>`:''}</div>`;
 })}</div>
 ${note('EPGShare01 · prehľad vysielania práve teraz. Dostupnosť staníc závisí od tvojho balíka.')}
 <div class="actions">${external(tv.guide,'CANAL+ / Skylink Live TV')}${external(tv.source,'Zdroj EPGShare01')}</div>`;
}

function render(d){
 switch(view){
 case 19:return quietDisplay()?quietHome(d):landscapeMode()?displayHome(d):home(d);
 case 2:return quietDisplay()?quietClock(d):forecast(d);
 case 8:return quietDisplay()?quietWeatherBoard(d):forecast(d);
 case 9:case 10:case 11:return forecast(d);
 case 0:case 1:return quietDisplay()?quietCamera(d):d.localHint?h`${camera(d)}${note(d.localHint)}`:camera(d);
 case 3:return d.events.length?panel(listEvents(d.events)):empty(d.calendarReady?'Žiadne nadchádzajúce udalosti.':'Kalendár zatiaľ nie je pripojený.');
 case 4:return flights(d);
 case 5:return d.plugs.length?panel(d.plugs.map(p=>row(p.name,p.online?p.model:'Offline',
 h`<button type="button" class="${p.on?'primary':''}" data-plug="${p.id}" ${p.pending||!p.online?'disabled':''}>${p.pending?'Čakám…':p.on?'Vypnúť':'Zapnúť'}</button>`,5))):empty('Čakám na pripojené zásuvky Tapo.');
 case 6:return spotify(d);
 case 7:return wasteBoard(d);
 case 12:case 13:return quietDisplay()?quietRadar(d):radar(d);
 case 14:return quietDisplay()?quietSatellite(d):d.satellite?h`${media(14,'Oblačnosť zo satelitu',d.satellite)}${note('SHMÚ / EUMETSAT · '+day(d.satellite)+' '+date(d.satellite))}`:empty();
 case 15:return mediaCharts(d);
 case 16:return internet(d);
 case 17:{
 const o=d.orbit;
 if(!o)return empty('Čakám na aktuálnu dráhu satelitu.');
 return h`${media(17,d.sat,d.at)}${head(d.sat)}${panel([row('Výška','',num(o.height)+' km'),row('Rýchlosť','',num(o.speed)+' km/h'),row('Vzdialenosť','',num(o.distance)+' km'),o.pass?row('Najbližší viditeľný prelet',fmtSec(o.pass[1])+' min · '+o.pass[2]+'°',day(o.pass[0])+' '+date(o.pass[0])):note('Bez viditeľného preletu v najbližších dňoch.')])}`;
 }
 case 18:return fuel(d);
 case 20:return d.notices.length?h`${panel(d.notices.map(x=>noticeLink(x,row(x.title,x.body,h`<small>${x.unread?'● ':''}${date(x.at)}</small>`,x.target))))}
 <div class="actions">${action('read','Označiť všetky ako prečítané')}</div>`:empty('Žiadne nové oznamy.');
 case 21:return traffic(d);
 case 22:return h`${tabs(['Premiéry · 7 dní','Práve v kinách'])}${cards(d.releases[tab],d.release_errors?.[tab]||'Žiadne zverejnené predstavenia v najbližšom týždni.')}${note(tab?'Tuli Cinema · x-bionic / Cinema City Aupark':'Premiéry na Slovensku · najbližší týždeň · CINEMAX')}${d.release_errors?.[tab]?note(d.release_errors[tab]):''}` ;
 case 23:return h`${tabs(['Filmy na večer','Moje seriály'])}${cards(d.tonight[tab],d.notes[tab])}
 ${tab?external('/#vecer','Spravovať sledované seriály'):note('Slovenské predplatné · TMDB a JustWatch')}`;
 case 24:return quietDisplay()?quietPhotos(d):photos(d);
 case 25:return standaloneMode()?games(d):shopNews(d);
 case 26:return chess(d);
 case 27:return sokoban(d);
 case 28:return h`${timelapse(d)}${d.localHint?note(d.localHint):''}`;
 case 29:return d.localHint?empty(d.localHint):lan(d);
 case 30:return quietDisplay()?quietComics(d):comics(d);
 case 31:return tvGuide(d);
 case 32:return parking(d);
 case 33:return hashi(d);
 case 34:return nonogram(d);
 default:return apps();
 }
}

function message(text){
 clearTimeout(toast);$('#toast').textContent=text;
 toast=setTimeout(()=>$('#toast').textContent='',3600);
}
// Native JSON GETs and POSTs both use the same pinned TLS transport.
// Ordinary web browsers and older APKs retain fetch for GETs.
const nativePending=new Map();let nativeSerial=0;
function apiError(status,raw){
 if(status===409)return Error('Údaje sa zmenili. Skús znova.');
 if(status===401)return Error('Prihlás sa znova.');
 if(status===503&&raw){try{const x=JSON.parse(raw);if(typeof x.error==='string'&&x.error.length<=200)return Error(x.error)}catch(e){}}
 return Error((standaloneMode()?'Lokálny zdroj':'Pi')+' vrátil chybu '+status+'.');
}
window.meteoNativeResponse=(seq,status,raw)=>{
 const pending=nativePending.get(seq);if(!pending)return;
 pending.finish();
 if(status>=200&&status<300){try{pending.resolve(JSON.parse(raw||'{}'))}catch(e){pending.reject(Error('Zdroj vrátil neplatné údaje.'))}}
 else pending.reject(apiError(status,raw));
};
function nativeRequest(url,body,signal){
 return new Promise((resolve,reject)=>{
  const seq=String(++nativeSerial);
  if(signal?.aborted){reject(new DOMException('Prerušené','AbortError'));return}
  const finish=()=>{nativePending.delete(seq);clearTimeout(timer);signal?.removeEventListener('abort',abort)};
  const abort=()=>{finish();reject(new DOMException('Prerušené','AbortError'))};
  const timer=setTimeout(()=>{finish();reject(Error('Zdroj neodpovedá v časovom limite.'))},25000);
  nativePending.set(seq,{resolve,reject,finish});signal?.addEventListener('abort',abort,{once:true});
  try{if(body)window.MeteoNative.post(seq,'/api/'+url,JSON.stringify(body));else window.MeteoNative.get(seq,'/api/'+url)}
  catch(e){finish();reject(Error('Načítanie dát zlyhalo.'))}
 });
}
const nativeGet=()=>typeof window.MeteoNative?.get==='function';
async function api(url,body,signal){
 if((body&&window.MeteoNative)||(!body&&nativeGet()))return nativeRequest(url,body,signal);
 const res=await fetch('/api/'+url,{signal,cache:'no-store',...(body?{method:'POST',
  headers:{'Content-Type':'application/json','X-Meteo':'1'},body:JSON.stringify(body)}:{})});
 if(res.status===401){location.replace('/?portal=1'+location.hash);throw Error('Prihlás sa znova.')}
 if(!res.ok)throw apiError(res.status);
 try{return await res.json()}catch(e){throw Error('Zdroj vrátil neplatné údaje.')}
}
function connectionStatus(text=''){
 const offline=$('#offline');offline.hidden=!text;
 if(text)$('#connection-error').textContent=text;
}
// The permanently mounted Android screen behaves like a physical dashboard:
 // pages, not an overflowing web page. Keep DOM nodes (including form handlers)
 // rather than duplicating controls; only the selected page is mounted.
let displayPages=[],displayPage=0,displayPageKey='',detailPages=[],detailPage=0;
const pageKey=()=>[view,tab,mediaWeek,bggFocus,photo,marketFocus,marketDays].join(':');
function exceeds(root){return root.scrollHeight>root.clientHeight+1||root.scrollWidth>root.clientWidth+1}
function pager(id,index,total){
 const el=$('#'+id);if(!el)return;
 el.hidden=total<=1;
 el.innerHTML=total<=1?'':h`<button data-page-turn="-1" data-pager="${id}" aria-label="Predchádzajúca strana" ${index===0?'disabled':''}>‹</button><b aria-label="Strana">${index+1}/${total}</b><button data-page-turn="1" data-pager="${id}" aria-label="Ďalšia strana" ${index===total-1?'disabled':''}>›</button>`.value;
}
function mountPage(root,pages,index,id){
 index=Math.min(Math.max(0,index),Math.max(0,pages.length-1));
 root.replaceChildren(...(pages[index]||[]));
 root.scrollTop=0;root.scrollLeft=0;
 pager(id,index,pages.length);
 if(id==='display-pager'&&quietDisplay()){const p=$('#quiet-page');if(p){p.hidden=pages.length<=1;p.textContent=(index+1)+' / '+pages.length}}
 return index;
}
function newSheet(root){
 const sheet=document.createElement('div');sheet.className='display-sheet';root.replaceChildren(sheet);return sheet;
}
// For an indivisible diagram or control group, preserve the complete layout.
// CSS zoom participates in layout (unlike transform) so the hit targets move too.
function fitSheet(root,sheet){
 let scale=1;
 for(let i=0;i<24&&exceeds(root);i++){
  const ratio=Math.min(root.clientHeight/Math.max(1,root.scrollHeight),root.clientWidth/Math.max(1,root.scrollWidth));
  scale=Math.max(.08,scale*Math.min(.94,ratio*.98));
  sheet.style.zoom=String(scale);
 }
}
// Split long plain-text descriptions without omitting any words.
function textPieces(n){
 if(!n.matches('p')||n.children.length||n.textContent.length<460)return [n];
 const words=n.textContent.split(/\s+/),parts=[];let chunk='';
 for(const word of words){
  if(chunk&&chunk.length+word.length>420){parts.push(chunk);chunk=''}
  chunk+=(chunk?' ':'')+word;
 }
 if(chunk)parts.push(chunk);
 return parts.map(t=>{const p=n.cloneNode(false);p.textContent=t;return p});
}
function paginate(root){
 const originals=Array.from(root.children),pages=[];
 let sheet=newSheet(root);
 const flush=()=>{if(sheet.children.length){pages.push([sheet]);sheet=newSheet(root)}};
 const standalone=n=>{
  if(sheet.children.length)flush();
  sheet.append(n);fitSheet(root,sheet);flush();
 };
 function add(n){
  sheet.append(n);
  if(!exceeds(root))return;
  n.remove();
  // A list may start on the current page; do not strand its tab bar or
  // heading on an otherwise empty page just because the complete list is long.
  if(n.matches('.columns')){
   for(const column of Array.from(n.children))for(const child of Array.from(column.children))add(child);
   return;
  }
  if(n.matches('.game-detail')){for(const child of Array.from(n.children))add(child);return}
  if(n.matches('.panel:not(.tl-card):not(.tl-summary):not(.comic-reader),.game-list,.tl-list,.gallery,.grid')&&n.children.length>1){
   // Fill a panel/list with complete rows until the next row would exceed the
   // available height. Repeat the wrapper on the next page, not the rows.
   let wrap=null;
   const items=Array.from(n.children).flatMap(textPieces);
   for(let i=0;i<items.length;i++){
    const item=items[i];
    // Keep headings with the following item and a graph with its label.
    const group=[item];
    if(item.matches('h2,h3,.between')&&items[i+1]?.matches('.chart-block,p,.game-tags'))group.push(items[++i]);
    if(!wrap){wrap=n.cloneNode(false);sheet.append(wrap)}
    wrap.append(...group);
    if(!exceeds(root))continue;
    for(const x of group)x.remove();
    if(!wrap.children.length)wrap.remove();
    if(sheet.children.length)flush();
    wrap=n.cloneNode(false);wrap.append(...group);sheet.append(wrap);
    if(exceeds(root)){fitSheet(root,sheet);flush();wrap=null}
   }
   return;
  }
  const pieces=textPieces(n);
  if(pieces.length>1){for(const piece of pieces)add(piece);return}
  if(sheet.children.length){flush();sheet.append(n);if(!exceeds(root))return;n.remove()}
  standalone(n);
 }
 for(const n of originals)add(n);
 if(sheet.children.length)pages.push([sheet]);
 if(!pages.length)pages.push([]);
 if(quietDisplay()){
  for(let i=0;i<pages.length-1;i++){
   const prev=pages[i][0],next=pages[i+1][0];
   if(!prev||!next)continue;
   const last=prev.lastElementChild;
   if(last?.matches('.head,h2,h3')){
    next.insertBefore(last,next.firstChild);
    root.replaceChildren(next);fitSheet(root,next);
   }
  }
  for(let i=pages.length-1;i>=0;i--)if(pages.length>1&&pages[i][0]&&!pages[i][0].children.length)pages.splice(i,1);
 }
 return pages;
}
function fitLan(){
 const grid=content.querySelector('.lan-grid');if(!grid)return;
 const count=grid.children.length;if(!count)return;
 const ctl=content.querySelector('.lan-controls'),warning=content.querySelector('.alert');
 const css=getComputedStyle(content),w=content.clientWidth-parseFloat(css.paddingLeft)-parseFloat(css.paddingRight);
 const height=content.clientHeight-parseFloat(css.paddingTop)-parseFloat(css.paddingBottom)-(quietDisplay()?0:(ctl?.offsetHeight||0))-(warning?.offsetHeight||0)-(warning?22:14);
 if(w<=0||height<=0)return;
 // Keep every previously seen device on this screen, even for large inventories.
 let cols=Math.min(count,Math.max(1,Math.floor(w/116)));
 while(cols<count&&height/Math.ceil(count/cols)<32&&w/(cols+1)>45)cols++;
 if(height/Math.ceil(count/cols)<17)cols=Math.min(count,Math.max(cols,Math.ceil(Math.sqrt(count*w/Math.max(1,height)*.58))));
 const rows=Math.ceil(count/cols),gap=rows>10?1:4,tileH=Math.max(2,Math.floor((height-gap*(rows-1))/rows));
 grid.style.gridTemplateColumns='repeat('+cols+',minmax(0,1fr))';
 grid.style.gridAutoRows=tileH+'px';grid.style.gap=gap+'px';
 for(const tile of grid.children){
  tile.style.minHeight='0';tile.style.height=tileH+'px';
  tile.style.fontSize=Math.max(5,Math.min(13,tileH*.55,(w/cols)*.14))+'px';
  tile.style.padding=tileH>24?'2px 4px':'0 1px';
  tile.style.borderRadius=tileH>24?'8px':'3px';
 }
}
function layoutDisplay(){
 if(!landscapeMode()||!content.replaceChildren||!content.children)return;
 const key=pageKey();if(key!==displayPageKey){displayPageKey=key;displayPage=0}
 displayPages=[];pager('display-pager',0,1);quietPageLabel();
 if(quietDisplay()&&content.classList.contains('quiet-media-content')){displayPage=0;return}
 if(view===29)fitLan();
 if(view===11)content.querySelector('.panel')?.classList.add('display-air-main');
 // Preserve the approved dashboard, radar, printer, boards, menu and compact
 // LAN grid as single integrated screens; never scatter their controls.
 if([19,12,13,1,26,27,29,APPS,30,32,33,34].includes(view)||(quietDisplay()&&[2,8].includes(view))||cameraFull){
  if(exceeds(content)&&!cameraFull){
   const nodes=Array.from(content.children),radar=content.classList.contains('display-radar'),printer=content.classList.contains('display-printer-camera');
   content.classList.remove('display-radar','display-printer-camera');
   const sheet=newSheet(content);sheet.classList.toggle('display-radar',radar);sheet.classList.toggle('display-printer-camera',printer);
   if(radar||printer)sheet.style.height=(content.clientHeight-15)+'px';
   sheet.append(...nodes);fitSheet(content,sheet);
  }
  displayPage=0;return;
 }
 // Wrap standard content even when it fits, so graphs and media use the
 // compact landscape sizes. Then paginate only if still necessary.
 const nodes=Array.from(content.children),sheet=newSheet(content);sheet.append(...nodes);
 if(!exceeds(content)){displayPage=0;return}
 content.replaceChildren(...Array.from(sheet.children));
 displayPages=paginate(content);
 displayPage=mountPage(content,displayPages,displayPage,'display-pager');
}
function layoutDetail(reset=true){
 if(!landscapeMode()||!dialog.open||!$('article')?.replaceChildren)return;
 if(reset){detailPage=0;detailPages=[];pager('detail-pager',0,1)}
 const article=$('article'),nodes=Array.from(article.children);
 if(!nodes.length)return;
 const sheet=newSheet(article);sheet.append(...nodes);
 if(!exceeds(article)){pager('detail-pager',0,1);return}
 article.replaceChildren(...Array.from(sheet.children));
 detailPages=paginate(article);
 detailPage=mountPage(article,detailPages,detailPage,'detail-pager');
}
function shell(){
 const kiosk=displayMode();
 document.body?.classList?.toggle?.('display-mode',kiosk);
 document.body?.classList?.toggle?.('waste-portal',view===7);
 document.body?.classList?.toggle?.('quiet-display',quietDisplay());
 if(quietDisplay()){document.body.classList.toggle('quiet-menu-view',view===APPS);document.body.classList.toggle('quiet-home-view',view===19);document.body.classList.remove('quiet-media-view');quietChrome(false)}
 const home=view===19, title=view===APPS?'Aplikácie':home?menu.place:menu.names[view];
 document.title=title+' · Meteo SK';
 $('header').innerHTML=h`${home?h`<a href="#2" class="icon" aria-label="Hodiny">${glyph(33,24)}</a>`:
 h`<a href="#${has(19)?19:ids[0]}" class="round" aria-label="Domov">${icon(19)}</a>`}
 <div class="grow"><h1>${title}</h1><small>${home?date(Date.now()/1000,{weekday:'long',day:'numeric',month:'long'}):menu.place}</small></div>
 <div class="tools">${kiosk?h`<span id="display-freshness"></span><span id="display-pager" class="display-pager" hidden></span>`:''}${kiosk&&ids.includes(view)?h`<button data-display-prev="1" class="display-step" aria-label="Predchádzajúca obrazovka">‹</button><button data-display-next="1" class="display-step" aria-label="Ďalšia obrazovka">›</button>`:''}${quietDisplay()&&view!==APPS?h`<a href="#99" aria-label="Všetky aplikácie">${icon(APPS)}</a>`:''}${has(20)?h`<a href="#20" aria-label="Oznamy">${icon(20)}<span id="badge"></span></a>`:''}
 <a href="/" ${window.MeteoNative?'data-mobile-settings="1"':''} aria-label="Nastavenia aplikácie">${glyph(32)}</a></div>`.value;
 const nav=[...new Set([19,...(menu.favorites||[]).slice(0,2),8,21].filter(has))].slice(0,3).concat(APPS);
 const active=nav.includes(view)?view:APPS;
 $('nav').innerHTML=h`${nav.map(i=>h`<a href="#${i}" class="${active===i?'active':''}" aria-current="${active===i?'page':'false'}">${icon(i,23)}${i===APPS?'Aplikácie':menu.names[i]}</a>`)}`.value;
 content.className=[19,8,APPS].includes(view)?'':'single';
 if(quietDisplay()&&$('#quiet-meta')){$('#quiet-meta').innerHTML=h`<span>${title}</span><small id="quiet-freshness"></small>`.value;$('#quiet-meta').hidden=false}
 else if($('#quiet-meta'))$('#quiet-meta').hidden=true;
 if(kiosk)content.setAttribute?.('data-display-view',String(view));
}
function paint(){
 const count=data.notices?.filter(n=>n.unread).length;
 if($('#badge')&&count!=null)$('#badge').textContent=count||'';
 const effectiveFreshness=view===15&&mediaWeek?data.weekly?.freshness?.[tab]:[12,13].includes(view)&&radarProduct==='precip'?data.rainFreshness:data.freshness;
 if(displayMode()&&$('#display-freshness'))$('#display-freshness').innerHTML=statusChip(effectiveFreshness).value||'';
 if(quietDisplay()){
  const full=quietIsMedia(data);
  document.body.classList.toggle('quiet-media-view',full);
  content.classList.toggle('quiet-media-content',full);
  if($('#quiet-freshness'))$('#quiet-freshness').innerHTML=effectiveFreshness&&effectiveFreshness.tone!=='good'?statusChip(effectiveFreshness).value:'';
 }
 if(displayMode()&&content.classList){
  content.classList.toggle('display-radar',!quietDisplay()&&(view===12||view===13)&&Boolean(radarFrames(data).length));
  content.classList.toggle('display-printer-camera',!quietDisplay()&&view===1&&Boolean(data.camera));
 }
 const cast=ids.includes(view)&&!displayMode()&&!(view===18&&marketFocus)?h`<div class="actions"><button class="btn" data-action="cast">${glyph(35,17)} Zobraziť na Pi</button></div>`:'';
 content.innerHTML=h`${!displayMode()&&view!==0&&view!==1&&effectiveFreshness?h`<div class="source-status">${statusChip(effectiveFreshness)}</div>`:''}${render(data)}${cast}`.value;
 if(view===30){
  const [,item]=currentComic(data);
  if(item?.image&&!item.ready&&!item.failed)fetch('/api/comics/'+item.id,{cache:'no-store'}).catch(()=>{});
 }
 if(displayMode())layoutDisplay();
 if(view===APPS&&!displayMode())content.insertAdjacentHTML('beforeend',h`<div class="actions">${external('/#menu','Upraviť menu')}${external('/#nastavenia','Nastavenia')}${action('logout','Odhlásiť')}</div>`.value);
}
async function refresh(){
 clearTimeout(timer);
 request?.abort();
 if(view===APPS||document.hidden)return;
 const job=request=new AbortController();
 const timeout=setTimeout(()=>job.abort(),nativeGet()?26000:12000);
 let received=false;
 try{
  const params=view===16?'?hours='+[1,6,24,168,720][tab]:'';
  const fresh=await api('portal/'+view+params,null,job.signal);
  if(job!==request)return;
  received=true;
  const unchangedComics=view===30&&data?.comics&&JSON.stringify(fresh.comics)===JSON.stringify(data.comics);
  const unchangedParking=view===32&&data?.parking&&JSON.stringify(fresh.parking)===JSON.stringify(data.parking);
  const unchangedHashi=view===33&&data?.hashi&&JSON.stringify(fresh.hashi)===JSON.stringify(data.hashi);
  const unchangedNono=view===34&&data?.nonogram&&JSON.stringify(fresh.nonogram)===JSON.stringify(data.nonogram);
  const unchangedSoko=view===27&&data?.sokoban&&JSON.stringify(fresh.sokoban)===JSON.stringify(data.sokoban);
  const unchangedChess=view===26&&data?.chess&&JSON.stringify(fresh.chess)===JSON.stringify(data.chess);
  const unchangedCamera=(view===0||view===1)&&data?.camera&&fresh.camera&&
    JSON.stringify(fresh.cameraSize)===JSON.stringify(data.cameraSize)&&JSON.stringify(fresh.printer)===JSON.stringify(data.printer)&&JSON.stringify(fresh.timelapse)===JSON.stringify(data.timelapse)&&JSON.stringify(fresh.freshness)===JSON.stringify(data.freshness);
  if($('input[type=range]:active'))return; // Preserve the currently inspected data during a drag.
  data=fresh;connectionStatus();
  if((view===0||view===1)&&!fresh.camera)cameraFull=false;
  if((unchangedParking&&!parkBusy)||(unchangedHashi&&!hashiBusy)||(unchangedNono&&!nonoBusy)||unchangedComics||(unchangedChess&&!chessBusy)||(unchangedSoko&&!sokoBusy))return;
  if(unchangedCamera&&$('.photo')){
   $('.photo').src=image(view)+'&v='+fresh.at;return;
  }
  if(!comicReading&&!$('#volume:active')&&!$('input[type=range]:active')&&!dialog.open)paint();
 }catch(err){
  if(job!==request)return;
  connectionStatus(received?'Údaje prišli, ale obrazovku sa nepodarilo vykresliť.':
   (err.name==='AbortError'?'Zdroj neodpovedá v časovom limite.':err instanceof TypeError?(standaloneMode()?'Načítavanie dát zlyhalo.':'Spojenie s Pi zlyhalo.'):err.message||'Načítanie údajov zlyhalo.')+' Obnovujem…');
  if(!received&&(view===0||view===1)&&data?.camera){
   data.freshness={text:'Prerušené spojenie',tone:'warning'};
   try{paint()}catch(e){}
  }
  if(!data)content.innerHTML=empty('Údaje sa nepodarilo načítať.').value;
  if(!(err instanceof TypeError)&&err.name!=='AbortError')console.warn(err.message);
 }finally{
  clearTimeout(timeout);
  if(job===request){
   const delay=({0:900,1:1200,4:6000,5:4000,6:4000,17:5000,24:10000,26:3000,27:3000,30:3000,31:15000,32:3000,33:3000,34:3000})[view]||15000;
   timer=setTimeout(refresh,$('#offline').hidden?delay:4500);
  }
 }
}
function navigate(){
 closeComicFull(0,false);
 clearTimeout(timer);request?.abort();request=null;
 if(dialog.open)dialog.close();
 const issue=/^#30\/([0-4])\/([a-f0-9]{20})$/.exec(location.hash);
 const target=issue?30:location.hash?Number(location.hash.slice(1)):has(19)?19:ids[0];
 view=has(target)?target:APPS;
 if(displayMode()&&typeof window.MeteoNative?.rememberView==='function')window.MeteoNative.rememberView(issue?location.hash:'#'+view);
 cameraFull=false;bggFocus=null;chessBusy=false;sokoBusy=false;parkBusy=false;comicId=null;mediaWeek=standaloneMode()&&view===15;
 data=null;marketFocus=null;displayPages=[];displayPage=0;displayPageKey='';tab=view===16?2:0;if(view===30&&issue){tab=+issue[1];comicId=issue[2]}radarIndex=0;radarStamp=null;chartSelection={};lightning=true;playing=false;selectedFlight=photo=null;
 shell();window.scrollTo(0,0);content.scrollTop=0;
 if(view===APPS){data={};connectionStatus();paint();return}
 content.innerHTML=note('Načítavam…').value;
 refresh();
}
async function send(payload){
 try{
  if(payload.action==='logout'){
   await api('logout',{});location.replace('/');return;
  }
  if(payload.action==='cast'){
   if(view===24&&photo)await api('photos',{action:'show',ids:[photo]});
   else await api('open',{id:view});
   message('Otváram na displeji Pi.');return;
  }
  await api('portal/'+view,payload);
  message(payload.action==='read'?'Označené ako prečítané.':'Požiadavka odoslaná.');
 }catch(e){message(e.message)}
 refresh();
}
function releaseInfo(r){
 if(!r)return '';
 return h`<section class="panel"><div class="between"><b>Údaje z TOP 48 h</b><small>Podľa označenia vydania</small></div>
 <div class="between"><span>Seeders</span><strong>${r.seeders??'—'}</strong></div>
 <div class="between"><span>Leechers</span><strong>${r.leechers??'—'}</strong></div>
 <div><small>Obraz</small><p>${r.video||r.video_quality||'Neuvedené'}</p></div>
 <div><small>Zvuk</small><p>${r.audio||r.audio_quality||'Neuvedené'}</p></div></section>`;
}
async function detail(index,tmdbId){
 const serial=++detailSerial,article=$('article'),entry=mediaWeek?null:data?.chart?.[tab]?.[index];
 article.innerHTML=h`<h2>${entry?.title||'Načítavam detail…'}</h2>${releaseInfo(entry)}<p>Načítavam filmové údaje…</p>`.value;dialog.showModal();pager('detail-pager',0,1);
 try{
  const x=await api('portal/15/detail?series='+tab+'&index='+index+(mediaWeek?'&period=week&id='+encodeURIComponent(tmdbId):''));
  if(serial!==detailSerial||view!==15||!dialog.open)return;
  article.innerHTML=h`<h2>${x.title}</h2><p>${[x.year,x.runtime,x.imdb_rating?'IMDb '+x.imdb_rating+' / 10':x.rating&&(x.source==='TMDB'?'TMDB ':'')+x.rating+' / 10'].filter(Boolean).join(' · ')}</p>
  ${releaseInfo(x.release||entry)}
  ${x.cover?h`<img class="cover" src="data:image/jpeg;base64,${x.cover}" alt="">`:''}
  <strong>${x.genres?.join(' · ')}</strong><p>${x.desc}</p>
  ${x.providers?.length?h`<p>Predplatné na Slovensku · ${x.providers.join(', ')}</p>`:''}
  ${/^[\w-]{11}$/.test(x.trailer)?external('https://youtu.be/'+x.trailer,'Pozrieť upútavku'):''}
  ${x.imdb_url?href(x.imdb_url,h`<span class="btn">${x.imdb_url.includes('/find/')?'Vyhľadať na IMDb':'Otvoriť na IMDb'} ↗</span>`):''}
  ${note(x.source==='TMDB'?'TMDB · JustWatch':x.source)}`.value;layoutDetail();
 }catch(e){if(serial===detailSerial&&dialog.open&&view===15)article.innerHTML=h`<h2>${entry?.title||'Detail titulu'}</h2>${releaseInfo(entry)}<p>Filmové údaje teraz nie sú dostupné.</p>`.value;layoutDetail()}
}
$('#close').onclick=()=>dialog.close();
dialog.addEventListener('close',()=>{detailSerial++;detailPages=[];detailPage=0;pager('detail-pager',0,1);if($('article').querySelector?.('.tl-video'))$('article').textContent=''})
content.addEventListener('touchstart',e=>{
 const t=e.touches[0];
 const blocked=quietDisplay()?e.target.closest('input,select,textarea,[data-chart],[data-flight],.quiet-dock,.chess-board,.soko-board,.hashi-board,.tab,.actions,form'):e.target.closest('button,a,input,[data-chart],.camera-full,.radar-stage');
 touchStart=e.touches.length===1&&!blocked?{x:t.clientX,y:t.clientY}:null;
},{passive:true});
content.addEventListener('touchend',e=>{
 if(!touchStart||!e.changedTouches.length)return;
 const t=e.changedTouches[0],dx=t.clientX-touchStart.x,dy=t.clientY-touchStart.y;touchStart=null;
 if(dialog.open||comicReading)return;
 if(quietDisplay()){
  if(Math.abs(dx)>65&&Math.abs(dx)>Math.abs(dy)*1.5){
   lastSwipe=Date.now();e.preventDefault();
   if(view===30&&data?.comics){const [src,,i]=currentComic(data),next=src?.entries[i+(dx<0?1:-1)];if(next){comicId=next.id;paint();quietChrome(true);return}}
   if(view===24&&data?.album?.ids?.length){const list=data.album.ids,i=list.indexOf(photo);photo=list[(i+(dx<0?1:-1)+list.length)%list.length];paint();return}
   quietTurn(dx<0?1:-1);return;
  }
  if(Math.abs(dy)>65&&Math.abs(dy)>Math.abs(dx)*1.5){
   lastSwipe=Date.now();e.preventDefault();const step=dy<0?1:-1;
   if(displayPages.length>1&&displayPage+step>=0&&displayPage+step<displayPages.length){
    displayPage=mountPage(content,displayPages,displayPage+step,'display-pager');quietPageLabel();return;
   }
   location.hash=dy<0?'#99':'#19';return;
  }
  return;
 }
 if(cameraFull||Math.abs(dx)<75||Math.abs(dx)<Math.abs(dy)*1.6)return;
 const i=ids.indexOf(view);if(i>=0)location.hash=String(ids[(i+(dx<0?1:-1)+ids.length)%ids.length]);
},{passive:false});
content.addEventListener('touchcancel',()=>{touchStart=null},{passive:true});
document.addEventListener('keydown',e=>{
 if(comicReading){
  if(e.key==='Escape'||e.key==='Enter'||e.key===' '){e.preventDefault();closeComicFull()}
  else if(e.key==='ArrowLeft'||e.key==='ArrowRight'){e.preventDefault();closeComicFull(e.key==='ArrowLeft'?1:-1)}
  return;
 }
 if(quietDisplay()&&!dialog.open&&(e.key==='Escape'||((e.key==='Enter'||e.key===' ')&&e.target?.closest('.quiet-media')))){e.preventDefault();quietChrome(!quietOpened);return}
 if(cameraFull&&(e.key==='Escape'||((e.key==='Enter'||e.key===' ')&&e.target?.closest('.camera-full')))){e.preventDefault();cameraFull=false;paint();return}
 if(view===32&&!dialog.open&&!e.ctrlKey&&!e.altKey&&!e.metaKey){
  const directions={ArrowUp:'u',ArrowDown:'d',ArrowLeft:'l',ArrowRight:'r'};
  if(directions[e.key]){e.preventDefault();parkAction('move',directions[e.key])}
  else if(e.key==='Backspace'){e.preventDefault();parkAction('undo','')}
 }
 if(view===27&&!dialog.open&&!e.ctrlKey&&!e.altKey&&!e.metaKey){
  const directions={ArrowUp:'u',ArrowDown:'d',ArrowLeft:'l',ArrowRight:'r'};
  if(directions[e.key]){e.preventDefault();sokoAction('move',directions[e.key])}
  else if(e.key==='Backspace'){e.preventDefault();sokoAction('undo','')}
 }
});

content.onchange=e=>{
 if(e.target.id==='volume')send({action:'volume',level:+e.target.value});
 else if(e.target.id==='radar-range'&&radarFrames(data).length){
  const frames=radarFrames(data);radarIndex=frames.length-1-(+e.target.value);radarStamp=frames[radarIndex];playing=false;paint();$('#radar-range')?.focus({preventScroll:true});
 }else if(e.target.dataset.chartRange){
  const key=e.target.dataset.chartRange, selector='[data-chart-range="'+key+'"]';
  const index=Array.from(content.querySelectorAll(selector)).indexOf(e.target);
  chartSelection[key]=+e.target.value/1000;paint();content.querySelectorAll(selector)[index]?.focus({preventScroll:true});
 }
};
document.addEventListener('click',e=>{
 if(quietDisplay()){
  if(Date.now()-lastSwipe<400&&e.target.closest('#content')){e.preventDefault();e.stopPropagation();return}
  if(e.target.closest('#quiet-toggle')){e.preventDefault();quietChrome(!quietOpened);return}
  if(e.target.closest('header,.quiet-dock,.lan-controls'))quietChrome(true);
  else if(e.target.closest('#content')&&!e.target.closest('a,button,input,[data-chart],[data-flight],label,select,form')){
   quietChrome(!quietOpened);return;
  }
 }
 if(displayMode()){
  const page=e.target.closest('[data-page-turn]');
  if(page){e.preventDefault();e.stopPropagation();const step=+page.dataset.pageTurn;
   if(page.dataset.pager==='detail-pager')detailPage=mountPage($('article'),detailPages,detailPage+step,'detail-pager');
   else displayPage=mountPage(content,displayPages,displayPage+step,'display-pager');
   return;
  }
  const prev=e.target.closest('[data-display-prev]'),next=e.target.closest('[data-display-next]');
  if(prev||next){e.preventDefault();const i=ids.indexOf(view);if(i>=0)location.hash=String(ids[(i+(next?1:-1)+ids.length)%ids.length]);return}
 }
 if(e.target.closest('#connection-retry')){e.preventDefault();if(typeof window.MeteoNative?.reload==='function')window.MeteoNative.reload();else location.reload();return}
 if(!window.MeteoNative)return;
 if(e.target.closest('button[data-mobile-settings]')){e.preventDefault();window.MeteoNative.settings();return}
 const a=e.target.closest('a[href]');if(!a)return;
 const raw=a.getAttribute('href')||'';
 if(a.dataset.mobileSettings){e.preventDefault();window.MeteoNative.settings();return}
 if(a.hasAttribute('download')&&raw.startsWith('/api/timelapse/')){
  e.preventDefault();const mime=raw.includes('format=gif')?'image/gif':'video/mp4';
  window.MeteoNative.download(location.origin+raw,mime);return;
 }
 if((raw.startsWith('https://')||raw.startsWith('/'))&&!raw.startsWith('/api/')){
  e.preventDefault();window.MeteoNative.openExternal(raw);
 }
},true);
content.onclick=e=>{
 if(cameraFull&&e.target.closest('.camera-full')){cameraFull=false;paint();return}
 const notice=e.target.closest('[data-comic-notice]');
 if(notice&&view===20){api('portal/20',{action:'read_comic',id:notice.dataset.comicNotice}).catch(()=>{});return}
 const graph=e.target.closest('[data-chart]');
 if(graph){
  const box=graph.getBoundingClientRect();
  if(box.width>0){chartSelection[graph.dataset.chart]=Math.max(0,Math.min(1,(e.clientX-box.left)/box.width));paint()}
  return;
 }
 const el=e.target.closest('button,[data-flight]');
 if(!el)return;
 const a=el.dataset;
 if(a.tab!=null){tab=+a.tab;chartSelection={};bggFocus=null;comicId=null;if(view===16)return refresh()}
 else if(a.marketFocus!=null){marketFocus=a.marketFocus;delete chartSelection['market-'+marketFocus];paint();return}
 else if(a.marketBack!=null){marketFocus=null;paint();return}
 else if(a.marketRange!=null){marketDays=+a.marketRange;delete chartSelection['market-'+marketFocus];paint();return}
 else if(a.mediaPeriod!=null){mediaWeek=a.mediaPeriod==='week';paint();return}
 else if(a.comicFull!=null){openComicFull();return}
 else if(a.comicId!=null){if(a.comicId)comicId=a.comicId;paint();if(quietDisplay())quietChrome(true);return}
 else if(a.lanToggle!=null){
  if(a.lanToggle==='on'&&!confirm('Zapnúť lokálny radar len vo vlastnej domácej sieti? Kontroluje dostupnosť približne každých 5 minút. Údaje zostanú '+(standaloneMode()?'v mobile.':'v Pi.')))return;
  return lanAction({action:'enable',enabled:a.lanToggle==='on'});
 }
 else if(a.lanScan!=null)return lanAction({action:'scan'});
 else if(a.lanAck!=null)return lanAction({action:'ack'});
 else if(a.lanReset!=null){if(confirm('Zmazať uložený zoznam a históriu tejto siete?'))return lanAction({action:'reset_network'});return}
 else if(a.lanDevice!=null)return showLan(a.lanDevice);
 else if(a.tlToggle!=null){return tlAction({action:'recording',enabled:a.tlToggle==='on'})}
 else if(a.tlWatch!=null){return showTimelapse(a.tlWatch)}
 else if(a.tlDelete!=null){if(confirm('Natrvalo zmazať tento záznam?'))return tlAction({action:'delete_clip',id:a.tlDelete});return}
 else if(a.tlRetry!=null){return tlAction({action:'retry_clip',id:a.tlRetry})}
 else if(a.park!=null){return parkAction(a.park,a.value)}
 else if(a.hashi!=null){return hashiAction(a.hashi,a.value)}
 else if(a.nono!=null){return nonoAction(a.nono,a.value)}
 else if(a.soko!=null){return sokoAction(a.soko,a.value)}
 else if(a.chess!=null){return chessAction(a.chess,a.value)}
 else if(a.game!=null){bggFocus=+a.game;paint();api('portal/25',{action:'details',id:bggFocus}).then(refresh).catch(e=>message(e.message));return}
 else if(a.action==='bgg-back'){bggFocus=null;paint();return}
 else if(a.action==='bgg-import'){bggImport();return}
 else if(a.flight!=null){
  const plane=data.planes[+a.flight];if(!plane)return;
  selectedFlight=plane.icao||plane.call;
  if(!standaloneMode()&&plane.photo_key&&!plane.photo)plane.photo={id:plane.photo_key,status:'pending'};
  paint();
  if(!standaloneMode()&&plane.photo_key)api('portal/4',{action:'aircraft_photo',id:plane.photo_key}).then(refresh).catch(e=>{message(e.message);refresh()});
  return;
 }
 else if(a.photo!=null)photo=+a.photo;
 else if(a.index!=null){radarIndex=+a.index;radarStamp=radarFrames(data)[radarIndex];playing=false}
 else if(a.film!=null)return detail(+a.film,a.tmdb);
 else if(a.plug){
  const p=data.plugs.find(p=>p.id===a.plug);
  if(p&&confirm((p.on?'Vypnúť ':'Zapnúť ')+p.name+'?'))return send({action:'switch',id:p.id,on:!p.on});
  return;
 }else if(a.action==='radar-product'&&(view===12||view===13)){radarProduct=radarProduct==='precip'?'cmax':'precip';radarIndex=0;radarStamp=null;playing=false;displayPageKey=''}
 else if(a.action==='play'&&(view===12||view===13)){playing=!playing;radarStamp=playing?null:radarFrames(data)[radarIndex]}
 else if(a.action==='lightning')lightning=!lightning;
 else if(a.action==='camera-full'){cameraFull=!cameraFull}
 else if(a.action)return send({action:a.action});
 paint();
};
setInterval(()=>{
 if(document.hidden)return;
 if($('[data-clock]'))$('[data-clock]').textContent=date(Date.now()/1000);
 if(playing&&radarFrames(data).length&&!$('input[type=range]:active')){
  const count=radarFrames(data).length;radarIndex=(radarIndex+count-1)%count;
  paint();
 }
},1000);
async function start(){
 try{
  const ctrl=new AbortController(),timeout=setTimeout(()=>ctrl.abort(),nativeGet()?26000:12000);
  try{menu=await api('portal',null,ctrl.signal)}finally{clearTimeout(timeout)}
  connectionStatus();
  ids=menu.pages.flatMap(p=>p[1]);
  window.onhashchange=navigate;
  document.addEventListener('visibilitychange',refresh);
  window.addEventListener('pageshow',e=>{if(e.persisted)location.reload()});
  window.addEventListener('resize',()=>{if(displayMode()&&data&&!dialog.open&&!comicReading)paint()});
  window.meteoResume=()=>{if(menu&&ids)refresh()};
  navigate();
 }catch(e){
  connectionStatus('Portál sa nepodarilo otvoriť: '+(e.message||'chyba spojenia'));
  content.innerHTML=empty('Skúšam znova…').value;
  setTimeout(start,5000);
 }
}
start();
