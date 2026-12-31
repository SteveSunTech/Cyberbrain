"""Import a browser export (twitter-web-exporter JSON, or raw GraphQL tweet objects)
to fill gaps the API cannot reach (older than ~800 bookmarks, full X Article bodies).
The original objects are kept verbatim inside each bundle under "original"."""
from __future__ import annotations

import json
from pathlib import Path

from .config import load_state, save_state
from .config import write_json
from .sync import _now, bundle_path


def _gql_result(o):
    """Unwrap GraphQL tweet result wrappers."""
    while isinstance(o, dict) and "legacy" not in o:
        for key in ("tweet_results", "itemContent", "result", "tweet"):
            if isinstance(o.get(key), dict):
                o = o[key]
                break
        else:
            break
    return o


def _from_gql(t):
    t = _gql_result(t)
    leg = t.get("legacy", {})
    core = (((t.get("core") or {}).get("user_results") or {}).get("result") or {})
    ucore = core.get("core") or {}
    uleg = core.get("legacy") or {}
    note = (((t.get("note_tweet") or {}).get("note_tweet_results") or {}).get("result") or {}).get("text")
    art = (((t.get("article") or {}).get("article_results") or {}).get("result") or {})
    post = {
        "id": t.get("rest_id") or leg.get("id_str"),
        "text": leg.get("full_text", ""),
        "created_at": leg.get("created_at"),
        "conversation_id": leg.get("conversation_id_str"),
        "lang": leg.get("lang"),
        "possibly_sensitive": leg.get("possibly_sensitive", False),
        "public_metrics": {
            "like_count": leg.get("favorite_count", 0), "retweet_count": leg.get("retweet_count", 0),
            "quote_count": leg.get("quote_count", 0), "reply_count": leg.get("reply_count", 0),
            "bookmark_count": leg.get("bookmark_count", 0),
            "impression_count": int((t.get("views") or {}).get("count", 0) or 0),
        },
    }
    if note:
        post["note_tweet"] = {"text": note}
    if art:
        post["article"] = {"title": art.get("title"), "preview_text": art.get("preview_text"),
                           "plain_text": art.get("plain_text") or _article_text(art)}
    author = {"username": ucore.get("screen_name") or uleg.get("screen_name"),
              "name": ucore.get("name") or uleg.get("name"),
              "profile_image_url": (core.get("avatar") or {}).get("image_url") or uleg.get("profile_image_url_https")}
    media = []
    for m in (leg.get("extended_entities") or {}).get("media", []):
        item = {"media_key": m.get("media_key") or m.get("id_str"), "type": m.get("type"),
                "url": m.get("media_url_https")}
        if m.get("video_info"):
            item["variants"] = [{"content_type": v.get("content_type"), "bit_rate": v.get("bitrate", 0),
                                 "url": v.get("url")} for v in m["video_info"].get("variants", [])]
            item["preview_image_url"] = m.get("media_url_https")
        media.append(item)
    refs = []
    q = t.get("quoted_status_result")
    if q:
        qb = _from_gql(q)
        refs.append({"type": "quoted", "post": qb["post"], "author": qb["author"]})
    return {"post": post, "author": author, "media": media, "referenced": refs}


def _article_text(art):
    blocks = ((art.get("content_state") or {}).get("blocks")) or []
    return "\n\n".join(b.get("text", "") for b in blocks if b.get("text")) or None


def _from_exporter(o):
    """twitter-web-exporter flat record; prefer its embedded raw GraphQL if present."""
    if isinstance(o.get("metadata"), dict) and ("legacy" in o["metadata"] or "result" in o["metadata"]):
        return _from_gql(o["metadata"])
    post = {"id": str(o.get("id")), "text": o.get("full_text", ""), "created_at": o.get("created_at"),
            "public_metrics": {"like_count": o.get("favorite_count", 0), "retweet_count": o.get("retweet_count", 0),
                               "quote_count": o.get("quote_count", 0), "reply_count": o.get("reply_count", 0),
                               "bookmark_count": o.get("bookmark_count", 0),
                               "impression_count": o.get("views_count") or 0}}
    media = [{"media_key": f"m{i}", "type": m.get("type"), "url": m.get("original") or m.get("url")}
             for i, m in enumerate(o.get("media") or [])]
    return {"post": post, "author": {"username": o.get("screen_name"), "name": o.get("name"),
                                     "profile_image_url": o.get("profile_image_url")},
            "media": media, "referenced": []}


