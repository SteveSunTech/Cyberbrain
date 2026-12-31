---
name: start
description: 手动唤起 赛博大脑-X收藏管家（/cyberbrain:start，和 /cyberbrain:xbrain 一样）。用户说"开始设置 Cyberbrain""重新引导"时使用。
disable-model-invocation: true
---

调用 cyberbrain:xbrain 技能，从「每次被唤起」执行：先跑 `memory`，按 `mode` 开场。做过全量同步的（`full_sync_done` 为真）绝不再做全量同步，没走完的引导从断点接着走。
