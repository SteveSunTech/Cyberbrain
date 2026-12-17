"""Where the X token lives, so the cloud and the Mac share one copy.

X rotates the refresh token on every refresh: the old one stops working. A fixed
cloud secret can't hold it. So, once a token key exists, the token is kept
encrypted inside the private vault repo (`.xbrain/x_token.enc`); whoever
refreshes it (the cloud each night, or the Mac) writes the new one back and the
next git push shares it. The key itself is never in git: in the cloud it is the
environment secret XBRAIN_TOKEN_KEY, on the Mac it is ~/.config/xbrain/token_key.

Encryption is standard library only: HMAC-SHA256 as a keystream (counter mode)
plus an HMAC-SHA256 tag over the ciphertext (encrypt-then-MAC).
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
from pathlib import Path

from .config import meta_dir, read_json, token_path, write_json

MAGIC = "cyberbrain-token-v1"


def key_path() -> Path:
    return token_path().parent / "token_key"


def get_key() -> str | None:
    k = os.environ.get("XBRAIN_TOKEN_KEY", "").strip()
    if k:
        return k
    try:
        return key_path().read_text().strip() or None
    except FileNotFoundError:
        return None


def ensure_key() -> str:
    k = get_key()
    if k:
        return k
    k = secrets.token_urlsafe(32)
    key_path().write_text(k)
    os.chmod(key_path(), 0o600)
    return k


def enc_path(root: Path | None = None) -> Path:
    return meta_dir(root) / "x_token.enc"


def _keys(key: str, salt: bytes):
    m = hashlib.pbkdf2_hmac("sha256", key.encode(), salt, 200_000, dklen=64)
    return m[:32], m[32:]


def _stream(k: bytes, nonce: bytes, n: int) -> bytes:
    out = bytearray()
    i = 0
    while len(out) < n:
        out += hmac.new(k, nonce + i.to_bytes(8, "big"), hashlib.sha256).digest()
        i += 1
    return bytes(out[:n])


def encrypt(data: dict, key: str) -> str:
    salt, nonce = secrets.token_bytes(16), secrets.token_bytes(16)
    ek, mk = _keys(key, salt)
    pt = json.dumps(data).encode()
    ct = bytes(a ^ b for a, b in zip(pt, _stream(ek, nonce, len(pt))))
    tag = hmac.new(mk, salt + nonce + ct, hashlib.sha256).digest()
    return json.dumps({"format": MAGIC, "blob": base64.b64encode(salt + nonce + tag + ct).decode()})


def decrypt(text: str, key: str) -> dict:
    d = json.loads(text)
    if d.get("format") != MAGIC:
        raise ValueError("不认识的令牌文件格式")
    raw = base64.b64decode(d["blob"])
    salt, nonce, tag, ct = raw[:16], raw[16:32], raw[32:64], raw[64:]
    ek, mk = _keys(key, salt)
    if not hmac.compare_digest(tag, hmac.new(mk, salt + nonce + ct, hashlib.sha256).digest()):
        raise ValueError("令牌密钥不对，或者令牌文件被改过")
    return json.loads(bytes(a ^ b for a, b in zip(ct, _stream(ek, nonce, len(ct)))))


def _vault():
    from .config import vault_root
    root = vault_root()
    return root if (root / ".xbrain").is_dir() else None


def load() -> dict | None:
    """The shared encrypted copy when there is a key and the vault has one, else the local file."""
    key, root = get_key(), _vault()
    if key and root and enc_path(root).exists():
        return decrypt(enc_path(root).read_text(), key)
    return read_json(token_path())


def save(tok: dict):
    key, root = get_key(), _vault()
    if key and root:
        enc_path(root).write_text(encrypt(tok, key))
    if not os.environ.get("XBRAIN_TOKEN_KEY"):      # the cloud has no lasting home folder: only the vault copy matters there
        write_json(token_path(), tok, private=True)


def export_to_vault(root: Path) -> dict:
    """Mac, once: make a key if needed and put the current local token into the vault, encrypted."""
    tok = read_json(token_path())
    if not tok:
        raise SystemExit("这台电脑上还没有 X 授权。先运行: xbrain x-login")
    key = ensure_key()
    enc_path(root).write_text(encrypt(tok, key))
    return {"vault_file": str(enc_path(root)), "key_file": str(key_path())}
