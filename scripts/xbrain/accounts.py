"""More than one X account in one Cyberbrain.

The first account a vault was built from is the main account ("primary"). Any other
account the user connects is an extra account, and the user decides, per account:

  merge   "merge": its bookmarks go into this vault (same Obsidian, same wiki)
          "separate": it gets a vault of its own (`split`), with its own full onboarding
  site    "shared": shown in the same learning site, with a 收藏账号 filter
          "own": a site of its own at 03_Output/site/<handle>/index.html
  full    "yes": one full import of all its bookmarks (browser, free)
          "no": only bookmarks made from now on (`sync --baseline` marks the current ones as seen)
  schedule "with_main": synced by the main account's nightly cloud task, same time
          "own": a cloud task of its own at another time; "off": no nightly sync

Duplicates: one post is one bundle, keyed by its post id. The same post bookmarked by two
accounts is stored once and remembers both accounts (state["known"][id]["accounts"]).
Two different posts that quote or retweet the same original are different ids and stay
two entries: that is not a duplicate.

Ownership: state["known"][id]["accounts"] lists the account ids that bookmarked the post.
An entry with no "accounts" (every vault from before this feature) belongs to the main
account. The main account may be stored as its X user id or, while that id is not known
yet, as PRIMARY.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import shutil
from pathlib import Path

from .config import load_config, load_state, meta_dir, read_json, save_config, token_path, write_json

PRIMARY = "primary"
MERGE = ("merge", "separate")
SITE = ("shared", "own")
FULL = ("yes", "no")
SCHEDULE = ("with_main", "own", "off")
STATUS = ("pending", "active", "paused", "separate")


def _now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def clean_handle(h: str | None) -> str:
    return (h or "").strip().lstrip("@").strip()


def _same_handle(a, b) -> bool:
    return bool(a) and bool(b) and clean_handle(a).lower() == clean_handle(b).lower()


# ---------- the registry, kept in the vault config ----------

def all_accounts(root, cfg=None) -> list:
    """Every account of this vault, main account first. Older vaults have none listed: the main one is
    made up from owner_handle (its X id is filled in the first time a sync or a login sees it)."""
    cfg = cfg or load_config(root)
    accs = [dict(a) for a in (cfg.get("accounts") or [])]
    if not any(a.get("role") == "primary" for a in accs):
        accs.insert(0, {"id": None, "handle": cfg.get("owner_handle") or "", "role": "primary", "status": "active"})
    accs.sort(key=lambda a: a.get("role") != "primary")
    return accs


def _save(root, accs, cfg=None):
    cfg = cfg or load_config(root)
    cfg["accounts"] = accs
    p = next(a for a in accs if a.get("role") == "primary")
    if p.get("handle"):
        cfg["owner_handle"] = p["handle"]
    save_config(cfg, root)


def primary(root, cfg=None) -> dict:
    return all_accounts(root, cfg)[0]


def extras(root, cfg=None) -> list:
    return [a for a in all_accounts(root, cfg) if a.get("role") != "primary"]


def key(acct: dict) -> str:
    """What ownership lists store for this account."""
    return acct.get("id") or (PRIMARY if acct.get("role") == "primary" else "@" + clean_handle(acct.get("handle")).lower())


def find(root, ref: str | None, cfg=None) -> dict | None:
    """An account by @handle or X id. None/"" means the main account."""
    accs = all_accounts(root, cfg)
    if not ref:
        return accs[0]
    ref = str(ref).strip()
    for a in accs:
        if (a.get("id") and a["id"] == ref) or _same_handle(a.get("handle"), ref):
            return a
    return None


def resolve(root, ref: str | None) -> dict:
    a = find(root, ref)
    if a is None:
        raise SystemExit(f"这个库里还没有连接 @{clean_handle(ref)}。先运行: xbrain accounts add --handle {clean_handle(ref)}")
    return a


def update(root, acct: dict, **fields) -> dict:
    cfg = load_config(root)
    accs = all_accounts(root, cfg)
    for a in accs:
        if (a.get("role") == "primary" and acct.get("role") == "primary") or \
           (a.get("role") != "primary" and (a.get("id") and a.get("id") == acct.get("id")
                                            or _same_handle(a.get("handle"), acct.get("handle")))):
            old_key = key(a)
            a.update({k: v for k, v in fields.items() if v is not None})
            _save(root, accs, cfg)
            if a.get("role") != "primary" and key(a) != old_key:      # its X id became known: rewrite ownership
                _rekey(root, old_key, key(a))
            return a
    raise SystemExit(f"找不到账号 @{acct.get('handle')}")


def _rekey(root, old, new):
    state = load_state(root)
    changed = False
    for e in state["known"].values():
        acc = e.get("accounts")
        if acc and old in acc:
            e["accounts"] = list(dict.fromkeys(new if k == old else k for k in acc))
            changed = True
    ast = state.get("accounts", {})
    if old in ast:
        ast[new] = ast.pop(old)
        changed = True
    if changed:
        from .config import save_state
        save_state(state, root)


def add(root, handle: str, uid: str | None = None, name: str | None = None, source: str = "user") -> tuple:
    """Register an extra account (status pending until its setup is finished). Returns (account, created)."""
    handle = clean_handle(handle)
    if not handle and not uid:
        raise SystemExit("需要账号名：xbrain accounts add --handle <X 用户名>")
    cfg = load_config(root)
    accs = all_accounts(root, cfg)
    p = accs[0]
    if (uid and p.get("id") == uid) or _same_handle(p.get("handle"), handle):
        return p, False
    for a in accs[1:]:
        if (uid and a.get("id") == uid) or _same_handle(a.get("handle"), handle):
            if uid and not a.get("id"):
                return update(root, a, id=uid, name=name), False
            return a, False
    if not p.get("handle") and not p.get("id") and not load_state(root)["known"]:
        # an empty vault: the first account is the main one
        a = update(root, p, id=uid, handle=handle, name=name)
        return a, False
    a = {"id": uid, "handle": handle, "name": name, "role": "extra", "status": "pending",
         "added_at": _now(), "detected_by": source,
         "merge": None, "site": None, "full": None, "schedule": None}
    accs.append(a)
    _save(root, accs, cfg)
    return a, True


def nth(root, acct) -> int:
    accs = all_accounts(root)
    for i, a in enumerate(accs, 1):
        if key(a) == key(acct):
            return i
    return len(accs) + 1


# ---------- ownership of bookmarks ----------

def owns(entry: dict | None, acct: dict) -> bool:
    if not entry:                 # a stored post without a record (very old vaults): the main account's
        return acct.get("role") == "primary"
    acc = entry.get("accounts")
    if not acc:
        return acct.get("role") == "primary"
    if acct.get("role") == "primary":
        return PRIMARY in acc or (acct.get("id") in acc if acct.get("id") else False)
    return key(acct) in acc


def add_owner(entry: dict, acct: dict, primary_acct: dict) -> bool:
    """Record that acct bookmarked this post too. Returns True if it was not recorded yet."""
    if owns(entry, acct):
        return False
    acc = entry.get("accounts")
    if not acc:                                  # an old entry: it belongs to the main account
        acc = [key(primary_acct)]
    entry["accounts"] = acc + [key(acct)]
    return True


def owner_handles(entry: dict | None, accs: list) -> list:
    out = []
    for a in accs:
        if owns(entry, a):
            out.append(a.get("handle") or ("主账号" if a.get("role") == "primary" else "?"))
    return out


def owned_ids(root, acct, state=None) -> set:
    state = state or load_state(root)
    ids = {pid for pid, e in state["known"].items() if owns(e, acct)}
    ids |= set(state.get("accounts", {}).get(key(acct), {}).get("baseline", []))
    return ids


def account_state(state: dict, acct: dict) -> dict:
    return state.setdefault("accounts", {}).setdefault(key(acct), {})


# ---------- which site shows which account ----------

def site_groups(root, cfg=None) -> list:
    """[(site folder relative to 03_Output/site, [accounts])]. The main site shows the main account and every
    account the user chose to show there; an account with its own site gets a folder named after it."""
    accs = [a for a in all_accounts(root, cfg) if a.get("role") == "primary"
            or (a.get("merge") == "merge" and a.get("status") in ("active", "pending", "paused"))]
    shared = [a for a in accs if a.get("role") == "primary" or a.get("site") != "own"]
    groups = [("", shared)]
    for a in accs:
        if a.get("role") != "primary" and a.get("site") == "own":
            groups.append((slug(a.get("handle")), [a]))
    return groups


def slug(handle) -> str:
    return re.sub(r"[^A-Za-z0-9_-]", "", clean_handle(handle)) or "account"


# ---------- where the setup of an extra account stands ----------

ACCOUNT_STEPS = [
    ("merge", "合并还是分开", "放进现在这个库，还是单独建一个库"),
    ("site", "网站", "在同一个学习站里看，还是单独一个学习站"),
    ("full", "要不要全量", "把这个账号以前的收藏全部搬进来，还是只同步以后的"),
    ("import", "搬收藏", "在浏览器里切到这个账号，搬它的收藏"),
    ("login", "授权", "让这个账号授权只读收藏，每天同步要用"),
    ("baseline", "记下起点", "记下现有的收藏，以后只同步新的"),
    ("cloud_token", "交给云端", "把这个账号的授权加密放进仓库，云端同步要用"),
    ("scoring", "整理", "给新进来的收藏打分、沉淀进 wiki"),
    ("schedule", "定时同步", "每天几点同步这个账号"),
]


def next_step(root, acct, state=None, cfg=None) -> str:
    """Deterministic: the code decides where the setup stands, the 管家 only talks."""
    from . import tokenstore
    if acct.get("role") == "primary":
        return "done"
    if acct.get("status") == "separate":
        return "done"
    if acct.get("merge") not in MERGE:
        return "merge"
    if acct["merge"] == "separate":
        return "split"
    if acct.get("site") not in SITE:
        return "site"
    if acct.get("full") not in FULL:
        return "full"
    if acct["full"] == "yes" and acct.get("imported") != "done":
        return "import"
    if not acct.get("id") or not tokenstore.has_token(acct, root):
        return "login"
    state = state or load_state(root)
    if acct["full"] == "no" and not account_state(state, acct).get("baseline_at"):
        return "baseline"
    cfg = cfg or load_config(root)
    if (cfg.get("cloud") or {}).get("enabled") and not tokenstore.vault_copy_exists(acct, root):
        return "cloud_token"
    from .brain import judgment_path
    if any(not judgment_path(pid, root).exists() for pid, e in state["known"].items() if owns(e, acct)):
        return "scoring"
    if acct.get("schedule") not in SCHEDULE:
        return "schedule"
    return "done"


def view(root, acct, state=None, cfg=None) -> dict:
    from . import tokenstore
    state = state or load_state(root)
    step = next_step(root, acct, state, cfg)
    out = {k: acct.get(k) for k in ("handle", "id", "role", "status", "merge", "site", "full", "schedule", "vault")}
    out["bookmarks"] = sum(1 for e in state["known"].values() if owns(e, acct))
    out["authorized"] = tokenstore.has_token(acct, root) if acct.get("id") or acct.get("role") == "primary" else False
    if acct.get("role") != "primary":
        out["next_step"] = step
        labels = {s: l for s, l, _ in ACCOUNT_STEPS}
        out["next_step_label"] = labels.get(step, {"split": "单独建库", "done": "已完成"}.get(step))
        if acct.get("cloud"):
            out["cloud"] = {k: acct["cloud"].get(k) for k in ("time", "trigger_id", "enabled")}
    runs = [r for r in state.get("runs", []) if r.get("account") == key(acct)
            or (acct.get("role") == "primary" and not r.get("account"))]
    if runs:
        out["last_sync"] = runs[-1].get("at")
    return out


def finish_if_done(root, acct) -> dict:
    """Mark the account active once every step is done."""
    if acct.get("role") != "primary" and acct.get("status") == "pending" and next_step(root, acct) == "done":
        return update(root, acct, status="active", connected_at=_now())
    return acct


# ---------- an account that gets a vault of its own ----------

def vaults_path() -> Path:
    return token_path().parent / "vaults.json"


def known_vaults() -> list:
    return read_json(vaults_path(), []) or []


def register_vault(root: Path, handle: str | None = None, main: bool | None = None):
    root = Path(root).expanduser().resolve()       # one spelling per folder (macOS: /var is /private/var)
    vs = [v for v in known_vaults() if Path(v["path"]).expanduser().resolve() != root]
    rec = {"path": str(root), "handle": clean_handle(handle) or None}
    rec["main"] = (not any(v.get("main") for v in vs)) if main is None else main
    vs.append(rec)
    vs.sort(key=lambda v: not v.get("main"))
    write_json(vaults_path(), vs)
    return rec


def split(root: Path, acct: dict, new_root: Path) -> dict:
    """Give an extra account a vault of its own. The new vault starts its own onboarding (full import, scoring,
    wiki, site, schedule); it borrows only settings that are the same for both: the X developer app, the time zone,
    the scoring topics and the user's writing style. Bookmarks are not copied."""
    from . import cli, tokenstore
    new_root = Path(new_root).expanduser().resolve()
    if new_root == Path(root).resolve():
        raise SystemExit("新库不能和现在的库是同一个文件夹")
    if (meta_dir(new_root) / "config.json").exists() and load_state(new_root)["known"]:
        other = primary(new_root)
        if not _same_handle(other.get("handle"), acct.get("handle")):
            raise SystemExit(f"{new_root} 已经是 @{other.get('handle')} 的库了，换一个文件夹")
    cli.main(["init", "--vault", str(new_root)])
    cfg = load_config(root)
    ncfg = load_config(new_root)
    ncfg["x"]["client_id"] = ncfg["x"].get("client_id") or cfg["x"].get("client_id", "")
    ncfg["timezone"] = cfg.get("timezone") or ncfg.get("timezone")
    ncfg["x"]["fetch_threads"] = cfg["x"].get("fetch_threads", True)
    ncfg["accounts"] = [{"id": acct.get("id"), "handle": acct.get("handle"), "name": acct.get("name"),
                         "role": "primary", "status": "active", "split_from": str(root)}]
    ncfg["owner_handle"] = acct.get("handle") or ""
    save_config(ncfg, new_root)
    for rel in (".xbrain/taxonomy.json", "04_System/写作风格.md"):
        src, dst = Path(root) / rel, new_root / rel
        if src.exists():
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(src, dst)
    moved = tokenstore.move_to_primary_of(acct, root, new_root)
    update(root, acct, status="separate", vault=str(new_root))
    register_vault(Path(root), primary(root).get("handle"))
    register_vault(new_root, acct.get("handle"), main=False)
    return {"vault": str(new_root), "handle": acct.get("handle"), "token_moved": moved}


