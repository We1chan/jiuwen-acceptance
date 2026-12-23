# Jiuwen Acceptance

**替你动手检查网页的验收智能体：用中文写下要求，它自己打开浏览器去点击、下单、刷新，再告诉你哪条做到了，哪条没做到，错在哪一步。**

我们两个真厉害队 · openJiuwen 智能体创新大赛 Coding 方向 · v0.5.1

[部署与体验](docs/deployment.md)　·　[架构说明](docs/architecture.md)　·　[技术方案](docs/technical_solution.md)　·　[生态使用与贡献](ecosystem/ecosystem_report.md)

![验收文具店：第 4 条没做到，第 5 步应该是「已取消」，实际是「待发货」](docs/images/v051-shop-fail.png)

上图验收的是随附的文具店：顾客点「取消订单」，页面显示「已取消」，一刷新又变回「待发货」。这种错光看页面看不出来，要真的操作一遍才会出现。

## 它做什么

1. **写要求**　每行写一条中文要求，例如「下单后点击“取消订单”，再刷新页面，订单状态仍显示“已取消”」。
2. **出步骤**　系统先看一遍页面，AI 把每条要求变成具体步骤。它只能从看到的控件里选，写不出越界的操作；步骤停在「待审阅」，你确认了才执行。
3. **动手检查**　在真实浏览器里逐步操作，每一步都留截图。对不对由程序拿页面内容逐项比对，不凭 AI 的感觉；没做到的会写明第几步、应该是什么、实际是什么。
4. **改好再查**　修复后用同一套步骤原样再走一遍，逐条对照变化，不用再调用 AI。步骤带有 SHA-256 指纹，被改动过就拒绝执行。
5. **步骤本身也查一遍**　步骤写得太松也会漏。比如应付 22.00 元，步骤只写「包含 22.00 元」，页面显示 122.00 元也会放过。程序在执行前找出这种写法并给出改法，由你勾选。

**openJiuwen 用在两个地方**：

- **出步骤**　可选的「openJiuwen 联合审查」用 agent-core 的 Workflow 串起三个 AI 角色：需求分析（先想好可能错在哪）→ 用例规划 → 独立审查（专门挑毛病）。
- **入口**　验收能力做成 7 个 MCP 工具，在 JiuwenSwarm 的网页和命令行对话里都能直接调用。工作台、命令行和这 7 个工具走的是同一条流水线。

## 三分钟体验（无需密钥）

