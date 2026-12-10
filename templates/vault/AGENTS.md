# AGENTS.md · 库的长期规则

这是 Dixin 的第二大脑：X 收藏和手动资料进来，AI 整理，Dixin 判断，最后产出内容。任何 Agent 在这个库里工作都遵守这份规则。规则可以和 Dixin 一起改，改完在 `04_System/log.md` 记一笔。

## 分工
- **脚本（xbrain）**做规则明确的事：同步、存原文、算分、查重名、生成来源笔记和网站。
- **Agent**做需要判断的事：评分分类、提炼知识、找选题、写稿。
- **Dixin**做决定：装什么、授权什么、发什么、删什么。

## 五层目录

| 层 | 目录 | 放什么 | 谁能写 |
| --- | --- | --- | --- |
| 0 收集箱 | `00_Inbox/` | 截图、聊天、临时想法、网页，还没判断放哪 | Dixin 随手丢；Agent 每周清理 |
| 1 原始资料 | `01_Sources/` | 原文和证据 | 见下 |
| 2 长期知识 | `02_Wiki/` | 提炼后可反复使用的东西 | Agent（和 Dixin） |
| 3 产出 | `03_Output/` | 选题、内容母版、平台稿、周刊、网站 | Agent + 脚本 |
| 4 系统 | `04_System/` | 索引、日志、写作风格、模板 | Agent 维护 index 和 log |

### 01_Sources
- `X收藏/_raw/`：X API 原样数据、浏览器导出、图片视频。**只有 xbrain 脚本能写，永不修改。**
- `X收藏/<年-月>/`：每条收藏一篇笔记，由 `xbrain build` 从原始数据和评分生成。笔记末尾的 `## 我的笔记` 是 Dixin 的地盘，build 原样保留，Agent 不碰。上面的生成区要改评分用 `xbrain judge`；Dixin 如果手改了生成区，build 会跳过这篇、保留他的版本并提示。
- `手动收藏/`：Dixin 自己存的文章、项目记录、AI 对话。保留原貌，Agent 不改写原文，只能在 frontmatter 里补 `source`、`author`、`date`。

### 02_Wiki
```
02_Wiki/
├─ topics/     主题总览，文件名和 taxonomy 主题一致（[[AI Agent 与工程]]）
├─ concepts/   概念（[[RAG]]、[[Context Engineering]]）
├─ methods/    方法和流程（[[Agent Eval 循环]]）
├─ entities/   人、公司、工具（[[Claude Code]]、[[Karpathy]]）
├─ projects/   Dixin 自己项目的经验和坑
├─ decisions/  重要决策及理由
└─ assets/     案例、金句、写作素材（每条带来源）
```
Wiki 不放整篇文章，只放可复用的判断、案例、方法、争议和可发展的选题。

### 03_Output
```
03_Output/
├─ 00_选题库/     每个选题一个文件，status: 待判断|待写|已成稿|已发布|暂停|不做
├─ 01_内容母版/   确认选题后的 Markdown 母版
├─ 02_平台发布/   小红书/ X/ LinkedIn/ 各平台改写版
├─ 03_周刊/       每周精选
├─ 99_运营复盘/   发布链接、数据、读者反馈
└─ site/          学习站 index.html（自动生成）
```

## 铁律：Dixin 写的字一个都不能丢

- 任何页面里的 `## 我的笔记` 一节只属于 Dixin，Agent 只读不改，不删不挪。
- 改 wiki 页只做局部增改：补要点、补来源、改明确过时的结论。不整页重写，不删 Dixin 加的句子；觉得他写的过时或有矛盾，写进 `争议与过时`，由他决定。
- 改之前先读整页；不确定某段是谁写的，就当作是 Dixin 写的。
- `00_Inbox/`、`01_Sources/手动收藏/`、`03_Output/01_内容母版/` 里 Dixin 写的正文，Agent 不改写。

## 铁律：文件名全库唯一，改旧不新建

写任何新 wiki 页之前，按顺序：
1. `xbrain find "<关键词 别名 英文名>"`，看有没有讲同一件事的页。
2. 有 → 改旧页：补要点（带来源链接）、补来源列表，需要时把新叫法加进 `aliases`。
3. 没有 → `xbrain namecheck "<文件名>"` 返回"可用"再新建。
4. 同一件事只能有一页。中英文名、缩写放 `aliases`。
5. 发现重复页：合并到更全的那页，把指向旧页的链接全部改过去，记日志。

## Wiki 页格式

```markdown
---
type: topic | concept | method | entity | project | decision | asset
aliases: [别名, English Name]
updated: 2026-12-09
---
# 页面名

一段话：这是什么，为什么对 Dixin 重要。

## 要点
- 要点……（[[来源笔记名]]）

## 争议与过时
- 互相矛盾的说法并列，标明哪条更新。

## 可写的选题
- ……

## 相关
[[…]] · [[…]]

## 来源
- [[来源笔记名]]

## 我的笔记
（Dixin 自己写，Agent 不碰）
```

## 提炼时要什么
不要只写摘要。从每份资料里找：长期可用的判断、有现场感的案例、能复用的方法、有争议或待验证的观点、可以发展的选题。每一项带来源，外部观点不写成 Dixin 的经历。

## 不要做
- 全量扫描整个库（先读 `04_System/index.md`，再 `xbrain find`）。
- 改写 `01_Sources` 里的原文。
- 遇到相似主题就新建页面。
- 写完稿不更新选题状态。
- 在别的目录另起一套结构。
- 删文件、批量改名、对外发布、覆盖原文：先问 Dixin。
- 把 API Key、Cookie、Token 写进 Markdown（它们在 `~/.config/xbrain/`，不进库）。

## 新流程先小规模验证
新规则或新流程：先 1 条，Dixin 看过再 10 条，最后才批量。

## Dixin 的方向（用于评分里的"个人匹配度"）
主：科技、技术、AI（Agent、RAG、编程、AI 工具与工作流）。辅：经济、投资、生活、健康。
正在学：agentic AI（RAG、loop、eval、harness、orchestration）。在做：小红书、X、LinkedIn、公众号等多平台内容。
