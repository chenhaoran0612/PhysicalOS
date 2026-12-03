# 任务：做一支 AgentOS for Physical Agent 的产品宣传片（约 85 秒）

你在 `promo/` 目录里工作。只在 `promo/codex/` 里新建和修改文件；成片和中间帧写到 `promo/out/codex/` 与 `promo/out/physical-os-promo-codex.mp4`。
其它目录（`src/`、`tech/`、`brand/`、`tools/`、`assets/`）只读，不要改；不要 git commit，不要联网。

## 要什么

公司：NeuxMind.AI（星尘浩宇）。产品：**AgentOS for Physical Agent**（机器人的端侧 AI 大脑）。
用户要一支「科技感拉满、吸睛」的产品宣传片，叙述逻辑和画面效果要像下面两支参考片，不要讲解稿，不要编排名或名次。

### 两支参考片的叙述逻辑（必须照这个逻辑）

画面截图在 `assets/refs/`（每张是一组 2×2 的帧，左上角黄字是秒数）。

**高通 Dragonwing Q-2390（84 秒，`assets/refs/qualcomm-*.png`）——对客户说话的产品片：**
1. 开场直接问客户一句：Ready to push edge intelligence to more connected products?（发光电路板近景）
2. 第 5 秒亮产品名和标志。
3. 一句话说它为什么而生：Designed to deliver compute, on-device AI, vision intelligence, and real-time networking，下面一排三个场景画面。
4. 一连串「利益点卡片」：左上角一块半透明紫色面板，橙色标题一句客户视角的利益（Build smarter devices / Flexible connectivity / Ready for any deployment, anywhere / Real-time control and efficient always-on operation / Increase capability without moving up in cost / Add additional features / Streamline evaluation to scalable production / Reliability and security-focused），下面两到四行硬指标；底下是真实场景、发光芯片、地球光弧或等距 3D 模块板。
5. 一句总括：Powerful, integrated, adaptable architecture without the high-end platform cost，配一面场景拼图墙。
6. 产品名 + 定位（Next generation value-tier platform）+ 三个短语。
7. 去哪了解更多，品牌标志收尾（纯色底）。

**英特尔日本 50 周年（47 秒，`assets/refs/intel-*.png`）——一句话拆开说的宣言片：**
For 50 years, / Japan defined possible / in computing, / connectivity, / AI, and more. / But 50 years isn't the finish line. / It's the foundation. / The next era is taking shape. / The next 50 starts now. / 标志。
每一屏一小段字，配一段画面（发光方框、城市光网、机房、机器人、隧道光速、透视光线地面、竖直光柱）。

共同点：没有「问题→故事→解决」的铺垫，不用比喻；每一屏一句结论，要么给指标，要么给实景；字少；单一深色调加发光主体；大字居中或面板压在画面上；标志收尾。

## 脚本（13 屏，用这份文案，不要改字）

| # | 大字 | 小字（要点） | 画面建议 |
|---|---|---|---|
| 1 | 准备好，让机器人真正上岗了吗？ | | 发光电路板近景 |
| 2 | AgentOS for Physical Agent | NeuxMind.AI 星尘浩宇 | 产品名亮相 |
| 3 | 为机器人而生的端侧 AI 大脑：感知、决策、执行，本地完成 | | 一排三个场景画面 |
| 4 | 让机器人更聪明 | 端侧物理模型 ｜ 多模态感知 ｜ 任务推理 | 机器人画面 + 左上信息面板 |
| 5 | 一个大脑，适配多种本体 | 四足 ｜ 人形 ｜ 机械臂 ｜ 移动 ｜ 清洁 | 多种机器人 |
| 6 | 芯片中立，算力按需选 | Lite 6 TOPS ｜ Standard 48 TOPS ｜ Pro 最高 275 TOPS | 发光芯片 |
| 7 | 弱网、断网，照常执行 | 本地自主决策 ｜ 实时任务响应 ｜ 异常恢复 | 地球与光弧 |
| 8 | 更快，更小，更省数据 | 神兽 PTM：推理 3.14× ｜ 体积 −66% ｜ 适配数据 −35%（阶段性验证） | 等距 3D 模块板 |
| 9 | 从开发到交付，一条路走通 | 数据与仿真 ｜ 模型训练 ｜ 验证 ｜ 交付 | 工程平台产品画面 |
| 10 | 越用，越强 | 真实数据回流 ｜ 递归自我改进 | 仿真与运行记录画面 |
| 11 | 云端练脑，端侧干活 | | 场景拼图墙 |
| 12 | 下一代 Physical Agent 技术栈 | One Brain, Many Bodies ｜ Work Everywhere | 产品名 + 定位 |
| 13 | NeuxMind.AI | | 字标收尾（纯色底） |

