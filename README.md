<div align="center">

<img src="assets/x-butler.svg" width="120" alt="赛博大脑-X收藏管家">

# Cyberbrain · 赛博大脑

## 把你的 X 收藏，变成会自己长大的第二大脑

**一个 Claude Code 插件。装好后，管家「赛博大脑-X收藏管家」带你把 X 上的全部收藏搬进本地 Obsidian 知识库，逐条打分分类，写成互相链接的 wiki，生成一个能筛能搜的学习站，再从里面帮你写小红书、LinkedIn、X 的内容。**

![version](https://img.shields.io/badge/version-0.8.0-blue?style=flat-square)
![Claude Code plugin](https://img.shields.io/badge/Claude%20Code-plugin-blueviolet?style=flat-square)
![Python](https://img.shields.io/badge/Python-3.9%2B%20%C2%B7%20%E5%8F%AA%E7%94%A8%E6%A0%87%E5%87%86%E5%BA%93-green?style=flat-square)
![macOS](https://img.shields.io/badge/%E5%B7%B2%E6%B5%8B%E8%AF%95-macOS-lightgrey?style=flat-square)
[![tests](https://img.shields.io/github/actions/workflow/status/SteveSunTech/Cyberbrain/tests.yml?branch=main&label=tests&style=flat-square)](https://github.com/SteveSunTech/Cyberbrain/actions/workflows/tests.yml)

```text
/plugin marketplace add SteveSunTech/Cyberbrain
/plugin install cyberbrain@cyberbrain
```

装完重启 Claude Code，随便说一句话，管家会主动开场。

</div>

---

## 30 秒看懂

| 你现在的样子 | 装上之后 |
| --- | --- |
| X 上收藏了几百上千条，再也没打开过 | 全部搬进你电脑上的知识库，一条不漏 |
| 不知道哪些是干货、哪些是流量垃圾 | 每条按 100 分制打分，分成 S / A / B / C 四级，附一句话结论 |
| 收藏之间没有联系，用的时候想不起来 | 好内容提炼成 wiki，按主题和概念互相链接，Obsidian 里能看关系图 |
| 想翻收藏只能在 X 里一直往下划 | 一个本地学习站，按评级、主题、发帖时间、学什么、作者筛选，全文搜索 |
| 每次新收藏都得手动整理 | 开新对话时管家在对话里自动同步、打分、入库，两次同步至少隔 6 小时 |
| 想做内容但不知道写什么 | 从你的收藏里挑选题，写成小红书 / LinkedIn / X 稿子，附逐条发布说明 |

一句话：**收藏、整理、出稿，一手包办。** 所有数据都在你自己的电脑上。

---

## 目录

- [它是怎么工作的](#它是怎么工作的)
- [开始之前：你需要准备什么](#开始之前你需要准备什么)
- [安装：三步](#安装三步)
- [第一次使用：管家带你走 7 步](#第一次使用管家带你走-7-步)
- [日常怎么用](#日常怎么用)
- [功能详解](#功能详解)
- [你的知识库长什么样](#你的知识库长什么样五层目录)
- [花多少钱](#花多少钱)
- [隐私与安全](#隐私与安全)
- [已知限制](#已知限制)
- [常见问题](#常见问题)
- [命令参考（给想自己动手的人）](#命令参考给想自己动手的人)
- [测试](#测试)
- [学习笔记：这个插件里的 agentic AI 概念](#学习笔记这个插件里的-agentic-ai-概念)

---

## 它是怎么工作的

```mermaid
flowchart LR
    x["X 收藏页<br/>(你登录着的 Chrome)"] -->|浏览器脚本翻完收藏页| raw
    api["X 官方接口<br/>(增量同步)"] -->|sync| raw
    inbox["00_Inbox<br/>手动丢进来的资料"] --> manual["01_Sources/手动收藏"]

    raw["01_Sources/X收藏/_raw<br/>原样存档，永不修改"] --> score["打分分类<br/>ChainEpic 100 分制"]
    score --> notes["01_Sources/X收藏/年-月<br/>每条收藏一篇笔记"]
    notes --> wiki["02_Wiki<br/>主题 / 概念 / 方法…互相链接"]

    notes --> site["学习站<br/>03_Output/site/index.html"]
    wiki --> out["03_Output<br/>选题库 · 平台稿 · 周刊"]
    notes --> out
```

分工很简单：

- **代码做确定的事**：同步、存原文、下载图片视频、算总分和等级、查重名、生成笔记和网站。这部分是 `scripts/` 下的 Python 命令行工具 `xbrain`，只用 Python 标准库，不用装任何依赖。
- **Claude 做需要判断的事**：读每条收藏打分、分主题、写 wiki、写稿子。
- **管家负责带你**：什么时候该做什么，它会说清楚，只在需要你点头的地方停下来问你。

---

## 开始之前：你需要准备什么

按顺序对一遍，带 ✅ 的是必需的。

| | 需要什么 | 为什么 | 怎么拿到 |
| --- | --- | --- | --- |
| ✅ | **一台 Mac** | 目前只在 macOS 上测试过。打开网页、打开 Obsidian 用的是 macOS 的 `open` 命令 | — |
| ✅ | **Claude Code**（需要 Claude 付费订阅，Pro 或 Max） | 插件跑在 Claude Code 里，打分、写 wiki、写稿都靠 Claude | [claude.com/claude-code](https://claude.com/claude-code) |
| ✅ | **Python 3.9 或更高** | 命令行工具 `xbrain` 用 Python 写的 | macOS 自带的 `python3` 就行。没有的话在终端跑 `xcode-select --install` |
| ✅ | **Chrome + Claude in Chrome 扩展**，并在 Chrome 里登录着 X | 第一次搬收藏时，管家在你的 X 收藏页里自动往下翻，把所有收藏存下来 | [Chrome 应用商店](https://chromewebstore.google.com/detail/fcoeoabgfenejglbffodgkkbkcdhcgfn)，装好后点右上角拼图图标里的 Claude，用同一个账号登录 |
| ✅ | **至少 5 GB 空闲硬盘** | 图片和视频都下载到本地。估算每 1000 条收藏约 5.5 GB（视频默认中等清晰度） | — |
| 推荐 | **Obsidian** | 用来看知识库和关系图。不装也行，学习站能看全部内容 | [obsidian.md](https://obsidian.md) |
| 自动同步才需要 | **你自己的 X 开发者 App（Client ID）**，开通按量计费 | 以后的新收藏走 X 官方接口同步。每个人都要用自己的 App 和自己的余额 | [developer.x.com](https://developer.x.com)，管家会一步步带你建，见[第 6 步](#第-6-步--自动任务67) |
| 可选 | **GitHub 账号 + `gh` 命令行** | 把知识库的文字部分备份到你自己的 GitHub 私有仓库 | [cli.github.com](https://cli.github.com) |

> **关于 X 官方接口的一个坑**：X 的收藏接口拿不全你的收藏。X 文档说最多返回最近 800 条，我们实测只返回了 98 条就不再翻页（收藏总数实际有 2700 多条）。所以**第一次搬全部收藏用的是浏览器**，在你登录着的收藏页里自动往下翻，能拿到全部；官方接口只用来做之后的增量同步。

---

## 安装：三步

### 第 1 步：在 Claude Code 里添加插件市场

打开 Claude Code（终端里运行 `claude`，或者用 Claude 桌面 app 的 Code 页），输入：

```text
/plugin marketplace add SteveSunTech/Cyberbrain
```

这一步是告诉 Claude Code 去 GitHub 上的 `SteveSunTech/Cyberbrain` 仓库找插件。仓库需要是公开的，或者你的 GitHub 账号有这个仓库的访问权限。

### 第 2 步：安装插件

```text
/plugin install cyberbrain@cyberbrain
```

`cyberbrain@cyberbrain` 的意思是：从名叫 `cyberbrain` 的市场里装名叫 `cyberbrain` 的插件。

### 第 3 步：重启 Claude Code，说一句话

关掉再打开 Claude Code。插件启动时会检查你有没有做过首次引导，没做过的话，你随便说一句话（比如「你好」），管家就会主动开场。

也可以随时手动唤起：

```text
/cyberbrain:start
```

或者直接说「开始设置 Cyberbrain」。

<details>
<summary>可选：只想临时试一下，不想正式安装</summary>

先把仓库克隆到本地，再用 `--plugin-dir` 临时加载，关掉 Claude 就没了：

```sh
git clone https://github.com/SteveSunTech/Cyberbrain.git ~/projects/Cyberbrain
claude --plugin-dir ~/projects/Cyberbrain
```

</details>

<details>
<summary>可选：装 Obsidian 官方技能，让 Claude 写出更地道的 Obsidian 语法</summary>

```text
/plugin marketplace add obsidianmd/obsidian-skills
/plugin install obsidian@obsidian-skills
```

</details>

<details>
<summary>以后怎么更新插件</summary>

```text
/plugin marketplace update cyberbrain
```

然后重启 Claude Code。你的知识库和设置不受影响，它们不在插件目录里。

</details>

---

## 第一次使用：管家带你走 7 步

整个引导大约 15 分钟（后台整理还会再跑一阵，收藏越多越久）。管家每条消息第一行都有进度条，比如 `▓▓░░░░░ 2/7 · 搬收藏`。

**整个过程只有三处要你做选择**：要不要自动同步、要不要每周五出周刊、要不要现在写一篇内容。库放哪、视频清晰度、评分标准、主题分类都用默认值，事后告诉你。中途关掉 Claude 也没关系，进度记着，下次打开从断点接着走。

| 步骤 | 做什么 | 你要做的事 | 大约多久 |
| --- | --- | --- | --- |
| **0 · 欢迎** | 管家介绍做完能得到什么 | 点「开始吧」，或「稍后再说」/「不用再提醒我」 | — |
| **1 · 准备** | 检查 Python、硬盘、`claude` 命令；在 `~/Documents/Cyberbrain` 建库；在 Chrome 里打开你的 X 收藏页 | Chrome 里没登录 X 的话，自己登录一下（管家不碰密码） | 1 分钟 |
| **2 · 搬收藏** | 在你的收藏页里自动往下翻，把所有收藏存下来，导入知识库；图片视频在后台下载 | 别关那个标签页 | 2–5 分钟 |
| **3 · 整理** | 逐条读收藏（包括图片里的文字、引用的原帖），打分、分主题。先评 10 条给你看打分方式，再并行评剩下的。累计到约 200 条时先把学习站发给你逛 | 觉得太严或太松，直接说 | 几百条十几分钟，几千条一两个小时 |
| **4 · 建知识库** | 把 S、A、B 级里的判断、方法、案例写成互相链接的 wiki | 不用做什么 | 看收藏量 |
| **5 · 看成果** | 打开学习站和 Obsidian，三句话带你看怎么用 | 逛一逛 | — |
| **6 · 自动任务** | 问你要不要自动同步、要不要每周五出周刊。选「要」的话带你建 X 开发者 App、授权 | 做两个选择；自动同步要你自己登录 X 开发者后台、自己充值 | 约 5 分钟 |
| **7 · 写第一篇** | 介绍写内容的功能，问你要不要现在试一篇 | 选「现在试一篇」或「以后再说」 | — |

### 第 6 步 · 自动任务（6/7）

这是唯一需要你多动手的一步，所以单独写清楚。选了「要，开启自动同步」后，管家会带你做：

1. **建 X 开发者 App**（只做一次）
   1. 打开 [developer.x.com](https://developer.x.com)，用你的 X 账号登录。
   2. 新建一个 **Project**，再在 Project 下面建一个 **App**。App 一定要挂在 Project 下面，否则接口会返回 403 `client-not-enrolled`。
   3. 在 App 的 **User authentication settings** 里：
      - 类型选 **Native App**
      - 开启 **OAuth 2.0**
      - 回调地址（Callback URI）填 `http://127.0.0.1:8765/callback`
      - 权限选 **Read**
   4. 计费选 **Pay Per Use**（按量计费），充值你自己点，建议先充 $5。
   5. 把 App 的 **Client ID** 给管家，它会存进你库里的配置。
2. **授权**：管家运行 `xbrain x-login`，浏览器弹出 X 的授权页，你点「授权」。申请的权限只有读推文、读用户信息、读收藏（`tweet.read users.read bookmark.read offline.access`），不能发推、不能删东西。
3. **补长文正文**：浏览器搬来的 X 长文章（Article）只有标题和摘要。管家先报价，几毛钱的话直接用接口补全正文，超过 $2 会先问你。
4. **GitHub 私有仓库**：管家用 `gh` 在你的 GitHub 建一个私有仓库 `Cyberbrain-vault`，把库推上去（文字和图片进仓库，视频存成「发布」附件）。
5. **云端定时任务**：管家先问你每天几点同步（推荐晚上 11:30），再带你建云端环境和定时任务，最后 `xbrain mac-setup` 让 Mac 开机自动拉回。见下面「每天同步」。

任何一步卡住（没有开发者账号、不想充值、授权失败），都可以先不开。以后输入 `/xbrain` 说「开启定时同步」就能回来。

> **想先试试，不碰你正在用的库？** 如果你已经克隆了仓库，可以跑：
> ```sh
> sh ~/projects/Cyberbrain/scripts/try-onboarding.sh 100
> ```
> 它用独立的测试库（`~/Documents/Cyberbrain-test`）和独立的配置（`~/.cyberbrain-test`），只导入最新 100 条，不碰你的正式库和 X 登录。测完删掉这两个文件夹即可：`rm -rf ~/Documents/Cyberbrain-test ~/.cyberbrain-test`。

---

## 日常怎么用

引导做完后，管家只在你输入 `/xbrain` 时出现，不会在别的对话里冒出来。它记得你用过：不会再带你做一遍全量同步，而是先讲最近几次云端同步的情况，再问你今天想做什么。你直接用中文说就行：

| 你说 | 管家做什么 |
| --- | --- |
| 「打开学习站」 | 直接打开 `03_Output/site/index.html` |
| 「现在拉一下最新的」 | 马上从 GitHub 拉一次云端的结果 |
| 「改同步时间」 | 问你新时间，改好云端定时任务 |
| 「我收藏里关于 AI Agent 最值得看的 5 条」 | 从知识库里找，按评分给你 |
| 「帮我写一篇小红书」/「写一个 X 推文串」 | 带你走 4 步：选平台 → 选题 → 写稿 → 定稿和发布说明 |
| 「把这条写成 LinkedIn」 | 跳过选题，直接用你指定的收藏写 |
| 「用这周的收藏出一期周刊」 | 马上做一期周刊网页 |
| 「这条评分不对，应该是 A 级」 | 按你的理由重评，并把它记进评分基准，以后规则变了会自动核对 |
| 「上次同步怎么样」 | 复述最近几次云端同步的报告 |
| 「取消自动同步」/「开启自动同步」 | 关掉或打开 |
| 「取消周刊」/「开启周刊」 | 关掉或打开每周五的周刊 |
| 「再连一个 X 账号」 | 带你把另一个账号接进来，见下面「连接多个 X 账号」 |

### 连接多个 X 账号

你有小号、工作号，想把它们的收藏也放进来，跟管家说「再连一个 X 账号」就行。你不说，管家也会发现：授权或搬收藏时，如果浏览器里登录的不是主账号，它会停下来告诉你"发现新账号 @xxx，这是你连接的第二个 X 账号"，什么都不先动。

接着它问你四件事，每件都有推荐选项：

1. **放进现在这个库，还是单独建一个库。** 放进来：还是一个 Obsidian、一个知识库，两个账号的好内容互相链接。单独建：像新用户一样从头走一遍，两边完全分开。
2. **在同一个学习站看，还是单独一个学习站。** 同一个：左边多一个「收藏账号」筛选。单独：在 `03_Output/site/<账号>/index.html`。
3. **要不要把它以前的收藏全部搬进来。** 搬：用浏览器，免费。不搬：从现在起只同步新的。
4. **每天几点同步。** 推荐跟主账号一起，不用多建任务；也可以换个时间，单独建一个云端任务。

**重复怎么算**：同一条推文（同一个作者发的同一条推文或文章）被两个账号都收藏了，库里只存一份，笔记里记上两个账号都收藏了。两个账号各自引用或转推了同一条原推，那是两条不同的推文，不算重复，都保留。

每个账号有自己的 X 授权，互不覆盖；授权的账号和要同步的账号对不上时，同步会停下，一条都不写，不会把两个账号的收藏搅在一起。X 开发者 App 和额度两个账号共用，云端的密钥也是同一把，不用再粘贴。

---

## 功能详解

### 1. 同步：一条不漏

- **第一次全量**：在你登录着的 Chrome 里打开 `x.com/i/bookmarks`，注入 `scripts/browser/capture_bookmarks.js`。它只读页面本来就会加载的收藏数据，自动往下翻到底，存成一个 JSON 放到「下载」文件夹，再由 `xbrain import-capture` 导入。不需要装别的扩展，也不会点赞、发推、删除任何东西。
- **之后增量**：用 X 官方接口，从最新的收藏往下翻，**连续遇到 30 条已经存过的才停**。这样即使你取消了最新那条收藏，也不会停错位置。
- **按 id 去重**：同一条重复导入不会产生重复笔记，重跑没有副作用。
- **原文永不修改**：接口返回的每一页、每条收藏的完整数据都原样存在 `01_Sources/X收藏/_raw/`。规则改了，从原始层重新生成即可。
- **长推文、长文章、引用、作者自己的回复串**都会抓。
- **图片和视频下载到本地**，视频默认中等清晰度。
- 也支持导入 [twitter-web-exporter](https://github.com/prinsss/twitter-web-exporter) 导出的 JSON（`xbrain import-web <文件>`），作为备用方案。

### 2. 打分：ChainEpic 100 分制

方法来自 ChainEpic（@ChainEpic）的长文打分法。Claude 先读完全部内容再打分：推文正文、图片里的文字、引用的原帖、外链（能读就读）。

| 维度 | 分值 | 看什么 |
| --- | --- | --- |
| 信息密度 | 0–20 | 干货和水分的比例 |
| 稀缺与一手度 | 0–20 | 亲历复盘、独家数据、反直觉洞察得高分；洗稿拼凑得低分 |
| 可复用 / 实操性 | 0–15 | 有没有具体步骤、工具、框架 |
| 逻辑与诚实度 | 0–15 | 论证是否严谨、是否坦诚局限 |
| 个人匹配度 | 0–30 | 对你当下的方向有多大直接价值 |
| 毒点扣分 | 发现即扣 | AI 味 / 洗稿 -10 到 -20，情绪煽动 -10，软广引流 -15 |

**总分和等级由代码算，不由模型算**：85 分以上 **S 必读**，70–84 **A 值得看**，50–69 **B 鸡肋**，50 以下 **C 可跳过**。

每条还会标上：

- **主题**：默认 12 个（AI 工具与工作流、AI Agent 与工程、编程与软件工程、AI 视频与设计、知识管理与收藏整理、自媒体与内容增长、副业与商业、投资与经济、求职与职场、健康与身体、生活与安全、其他）。「其他」里堆得多时，管家会自己归纳新主题加进去。
- **学什么**：方法论、实操教程、开源/工具、案例复盘、观点讨论、提示词、资源合集、资讯/娱乐、面试题。
- **是否过时**、**是否成人内容**（这两类在学习站默认隐藏）。

### 3. Wiki：会自己长大的知识网

- S、A、B 级的收藏，管家把里面的判断、方法、案例提炼进 `02_Wiki`，分成主题、概念、方法、实体、项目、决策、素材几类。
- 写之前先查重、查重名，**改旧页面，不新建重复页面**（Karpathy 的 LLM wiki 思路）。
- 页面之间用 `[[双链]]` 连起来，在 Obsidian 的关系图里能看到知识网。
- 每篇笔记末尾都有一节 `## 我的笔记`，你写在那里的内容**永远不会被覆盖**。生成区被你手改过的笔记，重建时整篇跳过。

### 4. 学习站：本地网页，能筛能搜

- 一个单文件网页（`03_Output/site/index.html`），数据内嵌在里面，图片视频走本地路径。
- 说「打开学习站」时，管家直接打开这个文件。想要网页服务也可以运行 `xbrain serve`（只监听 127.0.0.1）。
- **排序**：收藏顺序 / 最爆（点赞 + 收藏 + 2×转发 + 引用）/ 评分最高 / 最新。
- **筛选**：评级、主题、发帖时间（年、月）常驻；学什么、作者、只看未读、显示成人内容、显示已过时放在「更多筛选」。选了一个条件，其他条件的计数跟着变。
- **搜索**：标题、结论、正文、作者，按 `/` 键聚焦搜索框。
- **详情**：评分表和每项点评、一句话结论、全文（回复串、长文、引用）、图片视频，一键「在 X 打开」或「在 Obsidian 打开」。
- 筛选条件会写进网址，可以收藏或分享某个筛选视图。深色模式和手机端都适配了。

### 5. 每天同步：在云端做，电脑关着也照样做

```mermaid
flowchart LR
    cloud["云端定时任务<br/>每天你定的时间（推荐 23:30）"] -->|X 官方接口拉新收藏<br/>打分 · wiki · 周五出周刊| gh["你的 GitHub 私有仓库<br/>文字和图片 · 视频在「发布」附件"]
    gh -->|开机时一次，之后每 6 小时（可选）| mac["你的 Mac<br/>Obsidian · 学习站 · 弹通知"]
```

- **时间你定**：第一次设置时管家会问你每天几点同步，推荐晚上 11:30。以后说「改同步时间」随时能改。
- **云端做完整套**：Claude Code 云端定时任务每天跑一次：只用 X 官方接口拉新收藏、下载图片视频、打分、写进 wiki、重建学习站，再把结果推到你的 GitHub 私有仓库。打分用的是你的 Claude 套餐用量。
- **严格只走 X 接口**：浏览器只在第一次全量搬收藏时用。X 额度用完（402）时，同步停下、不花钱，Mac 上弹通知提醒你充值；充值后下一次定时同步会从断点接着补，不会漏。
- **Mac 打开时自动拉回**：`xbrain mac-setup` 装一个开机小任务（macOS LaunchAgent），开机登录时拉一次，之后 Mac 开着每隔几小时再拉一次。间隔由你选：每 3、6（推荐）、12 小时，或者只在开机时拉，以后说「改拉取频率」随时能改。你在 Obsidian 里写的「我的笔记」会先提交，和云端的改动合并，不会被覆盖。有新内容就重建学习站，右上角弹一条通知：新增几条、各等级几条、更新了哪些 wiki、周刊做好没有。
- **完整记录**：每次同步的详细报告写在 `04_System/同步日志.md`，最新的在最上面。
- **图片和视频**：图片（几百 MB）和笔记一起进仓库；视频（几 GB，有的单个超过 100MB，Git 放不下）存成仓库「发布」页面的附件，免费，单个最大 2GB。Mac 拉取时自动下载缺的视频。
- **X 授权**：X 每次刷新授权都会换新的，没法当固定密码存。管家把它加密后放进你的私有仓库，云端和 Mac 共用这一份；解密用的密钥只存在你 Mac 的 `~/.config/xbrain/token_key` 和云端环境的 `XBRAIN_TOKEN_KEY` 里，不进仓库。
- **云端环境**：定时任务用项目默认的云端环境，它要放行 `api.x.com`、`pbs.twimg.com`、`video.twimg.com`，第一次设置时管家帮你加。解密密钥是唯一要你亲手粘贴的东西，管家带你做。
- **不打扰别的对话**：插件没有任何 hook。管家只在你输入 `/xbrain` 时出现。

### 6. 周刊：每周五一期

- 开启后，**每周五那次云端同步时**，管家从上周六到这周五进库的收藏里精选 4–6 条，S 级优先，做成一期排版好的网页周刊：本周主线、每条为什么值得读、能直接拿走的要点。
- 存在 `03_Output/03_周刊/`，期号按 ISO 周数（比如 `2026-W51`）。
- 也可以随时手动说「出一期周刊」。

### 7. 写内容：小红书 / LinkedIn / X

- 支持四种：**小红书**、**LinkedIn**、**X 推文串**、**X 长文章**（发长文章需要 X Premium）。
- 流程 4 步：选平台 → 从选题库、最近 S/A 级收藏、最近更新的 wiki 里给你 3 个候选（也可以自己说题）→ 写稿 → 你 review 修改后定稿。
- 交付的是**发布包**：稿子、从你收藏里挑的配图、逐条发布说明（每条推文发什么、配哪张图、按什么顺序），加上发完要做的事。
- **用你的声音写**：语气以库里的 `04_System/写作风格.md` 为准。第一次写时管家会请你贴 2–3 条自己写过的帖子来校准。看稿时说「这句不像我」，它会记下来。
- **管家不替你发布**，发布要你自己点。

### 8. 备份：文字进 GitHub 私有仓库

- `xbrain backup --setup --remote <你的私有仓库地址>` 设置一次，之后每次后台同步完自动提交并推送。
- **只备份文字**：笔记、wiki、产出、原始 JSON。图片视频不进 git（可以从原始 JSON 重新下载），单个超过 50 MB 的文件也会自动排除。

---

## 你的知识库长什么样（五层目录）

默认位置 `~/Documents/Cyberbrain`，用 Obsidian 打开这个文件夹就是你的库。

```text
Cyberbrain/
├── 00_Inbox/                 收集箱：随手丢进来的链接、全文、导出文件
├── 01_Sources/               原始资料
│   ├── X收藏/
│   │   ├── _raw/             原样存档，永不修改（接口响应、浏览器抓取、图片视频）
│   │   └── 2026-12/ …        每条收藏一篇笔记，按发帖年月分文件夹，自动生成
│   └── 手动收藏/              你自己存的资料，原样保留
├── 02_Wiki/                  长期知识：topics / concepts / methods / entities / projects / decisions / assets
├── 03_Output/                产出
│   ├── 00_选题库/             从收藏里发现的选题，带状态
│   ├── 01_内容母版/
│   ├── 02_平台发布/           各平台的稿子和发布包
│   ├── 03_周刊/
│   ├── 99_运营复盘/
│   └── site/index.html       学习站
├── 04_System/                系统：index.md（入口和统计）、log.md（运行日志）、写作风格.md
├── AGENTS.md                 给 AI 的工作规则（怎么做）
├── AI-START.md               给 AI 的入口（从哪开始）
├── SOURCE_OF_TRUTH.md        冲突时信谁
├── CLAUDE.md                 只是引用 AGENTS.md，换 Codex 等工具也能用
└── .xbrain/                  配置、同步状态、评分结果（不要手改）
```

在 Obsidian 里从 `04_System/index.md` 进，那里列着全部主题和统计。

---

## 花多少钱

| 项目 | 费用 | 说明 |
| --- | --- | --- |
| Claude Code | 你的 Claude 订阅 | 打分、写 wiki、写稿都用你订阅里的额度。几千条收藏的首次整理会用掉不少额度 |
| 第一次搬全部收藏 | 免费 | 走浏览器，不走 X 接口 |
| 增量同步 | X 接口按量计费 | 管家的估算是每条新收藏约 $0.001，一个月一般不到 1 美元。以 X 开发者后台的实际扣费为准 |
| 补长文正文 | X 接口按量计费 | 一次性的。我们自己 135 篇长文估算约 $0.7。超过 $2 管家会先问你 |
| 作者回复串 | X 接口按量计费 | 用搜索接口抓，可以在配置里关掉（`x.fetch_threads`） |
| 本插件 | 免费 | — |

---

## 隐私与安全

- **数据全在你自己电脑上**：收藏、笔记、wiki、学习站、图片视频都存在 `~/Documents/Cyberbrain`。插件没有服务器，不上传你的收藏。
- 打分和写作时，Claude 会读你的收藏内容，这部分按 Claude 的正常使用条款处理。
- **X 授权只读**：申请的权限是 `tweet.read users.read bookmark.read offline.access`，不能发推、点赞、删除。登录凭证存在 `~/.config/xbrain/x_token.json`，文件权限是只有你能读。
- **浏览器脚本只读**：只读收藏页本来就会加载的数据，不调用任何写接口。
- **密码、验证码、付款信息永远你自己填**，管家不代填、不读出来。
- **需要你点头的事**：安装软件、登录授权、开自动同步、写库以外的位置、花钱，管家都会先说清楚做什么、为什么、花多少钱，你选了才做。
- **学习站只监听 127.0.0.1**，同一个 Wi-Fi 下的其他设备访问不到。
- **备份只推到你自己的私有仓库**，只有文字。

---

## 已知限制

- **只在 macOS 上测试过**。Windows 和 Linux 没测，打开网页和 Obsidian 的命令是 macOS 的。
- **只管 X 的收藏**。微博、小红书收藏、公众号、YouTube 暂不支持；可以把链接或全文丢进 `00_Inbox/`，整理时一起归档。
- **只写四种内容**：小红书、LinkedIn、X 推文串、X 长文章。公众号、抖音、B 站、微博、Threads 等暂不支持。
- **不替你发布**，不定时发布，不生成视频，不 AI 画图（需要新图时会写清楚画面和文字）。
- **X 官方接口拿不全收藏**（见上文），所以第一次必须走浏览器。
- **X 不告诉我们「收藏时间」**，只有收藏顺序，所以学习站按**发帖时间**筛选；转推以原推的时间和作者为准。
- **浏览器搬来的长文章只有标题和摘要**，正文要用接口补（第 6 步）。
- **视频 Claude 看不了**，打分时只看正文和缩略图，会在点评里注明「视频未看」。
- **打分要等你打开 Claude 聊天**：后台只拉收藏，打分在下一次对话里做。
- **自动同步只在打开 Claude Code 时触发**，不是系统级定时任务。

---

## 常见问题

**装完没反应，管家没开场？**
先确认重启过 Claude Code。然后随便说一句话，或者输入 `/cyberbrain:start`。如果之前选过「不用再提醒我」，`/cyberbrain:start` 会自动恢复提醒。

**`/plugin marketplace add` 报错找不到仓库？**
仓库需要是公开的，或者你的 GitHub 账号有访问权限。私有仓库的话，确认终端里 `git` 能拉取它（比如已经用 `gh auth login` 登录过）。

**为什么不直接用 X 接口拉全部收藏？**
X 的收藏接口只返回最近的一部分，我们实测拿了 98 条就停了。浏览器在你登录着的收藏页里往下翻，能拿到全部。

**浏览器抓取到一半不涨了？**
管家会刷新页面、重新注入再跑一次。导入按 id 去重，重复跑没有副作用。第二次还不行，就先导入已抓到的，剩下的自动同步会补上。

**没有 X 开发者账号 / 不想付费，还能用吗？**
能。第一次全量搬收藏和打分、wiki、学习站、写内容都不需要 X 接口。只是不开自动同步，以后想同步新收藏时，让管家再用浏览器搬一次就行（按 id 去重）。

**授权时报 403 `client-not-enrolled`？**
App 没挂在 Project 下面。去 X 开发者后台新建一个 Project，把 App 建在它下面。

**授权页打不开 / 回调失败？**
确认回调地址填的是 `http://127.0.0.1:8765/callback`，一个字符都不能差。授权必须在你自己的 Mac 上运行，云端或虚拟机里收不到回调。

**后台报「终端里的 claude 命令没有登录」？**
只有选了后台评分（`--score-in background`）才会出现。不想登录就改回默认：`xbrain autosync status --score-in session`，打分会在下次对话里做。想继续后台评，就在终端运行一次 `claude auth login`。

**觉得打分太严或太松？**
直接跟管家说。对某一条有意见就说「这条应该是 A 级，因为……」，它会重评，并把这条记进评分基准（`.xbrain/eval/golden.json`），以后每次检查都会核对。

**我在笔记里写的东西会被覆盖吗？**
不会。写在每篇笔记末尾 `## 我的笔记` 下面的内容永远保留。

**学习站打不开 / 端口被占用？**
直接双击 `03_Output/site/index.html` 打开，或者跟管家说「打开学习站」。

**硬盘不够？**
把视频清晰度调低：`xbrain config-set x.video_quality '"low"'`（可选 `high` / `medium` / `low`，默认 `medium`）。目前还没有「只下图片不下视频」的选项。

**换电脑 / 重装了怎么办？**
如果开了备份，在新电脑上把你的备份仓库克隆到 `~/Documents/Cyberbrain`，装好插件，重新授权 X。图片视频可以用 `xbrain media` 从原始 JSON 重新下载。

**怎么彻底卸载？**
在 Claude Code 里 `/plugin uninstall cyberbrain@cyberbrain`。知识库在 `~/Documents/Cyberbrain`，X 登录和自动同步设置在 `~/.config/xbrain/`，要不要删由你决定。

---

## 命令参考（给想自己动手的人）

平时不用记这些，跟管家说中文就行。想自己跑的话：

```sh
cd ~/projects/Cyberbrain                       # 你克隆仓库的位置
export XBRAIN_VAULT=~/Documents/Cyberbrain     # 指定库的位置
alias xbrain="python3 $PWD/scripts/xbrain_cli.py"
```

| 命令 | 作用 |
| --- | --- |
| `xbrain doctor` | 检查环境：Python、硬盘、`claude` 命令和登录状态 |
| `xbrain init --vault <路径>` | 建五层目录、规则文件、配置 |
| `xbrain status` | 是否初始化、存了几条、待评分几条、上次同步、引导进度 |
| `xbrain x-login [--client-id <ID>] [--account new\|<账号>]` | 浏览器授权 X，只读；会认出授权的是哪个账号 |
| `xbrain sync [--full] [--limit N] [--dry-run] [--account <账号>] [--baseline]` | 增量同步，这个账号连续 30 条已存才停；`--baseline` 只记下现有的、不导入 |
| `xbrain import-capture [文件] [--account <账号>]` | 导入浏览器脚本存到「下载」里的 `cyberbrain-bookmarks-*.json`，核对是哪个账号的 |
| `xbrain accounts [list\|add\|set\|split\|vaults]` | 连了哪些 X 账号、新账号设置到哪一步；`set <账号> --merge/--site/--full/--schedule`；`split` 给它单独建库 |
| `xbrain import-web <文件>` | 导入 twitter-web-exporter 导出的 JSON |
| `xbrain media` | 下载或补下载图片视频 |
| `xbrain fill-articles [--dry-run]` | 用接口补全长文章正文 |
| `xbrain pending --show` / `xbrain show <id>` | 列出待评分原文 / 看某条全文 |
| `xbrain judge --file batch.json` | 写入评分，总分和等级由代码算 |
| `xbrain taxonomy-add topic <名字> --area <领域>` | 加新主题 |
| `xbrain find <词>` / `xbrain namecheck <名字>` | 写 wiki 前查重、查重名 |
| `xbrain build` | 重建来源笔记、主题页、`04_System/index.md` 统计、学习站 |
| `xbrain check` | 全库体检：数据错误、断链、评分基准核对 |
| `xbrain serve [--port N]` | 启动本地网页服务，返回学习站地址 |
| `xbrain weekly-data` / `xbrain weekly-render <spec.json>` | 周刊素材 / 渲染周刊 |
| `xbrain memory [--mark-reported <id,...>]` | 管家的记忆：做没做过全量同步、定时、最近几次同步 |
| `xbrain cloud-schedule [--time HH:MM] [--weekly on\|off] [--enabled on\|off]` | 设同步时间和周刊，换算成云端用的 UTC cron |
| `xbrain cloud-prompt [--account <账号>]` | 云端定时任务的提示词（`--account`：单独时间的那个账号的任务） |
| `xbrain cloud-run [--account <账号>]` / `xbrain cloud-finish` | 云端每天跑的两步：同步推送（默认同步主账号和所有「跟主账号一起」的账号）/ 评分后收尾、写同步日志 |
| `xbrain cloud-token --copy-key [--account <账号>]` | 把 X 授权加密放进库，密钥复制到剪贴板 |
| `xbrain mac-setup [--every-hours 0\|1\|3\|6\|12]` / `xbrain mac-pull` | 装 Mac 自动拉回（开机一次 + 每 N 小时，0 = 只开机）/ 马上拉一次 |
| `xbrain videos push\|pull` | 视频上传到仓库发布附件 / 下载缺的视频 |
| `xbrain backup [--setup --remote <地址>]` | 推到 GitHub 私有仓库（文字和图片） |
| `xbrain config-set <键> <JSON值>` | 改配置，比如 `x.video_quality '"low"'` |

---

## 测试

```sh
sh tests/run_all.sh
```

- `tests/test_pipeline.py`：用假的 X 接口跑一遍全流程，不联网。覆盖全量同步、增量同步停在正确位置、浏览器导入、评分校验、生成笔记和网站。
- `tests/test_accounts.py`：多个 X 账号。覆盖新账号识别、重复推文只存一份（引用、转推同一条原推不算重复）、每个账号的停止规则互不干扰、授权对不上时一条不写、学习站按账号筛选和单独学习站、云端一起同步和单独时间、单独建库。
- `tests/test_site_ui.js`：用 Playwright 在真实浏览器里点学习站（需要 Node 和 `playwright`）。
- GitHub Actions 每次推送都跑：macOS + Python 3.9，Ubuntu + Python 3.12。

想看学习站长什么样，又不想用真数据：

```sh
python3 tests/make_demo.py /tmp/demo
open /tmp/demo/03_Output/site/index.html
```

---

## 学习笔记：这个插件里的 agentic AI 概念

- **Tools（工具）**：`xbrain` 命令都是确定性的，Claude 只负责判断（评分、分类、写 wiki、写稿）。规则：能用代码做的不交给模型，比如总分计算、文件名查重。
- **Harness（外壳）**：技能文件 + 库里的 `AGENTS.md` / `AI-START.md` / `SOURCE_OF_TRUTH.md` 就是给模型的「工作说明书」，决定它能做什么、按什么顺序做。
- **Loop（循环）**：同步 → 评分 → 入库 → 构建，每批 10 条，脚本校验报错就让模型改正重写，这是最小的 agent loop。
- **Memory / RAG 的替代**：不是每次检索原文，而是维护一份不断更新的 wiki（Karpathy 的思路）。
- **Evals（评估）**：`.xbrain/eval/golden.json` 是人工确认过的评分基准，`xbrain check` 每次都核对模型打分有没有偏离。
- **Orchestration（编排）**：首次评分时主会话把几百条切成每批 25 条，同时派 3–4 个 `xbrain-scorer` 子 agent 并行；它们不共享对话，只共享库里的文件。每天的同步是一个云端定时任务：确定性的步骤交给 `xbrain cloud-run`，打分和周刊交给云端的 Claude，最后 `xbrain cloud-finish` 收尾；结果经 GitHub 回到你的 Mac。

---

<div align="center">

<sub>🤵 赛博大脑-X收藏管家 · 收藏、整理、出稿，一手包办</sub>

</div>
