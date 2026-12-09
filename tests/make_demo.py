"""Build a demo vault with made-up sample bookmarks to preview the site. Data is fake."""
import os, sys, random, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
out = Path(sys.argv[1] if len(sys.argv) > 1 else tempfile.mkdtemp())
os.environ["XBRAIN_VAULT"] = str(out)
from xbrain import cli, brain, config
from xbrain.sync import bundle_path
cli.main(["init", "--vault", str(out)])
random.seed(7)
tax = brain.taxonomy(out)
samples = [
 ("用 Claude Code 搭一个能自己跑 eval 的 agent 循环", "作者把 agent 拆成计划、执行、评估三步，每轮用 20 条固定用例打分，分数不涨就回滚提示词。"),
 ("RAG 不如直接维护一份 wiki：Karpathy 的 LLM 知识库思路", "让模型持续改写一份 markdown wiki，比每次检索原文更省 token，也更容易发现矛盾。"),
 ("小红书 30 天从 0 到 1 万粉的选题表", "核心是固定 3 个栏目，每个栏目复用同一种封面和结构。"),
 ("我把 800 条收藏导进 Obsidian 后删掉了 60%", "大多数收藏是情绪价值，真正回看的不到两成。"),
 ("MCP 服务器入门：30 行代码接一个内部 API", "给出了最小可运行示例和三个常见报错。"),
 ("跑步心率区间到底怎么算", "用储备心率法，Zone 2 训练占八成。"),
 ("美股定投十年复盘", "定投收益主要来自最差的两年里没卖。"),
 ("一个提示词让 GPT 写出不像 AI 的文案", "删副词、删排比、加具体数字。"),
 ("湾区 staff 工程师面试真题 12 道", "系统设计题集中在限流、缓存一致性和多租户。"),
 ("AI 视频工作流：从脚本到成片 40 分钟", "Midjourney 出分镜，Runway 出镜头，剪映配字幕。"),
]
for i in range(60):
    pid = str(1900000000000000000 + i)
    t, s = samples[i % len(samples)]
    likes = random.randint(20, 30000)
    b = {"source": "api", "post": {"id": pid, "text": s + "\n\n" + "（示例正文）" * 20, "created_at": f"2026-{random.randint(2,12):02d}-{random.randint(1,28):02d}T08:00:00Z",
         "public_metrics": {"like_count": likes, "retweet_count": likes // 8, "quote_count": likes // 50, "bookmark_count": likes // 3, "reply_count": 0},
         "possibly_sensitive": i == 13},
         "author": {"username": random.choice(["karpathy_demo", "agent_builder", "growth_lab", "runner_jim", "quant_amy"]), "name": "Demo"},
         "media": [], "referenced": [], "thread": [{"id": "x", "text": "线程第二条示例"}] if i % 4 == 0 else []}
    config.write_json(bundle_path(pid, out), b)
    st = config.load_state(out); st["order"].append(pid); st["known"][pid] = {"first_seen": "2026-12-01"}; config.save_state(st, out)
    if i % 9 == 8:
        continue  # leave some unjudged
    sc = {"density": random.randint(6, 20), "scarcity": random.randint(3, 20), "reuse": random.randint(3, 15), "logic": random.randint(5, 15), "fit": random.randint(8, 30)}
    brain.set_judgment(pid, {"title": t, "summary": s, "topic": tax["topics"][[1,0,5,4,1,9,7,0,8,3][i % 10]]["name"],
        "learn_type": tax["learn_types"][i % len(tax["learn_types"])], "scores": sc,
        "comments": {k: "示例点评" for k in sc}, "toxic": [{"type": "soft_ad", "points": -15, "note": "结尾卖课"}] if i % 7 == 0 else [],
        "concepts": ["Agent Loop", "Eval"] if i % 10 == 0 else []}, out)
cli.main(["build"])
print(out)