def read_export(path):
    """(records, viewer). A capture from capture_bookmarks.js v2+ says whose bookmarks these are:
    {"cyberbrain_capture": 2, "viewer": {"id", "handle"}, "data": [...]}. Older files are a bare list."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    viewer = None
    if isinstance(data, dict):
        viewer = data.get("viewer") if isinstance(data.get("viewer"), dict) else None
        data = data.get("data") or data.get("tweets") or ([] if "cyberbrain_capture" in data else list(data.values()))
    if viewer is not None:
        viewer = {"id": str(viewer["id"]) if viewer.get("id") else None,
                  "handle": (viewer.get("handle") or "").lstrip("@") or None}
        if not viewer["id"] and not viewer["handle"]:
            viewer = None
    return data, viewer


def capture_gaps(path) -> dict | None:
    """For a capture of only the new bookmarks: what keeps it from being complete, or None.
    Importing an incomplete one would hide the missing bookmarks: the next sync stops at the stored ones above them."""
    d = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(d, dict) or not d.get("incremental"):
        return None
    gaps = {}
    if not d.get("reached_known"):
        gaps["not_reached_known"] = True
    if d.get("top_missed"):
        gaps["top_missed"] = d["top_missed"]
    return gaps or None


def _ids(data):
    for o in data:
        t = _gql_result(o)
        yield str(t.get("rest_id") or (t.get("legacy") or {}).get("id_str") or o.get("id") or "")


def import_file(path, root=None, overwrite_api=False, limit=None, account=None):
    """Import a browser export. `account`: the account these bookmarks belong to (default: the main one).
    A post already in the vault is not stored again (one post, one copy); it gains this account as an owner,
    and the web copy is kept next to it to fill gaps such as an article body."""
    from . import accounts as A
    data, _viewer = read_export(path)
    if limit:
        data = data[:limit]          # exports list newest first
    acct = A.resolve(root, account) if account else A.primary(root)
    prim = A.primary(root)
    multi = acct.get("role") != "primary" or len(A.all_accounts(root)) > 1
    state = load_state(root)
    mine = A.owned_ids(root, acct, state)
    added, enriched, merged = [], [], []
    top, at_top = [], bool(mine)     # new bookmarks above the first one this account already had: the newest
    for o in data:
        conv = _from_gql(o) if ("legacy" in _gql_result(o) or "rest_id" in _gql_result(o)) else _from_exporter(o)
        pid = conv["post"].get("id")
        if not pid:
            continue
        bp = bundle_path(pid, root)
        at_top = at_top and pid not in mine
        bundle = {"source": "web-export", "fetched_at": _now(), **conv, "thread": [], "original": o}
        if bp.exists():
            # Keep the API bundle; store the web copy next to it for gap filling (e.g. article body).
            if not bp.with_name(f"{pid}.web.json").exists() or acct.get("role") == "primary":
                write_json(bp.with_name(f"{pid}.web.json"), bundle)
            entry = state["known"].get(pid)
            if entry is None:                       # a stored post with no record: it is this account's
                entry = state["known"][pid] = {"first_seen": _now(), "source": "web-export"}
                if multi:
                    entry["accounts"] = [A.key(acct)]
            if A.add_owner(entry, acct, prim) and acct.get("role") != "primary":
                merged.append(pid)
            enriched.append(pid)
            continue
        write_json(bp, bundle)
        entry = {"first_seen": _now(), "source": "web-export"}
        if multi:
            entry["accounts"] = [A.key(acct)]
        state["known"][pid] = entry
        added.append(pid)
        if at_top:
            top.append(pid)
    # Web exports list bookmarks newest first. What sits above the bookmarks this account already had is newer
    # than them and goes first; other unseen ones (older, or a first import) go after the known order.
    if any(pid in mine for pid in _ids(data)):
        state["order"] = top + [i for i in state["order"] if i not in set(top)]
    order = state["order"]
    have = set(order)
    for pid in added:
        if pid not in have:
            order.append(pid)
    save_state(state, root)
    return {"added": len(added), "enriched": len(enriched), "already_in_vault": len(merged),
            "account": acct.get("handle")}


def _thread_parts(focal_id, results):
    """From a TweetDetail capture, keep the focal author's own replies in the same conversation."""
    parsed = []
    for r in results:
        t = _gql_result(r)
        leg = t.get("legacy") or {}
        b = _from_gql(r)
        parsed.append((b, leg))
    focal = next(((b, leg) for b, leg in parsed if b["post"]["id"] == focal_id), None)
    if not focal:
        return None, []
    fb, fleg = focal
    uid = fleg.get("user_id_str")
    conv = fleg.get("conversation_id_str") or focal_id
    parts = []
    for b, leg in parsed:
        pid = b["post"]["id"]
        if pid == focal_id or leg.get("user_id_str") != uid:
            continue
        if (leg.get("conversation_id_str") or "") != conv:
            continue
        if leg.get("in_reply_to_user_id_str") not in (None, uid):
            continue
        if int(pid) < int(focal_id):
            continue
        parts.append(b)
    parts.sort(key=lambda b: int(b["post"]["id"]))
    return fb, parts


def import_threads(path, root):
    """Fill bundle["thread"] (and thread images) from capture_threads.js output."""
    from .config import read_json
    from .sync import existing_ids
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    rt_owner = None
    filled, empty, missing, new_media = [], [], [], 0
    for focal_id, results in data.items():
        bp = bundle_path(focal_id, root)
        if not bp.exists():
            if rt_owner is None:  # retweets: the capture is keyed by the original's id
                rt_owner = {}
                for pid in existing_ids(root):
                    b = read_json(bundle_path(pid, root)) or {}
                    for r in b.get("referenced", []):
                        if r.get("type") == "retweeted":
                            rt_owner[r["post"]["id"]] = pid
            if focal_id not in rt_owner:
                missing.append(focal_id)
                continue
            bp = bundle_path(rt_owner[focal_id], root)
        b = json.loads(bp.read_text(encoding="utf-8"))
        _, parts = _thread_parts(focal_id, results)
        if not parts:
            empty.append(focal_id)
            continue
        b["thread"] = [dict(p["post"], media=p["media"]) for p in parts]
        keys = {m.get("media_key") for m in b.get("media", [])}
        for p in parts:
            for m in p["media"]:
                if m.get("media_key") not in keys:
                    b.setdefault("media", []).append(dict(m, from_thread=p["post"]["id"]))
                    keys.add(m.get("media_key"))
                    new_media += 1
        b["thread_filled_at"] = _now()
        write_json(bp, b)
        filled.append(focal_id)
    return {"filled": len(filled), "no_thread": empty, "not_in_vault": missing,
            "new_media": new_media, "ids": filled}
