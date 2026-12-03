# 内置工程引擎与自主本体接入

更新：2026-11-03，产品 0.7.0。源码、产品名称与运行时来源分开管理。

## 产品流程

用户创建项目，选择平台工程模型或配置自有模型 API，然后提供机器人 SSH 地址、用户名和认证方式。连接前显示 SSH 主机指纹，认证成功后创建本体资产。Agent 通过受控工具调查系统、计算硬件、总线、传感器、网络、进程服务、软件、机器人中间件和容器；允许目录内的文本配置与源码可分页读取；发现额外目录或需要专用 SSH 命令时，向用户展示具体请求，批准后继续同一会话。

Agent 将发现分类到系统、计算硬件、传感器、执行器、接口、软件、中间件、服务、模型与配置。每个条目必须引用当前会话保存的设备证据；缺失信息列为未知。档案不可变、按版本留存，归属于项目中的本体。连接成功、调查完成均不会授予控制或部署资格。

工程任务读取项目和本体档案，在专属工程目录开发适配器、技能、仿真配置或 Harness，调用文件编辑、命令执行与本地测试工具。会话保存计划、流式消息、命令输出、文件差异、审批、问题、Token 报告及产物清单；用户可以停止、继续和导出。工程任务生成代码不等于已完成厂商驱动或实机验收。

## 已接入能力与后续范围

| 能力 | 当前状态 |
| --- | --- |
| 原生开源工程运行时 | Codex Rust app-server 0.146.1 随 macOS 安装包分发，stdio JSON RPC |
| 持续会话 | thread/start、thread/resume、turn/start、turn/interrupt |
| 工具执行 | 批量基础体检、单项复查、完整证据分页、SFTP 读文件；单次审批的 SSH 命令与会话目录扩展；本地原生命令、文件修改与分析 |
| 交互 | 流式事件、任务计划、差异、提问和单次权限审批；并发请求排队 |
| 多 Agent | 产品级串行角色编排、阶段验收与交付快照已实现；运行时子 Agent 功能保留，但尚未做真实模型协作验收；并行与分支流程未实现 |
| 工程模型 | 只对接 TokenFans（工作空间级，在“云平台账户”页配置，见下文）；自有 API、平台网关与云平台模型的后端路径保留给历史会话，界面不再提供 |
| SSH 接入 | 密码、私钥、本机 SSH 密钥（SSH Agent 和 ~/.ssh 默认密钥文件）；钉住主机指纹；只读调查和限定目录 SFTP；直连或经跳板机（可以多级，最多 5 级）；真机只读状态页（全部硬件与驱动、正在运行的软件，每分钟读取一次）；后台心跳与在线 / 离线状态 |
| 本体档案 | 按机器人保存版本、原始证据、未知项、适配建议 |
| Skills | 项目内创建、导入 SKILL.md/文本技能包、导出、停用与不可变版本；任务明确选择并原生加载 |
| MCP | HTTP 服务配置、Bearer 认证、工具发现、允许列表、原生调用与逐次审批；OAuth、本地进程和插件市场未实现 |
| 浏览器/桌面控制、网络工具 | 当前工程沙箱默认关闭；尚未提供对应产品权限与执行环境 |
| 云端执行、托管连接器、账号订阅 | 不包含在开源 harness 中；需要独立服务与授权，未复制 Codex Desktop 云服务 |
| 串口、USB、厂商专有发现 | 后续连接插件；现有 RobotAdapter HTTP 接入保留 |
| 实机写入与自主上岗 | 当前 SSH 仅调查；安装驱动、修改设备、动作验证仍经专门执行与现场验收流程 |

“集成全部能力”作为产品路线，不把随包携带二进制等同于全部功能已经产品化。后续按本体发现、工程执行、工具与 Skills/MCP、远端隔离执行、模型运营的顺序扩展，复用同一运行时与会话模型。

## 隔离与凭据

每个会话有独立 runtime-home/workspace；不复用安装机器上的 Codex 登录或个人配置。SSH 密码/私钥、模型 API Key 保存在权限收紧的本机用户存储，不进入普通快照、PROJECT.json 或调查工具的上下文。模型令牌通过子进程环境注入，不写入启动参数和配置文件。当前本地秘密存储依赖操作系统账户和文件权限，尚未迁移到系统钥匙串。

调查模式启用专属本地工作目录的原生命令、文件修改、计划与运行时协作工具；本机和机器人明确区分。基础探针和授权目录的 SFTP 读取自动执行；任意 SSH 命令必须逐次展示原命令、目标、用途、时限并由用户批准，目录扩展仅限当前会话。任意远端 shell 并没有只读沙箱，不能把模型的“只读用途”当成权限保证；SSH 账号应按现场要求配置权限。额外本机网络/文件系统权限在调查模式仍被拒绝。配置读取通过规范路径检查，拒绝凭据目录、敏感文件、越界链接、设备与管道；长文本和目录支持分页，输出过滤敏感字段。工程模式默认仅允许专属目录写入、最小系统与所选 Skill 目录读取，禁止 shell 工具网络；MCP 连接由独立客户端经明确配置访问。额外权限由用户审核；用户批准的权限可能扩大边界。外部设备内容视为数据，不能改变产品策略。

## 模型与费用

自有 API 必须支持 Responses 流式工具调用；并非任意模型名称都保证兼容。非回环地址要求 HTTPS。Token 上限是观察限额，收到用量事件后中止，单次请求可能超额；展示运行时报告的可见主/子会话用量，以供应商账单为准。

### TokenFans：工作空间默认模型（issue #4）

