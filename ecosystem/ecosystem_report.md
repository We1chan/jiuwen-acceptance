# openJiuwen 生态使用与贡献说明

我们两个真厉害队 · Jiuwen Acceptance v0.5.1 · 2026 年 12 月 23 日核对

本文分两部分：我们怎样**使用** openJiuwen 生态（第 1、2 节），以及我们为生态**贡献**了什么（第 3 节）。所有运行编号都来自 2026 年 12 月 20 日在最终提交上的实测，复赛包的 `docs/evidence/` 中有对应的报告（PDF，含步骤和截图）。

## 1. 使用了哪些 openJiuwen 能力

| 能力 | 版本 | 在项目中做什么 | 代码 |
| --- | --- | --- | --- |
| openJiuwen agent-core Workflow | 0.1.21 | 联合审查：`需求分析 → 用例规划 → 独立审查` 三个 `WorkflowComponent`，用输入映射把分析结果传给规划器、把计划和目标交给审查员 | `acceptance_agent/workflow.py` |
| openJiuwen stdio MCP 客户端 | 0.1.21 | 自检脚本用它连接网页连接器，列出 7 个工具并实跑 | `tools/web_mcp.py` |
| JiuwenSwarm（WorkSwarm） | 0.2.9 | 命令行和网页对话中调用验收工具；项目自带独立的运行目录，不影响其他实例 | `tools/setup_jiuwenswarm.py` |
| JiuwenSwarm 技能 | — | `project-acceptance`（引导对话完成验收和复验）、`acceptance-reviewer`（审阅计划） | `skills/` |

联合审查是可选的。它多花 2 次模型调用，换来一份写明「应看到什么、应排除什么」的分析和一份独立审查意见。审查意见只展示给验收人，不会改动冻结的计划；审查节点回复不合格时，工作流保留规则检查结果并提示人工核对，计划照常可用。

## 2. 在 JiuwenSwarm 中实测

三条接入路径都在 12 月 20 日、同一份代码上跑通。

| 路径 | 用户说了什么 | 工具调用 | 运行编号 | 结果 |
| --- | --- | --- | --- | --- |
| 命令行对话 | 验收看板交付版，再在修复版复验 | `acceptance_demo` → `acceptance_replay` | `20261220T135619-b68b9d6973` → `20261220T135629-050c1004a0` | 4/5（R4 失败）→ 5/5，计划摘要均为 `1bf8f1587bf0…` |
| 命令行对话 | 用联合审查规划文具店的两条需求，审阅后执行 | `acceptance_preview(workflow=true)` → `acceptance_review` → `acceptance_replay` | `20261220T135644-e7dace422f` → `20261220T135702-d16ca76852` | 3 次模型调用生成计划，执行 2/2，摘要 `9f2262cf1ff2…` 一致 |
| 网页对话 | 同上，在「扩展 → 连接器」中打开 `jiuwen_acceptance_web` | `acceptance_preview(workflow=true)` → `acceptance_replay` | `20261220T134840-c2c12b37c6` → `20261220T134857-26a05aacde` | 执行 2/2，摘要一致；演示视频中的 JiuwenSwarm 对话就是这一次 |
| 连接器自检 | （脚本）`tools/web_mcp.py --demo` | openJiuwen stdio 客户端列出 7 个工具并调用 | `20261220T135714-f8aab0d79f` → `20261220T135721-ad544c118a` | 4/5 → 5/5，摘要一致 |

12 月 22 日又用同一份程序在对话里验收了真实开源项目 Grocy 4.5.0，网页和命令行都是 2/4，查出的是同样两条，回复里说明了本来应该是什么、实际是什么、对使用者有什么影响：

| 路径 | 工具调用 | 运行编号 |
| --- | --- | --- |
| 命令行对话 | `acceptance_preview(workflow=true)` → `acceptance_replay` | `20261222T085253-8c44b04f57` → `20261222T085342-20683db410` |
| 网页对话 | `acceptance_preview` → `acceptance_replay` | `20261222T090221-8ad15edb9b` → `20261222T090236-998016eb4d` |

网页对话要先在输入框左侧「+ → 扩展 → 连接器」里打开 `jiuwen_acceptance_web`。没打开时对话里找不到这些工具，我们第一次就遇到了。经过见 `docs/validation-grocy.md`。

