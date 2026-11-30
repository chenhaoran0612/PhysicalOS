# AgentOS for Physical Agent

> **0.8.0（第 01 轮进化）起，本项目从"Mac 桌面控制台"升级为跨本体机器人操作系统与开发平台。** 目标架构见 [docs/TARGET_ARCHITECTURE.md](docs/TARGET_ARCHITECTURE.md)，进化记录见 [docs/evolution/](docs/evolution/)，全部文档的索引见 [docs/README.md](docs/README.md)。
>
> 当前发布版本 **0.14.0**（第 07 轮）。需求从第 08 轮起以 GitHub issue 下达、每个 issue 一个分支并行开发，由总指挥合并到 `integration` 分支、全量测试并打包后交用户测试，流程见 [docs/AGENT_COLLABORATION.md](docs/AGENT_COLLABORATION.md#issue-驱动的并行开发2026-11-12-起)，进度见 [docs/evolution/live/STATUS.md](docs/evolution/live/STATUS.md)。

## 0.8.0 组成

| 目录 | 是什么 | 运行在 | 文档 |
|---|---|---|---|
| `spec/` | 能力接口标准 v1、manifest v2、技能包 v1、兼容性判定（跨本体的唯一契约） | 各处共用 | [CAPABILITIES_V1](docs/specs/CAPABILITIES_V1.md) · [INTERFACES_V1](docs/specs/INTERFACES_V1.md) |
| `runtime/` | 端侧运行时：HAL、安全监督（限幅/看门狗/急停锁存/停止代数；真机的安全限值按设备填写，没填不能动）、设备上的记录（安全事件、任务结果、操作记录分开保存，磁盘将满时按序清理；遥测保留 1 小时）、向云平台上报告警、可移植技能运行时、v1+v2 网关、仿真四足与机械臂、接设备自己的 ROS 2 Humble 的桥接（安装时选仿真或 ROS 2，只认 Humble，Nav2 可选，话题和 QoS 按设备配置） | 机器人 / Jetson / 任意 Linux | [runtime/README](runtime/README.md) |
| `cloud/` | 云平台：账户/组织/API Key、邮箱验证、token 钱包与账本、模型市场、推理网关、支付接口、设备告警（接收、查看、离线判定）、资料库（文档和驱动安装包分片续传上传，按品牌型号归属：同品牌同型号的机器人共用，旧资料自动归过去，机器人模型（URDF，可带网格）单独一栏，每个品牌型号用确认过的最新一份，见 [资料库按品牌型号归属](docs/MODEL_LIBRARY.md)（issue #51）；上传后自动解析：文档交给 WeKnora（网页 `.html`、`.htm` 由云端先取出文字再交给它，issue #45），URDF 和安装包按规则读，人确认后才可用；文档在知识库里入库成功就是「已入库」，读不出驱动信息也算成功（issue #45）；新类型 `bundle` 存机器人上的程序和场景数据，不解析）、技能库（`/skills`，按组织私有；每个版本属于一个品牌型号，issue #48）、机器人管理层来取调用的 `/device-link/sync`（Key 范围 `device:link`）、第三方开放接口 `/open/*`（Key 范围 `skills:invoke`），见 [云端技能](docs/CLOUD_SKILLS.md)（issue #43） | 服务器 | [cloud/README](cloud/README.md) |
| `sdk/` | Python SDK 与 `nx` 命令行、技能模板与本地测试工具 | 开发者电脑 | [sdk/README](sdk/README.md) |
| `brainos/` `web/` `desktop/` | Mac 桌面控制台（原有功能保留；新增仿真证据隔离与"解除急停"） | Mac | 下文 |

### 5 分钟体验跨本体（仿真）

```sh
pip install -e sdk/                                   # 安装 nx（需 Python 3.10+）
nx sim up --body quadruped                            # 启动仿真四足
nx skill new my-patrol --template patrol              # 从模板创建技能
nx skill check my-patrol && nx skill install my-patrol
nx skill run my-patrol --param 'waypoints=[[1,0],[1,1]]' --authorize --wait
nx sim up --body arm --port 8791                      # 再起一台仿真机械臂
nx skill check my-patrol --all                        # 机械臂 → 不兼容：缺少 base.navigate_to
nx stop sim-quadruped                                 # 停止永远可用
nx sim down
```

详细步骤以 [sdk/README](sdk/README.md) 为准。所有仿真结果都明确标注，**不能作为真机现场证据**；真机、真实模型、真实支付均尚未验证，见 [ROADMAP](docs/ROADMAP.md)。

### 测试

```sh
python3 -m unittest discover -s spec/tests
python3 -m unittest discover -s runtime/tests
pip install -r cloud/requirements.txt && python3 -m unittest discover -s cloud/tests
python3 -m unittest discover -s sdk/tests
python3 -m unittest discover -s tests      # 桌面端（含 tests/test_version.py：各处版本号一致）
```

- `runtime/` 与 `sdk/` 的技能进程沙箱只支持 Linux（`os.waitid`、降权用户），在 macOS 上这两套测试会失败或超时，**不能用 Mac 上的结果判断它们**。在 Linux 容器里跑：仓库只读挂载进 `python:3.13-slim`，复制到容器内，`pip install -r requirements-runtime.txt -r cloud/requirements.txt && pip install -e spec -e runtime -e sdk`，再以非 root 用户运行上面的命令。Mac 上的 Docker Desktop 容器里 `runtime/tests/test_sandbox.py` 有几项会因进程数上限或计时而不稳定（main 上同样如此），判断沙箱改动请以真 Linux 主机或 Jetson 上的结果为准。
- 桌面端有 39 项测试需要内置工程引擎（`.build/agent-runtime/bin/codex`，由 `scripts/prepare_agent_runtime.py` 准备，或设置 `NEUXMIND_TEST_AGENT_BINARY`），缺少时自动跳过；发布前的全量测试必须带上它。
- 浏览器验收脚本是 `tests/*_browser.cjs` + 对应的 `*_browser_fixture.py`，用法写在各脚本开头。

---

## 桌面控制台（0.7.x 原有说明）

面向机器人使用者、开发者和集成商的 macOS 桌面平台框架。核心流程是：创建项目 → 接入本体 → 选用模型与技能 → 开发应用 → 训练 / 仿真 / 测试 → 部署 → 运行维护。

本项目没有预设用户的机器人型号、个人训练服务器或模型供应商。平台可以提供自研端侧模型、开源模型、闭源模型网关、训练与仿真算力，并通过额度与用量框架运营；也允许用户接入自有服务。

## 安装与运行

- macOS 安装包：`dist/AgentOS-for-Physical-Agent-<版本>-arm64.dmg` 或同名 `.pkg`（当前发布版本 0.14.0；`dist/` 不进 Git，由 `scripts/build_macos.py` 生成）。
- 原生宿主使用 Cocoa + WKWebView，内置独立 Python 后端，最终用户不需要安装开发环境。
- 当前构建为 Apple Silicon、macOS 13+ 开发预览。Intel Mac、Windows 尚未构建验证。
- 安装包采用 ad-hoc 本地签名，尚未进行 Developer ID 签名和 Apple 公证。
- 数据存放在 `~/Library/Application Support/AgentOS for Physical Agent/state/`。应用更新不覆盖用户数据。
- 菜单“连接平台服务…”可连接运营方部署的 HTTPS 工作台；本机工作空间保留。当前没有默认的已上线云平台地址。

源码开发（在仓库根目录执行）：

```sh
python3 -m brainos.server --port 8788
```

首次从 Git 获取源码后，先安装运行依赖：

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-runtime.txt
.venv/bin/python scripts/prepare_agent_runtime.py
.venv/bin/python -m brainos.server --port 8788
```

构建 Apple Silicon 安装包需要 macOS、Python 3.12 和 Xcode Command Line Tools（提供 Swift 编译器与系统签名/打包工具）：

```sh
python3.12 -m venv .build/packaging-venv
.build/packaging-venv/bin/python -m pip install -r requirements-build.txt
.build/packaging-venv/bin/python scripts/prepare_agent_runtime.py
.build/packaging-venv/bin/python scripts/build_macos.py
```

源码包含后端、前端、原生宿主、测试、打包脚本、运行时摘要与许可证。上游运行时按 `runtime-lock.json` 下载并校验，不依赖开发者个人登录。用户数据、模型凭据、测试产物、安装包与构建缓存不进入 Git。

后端使用 Python 3.9+；SSH 依赖见 requirements-runtime.txt。工程引擎由 scripts/prepare_agent_runtime.py 按版本和摘要获取。前端无需构建依赖。默认仅监听回环地址；此服务器是本地开发与桌面运行时，不是已加固的公网 SaaS 部署。

## 当前已实现的框架

| 领域 | 实际实现 |
| --- | --- |
| 工作空间 | 打开即登录 / 注册页；注册和找回密码要邮箱验证码；密码哈希、会话（可保持登录）、账户面板（改名、改密码、退出）、账号数据隔离、项目隔离、持久化，见[账号与邮箱验证](#账号与邮箱验证)；工作台（原来叫任务工作台，issue #52）是这个账户全部任务的概览（数量、名称、大小一致的卡片；首次使用引导只在账号第一次进来时显示，issue #46），可以新建和删除任务（还有运行中的会话或流程等的任务不能删），一个任务的页面在 `#task`，列出它绑定的机器人应用（issue #50），页上的「技能与配置」按机器人列出认识的地点、装了哪些技能、每个技能在应用步骤和最近一次直接运行里的参数（issue #46），以及每个技能直接运行过几次、最近一次的结果（issue #52），见 [任务工作台](docs/TASK_WORKBENCH.md)（issue #44）和 [工作台页面精简](docs/WORKBENCH_UI.md) |
| 本体 | SSH 自主调查、带证据的软硬件档案、按平台的本体类型清单登记（内置四足和机械臂，可以添加和删除，见 [本体类型清单](docs/BODY_TYPES.md)）、适配器连接与能力发现；SSH 可直连或经跳板机（可以多级，最多 5 级；每一级的指纹逐个确认并固定，连不上时说明是第几级），可粘贴一条 ssh 命令自动填表（`-J a,b,c`、多级 ProxyJump 和嵌套写法 `ssh 用户@跳板机 'ssh 名称'` 都认，名称由它所在那一级跳板机上的 SSH 配置解析，配置里的 ProxyJump 会加进路线）；已接入的 SSH 机器人可随时点“验证 SSH 连接”，按保存的连接逐级登录一次，显示系统、架构和耗时，登录不上时写明卡在哪一跳；真机只读状态页（每分钟读取一次：主机、负载、内存、磁盘、温度；全部硬件及其驱动和工作状态；正在运行的系统服务、ROS 等机器人中间件进程、Docker 容器和占用资源最高的进程），见 [工程引擎说明](docs/ENGINEERING_ENGINE.md#跳板机与真机实时状态)；后台心跳每分钟一次，卡片上显示未接入 / 接入中 / 在线 / 离线，最近一次心跳的时间和离线原因在「实时状态」里（issue #53），连续 3 分钟没有心跳才算离线，恢复后自动回到在线；真机的“设备档案”把系统、硬件、ROS 2（节点、话题、动作、服务）和资源占用合成一份，只读，见 [设备档案](docs/DEVICE_PROFILE.md)；读过设备档案后按本体类型核对运控驱动应有的 ROS 2 话题和动作（按消息类型认，名称可以不同），缺少时指出缺的是哪个接口、应有的话题或动作和消息类型，作为一种硬件问题交给修复助手，修复后重新读取 ROS 2 核对；驱动齐全的设备不显示入口；见 [运控驱动检查](docs/MOTION_DRIVER_CHECK.md)；缺运控驱动时，修复助手先查资料库里的驱动安装包，送到设备装上并启动；启动驱动的那一条命令要有人在现场确认（开了默认允许执行也一样）；全程不发运动指令，不碰急停锁存和设备上的运行时，见 [运控驱动的安装](docs/REPAIR_DRIVER_INSTALL.md)；接入了设备端运行时的真机要先在控制台里填写安全限值才能运动；设备端运行时可以接设备自己的 ROS 2 Humble（安装脚本 `NX_ADAPTER=ros2`，不是 Humble 就拒绝并写明原因；话题名、QoS、Nav2 按设备配置），见 [接设备自己的 ROS 2](runtime/README.md#33-接设备自己的-ros-2-humbleissue-21需求-r1-03)；控制台里可以给经 SSH 接入的机器人设置真实本体：卡片「更多功能」里的「本体设置」，从机器人只读读取 ROS 2 环境和设置，填本体配置（话题名、限值、机器人认识的地点和要运行的程序），再「安装管理层」，以后只改本体配置时「应用到机器人」；没有在真机上走过，见 [真实本体](docs/ROBOT_BODY.md)（issue #38 后续）；已接入的 SSH 机器人在“配置连接”里原地修改连接（打开接入时的 SSH 表单，凭据不回显、留空沿用已保存的，地址变了重新确认指纹，调研、修复或硬件扫描进行中也能保存，正在运行的会话留在它开始时的那台机器上），见 [修改 SSH 连接](docs/ENGINEERING_ENGINE.md#修改-ssh-连接issue-9)；真机的卡片可以“删除”（连同它的 SSH 连接、保存的登录信息、调研与修复记录和硬件扫描一起从这台电脑上删掉，不登录机器人；调研、修复、硬件扫描或本体适配流程运行中不能删），见 [删除机器人](docs/ENGINEERING_ENGINE.md#删除机器人issue-11)；连接后自动做只读硬件扫描（设备表与问题列表），内置 Skill `hardware-init` 修复问题并重新扫描验证：默认允许执行（命令通过产品检查后直接执行并留记录，少数看不清的命令仍先问），也可以逐条审批；软件修不了的问题只标注为“等待现场处理”，人工标注已处理后才能再交给助手，见 [硬件初始化](docs/HARDWARE_INIT.md)；读到的情况分成故障、待确认和提示：只有直接读到不能用、并且说得出阻塞了什么的才算故障（卡片上只有故障是红色），运控接口没读到不再算故障，旧的扫描记录在打开工作区时按新规则重新定级一次（issue #47）。调研入口按状态打开（未调研是开始表单，调研中是实时进展，调研完是报告）；调查和硬件修复都不设 Token 和时间上限，由用户停止；报告上可以重新调研（先只读硬件扫描，再做不读旧档案的完整调研）和逐条审批的对话修复，见 [工程引擎说明](docs/ENGINEERING_ENGINE.md) 和 [硬件初始化](docs/HARDWARE_INIT.md)；通过 SSH 接入的机器人，在卡片上点“接入管理层”就能管理它上面的运行时，不用开隧道、不用填地址，断了自动重连（[RUNTIME_LINK](docs/RUNTIME_LINK.md)）；经 SSH 接入的机器人点“安装管理层”即可装上并接入管理层：控制台自带安装包，检查设备、上传（断点续传）、安装、生成令牌、启动、接入全部自动完成，不用 sudo、不登录机器人；已有管理层时先问怎么处理（[RUNTIME_INSTALL](docs/RUNTIME_INSTALL.md)）；安装时勾选“装好后设置开机自启”（或之后在「实时状态」的“开机自启”一行设置），控制台先列出要以管理员身份执行的每一件事，确认后登记系统服务：机器人断电重启后管理层自己起来、重新在线；sudo 密码只用这一次、不保存。没有 sudo 时照常运行，「实时状态」里标“未开机自启”并写明原因（[RUNTIME_AUTOSTART](docs/RUNTIME_AUTOSTART.md)） |
| 模型 | 自有推理服务接入、平台模型目录、来源分类、契约、调用、端侧模型包部署接口。工程助手的大模型只对接 TokenFans，在“云平台账户”页配置（粘贴 API Key，或用账号登录一次自动读取 Key）：本体调查、工程任务、协作流程、本体适配和硬件修复都用那里选定的默认模型，费用从 TokenFans 余额扣除，见 [工程引擎说明](docs/ENGINEERING_ENGINE.md#tokenfans工作空间默认模型issue-4) |
| 技能与应用 | 技能定义、模型绑定、参数化顺序编排、超时、成功 / 停止条件、不可变应用版本；机器人有品牌和型号（设备上报，没上报时添加机器人要填写），机器人应用、登记的技能和云端技能版本都属于一个品牌型号：同品牌同型号的机器人都能检查、现场测试和发布同一个应用，其他品牌型号的不能用，现场测试证据和发布仍按台算，见 [品牌型号](docs/ROBOT_MODEL.md)（issue #48）；装好的技能包可以直接运行，真机也可以：装好后直接进入运行表单，输入框按技能声明的参数生成；真机运行前要两项确认（现场有人看着、急停够得着；授权执行），缺一项后端什么都不发，没填安全限值时表单里先提示；操作记录和审计里记下是不是仿真、有没有现场确认，见 [直接运行技能](docs/SKILL_RUN.md)（issue #42）；机器人属于账号，不属于某个任务：所有任务共用同一批机器人，删除任务不动机器人，旧数据在打开工作区时迁移一次，见 [机器人属于账号](docs/ROBOT_SCOPE.md)（issue #42 第二部分）；新建任务时选“用哪台机器人来做”（可以之后再选、之后更换，几个任务可以选同一台；选了的任务只显示这一台，issue #42 第三部分）；应用属于账号，任务绑定账号里的应用、不在任务里开发（多对多，删除任务只解除绑定）；一个任务只用一个品牌型号的应用：选了机器人的任务由这台机器人决定，没选的由第一个绑定的应用决定，并显示这个品牌型号的机器人，见 [任务绑定应用](docs/TASK_APPS.md)（issue #50）；技能包可以发布到云平台的技能库（只在自己组织内可见），从云端装到机器人；机器人上的程序和场景数据可以收进云端、再装回机器人；第三方经云平台的开放接口调用机器人上的技能：机器人上的管理层自己向云端取调用（只出不进，只走 HTTPS），运动类技能要主人在控制台里按机器人、按技能打开“允许远程调用”，停止随时可用；控制台侧栏有「技能发布」（发布、版本、删除）和「技能加载」（把一个版本装到机器人）两页，机器人页面新增「远程调用」「程序和场景数据」两节，见 [云端技能](docs/CLOUD_SKILLS.md) 和 [控制台部分](docs/CLOUD_SKILLS_CONSOLE.md)（issue #43） |
| Agent | 内置工程运行时、持续会话、文件修改、命令与测试、审批、产物；仍可接入远程执行器；「工程助手」（含协作流程）、「助手工具」、「自有服务」三个页面暂时隐藏，只隐藏不删除，后端接口和保存的数据不变，机器人调研、硬件修复、本体适配照常可用，见 [暂时隐藏的页面](docs/HIDDEN_PAGES.md)（issue #49） |
| 协作流程 | 自定义角色和阶段、独立模型与扩展、串行执行、交付快照、逐阶段验收、重试与总预算；页面随工程助手暂时隐藏（issue #49） |
| 训练 | 平台或自有执行器，声明式任务、提交、同步、取消、检查点与指标引用 |
| 仿真 | 场景注册、引擎与版本引用、仿真执行器和任务、记录与产物；应用交付清单里的「仿真环境」：用空场地，或由工程助手按应用步骤、任务说明和资料写出环境、人确认后，启动 MuJoCo 仿真机器人（用这个品牌型号在资料库里确认过的 URDF），应用和技能在里面运行，「实时状态」里能看到画面；底盘和四足直接移动机身、不模拟步态，结果不算现场证据；应用内置 MuJoCo 引擎（约 22 MB），见 [MuJoCo 仿真](docs/MUJOCO_SIM.md)（issue #51）；「添加仿真机器人」按类型（机械臂、轮足机器狗、四足机械狗、双足机器人、其他）、品牌、型号选择，内置宇树 Go2 / G1 / Z1、云深处 绝影 Lite3 / 山猫 M20、智元 A3、智身 钢镚 L2-U、星玑 CS1 八个型号的 URDF 模型，在 MuJoCo 里仿真；模型文件不在仓库里，打包时生成（`scripts/robot_models.py`），见 [仿真机器人档案](docs/SIM_PROFILES.md)（issue #54） |
| Harness | 能力、依赖、版本和停止条件静态检查；外部测试任务；设备端现场证据 |
| 部署 | 现场证据与精确应用 / 本体版本匹配，设备端发布、启动和停止请求 |
| 平台运营 | 资源上架与实际服务握手、模型上架、平台私有凭据隔离 |
| 用量 | 整数额度点定价、用量预算预留、服务端计量结算、账本、额度申请 |
| 桌面 | 原生窗口、菜单、独立后端、平台地址设置、数据目录、安装包脚本；控制台自己的下拉框、同色系的悬停状态，运行中不显示代码和 JSON（要批准的命令除外），规则见 [界面风格](docs/UI_STYLE.md)；对话框的标题和操作按钮固定可见，内容在中间滚动；机器人的对话框共用一个写法：标题是这个对话框做什么，机器人名在下面，从卡片打开实时状态、设备档案、硬件初始化、配置连接、管理层时，标题下有一行可以直接切到同一台机器人的其他几个，见 [我的机器人](docs/ROBOTS_PAGE.md#机器人的对话框第二部分)（issue #41）；「我的机器人」页面上不放说明文字，没有底部的折叠行，「助手模型」「本体类型清单」在页头的「设置」里（issue #41 第三部分）；卡片只有机器人的图片（清单里有图的型号用它自己的图，其余按类型画）、名称、在线与否、品牌 · 型号、下一步和「实时状态」「更多功能」，地址、状态标签、开机自启等都在「实时状态」上方的概览里，有已证实的问题时「实时状态」按钮上有红点；品牌和型号从两个下拉列表里选，清单里没有的选「其他」手填（issue #53） |

## 必须区分的未完成项

- 不随产品提供假模型或假机器人。真实自研权重、开源部署包、闭源服务凭据需要运营方配置。
- 没有内置任何厂商机器人驱动；`RobotAdapter` 协议和 Edge Agent 网关已经提供，实际驱动与现场资格需要按型号实现。
- 训练器、仿真执行器与平台模型网关由服务协议连接。当前未连接实际训练集群或物理仿真后端，也未启动真实训练。
- 内置工程 Agent 已支持自主调查、工程工具、Skills、HTTP MCP 和串行多角色协作。真实模型 API 由用户或平台提供；OAuth、本地 MCP 进程、浏览器控制、云端执行、并行与分支流程尚未完成，详见 [工程引擎说明](docs/ENGINEERING_ENGINE.md)。
- 仿真目前包括场景与运行管理，以及应用的 MuJoCo 仿真（画面大约每秒两帧，底盘和四足不模拟步态，只用编造的机器人模型试过，issue #51）；没有完成嵌入式 3D 编辑器或 Continuum 引擎集成。
- 端侧模型“一键部署”需要兼容设备提供 `model.install` 能力、运行时声明并校验实际包摘要。安装模型不等于已经通过任务验收。
- 当前额度以平台点计量；未设定人民币 / 美元汇率，未接入真实支付渠道、支付回调、发票或自动采购。额度申请不会伪造支付成功。
- 本地账号 / 运营存储是可运行框架；多节点 SaaS、团队 RBAC、数据库迁移体系、强隔离、云端 IAM、支付安全审计和生产服务 SLA 仍需要建设。

## TokenFans 默认模型

- 在“云平台账户”页连接；“平台模型与算力”页不再提供工程模型，只留一条指向“云平台账户”的提示。以前配置的自有模型 API、平台付费模型和云平台模型在界面上不再提供，记录仍保留，历史会话和流程照常可读、可继续。
- API Key 只保存在 `<工作空间>/credentials/tokenfans.json`（文件权限 0600），绑定校验时的 TokenFans 地址；账号登录用的密码不保存。页面、状态快照和接口返回里都没有完整 Key。
- 环境变量 `NEUXMIND_TOKENFANS_URL` 可把地址指向测试替身或自建的兼容服务（必须是 HTTPS，只有本机地址允许 HTTP）。
- 接口：`/api/model-compute/{key,login,models,default,disconnect}`；状态快照里的 `model_compute` 只有摘要。其他模块直接调用大模型时用 `platform.model_compute.default_llm()`，走工程引擎时不传 `model_id` 即可。
- 目前只在本机 TokenFans 替身上验证过（`tests/test_model_compute.py`、`tests/tokenfans_browser_fixture.py`），没有调用过真实的 TokenFans 服务。

## 账号与邮箱验证

应用打开后先显示登录 / 注册页，登录后才进入工作空间。会话记在 HttpOnly cookie 里，勾选“保持登录”时会话保留 30 天，否则 12 小时。侧栏底部是账户菜单：账户信息（改名、改密码）、云平台账户、用量与账单、使用指南、退出登录（「助手工具设置」「服务连接」随它们的页面暂时隐藏，issue #49）。登录应用时同时登录云平台（资料库），见 [docs/CLOUD_AUTO_LOGIN.md](docs/CLOUD_AUTO_LOGIN.md)（issue #36）。

- 注册和找回密码都要填邮件里的 6 位验证码：10 分钟内有效，60 秒后才能重发，同一邮箱每小时最多发 5 次，输错 5 次作废。新密码至少 10 个字符，同时包含字母和数字。
- 邮件服务按顺序读取：环境变量 `NEUXMIND_SMTP_HOST`、`NEUXMIND_SMTP_PORT`、`NEUXMIND_SMTP_USER`、`NEUXMIND_SMTP_PASSWORD`、`NEUXMIND_SMTP_FROM`、`NEUXMIND_SMTP_FROM_NAME`、`NEUXMIND_SMTP_SSL`；或 `<状态目录>/mail.json`（同名小写键，不带前缀）。配置、检查命令和失败提示见 [docs/MAIL_SERVICE.md](docs/MAIL_SERVICE.md)（issue #37）；`python3 -m brainos.mailer --state-dir <状态目录> init|check|test <邮箱>` 可生成配置模板、检查登录、发测试邮件。写错的 `mail.json` 会在发信时报错，不会被当成未配置。
- 验证码邮件带纯文本和 HTML 两个版本，不加载外部资源、没有链接，发件人显示为 `AgentOS for Physical Agent`（`from_name` 可改）。
- 没有配置邮件服务时邮件不会发出，验证码写到 `<状态目录>/mail-outbox.txt`（权限 0600），注册页会显示这个路径。
- 没有配置邮件服务时还会启用一个内置测试账号（`brainos/auth.py` 的 `TEST_EMAIL`），用来在配置邮件之前试用。它的密码写在公开的源码里，不要在它名下放真实资料；环境变量 `NEUXMIND_TEST_ACCOUNT=0` 可以关掉它，配置了邮件服务后它在下次启动时自动停用（`mail.json` 写错了也算已配置）。
- `NEUXMIND_MAIL_DEV_ECHO=1` 只给自动化测试用：没有配置邮件服务时，验证码随接口返回。浏览器验收脚本经 `tests/gate_helper.cjs` 走登录页。

## 运营配置

本地运营账号通过启动时显式指定邮箱授权，不允许用户自行提升权限：

```sh
python3 -m brainos.server --operator-email operator@example.com
```

注册该邮箱后，在“平台资源 → 运营管理”上架资源和模型。资源上架必须先通过 `platform.service.v1` 服务握手。供应商凭据保存在运营目录，普通工作空间只能看到公开资源信息。

平台作业创建时预留额度，提交时传递 `max_units` 与 `max_minutes`。执行器必须实施硬预算。成功、失败或取消后的可信 `usage_units` 与 `usage_evidence_ref` 用于结算；网络超时、未知结果或缺少计量证据保留预留，等待核对，不自动重复执行。定价由资源版本固定，旧任务保留原价格。

## 云平台本地运行

云平台（`cloud/`）可以在本机 Docker 里运行（PostgreSQL 16 + 云 API，自动写入演示数据），这是演示配置，不是生产部署：

```sh
docker compose -f cloud/compose.yaml up -d --build --wait   # http://127.0.0.1:8800
NX_DEMO_CLOUD=docker python3 scripts/demo.py up             # 或：演示脚本改用 Docker 里的云平台
```

细节与注意事项见 [cloud/README.md](cloud/README.md#本地-docker演示用不是生产部署)。

## 工程结构

```text
brainos/
  auth.py         工作空间身份与会话
  cloud_auto_login.py 登录应用时一并登录（或注册）云平台，旧版本的登录退出一次
  recipes.py      服务方案、可视化参数与任务确认
  contracts.py    机器人、模型与执行器协议
  connector.py    显式接入地址的 HTTP 调用
  service.py      项目、资产、任务、测试与部署
  task_remove.py  删除任务：先检查不能删的情况（还有机器人、运行中的会话 / 流程 / 作业、未结算的预留额度），再删它的记录
  commerce.py     平台目录、模型目录、预算与账本
  model_compute.py TokenFans 连接、凭据文件与工作空间默认模型
  engineering.py  自主调查、档案、工程会话和模型计量
  extensions.py   工程 Skill 版本与 MCP 工具管理
  workflows.py    多角色阶段执行、交接快照与验收
  agent_runtime.py 内置 app-server 生命周期与协议
  device_access.py SSH 探针、主机指纹与受控配置读取（直连或经多级跳板机）
  ssh_route.py    多级跳板机：路线、逐级确认指纹、名称解析与 ProxyJump、旧记录迁移
  heartbeat.py    SSH 设备的后台心跳与未接入 / 接入中 / 在线 / 离线状态
  connection_verify.py 验证 SSH 连接：逐级登录一次，读系统与架构，报卡在哪一跳
  device_status.py 真机只读状态（固定命令，不经过模型；完整读取含硬件与软件）
  device_software.py 真机正在运行的软件：服务、容器、进程（固定只读命令与解析）
  device_profile.py 设备档案：系统、硬件、ROS 2、资源占用合成一份记录
  ros2_profile.py ROS 2 的只读命令（从机器人节点进程取 ROS 设置）与解析
  motion_drivers.py 运控驱动检查：按本体类型核对 ROS 2 话题和动作，缺少的接口成为硬件问题，修复后重读 ROS 2 核对
  driver_repair.py 修复助手安装并启动运控驱动的规则：产品加载的 ROS 2 环境、启动前的现场确认、资料库安装包的查与送、仍然拒绝的运动和解锁命令
  repair_materials.py 修复会话读这台设备可用的资料（只取人确认过的解析结果），写进会话工作目录
  device_transfer*.py 向设备传文件：分块、压缩、续传、设备端 SHA-256 核对（给安装和升级用，没有界面）
  runtime_install.py 在控制台里安装管理层（检查、上传、安装、启动、接入、清理）
  runtime_autostart.py 开机自启（列出、确认、登记 / 取消 systemd 服务）
  runtime_package.py 随控制台发布的管理层安装包
  ssh_edit.py     修改已接入机器人的 SSH 连接（原地替换连接记录，凭据不回传；机器人忙时也能保存，运行中的会话不跟着换机器）
  robot_remove.py 删除真机：连同 SSH 连接、保存的登录信息、调研与修复记录及其本机文件（不登录机器人）
  hardware_scan.py 连接后的只读硬件扫描与结果解析
  hardware_init.py 硬件修复会话：默认允许执行或逐条审批、危险命令拒绝、重新扫描与修复记录
  repair_policy.py 修复时哪些命令不问就执行、哪些仍先问；软件修不了的问题的标注与人工“已处理”标记
  investigation.py 调研状态、重新调研与对话修复
  safety_limits.py 设备安全限值的读取与填写（存在设备端运行时，填写人取登录账号）
  skill_run.py    直接运行已装技能：仿真与真机的区分、真机的现场确认、操作记录和审计字段
  cloud_skills.py 云端技能库在桌面端的一侧：发布技能包、列出和下载、从云端安装到机器人
  remote_calls.py 机器人上每个技能的“允许远程调用”开关和远程调用记录（经管理层）
  robot_bundle*.py 机器人上的程序和场景数据收进云端、装回机器人（固定的两段设备脚本）
  body_types.py   本体类型清单（内置四足和机械臂；添加、删除、在用检查）
  material_library.py 资料库：把页面的分片上传转发到云平台
  material_parse.py   资料解析结果的读取、修改、确认和重新解析（转发到云平台）
  skills/          随应用发布的内置 Skill（hardware-init）
  httpd.py        控制台与设备网关共用的 HTTP 服务器（绑定时不做反向 DNS）
  edge.py         设备端网关与幂等请求记录
  store.py        本地 SQLite 持久化
  server.py       桌面 API 与静态资源
web/              产品工作台
desktop/          原生 macOS 宿主与安装说明
scripts/          可重复打包脚本、演示脚本、版本号统一改写（set_version.py）
tests/            测试专用协议替身与验收
docs/             系统架构、接入契约和交接
```

## 验证与打包

```sh
.build/packaging-venv/bin/python -m unittest discover -s tests -v
node --check web/app.js
node --check web/engineering.js
node --check web/extensions.js
node --check web/workflows.js
node --check web/journey.js
node --check web/planner.js
for f in web/*.js tests/*.cjs; do node --check "$f" || echo "FAIL $f"; done   # 全部前端文件
# 发版时先统一改写版本号（构建脚本、后端、引擎客户端、关于窗口、Info.plist、安装说明、冒烟测试）：
python3 scripts/set_version.py 0.15.0        # 不带参数则列出各处当前版本
# 在独立构建环境安装 PyInstaller 和 requirements-runtime.txt 后：
.build/packaging-venv/bin/python scripts/prepare_agent_runtime.py
.build/packaging-venv/bin/python scripts/build_macos.py
```

`scripts/build_macos.py` 会先删除再重建 `dist/AgentOS for Physical Agent.app`：从某个工作区打包前，先退出从那里启动的 App。

测试设备与模型仅位于 `tests/`，不会包含在产品模型库或正常启动流程中。测试通过证明平台协议和门禁，不证明真实机器人的动作、安全或任务可靠性。

用户路径与页面设计见 [用户体验约定](docs/USER_EXPERIENCE.md)。

训练与仿真任务支持服务声明的可视化方案，协议见 [任务配方](docs/JOB_RECIPES.md)。未声明配方的服务继续使用高级 JSON 配置。

0.6.3：训练完成后可保存产物到模型库，保留来源与指标；模型详情提供配置调用、调用测试和来源任务入口。保存产物不会自动加载权重或生成端侧部署包。详见 docs/USER_EXPERIENCE.md 与 docs/JOB_RECIPES.md。

0.6.3：新增应用交付清单，将工作步骤、配置检查、现场测试、发布和启动衔接到同一个应用版本；较新的失败或未确认现场测试会阻止旧报告用于发布/启动，停止请求保持可用。

0.6.3：应用支持复制修改、步骤重排、新旧变更预览与版本历史。保存新版本保留旧应用及证据，重新开始配置检查和现场验证。


0.7.0：Mac 本体调查升级为持续的原生 Agent 会话。基础体检、任意 SSH 调查命令审批、新目录读取授权、长文件/证据分页、本地分析、带证据档案和覆盖缺口已接通。新增搜索工具随包分发；用户可选择平台模型或自有 Responses API。真实模型验收与协议/安装包验证分别记录在 docs/HANDOFF.md。

0.7.1：本体档案支持分类筛选、关键词搜索、历史版本阅读、与上一版对比及可读证据。历史条目缺席仅标为“本版未记录”，不推断设备移除。可从当前档案预填未知项，确认后继续原调查会话。