def summary(root) -> list:
    state = load_state(root)
    cfg = load_config(root)
    return [view(root, a, state, cfg) for a in all_accounts(root, cfg)]


def as_json(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, indent=2)


# ---------- telling accounts apart when they show up ----------

def _matches(acct, uid=None, handle=None) -> bool:
    if uid and acct.get("id"):
        return str(acct["id"]) == str(uid)
    return _same_handle(acct.get("handle"), handle)


def _empty_primary(root, p) -> bool:
    return not p.get("handle") and not p.get("id") and not load_state(root)["known"]


def identify(root, uid=None, handle=None, wanted=None, source="x-login") -> dict:
    """Which account of this vault a login or a browser capture belongs to.
    Returns {"account": acct, "new_account_detected": bool, "nth": n}. Raises SystemExit (nothing saved) when the
    user asked for one account and the browser was logged in as another.
    wanted: None (whatever it is), "new" (must be an account other than the main one), or a handle."""
    handle = clean_handle(handle)
    p = primary(root)
    if wanted and wanted != "new":
        a = find(root, wanted)
        if a is None:
            a, _ = add(root, wanted, source=source)
        if (uid or handle) and not _matches(a, uid, handle):
            raise SystemExit(f"浏览器里登录的是 @{handle or uid}，不是 @{clean_handle(wanted)}。这次什么都没保存。"
                             f"请在 x.com 左下角点头像，切换到 @{clean_handle(wanted)}，刷新页面后再来一次。")
        if a.get("status") == "separate":
            raise SystemExit(f"@{a.get('handle')} 有自己单独的库（{a.get('vault')}），请在那个库里操作")
        if uid and not a.get("id"):
            a = update(root, a, id=str(uid), handle=a.get("handle") or handle)
        return {"account": a, "new_account_detected": False, "nth": nth(root, a)}
    if _empty_primary(root, p) and wanted != "new":
        a = update(root, p, id=str(uid) if uid else None, handle=handle or None)
        return {"account": a, "new_account_detected": False, "nth": 1}
    if _matches(p, uid, handle) or (not p.get("id") and not p.get("handle") and wanted != "new"):
        if wanted == "new":
            raise SystemExit(f"浏览器里登录的还是主账号 @{p.get('handle') or handle}。请在 x.com 左下角点头像，"
                             "切换到要新连接的账号，刷新页面后再来一次。这次什么都没保存。")
        if uid and not p.get("id"):
            p = update(root, p, id=str(uid), handle=p.get("handle") or handle)
        return {"account": p, "new_account_detected": False, "nth": 1}
    for a in extras(root):
        if _matches(a, uid, handle):
            if uid and not a.get("id"):
                a = update(root, a, id=str(uid))
            return {"account": a, "new_account_detected": False, "nth": nth(root, a)}
    a, _ = add(root, handle or str(uid), uid=str(uid) if uid else None, source=source)
    return {"account": a, "new_account_detected": True, "nth": nth(root, a)}


def detected_message(root, acct, n) -> str:
    p = primary(root)
    word = {2: "第二个", 3: "第三个", 4: "第四个", 5: "第五个"}.get(n, f"第 {n} 个")
    return (f"发现新账号：@{acct.get('handle')}，这是你连接的{word} X 账号（主账号是 @{p.get('handle')}）。"
            "还没有动它的任何收藏。接下来请按「连接另一个 X 账号」的流程，问用户：要不要全量拉取、合并到现在的库还是单独一个库、"
            "要不要用同一个学习站、每天几点同步。")
