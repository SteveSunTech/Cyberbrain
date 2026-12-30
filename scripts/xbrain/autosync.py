"""Sync when the user opens a conversation.

A plugin SessionStart hook calls `xbrain autosync-run` at the start of every
Claude Code session. It only decides and returns at once. By default
(score_in="session") nothing runs in the background: when a sync is due, or
bookmarks wait to be scored, or the Friday digest is due, the hook hands that
work to the conversation, and the 管家 does it there in front of the user:
`xbrain autosync-now` (sync, notes, site, check, backup, report), then scoring
with the xbrain-score skill and xbrain-scorer subagents, then
`xbrain autoscore-finish`.

score_in="background" keeps the old optional path: a detached worker syncs and
a headless `claude -p` scores, which needs the terminal `claude` signed in.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import subprocess
import sys
from pathlib import Path

from .config import meta_dir, read_json, token_path, write_json

LOCK_STALE_H = 4
PROCESS_TIMEOUT_S = 3 * 3600
PLUGIN_ROOT = Path(__file__).resolve().parents[2]
CLI = PLUGIN_ROOT / "scripts" / "xbrain_cli.py"


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except Exception:
        return True


def write_lock(root: Path, pid: int | None = None):
    (meta_dir(root) / "autosync.lock").write_text(f"{_now().isoformat()} {pid or os.getpid()}")


def lock_held(root: Path) -> bool:
    """A sync is running: lock younger than LOCK_STALE_H and, when it names a process, that process is alive
    (a conversation closed mid-sync must not block syncing for hours)."""
    lock = meta_dir(root) / "autosync.lock"
    try:
        parts = lock.read_text().split()
    except FileNotFoundError:
        return False
    if not parts or _age_h(parts[0]) >= LOCK_STALE_H:
        return False
    return _pid_alive(int(parts[1])) if len(parts) > 1 and parts[1].isdigit() else True


def settings_path() -> Path:
    return token_path().parent / "autosync.json"


def load_settings() -> dict:
    s = read_json(settings_path(), {}) or {}
    s.setdefault("enabled", False)
    s.setdefault("min_hours", 6)
    s.setdefault("auto_process", True)
    s.setdefault("weekly", False)        # Friday digest (Sat..Fri), generated on the first Claude start from Fri 18:00
    s.setdefault("score_in", "session")  # "session": score in the next conversation; "background": headless claude -p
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


def onboarding_prompt(s: dict) -> str:
    """First sessions after install: tell Claude to greet as 赛博大脑-X收藏管家 and walk the user through setup.
    Cheap on purpose (reads one json); stops once onboarding reaches the autosync answer or the user snoozes it."""
    from .config import vault_root
    if s.get("onboarding_snooze"):
        return ""
    root = vault_root()
    cfg = read_json(meta_dir(root) / "config.json", None) if (root / ".xbrain").is_dir() else None
    ob = (cfg or {}).get("onboarding") or {}
    if ob.get("autosync") in ("on", "off") and ob.get("content") in ("done", "skip"):
        return ""
    where = "还没开始" if not cfg else "做到一半"
    return (f"Cyberbrain 插件已安装，首次引导{where}。用户这次开口后，先用 cyberbrain:xbrain 技能，以 赛博大脑-X收藏管家 身份主动开场，"
            "按技能里的「首次引导」一步步带用户走（中途断过就从断点接着走，并说明从哪继续）。"
            "如果用户这次明显是来做别的事，先帮他把那件事做完，最后用一句话提一下引导还没做完、随时可以开始。")


def _spawn_worker(root: Path, cli_path: str, args):
    meta = meta_dir(root)
    write_lock(root)
    log = open(meta / "autosync.log", "a", encoding="utf-8")
    extra = [str(Path(d).expanduser()) for d in ("~/.local/bin", "/opt/homebrew/bin", "/usr/local/bin")]
    env = dict(os.environ, XBRAIN_VAULT=str(root),
               PATH=os.pathsep.join([os.environ.get("PATH", "")] + extra))
    proc = subprocess.Popen([sys.executable, cli_path, "autosync-worker", *args], stdout=log, stderr=log,
                            stdin=subprocess.DEVNULL, env=env, start_new_session=True, cwd=str(root))
    if getattr(proc, "pid", None):
        write_lock(root, proc.pid)


def report_instruction(rec: dict) -> str:
    return ("Cyberbrain 后台任务刚跑完。请以赛博大脑-X收藏管家的口吻，把下面这份运行报告完整、分条地告诉用户"
            "（不要只说一句），让他知道后台都做了什么；有问题的地方给出修法。报告里有学习站链接的话，原样给出，让用户点开就能看。最后加一句："
            "想关掉自动同步就说「取消自动同步」，不想要周刊就说「取消周刊」。\n\n" + rec.get("report", ""))


SCORE_CLAIM_H = 0.5    # another conversation touched the queue less than this long ago: leave it to that one
                       # (renewed by every `xbrain pending`, so an active scorer keeps it; an abandoned one frees it fast)


def pending_count(root: Path) -> int:
    """Unscored bookmarks in scope. Cheap when nothing waits (file-exists checks only);
    parses the items only when some id has no judgment, to respect the `since` scope."""
    from . import brain, normalize
    from .config import load_config, load_state
    ids = set(load_state(root)["order"]) | {i for i in normalize.existing_ids(root) if "." not in i}
    todo = [i for i in ids if not brain.judgment_path(i, root).exists()]
    since = load_config(root).get("since") if todo else None
    n = 0
    for pid in todo:                       # normalize only the unscored ones (the hook has 15 seconds)
        it = normalize.normalize(pid, root, 0)
        if it and not (since and it["created_at"] and it["created_at"][:10] < since):
            n += 1
    return n


def claim_path(root: Path, task: str = "scoring") -> Path:
    return meta_dir(root) / f"session_{task}.json"


def claim_task(root: Path, task: str = "scoring", **info) -> bool:
    """Mark that this conversation takes the task, so a second window doesn't do the same work."""
    c = read_json(claim_path(root, task), {}) or {}
    if c.get("claimed_at") and _age_h(c["claimed_at"]) < SCORE_CLAIM_H:
        return False
    write_json(claim_path(root, task), {"claimed_at": _now().isoformat(), **info})
    return True


