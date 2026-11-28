"""
ADB 传输台 — 桌面启动器

同一个进程里跑本地服务，再用 Edge/Chrome 的「应用窗口」模式打开界面。
进程存活不依赖浏览器启动器：只要界面还在轮询接口就一直活着；
窗口关掉后（超过 90 秒无人访问且没有传输任务）自动退出。
"""
import os
import socket
import subprocess
import sys
import time
import webbrowser
from pathlib import Path

APP_TITLE = "ADB 传输台"


# ---------- 无控制台 exe 下 stdout/stderr 是 None，任何 log 都会抛异常 ----------
def _fix_streams() -> Path:
    base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "AdbTransferDeck"
    base.mkdir(parents=True, exist_ok=True)
    log = base / "app.log"
    try:
        f = open(log, "a", encoding="utf-8", buffering=1)
    except Exception:
        f = open(os.devnull, "w")
    if sys.stdout is None:
        sys.stdout = f
    if sys.stderr is None:
        sys.stderr = f
    return log


LOG_FILE = _fix_streams()

try:
    import faulthandler

    faulthandler.enable(file=open(LOG_FILE, "a", encoding="utf-8"))
except Exception:
    pass

import server  # noqa: E402

PORT = server.PORT


def msg_box(text: str):
    try:
        import ctypes

        ctypes.windll.user32.MessageBoxW(0, text, APP_TITLE, 0x10)
    except Exception:
        print(text)


def port_busy(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.3):
            return True
    except OSError:
        return False


def wait_port(port: int, timeout: float = 45.0) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        if port_busy(port):
            return True
        time.sleep(0.15)
    return False


def find_browser() -> str:
    try:
        import winreg

        for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
            for exe in ("msedge.exe", "chrome.exe"):
                try:
                    k = winreg.OpenKey(
                        root, rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{exe}"
                    )
                    p, _ = winreg.QueryValueEx(k, "")
                    if p and Path(p).exists():
                        return p
                except OSError:
                    continue
    except Exception:
        pass
    for c in (
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    ):
        if Path(c).exists():
            return c
    return ""


def open_window(url: str):
    browser = find_browser()
    profile = server.app_data_dir() / "webview"
    profile.mkdir(parents=True, exist_ok=True)
    if not browser:
        webbrowser.open(url)
        return
    args = [
        browser,
        f"--app={url}",
        f"--user-data-dir={profile}",
        "--window-size=1220,800",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-features=Translate,DefaultBrowserPrompts",
    ]
    try:
        # 只负责把窗口叫出来，不等它退出（Edge 已有实例时会立刻把命令转交出去）
        subprocess.Popen(args, creationflags=0x00000008)
    except Exception as e:
        print("启动浏览器失败：", e)
        webbrowser.open(url)


def main():
    url = f"http://127.0.0.1:{PORT}"

    if port_busy(PORT):
        # 已经有一个实例在跑，直接开窗口，本进程退出即可
        open_window(url)
        return

    server.start_server(block=False)
    if not wait_port(PORT):
        msg_box("后台服务没能起来。\n\n"
                f"日志：\n{LOG_FILE}\n\n"
                f"常见原因：端口 {PORT} 被别的程序占用，或 adb 路径无效。")
        return

    open_window(url)

    # 常驻：存活由 server 里的看门狗决定（无人访问且无任务时自行退出）
    while True:
        time.sleep(30)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        import traceback

        traceback.print_exc()
        msg_box(f"启动失败：{e}\n\n日志：\n{LOG_FILE}")
        sys.exit(1)
