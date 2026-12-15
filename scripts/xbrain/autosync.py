"""Sync when the user opens Claude.

A plugin SessionStart hook calls `xbrain autosync-run` at the start of every
Claude session. It returns at once: if auto-sync is on and the last run is old
enough, it starts a detached worker that
  1. pulls new bookmarks, downloads media, rebuilds notes and site (no LLM);
  2. if there are unscored bookmarks, runs a headless `claude -p` that scores
     them and files them into the wiki. That run is unattended, so it may only
     use the xbrain CLI and edit files inside the vault (dontAsk mode: anything
     else is denied, never prompted);
  3. commits and pushes the vault to its git backup, if one is set up.
The next session's hook reports what happened.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import subprocess
import sys
from pathlib import Path

from .config import meta_dir, read_json, token_path, write_json

LOCK_STALE_H = 4
PROCESS_TIMEOUT_S = 3 * 3600
PLUGIN_ROOT = Path(__file__).resolve().parents[2]
CLI = PLUGIN_ROOT / "scripts" / "xbrain_cli.py"


def settings_path() -> Path:
    return token_path().parent / "autosync.json"


def load_settings() -> dict:
    s = read_json(settings_path(), {}) or {}
    s.setdefault("enabled", False)
    s.setdefault("min_hours", 6)
    s.setdefault("auto_process", True)
    s.setdefault("weekly", False)        # Friday digest (Sat..Fri), generated on the first Claude start from Fri 18:00   # score + file into wiki without asking (Dixin's call)
    return s


def save_settings(s: dict):
    write_json(settings_path(), s)


def _now():
    return dt.datetime.now(dt.timezone.utc)


def _age_h(iso):
    try:
        return (_now() - dt.datetime.fromisoformat(iso)).total_seconds() / 3600
    except Exception:
        return 1e9


def onboarding_prompt(s: dict) -> str:
    """First sessions after install: tell Claude to greet as 赛博大脑-X收藏管家 and walk the user through setup.
    Cheap on purpose (reads one json); stops once onboarding reaches the autosync answer or the user snoozes it."""
    from .config import vault_root
    if s.get("onboarding_snooze"):
        return ""
    root = vault_root()
    cfg = read_json(meta_dir(root) / "config.json", None) if (root / ".xbrain").is_dir() else None
    ob = (cfg or {}).get("onboarding") or {}
    if ob.get("autosync") in ("on", "off") and ob.get("content") in ("done", "skip"):
        return ""
    where = "还没开始" if not cfg else "做到一半"
    return (f"Cyberbrain 插件已安装，首次引导{where}。用户这次开口后，先用 cyberbrain:xbrain 技能，以 赛博大脑-X收藏管家 身份主动开场，"
            "按技能里的「首次引导」一步步带用户走（中途断过就从断点接着走，并说明从哪继续）。"
            "如果用户这次明显是来做别的事，先帮他把那件事做完，最后用一句话提一下引导还没做完、随时可以开始。")


def _spawn_worker(root: Path, cli_path: str, args):
    meta = meta_dir(root)
    (meta / "autosync.lock").write_text(_now().isoformat())
    log = open(meta / "autosync.log", "a", encoding="utf-8")
    extra = [str(Path(d).expanduser()) for d in ("~/.local/bin", "/opt/homebrew/bin", "/usr/local/bin")]
    env = dict(os.environ, XBRAIN_VAULT=str(root),
               PATH=os.pathsep.join([os.environ.get("PATH", "")] + extra))
    subprocess.Popen([sys.executable, cli_path, "autosync-worker", *args], stdout=log, stderr=log,
                     stdin=subprocess.DEVNULL, env=env, start_new_session=True, cwd=str(root))


def report_instruction(rec: dict) -> str:
    return ("Cyberbrain 后台任务刚跑完。请以赛博大脑-X收藏管家的口吻，把下面这份运行报告完整、分条地告诉用户"
            "（不要只说一句），让他知道后台都做了什么；有问题的地方给出修法。报告里有学习站链接的话，原样给出，让用户点开就能看。最后加一句："
            "想关掉自动同步就说「取消自动同步」，不想要周刊就说「取消周刊」。\n\n" + rec.get("report", ""))


def run_hook(cli_path: str) -> str:
    """Called by the hook. Never raises, never blocks; returns text for Claude's context."""
    try:
        s = load_settings()
        guide = onboarding_prompt(s)
        if guide:
            return guide
        if not s.get("vault") or not (s["enabled"] or s.get("weekly")):
            return ""
        root = Path(s["vault"]).expanduser()
        meta = meta_dir(root)
        last = read_json(meta / "autosync_last.json", {}) or {}
        msg = ""
        if last.get("finished_at") and not last.get("reported"):
            # the session that started it closed before the run finished: report it now
            msg = report_instruction(last)
            last["reported"] = True
            write_json(meta / "autosync_last.json", last)
        lock = meta / "autosync.lock"
        if lock.exists() and _age_h(lock.read_text().strip()) < LOCK_STALE_H:
            return msg
        args = []
        if s["enabled"] and _age_h(last.get("started_at", "")) >= s["min_hours"]:
            args.append("--sync")
        if s.get("weekly") and weekly_due(root, s):
            args.append("--weekly")
        if args:
            _spawn_worker(root, cli_path, args)
        return msg
    except Exception as e:  # a hook must never break the user's session
        return f"(Cyberbrain 自动同步没能启动：{e})"