def touch_claim(root: Path, task: str = "scoring"):
    p = claim_path(root, task)
    c = read_json(p, None)
    if c is not None:
        c["claimed_at"] = _now().isoformat()
        write_json(p, c)


def finish_instruction() -> str:
    return (f"上次对话评完了待评分的收藏，但还没收尾。等用户的事做完后运行 `python3 {CLI} autoscore-finish`"
            "（重建笔记和学习站、自检、备份），再用一句话告诉用户学习站已更新，链接原样给出。")


def release_scoring(root: Path):
    claim_path(root).unlink(missing_ok=True)


def weekly_instruction(root: Path) -> str:
    sat, fri, issue = weekly_window(_local_now(root))
    cli = f"python3 {CLI}"
    return (f"本周周刊 {issue}（{sat.isoformat()} 周六 至 {fri.isoformat()} 周五）该出了，就在这次对话里做。"
            "等用户的事和评分都做完后，用 cyberbrain:xbrain-weekly 技能出这一期："
            f"`{cli} weekly-data --from {sat.isoformat()} --to {fri.isoformat()} --top 12`，"
            f"规格写到 03_Output/03_周刊/{issue}.json，再 `{cli} weekly-render 03_Output/03_周刊/{issue}.json`。"
            "做好后告诉用户文件在哪。用户说这期不要了，就告诉他说「取消周刊」可以关掉。")


def credits_path(root: Path) -> Path:
    return meta_dir(root) / "x_credits.json"


def note_free_fill(root: Path, bookmarks=False, thread_ids=()):
    """After a browser capture: drop what it filled from the credits-depleted to-do; clear it when nothing is left."""
    from .sync import threads_missing_path
    tp = threads_missing_path(root)
    left = [i for i in (read_json(tp, []) or []) if i not in set(thread_ids)]
    write_json(tp, left) if left else tp.unlink(missing_ok=True)
    c = read_json(credits_path(root), None)
    if c is None:
        return
    if bookmarks:
        c["bookmarks_blocked"] = False
    if not left and not c.get("bookmarks_blocked"):
        credits_path(root).unlink(missing_ok=True)
        claim_path(root, "free_sync").unlink(missing_ok=True)
    else:
        write_json(credits_path(root), c)