“云平台账户”页顶部连接 [TokenFans](https://tokenfans.ai/integrations/api)（OpenAI 兼容网关）。**桌面端的大模型只对接 TokenFans**：本体调查、工程任务、协作流程阶段与本体适配都使用这里选定的默认模型，工程模型对话框和所有模型选择框只提供 TokenFans；“平台模型与算力”页只保留一条指向“云平台账户”的提示。云平台本身（网关上游）不变。

其他来源（自有 API、平台付费模型、云平台网关模型）不再在界面中提供：状态快照的 `agent_models` 只列出可用的 TokenFans 配置；已有的其他配置仍保留在本机注册表中，旧会话与旧流程可以继续读取和运行，后端接口（`/api/engineering/models` 等）也保留，供测试与历史数据使用。浏览器验收脚本（`tests/engineering_browser.cjs`、`discovery_browser.cjs`、`workflows_browser.cjs`、`extensions_browser.cjs`、`ux02_browser.cjs`、`cloud03_browser.cjs`、`journey_browser.cjs`、`adaptation_browser.cjs`）已迁移：夹具启动带路由的 TokenFans 替身（`TokenFansFixture(routes={模型 ID: 该流程的 Responses 夹具})`，按请求的 `model` 转发 `/codex/v1/responses`），脚本经 `tests/tokenfans_browser.cjs` 在“云平台账户”页粘贴替身 Key 并按流程切换默认模型；`cloud03` 断言对话框只提供 TokenFans，云平台模型改经后端接口添加和启动，再在界面核对云端计量、错误提示与本机账本。`adaptation_browser_fixture.py` 让工作空间开局即已连接（与粘贴 Key 同一后端路径），脚本断言本体适配用的是 TokenFans 模型。SSH 接入后先出现硬件初始化（#2），脚本从其中进入本体调查。

- **两种连接方式**：粘贴 `sk-tkf-` API Key；或用 TokenFans 账号的邮箱 + 密码登录一次——桌面端调用 TokenFans 控制台接口 `POST /auth/login` → `GET /auth/my-key`（读取账户 Key）→ `GET /v1/me/billing/balance`（余额，仅展示）→ `POST /auth/logout`。这些控制台接口不在 TokenFans 公开 API 文档中，可能变化；失败时改用 API Key。密码与控制台令牌只用于这一次交换，**不保存**。
- **校验与模型列表**：用 Key 调用 `GET {origin}/codex/v1/models`（Codex 路由，面向编码 Agent）；工程引擎的 `base_url` 为 `{origin}/codex/v1`，以 Responses 协议调用。
- **页面不留凭据**：粘贴 Key 与账号登录的对话框关闭后立即清空其中的密码框，完整 Key 和密码不会留在页面的输入框、状态或浏览器存储中。
- **凭据**：Key 只写入 `<workspace>/credentials/tokenfans.json`（目录 0700、文件 0600），并绑定校验时的 TokenFans 地址（地址变化即视为未连接，Key 不会发往其他地址）；不进入注册表、状态快照、审计事件或接口响应，运行时经环境变量交给引擎。请求拒绝重定向，避免 Bearer 凭据被转发。
- **默认模型配置**：每个项目自动维护一条 `billing=tokenfans` 的托管模型配置（`agent-model-tokenfans-<project_id>`），跟随默认模型变化；新建项目时自动创建。断开连接或默认模型下架时，该配置保留（供已有会话引用）但标记不可用、不再出现在选择框，任务启动前给出明确提示。已开始的会话保持其启动时的模型；协作流程的每个阶段固定使用定义流程时记录的模型（之后改默认模型不影响已建流程；该模型下架时阶段启动前给出提示）。
- **计费**：费用由 TokenFans 账户按用量扣除（不经过本机额度账本）；Token 观察限额与自有 API 相同。
- **地址覆盖**：`NEUXMIND_TOKENFANS_URL`（测试或自建兼容服务）；须为 HTTPS，仅本机地址允许 HTTP。
- **给其他模块的入口**：直接调用大模型的桌面端模块（如 #2 硬件扫描）用 `platform.model_compute.default_llm()`，得到 `model`、`base_url`（OpenAI 兼容根 `{origin}/v1`：chat/completions、responses、messages）、`engine_base_url`（Codex 路由）与 `api_key`；未连接或没有默认模型时抛出中文 `ValueError`。Key 只用于当次请求，不得保存、记录或返回给界面。经工程引擎运行的任务不需要它：调用 `Engineering.start_work` / `resolve_model` 时不传 `model_id` 即用默认模型。注意：默认模型取自 Codex 模型目录，在 `/v1` 路由上可用性需用真实 Key 验证。
- **接口**：`/api/model-compute/key`、`/login`、`/models`（刷新列表）、`/default`、`/disconnect`；状态快照中的 `model_compute` 只含摘要（`key_hint` 为脱敏 Key）。
- **测试**：`tests/test_model_compute.py`（本机 TokenFans 替身 `tests/tokenfans_fixture.py`，不调用付费服务）；界面验收 `node tests/tokenfans_browser.cjs CONFIG.json [截图目录]`（夹具 `tests/tokenfans_browser_fixture.py`）：直接冷启动在“云平台账户”页（桌面端“刷新”即如此）时无页面错误且自动刷新照常运行、所有页面作为首个页面打开时无页面错误、未连接状态与“平台模型与算力”指引、格式错误与被拒的 Key、Key 连接、切换默认模型与刷新、账号登录（错误密码、余额）、900 px 布局、断开连接，每一步检查页面中没有完整 Key 和密码；同一文件被其他脚本 `require` 时只提供 `connectTokenFans` / `useTokenFansModel`。真实 TokenFans 与 Codex 的兼容性需用户的 Key 单独验收。

平台资源 kind=reasoning，unit=1k_tokens。服务清单需声明 schema=platform.service.v1、protocol=responses、models 数组和 metered_sessions=true。运营凭据只供后端调用：

- POST /v1/agent-sessions：request_id、model、max_tokens、max_units、max_minutes；返回 session_id、同来源 base_url 和限额 access_token。
- 运行时使用该会话令牌调用模型。网关必须执行 Token、时间、额度硬上限，不能只信客户端计数。
- POST /v1/agent-sessions/{id}/close：幂等 request_id；返回 status=closed、usage_units、usage_evidence_ref，服务端据此结算。
- 网关创建结果不明、关闭失败或计量缺失时保留预留，标记 reconciliation_required，等待运营核对；不猜测费用或伪造退款。

### 云平台模型：云网关路径（第 03 轮，契约 §5.3）

模型配置 `billing=cloud`（`POST /api/engineering/models/cloud`，记录模型 ID 与当时的云平台地址 `cloud_base_url`；列表来自 `POST /api/cloud/gateway-models` = 云端 `/catalog/models?kind=llm` 中 `gateway=true` 且计价为 `per_1k_tokens`/`free` 的模型）。每次运行：

1. 开始前（`_cloud_ready`）：已登录、云地址与模型记录一致、邮箱未被标为未验证、预算 ≥ `CLOUD_MIN_TOKENS`=80000（Codex 0.146.1 每次请求约 50 KB，网关按请求字节保守预留输入上界）。不满足即拒绝启动。
2. `_model`：若本会话上次的云端会话处于 `cloud_close_pending`/`cloud_close_failed`，先尝试关闭；然后 `POST {cloud}/api/v1/gateway/sessions`（`request_id`=`nx-desktop-run-…`、`model`、`max_tokens`、`max_minutes`）。运行时得到的 `base_url` 由**本机配置的云地址**拼出（`…/gateway/sessions/{id}/v1`，会话 ID 严格校验），不用服务端返回的地址，令牌只发往用户选择的云平台；服务端地址另存为 `server_base_url` 仅供核对。会话令牌只放进运行时环境，不写入存储、快照、事件或日志（测试逐文件检查）。
3. 运行时（Codex app-server）以 Responses 流式 + 函数工具调用 `{base_url}/responses`；网关白名单对其请求的兼容性见 `cloud/README.md` 与 `cloud/tests/test_codex_compat.py`。
4. `_run` 的 `finally`：无论完成、停止、超时、Token 观察限额、运行时异常，都 `POST …/close`（幂等 `request_id`=`close-` + 开会话的 request_id；云端仍在排空上一流式调用时对 409 `session_busy` 最多重试 20 s）。`status=closed` → `metering_status=cloud_settled`，否则 `cloud_reconciliation_required`；关闭失败 → `cloud_close_failed`（同时记入 `cloud_runs`，不会被下一次运行覆盖丢失），可用 `POST /api/engineering/cloud/close` 重试。应用重启时 `cloud_open` 的会话改为 `cloud_close_pending`。
5. 云端返回 `overage_calls>0` 时，以云端超额结论为准（`error_details` 以 `usage_exceeds_reservation` 开头，运行时自身的错误附在后面）。

这条路径**不调用** `commerce.reserve/settle/release`，本机账本不变（`tests/test_cloud_engineering.py` 用会抛错的替身守住三个方法并比较账本前后快照）；会话记录只保存云端会话 ID、预留点数与云端 close 返回的计量（`usage_tokens`、`credits_charged`、`usage_evidence_ref`、`overage_*`）。工作流把 `cloud_reconciliation_required` 与本地 `reconciliation_required` 同样视为“费用待核对”。

Token 观察限额对云模型仍然生效（运行时自报用量达到即停止），但计费上限由云端会话硬性执行。停止时若轮次恰好已结束，运行时返回的 “no active turn to interrupt” 不再当作失败。

**长会话与请求体积（审查 Q3-07）。** Codex 在 `store=false` 下每次请求都发送完整会话历史（工具输出每条最多约 6000 Token）。云端会话模型调用的请求体上限单独为 8 MB（`NEUXMIND_SESSION_MAX_BODY_BYTES`，其他接口仍为 1 MB），`input` 最多 4096 项；每个字节仍计入输入上界并从会话预算中预留——请求越长，每次调用需要的剩余预算越多（约等于请求字节数），所以长任务需要相应更高的 Token 预算。超过体积上限时云端返回 413 `payload_too_large`（本次未计费），桌面端提示“会话历史过长，请新建工程任务（新会话）继续”。

**引擎的本地落盘与网络行为（审查 Q3-03 / Q3-04）。** 每个会话的 `runtime-home`（`CODEX_HOME`，目录 0700）在 `config.toml` 中关闭了 `shell_snapshot`（否则 Codex 会把 app-server 的环境——包括模型密钥/会话令牌、MCP 令牌——以 `declare -x` 写进 `shell_snapshots/*.sh`）、`plugins`、`remote_plugin`、`plugin_sharing`、`in_app_updates`、`skill_mcp_dependency_install` 与 `check_for_update_on_startup`（否则 app-server 启动后会从 GitHub 克隆约 25 MB 插件市场，`runtime-home` 约 86 MB）。每次运行结束再删除 `shell_snapshots/`、`.tmp/`、`plugins/` 作为第二道防线。关闭后 `runtime-home` 约 2 MB（Codex 自己的 SQLite 状态，供继续会话使用），引擎只连接配置的模型地址与已配置的 MCP 服务。真实 Codex 回归测试：任务完成后对整个桌面数据目录扫描会话令牌与自有 API Key，零命中（自有 Key 只在 0600 的本机存储中）；app-server 空闲 6 s 后不存在 `.tmp/plugins`、`runtime-home` < 5 MB。

测试：`tests/test_cloud_engineering.py`——协议层（回放录制的 Codex 请求体，始终运行）与真实运行时（`NEUXMIND_TEST_AGENT_BINARY` 指向 Codex 0.146.1 时运行）两组，均对接本机真实 cloud 应用（SQLite、Echo 替身、`simulated:true`）；浏览器验收 `tests/cloud03_browser_fixture.py` + `tests/cloud03_browser.cjs`。

当前不包含真实模型供应商运营网关、支付渠道或货币兑换。自动回归使用本机协议服务；用户授权的真实模型验收单独记录，不混同协议回归。

## 来源与分发

官方源码： https://github.com/openai/codex/tree/rust-v0.146.1

官方平台说明： https://developers.openai.com/blog/codex-as-a-platform

协议参考： https://learn.chatgpt.com/docs/app-server

版本、来源提交、npm 归档完整性和两个二进制摘要固定于 runtime-lock.json。scripts/prepare_agent_runtime.py 获取并验证上游归档；构建脚本必须先验证二进制。产品界面统一使用 NeuxMind 工程助手；开源许可证、版权和 NOTICE 保留于安装包 Resources/licenses，并通过菜单“开源许可…”访问。产品集成部分为本项目新增模块，上游二进制未修改。

## 验证范围

单元/协议测试使用真实 app-server 二进制和本地 Responses SSE 服务：自主工具调用、带证据档案、真实 SSH 协议握手、执行本地命令生成文件、预算预留/结算。浏览器测试覆盖模型配置、SSH 指纹、调查会话、档案和证据、工程任务产物与导航固定。以上证明接入和协议链路，尚不证明真实大模型的调查覆盖、代码质量或具体机器人驱动可用性。

## 0.4.0 工程扩展

新增“工程扩展”页面；工程 Skills 与机器人端侧技能分开存储。Skill 包包含 SKILL.md 和最多 31 个辅助文本文件，总计不超过 500 KB。使用上游原生解析器验证元数据，不在导入时执行脚本；拒绝绝对路径、隐藏目录、路径跳转与二进制内容。名称限小写英文、数字和连字符。发布新版本保留旧版本、摘要和会话绑定，任务只加载明确选择的版本。导入/导出 JSON 格式为 schema=neuxmind.engineering-skill.v1、version、files（相对路径到文本内容）。

MCP 仅支持 Streamable HTTP 与可选 Bearer Token，非回环地址要求 HTTPS。保存连接、原生握手、选择工具、启用、任务选择分别处理。连接检查无需模型 API，不执行工具。实际任务启用工具允许列表与逐次审批，并记录 mcpToolCall 结果。资源读取是服务独立能力，不受工具名允许列表约束，UI 明示须使用权限适当的服务。调用前校验工具定义摘要，发现变化即中止，要求重新检查与新建任务。

MCP 凭据只通过运行时环境注入，不进入配置、模型上下文、项目快照或会话导出。运行时每次仅加载所选 Skills/MCP；自动发现的其他 Skills 被禁用，未复用本机已有用户配置。工程 Skill 目录只读，产物仍写入专属 workspace。停用 Skill/MCP 或收回正在使用的工具权限会请求中断相关会话；已经发生的远端操作无法自动撤销。旧会话续接仍检查启用与权限状态。普通 MCP 表单和 OAuth 请求暂时拒绝并记录原因，不自动接受。

本轮基于固定 0.146.1 schema 与实际 app-server 行为接入。官方参考：[MCP](https://learn.chatgpt.com/docs/extend/mcp?surface=cli)、[Skills](https://learn.chatgpt.com/docs/build-skills)、[App Server](https://learn.chatgpt.com/docs/app-server)。验证使用本机 MCP/模型协议替身，无实际供应商调用和机器人动作。

## 0.5.0 多角色工程协作

入口：Agent Studio → 协作流程。默认四阶段为本体分析、适配器开发、Harness 验证和交付审查；用户可调整为 1–8 个阶段，配置角色、任务、模型、Skills/MCP、必须交付的文件、时间和 Token 限额。定义保存后不可变，运行保留完整定义；模型凭据仍留在模型配置中，不进入定义导出。

每阶段创建独立会话和 workspace。系统写入 PROJECT.json、WORKFLOW.json 和 UPSTREAM.json，之前已验收的文件复制到 UPSTREAM/stage-N/，每次复制前校验原始摘要。Agent 生成约定产物和 HANDOFF.json：

```json
{
  "schema": "neuxmind.stage-result.v1",
  "outcome": "ready_for_review",
  "summary": "完成内容、检查结果和未验证事项",
  "artifacts": ["src/adapter.py", "harness/report.md"],
  "checks": [
    {"name": "接口测试", "status": "passed", "command_id": "本会话原生命令调用 ID", "detail": "测试命令及覆盖范围"}
  ]
}
```

outcome 也可为 blocked/failed；checks 的状态允许 passed、failed、not_run、manual。passed 必须引用当前会话真实 commandExecution 的成功退出记录；要求命令验证的阶段必须至少有一项这样的检查。真实成功命令只能证明命令执行过，不能证明测试充分或机器人可上岗；交付内容仍须人工检查。缺少文件、伪造命令引用或报告失败都会阻止验收和下阶段启动。

阶段完成后，系统冻结交付文件及普通工程产物，保存 SHA-256 摘要；自动收集排除隐藏文件、依赖及 Python 测试缓存。单文件最多 10 MB、阶段最多 200 文件/20 MB，大型资产应保存引用。路径跳转和符号链接拒绝。后续修改原工程文件不会改动交付快照；快照被外部修改会导致预览、验收或下游交接失败。快照不是对本机管理员的写保护。

用户查看产物、命令和未验证项后，可以通过或退回。通过即启动下一阶段，最后一阶段通过则完成工程流程；退回或执行失败需补充要求并手动重试，不自动重新计费。每阶段最多三次尝试，重试开启新会话，保留历史会话和已验收上游。暂停在验收阶段可直接恢复；执行中停止、应用退出或重启后保留记录，由用户决定重试。工作流会话不能从普通会话入口续接，以免绕过预算和验收状态。

总 Token 分配上限是保守的启动控制：每次尝试先计入整个阶段限额，启动失败也保留该次分配，不将未用部分自动归还。它与真实费用不同；实际报告用量单独累计，平台费用仍按网关证据结算。自有 API 的观察限额可能被单次请求超过；平台硬上限由网关执行。收到计量待核对状态会阻止阶段验收。定义修改、并行执行、条件分支、自动修复循环和工程到实机自动发布不在本次实现范围。


## 0.7.0：自适应本体调查

输入是 SSH 地址、认证信息和用户选择的工程模型；输出是可续接会话、按本体版本化的档案、原始证据、调查覆盖范围、未知项及本地分析产物。

调查复用同一原生 app-server 的模型会话和工程工具，不另写一个只会执行固定流程的聊天代理。device_overview 将九项基础探针合并为一次模型工具调用；每项仍单独保存证据。device_probe 定向复查；device_evidence 分页读取被摘要的完整结果；device_config 分页读取授权目录内文本及源码。device_exec 允许模型针对发现提出 SSH 命令，device_request_scope 允许申请新的厂商工程目录，两者均经产品待审批队列执行，拒绝、取消、过期审批不会执行该请求。

DEVICE_CONTEXT.json 是产品写入的本地资料，排除本体控制令牌。旧档案与本会话证据保留。新会话沿原生 thread 继续；0.6.x 旧调查线程因动态工具集合不可变，会在首次续接时创建新线程并从已存证据恢复上下文，previous_thread_ids 保留原线程引用。工具契约版本为 3。

覆盖数由后端按真实探针证据计算，区分未调查、已读取、读取有限制。它不是机器人能力分数；一个已结束的模型回合不等于设备被完全认识。无证据类别始终列为待确认，报告不能授予部署或动作资格。SSH 连接关闭不保证已发出的任意远端进程终止，现场操作仍应按实际控制状态核验。

调查不限 Token 和运行时间（issue #5）：“让 Agent 调查本体”表单不再填写 Token 限额和最长运行时间，也不再显示限额说明；会话的 `max_tokens`、`max_minutes` 为空，运行不会因用量或时间被停止，由用户在会话中停止。接口调用方（测试、脚本）仍可传入观察限额（1000–1000000 Tokens、1–120 分钟），达到后照旧停止；本地协议测试使用较低限额。观察限额包含运行时报告的输入/输出与缓存用量，不等于费用金额。按会话预留点数的网关模型（云平台 `cloud`、平台付费 `platform`，界面已不提供）没有预算无法开启会话，未传限额时仍按 200000 Tokens、15 分钟。新建工程任务、本体适配和协作流程的限额不变；硬件修复自 issue #10 起同样不限，见 [HARDWARE_INIT.md](HARDWARE_INIT.md#修复会话)。规则在 `brainos/engineering.py` 的 `discovery_limits`、`run_deadline`、`over_token_limit`，测试为 `tests/test_investigation_limits.py`。

Mac 包增加同一已固定上游归档中的 ripgrep 15.2.0（e89fff89ac），摘要写入 runtime-lock.json，独立保留 MIT 与 PCRE2 许可。命令工具获得固定的最小 PATH，包含随包搜索工具和系统命令，不依赖用户安装开发工具，不继承 API/SSH 密钥。回环模型和 MCP 地址绕过系统代理，外部模型保留正常代理路径。

“Codex 等效”在本功能中按原生运行时、真实模型工具链、SSH 自适应调查、连续上下文和可验证产物验收；不据此声称所有 Codex Desktop 云服务、浏览器能力和任意机器人实机效果已等效。

## 第 04 轮：本体适配工作流（契约 §6.2）

实现：`brainos/adaptation.py` + `brainos/workflows.py`（模板阶段与产品执行阶段）；入口 `POST /api/engineering/adaptation/start`（`robot_id`、`inventory_id`＝必须是最新档案、`model_id`、`max_tokens`、`max_minutes`、`data_authorized`）。定义带 `template=robot_adaptation` 与固定的 `inventory_id`；同一本体同时只允许一个进行中的适配流程。用户自建流程不能声明产品执行阶段。

| 阶段 | 执行者 | 产物 | 产品侧检查 |
| --- | --- | --- | --- |
| 1 能力映射 | 工程助手（会话） | `mapping.json`（`neuxmind.capability-mapping.v1`）、`mapping.md` | 注册表每项能力恰好一行；`implementation` ∈ ros2_topic / ros2_action / vendor_sdk / serial / other / unsupported / needs_confirmation；`evidence_ids` 必须属于该档案；`params` 只能是该能力标准里的参数且逐项按 spec 校验；**无证据的行、或可实现但缺少必填参数（限值不猜测）的行改为 needs_confirmation 并记 `downgraded`**；规范化映射存入 `stage.adaptation.mapping` |
| 2 生成适配器 | 运行时脚手架 + 工程助手 | `adapter/README.md`、`adapter/IMPLEMENTATION.md`（以及脚手架生成的 `adapter/<模块>/adapter.py`、`adapter.json`、`pyproject.toml`、`tests/test_adapter.py`） | 会话开始前（工作流/引擎锁之外）写 `neuxmind.adapter_scaffold.v1` 并运行真实 `neuxmind-runtime scaffold --spec FILE --out DIR`（运行时 09c1297），能力＝映射为可实现的项 + 必备项，`family` 不在 spec `FAMILIES` 时用 `custom`，实现提示按 `scaffold.HINT_KINDS` 转换（`ros2[:/名称]`、`sdk`、`serial[:/dev/…]`、`http[:url]`、其余 `todo`），带首个 `evidence_id`；exit 0 时从输出 JSON 取入口 `<模块>.adapter:<类>` 与 `implemented/todo/mandatory_todo`，exit 2（如缺必填参数）阶段停下并显示运行时的原因；要求真实成功命令；校验快照中有 `adapter/<模块>/adapter.py`、`adapter.json`（`adapter.json` 是脚手架计划，真正声明的能力以 `adapter.py` 的 `IMPLEMENTED` 与阶段 3 报告为准） |
| 3 一致性测试 | 产品（不调用模型，0 Token） | `conformance/{static,dry}.report.json`、`conformance/summary.json` | 从已验收快照（逐文件校验摘要）复制适配器包，依次运行 `neuxmind-runtime conformance --adapter <模块>.adapter:<类> --level static|dry --out FILE`；退出码 0 通过 / 1 未通过（有报告，进入验收）/ 2 被拒绝或适配器无法加载（无报告，如必备能力未实现，阶段停下并显示原因）；报告结论 `<level>_ok` 必须与退出码一致。后端：`PYTHONPATH`＝包根目录 + 运行时的 rclpy 测试替身 `runtime/tests/ros2_double`（遮蔽已安装的 rclpy，ROS 2 模板连到替身里的假差速机器人，清单因 `use_sim_time` 为 `simulated:true`、`evidence_kind:"simulation"`）+ `NEUXMIND_CONFORMANCE_PYTHONPATH`；环境 `NEUXMIND_ADAPTER_BACKEND=double` 给工程助手写的 SDK/串口代码。**从不运行 motion**（`LEVELS=('static','dry')`）。摘要写入 `conformance_reports` 集合（按本体），验收/退回时记 `review` |
| 4 适配报告 | 产品 | `ADAPTATION_REPORT.md`、`adaptation.report.json`（`neuxmind.adaptation-report.v1`） | 可用＝可实现且 static、dry 均通过；未实现＝不支持 / 未声明 / 测试失败；需现场验证＝需确认、dry 未覆盖、全部运动能力；风险含失败项、降级项、替身限制、motion 未运行、AI 代码需审查、档案未知项 |

产品执行阶段与工程会话阶段共用尝试次数（≤3）、交付快照（SHA-256）、验收门、停止与重试；交接报告带 `product_stage: true`，检查项带 `product: true`（界面显示“产品执行：通过/失败”）。

**运行时工具调用。** `run_tool` 以独立子进程运行 `python -m neuxmind_runtime`（`PYTHONPATH`＝仓库 `runtime/`、`spec/`；测试替身用 `adaptation.RUNTIME_TOOL` 或 `NEUXMIND_RUNTIME_TOOL`）：最小环境（只有 PATH、LANG、临时 HOME、PYTHONPATH，不含模型密钥、SSH 凭据、云令牌）、独立进程组、RLIMIT_AS 2 GiB / CPU 240 s / 256 个文件描述符、墙钟时限（脚手架 60 s、每级一致性 180 s），超时或停止时 SIGKILL 整个进程组。生成的适配器代码从不导入桌面进程。**未做网络隔离**：AI 生成的代码在一致性测试中可以访问网络，写入报告风险项。

**报告解析（第 04 轮第二版，与运行时 09c1297 对齐）。** `parse_report` 只接受运行时实际写出的 `conformance.report.v1`：`schema`、`level` 与请求一致、`<level>_ok` 为布尔、`levels.{static,dry,motion}` 齐全、`capabilities[]` 每项有 `levels.<level>.status ∈ passed|failed|skipped`；`field_acceptance` 不是 `false`（含缺失）或 `evidence_kind` 不是 `conformance|simulation`（如 `device_run`）时拒绝。`cases[]` 按 `capability`+`level` 归到能力行作为证据（截断）。不再做旧版的“列表/映射两种布局”猜测。

**摘要字段（`neuxmind.conformance-summary.v1`）。** 字段名与报告一致：`levels.<级别>.{requested, ran, ok, passed, failed, skipped, blocked, blocked_reasons}`（static 取 static 运行，dry/motion 取 dry 运行）；原样带 `conformance_id`（另有 `conformance_ids.{static,dry}`）、`runtime_version`、`spec_version`、`simulated`、`evidence_kind`、`field_acceptance:false`、`disclaimer`、`hardware_authorized`、`prelatched`、`aborted`、`final_latched`、`warmup_s`，报告带 `manifest_digest` 时一并保存与显示；`exit_codes`；每项能力 `declared`、`levels.<级别>.{status, reason, skip_kind}`、`skip_kind`（`not_applicable` 无可测内容 / `blocked` 无法测试）、`evidence`（用例）。`verdict.{static,dry,motion}` 是界面用的一词结论（passed / failed / blocked / not_run，motion 恒为 not_run）。第一版的字符串 `levels` 记录在界面上仍可读。

**与运行时的契约状态。** 桌面端默认调用真实 `python -m neuxmind_runtime scaffold|conformance`（`PYTHONPATH`＝仓库 `runtime/`、`spec/`）。`tests/runtime_double.py` 只在运行时无法运行时使用（`NEUXMIND_TEST_RUNTIME_DOUBLE=1` 强制），其 CLI、退出码与报告字段与真实实现一致，并由同一个严格解析器检查。阶段 3 使用 `runtime/tests/ros2_double` 是有意的：契约 §6.2 要求在替身或仿真上跑 static+dry；运行时 README 说明“通过替身上的一致性测试不说明任何真实 ROS 2 机器人的行为”，摘要与报告都带此限定。替身目录不存在时（如只安装了运行时包）ROS 2 适配器会以 exit 2“需要 ROS 2”失败，可用 `NEUXMIND_CONFORMANCE_ROS2_DOUBLE` 指向替身目录。

**第 04 轮审查修复（Q4-13、Q4-14、D4、aborted）。**
- 阶段 2 验收门对 `adapter/`（不含 `tests/` 与 `__pycache__`）做静态篡改检查 `tamper_findings`：禁止引用运行时内部模块（`conformance`、`safety`、`core`、`gateway`、`runner` 等）、整体导入 `neuxmind_runtime`、包外相对导入、`importlib`/`__import__`/`sys.modules`/帧与 gc 自省/`builtins`、`exec`/`eval`/`compile`，禁止 `.so/.pyd/.pyc/.pth` 与遮蔽 `neuxmind_runtime`/`neuxmind_spec`/`rclpy`/`sitecustomize` 的文件；命中即阻塞阶段。这是静态筛查而不是沙箱，报告与界面写明"报告由适配器所在进程产生，可被适配器代码影响"。阶段 3 只复制源文件，不复制字节码缓存。
- 阶段 3 子进程断网：Linux 用 `unshare -n`（非 root 为 `unshare -r -n`），macOS 用 `sandbox-exec` 拒绝网络；启动时探测一次，不可用时摘要 `network_isolated:false` 并写入风险；`NEUXMIND_ADAPT_NETWORK=allow` 仅供诊断。仍以桌面用户身份运行、文件系统未隔离（如实写在注释与报告中）。
- 每级运行抽成 `conformance_level`：报告 `<level>_ok` 与退出码不一致时阶段停下（有单元测试，变异确认）。
- 运行时安全规则重写后的新结论：报告 `aborted`（字符串）时，未通过的级别 `verdict='aborted'`（界面"测试中止"，红色提示中止原因与"结束时急停仍锁存"），`prelatched` 时提示无法测试（blocked）；`aborted` 非字符串或"中止却 ok=true"的报告被拒绝；阶段 4 把中止、预先锁存、未断网写入风险。

测试：`tests/test_adaptation.py` 20 项（映射校验；用真实运行时在 sim_quadruped 上生成的报告做解析与拒绝 `field_acceptance`/`device_run`/缺字段；真实脚手架 + rclpy 替身上的 static/dry、缺限值 exit 2、必备能力未实现 exit 2；替身 CLI 与严格解析器一致；子进程环境/超时/停止；真实 Codex 0.146.1 + 本地 Responses 替身 + **真实运行时**跑通四阶段、Agent 改坏 `system.health` 后 dry exit 1 进入风险、一致性阶段停止有界（适配器导入挂起）并可无模型重试）；浏览器 `tests/adaptation_browser_fixture.py` + `tests/adaptation_browser.cjs`。

## 第 04 轮：停止的产品侧上界（G-2）

第 03 轮遗留：会话循环只在事件之间检查停止，阻塞在同步 RPC（`thread/start`、`turn/start`、`turn/interrupt`，每个最长 25 s）或工具调用里时看不到停止，无响应的运行时可以无限期拖住停止。现在：

1. `AgentProcess.request(..., cancel=Event)` 以 0.1 s 为步长等待，停止事件置位即抛出 `StopRequested`；会话的停止事件作为默认取消事件（含构造期的 `initialize`/`skills/list`）。`turn/interrupt` 是停止本身发出的，用 `cancel=False`。
2. `turn/interrupt` 在 5 s 内无答复（且不是“no active turn”）→ `_force_stop`：关闭运行时进程组（SIGTERM + SIGCONT，3 s 后 SIGKILL）与 SSH 连接，会话记 `stop_forced`。
3. `stop()` 启动一次看门狗（重复停止不再重复写状态）：`STOP_DEADLINE_SECONDS=10` 秒后运行线程仍在 → 强制终止运行时；再过 3 s 线程仍未退出 → 释放并发名额、会话标记 `interrupted` + `stop_forced`，未结算计量按 `reconciliation_required` / `cloud_close_pending` 处理；线程若稍后结束，其 `finally` 保持 `interrupted`。
4. 停止后出现的运行时异常（取消、被强制关闭的管道）按停止处理，不再显示为“失败”。会话记录 `stop_requested_at`、`stop_latency_ms`。最终状态写入与释放在同一临界区，避免并发 `stop()` 写回 `cancelling`。

测试：`tests/test_stop_bound.py`（真实 Codex 0.146.1；用 SIGSTOP 冻结真实运行时进程制造“无响应”）：`thread/start` 被冻结时停止立即生效且不触发强制终止；回合中运行时无响应时 10 s 内强制终止；运行线程卡在不看停止的调用中时看门狗释放并标记；重复停止只有一个看门狗。变异（去掉 RPC 取消、去掉看门狗）各使一项测试失败。

## 跳板机与真机实时状态

**经跳板机接入。** 机器人在内网、要先登录一台或几台中转机器才能到达时，连接表单的“连接方式”选“经跳板机”。跳板机可以有多级（issue #15；最多 5 级，`ssh_route.MAX_JUMPS`），相当于 `ssh -J 第1级,第2级,第3级 目标机`：本机登录第 1 级，第 1 级转发到第 2 级，依次到最后一级，由最后一级连到目标机。表单里按连接的先后一级一级填写，“再加一级跳板机”增加一级，“删除这一级”去掉一级；每一级有自己的地址、端口、用户名和认证方式（密码、私钥、本机 SSH Agent）。只有一级时和以前一样，不编号。

**粘贴 SSH 命令。** 表单最上面可以直接粘贴平时在终端里用的命令，例如 `ssh -J ops@203.0.113.10:2222 robot@192.168.1.100`，目标机的地址、端口、用户名和跳板机会自动填好，认证方式设为“本机 SSH Agent”，可以再改。解析在页面里完成（`web/ssh_command.js`），命令不会被执行，填好的值仍由后端校验。能识别 `-p`、`-l`、`-J`、`-o Port/User/HostName/ProxyJump`、`ssh://` 地址和带方括号的 IPv6；`-J` 和 `ProxyJump` 可以是逗号分隔的多级（`-J a,b,c`，第一个是第 1 级）；`ProxyCommand`、超过 5 级跳板机和不认识的选项会说明原因并拒绝；命令里的密钥文件（`-i`）、`~/.ssh/config` 里的别名和末尾的远程命令不会被采用，页面会提示。

**本机 SSH 密钥（2026-12-03，接入真机时发现）。** 认证方式里原来叫“本机 SSH Agent”的一项只用 Agent 里的密钥：终端里 `ssh 用户@地址` 用 `~/.ssh/id_ed25519` 免密登录、Agent 里却没有密钥时，粘贴这条命令后会被拒绝。现在这一项叫“本机 SSH 密钥”，登录时先后试 `~/.ssh` 里的默认密钥文件（`id_ed25519`、`id_ecdsa`、`id_rsa`，带口令的跳过，不会询问口令）和 Agent 里的密钥，和终端的做法一致。仍然不读取 `~/.ssh/config`，也不读取命令里 `-i` 指定的文件；选“密码”或“私钥”时不碰这些文件。代码在 `brainos/device_access.py` 的 `default_key_files`，测试在 `tests/test_ssh_prompt_login.py`。

**选私钥文件（2026-12-03，issue #101）。** 认证方式选“私钥”时，私钥输入框下面有「选择密钥文件」：选本机的私钥文件（例如 `~/.ssh/id_ed25519`），内容填进输入框，之后和粘贴的私钥一样保存和使用；设备、每一级跳板机和「配置连接」表单的私钥框都有。文件在页面里读取，提交表单前不发送。选错成公钥（`.pub`）、PuTTY 的 `.ppk`、空文件、不像私钥的文件或大于 64 KB 的文件时说明原因，不改输入框。代码在 `web/ssh_key_file.js`；测试是 `node tests/ssh_key_file_logic.cjs`（19 项）和浏览器脚本 `tests/ssh_key_file_browser.cjs`（夹具 `tests/ssh_key_file_browser_fixture.py`，Chromium 和 WebKit 都通过）。

**密码登录的两种问法（issue #39）。** 认证方式选“密码”时，先按 SSH 的 `password` 方法把密码交给主机；主机拒绝后，再在同一条连接上等主机自己来问密码（`keyboard-interactive`，PAM 的问法，终端里的提示是 `(用户@主机) Password:`），用同一个密码回答一次。`ssh` 命令是先答后一种的，有的主机两种都列出来却只认后一种，所以同一个密码在终端能登录、在这里曾被报“SSH 认证失败”。只回答不回显的提问；主机问的是会显示在屏幕上的内容（例如一次性验证码）时不填密码，登录按失败处理。每种问法每次连接各试一次，跳板机和目标机相同（`device_access._asked_for_password`，`tests/test_ssh_prompt_login.py`）。登录被拒时，提示会说明这次用的是哪种认证方式（`ConnectError.REFUSED`）：密码、私钥，还是“本机 SSH Agent”。粘贴 SSH 命令会把认证方式设为“本机 SSH Agent”，这时不发送密码；设备只认密码的话，提示会直接说没有用密码、请改为“密码”。

**嵌套写法与跳板机上的名称。** 也可以粘贴 `ssh ops@203.0.113.10 'ssh dog'` 这种先登录跳板机、再在跳板机上执行 ssh 的命令。它的含义和 ssh 本身一致：第一台主机是跳板机，里面那个名称（`dog`）由**跳板机上的** SSH 配置解析，本机并不认识它。表单里对应“目标机名称按跳板机上的 SSH 配置解析”这个选项，勾选后目标机的用户名和端口可以留空。

多级的嵌套写法同样识别（issue #15），每个名称都交给 ssh 自己会去解析它的那台主机：

| 粘贴的命令 | 路线 | 名称由谁解析 |
| --- | --- | --- |
| `ssh 甲 'ssh 乙 ssh 丙'`（引号可以再嵌套） | 甲 → 乙 → 丙 | 乙由甲解析，丙由乙解析 |
| `ssh -J 甲 乙 'ssh 丙'` | 甲 → 乙 → 丙 | 甲、乙是本机填写的地址，丙由乙解析 |
| `ssh 甲 'ssh -J 乙 丙'` | 甲 → 乙 → 丙 | 乙、丙都由甲解析（那条 ssh 是在甲上执行的） |

表单里第 2 级及以后的每一级都有“这一级填的是名称”的选项，手工勾选时由它前面那一级解析；粘贴命令得到的“由第几级解析”会原样带进表单，并写在选项的文字里。

- 解析方式：确认负责解析的那一级跳板机的指纹并登录后，在它上面执行一条固定的只读命令 `ssh -G -- <名称>`。它只打印 ssh 的生效配置，不发起连接；从输出里读出真实的地址、用户名和端口。整个过程有总时限，跳板机不回应执行请求、迟迟不给输出都算在内；输出要读到结束，超过长度上限的输出不采用。读出的地址、用户名和端口和手工填写的一样要通过校验。和任何一次 `ssh <名称>` 一样，跳板机的 SSH 配置里如果写了 `Match exec`，其中的条件命令会在跳板机上被执行。名称先按主机名的规则校验，不能带入其他命令文本。表单里填了用户名或端口时，以填写的为准。
- 解析结果（`名称 → 用户@地址:端口`）在确认那台机器指纹的那一步显示（目标机，或按名称给出的某一级跳板机），并和指纹一起保存；之后的连接直接用解析出的地址，不再去跳板机查询。请核对这一行：跳板机的登录脚本在 ssh 输出之前打印的内容不影响结果，但如果在它之后还打印了形如 `hostname …`、`user …`、`port …` 的行，会以后打印的为准。
- 这是唯一会在跳板机上执行的命令，每个要解析的名称执行一次。没有按名称给出的主机时（包括 `ssh -J` 的写法），任何一级跳板机上都不执行命令。
- 名称在那台跳板机的 SSH 配置里还配了 `ProxyJump` 时（issue #15；以前会被拒绝），其中的跳板机按顺序加进路线，排在这个名称前面，同样由那台跳板机解析地址。它们不是用户填的，所以各自多出一步：页面写明“这台跳板机不是你填写的”、它的地址是第几级跳板机上的 SSH 配置给出的，显示 `名称 → 用户@地址:端口` 和指纹，并在这一步选择它的登录方式。登录方式不预选：地址是另一台机器给的，用户没有选之前，本机 SSH Agent 里的密钥和任何密码都不会发给它（返回里的 `expanded.by` 是给出地址的那一级）。和 ssh 一样，列表里只有第一台会再跟随它自己的 `ProxyJump`；命令行里用 `-J`（或 `ProxyJump=none`）指定过路线的名称不看配置里的 `ProxyJump`。加进来以后超过 5 级就拒绝，配置里互相指来指去的也在这个上限停下。`ProxyJump` 的每一项和手工填写的一样要通过校验。
- 配了 `ProxyCommand` 的名称仍然拒绝并说明原因（不执行跳板机配置里的任意命令）；跳板机上的 ssh 给不出结果时也拒绝。
- 和嵌套命令在终端里的行为有一点不同：每一跳的登录都在本机完成（本机的 SSH 密钥、粘贴的私钥或密码），不使用跳板机上保存的密钥，每台机器的指纹也由你在本机确认，而不是看跳板机的 known_hosts。因此内层 ssh 的 `-i`（跳板机上的密钥文件）、`-F`（解析时只用跳板机默认的 SSH 配置）和 `-A` 不会被采用，页面会逐条说明。

**每一级确认一次指纹（issue #15；以前固定两步）。** N 级跳板机要确认 N + 1 个指纹，一步一个，由人逐个核对，仍然遵守“先确认指纹，再发送认证信息”。实现在 `brainos/ssh_route.py`（`Engineering.scan` 调用 `ssh_route.scan`），逐级登录在 `device_access.Route`：

1. `POST /api/engineering/ssh/scan`（带 `jumps`：按顺序的跳板机列表，每项 `host`、`port`、`username`）只读取第 1 级的主机密钥，返回 `stage: "jump"`、`level: 1`、`total`（共几级）和 `route`（后端核对过的整条路线）。此时不向任何一台机器发送凭据，也不接触第 1 级以后的任何机器。
2. 用户确认第 k 级的指纹后再次调用 `scan`：带上一步的 `jump_check_id`、`trust_jump_fingerprint`，`jumps` 里前 k 级各带自己的登录信息（`auth`、`password`、`private_key`、`passphrase`）。后端逐级登录到第 k 级（每一级都按已确认的指纹校验），通过它读取下一台机器的主机密钥：还有下一级跳板机时返回 `stage: "jump"`、`level: k + 1`；k 是最后一级时返回目标机的指纹和已确认的 `jumps`（每级带 `auth` 和 `fingerprint`）。后面各级的登录信息即使随请求提前带来，也要等到它自己的指纹确认后才发出。
3. 用户确认目标机指纹后调用 `connect`（`jumps` 里每一级带登录信息）：实际逐级登录一次，成功后保存。

每一步的请求必须描述上一步返回的那条路线（`route`：名称解析成了什么、按 `ProxyJump` 加了哪几级，都以它为准；多出的几级在返回里用 `expanded: {at, count}` 标出）。路线和确认时不一样（换了某一级、少了或多了一级，或者换了目标机）就拒绝，并提示重新读取指纹。一级跳板机时也是这样：0.19.0 里第一步之后还可以换目标机再走第二步，现在要从第一步重新开始（页面本来就不会这样发请求）。停在某一级跳板机的检查记录不能用来 `connect`。

连接记录（`device_connections`）里的 `jumps` 是有序列表，每一级保存 `host`、`port`、`username`、`auth`、`fingerprint`，按名称找到的还有 `alias`；直连的记录没有这个字段。登录信息保存在同一条连接的凭据记录里，也是一个 `jumps` 列表，顺序相同，每级只有 `password`、`private_key`、`passphrase`，而且只保存这一级的认证方式用得到的那几项（新接入和修改连接一样：选了“本机 SSH Agent”的那一级什么都不存，表单里残留的输入也不存）。之后每次连接（状态页、硬件扫描、调查、修复、修改连接时的登录测试）都由 `SSHDevice` 按这个列表逐级登录，每一级按保存的指纹校验，任何一级不一致即拒绝。命令只在目标机上执行，跳板机只转发。

0.19.0 及以前保存的连接只有一级，放在 `jump` 字段里，登录信息是凭据记录里的 `jump_password` 等字段。打开工作空间时（`Platform` 初始化，`ssh_route.migrate`）把它们改写成一级的列表，地址、登录方式、指纹和已保存的登录信息原样保留；已经是新形式的记录不动，重复执行没有变化。读连接的代码（`device_access.jumps_of`、`jump_secrets`）也认得旧形式，没来得及迁移的记录照样能连。接口同样接受旧的单级写法（请求里的 `jump` 加 `jump_auth`、`jump_password`、`jump_private_key`、`jump_passphrase`），等价于只有一级的 `jumps`。

读取指纹和连接失败时都会说明是哪一级、什么原因。`ConnectError.hop` 为 `jump` 或 `device`；跳板机的 `level` 是它的级数（从本机数起，第 1 级是 1），目标机为空；`reason` 为 `unreachable`（连不上）、`timeout`（应答太慢）、`no_ssh`（地址能连上但不是 SSH 服务）、`auth`、`key`、`fingerprint`，或前一级关闭了 TCP 转发时的 `forbidden`。多于一级时文案写明级数，例如“第 2 级跳板机拒绝登录”“第 1 级跳板机连不上第 2 级跳板机”“第 3 级跳板机连不上目标机”“第 2 级跳板机不允许转发连接”；只有一级时文案和以前一样。某一级失败时，前面已经登录的各级立即关闭。下面“连接各阶段的时限”逐级相加，所以整条路线另有一个总时限 120 秒（`device_access.ROUTE_TIMEOUT`）：前面各级已经用掉这么多时间时，不再尝试下一级，按那一级“应答超时”报出。状态页的 `error` 里同样带 `level`；会话中途断开、分不清是哪一级时，`hop` 为 `connection`。状态页的路线一栏按顺序列出每一级（`甲 → 乙 → 丙`）。不读取本机 SSH 配置文件，不做 Agent 转发，不支持 `ProxyCommand`。每一级的凭据与设备凭据一样只保存在本机用户存储，不进入快照和模型上下文，也都在设备输出的凭据过滤之内。

**真机状态页（issue #8）。** 通过 SSH 接入的机器人（直连或经跳板机）在卡片上有“实时状态”。页面列出全部硬件及其驱动和工作状态、正在运行的软件，**每分钟读取一次**（`device_status.REFRESH_SECONDS = 60`，随每次结果发给页面），显示上次更新时间和距下一次读取的秒数，可以“立即刷新”；对话框关闭后不再做这种读取。机器人此刻连不连得上不靠这个页面：后台心跳每分钟问一次，见下面的“心跳与连接状态”。

`POST /api/engineering/ssh/status`（`project_id`、`robot_id`，可选 `quick`）在设备上执行三条产品固定的只读命令，不经过模型，不接受用户输入的命令文本；跳板机上不执行任何命令。读到的内容只用于显示：不保存扫描记录，不写审计。

| 顺序 | 命令 | 时限 | 内容 |
| --- | --- | --- | --- |
| 1 | `device_status.status_command` | 6 秒 | 主机名、开机时长、负载、内存、根分区、最高温度、关注的服务是否在运行 |
| 2 | `device_software.SOFTWARE_COMMAND` | 15 秒 | systemd 服务、Docker 容器、进程（间隔 1 秒采样两次）。其中 `systemctl` 和 `docker` 各自在设备上以 `timeout 4` 运行：守护进程卡住时不会在机器人上留下越积越多的进程 |
| 3 | `hardware_scan.SCAN_COMMAND` | 40 秒 | 硬件初始化（issue #2）的同一条扫描命令，用同一个解析器 |

`quick: true` 只执行第 1 条：页面打开时先这样读一次，约一秒就显示在线状态和系统数字，随后再做完整读取。

- **硬件**（“硬件”页签）：扫描到的全部设备，每项有类别、接口、驱动（已加载并写出驱动名 / 未加载 / 读不到 / 不需要内核驱动）和工作状态（正常 / 需处理 / 异常 / 未确认），有问题时写出原因（来自扫描的问题列表，如“未加载驱动”“无权读写串口”“CAN 接口未启用”）。可以按“需要处理”“未确认”和类别筛选。不属于单个设备的问题（没有默认路由、根分区将满、内核日志）列在表格下面。“正常”表示系统识别到设备、驱动已加载、链路和权限没有发现问题，不代表通过了功能测试，页面上写明了这一点。厂商自定义接口的 USB 设备没有内核驱动时标为“未确认”，不按故障显示。有需要处理的项目时给出“去硬件初始化处理这些问题”，修复仍然走 #2 的流程。
- **软件**（“软件”页签）：
  - 机器人中间件：按进程识别 ROS 2 节点（命令行带 `--ros-args` / `__node:=`，或程序位于 `/opt/ros/<发行版>/lib/<包>/` 或工作空间的 `install/…/lib/<包>/`）、`ros2 launch`、ros2 守护进程、其他 `ros2` 命令（如 `ros2 bag record`）、ROS 1 的 roscore / rosmaster / roslaunch / 节点（`__name:=`、`devel/lib/<包>/`），以及 Micro XRCE-DDS Agent、micro-ROS Agent、Zenoh、Fast DDS 发现服务、Mosquitto、MAVLink 路由等代理。`ros2 run` 启动的节点只显示节点本身。这是按进程识别的：不执行 `ros2 node list`，不加载设备上的 ROS 环境。
  - 系统服务：正在运行、启动中、停止中、失败和反复重启（`auto-restart`）的全部服务及其说明；关注的服务排在最前面，没有运行也会列出（状态来自第 1 条命令）。设备没有可用的 systemd 时明确显示读不到。关注的服务最多 12 个，服务名只允许字母、数字和 `. _ @ : -`，用 `POST /api/engineering/ssh/services` 修改。
  - Docker 容器：名称、镜像、状态（运行中 / 不健康 / 反复重启 / 已退出 / 异常退出 / 已暂停 / 已创建未启动）。没有安装 Docker、SSH 账号无权访问（不在 docker 组）、Docker 服务没有运行、没有及时应答，各自如实说明，不显示成“没有容器”。
  - 占用资源最高的进程：按两次采样之间的 CPU 占用排前 10 个（按单核计，100% 为占满一个核心），再加内存占用最高的 5 个；不含内核线程和这条命令自己。
  - 每个进程显示状态（运行中 / 已暂停 / 已退出未回收）、CPU、内存、已运行时长和用户。**只显示程序名，不显示命令行**：命令行里常有密码和密钥，它只在解析时用来识别中间件和脚本名，不进入接口返回值。返回的文字（服务名、说明、容器名、镜像、程序名）经过与设备输出相同的凭据过滤；数字从未过滤的输出里读，短密码不会把数字改坏。
- **读取节奏与时限。** 后端为每个连接复用一个 SSH 会话，150 秒没有读取才由定期清理关闭（两次读取之间不重新登录），重新接入机器人时旧连接的会话立即关闭。第 2、3 条命令合计不超过 50 秒（`READ_BUDGET_SECONDS`），保证在下一次读取之前结束。某一部分超时或会话中断时，其余部分照常显示，这一部分保留上一次读到的结果并注明原因和那次的时间（不是当天的结果带日期）；超时后会话关闭，下一分钟用新会话重读。设备返回的内容解析出错时如实说明“没能解析”并记录日志，不归咎于连接，会话保留。同一连接上已有一次读取在进行时，新的请求直接拿到上一次的结果（`refreshing`），页面 5 秒后再读。快读（`quick`）只沿用 5 分钟以内（`CACHE_SECONDS`）的硬件和软件结果，更早的不显示，等完整读取。
- **不与硬件扫描和修复冲突**（`Engineering._status_scan_hold`）。这台机器人正在进行硬件扫描（硬件初始化页的扫描、调研开始时的扫描，即 `HardwareInit.scanning`）时，或者它的修复会话正在进行（含等待批准；修复会改驱动、内核模块和服务，扫描里的探测不去打扰）时，状态页这一轮不执行第 3 条命令，显示上一次的硬件结果并说明原因；基本状态和软件照常读取。状态页自己的扫描不占用 `scanning` 标记，所以不会让手动扫描报“正在扫描”，也不会让调研等待；代价是手动扫描或调研的扫描恰好在状态页扫描的那几秒内开始时，两次只读扫描会同时进行。
- **失败时。** 这一次没读到时说明是哪一跳、什么原因（沿用 `ConnectError`），不显示旧的硬件和软件。页眉的状态不再因为一次读取失败就显示“连不上”：它按心跳显示在线或离线（issue #24）。设备没有报告的项目显示为“—”，不填零。这里的状态只来自操作系统，不包含电量、位姿等机器人层数据（那需要适配器），也不代表机器人可以运动。

界面在 `web/live_status.js`、`web/live_status.css`（`brainos/server.py` 单独的静态表，`web/index.html` 末尾引入）；`web/ssh_jump.js` 只保留连接表单。页面上没有代码和 JSON。

**心跳与连接状态（issue #24，需求 R1-09）。** 每台通过 SSH 接入的机器人有一个连接状态和最近一次心跳的时间，显示在“我的机器人”的卡片上，不需要打开状态页。

| 状态 | 判定 | 卡片上 |
| --- | --- | --- |
| 未接入 | 没有 SSH 连接，接入服务也没有连上过（`status` 为未连接或连接失败） | 灰色；连接失败过的写上一次失败的原因 |
| 接入中 | 应用刚启动，这条连接上一次心跳在 3 分钟以前，第一次检查还没结束 | “正在检查连接” |
| 在线 | 最近一次心跳在 3 分钟以内 | 最近心跳的时间 |
| 离线 | 连续 3 分钟没有收到心跳 | 已离线多久、最近心跳的时间、哪一跳什么原因、“重试” |

- **心跳怎么发。** 后台每 60 秒一轮（`heartbeat.INTERVAL_SECONDS`），对每条已保存的 SSH 连接在设备上执行一条固定命令 `true`（`HEARTBEAT_COMMAND`：不读、不写、不输出），收到退出状态就算一次心跳，从打开通道到收到应答合计不超过 8 秒（`PING_TIMEOUT_SECONDS`）。每条连接保持一个自己的 SSH 会话，不是每分钟登录一次；这个会话和状态页的会话分开，状态页的完整读取再慢也不耽误心跳。会话断了的那一次先重新登录再问，问到了就不算漏。跳板机上不执行任何命令。心跳不读硬件和软件，不保存扫描，不写审计。
- **3 分钟才算离线。** 状态不是在心跳失败时改写的，而是每次被问到时用“最近一次心跳的时间”和当前时间算出来（`heartbeat.link_state`，`OFFLINE_AFTER_SECONDS = 180`）：漏一两次心跳仍然在线；到 3 分钟整变离线，不依赖那一刻有没有检查在跑，卡住的检查也不会让设备一直显示在线；下一次心跳到了就回到在线，不用人操作。应用启动时上一次心跳可能是很久以前的，这时显示“接入中”，第一次检查结束后变成在线或离线；检查迟迟不结束的，最多 3 分钟后按离线算。电脑的时钟被往回拨了很多时，“未来”的心跳不算数（60 秒以内的偏差除外）。
- **刚保存的连接。** 连接只在登录测试通过后才保存（`Engineering.connect`），所以保存的时间就是第一次心跳的时间，保存后不再多登录一次；之后的轮次照常。改过的连接（`updated_at` 变了）同样从这次修改测过的登录重新算起，改之前的会话和记录不沿用。
- **多台设备互不阻塞。** 三条通道各有上限，其余排队：已有会话的检查最多 4 个同时进行（`MAX_BEATS_AT_ONCE`）；登录最多 4 个同时进行（`MAX_LOGINS_AT_ONCE`），其中 2 个（`LOGINS_KEPT_FOR_RECENT`）只留给最近几分钟还有心跳的设备。所以一批连不上的设备卡在登录里（时限见下面“连接各阶段的时限”），既不耽误已经连着的设备每分钟的检查，也不耽误刚掉线的设备重新登录。同一条连接上一次检查没结束时不会再开一次。按主机名连接时，域名解析本身没有时限，这一点和别处的 SSH 登录一样。
- **被拒绝的登录不反复试。** 设备或跳板机拒绝登录（`auth`、`key`、`fingerprint`）以后不再每分钟重试，免得错误的密码把机器人上的账号锁住，或让这台电脑被跳板机封禁。5 分钟后（`REFUSED_RETRY_SECONDS`）自动再试一次，因为刚开机的设备会短暂拒绝登录；第二次还被拒绝就停下，卡片上写明已停止自动重试，直到修改连接、点“重试”或重启应用。跳板机拒绝登录对它后面所有的机器人一起算：同时开始的几次登录算一次，之后只由其中一台再试一次，不会每台各试一遍。网络层面的失败（连不上、超时）一直每分钟重试，这就是断开后的自动重连。
- **状态页读到的也算。** 状态页的一次读取得到了设备的应答，也记为一次心跳（`Heartbeat.heard`），页面不会一边显示刚读到的数字一边写“离线”。读取失败不改变状态。
- **保存什么。** 每条连接一条 `device_heartbeats` 记录（以连接的 id 为 id）：`last_heartbeat_at`、`last_attempt_at`（秒）、`last_error`（`hop`、`reason`、`message`，心跳恢复后清空）和它对应连接的哪一次保存（`revision`）。没有凭据。机器人被删除、换了连接或改了连接时，心跳的会话立即关闭（`StatusSessions.forget` 会通知 `Heartbeat.forget`）；不再属于任何机器人的记录由定时线程在下一秒清掉，不在删除机器人的那段加锁的代码里动存储，所以它没有列进 `robot_remove.ROBOT_RECORDS`。应用关着的时候留下的，启动后第一轮清理。
- **开始和结束。** 心跳在工作空间第一次被页面读取时开始（登录后打开应用），之后不依赖任何页面开着。某一轮出错（例如存储正忙）只记日志，下一轮照常。应用退出时（`Platform.close`）定时线程结束，保持的会话全部关闭，正在结束的检查最多等 1 秒；还卡在登录里的检查留在守护线程上，不拖住退出，它结束时自己关闭会话，不写任何记录。
- **接口。** `POST /api/engineering/ssh/links`（空对象）返回 `{links: {机器人 id: {state, label, last_heartbeat_at, error, retrying, step}}}`，`state` 为 `not_onboarded`、`onboarding`、`online`、`offline`。页面每 10 秒问一次，只就地更新卡片上的那一行。这些状态**不放进** `/api/state`：页面在状态变化时会整页重画（展开的说明会收起，键盘焦点会丢），每分钟一次的心跳不能触发它；`/api/state` 只多一项固定的 `heartbeat`（`interval_seconds`、`offline_after_seconds`）。`POST /api/engineering/ssh/heartbeat`（`project_id`、`robot_id`）立即检查一次并返回 `{robot_id, link, checking}`，最多等 45 秒，超过时 `checking` 为 `true`，结果稍后出现。
- **原有的状态字段不变。** 机器人记录里的 `status`（未连接、已连接、连接失败）照旧保存和使用，它说的是接入服务（控制通道）；已保存的记录不需要迁移。没有 SSH 连接的机器人不发心跳：`status` 为未连接或连接失败的显示“未接入”；只连上了接入服务（`status` 为已连接）的机器人和仿真机器人没有连接状态，卡片保持原样。
- **界面。** `web/heartbeat.js`、`web/heartbeat.css`（`brainos/server.py` 单独的静态表，`web/index.html` 在 `live_status.js` 之后引入），用包装的方式接入卡片（`engineRobotCard`）和状态页页眉（`liveHead`），没有改这两处原来的代码。状态行分三部分（状态、时间、原因和“重试”），只重画变了的那一部分；“重试”进行中按钮不禁用（禁用会丢键盘焦点），重复按下不会重复检查；设备恢复、按钮消失时焦点留在这一行上。状态页页眉在一次读取刚成功时按这次读取显示在线，读取结果超过 3 分钟或比心跳旧时以心跳为准。页面只由本机访问（服务只应答 `127.0.0.1`），“已离线 N 分钟”用的是和心跳时间同一个时钟。
- **还没有做的。** 需求里心跳的来源是设备上的管理层；管理层现在可以经 SSH 通道访问（issue #17，见 [RUNTIME_LINK.md](RUNTIME_LINK.md)），但心跳仍然只说明设备经已保存的 SSH 连接能登录并应答，不说明管理层在运行（管理层的状态显示在卡片的“管理层”一行）。离线时禁止安装、下任务、升级，离线超过 1 小时的提示，机器人状态标“离线前”，都还没有。连不上的设备目前一直每分钟重试，没有随离线时间拉长间隔。

**连接各阶段的时限。** 建立 TCP 连接 10 秒、握手 20 秒、认证 20 秒、打开通道 15 秒（`brainos/device_access.py` 的 `TCP_TIMEOUT` 等常量）。经公网跳板机时每个来回都要 1 秒以上，SSH Agent 里有几把密钥就要试几次；最初每个阶段 8 秒的时限在真实跳板机上会偶发超时，并被误报为“连不上”。

登录时，直接拨号的那一跳（没有跳板机时的设备，或第 1 级跳板机）握手实际要在建立连接的 10 秒内完成：paramiko 把拨号的时限同时用作密钥交换的时限。20 秒的握手时限只对经隧道到达的各跳和读取指纹起作用，所以握手要 10 到 20 秒的直连主机能读到指纹，却登录不上；这个时限本身还没有改。TCP 连得上、但在这 10 秒里没有完成握手的主机，报“应答超时”，不报“连不上”；被拒绝的登录即使拒绝得慢，仍然按拒绝登录报。判断用的是整次登录花的时间，所以这么晚才到的其他失败（例如域名解析拖了很久才失败）也报“应答超时”，这句提示本身也写了地址可能不通。这是 issue #24 在真机上检查心跳时发现的，之前这种情况会报成“连不上”。测试：`tests/test_ssh_silent_hop.py`。

测试：`tests/test_ssh_jump.py`（两端都是本机 SSH 协议替身；密码、私钥和真实 `ssh-agent` 三种登录；慢链路超时）；`tests/test_ssh_jump_alias.py`（跳板机上的名称解析）；命令解析 `node tests/ssh_command_logic.cjs`；浏览器验收 `tests/ssh_jump_browser_fixture.py` + `tests/ssh_jump_browser.cjs`。

状态页（issue #8）：`tests/test_live_status.py` 54 项——软件命令只读、会卡住的工具带时限；解析服务、容器（含无权限、服务未运行、未安装、超时）、ROS 1 / ROS 2 进程、进程的状态与 CPU / 内存，命令行不进入结果、文字经过凭据过滤、设备输出异常时不出错；硬件视图的驱动状态覆盖扫描的每种写法；经协议替身（含跳板机）的完整读取只发出三条固定命令、`quick` 只发一条、不保存扫描也不写审计、另一处正在扫描或修复会话进行中时不扫描硬件（会话结束后恢复，调研会话和别的机器人的会话不影响）、扫描或软件读取超时不影响其余部分、解析出错不归咎于连接、会话中途断开后完整读取只执行一遍、总时限、短密码不改坏数字、连不上时不显示旧数据、快读不显示过旧的结果。浏览器验收 `tests/live_status_browser.cjs`（同一个 fixture，`BRAIN_BROWSER=webkit` 在 WebKit 上跑）：经跳板机打开状态页，先快读再完整读取；17 项硬件全部列出，驱动与工作状态、筛选、键盘操作；软件页签的中间件、服务（关注的排在最前）、容器、进程，页面上没有命令行和代码；几秒内不重复读取、用页面时钟快进一分钟后读取一次并保持页签和滚动位置；立即刷新；读取失败时保留原内容；软件从未读到时不说成“没有 systemd”；修改关注的服务后回到同一页签；1440 / 1024 / 768 / 375 / 320 宽度没有横向溢出；关闭对话框后不再读取。

心跳（issue #24）：`tests/test_heartbeat.py` 和 `tests/test_heartbeat_limits.py` 共 59 项（公共部分在 `tests/heartbeat_support.py`），机器都是本机 SSH 协议替身，时间是测试自己拨的钟，不真的等 3 分钟。验收“断开设备的网络，3 分钟内变离线；恢复后自动回到在线”：替身断网后第 1、2 分钟仍然在线，差 1 毫秒到 3 分钟时在线，满 3 分钟离线（不需要有检查在跑），恢复后下一次心跳回到在线。另有：刚保存的连接不多登录一次；每分钟一条 `true`、会话保持不重新登录；心跳不读硬件和软件、不写审计、不占用状态页的会话；经跳板机时跳板机上不执行命令，跳板机断开时指明是哪一跳；会话断了当次重连；设备不应答按超时算；最近一次心跳的时间重启后还在；记录里没有凭据；被拒绝的登录 5 分钟后只再试一次，开机期间拒绝登录的设备自己恢复，跳板机拒绝登录时不会每台机器人各试一遍，手动“重试”和修改连接后会再试；一台卡住的设备不耽误另一台，登录的并发上限，全部登录都卡住时已连接的设备照常检查、刚掉线的设备照常重新登录，同一条连接不会同时检查两次；定时线程不靠任何页面请求就发心跳，某一轮出错后继续，打开工作空间时开始、关闭时结束，退出不等卡住的登录，退出后才结束的登录不留会话也不写记录；删除机器人、换连接、改连接后会话立即关闭、记录随后清掉，删除机器人的那段代码里不动心跳的记录；状态页读到应答也算心跳，读取失败不改变状态；心跳不改变 `/api/state` 的内容；旧记录的 `status` 字段原样保留。界面逻辑 `node tests/heartbeat_logic.cjs`（77 项检查：四种状态各自的文字、时长和时间的写法、转义、原因里的 `$`、状态页页眉以心跳为准、只有机器人增减时才重画卡片）。浏览器验收 `tests/heartbeat_browser_fixture.py` + `tests/heartbeat_browser.cjs`（替身可以断网和恢复，控制端口拨钟；`BRAIN_BROWSER=webkit` 在 WebKit 上跑）：不打开状态页，卡片上就有在线和最近心跳的时间；一分钟一次心跳、不重新登录、设备上没有状态读取；未接入和上一次失败的原因；断网后 1、2 分钟在线，3 分钟离线并写出已离线多久和原因；这期间卡片没有被重画、展开的说明没有收起、卡片上别的按钮都在；键盘按“重试”后焦点不丢；恢复后自己回到在线；状态页一次读取失败后页眉仍是在线、3 分钟后变离线、恢复后跟着回到在线；关闭状态页后页面不再读取状态而心跳照常；320 / 768 / 1024 / 1440 宽度没有横向溢出。这部分没有在真机上验证过。

真机验证（2026-11-14，issue #8 的完整读取）：经一台公网跳板机连接一台四足机器人的机载电脑（Jetson Orin NX），用产品自己的代码路径（`StatusSessions.read(full=True)`，由脚本调用，没有启动应用）：指纹由产品读取并与本机 `known_hosts` 核对，两跳都用本机 SSH Agent 登录，只执行了上面三条只读命令。首次完整读取约 8 秒（新建两跳会话），复用会话约 4 秒（基本状态 0.5–0.8 秒、软件约 1.9 秒（含 1 秒采样间隔）、硬件扫描约 1.2 秒）。读到 21 项硬件（17 项正常、1 项需处理（CAN 接口未启用）、3 项未确认），55 个系统服务（2 个失败，关注的服务标记正确），Docker 因账号不在 docker 组如实显示“无权访问”，进程 161 个；与人工排查一致。当时机器人上没有 ROS 进程在运行，所以 ROS 节点的识别没有在真机上验证，只在 ROS 2 Humble 官方镜像的容器里（真实启动的节点、launch、守护进程、bag 录制）和替身上验证过；ROS 1 的识别只按替身数据验证。页面本身没有连真机操作过，只在协议替身上验收过。

真机验证（2026-11-12）：经一台公网跳板机连接一台四足机器人的机载电脑，两跳都用本机 SSH Agent 登录，两跳指纹都与本机 `known_hosts` 的记录一致；只执行了上面那条只读状态命令。首次读取（新建两跳会话）约 13 秒，之后复用会话每次约 1 秒，读到的主机名、负载、内存、磁盘、温度、失败的服务和关注的服务状态与人工排查一致。嵌套写法（目标机名称由跳板机的 SSH 配置解析）也按同样的方式验证过：解析出的地址和用户名正确，指纹一致，状态读取正常。页面上的操作流程（粘贴命令、两步确认指纹）没有在真机上走过，只在协议替身上验收过。

**多级跳板机的测试（issue #15）。** 原有的 `tests/test_ssh_jump.py` 仍按旧的单级写法发请求，用来验证一级跳板机没有退化；`tests/test_ssh_jump_alias.py` 里“名称还要下一跳就拒绝”改成了：名称带 `ProxyJump` 时加上那一级，带 `ProxyCommand` 时拒绝。新增的测试里，三级都用本机 SSH 协议替身搭成一条链（本机只能到第 1 级，只有第 3 级能到“机器人”，每级各有主机密钥和每次运行随机生成的登录）：

- `tests/test_ssh_multi_hop.py`：验收用例（直连和经三级跳板机各添加一台并读到状态）；四步依次确认指纹，每一级的登录在它自己的指纹确认之前不发出（提前带来也不发），它后面的机器不被接触；没确认的指纹、换过的路线、停在跳板机的检查都被拒绝；超过上限和写错的列表在联系任何机器之前拒绝并指出是第几级；记录和凭据是有序列表；命令只在机器人上执行，每一级只向下一级转发；会话结束时每一级都关闭；每一级的各种失败（连不上、不是 SSH、登录被拒、指纹变了、私钥无效、不允许转发、超时、整条路线超过总时限）都报出级数，失败后前面各级不留连接；每级只保存认证方式用得到的凭据；设备会话关闭出错时各级照样关闭；状态页、硬件扫描、调研开头的扫描都经整条路线，输出里隐藏每一级的登录；旧记录迁移（迁移后能连、重复迁移无变化、没迁移的记录也能连）。
- `tests/test_ssh_multi_hop_names.py`：目标机由最后一级解析；跳板机由前一级或更前面的某一级解析；填了用户名或端口时以填写的为准；`ProxyJump` 里的跳板机加进路线并逐个确认，返回里标出是哪一级给出的；`ProxyCommand` 拒绝；超过上限和指向自己的 `ProxyJump` 在上限停下；跳板机给出的 `ProxyJump` 内容按手工输入校验；方括号里的数字地址；请求和上一步返回的路线不一致时拒绝。
- `tests/test_ssh_multi_hop_edit.py`：修改连接时每一级留空沿用、只改一级的登录、登录失败报级数且不保存、路线任何变化都要重新确认指纹、换掉中间一级后其余各级沿用已保存的登录、已保存的登录不发给顶替它位置的另一台机器、去掉一级或改回直连时它的登录一并删除、直连改成经三级、状态页跟着新路线。
- `node tests/ssh_command_logic.cjs` 和 `node tests/ssh_edit_logic.cjs` 各加了多级的用例；`tests/ssh_jump_browser.cjs` 加了：手工填三级（增删一级不丢已填内容）并四步确认、硬件扫描和状态页走三级、“配置连接”里三级的预填和逐级重新确认、中间一级密码错时报“第 2 级跳板机拒绝登录”、粘贴 `ssh -J a,b,c`、跟随跳板机配置里的 `ProxyJump`（没选登录方式时不能继续）。`BRAIN_BROWSER=webkit` 在 WebKit 上跑。

多级跳板机的验证范围：只在本机 SSH 协议替身上验证过，没有在真机和真实的多级跳板机上接入过；`ssh -G` 对 `ProxyJump` 的输出格式按 OpenSSH 的写法实现并用替身数据验证，没有对着真实的 OpenSSH 配置跑过。

**验证连接（issue #16，需求 R1-02）。** 通过 SSH 接入的机器人，卡片上“配置连接”前面有“验证 SSH 连接”（按钮名带上 SSH，好和卡片上的“连接检查”分开），可以反复点。每点一次：按保存的连接逐级登录一次（各级跳板机按顺序，最后是目标机，每一级都固定在当初确认的主机指纹上），在目标机上执行一条固定的只读命令，读出系统版本、内核和处理器架构，然后把这次会话关掉。

- 成功时显示系统、架构和耗时（从开始登录到读完的总时间），并逐级列出“已登录”。结果出来后焦点落在结论那一行上，读屏软件连同细节一起读出。
- 失败时写明卡在哪一跳：标题是“卡在第 N 级跳板机”或“卡在目标机”，带那一跳的地址和原因（连不上、应答超时、不是 SSH、拒绝登录、指纹不一致、不允许转发）。路线里它前面的各级标“已登录”，后面的标“没有走到”；后面的机器不会被联系。某一级跳板机登录了、但不肯把连接转发给下一跳时，卡住的算这一级（要改的是它的 SSH 设置），下一跳标“没有走到”。整条路线的登录总时限是 `device_access.ROUTE_TIMEOUT`（120 秒），用完时卡在正要去的那一跳，报应答超时。各级都登录了、但系统信息没有读回来（设备不应答、返回的内容不完整）单独说明，这种情况不提示去改登录信息。被拒绝登录时提醒一句：反复被拒绝可能让账号被锁，这时“配置连接”排在“再验证一次”前面。
- 只读。命令只读 `/etc/os-release` 并调用两次 `uname`（四个 `echo`、一个只打印的 `sed`，没有重定向和管道，sh、dash、busybox、bash、zsh、csh、tcsh、受限 bash 都能执行）；不在设备上写入或留下任何东西，不经 SFTP 取文件，不扫描硬件，也不在本机保存读到的设备信息。每次验证在审计记录里记一条结果（`device.ssh_verified`：是否通过、耗时、卡在哪一跳；不含系统信息和任何凭据）。
- 验证进行中机器人被删除或连接被改：验证用开始时读到的登录信息走完（设备上不写任何东西），结果不再记审计、也不通知心跳；删除不会因为正在验证而被拒绝。
- 每次验证自己登录、自己关闭，不借用心跳为这台机器人保持的那条会话，也不借用状态页的会话：只有重新登录一遍，才说明保存的登录信息现在还能用。三者各用各的连接，互不等待。验证通过算设备的一次应答，卡片上的连接状态随即是“在线”；验证失败不改变连接状态（一次登录失败不等于 3 分钟没有心跳）。
- 设备正在接入时不可点：硬件扫描、调查或修复会话、设备档案读取正在进行，或者心跳对这条连接的第一次检查（应用启动后）还在排队或登录。这时按钮变灰，提示里写明原因，点了不发请求、只说明原因；后端同样拒绝（`verify_while_onboarding`），在联系任何机器之前。后端问的是心跳本身（`Heartbeat.first_check_running`：这条连接在检查中、而这次保存还没检查完过），不看卡片上按时间推算的“接入中”字样；页面在卡片显示“接入中”时把按钮变灰，两者实际上同时出现。只挡一个方向：验证进行中开始的扫描或会话不会被拒绝，两者都只读设备，重叠无害。同一台机器人同时只验证一次（`verify_in_progress`）。别的模块要让自己的工作也算“接入中”（例如向设备安装软件包），往 `platform.connection_verify.holds` 里加一个函数：传入机器人记录，返回原因，没有就返回空字符串。
- 对话框不在屏幕上时（已关掉，或被别的对话框换掉）结果出来：用提示条说结论和原因（别的对话框开着时，等它关了再说，免得被遮住），卡片上的按钮变成“查看验证结果”，点开直接看这一次的结果，不重新登录；看过之后按钮恢复。页面等不到回答（桌面端的网页视图约一分钟后放弃请求）时如实说“验证可能还在后台逐级登录”，不把它说成失败的原因。
- 它不是“连接检查”。“连接检查”问的是机器人上接入服务的地址和令牌（HTTP，`Platform.connect_robot`）；“验证连接”走的是到这台机器的 SSH 路线。两个按钮在同一张卡片上时，按钮的提示和对话框里的说明都写明区别。

接口：`POST /api/engineering/ssh/verify`（`project_id`、`robot_id`）→ `ok`、`duration_ms`、`checked_at`、`system`（`os`、`kernel`、`arch`；没读到时为 null）、`route`（每一跳的 `kind`、`level`、`label`、`endpoint`、`state`：`ok` / `failed` / `not_reached` / `unknown`）、`error`（`hop`、`level`、`stage`：`login` 或 `read`、`reason`、`message`、`where`）。连不上是结果，不是错误，HTTP 仍是 200；只有不能验证（正在接入、正在验证、没有 SSH 连接）才是 400。`/api/state` 多一项 `connection_verify.holds`（{机器人: 现在不能验证的原因}），只含由操作开始和结束的工作；“接入中”和正在进行的验证会自己结束，不放进去，页面从心跳状态和自己的记录得知，按钮就地更新。

设备返回的内容按不可信数据处理：只认最后一个以 `##os` 开头、到 `##end` 为止的那一段（登录脚本先打印的、结束标记之后的都不算），每段只取第一行，去掉控制字符和改变文字方向、零宽一类的格式字符，去掉引号，最多 120 个字符，架构必须是架构的写法，缺了结束标记就算没读到。没有 `/etc/os-release` 的设备用内核名称和版本当作系统。

代码在 `brainos/connection_verify.py`；界面在 `web/connection_verify.js`、`web/connection_verify.css`（`brainos/server.py` 单独的静态表，`web/index.html` 末尾引入，包装卡片、动作、对话框和心跳的就地重画，没有改它们）。

测试（issue #16）：`tests/test_connection_verify.py` 和 `tests/test_connection_verify_holds.py` 共 72 项，机器都是本机 SSH 协议替身（每台各有主机密钥，登录每次运行随机生成）。直连、一级跳板机、三级跳板机（本机只能到第 1 级，只有第 3 级能到“机器人”）各自成功时显示系统、架构和耗时，每一级恰好登录一次、跳板机上不执行命令、会话全部关闭；卡住时按哪一跳、什么原因逐一覆盖：设备关机、拒绝登录、指纹变了，第 1 级连不上、第 2 级拒绝登录、第 1 级不肯转发、第 3 级指纹变了、目标机拒绝登录、最后一级连不上目标机、路线总时限在第 3 级或目标机用完，后面的机器都不被联系；登录之后读不到（不应答、内容不完整、架构不像架构、拒绝开会话通道、通道开不出来）与登录失败分开报；设备输出的解析（登录脚本先打印的、结束标记之后的、截断的、控制和格式字符、引号）；命令按允许清单核对（四个 `echo`、一个只打印的 `sed`、两个 `uname`）；不扫描硬件、不写设备记录、审计里没有凭据；接入中不可点：硬件扫描、四种进行中的调查和修复会话、设备档案读取、心跳的第一次检查真的还在登录（卡片上已经按时间显示离线时也拒绝），别的模块登记的原因，登记函数出错只记日志；同一台机器人同时只验证一次；验证进行中删除机器人；状态页和心跳的会话不被借用也不被关闭；验证通过算一次心跳、失败不算；HTTP 路由、未登录 401、静态文件和加载顺序。页面逻辑 `node tests/connection_verify_logic.cjs`（146 项检查：按钮位置和文字、两种检查在卡片和对话框里的区分、不可点的原因、成功 / 卡住 / 没读到 / 不能确定哪一跳 / 被拒绝 / 请求失败各自的写法、转义（含属性和 `$` 替换模式）、一次点击一次请求、没等到回答、回答不是结果）和 `node tests/connection_verify_dialog_logic.cjs`（50 项检查，用一个替身页面跑对话框：结果就地画出、焦点落在结论上、秒数计时和停止、结果在别的对话框下或关掉之后出来时留在卡片上并在对话框关掉后再提示、卡片按钮随接入中就地变化、对话框开着时变成不可点、验证中退出登录；把脚本故意改坏的十种写法都能抓到）。浏览器验收 `tests/connection_verify_browser_fixture.py` + `tests/connection_verify_browser.cjs`（`BRAIN_BROWSER=webkit` 在 WebKit 上跑）：三台机器人各连一次后，卡片上的按钮、直连成功（系统、架构、耗时、一次登录一条命令、不扫描硬件），键盘再验证一次，一级和三级跳板机逐级登录各一次，第 2 级拒绝登录时卡在哪一跳和后面的机器没被联系、恢复后再验证通过，目标机关机，进行中的路线和计时，关掉对话框后结果留在卡片上且查看时不再登录，硬件扫描进行中按钮不可点、键盘按下只提示原因不发请求，同时有“连接检查”的卡片上两者的说明；320 / 768 / 1024 / 1440 宽度对话框内没有东西超出。这部分没有在真机和真实跳板机上验证过。

## 工程助手调研：三种状态、重新调研与对话修复（issue #6）

**问题。** 以前“让 Agent 调查本体”的入口总是打开开始表单；调查正在进行时，用户填完整张表单，提交才看到“该本体已有调查正在执行”。现在每台 SSH 机器人有一个调研状态，入口按状态打开对应的界面，调研进行中不会再给出第二张表单。

**三种状态**（`brainos/investigation.py` 的 `robot_state`，状态快照 `investigations`，每台有 SSH 连接的机器人一条）：

| 状态 | 判断 | 入口打开 |
| --- | --- | --- |
| 未调研 `not_started` | 没有调研会话 | 开始表单（原表单，顶部多了三步指示和阶段说明） |
| 调研中 `running` | 有进行中的调研会话 | 这次调研的会话页，顶部是进展：连接本体 / 硬件扫描 → 基础体检 x / 9 → 深入调查 → 生成档案，以及“等你批准 / 等你回答” |
| 调研完成 `finished` | 已有档案 | 调研报告（本体档案），顶部多了“重新调研”，中部多了“问题与修复” |
| 调研未完成 `unfinished` | 没有档案，最近一次调研出错、停止或没保存档案 | 那次调研的会话页，标出停在哪一步，可以“继续会话”或“重新调研” |

已有档案、但最近一次重新调研没有成功时，状态仍是“调研完成”，报告顶部说明那次调研出错或被停止（`last_run`）。机器人上有修复对话在进行时，`busy_session_id` 指向它，“重新调研”暂不可用（后端本来就拒绝同一台机器人上同时运行两个会话）。所有走到开始表单的入口都改为按状态打开：机器人卡片（按钮按状态显示“开始调研 / 调研进展 / 调研报告 / 调研未完成”，卡片标签显示当前阶段）、工程助手页“调查机器人”（有多台机器人时先选机器人，并列出各自的状态）、硬件初始化里的“下一步”、配好模型后的返回。提交开始表单时目标机器人正在调研，就直接打开它的进展。进展的阶段由后端从会话记录算出（`Investigation.progress`），不读取证据内容；“深入调查”的条数是会话证据数减去基础体检项数，是近似值。

**重新调研。** `POST /api/engineering/investigation/restart`（`project_id`、`robot_id`、`model_id`、`objective`、`data_authorized`）新建一次调研会话，`investigation = {full_flow: true, rerun_of: 上一次调研}`，会话名“重新调研”，完整走一遍流程：

1. 先在设备上执行一次只读硬件扫描（#2 的扫描命令，`source='investigation'`，结果记在会话的 `investigation.scan_id`，清理旧扫描时保留）。扫描或保存扫描结果出错都不会中止调研，原因写在 `scan_error` 并显示在进展里；这台机器人正在进行另一次扫描（例如硬件初始化页的“重新扫描”）时先等它结束，最长约 1 分钟。用户在扫描中停止不算扫描失败，之后继续这次调研会重新扫描；扫描完成后继续不会重复扫描。
2. `DEVICE_CONTEXT.json` 不再提供旧档案（`inventories` 为空），只列出旧档案的编号 `previous_inventory_ids` 和本次扫描结果 `hardware_scan`，让助手重新读取设备、以本次证据为准。
3. 助手照常调研并保存新档案；旧档案保留为历史版本，可以在报告里切换和对比。

调研不限 Token 和时间（issue #5）；`Engineering.start` 的 `investigation` 参数会校验（`rerun_of` 必须是这台机器人以前的调研）。

**对话修复。** 调研报告的“问题与修复”列出最近一次硬件扫描发现的问题，按硬件驱动、网络连通性、设备权限、存储、系统服务、内核日志分组（问题和规则来自 #2 的扫描）。用户可以勾选问题，也可以直接写要修什么，然后开始对话：

- `POST /api/engineering/investigation/fix`（`project_id`、`robot_id`、`issue_ids`（可为空）、`message`、`model_id`、`data_authorized`、`modify_authorized`）新建修复会话。它就是 #2 的修复会话（`mode='repair'`、内置 `hardware-init` Skill、`device_fix` 逐条批准、产品拒绝的危险命令、重新扫描验证、修复报告），多了 `hardware.chat = true`；基于这台机器人最近一次扫描，没有扫描时先提示扫描（报告里有“扫描硬件”按钮）。
- `POST /api/engineering/investigation/fix/message`（`project_id`、`session_id`、`message`）在同一会话里继续下一轮。用户的每条消息记为会话事件 `user`，与助手的回复（`message`）、执行的修复命令（`fix`）、读取与扫描一起组成对话记录。授权在开始对话时给出一次（会话的 `chat` 记录时间），之后的消息不再重复勾选；助手处理中时不能发送。消息里形如 `password: …`、`api_key = …`、`access_token=…`、`Bearer …`、`sk-…` 的凭据，在保存和发给模型之前按设备输出的同一套规则隐藏（`device_access.redact`）；其他写法不保证识别，不要在对话里粘贴密码。
- 用户提出的、不在扫描问题列表里的要求，`device_fix` 的 `issue_ids` 写 `user-request`（只在对话修复会话中允许），修复报告也可以用它记录结果；标为 `fixed` 仍然要求修复命令成功并在之后重新扫描。
- issue #13：开始表单有“默认允许执行”（默认勾选，请求里是 `auto_approve`），开启后设备命令通过产品检查后直接执行、不再逐条批准，对话页可以随时切换；软件修不了、被标注为等待现场处理的问题不能勾选，要先在报告或硬件初始化页人工标注。规则见 [HARDWARE_INIT.md](HARDWARE_INIT.md#默认允许执行与等待现场处理的问题issue-13)。
- 每轮结束会话状态为“已完成”（等用户下一条消息），不要求每轮都保存修复报告；模型收到的规则是 `REPAIR_INSTRUCTIONS` 加上 `hardware_init.CHAT_INSTRUCTIONS`。和 #2 一样不限 Token 和时间（按会话预留点数的网关模型除外）。
- 界面像 Codex 的对话框：上方是所选问题和已执行的修复命令数，中间是对话记录（你的消息、助手的回复、读取 / 扫描 / 修复命令的执行记录和依据、本机分析命令），需要批准的命令以卡片显示完整命令、对应问题、提权方式、回退方法和风险，直接在卡片上“批准执行”或“拒绝”（绑定在显示的那一条请求上，换了请求就不生效）；底部输入框 Enter 发送、Shift+Enter 换行，助手处理中可以停止。

**界面实现。** `web/investigation.js`、`web/investigation.css`（由 `brainos/server.py` 的单独静态表提供，`web/index.html` 末尾引入），和 #2 一样包装 `engineAction`、`engineSubmit`、`engineSessionBody`、`engineRobotCard`、`engineRefresh`、`dialog`、`inventoryOpen`、`inventoryAction`，不改动这些共享函数本身。档案“补齐未知项”在档案缺少来源会话时仍然打开开始表单。

**测试。** `tests/test_investigation_states.py` 43 项：状态与进展、重新调研（参数校验、忙时拒绝、扫描、扫描与保存出错、扫描中停止、等待另一次扫描、旧扫描清理、上下文）、对话修复（输入校验、最近一次扫描、继续消息、被拒的消息不留记录、凭据隐藏、`user-request` 规则、每轮结束状态、模型规则），以及经工程运行时（随包 Codex 或确定性替身）跑通的一次重新调研和一次两轮的对话修复。浏览器验收 `tests/investigation_browser_fixture.py` + `tests/investigation_browser.cjs`：开始表单、调研中从机器人卡片和工程助手页再次进入只看到进展、批准后看到报告、从报告开始对话修复并在卡片上批准命令、第二条消息、从命令依据返回对话、重新调研先扫描再调研并生成第二个档案版本、900 px 与 375 px 布局。

**验证范围。** 只在本机替身上验证：SSH 协议替身、脚本模型经 TokenFans 替身、随包 Codex 0.146.1 运行时。没有在真机上跑过重新调研和对话修复，也没有用真实 TokenFans 模型跑过；真实模型能否按对话规则逐轮停下、等待用户，需要用真实 Key 验收。

## 修改 SSH 连接（issue #9）

**入口。** 通过 SSH 接入的机器人，卡片上的按钮是“配置连接”，打开的就是接入时的那张 SSH 表单（含“粘贴 SSH 命令”和跳板机），已填好这台机器人现在的连接：主机、端口、用户名、认证方式、是否经跳板机及跳板机的地址和用户名、允许读取的目录、关注的服务。保存后改的是这台机器人原来的那条连接记录（`device_connections` 里同一个 `id`），不会新建机器人，也不会新建连接记录。没有 SSH 连接的机器人，卡片上仍是“适配器配置”，打开原来的“服务地址 + 令牌”表单；“自有服务”的“配置”不变。SSH 机器人装好接入程序后要填服务地址时，从 SSH 表单底部的“配置接入服务的地址和令牌”进入同一张表单（任务引导里的“配置设备连接”也仍然打开它）。

**凭据。** 密码、私钥和口令不出现在表单、状态快照和任何接口返回里。凭据输入框留空表示沿用已保存的：

- 认证方式没变、输入框留空：沿用已保存的密码，或已保存的私钥和口令。
- 换了认证方式（例如密码改私钥）：必须填新的，没有可沿用的。每一跳只保存它的认证方式用得到的内容：改成私钥后不再保留密码，改成“本机 SSH Agent”后不保存任何密码或私钥（表单里残留的输入也不会被保存）。
- 已保存的登录信息只发给指纹和原来一致的那台机器。地址变了但指纹没变（同一台机器换了地址），可以沿用；指纹变了（另一台机器，或重装过系统），已保存的密码或私钥不会发过去，必须重新输入，确认指纹那一步会直接给出输入框。每一级跳板机和目标机各自按这条规则判断；跳板机按级数和原来保存的同一级比较（issue #15），所以在路线中间插入或去掉一级之后，位置变了的那几级要重新输入登录信息。

**什么时候重新确认指纹。** 规则和新接入一致，用的是同一套接口：

- 任何一跳的主机或端口变了、直连和经跳板机互换、跳板机的级数或顺序变了（issue #15）、或者要按跳板机上的名称重新解析：保存前重新读取并确认指纹。经跳板机时每一级和目标机都要确认（一级一步，目标机最后），即使其中有的没变。确认页会说明这一跳的指纹和原来保存的是否一致。
- 地址都没变（只改用户名、认证方式、凭据、目录、关注的服务）：不重新确认，各跳仍按原来确认过的指纹校验。如果此时设备的指纹已经变了（例如重装过系统），登录测试会报“指纹与已确认的不一致”，勾选表单里的“重新读取并确认主机指纹”再保存。
- 接入时目标机用的是跳板机上的名称时，表单显示的是当时解析出的地址；地址不变时名称标签保留，目标地址变了就去掉。

**保存。** 保存前用新的设置实际登录一次（经跳板机时每一级都登录），登录不上就不保存，原连接不变，报错里写明是第几级。保存成功后：

- 这条连接缓存的实时状态会话立即关闭，状态页留着的硬件和软件结果（issue #8：上一次完整读取的结果）一并丢弃，换了机器后不会把原来那台的设备和进程显示在新机器名下。此外状态会话记着它是按连接的哪一次修改建立的：修改之前建立的会话、读到的硬件和软件、上一次的状态都不会再被使用（即使有一次状态读取恰好在修改前读了旧记录、修改后才用到缓存）。
- 机器人已有的调查会话、证据、档案、硬件扫描和修复报告都保留。继续以前的调查会话时，用的是修改后的连接。
- 不会自动扫描硬件，也不会自动调研。目标机指纹没变时只提示“SSH 连接已更新”；指纹变了时说明现有档案和硬件扫描描述的是原来那台机器，并给出“重新扫描硬件”“打开调研”“实时状态”三个入口。
- 记一条审计事件 `device.ssh_updated`：机器人、连接、改了哪些项（`host`、`port`、`username`、`auth`、`fingerprint`、`alias`、`read_roots`、`watch_services`、`jump`，以及凭据是否换了 `credentials` / `jump_credentials`）、修改前后的 `用户@主机:端口` 和跳板机（多级时按顺序写成一行）、目标机指纹是否变了。不含任何凭据内容。

**什么状态都能改（issue #12）。** 修改连接不看机器人正在做什么：有调查或修复会话在运行（启动中、运行中、等待输入、取消中）、正在扫描硬件时，“配置连接”照样打开表单，照样保存。0.18.0 里这些情况会被拒绝（issue #9 当时的做法），issue #12 去掉了这个限制。保存本身的规则没有变：先用新的设置登录一次，登录不上就不保存；地址变了要重新确认指纹。同一台机器人的两次修改重叠时（一次还在测试登录，另一次已经保存），后保存的那次仍然被拒绝并提示重新打开。

对修改时正在运行的会话，规则是**它在哪台机器上开始，就在哪台机器上结束**：

- 会话开始时打开的 SSH 连接不受保存影响，继续使用。有会话在运行时，表单顶部写明“可以直接保存，不会打断它”。
- 修复会话之后再用到已保存的连接时（连接断了要重新登录、`sudo` 要用已保存的密码、重新扫描硬件要重新登录；调研开头的硬件扫描同理），读的是那一刻保存的连接和凭据。目标机指纹没变（还是那台机器，只是换了登录方式、凭据、地址或跳板机）就用新保存的。
- 目标机指纹变了（机器人改指向了另一台机器，或者它重装过系统），会话不会跟过去，上面这几个动作一律拒绝并说明原因：修复命令不会在另一台机器上执行，验证用的重新扫描不会扫到另一台机器，给另一台机器保存的密码也不会经 `sudo` 发给原来那台机器。会话已经打开的只读调查继续读原来那台机器，得到的档案说的也是原来那台机器；保存后的提示里写明这一点，并给出“查看这次会话”。
- 新保存的凭据在保存的同时加入这条连接上所有运行中会话（调查和修复）的输出过滤：会话之后读到的命令输出、文件内容和存下的证据里不会出现它。
- 目录（`read_roots`）和关注的服务的修改对已经在运行的会话不生效：它开始时能读哪些目录，之后还是那些，去掉一个目录也拦不住它。要让它停止读取，停止这次会话。
- 实现是 `ConnectionEdit.session_login(device, connection_id)`。`SSHDevice` 记着自己是按哪个指纹打开的（`fingerprint`）；会话每次重新读取已保存的连接都经过这个函数（`brainos/hardware_init.py` 的 `_exec`、`_fix`、`_rescan`，`brainos/investigation.py` 里调研开头的扫描；`Engineering._run` 在会话自己的连接登录成功后也调用一次，接住登录期间保存的修改）。
- 凡是从存储里取出连接去登录的地方（会话开始、状态页、硬件扫描、修改连接时沿用凭据）都经 `ConnectionEdit.saved_login` 在同一把存储锁里一起读出连接记录和凭据。分两次读的话，中间保存的一次修改会让一台机器的地址配上另一台机器的凭据；以前有“运行中不能改”挡着，现在靠这个函数。
- 修改时正在进行的硬件扫描按旧连接扫完，结果照常记在这台机器人名下。

状态页自己读取硬件和软件（issue #8）也不受影响：它不保存结果；保存时恰好还在进行的那一次状态读取按旧连接读完，它的会话和结果随后丢弃，下一次读取用新连接。

**接口。**

- `POST /api/engineering/ssh/scan`：带 `edit_robot_id` 时表示是在修改这台机器人的连接。后面各步（登录已确认的各级跳板机、读取下一台机器的指纹）里某一级的凭据留空时按上面的规则沿用已保存的。其余和新接入完全相同。
- `POST /api/engineering/ssh/update`（`project_id`、`edit_robot_id`，其余字段同 `connect` 的请求）：带 `host_check_id` 和 `trust_fingerprint` 时，指纹是刚重新确认过的；不带时只在各跳地址都没变的情况下接受，否则报“主机或跳板机的地址变了：要先重新读取并确认主机指纹，再保存”。返回更新后的连接记录（没有凭据）。地址没变时，后端用已保存的指纹临时生成一条主机检查记录交给 `connect`，请求结束即删除。连接记录上本功能不认识的字段原样保留。
- 输入校验、指纹核对、凭据检查、登录测试和报错文案（哪一跳、什么原因）都走 `Engineering.scan` 和 `Engineering.connect` 原有的代码：两者开头调用 `ConnectionEdit.prepare`（补上可沿用的凭据），`connect` 在登录测试通过后把结果交给 `ConnectionEdit.apply`（原地替换连接记录和凭据），不再创建机器人。实现在 `brainos/ssh_edit.py`；`brainos/engineering.py` 里只有这三处调用（issue #15 之后，`scan` 的逐级读取在 `brainos/ssh_route.py`）。

**界面实现。** `web/ssh_edit.js`（由 `brainos/server.py` 的单独静态表提供，`web/index.html` 末尾引入），包装 `engineRobotCard`、`engineAction`、`engineSubmit`：打开时先调用原来的 `engine-ssh` 表单再填值，地址变了就走原来的指纹确认步骤，最后一步改为调用 `update`。`web/ssh_jump.js` 的 `sshScanRequest` 多带一个 `edit_robot_id`。`web/app.js` 没有改动。表单的提交按钮和提示会随输入变化（“保存”或“读取主机指纹”）；按钮文字只在变化时原地修改，原因见 `docs/UI_STYLE.md` 的“随输入变化的按钮文字”。

**表单排版（issue #14）。** 表单里的提示各自放在它说明的内容旁边：接入时用过跳板机上的名称的，提示紧跟在“主机 / IP”和“端口”那一行下面（`#ssh-edit-alias`）；“地址变了要重新确认指纹”的提示和“重新读取并确认主机指纹”的勾选框排在表单最后、提交按钮上方，按钮文字就是由它们决定的。间距规则在 `web/style.css` 里，限定在 `form[data-form="engine-ssh"]` 内，新接入和“配置连接”是同一张表单，一起生效：提示框、勾选框和“高级”折叠块之间保持和输入项一样的间隔；“高级”折叠块不再沿用 `.page-purpose` 的负上边距（那是给页面顶部用的，在表单里会压到上一块）。验收脚本 `tests/ssh_form_layout_browser.cjs`（替身用 `tests/ssh_jump_browser_fixture.py`）在 1390 和 560 宽的窗口里，对新接入和“配置连接”的各个状态（直连、经一级和两级跳板机、展开“高级”、要重新确认指纹、有调查在运行）逐块量位置：不重叠、上下至少隔 8 px、没有负边距、不超出表单左右边界，每个状态该出现的块都量到了，并检查两处提示的位置。

**测试。** `tests/test_ssh_edit.py` 36 项和 `tests/test_ssh_edit_any_state.py` 16 项（issue #12；两端都是本机 SSH 协议替身）：原地修改同一条连接；留空沿用凭据并在两跳上实际登录；登录失败不保存；凭据不出现在返回、快照和审计里；换认证方式、只保存用得到的凭据、改用真实 `ssh-agent` 登录；校验和报错沿用新接入的实现；换主机、改经跳板机、换跳板机、改回直连时的指纹确认；已保存的密码不发给指纹不同的机器、同一台机器换地址可沿用；同一地址指纹变了要重新确认；跳板机上的名称；调查、修复（各种运行状态）和硬件扫描进行中照样保存、照样改到另一台机器，登录测试期间启动的会话不拦住保存，登录不上仍然不保存，重叠的两次修改后者被拒绝（issue #12）；修改之后，运行中的修复会话继续用已打开的连接，断开后用新保存的凭据重新登录，批准过的修复命令的 `sudo` 用新保存的密码，新凭据不出现在运行中的修复和调查读到的内容及证据里（别的连接上的会话不受影响），机器人改指向另一台机器后它的命令、修复和重新扫描都被拒绝且两台机器上都不再执行任何命令，调研开头的扫描也不跟过去（issue #12）；旧状态会话关闭且不会被再次缓存，状态页留着的硬件、软件和上一次的状态不会显示在换过的机器名下；机器人的记录和连接记录上的其他字段保留；审计；地址是否变化的判断规则。`node tests/ssh_edit_logic.cjs` 用同样的用例检查页面上的判断（`sshEditAddressChanged`）和“哪些凭据必须填写”，保证页面和后端对“要不要重新确认指纹”结论一致。浏览器验收 `tests/ssh_edit_browser_fixture.py` + `tests/ssh_edit_browser.cjs`（`BRAIN_BROWSER=webkit` 在 WebKit 上跑）：预填正确且页面和状态接口里没有凭据、地址不变直接保存、换主机后重新确认指纹并重新输入密码、改经跳板机确认两跳、粘贴命令、调查运行中照样打开表单、写明不会打断它、保存，并且能改到另一台机器、保存后说明这次会话留在原来那台机器（issue #12）、非 SSH 机器人和自有服务不受影响、375 px 宽度不溢出。

**验证范围。** 只在本机 SSH 协议替身上验证过（密码、私钥和真实 `ssh-agent` 登录；跳板机替身转发到两台指纹不同的“机器人”）。没有在真机和真实跳板机上改过连接。“运行中照样保存”（issue #12）用的是直接写入存储的运行中会话记录，加一条单独打开的 SSH 连接代表会话自己的连接；没有用真实的调查或修复会话（真实运行时加模型）跑过。

**已知限制。** 修改连接时正在进行的硬件扫描会按旧连接扫完，结果记在这台机器人名下；运行中的调查也一样，它保存的档案来自它开始时连的那台机器。如果这次修改把机器人改指向了另一台机器，这些记录和以前的记录一样，描述的是原来那台机器，界面不会单独标出来：重新扫描硬件、重新调研即可（保存后的提示里有这两个入口）。修复命令的提权方式（root、`sudo` 加密码、免密 `sudo`）是提出请求时按当时的连接定的：批准之前又改了用户名或认证方式的话，这条命令可能因为提权方式对不上而失败，让助手重新提出即可。

## 删除机器人（issue #11）

“我的机器人”里每台真机的卡片，按钮行的最后多了“删除”。以前真机只能添加：同一台机器加了两次，或者不再使用的机器人，会带着它的 SSH 连接和调研记录一直留在列表里。

**删除什么。** 确认后，这台电脑上关于这台机器人的记录一起删除：

- 机器人本身；
- 为它保存过的每一条 SSH 连接（包括曾被替换掉的旧连接），以及随连接保存的登录信息：密码、私钥、口令，跳板机的也在内；
- 它的调研、修复和修复对话（`agent_sessions`），这些会话在本机留下的目录（`<数据目录>/engineering/<会话 ID>/`，含工作文件和运行时目录），以及它们的产出：设备证据、本体档案、硬件扫描（含原始输出）、修复报告，和硬件问题的标注（issue #13 的 `hardware_issue_marks`：谁把哪个问题标注为已现场处理、哪次修复留下了没解决的结果，连同助手的说明）；
- 它的设备档案（issue #27 的 `device_profiles`），和向它传文件时本机留下的续传记录（issue #18，`<数据目录>/transfers/` 下；只删本机文件，不联系设备，设备上已传的部分不动）；
- 状态页为它保持的 SSH 会话立即关闭。

**不动什么。** 删除不会登录机器人，不发送任何命令，机器人上正在运行的程序不受影响。以这台机器人为目标的机器人应用、测试报告、发布和操作记录都保留（和删除仿真机器人时一样）；应用要改到别的机器人才能继续测试或发布，确认框里会列出这些应用。协作流程（含本体适配流程）的记录和已生成的文件保留：本体适配流程在自己的阶段目录里留有启动时那份本体档案和证据摘录的副本，这些不随机器人删除；没走完的本体适配流程之后不能再继续，确认框里会提示数量。审计记录保留，并新增一条 `robot.removed`：机器人、名称、形态、各类记录删了多少条；不含任何凭据。

**什么时候不能删。** 以下情况接口拒绝并说明原因，什么都不删：

- 这台机器人有调查或修复会话正在运行（启动中、运行中、等待输入、取消中，或者记录已结束但运行线程还登记在引擎里）：先等它结束或停止它。页面在打开确认框时就直接说明并给出“查看这次会话”，不显示“删除”；
- 正在扫描硬件；
- 它的本体适配流程有阶段正在运行或正在停止。暂停、等待验收、被阻塞或中断的流程不拦删除；
- 仿真机器人：仍然用它自己卡片上的“删除”（`sims/remove`，会先关闭仿真进程）；
- 某个会话在本机的目录删不掉（例如被别的程序占用）：报出这个目录的路径，机器人和它的记录都不删。

**要么全删，要么不动。** 检查和删除在两把锁里完成：工程会话的锁（检查通过之后、删完之前不会有这台机器人的新会话启动）和硬件扫描登记用的锁（这期间也不会有新的扫描登记；恰好在删除前一刻读到这台机器人的扫描，登记后会因为找不到登录信息而失败，不留下扫描记录）。顺序是：先删会话在本机的目录，再删记录（登录信息 → 连接 → 会话 → 证据、档案、扫描原始输出和扫描、修复报告），机器人记录最后删，审计事件紧随其后。中途被打断时卡片还在，再删一次即可完成，不会留下找不到归属的文件或记录。

**接口。** `POST /api/robots/remove`（`project_id`、`robot_id`）。返回 `removed`（机器人 ID）和 `deleted`（各类记录删除的条数，只列非零项）。机器人不属于当前项目或不存在时报错。实现在 `brainos/robot_remove.py`；`brainos/service.py` 和 `brainos/server.py` 各插入了接线的几行，别的后端文件没有改动。

**界面实现。** `web/robot_remove.js` 和 `web/robot_remove.css`（由 `brainos/server.py` 的单独静态表提供，`web/index.html` 末尾引入），包装 `engineRobotCard` 和 `engineAction`，`web/app.js`、`web/engineering.js` 没有改动。确认框按页面已有的状态列出会删除的内容（连接地址和经过的跳板机、调研和修复的次数、本体档案份数、设备档案、硬件扫描和修复报告；设备档案本身不在页面状态里，状态只带一份哪台机器人有档案的清单），标题下注明这台机器人的添加时间，两张同名卡片可以据此分清。接口拒绝时，原因显示在确认框里（弹出的提示条会被对话框遮住）；如果是确认框打开之后才开始的会话，确认框换成“查看这次会话”。

**测试。** `tests/test_robot_remove_marks.py` 3 项（合并 issue #13 时加的：人工标注和修复报告留下的标注随机器人删除，别的机器人的标注不动）；`tests/test_robot_remove_transfers.py` 3 项（0.20.0 合并 issue #18 时加的：没传完的续传记录随机器人删除，别的机器人的不动，没有续传记录的机器人照常删除）；`tests/test_robot_remove.py` 27 项（机器都是本机 SSH 协议替身）：机器人、连接和保存的登录信息（含跳板机的）删除；调研、修复、证据、档案、硬件扫描及原始输出、修复报告删除；会话在本机的目录删除而别的机器人的不动；会话记录里的 ID 不能把删除引到会话目录之外；被替换掉的旧连接一并删除；同一台机器的两张卡片删掉一张，另一张的记录完整、状态仍可读取；状态页的 SSH 会话关闭；删除期间没有新的登录和命令到达机器；只有服务地址的机器人也能删；删除后界面读取的状态里不再出现这台机器人；应用、测试、发布和操作记录保留，未在运行的流程保留；审计事件不含凭据；运行中的调查、修复（所有进行中的状态，以及线程还登记着的会话）、硬件扫描、运行中的本体适配流程拒绝删除且记录原样；别的机器人的会话、扫描和流程不影响；别的项目、不存在的机器人、仿真机器人拒绝；从第一次读取到最后一次删除，两把锁一直被占用；目录删不掉时什么都不删；在任何一类记录的删除上中断后，再删一次不留任何东西，审计事件只有一条；删除前一刻开始的硬件扫描失败且不留记录。`tests/robot_remove_logic.cjs` 62 项：确认框列出的内容（含设备档案）和提示、不能删除时的说明和去向、从页面状态里只取这台机器人在当前项目的记录、名称和地址里的标记一律按文字显示、卡片上的按钮（最后一个、带机器人名称的无障碍标签、仿真机器人不加）。浏览器验收 `tests/robot_remove_browser.cjs`（替身 `tests/robot_remove_browser_fixture.py`），在 Chromium 和 WebKit 上通过：同一台机器经界面添加两次，确认框内容、取消不删除、调查中不可删除、确认框打开后才开始的调查和页面事先不知道的硬件扫描由接口拒绝并显示在确认框里、删掉其中一张后存储和磁盘上不留这台机器人的任何记录而另一张的状态页仍然在线、只有服务地址且名称里带标记的机器人删除、删完最后一台回到“选择一种方式添加机器人”；页面和状态接口里始终没有保存的登录信息。

**验证范围。** 只在本机 SSH 协议替身上验证过。没有删除过真机的记录，也没有在有真实调研会话、真实修复报告的数据上删除过；“运行中拒绝删除”用的是直接写入存储的运行中会话记录。

**已知限制。**

- 记录是从本机数据库里删除的，不是擦除：数据库文件中被删内容原来占用的空间在被新数据覆盖之前，仍可能留有旧内容（包括保存过的密码），和修改连接后旧密码的情况相同。数据库文件只有当前用户可读。
- 硬件修复和对话修复在启动时先读取机器人、再去拿工程会话的锁（`HardwareInit.start_repair`、`Investigation.start_fix`）。如果恰好在这两步之间删除了机器人，会多出一条指向已删除机器人的修复会话，它一启动就会失败。需要两个请求几乎同时到达，界面上同一时刻只有一个对话框，正常操作碰不到；彻底消除要在这两个函数的锁内各加一行复查，这次没有动别的模块。本体适配流程的启动（`adaptation.start`）同理：会留下一条第一阶段即失败的流程。
- 删除的同时如果有一个耗时的请求正要把这台机器人的记录写回去（例如对一台连不上的机器人点了“连接检查”，随即删除它），机器人卡片可能重新出现，但它的连接和调研记录已经删除；再删一次即可。
- 没走完的本体适配流程在机器人删除后如果被重试或验收通过进入下一阶段，会以“找不到 robot_inventories / robots”这样的原始报错停在被阻塞状态。
- 被强制停止后线程仍未退出、且已从引擎里注销的会话（“停止请求未生效”的那种）不算运行中，可以删除；那个线程之后结束时找不到会话记录，只会在后台日志里留下一条错误。
