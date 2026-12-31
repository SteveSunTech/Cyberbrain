---
name: xbrain-daily
description: Cyberbrain 每日定时任务：增量同步 X 收藏、评分、局部沉淀进 wiki、重建网站、写日志。由 Claude Desktop 的本地定时任务每天调用，也可以手动说"跑一次每日同步"。
---

# 每日同步（全流程）

在库根目录（`~/Documents/Cyberbrain`）运行。`$XB` = `python3 ~/projects/Cyberbrain/scripts/xbrain_cli.py`。
先读库根的 `AI-START.md` 和 `AGENTS.md`，规则以那里为准。

## 护栏
- 不安装任何东西，不删除文件，不 push 代码，不发布到任何平台。
- 不碰任何 `## 我的笔记`，不删 Dixin 写的句子；wiki 只做局部增改。
- 遇到需要新权限、登录或付费的情况（例如 X token 失效、402/403），停下，只写日志，不尝试绕过。
- 如果今天已经跑过（`04_System/log.md` 里今天有 `daily done`），只报告一句然后结束。

## 有人在对话里的时候
用户在对话里要同步：不走下面的步骤，按 xbrain 技能的「手动同步」做，先问用 X API 还是浏览器。下面的步骤只给无人值守的定时任务用，只走 X API。

## 步骤
1. `$XB sync`（增量，不加 `--full`）。它会从上次同步的位置一直翻到连续遇到已知收藏为止，不会漏。记下 `new` 和 `reached_end`。
2. `$XB media`，补下载失败的媒体。
3. 有新收藏：按 `xbrain-score` 技能给 `$XB pending` 里的每一条评分（一批 10 条，`$XB judge --file`）。超过 50 条时，按 `xbrain-score` 的说明分给 xbrain-scorer 子代理并行。
4. 新的 B 级以上、未过时的收藏：按 `xbrain-ingest` 技能的"入库"做局部沉淀，回填 `concepts`。发现好选题就进 `03_Output/00_选题库/`（status: 待判断）。
5. `$XB build`。如果它提示有手改过的来源笔记被跳过，记进总结，不处理。
6. `$XB log daily "done new=<n> S=<> A=<> B=<> C=<> wiki_pages_touched=<n> skipped_hand_edited=<n>"`。
7. 最后用三五句话总结：新增几条、各等级几条、最值得看的 1–3 条（标题 + 一句话）、wiki 改了哪些页、有没有问题需要 Dixin 处理。

## 什么时候没有新收藏
`new=0` 时跳过 3、4，照常 build 和写日志，总结一句"今天没有新收藏"。
