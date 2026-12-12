const { chromium } = require(process.env.PW_PATH || 'playwright');
const U = process.env.TRACKER_URL || ('file://' + require('path').resolve(__dirname, '../SMR_Pipeline_Tracker.html'));
(async () => {
  const b = await chromium.launch(Object.assign(process.env.CHROME_PATH ? { executablePath: process.env.CHROME_PATH } : {}), { args: ['--no-sandbox'] });
  const p = await b.newPage({ viewport: { width: 1440, height: 900 } });
  const errs = []; p.on('pageerror', e => errs.push(e.message));
  await p.goto(U + '#/orderbook'); await p.waitForTimeout(1500);
  await p.locator('.fchip').first().click(); await p.waitForTimeout(700);
  console.log('open rows', await p.locator('details.odet[open]').count());
  await p.locator('.fleet .fpt').first().click(); await p.waitForTimeout(700);
  console.log('open rows after scatter', await p.locator('details.odet[open]').count());
  await p.locator('.fhead[data-obt="3"]').click(); await p.waitForTimeout(700);
  console.log('rows filtered', await p.locator('details.odet').count());
  console.log('errors', errs); await b.close();
})();