Windows 10/11，先安装 [uv](https://docs.astral.sh/uv/getting-started/installation/)：

```powershell
git clone https://github.com/We1chan/jiuwen-acceptance.git
Set-Location jiuwen-acceptance
.\install-acceptance.cmd
.\start-acceptance.cmd           # 打开 http://127.0.0.1:8767/
```

- **示例看板**：点「开始验收」→ 4/5，R4（刷新后任务仍在）失败 → 点「在修复版复验」→ 5/5，计划摘要不变。
- **漏检实验**：点「试一次漏检实验」→ 页面的计数被故意改错，但有一步写得太松，仍然 5/5 通过 → 勾选审查给出的 R2 第 6 步修订 → 另存、执行 → 4/5，错被抓到 → 「在原版复验」→ 5/5，没有误报。

跟着演示视频验收文具店、验收自己的本机项目、在 JiuwenSwarm 对话中使用，见[部署与体验](docs/deployment.md)。这几项需要配置模型。

## 实测结果（2026-12-20，提交 `55544ce`）

| 实验 | 结果 |
| --- | --- |
| 文具店（演示视频，12 月 22 日，同一份程序） | 出步骤 56.5 秒、5 次模型调用；有错的版本 4/5，查出取消后刷新又变回「待发货」；补上一句代码后同一套步骤 5/5 |
| 真实开源项目 Grocy（答辩 PPT，12 月 22 日，同一份程序） | 官方 4.5.0 为 2/4，查出提醒天数改了没有保存；官方修好的 4.6.0 用同一套步骤 4/4；经过与不足见 [validation-grocy.md](docs/validation-grocy.md) |
| 示例看板（命令行 / JiuwenSwarm 对话 / 网页连接器） | 交付版 4/5，R4 失败；修复版 5/5；计划摘要一致 |
| TodoMVC：真实模型规划（6 次调用） | 正常版 5/5；同一计划在「清除已完成会误删」的缺陷副本上 4/5，R4 检出 |
| 注错对照：4 个本机应用、42 条需求、24 处单点注错 | 原计划检出 17/24，采纳审查建议后 24/24；正常页 0 误报；0 次模型调用 |
| 模型原始的 5 条 TodoMVC 用例 | 检出 3/6 → 4/6（另 2 处不在需求范围内） |
| 3 个开源库的真实历史缺陷（Day.js、currency.js、Marked） | 单次规划与 openJiuwen 联合审查均 3/3 检出，修复版 0 误报 |
| 30 分钟连续运行 | 7 轮 42 个运行记录（35 次执行），结论每轮一致 |
| 回归测试 | 39 项全部通过，无需密钥和外网 |

数字的来源、运行编号和局限见[技术方案](docs/technical_solution.md)第 5、6 节。样本都很小，只说明机制有效，不代表普遍检出率。

## 安全边界

- 只验收本机 loopback 上的 `http://` 页面。浏览器经本机代理联网，只放行目标源；跨站请求、跨源重定向、WebSocket 和 service worker 都被拦截。
- 只支持填写、点击、勾选、选择、有限按键、刷新和 8 种断言。不操作登录、支付、上传和密码类控件，截图遮罩私密输入。
- 模型看到需求、页面文字和控件摘要，但写不出任意选择器或脚本。API Key 只保存在本机 `.model.json`，不进入计划、报告或指标。
- 验收会真实操作目标页面，请只用于测试环境和测试数据。

## 目录

| 路径 | 内容 |
| --- | --- |
| `acceptance_agent/` | 流水线、浏览器沙箱、规划、审查、证据、工作台、命令行、MCP 服务、openJiuwen 工作流 |
| `skills/` | JiuwenSwarm 技能：`project-acceptance`、`acceptance-reviewer` |
| `tools/` | JiuwenSwarm 安装与启动、网页连接器注册、注错对照、历史发行版实验、稳定性检查、打包 |
| `samples/` | TodoMVC（官方预构建，MIT）与缺陷补丁、文具店订单样例、Grocy 验收的要求与脚本（不含 Grocy 本身） |
| `ecosystem/agentic-hub/` | 已在 [Agentic Hub](https://agentichub.openjiuwen.com/skills/9b35c24bc4c747a4bb60a80c725927f3) 上架的独立技能、JiuwenSwarm 插件「验收漏检检查」（审核中）和它们的测试 |
| `tests/` | 39 项回归测试 |

## 开发

```powershell
uv sync --locked --python 3.12
uv run --locked python -m unittest discover -s tests -v
uv run --locked python -m acceptance_agent --help
```

## 第三方来源

- TodoMVC：[tastejs/todomvc](https://github.com/tastejs/todomvc) 提交 `ff43b02e`，MIT，见 `samples/todomvc/LICENSE.md`。
- 文具店样例使用 cart-localstorage 1.1.5，ISC，见 `samples/shop/NOTICE.md`。
- Grocy 实测使用官方发布包 4.5.0 与 4.6.0，MIT，仓库不包含其程序文件；答辩 PPT 里有它的界面截图。
- 历史发行版实验在运行时从 npm 下载 Day.js、currency.js、Marked 的指定版本并校验完整性，仓库不包含这些文件。
- JiuwenSwarm 以 WorkSwarm 0.2.9 安装，基于 openJiuwen agent-core 0.1.21（Apache-2.0），本项目通过技能目录和 stdio MCP 接入。
- 任务看板是本项目自写的示例，交付版的缺陷是为演示主动注入的。
