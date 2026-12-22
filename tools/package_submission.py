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
ARCHIVE = "openJiuwen创新大赛创意作品_我们两个真厉害队.zip"
LIMIT_BYTES = 500_000_000
DOCS = ("docs/architecture.md", "docs/technical_solution.md", "docs/deployment.md",
        "docs/validation-grocy.md", "docs/images/architecture.png", "ecosystem/ecosystem_report.md")
MATERIALS = {"video": "demo/demo_video.mp4", "slides": "presentation/defense.pptx",
             "report": "docs/technical_report.pdf", "stability": "docs/stability.md",
             "events": "docs/stability.jsonl"}
FORBIDDEN = re.compile(r"(?:^|/)(?:\.model\.json|\.env|\.venv|\.swarm-venv|\.swarm-runtime|logs)(?:/|$)")
KEY_PATTERN = re.compile(rb"\bsk-[A-Za-z0-9_-]{20,}")
KEY_ENVIRONMENT = ("DEEPSEEK_API_KEY", "JIUWEN_API_KEY", "OPENAI_API_KEY")
RUN_ID = re.compile(r"\d{8}T\d{6}-[0-9a-f]{10}")
IMAGE_LINK = re.compile(r"!\[[^\]]*\]\(([^)\s]+)\)")
ATTACHMENT = re.compile(r"docs/evidence/[\w.-]+(?:/[\w.-]+)*\.(?:json|txt|md)")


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
        if name in {"result.json", "plan.json", "report.html", "review.json", "issues.md"} or re.fullmatch(r"evidence/R\d+/(?:step-\d+|start)\.png", name):
            files[name] = source.read_bytes()
    data = json.loads(files["result.json"])
    if data["id"] != path.name or data["state"] not in {"completed", "planned"}:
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
        labels = {"broken": "任务看板交付版", "fixed": "任务看板修复版",
                  "counter": "TodoMVC 计数注错", "normal": "TodoMVC 原版"}
        label = labels.get(item.get("variant"), "购物车" if len(item["cases"]) == 2 else "TodoMVC")
        channel = item.get("_channel", "")
        planned = item["state"] == "planned"
        if planned:
            label += " / 待执行"
        score = "仅规划" if planned else f'{counts["passed"]} / {len(item["cases"])}'
        rows.append(f'<tr><td>{html.escape(channel or label)}</td><td><a href="{rid}/report.html">{rid}</a></td>'
                    f'<td>{score}</td><td>{html.escape(failed)}</td>'
                    f'<td><a href="{rid}/plan.json">{item["plan_sha256"][:12]}</a></td>'
                    f'<td><a href="{rid}/result.json">结果</a>　<a href="{rid}/manifest.sha256">清单</a></td></tr>')
    return ("""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>Jiuwen Acceptance 运行证据</title>
<style>body{font:16px/1.6 "Microsoft YaHei",sans-serif;color:#182943;max-width:1150px;margin:5vh auto;padding:0 3%}
h1{font-size:30px;margin-bottom:8px}p{color:#435670}table{width:100%;border-collapse:collapse;margin:24px 0}
th{background:#16355b;color:white}td,th{text-align:left;padding:12px 10px;border-bottom:1px solid #d7e2ef}
tbody tr:nth-child(even){background:#f3f7fc}a{color:#164fb1;text-underline-offset:4px}
td:nth-child(2),td:nth-child(5){font:15px Consolas,monospace}div{overflow:auto}</style>
<h1>Jiuwen Acceptance 运行证据</h1>
<p>点击运行编号查看逐步截图。待执行的计划不计为通过。点击摘要可读原始计划。</p>
<div><table><thead><tr><th>场景</th><th>运行编号</th><th>通过</th><th>未通过</th><th>计划摘要前 12 位</th>
<th>原始结果与副本校验</th></tr></thead><tbody>""" + "".join(rows) + """</tbody></table></div>
<p>看板 R4 检查刷新后的任务，TodoMVC R2 检查剩余计数。注错由演示者控制，原版与注错版分别执行。</p>
<p>原始结果中 trace 字段记录本机轨迹位置。本副本省略轨迹，只移除报告的轨迹链接并加注说明，计划、结果和逐步截图按原字节保留。</p></html>""").encode()


