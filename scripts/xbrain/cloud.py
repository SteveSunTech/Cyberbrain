"""Daily sync in the cloud, results in the user's GitHub vault repo, pulled back when the Mac opens.

  cloud (Claude Code scheduled task, every night at the time the user picked)
    `xbrain cloud-run`     X API only: new bookmarks + media, notes, site, push.
                           X credits used up -> stop, record it, tell the user; next night tries again.
    (the cloud Claude scores the new ones and, on Fridays, writes the weekly issue)
    `xbrain cloud-finish`  rebuild, self-check, sync log, push.
  GitHub repo (private): text + images in git, videos as release attachments (videos.py)
  Mac (LaunchAgent: at login and every hour)
    `xbrain mac-pull`      pull, fetch videos, rebuild the site, macOS notification with the summary.

The 管家 itself only appears when the user types /xbrain. Its memory is `butler_memory()`:
whether the full import was done (never offered again once it was), the schedule, recent runs
not yet told to the user, X credits, the latest weekly issue.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import subprocess
import sys
from pathlib import Path

from .config import LAYERS, layer, load_config, load_state, meta_dir, read_json, save_config, token_path, write_json

PLUGIN_ROOT = Path(__file__).resolve().parents[2]
CLI = PLUGIN_ROOT / "scripts" / "xbrain_cli.py"
KEEP_RUNS = 60
DEFAULT_TIME = "23:30"
LAUNCH_LABEL = "com.cyberbrain.pull"
DEFAULT_PULL_HOURS = 6       # pull at login, then every 6 hours while the Mac is on; 0 = only at login
PULL_CHOICES = (0, 1, 3, 6, 12)


def _now():
    return dt.datetime.now(dt.timezone.utc)


def _local(root, iso=None):
    from zoneinfo import ZoneInfo
    tz = ZoneInfo(load_config(root).get("timezone") or "UTC")
    t = dt.datetime.fromisoformat(iso) if iso else _now()
    return t.astimezone(tz)


# ---------- run records (in git, so the Mac sees what the cloud did) ----------

def runs_path(root: Path) -> Path:
    return meta_dir(root) / "cloud_runs.json"


def load_runs(root: Path) -> list:
    return read_json(runs_path(root), []) or []


def save_run(root: Path, rec: dict):
    runs = [r for r in load_runs(root) if r.get("id") != rec["id"]] + [rec]
    write_json(runs_path(root), runs[-KEEP_RUNS:])


def seen_path() -> Path:
    return token_path().parent / "cloud_seen.json"      # per machine, not in git


def load_seen() -> dict:
    s = read_json(seen_path(), {}) or {}
    s.setdefault("notified", [])
    s.setdefault("reported", [])
    return s


def save_seen(s: dict):
    for k in ("notified", "reported"):
        s[k] = s[k][-200:]
    write_json(seen_path(), s)


def summary_line(root: Path, rec: dict) -> str:
    """One line for the macOS notification."""
    when = _local(root, rec["started_at"]).strftime("%m-%d %H:%M")
    if rec.get("error"):
        return f"{when} 同步出错：{rec['error'][:80]}"
    if rec.get("credits_depleted"):
        got = f"只拉到 {rec['new']} 条新收藏" if rec.get("new") else "这次没拉到新收藏"
        return f"{when} X 接口额度用完了，{got}。充值后下一次会自动补上，急着看可以输入 /cyberbrain:xbrain 说「同步一下」，用浏览器免费补。"
    s = f"{when} 新增 {rec.get('new', 0)} 条收藏"
    accs = rec.get("accounts") or []
    if len(accs) > 1:
        s += "（" + "，".join(f"@{a['handle']} {a.get('new', 0)}" for a in accs) + "）"
    elif len(accs) == 1 and rec.get("only_account"):
        s = f"{when} @{accs[0]['handle']} 新增 {rec.get('new', 0)} 条收藏"
    g = rec.get("grades")
    if g and any(g.values()):
        s += "，" + " / ".join(f"{k} {v}" for k, v in g.items() if v)
    if rec.get("pending"):
        s += f"，{rec['pending']} 条还没评分"
    if rec.get("wiki_touched"):
        s += f"，更新了 {len(rec['wiki_touched'])} 个 wiki 页"
    if rec.get("weekly_issue") and rec.get("weekly_file"):
        s += f"。本周周刊 {rec['weekly_issue']} 已做好"
    return s


def report(root: Path, rec: dict) -> str:
    """The full account of one run: written to the sync log in Obsidian, read out by the 管家."""
    start = _local(root, rec["started_at"]).strftime("%Y-%m-%d %H:%M")
    lines = [f"### {start} 云端同步"]
    if rec.get("error"):
        lines.append(f"- 出错停止：{rec['error']}")
    if rec.get("credits_depleted"):
        got = f"这次只拉到 {rec['new']} 条新收藏" if rec.get("new") else "这次没有拉到新收藏"
        lines.append(f"- X 接口额度用完了：{got}。去 developer.x.com 充值后，"
                     "下一次定时同步会从断点接着补，不会漏。急着看就跟管家说「同步一下」，选浏览器，免费。")
    else:
        lines.append(f"- 新收藏：{rec.get('new', 0)} 条")
    accs = rec.get("accounts") or []
    if len(accs) > 1 or rec.get("only_account"):
        for a in accs:
            line = f"  · @{a['handle']}：" + ("出错了，" + a["error"] if a.get("error") else f"新增 {a.get('new', 0)} 条")
            if a.get("already_in_vault"):
                line += f"，另有 {a['already_in_vault']} 条别的账号已经收藏过，没有重复存，只记上了它也收藏了"
            lines.append(line)
    g = rec.get("grades")
    if g and any(g.values()):
        lines.append("- 评分：" + " / ".join(f"{k} 级 {v} 条" for k, v in g.items()))
    for t in rec.get("top", [])[:3]:
        lines.append(f"  · 值得看：「{t['title']}」{t['grade']} {t['total']}")
    if rec.get("pending"):
        lines.append(f"- 还有 {rec['pending']} 条没评分，下一次接着评")
    if rec.get("wiki_touched"):
        w = rec["wiki_touched"]
        lines.append(f"- 知识库：更新了 {len(w)} 个 wiki 页：" + "、".join(w[:8]) + ("……" if len(w) > 8 else ""))
    v = rec.get("videos") or {}
    if v.get("uploaded"):
        lines.append(f"- 视频：新存了 {v['uploaded']} 个到 GitHub")
    if v.get("errors"):
        lines.append(f"- 视频：{len(v['errors'])} 个没存上 GitHub，Mac 打开时会补")
    if rec.get("weekly_issue"):
        lines.append(f"- 周刊：{rec['weekly_issue']} " + ("已做好，在 03_Output/03_周刊/" if rec.get("weekly_file")
                                                        else f"没做出来：{rec.get('weekly_error', '原因不明')}"))
    c = rec.get("check")
    if c:
        lines.append("- 自检：" + ("全部通过" if c["ok"] else f"发现 {len(c['errors'])} 个问题：" + "；".join(c["errors"][:3])))
    lines.append(f"- 保存到 GitHub：{'成功' if rec.get('pushed') else '没有成功，Mac 上看到的可能不是最新'}")
    lines.append("- 去哪看：Obsidian 里打开这个库，或者打开 03_Output/site/index.html")
    return "\n".join(lines)


def append_sync_log(root: Path, rec: dict):
    p = layer("system", root) / "同步日志.md"
    head = "# 同步日志\n\n每天云端同步一次，结果记在这里，最新的在最上面。\n\n"
    cur = p.read_text(encoding="utf-8") if p.exists() else head
    body = cur[len(head):] if cur.startswith(head) else cur
    p.write_text(head + report(root, rec) + "\n\n" + body, encoding="utf-8")


# ---------- manual sync (「同步一下」) ----------

def credits_out(root: Path) -> bool:
    """True while the last thing we know about the X credits is that they ran out. A later X sync that went
    through (the user topped up and synced by hand) clears it."""
    runs = load_runs(root)
    if not runs or not runs[-1].get("credits_depleted"):
        return bool((read_json(meta_dir(root) / "x_credits.json", {}) or {}).get("at"))
    since = dt.datetime.fromisoformat(runs[-1]["started_at"])
    return not any(not r.get("credits_depleted") and dt.datetime.fromisoformat(r["at"]) > since
                   for r in load_state(root).get("runs", []))


def manual_accounts(root: Path) -> list:
    """Every connected account in this vault, also the ones with no schedule; not paused or half set up ones."""
    from . import accounts as A
    return [a for a in A.all_accounts(root) if a.get("role") == "primary"
            or (a.get("merge") == "merge" and a.get("status") == "active")]


def manual_options(root: Path) -> dict:
    """Which ways of syncing by hand the 管家 can offer now. The browser always works; the X API needs setup."""
    from . import tokenstore
    todo = manual_accounts(root)
    ready = bool((load_config(root).get("x") or {}).get("client_id")) and all(tokenstore.has_token(a, root) for a in todo)
    return {"x_api_ready": ready, "credits_depleted": credits_out(root),
            "accounts": [a.get("handle") for a in todo],
            "options": ["x_api_then_browser", "browser", "x_api"] if ready else ["browser"]}


def manual_sync(root: Path) -> dict:
    """Pull new bookmarks through the X API now, on the user's Mac. Never raises. The vault is pushed right after:
    refreshing the X token rotates it, and the cloud must get the new one."""
    from .autosync import credits_path
    from .backup import backup_if_enabled
    from .sync import sync
    from .x_api import XApiError
    out = {"new": 0, "credits_depleted": False, "accounts": []}
    if not manual_options(root)["x_api_ready"]:
        return {**out, "error": "X 接口还没设置好，这次只能用浏览器"}
    for acct in manual_accounts(root):
        one = {"handle": acct.get("handle"), "new": 0}
        out["accounts"].append(one)
        if out["credits_depleted"]:              # one X app, one balance
            one["credits_depleted"] = True
            continue
        try:
            r = sync(root=root, account=None if acct.get("role") == "primary" else (acct.get("id") or acct.get("handle")))
            one["new"] = r.get("new", 0)
            if r.get("bookmarks_blocked"):
                one["credits_depleted"] = out["credits_depleted"] = True
        except XApiError as e:
            if e.status == 402:
                one["credits_depleted"] = out["credits_depleted"] = True
            else:
                one["error"] = str(e)[:200]
        except (Exception, SystemExit) as e:
            one["error"] = str(e)[:200]
        out["new"] += one["new"]
    if out["credits_depleted"]:
        write_json(credits_path(root), {"at": _now().isoformat(), "bookmarks_blocked": True})
        out["browser_for"] = [a["handle"] for a in out["accounts"] if a.get("credits_depleted")]
    elif not any(a.get("error") for a in out["accounts"]):
        credits_path(root).unlink(missing_ok=True)
    out["backup"] = backup_if_enabled(root, f"manual sync new={out['new']}")
    if out["backup"] and out["backup"].get("committed") and not out["backup"].get("pushed") and _origin(root):
        p = _pull(root)          # the cloud pushed in the meantime: take that in, then push ours on top
        out["backup"]["pushed"] = bool(p["ok"] and p.get("pushed_local"))
    return out


# ---------- the 管家's memory ----------

def butler_memory(root: Path) -> dict:
    """What the 管家 reads first every time /xbrain is called. `mode` decides the opening:
    first_time -> full import from the start; resume_setup -> continue onboarding (full import already done,
    never redo it); returning -> report recent syncs first, then ask what to do today."""
    from . import cli
    init = (meta_dir(root) / "config.json").exists()
    out = {"vault": str(root), "initialized": init}
    if not init:
        out.update({"mode": "first_time", "full_sync_done": False, "onboarding_step": "init"})
        return out
    cfg = load_config(root)
    done = cli.full_sync_done(root)
    step = cli.next_onboarding_step(root, init)
    mode = "first_time" if not done else ("returning" if step == "done" else "resume_setup")
    c = cfg.get("cloud") or {}
    runs = load_runs(root)
    seen = load_seen()
    unreported = [r for r in runs if r.get("id") not in seen["reported"]]
    out.update({
        "mode": mode,
        "full_sync_done": done,
        "bookmarks": len(load_state(root)["known"]),
        "onboarding_step": step,
        "cloud": {"enabled": bool(c.get("enabled")), "time": c.get("time"), "weekly": bool(c.get("weekly")),
                  "repo": c.get("repo") or _origin(root)},
        "recent_runs": [{"id": r["id"], "summary": summary_line(root, r)} for r in runs[-3:]],
        "unreported_runs": [{"id": r["id"], "report": report(root, r)} for r in unreported[-7:]],
        "credits_depleted": credits_out(root),
    })
    from . import accounts as A
    accs = A.summary(root)
    out["accounts"] = accs
    setup = [a for a in accs if a.get("role") != "primary" and a.get("status") == "pending"]
    if setup:
        out["account_setup"] = setup[0]
    others = [v for v in A.known_vaults() if Path(v["path"]).resolve() != Path(root).resolve()]
    if others:
        out["other_vaults"] = others
    weekly = sorted((layer("outputs", root) / "03_周刊").glob("*.html")) if (layer("outputs", root) / "03_周刊").exists() else []
    if weekly:
        out["latest_weekly"] = weekly[-1].relative_to(root).as_posix()
    rules = []
    if done:
        rules.append("已做过全量同步：不要再做全量同步，也不要建议做。用户要写稿、查收藏、出周刊，直接做。")
    if mode == "returning":
        rules.append("开场先讲 unreported_runs 里最近几次同步的情况（没有就用 recent_runs 一句话带过），再问今天想做什么。")
        if not c.get("enabled") and (cfg.get("onboarding") or {}).get("cloud") != "off":     # "off" = already said no
            rules.append("云端定时同步还没设置：讲完同步情况后，用一句话问一次要不要设置（走第 6 步），用户说不要就记下，不再追问。")
    if len(accs) > 1 or setup:
        main = accs[0].get("handle")
        rules.append(f"这个库连了 {len(accs)} 个 X 账号，主账号是 @{main}。全量同步只针对还在设置中的新账号、只拉那一个账号，"
                     "主账号绝不重做全量。")
    if setup:
        a = setup[0]
        rules.append(f"@{a['handle']} 还没设置完（下一步：{a['next_step_label']}）。讲完同步情况后，"
                     "按「连接另一个 X 账号」从这一步接着做，不要从头问。")
    out["rules"] = rules
    return out


def mark_reported(ids):
    s = load_seen()
    s["reported"] += [i for i in ids if i not in s["reported"]]
    save_seen(s)


def _origin(root: Path) -> str | None:
    try:
        r = subprocess.run(["git", "remote", "get-url", "origin"], cwd=root, capture_output=True, text=True)
        return r.stdout.strip() or None
    except OSError:
        return None


# ---------- schedule ----------

def cron_for(root: Path, hhmm: str) -> dict:
    """Cloud schedules are cron in UTC. The user's local time, converted at today's offset."""
    from zoneinfo import ZoneInfo
    h, m = (int(x) for x in hhmm.split(":"))
    tz = ZoneInfo(load_config(root).get("timezone") or "UTC")
    today = _now().astimezone(tz).date()
    local = dt.datetime(today.year, today.month, today.day, h, m, tzinfo=tz)
    u = local.astimezone(dt.timezone.utc)
    return {"cron": f"{u.minute} {u.hour} * * *", "local": hhmm, "utc": u.strftime("%H:%M"),
            "timezone": str(tz), "note": "夏令时切换后 UTC 时间会差一小时，管家每次见面会检查并更新"}


def set_schedule(root: Path, hhmm: str | None, weekly: bool | None = None, trigger_id: str | None = None,
                 enabled: bool | None = None, account: str | None = None) -> dict:
    if account:
        return _set_account_schedule(root, account, hhmm, trigger_id, enabled)
    cfg = load_config(root)
    c = cfg.setdefault("cloud", {})
    if hhmm:
        dt.time.fromisoformat(hhmm)            # raises on a bad time
        c["time"] = hhmm
        c.update(cron_for(root, hhmm))
    if weekly is not None:
        c["weekly"] = weekly
        if weekly and not c.get("weekly_since"):
            c["weekly_since"] = _local(root).date().isoformat()
    if trigger_id is not None:
        c["trigger_id"] = trigger_id
    if enabled is not None:
        c["enabled"] = enabled
    c["repo"] = c.get("repo") or _origin(root)
    save_config(cfg, root)
    return c


def _set_account_schedule(root, account, hhmm, trigger_id, enabled):
    """An extra account with a sync time of its own: a second cloud task that runs `cloud-run --account <handle>`."""
    from . import accounts as A
    acct = A.resolve(root, account)
    if acct.get("role") == "primary":
        raise SystemExit("主账号的时间直接用 cloud-schedule --time，不加 --account")
    c = dict(acct.get("cloud") or {})
    if hhmm:
        dt.time.fromisoformat(hhmm)
        c["time"] = hhmm
        c.update(cron_for(root, hhmm))
    if trigger_id is not None:
        c["trigger_id"] = trigger_id
    if enabled is not None:
        c["enabled"] = enabled
    sched = "own" if c.get("enabled", True) else "off"
    acct = A.update(root, acct, cloud=c, schedule=sched)
    A.finish_if_done(root, acct)
    return dict(c, account=acct.get("handle"), schedule=sched)


def accounts_to_sync(root: Path, account: str | None = None) -> list:
    """The accounts one nightly task syncs. The main task: the main account and every account that syncs with it.
    A task made for one account (`--account`): only that one."""
    from . import accounts as A
    if account:
        return [A.resolve(root, account)]
    return [a for a in A.all_accounts(root) if a.get("role") == "primary"
            or (a.get("merge") == "merge" and a.get("status") in ("active", "pending") and a.get("schedule") == "with_main")]


def cloud_prompt(root: Path, account: str | None = None) -> str:
    """The prompt of the cloud scheduled task (also shown to the user when it is created).
    account: a task of its own for one extra account (it syncs only that account and makes no weekly issue)."""
    from . import accounts as A
    tpl = (PLUGIN_ROOT / "templates" / "cloud" / "daily-prompt.md").read_text(encoding="utf-8")
    if account:
        acct = A.resolve(root, account)
        run = f"cloud-run --account {acct.get('handle')}"
        scope = (f"这个任务只同步 X 账号 @{acct.get('handle')}（它有自己的同步时间）。主账号和周刊由另一个定时任务做，"
                 "这里不做周刊。")
    else:
        run = "cloud-run"
        names = [f"@{a.get('handle')}" for a in accounts_to_sync(root) if a.get("handle")]
        scope = ("这个任务同步这些 X 账号：" + "、".join(names) + "。同一条推文被几个账号收藏，只存一份。") if len(names) > 1 else ""
    return (tpl.replace("{{CLI}}", "python3 Cyberbrain/scripts/xbrain_cli.py")
               .replace("{{RUN}}", run).replace("{{SCOPE}}\n\n", scope + "\n\n" if scope else ""))


# ---------- cloud side ----------

def weekly_due(root: Path, now=None) -> tuple:
    from .autosync import weekly_window
    c = load_config(root).get("cloud") or {}
    if not c.get("weekly"):
        return False, None
    now = now or _local(root)
    sat, fri, issue = weekly_window(now)
    if c.get("weekly_since") and fri.isoformat() < c["weekly_since"]:
        return False, None
    d = layer("outputs", root) / "03_周刊"
    if d.exists() and any(p.name.startswith(issue) for p in d.iterdir()):
        return False, None
    return True, {"issue": issue, "from": sat.isoformat(), "to": fri.isoformat()}


def _git(root, *args, check=False):
    return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=check)


def _commit_push(root: Path, msg: str) -> bool:
    from .backup import run
    r = run(root, msg)
    return bool(r.get("pushed") or not r.get("committed"))


def cloud_run(root: Path, account: str | None = None) -> dict:
    """Step one of the nightly task: everything that needs no judgment. Never raises; the record says what happened.
    Syncs every account this task is for (accounts_to_sync); one account failing never stops the others."""
    from . import brain, normalize, site, videos
    from .sync import refetch_media, sync
    from .x_api import XApiError
    from .autosync import credits_path
    rec = {"id": _now().strftime("%Y%m%dT%H%M%SZ-") + os.urandom(3).hex(),   # unique even for two runs in one second
           "started_at": _now().isoformat(), "where": "cloud", "status": "running"}
    rec["start_commit"] = _git(root, "rev-parse", "HEAD").stdout.strip()
    save_run(root, rec)
    if account:
        rec["only_account"] = account
    try:
        cfg = load_config(root)
        from . import accounts as A
        todo = accounts_to_sync(root, account)
        rec["new"], per = 0, []
        for acct in todo:
            one = {"handle": acct.get("handle") or "主账号"}
            per.append(one)
            if rec.get("credits_depleted"):          # the X credits are shared by every account of the same X app
                one["credits_depleted"] = True
                continue
            try:
                r = sync(root=root, account=None if acct.get("role") == "primary" else (acct.get("id") or acct.get("handle")))
                one["new"], one["already_in_vault"] = r.get("new", 0), r.get("already_in_vault", 0)
                rec["new"] += one["new"]
                if r.get("credits_depleted"):
                    rec["credits_depleted"] = one["credits_depleted"] = True
                    rec["bookmarks_blocked"] = rec.get("bookmarks_blocked") or bool(r.get("bookmarks_blocked"))
            except XApiError as e:
                if e.status != 402:
                    if len(todo) == 1:
                        raise
                    one["error"] = str(e)[:200]
                    continue
                rec["credits_depleted"] = one["credits_depleted"] = True
            except SystemExit as e:
                if len(todo) == 1:
                    raise
                one["error"] = f"{e.code}"[:200]
        if len(todo) > 1 or account:
            rec["accounts"] = per
        errs = [f"@{p['handle']}：{p['error']}" for p in per if p.get("error")]
        if errs and len(errs) == len(per):
            rec["error"] = "；".join(errs)[:300]
        elif errs:
            rec["account_errors"] = errs
        if rec.get("credits_depleted"):
            write_json(credits_path(root), {"at": _now().isoformat(), "bookmarks_blocked": rec.get("bookmarks_blocked") or not rec["new"]})
        else:
            credits_path(root).unlink(missing_ok=True)
        refetch_media(root)
        rec["videos"] = videos.push(root)
        items = normalize.all_items(root, cfg.get("since"))
        brain.write_source_notes(items, root)
        brain.write_topic_pages(items, root)
        site.build_site(items, root)
        rec["pending"] = sum(1 for it in items if not brain.get_judgment(it["id"], root))
        due, w = weekly_due(root) if not account else (False, None)
        if due:
            rec["weekly_issue"] = w["issue"]
            rec["weekly_range"] = w
        brain.append_log("cloud-run", f"new={rec.get('new', 0)} pending={rec['pending']}"
                         + (" credits_depleted" if rec.get("credits_depleted") else ""), root)
    except SystemExit as e:
        rec["error"] = f"{e.code}"
    except Exception as e:
        rec["error"] = str(e)[:300]
    rec["status"] = "synced"
    save_run(root, rec)
    rec["pushed"] = _commit_push(root, f"cloud sync {rec['id']} new={rec.get('new', 0)}")
    save_run(root, rec)
    return rec


def next_steps(rec: dict) -> str:
    """What the cloud Claude does after `cloud-run`, printed for it to follow."""
    cli = f"python3 {CLI}"
    steps = []
    if rec.get("pending"):
        steps.append(f"评分：有 {rec['pending']} 条没评分。按 xbrain-score 技能评（`{cli} pending --show --limit 10` 读原文，"
                     f"`{cli} judge --file /tmp/xbrain-<随机>.json` 写入），超过 30 条时并行派 xbrain-scorer 子 agent，每批 25 条，"
                     "同时最多 4 个。B 级以上、未过时的按 xbrain-ingest 技能局部沉淀进 wiki，不碰「## 我的笔记」。")
    if rec.get("weekly_issue"):
        w = rec["weekly_range"]
        steps.append(f"周刊：今天是周五，按 xbrain-weekly 技能做 {w['issue']}：`{cli} weekly-data --from {w['from']} --to {w['to']} --top 12`，"
                     f"规格写到 03_Output/03_周刊/{w['issue']}.json，再 `{cli} weekly-render 03_Output/03_周刊/{w['issue']}.json`。")
    steps.append(f"收尾：`{cli} cloud-finish --run {rec['id']}`。它重建、自检、写同步日志、推到 GitHub。")
    return "\n".join(f"{i}. {s}" for i, s in enumerate(steps, 1))


def wiki_changed(root: Path, rec: dict) -> list:
    """Wiki pages whose content changed in this run. By git, not file times: a fresh cloud checkout and the
    rebuild touch every file without changing it."""
    wiki = LAYERS["wiki"]
    base = rec.get("start_commit")
    if base and _git(root, "cat-file", "-e", base).returncode == 0:
        out = _git(root, "-c", "core.quotepath=off", "diff", "--name-only", base, "--", wiki).stdout.splitlines()
        out += _git(root, "-c", "core.quotepath=off", "ls-files", "--others", "--exclude-standard", "--", wiki).stdout.splitlines()
        return sorted({Path(p).stem for p in out if p.endswith(".md")})
    start_ts = dt.datetime.fromisoformat(rec["started_at"]).timestamp()
    return sorted(p.stem for p in (root / wiki).rglob("*.md") if p.stat().st_mtime >= start_ts)


def cloud_finish(root: Path, run_id: str | None = None) -> dict:
    from . import brain, check, normalize, site
    runs = load_runs(root)
    rec = next((r for r in runs if r["id"] == run_id), runs[-1] if runs else None)
    if rec is None:
        raise SystemExit("没有找到这次同步的记录，先运行 cloud-run")
    cfg = load_config(root)
    items = normalize.all_items(root, cfg.get("since"))
    brain.write_source_notes(items, root)
    brain.write_topic_pages(items, root)
    site.build_site(items, root)
    state = load_state(root)
    new_ids = [i for i, k in state["known"].items() if k.get("first_seen", "") >= rec["started_at"]]
    js = [j for j in (brain.get_judgment(i, root) for i in new_ids) if j]
    rec["grades"] = {g: sum(1 for j in js if j["grade"] == g) for g in "SABC"}
    rec["top"] = [{"title": j["title"], "grade": j["grade"], "total": j["total"]}
                  for j in sorted(js, key=lambda j: -j["total"])[:3] if j["grade"] in "SA"]
    rec["pending"] = sum(1 for it in items if not brain.get_judgment(it["id"], root))
    rec["wiki_touched"] = wiki_changed(root, rec)
    if rec.get("weekly_issue"):
        f = layer("outputs", root) / "03_周刊" / f"{rec['weekly_issue']}.html"
        if f.exists():
            rec["weekly_file"] = f.relative_to(root).as_posix()
        else:
            rec["weekly_error"] = "周刊文件没有生成"
    c = check.run(root)
    rec["check"] = {"ok": c["ok"], "errors": [e["detail"] for e in c["errors"]][:5]}
    rec["finished_at"] = _now().isoformat()
    rec["status"] = "done"
    rec["pushed"] = True               # what the log says if the push below works; corrected right after if not
    save_run(root, rec)
    append_sync_log(root, rec)
    pushed = _commit_push(root, f"cloud finish {rec['id']}")
    if not pushed:
        rec["pushed"] = False
        save_run(root, rec)
    brain.append_log("cloud-finish", summary_line(root, rec), root)
    return rec


# ---------- Mac side ----------

def heal_missing_media(root: Path) -> int:
    """A bundle can list a video that is neither on this disk nor in the release list (the cloud downloaded it but
    could not upload it). Clear such entries so `refetch_media` downloads them again from X."""
    from . import videos
    from .sync import raw_dir
    man = videos.load_manifest(root)
    n = 0
    for p in (raw_dir(root) / "posts").glob("*.json"):
        if "." in p.stem:
            continue
        b = read_json(p, {}) or {}
        lm = b.get("local_media") or []
        keep = [m for m in lm if (root / m).exists() or m in man]
        if len(keep) != len(lm):
            b["local_media"] = keep
            write_json(p, b)
            n += 1
    return n


def _pull(root: Path) -> dict:
    """Keep the user's own edits: commit them, then replay them on top of what the cloud pushed."""
    from .backup import run
    before = _git(root, "rev-parse", "HEAD").stdout.strip()
    run_local = run(root, f"mac edits {dt.datetime.now():%Y-%m-%d %H:%M}") if _git(root, "status", "--porcelain").stdout.strip() else {}
    r = _git(root, "pull", "--rebase", "-X", "theirs", "origin", "main")   # in a rebase "theirs" = the local edits
    if r.returncode != 0:
        _git(root, "rebase", "--abort")
        return {"ok": False, "error": (r.stderr or r.stdout)[-300:], "changed": False, "local": run_local}
    after = _git(root, "rev-parse", "HEAD").stdout.strip()
    pushed = None
    if _git(root, "rev-list", "--count", "origin/main..HEAD").stdout.strip() not in ("", "0"):
        pushed = _git(root, "push", "-q", "origin", "HEAD:main").returncode == 0      # the user's edits reach GitHub too
    return {"ok": True, "changed": before != after, "local": run_local, "pushed_local": pushed}


