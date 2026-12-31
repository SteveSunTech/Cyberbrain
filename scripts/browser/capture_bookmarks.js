/* Cyberbrain · capture X bookmarks from the user's own logged-in x.com tab.
 *
 * The agent injects this file with the browser tool's JavaScript runner on
 * https://x.com/i/bookmarks. It does what twitter-web-exporter does, without
 * installing an extension:
 *   1. hooks fetch/XHR in the page and keeps every tweet the Bookmarks
 *      GraphQL timeline returns (the same responses the page renders);
 *   2. scrolls the page until no new bookmarks arrive;
 *   3. saves everything as one JSON file to the Downloads folder.
 * It reads only what the page already loads for its owner. It never posts,
 * likes, deletes or calls any write endpoint.
 *
 * Two ways to run it:
 *   - everything (first import): inject on https://x.com/i/bookmarks.
 *   - only what is new (manual sync): first run the line that `xbrain capture-known` prints
 *     (window.__cyberbrain_known = [ids already stored]), then inject this file on https://x.com/home.
 *     It opens the bookmarks page itself, inside the same page, so the hook sees the newest bookmarks
 *     too, and stops once it has scrolled past 20 stored bookmarks in a row.
 *
 * Agent API (poll with the JS runner):
 *   window.__cyberbrain.status()   -> {count, new_count, reached_known, top_missed, scrolling, done, stalls, last_new_at, viewer}
 *     new_count, reached_known: only with __cyberbrain_known. reached_known = false when done means the
 *     capture is not complete: there may be new bookmarks further down.
 *     top_missed: ids that were already on screen before the hook was in place and never came through it.
 *     viewer = {id, handle}: the X account logged in on this tab, i.e. whose bookmarks these are.
 *     With more than one X account, check it before saving: `xbrain import-capture` refuses a file
 *     whose viewer is not the account it is importing for.
 *   window.__cyberbrain.save()     -> downloads cyberbrain-bookmarks-<ts>.json, returns file name
 *   window.__cyberbrain.stop()
 * Injected on the bookmarks page itself, the newest ~20 bookmarks may have loaded before the hook was in
 * place: top_missed lists them. Inject on https://x.com/home instead to get them. Import dedupes by id.
 */
