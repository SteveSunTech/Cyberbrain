"""图解使用说明书的源文件。改完文字后：python3 docs/manual/build.py && node docs/manual/shoot.js
生成 index.html（可以直接用浏览器打开）和 GitHub 上显示的图片。"""
import base64, json
from pathlib import Path
HERE = Path(__file__).resolve().parent
ICON = HERE.parents[1] / 'assets/x-butler.svg'
svg=base64.b64encode(ICON.read_bytes()).decode()
def b(t,c=''): return f'<div class="r"><i class="av"></i><div class="m {c}">{t}</div></div>'
def u(t): return f'<div class="r me"><div class="m">{t}</div></div>'
def o(items,pick=0): return '<div class="o">'+''.join(f'<div{" class=p" if k==pick else ""}>{x}</div>' for k,x in enumerate(items))+'</div>'
def stop(t,s=''): return f'<div class="stop"><b>{t}</b>{"<br>"+s if s else ""}</div>'
def later(t): return f'<p class="later">{t}</p>'
def push(t): return f'<div class="push"><i class="av"></i><div><b>赛博大脑-X收藏管家</b><br>{t}</div></div>'
def chat(*x): return '<div class="chat">'+''.join(x)+'</div>'
def g(l): return f'<span class="g {l}">{l}</span>'
def bar(n): return '<span class="bar">'+''.join(f'<i{" class=f" if k<n else ""}></i>' for k in range(7))+f'<em>{n}/7</em></span>'
S=[]
def scene(id,col,title,say,do,right): S.append((id,col,title,f'<section id="{id}" class="{col}"><div class="in"><div class="t"><h2>{title}</h2><p>{say}</p>'+(f'<div class="do"><b>你要做的</b>{do}</div>' if do else '')+f'</div>{right}</div></section>'))

scene('prepare','yel','先准备这四样','都有了，就可以装。','<ul><li>一台 Mac，空出 5 GB 以上</li><li>Claude Code，要付费订阅</li><li>Chrome，登录好你的 X</li><li>Chrome 里装好 Claude 扩展，用同一个 Claude 账号登录</li></ul><p class="opt">建议再装 Obsidian，免费，用来看笔记。<br>想开自动同步，还要一个 GitHub 账号，也免费。</p>',
 chat('<p class="cap">打开 Claude Code，一行一行输入</p>',u('<code>/plugin marketplace add SteveSunTech/Cyberbrain</code>'),u('<code>/plugin install cyberbrain@cyberbrain</code>'),later('关掉 Claude Code，再打开'),u('<code>/cyberbrain:xbrain</code>'),b('你好，我是赛博大脑-X收藏管家。'),'<p class="cap">以后每次找我，都输入最后这一句</p>'))
scene('hello','pink','第一次见面','管家会带你走 7 步。中途可以关掉，下次从断点接着走。','点「开始吧」',
 chat(b('我会帮你把 X 上的收藏全部搬进一个只属于你的知识库。现在只需要你做一件事：<b>保持 Chrome 开着，并且登录着 X。</b>'),o(['开始吧','稍后再说'])))
scene('move','blue','第一次搬收藏','用浏览器搬，免费，2 到 5 分钟。你会看到收藏页自己往下翻。','等着就行',
 chat(b(bar(2)+'现在把你的收藏搬过来。'),stop('别关 Chrome，也别关收藏页','搬完之前关掉，就要重新搬一次'),b('已搬 1,200 条…'),b('搬完了，一共 2,702 条，最早一条是 2023 年 4 月的 🎉')))
scene('score','lav','管家帮你打分','它一条条读，挑出真正值得看的。几百条要十几分钟，几千条要一两个小时。','觉得太严或太松，直接说',
 chat(b(bar(3)+'我给每条收藏打了分：'),f'<div class="cards"><div>{g("S")}<b>把 Agent 的失败案例做成测试集</b><span>必读</span></div><div>{g("A")}<b>三个 Agent 分工做代码审查</b><span>值得看</span></div><div>{g("B")}<b>十个提示词小技巧</b><span>一般</span></div><div>{g("C")}<b>某工具上线新版本</b><span>可以跳过</span></div></div>',u('第二条打低了，我觉得是 S'),b('改好了，这条现在是 S 级。')))