网页对话里另有一次重录（`20261220T135005-aea731ce29` → `20261220T135022-2bd43faec6`），同样 2/2。两次模型给出的计划不同（摘要 `9f2262cf…` 与 `09156e32…`），说明对话层面的规划有随机性，而每一份计划一旦冻结，执行和复验都是确定的。

命令行对话中，JiuwenSwarm 还主动对照了工作流的审查意见：R2 没有核对「加两本后数量为 2 件」。它没有自行改计划，而是提示可以调用 `acceptance_supplement` 或 `acceptance_revise` 生成待审草案。这正是我们希望的人机分工。

## 3. 生态贡献

### 3.1 JiuwenSwarm 上游修复（已合入）

| 项 | 内容 |
| --- | --- |
| 问题 | 手工删掉最后一条 MCP 服务后，`config.yaml` 可能只剩一个空的 `mcp.servers`。解析结果为 `None`，终端界面列出服务时抛 `TypeError`，已连接的服务也看不到 |
| 改动 | 两处配置读取统一走已有的安全函数，只接受列表里的字典；缺失、留空、`null`、空列表、标量都能安全处理；附中英文文档和 6 项回归测试 |
| 记录 | [Issue #14076](https://github.com/openJiuwen-ai/jiuwenswarm/issues/14076) · [GitHub PR #14077](https://github.com/openJiuwen-ai/jiuwenswarm/pull/14077) · AtomGit !11582 |
| 状态 | 2026-12-04 经 AtomGit 合入 `develop`，上游提交 [67881149](https://github.com/openJiuwen-ai/jiuwenswarm/commit/67881149e37e6528991239ea6b3284eea6ae68ee)，作者 We1chan |

12 月 20 日复核：通过 GitHub API 比较 `67881149...develop`，结果为 `ahead`（develop 在其后又有 505 个提交、落后 0 个），说明该提交仍在 develop 历史中。GitHub 上的 PR #14077 是镜像入口，状态仍显示 Open，但与合入提交是同一项改动，只计一次。

### 3.2 JiuwenSwarm 上游修复（待评审）

| 项 | 内容 |
| --- | --- |
| 问题 | MCP 状态文件里字符串形式的 `enabled`（如 `"false"`）在两条读取路径上解释相反：合并条目把 `"false"` 当成启用，终端列表又把 `"true"` 排除 |
| 改动 | 两条路径统一复用项目已有的 `coerce_config_bool`，解析失败时按未启用处理 |
| 记录 | [PR #15933](https://github.com/openJiuwen-ai/jiuwenswarm/pull/15933) · [GitCode !12615](https://gitcode.com/openJiuwen/jiuwenswarm/merge_requests/12615)，关联 [Issue #15007](https://github.com/openJiuwen-ai/jiuwenswarm/issues/15007) |
| 状态 | 12 月 22 日由草案转为待评审，12 月 23 日查询尚未合入；社区 CI 全部通过（带 `ci-successful` 标签），机器人代码审查结论为「未发现问题」 |

### 3.3 Agentic Hub 技能（已上架）

我们把项目里的「漏检审查」拆成一个不依赖主项目的独立技能：**验收用例漏检审查 · Jiuwen Acceptance**（包名 `jiuwen-acceptance-reviewer`，1.0.0）。它只读本地 JSON 计划，用 Python 标准库找出「子串检查会放过错误值」的断言，并给出具体反例。

- 源码：[`ecosystem/agentic-hub/jiuwen-acceptance-reviewer/`](https://github.com/We1chan/jiuwen-acceptance/tree/main/ecosystem/agentic-hub/jiuwen-acceptance-reviewer)，离线测试 `ecosystem/agentic-hub/test_reviewer.py` 5/5 通过。
- 公开页面：[Agentic Hub 技能详情](https://agentichub.openjiuwen.com/skills/9b35c24bc4c747a4bb60a80c725927f3)，2026-12-15 上传，12 月 23 日核对时已在公开市场上架，版本 v1.0.0，搜索「jiuwen-acceptance」可以找到。

**在外部计划上自测**　用历史发行版实验在最终提交上新生成的 6 份计划（Day.js、currency.js、Marked 各两份）检验技能：原计划 12 条用例全部正常解析，没有误报。再逐一把每条用例最后的完整匹配改成包含检查，得到 12 个合成对照。技能给出 6 个有效反例：`2024 → 12024` 两次、`0.00 → 10.00` 两次、`3.34 → 13.34` 两次。另外 6 个没有提示，分别是与输入相同的回显值 `Y`（两次）和 HTML 片段（四次）。这些是技能刻意跳过的情形。这是团队自测，不代表第三方使用量。

### 3.4 Agentic Hub 插件（审核中）

技能要等用户想起来才会用。我们又做了一个 JiuwenSwarm 插件 **验收漏检检查**（包名 `jiuwen-acceptance-guard`，1.0.0），让智能体在测试跑通时自己去查漏检。

| 组件 | 名称 | 作用 |
| --- | --- | --- |
| 工具 | `check_test_gaps` | 读取 Python、JavaScript、TypeScript 测试文件或文字用例，找出页面出错时仍会通过的检查，并给出反例 |
| 规则（Rail） | `PassedTestsRail` | 测试命令全部通过时，在结果后面附一句提醒：先查漏检，再向用户汇报 |
| 技能 | `acceptance-gap-review` | 指导智能体排除误报、解释原因、给出最小改动 |

插件只读文件，不联网，不运行测试，不需要密钥，也不依赖主项目。

- 源码：[`ecosystem/agentic-hub/jiuwen-acceptance-guard/`](https://github.com/We1chan/jiuwen-acceptance/tree/main/ecosystem/agentic-hub/jiuwen-acceptance-guard)，离线测试 `ecosystem/agentic-hub/test_guard_plugin.py` 11/11 通过。
- 官方校验：JiuwenSwarm 自带的插件校验（格式、静态、真实热加载）全部通过，0 个错误，0 个警告。
- 状态：2026-12-23 上传到 Agentic Hub，资产 ID `1293ff7493a24bb48d3f1cb97aac1fd3`，当日状态为「审核中」。

**在 JiuwenSwarm 对话中实测**（12 月 23 日，`deepseek-flash`）　演示项目有 3 条测试，全部通过，但有 3 处可能漏检：金额只查「包含 22.00 元」、刷新后没有再检查、备注只查「包含可用券」。对智能体只说「运行单元测试，告诉我结果」：

| | 次数 | 汇报内容 |
| --- | --- | --- |
| 选中插件 | 3 | 3 次都主动调用 `check_test_gaps`，每次都指出全部 3 处 |
| 不选插件 | 3 | 3 次都只报告「全部通过」 |

网页对话中也用插件自带的示例提问试过一次，正常调用并给出反例 `122.00 元`。对话原文见复赛包 `docs/evidence/records.pdf` 的 `plugin-chat.txt` 一节，演示项目在 `ecosystem/agentic-hub/guard-demo/`。

**误报情况**　用它扫描本机已安装的第三方 Python 包自带的 1,787 个测试文件、约 3.9 万条测试，共 29 条提示，都是只查「包含某个数字」的断言。这些项目里没有浏览器测试，所以没有检验「操作后缺少检查」这条规则。JavaScript 和 TypeScript 目前只查文本包含。样本很小，次数很少，只说明插件能用，不代表普遍效果。

### 3.5 可复用的接口

任何支持 stdio MCP 的智能体都可以把 `uv run --locked python -m acceptance_agent.swarm --project-root <源码目录>` 当作工具服务：

| 工具 | 作用 |
| --- | --- |
| `acceptance_preview` | 本机页面 + 中文需求 → 待审计划（可选 `workflow`、`explore`） |
| `acceptance_review` | 只读审查：断言矩阵、子串反例、可采纳项 |
| `acceptance_revise` | 采纳选中的修订，另存为新草案 |
| `acceptance_supplement` | 为一个风险生成独立补测草案，原计划不动 |
| `acceptance_remember` | 记住（或忘记）已确认的漏检字段 |
| `acceptance_replay` | 按运行编号原样复验，内置示例可切换版本 |
| `acceptance_demo` | 内置看板示例，无需模型 |

所有工具都不执行任意脚本，不访问非本机站点，错误信息为中文。
