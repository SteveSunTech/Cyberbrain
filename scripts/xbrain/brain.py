"""Judgments (LLM scores/classification), taxonomy, source-note rendering and
wiki helpers (unique names, duplicate search, log)."""
import datetime as dt
import json
import re
from pathlib import Path

from .config import layer, meta_dir, read_json, vault_root, write_json

DIMENSIONS = [  # key, label, max
    ("density", "信息密度", 20),
    ("scarcity", "稀缺与一手度", 20),
    ("reuse", "可复用/实操性", 15),
    ("logic", "逻辑与诚实度", 15),
    ("fit", "个人匹配度", 30),
]
TOXIC = {"ai_tone": (-20, -10), "emotional": (-10, -10), "soft_ad": (-15, -15)}

DEFAULT_TAXONOMY = {
    "topics": [
        {"name": "AI 工具与工作流", "area": "科技"},
        {"name": "AI Agent 与工程", "area": "科技"},
        {"name": "编程与软件工程", "area": "科技"},
        {"name": "AI 视频与设计", "area": "科技"},
        {"name": "知识管理与收藏整理", "area": "科技"},
        {"name": "自媒体与内容增长", "area": "其他"},
        {"name": "副业与商业", "area": "投资"},
        {"name": "投资与经济", "area": "投资"},
        {"name": "求职与职场", "area": "生活"},
        {"name": "健康与身体", "area": "健康"},
        {"name": "生活与安全", "area": "生活"},
        {"name": "其他", "area": "其他"},
    ],
    "learn_types": ["方法论", "实操教程", "开源/工具", "案例复盘", "观点讨论", "提示词", "资源合集", "资讯/娱乐", "面试题"],
}


def grade_of(total):
    if total >= 85:
        return "S"
    if total >= 70:
        return "A"
    if total >= 50:
        return "B"
    return "C"


GRADE_LABEL = {"S": "S 级 · 必读", "A": "A 级 · 值得看", "B": "B 级 · 鸡肋", "C": "C 级 · 可跳过"}


def taxonomy(root=None):
    t = read_json(meta_dir(root) / "taxonomy.json")
    if not t:
        t = DEFAULT_TAXONOMY
        write_json(meta_dir(root) / "taxonomy.json", t)
    return t


def judgment_path(pid, root=None):
    return meta_dir(root) / "judgments" / f"{pid}.json"


def get_judgment(pid, root=None):
    return read_json(judgment_path(pid, root))


