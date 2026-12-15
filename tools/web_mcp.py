"""Register and verify the selectable Web MCP in this project's WorkSwarm 0.2.9 profile."""
import argparse
import asyncio
import json
import os
from pathlib import Path

from setup_jiuwenswarm import ACCEPTANCE_PYTHON, PROFILE, ROOT, RUNTIME

NAME = "jiuwen_acceptance_web"
TOOLS = {"acceptance_" + op for op in (
    "demo", "preview", "replay", "review", "revise", "supplement", "remember",
)}


async def check_session(config: dict, demo: bool) -> dict:
    from jiuwenswarm.common.mcp_config import build_mcp_server_config
    from openjiuwen.core.foundation.tool.mcp.client.stdio_client import StdioClient

    params = build_mcp_server_config(config, server_id_scope="jiuwenswarm")
    if not params or params.client_type != "stdio":
        raise RuntimeError("Expected a local stdio server")
    session = StdioClient(params)
    if not await session.connect(timeout=45):
        raise RuntimeError("WorkSwarm MCP connection failed")
    try:
        names = {tool.name for tool in await session.list_tools(timeout=30)}
        if names != TOOLS:
            raise RuntimeError("Unexpected MCP tool list. Run uv sync --locked and retry.")
        result = {"server": NAME, "tools": sorted(names)}
        if demo:
            for version, tool, passed in (("broken", "acceptance_demo", 4), ("fixed", "acceptance_replay", 5)):
                args = {"variant": version}
                if version == "fixed":
                    args["run_id"] = result["broken"]["id"]
                response = await session.call_tool(tool, args)
                data = json.loads(response) if isinstance(response, str) else response
                if not data or data["summary"]["passed"] != passed or data["model_calls"]:
                    raise RuntimeError(f"Unexpected {version} demo result")
                failed = [c["id"] for c in data["cases"] if c["status"] != "passed"]
                if failed != (["R4"] if version == "broken" else []):
                    raise RuntimeError("Unexpected failure set")
                result[version] = {k: data[k] for k in ("id", "summary", "plan_sha256", "model_calls")}
            if result["broken"]["plan_sha256"] != result["fixed"]["plan_sha256"]:
                raise RuntimeError("Plan changed during replay")
        return result
    finally:
        await session.disconnect()


async def install(demo: bool) -> dict:
    os.environ.update(JIUWENSWARM_HOME=str(RUNTIME), JIUWENSWARM_DATA_DIR=str(PROFILE))
    from jiuwenswarm.server.runtime.mcp import registry, state_store as state
    from jiuwenswarm.common.config import get_mcp_server_config

    expected = PROFILE / "agent" / "workspace"
    if Path(state.get_workspace_dir()).resolve() != expected.resolve() or not ACCEPTANCE_PYTHON.is_file():
        raise RuntimeError("Check the project profile and run install-jiuwenswarm.cmd first")
    config = {"transport": "stdio", "command": str(ACCEPTANCE_PYTHON),
              "args": ["-I", "-X", "utf8", "-m", "acceptance_agent.swarm", "--project-root", str(ROOT)]}
    if os.environ.get("PLAYWRIGHT_BROWSERS_PATH"):
        config["env"] = {"PLAYWRIGHT_BROWSERS_PATH": os.environ["PLAYWRIGHT_BROWSERS_PATH"]}
    # The upstream loader treats malformed files as empty. Never overwrite one on install.
    path = expected / "mcp" / "state.json"
    if path.exists():
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict) or not isinstance(raw.get("mcp"), dict):
            raise RuntimeError("Invalid MCP state. Check the local MCP settings.")
    previous = state.get_mcp_record(NAME)
    if previous is not None and any(previous.get(k) != config[k] for k in ("command", "args", "transport")):
        raise RuntimeError(f"Another server already uses {NAME}. Check the local MCP settings.")
    if previous is None:
        registry.register_custom_mcp(NAME, config)
    try:
        if not previous or previous["state"] != "connected":
            registry.connect_mcp(NAME)
        entry = get_mcp_server_config(NAME)
        if not entry or any(entry.get(k) != config[k] for k in ("command", "args", "transport")):
            raise RuntimeError("Web MCP entry did not resolve")
        result = await check_session(entry, demo)
        registry.settle_connecting_mcp(NAME, probe_ok=True)
        items = registry.list_marketplace_mcps("local")
        if state.get_mcp_record(NAME)["state"] != "connected" or not any(i["name"] == NAME for i in items):
            raise RuntimeError("MCP missing from local Web selector")
        return {**result, "web_selector": "local", "connection": "connected"}
    except BaseException:
        if previous is None:
            state.remove_mcp_record(NAME)
        elif previous["state"] != "connected":
            state.set_mcp_state_if(NAME, expected="connecting", state=previous["state"])
        raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--demo", action="store_true", help="Run both browser versions using the Web entry")
    args = parser.parse_args()
    print(json.dumps(asyncio.run(install(args.demo)), ensure_ascii=False))
