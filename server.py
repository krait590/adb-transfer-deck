"""
ADB 传输台 — 本地桌面文件管理器（走 adb 底层，完全不碰 MTP）

启动: python app.py  （桌面窗口）
      python server.py（仅后端，浏览器访问 http://127.0.0.1:8765）
"""
import ctypes
import json
import os
import re
import subprocess
import sys
import threading
import time
from collections import deque
from pathlib import Path

from flask import Flask, jsonify, request, send_file, Response

APP_NAME = "AdbTransferDeck"
PORT = 8765

# ---------- 路径 ----------
def resource_dir() -> Path:
    """打包后资源在 _MEIPASS，开发时在脚本目录"""
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parent


def app_data_dir() -> Path:
    base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    d = base / APP_NAME
    d.mkdir(parents=True, exist_ok=True)
    return d


CONFIG_FILE = app_data_dir() / "settings.json"


def default_download_dir() -> str:
    """程序不在 C 盘时，默认把文件存到程序旁边的「下载」目录，避免占 C 盘"""
    try:
        base = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
        if base.drive and base.drive.upper() != "C:":
            d = base / "下载"
            d.mkdir(parents=True, exist_ok=True)
            return str(d)
    except Exception:
        pass
    return str(Path.home() / "Downloads" / "adb-transfer")


DEFAULT_SETTINGS = {
    "adb_path": "",
    "download_dir": default_download_dir(),
    "device": "",
}

ADB_CANDIDATES = [
    str(resource_dir() / "platform-tools" / "adb.exe"),
    str(Path(os.environ.get("LOCALAPPDATA", "")) / "Android" / "Sdk" / "platform-tools" / "adb.exe"),
]


def _adb_candidates():
    """按优先级给出可能的 adb 位置，不含任何个人路径

    自带的 adb 排在最前（除显式设置的 ADB_PATH 之外）：用户机器上可能装着
    很旧的 platform-tools，那正是连不上/崩溃的常见原因。
    """
    cands = []
    env = os.environ.get("ADB_PATH")
    if env:
        cands.append(env)
    cands.extend(ADB_CANDIDATES)
    for key in ("ANDROID_HOME", "ANDROID_SDK_ROOT"):
        root = os.environ.get(key)
        if root:
            cands.append(str(Path(root) / "platform-tools" / "adb.exe"))
            cands.append(str(Path(root) / "platform-tools" / "adb"))
    import shutil as _sh

    w = _sh.which("adb")
    if w:
        cands.append(w)
    return cands


def load_settings() -> dict:
    s = dict(DEFAULT_SETTINGS)
    try:
        if CONFIG_FILE.exists():
            s.update(json.loads(CONFIG_FILE.read_text("utf-8")))
    except Exception:
        pass
    return s


def save_settings(s: dict):
    try:
        CONFIG_FILE.write_text(json.dumps(s, ensure_ascii=False, indent=2), "utf-8")
    except Exception:
        pass


SETTINGS = load_settings()


def find_adb() -> str:
    p = SETTINGS.get("adb_path") or ""
    if p and Path(p).exists():
        return p
    for c in _adb_candidates():
        if c and Path(c).exists():
            return c
    return "adb"


def _adb_exists() -> bool:
    if ADB and ADB != "adb":
        return Path(ADB).exists()
    import shutil as _sh

    return _sh.which("adb") is not None


ADB = find_adb()

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = None


# ---------- adb 基础 ----------
def adb_base():
    cmd = [ADB]
    dev = SETTINGS.get("device")
    if dev:
        cmd += ["-s", dev]
    return cmd