scene('see','mint','看看成果','学习站在浏览器里看，能搜能筛。Obsidian 里能看到笔记怎么互相连着。','随便逛逛',
 chat(b(bar(5)+'两个都给你打开了。'),'<div class="site"><div class="s1">搜索你的收藏</div><div class="s2"><span class="on">AI Agent</span><span>投资</span><span>健康</span><span>S 级</span><span>A 级</span></div><div class="s3"><div>'+g("S")+'把 Agent 的失败案例做成测试集</div><div>'+g("A")+'三个 Agent 分工做代码审查</div></div></div>',b('每篇笔记最后有「我的笔记」。你写在那里的字，我永远不会改。')))
scene('where','pink','你的收藏存在哪？','都在你自己手里。电脑上有一份，开了自动同步，GitHub 上还有一份。','装好 Obsidian。第一次打开时选「打开本地文件夹」，选「文稿」里的 Cyberbrain',
 '<div class="places"><div><i style="background:#1f9156">网页</i><div><h3>学习站</h3><p><b>用来找。</b>在浏览器里打开，按主题、评分筛选，能搜索。</p></div></div><div><i style="background:#6b3fd4">笔记</i><div><h3>Obsidian</h3><p><b>用来读和记。</b>每条收藏是一篇笔记，相关的互相连着，像一张网。你也可以在里面写自己的想法。</p></div></div><div><i style="background:#1f2430">云端</i><div><h3>GitHub 私有仓库</h3><p><b>用来备份和中转。</b>只有你能看。自动同步的结果先放这里，再送到你的 Mac。平时不用打开它。</p></div></div></div>')
def road(cls,name,steps): return f'<div class="road {cls}"><h3>{name}</h3><ol>'+''.join(f'<li><b>{a}</b><span>{c}</span></li>' for a,c in steps)+'</ol></div>'
scene('choose','yel','以后的新收藏，怎么进来？','两种可以混着用，随时能改。','选一个。拿不准就先选手动，以后再开自动',
 '<div class="two"><div class="man"><h3>手动</h3><p class="big">免费</p><p>想同步时说一声「同步一下」。</p><p>用浏览器拿，要开着 Chrome。</p><p class="fit">适合：几天看一次</p></div><div class="aut"><h3>自动</h3><p class="big">会花钱<br>约 $40 / 月</p><p>每天到点自己同步，电脑关着也行。</p><p><b>只能用 X API</b>，这是 X 的付费接口，要先充值。</p><p class="fit">适合：每天都想看新的</p></div><p class="note">按每天新收藏 20 条估算。收藏少就更便宜，以 X 后台的实际扣费为准。</p></div>')
scene('flow','lav','同步是怎么走的？','两条路，终点一样：你的 Obsidian 和学习站都会更新。','手动：说一声，等一两分钟。<br>自动：什么都不用做，打开 Mac 就有新的',
 '<div class="roads">'+road('rm','手动，用浏览器',[('你说「同步一下」','电脑和 Chrome 要开着'),('Chrome 翻你的收藏页','拿到新收藏，免费'),('管家打分、整理','就在你的 Mac 上'),('Obsidian 和学习站更新','连了 GitHub 的话，也会备份一份')])+road('ra','自动，用 X API',[('每天到了你定的时间','电脑关着也行'),('云端用 X API 拿新收藏','会花钱'),('云端打分、整理','不占用你的电脑'),('存进你的 GitHub','私有，只有你能看'),('Mac 开着时自动拉回来','右上角弹通知'),('Obsidian 和学习站更新','打开就是最新的')])+'</div>')
scene('manual','blue','手动同步','随时都能用。没开通过 X API，就直接用浏览器，不会问你。','说「同步一下」，再选一种方式',
 chat(u('同步一下'),b('好，用哪种方式？'),o(['先用 X API，没钱了再换浏览器（推荐）','用浏览器，免费','只用 X API'],1),stop('同步完之前，别关浏览器和收藏页','大约一两分钟，好了会告诉你'),b('同步好了，新进来 5 条。最值得看的是「给 Agent 写测试的三个办法」 '+g("A")),'<p class="cap">用浏览器同步，几天一次就好。太频繁，X 可能会限制账号。</p>'))
