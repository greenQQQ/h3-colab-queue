# -*- coding: utf-8 -*-
"""Colab plumbing: colab-cli calls, login check, compute units, live runtimes, short remote execs,
and opening a GPU runtime when Colab is short of GPUs.

Parts of this file (colab(), token_ok(), usage(), sessions(), remote_exec()) are adapted from
scripts/h3run.py of dseditor/h3-colab-skill, MIT License, Copyright (c) 2026 dseditor (DSLab). See NOTICE.md.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
PREFIX = "h3skill-"  # same prefix as h3-colab-skill: either tool sees and can stop the other's runtimes
ENV = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
CONF = Path(os.environ.get("H3Q_HOME") or Path.home() / ".config" / "h3-colab-queue")  # H3Q_HOME: tests


def colab_cmd():
    """The colab-cli command. H3Q_COLAB=<script.py> runs a stand-in (used by selftest.py)."""
    fake = os.environ.get("H3Q_COLAB")
    if fake:
        return [sys.executable, fake]
    for c in (shutil.which("colab"), Path.home() / ".local" / "bin" / "colab.exe", Path.home() / ".local" / "bin" / "colab"):
        if c and Path(c).exists():
            return [str(c)]
    sys.exit("找不到 colab 指令：先執行 python h3q.py setup")


def colab(*args, timeout=600, check=True):
    """check=False: a call that hangs (colab-cli's websocket sometimes stalls) returns "" instead of raising."""
    try:
        p = subprocess.run([*colab_cmd(), *map(str, args)], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", env=ENV, timeout=timeout, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        if check:
            raise RuntimeError(f"colab {' '.join(map(str, args))} 超過 {timeout} 秒沒有回應")
        return ""
    out = (p.stdout or "") + (p.stderr or "")
    if check and p.returncode != 0:
        raise RuntimeError(f"colab {' '.join(map(str, args))} 失敗（{p.returncode}）：\n{out[-2000:]}")
    return out


def token_ok():
    if os.environ.get("H3Q_COLAB"):
        return True
    return (Path.home() / ".config" / "colab-cli" / "token.json").is_file()


def usage():
    """(compute units left, active assignments on the account, raw text)."""
    out = colab("usage", timeout=120, check=False)
    m = re.search(r"([\d.]+)\s*(?:compute units|運算單元|units)", out, re.I)
    a = re.search(r"Active assignments:\s*(\d+)", out)
    return (float(m.group(1)) if m else None), (int(a.group(1)) if a else None), out.strip()


def sessions():
    out = colab("sessions", timeout=120, check=False)
    return re.findall(rf"({PREFIX}[\w-]+)", out), out.strip()


def remote_exec(session, code, timeout=120, tries=3):
    """A short `colab exec`; a stalled one is retried (the code must be idempotent)."""
    with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False, encoding="utf-8") as f:
        f.write(code.rstrip("\n") + "\nprint('H3QEXEC_OK')\n")
    try:
        for k in range(tries):
            out = colab("exec", "-s", session, "-f", f.name, "--timeout", timeout, timeout=timeout + 30, check=False)
            if "H3QEXEC_OK" in out:
                return out.replace("H3QEXEC_OK", "").strip()
        raise RuntimeError("colab exec 連續沒有回應")
    finally:
        os.unlink(f.name)


def is_capacity_error(text):
    t = str(text).lower()
    return any(s in t for s in ("service unavailable", "503", "timed out", "timeout", "沒有回應", "no capacity", "unavailable"))


def open_runtime(session, gpu, settle=20):
    """Ask Colab for a runtime. A 503/timeout sometimes still assigns one in the background (and it bills):
    after a failure, look again and adopt it if it appeared. True = the runtime is ours; False = no GPU free."""
    try:
        colab("new", "-s", session, "--gpu", gpu, timeout=900)
        return True
    except RuntimeError as e:
        err = str(e)
    time.sleep(settle)
    if session in sessions()[0]:
        print(f"🔎 開機回報失敗，但 {session} 其實已經分配到了：直接接手使用", flush=True)
        return True
    if is_capacity_error(err):
        return False
    raise RuntimeError(err)


def pid_alive(pid):
    if not pid:
        return False
    if os.name == "nt":
        # bytes: tasklist prints in the console code page, which text mode under PYTHONUTF8=1 cannot decode
        out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH", "/FO", "CSV"], capture_output=True).stdout or b""
        return f'"{pid}"'.encode() in out
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def read_json(p, default=None):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return default