def run_adb(args, timeout=60, binary=False):
    try:
        r = subprocess.run(
            adb_base() + args,
            capture_output=True,
            timeout=timeout,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        if binary:
            return r.returncode, r.stdout, r.stderr
        return (
            r.returncode,
            r.stdout.decode("utf-8", errors="replace"),
            r.stderr.decode("utf-8", errors="replace"),
        )
    except subprocess.TimeoutExpired:
        return -1, "", "命令超时"
    except FileNotFoundError:
        return -1, "", f"找不到 adb：{ADB}"


def quote_remote(p: str) -> str:
    return "'" + p.replace("'", "'\\''") + "'"


def safe_remote(path: str) -> str:
    if not path or path == "/":
        return "/sdcard"
    if not path.startswith("/"):
        path = "/sdcard/" + path.lstrip("/")
    return path.rstrip("/") or "/sdcard"


# ---------- 目录解析 ----------
LS_RE = re.compile(
    r"^([\-dlbcps])([rwxsStT\-]{9})[.+@]?\s+(\d+)\s+(\S+)\s+(\S+)\s+"
    r"(\d+)\s+(\d{4}-\d{2}-\d{2})\s+(\d{2}:\d{2})\s+(.+)$"
)


def parse_ls(text: str):
    items = []
    for line in text.splitlines():
        line = line.rstrip("\r")
        if not line or line.startswith("total "):
            continue
        m = LS_RE.match(line)
        if not m:
            continue
        kind = m.group(1)
        name = m.group(9)
        if " -> " in name:
            name = name.split(" -> ", 1)[0]
        if name in (".", ".."):
            continue
        items.append({
            "name": name,
            "is_dir": kind == "d",
            "is_link": kind == "l",
            "size": int(m.group(6)),
            "date": m.group(7) + " " + m.group(8),
            "mode": m.group(1) + m.group(2),
        })
    items.sort(key=lambda x: (not x["is_dir"], x["name"].lower()))
    return items


def remote_stat_size(path: str) -> int:
    rc, out, _ = run_adb(["shell", "stat", "-c", "%s", quote_remote(path)], timeout=30)
    if rc == 0 and out.strip().isdigit():
        return int(out.strip())
    return -1


def remote_kind(path: str) -> str:
    """d=目录 f=普通文件 x=其他/不存在"""
    q = quote_remote(path)
    rc, out, _ = run_adb(
        ["shell", f"if [ -d {q} ]; then echo d; elif [ -f {q} ]; then echo f; else echo x; fi"],
        timeout=30,
    )
    return (out.strip()[:1] or "x") if rc == 0 else "x"


def walk_remote(path: str):
    """返回 (files:[(abs, size)], total_bytes)。用于文件夹下载与体积估算。"""
    files, total = [], 0
    # toybox 的 stat 用 %n 表示路径（不是 %p），find -exec ... {} + 可批量
    rc, out, _ = run_adb(
        ["shell", "find", quote_remote(path), "-type", "f",
         "-exec", "stat", "-c", "%s|%n", "{}", "+"],
        timeout=900,
    )
    if rc == 0:
        for line in out.splitlines():
            line = line.rstrip("\r")
            if "|" not in line:
                continue
            s, p = line.split("|", 1)
            if not s.strip().isdigit() or not p.strip():
                continue
            size = int(s.strip())
            files.append((p.strip(), size))
            total += size
    if not files:
        # 兜底：先列文件，再逐个 stat（设备不支持 -exec 时）
        rc2, out2, _ = run_adb(["shell", "find", quote_remote(path), "-type", "f"], timeout=900)
        if rc2 == 0:
            for p in [x.strip() for x in out2.splitlines() if x.strip()]:
                s = remote_stat_size(p)
                if s >= 0:
                    files.append((p, s))
                    total += s
    return files, total


# ---------- 传输任务 ----------
class Job:
    __slots__ = ("id", "kind", "name", "src", "dst", "total", "bytes",
                 "state", "error", "t0", "t1", "speed", "files", "done_files",
                 "proc", "is_dir", "_samples")

    def __init__(self, jid, kind, name, src, dst, total, files=None, is_dir=False):
        self.id = jid
        self.kind = kind            # download | upload
        self.name = name
        self.src = src
        self.dst = dst
        self.is_dir = is_dir
        self.total = total
        self.bytes = 0
        self.state = "queued"       # queued | running | done | error | canceled
        self.error = ""
        self.t0 = 0.0
        self.t1 = 0.0
        self.speed = 0.0
        self.files = files or []
        self.done_files = 0
        self.proc = None
        self._samples = deque(maxlen=12)

    def tick(self):
        now = time.time()
        self._samples.append((now, self.bytes))
        # 取最近 ~1 秒的样本算瞬时速度
        base_t, base_b = self._samples[0]
        for t, b in self._samples:
            if now - t <= 1.0:
                base_t, base_b = t, b
                break
        dt = now - base_t
        if dt > 0.05:
            inst = (self.bytes - base_b) / dt
            self.speed = inst if self.speed == 0 else self.speed * 0.6 + inst * 0.4

    def as_dict(self):
        el = (self.t1 or time.time()) - self.t0 if self.t0 else 0
        eta = None
        if self.state == "running" and self.speed > 1024 and self.total > self.bytes:
            eta = (self.total - self.bytes) / self.speed
        return {
            "id": self.id,
            "kind": self.kind,
            "name": self.name,
            "state": self.state,
            "bytes": self.bytes,
            "total": self.total,
            "speed": round(self.speed, 1),
            "eta": round(eta, 1) if eta is not None else None,
            "elapsed": round(el, 1),
            "error": self.error,
            "files": len(self.files) if self.files else 1,
            "done_files": self.done_files,
            "dst": self.dst,
        }


JOBS = {}
JOBS_LOCK = threading.Lock()
JOB_SEQ = [0]
QUEUE = deque()
QUEUE_CV = threading.Condition()


def new_job(**kw) -> Job:
    with JOBS_LOCK:
        JOB_SEQ[0] += 1
        j = Job(str(JOB_SEQ[0]), **kw)
        JOBS[j.id] = j
    return j


def enqueue(job: Job):
    with QUEUE_CV:
        QUEUE.append(job)
        QUEUE_CV.notify()


def _download_file(job: Job, remote: str, local: Path):
    """用 adb pull（sync 协议，实测比 exec-out cat 快 3 倍）下载，进度靠轮询 .part 文件大小"""
    local.parent.mkdir(parents=True, exist_ok=True)
    part = local.with_name(local.name + ".part")
    try:
        if part.exists():
            part.unlink()
    except Exception:
        pass

    base = job.bytes
    cmd = adb_base() + ["pull", remote, str(part)]
    p = subprocess.Popen(
        cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
    )
    job.proc = p
    while p.poll() is None:
        if job.state == "canceled":
            try:
                p.kill()
            except Exception:
                pass
            break
        try:
            job.bytes = base + part.stat().st_size
        except OSError:
            pass
        job.tick()
        time.sleep(0.25)
    rc = p.wait()

    if job.state == "canceled":
        try:
            part.unlink()
        except Exception:
            pass
        return False

    err = p.stderr.read().decode("utf-8", "replace").strip() if p.stderr else ""
    if rc != 0:
        try:
            part.unlink()
        except Exception:
            pass
        job.error = err or f"adb pull 退出码 {rc}"
        return False

    try:
        size = part.stat().st_size
    except OSError:
        size = 0
    job.bytes = base + size
    os.replace(part, local)
    return True


def _run_job(job: Job):
    job.state = "running"
    job.t0 = time.time()
    try:
        dest_root = Path(job.dst)
        if job.kind == "download":
            if not job.is_dir:
                remote = job.files[0][0]
                ok = _download_file(job, remote, dest_root)
            else:
                base = job.src.rstrip("/")
                ok = True
                for remote, size in job.files:
                    if job.state == "canceled":
                        ok = False
                        break
                    rel = remote[len(base):].lstrip("/") if remote.startswith(base) else Path(remote).name
                    if not _download_file(job, remote, dest_root / rel):
                        ok = False
                        break
                    job.done_files += 1
            job.state = "done" if ok else ("canceled" if job.state == "canceled" else "error")
        else:
            job.state = "error"
            job.error = "上传由前端直传，不经服务端队列"
    except Exception as e:
        job.error = str(e)
        job.state = "error"
    finally:
        job.t1 = time.time()
        job.proc = None
        if job.state == "done" and job.total > 0:
            job.bytes = job.total


def worker_loop():
    while True:
        with QUEUE_CV:
            while not QUEUE:
                QUEUE_CV.wait()
            job = QUEUE.popleft()
        try:
            if job.state == "canceled":
                continue
            _run_job(job)
        except Exception:
            pass


threading.Thread(target=worker_loop, daemon=True).start()


# ---------- 原生文件夹选择 ----------
def pick_folder_native(initial: str = "") -> str:
    try:
        from ctypes import wintypes

        BIF_RETURNONLYFSDIRS = 0x0001
        BIF_NEWDIALOGSTYLE = 0x0040
        BIF_EDITBOX = 0x0010
        BFFM_INITIALIZED = 1
        BFFM_SETSELECTIONW = 0x0467

        class BROWSEINFOW(ctypes.Structure):
            _fields_ = [
                ("hwndOwner", wintypes.HWND),
                ("pidlRoot", ctypes.c_void_p),
                ("pszDisplayName", wintypes.LPWSTR),
                ("lpszTitle", wintypes.LPCWSTR),
                ("ulFlags", wintypes.UINT),
                ("lpfn", ctypes.c_void_p),
                ("lParam", wintypes.LPARAM),
                ("iImage", ctypes.c_int),
            ]

        shell32 = ctypes.windll.shell32
        ole32 = ctypes.windll.ole32
        user32 = ctypes.windll.user32

        ole32.CoInitialize(None)

        cb = ctypes.WINFUNCTYPE(ctypes.c_int, wintypes.HWND, wintypes.UINT,
                                wintypes.LPARAM, wintypes.LPARAM)

        def _cb(hwnd, msg, lp, data):
            if msg == BFFM_INITIALIZED and initial:
                user32.SendMessageW(hwnd, BFFM_SETSELECTIONW, 1, ctypes.c_wchar_p(initial))
            return 0

        callback = cb(_cb)
        buf = ctypes.create_unicode_buffer(1024)
        bi = BROWSEINFOW()
        bi.hwndOwner = user32.GetForegroundWindow()
        bi.pszDisplayName = ctypes.cast(buf, wintypes.LPWSTR)
        bi.lpszTitle = "选择保存位置"
        bi.ulFlags = BIF_RETURNONLYFSDIRS | BIF_NEWDIALOGSTYLE | BIF_EDITBOX
        bi.lpfn = ctypes.cast(callback, ctypes.c_void_p)

        shell32.SHBrowseForFolderW.restype = ctypes.c_void_p
        pidl = shell32.SHBrowseForFolderW(ctypes.byref(bi))
        if not pidl:
            return ""
        path_buf = ctypes.create_unicode_buffer(1024)
        shell32.SHGetPathFromIDListW(ctypes.c_void_p(pidl), path_buf)
        ole32.CoTaskMemFree(ctypes.c_void_p(pidl))
        return path_buf.value
    except Exception:
        return ""


# ---------- API ----------
@app.route("/")
def index():
    return send_file(str(resource_dir() / "index.html"))


@app.route("/api/info")
def api_info():
    run_adb(["start-server"], timeout=25)
    rc, out, err = run_adb(["devices"])
    devs = []
    for line in out.splitlines():
        m = re.match(r"^(\S+)\s+(device|unauthorized|offline)$", line.strip())
        if m:
            devs.append({"id": m.group(1), "state": m.group(2)})
    info = {"ok": True, "devices": devs, "adb": ADB, "adb_found": _adb_exists()}
    if devs and devs[0]["state"] == "device":
        SETTINGS["device"] = devs[0]["id"]
        save_settings(SETTINGS)
        rc2, o2, _ = run_adb(["shell", "getprop", "ro.product.model"], timeout=20)
        info["model"] = o2.strip() if rc2 == 0 else ""
        rc2b, o2b, _ = run_adb(["shell", "getprop", "ro.product.marketname"], timeout=20)
        info["market_name"] = o2b.strip() if rc2b == 0 else ""
        rc2c, o2c, _ = run_adb(["shell", "getprop", "ro.product.brand"], timeout=20)
        info["brand"] = o2c.strip() if rc2c == 0 else ""
        rc3, o3, _ = run_adb(["shell", "getprop", "ro.build.version.release"], timeout=20)
        info["android"] = o3.strip() if rc3 == 0 else ""
        rc4, o4, _ = run_adb(["shell", "df", "-k", "/sdcard"], timeout=20)
        if rc4 == 0:
            for line in o4.splitlines()[1:]:
                parts = line.split()
                if len(parts) >= 4 and parts[3].isdigit():
                    total_k, used_k, free_k = int(parts[1]), int(parts[2]), int(parts[3])
                    info["storage"] = {"total": total_k * 1024, "used": used_k * 1024, "free": free_k * 1024}
                    break
        rc5, o5, _ = run_adb(["version"], timeout=15)
        info["adb_version"] = o5.splitlines()[0].replace("Android Debug Bridge version ", "").strip() if rc5 == 0 else ""
    return jsonify(info)


@app.route("/api/list")
def api_list():
    path = safe_remote(request.args.get("path", "/sdcard"))
    target = quote_remote(path if path.endswith("/") else path + "/")
    rc, out, err = run_adb(["shell", "ls", "-la", target], timeout=60)
    if rc != 0 or not out.strip():
        rc2, out2, err2 = run_adb(["shell", "ls", "-l", target], timeout=60)
        if rc2 == 0 and out2.strip():
            out = out2
        elif rc != 0:
            return jsonify({"ok": False, "error": (err or err2 or "无法打开该目录").strip()})
    return jsonify({"ok": True, "path": path, "items": parse_ls(out)})


@app.route("/api/size")
def api_size():
    """估算路径总体积（文件夹递归）"""
    paths = request.args.get("paths", "")
    total, count = 0, 0
    for p in [x for x in paths.split("|") if x]:
        rp = safe_remote(p)
        if remote_kind(rp) == "d":
            files, t = walk_remote(rp)
            total += t
            count += len(files)
        else:
            s = remote_stat_size(rp)
            if s > 0:
                total += s
                count += 1
    return jsonify({"ok": True, "total": total, "count": count})


@app.route("/api/download", methods=["POST"])
def api_download():
    data = request.get_json(silent=True) or {}
    paths = data.get("paths") or []
    dest = data.get("dest") or SETTINGS.get("download_dir")
    if not paths:
        return jsonify({"ok": False, "error": "没有选中任何文件"})
    dest_path = Path(dest)
    try:
        dest_path.mkdir(parents=True, exist_ok=True)
    except Exception as e:
        return jsonify({"ok": False, "error": f"保存目录不可用：{e}"})

    created, failed = [], []
    for raw in paths:
        rp = safe_remote(raw)
        name = os.path.basename(rp.rstrip("/")) or "sdcard"
        if remote_kind(rp) == "d":
            files, total = walk_remote(rp)
            if not files:
                failed.append(f"{name}（文件夹里没有文件）")
                continue
            job = new_job(kind="download", name=name, src=rp,
                          dst=str(dest_path / name), total=total, files=files, is_dir=True)
        else:
            size = remote_stat_size(rp)
            if size < 0:
                failed.append(f"{name}（读取失败）")
                continue
            job = new_job(kind="download", name=name, src=rp,
                          dst=str(dest_path / name), total=size, files=[(rp, size)])
        enqueue(job)
        created.append(job.id)
    return jsonify({"ok": bool(created), "jobs": created, "dest": str(dest_path),
                    "failed": failed,
                    "error": ("" if created else "；".join(failed) or "没有可下载的项目")})


@app.route("/api/jobs")
def api_jobs():
    with JOBS_LOCK:
        items = [j.as_dict() for j in JOBS.values()]
    items.sort(key=lambda x: int(x["id"]))
    return jsonify(items)


@app.route("/api/jobs/clear", methods=["POST"])
def api_jobs_clear():
    with JOBS_LOCK:
        for k in [k for k, j in JOBS.items() if j.state in ("done", "error", "canceled")]:
            JOBS.pop(k, None)
    return jsonify({"ok": True})


@app.route("/api/jobs/cancel", methods=["POST"])
def api_jobs_cancel():
    data = request.get_json(silent=True) or {}
    jid = str(data.get("id", ""))
    with JOBS_LOCK:
        j = JOBS.get(jid)
    if not j:
        return jsonify({"ok": False, "error": "任务不存在"})
    j.state = "canceled"
    if j.proc:
        try:
            j.proc.kill()
        except Exception:
            pass
    return jsonify({"ok": True})


@app.route("/api/upload_raw", methods=["PUT"])
def api_upload_raw():
    remote_dir = safe_remote(request.args.get("dir", "/sdcard/Download"))
    name = (request.args.get("name") or "").strip()
    if not name or "/" in name or "\\" in name or name in (".", ".."):
        return jsonify({"ok": False, "error": "文件名不合法"}), 400
    remote = remote_dir.rstrip("/") + "/" + name

    # 目标目录可能不存在（上传文件夹时会有多级子目录）
    run_adb(["shell", "mkdir", "-p", quote_remote(remote_dir)], timeout=30)

    cmd = adb_base() + ["exec-in", "cat > " + quote_remote(remote)]
    proc = subprocess.Popen(
        cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
    )
    written = 0
    try:
        while True:
            chunk = request.stream.read(512 * 1024)
            if not chunk:
                break
            proc.stdin.write(chunk)
            written += len(chunk)
        proc.stdin.close()
        err = proc.stderr.read().decode("utf-8", "replace")
        rc = proc.wait(timeout=180)
    except Exception as e:
        try:
            proc.kill()
        except Exception:
            pass
        return jsonify({"ok": False, "error": f"上传中断：{e}", "bytes": written}), 500
    if rc != 0:
        return jsonify({"ok": False, "error": err.strip() or f"adb 退出码 {rc}", "bytes": written}), 500

    size = written
    for _ in range(30):
        s = remote_stat_size(remote)
        if s >= 0:
            size = s
            if size == written:
                break
        time.sleep(1)
    return jsonify({"ok": size == written, "remote": remote, "bytes": written, "size": size,
                    "error": "" if size == written else f"大小不一致：{written} / {size}"})


@app.route("/api/delete", methods=["POST"])
def api_delete():
    data = request.get_json(silent=True) or {}
    paths = data.get("paths") or ([data["path"]] if data.get("path") else [])
    if not paths:
        return jsonify({"ok": False, "error": "没有选中任何文件"})
    args = ["shell", "rm", "-rf"] + [quote_remote(safe_remote(p)) for p in paths]
    rc, out, err = run_adb(args, timeout=180)
    return jsonify({"ok": rc == 0, "error": "" if rc == 0 else (err or "删除失败")})


@app.route("/api/mkdir", methods=["POST"])
def api_mkdir():
    data = request.get_json(silent=True) or {}
    parent = safe_remote(data.get("parent", "/sdcard"))
    name = (data.get("name") or "").strip()
    if not name or "/" in name:
        return jsonify({"ok": False, "error": "文件夹名不合法"})
    rc, _, err = run_adb(["shell", "mkdir", quote_remote(parent.rstrip("/") + "/" + name)], timeout=30)
    return jsonify({"ok": rc == 0, "error": "" if rc == 0 else (err or "创建失败")})


@app.route("/api/settings", methods=["GET", "POST"])
def api_settings():
    global ADB
    if request.method == "POST":
        data = request.get_json(silent=True) or {}
        for k in ("download_dir", "adb_path"):
            if k in data:
                SETTINGS[k] = data[k]
        if data.get("adb_path"):
            ADB = data["adb_path"]
        save_settings(SETTINGS)
    return jsonify({"ok": True, **SETTINGS})


@app.route("/api/pick_folder", methods=["POST"])
def api_pick_folder():
    data = request.get_json(silent=True) or {}
    p = pick_folder_native(data.get("initial") or SETTINGS.get("download_dir", ""))
    if not p:
        return jsonify({"ok": False, "canceled": True})
    SETTINGS["download_dir"] = p
    save_settings(SETTINGS)
    return jsonify({"ok": True, "path": p})


@app.route("/api/reveal", methods=["POST"])
def api_reveal():
    data = request.get_json(silent=True) or {}
    p = data.get("path") or SETTINGS.get("download_dir")
    try:
        if Path(p).exists():
            if Path(p).is_dir():
                os.startfile(p)  # noqa: S606
            else:
                subprocess.Popen(["explorer", "/select,", str(p)])
            return jsonify({"ok": True})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)})
    return jsonify({"ok": False, "error": "路径不存在"})