def free_sync_instruction(root: Path) -> str:
    from .sync import threads_missing_path
    cli = f"python3 {CLI}"
    c = read_json(credits_path(root), {}) or {}
    missed = len(read_json(threads_missing_path(root), []) or [])
    what = []
    if c.get("bookmarks_blocked"):
        what.append("新收藏没拉下来")
    if missed:
        what.append(f"{missed} 条收藏的推文串没抓全")
    return ("X 接口额度用完了（402 credits depleted），" + ("、".join(what) or "后台同步受影响") + "。"
            "等用户的事和评分都做完后，用一两句话告诉用户，并给两个办法：去 developer.x.com 充值；或者免费用浏览器补"
            "（要开着登录了 X 的 Chrome，几分钟到十几分钟）。用户选免费补再动手，不要自己开始：\n"
            + ("- 新收藏：按 xbrain 技能第 2 步，在 x.com/i/bookmarks 注入 capture_bookmarks.js，"
               f"`window.__cyberbrain.save()` 后 `{cli} import-capture`。导入按 id 去重，已有的不会重复。\n" if c.get("bookmarks_blocked") else "")
            + (f"- 推文串：`{cli} thread-candidates` 拿到 [id, 用户名] 列表，在任一 x.com 标签里注入 capture_threads.js，"
               f"`window.__cbThreads.run(<列表>)`，跑完 `window.__cbThreads.save()`，再 `{cli} import-threads`。\n" if missed else "")
            + f"补完后有新的待评分收藏就照常评分，最后 `{cli} autoscore-finish`。"
            "用户想以后都不用接口抓推文串，就 `" + cli + " config-set x.fetch_threads false`。")


def in_session(s: dict) -> bool:
    """Default: everything runs in the user's conversation, nothing in the background."""
    return s.get("score_in", "session") != "background"


def sync_instruction() -> str:
    cli = f"python3 {CLI}"
    return ("Cyberbrain 到了自动同步的时间（距上次满 6 小时）。全部在这次对话里做，不起后台进程。用户这次开口后：\n"
            "1. 以赛博大脑-X收藏管家的口吻先说一句：我先同步一下你的 X 收藏，几分钟就好。"
            "如果用户是来做别的事，先把他的事做完，再同步；中途用户说话，先回应他。用户说「先别同步」就跳过这次。\n"
            f"2. 用 Bash 运行 `{cli} autosync-now`（timeout 设 600000）。它拉新收藏和图片、重建笔记和学习站、自检、备份，"
            "最后打出一份报告。它说「刚同步过」或「另一个窗口正在同步」就跳过第 3、5 步。\n"
            "3. 把报告分条告诉用户（新增几条、哪里出了问题怎么修、学习站链接原样给出）。\n"
            f"4. 输出里 videos_pending 大于 0：用 Bash 的后台运行方式跑 `{cli} media` 下视频，不等它，跑完告诉用户一声。\n"
            f"5. 报告里还有没评分的收藏，就接着在这次对话里评：用 cyberbrain:xbrain-score 技能，`{cli} pending --show --limit 10` 读原文，"
            f"`{cli} judge --file /tmp/xbrain-<随机>.json` 写入，一批 10 条；超过 30 条时并行派 cyberbrain:xbrain-scorer 子 agent，每批 25 条，同时最多 4 个。"
            "B 级以上、未过时的按 cyberbrain:xbrain-ingest 局部沉淀进 wiki（不碰「## 我的笔记」）。"
            f"评完运行 `{cli} autoscore-finish`，再用几句话汇报：评了几条、S/A/B/C 各几条、最值得看的 1–3 条、改了哪些 wiki 页。\n"
            "最后加一句：想关掉自动同步就说「取消自动同步」。")


