---
name: project-acceptance
description: 根据中文需求验收用户指定的本地 Web 测试项目。生成可审阅的验收计划，或执行现有计划，返回逐条结果和证据。
---

# 项目验收

JiuwenSwarm 实例连接 Jiuwen Acceptance MCP 后，使用以下工具。工具会启动真实浏览器并写入本轮证据。

- 内置看板交付版用 `acceptance_demo(variant="broken")`。用返回的 `id` 调用 `acceptance_replay(run_id=..., variant="fixed")` 复验修复版。只拿实际返回的结果和计划哈希汇报。
- 自定义项目用 `acceptance_preview`，传入用户给出的本机 URL、路径和逐条需求。用户要求执行已审阅计划时，将预览返回的 `id` 传给 `acceptance_replay`。

工具结果里的 `report`、`result` 与失败截图可作为证据链接。计划状态仅代表生成完成。

## 计划与复验

用户希望检查验收方法时，结合 acceptance-reviewer 技能审查计划。自定义项目启用 openJiuwen 联合审查时将 workflow 设为 true，额外的分析与复核通常各调用一次模型。仅在用户同意操作测试数据后启用 explore。对每个风险报告其需求编号和反例。用 acceptance_review 读取建议，获得确认后用 acceptance_revise 另存计划。等待用户同意执行再调用 acceptance_replay。用原计划复验时检查摘要一致。模型意见不能充当浏览器结论。

网页会话选择 jiuwen_acceptance_web。避免同时加载同一项目的两个服务。工具返回的 diagnosis 是诊断线索。用户指定补测项后，调用 acceptance_supplement，传入 run_id、sha256 和 key。先展示完整草案和可能重复的写操作，等待执行确认。只有用户明确确认漏检且希望下次提醒时，调用 acceptance_remember。取消时传 forget=true。历史提示不改变结论。

## 命令行入口

当前会话里没有上述 MCP 工具时，在 Jiuwen Acceptance 项目根目录用 PowerShell 运行下面的命令，效果相同。每条命令都会在标准输出打印一个 JSON 对象：`id` 是运行编号，`summary` 是逐项计数，`plan_sha256` 是计划摘要，`source_id` 是复验来源，`report` 和 `directory` 是证据路径。直接读这个 JSON 汇报，不需要另写脚本解析文件。

内置看板演练：

```powershell
uv run --locked python -m acceptance_agent demo --variant broken
uv run --locked python -m acceptance_agent replay <上一步输出的 id> --variant fixed
```

`demo` 自带的看板只在命令运行期间存在，复验必须用 `replay`，不要用 `run --plan` 指向上一次的看板地址。

自定义项目：先把需求写入 UTF-8 文件，每行一条，生成计划交给用户审阅。

```powershell
uv run --locked python -m acceptance_agent agent --base-url http://127.0.0.1:3000 --requirements req.txt --plan-only
```

已安装 WorkSwarm 时可在 agent 命令加 --workflow。需要审查现有计划时按 acceptance-reviewer 技能使用 review 和 revise。

用户确认后，把计划的运行编号传给 `replay` 执行；修复后，再把执行那次的运行编号传给 `replay` 复验。`replay` 会沿用原运行记录的项目地址，并拒绝已被修改的计划。

```powershell
uv run --locked python -m acceptance_agent replay <运行编号>
```

退出码 0 表示通过或计划已生成，1 表示有断言未通过，2 表示执行、配置或超时异常。回复逐条的通过、未通过、执行异常或未执行，附报告路径和失败截图。计划状态只表示计划已生成。只汇报本次命令输出里的实际结果。

需要动态控件探索时，只对用户允许操作的测试页面加 `--explore`。命令会真实操作目标项目，范围限于同源的本机 Web 功能。模型未配置时，内置看板演练仍可直接运行。
