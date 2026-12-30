"""End-to-end test with a fake X API: sync (full + incremental), web import,
judge validation, build notes + site. Run: python3 tests/test_pipeline.py"""
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
tmp = Path(tempfile.mkdtemp())
os.environ["XBRAIN_VAULT"] = str(tmp / "vault")
os.environ["XDG_CONFIG_HOME"] = str(tmp / "cfg")

from xbrain import cli, x_api, sync as S, brain, normalize  # noqa: E402

def post(i, **kw):
    p = {"id": str(1000 + i), "text": f"post {i} about agents", "author_id": "u1", "created_at": f"2026-0{1 + i % 9}-1{i % 9}T10:00:00.000Z",
         "conversation_id": str(1000 + i),
         "public_metrics": {"like_count": i * 10, "retweet_count": i, "quote_count": 1, "reply_count": 0, "bookmark_count": i * 3}}
    p.update(kw)
    return p

BOOKMARKS = [post(i) for i in range(250, 0, -1)]  # newest bookmark first
BOOKMARKS[5] = post(245, text="RT @orig: old", created_at="2026-06-01T00:00:00.000Z", referenced_tweets=[{"type": "retweeted", "id": "8"}])
BOOKMARKS[0] = post(250, note_tweet={"text": "LONG " * 200}, article={"title": "My article", "plain_text": "Article body"},
                     referenced_tweets=[{"type": "quoted", "id": "9"}], attachments={"media_keys": ["3_1"]})
calls, looked_up, listed = [], [], []

def fake_get(path, params=None, retries=5):
    calls.append(path)
    if "search" in path:
        return {"data": []}
    if path == "/2/tweets":
        ids = params["ids"].split(",")
        assert len(ids) <= 100, "X looks up at most 100 posts per call"
        looked_up.extend(ids)
        page, start, size = [p for p in BOOKMARKS if p["id"] in ids], 0, len(BOOKMARKS)
    else:
        assert "expansions" not in params, "the list must not pay for authors and media of bookmarks we already have"
        start, size = int(params.get("pagination_token") or 0), int(params["max_results"])
        listed.append(size)
        return {"data": BOOKMARKS[start:start + size],
                "meta": {"next_token": str(start + size)} if start + size < len(BOOKMARKS) else {}}
    res = {"data": page, "includes": {"users": [{"id": "u1", "username": "alice", "name": "Alice"}, {"id": "u2", "username": "orig", "name": "Orig"}],
                                     "tweets": [{"id": "9", "text": "quoted text", "author_id": "u1"}, {"id": "8", "text": "original from 2024", "author_id": "u2", "created_at": "2024-03-03T00:00:00.000Z"}],
                                     "media": [{"media_key": "3_1", "type": "photo", "url": "https://example.invalid/a.jpg"}]},
           "meta": {}}
    return res

x_api.get = fake_get
x_api.me = lambda: {"id": "42", "username": "dixin"}
S.download_media = lambda b, root=None: []

cli.main(["init", "--vault", os.environ["XBRAIN_VAULT"]])
r = S.sync(full=True)
assert r["new"] == 250 and r["reached_end"], r
state = json.loads((tmp / "vault/.xbrain/sync_state.json").read_text())
assert state["order"][0] == "1250" and len(state["order"]) == 250

# incremental: 3 new bookmarks on top, plus the newest old one was un-bookmarked
BOOKMARKS[:] = [post(i) for i in (303, 302, 301)] + BOOKMARKS[1:]
calls.clear(); looked_up.clear(); listed.clear()
r = S.sync()
assert r["new"] == 3, r
assert r["pages"] == 1 and listed == [20], "one small page, then stop on consecutive known ids"
assert looked_up == ["1303", "1302", "1301"], "only the new ones are looked up"
# nothing new: no lookup at all
calls.clear()
assert S.sync()["new"] == 0 and calls == ["/2/users/42/bookmarks"], calls
state = json.loads((tmp / "vault/.xbrain/sync_state.json").read_text())
assert state["order"][:3] == ["1303", "1302", "1301"]

# normalization of the rich post
it = normalize.normalize("1250")
assert it["text"].startswith("LONG") and it["article"]["text"] == "Article body" and it["quoted"][0]["text"] == "quoted text"
assert it["hot"] == 2500 + 750 + 500 + 1

# retweet uses the original post, its author and its date
rt = normalize.normalize("1245")
assert rt["created_at"].startswith("2024-03-03") and rt["author"]["username"] == "orig" and rt["retweeted_by"] == "alice", rt
assert rt["text"] == "original from 2024"

