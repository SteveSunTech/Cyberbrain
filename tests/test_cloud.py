"""Cloud daily sync -> GitHub -> Mac pull, and the 管家's memory. No network: fake X API, fake GitHub,
a local bare git repo stands in for the user's GitHub vault repo. Run: python3 tests/test_cloud.py"""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
tmp = Path(tempfile.mkdtemp())
os.environ["XBRAIN_VAULT"] = str(tmp / "vault")
os.environ["XDG_CONFIG_HOME"] = str(tmp / "cfg")
os.environ.pop("XBRAIN_TOKEN_KEY", None)
os.environ.update(GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")

from xbrain import cli, cloud, tokenstore, videos, x_api, sync as S, brain  # noqa: E402
from xbrain.config import load_config, load_state, write_json, token_path  # noqa: E402

V = tmp / "vault"


def git(cwd, *a):
    return subprocess.run(["git", *a], cwd=cwd, capture_output=True, text=True, check=True).stdout


def post(i):
    return {"id": str(5000 + i), "text": f"cloud post {i}", "author_id": "u1", "created_at": "2026-12-1%dT10:00:00.000Z" % (i % 9),
            "conversation_id": str(5000 + i), "public_metrics": {"like_count": i, "retweet_count": 0, "quote_count": 0,
                                                                 "reply_count": 0, "bookmark_count": 0}}


BOOKMARKS = [post(i) for i in range(5, 0, -1)]
CREDITS = {"left": True}


def fake_get(path, params=None, retries=5):
    if not CREDITS["left"]:
        raise x_api.XApiError(402, '{"title":"CreditsDepleted"}')
    if "search" in path:
        return {"data": []}
    if path == "/2/tweets":
        return {"data": [p for p in BOOKMARKS if p["id"] in params["ids"].split(",")],
                "includes": {"users": [{"id": "u1", "username": "alice", "name": "Alice"}]}}
    return {"data": BOOKMARKS, "includes": {"users": [{"id": "u1", "username": "alice", "name": "Alice"}]}, "meta": {}}


x_api.get = fake_get
x_api.me = lambda: {"id": "42", "username": "dixin"}
S.download_media = lambda b, root=None: []

# ---------- 1. the 管家's memory: never offer the full import again ----------
assert cloud.butler_memory(V)["mode"] == "first_time"
cli.main(["init", "--vault", str(V)])
m = cloud.butler_memory(V)
assert m["mode"] == "first_time" and not m["full_sync_done"] and m["onboarding_step"] == "full_sync", m
S.sync(full=True)
m = cloud.butler_memory(V)
# bookmarks are in, even without the onboarding flag (Dixin's real vault never set it): full import counts as done
assert m["full_sync_done"] and m["onboarding_step"] != "full_sync" and m["mode"] == "resume_setup", m
assert any("不要再做全量同步" in r for r in m["rules"]), m["rules"]
for step_flags in [{}, {"content": "done"}, {"autosync": "on"}, {"cloud": "off"}]:
    cfg = load_config(V)
    cfg["onboarding"] = step_flags
    cli.save_config(cfg, V)
    assert cli.next_onboarding_step(V, True) != "full_sync", step_flags
    assert cloud.butler_memory(V)["full_sync_done"], step_flags
# Dixin's real state: onboarding.autosync on + content done, no full_sync flag, cloud not set up yet
cfg = load_config(V)
cfg["onboarding"] = {"autosync": "on", "content": "done"}
cli.save_config(cfg, V)
m = cloud.butler_memory(V)
assert m["mode"] == "returning" and m["onboarding_step"] == "done", m
assert any("先讲" in r for r in m["rules"]) and any("云端定时同步还没设置" in r for r in m["rules"]), m["rules"]
# the skill reads the memory first and obeys the hard rule
skill = (ROOT / "skills/xbrain/SKILL.md").read_text()
assert "`$XB memory`" in skill and "绝不做、也不建议做全量同步" in skill
assert "disable-model-invocation: true" in skill.split("---")[1], "the 管家 only appears on /xbrain"
assert "一定要问，不能自己定时间" in skill and "23:30" not in skill.split("AskUserQuestion（**一定要问")[0].split("### 第 6 步")[1]
# no hooks: other conversations are never interrupted
hooks = json.loads((ROOT / "hooks/hooks.json").read_text())
assert hooks["hooks"] == {}, hooks

# ---------- 2. the shared, encrypted X token ----------
key = "k" * 43
blob = tokenstore.encrypt({"access_token": "a", "refresh_token": "r1"}, key)
assert tokenstore.decrypt(blob, key)["refresh_token"] == "r1"
for bad in [lambda: tokenstore.decrypt(blob, "wrong"),
            lambda: tokenstore.decrypt(blob.replace(json.loads(blob)["blob"][-6:], "AAAAAA"), key)]:
    try:
        bad()
        raise AssertionError("tampered token or wrong key must fail")
    except ValueError:
        pass
write_json(token_path(), {"access_token": "a", "refresh_token": "r1", "client_id": "c", "obtained_at": 0, "expires_in": 0},
           private=True)
r = tokenstore.export_to_vault(V)
assert (V / ".xbrain/x_token.enc").exists() and "refresh_token" not in (V / ".xbrain/x_token.enc").read_text()
# cloud: key from the environment, token from the vault; a refresh writes the new (rotated) token back into the vault
os.environ["XBRAIN_TOKEN_KEY"] = tokenstore.key_path().read_text()
token_path().unlink()
x_api._post_form = lambda url, data, cid: {"access_token": "a2", "refresh_token": "r2", "expires_in": 7200}
assert x_api._token()["access_token"] == "a2"
assert tokenstore.decrypt((V / ".xbrain/x_token.enc").read_text(), os.environ["XBRAIN_TOKEN_KEY"])["refresh_token"] == "r2"
assert not token_path().exists(), "the cloud keeps no token outside the vault"
del os.environ["XBRAIN_TOKEN_KEY"]

# ---------- 3. git: images in, videos out ----------
remote = tmp / "remote.git"
git(tmp, "init", "--bare", "-b", "main", str(remote))
(V / ".gitignore").write_text(".DS_Store\n# Cyberbrain backup: text only\n01_Sources/X收藏/_raw/media/\n")   # an old text-only vault
cli.main(["backup", "--setup", "--remote", str(remote)])
gi = (V / ".gitignore").read_text()
assert "01_Sources/X收藏/_raw/media/\n" not in gi and "*.mp4" in gi, gi
media = V / "01_Sources/X收藏/_raw/media/5005"
media.mkdir(parents=True)
(media / "00_a.jpg").write_bytes(b"jpg")
(media / "01_b.mp4").write_bytes(b"mp4" * 100)
cli.main(["backup"])
files = git(V, "ls-files")
assert "00_a.jpg" in files and "01_b.mp4" not in files, files

# ---------- 4. videos as release attachments (fake GitHub) ----------
class FakeGH:
    def __init__(self):
        self.rel, self.files = [], {}

    def releases(self):
        return self.rel

    def create_release(self, tag):
        r = {"id": len(self.rel) + 1, "tag_name": tag, "upload_url": "https://uploads.example/x{?name}", "assets": []}
        self.rel.append(r)
        return r

    def assets(self, rid):
        return next(r for r in self.rel if r["id"] == rid)["assets"]

    def upload(self, url, name, path):
        a = {"id": 100 + len(self.files), "name": name}
        self.files[a["id"]] = path.read_bytes()
        self.rel[-1]["assets"].append(a)
        return a

    def download(self, aid, dest):
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(self.files[aid])


gh = FakeGH()
r = videos.push(V, gh)
assert r["uploaded"] == 1 and gh.rel[0]["tag_name"] == "videos-001", r
assert videos.push(V, gh)["uploaded"] == 0, "re-running uploads nothing twice"
man = videos.load_manifest(V)
assert list(man) == ["01_Sources/X收藏/_raw/media/5005/01_b.mp4"]
assert videos.asset_name("01_Sources/X收藏/_raw/media/5005/01_b.mp4") == "5005_01_b.mp4"
(media / "01_b.mp4").unlink()
assert videos.pull(V, gh)["downloaded"] == 1 and (media / "01_b.mp4").read_bytes() == b"mp4" * 100
videos.ASSETS_PER_RELEASE = 1
(media / "02_c.mp4").write_bytes(b"c")
videos.push(V, gh)
assert [x["tag_name"] for x in gh.rel] == ["videos-001", "videos-002"], "a full release rolls over to the next"
videos.ASSETS_PER_RELEASE = 900
assert videos.repo_slug(V) is None   # a local bare remote is not GitHub
subprocess.run(["git", "remote", "set-url", "origin", "https://github.com/someone/Cyberbrain-vault.git"], cwd=V, check=True)
assert videos.repo_slug(V) == "someone/Cyberbrain-vault"
subprocess.run(["git", "remote", "set-url", "origin", str(remote)], cwd=V, check=True)

# ---------- 5. the nightly cloud run ----------
cloud.set_schedule(V, "23:30", weekly=True, enabled=True)
c = load_config(V)["cloud"]
assert c["time"] == "23:30" and c["cron"].endswith("* * *") and c["enabled"], c
h, mnt = c["utc"].split(":")
assert c["cron"] == f"{int(mnt)} {int(h)} * * *"
cli.main(["backup"])
BOOKMARKS[:0] = [post(7), post(6)]
rec = cloud.cloud_run(V)
assert rec["new"] == 2 and rec["pending"] == 7 and rec["pushed"] and not rec.get("error"), rec
steps = cloud.next_steps(rec)
assert "7 条没评分" in steps and f"cloud-finish --run {rec['id']}" in steps, steps
assert git(remote, "log", "--oneline", "main").count("cloud sync") == 1
good = {"title": "标题", "summary": "一句话", "topic": "AI Agent 与工程", "learn_type": "实操教程",
        "scores": {"density": 18, "scarcity": 17, "reuse": 14, "logic": 13, "fit": 28}, "toxic": [], "comments": {}}
for i in range(1, 8):
    brain.set_judgment(str(5000 + i), dict(good, title=f"标题{i}"), V)
fin = cloud.cloud_finish(V, rec["id"])
assert fin["status"] == "done" and fin["pushed"], fin
log = (V / "04_System/同步日志.md").read_text()
assert "云端同步" in log and "新收藏：2 条" in log and "03_Output/site/index.html" in log, log
for text in [log, cloud.summary_line(V, fin), cloud.report(V, fin)]:
    assert "8080" not in text and "localhost" not in text, "no local server link after a sync"
# X credits used up: stop, no browser fallback, remind to top up; the next run (credits back) catches up
CREDITS["left"] = False
BOOKMARKS[:0] = [post(8)]
dep = cloud.cloud_run(V)
assert dep["credits_depleted"] and dep["new"] == 0 and not dep.get("error"), dep
assert "充值" in cloud.summary_line(V, dep) and "同步一下" in cloud.report(V, dep)
dep_fin = cloud.cloud_finish(V, dep["id"])
assert dep_fin["wiki_touched"] == [], "a rebuild that changes nothing lists no wiki pages (git, not file times)"
assert cloud.butler_memory(V)["credits_depleted"]
CREDITS["left"] = True
again = cloud.cloud_run(V)
assert again["new"] == 1 and not again.get("credits_depleted"), again
cloud.cloud_finish(V, again["id"])
assert not cloud.butler_memory(V)["credits_depleted"]

# Friday weekly: due once per Sat..Fri window when switched on, not before it was switched on
import datetime as dt  # noqa: E402
from zoneinfo import ZoneInfo  # noqa: E402
fri_night = dt.datetime(2026, 12, 18, 23, 30, tzinfo=ZoneInfo("America/Los_Angeles"))
cfg = load_config(V)
cfg["cloud"]["weekly_since"] = "2026-12-17"
cli.save_config(cfg, V)
due, w = cloud.weekly_due(V, fri_night)
assert due and w["from"] == "2026-12-12" and w["to"] == "2026-12-18", w
(V / "03_Output/03_周刊" / f"{w['issue']}.html").write_text("x")
assert not cloud.weekly_due(V, fri_night)[0], "an issue that exists is not made twice"
assert not cloud.weekly_due(V, dt.datetime(2026, 12, 11, 23, 30, tzinfo=ZoneInfo("America/Los_Angeles")))[0]

# ---------- 6. the Mac pulls it back ----------
mac = tmp / "mac-vault"
git(tmp, "clone", "-q", str(remote), str(mac))
os.environ["XBRAIN_VAULT"] = str(mac)
# the user writes in Obsidian on the Mac while the cloud works
note = next((mac / "01_Sources/X收藏").rglob("*.md"))
note.write_text(note.read_text() + "\n我自己的想法\n")
os.environ["XBRAIN_VAULT"] = str(V)
BOOKMARKS[:0] = [post(9)]
r9 = cloud.cloud_run(V)
cloud.cloud_finish(V, r9["id"])
os.environ["XBRAIN_VAULT"] = str(mac)
notified = []
cloud.notify = lambda title, text: notified.append(text) or True
videos.client = lambda root: (gh, "")
out = cloud.mac_pull(mac)
assert out["pull"]["ok"] and out["pull"]["changed"], out
assert "我自己的想法" in note.read_text(), "the user's own edits survive the pull"
assert (mac / "01_Sources/X收藏/_raw/media/5005/01_b.mp4").exists(), "videos come back from the release"
assert (mac / "03_Output/site/index.html").exists()
assert notified and "新增 1 条收藏" in notified[0] and "另有" in notified[0], notified
assert "我自己的想法" in git(remote, "show", "main:" + note.relative_to(mac).as_posix()), "the edit is pushed too"
assert cloud.mac_pull(mac).get("notified") is None, "each run is notified once"
# the 管家 then tells the runs it hasn't told yet, and only once
m = cloud.butler_memory(mac)
assert m["mode"] == "returning" and len(m["unreported_runs"]) >= 3, m
cli.main(["memory", "--mark-reported", ",".join(r["id"] for r in m["unreported_runs"])])
assert cloud.butler_memory(mac)["unreported_runs"] == []
# a video the cloud downloaded but could not upload: the Mac downloads it from X and stores it
b = json.loads((mac / "01_Sources/X收藏/_raw/posts/5009.json").read_text())
b["media"] = [{"media_key": "7_1", "type": "video"}]
b["local_media"] = ["01_Sources/X收藏/_raw/media/5009/00_7_1.mp4"]
(mac / "01_Sources/X收藏/_raw/posts/5009.json").write_text(json.dumps(b))


def fake_dl(bundle, root=None):
    d = Path(root) / "01_Sources/X收藏/_raw/media" / bundle["post"]["id"]
    d.mkdir(parents=True, exist_ok=True)
    (d / "00_7_1.mp4").write_bytes(b"v")
    return ["01_Sources/X收藏/_raw/media/5009/00_7_1.mp4"]


S.download_media = fake_dl
out = cloud.mac_pull(mac)
assert out["videos_up"]["uploaded"] == 1 and "01_Sources/X收藏/_raw/media/5009/00_7_1.mp4" in videos.load_manifest(mac), out

# self-check: a video that is only on GitHub is fine; one neither here nor there is a warning, not an error
from xbrain import check as CK  # noqa: E402
(mac / "01_Sources/X收藏/_raw/media/5005/01_b.mp4").unlink()
c = CK.run(mac)
assert not any("01_b.mp4" in e["detail"] for e in c["errors"] + c["warnings"]), c
b = json.loads((mac / "01_Sources/X收藏/_raw/posts/5008.json").read_text())
b["media"] = [{"media_key": "9_9", "type": "video"}]
b["local_media"] = ["01_Sources/X收藏/_raw/media/5008/00_9_9.mp4"]
(mac / "01_Sources/X收藏/_raw/posts/5008.json").write_text(json.dumps(b))
c = CK.run(mac)
assert not any("00_9_9" in e["detail"] for e in c["errors"]) and any("00_9_9" in w["detail"] for w in c["warnings"]), c

# LaunchAgent: runs at login and every hour, with the vault set; mac-setup turns the old autosync off
plist = cloud.launch_agent_plist(mac, "/usr/bin/python3")
assert "<key>RunAtLoad</key><true/>" in plist and "<integer>21600</integer>" in plist and "mac-pull" in plist and str(mac) in plist
only_boot = cloud.launch_agent_plist(mac, "/usr/bin/python3", hours=0)
assert "RunAtLoad" in only_boot and "StartInterval" not in only_boot, "0 = only at login"
assert "<integer>10800</integer>" in cloud.launch_agent_plist(mac, "/usr/bin/python3", hours=3)
r = cloud.mac_setup(mac, install=False, hours=12)
assert r["pull_hours"] == 12 and load_config(mac)["mac"]["pull_hours"] == 12
assert cloud.mac_setup(mac, install=False)["pull_hours"] == 12, "a re-install keeps the user's choice"
try:
    cloud.mac_setup(mac, install=False, hours=5)
    raise AssertionError("only the offered choices")
except SystemExit:
    pass
key_step = skill.split("   - 密钥：")[1].split("8. **定时任务**")[0]
assert key_step.index("pbcopy") < key_step.index("项目设置") and "**编辑**" in key_step and "**环境**" in key_step
step9 = skill.split("9. **Mac 自动拉回**")[1].split("10.")[0]
assert "一定要问" in step9 and "6 小时一次（推荐）" in step9 and "只在开机时拉" in step9
from xbrain import autosync as AS  # noqa: E402
AS.save_settings({"enabled": True, "weekly": True, "vault": str(mac)})
cloud.mac_setup(mac, install=False)
s = AS.load_settings()
assert not s["enabled"] and not s["weekly"], s

# the cloud prompt: X API only, push to main, no questions
p = cloud.cloud_prompt(V)
assert "cloud-run" in p and "cloud-finish" in p and "不要改用浏览器" in p and "main" in p and "不要提问" in p

# ---------- manual sync: X API, browser, or X API first and the browser when credits run out ----------
import contextlib  # noqa: E402
os.environ["XBRAIN_VAULT"] = str(V)
import io  # noqa: E402


def cli_out(*a):
    buf = io.StringIO()
    code = 0
    with contextlib.redirect_stdout(buf):
        try:
            cli.main(list(a))
        except SystemExit as e:
            code = e.code or 0
    return code, buf.getvalue()


assert cloud.manual_options(V)["options"] == ["browser"], "no X app set up: only the browser is offered"
assert "error" in cloud.manual_sync(V)
cfg = load_config(V)
cfg["x"]["client_id"] = "c"
cli.save_config(cfg, V)
assert cloud.manual_options(V)["options"][0] == "x_api_then_browser"
BOOKMARKS[:0] = [post(29)]
r = cloud.manual_sync(V)
assert r["new"] == 1 and not r["credits_depleted"] and r["backup"]["pushed"], r
CREDITS["left"] = False
BOOKMARKS[:0] = [post(31), post(30)]
r = cloud.manual_sync(V)
assert r["credits_depleted"] and r["new"] == 0 and r["browser_for"] and cloud.butler_memory(V)["credits_depleted"], r
# the browser part: the script gets the stored ids, stops at them, and new bookmarks land on top of the order
code, line = cli_out("capture-known")
assert line.startswith('window.__cyberbrain_known = ["5029", '), line


def cap(name, ids, **kw):
    f = tmp / f"{name}.json"
    f.write_text(json.dumps({"cyberbrain_capture": 2, "viewer": None, "incremental": True, **kw,
                             "data": [{"rest_id": i, "legacy": {"full_text": i, "created_at": "Wed Jan 07 10:00:00 +0000 2026"}} for i in ids]}))
    return str(f)


code, o = cli_out("import-capture", cap("part", ["5031"], reached_known=False, top_missed=[]))
assert code == 4 and "5031" not in load_state(V)["known"], "an incomplete capture is not imported: it would hide the gap"
code, o = cli_out("import-capture", cap("top", ["5030", "5029"], reached_known=True, top_missed=["5031"]))
assert code == 4 and "5030" not in load_state(V)["known"], o
code, o = cli_out("import-capture", cap("good", ["5031", "5030", "5029"], reached_known=True, top_missed=[]))
assert code == 0 and load_state(V)["order"][:3] == ["5031", "5030", "5029"], load_state(V)["order"][:5]
# topped up again: the next X sync finds nothing missing, and the 管家 stops saying the credits are out
CREDITS["left"] = True
r = cloud.manual_sync(V)
assert r["new"] == 0 and not cloud.butler_memory(V)["credits_depleted"], r
for text in ["manual-sync --check", "capture-known", "https://x.com/home", "自动充值", "先用 X API，没钱了再换浏览器"]:
    assert text in skill, text
assert "$0.001" not in skill and "不到 1 美元" not in skill

print("CLOUD OK", tmp)
