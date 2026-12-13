"""Build the review bundle from named documents, media and verified run exports. No project code."""

from __future__ import annotations

import argparse
import hashlib
import html
import io
import json
import os
import re
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TITLE = "DEMO-我们两个真厉害-Jiuwen Acceptance"
ARCHIVE = TITLE + ".zip"
LIMIT_BYTES = 500_000_000
DOCS = ("docs/architecture.md", "docs/technical_solution.md", "docs/deployment.md",
        "docs/images/architecture.png", "ecosystem/ecosystem_report.md")
MATERIALS = {"video": "demo/demo_video.mp4", "slides": "presentation/defense.pptx",
             "report": "docs/technical_report.pdf", "stability": "docs/stability.md",
             "events": "docs/stability.jsonl"}
FORBIDDEN = re.compile(r"(?:^|/)(?:\.model\.json|\.env|\.venv|\.swarm-venv|\.swarm-runtime|logs)(?:/|$)")
KEY_PATTERN = re.compile(rb"\bsk-[A-Za-z0-9_-]{20,}")
KEY_ENVIRONMENT = ("DEEPSEEK_API_KEY", "JIUWEN_API_KEY", "OPENAI_API_KEY")
RUN_ID = re.compile(r"\d{8}T\d{6}-[0-9a-f]{10}")


class PackageError(Exception):
    """A condition that makes the archive unsafe or invalid to submit."""


def _git(root: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=root, check=True, capture_output=True, text=True, encoding="utf-8").stdout


def require_clean(root: Path) -> None:
    changed = _git(root, "status", "--porcelain", "--untracked-files=no").strip()
    if changed:
        raise PackageError("以下已跟踪文件有未提交的改动，请先提交，保证包内容对应一个提交：\n" + changed)


def known_secrets(root: Path) -> list[bytes]:
    values = [os.environ.get(name, "") for name in KEY_ENVIRONMENT]
    config = root / ".model.json"
    if config.is_file():
        try:
            values.append(str(json.loads(config.read_text(encoding="utf-8-sig")).get("api_key", "")))
        except (OSError, ValueError, AttributeError):
            pass
    return sorted({value.strip().encode() for value in values if len(value.strip()) >= 8})