# web import: one new old bookmark (GraphQL shape)
gql = [{"tweet_results": {"result": {"rest_id": "777", "core": {"user_results": {"result": {"core": {"screen_name": "bob", "name": "Bob"}}}},
        "legacy": {"full_text": "old gem", "created_at": "Wed Jan 07 10:00:00 +0000 2026", "favorite_count": 5},
        "article": {"article_results": {"result": {"title": "T", "content_state": {"blocks": [{"text": "para1"}, {"text": "para2"}]}}}}}}}]
(tmp / "export.json").write_text(json.dumps(gql))
cli.main(["import-web", str(tmp / "export.json")])
it = normalize.normalize("777")
assert it["author"]["username"] == "bob" and it["article"]["text"] == "para1\n\npara2", it

# fill missing article body via API lookup
from xbrain import sync as S2
(tmp / "vault/01_Sources/X收藏/_raw/posts/777.json")  # web bundle with article body already
gql2 = [{"tweet_results": {"result": {"rest_id": "778", "core": {"user_results": {"result": {"core": {"screen_name": "bob", "name": "Bob"}}}},
        "legacy": {"full_text": "art", "created_at": "Wed Jan 07 10:00:00 +0000 2026"},
        "article": {"article_results": {"result": {"title": "T2", "preview_text": "pre"}}}}}}]
(tmp / "export2.json").write_text(json.dumps(gql2))
cli.main(["import-web", str(tmp / "export2.json")])
assert normalize.normalize("778")["article"]["complete"] is False
def fake_lookup(path, params=None, retries=5):
    assert path == "/2/tweets" and params["ids"] == "778", (path, params)
    return {"data": [{"id": "778", "text": "art", "author_id": "u2", "article": {"title": "T2", "plain_text": "full body"}}], "includes": {}}
x_api.get = fake_lookup
r = S2.fill_articles()
assert r == {"requested": 1, "filled": 1}, r
assert normalize.normalize("778")["article"]["text"] == "full body"

# judge validation
good = {"title": "测试标题", "summary": "一句话", "topic": "AI Agent 与工程", "learn_type": "实操教程",
        "scores": {"density": 18, "scarcity": 17, "reuse": 14, "logic": 13, "fit": 28}, "toxic": [], "comments": {}}
j = brain.set_judgment("1250", dict(good))
assert j["total"] == 90 and j["grade"] == "S"
j = brain.set_judgment("1249", dict(good, toxic=[{"type": "soft_ad", "points": -15}]))
assert j["total"] == 75 and j["grade"] == "A"
try:
    brain.set_judgment("1248", dict(good, topic="不存在"))
    raise AssertionError("bad topic accepted")
except ValueError:
    pass

cli.main(["build"])
site = (tmp / "vault/03_Output/site/index.html").read_text()
assert '"grade": "S"' in site and "/*__DATA__*/" not in site
notes = list((tmp / "vault/01_Sources/X收藏").rglob("*.md"))
assert len(notes) == 255, len(notes)
assert any("测试标题" in n.name for n in notes)
# namecheck sees source notes => vault-wide unique names
assert brain.name_taken(next(n for n in notes if "测试标题" in n.name).stem)
# every taxonomy topic has a hub page so [[主题]] links resolve, even C-only topics
_tp = tmp / "vault/02_Wiki/topics"
assert (_tp / "健康与身体.md").exists() and (_tp / "AI Agent 与工程.md").exists()
_hub = (_tp / "AI Agent 与工程.md").read_text()
assert "S 1 · A 1" in _hub and "[[" in _hub, _hub
(_tp / "AI Agent 与工程.md").write_text(_hub.replace("## 我的笔记", "## 我的笔记\n我写的话") + "")
cli.main(["build"])
assert "我写的话" in (_tp / "AI Agent 与工程.md").read_text()
idx = (tmp / "vault/04_System/index.md").read_text()
assert "已评分 2 条" in idx
for f in ["AGENTS.md", "CLAUDE.md", "AI-START.md", "SOURCE_OF_TRUTH.md", "04_System/写作风格.md", "03_Output/00_选题库", "00_Inbox", "02_Wiki/methods"]:
    assert (tmp / "vault" / f).exists(), f
assert "2024" in site

