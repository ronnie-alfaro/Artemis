"""An operator-only Chromium window. No automation or credential export."""

import fcntl
import os
import secrets
import signal
import subprocess
import time
from pathlib import Path

PROFILE = Path("/data/browser-profile")
LOGIN_URL = "https://substack.com/sign-in"


def stop_process(process: subprocess.Popen) -> None:
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=8)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


def run() -> int:
    for key in ("HOME", "XDG_RUNTIME_DIR"):
        Path(os.environ[key]).mkdir(mode=0o700, exist_ok=True)
    with (PROFILE / ".artemis-login.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("El perfil ya está abierto.", flush=True)
            return 1

        stopped = False

        def stop(*_args: object) -> None:
            nonlocal stopped
            stopped = True

        signal.signal(signal.SIGTERM, stop)
        signal.signal(signal.SIGINT, stop)
        runtime = Path(os.environ["XDG_RUNTIME_DIR"])
        code = secrets.token_hex(4)
        code_file = runtime / "viewer-code"
        code_file.touch(mode=0o600)
        code_file.write_text(code + "\n")
        password = runtime / "vnc-password"
        password.touch(mode=0o600)
        with password.open("wb") as output:
            subprocess.run(
                ["tigervncpasswd", "-f"], input=(code + "\n").encode(), stdout=output, check=True,
            )
        vnc = subprocess.Popen([
            "Xtigervnc", ":1", "-geometry", "1280x800", "-depth", "24",
            "-localhost", "-SecurityTypes", "VncAuth", "-PasswordFile", str(password),
            "-rfbport", "5901",
            "-nolisten", "tcp", "-ac", "-NeverShared", "-DisconnectClients", "0",
            "-IdleTimeout", "300", "-MaxDisconnectionTime", "900",
        ])
        processes = [vnc]
        try:
            for _ in range(50):
                if stopped:
                    return 0
                if vnc.poll() is not None:
                    return vnc.returncode
                if Path("/tmp/.X11-unix/X1").is_socket():
                    break
                time.sleep(0.1)
            else:
                print("El servidor gráfico no arrancó.", flush=True)
                return 1
            proxy = subprocess.Popen([
                "websockify", "--web=/usr/share/novnc", "6080", "127.0.0.1:5901",
            ])
            processes.append(proxy)
            browser_profile = PROFILE / "chromium"
            # The volume lock guarantees these Chromium markers are stale.
            for name in ("SingletonLock", "SingletonCookie", "SingletonSocket"):
                (browser_profile / name).unlink(missing_ok=True)
            browser = subprocess.Popen([
                "chromium", "--disable-setuid-sandbox", "--password-store=basic",
                "--no-first-run", "--no-default-browser-check", "--disable-sync",
                f"--user-data-dir={browser_profile}",
                "--window-position=0,0", "--window-size=1280,800", LOGIN_URL,
            ])
            processes.append(browser)
            while not stopped:
                for process in processes:
                    if (code := process.poll()) is not None:
                        return code
                time.sleep(0.25)
            return 0
        finally:
            for process in reversed(processes):
                stop_process(process)


if __name__ == "__main__":
    raise SystemExit(run())
