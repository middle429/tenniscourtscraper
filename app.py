"""常駐アプリ: 停止するまで空き状況を定期確認し、操作画面(ui.html)をこの PC のブラウザに表示する。

pythonw.exe app.py         監視を開始(すでに起動中なら何もしない)
pythonw.exe app.py --open  監視を開始し、画面をブラウザで開く
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import traceback
import webbrowser
from datetime import date, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from main import ROOT, STATE_PATH, focus_active, load_watch_dates, save_watch_dates
from scraper import JST

HOST, PORT = "127.0.0.1", 8765
SETTINGS_PATH = ROOT / "app_settings.json"  # 監視中か停止中か(Git 管理外)
LOG_PATH = ROOT / "logs" / "app.log"
NORMAL_INTERVAL = timedelta(minutes=30)
FOCUS_INTERVAL = timedelta(minutes=15)
RUN_TIMEOUT = 600  # 秒
POLL_SECONDS = 5


def log(message: str) -> None:
    LOG_PATH.parent.mkdir(exist_ok=True)
    with LOG_PATH.open("a", encoding="utf-8") as f:
        f.write(f"{datetime.now(JST):%Y-%m-%d %H:%M:%S} {message}\n")


def next_check(last: datetime | None, watch: set[date], now: datetime) -> datetime:
    if last is None:
        return now
    return last + (FOCUS_INTERVAL if focus_active(watch, now.date()) else NORMAL_INTERVAL)


def run_check() -> bool:
    """run.ps1 をウィンドウを出さずに実行し、成功したかを返す。"""
    proc = subprocess.Popen(
        ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ROOT / "run.ps1")],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    try:
        return proc.wait(timeout=RUN_TIMEOUT) == 0
    except subprocess.TimeoutExpired:
        subprocess.run(
            ["taskkill", "/T", "/F", "/PID", str(proc.pid)],
            capture_output=True, check=False, creationflags=subprocess.CREATE_NO_WINDOW,
        )
        log("ERROR: run.ps1 timed out")
        return False


class Monitor:
    """監視の状態を持ち、時刻が来たら確認を実行する。確認は loop() のスレッドだけが行う。"""

    def __init__(self, check=run_check, settings_path=SETTINGS_PATH, state_path=STATE_PATH):
        self.check = check
        self.settings_path = settings_path
        self.state_path = state_path
        self.lock = threading.Lock()
        self.wake = threading.Event()
        self.requested = False
        self.running = False
        self.failed = False
        self.data: dict = {}
        self.enabled = self._load_enabled()
        fetched = self.load_data().get("fetched_at")
        self.last_attempt = datetime.fromisoformat(fetched) if fetched else None

    def _load_enabled(self) -> bool:
        try:
            return bool(json.loads(self.settings_path.read_text(encoding="utf-8"))["enabled"])
        except (OSError, ValueError, KeyError):
            return True

    def set_enabled(self, enabled: bool) -> None:
        with self.lock:
            self.enabled = enabled
            self.settings_path.write_text(json.dumps({"enabled": enabled}), encoding="utf-8")
        self.wake.set()

    def request_check(self) -> None:
        self.requested = True
        self.wake.set()

    def load_data(self) -> dict:
        try:
            self.data = json.loads(self.state_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass  # 書き込み途中などで読めないときは、前回読めた内容を使う
        return self.data

    def step(self, now: datetime) -> bool:
        """必要なら 1 回確認する。確認したかを返す。"""
        due = self.enabled and now >= next_check(self.last_attempt, load_watch_dates(), now)
        if not (due or self.requested):
            return False
        self.running, self.requested = True, False
        try:
            self.failed = not self.check()
        except OSError:
            self.failed = True
            log("ERROR: " + traceback.format_exc())
        finally:
            self.last_attempt = now
            self.running = False
        return True

    def loop(self) -> None:
        while True:
            try:
                self.step(datetime.now(JST))
            except Exception:  # noqa: BLE001 - 想定外のエラーでも監視を止めない
                log("ERROR: " + traceback.format_exc())
            self.wake.wait(POLL_SECONDS)
            self.wake.clear()

    def status(self) -> dict:
        now = datetime.now(JST)
        watch = load_watch_dates()
        data = self.load_data()
        return {
            "now": now.isoformat(timespec="seconds"),
            "enabled": self.enabled,
            "running": self.running or self.requested,
            "failed": self.failed,
            "webhook": bool(os.environ.get("DISCORD_WEBHOOK_URL")),
            "last_checked": data.get("fetched_at"),
            "next_check": next_check(self.last_attempt, watch, now).isoformat(timespec="seconds"),
            "watch": sorted(d.isoformat() for d in watch),
            "facilities": data.get("facilities", []),
            "open_slots": [s for s in data.get("slots", []) if s["status"] == "○"],
        }


def make_handler(monitor: Monitor, port: int) -> type[BaseHTTPRequestHandler]:
    hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
    files = {
        "/": (ROOT / "ui.html", "text/html; charset=utf-8"),
        "/icon.png": (ROOT / "assets" / "tennis_ball.png", "image/png"),
    }

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args) -> None:
            pass  # pythonw には標準エラー出力がない

        def _send(self, code: int, body: bytes, content_type: str = "application/json") -> None:
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _allowed(self) -> bool:
            """他のサイトのページから操作されないよう、この画面からの要求だけを受け付ける。"""
            origin = self.headers.get("Origin")
            return self.headers.get("Host") in hosts and (
                origin is None or origin.removeprefix("http://") in hosts
            )

        def do_GET(self) -> None:
            if not self._allowed():
                self._send(403, b"{}")
            elif self.path == "/api/status":
                self._send(200, json.dumps(monitor.status(), ensure_ascii=False).encode("utf-8"))
            elif self.path in files:
                path, content_type = files[self.path]
                self._send(200, path.read_bytes(), content_type)
            else:
                self._send(404, b"{}")

        def do_POST(self) -> None:
            if not self._allowed() or self.headers.get("Content-Type") != "application/json":
                self._send(403, b"{}")
                return
            try:
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
                if self.path == "/api/enabled":
                    monitor.set_enabled(body["enabled"] is True)
                elif self.path == "/api/check":
                    monitor.request_check()
                elif self.path == "/api/watch":
                    day = date.fromisoformat(body["date"])
                    with monitor.lock:
                        dates = load_watch_dates()
                        dates = dates | {day} if body["on"] is True else dates - {day}
                        save_watch_dates(dates, datetime.now(JST).date())
                    monitor.wake.set()
                else:
                    self._send(404, b"{}")
                    return
            except (ValueError, KeyError, TypeError):
                self._send(400, b"{}")
                return
            self._send(200, json.dumps(monitor.status(), ensure_ascii=False).encode("utf-8"))

    return Handler


class Server(ThreadingHTTPServer):
    allow_reuse_address = False  # Windows では True だと二重起動できてしまう
    daemon_threads = True


def main() -> int:
    url = f"http://{HOST}:{PORT}/"
    open_ui = "--open" in sys.argv[1:]
    monitor = Monitor()
    try:
        server = Server((HOST, PORT), make_handler(monitor, PORT))
    except OSError:  # すでに起動中
        if open_ui:
            webbrowser.open(url)
        return 0
    log("started")
    threading.Thread(target=monitor.loop, daemon=True).start()
    if open_ui:
        webbrowser.open(url)
    server.serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())