第 8 屏的「阶段性验证」字样必须出现在画面上。数字只能用上表里的，不要新增任何数字、客户名或合作方名。

## 声音

默认不配旁白，只用配乐（参考片是字幕式大字加音乐）。配乐可以直接用已有的 `tools/music_pulse.py` 生成（它读 `<variant>/data.js` 的段落起点在每段开头加一记低音）。

## 素材（只读）

- 字标：`brand/neuxmind-ai.png`（白色、透明底，1580×185）。不要用任何 N 形图标。
- 机器人图片：`assets/robots/*.webp`（360×360，浅色底）。
- 产品界面截图：`assets/shots/*.jpg`（1600×1000 的 2 倍截图；`10-sim-skills`、`15-record`、`16-after-overview`、`27-models`、`29-training-c`、`30-datasets`、`31-task`、`24-robots-running`、`32-live-unitree-go2` 等）。界面里显示的旧产品名不要放大特写。
- 仿真实录帧：`assets/duck/0000.jpg…`（帧时刻在 `assets/duck/times.txt`）。
- 没有真人实拍素材。参考片里的实景镜头，用这些截图、机器人图片和代码生成的发光效果（电路、芯片、地球光弧、等距模块板、光线地面）代替，尽量做出质感。

## 现成的做法（建议照用）

整部片子是一个网页，每个动画都是时间的函数，逐帧截图再合成：

- `src/timeline.js`：在元素上写 `data-at`（段内出现秒数）、`data-a`（rise|fade|left|right|scale|pop|drop）、`data-d`、`data-out`、`data-kb`（推拉镜头）、`data-draw`、`data-grow`、`data-count`、`data-loop`；`window.PAINT` 里放按时间画 canvas 的函数。段落起点和时长来自 `<variant>/data.js` 的 `window.PROMO = {fps:30, duration, scenes:[{id,start,duration,voice_at,subtitles:[]}], duck:{times:[]}}`。
  `brand/` 是一个完整的例子（`brand/index.html`、`brand/brand.css`、`brand/fx.js`），可以参考它的结构，但画面要按上面的参考片重新设计。
- 渲染：`PROMO_VARIANT=codex PLAYWRIGHT_MODULE=<playwright 目录> WORKERS=6 node tools/render.cjs`（先用 `--stills 3,20,40` 出几张单帧检查），帧写到 `out/codex/frames/`。
- 合成：`PROMO_VARIANT=codex python3 tools/music_pulse.py`，然后 `PROMO_VARIANT=codex python3 tools/assemble.py`，成片是 `out/physical-os-promo-codex.mp4`。
  `tools/prepare.py` 不要跑（它要联网做配音）；`codex/data.js` 你自己写，`subtitles` 留空数组、`voice_at` 填 0、`clip` 填一个不存在也无所谓的名字——但 `assemble.py` 会读每段的 `clip` 音频，所以合成时请在 `codex/` 里另写一个只混配乐的小脚本（或用 ffmpeg 一条命令把 `out/codex/frames/%05d.jpg` 和 `assets/audio-codex/music.wav` 合起来，H.264 crf 17、yuv420p、30 fps、AAC 192k、faststart）。

## 交付

1. `promo/codex/` 里的页面、样式、脚本和 `data.js`。
2. `promo/out/physical-os-promo-codex.mp4`（1920×1080，30 fps，约 85 秒）。
3. 最后一条消息用中文写：每一屏的起止时间、画面用了什么、哪些地方没做到或者你拿不准。

如果渲染所需的浏览器在你的环境里起不来，就把页面做完、用能用的办法检查版式，然后在最后的消息里说明，不要绕开限制。