scene('auto','pink','开通自动同步','只设置一次，管家一步步带着你。不想花钱就不用开，手动同步是免费的。','跟着做。密码和付款都由你自己填',
 chat(stop('自动同步只用 X API，会花钱','每条新收藏约 $0.065，每天 20 条约 $40 一个月'),b('每天几点同步？'),o(['晚上 11:30（推荐）','早上 7:00','我自己说一个时间']),b('请登录 developer.x.com，建一个应用，先充 $5。'),u('充好了'),stop('把「自动充值」关掉','页面上叫 Auto-recharge。这样花多少由你决定'),u('关好了'),b('请在 X 的页面上点「授权」。我只能读，不能替你发推。'),b('再登录你的 GitHub。我会建一个只有你能看的仓库，每天同步的结果存在那里。'),b('最后粘贴一次密钥，云端就能替你同步了。'),u('都弄好了'),b('你的 Mac 多久去 GitHub 拿一次新内容？'),o(['开机拿一次，之后每 6 小时一次（推荐）','每 3 小时一次','每 12 小时一次','只在开机时拿']),b('好了。以后每晚 11:30 自动同步，你的 Mac 开着时会自动从 GitHub 拿到最新的，打开 Obsidian 就能看。'),push('新增 9 条收藏，S 1 / A 2 / B 2 / C 4')))
scene('credit','yel','X API 没钱了怎么办？','自动同步会停下来，并且提醒你。收藏不会漏。','充值，或者先用浏览器',
 chat(push('X 接口额度用完了，充值后会自动补上'),later('去充值'),u('我充值了'),b('收到，断掉的那几天补上了 14 条。'),later('或者不充值，马上要看'),u('同步一下，用浏览器'),b('好，免费帮你拿。开始之前说一声：别关浏览器和收藏页。')))
scene('write','lav','让它帮你写内容','支持小红书、LinkedIn、X 推文串和 X 长文章。','选题、看稿，最后自己发布',
 chat(u('帮我写一篇小红书'),b('这三个题现在值得写：'),o(['我怎么把 2,700 条收藏变成知识库（推荐）','Agent 做完任务，谁来检查','三种给 AI 记忆的办法','我自己说一个题']),b('稿子写好了，配图和发布步骤也在里面。'),u('第三句不像我说的'),b('改好了，这种说法以后不用了。')))
scene('say','mint','平时就这样说','先输入 <code>/cyberbrain:xbrain</code>，再说一句话就行。','',
 '<div class="says">'+''.join(f'<div><b>{a}</b><span>{c}</span></div>' for a,c in [('同步一下','马上拿新收藏'),('我收藏里关于 AI Agent 最值得看的 5 条','查自己的收藏'),('打开学习站','逛一逛'),('出一期周刊','把这周的好内容做成一页'),('上次同步怎么样','听一遍结果'),('改同步时间','换个钟点'),('开启定时同步','打开自动同步，会花钱'),('取消定时同步','改回手动'),('再连一个 X 账号','把小号也放进来')])+'</div>')
scene('help','blue','遇到问题','照着说就好。','',
 chat(u('连不上 Chrome'),b('打开 Chrome，点右上角拼图图标里的 Claude，登录同一个账号，再点「重试」。'),u('我不小心把收藏页关了'),b('已经存好的都在。这一次重新来一遍就好。'),u('Obsidian 里没看到新内容'),b('自动同步的结果先到 GitHub，Mac 开着时才会拿回来。说一声「把云端做好的拉回来」，我马上去拿。'),u('刚收藏的怎么没有？'),b('自动同步每天一次。等不及就说「同步一下」。'),u('输入命令没反应'),b('要在 Claude Code 的本地对话里输入，普通聊天里找不到我。装完也要重启一次。')))
scene('cost','pink','要花多少钱','大部分都免费。','',
 '<div class="two"><div class="man"><h3>免费</h3><p>Cyberbrain 本身</p><p>第一次搬全部收藏</p><p>用浏览器同步</p><p>GitHub 备份</p></div><div class="aut"><h3>要花钱</h3><p>Claude 订阅，打分和写稿用你自己的额度</p><p><b>自动同步</b>，只用 X API，估算每条新收藏约 $0.065</p></div></div>')