def comparison_page(data, original):
    stats = data["summary"]
    title = "模型原始计划的覆盖边界" if original else "四个本机应用的断言对照实验"
    groups = {"board": "任务看板", "todo": "TodoMVC", "shop": "文具店订单", "search": "资料检索"}
    rows = []
    cards = []
    for app, name in groups.items():
        selected = [r for r in data["rows"] if r["app"] == app]
        if not selected:
            continue
        faults = [r for r in selected if r["fault"]]
        numbers = [sum(bool(r[a]["failed"]) for r in faults) for a in ("original", "reviewed")]
        bars = "".join(f'<div class="plot"><i style="width:{100*n/len(faults):.2f}%"></i></div>'
                       f'<b>{n} / {len(faults)}</b>' for n in numbers)
        cards.append(f'<section><strong>{name}</strong><span>{selected[0]["size"]} 条需求</span>{bars}</section>')
        for row in selected:
            cells = []
            for arm in ("original", "reviewed"):
                r = row[arm]
                outcome = ("检出 " + "、".join(r["failed"]) if r["failed"] else "漏检") if row["fault"] else "正常页"
                cells.append(f'<td><a href="{r["run"]}/report.html">{html.escape(outcome)}</a>　'
                             f'{r["passed"]}/{row["size"]} 通过</td>')
            rows.append(f'<tr><td>{name}</td><td>{html.escape(row["fault"] or "无注错")}</td>{"".join(cells)}</tr>')
    summary = []
    for arm, title2 in (("original", "原计划"), ("reviewed", "审查后")):
        v = stats[arm]
        summary.append(f'<p>{title2}检出 <em>{v["caught"]} / {stats["faults"]}</em>　'
                       f'正常页误报 {v["false_positives"]} / {stats["requirements"]}　'
                       f'累计执行 {v["seconds"]:.2f} 秒　模型调用 {v["calls"]} 次</p>')
    scope = ("复用历史模型生成的 5 条用例，未增加需求。两个漏检版本涉及两项计数和新增后的输入框。"
             if original else "固定用例含人工设计的弱断言。每次只注入一处改动，数字仅适用于本组样本。")
    return f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{title}</title>
