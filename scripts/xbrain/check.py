"""`xbrain check`: health checks over the whole vault, run after every build.

Deterministic (no LLM): catches data that is wrong or broken, so a bad sync,
a bad scoring batch or a template bug shows up the same day.
Optional golden set (.xbrain/eval/golden.json) checks that scoring still agrees
with grades Dixin confirmed: [{"id": "...", "min": "B", "max": "S", "why": "..."}].
"""
from __future__ import annotations

import re
from pathlib import Path

from . import brain, normalize
from .config import layer, meta_dir, read_json, vault_root

ORDER = "CBAS"
LINK = re.compile(r"\[\[([^\]|#]+)(?:[#|][^\]]*)?\]\]")


def run(root: Path | None = None) -> dict:
    root = root or vault_root()
    tax = brain.taxonomy(root)
    topics = {t["name"] for t in tax["topics"]}
    errors, warnings = [], []

    def err(kind, msg):
        errors.append({"check": kind, "detail": msg})

    def warn(kind, msg):
        warnings.append({"check": kind, "detail": msg})

    items = normalize.all_items(root)
    ids = {it["id"] for it in items}
    judged = {}
    for it in items:
        j = brain.get_judgment(it["id"], root)
        if j:
            judged[it["id"]] = (it, j)

    # 1. judgments are internally consistent
    for pid, (it, j) in judged.items():
        s = j.get("scores", {})
        total = round(sum(s.get(k, 0) for k, _, _ in brain.DIMENSIONS) + (j.get("toxic_total") or 0))
        if total != j.get("total"):
            err("score_sum", f"{pid}: 分项加总 {total} ≠ total {j.get('total')}")
        if brain.grade_of(j.get("total", 0)) != j.get("grade"):
            err("grade", f"{pid}: {j.get('total')} 分不该是 {j.get('grade')}")
        if j.get("topic") not in topics:
            err("topic", f"{pid}: 主题「{j.get('topic')}」不在 taxonomy 里")
        if j.get("learn_type") not in tax["learn_types"]:
            err("learn_type", f"{pid}: 学什么「{j.get('learn_type')}」不合法")
        if not str(j.get("summary", "")).strip():
            err("summary", f"{pid}: summary 为空")
        if re.match(r"^(转述|转载|搬运)", str(j.get("summary", ""))):
            warn("summary_style", f"{pid}: summary 只说了转述，没写图里/原帖里的真正结论")

    # 2. coverage: every bookmark judged, every judged one has a note
    unjudged = sorted(ids - set(judged))
    if unjudged:
        warn("unscored", f"{len(unjudged)} 条还没评分（例如 {', '.join(unjudged[:3])}）")
    reg = read_json(meta_dir(root) / "note_names.json", {}) or {}
    names = {p.stem.lower() for p in root.rglob("*.md") if ".xbrain" not in p.parts and ".obsidian" not in p.parts}
    missing_notes = [pid for pid in judged if pid in reg and str(reg[pid]).lower() not in names]
    if missing_notes:
        err("source_note", f"{len(missing_notes)} 条评过分但笔记文件不见了（例如 {missing_notes[:3]}）")

    # 3. local media files exist
    from .videos import VIDEO_EXT, load_manifest
    on_github = load_manifest(root)          # videos kept as GitHub release attachments count as stored
    gone = [(it["id"], m["local"]) for it in items for m in it["media"]
            if m.get("local") and not (root / m["local"]).exists() and m["local"] not in on_github]
    vids = [g for g in gone if Path(g[1]).suffix.lower() in VIDEO_EXT]
    imgs = [g for g in gone if g not in vids]
    if imgs:
        err("media", f"{len(imgs)} 个本地图片文件不存在（例如 {imgs[0][1]}）")
    if vids:
        warn("videos", f"{len(vids)} 个视频还没存到 GitHub，Mac 下次拉取时会从 X 补下载再上传（例如 {vids[0][1]}）")

    # 4. wiki: every topic has a page, every [[link]] resolves, 我的笔记 kept
    wiki = layer("wiki", root)
    for t in sorted(topics):
        if not (wiki / "topics" / f"{t}.md").exists():
            err("topic_page", f"主题「{t}」没有 wiki 页")
    aliases = set()
    for p in root.rglob("*.md"):
        if ".xbrain" in p.parts:
            continue
        head = p.read_text(encoding="utf-8", errors="ignore")[:1500]
        m = re.search(r"^aliases:\s*\[(.*?)\]", head, re.M)
        if m:
            aliases |= {a.strip().strip("\"'").lower() for a in m.group(1).split(",") if a.strip()}
    broken = {}
    for p in wiki.rglob("*.md"):
        for target in LINK.findall(p.read_text(encoding="utf-8", errors="ignore")):
            t = target.strip().lower()
            if t not in names and t not in aliases and not (root / target).exists():
                broken.setdefault(target.strip(), p.relative_to(root).as_posix())
    if broken:
        k, v = next(iter(broken.items()))
        warn("wiki_links", f"wiki 里有 {len(broken)} 个断链（例如 [[{k}]]，在 {v}）")
    no_mine = [p for p in (wiki / "topics").glob("*.md") if "## 我的笔记" not in p.read_text(encoding="utf-8")]
    if no_mine:
        warn("my_notes", f"{len(no_mine)} 个主题页缺「## 我的笔记」（例如 {no_mine[0].name}）")

    # 5. the site is there and not older than the data
    site = layer("outputs", root) / "site" / "index.html"
    if not site.exists():
        err("site", "学习站 index.html 不存在")
    else:
        latest = max((brain.judgment_path(pid, root).stat().st_mtime for pid in judged), default=0)
        if latest > site.stat().st_mtime + 1:
            warn("site_stale", "学习站比最新的评分旧，需要重新 build")
        html = site.read_text(encoding="utf-8", errors="ignore")
        if "/*__DATA__*/" in html or "<!--__BUTLER__-->" in html:
            err("site_template", "学习站里还有没替换的模板占位符")

    # 6. golden set: grades Dixin confirmed must still hold
    golden = read_json(meta_dir(root) / "eval" / "golden.json", []) or []
    g_pass, g_fail = 0, []
    for g in golden:
        j = judged.get(g["id"], (None, None))[1]
        got = (j or {}).get("grade")
        lo, hi = ORDER.index(g.get("min", "C")), ORDER.index(g.get("max", "S"))
        if got and lo <= ORDER.index(got) <= hi:
            g_pass += 1
        else:
            g_fail.append(f"{g['id']} 应在 {g.get('min','C')}–{g.get('max','S')}，现在是 {got or '未评'}（{g.get('why','')}）")
    for f in g_fail:
        err("golden", f)

    return {"ok": not errors, "items": len(items), "judged": len(judged),
            "golden": {"total": len(golden), "pass": g_pass},
            "errors": errors, "warnings": warnings}
