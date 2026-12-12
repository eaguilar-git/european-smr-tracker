const { chromium } = require(process.env.PW_PATH || 'playwright');
const U = process.env.TRACKER_URL || ('file://' + require('path').resolve(__dirname, '../SMR_Pipeline_Tracker.html'));
(async () => {
  const b = await chromium.launch(Object.assign(process.env.CHROME_PATH ? { executablePath: process.env.CHROME_PATH } : {}), { args: ['--no-sandbox'] });
  const p = await b.newPage({ viewport: { width: 1440, height: 900 } });
  const errs = []; p.on('pageerror', e => errs.push(e.message));
  for (const h of ['#/overview', '#/design/bwrx-300', '#/design/rr-smr', '#/updates', '#/project/wylfa', '#/country/Poland']) {
    await p.goto(U + '' + h); await p.waitForTimeout(800);
    const r = await p.$$eval('.scroll3', ws => ws.map(w => { const rs = w.matches('.tblwrap') ? [...w.querySelectorAll('tbody tr')] : [...w.children]; const bb = w.getBoundingClientRect().bottom; return rs.length + ':' + rs.filter(x => x.getBoundingClientRect().bottom <= bb + 2).length + (w.scrollHeight > w.clientHeight ? 's' : ''); }));
    const full = await p.$$eval('.list:not(.scroll3)', x => x.map(e => e.children.length));
    console.log(h, JSON.stringify(r), 'full', JSON.stringify(full));
  }
  await p.goto(U + '#/design/bwrx-300'); await p.waitForTimeout(800); await p.screenshot({ path: '/tmp/shots/s4.png', fullPage: true });
  console.log('errors', errs); await b.close();
})();