# Dixin's own edits survive rebuilds
note = next(n for n in notes if 'id: "1250"' in n.read_text())
assert "## 我的笔记" in note.read_text()
note.write_text(note.read_text() + "\n我的想法：这个可以写成一篇。\n")
brain.set_judgment("1250", dict(good, summary="换了一句话"))
cli.main(["build"])
t = note.read_text()
assert "换了一句话" in t and "我的想法：这个可以写成一篇。" in t, t
# hand edit in the generated part -> build leaves the note alone
note.write_text(t.replace("换了一句话", "我改了摘要"))
brain.set_judgment("1250", dict(good, summary="第三句"))
cli.main(["build"])
t = note.read_text()
assert "我改了摘要" in t and "第三句" not in t and "我的想法" in t
# legacy note (no hash yet) that differs is kept, fresh render goes aside
other = next(n for n in notes if n != note)
hp = tmp / "vault/.xbrain/note_hashes.json"
h = json.loads(hp.read_text()); h.pop(other.read_text().split('id: "')[1].split('"')[0]); hp.write_text(json.dumps(h))
other.write_text("旧版本\n")
cli.main(["build"])
assert list((tmp / "vault/.xbrain/fresh_renders").rglob(other.name))
assert other.read_text() == "旧版本\n"
# browser capture (scripts/browser/capture_bookmarks.js) output imports, incl. visibility wrappers
cap = [{"__typename": "TweetWithVisibilityResults", "tweet": {"rest_id": "9901",
        "core": {"user_results": {"result": {"core": {"screen_name": "cap", "name": "Cap"}}}},
        "legacy": {"full_text": "captured", "created_at": "Wed Jan 07 10:00:00 +0000 2026"}}},
       {"rest_id": "9902", "legacy": {"full_text": "captured 2", "created_at": "Wed Jan 07 11:00:00 +0000 2026"}}]
(tmp / "cyberbrain-bookmarks-test.json").write_text(json.dumps(cap))
cli.main(["import-capture", str(tmp / "cyberbrain-bookmarks-test.json")])
assert normalize.normalize("9901")["text"] == "captured"
assert (_root := __import__("pathlib").Path(os.environ["XBRAIN_VAULT"]) / "00_Inbox" / "cyberbrain-bookmarks-test.json").exists()

# auto-sync on Claude start: off by default, on -> hook spawns worker once, throttled
from xbrain import autosync as AS
cli.main(["config-set", "onboarding.autosync", "off"])   # this vault is past onboarding
cli.main(["config-set", "onboarding.content", "skip"])
assert AS.run_hook("x") == ""
cli.main(["autosync", "on"])
cli.main(["autosync", "status", "--score-in", "background"])   # the optional background mode spawns a worker
spawned = []
import subprocess as _sp
_orig = _sp.Popen
_sp.Popen = lambda *a, **k: spawned.append(a[0])
AS.run_hook("/fake/cli.py")
assert spawned and "autosync-worker" in spawned[0] and "--sync" in spawned[0], spawned
AS.run_hook("/fake/cli.py")
assert len(spawned) == 1, "lock/throttle must prevent a second worker"
_sp.Popen = _orig
_meta = __import__("pathlib").Path(os.environ["XBRAIN_VAULT"]) / ".xbrain"
(_meta / "autosync.lock").unlink()
import json as _j
(_meta / "autosync_last.json").write_text(_j.dumps({"started_at": "2026-01-01T00:00:00+00:00", "finished_at": "2026-01-01T00:05:00+00:00", "new": 3, "pending": 3, "did_sync": True, "report": "【后台任务报告】 - 自动同步：新增 3 条收藏"}))
_sp.Popen = lambda *a, **k: None
msg = AS.run_hook("/fake/cli.py")
assert "新增 3 条" in msg and "取消自动同步" in msg, msg
assert AS.run_hook("/fake/cli.py") == ""          # reported once; lock held by new run
_sp.Popen = _orig

cli.main(["autosync", "status", "--score-in", "session"])

