"""Vault layout, config and state helpers. Standard library only."""
from __future__ import annotations
import json
import os
from pathlib import Path

# Four layers of the vault (see docs/DESIGN.md)
# Five layers of the vault (see docs/DESIGN.md and the vault's AGENTS.md)
LAYERS = {
    "inbox": "00_Inbox",            # quick capture, not yet sorted
    "sources": "01_Sources/X收藏",   # one note per bookmark, generated from raw + judgment
    "raw": "01_Sources/X收藏/_raw",  # immutable: API responses, web exports, media
    "manual": "01_Sources/手动收藏",  # things Dixin saves by hand (kept as-is)
    "wiki": "02_Wiki",              # long-term distilled knowledge
    "outputs": "03_Output",         # topics pool, drafts, platform posts, weekly, site
    "system": "04_System",          # index, log, style guide, templates
}

DEFAULT_CONFIG = {
    "version": 1,
    "x": {
        "client_id": "",              # from your X developer app (OAuth 2.0, Native App)
        "redirect_port": 8765,         # callback http://127.0.0.1:8765/callback
        "fetch_threads": True,         # fetch the author's self-thread for thread-starters
        "download_media": True,
        "video_quality": "medium",     # high | medium | low (mp4 bitrate variant)
    },
    "since": None,                    # keep everything; optional YYYY-MM-DD lower bound on post date
    "timezone": "America/Los_Angeles",
    "owner_handle": "",
    "sync": {"schedule": None, "last_run": None},
    "content": {"daily": False, "platforms": ["xiaohongshu", "x", "linkedin"], "per_day": 1, "time": None},
    # onboarding answers the agent has collected, e.g. {"video_quality_asked": true, "web_export": "done"}
    "onboarding": {},
}


def vault_root() -> Path:
    env = os.environ.get("XBRAIN_VAULT")
    if env:
        return Path(env).expanduser().resolve()
    # walk up from cwd looking for .xbrain/
    p = Path.cwd().resolve()
    for cand in [p, *p.parents]:
        if (cand / ".xbrain").is_dir():
            return cand
    # the vault this machine was set up with, else the default location for a new one
    try:
        s = json.loads((token_path().parent / "autosync.json").read_text(encoding="utf-8"))
        if s.get("vault"):
            return Path(s["vault"]).expanduser().resolve()
    except (OSError, ValueError):
        pass
    return (Path.home() / "Documents" / "Cyberbrain").resolve()


def layer(name: str, root: Path | None = None) -> Path:
    return (root or vault_root()) / LAYERS[name]


def meta_dir(root: Path | None = None) -> Path:
    return (root or vault_root()) / ".xbrain"


def token_path() -> Path:
    base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "xbrain"
    base.mkdir(parents=True, exist_ok=True)
    return base / "x_token.json"


def read_json(path: Path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default


def write_json(path: Path, data, private: bool = False):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    if private:
        os.chmod(tmp, 0o600)
    tmp.replace(path)


def load_config(root: Path | None = None) -> dict:
    cfg = read_json(meta_dir(root) / "config.json", None)
    if cfg is None:
        return json.loads(json.dumps(DEFAULT_CONFIG))
    merged = json.loads(json.dumps(DEFAULT_CONFIG))
    for k, v in cfg.items():
        if isinstance(v, dict) and isinstance(merged.get(k), dict):
            merged[k].update(v)
        else:
            merged[k] = v
    return merged


def save_config(cfg: dict, root: Path | None = None):
    write_json(meta_dir(root) / "config.json", cfg)


def load_state(root: Path | None = None) -> dict:
    return read_json(meta_dir(root) / "sync_state.json", {
        "order": [],          # bookmark ids, newest bookmark first (X's bookmark order)
        "known": {},          # id -> {"first_seen": iso, "source": "api|web-export"}
        "runs": [],
    })


def save_state(state: dict, root: Path | None = None):
    write_json(meta_dir(root) / "sync_state.json", state)
