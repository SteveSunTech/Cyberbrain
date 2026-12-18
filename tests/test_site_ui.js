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

  // more than one X account: a 收藏账号 filter; one account: no such group
  const accts = await page.evaluate(() => JSON.parse(document.getElementById('data').textContent).accounts || []);
  if (accts.length > 1) {
    check(await page.isVisible('#g-account'), `收藏账号 filter shown (${accts.join(', ')})`);
    const opt = page.locator(`#f-account [data-v="${accts[1]}"]`);
    await opt.click(); await settle();
    const n = await count();
    check(n > 0 && n < total, `picking @${accts[1]} shows only its bookmarks (${n} of ${total})`);
    check((await page.textContent('#title')).includes('@' + accts[1]), 'title names the account');
    await opt.click(); await settle();
    check(await count() === total, 'clicking the account again shows all');
  } else {
    check(!(await page.isVisible('#g-account')), 'one account: no 收藏账号 filter');
  }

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

  // "/" focuses search when not typing; the search bar stays at the top, so it works when scrolled too
  // blur instead of clicking a corner: on macOS the click can land before the reader's close finishes
  await page.evaluate(() => document.activeElement && document.activeElement.blur && document.activeElement.blur());
  await page.evaluate(() => window.scrollTo(0, 0)); await page.waitForTimeout(400);
  await page.keyboard.press('/'); await settle();
  check(await page.evaluate(() => document.activeElement && document.activeElement.id === 'q'), '"/" focuses the search box');
  await page.evaluate(() => document.activeElement.blur());
  await page.evaluate(() => window.scrollTo(0, document.body.scrollHeight)); await page.waitForTimeout(400);
  const sb = await page.locator('#q').boundingBox();
  check(sb && sb.y >= 0 && sb.y < 100, 'search box stays visible at the top when scrolled');
  await page.keyboard.press('/'); await settle();
  check(await page.evaluate(() => document.activeElement && document.activeElement.id === 'q'), '"/" focuses the search box when scrolled');
  await page.evaluate(() => { document.activeElement.blur(); window.scrollTo(0, 0); }); await page.waitForTimeout(300);

  // left filter panel sits beside the cards on a wide screen
  const sideBox = await page.locator('#side').boundingBox(), gridBox = await page.locator('#grid').boundingBox();
  check(sideBox && gridBox && sideBox.x + sideBox.width <= gridBox.x, 'filters are on the left, cards on the right');
  // topic filter: picking one changes the page title and narrows the list
  const t = page.locator('#f-topic [data-k="topic"]:not([disabled])').nth(1);
  if (await t.count()) {
    const name = (await t.locator('.t').textContent()).trim();
    await t.click(); await settle();
    check(await page.textContent('#title') === name && await count() <= total, `topic filter sets the title to "${name}"`);
    await t.click(); await settle();
    check(await page.textContent('#title') === '全部收藏' && await count() === total, 'clicking the topic again goes back to all');
  }
  // year opens its months right under it
  const y = page.locator('#f-year [data-k="year"]:not([disabled])').nth(1);
  if (await y.count()) {
    await y.click(); await settle();
    check(await page.locator('#f-month:not([hidden]) [data-k="month"]').count() > 0, 'picking a year shows its months');
    await y.click(); await settle();
  }
  // list view keeps every item and is remembered
  await page.click('[data-layout="list"]'); await settle();
  check(await page.locator('#grid.list').count() === 1 && await count() === total, 'list view');
  await page.reload(); await settle();
  check(await page.locator('#grid.list').count() === 1, 'list view is remembered after reload');
  await page.click('[data-layout="grid"]'); await settle();
  // cards fill several columns, no card wider than the content area
  check(await page.locator('#grid > .col').count() >= 2, 'cards are laid out in columns');
  // infinite scroll adds more cards
  const before = await page.locator('.card').count();
  if (total > before) {
    await page.evaluate(() => window.scrollTo(0, document.body.scrollHeight)); await page.waitForTimeout(600);
    check(await page.locator('.card').count() > before, 'scrolling down loads more cards');
  }

  // phone: filters hide behind a button and slide in
  await page.setViewportSize({ width: 390, height: 844 }); await page.evaluate(() => window.scrollTo(0, 0)); await settle();
  const vw = await page.evaluate(() => document.documentElement.scrollWidth);
  check(vw <= 390, `phone: nothing wider than the screen (${vw})`);
  await page.click('#fbtn'); await settle();
  check(await page.locator('#side.open').count() === 1, 'phone: 筛选 button opens the filter panel');
  await page.keyboard.press('Escape'); await settle();
  check(await page.locator('#side.open').count() === 0, 'phone: Escape closes the filter panel');

  check(errors.length === 0, `no JavaScript errors (${errors.join(' | ')})`);
  await browser.close();
  console.log(fails.length ? `\n${fails.length} FAILED` : '\nUI ALL OK');
  process.exit(fails.length ? 1 : 0);
})();
