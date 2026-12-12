"""Sync when the user opens Claude.

A plugin SessionStart hook calls `xbrain autosync-run` at the start of every
Claude session. It returns at once: if auto-sync is on and the last run is old
enough, it starts a detached worker that pulls new bookmarks, downloads media
and rebuilds the site (no LLM, so it is fast and cheap). Scoring and wiki work
happen in the next agent session or the scheduled task; the hook tells Claude
how many bookmarks are waiting so it can offer to score them.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import subprocess
import sys
from pathlib import Path

from .config import meta_dir, read_json, token_path, write_json

LOCK_STALE_H = 2


def settings_path() -> Path:
    return token_path().parent / "autosync.json"


def load_settings() -> dict:
    s = read_json(settings_path(), {}) or {}
    s.setdefault("enabled", False)
    s.setdefault("min_hours", 6)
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


def run_hook(cli_path: str) -> str:
    """Called by the hook. Never raises, never blocks; returns text for Claude's context."""
    try:
        s = load_settings()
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
                       f"待评分 {last.get('pending', 0)} 条。用户开口后，用一句话告诉他，并问要不要现在评分入库（xbrain-daily 的第 3–5 步）。")
            last["reported"] = True
            write_json(meta / "autosync_last.json", last)
        lock = meta / "autosync.lock"
        if lock.exists() and _age_h(lock.read_text().strip()) < LOCK_STALE_H:
            return msg
        if _age_h(last.get("started_at", "")) < s["min_hours"]:
            return msg
        lock.write_text(_now().isoformat())
        log = open(meta / "autosync.log", "a", encoding="utf-8")
        env = dict(os.environ, XBRAIN_VAULT=str(root))
        subprocess.Popen([sys.executable, cli_path, "autosync-worker"], stdout=log, stderr=log,
                         stdin=subprocess.DEVNULL, env=env, start_new_session=True, cwd=str(root))
        return msg
    except Exception as e:  # a hook must never break the user's session
        return f"(Cyberbrain 自动同步没能启动：{e})"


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
        rec["pending"] = sum(1 for it in items if not brain.get_judgment(it["id"], root))
    except SystemExit as e:
        rec["error"] = f"exit {e.code}"
    except Exception as e:
        rec["error"] = str(e)[:300]
    rec["finished_at"] = _now().isoformat()
    write_json(meta / "autosync_last.json", rec)
    (meta / "autosync.lock").unlink(missing_ok=True)
    print(json.dumps(rec, ensure_ascii=False))
