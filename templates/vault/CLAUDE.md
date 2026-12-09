# 第二大脑 · 库规则（Schema）

这个文件是本库的"宪法"。Claude 每次在库里工作前先读它。规则可以和 Dixin 一起修改，改完在 log.md 记一笔。

## 四层目录

| 层 | 目录 | 谁写 | 规则 |
| --- | --- | --- | --- |
| 1 原始层 | `00_raw/` | 只有 xbrain 脚本 | 永不修改、永不删除。API 原样返回、浏览器导出、媒体文件都在这里。 |
| 2 来源层 | `10_sources/` | 只有 `xbrain build` | 每条收藏一篇笔记，由原始数据 + 评分自动生成。**不要手改**，改评分用 `xbrain judge`。 |
| 3 知识层 | `20_wiki/` | Claude（和 Dixin） | 概念、实体、主题、综述页。这一层是"大脑"，靠 [[双链]] 连成网。 |
| 4 产出层 | `30_outputs/` | Claude + 脚本 | 网站、周刊、各平台内容稿。 |

`20_wiki/` 子目录：
- `concepts/` 概念与方法（如 [[RAG]]、[[Context Engineering]]）
- `entities/` 人、公司、产品、工具（如 [[Claude Code]]、[[Karpathy]]）
- `topics/` 主题总览页，文件名和 taxonomy 里的主题名一致（如 [[AI Agent 与工程]]）
- `syntheses/` 跨来源的综述、对比、问答沉淀

根目录：`index.md`（总目录，查询时先读）、`log.md`（只追加的操作日志）、本文件。

## 铁律：文件名全库唯一，改旧不新建

写任何新 wiki 页之前，必须按顺序做：
1. `xbrain find "<关键词 别名 英文名>"` 搜一遍，看有没有讲同一件事的页。
2. 有 → **改旧页**：补充新观点、新来源链接，在"来源"段落加上新收藏的 [[链接]]。需要时把新叫法加进 `aliases`。
3. 没有 → `xbrain namecheck "<文件名>"` 确认全库无同名，再新建。
4. 同一个东西只能有一个页面。中英文名、缩写写进 `aliases`，不要另建页。
5. 发现重复页：合并到信息更全的那页，另一页删掉前把所有指向它的链接改过去，并在 log.md 记录。

## wiki 页格式

```markdown
---
type: concept | entity | topic | synthesis
aliases: [别名1, English Name]
updated: 2026-12-09
---
# 页面名

一段话说清楚这是什么、为什么重要。

## 要点
- 每条要点后面标来源：……（[[来源笔记名]]）

## 争议与过时
- 互相矛盾的说法并列写出来，标明哪条更新。

## 相关
[[相关概念]] · [[相关工具]]

## 来源
- [[来源笔记名]]
```

## 处理一条新收藏（ingest）

1. `xbrain pending --show` 读原文。
2. 按评分规则打分分类，写入 `xbrain judge`（见 xbrain-score 技能）。
3. C 级和标记 outdated 的收藏：只评分，不进 wiki。
4. B 级以上：找出 1–5 个值得沉淀的概念/实体，按"铁律"更新或新建 wiki 页，并把页名写进判断的 `concepts` 字段。
5. 更新对应的 `topics/<主题>.md`。
6. `xbrain build` 重建来源笔记和网站，`xbrain log ingest "<摘要>"`。

## 体检（lint，每周一次）

找出：矛盾说法、过时结论、没有入链的孤儿页、被多次提到却没有页面的概念、重复页。修完记日志。

## 主题与"学什么"

只能用 `.xbrain/taxonomy.json` 里已有的值。确实需要新主题时先问 Dixin，同意后 `xbrain taxonomy-add`。

## Dixin 的方向（用于"个人匹配度"）

主：科技、技术、AI（Agent、RAG、编程、AI 工具与工作流）。辅：经济、投资、生活、健康。
正在学：agentic AI（RAG、loop、eval、harness、orchestration）。在做：多平台内容创作。
