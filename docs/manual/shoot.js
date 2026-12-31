// 把 index.html 的每一段截成一张图，给 GitHub 上的说明书用。需要 playwright。
const { chromium } = require('playwright');
const path = require('path');
(async () => {
  const b = await chromium.launch();
  const p = await b.newPage({ viewport: { width: 960, height: 900 }, deviceScaleFactor: 2 });
  await p.goto('file://' + path.join(__dirname, 'index.html'));
  await p.evaluate(() => document.fonts.ready);
  await p.waitForTimeout(800);
  await p.locator('header').screenshot({ path: path.join(__dirname, '00-cover.png') });
  const ids = await p.$$eval('section', (s) => s.map((x) => x.id));
  for (const [i, id] of ids.entries()) {
    await p.locator('#' + id).screenshot({ path: path.join(__dirname, String(i + 1).padStart(2, '0') + '-' + id + '.png') });
  }
  await b.close();
})();
