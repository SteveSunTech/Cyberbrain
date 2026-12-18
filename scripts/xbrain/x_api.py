"""X API v2 client: OAuth 2.0 PKCE login, token refresh, and GET with automatic
field fallback. Standard library only.

Learning note: this is the "tool" layer of the agent. It is deterministic code
with no LLM in it, so it can run on a schedule and be tested on its own.
"""
from __future__ import annotations
import base64
import hashlib
import http.server
import json
import re
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser

from .config import read_json, token_path, write_json

API = "https://api.x.com"
AUTH_URL = "https://x.com/i/oauth2/authorize"
TOKEN_URL = "https://api.x.com/2/oauth2/token"
SCOPES = "tweet.read users.read bookmark.read offline.access"


class XApiError(Exception):
    def __init__(self, status, body):
        super().__init__(f"X API {status}: {body[:500]}")
        self.status = status
        self.body = body


def _post_form(url, data, client_id):
    body = urllib.parse.urlencode(data).encode()
    req = urllib.request.Request(url, data=body, method="POST")
    req.add_header("Content-Type", "application/x-www-form-urlencoded")
    req.add_header("Authorization", "Basic " + base64.b64encode(f"{client_id}:".encode()).decode())
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        raise XApiError(e.code, e.read().decode("utf-8", "replace"))


def login(client_id: str, port: int = 8765, store: bool = True) -> dict:
    """Open the browser for the user to approve read-only bookmark access.
    store=False: return the token without saving it, so the caller can first check which account approved."""
    verifier = secrets.token_urlsafe(64)[:96]
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(16)
    redirect = f"http://127.0.0.1:{port}/callback"
    url = AUTH_URL + "?" + urllib.parse.urlencode({
        "response_type": "code", "client_id": client_id, "redirect_uri": redirect,
        "scope": SCOPES, "state": state, "code_challenge": challenge, "code_challenge_method": "S256",
    })
    result = {}

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            result.update({k: v[0] for k, v in q.items()})
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write("授权完成，可以关闭这个页面回到 Claude。".encode())

        def log_message(self, *a):
            pass

    srv = http.server.HTTPServer(("127.0.0.1", port), H)
    print("在浏览器中打开以下链接并授权（只读书签权限）：\n" + url, flush=True)
    try:
        webbrowser.open(url)
    except Exception:
        pass
    while "code" not in result and "error" not in result:
        srv.handle_request()
    srv.server_close()
    if result.get("state") != state or "code" not in result:
        raise SystemExit(f"授权失败: {result}")
    tok = _post_form(TOKEN_URL, {
        "grant_type": "authorization_code", "code": result["code"], "redirect_uri": redirect,
        "code_verifier": verifier, "client_id": client_id,
    }, client_id)
    tok["obtained_at"] = int(time.time())
    tok["client_id"] = client_id
    if store:
        from . import tokenstore
        tokenstore.save(tok)
    return tok


def me_for(tok: dict) -> dict:
    """Who a fresh token belongs to, before it is saved anywhere."""
    req = urllib.request.Request(API + "/2/users/me?user.fields=username,name")
    req.add_header("Authorization", "Bearer " + tok["access_token"])
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read())["data"]
    except urllib.error.HTTPError as e:
        raise XApiError(e.code, e.read().decode("utf-8", "replace"))


def _token() -> dict:
    from . import tokenstore
    tok = tokenstore.load()
    if not tok:
        a = tokenstore.CURRENT
        if a and a.get("role") != "primary":
            raise SystemExit(f"@{a.get('handle')} 还没有授权。先运行: xbrain x-login --account {a.get('handle')}")
        raise SystemExit("还没有登录 X。先运行: xbrain x-login")
    if time.time() > tok["obtained_at"] + tok.get("expires_in", 7200) - 120:
        new = _post_form(TOKEN_URL, {
            "grant_type": "refresh_token", "refresh_token": tok["refresh_token"], "client_id": tok["client_id"],
        }, tok["client_id"])
        new["obtained_at"] = int(time.time())
        new["client_id"] = tok["client_id"]
        new.setdefault("refresh_token", tok["refresh_token"])
        tokenstore.save(new)
        tok = new
    return tok


def get(path: str, params: dict | None = None, retries: int = 5) -> dict:
    """GET with rate-limit backoff and automatic removal of field values the API rejects."""
    params = dict(params or {})
    for attempt in range(retries + 6):
        url = API + path + ("?" + urllib.parse.urlencode(params) if params else "")
        req = urllib.request.Request(url)
        req.add_header("Authorization", "Bearer " + _token()["access_token"])
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace")
            if e.code == 429:
                reset = int(e.headers.get("x-rate-limit-reset", time.time() + 60))
                wait = max(5, reset - int(time.time()) + 2)
                print(f"  限流，等待 {wait}s …", flush=True)
                time.sleep(min(wait, 900))
                continue
            if e.code == 400 and _drop_invalid(params, body):
                continue
            if e.code >= 500 and attempt < retries:
                time.sleep(2 ** attempt)
                continue
            raise XApiError(e.code, body)
    raise XApiError(0, "too many retries")


def _drop_invalid(params: dict, body: str) -> bool:
    """If X says a field value is not allowed, remove it and retry once more."""
    changed = False
    try:
        errs = json.loads(body).get("errors", [])
    except Exception:
        return False
    for err in errs:
        for pname, bad in (err.get("parameters") or {}).items():
            if pname in params:
                keep = [v for v in params[pname].split(",") if v not in bad]
                if len(keep) != len(params[pname].split(",")):
                    params[pname] = ",".join(keep)
                    changed = True
                    print(f"  X 不接受 {pname}={bad}，已移除后重试", flush=True)
        m = re.search(r"\[(\w[\w.]*)\] is not one of", err.get("message", ""))
        if m and not changed:
            for pname in params:
                vals = params[pname].split(",")
                if m.group(1) in vals:
                    params[pname] = ",".join(v for v in vals if v != m.group(1))
                    changed = True
    return changed


def me() -> dict:
    return get("/2/users/me", {"user.fields": "username,name"})["data"]