def session_tasks(root: Path, s: dict, synced_here: bool = False) -> str:
    """Work handed to the user's conversation. When this conversation also syncs, scoring is part of that instruction."""
    parts = []
    if synced_here:
        claim_task(root, "scoring", pending="after sync")
    elif wants_session_scoring(s):
        n = pending_count(root)
        if n and claim_task(root, "scoring", pending=n):
            parts.append(scoring_instruction(n))
        elif not n and claim_path(root).exists() and claim_task(root, "scoring", pending=0):
            parts.append(finish_instruction())      # scored everything last time but closed before the rebuild
    if s.get("weekly") and s.get("score_in", "session") != "background" and weekly_due(root, s):
        if claim_task(root, "weekly", issue=weekly_window(_local_now(root))[2]):
            parts.append(weekly_instruction(root))
    if credits_path(root).exists() and claim_task(root, "free_sync"):
        parts.append(free_sync_instruction(root))
    return "\n\n".join(parts)


def scoring_instruction(n: int) -> str:
    cli = f"python3 {CLI}"
    return (f"Cyberbrain 有 {n} 条新收藏还没评分，就在这次对话里评，不用另外登录。用户这次开口后：\n"
            f"1. 以赛博大脑-X收藏管家的口吻先说一句：有 {n} 条新收藏，我现在给它们打分、整理进知识库。"
            "如果用户是来做别的事，先把他的事做完，再开始评分；评分中途用户说话，先回应他。\n"
            f"2. 用 cyberbrain:xbrain-score 技能评分：`{cli} pending --show --limit 10` 读原文，"
            f"`{cli} judge --file /tmp/xbrain-<随机>.json` 写入，一批 10 条，不跳过任何一条。"
            "超过 30 条时，按技能说明并行派 cyberbrain:xbrain-scorer 子 agent，每批 25 条，同时最多 4 个。\n"
            "3. 新评出的 B 级以上、未过时的收藏，按 cyberbrain:xbrain-ingest 技能局部沉淀进 wiki（不碰「## 我的笔记」）。\n"
            f"4. 最后运行 `{cli} autoscore-finish`，它会重建笔记和学习站、自检、备份。\n"
            "5. 用几句话告诉用户：评了几条、S/A/B/C 各几条、最值得看的 1–3 条、改了哪些 wiki 页、学习站链接（原样给出）。\n"
            f"中途关掉也没关系，下次打开 Claude 会从剩下的接着评。用户说「先别评」时运行 `{cli} autoscore-finish --skip`，这次就不评了。")


def run_hook(cli_path: str) -> str:
    """Called by the hook. Never raises, never blocks; returns text for Claude's context."""
    try:
        s = load_settings()
        guide = onboarding_prompt(s)
        if guide:
            return guide
        if not s.get("vault") or not (s["enabled"] or s.get("weekly")):
            return ""
        root = Path(s["vault"]).expanduser()
        meta = meta_dir(root)
        last = read_json(meta / "autosync_last.json", {}) or {}
        msg = ""
        if last.get("finished_at") and not last.get("reported"):
            # the session that started it closed before the run finished: report it now
            msg = report_instruction(last)
            last["reported"] = True
            write_json(meta / "autosync_last.json", last)
        if lock_held(root):
            return msg      # a sync is running; its report (or that conversation) handles scoring
        sync_due = s["enabled"] and _age_h(last.get("started_at", "")) >= s["min_hours"]
        if in_session(s):           # default: the 管家 does it in this conversation, in front of the user
            parts = []
            synced_here = sync_due     # no claim: `autosync-now` locks and re-checks, so a window that never runs it blocks nobody
            if synced_here:
                parts.append(sync_instruction())
            tasks = session_tasks(root, s, synced_here)
            if tasks:
                parts.append(tasks)
            return "\n\n".join(p for p in [msg] + parts if p)
        args = []
        if sync_due:
            args.append("--sync")
        if s.get("weekly") and s.get("score_in", "session") == "background" and weekly_due(root, s):
            args.append("--weekly")
        if args:
            _spawn_worker(root, cli_path, args)
        else:                       # nothing to sync now: hand model work to this conversation
            tasks = session_tasks(root, s)
            if tasks:
                msg = (msg + "\n\n" if msg else "") + tasks
        return msg
    except Exception as e:  # a hook must never break the user's session
        return f"(Cyberbrain 自动同步没能启动：{e})"


def wants_session_scoring(s: dict) -> bool:
    return s.get("auto_process", True) and s.get("score_in", "session") != "background"


