"""Configure this project's JiuwenSwarm instance for DeepSeek Flash."""

from __future__ import annotations

import argparse
import getpass
import json
import os
import subprocess
import sys
from pathlib import Path
from urllib.request import getproxies

import httpx
from ruamel.yaml import YAML

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / ".swarm-runtime"
PROFILE = RUNTIME / ".jiuwenswarm"
SWARM_BIN = ROOT / ".swarm-venv" / "Scripts"
ACCEPTANCE_PYTHON = ROOT / ".venv" / "Scripts" / "python.exe"
MODEL_NAME = "deepseek-flash"
MODEL_URL = "https://api.deepseek.com"
MODEL_KEY_ENV = "DEEPSEEK_API_KEY"
MODEL_KEY_REFERENCE = "$" + "{DEEPSEEK_API_KEY:-}"
MODEL_API_MODE = "chat_completions"
MODEL_CONFIG = ROOT / ".model.json"


def settings() -> dict:
    if MODEL_CONFIG.is_file():
        value = json.loads(MODEL_CONFIG.read_text(encoding="utf-8-sig"))
        if isinstance(value, dict) and value.get("base_url") in (MODEL_URL, f"{MODEL_URL}/v1"):
            return value
    return {}


def swarm_env() -> dict[str, str]:
    env = {
        **os.environ, "JIUWENSWARM_HOME": str(RUNTIME), "JIUWENSWARM_DATA_DIR": str(PROFILE),
        "PYTHONUTF8": "1",
    }
    if key := settings().get("api_key"):
        env[MODEL_KEY_ENV] = key
    proxies = getproxies()
    for scheme in ("http", "https"):
        variable = f"{scheme.upper()}_PROXY"
        if not any(name.casefold() == variable.casefold() for name in env) and proxies.get(scheme):
            env[variable] = proxies[scheme]
    bypass = env.get("NO_PROXY") or env.get("no_proxy") or proxies.get("no", "")
    env["NO_PROXY"] = ",".join(filter(None, (bypass.replace(";", ","), "127.0.0.1", "localhost", "::1")))
    return env


def configure(key: str | None = None) -> None:
    config = PROFILE / "config" / "config.yaml"
    if not config.exists():
        subprocess.run([str(SWARM_BIN / "jiuwenswarm-init.exe")], input="1\n", text=True, env=swarm_env(), check=True)
    parser = YAML()
    with config.open(encoding="utf-8") as file:
        profile = parser.load(file)
    primary = profile["models"]["defaults"][0]
    primary["model_client_config"].update(
        api_base=MODEL_URL, api_key=MODEL_KEY_REFERENCE, model_name=MODEL_NAME, client_provider="OpenAI",
        endpoint_profile="deepseek", api_mode=MODEL_API_MODE, auth_mode="api_key", verify_ssl=True,
        timeout=180, stream_first_chunk_timeout=120,
    )
    request_options = primary["model_config_obj"]
    request_options.pop("temperature", None)
    request_options.pop("max_tokens", None)
    request_options.pop("context_window", None)
    # The pinned client predates this model alias. Set the tool-call mode explicitly.
    request_options.setdefault("extra_body", {})["thinking"] = {"type": "disabled"}
    mcp = profile["mcp"]
    name = "jiuwen_acceptance"
    entry = {
        "name": name, "enabled": True, "transport": "stdio", "command": str(ACCEPTANCE_PYTHON),
        "args": ["-m", "acceptance_agent.swarm", "--project-root", str(ROOT)], "cwd": str(ROOT),
        "env": {"JIUWEN_MODEL_CONFIG": str(MODEL_CONFIG), MODEL_KEY_ENV: MODEL_KEY_REFERENCE,
                "PYTHONUTF8": "1"}, "timeout_s": 450,
    }
    mcp["servers"] = [item for item in (mcp["servers"] or []) if item.get("name") != name] + [entry]
    config_temp = config.with_suffix(".yaml.tmp")
    with config_temp.open("w", encoding="utf-8", newline="\n") as file:
        parser.dump(profile, file)
    config_temp.replace(config)
    previous = settings()
    model = {
        "model": MODEL_NAME, "base_url": MODEL_URL, "api_mode": MODEL_API_MODE,
        "api_key": key if key is not None else previous.get("api_key", ""),
    }
    model_temp = MODEL_CONFIG.with_suffix(".json.tmp")
    model_temp.write_text(json.dumps(model, indent=2) + "\n", encoding="utf-8")
    model_temp.replace(MODEL_CONFIG)
    subprocess.run([
        sys.executable, "-X", "utf8", str(ROOT / "tools" / "install_swarm_skill.py"),
        "--skills-dir", str(PROFILE / "agent" / "workspace" / "skills"), "--replace",
    ], check=True)


