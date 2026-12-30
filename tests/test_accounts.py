"""More than one X account: detection, duplicates, never mixing accounts, sites, schedules, a vault of its own.
No network: a fake X API that answers per account. Run: python3 tests/test_accounts.py"""
import json
import os
import re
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

from xbrain import accounts as A, brain, cli, cloud, normalize, site, tokenstore, x_api, sync as S  # noqa: E402
from xbrain.config import load_config, load_state, token_path, write_json  # noqa: E402

V = tmp / "vault"
USERS = {"42": {"id": "42", "username": "dixin", "name": "Dixin"},
         "77": {"id": "77", "username": "bob_b", "name": "Bob"},
         "99": {"id": "99", "username": "carol_c", "name": "Carol"}}
TOKEN_OWNER = {}          # access token -> X user id (who the token really belongs to)
CREDITS = {"left": True}


def post(pid, author="u1", text=None, **kw):
    p = {"id": str(pid), "text": text or f"post {pid}", "author_id": author, "created_at": "2026-11-1%dT10:00:00.000Z" % (int(pid) % 9),
         "conversation_id": str(pid), "public_metrics": {"like_count": 1, "retweet_count": 0, "quote_count": 0,
                                                         "reply_count": 0, "bookmark_count": 0}}
    p.update(kw)
    return p


BOOKMARKS = {"42": [post(i) for i in range(1100, 1060, -1)], "77": []}   # 40 posts of the main account


INCLUDES = {"users": [{"id": "u1", "username": "alice", "name": "Alice"}, {"id": "u9", "username": "orig", "name": "Orig"}],
            "tweets": [{"id": "500", "text": "the original", "author_id": "u9"}]}
looked_up = []


def current_uid():
    tok = tokenstore.load()
    if not tok:
        raise SystemExit("还没有登录 X")
    return TOKEN_OWNER[tok["access_token"]]


def fake_me():
    return USERS[current_uid()]


def fake_get(path, params=None, retries=5):
    if not CREDITS["left"]:
        raise x_api.XApiError(402, '{"title":"CreditsDepleted"}')
    if "search" in path:
        return {"data": []}
    if path == "/2/tweets":
        ids = params["ids"].split(",")
        looked_up.extend(ids)
        page = {p["id"]: p for l in BOOKMARKS.values() for p in l if p["id"] in ids}
        return {"data": list(page.values()), "includes": INCLUDES}
    uid = path.split("/users/")[1].split("/")[0]
    assert uid == current_uid(), "bookmarks are only read with the account's own token"
    start = int((params or {}).get("pagination_token") or 0)
    size = int(params["max_results"])
    res = {"data": BOOKMARKS[uid][start:start + size], "meta": {}}
    if start + size < len(BOOKMARKS[uid]):
        res["meta"]["next_token"] = str(start + size)
    return res


def login_as(uid, wanted=None):
    """What `xbrain x-login` does after the browser step: check whose token it is, then save it in that account's slot."""
    tok = {"access_token": f"tok-{uid}-{len(TOKEN_OWNER)}", "refresh_token": "r", "client_id": "cid",
           "obtained_at": 10 ** 10, "expires_in": 7200}
    TOKEN_OWNER[tok["access_token"]] = uid
    r = A.identify(V, uid=uid, handle=USERS[uid]["username"], wanted=wanted)
    tokenstore.save(tok, r["account"], V)
    return r


x_api.get = fake_get
x_api.me = fake_me
S.download_media = lambda b, root=None: []


def run_cli(*args):
    try:
        cli.main(list(args))
        return 0
    except SystemExit as e:
        return e.code if isinstance(e.code, int) else 1


def capture(name, uid, records):
    f = tmp / f"cyberbrain-bookmarks-{name}.json"
    u = USERS[uid]
    f.write_text(json.dumps({"cyberbrain_capture": 2, "viewer": {"id": uid, "handle": u["username"]}, "data": records}))
    return f


def gql(pid, text, quoted=None):
    r = {"rest_id": str(pid), "core": {"user_results": {"result": {"core": {"screen_name": "alice", "name": "Alice"}}}},
         "legacy": {"full_text": text, "created_at": "Wed Nov 11 10:00:00 +0000 2026", "favorite_count": 3}}
    if quoted:
        r["quoted_status_result"] = {"result": gql(quoted, "the original")}
    return r


