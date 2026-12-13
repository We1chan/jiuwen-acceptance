"""Ask the running JiuwenSwarm to rehearse the acceptance demo through the Jiuwen Acceptance MCP tools.

The rehearsal goes through the JiuwenSwarm command-line chat channel. In WorkSwarm 0.2.9 this channel loads
the MCP servers registered in config.yaml; web sessions do not, so the web UI uses the project-acceptance skill.
"""

from __future__ import annotations

import subprocess
import sys

from setup_jiuwenswarm import MODEL_KEY_ENV, PROFILE, ROOT, SWARM_BIN, swarm_env

PROMPT = (
    "请实际用项目验收 MCP 工具完成一次复赛演练。先调用 acceptance_demo，variant 传 broken，取得真实运行编号。"
    "然后调用 acceptance_replay，run_id 用刚才的编号，variant 传 fixed。"
    "按工具结果告诉我交付版的失败项、修复版通过数、两次运行编号和计划摘要是否相同。只调用这两个工具。"
)
GATEWAY_UNREACHABLE = 3


def main() -> int:
    if not (PROFILE / "config" / "config.yaml").is_file():
        raise SystemExit("请先运行 install-jiuwenswarm.cmd。")
    env = swarm_env()
    if not env.get(MODEL_KEY_ENV):
        raise SystemExit("请先运行 configure-deepseek.cmd 配置 DeepSeek API Key。")
    print("正在请 JiuwenSwarm 调用 acceptance_demo 和 acceptance_replay，通常需要 1 分钟左右……\n", flush=True)
    code = subprocess.call([
        str(SWARM_BIN / "jiuwenswarm.exe"), "--mode", "agent.work.normal", "--cwd", str(ROOT),
        "--show-tools", "--timeout", "900", PROMPT,
    ], env=env, cwd=ROOT)
    if code == GATEWAY_UNREACHABLE:
        print("\n无法连接 JiuwenSwarm。请先双击 start-jiuwenswarm.cmd，等页面打开约半分钟后再运行本脚本。", file=sys.stderr)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
