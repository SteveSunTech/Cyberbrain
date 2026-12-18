"""Build the personal website (30_outputs/site/index.html) and weekly digests
from normalized items + judgments. Pure templating, no LLM."""
import datetime as dt
import html
import json
from pathlib import Path
from zoneinfo import ZoneInfo

from .brain import DIMENSIONS, get_judgment, source_note_name, taxonomy
from .config import layer, load_config, read_json, vault_root

PLUGIN_ROOT = Path(__file__).resolve().parents[2]


def _rel_media(local, site_dir, root):
    if not local:
        return None
    # plain string: Path() would drop the trailing slash and glue "../.." onto the folder name
    return "../" * len(site_dir.relative_to(root).parts) + local


def site_record(it, root, site_dir):
    j = get_judgment(it["id"], root) or {}
    media = []
    for m in it["media"]:
        src = _rel_media(m["local"], site_dir, root) or m["remote"]
        if src:
            # fb: the X CDN copy, used by the page when the local file is missing or unreadable
            fb = m["remote"] if m["type"] == "photo" and m["remote"] != src else None
            media.append({"type": m["type"], "src": src, "fb": fb, "alt": m.get("alt")})
    first = next((m for m in media if m["type"] == "photo"), None)
    thumb = first["src"] if first else None
    thumb_fb = first["fb"] if first else None
    art = it["article"] or {}
    note = None
    if j:
        note = f"{layer('sources', root).relative_to(root).as_posix()}/{(it['created_at'] or 'unknown')[:7]}/{source_note_name(it, j, root)}"
    return {
        "id": it["id"], "url": it["url"], "rank": it["bookmark_rank"] or 10**9,
        "author": it["author"]["username"], "name": it["author"]["name"], "avatar": it["author"].get("avatar"),
        "likes": it["metrics"]["like_count"], "bookmarks": it["metrics"]["bookmark_count"],
        "retweets": it["metrics"]["retweet_count"], "views": it["metrics"]["impression_count"],
        "created_at": it["created_at"], "hot": it["hot"], "sensitive": it["sensitive"],
        "title": j.get("title") or art.get("title") or it["text"][:60],
        "summary": j.get("summary"), "topic": j.get("topic"), "learn_type": j.get("learn_type"),
        "score": j.get("total"), "grade": j.get("grade"), "scores": j.get("scores"),
        "comments": j.get("comments"), "toxic": j.get("toxic"), "toxic_total": j.get("toxic_total"),
        "concepts": j.get("concepts"), "retweeted_by": it.get("retweeted_by"), "outdated": bool(j.get("outdated")), "adult": bool(j.get("adult")),
        "text": it["text"], "thread": it["thread"], "quoted": it["quoted"],
        "is_article": bool(it["article"]), "article_title": art.get("title"), "article_text": art.get("text"),
        "thread_len": 1 + len(it["thread"]), "media": media, "thumb": thumb, "thumb_fb": thumb_fb, "note": note,
        "accounts": it.get("accounts") or [],
    }


def build_site(items, root=None):
    """The learning site. One X account: one site, as before. More accounts: the main site shows the main account
    and every account the user chose to show there (with a 收藏账号 filter); an account the user wanted on its own
    gets 03_Output/site/<handle>/index.html with only its bookmarks. A post two accounts bookmarked appears once."""
    from . import accounts as A
    root = root or vault_root()
    groups = A.site_groups(root)
    if len(A.all_accounts(root)) == 1:
        return _build_one(items, root, layer("outputs", root) / "site", [])
    main = None
    for sub, accs in groups:
        handles = {a.get("handle") for a in accs}
        if any(a.get("role") == "primary" for a in accs):
            handles.add("主账号")
        keep = [it for it in items if not it.get("accounts") or handles & set(it["accounts"])]
        out = _build_one(keep, root, layer("outputs", root) / "site" / sub if sub else layer("outputs", root) / "site",
                         [a.get("handle") for a in accs if a.get("handle")])
        if not sub:
            main = out
    return main


def site_paths(root) -> list:
    """Every learning site of this vault, main first (relative to the vault)."""
    from . import accounts as A
    base = layer("outputs", root).relative_to(root).as_posix() + "/site"
    return [f"{base}/{sub}/index.html" if sub else f"{base}/index.html" for sub, _ in A.site_groups(root)]