def verify_and_save_key(key: str) -> None:
    key = key.strip()
    if not key:
        raise ValueError("没有输入 API Key。")
    try:
        with httpx.Client(timeout=20, follow_redirects=False) as client:
            response = client.post(
                f"{MODEL_URL}/chat/completions",
                headers={"Authorization": f"Bearer {key}"},
                json={
                    "model": MODEL_NAME,
                    "messages": [{"role": "user", "content": "Reply OK."}],
                    "max_tokens": 16,
                    "thinking": {"type": "disabled"},
                },
            )
    except httpx.RequestError:
        raise ValueError("无法访问 DeepSeek 官方 API，请检查网络连接。") from None
    if response.status_code != 200:
        raise ValueError(f"DeepSeek 返回 HTTP {response.status_code}，请检查密钥、余额或服务状态。")
    configure(key)


def open_key_dialog() -> None:
    import tkinter as tk
    from queue import Empty, Queue
    from threading import Thread
    from tkinter import ttk

    window = tk.Tk()
    window.title("JiuwenSwarm · DeepSeek API Key")
    window.resizable(False, False)
    panel = ttk.Frame(window, padding=20)
    panel.grid()
    ttk.Label(panel, text=f"DeepSeek · {MODEL_NAME}").grid(row=0, column=0, columnspan=2, sticky="w")
    secret = tk.StringVar()
    counter = tk.StringVar(value="已输入 0 个字符")
    status = tk.StringVar(value="在下方粘贴密钥，验证成功后保存到本机项目。")
    results: Queue[str | None] = Queue()
    field = ttk.Entry(panel, textvariable=secret, show="●", width=48)
    field.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(12, 5))
    ttk.Label(panel, textvariable=counter).grid(row=2, column=0, columnspan=2, sticky="w")
    ttk.Label(panel, textvariable=status, wraplength=370).grid(
        row=4, column=0, columnspan=2, sticky="w", pady=(11, 0),
    )

    def update_counter(*_args) -> None:
        text = secret.get().strip()
        counter.set(f"已输入 {len(text)} 个字符")
        submit_button.configure(state="normal" if text else "disabled")

    def verify_key(key: str) -> None:
        try:
            verify_and_save_key(key)
        except ValueError as exc:
            results.put(str(exc))
        except (OSError, subprocess.CalledProcessError):
            results.put("已停止配置，请检查项目目录的写入权限。")
        else:
            results.put(None)

    def check_result() -> None:
        try:
            error = results.get_nowait()
        except Empty:
            window.after(150, check_result)
            return
        if error:
            status.set(error)
            field.configure(state="normal")
            update_counter()
            field.focus()
        else:
            secret.set("")
            status.set(f"密钥验证成功，已保存 {MODEL_NAME} 配置。")

    def submit(_event=None) -> None:
        key = secret.get().strip()
        if key and not field.instate(["disabled"]):
            field.configure(state="disabled")
            submit_button.configure(state="disabled")
            status.set("正在验证 DeepSeek 模型访问权限……")
            Thread(target=verify_key, args=(key,), daemon=True).start()
            window.after(150, check_result)

    submit_button = ttk.Button(panel, text="验证并保存", command=submit, state="disabled")
    submit_button.grid(row=3, column=0, sticky="w", pady=(12, 0))
    ttk.Button(panel, text="关闭", command=window.destroy).grid(row=3, column=1, sticky="e", pady=(12, 0))
    secret.trace_add("write", update_counter)
    window.bind("<Return>", submit)
    field.focus_set()
    window.attributes("-topmost", True)
    window.after(300, lambda: window.attributes("-topmost", False))
    window.mainloop()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--authenticate", action="store_true", help="在本机隐藏输入并验证 DeepSeek API Key")
    parser.add_argument("--authenticate-gui", action="store_true", help="打开带掩码与字符计数的输入窗口")
    args = parser.parse_args()
    if args.authenticate_gui:
        open_key_dialog()
    elif args.authenticate:
        if not sys.stdin.isatty():
            raise SystemExit("请在本机运行 configure-deepseek.cmd。")
        try:
            verify_and_save_key(getpass.getpass("DeepSeek API Key: "))
        except ValueError as exc:
            raise SystemExit(str(exc)) from None
        print(f"已验证 API Key 可访问 {MODEL_NAME}，并保存到本机项目配置。")
    else:
        configure()
        print(f"JiuwenSwarm 已配置为 {MODEL_NAME}（DeepSeek Chat Completions API）。")


if __name__ == "__main__":
    main()
