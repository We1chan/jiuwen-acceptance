# openJiuwen 生态使用与贡献说明

## 新增生态贡献和复用证据

- 12 月 15 日，Agentic Hub 接收了公开 Skill「验收用例漏检审查 · Jiuwen Acceptance」1.0.0，资产 ID 为 `9b35c24bc4c747a4bb60a80c725927f3`。12 月 15 日上传回执显示进入审核。12 月 16 日核查时，We1chan 的上传列表为空，原详情页提示未找到或不在当前账号下，公开市场未检索到该技能。未见审核结论，本报告只列源码复用及上传记录。可从[独立 Skill 源码](https://github.com/We1chan/jiuwen-acceptance/tree/main/ecosystem/agentic-hub/jiuwen-acceptance-reviewer)复用。无需安装验收工作台或填写密钥。
- 技能独立读取 Day.js、currency.js、Marked 的 6 份计划，原计划无告警。12 个逐一弱化断言的合成对照中，技能给出 6 个有效反例，另外 6 个涉及回显和 HTML，未提示。详见[明细](../docs/r4/reuse.json)。这是团队在外部项目计划上的自测，未统计第三方安装或使用量。
- [网页入口验证](../docs/r4/web.json)使用 WorkSwarm 0.2.9 的本地选择器、合并配置和 openJiuwen 的 stdio 客户端。七个工具均可发现，实跑看板从 4/5 到 5/5，摘要一致。命令行仍使用 YAML。网页会话需选中 `jiuwen_acceptance_web`，本次未通过聊天界面做端到端验证。
- [上游草稿 PR #15933](https://github.com/openJiuwen-ai/jiuwenswarm/pull/15933) 修复 MCP 状态文件中字符串开关在 TUI 和合并列表间解释不一致的问题，关联 [Issue #15007](https://github.com/openJiuwen-ai/jiuwenswarm/issues/15007)。新增 10 项测试，修复前 8 项失败，修复后 5 个相关文件共 107 项本地测试通过。该改动保留网页端按会话选择的行为。它与 12 月 4 日已合入的修复相互独立，尚未计入合入数。


**我们两个真厉害队　Jiuwen Acceptance　2026 年 12 月 15 日**

[源码仓库](https://github.com/We1chan/jiuwen-acceptance)　·　[项目验收技能](https://github.com/We1chan/jiuwen-acceptance/tree/main/skills/project-acceptance)　·　[JiuwenSwarm 修复 PR #14077](https://github.com/openJiuwen-ai/jiuwenswarm/pull/14077)

## 1. JiuwenSwarm 如何完成一次复验

用户在对话中要求先找出交付版的问题，再检查修复是否有效。JiuwenSwarm 从第一轮结果中提取运行编号，把它交给复验工具。工具查找原计划、检查摘要并重新启动看板。用户可以在报告中对照同一步的预期、截图与实测。

| 能力 | 具体接入 | 实测依据 |
| --- | --- | --- |
| JiuwenSwarm 命令行对话 | WorkSwarm 0.2.9 从 `config.yaml` 加载 `jiuwen_acceptance`，通过 stdio 调用 MCP 工具 | 录制时运行 `20261210T104534-3699f9150f`，复验 `20261210T104541-0b291503f3` |
| JiuwenSwarm 网页会话 | 2026 年 12 月 10 日的历史网页会话未加载该 MCP 注册项，改由 `project-acceptance` 技能引导执行项目的 `demo` 和 `replay` 命令 | 录制时运行 `20261210T104708-7b9582bcfe`，复验 `20261210T104715-7a987e3370` |
| openJiuwen agent-core | v0.4.0 直接使用 0.1.21 的 Workflow、WorkflowComponent、Session 和输入映射。分析输出传给规划器，规划结果和目标交给复核器 | [安装与配置脚本](https://github.com/We1chan/jiuwen-acceptance/blob/main/tools/setup_jiuwenswarm.py) |
| 模型与浏览器 | DeepSeek Flash 负责对话和自定义任务规划。Playwright 在本机执行检查，程序判断结果 | TodoMVC 初次成功运行调用规划模型 5 次，复用既有计划时调用 0 次 |

**12 月 15 日新增的端到端验证**　JiuwenSwarm 命令行在合成商店中依次调用 acceptance_preview、acceptance_review 和 acceptance_replay。运行 `20261215T032723-4b09caeac0` 的 Workflow 生成两条用例，运行 `20261215T032750-24d502140e` 的浏览器确认单本 12.50 元和双本满减 22.00 元。两次摘要均以 0dee242bcb 开头。规划器收到三次模型回复，执行器未调用模型。外层对话用量另计。看板复测编号为 `20261215T032819-2665b4de0c` 和 `20261215T032826-fed9959760`。

上表的两条看板录屏来自 12 月 10 日。两条看板路径的交付版都只有 R4 失败，复验均通过 5/5。四次计划的 SHA-256 均为 `1bf8f1587bf0c3416a06594aa64f19080c99b7119b22b3b722c7c91bfbca63a2`。内置看板用固定用例演示，JiuwenSwarm 对话仍会调用模型。第三方应用的五条用例由模型根据页面生成。

## 2. 可复用资产

团队将工作流写成 [project-acceptance 技能](https://github.com/We1chan/jiuwen-acceptance/blob/main/skills/project-acceptance/SKILL.md)，并实现[独立 MCP 服务](https://github.com/We1chan/jiuwen-acceptance/blob/main/acceptance_agent/swarm.py)。另提供 [acceptance-reviewer 技能](https://github.com/We1chan/jiuwen-acceptance/blob/main/skills/acceptance-reviewer/SKILL.md)。两项集成技能和服务随源码交付。另将漏检审查能力拆为独立 Skill 上传至 Agentic Hub。其他团队可以更换待测页面、需求及模型配置，继续使用同一套验收和复验接口。

| 工具 | 输入 | 使用者拿到什么 |
| --- | --- | --- |
| `acceptance_demo` | `variant` 取 `broken` 或 `fixed` | 看板验收结果、失败步骤、截图路径和运行编号 |
| `acceptance_preview` | 本机 `base_url`、`start_path` 和中文 `requirements` 数组 | 预览记录与计划摘要。按编号审阅 `runs/<id>/plan.json` 后决定是否执行 |
| `acceptance_review` | 归档编号 | 确定性检查、反例、建议编号和摘要 |
| `acceptance_revise` | 归档编号、原摘要、确认项 | 仅创建新草案，用户仍需确认执行 |
| `acceptance_supplement` | `run_id`、`sha256`、`key` | 保留原操作与检查，返回一条待确认的独立补测草案 |
| `acceptance_remember` | `run_id`、`sha256`、`key`，可选 `forget` | 记录用户确认的漏检，或取消本地提醒 |
| `acceptance_replay` | `run_id`，内置看板可选 `variant` | 来源编号、沿用的计划摘要、逐条结论及报告路径 |

**复用方式**　在源码根目录完成安装后，可将 `uv run --locked python -m acceptance_agent.swarm` 作为 stdio MCP 命令，工作目录设为源码根目录。已有的 JiuwenSwarm 实例可用 `tools/install_swarm_skill.py --skills-dir` 指定其技能目录。默认安装脚本会在独立的工作区中完成这两步。

**一次调用示例**　先向 `acceptance_demo` 传入 `{"variant":"broken"}`，再向 `acceptance_replay` 传入 `{"run_id":"第一次返回的 id","variant":"fixed"}`，实际调用时使用第一步返回的编号。将 `source_id` 与原编号比较，再比较 `plan_sha256`。对自定义项目先预览，执行前由验收人确认。工具不执行任意脚本，不支持跨站操作。

## 3. JiuwenSwarm 已合入的 MCP 兼容性修复

2026 年 12 月 4 日，JiuwenSwarm 通过 AtomGit !11582 将 We1chan 的修复合入 `develop`。[上游提交 67881149](https://github.com/openJiuwen-ai/jiuwenswarm/commit/67881149e37e6528991239ea6b3284eea6ae68ee)同时记录了作者、审阅者及 GitHub PR #14077。两个平台对应同一项贡献。

**问题**　手工删除最后一条服务配置后，YAML 文件可能只留下空的 `mcp.servers`。解析结果为 `None`，终端界面读取服务列表时会抛出 `TypeError`，已连接的服务也无法正常列出。这个问题影响需要查看或切换 MCP 服务的其他项目。

**改动**　We1chan 将两处配置读取统一到已有函数，只从列表中选取有效字典。缺失、留空、显式 null、空列表和标量都能安全处理。已连接的 `state.json` 条目仍参与合并，同名项仍优先使用已连接的记录。补丁包含中英文配置文档和 6 项新增回归测试。

**验证**　原基线有 3 项新测试触发相同异常。修复后，包含新增用例的 32 项定向测试通过，TUI 的 `command.mcp/list` 入口也能列出已连接的测试条目。对应提交的社区单测重跑记录显示 32,237 项通过、282 项跳过。社区后续自动审查给出 PASS。这些结果属于上游补丁，与本项目的 32 项回归测试分别统计。

| 可核实的记录 | 链接 |
| --- | --- |
| 缺陷报告 | [GitHub Issue #14076](https://github.com/openJiuwen-ai/jiuwenswarm/issues/14076) 和 [AtomGit Issue #7643](https://gitcode.com/openJiuwen/jiuwenswarm/issues/7643) |
| 同一项修复的两个评审入口 | [GitHub PR #14077](https://github.com/openJiuwen-ai/jiuwenswarm/pull/14077) 和 [AtomGit !11582](https://gitcode.com/openJiuwen/jiuwenswarm/merge_requests/11582) |
| 补丁与回归用例 | [提交 80c88332](https://github.com/We1chan/jiuwenswarm/commit/80c88332fc1a943cd600ff2ca1b8ca94428fd414) |
| 上游采纳 | [合入提交 67881149](https://github.com/openJiuwen-ai/jiuwenswarm/commit/67881149e37e6528991239ea6b3284eea6ae68ee)，可查看实际代码、测试及双语文档的改动 |
| 社区验证 | [单测报告](https://openjiuwen-ci.obs.cn-north-4.myhuaweicloud.com/jiuwenswarm/ut/11582/unit_test_report.html)、[CI 回写](https://github.com/openJiuwen-ai/jiuwenswarm/pull/14077#issuecomment-7347794595) 和 [自动审查](https://github.com/openJiuwen-ai/jiuwenswarm/pull/14077#issuecomment-7347834093) |

### 12 月 13 日复核

[上游 develop 的复测版本 1064742c](https://github.com/openJiuwen-ai/jiuwenswarm/tree/1064742c80ea3554e196808c6b77df20a8b968b2)包含上述合入提交。原补丁和上游提交对 4 个文件做了相同改动，共新增 65 行，删除 8 行。[同步后的来源分支提交](https://github.com/We1chan/jiuwenswarm/commit/4aaa673a235af692bee60b0d3c6e7adb0999bc8d)保留了上游新增的默认 MCP 装载和开关解析逻辑，文件树与该复测版本一致。GitHub PR 在同步后显示 0 个差异文件，原始改动可直接查看上表中的合入提交。

- 在 Windows、Python 3.12.13 和上游 `uv.lock` 锁定的依赖环境中，**204 项测试全部通过**，包括原有 32 项定向用例和 172 项扩展用例。覆盖配置读取、缓存、内置包、状态合并、列表与命令处理和新会话默认加载的 MCP 服务。
- 另以临时 YAML 和 `state.json` 通过终端的 `command.mcp/list` 入口核对缺失、留空、显式 null、空列表、标量与混合列表六种情况。已连接服务保持可见，同名服务以已连接记录为准，配置与状态文件均未改变。
- 以上为上游代码的本机复测。历史社区 CI、本次定向复测和 Jiuwen Acceptance v0.5.0 自身的 35 项回归测试分别统计。

<details>
<summary>复现 204 项上游测试</summary>

在 JiuwenSwarm 仓库的 `1064742c` 版本根目录下运行，使用默认数据目录布局。此命令不需要模型密钥。

```powershell
uv sync --frozen --no-install-project --python 3.12
$cases = @(
  'tests/unit_tests/common/test_mcp_config_yaml.py'
  'tests/unit_tests/common/test_config_parse_cache.py'
  'tests/unit_tests/common/test_ensure_mcp_builtins.py'
  'tests/unit_tests/common/test_config_string_boolean_boundaries.py'
  'tests/unit_tests/common/test_mcp_builtins_e2e.py'
  'tests/unit_tests/agentserver/mcp/test_mcp_servers_merge.py'
  'tests/unit_tests/agentserver/mcp/test_mcp_state_store.py'
  'tests/unit_tests/agentserver/mcp/test_mcp_list_query.py'
  'tests/unit_tests/agentserver/mcp/test_command_mcp_handler.py'
  'tests/unit_tests/agentserver/mcp/test_mcp_config_by_names.py'
  'tests/unit_tests/agentserver/mcp/test_mcp_config_placeholder.py'
  'tests/unit_tests/server/extensions/test_session_equipment_defaults.py'
)
uv run --no-sync python -m pytest --no-cov @cases
```

</details>

本项目的演示环境使用 WorkSwarm 0.2.9。网页会话的 MCP 加载差异与这里的空列表问题是两个独立现象。