def watch(poll_s=10, max_h=3.9):
    """asyncRewake hook: wait for the worker this session started, then wake Claude with the report (exit 2)."""
    import time
    s = load_settings()
    if not s.get("vault"):
        return 0
    meta = meta_dir(Path(s["vault"]).expanduser())
    time.sleep(3)                      # let the sync hook create the lock
    lock = meta / "autosync.lock"
    if not lock.exists():
        return 0
    t0 = time.time()
    while lock.exists() and time.time() - t0 < max_h * 3600:
        time.sleep(poll_s)
    last = read_json(meta / "autosync_last.json", {}) or {}
    if not last.get("finished_at") or last.get("reported"):
        return 0
    last["reported"] = True
    write_json(meta / "autosync_last.json", last)
    print(report_instruction(last), file=sys.stderr)
    return 2


# ---------- weekly ----------

def _local_now(root: Path):
    from zoneinfo import ZoneInfo
    from .config import load_config
    tz = ZoneInfo(load_config(root).get("timezone") or "UTC")
    return dt.datetime.now(tz)


def weekly_window(now):
    """Latest issue that is due: Saturday..Friday, due from Friday 18:00 local."""
    days_since_fri = (now.weekday() - 4) % 7
    fri = (now - dt.timedelta(days=days_since_fri)).date()
    if days_since_fri == 0 and now.hour < 18:
        fri -= dt.timedelta(days=7)
    sat = fri - dt.timedelta(days=6)
    y, w, _ = fri.isocalendar()
    return sat, fri, f"{y}-W{w:02d}"


def weekly_path(root: Path, issue: str) -> Path:
    from .config import layer
    return layer("outputs", root) / "03_周刊" / f"{issue}.html"


def weekly_due(root: Path, settings: dict = None) -> bool:
    """Due when the latest Sat..Fri window ended after weekly was switched on and no issue
    of that number exists yet (any file or folder named like it, so hand-made issues count)."""
    _, fri, issue = weekly_window(_local_now(root))
    since = (settings or load_settings()).get("weekly_since")
    if since and fri.isoformat() < since:
        return False
    d = weekly_path(root, issue).parent
    return not (d.exists() and any(p.name.startswith(issue) for p in d.iterdir()))


def generate_weekly(root: Path) -> dict:
    sat, fri, issue = weekly_window(_local_now(root))
    prompt = (
        "你在后台无人值守运行，没有人可以回答问题，不要提问。\n"
        f"按 {PLUGIN_ROOT}/skills/xbrain-weekly/SKILL.md 做一期周刊，期号 {issue}，"
        f"范围是 {sat.isoformat()}（周六）到 {fri.isoformat()}（周五）进库的收藏："
        f"`python3 {CLI} weekly-data --from {sat.isoformat()} --to {fri.isoformat()} --top 12`。"
        f"规格文件写到 03_Output/03_周刊/{issue}.json，再 `python3 {CLI} weekly-render 03_Output/03_周刊/{issue}.json`。"
        "素材少于 3 条时，仍然出一期短刊，说明本周收藏较少。\n"
        f"命令一律写成 `python3 {CLI} <子命令>`，环境变量 XBRAIN_VAULT 已设置，不要用 export、cd 或 $XB。"
        "不安装任何东西，不联网发布。"
    )
    r = run_headless(root, prompt)
    out = weekly_path(root, issue)
    r.update({"weekly_issue": issue, "weekly_range": f"{sat.isoformat()} 至 {fri.isoformat()}"})
    if out.exists():
        r["weekly_path"] = str(out)
    elif "process_error" not in r:
        r["process_error"] = "周刊没有生成出来，详情见 .xbrain/autoprocess.log"
    if "process_error" in r:
        r["weekly_error"] = r.pop("process_error")
    return r


