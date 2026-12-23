from __future__ import annotations

import base64
import importlib.util
import hashlib
import json
import shutil
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path

from acceptance_agent.evidence import Run
from acceptance_agent.demo import demo_plan
from acceptance_agent.schema import Target

_SPEC = importlib.util.spec_from_file_location(
    "package_submission", Path(__file__).resolve().parents[1] / "tools" / "package_submission.py",
)
packaging = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(packaging)

FAKE_KEY = "sk-" + "a1B2c3D4e5" * 3


def _git(root: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.name=test", "-c", "user.email=test@example.invalid", *args],
        cwd=root, check=True, capture_output=True,
    )


class PackageTests(unittest.TestCase):
    def setUp(self):
        location = tempfile.TemporaryDirectory()
        self.addCleanup(location.cleanup)
        self.root = Path(location.name) / "project"
        self.root.mkdir()
        (self.root / "README.md").write_text("# demo\n", encoding="utf-8")
        (self.root / "CLAUDE.md").write_text("agent notes\n", encoding="utf-8")
        (self.root / "pyproject.toml").write_text('[project]\nversion = "9.9.9"\n', encoding="utf-8")
        (self.root / ".gitignore").write_text(".model.json\nruns/\n", encoding="utf-8")
        (self.root / ".model.json").write_text(json.dumps({"api_key": FAKE_KEY}), encoding="utf-8")
        for name in (*packaging.DOCS, "tools/review.md.in"):
            file = self.root / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(b"review {{REVISION}}")
        self.materials = {}
        for kind, name in packaging.MATERIALS.items():
            file = Path(location.name) / Path(name).name
            if kind == "slides":
                with zipfile.ZipFile(file, "w") as slides:
                    slides.writestr("ppt/slides/slide1.xml", "<slide/>")
            else:
                file.write_bytes(b"media")
            self.materials[kind] = file
        _git(self.root, "init", "-q")
        _git(self.root, "add", "-A")
        _git(self.root, "commit", "-q", "-m", "test: prepare packaging fixture")
        plan = demo_plan()
        run = Run(self.root / "runs", Target(base_url="http://127.0.0.1:3000"),
                  [case.requirement for case in plan.cases], "demo", variant="broken")
        run.save_plan(plan)
        (run.path / "trace.zip").write_bytes(b"private page code")
        run.data["cases"][0]["trace"] = "trace.zip"
        run.finish("completed", "示例")
        self.run_id = run.data["id"]
        self.output = Path(location.name) / "dist"

    def pack(self):
        return packaging.package(self.root, self.output, [self.run_id], self.materials, revision="a" * 40)

    def test_archive_holds_documents_and_media_only_with_evidence_printed(self):
        archive = self.pack()
        self.assertEqual(archive.name, "openJiuwen创新大赛创意作品_我们两个真厉害队.zip")
        prefix = packaging.TITLE + "/"
        with zipfile.ZipFile(archive) as bundle:
            names = {n.removeprefix(prefix) for n in bundle.namelist()}
            self.assertIn(b"a" * 40, bundle.read(prefix + "README.md"))
            self.assertTrue(set(packaging.MATERIALS.values()) <= names)
            for name in (f"docs/evidence/{self.run_id}.pdf", "docs/evidence/index.pdf"):
                self.assertTrue(bundle.read(prefix + name).startswith(b"%PDF-"), name)
            self.assertLessEqual({Path(n).suffix for n in names}, {".md", ".txt", ".pdf", ".pptx", ".mp4", ".png"})
            self.assertNotIn("CLAUDE.md", names)
            sums = bundle.read(prefix + "SHA256SUMS.txt").decode().splitlines()
            self.assertEqual(len(sums), len(names) - 1)
            for line in sums:
                sha, name = line.split("  ", 1)
                self.assertEqual(sha, hashlib.sha256(bundle.read(prefix + name)).hexdigest())

        shot = b"\x89PNG first", b"\x89PNG second"
        report = ('<html><head></head><body><nav class="files"><a href="plan.json">验收计划</a> · '
                  '<a href="result.json">结果 JSON</a><span>来源</span></nav><a href="evidence/R1/start.png">前</a>'
                  '<a href="evidence/R1/step-01.png"><img src="evidence/R1/step-01.png"></a>'
                  '<p class="trace"><a href="evidence/R1/trace.zip">轨迹</a></p><footer></footer></body></html>')
        files = {"report.html": report.encode(), "evidence/R1/step-01.png": shot[1], "evidence/R1/start.png": shot[0]}
        page = packaging.printable_run(files)
        for data in shot:
            self.assertIn(base64.b64encode(data).decode(), page)
        self.assertLess(page.index("R1 · 操作前"), page.index("R1 · 第 1 步之后"))
        self.assertIn('href="#shot-1-0"', page)
        self.assertIn('id="shot-1-0"', page)
        for gone in ("plan.json", "result.json", "trace.zip", 'src="evidence', 'href="evidence'):
            self.assertNotIn(gone, page)
        del files["evidence/R1/start.png"]
        with self.assertRaisesRegex(packaging.PackageError, "报告引用缺失"):
            packaging.printable_run(files)

    def test_ships_linked_images_and_prints_named_records(self):
        document = self.root / packaging.DOCS[0]
        image = document.parent / "images" / "shot.png"
        image.parent.mkdir(parents=True, exist_ok=True)
        image.write_bytes(b"png")
        document.write_text("![图](images/shot.png)", encoding="utf-8")
        _git(self.root, "add", "-A")
        _git(self.root, "commit", "-q", "-m", "test: link an image")
        record = self.root.parent / "transcript.txt"
        record.write_text("对话记录", encoding="utf-8")
        archive = packaging.package(self.root, self.output, [self.run_id], self.materials, revision="a" * 40,
                                    attachments={"docs/evidence/swarm/transcript.txt": record})
        prefix = packaging.TITLE + "/"
        with zipfile.ZipFile(archive) as bundle:
            linked = (Path(packaging.DOCS[0]).parent / "images" / "shot.png").as_posix()
            self.assertEqual(bundle.read(prefix + linked), b"png")
            self.assertTrue(bundle.read(prefix + packaging.RECORDS).startswith(b"%PDF-"))
            self.assertNotIn(prefix + "docs/evidence/swarm/transcript.txt", bundle.namelist())
        self.assertIn("对话记录", packaging.records_page({"swarm/transcript.txt": record.read_bytes()}))
        with self.assertRaisesRegex(packaging.PackageError, "docs/evidence"):
            packaging.package(self.root, self.output, [self.run_id], self.materials, revision="a" * 40,
                              attachments={"README.md": record})
        record.write_text("key " + FAKE_KEY, encoding="utf-8")
        with self.assertRaisesRegex(packaging.PackageError, "API Key"):
            packaging.package(self.root, self.output, [self.run_id], self.materials, revision="a" * 40,
                              attachments={"docs/evidence/swarm/transcript.txt": record})

    def test_refuses_edited_evidence_uncommitted_sources_and_keys(self):
        result = self.root / "runs" / self.run_id / "result.json"
        raw = result.read_bytes()
        result.write_bytes(raw + b" ")
        with self.assertRaisesRegex(packaging.PackageError, "SHA-256"):
            self.pack()
        result.write_bytes(raw)
        with zipfile.ZipFile(self.materials["slides"], "a") as slides:
            slides.writestr("ppt/notesSlides/notesSlide1.xml", FAKE_KEY)
        with self.assertRaisesRegex(packaging.PackageError, "API Key"):
            self.pack()
        (self.root / "README.md").write_text("changed", encoding="utf-8")
        with self.assertRaisesRegex(packaging.PackageError, "未提交"):
            self.pack()
        self.assertFalse((self.output / packaging.ARCHIVE).exists())

    def test_scan_flags_key_shaped_strings_without_a_local_config(self):
        sample = self.root / "notes.txt"
        sample.write_text("token sk-" + "Z" * 32, encoding="utf-8")
        with self.assertRaises(packaging.PackageError):
            packaging.scan([(sample, "docs/notes.txt")], [])
        packaging.scan([(self.root / "README.md", "docs/README.md")], [FAKE_KEY.encode()])


if shutil.which("git") is None:  # pragma: no cover - the project is developed in a git checkout
    del PackageTests


if __name__ == "__main__":
    unittest.main()
