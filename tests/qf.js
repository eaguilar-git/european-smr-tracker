// Quick look on Designs, Projects and Countries; design filter on Designs and Order book; project filter on Projects.
const { chromium } = require(process.env.PW_PATH || 'playwright');
const U = process.env.TRACKER_URL || ('file://' + require('path').resolve(__dirname, '../SMR_Pipeline_Tracker.html'));
(async () => {
  const b = await chromium.launch(Object.assign(process.env.CHROME_PATH ? { executablePath: process.env.CHROME_PATH } : {}), { args: ['--no-sandbox'] });
  const p = await b.newPage({ viewport: { width: 1440, height: 900 } });
  const errs = []; p.on('pageerror', e => errs.push(e.message));
  const must = (ok, what) => { if (!ok) errs.push('check failed: ' + what); };
  await p.goto(U + '#/designs'); await p.waitForTimeout(800);
  await p.fill('#qf', 'bwrx'); await p.waitForTimeout(200); await p.click('#qfs [data-k]'); await p.waitForTimeout(300);
  must(await p.$('#qfo .brief'), 'design summary shown');
  await p.selectOption('#gd', { label: 'BWRX-300' }); await p.waitForTimeout(400);
  must((await p.$$('tr.dtr')).length === 1, 'design filter leaves one row');
  await p.click('#gclear'); await p.waitForTimeout(300);
  await p.goto(U + '#/projects'); await p.waitForTimeout(800);
  must(await p.$('#gj'), 'project filter present');
  await p.fill('#qf', 'poland'); await p.waitForTimeout(200); await p.keyboard.press('Enter'); await p.waitForTimeout(300);
  must((await p.$eval('#qfo h3', e => e.textContent)) === 'Poland', 'country summary on projects page');
  const id = await p.$eval('tr[data-href]', tr => decodeURIComponent(tr.dataset.href.split('/').pop()));
  await p.selectOption('#gj', id); await p.waitForTimeout(400);
  must((await p.$$('tr[data-href]')).length === 1, 'project filter leaves one row');
  await p.click('#gclear'); await p.waitForTimeout(300);
  await p.goto(U + '#/orderbook'); await p.waitForTimeout(800);
  must(await p.$('#gd'), 'design filter on order book');
  await p.selectOption('#gd', { label: 'BWRX-300' }); await p.waitForTimeout(400); await p.screenshot({ path: '/tmp/shots/qf1.png' });
  await p.click('#gclear'); await p.waitForTimeout(300);
  console.log('errors', errs); await b.close();
})();
