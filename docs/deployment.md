# Windows 本地部署与体验

[项目源码](https://github.com/We1chan/jiuwen-acceptance)包含完整的本机应用、依赖锁文件、JiuwenSwarm 接入脚本、技能和 TodoMVC 样本。无需公网服务器。建议使用 Windows 10/11 x64、Python 3.12 和 [uv](https://docs.astral.sh/uv/getting-started/installation/)。首次安装需要联网下载 Python 依赖和 Chromium。Git 用于克隆和运行打包测试，也可直接下载仓库 ZIP 后解压。

## 1. 先跑通无需密钥的验收

在 PowerShell 中执行以下命令。如果已下载源码，直接进入有 `pyproject.toml` 的目录。

```powershell
git clone https://github.com/We1chan/jiuwen-acceptance.git
Set-Location jiuwen-acceptance
.\install-acceptance.cmd
.\start-acceptance.cmd
```

安装脚本调用 `uv sync --locked --python 3.12`、安装 Playwright Chromium 并执行 `doctor`。进入 [验收工作台](http://127.0.0.1:8767/) 后，选择示例看板的交付版，点击「开始验收」。R4 应在第 5 步失败，刷新后找不到刚才勾选的任务。点击「在修复版复验」，预期 5 条都通过。对照原运行编号和计划摘要，可以确认用例一致。

也可以在源码根目录用命令行完成一次验收。第一条演示命令会返回退出码 1，表示发现了预置缺陷。

```powershell
uv run --locked python -m acceptance_agent doctor
$first = uv run --locked python -m acceptance_agent demo --variant broken | ConvertFrom-Json
$fixed = uv run --locked python -m acceptance_agent replay $first.id --variant fixed | ConvertFrom-Json
$first.summary
$fixed.summary
$first.plan_sha256 -eq $fixed.plan_sha256
uv run --locked python -m acceptance_agent verify $first.directory
uv run --locked python -m acceptance_agent verify $fixed.directory
```

### 试一次漏检实验

点「试一次漏检实验」，确认故障页面把 0 显示为 10，五条原有需求仍然全部通过。只勾选 R2 第 6 步的完整文本匹配，另存并执行。R2 报错后点「在原版复验」。新计划应保持同一摘要并通过 5/5。这个过程无需模型。要批量验证，可在源码根目录运行下列命令。输出目录应为新目录。

~~~powershell
uv run --locked python tools/benchmark.py --output runs/first-control --original-todo
uv run --locked python tools/benchmark.py --output runs/first-benchmark
~~~

[实验说明](https://github.com/We1chan/jiuwen-acceptance/blob/main/docs/benchmark.md)列出样本来源和可选检索引擎。默认使用随附检索页。

## 2. 用 JiuwenSwarm 对话发起验收

在同一个源码目录运行 `install-jiuwenswarm.cmd`。它安装工作台和浏览器，在单独的 `.swarm-venv` 中安装 WorkSwarm 0.2.9，注册两项技能与七个 stdio MCP 工具。项目配置位于 `.swarm-runtime`，不改动其他实例。

运行 `configure-deepseek.cmd`，在本机窗口输入自己的 DeepSeek API Key。配置程序会发起一次最小验证请求。对话和自定义规划会消耗服务商额度。项目默认使用 `https://api.deepseek.com`、`deepseek-flash`、Chat Completions。密钥留在本机 `.model.json`，不要分享这个文件或整个运行目录。

运行 `start-jiuwenswarm.cmd` 后等待 [JiuwenSwarm 网页](http://127.0.0.1:5173/) 就绪。用下列任一路径体验。

- **命令行会话** 另开一个窗口运行 `demo-jiuwenswarm.cmd`，观察工具返回的编号和 R4 的预期、实测。
- **网页会话** 在 MCP 选择器中勾选 `jiuwen_acceptance_web`，发送「请使用 project-acceptance 技能验收内置任务看板的交付版，用同一计划复验修复版，给出两次运行编号、失败项和计划哈希是否相同。」命令行服务 `jiuwen_acceptance` 和会话选择彼此独立。旧版网页演示用技能执行了命令行流程。新版可在项目根目录执行 `.\.swarm-venv\Scripts\python.exe -X utf8 tools/web_mcp.py --demo`，检查本地列表并通过 openJiuwen 客户端实跑两个版本。项目移动后若同名服务冲突，请先核对原注册路径再处理。

要验证联合审查，可在启动 JiuwenSwarm 后于项目根目录运行以下命令。它会调用模型，在临时文具店验收购物数量和优惠金额。这个本地样例不涉及真实付款。

~~~powershell
.\.swarm-venv\Scripts\python.exe -X utf8 tools\workflow_demo.py
~~~

## 3. 在第三方应用上生成计划

先完成模型配置。运行下列命令，在另一个窗口启动工作台。

```powershell
uv run --locked python -m http.server 8795 --bind 127.0.0.1 --directory samples/todomvc
```

在工作台选择「本地项目」，地址填 `http://127.0.0.1:8795`，路径填 `/index.html`。将 `samples/todomvc/requirements.txt` 的五条需求粘贴到需求栏，启用「探索动态控件」。点击「生成验收计划」，核对新增、筛选和清除动作后再执行。探索会写入样例数据，只应用于测试环境。[缺陷副本复现方法](https://github.com/We1chan/jiuwen-acceptance/blob/main/samples/README.md)说明如何改动单行代码、启动副本和复用计划。

## 4. 排障和停止

| 现象 | 处理 |
| --- | --- |
| Chromium 下载失败 | 确认已安装 Microsoft Edge，重跑 `doctor`。完整浏览器回归测试仍建议安装 Chromium |
| 端口冲突 | 停止自己先前打开的同类服务，或用 `uv run --locked python -m acceptance_agent serve --help` 查看端口参数 |
| 工具尚未出现 | 核实已从项目目录安装和启动 JiuwenSwarm。网页会话可使用技能路径 |
| 生成计划失败 | 检查目标是本机 HTTP、模型服务可用且有额度。看板验收可独立验证浏览器环境 |
| 已有任务运行 | 等待当前任务结束后再运行下一项。工作台按次保存结果，多人轮流使用时请记下各自的运行编号 |

在各服务窗口按 Ctrl+C 结束进程。本机 `runs` 含页面截图、计划与轨迹，分享前须核对敏感内容。验收会真实操作目标站点，清理测试记录请使用目标项目自身提供的方式。
