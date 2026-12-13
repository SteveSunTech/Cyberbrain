---
name: start
description: 手动唤起 赛博大脑-X收藏管家的首次引导或断点续做（/cyberbrain:start）。用户说"开始""开始设置 Cyberbrain""重新引导"时使用。
---

调用 cyberbrain:xbrain 技能，从「每次对话开始」执行：先跑 status，没完成引导就走「首次引导」（中途断过的从断点接着走），完成了就进入日常模式。如果用户之前选过"不用再提醒我"，先执行 `python3 <本技能目录>/../../scripts/xbrain_cli.py onboarding-snooze --off` 恢复提醒。
