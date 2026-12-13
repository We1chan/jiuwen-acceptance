from __future__ import annotations

import subprocess

from setup_jiuwenswarm import MODEL_KEY_ENV, PROFILE, SWARM_BIN, swarm_env


def main() -> int:
    if not (PROFILE / "config" / "config.yaml").is_file():
        raise SystemExit("请先运行 install-jiuwenswarm.cmd。")
    env = swarm_env()
    if not env.get(MODEL_KEY_ENV):
        raise SystemExit("请在本机运行 configure-deepseek.cmd 配置 DeepSeek API Key。")
    return subprocess.call([str(SWARM_BIN / "jiuwenswarm-start.exe")], env=env)


if __name__ == "__main__":
    raise SystemExit(main())
