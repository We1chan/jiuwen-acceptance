# 部署与体验手册

Jiuwen Acceptance 是一个本机应用，不需要公网服务器。源码在 [GitHub](https://github.com/We1chan/jiuwen-acceptance)，评审请使用复赛包 README 中固定的提交。

## 0. 环境

| 项 | 要求 |
| --- | --- |
| 系统 | Windows 10/11 x64（已实测 Windows 11） |
| Python | 3.12，由 [uv](https://docs.astral.sh/uv/getting-started/installation/) 自动准备 |
| 浏览器 | 安装脚本会下载 Playwright Chromium；下载失败时自动使用系统 Microsoft Edge |
| 网络 | 首次安装需下载依赖；运行时浏览器只访问本机 |
| 模型（可选） | DeepSeek API Key。示例看板和漏检实验不需要 |

## 1. 一键安装并跑通示例（无需密钥，约 3 分钟）

```powershell
git clone https://github.com/We1chan/jiuwen-acceptance.git
Set-Location jiuwen-acceptance
.\install-acceptance.cmd      # uv sync --locked、安装 Chromium、运行 doctor
.\start-acceptance.cmd        # 打开 http://127.0.0.1:8767/
```

在工作台里按顺序体验两个预置示例：

**示例看板**　保持「交付版」，点「开始验收」。预期 4/5 通过，R4（刷新后任务仍在）在第 5 步失败。点「在修复版复验」，预期 5/5，页面显示「复验自交付版，使用同一份计划」，R4 由未通过变为通过。

**漏检实验**　点「试一次漏检实验」。页面的剩余计数被故意改成了 `10 items left`，原计划却 5/5 通过，因为有一步写得太松：只检查「包含 `0 items left`」。在诊断线索里点「确认是漏检并记住」，在需求矩阵里勾选 R2 第 6 步「改为完整文本匹配」，点「另存为待审计划」→「执行此计划」。预期 4/5，R2 被检出。再点「在原版复验」，预期 5/5，没有误报。

同样的流程也可以用命令行完成（第一条命令发现缺陷，退出码为 1）：

```powershell
$first = uv run --locked python -m acceptance_agent demo --variant broken | ConvertFrom-Json
$fixed = uv run --locked python -m acceptance_agent replay $first.id --variant fixed | ConvertFrom-Json
$first.summary; $fixed.summary
$first.plan_sha256 -eq $fixed.plan_sha256          # True
uv run --locked python -m acceptance_agent verify $fixed.directory
```

## 2. 验收自己的本机项目（需要模型）

先配置规划模型，二选一：

- 只用工作台：运行 `setup-model.cmd`，依次输入模型 ID（如 `deepseek-flash`）、地址（如 `https://api.deepseek.com`）和 API Key。也可接任何兼容 Chat Completions 的服务。
- 同时使用 JiuwenSwarm：先完成第 3 节的 `install-jiuwenswarm.cmd`，再运行 `configure-deepseek.cmd`。它会发一次最小请求验证密钥，同时配置 JiuwenSwarm 和工作台。

密钥只写入项目根目录的 `.model.json`（已被 `.gitignore` 排除）。模型调用按服务商账户计费。

**跟着演示视频做一遍：文具店**

```powershell
uv run --locked python -m http.server 8797 --bind 127.0.0.1 --directory samples/shop
```

1. 在工作台选「本地项目」，地址填 `http://127.0.0.1:8797`，路径填 `/index.html`，打开「openJiuwen 联合审查」，填入[技术方案](technical_solution.md)第 3 节的 5 条要求，点「生成验收计划」。没有安装 JiuwenSwarm 环境（第 3 节）时，不打开联合审查也能完成。
2. 核对步骤后点「执行此计划」，正常版应为 5/5。
3. 想看错误怎样被查出来：删掉 `samples/shop/shop.js` 中 `cancel` 那一行的 `saveOrder();`，保存后点「原样复验」，第 4 条应未通过，实际显示「待发货」。把代码改回去再复验一次，恢复 5/5。

**第三方应用：TodoMVC**

```powershell
uv run --locked python -m http.server 8795 --bind 127.0.0.1 --directory samples/todomvc
```

在工作台选「本地项目」，地址填 `http://127.0.0.1:8795`，路径填 `/index.html`，把 `samples/todomvc/requirements.txt` 的 5 条需求粘贴进去，打开「探索动态控件」，点「生成验收计划」。计划停在「待审阅」，核对需求矩阵后点「执行此计划」。

想看缺陷如何被抓住：按 `samples/todomvc-defect.patch` 改一行 `controller.js`，在同一端口重新提供页面，然后点「原样复验」。「Clear completed」误删未完成任务时，R4 会失败。

只想要计划、不立即执行，可以用命令行：

```powershell
uv run --locked python -m acceptance_agent agent --base-url http://127.0.0.1:8795 --start-path /index.html `
  --requirements samples/todomvc/requirements.txt --explore --plan-only
uv run --locked python -m acceptance_agent replay <运行编号>
```

`--workflow` 改用 openJiuwen 联合审查（需求分析、用例规划、独立审查），需要先完成第 3 节的安装。

**使用边界**　探索和执行会真实操作页面，只对本机测试环境使用；登录、支付、上传和密码类控件会被拒绝。

## 3. 在 JiuwenSwarm 中使用

```powershell
.\install-jiuwenswarm.cmd     # 独立的 .swarm-venv 安装 WorkSwarm 0.2.9，注册技能、命令行 MCP 服务和网页连接器
.\configure-deepseek.cmd      # 输入 DeepSeek API Key，JiuwenSwarm 对话本身也用它
.\start-jiuwenswarm.cmd       # 打开 http://127.0.0.1:5173/，约半分钟后就绪
```

- **网页对话**　在输入框左侧点「+」→「扩展」→「连接器」，打开 `jiuwen_acceptance_web`，然后直接用中文提需求，例如「用 acceptance_demo 验收交付版，再用 acceptance_replay 在修复版复验，比较计划摘要」。
- **命令行对话**　另开窗口运行 `demo-jiuwenswarm.cmd`（看板演练），或 `.\.swarm-venv\Scripts\python.exe -X utf8 tools\workflow_demo.py`（在临时文具店上跑联合审查、预览、审查和执行）。
- **自检**　`.\.swarm-venv\Scripts\python.exe -X utf8 tools\web_mcp.py --demo` 检查连接器注册，并经 openJiuwen 的 stdio 客户端实跑交付版和修复版。

其他智能体也可以直接把 `uv run --locked python -m acceptance_agent.swarm --project-root <源码目录>` 当作 stdio MCP 服务使用。

## 4. 回归测试与实验复现

```powershell
uv run --locked python -m unittest discover -s tests -v                       # 39 项，无需密钥和外网
uv run --locked python tools/check_stability.py --output runs/my-stability       # 30 分钟连续运行
uv run --locked python tools/benchmark.py --output runs/my-control --original-todo
uv run --locked python tools/benchmark.py --output runs/my-benchmark
```

历史发行版实验需要 WorkSwarm 环境和一份干净检出，首次会从 npm 下载 6 个指定发行版并校验完整性，`--live` 会调用模型：

```powershell
git clone . ..\baseline
.\.swarm-venv\Scripts\python.exe -B -X utf8 tools\heldout.py --baseline ..\baseline --out runs\my-releases --live
```

## 5. 排障

| 现象 | 处理 |
| --- | --- |
| 「找不到 Chromium 或 Microsoft Edge」 | 运行 `uv run --locked playwright install chromium`，或安装 Edge |
| 端口 8767/8768 被占用 | `uv run --locked python -m acceptance_agent serve --port 8777 --demo-port 8778` |
| 「本地项目」按钮不可用 | 先运行 `setup-model.cmd` 或 `configure-deepseek.cmd`；工作台右上角显示「规划模型已配置」即可 |
| 同时只能运行一个任务 | 等待当前任务结束，或点「取消运行」 |
| JiuwenSwarm 命令行对话连不上（退出码 3） | 网关启动后约半分钟才接受连接，稍后重试 |
| 网页对话找不到工具 | 确认连接器里已打开 `jiuwen_acceptance_web`；必要时重跑 `tools\web_mcp.py` |

**停止**　在各服务窗口按 Ctrl+C。`runs/` 里保存了截图、计划和 Trace，分享前请检查其中是否有敏感内容。