def watch(poll_s=10, max_h=3.9):
    """asyncRewake hook: wait for the worker this session started, then wake Claude with the report (exit 2)."""
    import time
    s = load_settings()
    if not s.get("vault") or in_session(s):     # session mode starts no worker: nothing to wait for
        return 0
    meta = meta_dir(Path(s["vault"]).expanduser())
    time.sleep(3)                      # let the sync hook create the lock
    lock = meta / "autosync.lock"
    if not lock.exists():
        return 0
    t0 = time.time()
    while lock.exists() and time.time() - t0 < max_h * 3600:
        time.sleep(poll_s)
    last = read_json(meta / "autosync_last.json", {}) or {}
    if not last.get("finished_at") or last.get("reported"):
        return 0
    last["reported"] = True
    write_json(meta / "autosync_last.json", last)
    out = report_instruction(last)
    tasks = session_tasks(Path(s["vault"]).expanduser(), load_settings())
    if tasks:
        out += "\n\n" + tasks
    print(out, file=sys.stderr)
    return 2


# ---------- weekly ----------

def _local_now(root: Path):
    from zoneinfo import ZoneInfo
    from .config import load_config
    tz = ZoneInfo(load_config(root).get("timezone") or "UTC")
    return dt.datetime.now(tz)


def weekly_window(now):
    """Latest issue that is due: Saturday..Friday, due from Friday 18:00 local."""
    days_since_fri = (now.weekday() - 4) % 7
    fri = (now - dt.timedelta(days=days_since_fri)).date()
    if days_since_fri == 0 and now.hour < 18:
        fri -= dt.timedelta(days=7)
    sat = fri - dt.timedelta(days=6)
    y, w, _ = fri.isocalendar()
    return sat, fri, f"{y}-W{w:02d}"


def weekly_path(root: Path, issue: str) -> Path:
    from .config import layer
    return layer("outputs", root) / "03_周刊" / f"{issue}.html"


def weekly_due(root: Path, settings: dict = None) -> bool:
    """Due when the latest Sat..Fri window ended after weekly was switched on and no issue
    of that number exists yet (any file or folder named like it, so hand-made issues count)."""
    _, fri, issue = weekly_window(_local_now(root))
    since = (settings or load_settings()).get("weekly_since")
    if since and fri.isoformat() < since:
        return False
    d = weekly_path(root, issue).parent
    return not (d.exists() and any(p.name.startswith(issue) for p in d.iterdir()))


def generate_weekly(root: Path) -> dict:
    sat, fri, issue = weekly_window(_local_now(root))
    prompt = (
        "你在后台无人值守运行，没有人可以回答问题，不要提问。\n"
        f"按 {PLUGIN_ROOT}/skills/xbrain-weekly/SKILL.md 做一期周刊，期号 {issue}，"
        f"范围是 {sat.isoformat()}（周六）到 {fri.isoformat()}（周五）进库的收藏："
        f"`python3 {CLI} weekly-data --from {sat.isoformat()} --to {fri.isoformat()} --top 12`。"
        f"规格文件写到 03_Output/03_周刊/{issue}.json，再 `python3 {CLI} weekly-render 03_Output/03_周刊/{issue}.json`。"
        "素材少于 3 条时，仍然出一期短刊，说明本周收藏较少。\n"
        f"命令一律写成 `python3 {CLI} <子命令>`，环境变量 XBRAIN_VAULT 已设置，不要用 export、cd 或 $XB。"
        "不安装任何东西，不联网发布。"
    )
    r = run_headless(root, prompt)
    out = weekly_path(root, issue)
    r.update({"weekly_issue": issue, "weekly_range": f"{sat.isoformat()} 至 {fri.isoformat()}"})
    if out.exists():
        r["weekly_path"] = str(out)
    elif "process_error" not in r:
        r["process_error"] = "周刊没有生成出来，详情见 .xbrain/autoprocess.log"
    if "process_error" in r:
        r["weekly_error"] = r.pop("process_error")
    return r


def find_claude():
    """The hook may run with a minimal PATH (no ~/.local/bin), so also look where installers put claude."""
    import shutil
    hit = shutil.which("claude")
    if hit:
        return hit
    for cand in ["~/.local/bin/claude", "~/.claude/local/claude", "/opt/homebrew/bin/claude", "/usr/local/bin/claude"]:
        p = Path(cand).expanduser()
        if p.is_file() and os.access(p, os.X_OK):
            return str(p)
    return None


