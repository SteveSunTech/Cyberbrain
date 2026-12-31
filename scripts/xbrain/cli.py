"""xbrain command line. Every command is deterministic; the LLM calls these as tools."""
import argparse
import datetime as dt
import json
import shutil
import sys
from pathlib import Path

from . import brain, normalize, site
from .config import LAYERS, layer, load_config, load_state, meta_dir, read_json, save_config, token_path, vault_root

TPL = Path(__file__).resolve().parents[2] / "templates" / "vault"
WIKI_DIRS = ["topics", "concepts", "methods", "entities", "projects", "decisions", "assets"]
OUTPUT_DIRS = ["00_选题库", "01_内容母版", "02_平台发布/小红书", "02_平台发布/X", "02_平台发布/LinkedIn",
               "03_周刊", "99_运营复盘", "site"]
ROOT_FILES = ["AGENTS.md", "CLAUDE.md", "AI-START.md", "SOURCE_OF_TRUTH.md"]
SYSTEM_FILES = ["index.md", "log.md", "写作风格.md"]


def cmd_init(a):
    root = Path(a.vault).expanduser().resolve() if a.vault else vault_root()
    root.mkdir(parents=True, exist_ok=True)
    (root / ".xbrain").mkdir(exist_ok=True)
    for name in LAYERS.values():
        (root / name).mkdir(parents=True, exist_ok=True)
    for d in WIKI_DIRS:
        (root / LAYERS["wiki"] / d).mkdir(exist_ok=True)
    for d in OUTPUT_DIRS:
        (root / LAYERS["outputs"] / d).mkdir(parents=True, exist_ok=True)
    for f in ROOT_FILES:
        if not (root / f).exists():
            shutil.copy(TPL / f, root / f)
    for f in SYSTEM_FILES:
        if not (root / LAYERS["system"] / f).exists():
            shutil.copy(TPL / "04_System" / f, root / LAYERS["system"] / f)
    butler = root / LAYERS["system"] / "x-butler.svg"
    if not butler.exists():
        shutil.copy(TPL.parents[1] / "assets" / "x-butler.svg", butler)
    gi = root / ".gitignore"
    if not gi.exists():
        gi.write_text(".obsidian/workspace*.json\n.DS_Store\n*.tmp\n", encoding="utf-8")
    cfg = load_config(root)
    if a.client_id:
        cfg["x"]["client_id"] = a.client_id
    save_config(cfg, root)
    brain.taxonomy(root)
    from . import accounts as A
    A.register_vault(root, cfg.get("owner_handle"))
    brain.append_log("init", "vault initialized", root)
    print(f"已初始化: {root}")


# What the user sees: seven stages. Internal steps map onto them.
STAGES = [
    (1, "准备", "检查环境，建好你的库"),
    (2, "搬收藏", "把 X 收藏全部搬进库里"),
    (3, "整理", "给每条收藏打分、分主题"),
    (4, "建知识库", "把好内容沉淀成互相链接的 wiki"),
    (5, "看成果", "打开学习站和 Obsidian"),
    (6, "自动任务", "每天定时在云端同步，每周五出周刊"),
    (7, "写内容", "从收藏里找选题，写成可以直接发的内容"),
]
STEP_STAGE = {"init": 1, "full_sync": 2, "scoring": 3, "topics": 3, "wiki": 4, "site": 5, "cloud": 6, "content": 7, "done": 7}


def full_sync_done(root) -> bool:
    """The one fact the 管家 must never get wrong: a vault that already holds bookmarks has had its full import.
    Older vaults never set the flag, so having bookmarks counts on its own."""
    ob = load_config(root).get("onboarding") or {}
    return ob.get("full_sync") == "done" or bool(load_state(root)["known"])


def schedule_answered(ob: dict) -> bool:
    # "autosync" is the answer from before the cloud schedule existed; it still counts as answered
    return ob.get("cloud") in ("on", "off") or ob.get("autosync") in ("on", "off")


def next_onboarding_step(root, init):
    """Deterministic state machine: the code decides where onboarding stands, the agent only talks.
    The user is asked only at the schedule and content steps; everything else has a default.
    Once bookmarks are in, the answer is never "full_sync" again."""
    if not init:
        return "init"
    cfg = load_config(root)
    ob = cfg.get("onboarding") or {}
    if schedule_answered(ob) and ob.get("content") in ("done", "skip"):
        return "done"   # finished once; new bookmarks are daily work, not onboarding
    if not full_sync_done(root):
        return "full_sync"
    items = normalize.all_items(root, cfg.get("since"))
    if not all(brain.get_judgment(it["id"], root) for it in items):
        return "scoring"
    if ob.get("topics") not in ("done", "skip"):
        return "topics"
    if not any((root / LAYERS["wiki"]).rglob("*.md")):
        return "wiki"
    if not (root / LAYERS["outputs"] / "site" / "index.html").exists() or ob.get("site") != "done":
        return "site"
    if not schedule_answered(ob):
        return "cloud"
    if ob.get("content") not in ("done", "skip"):
        return "content"
    return "done"


def onboarding_view(root, init):
    step = next_onboarding_step(root, init)
    n = STEP_STAGE[step]
    bar = "▓" * n + "░" * (len(STAGES) - n)
    return {"step": step, "stage": n, "stage_label": STAGES[n - 1][1], "progress": f"{bar} {n}/{len(STAGES)}",
            "stages": [{"n": i, "label": l, "what": w} for i, l, w in STAGES]}