def notify(title: str, text: str):
    if sys.platform != "darwin":
        return False
    esc = lambda s: s.replace("\\", "\\\\").replace('"', '\\"')
    subprocess.run(["osascript", "-e", f'display notification "{esc(text)}" with title "{esc(title)}"'],
                   capture_output=True, timeout=20)
    return True


def _take_lock(lock: Path) -> bool:
    if lock.exists():
        try:
            os.kill(int(lock.read_text().split()[0]), 0)
            return False                       # held by a live process
        except (ValueError, ProcessLookupError, IndexError):
            pass                               # stale
        except PermissionError:
            return False
    lock.write_text(str(os.getpid()))
    return True


def mac_pull(root: Path, with_videos: bool = True) -> dict:
    """Run by the LaunchAgent at login and every few hours, and by the 管家 each time /xbrain is called.
    Text, scores and the site come first and fast; videos (can take hours) run after, under their own lock,
    so a long upload never keeps the newest notes and scores from reaching the Mac."""
    from . import brain, normalize, site, videos
    from .backup import run as commit_push
    from .sync import refetch_media
    meta = meta_dir(root)
    if not (root / ".git").exists() or not _origin(root):
        return {"skipped": "库还没有连到 GitHub"}
    out = {}
    lock = meta / "mac_pull.lock"
    if not _take_lock(lock):
        out["busy"] = True
    else:
        try:
            out["pull"] = _pull(root)
            if out["pull"].get("changed") or not (layer("outputs", root) / "site" / "index.html").exists():
                cfg = load_config(root)
                site.build_site(normalize.all_items(root, cfg.get("since")), root)
                out["site_rebuilt"] = True
            seen = load_seen()
            new = [r for r in load_runs(root) if r.get("status") == "done" and r["id"] not in seen["notified"]]
            if new:
                last = new[-1]
                text = summary_line(root, last) + (f"（另有 {len(new) - 1} 次同步，详情见同步日志）" if len(new) > 1 else "")
                notify("赛博大脑-X收藏管家", text)
                seen["notified"] += [r["id"] for r in new]
                save_seen(seen)
                out["notified"] = text
        finally:
            lock.unlink(missing_ok=True)
    vlock = meta / "videos.lock"
    if with_videos and _take_lock(vlock):
        try:
            out["videos_down"] = videos.pull(root)
            healed = heal_missing_media(root)
            if healed:
                refetch_media(root)
            out["videos_up"] = videos.push(root)
            if out["videos_down"]["downloaded"] or healed:
                cfg = load_config(root)
                site.build_site(normalize.all_items(root, cfg.get("since")), root)
            if out["videos_up"]["uploaded"] or healed:
                commit_push(root, "mac: videos")
        finally:
            vlock.unlink(missing_ok=True)
    elif with_videos:
        out["videos"] = "另一个视频任务正在跑"
    brain.append_log("mac-pull", json.dumps({k: v for k, v in out.items() if k != "pull"}, ensure_ascii=False)[:300], root)
    return out