def claude_logged_in(claude: str) -> bool | None:
    """`claude auth status` exits 0 when signed in. The terminal CLI signs in separately from the desktop app."""
    try:
        return subprocess.run([claude, "auth", "status"], capture_output=True, timeout=20).returncode == 0
    except Exception:
        return None


NOT_LOGGED_IN = ("终端里的 claude 命令没有登录（它和桌面 app 分开登录）。不用管它：默认在你下次对话时评分。"
                 "想继续用后台评分，就在终端运行一次 `claude auth login`")


def run_headless(root: Path, prompt: str) -> dict:
    """Unattended `claude -p`: only the xbrain CLI and edits inside the vault; anything else is denied, never prompted."""
    claude = find_claude()
    if not claude:
        return {"process_error": "找不到 claude 命令，这部分留到下次对话"}
    if claude_logged_in(claude) is False:
        return {"process_error": NOT_LOGGED_IN}
    vault = str(root.resolve())
    allowed = [f"Bash(python3 {CLI} *)", "Read", "Grep", "Glob",
               f"Read(//{vault.lstrip('/')}/**)", f"Read(//{str(PLUGIN_ROOT).lstrip('/')}/**)",
               f"Edit(//{vault.lstrip('/')}/**)", f"Write(//{vault.lstrip('/')}/**)",
               "Edit(//tmp/xbrain-*)", "Write(//tmp/xbrain-*)"]
    cmd = [claude, "-p", prompt, "--permission-mode", "dontAsk", "--allowedTools", *allowed]
    try:
        r = subprocess.run(cmd, cwd=vault, env=dict(os.environ, XBRAIN_VAULT=vault),
                           capture_output=True, text=True, timeout=PROCESS_TIMEOUT_S)
        with open(meta_dir(root) / "autoprocess.log", "a", encoding="utf-8") as f:
            f.write(f"\n===== {_now().isoformat()}\n{r.stdout[-20000:]}\n{r.stderr[-5000:]}\n")
        if r.returncode == 0:
            return {}
        if "Not logged in" in (r.stdout + r.stderr):
            return {"process_error": NOT_LOGGED_IN}
        return {"process_error": f"claude 退出码 {r.returncode}，详情见 .xbrain/autoprocess.log"}
    except subprocess.TimeoutExpired:
        return {"process_error": "后台处理超过 3 小时，下次继续"}


def process_pending(root: Path) -> dict:
    """Score new bookmarks and file them into the wiki."""
    prompt = (
        "你在后台无人值守运行，没有人可以回答问题，不要提问。\n"
        f"按 {PLUGIN_ROOT}/skills/xbrain-daily/SKILL.md 的第 3–5 步处理待评分收藏：评分（规则见 xbrain-score 技能）、"
        "B 级以上局部沉淀进 wiki（规则见 xbrain-ingest 技能和库根的 AGENTS.md）、最后 build。\n"
        f"命令一律写成 `python3 {CLI} <子命令>`，环境变量 XBRAIN_VAULT 已经设置好，不要用 export、cd 或 $XB。"
        "批量 JSON 写到 /tmp/xbrain-<随机>.json。\n"
        "不碰任何「## 我的笔记」，不删 Dixin 写的句子，不安装任何东西，不联网发布。\n"
        f"完成后执行 `python3 {CLI} log autoprocess \"<一句话：评了几条，S/A/B/C 各几条，改了哪些 wiki 页>\"`。"
    )
    return run_headless(root, prompt)


def _fmt_local(root, iso):
    try:
        return dt.datetime.fromisoformat(iso).astimezone(_local_now(root).tzinfo).strftime("%m-%d %H:%M")
    except Exception:
        return iso or ""


