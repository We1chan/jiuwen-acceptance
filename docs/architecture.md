# Jiuwen Acceptance 系统架构

验收方把「新增一条任务，勾选后刷新，任务仍在且保持勾选」写成需求。系统将它拆成操作和检查点。浏览器实际刷新后，只有任务依然可见，才继续检查勾选状态。每个检查点都能回到对应的截图。

![JiuwenSwarm、验收服务、模型与本机浏览器之间的调用关系](images/architecture.png)

图示为基础链路。联合审查在观察之后增加 openJiuwen Workflow。分析组件提取需求目标和错误样例，规划组件据此选择目录中的控件，审查组件再把目标与最终断言比对。模型仅返回建议，程序检查原始计划的类型与覆盖范围。独立工作进程通过管道交换结构化结果，不向 MCP 标准输出混入框架日志。

v0.5.0 网页端按会话选择 MCP，服务通过 stdio 暴露七项工具。执行器保存原始结论后，诊断模块按步骤核对定位、断言、实际值和需求引文。补测生成独立计划，保留来源编号与摘要。记忆索引只在用户确认后写入本机，脱离运行证据目录单独保管。

## 谁决定下一步

| 环节 | 责任和数据 | 实现位置 |
| --- | --- | --- |
| 对话与工具选择 | JiuwenSwarm 命令行会话选择 stdio MCP 工具。网页会话单独勾选 MCP，工具不可用时可通过技能执行等效命令 | [工具入口](https://github.com/We1chan/jiuwen-acceptance/blob/main/acceptance_agent/swarm.py)、[技能](https://github.com/We1chan/jiuwen-acceptance/blob/main/skills/project-acceptance/SKILL.md) |
| 观察与规划 | 自定义项目先收集控件、标签和可见文字。规划器将中文需求与页面摘要送往 DeepSeek，接收结构化计划 | [规划器](https://github.com/We1chan/jiuwen-acceptance/blob/main/acceptance_agent/planning.py) |
| 校验与审阅 | 校验器检查操作、控件引用和断言。评审人可以先看预览，再决定是否执行 | [数据模型](https://github.com/We1chan/jiuwen-acceptance/blob/main/acceptance_agent/schema.py) |
| 执行与判定 | Playwright 在独立浏览器上下文中逐项执行，程序比较预期与实际。首个失败会停止该用例 | [浏览器](https://github.com/We1chan/jiuwen-acceptance/blob/main/acceptance_agent/browser.py)、[执行器](https://github.com/We1chan/jiuwen-acceptance/blob/main/acceptance_agent/runner.py) |
| 归档与复验 | 运行编号定位计划和证据。复验核对计划摘要并保存来源编号 | [证据模块](https://github.com/We1chan/jiuwen-acceptance/blob/main/acceptance_agent/evidence.py) |

## 运行边界

工作台默认监听 `127.0.0.1:8767`。演示看板默认使用 8768 端口，冲突时改用可用端口。JiuwenSwarm 网页默认使用 5173 端口。工作台、命令行和 MCP 共用执行器，均在本机的 `runs/<运行编号>/` 写入证据。

用户可以直接在工作台运行内置看板。它使用固定计划，验收过程无需模型服务。自定义项目的规划和 JiuwenSwarm 对话需要模型。模型看不到整套源码，服务会收到用户提供的需求和页面摘要。只在有授权且使用测试数据的本机项目上运行。

工作台同时处理一项验收，忙时返回 HTTP 409。多位体验者可以依次运行，各自用运行编号找回结果。每个用例隔离浏览器状态，目标应用的服务端写入仍需单独清理。
