# openJiuwen 生态使用与贡献说明

**我们两个真厉害队　Jiuwen Acceptance　2026 年 12 月 13 日**

[源码仓库](https://github.com/We1chan/jiuwen-acceptance)　·　[项目验收技能](https://github.com/We1chan/jiuwen-acceptance/tree/main/skills/project-acceptance)　·　[JiuwenSwarm 修复 PR #14077](https://github.com/openJiuwen-ai/jiuwenswarm/pull/14077)

## 1. JiuwenSwarm 如何完成一次复验

用户在对话中要求先找出交付版的问题，再检查修复是否有效。JiuwenSwarm 从第一轮结果中提取运行编号，把它交给复验工具。工具查找原计划、检查摘要并重新启动看板。用户可以在报告中对照同一步的预期、截图与实测。

| 能力 | 具体接入 | 实测依据 |
| --- | --- | --- |
| JiuwenSwarm 命令行对话 | WorkSwarm 0.2.9 从 `config.yaml` 加载 `jiuwen_acceptance`，通过 stdio 调用 MCP 工具 | 录制时运行 `20261210T104534-3699f9150f`，复验 `20261210T104541-0b291503f3` |
| JiuwenSwarm 网页会话 | 本次测试的网页会话未加载该 MCP 注册项，改由 `project-acceptance` 技能引导执行项目的 `demo` 和 `replay` 命令 | 录制时运行 `20261210T104708-7b9582bcfe`，复验 `20261210T104715-7a987e3370` |
| openJiuwen agent-core | 实测环境由 WorkSwarm 间接使用 0.1.21 版的模型客户端和工具调度能力。应用层调用 JiuwenSwarm 公开接口 | [安装与配置脚本](https://github.com/We1chan/jiuwen-acceptance/blob/main/tools/setup_jiuwenswarm.py) |
| 模型与浏览器 | DeepSeek Flash 负责对话和自定义任务规划。Playwright 在本机执行检查，程序判断结果 | TodoMVC 初次成功运行调用规划模型 5 次，复用既有计划时调用 0 次 |

两条看板路径的交付版都只有 R4 失败，复验均通过 5/5。四次计划的 SHA-256 均为 `1bf8f1587bf0c3416a06594aa64f19080c99b7119b22b3b722c7c91bfbca63a2`。内置看板用固定用例演示，JiuwenSwarm 对话仍会调用模型。第三方应用的五条用例由模型根据页面生成。

## 2. 可复用资产

团队将工作流写成 [project-acceptance 技能](https://github.com/We1chan/jiuwen-acceptance/blob/main/skills/project-acceptance/SKILL.md)，并实现[独立 MCP 服务](https://github.com/We1chan/jiuwen-acceptance/blob/main/acceptance_agent/swarm.py)。两个组件随项目源码公开，尚未在 Agentic Hub 单独上架。其他团队可以更换待测页面、需求及模型配置，继续使用同一套验收和复验接口。

| 工具 | 输入 | 使用者拿到什么 |
| --- | --- | --- |
| `acceptance_demo` | `variant` 取 `broken` 或 `fixed` | 看板验收结果、失败步骤、截图路径和运行编号 |
| `acceptance_preview` | 本机 `base_url`、`start_path` 和中文 `requirements` 数组 | 预览记录与计划摘要。按编号审阅 `runs/<id>/plan.json` 后决定是否执行 |
| `acceptance_replay` | `run_id`，内置看板可选 `variant` | 来源编号、沿用的计划摘要、逐条结论及报告路径 |

**复用方式**　在源码根目录完成安装后，可将 `uv run --locked python -m acceptance_agent.swarm` 作为 stdio MCP 命令，工作目录设为源码根目录。已有的 JiuwenSwarm 实例可用 `tools/install_swarm_skill.py --skills-dir` 指定其技能目录。默认安装脚本会在独立的工作区中完成这两步。

**一次调用示例**　先向 `acceptance_demo` 传入 `{"variant":"broken"}`，再向 `acceptance_replay` 传入 `{"run_id":"第一次返回的 id","variant":"fixed"}`，实际调用时使用第一步返回的编号。将 `source_id` 与原编号比较，再比较 `plan_sha256`。对自定义项目先预览，执行前由验收人确认。工具不执行任意脚本，不支持跨站操作。

## 3. 向 JiuwenSwarm 提交的 MCP 兼容性修复

**问题**　手工删除最后一条服务配置后，YAML 文件可能只留下空的 `mcp.servers`。解析结果为 `None`，终端界面读取服务列表时会抛出 `TypeError`，已连接的服务也无法正常列出。这个问题影响需要查看或切换 MCP 服务的其他项目。

**改动**　We1chan 将两处配置读取统一到已有函数，只从列表中选取有效字典。缺失、留空、显式 null、空列表和标量都能安全处理。已连接的 `state.json` 条目仍参与合并，同名项仍优先使用已连接的记录。补丁包含中英文配置文档和 6 项新增回归测试。

**验证**　原基线有 3 项新测试触发相同异常。修复后，包含新增用例的 32 项定向测试通过，TUI 的 `command.mcp/list` 入口也能列出已连接的测试条目。对应提交的社区单测重跑记录显示 32,237 项通过、282 项跳过。社区后续自动审查给出 PASS。这些结果属于上游补丁，与本项目的 22 项回归测试分别统计。

| 可核实的记录 | 链接 |
| --- | --- |
| 缺陷报告 | [GitHub Issue #14076](https://github.com/openJiuwen-ai/jiuwenswarm/issues/14076) 和 [AtomGit Issue #7643](https://gitcode.com/openJiuwen/jiuwenswarm/issues/7643) |
| 同一项修复的两个评审入口 | [GitHub PR #14077](https://github.com/openJiuwen-ai/jiuwenswarm/pull/14077) 和 [AtomGit !11582](https://gitcode.com/openJiuwen/jiuwenswarm/merge_requests/11582) |
| 补丁与回归用例 | [提交 80c88332](https://github.com/We1chan/jiuwenswarm/commit/80c88332fc1a943cd600ff2ca1b8ca94428fd414) |
| 社区验证 | [单测报告](https://openjiuwen-ci.obs.cn-north-4.myhuaweicloud.com/jiuwenswarm/ut/11582/unit_test_report.html)、[CI 回写](https://github.com/openJiuwen-ai/jiuwenswarm/pull/14077#issuecomment-7347794595) 和 [自动审查](https://github.com/openJiuwen-ai/jiuwenswarm/pull/14077#issuecomment-7347834093) |

截至 2026 年 12 月 13 日，GitHub PR 仍为 Open，与上游 develop 分支存在合并冲突。上述历史测试结果针对提交 80c88332，合入前还需解决冲突并重新测试。以上两个平台记录同一笔贡献。项目使用的 WorkSwarm 0.2.9 无需预先合入该补丁即可演示。网页会话的 MCP 加载差异与这里的空列表问题是两个独立现象。
