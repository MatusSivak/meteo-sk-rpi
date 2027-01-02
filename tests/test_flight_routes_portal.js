const fs=require('fs'),vm=require('vm'),assert=require('assert'),path=require('path');
const stub={addEventListener(){},querySelector(){return null},classList:{toggle(){}}};
const ctx={console,assert,window:{addEventListener(){}},document:{body:stub,querySelector(){return stub},addEventListener(){}},setTimeout(){},clearTimeout(){},setInterval(){}};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(path.join(__dirname,'../meteo_sk/portal.js'),'utf8').replace(/start\(\);\s*$/,''),ctx);
vm.runInContext(`
const d={center:[48.15,17.1],range:60,age:3,planes:[
 {call:'ABC1',lat:48.15,lon:17.1,heading:80,dist_km:0,route:{origin:'BTS',dest:'VIE',airline:'Example',origin_leg:[10,5],dest_leg:[-200,400]}},
 {call:'ABC2',lat:48.17,lon:17.12,heading:80,dist_km:2,route:{origin:'BTS',dest:'VIE',origin_leg:[10,5],dest_leg:null}},
 {call:'ABC3',lat:48.16,lon:17.11,heading:80,dist_km:1,route:{origin:'BTS',dest:'VIE',via_airport:true,origin_leg:[10,5],dest_leg:[-100,200]}},
 {call:'ABC4',lat:50.15,lon:17.1,heading:80,dist_km:200,route:{origin_leg:[10,5],dest_leg:[-100,200]}},
 {call:'ABC5',lat:48.16,lon:17.15,heading:80,dist_km:4,on_ground:true,route:{origin_leg:[10,5],dest_leg:[-100,200]}}
]};
let markup=flights(d).value;
assert.strictEqual((markup.match(/data-route-leg="origin"/g)||[]).length,2);
assert.strictEqual((markup.match(/data-route-leg="destination"/g)||[]).length,1);
assert(markup.includes('stroke-dasharray="5 5"'));
assert(markup.includes('stroke-dasharray="none"'));
assert(markup.includes('clip-path="url(#flight-scope-clip)"'));
assert(markup.includes('Orientačná trasa'));
selectedFlight='ABC2';
markup=flights(d).value;
assert(markup.includes('stroke="#ffcd76"'));
assert(markup.includes('ABC2'));
console.log('Flight routes: solid, dashed, clip, selected, missing, out-of-range, via and ground verified.');
`,ctx);
