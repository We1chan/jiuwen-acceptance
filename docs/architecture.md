# Jiuwen Acceptance 架构说明

![架构图](images/architecture.png)

Jiuwen Acceptance 把中文验收需求变成一份受约束的浏览器计划，在本机真实执行，并留下可以按哈希复验的证据。模型只负责理解需求和挑选控件，通过与否由程序比较页面实测值决定。

本文对应 v0.5.1，源码在 [GitHub](https://github.com/We1chan/jiuwen-acceptance)。

## 1. 三个入口，一条流水线

| 入口 | 代码 | 面向谁 |
| --- | --- | --- |
| 验收工作台 | `acceptance_agent/web.py`、`acceptance_agent/static/` | 验收人：填需求、审计划、看证据、点复验 |
| 命令行 | `acceptance_agent/cli.py` | 脚本和持续集成：`demo`、`agent`、`run`、`replay`、`verify`，退出码 0/1/2 |
| MCP 服务 | `acceptance_agent/swarm.py` | JiuwenSwarm 等智能体：7 个工具 |

三个入口都先创建一条 `evidence.Run` 记录，再调用 `runner.run_acceptance()`。流水线依次经过五个阶段：

1. **观察页面**　`browser.observe()` 注入 `observe.js`，生成最多 170 个候选定位器（编号 `E1…`）和 ARIA 快照。密码等私密值在快照中脱敏。
2. **有限探索**（可选）　`planning.explore_page()` 最多 2 轮，每轮 3 步。模型只能选目标；填写值固定为「验收探索样本」，按键固定为 Enter。用途是让「有数据后才出现」的控件进入目录。探索前后的两份快照都交给规划器，避免把探索样本当成用例前提。
3. **生成计划**　`planning.generate_plan()` 每批向模型发送 2 条需求。模型返回的 `DraftPlan` 只能引用目录编号，由 `DraftStep.expand()` 换成真实定位器。校验失败时把中文原因带给模型重试一次，每轮最多 8 次调用。
4. **执行验收**　每条用例在新的隔离浏览器上下文中执行，录制 Playwright Trace，每步截图。遇到第一个未通过的步骤即停止该用例，其余步骤记为未执行。
5. **归档证据**　写出 `result.json`、`plan.json`、截图、Trace、自包含的 `report.html` 和覆盖全部文件的 `manifest.sha256`。

## 2. 计划边界

`acceptance_agent/schema.py` 是安全和正确性的边界。所有模型都是 `extra="forbid"` 且不可变。

- **操作白名单**：fill、select、click、check、uncheck、press、reload 7 种操作和 8 种断言（可见、数量、文本、包含、值、勾选、可用、属性）。按键只允许 Enter、Tab、Escape、Space；ARIA 角色、可断言属性和 CSS 写法都有限定。
- **语义规则**：需求提到「刷新」必须有 reload 且之后有断言；提到「筛选」必须检查可见性或数量；被 `assert_count` 判为多于 1 个的定位器不能再做单元素断言；`assert_count` 不能统计列表容器本身。
- **草案规则**（只约束模型新生成的草案，已归档计划照常可读）：
  - 用 `within_text` 区分一行时，`within` 必须是行元素，不能是整个列表。否则同一列表里每一行都会命中。
  - `assert_count` 的目标若只是 `li` 这类标签名，必须用 `within` 指定所在列表。否则会把页脚等隐藏的同名元素也算进去。

  这两条都来自本版在 TodoMVC 上的真实规划失败，见[技术方案](technical_solution.md)第 4 节。

## 3. 浏览器沙箱

`acceptance_agent/browser.py` 用 `launch_chromium()` 启动 Playwright Chromium；本机未下载 Chromium 时回退到系统 Microsoft Edge，启动参数相同。

- 浏览器经一个本机代理联网。代理对所有请求返回 403，只放行 loopback 和目标源，跨源重定向会被拦下。
- 浏览器上下文中止所有非同源请求，关闭 WebSocket，禁用 service worker，自动关闭对话框和弹窗。
- `require_supported_control()` 拒绝操作登录、支付、上传和敏感输入控件；截图遮罩密码框。
- 验收目标只接受 `http://` 加 loopback 主机，页面路径单独放在 `start_path`。

## 4. 证据、审查与复验

**计划哈希**　`result.json` 记录 `plan.json` 的 SHA-256。`runner.load_archived_plan()` 和工作台的复验接口发现哈希不符就拒绝执行，因此一份计划可以先后用在交付版、修复版、缺陷构建和正常版上，结论可以逐条对照。

**步骤审查**　`acceptance_agent/review.py` 不调用模型。它为每条需求列出断言矩阵，并找出写得太松、可能放过错误值的步骤。例如应付 `22.00 元`，步骤只检查「包含」，页面显示 `122.00 元` 也会通过。审查给出反例和可勾选的修订项；同一字段在下一次操作前已有完整匹配时，不再重复提示。

**诊断与补测**　`acceptance_agent/coach.py` 在运行后给出诊断线索（如「通过但疑似漏检」「证据不足」），不改变验收结论。补测接口保留原操作和断言，生成一条独立的待审用例；记忆接口把用户确认过的漏检字段指纹写入本机，同一项目再次验收时优先提示。

**人工关口**　新计划停在「待审阅」，确认后才执行；修订、补测都另存为新草案，原记录不改写。

## 5. openJiuwen 与 JiuwenSwarm 接入

- **联合审查**　`acceptance_agent/workflow.py` 用 openJiuwen 0.1.21 的 `Workflow` 和 `WorkflowComponent` 串起三个节点：需求分析、用例规划、独立审查。工作流在 `.swarm-venv` 的子进程中运行，模型配置只经私有 stdin 传入。审查意见显示给验收人，不改动冻结的计划；审查节点回复格式不符时保留规则检查结果并提示人工核对。
- **MCP 工具**　`swarm.py` 用 FastMCP 提供 `acceptance_demo`、`acceptance_preview`、`acceptance_review`、`acceptance_revise`、`acceptance_supplement`、`acceptance_remember`、`acceptance_replay`。错误信息统一转成中文。
- **JiuwenSwarm 对话**　`tools/setup_jiuwenswarm.py` 在项目自己的 `.swarm-runtime` 中注册命令行用的 `jiuwen_acceptance` 服务和 `project-acceptance` 技能；`tools/web_mcp.py` 在 WorkSwarm 0.2.9 的本地连接器列表中注册 `jiuwen_acceptance_web`，网页会话在「扩展 → 连接器」中打开即可调用。

## 6. 模型配置

`planning.load_settings()` 读取 `.model.json`，环境变量 `JIUWEN_MODEL`、`JIUWEN_API_BASE`、`JIUWEN_API_KEY` 可以覆盖。默认使用 DeepSeek Flash 和 Chat Completions，请求一律走流式 SSE。模型地址必须是 HTTPS（loopback HTTP 例外），单次请求不超过 100 KB、响应不超过 2 MB。`model.json` 证据文件只记录调用指标，不含密钥。