def set_judgment(pid, data: dict, root=None):
    """Validate an LLM judgment and compute total/grade in code (no LLM arithmetic)."""
    tax = taxonomy(root)
    errors = []
    scores = data.get("scores", {})
    for key, label, mx in DIMENSIONS:
        v = scores.get(key)
        if not isinstance(v, (int, float)) or not 0 <= v <= mx:
            errors.append(f"scores.{key} 必须是 0–{mx} 的数字")
    topics = {t["name"] for t in tax["topics"]}
    if data.get("topic") not in topics:
        errors.append(f"topic 必须是以下之一: {sorted(topics)}（新主题先用 xbrain taxonomy-add）")
    if data.get("learn_type") not in tax["learn_types"]:
        errors.append(f"learn_type 必须是以下之一: {tax['learn_types']}")
    for k in ("title", "summary"):
        if not str(data.get(k, "")).strip():
            errors.append(f"缺少 {k}")
    toxic_total = 0
    for t in data.get("toxic", []) or []:
        lo, hi = TOXIC.get(t.get("type"), (None, None))
        pts = t.get("points")
        if lo is None or not isinstance(pts, (int, float)) or not lo <= pts <= hi:
            errors.append(f"toxic 项 {t} 不合法；type ∈ {list(TOXIC)}，分值范围见规则")
        else:
            toxic_total += pts
    if errors:
        raise ValueError("; ".join(errors))
    total = round(sum(scores[k] for k, _, _ in DIMENSIONS) + toxic_total)
    data["toxic_total"] = toxic_total
    data["total"] = total
    data["grade"] = grade_of(total)
    data["judged_at"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    data.setdefault("concepts", [])
    write_json(judgment_path(pid, root), data)
    return data


# ---------- note names (unique across the whole vault) ----------

def _registry(root=None):
    return read_json(meta_dir(root) / "note_names.json", {})


def all_note_names(root=None):
    r = vault_root() if root is None else root
    return {p.stem.lower(): p for p in r.rglob("*.md") if ".xbrain" not in p.parts and ".obsidian" not in p.parts}


def name_taken(name, root=None):
    return name.strip().lower() in all_note_names(root)


def _clean(s, n):
    s = re.sub(r"[\\/:*?\"<>|#^\[\]\n\r\t]+", " ", s or "").strip()
    return s[:n].strip()


def source_note_name(it, j, root=None):
    reg = _registry(root)
    if it["id"] in reg:
        return reg[it["id"]]
    title = (j or {}).get("title") or (it["article"] or {}).get("title") or it["text"][:30]
    base = f"{_clean(title, 40)} · @{it['author']['username']}"
    name = base
    if name_taken(name, root):
        name = f"{base} {it['id'][-6:]}"
    reg[it["id"]] = name
    write_json(meta_dir(root) / "note_names.json", reg)
    return name


def render_source_note(it, j):
    """Fully deterministic: regenerated on every build from raw + judgment."""
    fm = {
        "id": it["id"], "url": it["url"], "author": f"@{it['author']['username']}",
        "created": (it["created_at"] or "")[:10], "bookmark_rank": it["bookmark_rank"], "hot": it["hot"],
    }
    if it.get("accounts"):            # only when the vault has more than one X account
        fm["bookmarked_by"] = [f"@{h}" for h in it["accounts"]]
    if j:
        fm.update({"topic": j["topic"], "learn_type": j["learn_type"], "score": j["total"],
                   "grade": j["grade"], "outdated": bool(j.get("outdated"))})
    lines = ["---"] + [f"{k}: {json.dumps(v, ensure_ascii=False)}" for k, v in fm.items()]
    if j:
        lines.append("tags: " + json.dumps([f"topic/{j['topic'].replace(' ', '')}",
                                            f"learn/{j['learn_type'].replace('/', '-')}",
                                            f"grade/{j['grade']}"], ensure_ascii=False))
    lines += ["---", ""]
    if j:
        lines += [f"> [!abstract] {GRADE_LABEL[j['grade']]} · {j['total']}/100",
                  f"> {j['summary']}", ""]
        lines += ["| 评估维度 | 得分 | 一句话点评 |", "| --- | --- | --- |"]
        for key, label, mx in DIMENSIONS:
            lines.append(f"| {label} | {j['scores'][key]} / {mx} | {(j.get('comments') or {}).get(key, '')} |")
        tox = "；".join(f"{t['type']} {t['points']}" + (f"（{t.get('note')}）" if t.get("note") else "")
                       for t in j.get("toxic", [])) or "无"
        lines += [f"| **毒点扣分** | **{j['toxic_total']}** | {tox} |", ""]
        if j.get("concepts"):
            lines += ["**关联概念**：" + " · ".join(f"[[{c}]]" for c in j["concepts"]), ""]
        lines += [f"主题：[[{j['topic']}]] · 学什么：{j['learn_type']}", ""]
    lines += ["## 原文", "", f"[@{it['author']['username']}]({it['url']}) · {fm['created']}", "", it["text"], ""]
    for i, t in enumerate(it["thread"], 2):
        lines += [f"**{i}/**", t, ""]
    if it["article"]:
        a = it["article"]
        lines += [f"### 长文：{a['title'] or ''}", "", a["text"] or "_（正文未抓到，可用浏览器导出补齐）_", ""]
    for q in it["quoted"]:
        lines += [f"> [!quote] {q['type']} [@{q['author']}]({q['url']})"] + [f"> {l}" for l in q["text"].splitlines()] + [""]
    for m in it["media"]:
        if m["local"]:
            lines.append(f"![[{m['local']}]]" if m["type"] == "photo" else f"![]({m['local']})")
        elif m["remote"]:
            lines.append(f"![]({m['remote']})")
    return "\n".join(lines).rstrip() + "\n"


MINE_HEAD = "## 我的笔记"
MINE_HINT = "<!-- 这一节以下是你自己的地盘，xbrain build 永远原样保留。上面的部分每次 build 会重新生成。 -->"


def _split_mine(text):
    """Split a source note into (generated part, Dixin's own part)."""
    if MINE_HEAD in text:
        gen, mine = text.split(MINE_HEAD, 1)
        mine = mine.replace(MINE_HINT, "", 1).strip("\n")
        return gen.rstrip() + "\n", mine
    return text.rstrip() + "\n", ""


def _digest(text):
    import hashlib
    return hashlib.sha256(text.rstrip().encode("utf-8")).hexdigest()[:16]


def write_source_notes(items, root=None):
    """Regenerate source notes without ever losing Dixin's edits.

    - Text under "## 我的笔记" is carried over on every build.
    - If the generated part was edited by hand since the last build, the note is
      left alone and reported (the hash of what we last wrote tells us).
    - Notes from before hashes existed: if they differ from a fresh render, they
      are treated as hand-edited too. Nothing a human wrote is overwritten.
    """
    root = root or vault_root()
    out = layer("sources", root)
    hashes_path = meta_dir(root) / "note_hashes.json"
    hashes = read_json(hashes_path, {}) or {}
    backup_dir = meta_dir(root) / "fresh_renders" / dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    n, skipped = 0, []
    for it in items:
        j = get_judgment(it["id"], root)
        name = source_note_name(it, j, root)
        month = (it["created_at"] or "unknown")[:7]
        p = out / month / f"{name}.md"
        p.parent.mkdir(parents=True, exist_ok=True)
        gen = render_source_note(it, j)
        mine = ""
        if p.exists():
            old = p.read_text(encoding="utf-8")
            old_gen, mine = _split_mine(old)
            known = hashes.get(it["id"])
            edited = (_digest(old_gen) != known) if known else (_digest(old_gen) != _digest(gen))
            if edited:
                # Never overwrite: keep Dixin's version, put the fresh render next to it in .xbrain/fresh_renders.
                dst = backup_dir / p.relative_to(root)
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_text(gen, encoding="utf-8")
                skipped.append(str(p.relative_to(root)))
                continue
        text = gen + "\n" + MINE_HEAD + "\n\n" + MINE_HINT + "\n" + (("\n" + mine + "\n") if mine else "")
        hashes[it["id"]] = _digest(gen)
        if not p.exists() or p.read_text(encoding="utf-8") != text:
            p.write_text(text, encoding="utf-8")
            n += 1
    write_json(hashes_path, hashes)
    return {"changed": n, "skipped": skipped,
            "fresh_dir": str(backup_dir.relative_to(root)) if skipped else ""}


# ---------- topic hub pages ----------

TOPIC_START, TOPIC_END = "<!-- xbrain:topic:start -->", "<!-- xbrain:topic:end -->"
def render_topic_block(topic, entries):
    """entries: [(note_name, judgment, created)] for one topic. Deterministic, rebuilt on every build."""
    by = {g: sorted([e for e in entries if e[1]["grade"] == g], key=lambda e: -e[1]["total"]) for g in "SABC"}
    lines = [TOPIC_START, f"## 收藏一览（自动生成）", "",
             f"共 {len(entries)} 条：S {len(by['S'])} · A {len(by['A'])} · B {len(by['B'])} · C {len(by['C'])}。"
             "这一节每次 build 自动更新，别在这里写字；你的想法写在下面的「## 我的笔记」。", ""]
    if not (by["S"] or by["A"] or by["B"]):
        lines += ["> [!note] 这个主题目前只有 C 级收藏，还没有值得沉淀成知识的内容。以后有 B 级以上的收藏进来，会自动补进 wiki。", ""]
    for g in "SAB":
        if by[g]:
            lines += [f"### {GRADE_LABEL[g]}（{len(by[g])}）"]
            lines += [f"- [[{n}]] · {j['total']} 分 · {j['summary']}" for n, j, _ in by[g]]
            lines.append("")
    if by["C"]:
        cs = by["C"]  # all of them, highest score first
        lines += [f"### {GRADE_LABEL['C']}（{len(cs)}）"]
        lines += [f"- [[{n}]] · {j['total']} 分" for n, j, _ in cs]
        lines.append("")
    lines.append(TOPIC_END)
    return "\n".join(lines)


def write_topic_pages(items, root=None):
    """Every topic gets a page in 02_Wiki/topics, so [[主题]] links in source notes always resolve.
    Only the marked block is ours; text the agent or Dixin wrote around it is kept."""
    root = root or vault_root()
    tdir = layer("wiki", root) / "topics"
    tdir.mkdir(parents=True, exist_ok=True)
    tax = taxonomy(root)
    groups = {t["name"]: [] for t in tax["topics"]}
    for it in items:
        j = get_judgment(it["id"], root)
        if j:
            groups.setdefault(j["topic"], []).append((source_note_name(it, j, root), j, it["created_at"]))
    area = {t["name"]: t.get("area", "") for t in tax["topics"]}
    created, changed = [], 0
    for topic, entries in groups.items():
        p = tdir / f"{topic}.md"
        block = render_topic_block(topic, entries)
        if p.exists():
            text = p.read_text(encoding="utf-8")
            if TOPIC_START in text and TOPIC_END in text:
                pre, rest = text.split(TOPIC_START, 1)
                new = pre + block + rest.split(TOPIC_END, 1)[1]
            elif "## 我的笔记" in text:
                pre, mine = text.split("## 我的笔记", 1)
                new = pre.rstrip() + "\n\n" + block + "\n\n## 我的笔记" + mine
            else:
                new = text.rstrip() + "\n\n" + block + "\n"
        else:
            new = (f"---\ntype: topic\narea: {json.dumps(area.get(topic, ''), ensure_ascii=False)}\n"
                   f"updated: {dt.date.today().isoformat()}\n---\n# {topic}\n\n"
                   f"这个主题页由 xbrain 自动建立。有 B 级以上收藏沉淀进来后，Agent 会在这里补上概述和核心 wiki 页。\n\n"
                   f"{block}\n\n## 我的笔记\n\n")
            created.append(topic)
        if not p.exists() or p.read_text(encoding="utf-8") != new:
            p.write_text(new, encoding="utf-8")
            changed += 1
    return {"created": created, "changed": changed}


# ---------- wiki helpers ----------

def find_similar(query, root=None, top=10):
    """Search wiki pages by name, aliases and body so the LLM can update instead of duplicating."""
    terms = [t.lower() for t in re.split(r"\s+", query) if t]
    hits = []
    for p in layer("wiki", root).rglob("*.md"):
        body = p.read_text(encoding="utf-8").lower()
        name = p.stem.lower()
        m = re.search(r"^aliases:\s*(.+)$", body, re.M)
        aliases = m.group(1) if m else ""
        score = sum(5 * (t in name) + 3 * (t in aliases) + min(body.count(t), 5) for t in terms)
        if score:
            hits.append((score, p))
    hits.sort(key=lambda x: -x[0])
    return [(s, str(p.relative_to(root or vault_root()))) for s, p in hits[:top]]


def append_log(kind, msg, root=None):
    p = layer("system", root) / "log.md"
    p.parent.mkdir(parents=True, exist_ok=True)
    stamp = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    with p.open("a", encoding="utf-8") as f:
        f.write(f"\n## [{stamp}] {kind} | {msg}\n")
