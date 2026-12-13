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
    s.setdefault("auto_process", True)   # score + file into wiki without asking (Dixin's call)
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


def run_hook(cli_path: str) -> str:
    """Called by the hook. Never raises, never blocks; returns text for Claude's context."""
    try:
        s = load_settings()
        guide = onboarding_prompt(s)
        if guide:
            return guide
        if not s["enabled"] or not s.get("vault"):
            return ""
        root = Path(s["vault"]).expanduser()
        meta = meta_dir(root)
        last = read_json(meta / "autosync_last.json", {}) or {}
        msg = ""
        if last.get("finished_at") and not last.get("reported"):
            if last.get("error"):
                msg = f"Cyberbrain 自动同步出错：{last['error']}。告诉用户，并按 xbrain 技能处理（例如 X 授权过期就请用户说「重新登录 X」）。"
            elif last.get("new") or last.get("pending"):
                msg = (f"Cyberbrain 自动同步（{last['finished_at'][:16]}）新增 {last.get('new', 0)} 条收藏，"
                       f"后台已评分入库 {last.get('processed', 0)} 条，还剩 {last.get('pending', 0)} 条待评分"
                       + (f"，后台处理时出了问题：{last['process_error']}" if last.get("process_error") else "")
                       + "。用户聊到收藏时，用一句话顺带告诉他，不用问他要不要处理；"
                       + "如果有问题，告诉他怎么修，并提出可以现在就在对话里把待评分的评掉。")
            last["reported"] = True
            write_json(meta / "autosync_last.json", last)
        lock = meta / "autosync.lock"
        if lock.exists() and _age_h(lock.read_text().strip()) < LOCK_STALE_H:
            return msg
        if _age_h(last.get("started_at", "")) < s["min_hours"]:
            return msg
        lock.write_text(_now().isoformat())
        log = open(meta / "autosync.log", "a", encoding="utf-8")
        extra = [str(Path(d).expanduser()) for d in ("~/.local/bin", "/opt/homebrew/bin", "/usr/local/bin")]
        env = dict(os.environ, XBRAIN_VAULT=str(root),
                   PATH=os.pathsep.join([os.environ.get("PATH", "")] + extra))
        subprocess.Popen([sys.executable, cli_path, "autosync-worker"], stdout=log, stderr=log,
                         stdin=subprocess.DEVNULL, env=env, start_new_session=True, cwd=str(root))
        return msg
    except Exception as e:  # a hook must never break the user's session
        return f"(Cyberbrain 自动同步没能启动：{e})"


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


def process_pending(root: Path) -> dict:
    """Headless Claude run that scores new bookmarks and files them into the wiki."""
    claude = find_claude()
    if not claude:
        return {"process_error": "找不到 claude 命令，评分留到下次对话"}
    if claude_logged_in(claude) is False:
        return {"process_error": NOT_LOGGED_IN}
    vault = str(root.resolve())
    prompt = (
        "你在后台无人值守运行，没有人可以回答问题，不要提问。\n"
        f"按 {PLUGIN_ROOT}/skills/xbrain-daily/SKILL.md 的第 3–5 步处理待评分收藏：评分（规则见 xbrain-score 技能）、"
        "B 级以上局部沉淀进 wiki（规则见 xbrain-ingest 技能和库根的 AGENTS.md）、最后 build。\n"
        f"命令一律写成 `python3 {CLI} <子命令>`，环境变量 XBRAIN_VAULT 已经设置好，不要用 export、cd 或 $XB。"
        "批量 JSON 写到 /tmp/xbrain-<随机>.json。\n"
        "不碰任何「## 我的笔记」，不删 Dixin 写的句子，不安装任何东西，不联网发布。\n"
        f"完成后执行 `python3 {CLI} log autoprocess \"<一句话：评了几条，S/A/B/C 各几条，改了哪些 wiki 页>\"`。"
    )
    allowed = [f"Bash(python3 {CLI} *)", "Read", "Grep", "Glob",
               f"Read(//{vault.lstrip('/')}/**)", f"Read(//{str(PLUGIN_ROOT).lstrip('/')}/**)",
               f"Edit(//{vault.lstrip('/')}/**)", f"Write(//{vault.lstrip('/')}/**)",
               "Edit(//tmp/xbrain-*)", "Write(//tmp/xbrain-*)"]
    cmd = [claude, "-p", prompt, "--permission-mode", "dontAsk", "--allowedTools", *allowed]
    try:
        r = subprocess.run(cmd, cwd=vault, env=dict(os.environ, XBRAIN_VAULT=vault),
                           capture_output=True, text=True, timeout=PROCESS_TIMEOUT_S)
        (meta_dir(root) / "autoprocess.log").write_text(r.stdout[-20000:] + "\n" + r.stderr[-5000:], encoding="utf-8")
        if r.returncode == 0:
            return {}
        if "Not logged in" in (r.stdout + r.stderr):
            return {"process_error": NOT_LOGGED_IN}
        return {"process_error": f"claude 退出码 {r.returncode}，详情见 .xbrain/autoprocess.log"}
    except subprocess.TimeoutExpired:
        return {"process_error": "后台评分超过 3 小时，下次继续"}


def worker():
    from . import brain, normalize, site
    from .config import load_config, vault_root
    from .sync import refetch_media, sync
    root = vault_root()
    meta = meta_dir(root)
    rec = {"started_at": _now().isoformat()}
    write_json(meta / "autosync_last.json", rec)
    try:
        run = sync(root=root)
        rec["new"] = run.get("new", 0)
        brain.append_log("autosync", f"new={rec['new']} end={run.get('reached_end')}", root)
        refetch_media(root)
        cfg = load_config(root)
        items = normalize.all_items(root, cfg.get("since"))
        brain.write_source_notes(items, root)
        site.build_site(items, root)
        pending = sum(1 for it in items if not brain.get_judgment(it["id"], root))
        rec["pending"] = pending
        if pending and load_settings().get("auto_process", True):
            rec.update(process_pending(root))
            items = normalize.all_items(root, cfg.get("since"))
            after = sum(1 for it in items if not brain.get_judgment(it["id"], root))
            rec["processed"], rec["pending"] = pending - after, after
        from .backup import backup_if_enabled
        rec["backup"] = backup_if_enabled(root, f"autosync new={rec.get('new', 0)}")
    except SystemExit as e:
        rec["error"] = f"exit {e.code}"
    except Exception as e:
        rec["error"] = str(e)[:300]
    rec["finished_at"] = _now().isoformat()
    write_json(meta / "autosync_last.json", rec)
    (meta / "autosync.lock").unlink(missing_ok=True)
    print(json.dumps(rec, ensure_ascii=False))
