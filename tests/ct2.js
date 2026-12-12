const {chromium}=require('playwright');(async()=>{const b=await chromium.launch(Object.assign(process.env.CHROME_PATH ? { executablePath: process.env.CHROME_PATH } : {}), {executablePath:'/usr/bin/google-chrome',args:['--no-sandbox']});const p=await b.newPage({viewport:{width:1400,height:1000}});const errs=[];p.on('pageerror',e=>errs.push(e.message));
const U = process.env.TRACKER_URL || ('file://' + require('path').resolve(__dirname, '../SMR_Pipeline_Tracker.html'));
await p.goto(U + '#/countries');await p.waitForTimeout(1500);
console.log('cards',await p.$$eval('.kgrid.k5c .kc',e=>e.length));
console.log('shaded',await p.$$eval('#map path.tracked',e=>e.length));
await p.screenshot({path:'/tmp/shots/ct2.png',fullPage:false});
await p.click('#map path.tracked',{force:true});await p.waitForTimeout(600);
console.log('drawer open',await p.$eval('#drawer',e=>getComputedStyle(e).display+' '+e.className), p.url().split('#')[1]);
console.log('errors',errs);await b.close();})();