def cmd_status(a):
    root = vault_root()
    init = (meta_dir(root) / "config.json").exists()
    out = {"vault": str(root), "initialized": init}
    ob = onboarding_view(root, init)
    out["onboarding_next"] = ob["step"]
    out["onboarding"] = ob
    if init:
        cfg = load_config(root)
        state = load_state(root)
        items = normalize.all_items(root, cfg.get("since"))
        judged = sum(1 for it in items if brain.get_judgment(it["id"], root))
        out.update({
            "x_client_id_set": bool(cfg["x"].get("client_id")),
            "x_logged_in": _logged_in(root),
            "bookmarks_stored": len(state["known"]),
            "in_scope_since": cfg.get("since"), "in_scope": len(items),
            "judged": judged, "pending": len(items) - judged,
            "last_sync": cfg["sync"].get("last_run"), "sync_schedule": cfg["sync"].get("schedule"),
            "content": cfg.get("content"),
            "first_run": len(state["known"]) == 0,
        })
    print(json.dumps(out, ensure_ascii=False, indent=2))


def _logged_in(root):
    from . import tokenstore
    return tokenstore.has_token(None, root)


def cmd_snooze(a):
    from . import autosync
    s = autosync.load_settings()
    s["onboarding_snooze"] = not a.off
    autosync.save_settings(s)
    print("已停止首次引导提醒" if not a.off else "已恢复首次引导提醒")


def cmd_doctor(a):
    """Environment check for onboarding. Prints JSON; each problem comes with a fix the agent can read out."""
    import os
    import platform
    from . import autosync
    root = vault_root()
    probe = root if root.exists() else root.parent
    while not probe.exists():
        probe = probe.parent
    free_gb = shutil.disk_usage(probe).free / 1e9
    checks = []
    py_ok = sys.version_info >= (3, 9)
    checks.append({"name": "python", "ok": py_ok, "detail": platform.python_version(),
                   "fix": None if py_ok else "需要 Python 3.9 以上。macOS 上装 Xcode 命令行工具即可：xcode-select --install"})
    checks.append({"name": "disk", "ok": free_gb > 5, "detail": f"可用 {free_gb:.0f} GB",
                   "fix": None if free_gb > 5 else "空间不足 5GB，只下图片不下视频（x.video_quality=none）"})
    claude = autosync.find_claude()
    checks.append({"name": "claude_cli", "ok": bool(claude), "detail": claude,
                   "fix": None if claude else "不影响使用：新收藏在下次对话里评分。只有选了后台评分（autosync --score-in background）才需要它"})
    if claude and autosync.load_settings().get("score_in") == "background":
        li = autosync.claude_logged_in(claude)
        checks.append({"name": "claude_cli_login", "ok": li is not False, "detail": {True: "已登录", False: "未登录", None: "未知"}[li],
                       "fix": None if li is not False else autosync.NOT_LOGGED_IN})
    trial = int(os.environ.get("XBRAIN_TRIAL_LIMIT") or 0) or None
    out = {"vault": str(root), "vault_exists": root.exists(),
           "vault_initialized": (meta_dir(root) / "config.json").exists(),
           "trial_limit": trial, "free_gb": round(free_gb, 1),
           "media_estimate_gb_per_1000": 5.5, "checks": checks,
           "ok": all(c["ok"] for c in checks if not c["name"].startswith("claude_cli"))}
    print(json.dumps(out, ensure_ascii=False, indent=2))


def cmd_login(a):
    """Authorize one X account. The token is saved only after checking whose it is: the main account's goes where
    it always did; any other account is never mixed into the main one (see accounts.identify)."""
    from . import x_api, tokenstore, accounts as A
    root = vault_root()
    cfg = load_config(root)
    cid = a.client_id or cfg["x"].get("client_id")
    if not cid:
        sys.exit("需要 X 应用的 Client ID：xbrain x-login --client-id <ID>")
    cfg["x"]["client_id"] = cid
    save_config(cfg, root)
    tok = x_api.login(cid, cfg["x"].get("redirect_port", 8765), store=False)
    me = x_api.me_for(tok)
    r = A.identify(root, uid=me.get("id"), handle=me.get("username"), wanted=a.account, source="x-login")
    acct = r["account"]
    if me.get("name") and not acct.get("name"):
        acct = A.update(root, acct, name=me["name"])
    tokenstore.save(tok, acct, root)
    out = {"account": acct.get("handle"), "role": acct.get("role"), "nth": r["nth"],
           "new_account_detected": r["new_account_detected"]}
    if acct.get("role") != "primary":
        out["next_step"] = A.next_step(root, acct)
        if r["new_account_detected"]:
            out["message"] = A.detected_message(root, acct, r["nth"])
        A.finish_if_done(root, A.find(root, acct.get("handle")))
    brain.append_log("x-login", f"@{acct.get('handle')} role={acct.get('role')} new={r['new_account_detected']}", root)
    print(json.dumps(out, ensure_ascii=False, indent=2))


