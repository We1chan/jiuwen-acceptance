# 第三方验收样本

## TodoMVC（JavaScript ES5）

`todomvc/` 是 [TodoMVC](https://github.com/tastejs/todomvc) 官方示例的预构建文件，未做修改。

- 来源：`tastejs/todomvc`，提交 `ff43b02e59dfa604386bb382034b2cd07c2bcd8a`，目录 `examples/javascript-es5/dist/`
- 许可：仓库声明除另有说明外均为 MIT，本示例目录没有另行说明，许可原文见 `todomvc/LICENSE.md`
- 只改了换行符：本地检出时被转成了 CRLF，复制进来时已还原为上游的 LF
- 这一版 TodoMVC 把任务存在内存里，刷新页面后列表会清空。这是应用本身的设计，所以验收需求里没有写"刷新后保留"

`todomvc/requirements.txt` 是验收用的 5 条需求。`todomvc-defect.patch` 是缺陷副本用的补丁，只改一行：点击 "Clear completed" 时会把未完成的任务也一起删掉。

### 复现

在项目根目录打开两个 PowerShell 窗口。第一个窗口启动样本：

```powershell
uv run --locked python -m http.server 8795 --bind 127.0.0.1 --directory samples/todomvc
```

第二个窗口让规划模型生成计划并执行，需要先配置模型（见 README）：

```powershell
uv run --locked python -m acceptance_agent agent --base-url http://127.0.0.1:8795 --start-path /index.html --requirements samples/todomvc/requirements.txt --explore
```

复验缺陷副本时，把 `samples/todomvc` 复制到任意目录，按补丁把 `controller.js` 中 `removeCompletedItems` 里的 `{ completed: true }` 改成 `{}`，在另一个端口启动它。然后用上一步输出目录里的 `plan.json` 原样执行：

```powershell
uv run --locked python -m acceptance_agent run --plan runs\<运行编号>\plan.json --base-url http://127.0.0.1:8796 --start-path /index.html
```

实测结果和迭代过程见 `docs/validation-todomvc.md`。

## Grocy（真实开源项目）

`grocy/` 只有验收用的要求、归档的步骤和两个脚本，不包含 Grocy 的程序文件（[grocy/grocy](https://github.com/grocy/grocy)，MIT），需要自己下载官方发布包。

- `settings-requirements.txt`、`settings-plan.json`：家务设置页，4.5.0 为 2/4，4.6.0 为 4/4
- `overview-requirements.txt`、`overview-plan.json`：家务总览页，两个版本都是 4/4
- `prepare.py`：写好配置、放入三件测试家务；`serve.py`：在本机启动

步骤、结果和经过见 `docs/validation-grocy.md`。
