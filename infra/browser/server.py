"""Single-session, offline Chromium renderer reached over a local Unix socket."""

import json
import os
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from socketserver import UnixStreamServer

from playwright.sync_api import Error, sync_playwright

SOCKET = Path("/run/artemis-browser/render.sock")
MAX_HTML = 1_000_000


class Renderer(UnixStreamServer, HTTPServer):
    def server_bind(self):
        UnixStreamServer.server_bind(self)
        self.server_name = "artemis-browser"
        self.server_port = 0

    def get_request(self):
        socket, address = super().get_request()
        socket.settimeout(10)
        return socket, address


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def reply(self, status, value):
        data = json.dumps(value, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self.reply(200 if self.path == "/health" else 404, {})

    def do_POST(self):
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = 0
        if self.path != "/render" or not 0 < length <= MAX_HTML:
            self.reply(400, {})
            return
        try:
            html = self.rfile.read(length).decode()
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(timeout=10_000)
                try:
                    page = browser.new_page(java_script_enabled=False, accept_downloads=False)
                    page.set_default_timeout(5_000)
                    page.route("**/*", lambda route: route.abort())
                    page.set_content(html, wait_until="domcontentloaded", timeout=5_000)
                    result = page.locator("body").inner_text()[:8500].strip()
                    title = page.title()[:250]
                finally:
                    browser.close()
        except (Error, UnicodeError, TimeoutError):
            self.reply(502, {})
            return
        self.reply(200, {"title": title, "text": result})


if __name__ == "__main__":
    SOCKET.unlink(missing_ok=True)
    with Renderer(str(SOCKET), Handler) as server:
        os.chmod(SOCKET, 0o660)
        server.serve_forever()