def cmd_sync(a):
    from .sync import sync
    from . import accounts as A
    run = sync(full=a.full, limit=a.limit, dry_run=a.dry_run, account=a.account, baseline=a.baseline)
    brain.append_log("sync", f"{('@' + run['handle'] + ' ') if run.get('handle') else ''}{run['mode']} new={run['new']} "
                             f"already_in_vault={run.get('already_in_vault', 0)} seen={run['seen']} end={run['reached_end']}")
    if a.account and not a.dry_run:
        A.finish_if_done(vault_root(), A.resolve(vault_root(), a.account))
    print(json.dumps(run, ensure_ascii=False))


def cmd_fill_articles(a):
    from .sync import fill_articles
    if a.dry_run:
        from .normalize import all_items
        n = sum(1 for it in all_items() if it["article"] and not it["article"]["complete"])
        print(f"缺正文的长文 {n} 篇")
        return
    r = fill_articles()
    brain.append_log("fill-articles", f"requested={r['requested']} filled={r['filled']}")
    print(json.dumps(r, ensure_ascii=False))


def cmd_import_capture(a):
    """Import the JSON that scripts/browser/capture_bookmarks.js saved to Downloads."""
    from .webimport import import_file
    root = vault_root()
    if a.file:
        src = Path(a.file).expanduser()
    else:
        cands = sorted(Path("~/Downloads").expanduser().glob("cyberbrain-bookmarks-*.json"),
                       key=lambda p: p.stat().st_mtime)
        if not cands:
            print("Downloads 里没有 cyberbrain-bookmarks-*.json")
            sys.exit(1)
        src = cands[-1]
    dst = layer("inbox", root) / src.name
    if src.resolve() != dst.resolve():
        shutil.move(str(src), dst)
    import os
    from . import accounts as A
    from .webimport import capture_gaps, read_export
    gaps = None if a.force else capture_gaps(dst)
    if gaps:
        print(json.dumps({"imported": False, "incomplete": gaps, "file": str(dst),
                          "message": "这次没抓全，先不导入，不然中间漏掉的收藏以后也补不回来。请从 https://x.com/home 重新抓一次。"
                          "连续两次都这样、而且条数一样，说明收藏页已经到底了，可以加 --force 导入。"},
                         ensure_ascii=False, indent=2))
        sys.exit(4)
    _, viewer = read_export(dst)
    who = A.identify(root, uid=(viewer or {}).get("id"), handle=(viewer or {}).get("handle"),
                     wanted=a.account, source="capture") if (viewer or a.account) else {"account": A.primary(root),
                                                                                        "new_account_detected": False}
    acct = who["account"]
    if who["new_account_detected"] or (acct.get("role") != "primary" and acct.get("merge") != "merge"):
        # a capture from another X account than the main one, and the user has not decided yet where it goes
        print(json.dumps({"imported": False, "new_account_detected": who["new_account_detected"],
                          "account": acct.get("handle"), "nth": A.nth(root, acct), "file": str(dst),
                          "message": A.detected_message(root, acct, A.nth(root, acct)) if who["new_account_detected"]
                          else f"@{acct.get('handle')} 还没决定放进哪个库，先走「连接另一个 X 账号」的流程",
                          "next_step": A.next_step(root, acct)}, ensure_ascii=False, indent=2))
        sys.exit(3)
    limit = a.limit or int(os.environ.get("XBRAIN_TRIAL_LIMIT") or 0) or None
    r = import_file(dst, root, limit=limit, account=None if acct.get("role") == "primary" else acct.get("handle"))
    brain.append_log("import-capture", f"{dst.name} @{acct.get('handle')} added={r['added']} enriched={r['enriched']} "
                                       f"already_in_vault={r['already_in_vault']}")
    if acct.get("role") != "primary":
        A.update(root, acct, imported="done", imported_at=dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"))
        r["next_step"] = A.next_step(root, A.find(root, acct.get("handle")))
        print(json.dumps({"file": str(dst.relative_to(root)), **r}, ensure_ascii=False))
        return
    if load_state(root)["known"]:
        cfg = load_config(root)
        cfg.setdefault("onboarding", {})["full_sync"] = "done"   # the 管家's memory: never offer the full import again
        save_config(cfg, root)
    from . import autosync
    autosync.note_free_fill(root, bookmarks=True)
    print(json.dumps({"file": str(dst.relative_to(root)), **r}, ensure_ascii=False))


def cmd_capture_known(a):
    """The line to run in the browser before capture_bookmarks.js, so it stops at bookmarks already stored."""
    from . import accounts as A
    root = vault_root()
    state = load_state(root)
    mine = A.owned_ids(root, A.resolve(root, a.account), state)
    ids = [i for i in state["order"] if i in mine][:a.limit]
    ids += [i for i in mine if i not in set(ids)][:max(0, a.limit - len(ids))]
    print(f"window.__cyberbrain_known = {json.dumps(ids)};")


def cmd_manual_sync(a):
    from . import cloud
    print(json.dumps(cloud.manual_options(vault_root()) if a.check else cloud.manual_sync(vault_root()),
                     ensure_ascii=False, indent=2))


def cmd_thread_candidates(a):
    """[[status_id, username], ...] for bookmarks whose thread is missing (for capture_threads.js)."""
    from .sync import threads_missing_path
    root = vault_root()
    missed = set(read_json(threads_missing_path(root), []) or [])
    out = []
    for it in normalize.all_items(root):
        j = brain.get_judgment(it["id"], root) or {}
        if (it["id"] in missed and not it["thread"]) or "推文串缺失" in _rescore_reason(it, j):
            sid = it["url"].rsplit("/", 1)[-1]
            out.append([sid, it["author"]["username"] or "i"])
    print(json.dumps(out, ensure_ascii=False))


def cmd_import_threads(a):
    from .webimport import import_threads
    from .sync import refetch_media
    root = vault_root()
    if a.file:
        src = Path(a.file).expanduser()
    else:
        cands = sorted(Path("~/Downloads").expanduser().glob("cyberbrain-threads-*.json"),
                       key=lambda p: p.stat().st_mtime)
        if not cands:
            print("Downloads 里没有 cyberbrain-threads-*.json")
            sys.exit(1)
        src = cands[-1]
    dst = layer("inbox", root) / src.name
    if src.resolve() != dst.resolve():
        shutil.move(str(src), dst)
    r = import_threads(dst, root)
    from . import autosync
    done = set(r["ids"]) | set(r["no_thread"])
    for it in normalize.all_items(root):          # retweets are captured under the original's status id
        if it["url"].rsplit("/", 1)[-1] in done:
            done.add(it["id"])
    autosync.note_free_fill(root, thread_ids=done)
    r["media_downloaded_for"] = refetch_media() if r["new_media"] and not a.no_media else 0
    brain.append_log("import-threads", f"{dst.name} filled={r['filled']} new_media={r['new_media']}")
    print(json.dumps(r, ensure_ascii=False))


def cmd_serve(a):
    from . import serve
    print(json.dumps(serve.ensure(port=a.port), ensure_ascii=False))


def cmd_check(a):
    from . import check
    r = check.run()
    if a.json:
        print(json.dumps(r, ensure_ascii=False, indent=1))
    else:
        print(f"检查 {r['items']} 条收藏（已评 {r['judged']}）：" + ("全部通过" if r["ok"] else f"{len(r['errors'])} 个错误"))
        for e in r["errors"]:
            print(f"  ✗ [{e['check']}] {e['detail']}")
        for w in r["warnings"]:
            print(f"  ! [{w['check']}] {w['detail']}")
        if r["golden"]["total"]:
            print(f"  评分基准集：{r['golden']['pass']}/{r['golden']['total']} 通过")
    sys.exit(0 if r["ok"] else 1)


def cmd_autosync(a):
    from . import autosync
    s = autosync.load_settings()
    if a.action in ("on", "off"):
        s["enabled"] = a.action == "on"
        if a.action == "on":
            s["vault"] = str(vault_root())
        if a.min_hours is not None:
            s["min_hours"] = a.min_hours
    if a.score_in:
        s["score_in"] = a.score_in
    if a.action in ("on", "off") or a.score_in:
        autosync.save_settings(s)
    s["last"] = read_json(meta_dir(Path(s["vault"])) / "autosync_last.json", {}) if s.get("vault") else {}
    print(json.dumps(s, ensure_ascii=False, indent=2))


def cmd_backup(a):
    from . import backup
    root = vault_root()
    if a.setup or a.remote:
        backup.setup(root, a.remote)
    r = backup.run(root, a.message or f"backup {dt.datetime.now():%Y-%m-%d %H:%M}")
    brain.append_log("backup", json.dumps(r, ensure_ascii=False))
    print(json.dumps(r, ensure_ascii=False))


def cmd_autosync_run(a):
    from . import autosync
    msg = autosync.run_hook(str(Path(__file__).resolve().parents[1] / "xbrain_cli.py"))
    if msg:
        print(msg)


def cmd_autosync_worker(a):
    from . import autosync
    autosync.worker(do_sync=a.sync, do_weekly=a.weekly)


def cmd_autoscore_finish(a):
    from . import autosync
    print(json.dumps(autosync.finish_session_scoring(vault_root(), skip=a.skip), ensure_ascii=False, indent=2))


def cmd_autosync_now(a):
    from . import autosync
    rec = autosync.run_now()
    print(rec.get("report", ""))
    print(json.dumps({k: rec.get(k) for k in ("new", "pending", "videos_pending", "site_url", "error",
                                              "credits_depleted", "busy", "skipped")},
                     ensure_ascii=False))


def cmd_autosync_watch(a):
    from . import autosync
    sys.exit(autosync.watch())


def cmd_weekly(a):
    from . import autosync
    s = autosync.load_settings()
    if a.action in ("on", "off"):
        s["weekly"] = a.action == "on"
        if s["weekly"] and not s.get("weekly_since"):
            s["weekly_since"] = autosync._local_now(vault_root()).date().isoformat()
        s.setdefault("vault", str(vault_root()))
        autosync.save_settings(s)
    sat, fri, issue = autosync.weekly_window(autosync._local_now(vault_root()))
    print(json.dumps({"weekly": s.get("weekly", False), "next_issue": issue,
                      "range": f"{sat} 至 {fri}"}, ensure_ascii=False))


def cmd_media(a):
    from .sync import refetch_media
    n = refetch_media()
    brain.append_log("media", f"refetched media for {n} posts")
    print(f"补下载了 {n} 条收藏的媒体")


def cmd_import(a):
    from .webimport import import_file
    r = import_file(a.file, account=a.account)
    brain.append_log("import-web", f"{Path(a.file).name} added={r['added']} enriched={r['enriched']}")
    print(json.dumps(r, ensure_ascii=False))


def _pending(root, cfg):
    return [it for it in normalize.all_items(root, cfg.get("since")) if not brain.get_judgment(it["id"], root)]


def cmd_pending(a):
    from . import autosync
    root = vault_root()
    autosync.touch_claim(root)          # an active scorer keeps its claim on the queue
    items = _pending(root, load_config(root))
    sel = items[a.offset: (a.offset + a.limit) if a.limit else None]
    if a.ids_only:
        print("\n".join(it["id"] for it in sel))
        return
    print(f"# 待评分 {len(items)} 条，显示第 {a.offset + 1}–{a.offset + len(sel)} 条")
    for it in sel:
        if a.show:
            print("\n=====\n" + normalize.as_reading_text(it, a.max_chars))
        else:
            print(it["id"], f"@{it['author']['username']}", (it["text"] or "")[:60].replace("\n", " "))


def _rescore_reason(it, j, short_chars=140):
    """Why a judged item may have been under-scored because the scorer only read text."""
    import re as _re
    body = _re.sub(r"https?://\S+", "", it["text"] or "").strip()
    photos = [m for m in it["media"] if m["type"] == "photo"]
    reasons = []
    if photos and not it["article"] and not it["thread"] and len(body) < short_chars:
        reasons.append("短文带图")
    if not it["thread"] and ("🧵" in (it["text"] or "") or _re.search(r"\bthread\b|下面是|如下[:：]?$", it["text"] or "", _re.I)):
        reasons.append("推文串缺失")
    if photos and not reasons:
        reasons.append("带图")
    return reasons


def cmd_rescore_candidates(a):
    root = vault_root()
    grades = set((a.grades or "B,C").split(","))
    out = []
    for it in normalize.all_items(root):
        j = brain.get_judgment(it["id"], root)
        if not j or j.get("grade") not in grades:
            continue
        r = _rescore_reason(it, j)
        if a.short_only and "短文带图" not in r and "推文串缺失" not in r:
            continue
        if r:
            out.append((it["id"], j["grade"], j["total"], r))
    if a.ids_only:
        print("\n".join(o[0] for o in out))
        return
    from collections import Counter
    c = Counter(r for o in out for r in o[3])
    print(json.dumps({"count": len(out), "by_grade": Counter(o[1] for o in out), "by_reason": c},
                     ensure_ascii=False))


def cmd_show(a):
    for pid in a.ids:
        it = normalize.normalize(pid, vault_root())
        print("\n=====\n" + (normalize.as_reading_text(it, a.max_chars) if it else f"找不到 {pid}"))


def cmd_judge(a):
    raw = Path(a.file).read_text(encoding="utf-8") if a.file else a.json
    data = json.loads(raw)
    batch = data if isinstance(data, list) else [dict(data, id=a.id)]
    ok, bad = 0, []
    for d in batch:
        pid = d.pop("id", None)
        try:
            j = brain.set_judgment(pid, d)
            ok += 1
            print(f"{pid}: {j['total']} {j['grade']}")
        except ValueError as e:
            bad.append(pid)
            print(f"{pid}: 错误 {e}")
    if bad:
        sys.exit(1)


def cmd_tax_add(a):
    root = vault_root()
    t = brain.taxonomy(root)
    if a.kind == "topic":
        if a.name not in [x["name"] for x in t["topics"]]:
            t["topics"].append({"name": a.name, "area": a.area or "其他"})
    elif a.name not in t["learn_types"]:
        t["learn_types"].append(a.name)
    from .config import write_json
    write_json(meta_dir(root) / "taxonomy.json", t)
    brain.append_log("taxonomy", f"add {a.kind} {a.name}")
    print("已添加")


def cmd_find(a):
    for s, p in brain.find_similar(a.query):
        print(f"{s:4d}  {p}")


def cmd_namecheck(a):
    taken = brain.all_note_names().get(a.name.strip().lower())
    print(f"已存在: {taken}" if taken else "可用")
    sys.exit(1 if taken else 0)


def cmd_build(a):
    root = vault_root()
    cfg = load_config(root)
    items = normalize.all_items(root, cfg.get("since"))
    r = brain.write_source_notes(items, root)
    tp = brain.write_topic_pages(items, root)
    if tp["created"]:
        print("新建主题页：" + "、".join(tp["created"]))
    out = site.build_site(items, root)
    _update_index(root, items)
    brain.append_log("build", f"notes_changed={r['changed']} kept_hand_edited={len(r['skipped'])} "
                              f"site={out.relative_to(root)}")
    print(f"笔记更新 {r['changed']} 篇；网站: {out}")
    if r["skipped"]:
        print(f"{len(r['skipped'])} 篇来源笔记的生成区被你手改过，这次没有覆盖，你的版本原样保留。新生成的版本放在 {r['fresh_dir']}。想恢复自动更新：把你的改动挪到「## 我的笔记」下面，上面换成新版本）：")
        for s in r["skipped"][:20]:
            print("  " + s)


def _update_index(root, items):
    """Refresh the auto-generated stats block in index.md; the LLM owns the rest."""
    p = layer("system", root) / "index.md"
    text = p.read_text(encoding="utf-8") if p.exists() else ""
    js = [brain.get_judgment(it["id"], root) for it in items]
    js = [j for j in js if j]
    by = {}
    for j in js:
        by.setdefault(j["topic"], []).append(j)
    lines = ["<!-- xbrain:stats:start -->", f"收藏 {len(items)} 条，已评分 {len(js)} 条。", "",
             "| 主题 | 数量 | S | A |", "| --- | --- | --- | --- |"]
    for t, lst in sorted(by.items(), key=lambda x: -len(x[1])):
        lines.append(f"| [[{t}]] | {len(lst)} | {sum(j['grade']=='S' for j in lst)} | {sum(j['grade']=='A' for j in lst)} |")
    lines.append("<!-- xbrain:stats:end -->")
    block = "\n".join(lines)
    if "<!-- xbrain:stats:start -->" in text:
        pre, rest = text.split("<!-- xbrain:stats:start -->", 1)
        post = rest.split("<!-- xbrain:stats:end -->", 1)[-1]
        text = pre + block + post
    else:
        text = text.rstrip() + "\n\n" + block + "\n"
    p.write_text(text, encoding="utf-8")


def cmd_weekly_data(a):
    root = vault_root()
    state = load_state(root)
    if a.date_from:
        # local dates, inclusive: bookmarks that entered the vault in [from, to]
        from zoneinfo import ZoneInfo
        tz = ZoneInfo(load_config(root).get("timezone") or "UTC")
        lo = dt.datetime.fromisoformat(a.date_from).replace(tzinfo=tz).astimezone(dt.timezone.utc).isoformat()
        hi = (dt.datetime.fromisoformat(a.date_to or a.date_from).replace(tzinfo=tz) + dt.timedelta(days=1)).astimezone(dt.timezone.utc).isoformat()
    else:
        lo = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=a.days)).isoformat()
        hi = "9999"
    ids = [i for i, k in state["known"].items() if lo <= k.get("first_seen", "") < hi]
    rows = []
    for pid in ids:
        j = brain.get_judgment(pid, root)
        it = normalize.normalize(pid, root)
        if j and it:
            rows.append({"id": pid, "url": it["url"], "author": it["author"]["username"], "score": j["total"],
                         "grade": j["grade"], "title": j["title"], "summary": j["summary"], "topic": j["topic"]})
    rows.sort(key=lambda r: -r["score"])
    print(json.dumps(rows[: a.top], ensure_ascii=False, indent=2))