(() => {
  if (window.__cyberbrain && window.__cyberbrain.version) return window.__cyberbrain.status();
  const items = new Map();               // id -> raw GraphQL tweet result, newest first
  let stalls = 0, scrolling = false, done = false, lastNewAt = Date.now(), timer = null;
  const MAX_STALLS = 8, STEP_MS = 1200, STOP_AFTER_KNOWN = 20;
  const known = new Set((window.__cyberbrain_known || []).map(String));
  const incremental = known.size > 0;
  const alias = new Set();               // ids of the originals inside captured retweets (what the page links to)
  let knownRun = 0, reachedKnown = false;
  const onBookmarks = () => /^\/i\/bookmarks/.test(location.pathname);
  const onScreen = () => [...document.querySelectorAll('article')].map((a) => {
    const t = a.querySelector('a[href*="/status/"] time');
    const m = t && (t.closest('a').getAttribute('href') || '').match(/\/status\/(\d+)/);
    return m && m[1];
  }).filter(Boolean);
  const topIds = onBookmarks() ? onScreen() : [];
  const topMissed = () => topIds.filter((id) => !items.has(id) && !alias.has(id) && !known.has(id));

  function idOf(r) {
    let t = r;
    while (t && !t.legacy && (t.tweet || t.result)) t = t.tweet || t.result;
    return t && (t.rest_id || (t.legacy && t.legacy.id_str));
  }
  function collect(json) {
    const before = items.size;
    (function walk(o) {
      if (!o || typeof o !== 'object') return;
      if (Array.isArray(o)) { o.forEach(walk); return; }
      if (o.tweet_results && o.tweet_results.result) {
        const id = idOf(o.tweet_results.result);
        if (id && !items.has(id)) {
          items.set(id, o.tweet_results.result);
          const rt = JSON.stringify(o.tweet_results.result).match(/"retweeted_status_result":\{"result":\{.*?"rest_id":"(\d+)"/);
          if (rt) alias.add(rt[1]);
          knownRun = known.has(id) ? knownRun + 1 : 0;
          if (incremental && knownRun >= Math.min(STOP_AFTER_KNOWN, known.size)) reachedKnown = true;
        }
        return;                            // quoted tweets live inside the result; keep them nested
      }
      for (const k in o) walk(o[k]);
    })(json);
    if (items.size > before) { lastNewAt = Date.now(); stalls = 0; }
  }
  const newCount = () => [...items.keys()].filter((id) => !known.has(id)).length;
  function viewer() {
    let id = null, handle = null;
    try {
      const m = decodeURIComponent(document.cookie).match(/(?:^|;\s*)twid="?u=(\d+)/);
      if (m) id = m[1];
    } catch (e) {}
    try {
      const a = document.querySelector('a[data-testid="AppTabBar_Profile_Link"]');
      const h = a && (a.getAttribute('href') || '').replace(/^\//, '').split(/[/?#]/)[0];
      if (h) handle = h;
      if (!handle) {
        const b = document.querySelector('[data-testid="SideNav_AccountSwitcher_Button"]');
        const t = b && (b.textContent || '').match(/@([A-Za-z0-9_]{1,15})/);
        if (t) handle = t[1];
      }
    } catch (e) {}
    return { id, handle };
  }
  const isBookmarks = (url) => /\/graphql\/[^/]+\/Bookmark/.test(String(url));

  const origFetch = window.fetch;
  window.fetch = async function (...args) {
    const res = await origFetch.apply(this, args);
    try {
      const url = args[0] && (args[0].url || args[0]);
      if (isBookmarks(url)) res.clone().json().then(collect).catch(() => {});
    } catch (e) {}
    return res;
  };
  const origOpen = XMLHttpRequest.prototype.open;
  XMLHttpRequest.prototype.open = function (method, url, ...rest) {
    if (isBookmarks(url)) {
      this.addEventListener('load', function () {
        try { collect(JSON.parse(this.responseText)); } catch (e) {}
      });
    }
    return origOpen.call(this, method, url, ...rest);
  };

  function tick() {
    if (!scrolling) return;
    if (reachedKnown) { scrolling = false; done = true; return; }
    const h = document.documentElement.scrollHeight;
    window.scrollTo(0, h);
    stalls += 1;                           // reset by collect() when new items arrive
    if (stalls >= MAX_STALLS) { scrolling = false; done = true; return; }
    timer = setTimeout(tick, STEP_MS);
  }

  window.__cyberbrain = {
    version: 3,
    viewer,
    status: () => {
      const now = viewer();
      const changed = !!(startViewer.id && now.id && startViewer.id !== now.id) ||
                      !!(startViewer.handle && now.handle && startViewer.handle.toLowerCase() !== now.handle.toLowerCase());
      return { count: items.size, ...(incremental ? { new_count: newCount(), reached_known: reachedKnown } : {}),
               top_missed: topMissed(), scrolling, done, stalls, last_new_at: new Date(lastNewAt).toISOString(),
               viewer: startViewer.id || startViewer.handle ? startViewer : now, viewer_changed: changed };
    },
    start: () => { if (!scrolling) { scrolling = true; done = false; stalls = 0; tick(); } return window.__cyberbrain.status(); },
    stop: () => { scrolling = false; clearTimeout(timer); return window.__cyberbrain.status(); },
    save: () => {
      const name = `cyberbrain-bookmarks-${new Date().toISOString().replace(/[:.]/g, '-')}.json`;
      const v = startViewer.id || startViewer.handle ? startViewer : viewer();
      const blob = new Blob([JSON.stringify({ cyberbrain_capture: 2, viewer: v, saved_at: new Date().toISOString(),
                                              incremental, reached_known: reachedKnown, top_missed: topMissed(),
                                              data: [...items.values()] })], { type: 'application/json' });
      const a = document.createElement('a');
      a.href = URL.createObjectURL(blob); a.download = name;
      document.body.appendChild(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(a.href), 60000);
      return { file: name, count: items.size, viewer: v };
    },
    _collect: collect,                     // for tests
  };
  const startViewer = viewer();            // whose bookmarks this capture holds (switching accounts reloads x.com)
  if (!onBookmarks()) {
    // Go to the bookmarks inside the running page (no reload), so its first request passes through the hook.
    const link = document.querySelector('a[href="/i/bookmarks"]');
    if (link) link.click();
    else { history.pushState({}, '', '/i/bookmarks'); window.dispatchEvent(new PopStateEvent('popstate', { state: {} })); }
    scrolling = true;
    timer = setTimeout(tick, 3000);      // give the page time to load its first bookmarks
    return window.__cyberbrain.status();
  }
  window.scrollTo(0, 0);
  return window.__cyberbrain.start();
})();
