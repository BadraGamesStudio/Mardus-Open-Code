#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
====================================================================
  Mardus Code Desktop
  Local AI assistant with a real terminal, Python runner, file
  manager, system tools and PC automation for the AI agent.

  Run:      python mardus_code_app.py
  Server:   python mardus_code_app.py --server-only --port 8787
  Build:    powershell -ExecutionPolicy Bypass -File build_exe.ps1
====================================================================
"""

import argparse
import base64
import codecs
import ctypes
import struct
import zlib
from ctypes import wintypes
import hashlib
import html
import ipaddress
import json
import mimetypes
import os
import platform
import queue
import re
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from collections import deque
from html.parser import HTMLParser
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path

from harness_protocol import HARNESS, HarnessError, PROTOCOL_VERSION

APP_NAME = "Mardus Code"
APP_VERSION = "2.1.0"
DEFAULT_PORT = 8787

CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0

# --------------------------------------------------------------------
# Paths
# --------------------------------------------------------------------
def app_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parent


BASE_DIR = app_root() / "app"
if not BASE_DIR.is_dir():
    BASE_DIR = app_root()

DATA_DIR = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "MardusCode"
LOG_DIR = DATA_DIR / "logs"
TMP_DIR = DATA_DIR / "tmp"
TTS_CACHE_DIR = DATA_DIR / "tts-cache"
for _d in (DATA_DIR, LOG_DIR, TMP_DIR, TTS_CACHE_DIR):
    try:
        _d.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass

LOG_FILE = LOG_DIR / "app.log"
TOKEN = os.environ.get("MARDRUS_TOKEN") or secrets.token_urlsafe(24)
SERVER_PORT = DEFAULT_PORT
START_TIME = time.time()
HTTPD = None

# --------------------------------------------------------------------
# Logging (PyInstaller --windowed has no stdout/stderr)
# --------------------------------------------------------------------
def _open_log():
    try:
        return open(LOG_FILE, "a", encoding="utf-8", buffering=1)
    except OSError:
        return None

if sys.stdout is None or sys.stderr is None:
    _log_fh = _open_log()
    if _log_fh is not None:
        if sys.stdout is None:
            sys.stdout = _log_fh
        if sys.stderr is None:
            sys.stderr = _log_fh


def log(msg: str) -> None:
    try:
        print(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}", flush=True)
    except Exception:
        pass


def log_error(exc: BaseException) -> None:
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as fh:
            fh.write(f"\n[{time.strftime('%Y-%m-%d %H:%M:%S')}] {exc}\n")
            traceback.print_exc(file=fh)
    except OSError:
        pass


# --------------------------------------------------------------------
# Small helpers
# --------------------------------------------------------------------
def child_env() -> dict:
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    env["PYTHONUNBUFFERED"] = "1"
    env.setdefault("TERM", "xterm-256color")
    return env


def decode_bytes(data: bytes) -> str:
    for enc in ("utf-8", "cp850", "cp1252", "latin-1"):
        try:
            return data.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
    return data.decode("utf-8", "replace")


def kill_tree(pid: int) -> None:
    try:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(pid)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=CREATE_NO_WINDOW,
                timeout=10,
            )
        else:
            import signal

            os.killpg(os.getpgid(pid), signal.SIGKILL)
    except Exception:
        try:
            os.kill(pid, 9)
        except Exception:
            pass


def resolve_path(raw) -> Path:
    if not raw or not str(raw).strip():
        return Path.home().resolve()
    p = os.path.expandvars(os.path.expanduser(str(raw).strip().strip('"')))
    return Path(p).resolve()


def human_size(num) -> str:
    try:
        num = float(num)
    except (TypeError, ValueError):
        return "-"
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(num) < 1024.0 or unit == "TB":
            return f"{num:.0f} {unit}" if unit == "B" else f"{num:.1f} {unit}"
        num /= 1024.0
    return f"{num:.1f} TB"


# --------------------------------------------------------------------
# Python interpreter discovery (works inside a frozen EXE too)
# --------------------------------------------------------------------
_PY_CACHE = {"cmd": None, "path": None}


def python_command() -> list:
    if _PY_CACHE["cmd"]:
        return list(_PY_CACHE["cmd"])
    if not getattr(sys, "frozen", False):
        _PY_CACHE["cmd"] = [sys.executable]
        _PY_CACHE["path"] = sys.executable
        return [sys.executable]
    candidates = []
    py_launcher = shutil.which("py")
    if py_launcher:
        candidates.append([py_launcher, "-3"])
    for name in ("python", "python3"):
        found = shutil.which(name)
        if found:
            candidates.append([found])
    for cmd in candidates:
        try:
            probe = subprocess.run(
                cmd + ["-c", "import sys;print(sys.version_info[0])"],
                capture_output=True,
                text=True,
                timeout=8,
                creationflags=CREATE_NO_WINDOW,
                env=child_env(),
            )
            if probe.returncode == 0 and probe.stdout.strip().startswith("3"):
                _PY_CACHE["cmd"] = cmd
                _PY_CACHE["path"] = cmd[0]
                return list(cmd)
        except Exception:
            continue
    _PY_CACHE["cmd"] = []
    return []


# --------------------------------------------------------------------
# Shells
# --------------------------------------------------------------------
SHELL_DEFS = {
    "powershell": {
        "label": "PowerShell",
        "exe": ["powershell.exe"],
        "args": ["-NoLogo", "-NoProfile", "-NoExit"],
        "run": ["-NoLogo", "-NoProfile", "-NonInteractive", "-Command"],
    },
    "pwsh": {
        "label": "PowerShell 7",
        "exe": ["pwsh"],
        "args": ["-NoLogo", "-NoProfile", "-NoExit"],
        "run": ["-NoLogo", "-NoProfile", "-NonInteractive", "-Command"],
    },
    "cmd": {
        "label": "Command Prompt",
        "exe": ["cmd.exe"],
        "args": ["/Q", "/K", "chcp 65001>nul"],
        "run": ["/d", "/c"],
    },
    "bash": {
        "label": "Bash",
        "exe": ["bash"],
        "args": ["-i"],
        "run": ["-lc"],
    },
    "wsl": {
        "label": "WSL",
        "exe": ["wsl.exe"],
        "args": [],
        "run": ["bash", "-lc"],
    },
}


def shell_exists(name: str) -> bool:
    d = SHELL_DEFS.get(name)
    if not d:
        return False
    return shutil.which(d["exe"][0]) is not None


def available_shells() -> list:
    return [
        {"id": sid, "label": d["label"]}
        for sid, d in SHELL_DEFS.items()
        if shell_exists(sid)
    ]


def default_shell() -> str:
    for name in ("powershell", "pwsh", "cmd", "bash"):
        if shell_exists(name):
            return name
    return "cmd"


def build_run_command(command: str, shell: str) -> list:
    shell = (shell or "").lower()
    if shell == "python":
        py = python_command()
        if not py:
            raise RuntimeError("Python is not installed or not on PATH.")
        return py + ["-c", command]
    if shell not in SHELL_DEFS or not shell_exists(shell):
        shell = default_shell()
    d = SHELL_DEFS[shell]
    if shell == "cmd":
        return d["exe"] + d["run"] + ["chcp 65001>nul & " + command]
    if shell in ("powershell", "pwsh"):
        prefix = "try{$OutputEncoding=[Console]::OutputEncoding=[Text.Encoding]::UTF8}catch{}; "
        return d["exe"] + d["run"] + [prefix + command]
    if shell == "bash":
        return d["exe"] + d["run"] + [command]
    if shell == "wsl":
        return d["exe"] + ["bash", "-lc", command]
    return d["exe"] + d["run"] + [command]


def run_program(cmd: list, cwd: Path, timeout: int = 120) -> dict:
    started = time.time()
    try:
        proc = subprocess.Popen(
            cmd,
            cwd=str(cwd),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            stdin=subprocess.DEVNULL,
            creationflags=CREATE_NO_WINDOW,
            env=child_env(),
            start_new_session=(os.name != "nt"),
        )
    except FileNotFoundError as exc:
        return {
            "ok": False,
            "stdout": "",
            "stderr": f"Command not found: {exc}",
            "code": -1,
            "duration": 0,
        }
    except Exception as exc:
        return {
            "ok": False,
            "stdout": "",
            "stderr": str(exc),
            "code": -1,
            "duration": 0,
        }

    timed_out = False
    try:
        out_b, err_b = proc.communicate(timeout=max(1, timeout))
    except subprocess.TimeoutExpired:
        timed_out = True
        kill_tree(proc.pid)
        try:
            out_b, err_b = proc.communicate(timeout=10)
        except Exception:
            out_b, err_b = b"", b""
    except Exception as exc:
        kill_tree(proc.pid)
        return {"ok": False, "stdout": "", "stderr": str(exc), "code": -1, "duration": 0}

    stdout = decode_bytes(out_b or b"")
    stderr = decode_bytes(err_b or b"")
    if timed_out:
        stderr += f"\n[timeout] Command exceeded {timeout}s and was stopped."
    return {
        "ok": proc.returncode == 0 and not timed_out,
        "stdout": stdout,
        "stderr": stderr,
        "code": proc.returncode,
        "duration": round(time.time() - started, 2),
        "timed_out": timed_out,
    }


def run_capture(command: str, shell: str, cwd: Path, timeout: int = 120) -> dict:
    try:
        cmd = build_run_command(command, shell)
    except Exception as exc:
        return {"ok": False, "stdout": "", "stderr": str(exc), "code": -1, "duration": 0}
    return run_program(cmd, cwd, timeout)


# --------------------------------------------------------------------
# Streaming command runner (NDJSON events)
# --------------------------------------------------------------------
def stream_process(cmd: list, cwd: Path, timeout: int, emit) -> None:
    started = time.time()
    try:
        proc = subprocess.Popen(
            cmd,
            cwd=str(cwd),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            stdin=subprocess.DEVNULL,
            bufsize=0,
            creationflags=CREATE_NO_WINDOW,
            env=child_env(),
            start_new_session=(os.name != "nt"),
        )
    except FileNotFoundError as exc:
        emit({"type": "exit", "code": -1, "error": f"Command not found: {exc}", "duration": 0})
        return
    except Exception as exc:
        emit({"type": "exit", "code": -1, "error": str(exc), "duration": 0})
        return

    q: queue.Queue = queue.Queue()

    def reader(stream, name):
        fd = stream.fileno()
        while True:
            try:
                chunk = os.read(fd, 65536)
            except OSError:
                break
            if not chunk:
                break
            q.put((name, chunk))
        q.put((name, None))

    threads = [
        threading.Thread(target=reader, args=(proc.stdout, "out"), daemon=True),
        threading.Thread(target=reader, args=(proc.stderr, "err"), daemon=True),
    ]
    for t in threads:
        t.start()

    decoders = {"out": codecs.getincrementaldecoder("utf-8")("replace"),
                "err": codecs.getincrementaldecoder("utf-8")("replace")}
    open_streams = 2
    deadline = started + max(1, timeout)
    timed_out = False

    try:
        while open_streams > 0:
            remaining = deadline - time.time()
            if remaining <= 0:
                timed_out = True
                kill_tree(proc.pid)
                break
            try:
                name, chunk = q.get(timeout=min(0.25, max(0.02, remaining)))
            except queue.Empty:
                if proc.poll() is not None and q.empty():
                    # drain what's left then stop
                    try:
                        while True:
                            name, chunk = q.get_nowait()
                            if chunk is None:
                                open_streams -= 1
                            else:
                                text = decoders[name].decode(chunk)
                                if text:
                                    emit({"type": name, "text": text})
                    except queue.Empty:
                        break
                continue
            if chunk is None:
                open_streams -= 1
                tail = decoders[name].decode(b"", final=True)
                if tail:
                    emit({"type": name, "text": tail})
                continue
            text = decoders[name].decode(chunk)
            if text:
                emit({"type": name, "text": text})
    except (BrokenPipeError, ConnectionResetError):
        kill_tree(proc.pid)
        return
    except Exception as exc:
        kill_tree(proc.pid)
        emit({"type": "exit", "code": -1, "error": str(exc), "duration": round(time.time() - started, 2)})
        return

    try:
        proc.wait(timeout=5)
    except Exception:
        kill_tree(proc.pid)

    code = proc.returncode if proc.returncode is not None else -1
    if timed_out:
        code = -9
        emit({"type": "err", "text": f"\n[timeout] Command exceeded {timeout}s and was stopped.\n"})
    emit({
        "type": "exit",
        "code": code,
        "duration": round(time.time() - started, 2),
        "timed_out": timed_out,
    })


# --------------------------------------------------------------------
# Interactive terminal sessions
# --------------------------------------------------------------------
class TermSession:
    _counter = 0

    def __init__(self, shell: str, cwd: Path):
        TermSession._counter += 1
        self.id = f"term{TermSession._counter}_{int(time.time() * 1000)}"
        self.shell = shell if shell in SHELL_DEFS and shell_exists(shell) else default_shell()
        self.cwd = cwd
        self.chunks = deque(maxlen=4000)
        self.seq = 0
        self.alive = True
        self.lock = threading.Lock()
        self.proc = None
        self.decoder = codecs.getincrementaldecoder("utf-8")("replace")
        self._start()

    def _start(self):
        d = SHELL_DEFS[self.shell]
        cmd = d["exe"] + d["args"]
        self.proc = subprocess.Popen(
            cmd,
            cwd=str(self.cwd),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            bufsize=0,
            creationflags=CREATE_NO_WINDOW,
            env=child_env(),
        )
        threading.Thread(target=self._reader, daemon=True).start()

    def _push(self, text: str):
        if not text:
            return
        with self.lock:
            self.seq += 1
            self.chunks.append((self.seq, text))

    def _reader(self):
        fd = self.proc.stdout.fileno()
        while True:
            try:
                data = os.read(fd, 65536)
            except OSError:
                break
            if not data:
                break
            self._push(self.decoder.decode(data))
        self._push(self.decoder.decode(b"", final=True))
        self.alive = False

    def write(self, data: str):
        if not self.alive or not self.proc or self.proc.poll() is not None:
            return False
        try:
            self.proc.stdin.write(data.encode("utf-8", "replace"))
            self.proc.stdin.flush()
            return True
        except Exception:
            self.alive = False
            return False

    def poll(self, cursor: int) -> dict:
        with self.lock:
            items = [(s, t) for s, t in self.chunks if s > cursor]
            new_cursor = self.seq
        return {
            "id": self.id,
            "alive": self.alive and self.proc is not None and self.proc.poll() is None,
            "cursor": new_cursor,
            "chunks": [{"seq": s, "text": t} for s, t in items],
        }

    def stop(self):
        self.alive = False
        if self.proc and self.proc.poll() is None:
            kill_tree(self.proc.pid)
        try:
            if self.proc and self.proc.stdin:
                self.proc.stdin.close()
        except Exception:
            pass


TERMS: dict = {}
TERMS_LOCK = threading.Lock()


# --------------------------------------------------------------------
# System information
# --------------------------------------------------------------------
_SYS_CACHE = {"at": 0.0, "data": None}


class MEMORYSTATUSEX(ctypes.Structure):
    _fields_ = [
        ("dwLength", ctypes.c_ulong),
        ("dwMemoryLoad", ctypes.c_ulong),
        ("ullTotalPhys", ctypes.c_ulonglong),
        ("ullAvailPhys", ctypes.c_ulonglong),
        ("ullTotalPageFile", ctypes.c_ulonglong),
        ("ullAvailPageFile", ctypes.c_ulonglong),
        ("ullTotalVirtual", ctypes.c_ulonglong),
        ("ullAvailVirtual", ctypes.c_ulonglong),
        ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
    ]


def memory_info() -> dict:
    try:
        if os.name == "nt":
            stat = MEMORYSTATUSEX()
            stat.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat))
            return {
                "total": stat.ullTotalPhys,
                "available": stat.ullAvailPhys,
                "used": stat.ullTotalPhys - stat.ullAvailPhys,
                "percent": stat.dwMemoryLoad,
            }
    except Exception:
        pass
    return {}


TOOL_SPECS = [
    ("python", ["python", "--version"]),
    ("pip", ["pip", "--version"]),
    ("node", ["node", "--version"]),
    ("npm", ["npm", "--version"]),
    ("git", ["git", "--version"]),
    ("code", ["code", "--version"]),
    ("ffmpeg", ["ffmpeg", "-version"]),
    ("7z", ["7z"]),
    ("winget", ["winget", "--version"]),
    ("curl", ["curl", "--version"]),
    ("pwsh", ["pwsh", "--version"]),
    ("bash", ["bash", "--version"]),
]


def detect_tools() -> list:
    from concurrent.futures import ThreadPoolExecutor

    def probe(spec):
        name, cmd = spec
        exe = shutil.which(cmd[0])
        if not exe:
            return None
        version = ""
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                timeout=3,
                creationflags=CREATE_NO_WINDOW,
                env=child_env(),
            )
            text = decode_bytes((proc.stdout or b"") + (proc.stderr or b""))
            first = next((ln.strip() for ln in text.splitlines() if ln.strip()), "")
            version = re.sub(r"\s+", " ", first)[:120]
        except Exception:
            pass
        return {"name": name, "path": exe, "version": version}

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(probe, TOOL_SPECS))
    return [r for r in results if r]


def system_info(force: bool = False) -> dict:
    now = time.time()
    if not force and _SYS_CACHE["data"] and now - _SYS_CACHE["at"] < 30:
        return _SYS_CACHE["data"]
    home = Path.home()
    disk = {}
    try:
        usage = shutil.disk_usage(str(home))
        disk = {"total": usage.total, "used": usage.used, "free": usage.free,
                "percent": round(usage.used / usage.total * 100, 1) if usage.total else 0}
    except Exception:
        pass
    py = python_command()
    data = {
        "app": APP_NAME,
        "version": APP_VERSION,
        "frozen": bool(getattr(sys, "frozen", False)),
        "os": platform.platform(),
        "os_release": platform.release(),
        "machine": platform.machine(),
        "processor": platform.processor(),
        "hostname": socket.gethostname(),
        "user": os.environ.get("USERNAME") or os.environ.get("USER") or "user",
        "python": platform.python_version(),
        "python_path": py[0] if py else "",
        "cwd": str(Path.cwd()),
        "home": str(home),
        "desktop": str(home / "Desktop"),
        "downloads": str(home / "Downloads"),
        "documents": str(home / "Documents"),
        "cpu_count": os.cpu_count(),
        "memory": memory_info(),
        "disk": disk,
        "tools": detect_tools(),
        "shells": available_shells(),
        "default_shell": default_shell(),
        "uptime_app": int(time.time() - START_TIME),
        "port": SERVER_PORT,
    }
    _SYS_CACHE["at"] = now
    _SYS_CACHE["data"] = data
    return data


# --------------------------------------------------------------------
# File system helpers
# --------------------------------------------------------------------
FILE_ATTRIBUTE_HIDDEN = 0x2


def is_hidden(entry) -> bool:
    if entry.name.startswith("."):
        return True
    try:
        if os.name == "nt":
            attrs = ctypes.windll.kernel32.GetFileAttributesW(str(entry.path))
            return attrs != -1 and bool(attrs & FILE_ATTRIBUTE_HIDDEN)
    except Exception:
        pass
    return False


def fs_list(raw_path) -> dict:
    path = resolve_path(raw_path)
    if not path.is_dir():
        raise FileNotFoundError(f"Folder not found: {path}")
    entries = []
    with os.scandir(str(path)) as it:
        for entry in it:
            try:
                st = entry.stat(follow_symlinks=False)
                is_dir = entry.is_dir(follow_symlinks=False)
            except OSError:
                continue
            entries.append({
                "name": entry.name,
                "path": str(Path(entry.path)),
                "is_dir": is_dir,
                "size": 0 if is_dir else st.st_size,
                "modified": st.st_mtime,
                "hidden": is_hidden(entry),
                "ext": "" if is_dir else Path(entry.name).suffix.lower(),
            })
    entries.sort(key=lambda e: (not e["is_dir"], e["name"].lower()))
    parent = str(path.parent) if path.parent != path else None
    return {"path": str(path), "parent": parent, "entries": entries[:3000],
            "count": len(entries)}


def pick_folder(initial: str = "") -> dict:
    """Open a native Windows folder picker and return the chosen directory."""
    if os.name != "nt":
        return {"ok": False, "error": "The folder picker is available on Windows only."}
    ps_script = (
        "$ProgressPreference='SilentlyContinue'; "
        "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; "
        "Add-Type -AssemblyName System.Windows.Forms; "
        "$d = New-Object System.Windows.Forms.FolderBrowserDialog; "
        "$d.Description = 'Choose the project folder'; "
        "$d.ShowNewFolderButton = $true; "
        "$p = $env:MARDRUS_PICK_INITIAL; "
        "if ($p -and (Test-Path -LiteralPath $p -PathType Container)) { $d.SelectedPath = $p }; "
        "if ($d.ShowDialog() -eq [System.Windows.Forms.DialogResult]::OK) "
        "{ [Console]::Write($d.SelectedPath) }"
    )
    encoded = base64.b64encode(ps_script.encode("utf-16le")).decode("ascii")
    env = child_env()
    env["MARDRUS_PICK_INITIAL"] = str(initial or "")
    try:
        proc = subprocess.run(
            ["powershell.exe", "-STA", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
            capture_output=True,
            env=env,
            creationflags=CREATE_NO_WINDOW,
            timeout=300,
        )
    except subprocess.TimeoutExpired:
        return {"ok": True, "canceled": True, "path": ""}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
    selected = decode_bytes(proc.stdout or b"").strip()
    if not selected:
        return {"ok": True, "canceled": True, "path": ""}
    try:
        path = resolve_path(selected)
        if not path.is_dir():
            raise FileNotFoundError(f"Folder not found: {path}")
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
    return {"ok": True, "canceled": False, "path": str(path)}


def fs_read(raw_path, max_bytes: int = 400_000) -> dict:
    path = resolve_path(raw_path)
    if not path.is_file():
        raise FileNotFoundError(f"File not found: {path}")
    size = path.stat().st_size
    with open(path, "rb") as fh:
        data = fh.read(max_bytes + 1)
    truncated = len(data) > max_bytes
    data = data[:max_bytes]
    binary = b"\x00" in data[:4096]
    if binary:
        return {"path": str(path), "binary": True, "size": size,
                "content": "", "truncated": truncated}
    content = decode_bytes(data)
    return {"path": str(path), "binary": False, "size": size,
            "content": content, "truncated": truncated}


def fs_write(raw_path, content: str, append: bool = False) -> dict:
    path = resolve_path(raw_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    mode = "a" if append else "w"
    with open(path, mode, encoding="utf-8", newline="\n") as fh:
        fh.write(content if content is not None else "")
    return {"path": str(path), "size": path.stat().st_size}


def fs_mkdir(raw_path) -> dict:
    path = resolve_path(raw_path)
    path.mkdir(parents=True, exist_ok=True)
    return {"path": str(path)}


class SHFILEOPSTRUCTW(ctypes.Structure):
    _fields_ = [
        ("hwnd", ctypes.c_void_p),
        ("wFunc", ctypes.c_uint),
        ("pFrom", ctypes.c_wchar_p),
        ("pTo", ctypes.c_wchar_p),
        ("fFlags", ctypes.c_ushort),
        ("fAnyOperationsAborted", ctypes.c_bool),
        ("hNameMappings", ctypes.c_void_p),
        ("lpszProgressTitle", ctypes.c_wchar_p),
    ]


def recycle_path(path: Path) -> bool:
    if os.name != "nt":
        return False
    try:
        op = SHFILEOPSTRUCTW()
        op.wFunc = 3  # FO_DELETE
        op.pFrom = str(path) + "\0\0"
        op.fFlags = 0x0040 | 0x0010 | 0x0004  # ALLOWUNDO | NOCONFIRMATION | SILENT
        ctypes.windll.shell32.SHFileOperationW.argtypes = [ctypes.POINTER(SHFILEOPSTRUCTW)]
        ctypes.windll.shell32.SHFileOperationW.restype = ctypes.c_int
        result = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
        return result == 0 and not op.fAnyOperationsAborted
    except Exception:
        return False


def fs_delete(raw_path, permanent: bool = False) -> dict:
    path = resolve_path(raw_path)
    if not path.exists() and not path.is_symlink():
        raise FileNotFoundError(f"Path not found: {path}")
    if path == Path.home() or path == path.parent:
        raise ValueError("Refusing to delete a root/home folder.")
    recycled = False
    if not permanent:
        recycled = recycle_path(path)
    if not recycled:
        if path.is_dir() and not path.is_symlink():
            shutil.rmtree(str(path))
        else:
            path.unlink()
    return {"path": str(path), "recycled": recycled}


def fs_search(raw_path, query: str, limit: int = 200, max_depth: int = 5) -> dict:
    root = resolve_path(raw_path)
    query = (query or "").lower()
    skip = {"node_modules", ".git", "__pycache__", ".venv", "venv", "AppData",
            "$Recycle.Bin", "System Volume Information", ".cache"}
    results = []
    root_depth = len(root.parts)
    for dirpath, dirnames, filenames in os.walk(str(root)):
        depth = len(Path(dirpath).parts) - root_depth
        if depth >= max_depth:
            dirnames[:] = []
        dirnames[:] = [d for d in dirnames if d.lower() not in skip and not d.startswith("$")]
        for name in filenames + dirnames:
            if query and query not in name.lower():
                continue
            full = Path(dirpath) / name
            try:
                is_dir = full.is_dir()
                size = 0 if is_dir else full.stat().st_size
            except OSError:
                is_dir, size = False, 0
            results.append({"name": name, "path": str(full), "is_dir": is_dir, "size": size})
            if len(results) >= limit:
                return {"path": str(root), "query": query, "entries": results, "truncated": True}
    return {"path": str(root), "query": query, "entries": results, "truncated": False}


# --------------------------------------------------------------------
# Web access (for the desktop agent)
# --------------------------------------------------------------------
WEB_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/122.0 Safari/537.36 MardusCode/2.1"
)
MAX_WEB_BYTES = 3_000_000
MAX_DOWNLOAD_BYTES = 100 * 1024 * 1024


class _HTMLTextExtractor(HTMLParser):
    BLOCK_TAGS = {
        "br", "p", "div", "li", "ul", "ol", "tr", "td", "th", "h1", "h2", "h3",
        "h4", "h5", "h6", "section", "article", "header", "footer", "pre", "blockquote",
    }
    SKIP_TAGS = {"script", "style", "noscript", "svg", "iframe", "head"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP_TAGS:
            self._skip += 1
        elif tag in self.BLOCK_TAGS:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in self.SKIP_TAGS and self._skip:
            self._skip -= 1
        elif tag in self.BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self._skip and data.strip():
            self.parts.append(data.strip())


def html_to_text(markup: str) -> str:
    try:
        parser = _HTMLTextExtractor()
        parser.feed(markup)
        parser.close()
        lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in "".join(parser.parts).splitlines()]
        text = "\n".join(ln for ln in lines if ln)
        return re.sub(r"\n{3,}", "\n\n", text).strip()
    except Exception:
        return html.unescape(re.sub(r"<[^>]+>", " ", markup))


def assert_public_url(url: str) -> None:
    """Harness-style SSRF guard: never fetch private or loopback destinations."""
    host = (urllib.parse.urlparse(url).hostname or "").lower()
    if not host:
        raise ValueError("URL has no host.")
    if host in ("localhost", "localhost.localdomain") or host.endswith((".localhost", ".local", ".internal")):
        raise ValueError("Local/private hostnames are blocked.")
    try:
        ip = ipaddress.ip_address(host.strip("[]"))
    except ValueError:
        ip = None
    if ip is not None:
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast or ip.is_unspecified:
            raise ValueError("Private or local IP addresses are blocked.")
        return
    if re.match(r"^\d{1,3}(\.\d{1,3}){3}$", host):
        raise ValueError("Invalid IP address in URL.")


def _web_request(url: str, timeout: int, max_bytes: int):
    url = str(url or "").strip()
    if not re.match(r"^https?://", url, re.I):
        raise ValueError("Only http:// and https:// URLs are allowed.")
    assert_public_url(url)
    req = urllib.request.Request(url, headers={
        "User-Agent": WEB_USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/json,text/plain,*/*",
        "Accept-Language": "en-US,en;q=0.9",
    })
    with urllib.request.urlopen(req, timeout=max(1, min(int(timeout), 90))) as resp:
        raw = resp.read(max_bytes + 1)
        return raw, resp.headers, resp.geturl(), getattr(resp, "status", 200)


def web_fetch_url(url: str, timeout: int = 20, max_bytes: int = MAX_WEB_BYTES) -> dict:
    raw, headers, final_url, status = _web_request(url, timeout, max_bytes)
    truncated = len(raw) > max_bytes
    ctype = headers.get("Content-Type", "") or ""
    text = decode_bytes(raw[:max_bytes])
    if "html" in ctype.lower() or re.search(r"<\s*(html|body|div|p|a|title)\b", text[:3000], re.I):
        text = html_to_text(text)
    return {
        "ok": True, "url": final_url, "status": status, "content_type": ctype,
        "content": text, "truncated": truncated,
    }


def browser_page(url: str) -> str:
    """Fetch a page and rewrite it so it can be shown in the in-app browser."""
    raw, _, final_url, _ = _web_request(url, 20, 4_000_000)
    markup = decode_bytes(raw)
    # Our proxy supplies the page itself, so remote frame/CSP headers never apply.
    # Strip the in-page equivalents that try to break out of the iframe.
    markup = re.sub(r"<meta[^>]+http-equiv\s*=\s*[\"']?refresh[\"']?[^>]*>", "", markup, flags=re.I)
    markup = re.sub(r"<meta[^>]+http-equiv\s*=\s*[\"']?content-security-policy[\"']?[^>]*>", "", markup, flags=re.I)
    markup = re.sub(r"<base\b[^>]*>", "", markup, flags=re.I)
    markup = re.sub(r"\bif\s*\(\s*(?:top|self|parent)\s*!=\s*(?:top|self|parent)\s*\)\s*\{[^}]*\}", "", markup, flags=re.I)
    markup = re.sub(r"\btop\s*\.\s*location\s*=\s*[^;]+;", "", markup, flags=re.I)
    inject = (
        '<base href="' + html.escape(final_url, quote=True) + '">'
        '<script>(function(){var T=' + json.dumps(TOKEN) + ';'
        'document.addEventListener("click",function(e){'
        'var a=e.target.closest&&e.target.closest("a[href]");if(!a)return;'
        'var h=a.getAttribute("href");if(!h||/^(#|javascript:|mailto:|tel:)/i.test(h))return;'
        'e.preventDefault();var u=new URL(h,document.baseURI).href;'
        'window.location.href="/api/browser/page?url="+encodeURIComponent(u)+'
        '"&token="+encodeURIComponent(T);},true);})();</script>'
    )
    if re.search(r"<head[^>]*>", markup, re.I):
        markup = re.sub(r"(<head[^>]*>)", lambda m: m.group(1) + inject, markup, count=1, flags=re.I)
    else:
        markup = inject + markup
    return markup


def web_search(query: str, limit: int = 8, timeout: int = 20) -> dict:
    query = str(query or "").strip()
    if not query:
        raise ValueError("Search query is required.")
    limit = max(1, min(int(limit or 8), 20))
    results = []
    provider = "Bing"

    # Primary: Bing, whose result links are base64-wrapped in /ck/a?...&u=a1...
    try:
        url = ("https://www.bing.com/search?q=" + urllib.parse.quote_plus(query) +
               "&count=" + str(min(limit * 2, 30)))
        raw, _, _, _ = _web_request(url, timeout, 4_000_000)
        markup = decode_bytes(raw)
        for block in re.findall(r'<li class="b_algo".*?</li>', markup, re.I | re.S):
            anchor = re.search(r'<h2[^>]*>\s*<a[^>]*href="([^"]+)"[^>]*>(.*?)</a>', block, re.I | re.S)
            if not anchor:
                continue
            link = html.unescape(anchor.group(1))
            wrapped = re.search(r"[?&]u=a1([A-Za-z0-9_\-]+)", link)
            if wrapped:
                try:
                    b64 = wrapped.group(1) + "=" * (-len(wrapped.group(1)) % 4)
                    link = base64.urlsafe_b64decode(b64).decode("utf-8", "replace")
                except Exception:
                    pass
            title = html_to_text(anchor.group(2))
            snippet = ""
            for para in re.findall(r'<p[^>]*>(.*?)</p>', block, re.I | re.S):
                snippet = html_to_text(para)
                if snippet:
                    break
            if link.lower().startswith("http") and title:
                results.append({"title": title.strip()[:300], "url": link,
                                "snippet": snippet.strip()[:600]})
                if len(results) >= limit:
                    break
    except Exception:
        pass

    # Fallback: DuckDuckGo HTML (sometimes blocked by their bot challenge)
    if not results:
        provider = "DuckDuckGo"
        try:
            url = "https://html.duckduckgo.com/html/?q=" + urllib.parse.quote_plus(query)
            raw, _, _, _ = _web_request(url, timeout, 2_000_000)
            markup = decode_bytes(raw)
            links = re.finditer(
                r'<a[^>]*class="[^"]*result__a[^"]*"[^>]*href="([^"]+)"[^>]*>(.*?)</a>',
                markup, re.I | re.S,
            )
            snippets = re.findall(
                r'class="[^"]*result__snippet[^"]*"[^>]*>(.*?)</a>', markup, re.I | re.S,
            )
            for i, match in enumerate(links):
                link = html.unescape(match.group(1))
                uddg = re.search(r"[?&]uddg=([^&]+)", link)
                if uddg:
                    link = urllib.parse.unquote(uddg.group(1))
                title = html_to_text(match.group(2)) if "<" in match.group(2) else html.unescape(match.group(2))
                snippet = html_to_text(snippets[i]) if i < len(snippets) else ""
                results.append({"title": title.strip(), "url": link, "snippet": snippet.strip()})
                if len(results) >= limit:
                    break
        except Exception:
            pass

    if not results:
        return {"ok": False, "query": query, "results": [],
                "error": "No search results could be read. Try web_fetch with a direct URL."}
    return {"ok": True, "query": query, "provider": provider,
            "count": len(results), "results": results}


# --------------------------------------------------------------------
# Speech synthesis (Arabic / French / English)
# --------------------------------------------------------------------
EDGE_TTS_VOICES = {
    "ar": "ar-SA-ZariyahNeural",
    "fr": "fr-FR-DeniseNeural",
    "en": "en-US-AriaNeural",
}
GOOGLE_TTS_LANGS = {"ar": "ar", "fr": "fr", "en": "en"}


def detect_speech_language(text: str) -> str:
    text = str(text or "")
    if len(re.findall(r"[\u0600-\u06FF]", text)) >= 4:
        return "ar"
    if re.search(r"[àâçéèêëîïôûùüÿœ]", text, re.I):
        return "fr"
    if re.search(r"\b(le|la|les|des|une|un|est|sont|pour|avec|dans|vous|nous|bonjour|merci)\b", text, re.I):
        return "fr"
    return "en"


def clean_tts_text(text: str) -> str:
    text = str(text or "")
    text = re.sub(r"```.*?```", " ", text, flags=re.S)
    text = re.sub(r"`([^`]*)`", r"\1", text)
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"https?://\S+", " ", text)
    text = re.sub(r"(?m)^\s{0,3}#{1,6}\s*", "", text)
    text = re.sub(r"(?m)^\s*[-*+]\s+", "", text)
    text = re.sub(r"[*_~]{2,}", " ", text)
    text = html.unescape(text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def tts_text_chunks(text: str, limit: int = 160):
    buf = ""
    for word in str(text or "").split():
        if len(buf) + len(word) + 1 > limit:
            if buf:
                yield buf
            buf = word
        else:
            buf = f"{buf} {word}".strip()
    if buf:
        yield buf


def _edge_tts_bytes(text: str, voice: str) -> bytes:
    import asyncio
    import edge_tts

    async def run() -> bytes:
        communicate = edge_tts.Communicate(text, voice)
        audio = bytearray()
        async for chunk in communicate.stream():
            if chunk.get("type") == "audio":
                audio.extend(chunk.get("data") or b"")
        return bytes(audio)

    audio = asyncio.run(run())
    if not audio:
        raise RuntimeError("Edge voice returned no audio")
    return audio


def _google_tts_bytes(text: str, lang: str) -> bytes:
    audio = bytearray()
    for chunk in tts_text_chunks(text, 160):
        params = urllib.parse.urlencode({
            "ie": "UTF-8", "client": "tw-ob", "tl": GOOGLE_TTS_LANGS.get(lang, "en"),
            "q": chunk, "ttsspeed": "1",
        })
        req = urllib.request.Request(
            "https://translate.googleapis.com/translate_tts?" + params,
            headers={
                "User-Agent": WEB_USER_AGENT,
                "Referer": "https://translate.google.com/",
                "Accept": "audio/mpeg,audio/*;q=0.9,*/*;q=0.8",
            },
        )
        with urllib.request.urlopen(req, timeout=25) as resp:
            part = resp.read()
            ctype = str(resp.headers.get("Content-Type") or "").lower()
        if len(part) < 120 or ("audio" not in ctype and not part.startswith(b"\xff")):
            raise RuntimeError("Google voice returned invalid audio")
        audio.extend(part)
    if not audio:
        raise RuntimeError("Google voice returned no audio")
    return bytes(audio)


def synthesize_speech(text: str, lang: str = "") -> tuple[bytes, dict]:
    """Return (mp3_bytes, metadata). Arabic prefers Google's neural voice
    because Edge's Arabic endpoint currently drops RTL-only input."""
    text = clean_tts_text(text)
    if not text:
        raise ValueError("There is nothing to read aloud.")
    text = text[:12000]
    lang = (lang or "").strip().lower()
    if lang not in ("ar", "fr", "en"):
        lang = detect_speech_language(text)

    cache_key = hashlib.sha256(f"{lang}|{text}".encode("utf-8")).hexdigest()
    cache_file = TTS_CACHE_DIR / f"{cache_key}.mp3"
    if cache_file.is_file() and cache_file.stat().st_size > 120:
        return cache_file.read_bytes(), {"lang": lang, "provider": "cache", "voice": EDGE_TTS_VOICES.get(lang, "")}

    errors = []
    providers = ["google", "edge"] if lang == "ar" else ["edge", "google"]
    for provider in providers:
        try:
            if provider == "edge":
                voice = EDGE_TTS_VOICES.get(lang, EDGE_TTS_VOICES["en"])
                audio = _edge_tts_bytes(text, voice)
                meta = {"lang": lang, "provider": "edge", "voice": voice}
            else:
                audio = _google_tts_bytes(text, lang)
                meta = {"lang": lang, "provider": "google", "voice": f"google-{lang}"}
            if audio:
                try:
                    cache_file.write_bytes(audio)
                except OSError:
                    pass
                return audio, meta
        except Exception as exc:
            errors.append(f"{provider}: {exc}")
            log(f"[tts] {provider} failed: {exc}")
    raise RuntimeError("Speech synthesis failed. " + " | ".join(errors))


