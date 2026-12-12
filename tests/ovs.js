const {chromium}=require('playwright');(async()=>{const b=await chromium.launch(Object.assign(process.env.CHROME_PATH ? { executablePath: process.env.CHROME_PATH } : {}), {executablePath:'/usr/bin/google-chrome',args:['--no-sandbox']});const p=await b.newPage({viewport:{width:1400,height:1000}});const errs=[];p.on('pageerror',e=>errs.push(e.message));
const U = process.env.TRACKER_URL || ('file://' + require('path').resolve(__dirname, '../SMR_Pipeline_Tracker.html'));
await p.goto(U + '#/overview');await p.waitForTimeout(1500);
const cards=async()=>p.$$eval('.kgrid.sm .kc',e=>e.map(x=>x.innerText.replace(/\n/g,' | ').slice(0,90)));
console.log('off',await cards());
await p.click('#ovsig');await p.waitForTimeout(1200);
console.log('on',await cards(), await p.$eval('.stagecol.tot',e=>e.innerText.replace(/\n/g,' | ')), await p.$$eval('a.sgd',e=>e.length));
await p.$eval('#ovsig',e=>e.scrollIntoView());await p.evaluate(()=>window.scrollBy(0,-60));await p.screenshot({path:'/tmp/shots/ovs.png'});
console.log('errors',errs);await b.close();})();