def find_claude():
    """The hook may run with a minimal PATH (no ~/.local/bin), so also look where installers put claude."""
    import shutil
    hit = shutil.which("claude")
    if hit:
        return hit
    for cand in ["~/.local/bin/claude", "~/.claude/local/claude", "/opt/homebrew/bin/claude", "/usr/local/bin/claude"]:
        p = Path(cand).expanduser()
        if p.is_file() and os.access(p, os.X_OK):
            return str(p)
    return None


def claude_logged_in(claude: str) -> bool | None:
    """`claude auth status` exits 0 when signed in. The terminal CLI signs in separately from the desktop app."""
    try:
        return subprocess.run([claude, "auth", "status"], capture_output=True, timeout=20).returncode == 0
    except Exception:
        return None


NOT_LOGGED_IN = "终端里的 claude 命令没有登录（它和桌面 app 分开登录），请在终端运行 `claude auth login` 登录一次"


def run_headless(root: Path, prompt: str) -> dict:
    """Unattended `claude -p`: only the xbrain CLI and edits inside the vault; anything else is denied, never prompted."""
    claude = find_claude()
    if not claude:
        return {"process_error": "找不到 claude 命令，这部分留到下次对话"}
    if claude_logged_in(claude) is False:
        return {"process_error": NOT_LOGGED_IN}
    vault = str(root.resolve())
    allowed = [f"Bash(python3 {CLI} *)", "Read", "Grep", "Glob",
               f"Read(//{vault.lstrip('/')}/**)", f"Read(//{str(PLUGIN_ROOT).lstrip('/')}/**)",
               f"Edit(//{vault.lstrip('/')}/**)", f"Write(//{vault.lstrip('/')}/**)",
               "Edit(//tmp/xbrain-*)", "Write(//tmp/xbrain-*)"]
    cmd = [claude, "-p", prompt, "--permission-mode", "dontAsk", "--allowedTools", *allowed]
    try:
        r = subprocess.run(cmd, cwd=vault, env=dict(os.environ, XBRAIN_VAULT=vault),
                           capture_output=True, text=True, timeout=PROCESS_TIMEOUT_S)
        with open(meta_dir(root) / "autoprocess.log", "a", encoding="utf-8") as f:
            f.write(f"\n===== {_now().isoformat()}\n{r.stdout[-20000:]}\n{r.stderr[-5000:]}\n")
        if r.returncode == 0:
            return {}
        if "Not logged in" in (r.stdout + r.stderr):
            return {"process_error": NOT_LOGGED_IN}
        return {"process_error": f"claude 退出码 {r.returncode}，详情见 .xbrain/autoprocess.log"}
    except subprocess.TimeoutExpired:
        return {"process_error": "后台处理超过 3 小时，下次继续"}


def process_pending(root: Path) -> dict:
    """Score new bookmarks and file them into the wiki."""
    prompt = (
        "你在后台无人值守运行，没有人可以回答问题，不要提问。\n"
        f"按 {PLUGIN_ROOT}/skills/xbrain-daily/SKILL.md 的第 3–5 步处理待评分收藏：评分（规则见 xbrain-score 技能）、"
        "B 级以上局部沉淀进 wiki（规则见 xbrain-ingest 技能和库根的 AGENTS.md）、最后 build。\n"
        f"命令一律写成 `python3 {CLI} <子命令>`，环境变量 XBRAIN_VAULT 已经设置好，不要用 export、cd 或 $XB。"
        "批量 JSON 写到 /tmp/xbrain-<随机>.json。\n"
        "不碰任何「## 我的笔记」，不删 Dixin 写的句子，不安装任何东西，不联网发布。\n"
        f"完成后执行 `python3 {CLI} log autoprocess \"<一句话：评了几条，S/A/B/C 各几条，改了哪些 wiki 页>\"`。"
    )
    return run_headless(root, prompt)


def _fmt_local(root, iso):
    try:
        return dt.datetime.fromisoformat(iso).astimezone(_local_now(root).tzinfo).strftime("%m-%d %H:%M")
    except Exception:
        return iso or ""


