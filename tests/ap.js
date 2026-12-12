const {chromium}=require('playwright');(async()=>{const b=await chromium.launch(Object.assign(process.env.CHROME_PATH ? { executablePath: process.env.CHROME_PATH } : {}), {executablePath:'/usr/bin/google-chrome',args:['--no-sandbox']});const pg=await b.newPage({viewport:{width:1400,height:1000}});const errs=[];pg.on('pageerror',e=>errs.push(e.message));
const U = process.env.TRACKER_URL || ('file://' + require('path').resolve(__dirname, '../SMR_Pipeline_Tracker.html'));
const go=async(h)=>{await pg.goto(U + ''+h);await pg.waitForTimeout(700);};
await go('#/design/bwrx-300');console.log(await pg.evaluate(()=>{const h=[...document.querySelectorAll('h2')].find(e=>e.textContent.startsWith('Where regulators'));h.scrollIntoView();return h.closest('section').innerText.slice(0,900)}));await pg.screenshot({path:'/tmp/shots/ap_d.png'});
for(const pr of ['PL-OSGE','UK-WYLFA','SE-NORRS','IT-TERRA']){await go('#/project/'+pr);console.log(pr,await pg.$$eval('.dlin',e=>e.map(x=>x.innerText)));}
await go('#/project/PL-OSGE');await (await pg.$('.dlin')).scrollIntoViewIfNeeded();await pg.screenshot({path:'/tmp/shots/ap_p.png'});
await go('#/country/Poland');console.log(await pg.evaluate(()=>{const h=[...document.querySelectorAll('h2')].find(e=>e.textContent==='Designs pursued here');h.scrollIntoView();return h.closest('section').innerText.slice(0,700)}));await pg.screenshot({path:'/tmp/shots/ap_c.png'});
await go('#/method');await pg.evaluate(()=>[...document.querySelectorAll('h3')].find(e=>e.textContent.startsWith('How each country')).scrollIntoView());await pg.screenshot({path:'/tmp/shots/ap_m.png'});
console.log('errors',errs);await b.close();})();