# default session mode: sync due -> no background process; the 管家 syncs, then scores, in this conversation
_v0 = __import__("pathlib").Path(os.environ["XBRAIN_VAULT"])
(_meta / "autosync.lock").unlink(missing_ok=True)
(_meta / "autosync_last.json").write_text(_j.dumps({"started_at": "2026-01-01T00:00:00+00:00", "finished_at": "2026-01-01T00:05:00+00:00", "reported": True}))
spawned.clear()
_sp.Popen = lambda *a, **k: spawned.append(a[0])
msg = AS.run_hook("/fake/cli.py")
assert not spawned, "session mode never starts a background process"
assert "autosync-now" in msg and "xbrain-score" in msg and "还没评分" not in msg, msg
# a conversation closed mid-sync leaves a lock naming a dead process: it must not block the next one
(_meta / "autosync.lock").write_text(f"{AS._now().isoformat()} 999999")
assert not AS.lock_held(_v0) and "autosync-now" in AS.run_hook("/fake/cli.py")
AS.write_lock(_v0)                                  # a live sync in another window
assert AS.lock_held(_v0) and "autosync-now" not in AS.run_hook("/fake/cli.py")
assert AS.run_now().get("busy")
(_meta / "autosync.lock").unlink()
assert AS.watch(poll_s=0) == 0
_sp.Popen = _orig
import xbrain.sync as _xs0, xbrain.serve as _xsv0
_sv0 = (_xs0.sync, _xs0.refetch_media, _xsv0.ensure)
_xs0.sync, _xs0.refetch_media, _xsv0.ensure = (lambda root=None: {"new": 2, "reached_end": True}), (lambda root=None: 0), (lambda root=None: {"url": "http://localhost:8080/"})
_now_rec = AS.run_now()
_xs0.sync, _xs0.refetch_media, _xsv0.ensure = _sv0
assert _now_rec["new"] == 2 and _now_rec["reported"] and "新增 2 条" in _now_rec["report"] and not (_meta / "autosync.lock").exists(), _now_rec
assert not AS.claim_path(_v0, "sync").exists()
assert "autosync-now" not in AS.run_hook("/fake/cli.py"), "just synced: not due again"
assert AS.run_now().get("skipped"), "a second window that runs it anyway does not sync twice"
AS.release_scoring(_v0)

# scoring happens in the next conversation: no worker due, items waiting -> hook asks the 管家 to score them here
(_meta / "autosync.lock").unlink(missing_ok=True)
(_meta / "autosync_last.json").write_text(_j.dumps({"started_at": AS._now().isoformat(), "finished_at": AS._now().isoformat(), "reported": True}))
_np = AS.pending_count(_v0)
assert _np == len(cli._pending(_v0, cli.load_config(_v0))) and _np > 0, _np
_sp.Popen = lambda *a, **k: spawned.append(a[0])
_n_spawned = len(spawned)
msg = AS.run_hook("/fake/cli.py")
assert len(spawned) == _n_spawned, "no sync due, no worker"
assert f"{_np} 条新收藏还没评分" in msg and "xbrain-score" in msg and "xbrain-scorer" in msg and "autoscore-finish" in msg, msg
assert "login" not in msg
assert AS.run_hook("/fake/cli.py") == "", "a second window must not score the same queue"
cli.main(["autoscore-finish", "--skip"])
assert not AS.claim_path(_v0).exists()
assert "还没评分" in AS.run_hook("/fake/cli.py")          # claim released -> next session asks again
AS.release_scoring(_v0)
cli.main(["autosync", "status", "--score-in", "background"])
assert AS.load_settings()["score_in"] == "background"
assert AS.run_hook("/fake/cli.py") == "", "background mode: the worker scores, the hook doesn't ask"
cli.main(["autosync", "status", "--score-in", "session"])
# a due weekly issue is also made in the conversation, after scoring, not by a headless worker
_ws = AS.load_settings(); _ws.update(weekly=True, weekly_since="2000-01-01"); AS.save_settings(_ws)
_n_spawned = len(spawned)
msg = AS.run_hook("/fake/cli.py")
assert len(spawned) == _n_spawned and "还没评分" in msg and "weekly-render" in msg and "xbrain-weekly" in msg, msg
assert AS.run_hook("/fake/cli.py") == ""
AS.release_scoring(_v0); AS.claim_path(_v0, "weekly").unlink()
_ws["weekly"] = False; AS.save_settings(_ws)
_sp.Popen = _orig
# the worker leaves scoring to the session and the report says so
_rep0 = AS.build_report(_v0, {"started_at": AS._now().isoformat(), "finished_at": AS._now().isoformat(),
                              "did_sync": True, "new": 0, "pending": 4, "score_in_session": True})