def build_report(root: Path, rec: dict) -> str:
    from . import brain
    from .config import LAYERS, load_state
    lines = [f"【后台任务报告】{_fmt_local(root, rec.get('started_at'))} 开始，{_fmt_local(root, rec.get('finished_at'))} 结束"]
    if rec.get("error"):
        lines.append(f"- 出错停止：{rec['error']}")
    if rec.get("did_sync"):
        state = load_state(root)
        new_ids = [i for i, k in state["known"].items() if k.get("first_seen", "") >= rec["started_at"]]
        js = [j for j in (brain.get_judgment(i, root) for i in new_ids) if j]
        grades = {g: sum(1 for j in js if j["grade"] == g) for g in "SABC"}
        lines.append(f"- 自动同步：新增 {rec.get('new', 0)} 条收藏"
                     + (f"，已评分 {len(js)} 条（S {grades['S']} / A {grades['A']} / B {grades['B']} / C {grades['C']}）" if js else ""))
        for j in sorted(js, key=lambda j: -j["total"])[:3]:
            if j["grade"] in "SA":
                lines.append(f"  · 值得看：「{j['title']}」{j['grade']} {j['total']}")
        if rec.get("pending"):
            lines.append(f"- 还有 {rec['pending']} 条没评分" + (f"：{rec['process_error']}" if rec.get("process_error") else ""))
        wiki = root / LAYERS["wiki"]
        start_ts = dt.datetime.fromisoformat(rec["started_at"]).timestamp()
        touched = sorted(p.stem for p in wiki.rglob("*.md") if p.stat().st_mtime >= start_ts)
        if touched:
            lines.append(f"- 知识库：更新了 {len(touched)} 个 wiki 页：" + "、".join(touched[:8]) + ("……" if len(touched) > 8 else ""))
        lines.append("- 学习站：已更新" + (f"，点开看：{rec['site_url']}" if rec.get("site_url") else ""))
        c = rec.get("check")
        if c:
            if c["ok"]:
                lines.append("- 自检：全部通过" + (f"（提醒：{c['warnings'][0]}）" if c.get("warnings") else ""))
            else:
                lines.append(f"- 自检：发现 {len(c['errors'])} 个问题：" + "；".join(c["errors"][:3]))
        b = rec.get("backup")
        if b:
            lines.append("- 备份：" + ("已推送到 GitHub" if b.get("pushed") else "已提交到本地，推送失败" if b.get("committed") else "没有新改动" if not b.get("error") else f"出错：{b['error']}"))
    if rec.get("did_weekly"):
        if rec.get("weekly_path"):
            lines.append(f"- 周刊：已生成 {rec['weekly_issue']}（{rec['weekly_range']}），文件 {rec['weekly_path']}")
        else:
            lines.append(f"- 周刊：{rec.get('weekly_issue', '')} 没有生成：{rec.get('weekly_error', '未知原因')}")
    return "\n".join(lines)


def worker(do_sync=True, do_weekly=False):
    from . import brain, normalize, site
    from .config import load_config, vault_root
    from .sync import refetch_media, sync
    root = vault_root()
    meta = meta_dir(root)
    rec = {"started_at": _now().isoformat(), "did_sync": do_sync, "did_weekly": do_weekly}
    write_json(meta / "autosync_last.json", rec)
    try:
        cfg = load_config(root)
        if do_sync:
            run = sync(root=root)
            rec["new"] = run.get("new", 0)
            brain.append_log("autosync", f"new={rec['new']} end={run.get('reached_end')}", root)
            refetch_media(root)
            items = normalize.all_items(root, cfg.get("since"))
            brain.write_source_notes(items, root)
            brain.write_topic_pages(items, root)
            site.build_site(items, root)
            pending = sum(1 for it in items if not brain.get_judgment(it["id"], root))
            rec["pending"] = pending
            if pending and load_settings().get("auto_process", True):
                rec.update(process_pending(root))
                items = normalize.all_items(root, cfg.get("since"))
                after = sum(1 for it in items if not brain.get_judgment(it["id"], root))
                rec["processed"], rec["pending"] = pending - after, after
        if do_weekly:
            rec.update(generate_weekly(root))
        if do_sync:
            from . import check, serve
            c = check.run(root)
            rec["check"] = {"ok": c["ok"], "errors": [e["detail"] for e in c["errors"]][:5],
                            "warnings": [w["detail"] for w in c["warnings"]][:5]}
            rec["site_url"] = serve.ensure(root).get("url")
        if do_sync or do_weekly:
            from .backup import backup_if_enabled
            rec["backup"] = backup_if_enabled(root, f"autosync new={rec.get('new', 0)}"
                                              + (f" weekly={rec.get('weekly_issue')}" if do_weekly else ""))
    except SystemExit as e:
        rec["error"] = f"exit {e.code}"
    except Exception as e:
        rec["error"] = str(e)[:300]
    rec["finished_at"] = _now().isoformat()
    try:
        rec["report"] = build_report(root, rec)
    except Exception as e:
        rec["report"] = f"（报告生成失败：{e}）{json.dumps(rec, ensure_ascii=False)[:500]}"
    write_json(meta / "autosync_last.json", rec)
    (meta / "autosync.lock").unlink(missing_ok=True)
    print(json.dumps(rec, ensure_ascii=False))