def cmd_weekly_render(a):
    print(site.render_weekly(a.spec))


def cmd_log(a):
    brain.append_log(a.kind, a.msg)


def cmd_config(a):
    cfg = load_config()
    cur = cfg
    keys = a.key.split(".")
    for k in keys[:-1]:
        cur = cur.setdefault(k, {})
    try:
        cur[keys[-1]] = json.loads(a.value)
    except json.JSONDecodeError:
        cur[keys[-1]] = a.value
    save_config(cfg)
    print(json.dumps(cfg, ensure_ascii=False, indent=2))



def cmd_memory(a):
    """The 管家's memory: read first every time /xbrain is called."""
    from . import cloud
    root = vault_root()
    if a.mark_reported:
        cloud.mark_reported(a.mark_reported.split(","))
    print(json.dumps(cloud.butler_memory(root), ensure_ascii=False, indent=2))


def cmd_cloud_run(a):
    from . import cloud
    rec = cloud.cloud_run(vault_root(), account=a.account)
    print(json.dumps({k: rec.get(k) for k in ("id", "new", "pending", "credits_depleted", "error", "pushed",
                                              "weekly_issue", "videos")}, ensure_ascii=False))
    print("\n接下来要做的事：\n" + cloud.next_steps(rec))


def cmd_cloud_finish(a):
    from . import cloud
    root = vault_root()
    rec = cloud.cloud_finish(root, a.run)
    print(cloud.report(root, rec))


