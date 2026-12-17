// End-to-end checks of the learning site in a real browser.
// Usage: node tests/test_site_ui.js <path to 03_Output/site/index.html>
// Every check that fails is listed; exit code 1 if any failed.
const { chromium } = require('playwright');
const file = process.argv[2];
if (!file) { console.error('usage: node tests/test_site_ui.js <site/index.html>'); process.exit(2); }

(async () => {
  const browser = await chromium.launch(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {});
  const page = await browser.newPage({ viewport: { width: 1300, height: 900 } });
  const errors = [];
  page.on('pageerror', (e) => errors.push(e.message));
  const fails = [];
  const check = (ok, what) => { if (!ok) fails.push(what); console.log(`${ok ? 'ok  ' : 'FAIL'} ${what}`); };
  const count = async () => Number(((await page.textContent('#count')) || '').replace(/\D/g, ''));
  const settle = () => page.waitForTimeout(250);

  await page.goto('file://' + file);
  await settle();
  const total = await count();
  check(total > 0, `site lists bookmarks (${total})`);

  // search: typing filters, Backspace edits, the clear (x) button empties and restores the list
  await page.click('#q');
  await page.keyboard.type('zzzz-no-such-word');
  await settle();
  check(await count() === 0, 'search with no match shows 0');
  await page.keyboard.press('Backspace');
  await settle();
  check(await page.inputValue('#q') === 'zzzz-no-such-wor', 'Backspace deletes one character');
  for (let i = 0; i < 20; i++) await page.keyboard.press('Backspace');
  await settle();
  check(await page.inputValue('#q') === '' && await count() === total, 'Backspace to empty restores full list');
  await page.fill('#q', 'zzzz');
  await settle();
  const box = await page.locator('#q').boundingBox();
  let cleared = false;
  for (const dx of [14, 18, 22, 26, 30]) {
    await page.mouse.click(box.x + box.width - dx, box.y + box.height / 2);
    await settle();
    if (await page.inputValue('#q') === '') { cleared = true; break; }
  }
  check(cleared && await count() === total, 'clear (x) button in the search box empties it');
  await page.fill('#q', 'zzzz');
  await settle();
  await page.keyboard.press('Escape');
  await settle();
  check(await page.inputValue('#q') === '' && await count() === total, 'Escape in the search box clears it');
  await page.fill('#q', 'zzzz');
  await settle();
  const chip = page.locator('#active [data-clear="q"]');
  check(await chip.count() === 1, 'active search shows a removable chip');
  if (await chip.count()) { await chip.click(); await settle(); }
  check(await page.inputValue('#q') === '' && await count() === total, 'removing the search chip clears the box');

  // grade filter chip toggles on and off
  const g = page.locator('[data-k="grade"]:not([disabled])').nth(1);
  if (await g.count()) {
    await g.click(); await settle();
    const n = await count();
    check(n > 0 && n <= total, `grade filter narrows the list (${n})`);
    await g.click(); await settle();
    check(await count() === total, 'clicking the grade chip again removes the filter');
  }

  // sort buttons all work
  for (const s of await page.locator('#sort [data-k="sort"]').all()) {
    await s.click(); await settle();
    check(await count() === total, `sort "${(await s.textContent()).trim()}" keeps every item`);
  }

  // reader opens, arrows move, Escape closes
  const card = page.locator('.card').first();
  await card.click(); await settle();
  check(await page.locator('#reader[open]').count() === 1, 'clicking a card opens the reader');
  await page.keyboard.press('ArrowRight'); await settle();
  await page.keyboard.press('Escape'); await settle();
  check(await page.locator('#reader[open]').count() === 0, 'Escape closes the reader');

  // "/" focuses search when not typing
  // blur instead of clicking a corner: on macOS the click can land before the reader's close finishes
  await page.evaluate(() => document.activeElement && document.activeElement.blur && document.activeElement.blur());
  // at the top "/" goes to the main search box; scrolled down (reader closing can leave the page scrolled,
  // as on the macOS runner) it goes to the sticky mini bar's box instead
  await page.evaluate(() => window.scrollTo(0, 0)); await page.waitForTimeout(400);
  await page.keyboard.press('/'); await settle();
  check(await page.evaluate(() => document.activeElement && document.activeElement.id === 'q'), '"/" focuses the search box');
  await page.evaluate(() => document.activeElement.blur());
  await page.evaluate(() => window.scrollTo(0, document.body.scrollHeight)); await page.waitForTimeout(400);
  await page.keyboard.press('/'); await settle();
  check(await page.evaluate(() => document.activeElement && document.activeElement.id === (document.querySelector('#mini').classList.contains('show') ? 'q2' : 'q')),
        '"/" focuses the visible search box when scrolled');

  check(errors.length === 0, `no JavaScript errors (${errors.join(' | ')})`);
  await browser.close();
  console.log(fails.length ? `\n${fails.length} FAILED` : '\nUI ALL OK');
  process.exit(fails.length ? 1 : 0);
})();