def web_download(url: str, raw_path, timeout: int = 60) -> dict:
    target = resolve_path(raw_path)
    raw, headers, final_url, status = _web_request(url, timeout, MAX_DOWNLOAD_BYTES)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(raw[:MAX_DOWNLOAD_BYTES])
    return {
        "ok": True, "path": str(target), "url": final_url, "status": status,
        "content_type": headers.get("Content-Type", ""), "size": target.stat().st_size,
        "truncated": len(raw) > MAX_DOWNLOAD_BYTES,
    }


def fs_transfer(raw_src, raw_dst, move: bool = False) -> dict:
    src = resolve_path(raw_src)
    dst = resolve_path(raw_dst)
    if not src.exists() and not src.is_symlink():
        raise FileNotFoundError(f"Source not found: {src}")
    dst.parent.mkdir(parents=True, exist_ok=True)
    if src.is_dir() and not src.is_symlink():
        if dst.exists():
            raise FileExistsError(f"Destination already exists: {dst}")
        if move:
            shutil.move(str(src), str(dst))
        else:
            shutil.copytree(str(src), str(dst))
    elif move:
        shutil.move(str(src), str(dst))
    else:
        shutil.copy2(str(src), str(dst))
    return {"ok": True, "path": str(dst), "moved": bool(move),
            "size": dst.stat().st_size if dst.is_file() else 0}