def cmd_cloud_schedule(a):
    from . import cloud
    root = vault_root()
    weekly = None if a.weekly is None else a.weekly == "on"
    enabled = None if a.enabled is None else a.enabled == "on"
    c = cloud.set_schedule(root, a.time, weekly, a.trigger_id, enabled, account=a.account)
    print(json.dumps(c, ensure_ascii=False, indent=2))


def cmd_cloud_prompt(a):
    from . import cloud
    print(cloud.cloud_prompt(vault_root(), account=a.account))


def cmd_cloud_token(a):
    """Mac, once: put the X token into the vault, encrypted. The key goes to the clipboard, never into the chat."""
    from . import tokenstore, accounts as A
    root = vault_root()
    acct = A.resolve(root, a.account) if a.account else None
    r = tokenstore.export_to_vault(root, acct)
    if acct is not None:
        A.finish_if_done(root, A.resolve(root, a.account))
    if a.copy_key:
        import subprocess
        subprocess.run(["pbcopy"], input=tokenstore.get_key(), text=True, check=True)
        r["key"] = "已复制到剪贴板"
    print(json.dumps(r, ensure_ascii=False))


def cmd_accounts(a):
    """Every X account of this vault, and where the setup of a new one stands (next_step)."""
    from . import accounts as A
    root = vault_root()
    h = a.handle or a.handle_opt
    if a.action == "vaults":
        print(A.as_json(A.known_vaults()))
        return
    if a.action == "add":
        acct, created = A.add(root, h, uid=a.id, name=a.name)
        n = A.nth(root, acct)
        print(A.as_json({"account": acct.get("handle"), "created": created, "nth": n, "role": acct.get("role"),
                         "next_step": A.next_step(root, acct)}))
        return
    if a.action == "set":
        acct = A.resolve(root, h)
        if acct.get("role") == "primary":
            sys.exit("主账号不用设置这些")
        if a.merge == "merge" and acct.get("status") == "separate":
            sys.exit(f"@{acct.get('handle')} 已经有自己单独的库了（{acct.get('vault')}）")
        acct = A.update(root, acct, merge=a.merge, site=a.site, full=a.full, schedule=a.schedule, status=a.status)
        if a.site == "own" or a.site == "shared":
            cfg = load_config(root)
            site.build_site(normalize.all_items(root, cfg.get("since")), root)
        acct = A.finish_if_done(root, acct)
        print(A.as_json(A.view(root, acct)))
        return
    if a.action == "split":
        acct = A.resolve(root, h)
        if acct.get("role") == "primary":
            sys.exit("主账号就在这个库里，不用拆")
        new = Path(a.vault).expanduser() if a.vault else root.parent / f"{root.name}-{A.slug(acct.get('handle'))}"
        r = A.split(root, acct, new)
        brain.append_log("accounts", f"split @{acct.get('handle')} -> {r['vault']}", root)
        print(A.as_json(r))
        return
    print(A.as_json({"vault": str(root), "accounts": A.summary(root), "sites": site.site_paths(root)}))


