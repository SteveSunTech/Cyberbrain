/* Cyberbrain · capture the author's own thread under bookmarked posts.
 *
 * Bookmark responses only carry the first tweet of a thread. The agent injects
 * this file with the browser tool's JavaScript runner on any x.com page of the
 * user's own logged-in tab, then calls:
 *   window.__cbThreads.run([["<id>", "<username>"], ...])
 *   window.__cbThreads.status()  -> {total, done, current, captured, errors}
 *   window.__cbThreads.save()    -> downloads cyberbrain-threads-<ts>.json
 * For each post it moves the page to /<username>/status/<id> inside the same
 * app (no reload, so the hook stays), keeps every tweet the TweetDetail GraphQL
 * response returns, and scrolls a little so later parts of the thread load.
 * Read-only: it never posts, likes, deletes or calls a write endpoint.
 */
(() => {
  if (window.__cbThreads && window.__cbThreads.version) return window.__cbThreads.status();
  const byFocal = {};                 // focal id -> {tweet id -> raw GraphQL result}
  let current = null, total = 0, done = 0, running = false;
  const errors = [];
  const WAIT_MS = 8000, SCROLLS = 4, STEP_MS = 1300;

  function unwrap(r) { while (r && !r.legacy && (r.tweet || r.result)) r = r.tweet || r.result; return r; }
  function collect(json) {
    if (!current) return;
    const bucket = byFocal[current] || (byFocal[current] = {});
    (function walk(o) {
      if (!o || typeof o !== 'object') return;
      if (Array.isArray(o)) { o.forEach(walk); return; }
      if (o.tweet_results && o.tweet_results.result) {
        const t = unwrap(o.tweet_results.result);
        const id = t && (t.rest_id || (t.legacy && t.legacy.id_str));
        if (id && !bucket[id]) bucket[id] = o.tweet_results.result;
      }
      for (const k in o) walk(o[k]);
    })(json);
  }
  const isDetail = (url) => /\/graphql\/[^/]+\/TweetDetail/.test(String(url));
  const origFetch = window.fetch;
  window.fetch = async function (...args) {
    const res = await origFetch.apply(this, args);
    try { const url = args[0] && (args[0].url || args[0]); if (isDetail(url)) res.clone().json().then(collect).catch(() => {}); } catch (e) {}
    return res;
  };
  const origOpen = XMLHttpRequest.prototype.open;
  XMLHttpRequest.prototype.open = function (method, url, ...rest) {
    if (isDetail(url)) this.addEventListener('load', function () { try { collect(JSON.parse(this.responseText)); } catch (e) {} });
    return origOpen.call(this, method, url, ...rest);
  };
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

  async function one(id, user) {
    current = id;
    byFocal[id] = byFocal[id] || {};
    history.pushState({}, '', `/${user}/status/${id}`);
    dispatchEvent(new PopStateEvent('popstate', { state: {} }));
    const t0 = Date.now();
    while (!byFocal[id][id] && Date.now() - t0 < WAIT_MS) await sleep(300);
    if (!byFocal[id][id]) { errors.push({ id, error: 'no TweetDetail response' }); return; }
    for (let i = 0; i < SCROLLS; i++) { window.scrollBy(0, window.innerHeight * 1.5); await sleep(STEP_MS); }
  }

  window.__cbThreads = {
    version: 1,
    status: () => ({ total, done, current, running, captured: Object.keys(byFocal).filter((k) => byFocal[k][k]).length, errors }),
    run: (list) => {
      if (running) return window.__cbThreads.status();
      total = list.length; done = 0; running = true;
      (async () => {
        for (const [id, user] of list) {
          try { await one(String(id), user || 'i'); } catch (e) { errors.push({ id, error: String(e) }); }
          done += 1;
          await sleep(800 + Math.random() * 700);
        }
        running = false; current = null;
      })();
      return window.__cbThreads.status();
    },
    save: () => {
      const out = {};
      for (const k in byFocal) out[k] = Object.values(byFocal[k]);
      const name = `cyberbrain-threads-${new Date().toISOString().replace(/[:.]/g, '-')}.json`;
      const a = document.createElement('a');
      a.href = URL.createObjectURL(new Blob([JSON.stringify(out)], { type: 'application/json' }));
      a.download = name; document.body.appendChild(a); a.click(); a.remove();
      return { file: name, posts: Object.keys(out).length };
    },
    _collect: collect, _setCurrent: (id) => { current = id; },
  };
  return window.__cbThreads.status();
})();
