"""Incremental bookmark sync from the official X API into 00_raw/x.

Rule: never miss a bookmark. X returns bookmarks newest-first. We page until we
have seen STOP_AFTER_KNOWN bookmarks in a row that are already stored (so an
un-bookmark of the newest item can't fool us), or until the end of the list.
Every page response is stored verbatim, and every post gets one immutable
bundle file. Nothing here uses an LLM.

Cost: X bills every object it returns, and since 2026-11-22 also the authors,
media and quoted posts that come along through expansions. So a sync has two steps:
1. list: small pages of posts only (no expansions), until the stop rule;
2. look up: authors, media and quoted posts, only for bookmarks that are not in the vault yet.
"""
import datetime as dt
import mimetypes
import urllib.request
from pathlib import Path

from . import x_api
from .config import layer, load_config, load_state, meta_dir, read_json, save_state, write_json

STOP_AFTER_KNOWN = 10
LIST_PAGE = 20      # nightly sync: usually one page is enough, and every listed post costs money
LOOKUP_CHUNK = 100  # X's limit for GET /2/tweets?ids=
# X's media CDN (pbs.twimg.com / video.twimg.com) returns 403 to Python's default User-Agent.
# Dixin approved sending a browser User-Agent for media downloads (2026-12-09).
BROWSER_UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")

TWEET_FIELDS = ("article,attachments,author_id,conversation_id,created_at,entities,id,in_reply_to_user_id,"
                "lang,note_tweet,possibly_sensitive,public_metrics,referenced_tweets,text")
EXPANSIONS = ("author_id,attachments.media_keys,referenced_tweets.id,referenced_tweets.id.author_id,"
              "article.cover_media,article.media_entities")
MEDIA_FIELDS = "alt_text,duration_ms,height,media_key,preview_image_url,type,url,variants,width"
USER_FIELDS = "description,name,profile_image_url,username,verified"


def _now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def _params(extra=None):
    p = {"tweet.fields": TWEET_FIELDS, "expansions": EXPANSIONS,
         "media.fields": MEDIA_FIELDS, "user.fields": USER_FIELDS}
    p.update(extra or {})
    return p


def raw_dir(root=None) -> Path:
    return layer("raw", root)


def bundle_path(pid, root=None) -> Path:
    return raw_dir(root) / "posts" / f"{pid}.json"


def _bundle(post, includes, source):
    """Collect everything needed to render one post: author, media, referenced posts."""
    users = {u["id"]: u for u in includes.get("users", [])}
    media = {m["media_key"]: m for m in includes.get("media", [])}
    tweets = {t["id"]: t for t in includes.get("tweets", [])}
    keys = list((post.get("attachments") or {}).get("media_keys", []))
    art = post.get("article") or {}
    keys += [k for k in art.get("media_entities", []) if isinstance(k, str)]
    if isinstance(art.get("cover_media"), str):
        keys.append(art["cover_media"])
    refs = []
    for r in post.get("referenced_tweets", []) or []:
        t = tweets.get(r["id"])
        if t:
            refs.append({"type": r["type"], "post": t, "author": users.get(t.get("author_id"))})
            keys += (t.get("attachments") or {}).get("media_keys", [])
    return {
        "source": source,
        "fetched_at": _now(),
        "post": post,
        "author": users.get(post.get("author_id")),
        "media": [media[k] for k in dict.fromkeys(keys) if k in media],
        "referenced": refs,
        "thread": [],
    }


def fetch_thread(bundle):
    post = bundle["post"]
    author = (bundle.get("author") or {}).get("username")
    cid = post.get("conversation_id")
    if not author or not cid:
        return
    q = {"query": f"conversation_id:{cid} from:{author}", "max_results": "100"}
    for path in ("/2/tweets/search/all", "/2/tweets/search/recent"):
        try:
            res = x_api.get(path, _params(q))
        except x_api.XApiError as e:
            if e.status in (400, 403, 404):
                continue
            raise
        aid = post.get("author_id")
        # Keep only the author's own chain: posts replying to themselves, not replies to commenters.
        items = sorted((t for t in res.get("data", [])
                        if t.get("author_id", aid) == aid and t.get("in_reply_to_user_id") in (None, aid)),
                       key=lambda t: t["created_at"])
        if items:
            bundle["thread"] = items
            bundle["thread_includes"] = res.get("includes", {})
        return


SKIP_VIDEO = False   # set by `autosync-now`: videos are fetched afterwards by `xbrain media`, so one command stays short