LAST_ACTIVITY = [time.time()]
IDLE_EXIT_SECONDS = 90         # 界面关掉后（不再轮询）多久自动退出


@app.before_request
def _touch_activity():
    LAST_ACTIVITY[0] = time.time()


def _job_active():
    with JOBS_LOCK:
        return any(j.state in ("running", "queued") for j in JOBS.values())


def _watchdog():
    """无人访问且没有传输任务时自动退出，避免残留后台进程"""
    while True:
        time.sleep(10)
        if _job_active():
            LAST_ACTIVITY[0] = time.time()
            continue
        if time.time() - LAST_ACTIVITY[0] > IDLE_EXIT_SECONDS:
            os._exit(0)


def start_server(block=True):
    run_adb(["start-server"], timeout=25)
    if block:
        # 前台调试模式（python server.py）：不自动退出
        app.run(host="127.0.0.1", port=PORT, debug=False, threaded=True, use_reloader=False)
    else:
        threading.Thread(target=_watchdog, daemon=True).start()
        t = threading.Thread(
            target=lambda: app.run(host="127.0.0.1", port=PORT, debug=False,
                                   threaded=True, use_reloader=False),
            daemon=True,
        )
        t.start()
        return t


def run_service():
    """前台运行服务（供命令行单独启动，不自动退出）"""
    print(f"[service] pid={os.getpid()} port={PORT} adb={ADB}", flush=True)
    start_server(block=True)


if __name__ == "__main__":
    print("=" * 52)
    print("  ADB 传输台  |  http://127.0.0.1:%d" % PORT)
    print("  adb:", ADB)
    print("  保存到:", SETTINGS["download_dir"])
    print("=" * 52)
    start_server(block=True)
