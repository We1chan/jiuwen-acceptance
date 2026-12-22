"""给一份刚解压的 Grocy 写好配置，并放入三件测试家务。

用法：
  python samples/grocy/prepare.py config --app <解压后的 Grocy 目录>
  python samples/grocy/serve.py --app <同一目录> ...（另开窗口，保持运行）
  python samples/grocy/prepare.py seed --port 8820

只改 Grocy 官方提供的三个设置：中文界面、人民币、本机测试时不要求登录。家务日期按运行当天推算。
"""
from __future__ import annotations

import argparse
import json
import urllib.request
from datetime import date, timedelta
from pathlib import Path

SETTINGS = {
    "'DEFAULT_LOCALE', 'en'": "'DEFAULT_LOCALE', 'zh_CN'",
    "'CURRENCY', 'USD'": "'CURRENCY', 'CNY'",
    "'DISABLE_AUTH', false": "'DISABLE_AUTH', true",
}
CHORES = (("倒垃圾", "daily", 1), ("换床单", "weekly", 8), ("清洗空调滤网", "monthly", 30))


def configure(app: Path) -> None:
    target = app / "data" / "config.php"
    if target.exists():
        raise SystemExit(f"{target} 已存在，请换一份刚解压的 Grocy。")
    text = (app / "config-dist.php").read_text(encoding="utf-8")
    for old, new in SETTINGS.items():
        if text.count(f"Setting({old})") != 1:
            raise SystemExit(f"config-dist.php 里没有找到设置 {old}，请确认是 Grocy 4.5.0 或 4.6.0。")
        text = text.replace(f"Setting({old})", f"Setting({new})")
    target.write_text(text, encoding="utf-8")
    print(f"已写入 {target}")


def seed(port: int) -> None:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    base = f"http://127.0.0.1:{port}"

    def call(method: str, path: str, body: dict | None = None):
        request = urllib.request.Request(f"{base}/api{path}", method=method,
                                         data=None if body is None else json.dumps(body).encode(),
                                         headers={"Content-Type": "application/json", "Accept": "application/json"})
        raw = opener.open(request, timeout=60).read()
        return json.loads(raw) if raw else None

    opener.open(f"{base}/", timeout=60).read()  # 第一次访问会建好数据库
    if call("GET", "/objects/chores"):
        raise SystemExit("这份 Grocy 里已经有家务了，请换一份刚解压的。")
    for name, period, days in CHORES:
        call("POST", "/objects/chores", {
            "name": name, "period_type": period, "period_interval": 1, "period_days": 1, "track_date_only": 1, "rollover": 0,
            "period_config": "monday" if period == "weekly" else None, "assignment_type": "no-assignment",
            "start_date": f"{date.today() + timedelta(days=days)} 23:59:59",
        })
    call("POST", "/chores/executions/calculate-next-assignments", {})
    for chore in call("GET", "/chores"):
        print(chore["chore_name"], chore["next_estimated_execution_time"])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("config").add_argument("--app", type=Path, required=True)
    commands.add_parser("seed").add_argument("--port", type=int, required=True)
    args = parser.parse_args()
    if args.command == "config":
        configure(args.app.resolve(strict=True))
    else:
        seed(args.port)


if __name__ == "__main__":
    main()
