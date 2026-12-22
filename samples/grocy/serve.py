"""在本机启动一个未经修改的 Grocy 发行版，供验收使用。

用法：python samples/grocy/serve.py --app <解压后的 Grocy 目录> --php <php.exe> --php-ini <php.ini> --port 8820

PHP 自带的开发服务器一次只处理一个连接，浏览器预先打开的空连接会让它停住。
这里在前面放一层转发：静态文件直接返回，其余请求收完整后再逐个交给 PHP。只监听 127.0.0.1。
"""
from __future__ import annotations

import argparse
import http.client
import mimetypes
import socket
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

HOST = "127.0.0.1"
HOP = {"connection", "keep-alive", "transfer-encoding", "content-length", "host"}


def handler(public: Path, port: int, backend: int) -> type[BaseHTTPRequestHandler]:
    lock = threading.Lock()

    class Front(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def reply(self, status: int, headers: list[tuple[str, str]], body: bytes) -> None:
            self.send_response(status)
            for name, value in headers:
                self.send_header(name, value)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def handle_request(self) -> None:
            if self.headers.get("Host") != f"{HOST}:{port}":
                return self.reply(403, [], b"")
            body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            path = (public / unquote(urlsplit(self.path).path).lstrip("/")).resolve()
            if self.command == "GET" and path.is_relative_to(public) and path.is_file() and path.suffix != ".php":
                kind = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
                return self.reply(200, [("Content-Type", kind), ("Cache-Control", "max-age=600")], path.read_bytes())
            headers = {k: v for k, v in self.headers.items() if k.lower() not in HOP}
            headers["Host"] = f"{HOST}:{port}"
            with lock:
                connection = http.client.HTTPConnection(HOST, backend, timeout=60)
                try:
                    connection.request(self.command, self.path, body or None, headers)
                    response = connection.getresponse()
                    data = response.read()
                finally:
                    connection.close()
            self.reply(response.status, [(k, v) for k, v in response.getheaders() if k.lower() not in HOP], data)

        do_GET = do_POST = do_PUT = do_DELETE = do_HEAD = handle_request

        def log_message(self, *_: object) -> None:
            pass

    return Front


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--app", type=Path, required=True)
    parser.add_argument("--php", type=Path, required=True)
    parser.add_argument("--php-ini", type=Path, required=True)
    parser.add_argument("--port", type=int, required=True)
    args = parser.parse_args()
    public = (args.app / "public").resolve(strict=True)
    with socket.socket() as probe:
        probe.bind((HOST, 0))
        backend = probe.getsockname()[1]
    php = subprocess.Popen(
        [str(args.php.resolve(strict=True)), "-c", str(args.php_ini.resolve(strict=True)), "-S", f"{HOST}:{backend}", "-t", str(public)],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    try:
        for _ in range(50):
            with socket.socket() as probe:
                if probe.connect_ex((HOST, backend)) == 0:
                    break
            time.sleep(0.1)
        print(f"Grocy 已启动：http://{HOST}:{args.port}/", flush=True)
        ThreadingHTTPServer((HOST, args.port), handler(public, args.port, backend)).serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        php.terminate()


if __name__ == "__main__":
    main()
