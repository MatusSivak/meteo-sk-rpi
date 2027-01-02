const fs=require('fs'),vm=require('vm'),assert=require('assert'),path=require('path');
const handlers={},article={textContent:'',innerHTML:''},dialog={open:false,showModal(){this.open=true},addEventListener(){}},obj={addEventListener(){},querySelector(){return null},insertAdjacentHTML(){},style:{},dataset:{},open:false};
const calls=[];
const ctx={console,assert,article,dialog,calls,document:{querySelector(q){return q==='article'?article:q==='#detail'?dialog:obj},addEventListener(n,f){handlers[n]=f}},window:{addEventListener(){}},setInterval(){},setTimeout(){},clearTimeout(){},fetch:async(url)=>{calls.push(url);return {ok:true,status:200,json:async()=>({title:'Exact series',year:'2026',source:'TMDB',genres:[],imdb_url:'https://www.imdb.com/title/tt12345678/'})}}};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(path.join(__dirname,'../meteo_sk/portal.js'),'utf8').replace(/start\(\);\s*$/,''),ctx);
(async()=>{await vm.runInContext(`
(async()=>{
 view=15;tab=1;ids=[15];data={chart:[[],[{title:'Old 48h',detail:'2026'}]],weekly:{charts:[[],Array.from({length:10},(_,i)=>({title:i===0?'Exact <series>':'Series '+i,detail:'2026',rating:'7.6',tmdb_id:100+i}))],at:[0,1],status:['',''],configured:true,imdb_charts:['https://www.imdb.com/chart/moviemeter/','https://www.imdb.com/chart/tvmeter/']}};
 assert(render(data).value.includes('Old 48h'));
 mediaWeek=true;
 let markup=render(data).value;
 assert(markup.includes('TOP 10 · týždeň'));assert(markup.includes('Exact &lt;series&gt;'));assert(!markup.includes('Old 48h'));
 assert((markup.match(/data-film=/g)||[]).length===10);
 assert(markup.includes('https://www.imdb.com/chart/tvmeter/'));
 await detail(0,100);
 assert(calls[0].includes('series=1&index=0&period=week&id=100'));
 assert(article.innerHTML.includes('https://www.imdb.com/title/tt12345678/'));
 mediaWeek=false;data.chart[1]=[{title:'Old 48h',detail:'2026',seeders:42,leechers:0,video_quality:'1080p',audio_quality:'AAC'}];
 await detail(0,null);
 assert(calls[1].includes('series=1&index=0'));
 assert(article.innerHTML.includes('Seeders')&&article.innerHTML.includes('Leechers'));
 assert(article.innerHTML.includes('>42<')&&article.innerHTML.includes('>0<'));
 assert(article.innerHTML.includes('1080p')&&article.innerHTML.includes('AAC'));
 assert(!releaseInfo({video:'<unsafe>'}).value.includes('<unsafe>'));
 console.log('Weekly/48h switching, ranked titles, metadata and exact IMDb link verified.');
})()
`,ctx)})().catch(err=>{console.error(err);process.exit(1)});