assert "还有 4 条没评分，接下来就在这次对话里评" in _rep0, _rep0
# an abandoned scorer frees the queue after 30 minutes; an active one renews it with every `pending`
(_meta / "autosync.lock").unlink(missing_ok=True)
assert "还没评分" in AS.run_hook("/fake/cli.py")
_c = _j.loads(AS.claim_path(_v0).read_text()); _c["claimed_at"] = "2000-01-01T00:00:00+00:00"
AS.claim_path(_v0).write_text(_j.dumps(_c))
cli.main(["pending", "--limit", "1"])
assert AS.run_hook("/fake/cli.py") == "", "pending renewed the claim"
_c["claimed_at"] = "2000-01-01T00:00:00+00:00"; AS.claim_path(_v0).write_text(_j.dumps(_c))
assert "还没评分" in AS.run_hook("/fake/cli.py"), "stale claim: the next window takes over"
# everything scored but the conversation closed before the rebuild: the next one finishes it
_saved_pc = AS.pending_count
AS.pending_count = lambda root: 0
_c["claimed_at"] = "2000-01-01T00:00:00+00:00"; AS.claim_path(_v0).write_text(_j.dumps(_c))
assert "autoscore-finish" in AS.run_hook("/fake/cli.py")
AS.pending_count = _saved_pc
AS.release_scoring(_v0)
# autosync-now leaves videos for a separate `xbrain media` so one command stays short
_xs0.SKIP_VIDEO = True
assert _xs0.download_media({"post": {"id": "v1"}, "media": [{"type": "video", "media_key": "7_1", "variants": [{"content_type": "video/mp4", "url": "https://example.invalid/v.mp4"}]}]}, _v0) == []
_xs0.SKIP_VIDEO = False
cli.main(["autosync", "off"])

# report built from a real run record: new items with grades, wiki pages touched
import datetime as _dt
_rec = {"started_at": "2000-01-01T00:00:00+00:00", "finished_at": "2000-01-01T00:10:00+00:00",
        "did_sync": True, "new": 2, "pending": 0, "backup": {"committed": True, "pushed": True},
        "did_weekly": True, "weekly_issue": "2026-W50", "weekly_range": "2026-12-05 至 2026-12-11", "weekly_path": "/x/2026-W50.html"}
_rep = AS.build_report(__import__("pathlib").Path(os.environ["XBRAIN_VAULT"]), _rec)
assert "新增 2 条" in _rep and "已推送到 GitHub" in _rep and "2026-W50" in _rep and "值得看" in _rep, _rep

# weekly window: Saturday..Friday, due from Friday 18:00
from zoneinfo import ZoneInfo as _Z
_tz = _Z("America/Los_Angeles")
_w = AS.weekly_window(_dt.datetime(2026, 12, 11, 19, 0, tzinfo=_tz))      # Fri evening -> this week
assert (str(_w[0]), str(_w[1])) == ("2026-12-05", "2026-12-11"), _w
_w = AS.weekly_window(_dt.datetime(2026, 12, 11, 9, 0, tzinfo=_tz))       # Fri morning -> last week
assert str(_w[1]) == "2026-12-04", _w
_w = AS.weekly_window(_dt.datetime(2026, 12, 14, 9, 0, tzinfo=_tz))       # Monday -> last Friday's issue
assert str(_w[1]) == "2026-12-11", _w
cli.main(["weekly-data", "--from", "2026-12-05", "--to", "2026-12-11"])

# backup: text and images to a private git remote, videos and big exports stay out
import subprocess as _sp2
_v = __import__("pathlib").Path(os.environ["XBRAIN_VAULT"])
_bare = tmp / "backup.git"
_sp2.run(["git", "init", "-q", "--bare", "-b", "main", str(_bare)], check=True)
(_v / "01_Sources/X收藏/_raw/media/1").mkdir(parents=True, exist_ok=True)
(_v / "01_Sources/X收藏/_raw/media/1/a.jpg").write_bytes(b"x")
(_v / "01_Sources/X收藏/_raw/media/1/b.mp4").write_bytes(b"x")
cli.main(["backup", "--setup", "--remote", str(_bare)])
_files = _sp2.run(["git", "--git-dir", str(_bare), "ls-tree", "-r", "--name-only", "main"], capture_output=True, text=True).stdout
assert "AGENTS.md" in _files and "00_Inbox/cyberbrain" not in _files, _files[:300]
assert "_raw/media/1/a.jpg" in _files and "b.mp4" not in _files, "images go into git, videos go to release attachments"