# --------------------------------------------------------------------
# Email OTP (optional SMTP)
# --------------------------------------------------------------------
def load_settings() -> dict:
    try:
        with open(DATA_DIR / "settings.json", "r", encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return {}


def save_settings(data: dict) -> dict:
    """Local credential store (Harness credentials-local pattern)."""
    current = load_settings()
    current.update(data)
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        (DATA_DIR / "settings.json").write_text(
            json.dumps(current, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError as exc:
        raise RuntimeError(f"Could not save settings: {exc}")
    return current


def _js_string(source: str, key: str, default: str = "") -> str:
    match = re.search(r"\b" + key + r"\s*:\s*[\"']([^\"']*)[\"']", source)
    return match.group(1) if match else default


def parse_config_providers():
    """Read provider blocks from app/config.js (groq, google, openai, ...)."""
    providers = {}
    default_provider = "groq"
    try:
        cfg = (BASE_DIR / "config.js").read_text(encoding="utf-8")
    except OSError:
        return providers, default_provider
    for name, body in re.findall(r"\b([a-zA-Z0-9_-]+)\s*:\s*\{([^{}]*?)\}", cfg, re.S):
        if "API_BASE_URL" not in body or "LABEL" not in body:
            continue
        providers[name] = {
            "label": _js_string(body, "LABEL", name.title()),
            "api_key": _js_string(body, "API_KEY"),
            "api_base_url": _js_string(body, "API_BASE_URL"),
            "model": _js_string(body, "MODEL"),
        }
    default_provider = _js_string(cfg, "DEFAULT_PROVIDER", default_provider) or default_provider
    return providers, default_provider


def ai_settings() -> dict:
    """Merge bundled config defaults with local credentials (keys never sent to the page)."""
    settings = load_settings()
    defaults, default_provider = parse_config_providers()
    stored = settings.get("providers") or {}
    providers = {}
    for name, cfg in defaults.items():
        saved = stored.get(name) or {}
        providers[name] = {
            "label": cfg.get("label") or name.title(),
            "api_key": saved.get("api_key") or cfg.get("api_key") or "",
            "api_base_url": saved.get("api_base_url") or cfg.get("api_base_url") or "",
            "model": saved.get("model") or cfg.get("model") or "",
        }

    active = settings.get("provider") or default_provider
    if active not in providers and providers:
        active = next(iter(providers))
    current = providers.get(active) or {}
    result = {
        "provider": active,
        "providers": providers,
        "api_key": current.get("api_key", ""),
        "api_base_url": current.get("api_base_url", ""),
        "model": current.get("model", ""),
    }
    if settings.get("allowed_hosts"):
        result["allowed_hosts"] = settings["allowed_hosts"]
    return result


def masked_ai_settings() -> dict:
    values = ai_settings()

    def mask(key) -> str:
        key = str(key or "")
        if len(key) > 12:
            return key[:6] + "..." + key[-4:]
        return "set" if key else ""

    values["api_key"] = mask(values.get("api_key"))
    values["providers"] = {
        name: dict(cfg, api_key=mask(cfg.get("api_key")))
        for name, cfg in (values.get("providers") or {}).items()
    }
    return values


def send_otp_email(recipient: str, otp: str) -> dict:
    import smtplib
    from email.mime.multipart import MIMEMultipart
    from email.mime.text import MIMEText

    settings = load_settings().get("smtp", {})
    user = os.environ.get("MARDRUS_SMTP_USER") or settings.get("user", "")
    password = os.environ.get("MARDRUS_SMTP_PASSWORD") or settings.get("password", "")
    host = os.environ.get("MARDRUS_SMTP_HOST") or settings.get("host", "smtp.gmail.com")
    port = int(os.environ.get("MARDRUS_SMTP_PORT") or settings.get("port", 587))

    if not user or not password:
        log(f"[OTP] SMTP not configured - code for {recipient} is {otp}")
        return {"success": True, "message": "SMTP not configured; code written to app log."}

    msg = MIMEMultipart()
    msg["From"] = f"Mardus Code <{user}>"
    msg["To"] = recipient
    msg["Subject"] = f"Your Mardus Code verification code: {otp}"
    html = f"""
    <div style="font-family:Arial,sans-serif;max-width:520px;margin:auto;padding:24px;border:1px solid #e5e7eb;border-radius:12px">
      <h2 style="color:#111827;margin:0 0 12px">Mardus Code verification</h2>
      <p style="color:#4b5563">Here is your single-use 6-digit verification code:</p>
      <div style="font-size:30px;font-weight:bold;letter-spacing:6px;color:#1b64f2;padding:16px;background:#eff6ff;border-radius:10px;text-align:center">{otp}</div>
      <p style="color:#9ca3af;font-size:12px;margin-top:20px">This code expires in 10 minutes. If you did not request it, ignore this email.</p>
    </div>
    """
    msg.attach(MIMEText(html, "html"))
    with smtplib.SMTP(host, port, timeout=20) as server:
        server.starttls()
        server.login(user, password)
        server.send_message(msg)
    return {"success": True, "message": "Email sent"}


# --------------------------------------------------------------------
# Computer control: screen capture, mouse, keyboard, windows (Windows)
# --------------------------------------------------------------------
SCREEN_MAX_WIDTH = 1600

try:
    if os.name == "nt":
        ctypes.windll.user32.SetProcessDPIAware()
except Exception:
    pass


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG),
        ("biHeight", wintypes.LONG), ("biPlanes", wintypes.WORD),
        ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
        ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD),
        ("biClrImportant", wintypes.DWORD),
    ]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG), ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD), ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_void_p),
    ]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD), ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_void_p),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wintypes.DWORD), ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    ]


