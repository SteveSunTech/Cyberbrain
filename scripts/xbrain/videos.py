"""Videos live as GitHub release attachments of the vault repo, not in git.

Images are small (a few hundred MB) and go into git with the notes. Videos are
GBs, and single files can pass GitHub's 100 MB limit for git, so each video is
uploaded as an attachment of a release named `videos-001`, `videos-002`, ...
(at most ASSETS_PER_RELEASE each; one attachment can be up to 2 GB). The list
of what was uploaded is `.xbrain/videos.json` (in git), so any machine knows
what to download. Standard library only.
"""
from __future__ import annotations

import http.client
import json
import os
import re
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from .config import meta_dir, read_json, write_json

VIDEO_EXT = {".mp4", ".mov", ".m4v", ".webm"}
ASSETS_PER_RELEASE = 900          # GitHub allows 1000 attachments per release
MAX_BYTES = 2 * 1024 ** 3 - 1     # GitHub's limit for one attachment
API = "https://api.github.com"


def manifest_path(root: Path) -> Path:
    return meta_dir(root) / "videos.json"


def load_manifest(root: Path) -> dict:
    return read_json(manifest_path(root), {}) or {}


def media_root(root: Path) -> Path:
    from .sync import raw_dir
    return raw_dir(root) / "media"


def local_videos(root: Path):
    m = media_root(root)
    if not m.exists():
        return []
    return sorted(p for p in m.rglob("*") if p.is_file() and p.suffix.lower() in VIDEO_EXT)


def rel(root: Path, p: Path) -> str:
    return p.relative_to(root).as_posix()


def asset_name(relpath: str) -> str:
    """<post id>_<file name>: unique inside a release, and only characters GitHub keeps as-is."""
    p = Path(relpath)
    return re.sub(r"[^A-Za-z0-9._-]", "_", f"{p.parent.name}_{p.name}")


def repo_slug(root: Path) -> str | None:
    """owner/name of the vault's origin remote on github.com."""
    r = subprocess.run(["git", "remote", "get-url", "origin"], cwd=root, capture_output=True, text=True)
    m = re.search(r"github\.com[:/]([^/]+)/([^/]+?)(?:\.git)?/?$", r.stdout.strip())
    return f"{m.group(1)}/{m.group(2)}" if m else None


def github_token() -> str | None:
    """GH_TOKEN / GITHUB_TOKEN, else the gh CLI, else the credential git already uses to push."""
    for k in ("GH_TOKEN", "GITHUB_TOKEN"):
        if os.environ.get(k):
            return os.environ[k]
    try:
        r = subprocess.run(["gh", "auth", "token"], capture_output=True, text=True, timeout=20)
        if r.returncode == 0 and r.stdout.strip():
            return r.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        pass
    try:
        r = subprocess.run(["git", "credential", "fill"], input="protocol=https\nhost=github.com\n\n",
                           capture_output=True, text=True, timeout=20,
                           env=dict(os.environ, GIT_TERMINAL_PROMPT="0"))
        for line in r.stdout.splitlines():
            if line.startswith("password="):
                return line.split("=", 1)[1]
    except (OSError, subprocess.SubprocessError):
        pass
    return None


