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
    if CURRENT_ROOT is not None:
        return CURRENT_ROOT
    from .config import vault_root
    root = vault_root()
    return root if (root / ".xbrain").is_dir() else None


# ---------- one token per X account ----------
# The main account keeps the paths from before (.xbrain/x_token.enc in the vault, x_token.json on this computer),
# so nothing changes for a vault with one account. Every other account has its own pair:
# .xbrain/tokens/<x user id>.enc and ~/.config/xbrain/tokens/<x user id>.json.

CURRENT = None          # the account the X calls are made for (set by use()); None = the main account
CURRENT_ROOT = None     # and the vault it belongs to


def use(acct, root=None):
    global CURRENT, CURRENT_ROOT
    CURRENT, CURRENT_ROOT = acct, (Path(root) if root else None)
    return acct


def _acct(acct, root):
    if acct is not None:
        return acct
    if CURRENT is not None:
        return CURRENT
    if root is None:
        return None
    from .accounts import primary
    return primary(root)


def _local_key(acct):
    if acct.get("id"):
        return str(acct["id"])
    from .accounts import clean_handle
    h = clean_handle(acct.get("handle")).lower()
    return "@" + h if h else None


def _is_split(root):
    from .accounts import primary
    return bool(root and primary(root).get("split_from"))


def slots(acct=None, root=None) -> dict:
    """Where this account's token is kept: in the vault (encrypted, shared with the cloud) and on this computer."""
    root = root if root is not None else _vault()
    acct = _acct(acct, root)
    out = {"enc": None, "local": None, "legacy": None}
    if acct is None or acct.get("role") == "primary":
        if root:
            out["enc"] = enc_path(root)
        if acct is not None and _local_key(acct) and (acct.get("id") or _is_split(root)):
            out["local"] = token_path().parent / "tokens" / f"{_local_key(acct)}.json"
        if not _is_split(root):
            out["legacy"] = token_path()
        return out
    k = _local_key(acct)
    if root and k:
        out["enc"] = meta_dir(root) / "tokens" / f"{k}.enc"
    if k:
        out["local"] = token_path().parent / "tokens" / f"{k}.json"
    return out


def _legacy_ok(tok, acct):
    """The old single token file belongs to the main account of the main vault. Never hand it to another account."""
    if not tok:
        return False
    uid = tok.get("user_id")
    return not uid or not acct or not acct.get("id") or uid == acct["id"]


def load(acct=None, root=None) -> dict | None:
    """The shared encrypted copy when there is a key and the vault has one, else the copy on this computer."""
    root = root if root is not None else _vault()
    acct = _acct(acct, root)
    sl = slots(acct, root)
    key = get_key()
    if key and sl["enc"] and sl["enc"].exists():
        return decrypt(sl["enc"].read_text(), key)
    if sl["local"] and sl["local"].exists():
        return read_json(sl["local"])
    if sl["legacy"]:
        tok = read_json(sl["legacy"])
        if _legacy_ok(tok, acct):
            return tok
    return None


def save(tok: dict, acct=None, root=None):
    root = root if root is not None else _vault()
    acct = _acct(acct, root)
    if acct is not None and acct.get("id"):
        tok["user_id"] = acct["id"]
    sl = slots(acct, root)
    key = get_key()
    if key and sl["enc"]:
        sl["enc"].parent.mkdir(parents=True, exist_ok=True)
        sl["enc"].write_text(encrypt(tok, key))
    if os.environ.get("XBRAIN_TOKEN_KEY"):          # the cloud has no lasting home folder: only the vault copy matters there
        return
    if sl["local"]:
        sl["local"].parent.mkdir(parents=True, exist_ok=True)
        write_json(sl["local"], tok, private=True)
    if sl["legacy"] and (acct is None or acct.get("role") == "primary"):
        cur = read_json(sl["legacy"])
        if cur is None or _legacy_ok(cur, acct):
            write_json(sl["legacy"], tok, private=True)


def has_token(acct=None, root=None) -> bool:
    try:
        return load(acct, root) is not None
    except ValueError:
        return False


def vault_copy_exists(acct=None, root=None) -> bool:
    sl = slots(acct, root)
    return bool(sl["enc"] and sl["enc"].exists())


def export_to_vault(root: Path, acct=None) -> dict:
    """Mac, once per account: make a key if needed and put this account's token into the vault, encrypted.
    The key is the same for every account, so a second account needs no second paste in the cloud settings."""
    acct = _acct(acct, root)
    sl = slots(acct, root)
    tok = None
    for p in (sl["local"], sl["legacy"]):
        if p and p.exists():
            t = read_json(p)
            if p == sl["legacy"] and not _legacy_ok(t, acct):
                continue
            tok = t
            break
    if not tok:
        who = f"@{acct.get('handle')}" if acct and acct.get("handle") else "这个账号"
        raise SystemExit(f"这台电脑上还没有 {who} 的 X 授权。先运行: xbrain x-login" +
                         (f" --account {acct.get('handle')}" if acct and acct.get("role") != "primary" else ""))
    key = ensure_key()
    sl["enc"].parent.mkdir(parents=True, exist_ok=True)
    sl["enc"].write_text(encrypt(tok, key))
    return {"vault_file": str(sl["enc"]), "key_file": str(key_path()),
            "account": (acct or {}).get("handle")}


def move_to_primary_of(acct, root: Path, new_root: Path) -> bool:
    """An extra account that gets a vault of its own: its token becomes the main token of the new vault."""
    try:
        tok = load(acct, root)
    except ValueError:
        tok = None
    old = slots(acct, root)["enc"]
    if not tok:
        return False
    from .accounts import primary
    save(tok, primary(new_root), new_root)
    if old and old.exists():
        old.unlink()
    return True
