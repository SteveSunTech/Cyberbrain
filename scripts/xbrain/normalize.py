"""Turn raw bundles (API or web export) into one normalized record per bookmark.
Derived data: safe to delete and rebuild from 00_raw at any time."""
import datetime as dt
import email.utils
from pathlib import Path

from .config import load_state, read_json, vault_root
from .sync import bundle_path, existing_ids


def parse_time(s):
    if not s:
        return None
    try:
        return dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        try:
            return email.utils.parsedate_to_datetime(s)
        except Exception:
            return None


def _art_text(art):
    for k in ("plain_text", "text", "body", "content"):
        if isinstance(art.get(k), str) and art[k].strip():
            return art[k]
    return None


def _article(post, web, fill=None):
    art = dict(post.get("article") or {})
    wart = ((web or {}).get("post") or {}).get("article") or {}
    fart = ((fill or {}).get("post") or {}).get("article") or {}
    text = _art_text(art) or _art_text(fart)
    if not art and fart:
        art = dict(fart)
    if not text and wart.get("plain_text"):
        text = wart["plain_text"]
    title = art.get("title") or post.get("article_title") or wart.get("title")
    if not (title or text):
        return None
    return {"title": title, "text": text, "preview": art.get("preview_text") or wart.get("preview_text"),
            "complete": bool(text)}


def _full_text(post):
    return ((post.get("note_tweet") or {}).get("text")) or post.get("text", "")


_SKIP_KEYS = {"core", "user_results", "user", "author", "profile_bio", "affiliates_highlighted_label"}
_SKIP_HOSTS = ("x.com/", "twitter.com/", "t.co/", "pic.x.com", "pic.twitter.com")


def _expanded_urls(o, out):
    """Collect every expanded_url in a nested raw object (API entities or GraphQL legacy)."""
    if isinstance(o, dict):
        u = o.get("expanded_url") or o.get("unwound_url")
        if isinstance(u, str):
            out.append(u)
        for k, v in o.items():
            if k not in _SKIP_KEYS:  # author profiles carry bio/homepage links, not the post's
                _expanded_urls(v, out)
    elif isinstance(o, list):
        for v in o:
            _expanded_urls(v, out)
    return out


def _links(*objs):
    seen, out = set(), []
    for o in objs:
        for u in _expanded_urls(o, []):
            bare = u.split("://", 1)[-1].replace("www.", "", 1)
            if any(bare.startswith(h) for h in _SKIP_HOSTS) or u in seen:
                continue
            seen.add(u)
            out.append(u)
    return out


def normalize(pid, root=None, rank=None):
    b = read_json(bundle_path(pid, root))
    if not b:
        return None
    web = read_json(bundle_path(pid, root).with_name(f"{pid}.web.json"))
    fill = read_json(bundle_path(pid, root).with_name(f"{pid}.fill.json"))
    post, author = b["post"], b.get("author") or {}
    via = None
    rt = next((r for r in b.get("referenced", []) if r.get("type") == "retweeted"), None)
    if rt:  # a retweet: the original post is what matters, including its date
        via = author.get("username")
        post, author = rt["post"], rt.get("author") or {}
    m = post.get("public_metrics") or {}
    created = parse_time(post.get("created_at"))
    aid = post.get("author_id")
    thread = [_full_text(t) for t in b.get("thread", []) if t.get("id") != pid
              and t.get("author_id", aid) == aid and t.get("in_reply_to_user_id") in (None, aid)]
    quoted = []
    for r in b.get("referenced", []):
        if r is rt:
            continue
        a = r.get("author") or {}
        quoted.append({"type": r.get("type"), "author": a.get("username"), "name": a.get("name"),
                       "text": _full_text(r["post"]),
                       "url": f"https://x.com/{a.get('username') or 'i'}/status/{r['post']['id']}"})
    local = b.get("local_media") or []
    media = []
    for i, md in enumerate(b.get("media", [])):
        media.append({"type": md.get("type"), "remote": md.get("url") or md.get("preview_image_url"),
                      "local": next((p for p in local if f"_{md.get('media_key')}" in p), None),
                      "alt": md.get("alt_text")})
    user = author.get("username") or "i"
    return {
        "id": pid,
        "url": f"https://x.com/{user}/status/{post.get('id', pid)}",
        "retweeted_by": via,
        "author": {"username": author.get("username"), "name": author.get("name"),
                   "avatar": author.get("profile_image_url")},
        "created_at": created.isoformat() if created else None,
        "text": _full_text(post),
        "thread": thread,
        "article": _article(post, web, fill) if not rt else _article(post, None),
        "quoted": quoted,
        "media": media,
        "links": _links(post.get("entities"), b.get("original") if not rt else None,
                        (web or {}).get("original") if not rt else None),
        "metrics": {k: m.get(k, 0) for k in ("like_count", "retweet_count", "quote_count",
                                               "reply_count", "bookmark_count", "impression_count")},
        "hot": m.get("like_count", 0) + m.get("bookmark_count", 0) + 2 * m.get("retweet_count", 0) + m.get("quote_count", 0),
        "sensitive": bool(post.get("possibly_sensitive")),
        "lang": post.get("lang"),
        "source": b.get("source"),
        "bookmark_rank": rank,
    }


