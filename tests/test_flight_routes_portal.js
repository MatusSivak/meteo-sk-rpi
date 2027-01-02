const fs=require('fs'),vm=require('vm'),assert=require('assert'),path=require('path');
const stub={addEventListener(){},querySelector(){return null},classList:{toggle(){}}};
const ctx={console,assert,window:{addEventListener(){}},document:{body:stub,querySelector(){return stub},addEventListener(){}},setTimeout(){},clearTimeout(){},setInterval(){}};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(path.join(__dirname,'../meteo_sk/portal.js'),'utf8').replace(/start\(\);\s*$/,''),ctx);
vm.runInContext(`
const d={center:[48.15,17.1],range:60,age:3,planes:[
 {call:'ABC1',lat:48.15,lon:17.1,heading:314,dist_km:0,observed:[[48.12,17.2],[48.13,17.15],[48.15,17.1]],predicted:[-15,15],route:{origin:'BTS',dest:'VIE',airline:'Example'}},
 {call:'ABC2',lat:48.17,lon:17.12,heading:0,dist_km:2,observed:[[48.16,17.12],[48.17,17.12]],predicted:[0,20]},
 {call:'ABC3',lat:48.16,lon:17.11,heading:null,dist_km:1,observed:[]},
 {call:'ABC4',lat:50.15,lon:17.1,heading:80,dist_km:200,observed:[[48.15,17.1],[50.15,17.1]],predicted:[50,20]},
 {call:'ABC5',lat:48.16,lon:17.15,heading:80,dist_km:4,on_ground:true,observed:[[48.15,17.1],[48.16,17.15]],predicted:[50,20]}
]};
let markup=flights(d).value;
assert.strictEqual((markup.match(/data-track-leg="observed"/g)||[]).length,3);
assert.strictEqual((markup.match(/data-track-leg="prediction"/g)||[]).length,2);
assert(markup.includes('stroke-dasharray="5 5"'));
assert(markup.includes('stroke-dasharray="none"'));
assert(markup.includes('clip-path="url(#flight-scope-clip)"'));
assert(markup.includes('Stopa 5 min'));
assert(markup.includes('Predpoklad 2 min'));
assert(markup.includes('BTS → VIE'));
assert(!markup.includes('rotate(null)'));
assert(!markup.includes('data-route-leg'));
for(const degrees of [0,45,90,135,180,225,270,314]){
 d.planes[0].heading=degrees;
 assert(flights(d).value.includes('data-flight-heading="'+degrees+'"'));
}
selectedFlight='ABC2';
markup=flights(d).value;
assert(markup.includes('Kurz 000°'));
assert(markup.includes('ABC2'));
console.log('Real observed track, predicted 2 min, clipping, orientation, selected, missing, out-of-range and ground verified.');
`,ctx);