# auto-process: headless claude is called with vault-only permissions
from xbrain import autosync as AS2
_bin = tmp / "bin"; _bin.mkdir()
(_bin / "claude").write_text("#!/bin/sh\necho \"$@\" > " + str(tmp / "claude_args.txt") + "\n")
(_bin / "claude").chmod(0o755)
os.environ["PATH"] = f"{_bin}:{os.environ['PATH']}"
assert AS2.process_pending(_v) == {}
_args = (tmp / "claude_args.txt").read_text()
assert "dontAsk" in _args and "xbrain_cli.py *)" in _args and f"Edit(//{str(_v.resolve()).lstrip('/')}/**)" in _args, _args[-400:]

# worker in the default session mode: syncs, never starts the headless claude, leaves the queue to the next conversation
import xbrain.sync as _xs, xbrain.serve as _xsv
(tmp / "claude_args.txt").unlink()
_saved = (_xs.sync, _xs.refetch_media, _xsv.ensure)
_xs.sync, _xs.refetch_media, _xsv.ensure = (lambda root=None: {"new": 0, "reached_end": True}), (lambda root=None: 0), (lambda root=None: {"url": "http://localhost:8080/"})
AS2.worker(do_sync=True)
_last = _j.loads((_v / ".xbrain" / "autosync_last.json").read_text())
assert _last.get("score_in_session") and _last["pending"] > 0 and not (tmp / "claude_args.txt").exists(), _last
assert "接下来就在这次对话里评" in _last["report"], _last["report"]
_s = AS2.load_settings(); _s["score_in"] = "background"; AS2.save_settings(_s)
AS2.worker(do_sync=True)
assert (tmp / "claude_args.txt").exists(), "background mode still runs the headless claude"
_s["score_in"] = "session"; AS2.save_settings(_s)
_fin = AS2.finish_session_scoring(_v)
assert _fin["site_url"] == "http://localhost:8080/" and "pending" in _fin and not AS2.claim_path(_v).exists(), _fin
_xs.sync, _xs.refetch_media, _xsv.ensure = _saved

# local media links from the site resolve to the real file
from xbrain import site as _site
_sd = _v / "03_Output" / "site"
_rel = _site._rel_media("01_Sources/X收藏/_raw/media/1/a.jpg", _sd, _v)
assert _rel == "../../01_Sources/X收藏/_raw/media/1/a.jpg", _rel
assert (_sd / _rel).resolve() == (_v / "01_Sources/X收藏/_raw/media/1/a.jpg").resolve()

# scorer sees images and external links
_it = next(i for i in normalize.all_items() if i["media"])
_it["links"] = ["https://example.com/post"]
_rt = normalize.as_reading_text(_it)
assert "[图片 1]" in _rt and "[外链] https://example.com/post" in _rt, _rt[-300:]
assert normalize._links({"urls": [{"expanded_url": "https://x.com/a/status/1"}, {"expanded_url": "https://arxiv.org/abs/1"}]}) == ["https://arxiv.org/abs/1"]

assert normalize._links({"legacy": {"entities": {"urls": [{"expanded_url": "https://a.dev/x"}]}},
                         "core": {"user_results": {"result": {"profile_bio": {"entities": {"url": {"urls": [{"expanded_url": "https://linktr.ee/me"}]}}}}}}}) == ["https://a.dev/x"]

# thread backfill from capture_threads.js
def _gt(i, txt, uid="77", reply_to="77", conv="9901", media=None):
    leg = {"full_text": txt, "created_at": "Wed Jan 07 10:00:00 +0000 2026", "user_id_str": uid,
           "conversation_id_str": conv, "in_reply_to_user_id_str": reply_to}
    if media:
        leg["extended_entities"] = {"media": [{"media_key": media, "type": "photo", "media_url_https": "https://example.invalid/t.jpg"}]}
    return {"rest_id": i, "legacy": leg}
_cap = {"9901": [_gt("9901", "captured", reply_to=None), _gt("9905", "part 2: method one", media="3_77"),
                 _gt("9906", "part 3: method two"), _gt("9907", "someone else reply", uid="88"),
                 _gt("9908", "author answers a fan", reply_to="88")]}
(tmp / "cyberbrain-threads-t.json").write_text(json.dumps(_cap))
cli.main(["import-threads", str(tmp / "cyberbrain-threads-t.json"), "--no-media"])
_n = normalize.normalize("9901")
assert _n["thread"] == ["part 2: method one", "part 3: method two"], _n["thread"]
assert any(m["remote"] == "https://example.invalid/t.jpg" for m in _n["media"])
assert "[线程 2] part 2: method one" in normalize.as_reading_text(_n)