# ---------- 0. a vault with one account, as every vault was before ----------
cli.main(["init", "--vault", str(V), "--client-id", "cid"])
login_as("42")
assert A.primary(V)["handle"] == "dixin" and A.primary(V)["id"] == "42"
S.sync(full=True)
st = load_state(V)
assert len(st["known"]) == 40 and all("accounts" not in e for e in st["known"].values()), "one account: old format kept"
cfg = load_config(V)
cfg["onboarding"] = {"full_sync": "done", "topics": "done", "site": "done", "cloud": "on", "content": "done"}
cli.save_config(cfg, V)
cloud.set_schedule(V, "23:30", weekly=True, enabled=True)
assert cloud.butler_memory(V)["full_sync_done"]
assert len(A.all_accounts(V)) == 1

# ---------- 1. a second account shows up: detected, nothing imported, nothing mixed ----------
# 1a. browser capture logged in as another account, without saying which account it is for
b_records = [gql(1100, "post 1100"),                 # the same post the main account bookmarked: a duplicate
             gql(1099, "post 1099"),                 # another duplicate
             gql(2001, "bob quotes the original", quoted=500),   # quotes post 500
             gql(2002, "bob's own find")]
f = capture("bob", "77", b_records)
code = run_cli("import-capture", str(f))
assert code == 3, "a capture from an unknown account is refused until the user decides"
assert len(load_state(V)["known"]) == 40 and not (V / ".xbrain").joinpath("never").exists()
b = A.find(V, "bob_b")
assert b and b["role"] == "extra" and b["status"] == "pending" and b["id"] == "77"
assert A.next_step(V, b) == "merge" and A.nth(V, b) == 2
assert "第二个" in A.detected_message(V, b, 2) and "@dixin" in A.detected_message(V, b, 2)
m = cloud.butler_memory(V)
assert m["account_setup"]["handle"] == "bob_b" and m["account_setup"]["next_step"] == "merge", m
assert any("主账号绝不重做全量" in r for r in m["rules"]) and any("不要从头问" in r for r in m["rules"]), m["rules"]
assert m["full_sync_done"] and m["mode"] == "returning", "the main account is still done: never a full import again"

# 1b. x-login detection: a login of the main account stays the main account; asking for "new" with it is refused
assert login_as("42")["account"]["role"] == "primary"
try:
    login_as("42", wanted="new")
    raise AssertionError("logging in the main account as a new one must be refused")
except SystemExit as e:
    assert "还是主账号" in str(e.code)
try:
    login_as("99", wanted="bob_b")
    raise AssertionError("authorizing another account than the one asked for must be refused")
except SystemExit as e:
    assert "不是 @bob_b" in str(e.code)
assert A.find(V, "carol_c") is None, "a refused login registers nothing"
assert tokenstore.load(A.find(V, "bob_b"), V) is None, "the main token is never handed to another account"

# ---------- 2. the user's choices, step by step ----------
assert run_cli("accounts", "set", "bob_b", "--merge", "merge") == 0
assert A.next_step(V, A.find(V, "bob_b")) == "site"
assert run_cli("accounts", "set", "bob_b", "--site", "shared") == 0
assert A.next_step(V, A.find(V, "bob_b")) == "full"
assert run_cli("accounts", "set", "bob_b", "--full", "yes") == 0
assert A.next_step(V, A.find(V, "bob_b")) == "import"
# a capture of the wrong account for bob_b is refused
wrong = capture("wrong", "42", [gql(3001, "x")])
try:
    cli.main(["import-capture", str(wrong), "--account", "bob_b"])
    raise AssertionError("a capture of @dixin must not be imported as @bob_b")
except SystemExit as e:
    assert "不是 @bob_b" in str(e.code)
assert "3001" not in load_state(V)["known"]

# the right capture: duplicates merged, quotes and retweets of the same original stay separate
f = capture("bob2", "77", b_records)
assert run_cli("import-capture", str(f), "--account", "bob_b") == 0
st = load_state(V)
assert len(st["known"]) == 42, "two new posts, two duplicates stored once"
assert set(st["known"]["1100"]["accounts"]) == {"42", "77"} and set(st["known"]["1099"]["accounts"]) == {"42", "77"}
assert st["known"]["2001"]["accounts"] == ["77"] and "accounts" not in st["known"]["1098"], "old entries untouched"
assert A.owns(st["known"]["1098"], A.primary(V)) and not A.owns(st["known"]["1098"], A.find(V, "bob_b"))
assert A.find(V, "bob_b")["imported"] == "done"
assert A.next_step(V, A.find(V, "bob_b")) == "login", "the full import is done, daily sync still needs bob_b's authorization"

