# Jiuwen Acceptance

Jiuwen Acceptance 是一个面向本机 Web 项目的验收智能体。验收方用中文逐条写出需求，开发方可以在修复后复用同一份计划。

[部署与体验](docs/deployment.md)　·　[架构图](docs/architecture.md)　·　[技术方案](docs/technical_solution.md)　·　[生态使用与贡献](ecosystem/ecosystem_report.md)　·　[JiuwenSwarm PR #14077](https://github.com/openJiuwen-ai/jiuwenswarm/pull/14077)　·　[上游合入记录](https://github.com/openJiuwen-ai/jiuwenswarm/commit/67881149e37e6528991239ea6b3284eea6ae68ee)

[在线体验计数、金额和支付状态的漏检](https://jiuwen-acceptance-lab.we1chan.chatgpt.site)　[三组历史修复和模型成本实测](docs/r4/results.md)　[独立审查 Skill](ecosystem/agentic-hub/jiuwen-acceptance-reviewer/SKILL.md)

在线版在浏览器中运行合成样例，可以看到包含检查为什么放过错误结果、补充检查后为什么失败，再按同一摘要复验。在线版无需安装或密钥，不读取用户项目，也不调用模型。验收真实本地项目请安装工作台。

## v0.5.0 的诊断与补测

工作台把定位异常、用例预期冲突和产品行为差异分开提示。选择一条补测建议后，系统保留原用例的操作与检查，另外生成一个带新断言的待审用例。例如，回车提交后输入框是否应该清空，需要由业务方确认。预览不会重做操作。执行补测会重做原步骤，请使用可重复操作的测试数据。

用户可在有实际差异的通过项上点击「确认是漏检并记住」。再次审查相同目标、定位器和期望值时会出现提示，点击「已记住此项，取消提醒」即可清除。`runs/.review-history` 只以摘要命名空文件，不保留字段明文。历史提醒不会修改计划或改变判定。

## 一分钟复现一次漏检

安装后启动 `start-acceptance.cmd`，点击 **试一次漏检实验**。程序在内存中替换 TodoMVC 计数显示，0 项变成 10 项。原计划仍然通过 5/5，因为 `10 items left` 包含 `0 items left`。这是受控注错，TodoMVC 原文件保持不变。

1. 在需求矩阵查看 R2 第 6 步的实测字段。只勾选该步的完整文本匹配，然后点击「另存为待审计划」。
2. 核对新计划后点击「执行此计划」。页面未变，结果为 4/5。展开 R2 查看截图或导出 Markdown 缺陷单。单独使用缺陷单时，截图位于同一份证据包的 evidence 目录。
3. 点击「在原版复验」。计划摘要不变，结果恢复 5/5。全程无模型调用。

工作台实时显示每一步完成后的浏览器截图。每条需求对应哪些断言、为何提示风险、实际取值与预期有何差异，都可以在矩阵里追溯。模型复核意见只供人判断。详见[对照实验和复现命令](docs/benchmark.md)。

## 工作方式

1. 规划模型把每条需求转成一份可审阅的验收计划；
2. 本机真实浏览器逐步执行计划，每条需求给出"通过 / 未通过 / 执行异常 / 未执行"的结论；
3. 结果附带截图、Playwright 执行轨迹和 SHA-256 清单；
4. 开发方修复后，用同一份计划一键复验，前后结果可以直接对比。

模型可以参与需求分析、用例规划和独立复核，结论完全来自浏览器的实际观察。它可以在 JiuwenSwarm 对话中通过 MCP 工具调用，也可以通过本地工作台或命令行使用。

当前版本为 v0.4.0，运行环境为 Windows 10/11 和 Python 3.12。

![计数反例的需求矩阵](docs/images/review.png)

## 快速体验（不需要 API Key）

1. 安装 [uv](https://docs.astral.sh/uv/getting-started/installation/)，然后双击 `install-acceptance.cmd`。它会安装锁定版本的依赖和 Chromium，并运行一次环境检查。如果 Chromium 下载失败，会自动改用系统自带的 Microsoft Edge。
2. 双击 `start-acceptance.cmd`，浏览器会打开工作台 [127.0.0.1:8767](http://127.0.0.1:8767/)。
3. 保持「示例看板 · 交付版」，点击「开始验收」。内置的任务看板有一处预置缺陷：刷新页面后任务会丢失。验收结果应为 4 条通过、1 条未通过，未通过的是 R4，失败步骤附有预期、实测和截图。
4. 点击「在修复版复验」。工作台会用同一份计划在修复版上执行，结果应为 5 条全部通过，并显示"R4 未通过 → 通过"。

## 在 JiuwenSwarm 中使用（需要 DeepSeek API Key）

1. 双击 `install-jiuwenswarm.cmd`：安装 WorkSwarm 0.2.9，生成本项目专用的 JiuwenSwarm 配置，把规划模型设为 DeepSeek `deepseek-flash`（Chat Completions API），并注册验收技能和 MCP 服务。
2. 双击 `configure-deepseek.cmd`：在带遮罩和字符计数的窗口中输入 API Key。密钥先通过官方接口验证，再保存到本机的 `.model.json`，不会写进代码或运行记录。
3. 双击 `start-jiuwenswarm.cmd`，等 [JiuwenSwarm](http://localhost:5173/) 页面打开约半分钟，服务就绪后，可以用下面两种方式演练：
   - **命令行对话，调用 MCP 工具：**双击 `demo-jiuwenswarm.cmd`。它通过 JiuwenSwarm 的命令行对话通道发出演练请求，终端里会显示 `mcp_jiuwen_acceptance_acceptance_demo` 和 `mcp_jiuwen_acceptance_acceptance_replay` 的调用过程，最后给出失败项、修复版通过数、两次运行编号和计划摘要的比对结果。
   - **网页对话** 在会话的 MCP 列表中选择 `jiuwen_acceptance_web`，再输入下面这段话，智能体会按 `project-acceptance` 技能说明执行同样的验收和复验：

     > 请使用 project-acceptance 技能完成一次复赛演练：先验收内置任务看板的交付版，拿到运行编号后，用同一份计划在修复版上复验。按实际结果告诉我交付版的失败项、修复版通过数、两次运行编号，以及两次的计划哈希是否相同。

WorkSwarm 0.2.9 网页会话按会话选择 MCP，命令行沿用 YAML 配置。网页工具未出现时可用技能中的本机命令。旧版录屏展示的是命令行对话路径。网页服务的自检见[部署说明](docs/deployment.md)。

两个入口共用七个 stdio MCP 工具。

| 工具 | 作用 |
| --- | --- |
| `acceptance_demo` | 验收内置任务看板，`broken` 为交付版，`fixed` 为修复版，不调用模型 |
| `acceptance_preview` | 观察用户指定的本机项目，按中文需求生成待审阅的计划 |
| `acceptance_review` | 读取归档的需求矩阵、反例、建议编号和 SHA-256 |
| `acceptance_revise` | 根据用户勾选的建议及原摘要另存待审计划，不执行 |
| `acceptance_supplement` | 校验原摘要和候选编号，单独生成一条待确认的补测用例 |
| `acceptance_remember` | 经用户确认后在本机记住漏检，或取消提醒 |
| `acceptance_replay` | 按运行编号执行已审阅的计划，或在修复后用同一计划复验 |

另有独立的 [计划审查技能](skills/acceptance-reviewer/SKILL.md) 和 [验收技能](skills/project-acceptance/SKILL.md)。如果要接入已有的 JiuwenSwarm 实例，可以导入这个技能目录，并添加 stdio MCP 命令 `uv run --locked python -m acceptance_agent.swarm`，工作目录设为项目根目录。

## openJiuwen 联合审查

安装 JiuwenSwarm 后，在「本地项目」勾选联合审查，或给命令行 agent 加 `--workflow --plan-only`。openJiuwen Workflow 直接调度需求分析、用例规划和独立审查组件。各组件使用同一个配置模型，通常增加两次调用。探索与重试共用 8 次上限。审查意见不会自动改变浏览器操作。

启动 JiuwenSwarm 后，可在项目根目录运行以下命令。它会创建临时合成订单页面，让命令行智能体通过 MCP 完成规划、检查和执行。会使用已配置的模型，涉及模拟下单的测试夹具没有真实支付接口。

~~~powershell
.\.swarm-venv\Scripts\python.exe -X utf8 tools\workflow_demo.py
~~~

## 验收自己的项目

先在本机启动要验收的 Web 项目，再配置规划模型。可以双击 `setup-model.cmd` 填写兼容 Chat Completions 的模型服务，也可以设置环境变量 `JIUWEN_MODEL`、`JIUWEN_API_BASE`、`JIUWEN_API_KEY`。运行过 `configure-deepseek.cmd` 的话，DeepSeek 已经配置好了。

在工作台切到「本地项目」，填写项目地址、页面路径，再每行写一条需求，点击「生成验收计划」。核对计划中的每一步后，点击「执行此计划」。修复问题后，点击「原样复验」。

如果页面上的控件要在新增数据后才会出现，可以打开「探索动态控件」。探索时会真实填入测试样本并点击，请只对测试项目和测试数据使用。

## 第三方样本：TodoMVC

`samples/todomvc/` 是未修改的 TodoMVC 官方示例（MIT 许可），用来检验规划器在没见过的应用上的表现。实测结果如下：

- 正常版上，模型规划的 5 条需求全部通过；
- 在只改了一行的缺陷副本上，同一份计划准确指出了 R4，其余 4 条全部通过，没有误报。

复现步骤见 `samples/README.md`，结果和迭代过程见 `docs/validation-todomvc.md`。

## 实测记录

12 月 15 日的 v0.4.0 录屏和命令行对话可按以下编号在评审包中复核。两组实验分别见[对照实验说明](docs/benchmark.md)。

| 运行编号 | 对应操作 | 结果 |
| --- | --- | --- |
| 20261215T032855-1f6ab835c9 | 计数注错，原始子串匹配 | 5/5，漏检 |
| 20261215T032909-f190ba7068 | R2 第 6 步改为完整匹配 | 新计划待审 |
| 20261215T032911-fbcb6d1318 | 同一故障页，执行新计划 | 4/5，R2 失败 |
| 20261215T032927-9fd6cd1a1d | 正常页，复用新计划 | 5/5 |
| 20261215T032723-4b09caeac0 | JiuwenSwarm 通过 MCP 联合规划 | 2 条，3 次规划器调用 |
| 20261215T032750-24d502140e | MCP 执行模拟订单用例 | 2/2 |

### 历史记录

下表列出 11 月至 12 月 10 日的 11 次运行。评审包收录这 11 次运行，用于追溯录屏、答辩截图和历史规划。仓库不包含运行数据。自己运行时，证据写入本机 `runs/`，还会包含完整的 Playwright Trace。

| 运行编号 | 内容 | 结果 |
| --- | --- | --- |
| `20261127T132850-b5b73cdb47` | JiuwenSwarm 调用 `acceptance_demo`，交付版 | 4 / 1 / 0，R4 未通过 |
| `20261127T132901-9a20201e42` | JiuwenSwarm 调用 `acceptance_replay`，修复版 | 5 / 0 / 0，计划哈希与上一行相同 |
| `20261127T135151-9a03c6acd1` | JiuwenSwarm 网页对话按技能运行 `demo`，交付版 | 4 / 1 / 0，R4 未通过 |
| `20261127T135206-8719e9e9f2` | JiuwenSwarm 网页对话按技能运行 `replay`，修复版 | 5 / 0 / 0，计划哈希与上一行相同 |
| `20261126T165935-fceacbd6dc` | TodoMVC 正常版：探索、DeepSeek 规划并执行 | 5 / 0 / 0 |
| `20261126T170127-114f295604` | 同一计划在 TodoMVC 缺陷副本上复验 | 4 / 1 / 0，R4 未通过 |
| `20261126T170132-c78e33470c` | 同一计划在 TodoMVC 正常版上复验 | 5 / 0 / 0 |
| `20261210T104534-3699f9150f` | 录制演示视频：JiuwenSwarm 命令行对话调用 `acceptance_demo`，交付版 | 4 / 1 / 0，R4 未通过 |
| `20261210T104541-0b291503f3` | 录制演示视频：JiuwenSwarm 命令行对话调用 `acceptance_replay`，修复版 | 5 / 0 / 0，计划哈希与上一行相同 |
| `20261210T104708-7b9582bcfe` | 录制演示视频：JiuwenSwarm 网页对话按技能运行 `demo`，交付版 | 4 / 1 / 0，R4 未通过 |
| `20261210T104715-7a987e3370` | 录制演示视频：JiuwenSwarm 网页对话按技能运行 `replay`，修复版 | 5 / 0 / 0，计划哈希与上一行相同 |

结果按"通过 / 未通过 / 异常"列出。核对任意一个运行目录：

```powershell
uv run --locked python -m acceptance_agent verify runs\<本次运行编号>
```

## 命令行

```powershell
uv run --locked python -m acceptance_agent doctor
uv run --locked python -m acceptance_agent demo --variant broken
uv run --locked python -m acceptance_agent agent --base-url http://127.0.0.1:3000 --requirements req.txt --plan-only
uv run --locked python -m acceptance_agent replay <运行编号> [--variant fixed]
uv run --locked python -m acceptance_agent run --plan runs\<运行编号>\plan.json --base-url http://127.0.0.1:3000
uv run --locked python -m acceptance_agent verify runs\<运行编号>
```

`replay` 按运行编号原样复验已归档的计划：内置看板的运行可以用 `--variant fixed` 切到修复版，自定义项目沿用原运行记录的地址。如果计划文件被改过，`replay` 会拒绝执行。`run` 用于在另一个地址执行一份计划文件。

常用参数：

- `--start-path`：页面路径；
- `--explore`：启用有限探索；
- `--headed`：显示执行验收的浏览器窗口。

退出码：0 表示通过或计划已生成，1 表示有断言未通过，2 表示执行、配置或时间预算异常。

## 能力边界与数据安全

- **访问范围：**只验收本机已启动的 loopback HTTP 项目。浏览器只能访问同源地址，跨站请求、跨源重定向和 WebSocket 都会被拦截。每个用例在全新的浏览器上下文中执行。
- **操作范围：**支持填写、点击、勾选、下拉选择、有限按键和刷新，以及文本、数量、值、状态和属性断言。不操作登录、支付、上传和敏感输入控件。
- **模型的权限：**模型只能引用观察到的控件编号，生成受限的操作和断言数据，不能写任意选择器或脚本。计划要先通过程序校验才会执行，校验不通过会把原因反馈给模型重试一次。
- **数据外发：**需求、页面文字和控件摘要会发送到配置的模型服务。密码等私密输入在摘要和截图中都会被遮盖，API Key 不会进入计划、报告或统计数据。
- **副作用：**验收会真实操作目标项目，浏览器上下文隔离不会回滚后端数据，请使用测试项目和测试数据。
- **结论的局限：**每条需求都对应一个用例，所以不会整条漏掉；但这不能证明计划覆盖了需求的所有细节，关键结论请结合计划和截图审阅。

## 开发与测试

```powershell
uv run --locked python -m unittest discover -s tests -v
```

如需验证工作台的连续运行，可执行 `uv run --locked python tools/check_stability.py`。同一进程每 5 分钟接收一轮验收和复验，在第 30 分钟完成最后一轮。事件日志和证据写入 `runs/stability-*/`。

2026 年 12 月 15 日对 v0.4.0 开发版的看板路径进行了连续运行检查。同一工作台进程运行 1,810.45 秒，完成 120 次主页探测与 7 轮验收、复验。交付版每轮仅 R4 未通过，修复版每轮均为 5/5。之后调整了显示、演示服务器和导出。最终运行代码在本机工作目录和 GitHub 独立克隆中分别完成回归。未测试多用户并发。

35 项回归测试覆盖以下方面，全部在本机运行，不需要模型密钥：

- 看板在真实浏览器中的失败与复验，以及命令行 `replay`；
- 同源边界和代理拦截；
- 模拟模型的流式回复、两轮探索和格式错误重试；
- 工作台的 API 与前端端到端流程；
- 证据哈希、报告转义和打包检查。

`acceptance_agent/` 包含执行器与工作台，`tools/` 包含 JiuwenSwarm 安装与启动脚本。`tools/package_submission.py` 供团队整理另行保存的评审材料使用，运行项目时无需打包。

## 版本说明

初赛材料对应的是 v0.2.3。v0.4.0 的实测另见对照实验说明。旧版网页会话和原始规划作为历史样本。v0.2.3 在 MDN 示例和 IT-Tools 上的实测属于历史数据，本版本没有重新测试。

## 第三方来源

- 任务看板是本项目自行编写的示例应用，"交付版"的缺陷是为演示主动注入的。
- TodoMVC：[tastejs/todomvc](https://github.com/tastejs/todomvc)，提交 `ff43b02e`，MIT 许可，原文见 `samples/todomvc/LICENSE.md`。
- JiuwenSwarm 以 WorkSwarm 0.2.9 安装，基于 openJiuwen agent-core 0.1.21，Apache-2.0 许可。本项目通过公开的技能目录和 stdio MCP 接入，不属于本项目自研的组件。

- 订单样例使用 cart-localstorage 1.1.5，见 [ISC 声明](samples/shop/NOTICE.md)。检索适配器仅操作临时合成文本，仓库不包含 SeekFolio 源码。