# X credits run out: threads stop at the first 402, the to-do is recorded, the next conversation offers the free browser route
_st = json.loads((_v / ".xbrain/sync_state.json").read_text())
def _get402(path, params=None, retries=5):
    if "search" in path:
        _get402.n += 1
        raise x_api.XApiError(402, '{"title":"CreditsDepleted"}')
    return fake_get(path, params)
_get402.n = 0
x_api.get = _get402
BOOKMARKS[:] = [post(i) for i in (403, 402, 401)] + BOOKMARKS
r = S.sync()
assert r["new"] == 3 and r["credits_depleted"] and r["threads_missed"] == 3 and _get402.n == 1, (r, _get402.n)
assert json.loads(S.threads_missing_path().read_text()) == ["1403", "1402", "1401"]
_tc = __import__("io").StringIO()
with __import__("contextlib").redirect_stdout(_tc):
    cli.main(["thread-candidates"])
assert ["1403", "alice"] in json.loads(_tc.getvalue()), _tc.getvalue()
# worker: a 402 on the bookmarks list itself is not a crash; it records the blocked sync
import xbrain.sync as _xs2, xbrain.serve as _xsv2
_saved2 = (_xs2.sync, _xs2.refetch_media, _xsv2.ensure)
def _sync402(root=None): raise x_api.XApiError(402, "credits depleted")
_xs2.sync, _xs2.refetch_media, _xsv2.ensure = _sync402, (lambda root=None: 0), (lambda root=None: {"url": "http://localhost:8080/"})
AS2.worker(do_sync=True)
_last = _j.loads((_v / ".xbrain/autosync_last.json").read_text())
assert not _last.get("error") and _last.get("credits_depleted") and "X 接口额度用完了" in _last["report"], _last
assert _j.loads(AS2.credits_path(_v).read_text())["bookmarks_blocked"]
_xs2.sync, _xs2.refetch_media, _xsv2.ensure = _saved2
_ins = AS2.session_tasks(_v, AS2.load_settings())
assert "developer.x.com" in _ins and "capture_bookmarks.js" in _ins and "3 条收藏的推文串没抓全" in _ins and "capture_threads.js" in _ins, _ins
assert "capture_threads" not in AS2.session_tasks(_v, AS2.load_settings()), "asked once per window"
AS2.release_scoring(_v)
# browser capture fills it: the to-do shrinks, then clears
(tmp / "cyberbrain-threads-c.json").write_text(json.dumps({"1403": [_gt("1403", "root", reply_to=None, conv="1403"), _gt("14031", "part 2", conv="1403")]}))
cli.main(["import-threads", str(tmp / "cyberbrain-threads-c.json"), "--no-media"])
assert json.loads(S.threads_missing_path().read_text()) == ["1402", "1401"]
AS2.note_free_fill(_v, bookmarks=True, thread_ids={"1402", "1401"})
assert not AS2.credits_path(_v).exists() and not S.threads_missing_path().exists() and not AS2.claim_path(_v, "free_sync").exists()
x_api.get = fake_get

# cost and "never miss one" of the two-step sync
_full = list(BOOKMARKS)
S.sync()
def _known(): return set(json.loads((_v / ".xbrain/sync_state.json").read_text())["known"])
_top = lambda: json.loads((_v / ".xbrain/sync_state.json").read_text())["order"]
# 130 new: credits run out after the first (oldest) lookup; the older 30 are kept and the next sync finds the other 100
BOOKMARKS[:] = [post(i) for i in range(730, 600, -1)] + BOOKMARKS
_n = {"lookups": 0}
def _half(path, params=None, retries=5):
    if path == "/2/tweets":
        _n["lookups"] += 1
        if _n["lookups"] > 1:
            raise x_api.XApiError(_n.get("status", 402), "{}")
    return fake_get(path, params)
x_api.get = _half
r = S.sync()
assert r["new"] == 30 and r["credits_depleted"] and r["bookmarks_blocked"], r
assert "1601" in _known() and "1630" in _known() and "1631" not in _known()
x_api.get = fake_get
r = S.sync()
assert r["new"] == 100 and not r["credits_depleted"], r
assert _top()[:130] == [str(1000 + i) for i in range(730, 600, -1)], "bookmark order survives the interruption"
# another error halfway: what was stored is remembered, the error still surfaces, and nothing is missed later
BOOKMARKS[:] = [post(i) for i in range(860, 740, -1)] + BOOKMARKS
_n.update(lookups=0, status=500)
x_api.get = _half
try:
    S.sync()
    raise AssertionError("the error must surface")