<style>
body{{font:17px/1.65 "Microsoft YaHei",sans-serif;color:#182943;max-width:1100px;margin:6vh auto;padding:0 4%}}
header{{color:#2453bc;font-weight:bold}}h1{{font-size:38px;line-height:1.3;margin:12px 0 16px}}
em{{font-style:normal;font-weight:bold;font-size:28px}}p{{margin:6px 0}}
section{{display:grid;grid-template-columns:16% 12% 25% 9% 25% 9%;gap:.8%;align-items:center;padding:17px 0;border-bottom:1px solid #dae1ea}}
section span,small{{color:#50627a}}.plot{{background:#eef2f8;height:16px}}i{{display:block;height:100%;background:#6f87b1}}
.plot:last-of-type i{{background:#007968}}aside{{margin-top:24px;padding:16px 20px;background:#f2f6fc}}
a{{color:#1848b8}}table{{width:100%;border-collapse:collapse;margin-top:22px}}td,th{{text-align:left;padding:12px;border-bottom:1px solid #d8dfe9}}
th{{background:#162e51;color:white}}h2{{margin-top:44px}}@media(max-width:650px){{body{{font-size:13px}}h1{{font-size:25px}}section{{grid-template-columns:24% 16% 17% 10% 17% 10%}}td,th{{padding:4px}}}}
</style><header>Jiuwen Acceptance　/　浏览器实测</header><h1>{title}</h1>
{''.join(summary)}<section><strong>被测应用</strong><span>用例数</span><b>原计划检出</b><b></b><b>审查后检出</b><b></b></section>
{''.join(cards)}<aside>{scope}<br>检出按注错版本计数，每个版本最多记一次。误报按正常页需求计数。两组使用相同的页面和操作。</aside>
<h2>逐项证据</h2><a href="records.html">全部运行编号与摘要</a>　<a href="results.json">下载实验数据</a>
<table><thead><tr><th>应用</th><th>改动</th><th>原计划</th><th>审查后</th></tr></thead><tbody>{''.join(rows)}</tbody></table></html>""".encode()


def add_benchmark(content: dict[str, bytes], directory: Path, *, original=False):
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from tools.benchmark import summarize
    from tools.benchmark_cases import SUITES, FAULTS

    data = json.loads((directory / "results.json").read_bytes())
    prefix = "docs/model-control" if original else "docs/benchmark"
    suites = ["todo"] if original else list(SUITES)
    expected = {(app, fault[0] if fault else None) for app in suites for fault in [None, *FAULTS[app]]}
    rows = data["rows"]
    if len(rows) != len(expected) or {(r["app"], r["fault"]) for r in rows} != expected:
        raise PackageError("注错清单缺失或重复")
    if data["summary"] != summarize(rows):
        raise PackageError("注错汇总与原始记录不一致")
    evidence, plans, ids = [], {}, set()
    apps = {"board": "看板", "todo": "TodoMVC", "search": "检索", "shop": "订单"}
    for row in rows:
        for arm, title in (("original", "原计划"), ("reviewed", "审查后")):
            result = row[arm]
            rid = result["run"]
            if not RUN_ID.fullmatch(rid) or rid in ids:
                raise PackageError("注错运行编号不合法或重复")
            ids.add(rid)
            files, record = export_run(directory / "runs" / rid)
            failures = [c["id"] for c in record["cases"] if c["status"] == "failed"]
            if (record["state"] != "completed" or record["verdict"] not in {"passed", "failed"}
                    or row["size"] != len(record["cases"]) or record["summary"]["passed"] != result["passed"]
                    or record["plan_sha256"] != result["sha256"] or record["elapsed_seconds"] != result["seconds"]
                    or result["calls"] != len(record["model_calls"]) or failures != result["failed"]
                    or record["summary"]["not_run"] or record["summary"]["error"]
                    or plans.setdefault((row["app"], arm), result["sha256"]) != result["sha256"]):
                raise PackageError(f"实验结果与证据不匹配 {rid}")
            record["_channel"] = " / ".join([apps[row["app"]], row["fault"] or "正常页", title])
            evidence.append(record)
            content.update({f"{prefix}/{rid}/{name}": file for name, file in files.items()})
    content[f"{prefix}/records.html"] = index_page(evidence)
    content[f"{prefix}/index.html"] = comparison_page(data, original)
    content[f"{prefix}/results.json"] = (directory / "results.json").read_bytes()


def run_directory(root: Path, run: str) -> Path:
    """A run is named by its id under runs/, or given as the path of an archived run directory."""
    path = Path(run) if ("/" in run or "\\" in run) else root / "runs" / run
    return path if path.is_absolute() else root / path


def linked_images(root: Path, documents: tuple[str, ...]) -> dict[str, bytes]:
    """Images that the shipped Markdown documents display, at the same relative paths."""
    images = {}
    for name in documents:
        if not name.endswith(".md"):
            continue
        folder = Path(name).parent
        for target in IMAGE_LINK.findall((root / name).read_text(encoding="utf-8")):
            if "://" in target:
                continue
            path = (folder / target).as_posix()
            source = (root / path).resolve()
            if not source.is_relative_to(root.resolve()) or not source.is_file():
                raise PackageError(f"{name} 引用的图片不存在：{target}")
            images[Path(path).as_posix()] = source.read_bytes()
    return images


def package(root: Path, output: Path, runs: list[str], materials: dict[str, Path], *, revision: str, benchmark: Path | None = None,
            labels: dict[str, str] | None = None, control: Path | None = None,
            attachments: dict[str, Path] | None = None) -> Path:
    require_clean(root)
    if not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise PackageError("请指定公开源码的完整 Git 提交号")
    names = [run_directory(root, r).name for r in runs]
    if not runs or len(names) != len(set(names)) or any(not RUN_ID.fullmatch(n) for n in names):
        raise PackageError("请提供不重复的有效运行编号")
    content = {name: (root / name).read_bytes() for name in DOCS}
    content.update(linked_images(root, DOCS))
    for name, source in (attachments or {}).items():
        if not ATTACHMENT.fullmatch(name) or not source.is_file():
            raise PackageError(f"附件须是 docs/evidence/ 下的 json、txt 或 md 文件：{name}")
        content[name] = source.read_bytes()
    for key, name in MATERIALS.items():
        source = materials.get(key)
        if not source or source.suffix.lower() != Path(name).suffix or not source.is_file():
            raise PackageError(f"缺少材料或格式错误：{name}")
        content[name] = source.read_bytes()
    readme = (root / "tools" / "review.md.in").read_text(encoding="utf-8")
    content["README.md"] = readme.replace("{{REVISION}}", revision).encode()
    evidence = []
    for run in runs:
        files, record = export_run(run_directory(root, run))
        rid = record["id"]
        record["_channel"] = (labels or {}).get(rid, "")
        evidence.append(record)
        content.update({f"docs/evidence/{rid}/{name}": data for name, data in files.items()})
    content["docs/evidence/index.html"] = index_page(evidence)
    if benchmark:
        add_benchmark(content, benchmark)
    if control:
        add_benchmark(content, control, original=True)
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
    parser.add_argument("--control", type=Path, help="原始五条需求的独立实验")
    parser.add_argument("--benchmark", type=Path, help="包含 results.json 和 runs 的实测目录")
    parser.add_argument("--labels", type=Path, help="运行编号与场景名称对照 JSON")
    parser.add_argument("--revision", required=True, help="GitHub 公开源码的完整 Git 提交号")
    parser.add_argument("--run", action="append", required=True, help="随附的运行编号或运行目录，可重复")
    parser.add_argument("--attach", action="append", default=[], metavar="源文件=包内路径",
                        help="另附的实验记录，包内路径须在 docs/evidence/ 下，可重复")
    for key, name in MATERIALS.items():
        parser.add_argument(f"--{key}", type=Path, required=True, help=name)
    parser.add_argument("--output", type=Path, default=ROOT / "dist", help="输出目录")
    args = parser.parse_args()
    materials = {key: getattr(args, key).resolve() for key in MATERIALS}
    attachments = {}
    for item in args.attach:
        source, separator, name = item.rpartition("=")
        if not separator:
            parser.error(f"--attach 的格式是 源文件=包内路径：{item}")
        attachments[name] = Path(source).resolve()
    try:
        path = package(ROOT, args.output.resolve(), args.run, materials, revision=args.revision, benchmark=args.benchmark, control=args.control,
                       labels=json.loads(args.labels.read_bytes()) if args.labels else None, attachments=attachments)
    except (PackageError, OSError, ValueError, zipfile.BadZipFile, subprocess.CalledProcessError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print(f"已生成 {path}，共 {len(args.run)} 组运行记录，{path.stat().st_size / 1e6:.1f} MB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
