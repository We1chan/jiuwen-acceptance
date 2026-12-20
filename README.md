# Jiuwen Acceptance

**用中文写验收需求，在本机浏览器里真实执行，留下可以按哈希复验的证据，并主动指出「这次通过可能是假的」。**

我们两个真厉害队 · openJiuwen 智能体创新大赛 Coding 方向 · v0.5.1

[部署与体验](docs/deployment.md)　·　[架构说明](docs/architecture.md)　·　[技术方案](docs/technical_solution.md)　·　[生态使用与贡献](ecosystem/ecosystem_report.md)

![验收工作台：交付版 R4 失败后在修复版复验通过](docs/images/v051-board-replay.png)

## 它做什么

1. **写需求**　验收人每行写一条中文需求，例如「新增一条任务后勾选它，底部计数显示 0 items left」。
2. **得到一份受约束的计划**　系统先观察页面，模型只能从观察到的控件编号中挑选目标，程序校验后计划停在「待审阅」。
3. **真实执行**　确认后，Playwright 在隔离的浏览器上下文中逐步执行，给出逐条结论、逐步截图、Trace 和 SHA-256 清单。结论由程序比较实测值决定，不由模型判断。
4. **复验**　修复或重新部署后，按运行编号用同一份计划（同一个 SHA-256）再跑一次，逐条对照变化。
5. **审查假通过**　不调用模型的确定性审查会找出「子串检查放过错误值」的断言并给出反例。你可以勾选修订、生成独立补测，或者记住这个漏检字段。

工作台、命令行、7 个 MCP 工具共用同一条流水线。JiuwenSwarm 的命令行和网页对话都能直接调用这些工具；可选的 openJiuwen Workflow 联合审查依次做需求分析、用例规划和独立审查。

## 三分钟体验（无需密钥）

Windows 10/11，先安装 [uv](https://docs.astral.sh/uv/getting-started/installation/)：

```powershell
git clone https://github.com/We1chan/jiuwen-acceptance.git
Set-Location jiuwen-acceptance
.\install-acceptance.cmd
.\start-acceptance.cmd           # 打开 http://127.0.0.1:8767/
```

- **示例看板**：点「开始验收」→ 4/5，R4（刷新后任务仍在）失败 → 点「在修复版复验」→ 5/5，计划摘要不变。
- **漏检实验**：点「试一次漏检实验」→ 页面把 0 项显示成 10 项，原计划仍 5/5 通过 → 勾选审查给出的 R2 第 6 步修订 → 另存、执行 → 4/5，R2 被检出 → 「在原版复验」→ 5/5，没有误报。

验收自己的本机项目、在 JiuwenSwarm 对话中使用，见[部署与体验](docs/deployment.md)。

## 实测结果（2026-12-20，提交 `55544ce`）

| 实验 | 结果 |
| --- | --- |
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
| `samples/` | TodoMVC（官方预构建，MIT）与缺陷补丁、文具店订单样例 |
| `ecosystem/agentic-hub/` | 提交到 Agentic Hub 的独立技能及其测试 |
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
- 历史发行版实验在运行时从 npm 下载 Day.js、currency.js、Marked 的指定版本并校验完整性，仓库不包含这些文件。
- JiuwenSwarm 以 WorkSwarm 0.2.9 安装，基于 openJiuwen agent-core 0.1.21（Apache-2.0），本项目通过技能目录和 stdio MCP 接入。
- 任务看板是本项目自写的示例，交付版的缺陷是为演示主动注入的。