def build_report(root: Path, rec: dict) -> str:
    from . import brain
    from .config import LAYERS, load_state
    lines = [f"【后台任务报告】{_fmt_local(root, rec.get('started_at'))} 开始，{_fmt_local(root, rec.get('finished_at'))} 结束"]
    if rec.get("error"):
        lines.append(f"- 出错停止：{rec['error']}")
    if rec.get("did_sync"):
        state = load_state(root)
        new_ids = [i for i, k in state["known"].items() if k.get("first_seen", "") >= rec["started_at"]]
        js = [j for j in (brain.get_judgment(i, root) for i in new_ids) if j]
        grades = {g: sum(1 for j in js if j["grade"] == g) for g in "SABC"}
        lines.append(f"- 自动同步：新增 {rec.get('new', 0)} 条收藏"
                     + (f"，已评分 {len(js)} 条（S {grades['S']} / A {grades['A']} / B {grades['B']} / C {grades['C']}）" if js else ""))
        for j in sorted(js, key=lambda j: -j["total"])[:3]:
            if j["grade"] in "SA":
                lines.append(f"  · 值得看：「{j['title']}」{j['grade']} {j['total']}")
        if rec.get("pending"):
            lines.append(f"- 还有 {rec['pending']} 条没评分" + (f"：{rec['process_error']}" if rec.get("process_error")
                         else "，接下来就在这次对话里评" if rec.get("score_in_session") else ""))
        if rec.get("credits_depleted"):
            lines.append("- X 接口额度用完了：" + ("新收藏没拉全，" if rec.get("bookmarks_blocked") else "新收藏没拉下来，" if not rec.get("new") else "部分推文串没抓全，")
                         + "可以去 developer.x.com 充值，也可以在对话里让我用浏览器免费补")
        wiki = root / LAYERS["wiki"]
        start_ts = dt.datetime.fromisoformat(rec["started_at"]).timestamp()
        touched = sorted(p.stem for p in wiki.rglob("*.md") if p.stat().st_mtime >= start_ts)
        if touched:
            lines.append(f"- 知识库：更新了 {len(touched)} 个 wiki 页：" + "、".join(touched[:8]) + ("……" if len(touched) > 8 else ""))
        lines.append("- 学习站：已更新" + (f"，点开看：{rec['site_url']}" if rec.get("site_url") else ""))
        c = rec.get("check")
        if c:
            if c["ok"]:
                lines.append("- 自检：全部通过" + (f"（提醒：{c['warnings'][0]}）" if c.get("warnings") else ""))
            else:
                lines.append(f"- 自检：发现 {len(c['errors'])} 个问题：" + "；".join(c["errors"][:3]))
        b = rec.get("backup")
        if b:
            lines.append("- 备份：" + ("已推送到 GitHub" if b.get("pushed") else "已提交到本地，推送失败" if b.get("committed") else "没有新改动" if not b.get("error") else f"出错：{b['error']}"))
    if rec.get("did_weekly"):
        if rec.get("weekly_path"):
            lines.append(f"- 周刊：已生成 {rec['weekly_issue']}（{rec['weekly_range']}），文件 {rec['weekly_path']}")
        else:
            lines.append(f"- 周刊：{rec.get('weekly_issue', '')} 没有生成：{rec.get('weekly_error', '未知原因')}")
    return "\n".join(lines)


def run_now() -> dict:
    """Sync in the foreground, called by the 管家 inside the conversation (`xbrain autosync-now`)."""
    from .config import vault_root
    from . import sync as _sync
    root = vault_root()
    if lock_held(root):
        return {"busy": True, "report": "另一个窗口正在同步，这次不重复同步。"}
    s = load_settings()
    last = read_json(meta_dir(root) / "autosync_last.json", {}) or {}
    if last.get("finished_at") and _age_h(last.get("started_at", "")) < s["min_hours"]:
        return {"skipped": True, "report": f"{_fmt_local(root, last.get('started_at'))} 刚同步过，这次跳过。"}
    write_lock(root)
    _sync.SKIP_VIDEO = True
    try:
        worker(do_sync=True, quiet=True)
    finally:
        _sync.SKIP_VIDEO = False
    rec = read_json(meta_dir(root) / "autosync_last.json", {}) or {}
    rec["reported"] = True              # the conversation shows the report itself
    rec["videos_pending"] = videos_pending(root)
    write_json(meta_dir(root) / "autosync_last.json", rec)
    return rec


def videos_pending(root: Path) -> int:
    from .sync import raw_dir
    n = 0
    for p in (raw_dir(root) / "posts").glob("*.json"):
        b = read_json(p, {}) or {}
        if "." not in p.stem and b.get("media") and len(b.get("local_media") or []) < len(b["media"]):
            n += 1
    return n


