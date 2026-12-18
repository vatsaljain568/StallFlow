"""Local frontend server: static files plus a same-origin proxy to the API on :8010.

Local development only. In production Caddy serves these files and proxies /api,
and organisers sign in with Cognito instead of the /dev/login shortcut below.
"""

import http.client
import json
import subprocess
import sys
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 5173
API = ("127.0.0.1", 8010)
HOSTS = {f"localhost:{PORT}", f"127.0.0.1:{PORT}"}
FORWARD = (
    "host",
    "origin",
    "authorization",
    "cookie",
    "content-type",
    "x-csrf-token",
    "idempotency-key",
)


class Handler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass  # never log request lines or headers

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def reply(self, status, body, headers=()):
        self.send_response(status)
        for key, value in headers:
            self.send_header(key, value)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def proxy(self):
        length = int(self.headers.get("content-length") or 0)
        body = self.rfile.read(length) if length else None
        headers = {k: v for k, v in self.headers.items() if k.lower() in FORWARD}
        conn = http.client.HTTPConnection(*API, timeout=60)
        try:
            conn.request(self.command, self.path, body, headers)
            res = conn.getresponse()
            data = res.read()
            keep = [
                (k, v)
                for k, v in res.getheaders()
                if k.lower() in ("content-type", "set-cookie", "content-disposition")
            ]
            self.reply(res.status, data, keep)
        except OSError:
            error = {
                "error": {"code": "API_DOWN", "message": "The API is not running on port 8010."}
            }
            self.reply(503, json.dumps(error).encode(), [("Content-Type", "application/json")])
        finally:
            conn.close()

    def dev_login(self):
        # Refuse other hosts and other origins, so no web page can fetch a token.
        if (
            self.headers.get("host") not in HOSTS
            or self.headers.get("origin") != f"http://{self.headers.get('host')}"
        ):
            return self.reply(403, b"forbidden")
        out = subprocess.run(
            ["uv", "run", "python", "-m", "app.cli.dev_token", "--user", "organiser"],
            cwd=ROOT.parent / "backend",
            capture_output=True,
            text=True,
        )
        if out.returncode:
            return self.reply(503, b"dev sign-in unavailable")
        token = out.stdout.strip().splitlines()[-1]
        self.reply(
            200, json.dumps({"token": token}).encode(), [("Content-Type", "application/json")]
        )

    def do_GET(self):
        return self.proxy() if self.path.startswith("/api/") else super().do_GET()

    def do_POST(self):
        if self.path == "/dev/login":
            return self.dev_login()
        return self.proxy()

    do_PUT = do_PATCH = do_DELETE = proxy


print(f"StallFlow web on http://localhost:{PORT}")
ThreadingHTTPServer(("127.0.0.1", PORT), partial(Handler, directory=str(ROOT))).serve_forever()