class INPUTUNION(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("union", INPUTUNION)]


MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_MIDDLEDOWN = 0x0020
MOUSEEVENTF_MIDDLEUP = 0x0040
MOUSEEVENTF_WHEEL = 0x0800
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004
INPUT_KEYBOARD = 1

VK_NAMES = {
    "enter": 0x0D, "return": 0x0D, "tab": 0x09, "esc": 0x1B, "escape": 0x1B,
    "space": 0x20, "backspace": 0x08, "delete": 0x2E, "del": 0x2E,
    "insert": 0x2D, "home": 0x24, "end": 0x23, "pageup": 0x21, "pagedown": 0x22,
    "up": 0x26, "down": 0x28, "left": 0x37, "right": 0x27,
    "ctrl": 0x11, "control": 0x11, "shift": 0x10, "alt": 0x12, "win": 0x5B,
    "cmd": 0x5B, "meta": 0x5B, "capslock": 0x14, "numlock": 0x90,
    "printscreen": 0x2C, "pause": 0x13,
    "f1": 0x70, "f2": 0x71, "f3": 0x72, "f4": 0x73, "f5": 0x74, "f6": 0x75,
    "f7": 0x76, "f8": 0x77, "f9": 0x78, "f10": 0x79, "f11": 0x7A, "f12": 0x7B,
}


