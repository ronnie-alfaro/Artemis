"""Publish one Substack Note comment with the operator's saved Chromium profile."""

import fcntl
import json
import logging
import os
import re
import subprocess
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from socketserver import UnixStreamServer
from urllib.parse import urlsplit

from playwright.sync_api import Error, Page, Route, sync_playwright
from playwright.sync_api import TimeoutError as PlaywrightTimeout

SOCKET = Path("/run/artemis-browser-act/act.sock")
PROFILE = Path("/data/browser-profile")
LOCK = PROFILE / ".artemis-login.lock"
CHROMIUM = "/usr/bin/chromium"
MAX_BODY = 8_000
_NOTE_URL = re.compile(
    r"^https://substack\.com/"
    r"(?:@[A-Za-z0-9_-]+/|profile/[A-Za-z0-9_-]+/)?"
    r"note/c-(?P<id>\d{1,16})$"
)
_COMMENT_BOX = re.compile(r"comentario|comment|reply|responder", re.IGNORECASE)
_NOTE_BOX = re.compile(r"pensando|on your mind|write a note|nueva note", re.IGNORECASE)
_OPEN_REPLY = re.compile(
    r"leave a reply|write a reply|dejar una respuesta|deja una respuesta"
    r"|escribe una respuesta|escribir una respuesta",
    re.IGNORECASE,
)
_SUBMIT = re.compile(r"^(?:post|publicar|reply|responder|comment|comentar)$", re.IGNORECASE)
logger = logging.getLogger("browser-act")


def accepted_note_url(url: str) -> bool:
    match = _NOTE_URL.fullmatch(url)
    if match is None:
        return False
    number = int(match.group("id"))
    return 0 < number <= 2**53 - 1


def host_allowed(url: str) -> bool:
    parts = urlsplit(url)
    if parts.scheme == "data" or parts.scheme == "blob":
        return True
    if parts.scheme not in {"https", "wss"}:
        return False
    host = (parts.hostname or "").lower().rstrip(".")
    return host == "substack.com" or host.endswith(".substack.com") or (
        host == "substackcdn.com" or host.endswith(".substackcdn.com")
    )


