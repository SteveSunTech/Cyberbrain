"""Import a browser export (twitter-web-exporter JSON, or raw GraphQL tweet objects)
to fill gaps the API cannot reach (older than ~800 bookmarks, full X Article bodies).
The original objects are kept verbatim inside each bundle under "original"."""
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


def import_file(path, root=None, overwrite_api=False, limit=None):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(data, dict):
        data = data.get("data") or data.get("tweets") or list(data.values())
    if limit:
        data = data[:limit]          # exports list newest first
    state = load_state(root)
    added, enriched = [], []
    for o in data:
        conv = _from_gql(o) if ("legacy" in _gql_result(o) or "rest_id" in _gql_result(o)) else _from_exporter(o)
        pid = conv["post"].get("id")
        if not pid:
            continue
        bp = bundle_path(pid, root)
        bundle = {"source": "web-export", "fetched_at": _now(), **conv, "thread": [], "original": o}
        if bp.exists():
            # Keep the API bundle; store the web copy next to it for gap filling (e.g. article body).
            write_json(bp.with_name(f"{pid}.web.json"), bundle)
            enriched.append(pid)
            continue
        write_json(bp, bundle)
        state["known"][pid] = {"first_seen": _now(), "source": "web-export"}
        added.append(pid)
    # Web exports list bookmarks newest first too; append unseen ones after known order.
    order = state["order"]
    for pid in added:
        if pid not in order:
            order.append(pid)
    save_state(state, root)
    return {"added": len(added), "enriched": len(enriched)}
