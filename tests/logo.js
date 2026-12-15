const {chromium,devices}=require('playwright');const D=__dirname+'/../data/';const S=(process.env.OUT||'./shots/');
(async()=>{const b=await chromium.launch();
for(const [opt,n,logo] of [[{viewport:{width:1280,height:900}},'d',''],[{...devices['iPhone 13']},'p','']]){
const ctx=await b.newContext(opt);
await ctx.addInitScript(()=>{const db={collection:()=>({onSnapshot:cb=>{setTimeout(()=>cb({docs:[]}),50);return()=>{}}}),doc:()=>({onSnapshot:cb=>{cb({exists:true,data:()=>({name:'Shamba Yetu Lands',phone:'0711 000 111'})});return()=>{}},set:async()=>{}})};
 window.claude={use:async n=>n==='db'?db:n==='user'?{can:async()=>true,canEdit:async()=>true}:n==='assets'?{upload:async()=>({id:'x'})}:null}});
const p=await ctx.newPage();const errs=[];p.on('pageerror',e=>errs.push(e.message));
await p.goto((process.env.SITE||'http://localhost:8765')+'/#top');await p.waitForTimeout(1200);
await p.screenshot({path:S+n+'Logo1.png',clip:{x:0,y:0,width:opt.viewport?.width||390,height:80}});
if(n==='d'){await p.click('#siteBtn');await p.waitForTimeout(300);await p.screenshot({path:S+'dLogo2.png'})}
console.log(n,errs);await ctx.close()}
await b.close()})();
