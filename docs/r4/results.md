# 真实发行版回归与规划成本

2026 年 12 月 15 日，我们用[冻结的执行器与规划器](https://github.com/We1chan/jiuwen-acceptance/tree/14edd7224c339a4b1c9aed1b17be987e071a4d80)测了三组公开修复。每组使用同一个最小页面，实际运行 npm 发行版的库函数。选例人知道缺陷，模型只看到控件和含期望值的中文需求。该设计对规划端单盲，不能代表第三方对完整应用的盲测。协议、输入与发行文件摘要分别见 [protocol.md](protocol.md)、[cases.json](cases.json) 和 [npm-lock.json](npm-lock.json)。

## 同一计划分辨新旧版本

| 项目与上游依据 | 输入与操作 | 旧版实测 | 修复版实测 | 两版都通过的对照 |
| --- | --- | --- | --- | --- |
| [Day.js #3016](https://github.com/iamkun/dayjs/pull/3016) | 按未知格式符 `Y` 格式化 | 1.11.20 输出 `+0800` | 1.11.21 保留 `Y` | `YYYY` 输出 2024 |
| [currency.js 2.0.2](https://github.com/scurker/currency.js/blob/master/changelog.md#202) | 1,000 分分为三份，取第一份 | 2.0.1 输出 0.03 | 2.0.2 输出 3.34 | 0 分输出 0.00 |
| [Marked #4390](https://github.com/markedjs/marked/pull/4390) | 解析行内标记 `*a**b**` | 18.4.1 输出 `<em>a**b*</em>` | 18.4.2 输出 `*a<strong>b</strong>` | `**text**` 加粗 text |

每种方法共 3 份计划，分别在旧版和修复版重放。只有旧版断言失败且修复版同一断言通过才算检出。每组计划的 3 个旧版普通输入和 6 个修复版输入都通过，没有执行异常。两组均未触发精确匹配修订，未重复计分。历史修复、受控注错和模型原始计划实验各自统计。

| DeepSeek Flash 规划方式 | 历史检出 | 漏检 | 正常输入误报 | 请求 | 总 token | 规划累计耗时 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 单规划 | 3/3 | 0 | 0/9 | 3 | 4,196 | 5.781 秒 |
| openJiuwen 需求分析、规划与复核 | 3/3 | 0 | 0/9 | 9 | 11,048 | 35.548 秒 |

这些短任务使用单规划就够了。协作消耗约 2.63 倍 token，本次没有额外检出。协作给出独立审查意见，适合需要人工核实多步目标的情况。每种方法每个项目只生成一次，计时包含框架初始化及模型等待，不含浏览器执行。token 来自接口用量，不能直接换算实际账单。样本很小，不能推断总体检出率。逐次调用、审查意见、每次运行编号及计划摘要见 [results.json](results.json)，请求计数见 [budget.json](budget.json)。

## 用独立 Skill 复核

`jiuwen-acceptance-reviewer` 1.0.0 在独立 Python 进程中读取 6 份外部计划，12 条用例均正常解析，未提示风险。随后每次仅将一个精确断言改成包含检查，共 12 个合成对照。技能提示 6 次，反例均能通过包含检查、未通过完整匹配。例如 13.34 也包含 3.34。另 6 次未提示，分别是与输入相同的 Y 和两类 HTML 文本，各对应两种规划方法。技能会跳过回显输入，且没有为任意标记文本构造反例。两种方式有重复输入，不能当作 12 个不同业务问题。脚本验证每份输入的摘要及运行目录未发生变化。详见 [reuse.json](reuse.json)。

## 复现

在 Windows 源码根目录完成安装后执行。首次重放从 npm 取回指定发行版并校验，已下载且摘要匹配时可用 `--assets` 指定缓存。输出目录必须是新目录。冻结的计划可在无模型密钥时重放。切换到 `--live` 会重新请求模型并产生费用。

```powershell
git clone https://github.com/We1chan/jiuwen-acceptance.git dist/r3-baseline
git -C dist/r3-baseline checkout --detach 14edd7224c339a4b1c9aed1b17be987e071a4d80
.\.swarm-venv\Scripts\python.exe -B -X utf8 tools/heldout.py --baseline dist/r3-baseline --out dist/holdout-replay --replay docs/r4/plans
uv run --locked python -B -X utf8 ecosystem/agentic-hub/check_reuse.py
.\.swarm-venv\Scripts\python.exe -X utf8 tools/web_mcp.py --demo
```

[网页入口自检](web.json)核对 WorkSwarm 0.2.9 的本地 MCP 选择列表和已连接记录，并用解析出的配置通过 openJiuwen stdio 客户端调用工具。交付版仅 R4 未通过，修复版 5/5，计划摘要一致。此项自检无模型调用，覆盖服务注册、工具发现和实际调用。网页对话中仍需手动选择该服务。
