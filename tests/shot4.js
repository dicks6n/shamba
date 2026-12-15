const {chromium,devices}=require('playwright');const fs=require('fs');
const D=__dirname+'/../data/';const S=(process.env.OUT||'./shots/');
const land=JSON.parse(fs.readFileSync(D+'samples.json'));const s2=JSON.parse(fs.readFileSync(D+'samples2.json'));
land['sample-kitengela'].review='verified';land['sample-kitengela'].checks={visit:'2026-12-10',search:'2026-12-11',docs:'2026-12-11',kyc:'2026-12-12'};land['sample-kitengela'].verifiedBy='J. Wanjiru';
land['sample-limuru'].review='pending';land['sample-limuru'].checks={visit:'2026-12-12'};
const map={e51f5fd2f538601a6a3072bd1d6ca97e:'kitengela','28e2340d74d73040cfadc574c617f28e':'kajiado1','3835220f3bcead6c6fef320b580be3bf':'kiambutea','556351a2cb4770377f108e0ce22c2e1f':'teacc0','b1be7c35e85b0e2f3db7455de32e4857':'maimahiu','86941620a4a904ab4b95b71bf525e42a':'maizebeans','627bbeddd0b563a75439541ef312051c':'machakos','57ce442ddd3e2baedbde56c3828a6cdd':'mara','5746c7416f21ec880ce047c22eb4caa4':'tigoni'};
const admin=process.argv[2]==='admin';
(async()=>{const b=await chromium.launch();
for(const [opt,n] of [[{viewport:{width:1280,height:900}},'d'],[{...devices['iPhone 13']},'p']]){
const ctx=await b.newContext(opt);
await ctx.route('**/_blob/*',r=>{const id=r.request().url().split('/').pop();const f=map[id];f?r.fulfill({path:D+'../photos/'+f+'.jpg',contentType:'image/jpeg'}):r.fulfill({status:404})});
await ctx.addInitScript(([cols,admin])=>{const mk=o=>Object.entries(o).map(([id,d])=>({id,exists:true,data:()=>d,metadata:{fromCache:false}}));
 const coll=name=>({onSnapshot:cb=>{setTimeout(()=>cb({docs:mk(cols[name]||{}),metadata:{fromCache:false}}),50);return()=>{}},doc:()=>({id:'x',set:async()=>{}})});
 const db={collection:coll,doc:()=>({onSnapshot:cb=>{cb({exists:true,data:()=>({name:'Shamba Yetu Lands',phone:'0711 000 111'})});return()=>{}},update:async()=>{},delete:async()=>{},set:async()=>{}})};
 window.claude={use:async n=>n==='db'?db:n==='user'?{can:async()=>admin,canEdit:async()=>admin}:null}},[{listings:land,produce:s2.produce,pools:s2.pools,orders:{o1:{kind:'basket',items:[{id:'sample-potatoes',crop:'Potatoes',unit:'bag (50 kg)',qty:20,price:2600}],total:52000,btype:'school',org:'Kitengela Boys',mode:'gate',county:'Kajiado',place:'Main gate',date:'2026-12-18',freq:'Every week',pay:'Invoice or LPO',name:'Bursar',phone:'0711222333',status:'pending',created:1}},transporters:{t1:{name:'Kamau Transport',phone:'0722000000',type:'Canter (3 to 5 tonnes)',cap:5,county:'Nyandarua',town:'Njabini',routes:'Nyandarua to Nairobi',status:'pending',checks:{logbook:'2026-12-14'}}}},admin]);
const p=await ctx.newPage();const errs=[];p.on('pageerror',e=>errs.push(e.message));
await p.goto((process.env.SITE||'http://localhost:8765')+'/#farmproduce');await p.waitForTimeout(1800);
await p.screenshot({path:S+n+'S1.png'});
await p.click('[data-aq="sample-potatoes"] [data-inc]');await p.click('[data-aq="sample-onions"] [data-inc]');await p.click('[data-aq="sample-onions"] [data-inc]');await p.waitForTimeout(400);
await p.screenshot({path:S+n+'S2.png'});
await p.evaluate(()=>location.hash='#buyers');await p.waitForTimeout(500);await p.screenshot({path:S+n+'S3.png'});
await p.click('[data-btype="school"]');await p.waitForTimeout(500);await p.selectOption('#kCounty','Kajiado');await p.fill('#kOrg','Kitengela Boys');await p.fill('#kAddr','Main gate');await p.fill('#kName','Bursar');await p.fill('#kPhone','0711222333');await p.waitForTimeout(300);
await p.screenshot({path:S+n+'S4.png'});
const href=await p.getAttribute('#kSend','href');
await p.evaluate(()=>document.querySelector('#dCart .db').scrollTop=9999);await p.waitForTimeout(200);await p.screenshot({path:S+n+'S5.png'});
await p.click('#dCart .x');await p.evaluate(()=>location.hash='#haul');await p.waitForTimeout(500);await p.screenshot({path:S+n+'S6.png'});
await p.click('#truckBtn');await p.waitForTimeout(400);await p.screenshot({path:S+n+'S7.png'});await p.click('#dTruck .x');
await p.evaluate(()=>document.querySelector('#dropoffs').scrollIntoView());await p.selectOption('#gCounty','Nairobi');await p.waitForTimeout(300);await p.screenshot({path:S+n+'S8.png'});
if(admin){await p.evaluate(()=>document.querySelector('#desk').scrollIntoView());await p.waitForTimeout(300);await p.screenshot({path:S+n+'S9.png'})}
console.log(decodeURIComponent(href||'').slice(0,700));
console.log(n,admin,await p.evaluate(()=>document.documentElement.scrollWidth),errs,await p.evaluate(()=>document.querySelectorAll('#produceCards .card').length),await p.evaluate(()=>document.querySelectorAll('#gStages option').length));await ctx.close()}
await b.close()})();