def launch_label(root: Path | None = None) -> str:
    """One pull task per vault. The main vault keeps the old name; a vault split off for another X account
    gets its own, so setting it up never replaces the main one."""
    from . import accounts as A
    if root is None:
        return LAUNCH_LABEL
    p = A.primary(root)
    if p.get("split_from"):
        return f"{LAUNCH_LABEL}.{A.slug(p.get('handle')) or Path(root).name}"
    return LAUNCH_LABEL


def launch_agent_path(root: Path | None = None) -> Path:
    return Path.home() / "Library" / "LaunchAgents" / f"{launch_label(root)}.plist"


def launch_agent_plist(root: Path, python: str = sys.executable, hours: int = DEFAULT_PULL_HOURS) -> str:
    log = meta_dir(root) / "mac_pull.log"
    path = os.pathsep.join(["/opt/homebrew/bin", "/usr/local/bin", "/usr/bin", "/bin", str(Path.home() / ".local/bin")])
    interval = f"  <key>StartInterval</key><integer>{int(hours) * 3600}</integer>\n" if hours else ""
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>{launch_label(root)}</string>
  <key>ProgramArguments</key>
  <array><string>{python}</string><string>{CLI}</string><string>mac-pull</string></array>
  <key>EnvironmentVariables</key>
  <dict><key>XBRAIN_VAULT</key><string>{root}</string><key>PATH</key><string>{path}</string></dict>
  <key>RunAtLoad</key><true/>
{interval}  <key>StandardOutPath</key><string>{log}</string>
  <key>StandardErrorPath</key><string>{log}</string>
