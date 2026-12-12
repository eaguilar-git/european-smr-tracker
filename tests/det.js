const { chromium } = require('playwright');
const U = process.env.TRACKER_URL || ('file://' + require('path').resolve(__dirname, '../SMR_Pipeline_Tracker.html'));
(async () => {
  const b = await chromium.launch(Object.assign(process.env.CHROME_PATH ? { executablePath: process.env.CHROME_PATH } : {}), {}); const pg = await b.newPage({ viewport: { width: 1400, height: 1000 } });
  const errors = []; pg.on('pageerror', e => errors.push(e.message));
  await pg.goto(U + '#/project/SE-STUD'); await pg.waitForTimeout(800);
  if (!(await pg.$('.ladl li.lx'))) { await pg.goto(U + '#/projects'); await pg.waitForTimeout(500); const h = await pg.$eval('tr[data-href]', t => t.dataset.href); await pg.goto(U + '' + h); await pg.waitForTimeout(800); }
  const lis = await pg.$$('.ladl li.lx'); console.log('clickable items', lis.length);
  for (const i of [0, 1]) { await lis[i].click(); }
  const fin = await pg.$$('.kc.lad'); const fl = await fin[1].$$('li.lx'); for (const l of fl) await l.click();
  const ll = await fin[2].$$('li.lx'); await ll[0].click(); await ll[1].click();
  console.log('open', await pg.$$eval('.ladl li.ldet:not([hidden])', x => x.map(e => e.innerText.slice(0, 90))));
  await pg.screenshot({ path: '/tmp/rev/det_proj.png', fullPage: false, clip: { x: 0, y: 300, width: 1400, height: 700 } });
  await lis[0].click(); console.log('after close', await pg.$$eval('.ladl li.ldet:not([hidden])', x => x.length));
  await pg.goto(U + '#/design/bwrx-300'); await pg.waitForTimeout(800);
  const seg = await pg.$$('.rtrk span[data-det]'); console.log('rtrk segs', seg.length); if (seg.length) { await seg[1].click(); console.log(await pg.$eval('.xdet:not([hidden])', e => e.innerText)); }
  const ap = await pg.$$('.apl li[data-det]'); console.log('apl', ap.length);
  if (ap.length) { await ap[0].click(); console.log(await pg.$$eval('.xdet:not([hidden])', x => x.map(e => e.innerText.slice(0, 120)))); }
  await pg.screenshot({ path: '/tmp/rev/det_des.png', fullPage: true });
  await pg.goto(U + '#/countries'); await pg.waitForTimeout(800);
  const row = await pg.$('tr[data-cside], tr.click'); if (row) { await row.click(); await pg.waitForTimeout(600); const a2 = await pg.$$('#drawer .apl li[data-det]'); console.log('drawer apl', a2.length); if (a2.length) { await a2[0].click(); console.log('drawer open still', await pg.$eval('#drawer', d => d.classList.contains('open')), await pg.$$eval('#drawer .xdet:not([hidden])', x => x.length)); } }
  console.log('errors', errors); await b.close();
})();
