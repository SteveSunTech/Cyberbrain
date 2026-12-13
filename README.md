# Cyberbrain · X 收藏第二大脑

把 X 收藏变成 Obsidian 第二大脑，再从里面产出内容。一个 Claude 插件 + 一个只用 Python 标准库的命令行工具。

```
X 收藏 ──sync──▶ 01_Sources/X收藏/_raw（原样存档，永不改）
手动资料 ─────▶ 00_Inbox ──整理──▶ 01_Sources/手动收藏
                    │ xbrain-score（评分分类）+ build
                    ▼
               01_Sources/X收藏/<年-月>/（每条收藏一篇笔记，自动生成）
                    │ xbrain-ingest（Karpathy 式维护 wiki，改旧不新建）
                    ▼
               02_Wiki（topics / concepts / methods / entities / projects / decisions / assets）
                    │ xbrain-post / xbrain-weekly / build
                    ▼
               03_Output（选题库 → 内容母版 → 平台发布 → 运营复盘，周刊，学习站）
               04_System（index、log、写作风格）· 根目录 AGENTS.md / AI-START.md / SOURCE_OF_TRUTH.md
```

## 安装（每一步都由你决定）

1. 代码在 `~/projects/Cyberbrain`（本仓库），库在 `~/Documents/Cyberbrain`。
2. Claude Code 里：`/plugin marketplace add SteveSunTech/Cyberbrain`（或本地 `~/projects/Cyberbrain`），再 `/plugin install cyberbrain@cyberbrain`。只想试一下就用 `claude --plugin-dir ~/projects/Cyberbrain` 临时加载。
3. 可选：装 Obsidian 官方技能 `/plugin marketplace add obsidianmd/obsidian-skills`，`/plugin install obsidian@obsidian-skills`，让 Claude 写出更地道的 Obsidian 语法（callout、Bases 视图）。
4. 对 Claude 说"开始"或 `/xbrain`，它会检查状态，第一次使用会带你走初始化。

需要：Python 3.10+（macOS 自带的 python3 即可），一个 X 开发者 App（OAuth 2.0 Native App，回调 `http://127.0.0.1:8765/callback`，按量计费）。

## 命令

| 命令 | 作用 |
| --- | --- |
| `xbrain init --vault <路径>` | 建四层目录、规则文件、配置 |
| `xbrain status` | 是否初始化、已存几条、待评分几条、上次同步 |
| `xbrain x-login --client-id <ID>` | 浏览器授权，只读书签 |
| `xbrain sync [--full] [--limit N]` | 增量同步，连续 30 条已存才停，不漏 |
| `xbrain import-web <file.json>` | 导入 twitter-web-exporter 导出，补 800 条以外和长文正文 |
| `xbrain pending --show` | 列出待评分原文给 Claude 读 |
| `xbrain judge --file batch.json` | 写入评分；总分和等级由代码算 |
| `xbrain find / namecheck` | 写 wiki 前查重、查重名 |
| `xbrain build` | 重建来源笔记、`04_System/index.md` 统计、学习站 |
| `xbrain weekly-data / weekly-render` | 周刊素材、周刊渲染 |

（`xbrain` = `python3 scripts/xbrain_cli.py`，库路径用环境变量 `XBRAIN_VAULT` 指定。）

## 测试

`python3 tests/test_pipeline.py` 用假的 X 接口跑一遍：全量同步、增量同步停在正确位置、浏览器导入、评分校验、生成笔记和网站。
`python3 tests/make_demo.py /tmp/demo` 生成一个示例库，打开 `/tmp/demo/03_Output/site/index.html` 预览网站（数据是假的）。

## 学习笔记：这个 bot 里的 agentic AI 概念

- **Tools（工具）**：`xbrain` 命令都是确定性的，Claude 只负责判断（评分、分类、写 wiki、写稿）。规则：能用代码做的不交给模型，比如总分计算、文件名查重。
- **Harness（外壳）**：技能文件 + 库里的 `AGENTS.md` / `AI-START.md` / `SOURCE_OF_TRUTH.md` 就是给模型的"工作说明书"，决定它能做什么、按什么顺序做。
- **Loop（循环）**：同步 → 评分 → 入库 → 构建，每批 10 条，脚本报错就让模型改正重写，这是最小的 agent loop。
- **Memory / RAG 的替代**：不是每次检索原文，而是维护一份不断更新的 wiki（Karpathy 的思路）。
- **Evals（评估）**：下一步可以挑 30 条收藏人工打分，和模型打分对比，调评分提示词，这就是 eval。
- **Orchestration（编排）**：首次评分时主会话把几百条切成小批，并行派出 `xbrain-scorer` 子 agent；它们不共享对话，只共享库里的文件。定时任务再把同步、评分、周刊、内容产出串起来。

## 试一遍新用户引导

```sh
sh ~/projects/Cyberbrain/scripts/try-onboarding.sh 100
```

它在终端里开一个 Claude，用独立的测试库（`~/Documents/Cyberbrain-test`）和独立的配置（`~/.cyberbrain-test`），只导入最新 100 条，不碰你正在用的库和 X 登录。随便说一句话，赛博大脑-X收藏管家就会开场。测完删掉这两个文件夹即可。
