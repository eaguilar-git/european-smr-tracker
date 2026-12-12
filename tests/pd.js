const { chromium } = require(process.env.PW_PATH || 'playwright');
const U = process.env.TRACKER_URL || ('file://' + require('path').resolve(__dirname, '../SMR_Pipeline_Tracker.html'));
(async () => {
  const b = await chromium.launch(Object.assign(process.env.CHROME_PATH ? { executablePath: process.env.CHROME_PATH } : {}), { args: ['--no-sandbox'] });
  const p = await b.newPage({ viewport: { width: 1440, height: 900 } });
  const errs = []; p.on('pageerror', e => errs.push(e.message));
  await p.goto(U + '#/design/rr-smr'); await p.waitForTimeout(1000);
  console.log(await p.$$eval('#main h2', x => x.map(e => e.textContent)));
  await p.screenshot({ path: '/tmp/shots/pd.png', fullPage: true });
  await p.goto(U + '#/designs'); await p.waitForTimeout(800);
  await p.click('#dr-bwrx-300'); await p.waitForTimeout(500);
  await p.screenshot({ path: '/tmp/shots/pd2.png' });
  console.log('errors', errs); await b.close();
})();