def _build_one(items, root, site_dir, handles):
    cfg = load_config(root)
    tax = taxonomy(root)
    site_dir.mkdir(parents=True, exist_ok=True)
    recs = [site_record(it, root, site_dir) for it in items]
    for r in recs:  # the judgment can flag adult content the API did not
        r["sensitive"] = r["sensitive"] or r["adult"]
    tz = ZoneInfo(cfg.get("timezone") or "UTC")
    dates = sorted(r["created_at"][:10] for r in recs if r["created_at"])
    now = dt.datetime.now(tz).strftime("%Y-%m-%d %H:%M")
    if len(handles) > 1:
        who = "、".join(f"@{h}" for h in handles) + " 的 "
    elif handles:
        who = f"@{handles[0]} 的 "
    else:
        who = f"@{cfg['owner_handle']} 的 " if cfg.get("owner_handle") else ""
    meta = f"{who}{len(recs)} 条收藏"
    if dates:
        meta += f" · 帖子发布时间 {dates[0]} 至 {dates[-1]}"
    tzname = {"America/Los_Angeles": "太平洋时间", "Asia/Shanghai": "北京时间"}.get(cfg.get("timezone"), cfg.get("timezone"))
    meta += f" · 更新于 {now}（{tzname}）"
    data = {
        "meta": meta, "vault": root.name,
        "topics": [t["name"] for t in tax["topics"]], "learn_types": tax["learn_types"],
        "dimensions": [list(d) for d in DIMENSIONS],
        "adult_count": sum(1 for r in recs if r["sensitive"]),
        "accounts": handles if len(handles) > 1 else [],
        "items": recs,
    }
    tpl = (PLUGIN_ROOT / "templates" / "site" / "index.html").read_text(encoding="utf-8")
    blob = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    out = site_dir / "index.html"
    butler = (PLUGIN_ROOT / "assets" / "x-butler.svg").read_text(encoding="utf-8")
    tpl = tpl.replace("<!--__BUTLER__-->", butler)
    out.write_text(tpl.replace("/*__DATA__*/", blob), encoding="utf-8")
    return out


WEEKLY_CSS = """body{margin:0;background:#f6f5f1;color:#1d1d1f;font:16px/1.75 -apple-system,"PingFang SC",sans-serif}
.w{max-width:680px;margin:0 auto;padding:56px 24px 80px}.kick{color:#c2185b;font-weight:700;letter-spacing:.08em;font-size:13px}
h1{font-size:34px;line-height:1.25;margin:8px 0 12px}.intro{color:#555;font-size:17px}
.item{background:#fff;border-radius:16px;padding:24px;margin:22px 0;box-shadow:0 4px 18px rgba(0,0,0,.05)}
.item .no{font-size:13px;color:#999}.item h2{font-size:21px;margin:4px 0 10px;line-height:1.4}
.b{display:inline-block;font-size:12px;font-weight:700;color:#fff;background:#c2185b;border-radius:6px;padding:1px 8px;margin-right:8px}
.b.A{background:#e07a1f}ul{padding-left:20px}a{color:#c2185b}.end{color:#777;border-top:1px solid #e6e3dc;padding-top:20px;margin-top:36px}"""


def render_weekly(spec_path, root=None):
    """Render a weekly digest from a JSON spec written by the weekly skill."""
    root = root or vault_root()
    spec = read_json(spec_path)
    e = html.escape
    parts = [f"<!DOCTYPE html><html lang='zh-CN'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
             f"<title>{e(spec['title'])}</title><style>{WEEKLY_CSS}</style></head><body><div class='w'>",
             f"<div class='kick'>{e(spec.get('issue', ''))}</div><h1>{e(spec['title'])}</h1><p class='intro'>{e(spec.get('intro', ''))}</p>"]
    for i, it in enumerate(spec["items"], 1):
        j = get_judgment(it["id"], root) or {}
        g = j.get("grade", "")
        parts.append(f"<section class='item'><div class='no'>{i:02d} · @{e(it.get('author', ''))}</div>"
                     f"<h2><span class='b {g}'>{g} {j.get('total', '')}</span>{e(it['headline'])}</h2>"
                     f"<p>{e(it.get('why', ''))}</p><ul>" + "".join(f"<li>{e(t)}</li>" for t in it.get("takeaways", [])) +
                     f"</ul><a href='{e(it.get('url', ''))}' target='_blank' rel='noopener'>读原文 ↗</a></section>")
    parts.append(f"<p class='end'>{e(spec.get('closing', ''))}</p></div></body></html>")
    out = Path(spec_path).with_suffix(".html")
    out.write_text("".join(parts), encoding="utf-8")
    return out