# ---------- 3. bob_b authorizes; daily sync per account ----------
r = login_as("77")
assert r["account"]["handle"] == "bob_b" and not r["new_account_detected"]
assert tokenstore.load(A.primary(V), V)["access_token"].startswith("tok-42"), "the main token is not replaced"
assert tokenstore.load(A.find(V, "bob_b"), V)["access_token"].startswith("tok-77")
assert A.next_step(V, A.find(V, "bob_b")) == "cloud_token"     # the cloud is on: its token must reach the vault
cli.main(["cloud-token", "--account", "bob_b"])
assert (V / ".xbrain/tokens/77.enc").exists(), "bob_b's token sits next to the main one, encrypted with the same key"
assert A.next_step(V, A.find(V, "bob_b")) == "scoring"

# bob_b's API list starts with 35 posts the main account already has: a per-account stop rule must not stop on them
BOOKMARKS["77"] = [post(2100, text="bob new")] + [post(i) for i in range(1097, 1062, -1)] + \
                  [post(2001, text="bob quotes the original", referenced_tweets=[{"type": "quoted", "id": "500"}]),
                   post(2002, text="bob's own find")]
looked_up.clear()
r = S.sync(account="bob_b")
assert r["new"] == 1 and r["already_in_vault"] == 35 and r["account"] == "77", r
assert looked_up == ["2100"], "posts the vault already has from the other account are not paid for again"
st = load_state(V)
assert set(st["known"]["1070"]["accounts"]) == {"42", "77"} and st["known"]["2100"]["accounts"] == ["77"]
assert st["order"][0] == "2100"
# again: nothing new, stops after 30 known for bob_b
r = S.sync(account="bob_b")
assert r["new"] == 0 and r["already_in_vault"] == 0 and r["pages"] == 1, r
# the main account bookmarks bob_b's find too: merged, not stored twice; the main one's stop rule is its own
BOOKMARKS["42"].insert(0, post(2002, text="bob's own find"))
BOOKMARKS["42"].insert(0, post(1200, text="dixin new"))
r = S.sync()
assert r["new"] == 1 and r["already_in_vault"] == 1, r
st = load_state(V)
assert set(st["known"]["2002"]["accounts"]) == {"77", "42"} and st["known"]["1200"]["accounts"] == ["42"]

# never mixed: if bob_b's saved token turns out to be the main account's, nothing is written
before = json.dumps(load_state(V)["known"], sort_keys=True)
bad = {"access_token": "tok-42-swapped", "refresh_token": "r", "client_id": "cid", "obtained_at": 10 ** 10, "expires_in": 7200}
TOKEN_OWNER[bad["access_token"]] = "42"
good_b = tokenstore.load(A.find(V, "bob_b"), V)
tokenstore.save(bad, A.find(V, "bob_b"), V)
BOOKMARKS["42"].insert(0, post(1300))
try:
    S.sync(account="bob_b")
    raise AssertionError("syncing bob_b with the main account's token must stop")
except S.WrongAccount as e:
    assert "不是 @bob_b" in str(e.code)
assert json.dumps(load_state(V)["known"], sort_keys=True) == before
BOOKMARKS["42"].pop(0)
tokenstore.save(good_b, A.find(V, "bob_b"), V)

# ---------- 4. notes and the learning site ----------
for pid in load_state(V)["known"]:
    brain.set_judgment(pid, {"title": f"t{pid}", "summary": "s", "topic": "AI Agent 与工程", "learn_type": "实操教程",
                             "scores": {"density": 15, "scarcity": 15, "reuse": 10, "logic": 10, "fit": 20},
                             "comments": {}, "toxic": [], "concepts": [], "outdated": False}, V)
assert A.next_step(V, A.find(V, "bob_b")) == "schedule"
cli.main(["build"])
note = next(V.glob("01_Sources/X收藏/*/t1100*.md")).read_text()
assert 'bookmarked_by: ["@dixin", "@bob_b"]' in note, note[:400]