def _win32_or_error():
    if os.name != "nt":
        raise RuntimeError("Screen and input control is available on Windows only.")
    return ctypes.windll.user32


def screen_metrics() -> dict:
    try:
        u = _win32_or_error()
        pt = wintypes.POINT()
        u.GetCursorPos(ctypes.byref(pt))
        return {
            "ok": True,
            "width": int(u.GetSystemMetrics(0)),
            "height": int(u.GetSystemMetrics(1)),
            "mouse_x": int(pt.x),
            "mouse_y": int(pt.y),
        }
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def _png_chunk(tag: bytes, data: bytes) -> bytes:
    return (struct.pack(">I", len(data)) + tag + data +
            struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))


def _bgra_to_png(width: int, height: int, raw: bytes, max_width: int) -> bytes:
    """Convert a top-down 32-bit BGRA buffer to a PNG (stdlib only)."""
    scale = 1.0
    if max_width and width > max_width:
        scale = float(max_width) / float(width)
    out_w = max(1, int(round(width * scale)))
    out_h = max(1, int(round(height * scale)))
    stride = width * 4
    rows = []
    for y in range(out_h):
        src_y = min(height - 1, int(y / scale)) if scale != 1.0 else y
        row = raw[src_y * stride:(src_y + 1) * stride]
        pixels = bytearray(out_w * 3)
        if scale == 1.0:
            pixels[0::3] = row[2::4]
            pixels[1::3] = row[1::4]
            pixels[2::3] = row[0::4]
        else:
            for x in range(out_w):
                src_x = min(width - 1, int(x / scale)) * 4
                j = x * 3
                pixels[j] = row[src_x + 2]
                pixels[j + 1] = row[src_x + 1]
                pixels[j + 2] = row[src_x]
        rows.append(b"\x00" + bytes(pixels))
    ihdr = struct.pack(">IIBBBBB", out_w, out_h, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + _png_chunk(b"IHDR", ihdr) +
            _png_chunk(b"IDAT", zlib.compress(b"".join(rows), 6)) +
            _png_chunk(b"IEND", b""))


def _capture_with_powershell(target: Path) -> bytes:
    ps = (
        "Add-Type -AssemblyName System.Windows.Forms; "
        "Add-Type -AssemblyName System.Drawing; "
        "$b=[System.Windows.Forms.SystemInformation]::VirtualScreen; "
        "$bmp=New-Object System.Drawing.Bitmap($b.Width,$b.Height); "
        "$gfx=[System.Drawing.Graphics]::FromImage($bmp); "
        "$gfx.CopyFromScreen($b.Left,$b.Top,0,0,$bmp.Size); "
        f"$bmp.Save('{target}',[System.Drawing.Imaging.ImageFormat]::Png); "
        "$gfx.Dispose(); $bmp.Dispose()"
    )
    subprocess.run(
        ["powershell.exe", "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", ps],
        capture_output=True, timeout=30, creationflags=CREATE_NO_WINDOW, env=child_env(),
    )
    return target.read_bytes()


def capture_screen(max_width: int = SCREEN_MAX_WIDTH, save: bool = True) -> dict:
    u = _win32_or_error()
    g = ctypes.windll.gdi32
    w = int(u.GetSystemMetrics(0))
    h = int(u.GetSystemMetrics(1))
    try:
        max_width = max(320, min(int(max_width or SCREEN_MAX_WIDTH), 3840))
    except (TypeError, ValueError):
        max_width = SCREEN_MAX_WIDTH

    u.GetDC.restype = ctypes.c_void_p
    u.GetDC.argtypes = [wintypes.HWND]
    u.ReleaseDC.argtypes = [wintypes.HWND, ctypes.c_void_p]
    g.CreateCompatibleDC.restype = ctypes.c_void_p
    g.CreateCompatibleDC.argtypes = [ctypes.c_void_p]
    g.CreateCompatibleBitmap.restype = ctypes.c_void_p
    g.CreateCompatibleBitmap.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int]
    g.SelectObject.restype = ctypes.c_void_p
    g.SelectObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    g.BitBlt.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                         ctypes.c_int, ctypes.c_void_p, ctypes.c_int, ctypes.c_int,
                         wintypes.DWORD]
    g.GetDIBits.argtypes = [ctypes.c_void_p, ctypes.c_void_p, wintypes.UINT,
                            wintypes.UINT, ctypes.c_void_p, ctypes.c_void_p, wintypes.UINT]
    g.DeleteObject.argtypes = [ctypes.c_void_p]
    g.DeleteDC.argtypes = [ctypes.c_void_p]
    hdc = u.GetDC(0)
    if not hdc:
        raise RuntimeError("Could not open the screen device context.")
    memdc = None
    bmp = None
    png = None
    try:
        memdc = g.CreateCompatibleDC(hdc)
        bmp = g.CreateCompatibleBitmap(hdc, w, h)
        old = g.SelectObject(memdc, bmp)
        copied = g.BitBlt(memdc, 0, 0, w, h, hdc, 0, 0, 0x00CC0020)
        bi = BITMAPINFOHEADER()
        bi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bi.biWidth = w
        bi.biHeight = -h  # top-down rows
        bi.biPlanes = 1
        bi.biBitCount = 32
        bi.biCompression = 0
        buf = ctypes.create_string_buffer(w * h * 4)
        got = g.GetDIBits(memdc, bmp, 0, h, buf, ctypes.byref(bi), 0)
        g.SelectObject(memdc, old)
        if copied and got:
            png = _bgra_to_png(w, h, buf.raw[:w * h * 4], max_width)
    except Exception as exc:
        log(f"[screen] GDI capture failed ({exc}); trying PowerShell fallback.")
    finally:
        if memdc:
            g.DeleteDC(memdc)
        if bmp:
            g.DeleteObject(bmp)
        u.ReleaseDC(0, hdc)

    if png is None:
        fallback = TMP_DIR / f"screen_fallback_{int(time.time() * 1000)}.png"
        try:
            png = _capture_with_powershell(fallback)
        finally:
            try:
                fallback.unlink(missing_ok=True)
            except OSError:
                pass

    target = None
    if save:
        target = TMP_DIR / f"screen_{int(time.time() * 1000)}_{secrets.token_hex(3)}.png"
        target.write_bytes(png)
    encoded = base64.b64encode(png).decode("ascii")
    return {
        "ok": True,
        "width": max_width if w > max_width else w,
        "height": max(1, int(round(h * (max_width / float(w) if w > max_width else 1)))),
        "full_width": w,
        "full_height": h,
        "path": str(target) if target else "",
        "size": len(png),
        "image": encoded,
        "data_url": "data:image/png;base64," + encoded,
    }


def mouse_control(action: str, data: dict) -> dict:
    u = _win32_or_error()
    action = str(action or "move").lower()
    dry = bool(data.get("dry_run"))

    def num(key, default=0):
        try:
            return int(round(float(data.get(key, default))))
        except (TypeError, ValueError):
            return int(default)

    def clamp_x(v):
        return max(0, min(int(u.GetSystemMetrics(0)) - 1, v))

    def clamp_y(v):
        return max(0, min(int(u.GetSystemMetrics(1)) - 1, v))

    def click(btn="left"):
        if btn == "right":
            down, up = MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP
        elif btn == "middle":
            down, up = MOUSEEVENTF_MIDDLEDOWN, MOUSEEVENTF_MIDDLEUP
        else:
            down, up = MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP
        u.mouse_event(down, 0, 0, 0, 0)
        time.sleep(0.06)
        u.mouse_event(up, 0, 0, 0, 0)

    if dry:
        return {"ok": True, "dry_run": True, "action": action, **{k: data.get(k) for k in
                ("x", "y", "to_x", "to_y", "button", "amount") if k in data}}

    if action == "move":
        u.SetCursorPos(clamp_x(num("x")), clamp_y(num("y")))
    elif action == "click":
        u.SetCursorPos(clamp_x(num("x")), clamp_y(num("y")))
        time.sleep(0.05)
        click(str(data.get("button") or "left").lower())
    elif action == "double_click":
        u.SetCursorPos(clamp_x(num("x")), clamp_y(num("y")))
        click(str(data.get("button") or "left").lower())
        time.sleep(0.09)
        click(str(data.get("button") or "left").lower())
    elif action == "drag":
        sx, sy = clamp_x(num("from_x", num("x"))), clamp_y(num("from_y", num("y")))
        tx = clamp_x(num("to_x", sx + num("dx")))
        ty = clamp_y(num("to_y", sy + num("dy")))
        u.SetCursorPos(sx, sy)
        time.sleep(0.08)
        u.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
        steps = 12
        for i in range(1, steps + 1):
            u.SetCursorPos(int(sx + (tx - sx) * i / steps), int(sy + (ty - sy) * i / steps))
            time.sleep(0.015)
        u.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
        return {"ok": True, "action": action, "from": [sx, sy], "to": [tx, ty]}
    elif action == "scroll":
        if "x" in data or "y" in data:
            u.SetCursorPos(clamp_x(num("x", screen_metrics().get("mouse_x", 0))),
                           clamp_y(num("y", screen_metrics().get("mouse_y", 0))))
        u.mouse_event(MOUSEEVENTF_WHEEL, 0, 0, num("amount", 0) * 120, 0)
    elif action == "position":
        return screen_metrics()
    else:
        raise ValueError(f"Unknown mouse action: {action}")
    pos = screen_metrics()
    return {"ok": True, "action": action, "mouse_x": pos.get("mouse_x"), "mouse_y": pos.get("mouse_y")}


def _vk_for_key(key: str) -> int:
    u = _win32_or_error()
    k = str(key or "").strip().lower()
    if k in VK_NAMES:
        return VK_NAMES[k]
    if len(k) == 1:
        vk = int(u.VkKeyScanW(ord(k))) & 0xFF
        if vk != 0xFF:
            return vk
    raise ValueError(f"Unknown key: {key}")


def _send_inputs(events: list) -> int:
    u = _win32_or_error()
    if not events:
        return 0
    arr = (INPUT * len(events))()
    for i, (vk, scan, flags) in enumerate(events):
        item = arr[i]
        item.type = INPUT_KEYBOARD
        item.union.ki.wVk = vk
        item.union.ki.wScan = scan
        item.union.ki.dwFlags = flags
    return int(u.SendInput(len(arr), arr, ctypes.sizeof(INPUT)))


