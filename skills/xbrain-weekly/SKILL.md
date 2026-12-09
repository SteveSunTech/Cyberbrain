---
name: xbrain-weekly
description: 把本周最有价值的 X 收藏做成一期好看的周刊（HTML）。用户要周刊、每周精选、本周回顾，或周刊定时任务触发时使用。
---

# 周刊

1. `$XB weekly-data --days 7 --top 8` 取本周新增收藏里评分最高的条目（JSON）。少于 3 条就告诉用户本周素材不够，问要不要扩到 14 天。
2. 选 4–6 条，S 级优先。每条 `$XB show <id>` 读原文，不要只看摘要写。
3. 写周刊规格文件 `30_outputs/weekly/<YYYY>-W<周数>.json`：

```json
{
  "issue": "X 收藏周刊 · 2026 第 49 期",
  "title": "一句话点出本周主线，不超过 24 字",
  "intro": "2–3 句：这周收藏里最值得注意的趋势",
  "items": [
    {"id": "…", "author": "handle", "url": "…",
     "headline": "这条的核心观点，写成判断句",
     "why": "为什么值得读，和 Dixin 在做的事有什么关系，2–3 句",
     "takeaways": ["可以直接拿走的要点 1", "要点 2", "要点 3"]}
  ],
  "closing": "一句收尾：下周想继续追的问题"
}
```

4. `$XB weekly-render 30_outputs/weekly/<文件>.json` 生成同名 HTML。
5. 写作风格遵守 xbrain-post 技能里的"去 AI 味"规则。
6. 告诉用户文件路径，`$XB log weekly "<期号>"`。