def all_items(root=None, since=None, accounts=None):
    """All normalized items in bookmark order (rank 1 = most recently bookmarked).
    Each item lists the accounts that bookmarked it ("accounts": [handle, ...]). `accounts`: keep only
    posts bookmarked by at least one of these accounts (for a site that shows only some accounts)."""
    from . import accounts as A
    state = load_state(root)
    accs = A.all_accounts(root)
    multi = len(accs) > 1
    order = list(state["order"])
    known = set(order)
    order += sorted(i for i in existing_ids(root) if i not in known and "." not in i)
    out = []
    for rank, pid in enumerate(order, 1):
        entry = state["known"].get(pid)
        if accounts is not None and not any(A.owns(entry, a) for a in accounts):
            continue
        it = normalize(pid, root, rank)
        if not it:
            continue
        it["accounts"] = A.owner_handles(entry, accs) if multi else []
        if since and it["created_at"] and it["created_at"][:10] < since:
            continue
        out.append(it)
    return out


def as_reading_text(it, max_chars=12000, root=None):
    """Compact plain text for the LLM to judge."""
    parts = [f"ID: {it['id']}", f"作者: @{it['author']['username']} ({it['author']['name']})",
             f"发布: {it['created_at']}", f"链接: {it['url']}",
             f"数据: 赞{it['metrics']['like_count']} 藏{it['metrics']['bookmark_count']} "
             f"转{it['metrics']['retweet_count']} 引{it['metrics']['quote_count']}", "", it["text"]]
    if it["article"]:
        a = it["article"]
        parts += ["", f"[长文] {a['title'] or ''}", a["text"] or (a["preview"] or "") + "\n(长文正文缺失)"]
    for i, t in enumerate(it["thread"], 2):
        parts += ["", f"[线程 {i}] {t}"]
    for q in it["quoted"]:
        parts += ["", f"[{q['type']} @{q['author']}] {q['text']}"]
    for i, m in enumerate(it["media"], 1):
        kind = {"photo": "图片", "video": "视频", "animated_gif": "动图"}.get(m["type"], m["type"] or "媒体")
        where = (str(Path(root or vault_root()) / m["local"]) if m.get("local") else m.get("remote")) or "无文件"
        line = f"[{kind} {i}] {where}"
        if m.get("alt"):
            line += f"（图片说明：{m['alt']}）"
        parts += ["", line]
    for u in it.get("links", []):
        parts += ["", f"[外链] {u}"]
    s = "\n".join(parts)
    return s if len(s) <= max_chars else s[:max_chars] + "\n…(已截断)"
