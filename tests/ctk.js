const { chromium } = require(process.env.PW_PATH || 'playwright');
const U = process.env.TRACKER_URL || ('file://' + require('path').resolve(__dirname, '../SMR_Pipeline_Tracker.html'));
(async () => {
  const b = await chromium.launch(Object.assign(process.env.CHROME_PATH ? { executablePath: process.env.CHROME_PATH } : {}), { args: ['--no-sandbox'] });
  const p = await b.newPage({ viewport: { width: 1440, height: 1000 } });
  const errs = []; p.on('pageerror', e => errs.push(e.message));
  await p.goto(U + '#/countries'); await p.waitForTimeout(1200);
  await p.screenshot({ path: '/tmp/shots/ctk1.png' });
  await p.selectOption('#gc', 'Poland'); await p.waitForTimeout(800);
  await p.screenshot({ path: '/tmp/shots/ctk2.png' });
  console.log('h1', await p.$eval('h1', e => e.textContent));
  await p.setViewportSize({ width: 420, height: 1600 }); await p.waitForTimeout(500); await p.screenshot({ path: '/tmp/shots/ctk3.png' });
  console.log('errors', errs); await b.close();
})();
