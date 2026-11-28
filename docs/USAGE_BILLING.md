# 用量与账单：显示真实用量（issue #93）

更新：2026-11-28。对应 GitHub issue #93「用量与账单」：

> 用量与账单数据需要对齐

> 状态：代码和测试完成，在浏览器（Chromium、WebKit）里用临时数据目录检查过；**没有用真实的 TokenFans 账户检查过**，也还没有合并。验证范围见[最后一节](#在哪里验证过哪里没有)。

## 原来的问题

「用量与账单」原来画的是一本**平台额度账本**（可用额度、任务预留、账户总额度、已结算记录、额度申请）。这本账只有在平台上架了资源、并且有人工结算时才会有数字；现在没有上架资源，也没有支付渠道，所以页面永远是四个 0。

而账户实际在用模型：本体调查、工程任务、硬件修复的会话都通过 TokenFans 调用模型，每个会话用了多少 Tokens 一直记在这台电脑上。写这个 issue 时，用户的账户已经用了 31,192 Tokens，页面上显示 0。

用户的决定（2026-11-28，在本 issue 的会话里选的）：**页面显示真实用量**；没有在用的平台额度卡片和「额度申请」从页面上去掉。

## 现在页面显示什么

数据全部来自这台电脑上的会话记录（`agent_sessions.usage`），和「平台模型与算力」（issue #88）用同一种加法，所以两个页面上的 Tokens 是同一个数。

| 位置 | 内容 | 来源 |
|---|---|---|
| 左上大数字 | 已用 Tokens，来自几次会话；下面一条色带和图例：输入（未缓存）、缓存输入、输出，模型报的总数比这三项多时，多出的部分记作「其他」 | 所有会话的 `usage` 相加 |
| 右上卡片 | 计费方 TokenFans 和余额 | TokenFans 连接状态（见下） |
| 按模型 | 每个模型（和计费方）：会话数、Tokens、占比 | 同上，按模型分组 |
| 用量明细 | 每个用过模型的会话一行：时间、用在哪里（名称、类型、任务）、模型、输入、输出、合计、计费方、状态；最新的在前，最多 300 行 | 每个会话一行 |

没有用过模型的会话不算在内，也不占一行。

**继续过的会话**：会话每次「继续」时，引擎会把它的用量从 0 重新记（Token 上限是按每次运行算的），原来这样会把之前几次运行的用量从合计里丢掉。现在继续之前先把已用的量存进会话的 `usage_earlier`，页面按「之前 + 这次」算。这个改动之前已经继续过的会话，之前那几次的用量已经没有记录，补不回来。

### 余额怎么来

余额**只显示 TokenFans 自己给出的数字**，页面不估算、不换算：

- 用 TokenFans 账号登录连接的：显示登录时读到的余额，并写明是哪个时间读的（之后的用量还没有扣在里面）。
- 用 API Key 连接的：TokenFans 的 Key 读不到余额，页面写「余额未知」，给一个去「云平台账户」的按钮。
- 没有连接：写「未连接」，给一个去连接的按钮。

如果有会话走的不是 TokenFans（云平台模型、自有模型），右上卡片会另写一句「另有 云平台 N Tokens，由对方计费」。

### 没有做的

- **金额**：页面只数 Tokens，不显示花了多少钱。Tokens 换成钱的价格在 TokenFans，那边的账单才是准的。
- **余额实时刷新**：余额是登录时的一次读数，不会随着使用变化。要让它变成实时的，需要保存 TokenFans 的登录凭据或者它提供按 Key 查余额的接口，这次没有做。
- **训练和仿真的用量**：这两项在本机运行，不产生费用，在「平台模型与算力」里统计，这里不重复。
- 平台额度账本本身（`brainos/commerce.py`、`/api/state` 里的 `billing`、`billing/purchase` 接口、`web/app.js` 里的申请表单）**没有删**，只是这个页面不再画它；训练任务的预算预留仍然读它。

## 实现

| 文件 | 作用 |
|---|---|
| `brainos/usage_billing.py` | `build(sessions, projects, summary)` 把会话算成页面要的数字；`UsageBilling.overview` 是接口 `usage-billing/overview`。只读，不写任何记录。读会话时只让 SQLite 取出需要的几个字段，不解析会话的全部内容（一个会话可以有几 MB）。 |
| `web/usage_billing.js`、`web/usage_billing.css` | 页面。打开页面时请求一次；页面重画时如果数字超过 15 秒就再请求一次；右上角「刷新」随时再读。 |
| `brainos/service.py`、`brainos/server.py`、`web/index.html` | 各插入一两行：建模块、登记接口和页面文件。 |

数字不放在 `/api/state` 里：会话运行时用量每几秒变一次，放进去会让所有页面跟着重画。

接口返回（`usage-billing/overview`）：

```
usage    {tokens, input, cached, output, reasoning, sessions}
models   [{model, billing, source, sessions, tokens}]        按 Tokens 从多到少
sources  [{billing, source, sessions, tokens}]               按计费方
records  [{id, at, name, mode, mode_name, model, billing, source, status, task, tokens, input, cached, output, reasoning}]
records_total
account  {name, connected, balance: {minor, currency} | null, balance_at, console_url}
```

`account` 里没有 Key、Key 的提示和邮箱。

## 测试

```
PYTHONPATH=spec:runtime:sdk:.:tests NEUXMIND_MAIL_DEV_ECHO=1 python -m unittest tests.test_usage_billing
node tests/usage_billing_logic.cjs
PYTHONPATH=spec:runtime:sdk:.:tests NEUXMIND_MAIL_DEV_ECHO=1 python tests/usage_billing_browser_fixture.py info.json
node tests/usage_billing_browser.cjs info.json shots
```

- `tests/test_usage_billing.py`：加法（和 #88 的测试用同一组会话、同一组结果）、按模型和按计费方分组、明细的顺序和截断、余额只在 TokenFans 给出时才有、坏记录不让页面出错、只读、接口要登录。
- `tests/usage_billing_logic.cjs`：页面的每一块怎么画。
- `tests/usage_billing_browser.cjs`：空账户、有三次用量的账户、数字列和表头对齐、刷新页面后自己读数、有余额时的显示、窄窗口不溢出。

## 在哪里验证过、哪里没有

- 验证过：上面三组测试；浏览器测试在 Chromium 和 WebKit（桌面应用用的引擎）上各跑过。数据是测试放进临时目录的会话记录。
- 只读地看过用户已安装应用的数据，确认真实数字是 31,192 Tokens（1 次会话），用来确定页面该显示什么；没有改动它。
- **没有验证**：没有连真实的 TokenFans，余额的两种显示（有余额、余额未知）是用测试替身的返回值画出来的。