def keyboard_control(action: str, data: dict) -> dict:
    _win32_or_error()
    action = str(action or "type").lower()
    if data.get("dry_run"):
        return {"ok": True, "dry_run": True, "action": action,
                **{k: data.get(k) for k in ("text", "keys") if k in data}}

    if action == "type":
        text = str(data.get("text") or "")
        for start in range(0, len(text), 180):
            events = []
            for ch in text[start:start + 180]:
                if ch == "\n":
                    events.append((VK_NAMES["enter"], 0, 0))
                    events.append((VK_NAMES["enter"], 0, KEYEVENTF_KEYUP))
                elif ch == "\t":
                    events.append((VK_NAMES["tab"], 0, 0))
                    events.append((VK_NAMES["tab"], 0, KEYEVENTF_KEYUP))
                else:
                    code = ord(ch)
                    events.append((0, code, KEYEVENTF_UNICODE))
                    events.append((0, code, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP))
            _send_inputs(events)
            time.sleep(0.03)
        return {"ok": True, "action": action, "characters": len(text)}

    raw = data.get("keys")
    if isinstance(raw, str):
        keys = [k.strip() for k in re.split(r"\s*\+\s*", raw) if k.strip()]
    elif isinstance(raw, list):
        keys = [str(k).strip() for k in raw if str(k).strip()]
    else:
        keys = []
    if not keys:
        keys = [str(data.get("key") or "")]
    if not keys[0]:
        raise ValueError("keys (or key) is required for press/hotkey")

    vks = [_vk_for_key(k) for k in keys]
    events = [(vk, 0, 0) for vk in vks]
    events += [(vk, 0, KEYEVENTF_KEYUP) for vk in reversed(vks)]
    sent = _send_inputs(events)
    return {"ok": True, "action": action, "keys": keys, "events_sent": sent}


def list_windows(limit: int = 60) -> list:
    u = _win32_or_error()
    found = []

    def collect(hwnd, _):
        if not u.IsWindowVisible(hwnd):
            return True
        length = int(u.GetWindowTextLengthW(hwnd))
        if length <= 0:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        u.GetWindowTextW(hwnd, buf, length + 1)
        title = buf.value.strip()
        if title:
            found.append({"hwnd": int(hwnd), "title": title[:200]})
        return len(found) < limit

    proto = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    u.EnumWindows(proto(collect), 0)
    return found


def focus_window(title: str) -> dict:
    u = _win32_or_error()
    needle = str(title or "").strip().lower()
    if not needle:
        raise ValueError("title is required")
    for win in list_windows(200):
        if needle in win["title"].lower():
            hwnd = win["hwnd"]
            u.ShowWindow(hwnd, 9)  # SW_RESTORE
            u.SetForegroundWindow(hwnd)
            time.sleep(0.2)
            return {"ok": True, "title": win["title"], "hwnd": hwnd}
    return {"ok": False, "error": f"No visible window matching: {title}"}


def launch_program(name_or_path: str) -> dict:
    _win32_or_error()
    raw = os.path.expandvars(os.path.expanduser(str(name_or_path or "").strip().strip('"')))
    if not raw:
        raise ValueError("name or path is required")
    if os.path.exists(raw):
        os.startfile(raw)  # type: ignore[attr-defined]
        return {"ok": True, "launched": raw, "mode": "path"}
    try:
        proc = subprocess.Popen([raw], env=child_env(), close_fds=True)
        return {"ok": True, "launched": raw, "mode": "command", "pid": proc.pid}
    except Exception:
        try:
            subprocess.Popen(["cmd.exe", "/d", "/c", "start", "", raw],
                             env=child_env(), close_fds=True,
                             creationflags=CREATE_NO_WINDOW)
            return {"ok": True, "launched": raw, "mode": "shell"}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}


def windows_control(action: str, data: dict) -> dict:
    _win32_or_error()
    action = str(action or "list").lower()
    if action == "list":
        wins = list_windows()
        return {"ok": True, "count": len(wins), "windows": wins}
    if action == "focus":
        return focus_window(str(data.get("title") or ""))
    if action == "launch":
        return launch_program(str(data.get("name") or data.get("path") or ""))
    raise ValueError(f"Unknown window action: {action}")


WINDOWS_OCR_PS = r'''
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Storage.StorageFile,Windows.Storage,ContentType=WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder,Windows.Graphics.Imaging,ContentType=WindowsRuntime]
$null = [Windows.Media.Ocr.OcrEngine,Windows.Media.Ocr,ContentType=WindowsRuntime]
$asTaskGeneric = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
} | Select-Object -First 1
function Await($op, $type) {
    $method = $asTaskGeneric.MakeGenericMethod($type)
    $task = $method.Invoke($null, @($op))
    $task.Wait(-1) | Out-Null
    $task.Result
}
$path = $env:MARDRUS_OCR_PATH
$file = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync($path)) ([Windows.Storage.StorageFile])
$stream = Await ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
$decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
$bitmap = Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
if ($null -eq $engine) { throw 'No Windows OCR language pack is installed.' }
$result = Await ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
[Console]::Write($result.Text)
'''


def screen_ocr(raw_path=None, max_width: int = 1600) -> dict:
    """Read text from a screenshot with the built-in Windows OCR engine."""
    if os.name != "nt":
        return {"ok": False, "error": "Windows OCR is available on Windows only."}
    path = str(raw_path or "")
    if not path or not os.path.isfile(path):
        shot = capture_screen(max_width, save=True)
        path = shot["path"]
    env = child_env()
    env["MARDRUS_OCR_PATH"] = path
    try:
        proc = subprocess.run(
            ["powershell.exe", "-STA", "-NoLogo", "-NoProfile", "-NonInteractive",
             "-Command", WINDOWS_OCR_PS],
            capture_output=True, timeout=90, env=env,
            creationflags=CREATE_NO_WINDOW,
        )
    except Exception as exc:
        return {"ok": False, "error": str(exc), "path": path}
    text = decode_bytes(proc.stdout or b"").strip()
    if proc.returncode != 0 and not text:
        return {"ok": False, "error": decode_bytes(proc.stderr or b"").strip()[:500], "path": path}
    return {"ok": True, "text": text, "path": path,
            "note": "Text extracted with Windows OCR (no vision model was used)."}


def verify_python(code: str) -> dict:
    source = str(code or "")
    if not source.strip():
        return {"ok": False, "error": "No code to check."}
    try:
        compile(source, "<agent-check>", "exec")
        return {"ok": True, "message": "Python syntax is valid."}
    except SyntaxError as exc:
        return {"ok": False, "error": f"SyntaxError on line {exc.lineno}: {exc.msg}",
                "line": exc.lineno, "offset": exc.offset}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


# --------------------------------------------------------------------
# HTTP handler
# --------------------------------------------------------------------
STATIC_MIME = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".ico": "image/x-icon",
    ".woff2": "font/woff2",
    ".woff": "font/woff",
    ".txt": "text/plain; charset=utf-8",
    ".md": "text/markdown; charset=utf-8",
}


def register_harness_tools():
    """Bind the ported Harness tool specs to this engine's real implementations."""
    HARNESS.register("system_info", lambda a: system_info())
    HARNESS.register("fs_list", lambda a: fs_list(str(a.get("path") or "")))
    HARNESS.register("fs_read", lambda a: fs_read(
        str(a.get("path") or ""), int(a.get("max_bytes") or 400000)))
    HARNESS.register("fs_write", lambda a: fs_write(
        str(a.get("path") or ""), str(a.get("content") or ""), bool(a.get("append"))))
    HARNESS.register("run_command", lambda a: run_capture(
        str(a.get("command") or ""), str(a.get("shell") or default_shell()),
        Path(os.getcwd()), int(a.get("timeout") or 120)))
    HARNESS.register("run_python", lambda a: run_program(
        python_command() + ["-c", str(a.get("code") or "")],
        Path(os.getcwd()), int(a.get("timeout") or 120)))
    HARNESS.register("web_search", lambda a: web_search(
        str(a.get("query") or ""), int(a.get("limit") or 8)))
    HARNESS.register("web_fetch", lambda a: web_fetch_url(str(a.get("url") or "")))
    HARNESS.register("browser_page", lambda a: {
        "url": str(a.get("url") or ""), "html": browser_page(str(a.get("url") or ""))
    })
    HARNESS.register("open_url", lambda a: {
        "browser": open_external_url(str(a.get("url") or ""))
    })
    HARNESS.register("screen_capture", lambda a: capture_screen(save=False))
    HARNESS.emit("ready", {"protocol": PROTOCOL_VERSION, "tools": len(HARNESS.list_tools())})


register_harness_tools()