</dict>
</plist>
"""


def mac_setup(root: Path, install: bool = True, hours: int | None = None) -> dict:
    """Install the LaunchAgent and switch off the old in-conversation autosync (the cloud does it now).
    `hours`: pull at login, then every N hours while the Mac is on (0 = only at login). The user picks it;
    kept in the vault config (mac.pull_hours) so a re-install keeps the choice."""
    cfg = load_config(root)
    if hours is None:
        hours = (cfg.get("mac") or {}).get("pull_hours", DEFAULT_PULL_HOURS)
    if hours not in PULL_CHOICES:
        raise SystemExit(f"拉取间隔只能是 {PULL_CHOICES} 小时之一（0 = 只在开机时）")
    cfg.setdefault("mac", {})["pull_hours"] = hours
    save_config(cfg, root)
    from . import autosync
    s = autosync.load_settings()
    s["enabled"], s["weekly"] = False, False
    from . import accounts as A
    if not A.primary(root).get("split_from") or not s.get("vault"):
        s["vault"] = str(root)          # the machine's default vault stays the main one
    autosync.save_settings(s)
    p = launch_agent_path(root)
    out = {"plist": str(p), "old_autosync": "off", "pull_hours": hours,
           "pull": "只在开机时" if not hours else f"开机时一次，之后 Mac 开着每 {hours} 小时一次"}
    if install:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(launch_agent_plist(root, hours=hours), encoding="utf-8")
        uid = os.getuid()
        subprocess.run(["launchctl", "bootout", f"gui/{uid}", str(p)], capture_output=True)
        r = subprocess.run(["launchctl", "bootstrap", f"gui/{uid}", str(p)], capture_output=True, text=True)
        out["loaded"] = r.returncode == 0
        if r.returncode:
            out["error"] = r.stderr.strip()[:200]
    return out