def cmd_mac_pull(a):
    from . import cloud
    print(json.dumps(cloud.mac_pull(vault_root(), with_videos=not a.no_videos), ensure_ascii=False))


def cmd_mac_setup(a):
    from . import cloud
    print(json.dumps(cloud.mac_setup(vault_root(), install=not a.dry_run, hours=a.every_hours), ensure_ascii=False))


def cmd_videos(a):
    from . import videos
    root = vault_root()
    r = videos.push(root, limit=a.limit) if a.action == "push" else videos.pull(root)
    print(json.dumps(r, ensure_ascii=False))

def main(argv=None):
    p = argparse.ArgumentParser(prog="xbrain")
    s = p.add_subparsers(dest="cmd", required=True)
    x = s.add_parser("init"); x.add_argument("--vault"); x.add_argument("--client-id"); x.set_defaults(f=cmd_init)
    s.add_parser("status").set_defaults(f=cmd_status)
    x = s.add_parser("x-login"); x.add_argument("--client-id")
    x.add_argument("--account", help="new：连接一个新账号；或者已登记账号的用户名。不写：看授权的是谁")
    x.set_defaults(f=cmd_login)
    x = s.add_parser("sync"); x.add_argument("--full", action="store_true"); x.add_argument("--limit", type=int)
    x.add_argument("--account", help="同步哪个账号（不写 = 主账号）")
    x.add_argument("--baseline", action="store_true", help="只记下这个账号现有的收藏、不导入，以后只同步新的")
    x.add_argument("--dry-run", action="store_true"); x.set_defaults(f=cmd_sync)
    x = s.add_parser("manual-sync", help="用户说「同步一下」时用：现在就用 X 接口拉一次新收藏")
    x.add_argument("--check", action="store_true", help="只看哪些同步方式现在能用，不同步"); x.set_defaults(f=cmd_manual_sync)
    x = s.add_parser("capture-known", help="打印一行 JS：已存的收藏 id，浏览器脚本抓到它们就停")
    x.add_argument("--account"); x.add_argument("--limit", type=int, default=300); x.set_defaults(f=cmd_capture_known)
    s.add_parser("media").set_defaults(f=cmd_media)
    x = s.add_parser("fill-articles"); x.add_argument("--dry-run", action="store_true"); x.set_defaults(f=cmd_fill_articles)
    x = s.add_parser("import-web"); x.add_argument("file"); x.add_argument("--account"); x.set_defaults(f=cmd_import)
    x = s.add_parser("serve"); x.add_argument("--port", type=int); x.set_defaults(f=cmd_serve)
    x = s.add_parser("check"); x.add_argument("--json", action="store_true"); x.set_defaults(f=cmd_check)
    x = s.add_parser("thread-candidates"); x.set_defaults(f=cmd_thread_candidates)
    x = s.add_parser("import-threads"); x.add_argument("file", nargs="?"); x.add_argument("--no-media", action="store_true")
    x.set_defaults(f=cmd_import_threads)
    x = s.add_parser("rescore-candidates"); x.add_argument("--grades", default="B,C")
    x.add_argument("--short-only", action="store_true"); x.add_argument("--ids-only", action="store_true")
    x.set_defaults(f=cmd_rescore_candidates)
    x = s.add_parser("pending"); x.add_argument("--limit", type=int, default=10); x.add_argument("--show", action="store_true")
    x.add_argument("--offset", type=int, default=0); x.add_argument("--ids-only", action="store_true")
    x.add_argument("--max-chars", type=int, default=6000); x.set_defaults(f=cmd_pending)
    x = s.add_parser("show"); x.add_argument("ids", nargs="+"); x.add_argument("--max-chars", type=int, default=12000); x.set_defaults(f=cmd_show)
    x = s.add_parser("judge"); x.add_argument("id", nargs="?"); x.add_argument("--json"); x.add_argument("--file"); x.set_defaults(f=cmd_judge)
    x = s.add_parser("taxonomy-add"); x.add_argument("kind", choices=["topic", "learn"]); x.add_argument("name")
    x.add_argument("--area"); x.set_defaults(f=cmd_tax_add)
    x = s.add_parser("find"); x.add_argument("query"); x.set_defaults(f=cmd_find)
    x = s.add_parser("namecheck"); x.add_argument("name"); x.set_defaults(f=cmd_namecheck)
    s.add_parser("build").set_defaults(f=cmd_build)
    x = s.add_parser("weekly-data"); x.add_argument("--days", type=int, default=7); x.add_argument("--top", type=int, default=8)
    x.add_argument("--from", dest="date_from"); x.add_argument("--to", dest="date_to")
    x.set_defaults(f=cmd_weekly_data)
    x = s.add_parser("weekly-render"); x.add_argument("spec"); x.set_defaults(f=cmd_weekly_render)
    x = s.add_parser("log"); x.add_argument("kind"); x.add_argument("msg"); x.set_defaults(f=cmd_log)
    x = s.add_parser("doctor"); x.set_defaults(f=cmd_doctor)
    x = s.add_parser("onboarding-snooze"); x.add_argument("--off", action="store_true"); x.set_defaults(f=cmd_snooze)
    x = s.add_parser("autosync"); x.add_argument("action", choices=["on", "off", "status"])
    x.add_argument("--min-hours", type=float)
    x.add_argument("--score-in", choices=["session", "background"],
                   help="session（默认）：下次对话里评分；background：后台用终端 claude 评分，需要单独登录")
    x.set_defaults(f=cmd_autosync)
    x = s.add_parser("autoscore-finish"); x.add_argument("--skip", action="store_true"); x.set_defaults(f=cmd_autoscore_finish)
    x = s.add_parser("backup"); x.add_argument("--setup", action="store_true"); x.add_argument("--remote")
    x.add_argument("-m", "--message"); x.set_defaults(f=cmd_backup)
    x = s.add_parser("autosync-run"); x.set_defaults(f=cmd_autosync_run)
    x = s.add_parser("autosync-worker"); x.add_argument("--sync", action="store_true"); x.add_argument("--weekly", action="store_true")
    x.set_defaults(f=cmd_autosync_worker)
    x = s.add_parser("autosync-watch"); x.set_defaults(f=cmd_autosync_watch)
    x = s.add_parser("autosync-now"); x.set_defaults(f=cmd_autosync_now)
    x = s.add_parser("weekly"); x.add_argument("action", choices=["on", "off", "status"]); x.set_defaults(f=cmd_weekly)
    x = s.add_parser("import-capture"); x.add_argument("file", nargs="?"); x.add_argument("--limit", type=int)
    x.add_argument("--force", action="store_true", help="没抓全也导入（确认收藏页已经到底时用）")
    x.add_argument("--account", help="这份收藏是哪个账号的（不写：看文件里记的登录账号，默认主账号）")
    x.set_defaults(f=cmd_import_capture)
    x = s.add_parser("config-set"); x.add_argument("key"); x.add_argument("value"); x.set_defaults(f=cmd_config)
    x = s.add_parser("memory"); x.add_argument("--mark-reported"); x.set_defaults(f=cmd_memory)
    x = s.add_parser("cloud-run"); x.add_argument("--account", help="只同步这一个账号（它有自己的定时任务）")
    x.set_defaults(f=cmd_cloud_run)
    x = s.add_parser("cloud-finish"); x.add_argument("--run"); x.set_defaults(f=cmd_cloud_finish)
    x = s.add_parser("cloud-schedule"); x.add_argument("--time"); x.add_argument("--weekly", choices=["on", "off"])
    x.add_argument("--trigger-id"); x.add_argument("--enabled", choices=["on", "off"])
    x.add_argument("--account", help="给另一个账号单独定时（不和主账号一起）"); x.set_defaults(f=cmd_cloud_schedule)
    x = s.add_parser("cloud-prompt"); x.add_argument("--account"); x.set_defaults(f=cmd_cloud_prompt)
    x = s.add_parser("cloud-token"); x.add_argument("--copy-key", action="store_true"); x.add_argument("--account")
    x.set_defaults(f=cmd_cloud_token)
    x = s.add_parser("accounts", help="连接了哪些 X 账号，以及新账号设置到哪一步")
    x.add_argument("action", nargs="?", default="list", choices=["list", "add", "set", "split", "vaults"])
    x.add_argument("handle", nargs="?")
    x.add_argument("--handle", dest="handle_opt"); x.add_argument("--id"); x.add_argument("--name")
    x.add_argument("--merge", choices=["merge", "separate"]); x.add_argument("--site", choices=["shared", "own"])
    x.add_argument("--full", choices=["yes", "no"]); x.add_argument("--schedule", choices=["with_main", "own", "off"])
    x.add_argument("--status", choices=["active", "paused"]); x.add_argument("--vault")
    x.set_defaults(f=cmd_accounts)
    x = s.add_parser("mac-pull"); x.add_argument("--no-videos", action="store_true", help="只拉文字、评分和学习站，视频留给后台")
    x.set_defaults(f=cmd_mac_pull)
    x = s.add_parser("mac-setup"); x.add_argument("--dry-run", action="store_true")
    x.add_argument("--every-hours", type=int, help="开机拉一次之后每隔几小时再拉：0/1/3/6/12，0 = 只在开机时"); x.set_defaults(f=cmd_mac_setup)
    x = s.add_parser("videos"); x.add_argument("action", choices=["push", "pull"]); x.add_argument("--limit", type=int)
    x.set_defaults(f=cmd_videos)
    a = p.parse_args(argv)
    a.f(a)


if __name__ == "__main__":
    main()