class GitHub:
    def __init__(self, slug: str, token: str):
        self.slug, self.token = slug, token

    def _req(self, method, url, body=None, headers=None):
        h = {"Authorization": f"Bearer {self.token}", "Accept": "application/vnd.github+json",
             "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "cyberbrain"}
        h.update(headers or {})
        data = json.dumps(body).encode() if isinstance(body, dict) else body
        req = urllib.request.Request(url, data=data, method=method, headers=h)
        with urllib.request.urlopen(req, timeout=120) as r:
            raw = r.read()
            return json.loads(raw) if raw else {}

    def releases(self):
        out, page = [], 1
        while True:
            batch = self._req("GET", f"{API}/repos/{self.slug}/releases?per_page=100&page={page}")
            out += batch
            if len(batch) < 100:
                return out
            page += 1

    def create_release(self, tag):
        return self._req("POST", f"{API}/repos/{self.slug}/releases",
                         {"tag_name": tag, "name": f"Cyberbrain 视频 {tag}",
                          "body": "赛博大脑-X收藏管家 存放收藏里的视频。由 xbrain 自动维护，请不要手动删改。"})

    def assets(self, release_id):
        out, page = [], 1
        while True:
            batch = self._req("GET", f"{API}/repos/{self.slug}/releases/{release_id}/assets?per_page=100&page={page}")
            out += batch
            if len(batch) < 100:
                return out
            page += 1

    def upload(self, upload_url: str, name: str, path: Path) -> dict:
        """Stream the file (videos can be hundreds of MB) to uploads.github.com."""
        u = urllib.parse.urlparse(upload_url.split("{")[0])
        conn = http.client.HTTPSConnection(u.netloc, timeout=600)
        size = path.stat().st_size
        with open(path, "rb") as f:
            conn.request("POST", f"{u.path}?name={urllib.parse.quote(name)}", body=f, headers={
                "Authorization": f"Bearer {self.token}", "Content-Type": "video/mp4",
                "Content-Length": str(size), "Accept": "application/vnd.github+json", "User-Agent": "cyberbrain"})
            r = conn.getresponse()
            raw = r.read()
        if r.status >= 300:
            raise RuntimeError(f"上传失败 HTTP {r.status}: {raw[:200]!r}")
        return json.loads(raw)

    def download(self, asset_id: int, dest: Path):
        """The API answers with a redirect to a signed storage URL, which must be fetched without our token."""
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *a, **k):
                return None
        opener = urllib.request.build_opener(NoRedirect)
        req = urllib.request.Request(f"{API}/repos/{self.slug}/releases/assets/{asset_id}", headers={
            "Authorization": f"Bearer {self.token}", "Accept": "application/octet-stream", "User-Agent": "cyberbrain"})
        try:
            resp = opener.open(req, timeout=120)
        except urllib.error.HTTPError as e:
            if e.code not in (301, 302, 303, 307, 308):
                raise
            resp = urllib.request.urlopen(urllib.request.Request(e.headers["Location"], headers={"User-Agent": "cyberbrain"}),
                                          timeout=600)
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_suffix(dest.suffix + ".part")
        with resp, open(tmp, "wb") as f:
            while True:
                chunk = resp.read(1 << 20)
                if not chunk:
                    break
                f.write(chunk)
        tmp.replace(dest)


def client(root: Path):
    slug, token = repo_slug(root), github_token()
    if not slug:
        return None, "库还没有连到 GitHub 仓库"
    if not token:
        return None, "找不到 GitHub 登录信息"
    return GitHub(slug, token), ""


def push(root: Path, gh: GitHub | None = None, limit: int | None = None) -> dict:
    """Upload local videos that are not in the list yet. Safe to re-run: already uploaded ones are skipped."""
    man = load_manifest(root)
    todo = [p for p in local_videos(root) if rel(root, p) not in man]
    if limit:
        todo = todo[:limit]
    out = {"uploaded": 0, "skipped_too_big": [], "errors": [], "left": len(todo)}
    if not todo:
        return out
    if gh is None:
        gh, why = client(root)
        if not gh:
            out["errors"].append(why)
            return out
    rels = sorted((r for r in gh.releases() if r.get("tag_name", "").startswith("videos-")), key=lambda r: r["tag_name"])
    current = rels[-1] if rels else None
    count = len(gh.assets(current["id"])) if current else 0
    existing = {a["name"]: a for a in gh.assets(current["id"])} if current else {}
    for p in todo:
        r = rel(root, p)
        if p.stat().st_size > MAX_BYTES:
            out["skipped_too_big"].append(r)
            continue
        name = asset_name(r)
        try:
            if name in existing:                 # uploaded before the list was saved
                a = existing[name]
            else:
                if current is None or count >= ASSETS_PER_RELEASE:
                    current = gh.create_release(f"videos-{len(rels) + 1:03d}")
                    rels.append(current)
                    count, existing = 0, {}
                a = gh.upload(current["upload_url"], name, p)
                count += 1
            man[r] = {"release": current["tag_name"], "asset_id": a["id"], "name": name, "size": p.stat().st_size}
            write_json(manifest_path(root), man)
            out["uploaded"] += 1
        except Exception as e:                   # one failed upload must not stop the rest
            out["errors"].append(f"{r}: {str(e)[:150]}")
    out["left"] = len([p for p in local_videos(root) if rel(root, p) not in man])
    return out


def pull(root: Path, gh: GitHub | None = None) -> dict:
    """Download listed videos that this machine doesn't have yet."""
    man = load_manifest(root)
    todo = [(r, v) for r, v in man.items() if not (root / r).exists()]
    out = {"downloaded": 0, "errors": []}
    if not todo:
        return out
    if gh is None:
        gh, why = client(root)
        if not gh:
            out["errors"].append(why)
            return out
    for r, v in todo:
        try:
            gh.download(v["asset_id"], root / r)
            out["downloaded"] += 1
        except Exception as e:
            out["errors"].append(f"{r}: {str(e)[:150]}")
    return out