def _digest(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def verify_run(directory: Path) -> list[Path]:
    """Check a run directory against its manifest and return every file in it."""
    manifest = directory / "manifest.sha256"
    if directory.is_symlink() or not RUN_ID.fullmatch(directory.name) or not manifest.is_file():
        raise PackageError(f"{directory.name} 不是归档完成的运行目录")
    listed = {}
    for line in manifest.read_text(encoding="utf-8").splitlines():
        checksum, _, name = line.partition("  ")
        if name in listed or not re.fullmatch(r"[a-f0-9]{64}", checksum):
            raise PackageError("SHA-256 清单格式无效")
        listed[name] = checksum
    files = sorted(path for path in directory.rglob("*") if path.is_file())
    if any(path.is_symlink() or not path.resolve().is_relative_to(directory.resolve()) for path in files):
        raise PackageError("证据包含外部链接")
    actual = {path.relative_to(directory).as_posix() for path in files if path != manifest}
    if not listed or set(listed) != actual:
        raise PackageError(f"{directory.name} 的文件与 SHA-256 清单不一致")
    for name, checksum in listed.items():
        if _digest(directory / name) != checksum:
            raise PackageError(f"{directory.name}/{name} 的 SHA-256 与清单不符")
    return files



def check_data(name: str, data: bytes, secrets: list[bytes]) -> None:
    if FORBIDDEN.search(name):
        raise PackageError(f"不允许打包的路径：{name}")
    if any(secret in data for secret in secrets) or KEY_PATTERN.search(data):
        raise PackageError(f"疑似包含 API Key：{name}")
    if name.endswith(".pptx"):
        with zipfile.ZipFile(io.BytesIO(data)) as slides:
            for item in slides.namelist():
                if item.lower().endswith((".bin", ".exe", ".zip", ".pptx")):
                    raise PackageError(f"拒绝幻灯片中的嵌入附件：{item}")
                check_data(item, slides.read(item), secrets)


def scan(entries: list[tuple[Path, str]], secrets: list[bytes]) -> None:
    for source, name in entries:
        check_data(name, source.read_bytes(), secrets)


def manifest(files: dict[str, bytes]) -> bytes:
    return "".join(f"{hashlib.sha256(data).hexdigest()}  {name}\n" for name, data in sorted(files.items())).encode()


def export_run(path: Path) -> tuple[dict[str, bytes], dict]:
    """Keep original result, plan and screenshots. Traces may embed application sources."""
    paths = verify_run(path)
    files = {}
    for source in paths:
        name = source.relative_to(path).as_posix()
        if name in {"result.json", "plan.json", "report.html"} or re.fullmatch(r"evidence/R\d+/step-\d+\.png", name):
            files[name] = source.read_bytes()
    data = json.loads(files["result.json"])
    if data["id"] != path.name or data["state"] != "completed":
        raise PackageError(f"运行未结束或目录不匹配：{path.name}")
    if "plan.json" not in files or hashlib.sha256(files["plan.json"]).hexdigest() != data["plan_sha256"]:
        raise PackageError(f"计划 SHA-256 不匹配：{path.name}")
    page = files["report.html"].decode()
    page = re.sub(r'<p class="trace">.*?</p>', "", page, flags=re.S)
    page = page.replace("<body>", '<body><p style="text-align:center;color:#475569">评审副本保留逐步截图，'
                        '原始 Playwright Trace 仅在本机保存。</p>', 1)
    for target in re.findall(r'(?:href|src)="([^"]+)"', page):
        if target not in files and target != "manifest.sha256":
            raise PackageError(f"报告引用缺失：{target}")
    files["report.html"] = page.encode()
    files["manifest.sha256"] = manifest(files)
    return files, data


def index_page(evidence: list[dict]) -> bytes:
    rows = []
    for item in evidence:
        rid = item["id"]
        counts = item["summary"]
        failed = "、".join(c["id"] for c in item["cases"] if c["status"] == "failed") or "无"
        label = "交付版" if item["variant"] == "broken" else "修复版"
        if not item["variant"]:
            label = "TodoMVC 缺陷副本" if counts["failed"] else "TodoMVC 正常版"
        channels = {"20261210T1045": "录屏 MCP", "20261210T1047": "录屏技能",
                    "20261127T132": "MCP", "20261127T135": "网页技能"}
        channel = next((v for k, v in channels.items() if rid.startswith(k)), "")
        rows.append(f'<tr><td>{channel} {label}</td><td><a href="{rid}/report.html">{rid}</a></td>'
                    f'<td>{counts["passed"]} / {len(item["cases"])}</td><td>{html.escape(failed)}</td>'
                    f'<td><a href="{rid}/plan.json">{item["plan_sha256"][:12]}</a></td>'
                    f'<td><a href="{rid}/result.json">结果</a>　<a href="{rid}/manifest.sha256">清单</a></td></tr>')
    return ("""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>Jiuwen Acceptance 运行证据</title>
<style>body{font:16px/1.6 "Microsoft YaHei",sans-serif;color:#182943;max-width:1150px;margin:5vh auto;padding:0 3%}
h1{font-size:30px;margin-bottom:8px}p{color:#435670}table{width:100%;border-collapse:collapse;margin:24px 0}
th{background:#16355b;color:white}td,th{text-align:left;padding:12px 10px;border-bottom:1px solid #d7e2ef}
tbody tr:nth-child(even){background:#f3f7fc}a{color:#164fb1;text-underline-offset:4px}
td:nth-child(2),td:nth-child(5){font:15px Consolas,monospace}div{overflow:auto}</style>
<h1>Jiuwen Acceptance 运行证据</h1>
<p>点击运行编号查看逐步截图。前四行对应演示视频的两条 JiuwenSwarm 路径。点击摘要可读原始计划。</p>
<div><table><thead><tr><th>场景</th><th>运行编号</th><th>通过</th><th>未通过</th><th>计划摘要前 12 位</th>
<th>原始结果与副本校验</th></tr></thead><tbody>""" + "".join(rows) + """</tbody></table></div>
<p>看板 R4 检查刷新后是否保留任务，TodoMVC R4 检查清除已完成项后是否保留未完成项。两项缺陷均为演示时主动注入。</p>
<p>原始结果中 trace 字段记录本机轨迹位置。本副本省略轨迹，只移除报告的轨迹链接并加注说明，计划、结果和逐步截图按原字节保留。</p></html>""").encode()


def package(root: Path, output: Path, runs: list[str], materials: dict[str, Path], *, revision: str) -> Path:
    require_clean(root)
    if not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise PackageError("请指定公开源码的完整 Git 提交号")
    if not runs or len(runs) != len(set(runs)) or any(not RUN_ID.fullmatch(r) for r in runs):
        raise PackageError("请提供不重复的有效运行编号")
    content = {name: (root / name).read_bytes() for name in DOCS}
    for key, name in MATERIALS.items():
        source = materials.get(key)
        if not source or source.suffix.lower() != Path(name).suffix or not source.is_file():
            raise PackageError(f"缺少材料或格式错误：{name}")
        content[name] = source.read_bytes()
    readme = (root / "tools" / "review.md.in").read_text(encoding="utf-8")
    content["README.md"] = readme.replace("{{REVISION}}", revision).encode()
    evidence = []
    for rid in runs:
        files, record = export_run(root / "runs" / rid)
        evidence.append(record)
        content.update({f"docs/evidence/{rid}/{name}": data for name, data in files.items()})
    content["docs/evidence/index.html"] = index_page(evidence)
    content["SHA256SUMS.txt"] = manifest(content)
    secrets = known_secrets(root)
    for name, data in content.items():
        if not data:
            raise PackageError(f"文件为空：{name}")
        check_data(name, data, secrets)
    output.mkdir(parents=True, exist_ok=True)
    archive = output / ARCHIVE
    temporary = archive.with_suffix(".zip.tmp")
    try:
        with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as bundle:
            for name, data in content.items():
                bundle.writestr(f"{TITLE}/{name}", data)
        if temporary.stat().st_size > LIMIT_BYTES:
            raise PackageError("压缩包超过 500 MB 上限")
        with zipfile.ZipFile(temporary) as bundle:
            if bundle.testzip():
                raise PackageError("压缩包校验失败")
        temporary.replace(archive)
    finally:
        temporary.unlink(missing_ok=True)
    return archive


def main() -> int:
    parser = argparse.ArgumentParser(description="按 DEMO 专项要求打包评审材料，源码仅提供仓库链接")
    parser.add_argument("--revision", required=True, help="GitHub 公开源码的完整 Git 提交号")
    parser.add_argument("--run", action="append", required=True, help="随附的运行编号，可重复")
    for key, name in MATERIALS.items():
        parser.add_argument(f"--{key}", type=Path, required=True, help=name)
    parser.add_argument("--output", type=Path, default=ROOT / "dist", help="输出目录")
    args = parser.parse_args()
    materials = {key: getattr(args, key).resolve() for key in MATERIALS}
    try:
        path = package(ROOT, args.output.resolve(), args.run, materials, revision=args.revision)
    except (PackageError, OSError, ValueError, zipfile.BadZipFile, subprocess.CalledProcessError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print(f"已生成 {path}，共 {len(args.run)} 组运行记录，{path.stat().st_size / 1e6:.1f} MB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