def worker(do_sync=True, do_weekly=False, quiet=False):
    from . import brain, normalize, site
    from .config import load_config, vault_root
    from .sync import refetch_media, sync
    root = vault_root()
    meta = meta_dir(root)
    rec = {"started_at": _now().isoformat(), "did_sync": do_sync, "did_weekly": do_weekly}
    write_json(meta / "autosync_last.json", rec)
    try:
        cfg = load_config(root)
        if do_sync:
            from .x_api import XApiError
            try:
                run = sync(root=root)
            except XApiError as e:
                if e.status != 402:
                    raise
                run = {"new": 0, "bookmarks_blocked": True, "credits_depleted": True}
            rec["new"] = run.get("new", 0)
            if run.get("credits_depleted"):
                rec["credits_depleted"] = True
                rec["bookmarks_blocked"] = bool(run.get("bookmarks_blocked"))
                write_json(credits_path(root), {"at": _now().isoformat(),
                                                "bookmarks_blocked": bool(run.get("bookmarks_blocked")),
                                                "threads_missed": run.get("threads_missed", 0)})
            else:
                credits_path(root).unlink(missing_ok=True)
            brain.append_log("autosync", f"new={rec['new']} end={run.get('reached_end')}"
                             + (" credits_depleted" if run.get("credits_depleted") else ""), root)
            refetch_media(root)
            items = normalize.all_items(root, cfg.get("since"))
            brain.write_source_notes(items, root)
            brain.write_topic_pages(items, root)
            site.build_site(items, root)
            pending = sum(1 for it in items if not brain.get_judgment(it["id"], root))
            rec["pending"] = pending
            st = load_settings()
            if pending and st.get("auto_process", True) and st.get("score_in") == "background":
                rec.update(process_pending(root))
                items = normalize.all_items(root, cfg.get("since"))
                after = sum(1 for it in items if not brain.get_judgment(it["id"], root))
                rec["processed"], rec["pending"] = pending - after, after
            elif pending:
                rec["score_in_session"] = True
        if do_weekly:
            rec.update(generate_weekly(root))
        if do_sync:
            from . import check, serve
            c = check.run(root)
            rec["check"] = {"ok": c["ok"], "errors": [e["detail"] for e in c["errors"]][:5],
                            "warnings": [w["detail"] for w in c["warnings"]][:5]}
            rec["site_url"] = serve.ensure(root).get("url")
        if do_sync or do_weekly:
            from .backup import backup_if_enabled
            rec["backup"] = backup_if_enabled(root, f"autosync new={rec.get('new', 0)}"
                                              + (f" weekly={rec.get('weekly_issue')}" if do_weekly else ""))
    except SystemExit as e:
        rec["error"] = f"exit {e.code}"
    except Exception as e:
        rec["error"] = str(e)[:300]
    rec["finished_at"] = _now().isoformat()
    try:
        rec["report"] = build_report(root, rec)
    except Exception as e:
        rec["report"] = f"（报告生成失败：{e}）{json.dumps(rec, ensure_ascii=False)[:500]}"
    write_json(meta / "autosync_last.json", rec)
    (meta / "autosync.lock").unlink(missing_ok=True)
    if not quiet:
        print(json.dumps(rec, ensure_ascii=False))


def finish_session_scoring(root: Path, skip: bool = False) -> dict:
    """After the conversation scored the queue: rebuild notes and site, check, back up, release the claim."""
    from . import brain, check, normalize, serve, site
    from .backup import backup_if_enabled
    from .config import load_config
    release_scoring(root)
    if skip:
        brain.append_log("autoscore", "skipped by user", root)
        return {"skipped": True}
    items = normalize.all_items(root, load_config(root).get("since"))
    brain.write_source_notes(items, root)
    brain.write_topic_pages(items, root)
    site.build_site(items, root)
    out = {"pending": sum(1 for it in items if not brain.get_judgment(it["id"], root))}
    c = check.run(root)
    out["check"] = {"ok": c["ok"], "errors": [e["detail"] for e in c["errors"]][:5]}
    out["site_url"] = serve.ensure(root).get("url")
    out["backup"] = backup_if_enabled(root, "autoscore in session")
    brain.append_log("autoscore", f"session scoring done, pending={out['pending']}", root)
    return out
