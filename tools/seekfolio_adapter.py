"""Optional live SeekFolio adapter. Run with SeekFolio's own Python and src directory."""
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory


def main():
    sys.path.insert(0, str(Path(sys.argv[1]).resolve() / "src"))
    from seekfolio.config import AppPaths
    from seekfolio.library import Library
    from seekfolio.storage import LocalStore
    from seekfolio.search import Search

    with TemporaryDirectory(prefix="acceptance-library-") as folder:
        root = Path(folder)
        paths = AppPaths.resolve(root / "fresh")
        paths.prepare()
        store = LocalStore(paths.database)
        store.initialize()
        library = Library(paths, store)
        samples = json.loads(sys.stdin.readline())
        files = []
        for name, text in samples.items():
            if name != Path(name).name or not name.endswith(".txt") or ":" in name:
                raise ValueError("invalid synthetic document")
            path = root / name
            path.write_text(text, encoding="utf-8")
            files.append(path)
        if library.import_files(files).count != len(files):
            raise RuntimeError("Failed to index synthetic samples")
        engine = Search(library)
        print("READY", flush=True)
        for line in sys.stdin:
            query, mode = json.loads(line)
            if mode not in {"keyword", "filename"}:
                raise ValueError("Unsupported search mode")
            hits = engine.find(query, mode=mode, wait_for_vectors=False).hits
            print(json.dumps(sorted(hit.file.name for hit in hits)), flush=True)


if __name__ == "__main__":
    main()
