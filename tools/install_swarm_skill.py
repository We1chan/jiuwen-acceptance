from __future__ import annotations

import argparse
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(description="将 project-acceptance 注册到本机 JiuwenSwarm 技能目录")
    parser.add_argument(
        "--skills-dir", type=Path, default=Path.home() / ".jiuwenswarm" / "agent" / "workspace" / "skills",
    )
    parser.add_argument("--replace", action="store_true", help="更新该名称下已有的 SKILL.md")
    args = parser.parse_args()
    project = Path(__file__).resolve().parents[1]
    source = project / "skills" / "project-acceptance" / "SKILL.md"
    destination = args.skills_dir.expanduser().resolve() / "project-acceptance" / "SKILL.md"
    escaped = str(project).replace("'", "''")
    content = source.read_text(encoding="utf-8") + (
        "\n## 本机项目路径\n\n"
        "在运行上述命令前切换到本次安装对应的目录。\n\n"
        + chr(96) * 3 + "powershell\n"
        + f"Set-Location -LiteralPath '{escaped}'\n"
        + chr(96) * 3 + "\n"
    )
    if destination.exists() and not args.replace:
        if destination.read_text(encoding="utf-8") == content:
            print(f"技能已安装：{destination}")
            return 0
        parser.error("目标已经有不同的 SKILL.md，如需更新请指定 --replace")
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(content, encoding="utf-8", newline="\n")
    print(f"技能已安装：{destination}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