def site_data(p):
    html = p.read_text()
    return json.loads(html.split('<script id="data" type="application/json">')[1].split("</script>")[0])


d = site_data(V / "03_Output/site/index.html")
assert d["accounts"] == ["dixin", "bob_b"] and "@dixin、@bob_b" in d["meta"]
ids = {r["id"]: r for r in d["items"]}
assert len(ids) == len(load_state(V)["known"]), "one card per post, duplicates once"
assert set(ids["1100"]["accounts"]) == {"dixin", "bob_b"} and ids["2100"]["accounts"] == ["bob_b"]
tpl = (ROOT / "templates/site/index.html").read_text()
assert 'id="f-account"' in tpl and "都收藏了" in tpl

# its own site: the main site keeps the main account's posts (and the shared ones), bob_b gets a folder
cli.main(["accounts", "set", "bob_b", "--site", "own"])
main = site_data(V / "03_Output/site/index.html")
own = site_data(V / "03_Output/site/bob_b/index.html")
mids, oids = {r["id"] for r in main["items"]}, {r["id"] for r in own["items"]}
assert "2100" not in mids and "1100" in mids and "2002" in mids, "bob_b's own finds leave the main site, shared ones stay"
assert "2100" in oids and "1100" in oids and "1200" not in oids, oids
assert own["accounts"] == [] and "@bob_b 的" in own["meta"]
assert site.site_paths(V) == ["03_Output/site/index.html", "03_Output/site/bob_b/index.html"]
write_json(V / "01_Sources/X收藏/_raw/posts/2100.json",
           dict(json.loads((V / "01_Sources/X收藏/_raw/posts/2100.json").read_text()),
                media=[{"media_key": "k1", "type": "photo", "url": "https://x/p.jpg"}],
                local_media=["01_Sources/X收藏/_raw/media/2100/00_k1.jpg"]))
cli.main(["build"])
own = site_data(V / "03_Output/site/bob_b/index.html")
src = next(r for r in own["items"] if r["id"] == "2100")["media"][0]["src"]
assert src == "../../../01_Sources/X收藏/_raw/media/2100/00_k1.jpg", src
cli.main(["accounts", "set", "bob_b", "--site", "shared"])

# ---------- 5. the nightly cloud task ----------
subprocess.run(["git", "init", "-q", "-b", "main"], cwd=V, check=True)
cli.main(["accounts", "set", "bob_b", "--schedule", "with_main"])
b = A.find(V, "bob_b")
assert b["status"] == "active" and A.next_step(V, b) == "done", (b, A.next_step(V, b))
assert [a.get("handle") for a in cloud.accounts_to_sync(V)] == ["dixin", "bob_b"]
assert "@dixin、@bob_b" in cloud.cloud_prompt(V) and "cloud-run`" in cloud.cloud_prompt(V)
assert "{{" not in cloud.cloud_prompt(V)
BOOKMARKS["42"].insert(0, post(1400))
BOOKMARKS["77"].insert(0, post(2200))
BOOKMARKS["77"].insert(0, post(1400))           # both bookmarked 1400 tonight
rec = cloud.cloud_run(V)
assert rec["new"] == 2 and not rec.get("error"), rec
per = {a["handle"]: a for a in rec["accounts"]}
assert per["dixin"]["new"] == 1 and per["bob_b"]["new"] == 1 and per["bob_b"]["already_in_vault"] == 1, per
rep = cloud.report(V, rec)
assert "@bob_b：新增 1 条" in rep and "没有重复存" in rep, rep
assert "dixin 1" in cloud.summary_line(V, rec) and "bob_b 1" in cloud.summary_line(V, rec)
# one account failing never stops the other
saved = tokenstore.load(A.find(V, "bob_b"), V)
tokenstore.slots(A.find(V, "bob_b"), V)["local"].unlink()
(V / ".xbrain/tokens/77.enc").unlink()
BOOKMARKS["42"].insert(0, post(1500))
rec = cloud.cloud_run(V)
per = {a["handle"]: a for a in rec["accounts"]}
assert per["dixin"]["new"] == 1 and per["bob_b"].get("error") and not rec.get("error") and rec["account_errors"], rec
assert "出错了" in cloud.report(V, rec)
tokenstore.save(saved, A.find(V, "bob_b"), V)
# X credits are shared by the X app: once used up, no account is called again
CREDITS["left"] = False
rec = cloud.cloud_run(V)
assert rec["credits_depleted"] and all(a.get("credits_depleted") for a in rec["accounts"]), rec
CREDITS["left"] = True
# a sync time of its own: the main task skips it, its own task syncs only it and makes no weekly issue
c = cloud.set_schedule(V, "07:00", account="bob_b", trigger_id="trig_b", enabled=True)
assert c["schedule"] == "own" and A.find(V, "bob_b")["cloud"]["trigger_id"] == "trig_b"
assert [a.get("handle") for a in cloud.accounts_to_sync(V)] == ["dixin"]
p = cloud.cloud_prompt(V, account="bob_b")
assert "cloud-run --account bob_b" in p and "只同步 X 账号 @bob_b" in p and "{{" not in p
BOOKMARKS["77"].insert(0, post(2300))
BOOKMARKS["42"].insert(0, post(1600))
rec = cloud.cloud_run(V, account="bob_b")
assert rec["new"] == 1 and [a["handle"] for a in rec["accounts"]] == ["bob_b"] and "weekly_issue" not in rec, rec
assert "1600" not in load_state(V)["known"]
assert cloud.summary_line(V, rec).split(" ", 2)[2].startswith("@bob_b 新增 1 条"), cloud.summary_line(V, rec)
cli.main(["accounts", "set", "bob_b", "--schedule", "with_main"])

