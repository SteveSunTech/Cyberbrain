"""Keep a small local web server up so the learning site opens at http://localhost:8080/.

Only binds 127.0.0.1 (nothing on the network can reach it). Serves the vault
root, because the site links media by relative path (../../01_Sources/...).
Started detached; survives the Claude session; one per vault.
"""
from __future__ import annotations

import os
import subprocess
import sys
import urllib.request
from pathlib import Path

from .config import meta_dir, vault_root

SITE_PATH = "03_Output/site/"


def url(port: int = 8080) -> str:
    return f"http://localhost:{port}/{SITE_PATH}"


def _alive(port: int, root: Path) -> str:
    """'ours' if the server on port serves this vault's site, 'other' if the port is taken, '' if free."""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/{SITE_PATH}index.html", timeout=2) as r:
            body = r.read(4000).decode("utf-8", "ignore")
        return "ours" if "赛博大脑" in body else "other"
    except urllib.error.HTTPError:
        return "other"
    except Exception:
        return ""


def ensure(root: Path | None = None, port: int | None = None) -> dict:
    root = root or vault_root()
    port = port or int(os.environ.get("XBRAIN_PORT") or 8080)
    for p in range(port, port + 10):
        state = _alive(p, root)
        if state == "ours":
            return {"url": url(p), "started": False}
        if state == "other":
            continue
        log = open(meta_dir(root) / "serve.log", "ab")
        proc = subprocess.Popen([sys.executable, "-m", "http.server", str(p), "--bind", "127.0.0.1", "--directory", str(root)],
                         stdout=log, stderr=log, stdin=subprocess.DEVNULL, start_new_session=True, cwd=str(root))
        import time
        for _ in range(20):
            time.sleep(0.2)
            if _alive(p, root) == "ours":
                return {"url": url(p), "started": True, "pid": proc.pid}
        return {"url": url(p), "started": True, "warning": "服务器启动了但还没响应"}
    return {"error": f"{port}–{port + 9} 端口都被占用了"}
