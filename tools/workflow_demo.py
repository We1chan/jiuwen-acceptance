"""JiuwenSwarm CLI → MCP → openJiuwen → local shopping sandbox."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from setup_jiuwenswarm import MODEL_KEY_ENV, ROOT, SWARM_BIN, swarm_env

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.benchmark import serve  # noqa: E402


def main():
    env = swarm_env()
    if not env.get(MODEL_KEY_ENV):
        raise SystemExit("请先配置 DeepSeek 并启动 JiuwenSwarm。")
    with serve("shop", None, "", None) as target:
        prompt = (
            "请仅调用项目验收 MCP 工具验证本机合成文具店，已授权对该模拟店执行下面两条测试。"
            f"先调用 acceptance_preview，base_url 为 {target.base_url}，start_path 为 /index.html，"
            "workflow 必须传 true，explore 传 false。requirements 数组严格使用这两条原文。"
            "第一条「点击一次“加一本笔记本”，商品数量显示“1 件”，应付金额显示“12.50 元”。」"
            "第二条「加两本笔记本，点击“满 20 减 3”，优惠状态显示“已优惠”，应付金额显示“22.00 元”。」"
            "用返回的 id 调用 acceptance_review。仅从 preview 返回的 plan 字段检查所有操作，禁止读取文件。只允许在两条计划仅含加笔记本、点优惠和检查结果，"
            "且预期金额准确时，调用 acceptance_replay 执行原计划一次。"
            "报告三次调用结果、运行编号、模型复核意见与摘要是否一致。不得修改计划或使用其他工具。"
        )
        print("仅使用合成数据，测试页面将在对话完成后关闭。", flush=True)
        return subprocess.call([str(SWARM_BIN / "jiuwenswarm.exe"), "--mode", "agent.work.normal",
                                "--cwd", str(ROOT), "--show-tools", "--timeout", "450", prompt],
                               env=env, cwd=ROOT)


if __name__ == "__main__":
    raise SystemExit(main())