# ---------- 6. a third account in a vault of its own ----------
r = login_as("99")
assert r["new_account_detected"] and r["nth"] == 3 and "第三个" in A.detected_message(V, r["account"], 3)
cli.main(["accounts", "set", "carol_c", "--merge", "separate"])
c3 = A.find(V, "carol_c")
assert A.next_step(V, c3) == "split"
out = A.split(V, c3, tmp / "vault-carol")
NV = Path(out["vault"])
assert out["token_moved"] and A.find(V, "carol_c")["status"] == "separate"
assert A.primary(NV)["handle"] == "carol_c" and A.primary(NV)["id"] == "99" and load_config(NV)["x"]["client_id"] == "cid"
assert not load_state(NV)["known"] and cloud.butler_memory(NV)["mode"] == "first_time", "its own full onboarding"
assert tokenstore.load(A.primary(NV), NV)["access_token"].startswith("tok-99")
assert tokenstore.load(A.primary(V), V)["access_token"].startswith("tok-42"), "the main vault keeps its own token"
assert cloud.launch_label(NV) != cloud.launch_label(V) == "com.cyberbrain.pull"
assert [v["path"] for v in A.known_vaults()] == [str(V.resolve()), str(NV.resolve())] and A.known_vaults()[0]["main"]
try:
    S.sync(account="carol_c", root=V)
    raise AssertionError("an account with a vault of its own is not synced into the main vault")
except SystemExit as e:
    assert "单独的库" in str(e.code)
assert [a.get("handle") for a in cloud.accounts_to_sync(V)] == ["dixin", "bob_b"]
os.environ["XBRAIN_VAULT"] = str(NV)
BOOKMARKS["99"] = [post(9001)]
S.sync(full=True, root=NV)
assert list(load_state(NV)["known"]) == ["9001"] and "9001" not in load_state(V)["known"]
assert cloud.butler_memory(NV)["other_vaults"][0]["path"] == str(V.resolve())
os.environ["XBRAIN_VAULT"] = str(V)
# a capture of carol_c's bookmarks in the main vault is refused: they belong to her own vault
try:
    cli.main(["import-capture", str(capture("carol", "99", [gql(9002, "c")])), "--account", "carol_c"])
    raise AssertionError("carol_c has her own vault")
except SystemExit as e:
    assert "单独的库" in str(e.code)

# ---------- 7. the 管家's instructions cover the flow ----------
skill = (ROOT / "skills/xbrain/SKILL.md").read_text()
for must in ["## 连接另一个 X 账号", "accounts set", "--merge", "--site", "--full", "--schedule",
             "import-capture", "--account", "x-login --account new", "accounts split", "cloud-prompt --account",
             "同一条推文", "不算重复", "account_setup"]:
    assert must in skill, must
assert "viewer" in (ROOT / "scripts/browser/capture_bookmarks.js").read_text()

print("ACCOUNTS OK", tmp)
