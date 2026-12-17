"""Back up the vault to a private git remote: notes, wiki, outputs, raw JSON and images.
Videos (GBs) stay out of git: they go to the repo's release attachments (see videos.py).
Big exports stay out too; they can be re-made from the raw JSON."""
from __future__ import annotations

import subprocess
from pathlib import Path

from .config import load_config, save_config

IGNORE = """# Cyberbrain backup: text and images; videos go to release attachments
.obsidian/workspace*.json
.DS_Store
*.tmp
*.part
01_Sources/X收藏/_raw/media/**/*.mp4
01_Sources/X收藏/_raw/media/**/*.mov
01_Sources/X收藏/_raw/media/**/*.m4v
01_Sources/X收藏/_raw/media/**/*.webm
.xbrain/fresh_renders/
.xbrain/autosync.lock
.xbrain/*.log
00_Inbox/*.json
"""
MAX_MB = 50


def _git(root, *args, check=True):
    return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=check)


OLD_LINES = {"# Cyberbrain backup: text only", "01_Sources/X收藏/_raw/media/"}   # before images went into git


def setup(root: Path, remote: str | None):
    gi = root / ".gitignore"
    cur = gi.read_text(encoding="utf-8") if gi.exists() else ""
    cur = "\n".join(l for l in cur.splitlines() if l not in OLD_LINES)
    missing = [l for l in IGNORE.splitlines() if l and l not in cur]
    gi.write_text((cur.rstrip() + "\n" + "\n".join(missing)).strip() + "\n", encoding="utf-8")
    if not (root / ".git").exists():
        _git(root, "init", "-b", "main")
    if remote:
        if _git(root, "remote", "get-url", "origin", check=False).returncode == 0:
            _git(root, "remote", "set-url", "origin", remote)
        else:
            _git(root, "remote", "add", "origin", remote)
    cfg = load_config(root)
    cfg.setdefault("backup", {})["enabled"] = True
    save_config(cfg, root)


def _exclude_big(root: Path):
    big = []
    out = _git(root, "ls-files", "--others", "--modified", "--exclude-standard", "-z").stdout
    for rel in filter(None, out.split("\0")):
        p = root / rel
        if p.is_file() and p.stat().st_size > MAX_MB * 1024 * 1024:
            big.append(rel)
    if big:
        ex = root / ".git" / "info" / "exclude"
        ex.parent.mkdir(parents=True, exist_ok=True)
        cur = ex.read_text(encoding="utf-8") if ex.exists() else ""
        ex.write_text(cur + "".join(f"/{b}\n" for b in big if f"/{b}" not in cur), encoding="utf-8")
    return big


def run(root: Path, message: str) -> dict:
    big = _exclude_big(root)
    _git(root, "add", "-A")
    if _git(root, "diff", "--cached", "--quiet", check=False).returncode == 0:
        return {"committed": False, "pushed": False, "skipped_big": big}
    _git(root, "-c", "user.name=Cyberbrain", "-c", "user.email=cyberbrain@localhost", "commit", "-q", "-m", message)
    pushed = False
    if _git(root, "remote", "get-url", "origin", check=False).returncode == 0:
        pushed = _git(root, "push", "-q", "-u", "origin", "main", check=False).returncode == 0
    return {"committed": True, "pushed": pushed, "skipped_big": big}


def backup_if_enabled(root: Path, message: str):
    if not (load_config(root).get("backup") or {}).get("enabled") or not (root / ".git").exists():
        return None
    try:
        return run(root, message)
    except Exception as e:
        return {"error": str(e)[:200]}
