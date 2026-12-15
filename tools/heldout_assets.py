"""Download pinned, unmodified browser builds into an experiment directory, without npm install scripts."""
import base64
import concurrent.futures
import hashlib
import io
import json
from pathlib import Path
import tarfile
from urllib.request import urlopen

LIBS = {
    "dayjs": ("1.11.20", "1.11.21", "dayjs.min.js"),
    "currency.js": ("2.0.1", "2.0.2", "dist/currency.min.js"),
    "marked": ("18.4.1", "18.4.2", "lib/marked.umd.js"),
}


def fetch(key):
    lib, version, member = key
    prefix = "https://registry.npmjs.org/" + lib
    meta = json.load(urlopen(prefix + "/" + version, timeout=25))
    url = f"{prefix}/-/{lib}-{version}.tgz"
    raw = urlopen(url, timeout=30).read()
    integrity = "sha512-" + base64.b64encode(hashlib.sha512(raw).digest()).decode()
    if integrity != meta["dist"]["integrity"]:
        raise ValueError("npm integrity mismatch")
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:gz") as tar:
        js = tar.extractfile("package/" + member).read()
    return f"{lib}-{version}.js", js, dict(url=url, integrity=integrity, member=member,
        license=meta.get("license"), sha256=hashlib.sha256(js).hexdigest())


def prepare(folder: Path):
    folder.mkdir(parents=True, exist_ok=True)
    lock = {}
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        for name, data, record in pool.map(fetch, [(n,v,m) for n,(a,b,m) in LIBS.items() for v in (a,b)]):
            lock[name] = record
            (folder / name).write_bytes(data)
    return lock


if __name__ == "__main__":
    out = Path("dist/r4/blind")
    lock = prepare(out / "assets")
    (out / "lock.json").write_text(json.dumps(lock, indent=2), encoding="utf-8")
    print(list(lock))