def download_media(bundle, root=None):
    out = raw_dir(root) / "media" / bundle["post"]["id"]
    saved = []
    for i, m in enumerate(bundle.get("media", [])):
        url = m.get("url")
        if m.get("type") in ("video", "animated_gif") and SKIP_VIDEO:
            continue
        if m.get("type") in ("video", "animated_gif"):
            vs = [v for v in m.get("variants", []) if v.get("content_type") == "video/mp4"]
            if vs:
                vs = sorted(vs, key=lambda v: v.get("bit_rate", 0))
                q = load_config(root)["x"].get("video_quality", "medium")
                pick = {"high": len(vs) - 1, "low": 0}.get(q, (len(vs) - 1) // 2)
                url = vs[pick]["url"]
            else:
                url = m.get("preview_image_url")
        if not url:
            continue
        ext = Path(url.split("?")[0]).suffix or mimetypes.guess_extension("image/jpeg")
        dest = out / f"{i:02d}_{m['media_key']}{ext}"
        if not dest.exists():
            out.mkdir(parents=True, exist_ok=True)
            try:
                req = urllib.request.Request(url, headers={"User-Agent": BROWSER_UA})
                with urllib.request.urlopen(req, timeout=120) as r:
                    dest.write_bytes(r.read())
            except Exception as e:  # media failure must not stop the sync
                print(f"  媒体下载失败 {url}: {e}")
                continue
        saved.append(dest.relative_to(layer("raw", root).parents[2]).as_posix())
    return saved


def fill_articles(root=None, ids=None):
    """Look up posts whose X Article body is missing (web exports only carry title + preview)
    and store the API copy next to the bundle as <id>.fill.json. Billed per post returned."""
    from .normalize import normalize
    if ids is None:
        ids = []
        for p in (raw_dir(root) / "posts").glob("*.json"):
            if "." in p.stem or p.with_name(f"{p.stem}.fill.json").exists():
                continue
            it = normalize(p.stem, root)
            if it and it["article"] and not it["article"]["complete"]:
                ids.append(p.stem)
    done = 0
    for i in range(0, len(ids), 100):
        chunk = ids[i:i + 100]
        res = x_api.get("/2/tweets", _params({"ids": ",".join(chunk)}))
        includes = res.get("includes", {})
        for post in res.get("data", []):
            write_json(bundle_path(post["id"], root).with_name(f"{post['id']}.fill.json"), _bundle(post, includes, "api-fill"))
            done += 1
    return {"requested": len(ids), "filled": done}


def refetch_media(root=None, workers=8):
    """Download media for bundles whose files are missing (after a web import or a failed download).
    Runs several downloads at once: a first run can be thousands of files."""
    from concurrent.futures import ThreadPoolExecutor
    todo = []
    for p in (raw_dir(root) / "posts").glob("*.json"):
        if "." in p.stem:
            continue
        b = read_json(p)
        if b.get("media") and len(b.get("local_media") or []) < len(b["media"]):
            todo.append((p, b))

    def one(pb):
        p, b = pb
        b["local_media"] = download_media(b, root)
        write_json(p, b)

    done = 0
    with ThreadPoolExecutor(max_workers=workers) as ex:
        for _ in ex.map(one, todo):
            done += 1
            if done % 100 == 0:
                print(f"  媒体 {done}/{len(todo)}")
    return len(todo)


def threads_missing_path(root=None):
    return meta_dir(root) / "threads_missing.json"


def mark_threads_missing(ids, root=None):
    """Bookmarks whose thread could not be fetched (X credits ran out). `thread-candidates` lists them
    for the free browser capture; `import-threads` fills them."""
    if not ids:
        return
    p = threads_missing_path(root)
    cur = read_json(p, []) or []
    write_json(p, cur + [i for i in ids if i not in set(cur)])


class WrongAccount(SystemExit):
    """The X token belongs to another account than the one being synced. Nothing is stored."""


def check_account(acct, me, root=None):
    """Make sure the token in use is this account's, so one account's bookmarks never land under another.
    Fills in the X id of an account that so far was only known by its handle."""
    from . import accounts as A
    if acct.get("id"):
        if str(me.get("id")) != str(acct["id"]):
            raise WrongAccount(f"授权的是 @{me.get('username')}，不是 @{acct.get('handle')}。这次没有同步，"
                               f"什么都没写。请在浏览器里切到 @{acct.get('handle')}，再运行 xbrain x-login"
                               + (f" --account {acct.get('handle')}" if acct.get("role") != "primary" else ""))
        return acct
    if acct.get("handle") and not A._same_handle(acct["handle"], me.get("username")):
        raise WrongAccount(f"授权的是 @{me.get('username')}，不是 @{acct.get('handle')}。这次没有同步，什么都没写。"
                           "如果你改过 X 用户名，告诉管家一声；否则请切到正确的账号重新授权。")
    return A.update(root, acct, id=str(me.get("id")), handle=acct.get("handle") or me.get("username"),
                    name=me.get("name"))


def _list_bookmarks(uid, mine, size, full, limit, baseline, store):
    """Step 1: read the bookmark list, posts only, until the stop rule, `limit` new ones, or the end.
    A page is paid for as a whole, so every post on it is looked at even after the stop rule is met."""
    posts, seen, new = {}, [], []
    known_run, token, page, stop = 0, None, 0, False
    while True:
        params = {"tweet.fields": TWEET_FIELDS, "max_results": str(size)}
        if token:
            params["pagination_token"] = token
        res = x_api.get(f"/2/users/{uid}/bookmarks", params)
        page += 1
        store(f"page_{page:03d}.json", res)
        token = res.get("meta", {}).get("next_token")
        for post in res.get("data", []):
            pid = post["id"]
            if pid in posts:
                continue
            posts[pid] = post
            seen.append(pid)
            if baseline:
                continue
            if pid in mine:
                known_run += 1
                stop = stop or (not full and known_run >= STOP_AFTER_KNOWN)
            elif not (limit and len(new) >= limit):
                known_run = 0
                new.append(pid)
        if baseline or stop or (limit and len(new) >= limit):
            break
        if token:
            continue
        # X sometimes ends the list early. If bookmarks we know of never showed up, ask once more with a big page.
        if size < 100 and len(mine) > len(seen) - len(new):
            size, known_run, posts, seen, new = 100, 0, {}, [], []
            continue
        break
    return {"posts": posts, "seen": seen, "new": new, "token": token, "pages": page}


def sync(full=False, limit=None, root=None, dry_run=False, account=None, baseline=False):
    """Pull new bookmarks of one account (the main one unless `account` names another).

    Duplicates: a post already in the vault (another account bookmarked it, or an earlier import) is not stored
    again; it only gains this account in its owner list. "Already known" for the stop rule means known *for this
    account*, so a second account's sync never stops early on posts the first one had.
    baseline=True: the account chose not to import its old bookmarks. Read the first page, remember those ids as
    seen, store nothing; later syncs then bring only bookmarks made from now on."""
    from . import accounts as A, tokenstore
    from .config import load_config as _lc
    cfg = load_config(root)
    state = load_state(root)
    acct = A.resolve(root, account)
    if acct.get("status") == "separate":
        raise SystemExit(f"@{acct.get('handle')} 有自己单独的库（{acct.get('vault')}），在那个库里同步")
    prim = A.primary(root)
    from .config import vault_root as _vr
    tokenstore.use(acct, root or _vr())
    try:
        me = x_api.me()
        acct = check_account(acct, me, root)
        if acct.get("role") == "primary":
            prim = acct
        state = load_state(root)        # check_account may have rewritten ownership keys
        ast = A.account_state(state, acct)
        mine = A.owned_ids(root, acct, state)
        run_id = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
        tag = "" if acct.get("role") == "primary" else f"-{A.slug(acct.get('handle'))}"
        pages_dir = raw_dir(root) / "api_pages" / (run_id + tag)
        pages_store = (lambda name, res: None) if dry_run else (lambda name, res: write_json(pages_dir / name, res))
        size = 100 if full or baseline else LIST_PAGE
        listed = _list_bookmarks(me["id"], mine, size, full, limit, baseline, pages_store)
        seen_this_run, new_ids, token = listed["seen"], listed["new"], listed["token"]
        merged_ids, stored, threads_missed = [], [], []
        depleted, threads_ok, failure = False, True, None
        if baseline:
            if not dry_run:
                ast["baseline"] = list(dict.fromkeys(ast.get("baseline", []) + seen_this_run))
                ast["baseline_at"] = _now()
            token = None
        # Oldest chunk first: if X stops answering halfway, what is missing sits at the top of the list,
        # above the known ones, so the next sync finds it before the stop rule can apply.
        chunks = [new_ids[i:i + LOOKUP_CHUNK] for i in range(0, len(new_ids), LOOKUP_CHUNK)]
        for n, chunk in enumerate([] if dry_run else reversed(chunks), 1):
            in_vault = {i for i in chunk if i in state["known"] or bundle_path(i, root).exists()}
            wanted = [i for i in chunk if i not in in_vault]
            full_posts, includes = {}, {}
            if wanted:
                try:
                    res = x_api.get("/2/tweets", _params({"ids": ",".join(wanted)}))
                except x_api.XApiError as e:
                    if e.status == 402:
                        depleted = True
                        print("  X 接口额度用完了，剩下的新收藏下次从断点接着补")
                    else:
                        failure = e
                    break
                pages_store(f"lookup_{n:03d}.json", res)
                full_posts = {p["id"]: p for p in res.get("data", [])}
                includes = res.get("includes", {})
            for pid in chunk:
                if pid in in_vault:
                    # already in the vault from another account (or an old import): one post, one copy
                    entry = state["known"].get(pid)
                    if entry is None:
                        entry = state["known"][pid] = {"first_seen": _now(), "source": "api", "accounts": [A.key(acct)]}
                    A.add_owner(entry, acct, prim)
                    merged_ids.append(pid)
                    print(f"  = {pid} 已在库里，记上 @{acct.get('handle')} 也收藏了", flush=True)
                    continue
                # a post X lists but will not look up (just deleted, or protected) is kept with what the list gave
                b = _bundle(full_posts.get(pid) or listed["posts"][pid], includes, "api")
                if cfg["x"].get("fetch_threads"):
                    if not threads_ok:
                        threads_missed.append(pid)
                    else:
                        try:
                            fetch_thread(b)
                        except x_api.XApiError as e:
                            if e.status == 402:      # credits depleted: stop paying calls, browser fills these for free
                                threads_ok = False
                                threads_missed.append(pid)
                                print("  X 接口额度用完了，这次不再抓推文串，之后可以用浏览器免费补")
                            else:
                                print(f"  线程抓取失败 {pid}: {e}")
                if cfg["x"].get("download_media"):
                    b["local_media"] = download_media(b, root)
                write_json(bundle_path(pid, root), b)
                entry = {"first_seen": _now(), "source": "api"}
                if acct.get("role") != "primary" or len(A.all_accounts(root, cfg)) > 1:
                    entry["accounts"] = [A.key(acct)]
                state["known"][pid] = entry
                stored.append(pid)
                print(f"  + {pid} @{(b.get('author') or {}).get('username')}", flush=True)

        # Merge bookmark order: what we saw this run (newest first), then older known ids.
        done = set(stored)
        stored = [i for i in new_ids if i in done]
        if baseline:
            pass
        elif full and not limit and acct.get("role") == "primary":
            rest = [i for i in state["order"] if i not in set(seen_this_run)]
            state["order"] = [i for i in seen_this_run if i in state["known"]] + rest
        else:
            old = [i for i in state["order"] if i not in set(stored)]
            state["order"] = stored + old
        run = {"run_id": run_id, "at": _now(), "mode": "baseline" if baseline else ("full" if full else "incremental"),
               "pages": listed["pages"], "seen": len(seen_this_run),
               "new": len(new_ids) if dry_run else len(stored),
               "already_in_vault": len(merged_ids), "reached_end": token is None,
               "credits_depleted": depleted or not threads_ok, "bookmarks_blocked": depleted,
               "threads_missed": len(threads_missed)}
        if acct.get("role") != "primary":
            run["account"] = A.key(acct)
            run["handle"] = acct.get("handle")
        if not dry_run:
            mark_threads_missing(threads_missed, root)
            state["runs"].append(run)
            save_state(state, root)
            cfg = _lc(root)
            cfg["sync"]["last_run"] = run["at"]
            if acct.get("role") == "primary" and not cfg.get("owner_handle"):
                cfg["owner_handle"] = me.get("username", "")
            from .config import save_config
            save_config(cfg, root)
        if failure:         # what was stored before it is saved above
            raise failure
        if full and token is None and len(seen_this_run) >= 790:
            print("⚠️ API 只返回了约 800 条，可能触到了上限。更早的收藏请用浏览器导出补齐：xbrain import-web <文件>")
        return run
    finally:
        tokenstore.use(None)


def existing_ids(root=None):
    d = raw_dir(root) / "posts"
    return [p.stem for p in d.glob("*.json")] if d.exists() else []


def load_bundle(pid, root=None):
    return read_json(bundle_path(pid, root))