def start_display() -> bool:
    if Path("/tmp/.X11-unix/X99").exists():
        return True
    subprocess.Popen(
        ["Xvfb", ":99", "-screen", "0", "1280x800x24", "-nolisten", "tcp"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    for _ in range(50):
        if Path("/tmp/.X11-unix/X99").exists():
            return True
        time.sleep(0.1)
    return False


def _editor(page: Page):
    boxes = page.locator("textarea, [contenteditable='true']")
    chosen = None
    for index in range(boxes.count()):
        item = boxes.nth(index)
        if not item.is_visible():
            continue
        label = " ".join(filter(None, (
            item.get_attribute("placeholder"),
            item.get_attribute("aria-label"),
            item.get_attribute("data-placeholder"),
        )))
        if _NOTE_BOX.search(label):
            continue
        chosen = item
        if _COMMENT_BOX.search(label):
            break
    return chosen


def _button_text(item) -> str:
    return " ".join(part.strip() for part in (
        item.inner_text(), item.get_attribute("aria-label") or "",
    ) if part and part.strip())


def _matching_button(page: Page, name: re.Pattern[str], root=None):
    buttons = (page if root is None else root).get_by_role("button")
    target = None
    for index in range(buttons.count()):
        item = buttons.nth(index)
        if item.is_visible() and item.is_enabled() and name.search(_button_text(item)):
            target = item
    return target


def _click_visible(page: Page, name: re.Pattern[str]) -> bool:
    target = _matching_button(page, name)
    if target is None:
        return False
    target.click()
    return True


def _submit(page: Page, editor):
    dialog = page.locator("[role='dialog']").filter(has=editor)
    form = page.locator("form").filter(has=editor)
    root = dialog if dialog.count() else form if form.count() else None
    return _matching_button(page, _SUBMIT, root)


def post_comment(page: Page, text: str) -> dict[str, str]:
    current = urlsplit(page.url)
    if "sign-in" in current.path or current.path.startswith("/login"):
        return {"state": "needs_login"}
    chosen = _editor(page)
    if chosen is None and _click_visible(page, _OPEN_REPLY):
        for _ in range(10):
            page.wait_for_timeout(200)
            chosen = _editor(page)
            if chosen is not None:
                break
    if chosen is None:
        return {"state": "needs_login"} if _sign_in(page) else {"state": "rejected"}
    chosen.click()
    try:
        chosen.fill(text)
    except Error:
        page.keyboard.insert_text(text)
    target = None
    for _ in range(16):
        target = _submit(page, chosen)
        if target is not None:
            break
        page.wait_for_timeout(250)
    if target is None:
        return {"state": "rejected"}
    target.click()
    snippet = text[:180]
    for _ in range(16):
        page.wait_for_timeout(500)
        try:
            draft = chosen.input_value()
        except Error:
            draft = chosen.inner_text()
        body = page.locator("body").inner_text()
        if snippet in body and snippet not in draft:
            return {"state": "sent"}
    return {"state": "uncertain"}


def _sign_in(page: Page) -> bool:
    try:
        body = page.locator("body").inner_text()[:800]
    except Error:
        return False
    return re.search(
        r"sign in|log in|iniciar sesión|inicia sesión", body, re.IGNORECASE,
    ) is not None


def publish(url: str, text: str) -> dict[str, str]:
    PROFILE.mkdir(parents=True, exist_ok=True)
    try:
        lock = LOCK.open("a")
    except OSError:
        return {"state": "rejected"}
    with lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return {"state": "busy"}
        profile = PROFILE / "chromium"
        profile.mkdir(parents=True, exist_ok=True)
        for name in ("SingletonLock", "SingletonCookie", "SingletonSocket"):
            (profile / name).unlink(missing_ok=True)
        headed = start_display()
        try:
            with sync_playwright() as playwright:
                context = playwright.chromium.launch_persistent_context(
                    str(profile),
                    executable_path=CHROMIUM,
                    headless=not headed,
                    accept_downloads=False,
                    viewport={"width": 1280, "height": 800},
                    args=[
                        "--disable-dev-shm-usage", "--no-sandbox",
                        "--disable-setuid-sandbox", "--disable-gpu",
                        "--no-first-run", "--no-default-browser-check",
                        "--disable-sync", "--password-store=basic",
                    ],
                )
                try:
                    page = context.pages[0] if context.pages else context.new_page()
                    def allow(route: Route) -> None:
                        if host_allowed(route.request.url):
                            route.continue_()
                        else:
                            route.abort()

                    page.route("**/*", allow)
                    page.set_default_timeout(12_000)
                    write_status: list[int] = []

                    def remember(response) -> None:
                        path = urlsplit(response.url).path
                        if response.request.method == "POST" and path == "/api/v1/comment/feed":
                            write_status.append(response.status)

                    page.on("response", remember)
                    page.goto(url, wait_until="domcontentloaded", timeout=25_000)
                    if not host_allowed(page.url):
                        return {"state": "rejected"}
                    result = post_comment(page, text)
                    if result["state"] == "uncertain" and write_status and write_status[-1] >= 400:
                        logger.info(
                            "Substack rechazó el comentario del navegador con HTTP %s",
                            write_status[-1],
                        )
                        return {"state": "rejected"}
                    return result
                finally:
                    context.close()
        except (Error, PlaywrightTimeout, OSError):
            logger.warning("No se pudo publicar el comentario en el navegador")
            return {"state": "rejected"}


class Actuator(UnixStreamServer, HTTPServer):
    def server_bind(self) -> None:
        UnixStreamServer.server_bind(self)
        self.server_name = "artemis-browser-act"
        self.server_port = 0

    def get_request(self):
        socket, address = super().get_request()
        socket.settimeout(55)
        return socket, address


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_args: object) -> None:
        return

    def reply(self, status: int, value: dict[str, str]) -> None:
        data = json.dumps(value).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        self.reply(200 if self.path == "/health" else 404, {})

    def do_POST(self) -> None:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = 0
        if self.path != "/comment" or not 0 < length <= MAX_BODY:
            self.reply(400, {})
            return
        try:
            payload = json.loads(self.rfile.read(length))
            url = payload["url"]
            text = payload["text"]
        except (UnicodeError, ValueError, KeyError, TypeError):
            self.reply(400, {})
            return
        if (
            not isinstance(url, str) or not accepted_note_url(url)
            or not isinstance(text, str) or not text.strip() or len(text) > 5000
        ):
            self.reply(400, {})
            return
        result = publish(url, text.strip())
        logger.info("Comentario de Substack en el navegador: %s", result["state"])
        self.reply(200, result)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    for key in ("HOME", "XDG_RUNTIME_DIR"):
        Path(os.environ[key]).mkdir(mode=0o700, exist_ok=True)
    SOCKET.unlink(missing_ok=True)
    with Actuator(str(SOCKET), Handler) as server:
        os.chmod(SOCKET, 0o660)
        server.serve_forever()
