from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import app as chat_app  # noqa: E402


class HealthHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        if self.path != "/api/health":
            self.send_error(404)
            return
        body = b'{"ok": true}'
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt: str, *args: object) -> None:
        pass


class LaunchTests(unittest.TestCase):
    def test_browser_url_uses_loopback_for_wildcard_hosts(self) -> None:
        self.assertEqual(chat_app.browser_url_for("127.0.0.1", 8765), "http://127.0.0.1:8765/")
        self.assertEqual(chat_app.browser_url_for("0.0.0.0", 8766), "http://127.0.0.1:8766/")
        self.assertEqual(chat_app.browser_url_for("", 9000), "http://127.0.0.1:9000/")
        self.assertEqual(chat_app.browser_url_for("::", 9000), "http://[::1]:9000/")
        self.assertEqual(chat_app.browser_url_for("::1", 9000), "http://[::1]:9000/")
        self.assertEqual(chat_app.browser_url_for("localhost", 9000), "http://localhost:9000/")

    def test_opens_browser_only_after_health_endpoint_is_ready(self) -> None:
        server = ThreadingHTTPServer(("127.0.0.1", 0), HealthHandler)
        server_thread = threading.Thread(target=server.serve_forever, daemon=True)
        url = f"http://127.0.0.1:{server.server_address[1]}/"
        opened: list[str] = []
        result: list[bool] = []

        def open_url(target: str) -> bool:
            opened.append(target)
            return True

        launcher_thread = threading.Thread(
            target=lambda: result.append(chat_app.open_browser_when_ready(url, 3.0, open_url))
        )
        launcher_thread.start()
        time.sleep(0.25)  # 服务尚未监听：opener 必须先等待，而不是打开一个报错的页面
        server_thread.start()
        launcher_thread.join(4.0)
        try:
            self.assertFalse(launcher_thread.is_alive(), "opener should finish after the server is ready")
            self.assertEqual(opened, [url])
            self.assertEqual(result, [True])
        finally:
            server.shutdown()
            server.server_close()
            server_thread.join(2.0)

    def test_cli_exposes_open_browser_flag(self) -> None:
        env = dict(os.environ)
        env["PYTHONUTF8"] = "1"
        completed = subprocess.run(
            [sys.executable, str(ROOT / "app.py"), "--help"],
            cwd=ROOT,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=15,
            check=False,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIn("--open-browser", completed.stdout)


if __name__ == "__main__":
    unittest.main()
