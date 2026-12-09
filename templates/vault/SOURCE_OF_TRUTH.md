# SOURCE_OF_TRUTH：冲突时信谁

| 事情 | 唯一真源 | 不要信 |
| --- | --- | --- |
| 库的规则 | `AGENTS.md` | 聊天记录里的旧说法、其他 md 里的零散规则 |
| 收藏原文 | `01_Sources/X收藏/_raw/`（API 原样数据） | 来源笔记里的文字（那是生成的） |
| 评分和分类 | `.xbrain/judgments/<id>.json` | 来源笔记 frontmatter（每次 build 重新生成） |
| 主题和"学什么"的可选值 | `.xbrain/taxonomy.json` | 自己发明的新分类 |
| 同步进度 | `.xbrain/sync_state.json` | 记忆、猜测 |
| 写作风格 | `04_System/写作风格.md` | 技能里的旧版本 |
| 选题状态 | `03_Output/00_选题库/` 里每个选题的 `status` | 聊天里说过"写过了" |
| 发布记录和数据 | `03_Output/99_运营复盘/` | 草稿箱状态（进草稿箱不等于已发布） |

规则更新后，旧规则直接删掉，不要留两份。改动记到 `04_System/log.md`。