except x_api.XApiError as e:
    assert e.status == 500
assert "1741" in _known() and "1860" not in _known()
x_api.get = fake_get
assert S.sync()["new"] == 100 and "1860" in _known()
# X ends a small-page list early: ask once more with a big page, miss nothing
BOOKMARKS[:] = [post(i) for i in range(925, 900, -1)] + BOOKMARKS
def _early(path, params=None, retries=5):
    res = fake_get(path, params)
    if path != "/2/tweets" and params["max_results"] == "20":
        res["meta"] = {}
    return res
x_api.get = _early
listed.clear()
r = S.sync()
assert r["new"] == 25 and listed == [20, 100], (r, listed)
# a new bookmark that X lists but will not look up is kept with its text
BOOKMARKS.insert(0, post(930, text="gone soon"))
x_api.get = lambda path, params=None, retries=5: {"errors": [{"title": "Not Found Error"}]} if path == "/2/tweets" else fake_get(path, params)
assert S.sync()["new"] == 1 and normalize.normalize("1930")["text"] == "gone soon"
x_api.get = fake_get
BOOKMARKS[:] = _full

# vault health check + golden set
from xbrain import check as _check
cli.main(["build"])
_r = _check.run()
assert _r["ok"], _r["errors"]
_gid = next(iter(_r and [p.stem for p in (brain.meta_dir() / "judgments").glob("*.json")]))
(brain.meta_dir() / "eval").mkdir(exist_ok=True)
(brain.meta_dir() / "eval" / "golden.json").write_text(json.dumps([{"id": _gid, "min": "S", "max": "S", "why": "test"}]))
_g = brain.get_judgment(_gid)
_r = _check.run()
assert (_g["grade"] == "S") == _r["ok"], _r
(brain.meta_dir() / "eval" / "golden.json").unlink()
_j = json.loads(brain.judgment_path(_gid).read_text()); _j["grade"] = "C" if _j["grade"] != "C" else "S"
brain.judgment_path(_gid).write_text(json.dumps(_j))
assert any(e["check"] == "grade" for e in _check.run()["errors"])
brain.set_judgment(_gid, {k: v for k, v in _j.items() if k in ("title", "summary", "topic", "learn_type", "scores", "comments", "toxic", "outdated", "adult", "concepts")})

# local site server: http://localhost:<port>/03_Output/site/ serves the built site with media paths intact
from xbrain import serve as _serve
import signal as _sig, urllib.request as _ur
_s = _serve.ensure(port=18765)
assert _s.get("pid") and _s["url"].endswith("/03_Output/site/"), _s
assert "赛博大脑" in _ur.urlopen(_s["url"].replace("localhost", "127.0.0.1"), timeout=3).read().decode()
assert _serve.ensure(port=18765)["started"] is False  # reuses the running one
os.kill(_s["pid"], _sig.SIGTERM)

# onboarding state machine: after init the next stage is moving bookmarks in, no X developer app needed
_fresh = tmp / "fresh"
os.environ["XBRAIN_VAULT"] = str(_fresh)
assert cli.next_onboarding_step(_fresh, False) == "init"
assert "首次引导还没开始" in AS.onboarding_prompt(AS.load_settings())
cli.main(["init", "--vault", str(_fresh)])
assert cli.next_onboarding_step(_fresh, True) == "full_sync"
v = cli.onboarding_view(_fresh, True)
assert v["stage"] == 2 and v["progress"] == "▓▓░░░░░ 2/7", v
(tmp / "cap2.json").write_text(json.dumps(cap))
os.environ["XBRAIN_TRIAL_LIMIT"] = "1"
cli.main(["import-capture", str(tmp / "cap2.json")])
del os.environ["XBRAIN_TRIAL_LIMIT"]
from xbrain.config import load_state as _ls
assert len(_ls(_fresh)["known"]) == 1
cli.main(["config-set", "onboarding.full_sync", "done"])
assert cli.next_onboarding_step(_fresh, True) == "scoring"
cli.main(["doctor"])
cli.main(["config-set", "onboarding.autosync", "off"])
assert "首次引导做到一半" in AS.onboarding_prompt(AS.load_settings())   # content step still open
cli.main(["config-set", "onboarding.content", "skip"])
assert AS.onboarding_prompt(AS.load_settings()) == ""
assert cli.next_onboarding_step(_fresh, True) == "done"   # finished vaults stay done even with unscored items
print("ALL OK", tmp)