css='''
.opt{margin:12px 0 0!important;font-size:15px;color:#d8dae3}.places{display:grid;gap:13px}.places>div{background:#fff;border-radius:22px;padding:18px;display:flex;gap:16px;align-items:center;box-shadow:0 5px 0 #1f243022}.places i{flex:none;width:68px;height:68px;border-radius:18px;color:#fff;font-style:normal;font-weight:900;display:grid;place-items:center;font-size:19px}.places h3{margin:0;font-size:22px;line-height:1.3}.places p{margin:2px 0 0}
.roads{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px;align-items:start}.road{background:#fff;border-radius:22px;padding:20px 18px;box-shadow:0 5px 0 #1f243022}.road h3{margin:0 0 12px;font-size:21px;line-height:1.3}.road ol{list-style:none;margin:0;padding:0}.road li{border-radius:12px;padding:9px 12px;color:#fff;background:#1a7f4b;line-height:1.4}.ra li{background:#2a64c9}.road li+li{margin-top:24px;position:relative}.road li+li::before{content:"";position:absolute;left:50%;top:-18px;margin-left:-9px;border:9px solid transparent;border-top:12px solid #1f2430;border-bottom:0}.road li b{display:block}.road li span{font-size:14px}.road li:last-child{background:#1f2430}
*{box-sizing:border-box;min-width:0}html{color-scheme:light}
body{margin:0;background:#fff;color:#1f2430;font:17px/1.6 "Noto Sans SC","PingFang SC","Microsoft YaHei",sans-serif;overflow-x:clip}
.in{max-width:1080px;margin:auto;padding:52px max(16px,3vw);display:grid;grid-template-columns:minmax(0,5fr) minmax(0,7fr);gap:44px;align-items:center}
header{background:#b0242d;color:#fff}header .in{padding-block:44px 0;align-items:end;grid-template-columns:minmax(0,7fr) minmax(0,4fr)}
header svg{width:100%;display:block;margin-bottom:-34px}h1{font-size:clamp(34px,6vw,52px);line-height:1.15;font-weight:900;margin:0 0 14px}header p{font-size:19px;margin:0 0 40px}
nav{display:flex;flex-wrap:wrap;gap:8px;max-width:1080px;margin:auto;padding:52px max(16px,3vw) 32px}nav a{color:#1f2430;text-decoration:none;font-weight:700;padding:9px 15px;border-radius:99px;font-size:15px}
nav a:hover{text-decoration:underline}a:focus-visible{outline:3px solid #1f2430;outline-offset:2px}
.yel{background:#ffe693}.pink{background:#ffd3d4}.blue{background:#cfe3ff}.mint{background:#c9efd8}.lav{background:#e2d8fb}
h2{font-size:clamp(28px,4vw,38px);line-height:1.2;font-weight:900;margin:0 0 12px}.t p{margin:0 0 18px}
.do{background:#1f2430;color:#fff;border-radius:14px;padding:14px 18px}.do b{display:block;color:#ffd75e;font-size:15px}.do ul{margin:4px 0 0;padding-left:1.2em}
.chat{background:#fff;border-radius:22px;padding:22px 20px;display:flex;flex-direction:column;gap:12px;box-shadow:0 5px 0 #1f243022}
.r{display:flex;gap:10px;align-items:flex-start}.me{justify-content:flex-end}.av{flex:none;width:38px;height:38px;background:url(data:image/svg+xml;base64,SVG) center/cover}
.m{background:#f0f0f4;border-radius:4px 18px 18px 18px;padding:10px 15px;max-width:88%;overflow-wrap:anywhere}.me .m{background:#2f6fdf;color:#fff;border-radius:18px 4px 18px 18px}
code{font:600 15px/1.5 ui-monospace,Menlo,monospace;overflow-wrap:anywhere}
.o{display:grid;gap:7px;margin-left:48px}.o div{border:2px solid #d9d9e1;border-radius:12px;padding:8px 14px}.o .p{background:#b0242d;border-color:#b0242d;color:#fff;font-weight:700}.o .p::before{content:"✓ "}
.chat>.stop:first-child{margin-left:0}.stop{background:#ffd23f;border-radius:14px;padding:12px 18px;margin-left:48px}.stop b{font-size:19px}
.later,.cap{margin:2px 0;text-align:center;color:#5d606d;font-size:15px}.later::before,.later::after{content:" — "}
.push{display:flex;gap:12px;border:2px solid #d9d9e1;border-radius:16px;padding:12px 15px;font-size:15px}
.bar{display:flex;gap:4px;align-items:center;margin:2px 0 7px}.bar i{width:22px;height:8px;border-radius:4px;background:#d2d2dc}.bar .f{background:#b0242d}.bar em{font-style:normal;font-size:14px;margin-left:6px}
.g{display:inline-grid;place-items:center;flex:none;width:28px;height:28px;border-radius:8px;color:#fff;font-weight:900;font-size:15px;margin-right:8px}.S{background:#b0242d}.A{background:#c25400}.B{background:#2f6fdf}.C{background:#6d707d}
.cards{display:grid;gap:7px;margin-left:48px}.cards div{display:flex;align-items:center;border:2px solid #e6e6ec;border-radius:12px;padding:8px 12px}.cards b{flex:1;font-size:16px}.cards span:last-child{font-size:14px;color:#5d606d;margin-left:8px;flex:none}
.site{margin-left:48px;border:2px solid #1f2430;border-radius:14px;padding:12px;display:grid;gap:10px;font-size:15px}.s1{background:#f0f0f4;border-radius:9px;padding:7px 12px;color:#5d606d}.s2{display:flex;flex-wrap:wrap;gap:6px}.s2 span{background:#f0f0f4;border-radius:99px;padding:3px 11px}.s2 .on{background:#1f2430;color:#fff}.s3{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}.s3 div{background:#c9efd8;border-radius:10px;padding:10px;font-weight:700}
.two{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px}.two>div{background:#fff;border-radius:22px;padding:22px;box-shadow:0 5px 0 #1f243022;border-top:12px solid #1f9156}.two .aut{border-color:#2f6fdf}.two h3{font-size:25px;line-height:1.2;margin:0 0 6px}.two p{margin:0 0 9px}.big{font-size:27px;font-weight:900;line-height:1.3}.fit{font-weight:700}.two .note{grid-column:1/-1;font-size:15px;margin:0}
.says{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}.says div{background:#fff;border-radius:18px 18px 18px 4px;padding:13px 17px}.says b{display:block}.says span{font-size:15px;color:#4c5a53}
footer{background:#1f2430;color:#fff;text-align:center;padding:36px 16px;font-size:19px}
@media(max-width:760px){.in{grid-template-columns:minmax(0,1fr);gap:22px;padding-block:36px}header .in{grid-template-columns:minmax(0,1fr) 108px;gap:12px}header p{font-size:16px}header svg{margin-bottom:-20px}.o,.stop,.cards,.site{margin-left:0}.m{max-width:94%}nav{padding-top:36px}}
@media(max-width:420px){.says{grid-template-columns:minmax(0,1fr)}.two{gap:9px}.two>div{padding:15px 13px}.big{font-size:21px}}
'''.replace('SVG',svg)
nav=''.join(f'<a class="{c}" href="#{i}">{t}</a>' for i,c,t,_ in S)
page=f'''<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><title>Cyberbrain 使用说明书</title>
<meta name="claude:search" content="Cyberbrain 的图解使用说明书。用彩色的聊天对话演示怎么安装、第一次搬 X 收藏、手动和自动同步、充值、写内容和处理问题，每一段都标出用户要做什么。也叫新手指南、用户手册。">
<meta name="viewport" content="width=device-width,initial-scale=1"><link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Noto+Sans+SC:wght@400;700;900&display=swap"><style>{css}</style></head><body>
<header><div class="in"><div><h1>Cyberbrain<br>使用说明书</h1><p>把你在 X 上的收藏，变成能搜、能筛、能拿来写东西的知识库。跟着对话看一遍就会用。对话里的内容都是示例。</p></div>{ICON.read_text()}</div></header>
<nav aria-label="目录">{nav}</nav>{''.join(x[3] for x in S)}<footer>输入 <code>/cyberbrain:xbrain</code>，开始吧。</footer></body></html>'''
(HERE / 'index.html').write_text(page, encoding='utf-8')
