// The browser capture script on a fake x.com (no network): a manual sync started on /home sees the newest
// bookmarks and stops at stored ones; a capture started on the bookmarks page reports what loaded before it.
// Run: node tests/test_capture.js
const { chromium } = require('playwright');
const fs = require('fs'), path = require('path');
const script = fs.readFileSync(path.join(__dirname, '../scripts/browser/capture_bookmarks.js'), 'utf8');
const page_ = `<body style="margin:0"><a href="/i/bookmarks" id="l">Bookmarks</a><div id="t"></div><script>
let next = 0, busy = false;
async function load() {
  if (busy || next >= 200) return; busy = true;
  const r = await fetch('/i/api/graphql/abc/Bookmarks?c=' + next); await r.json();
  for (let i = next; i < next + 20; i++) t.insertAdjacentHTML('beforeend', '<article style="height:300px"><a href="/a/status/' + (1000 - i) + '"><time>x</time></a></article>');
  next += 20; busy = false;
}
l.onclick = (e) => { e.preventDefault(); history.pushState({}, '', '/i/bookmarks'); load(); };
addEventListener('scroll', () => { if (location.pathname === '/i/bookmarks' && scrollY + innerHeight > document.documentElement.scrollHeight - 400) load(); });
if (location.pathname === '/i/bookmarks') load();
</script></body>`;
const ok = (c, m) => { console.log((c ? 'ok   ' : 'FAIL ') + m); if (!c) process.exitCode = 1; };
(async () => {
  const b = await chromium.launch();
  const run = async (url, known) => {
    const p = await b.newPage();
    await p.route('**/*', (r) => {
      const u = new URL(r.request().url());
      if (!u.pathname.includes('graphql')) return r.fulfill({ contentType: 'text/html', body: page_ });
      const c = +u.searchParams.get('c');
      const e = Array.from({ length: 20 }, (_, i) => ({ tweet_results: { result: { rest_id: String(1000 - c - i), legacy: {} } } }));
      return r.fulfill({ contentType: 'application/json', body: JSON.stringify({ entries: e }) });
    });
    await p.goto(url);
    await p.waitForTimeout(400);
    if (known) await p.evaluate((k) => { window.__cyberbrain_known = k; }, known);
    await p.evaluate(script);
    await p.waitForFunction(() => window.__cyberbrain.status().done, null, { timeout: 40000 });
    const s = await p.evaluate(() => window.__cyberbrain.status());
    await p.close();
    return s;
  };
  const known = Array.from({ length: 170 }, (_, i) => String(970 - i));    // 1000..971 are new
  const [a, c] = await Promise.all([run('https://x.test/home', known), run('https://x.test/i/bookmarks', null)]);
  ok(a.new_count === 30 && a.reached_known && !a.top_missed.length, 'manual sync from /home: all 30 new ones, including the newest');
  ok(a.count < 120, `manual sync stops at stored bookmarks (read ${a.count} of 200)`);
  ok(c.count === 180 && c.top_missed.length === 20, 'started on the bookmarks page: reports the 20 it could not see');
  await b.close();
  console.log(process.exitCode ? 'CAPTURE FAILED' : 'CAPTURE ALL OK');
})();