class Handler(BaseHTTPRequestHandler):
    server_version = f"MardusCode/{APP_VERSION}"
    protocol_version = "HTTP/1.1"

    # ---------------- low level ----------------
    def log_message(self, fmt, *args):
        if os.environ.get("MARDRUS_DEBUG"):
            log(f"{self.address_string()} {fmt % args}")

    def handle(self):
        try:
            super().handle()
        except (ConnectionResetError, BrokenPipeError, TimeoutError):
            pass

    def _host_ok(self) -> bool:
        host = (self.headers.get("Host") or "").split(":")[0].lower()
        return host in ("127.0.0.1", "localhost", "::1")

    def _token_ok(self, query: dict) -> bool:
        supplied = self.headers.get("X-Mardrus-Token") or (query.get("token") or [""])[0]
        return supplied == TOKEN

    def send_json(self, obj, status: int = 200):
        data = json.dumps(obj, ensure_ascii=False, default=str).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        try:
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def send_text(self, text: str, status: int = 200, mime="text/plain; charset=utf-8"):
        data = text.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def read_body(self, limit: int = 20 * 1024 * 1024) -> bytes:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        if length <= 0:
            return b""
        if length > limit:
            raise ValueError("Request body too large")
        return self.rfile.read(length)

    def read_json(self, limit: int = 20 * 1024 * 1024) -> dict:
        raw = self.read_body(limit)
        if not raw:
            return {}
        try:
            data = json.loads(raw.decode("utf-8"))
            return data if isinstance(data, dict) else {}
        except Exception:
            raise ValueError("Invalid JSON body")

    def start_stream(self):
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True

    def emit_event(self, obj):
        payload = json.dumps(obj, ensure_ascii=False, default=str) + "\n"
        self.wfile.write(payload.encode("utf-8"))
        self.wfile.flush()

    def start_event_stream(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True

    # ---------------- routing ----------------
    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        route = parsed.path
        query = urllib.parse.parse_qs(parsed.query)

        if not self._host_ok():
            self.send_text("Forbidden", 403)
            return

        if route.startswith("/api/"):
            if not self._token_ok(query):
                self.send_json({"error": "unauthorized"}, 403)
                return
            try:
                self.handle_get_api(route, query)
            except Exception as exc:
                log_error(exc)
                self.send_json({"error": str(exc)}, 500)
            return

        if route == "/files/download":
            if not self._token_ok(query):
                self.send_text("Forbidden", 403)
                return
            self.handle_download(query)
            return

        self.serve_static(route)

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        route = parsed.path
        query = urllib.parse.parse_qs(parsed.query)

        if not self._host_ok() or not self._token_ok(query):
            self.send_json({"error": "unauthorized"}, 403)
            return
        if not route.startswith("/api/"):
            self.send_json({"error": "not found"}, 404)
            return

        try:
            self.handle_post_api(route)
        except BrokenPipeError:
            pass
        except Exception as exc:
            log_error(exc)
            try:
                self.send_json({"error": str(exc)}, 500)
            except Exception:
                pass

    # ---------------- GET endpoints ----------------
    def handle_get_api(self, route: str, query: dict):
        if route == "/api/ping":
            self.send_json({"ok": True, "app": APP_NAME, "version": APP_VERSION})
        elif route == "/api/system":
            self.send_json(system_info(force=bool(query.get("force"))))
        elif route == "/api/shells":
            self.send_json({"shells": available_shells(), "default": default_shell()})
        elif route == "/api/screen/size":
            self.send_json(screen_metrics())
        elif route == "/api/term/poll":
            tid = (query.get("id") or [""])[0]
            cursor = int((query.get("cursor") or ["0"])[0] or 0)
            with TERMS_LOCK:
                sess = TERMS.get(tid)
            if not sess:
                self.send_json({"error": "unknown terminal session", "alive": False}, 404)
                return
            self.send_json(sess.poll(cursor))
        elif route == "/api/fs/list":
            self.send_json(fs_list((query.get("path") or [""])[0]))
        elif route == "/api/fs/read":
            try:
                max_bytes = int((query.get("max") or ["400000"])[0])
            except ValueError:
                max_bytes = 400000
            self.send_json(fs_read((query.get("path") or [""])[0], max_bytes))
        elif route == "/api/fs/search":
            self.send_json(fs_search(
                (query.get("path") or [""])[0],
                (query.get("q") or [""])[0],
            ))
        elif route in ("/api/web/fetch", "/api/web/search"):
            try:
                timeout = int((query.get("timeout") or ["20"])[0])
            except ValueError:
                timeout = 20
            try:
                if route == "/api/web/fetch":
                    self.send_json(web_fetch_url((query.get("url") or [""])[0], timeout))
                else:
                    try:
                        limit = int((query.get("limit") or ["8"])[0])
                    except ValueError:
                        limit = 8
                    self.send_json(web_search((query.get("q") or [""])[0], limit, timeout))
            except Exception as exc:
                log_error(exc)
                self.send_json({"ok": False, "error": str(exc)}, 502)
        elif route == "/api/browser/page":
            try:
                url = (query.get("url") or [""])[0]
                self.send_text(browser_page(url), mime="text/html; charset=utf-8")
            except Exception as exc:
                log_error(exc)
                self.send_text(
                    "<div style='font:14px sans-serif;color:#b91c1c;padding:20px'>Could not load page: " +
                    html.escape(str(exc)) + "</div>", mime="text/html; charset=utf-8")
        elif route == "/api/harness/tools":
            self.send_json({"protocol": PROTOCOL_VERSION, "tools": HARNESS.list_tools()})
        elif route == "/api/harness/events":
            self.send_json({"events": HARNESS.snapshot()})
        elif route == "/api/settings":
            self.send_json(masked_ai_settings())
        else:
            self.send_json({"error": "unknown endpoint"}, 404)

    # ---------------- POST endpoints ----------------
    def handle_post_api(self, route: str):
        if route == "/api/harness/rpc":
            msg = self.read_json()
            try:
                result = HARNESS.dispatch(msg)
                self.send_json({"jsonrpc": "2.0", "id": msg.get("id"), "result": result})
            except HarnessError as exc:
                self.send_json({
                    "jsonrpc": "2.0", "id": msg.get("id"),
                    "error": {"code": exc.code, "message": exc.message, "data": exc.data},
                })
            return

        if route == "/api/settings":
            data = self.read_json()
            current = load_settings()
            defaults, _ = parse_config_providers()
            provider = str(data.get("provider") or "").strip().lower()
            if provider:
                current["provider"] = provider
            target = provider or str(current.get("provider") or "groq")

            stored = dict(current.get("providers") or {})
            known = set(defaults.keys()) | set(stored.keys()) | {target}
            for name in known:
                patch = {}
                for src, dst in ((name + "_api_key", "api_key"),
                                 (name + "_api_base_url", "api_base_url"),
                                 (name + "_model", "model")):
                    value = str(data.get(src) or "").strip()
                    if value and "..." not in value:
                        patch[dst] = value
                if patch:
                    stored[name] = {**(stored.get(name) or {}), **patch}

            flat_key = str(data.get("api_key") or "").strip()
            if flat_key and "..." not in flat_key:
                stored[target] = {**(stored.get(target) or {}), "api_key": flat_key}
            for field in ("model", "api_base_url"):
                value = str(data.get(field) or "").strip()
                if value:
                    stored[target] = {**(stored.get(target) or {}), field: value}

            if stored:
                current["providers"] = stored
            if isinstance(data.get("allowed_hosts"), list):
                current["allowed_hosts"] = [
                    str(h).strip().lower() for h in data["allowed_hosts"] if str(h).strip()
                ]
            save_settings(current)
            self.send_json({"ok": True, "settings": masked_ai_settings()})
            return

        if route == "/api/tts":
            data = self.read_json()
            text = str(data.get("text") or "")
            lang = str(data.get("lang") or "")
            audio, meta = synthesize_speech(text, lang)
            self.send_response(200)
            self.send_header("Content-Type", "audio/mpeg")
            self.send_header("Content-Length", str(len(audio)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Mardus-Lang", str(meta.get("lang") or ""))
            self.send_header("X-Mardus-Voice", str(meta.get("voice") or ""))
            self.end_headers()
            try:
                self.wfile.write(audio)
            except (BrokenPipeError, ConnectionResetError):
                pass
            return

        if route == "/api/chat/stream":
            data = self.read_json()
            settings = ai_settings()
            providers = settings.get("providers") or {}
            requested = str(data.get("provider") or settings.get("provider") or "groq").lower()
            order = ([requested] if requested in providers else []) + \
                    [name for name in providers if name != requested]
            if not order:
                raise ValueError("No AI provider configured in app/config.js")

            allowed = settings.get("allowed_hosts") or [
                "api.groq.com", "api.openai.com", "api.deepseek.com",
                "api.together.xyz", "openrouter.ai",
                "generativelanguage.googleapis.com",
                "127.0.0.1", "localhost",
            ]
            messages = data.get("messages") or []
            temperature = data.get("temperature", 0.7)
            upstream = None
            last_error = None

            for name in order:
                cfg = providers.get(name) or {}
                base_url = str(cfg.get("api_base_url") or "").rstrip("/")
                api_key = str(cfg.get("api_key") or "")
                model = (str(data.get("model") or "") if name == requested else "") \
                    or str(cfg.get("model") or "")
                if not base_url or not api_key or not model:
                    last_error = ValueError(f"{name}: missing key, base URL or model")
                    continue
                parsed = urllib.parse.urlparse(base_url)
                local_ok = parsed.hostname in ("127.0.0.1", "localhost")
                if parsed.hostname not in allowed:
                    last_error = ValueError(f"{name}: API host is not allowed: {parsed.hostname}")
                    continue
                if parsed.scheme != "https" and not local_ok:
                    last_error = ValueError(f"{name}: only https (or local ollama) allowed")
                    continue

                payload = json.dumps({
                    "model": model,
                    "messages": messages,
                    "stream": True,
                    "temperature": temperature,
                }).encode("utf-8")
                req = urllib.request.Request(base_url + "/chat/completions", data=payload, headers={
                    "Content-Type": "application/json",
                    "Authorization": "Bearer " + api_key,
                    "User-Agent": WEB_USER_AGENT,
                })
                try:
                    upstream = urllib.request.urlopen(req, timeout=180)
                    if name != requested:
                        log(f"[chat] fallback provider: {name} ({model})")
                    break
                except urllib.error.HTTPError as exc:
                    try:
                        detail = exc.read().decode("utf-8", "replace")[:300]
                    except Exception:
                        detail = ""
                    last_error = ValueError(f"{name}: HTTP {exc.code} {detail}")
                    log(f"[chat] {name} failed: HTTP {exc.code}")
                except Exception as exc:
                    last_error = exc
                    log(f"[chat] {name} failed: {exc}")

            if upstream is None:
                raise ValueError("All AI providers failed. " + str(last_error or "unknown error"))

            with upstream:
                self.start_event_stream()
                while True:
                    chunk = upstream.read(4096)
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    self.wfile.flush()
            return

        if route == "/api/exec/stream":
            data = self.read_json()
            command = str(data.get("command") or "").strip()
            if not command:
                self.send_json({"error": "command is required"}, 400)
                return
            cwd = resolve_path(data.get("cwd"))
            timeout = max(1, min(int(data.get("timeout") or 180), 1800))
            shell = str(data.get("shell") or default_shell())
            self.start_stream()
            try:
                self.emit_event({"type": "start", "command": command, "shell": shell,
                                 "cwd": str(cwd)})
                cmd = build_run_command(command, shell)
                stream_process(cmd, cwd, timeout, self.emit_event)
            except (BrokenPipeError, ConnectionResetError):
                pass
            except Exception as exc:
                try:
                    self.emit_event({"type": "exit", "code": -1, "error": str(exc)})
                except Exception:
                    pass
            return

        if route == "/api/python/stream":
            data = self.read_json()
            code = data.get("code") or ""
            if not str(code).strip():
                self.send_json({"error": "code is required"}, 400)
                return
            py = python_command()
            if not py:
                self.send_json({"error": "Python 3 was not found on this computer."}, 400)
                return
            cwd = resolve_path(data.get("cwd"))
            timeout = max(1, min(int(data.get("timeout") or 300), 3600))
            tmp = TMP_DIR / f"run_{int(time.time() * 1000)}_{secrets.token_hex(3)}.py"
            tmp.write_text(str(code), encoding="utf-8")
            self.start_stream()
            try:
                self.emit_event({"type": "start", "command": f"python {tmp.name}",
                                 "shell": "python", "cwd": str(cwd), "file": str(tmp)})
                stream_process(py + ["-u", str(tmp)], cwd, timeout, self.emit_event)
            except (BrokenPipeError, ConnectionResetError):
                pass
            except Exception as exc:
                try:
                    self.emit_event({"type": "exit", "code": -1, "error": str(exc)})
                except Exception:
                    pass
            finally:
                try:
                    tmp.unlink(missing_ok=True)
                except Exception:
                    pass
            return

        data = self.read_json()

        if route == "/api/screen/capture":
            try:
                max_width = int(data.get("max_width") or SCREEN_MAX_WIDTH)
            except (TypeError, ValueError):
                max_width = SCREEN_MAX_WIDTH
            self.send_json(capture_screen(max_width, save=data.get("save", True) is not False))
            return

        if route == "/api/screen/ocr":
            try:
                max_width = int(data.get("max_width") or SCREEN_MAX_WIDTH)
            except (TypeError, ValueError):
                max_width = SCREEN_MAX_WIDTH
            self.send_json(screen_ocr(data.get("path"), max_width))
            return

        if route == "/api/screen/mouse":
            self.send_json(mouse_control(str(data.get("action") or "move"), data))
            return

        if route == "/api/screen/keyboard":
            self.send_json(keyboard_control(str(data.get("action") or "type"), data))
            return

        if route == "/api/screen/windows":
            self.send_json(windows_control(str(data.get("action") or "list"), data))
            return

        if route == "/api/verify/python":
            self.send_json(verify_python(data.get("code") or ""))
            return

        if route == "/api/web/download":
            try:
                timeout = int(data.get("timeout") or 60)
            except (TypeError, ValueError):
                timeout = 60
            self.send_json(web_download(data.get("url"), data.get("path"), timeout))
            return

        if route in ("/api/fs/copy", "/api/fs/move"):
            self.send_json(fs_transfer(data.get("from"), data.get("to"),
                                       move=(route == "/api/fs/move")))
            return

        if route == "/api/exec":
            command = str(data.get("command") or "").strip()
            if not command:
                self.send_json({"error": "command is required"}, 400)
                return
            cwd = resolve_path(data.get("cwd"))
            timeout = max(1, min(int(data.get("timeout") or 120), 1800))
            shell = str(data.get("shell") or default_shell())
            self.send_json(run_capture(command, shell, cwd, timeout))
            return

        if route == "/api/python":
            code = data.get("code") or ""
            if not str(code).strip():
                self.send_json({"error": "code is required"}, 400)
                return
            py = python_command()
            if not py:
                self.send_json({"error": "Python 3 was not found on this computer."}, 400)
                return
            cwd = resolve_path(data.get("cwd"))
            timeout = max(1, min(int(data.get("timeout") or 300), 3600))
            tmp = TMP_DIR / f"run_{int(time.time() * 1000)}_{secrets.token_hex(3)}.py"
            tmp.write_text(str(code), encoding="utf-8")
            try:
                self.send_json(run_program(py + ["-u", str(tmp)], cwd, timeout))
            finally:
                try:
                    tmp.unlink(missing_ok=True)
                except Exception:
                    pass
            return

        if route == "/api/term/start":
            shell = str(data.get("shell") or default_shell())
            cwd = resolve_path(data.get("cwd"))
            with TERMS_LOCK:
                for old in [t for t in TERMS.values() if not t.alive]:
                    old.stop()
                    TERMS.pop(old.id, None)
                sess = TermSession(shell, cwd)
                TERMS[sess.id] = sess
            self.send_json({"id": sess.id, "shell": sess.shell, "cwd": str(cwd)})
            return

        if route == "/api/term/input":
            tid = str(data.get("id") or "")
            text = str(data.get("data") or "")
            with TERMS_LOCK:
                sess = TERMS.get(tid)
            if not sess:
                self.send_json({"error": "unknown terminal session"}, 404)
                return
            ok = sess.write(text)
            self.send_json({"ok": ok, "alive": sess.alive})
            return

        if route == "/api/term/stop":
            tid = str(data.get("id") or "")
            with TERMS_LOCK:
                sess = TERMS.pop(tid, None)
            if sess:
                sess.stop()
            self.send_json({"ok": True})
            return

        if route == "/api/fs/write":
            result = fs_write(data.get("path"), data.get("content", ""),
                              bool(data.get("append")))
            self.send_json({"ok": True, **result})
            return

        if route == "/api/fs/mkdir":
            self.send_json({"ok": True, **fs_mkdir(data.get("path"))})
            return

        if route == "/api/fs/pick-folder":
            self.send_json(pick_folder(data.get("initial") or "%USERPROFILE%\\Documents"))
            return

        if route == "/api/fs/rename":
            src = resolve_path(data.get("path"))
            new_name = str(data.get("name") or "").strip()
            if not new_name or any(c in new_name for c in '\\/:*?"<>|'):
                self.send_json({"error": "invalid file name"}, 400)
                return
            dst = src.with_name(new_name)
            src.rename(dst)
            self.send_json({"ok": True, "path": str(dst)})
            return

        if route == "/api/fs/delete":
            result = fs_delete(data.get("path"), bool(data.get("permanent")))
            self.send_json({"ok": True, **result})
            return

        if route == "/api/fs/upload":
            raw_path = data.get("path") or str(Path.home())
            folder = resolve_path(raw_path)
            folder.mkdir(parents=True, exist_ok=True)
            name = os.path.basename(str(data.get("name") or "upload.bin"))
            payload = base64.b64decode(str(data.get("data") or ""))
            target = folder / name
            target.write_bytes(payload)
            self.send_json({"ok": True, "path": str(target), "size": len(payload)})
            return

        if route == "/api/fs/open":
            path = resolve_path(data.get("path"))
            if not path.exists():
                raise FileNotFoundError(f"Path not found: {path}")
            if os.name == "nt":
                os.startfile(str(path))  # type: ignore[attr-defined]
            elif sys.platform == "darwin":
                subprocess.Popen(["open", str(path)])
            else:
                subprocess.Popen(["xdg-open", str(path)])
            self.send_json({"ok": True, "path": str(path)})
            return

        if route == "/api/fs/reveal":
            path = resolve_path(data.get("path"))
            if os.name == "nt":
                if path.is_file():
                    subprocess.Popen(["explorer", "/select,", str(path)])
                else:
                    subprocess.Popen(["explorer", str(path)])
            elif sys.platform == "darwin":
                subprocess.Popen(["open", "-R", str(path)])
            else:
                subprocess.Popen(["xdg-open", str(path.parent)])
            self.send_json({"ok": True, "path": str(path)})
            return

        if route == "/api/open-url":
            url = str(data.get("url") or "")
            if not re.match(r"^https?://", url, re.I):
                self.send_json({"error": "invalid url"}, 400)
                return
            browser = open_external_url(url)
            self.send_json({"ok": True, "browser": browser})
            return

        if route == "/api/send-otp":
            recipient = str(data.get("email") or "").strip()
            otp = str(data.get("otp") or "").strip()
            if not recipient or "@" not in recipient:
                self.send_json({"success": False, "error": "invalid email"}, 400)
                return
            try:
                self.send_json(send_otp_email(recipient, otp))
            except Exception as exc:
                log_error(exc)
                self.send_json({"success": False, "error": str(exc)}, 500)
            return

        if route == "/api/quit":
            self.send_json({"ok": True, "message": "Shutting down"})
            threading.Timer(0.4, lambda: os._exit(0)).start()
            return

        self.send_json({"error": "unknown endpoint"}, 404)

    # ---------------- static files ----------------
    def serve_static(self, route: str):
        rel = urllib.parse.unquote(route).lstrip("/") or "index.html"
        if rel.endswith("/"):
            rel += "index.html"
        target = (BASE_DIR / rel).resolve()
        try:
            if BASE_DIR.resolve() not in target.parents and target != BASE_DIR.resolve():
                raise FileNotFoundError
            if target.is_dir():
                target = target / "index.html"
            if not target.is_file():
                raise FileNotFoundError
        except Exception:
            self.send_text("Not found", 404)
            return

        try:
            data = target.read_bytes()
        except OSError:
            self.send_text("Not found", 404)
            return

        mime = STATIC_MIME.get(target.suffix.lower()) or mimetypes.guess_type(str(target))[0] or "application/octet-stream"

        if target.name == "index.html":
            text = data.decode("utf-8", "replace")
            text = text.replace("__MARDRUS_TOKEN__", TOKEN)
            text = text.replace("__MARDRUS_VERSION__", APP_VERSION)
            data = text.encode("utf-8")

        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def handle_download(self, query: dict):
        try:
            path = resolve_path((query.get("path") or [""])[0])
            if not path.is_file():
                raise FileNotFoundError
            size = path.stat().st_size
            name = urllib.parse.quote(path.name)
            self.send_response(200)
            self.send_header("Content-Type", mimetypes.guess_type(str(path))[0] or "application/octet-stream")
            self.send_header("Content-Length", str(size))
            self.send_header("Content-Disposition", f"attachment; filename*=UTF-8''{name}")
            self.end_headers()
            with open(path, "rb") as fh:
                shutil.copyfileobj(fh, self.wfile)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception:
            self.send_text("File not found", 404)


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def handle_error(self, request, client_address):
        exc = sys.exc_info()[1]
        if isinstance(exc, (ConnectionResetError, BrokenPipeError, TimeoutError)):
            return
        super().handle_error(request, client_address)


# --------------------------------------------------------------------
# Desktop launcher
# --------------------------------------------------------------------
def bundled_chromium():
    """Chromium shipped in the folder next to MardusCode.exe."""
    roots = []
    if getattr(sys, "frozen", False):
        roots.append(Path(sys.executable).resolve().parent)
    roots.append(app_root())
    for root in roots:
        for rel in ("chromium/chrome.exe", "chrome-win/chrome.exe", "browser/chrome.exe"):
            cand = root / rel
            if cand.is_file():
                return str(cand)
    override = os.environ.get("MARDUS_CODE_CHROME")
    if override and Path(override).is_file():
        return override
    return None


def open_external_url(url: str) -> str:
    """Open a URL in the bundled Chromium (fallback: system browser)."""
    browser = find_browser()
    if browser:
        profile = DATA_DIR / "web-profile"
        profile.mkdir(parents=True, exist_ok=True)
        args = [
            browser, "--new-window", url,
            f"--user-data-dir={profile}",
            "--no-first-run", "--no-default-browser-check",
            "--disable-features=Translate,MediaRouter",
        ]
        try:
            subprocess.Popen(args, creationflags=CREATE_NO_WINDOW)
        except Exception as exc:
            log_error(exc)
            webbrowser.open(url)
    else:
        webbrowser.open(url)
    return browser or "system"


def find_browser():
    bundled = bundled_chromium()
    if bundled:
        return bundled
    candidates = []
    for env in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
        base = os.environ.get(env)
        if not base:
            continue
        candidates += [
            Path(base) / "Microsoft/Edge/Application/msedge.exe",
            Path(base) / "Google/Chrome/Application/chrome.exe",
        ]
    for cand in candidates:
        if cand.is_file():
            return str(cand)
    return None


def open_app_window(url: str):
    browser = find_browser()
    if not browser:
        webbrowser.open(url)
        return None
    profile = DATA_DIR / "browser-profile"
    profile.mkdir(parents=True, exist_ok=True)
    args = [
        browser,
        f"--app={url}",
        f"--user-data-dir={profile}",
        "--window-size=1440,940",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-features=Translate,MediaRouter",
        "--disable-background-mode",
        "--no-service-autorun",
        "--disable-sync",
    ]
    try:
        return subprocess.Popen(args, creationflags=CREATE_NO_WINDOW)
    except Exception as exc:
        log_error(exc)
        webbrowser.open(url)
        return None


def wait_forever():
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        pass


def shutdown():
    try:
        with TERMS_LOCK:
            for sess in list(TERMS.values()):
                sess.stop()
    except Exception:
        pass
    try:
        if HTTPD:
            HTTPD.shutdown()
    except Exception:
        pass


def existing_instance():
    """Return (port, token) of an already running Mardus Code instance."""
    try:
        info = json.loads((DATA_DIR / "instance.json").read_text(encoding="utf-8"))
        port = int(info.get("port"))
        token = str(info.get("token"))
        req = urllib.request.Request(f"http://127.0.0.1:{port}/api/ping")
        req.add_header("X-Mardrus-Token", token)
        with urllib.request.urlopen(req, timeout=2) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            if data.get("app") == APP_NAME:
                return port, token
    except Exception:
        return None
    return None


def write_instance(port: int):
    try:
        (DATA_DIR / "instance.json").write_text(
            json.dumps({"port": port, "token": TOKEN, "pid": os.getpid()}),
            encoding="utf-8",
        )
    except OSError:
        pass


def main():
    global HTTPD, SERVER_PORT
    parser = argparse.ArgumentParser(description=f"{APP_NAME} desktop")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--server-only", action="store_true", help="Do not open a window")
    parser.add_argument("--no-browser", action="store_true", help="Start the server without opening anything")
    args = parser.parse_args()

    if not args.server_only and not args.no_browser:
        running = existing_instance()
        if running:
            port, _token = running
            log(f"Reusing running instance on port {port}")
            proc = open_app_window(f"http://127.0.0.1:{port}/")
            if proc is not None:
                try:
                    proc.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    pass
            return

    port = args.port
    last_error = None
    for candidate in range(port, port + 25):
        try:
            HTTPD = Server(("127.0.0.1", candidate), Handler)
            break
        except OSError as exc:
            last_error = exc
    if HTTPD is None:
        raise last_error or RuntimeError("Could not start the local server")
    SERVER_PORT = HTTPD.server_address[1]
    url = f"http://127.0.0.1:{SERVER_PORT}/"
    write_instance(SERVER_PORT)

    threading.Thread(target=HTTPD.serve_forever, daemon=True).start()
    log(f"{APP_NAME} v{APP_VERSION} running on {url}")

    if args.server_only or args.no_browser:
        print(f"{APP_NAME} server: {url}")
        print(f"Token: {TOKEN}")
        wait_forever()
        shutdown()
        return

    proc = open_app_window(url)
    if proc is None:
        wait_forever()
        shutdown()
        return

    try:
        # If the browser hands the window to an existing process it exits
        # immediately; keep the server alive until /api/quit is called.
        proc.wait(timeout=8)
        log("Browser launcher exited; keeping local server alive.")
        wait_forever()
    except subprocess.TimeoutExpired:
        proc.wait()
        log("App window closed; shutting down.")
    finally:
        shutdown()


if __name__ == "__main__":
    main()
