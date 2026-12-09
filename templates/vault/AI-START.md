# AI-START：每次从这里开始

1. 读 `AGENTS.md`（怎么做）和 `SOURCE_OF_TRUTH.md`（冲突时信谁）。
2. 读 `04_System/index.md`（知识地图），再读 `04_System/log.md` 最后 10 条（最近做过什么）。
3. 按任务找入口：

| 任务 | 从哪里开始 | 用什么 |
| --- | --- | --- |
| 同步 X 收藏 | `xbrain sync` | xbrain 技能 |
| 给新收藏评分分类 | `xbrain pending --show` | xbrain-score 技能 |
| 沉淀知识 | `01_Sources/` → `02_Wiki/` | xbrain-ingest 技能 |
| 处理收集箱 | `00_Inbox/` | xbrain-ingest 技能"处理 Inbox" |
| 找选题、写内容 | `03_Output/00_选题库/` | xbrain-post 技能 + `04_System/写作风格.md` |
| 周刊 | `xbrain weekly-data` | xbrain-weekly 技能 |
| 体检 | `02_Wiki/` | xbrain-ingest 技能"体检" |

4. 不要全量扫描整个库。先查 index，再用 `xbrain find` 定位。
