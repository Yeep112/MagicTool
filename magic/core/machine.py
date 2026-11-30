"""這台電腦的規格（CPU 核心數、記憶體），用來判斷要不要建議開「舊電腦模式」。不碰 Tk、不用額外套件。"""
from __future__ import annotations

import os
import subprocess
import sys


def cpu_count():
    try:
        return len(os.sched_getaffinity(0))          # Linux：實際能用的核心（雲端測試限制過的也算對）
    except (AttributeError, OSError):
        return os.cpu_count() or 1


def memory_gb():
    """實體記憶體（GB）；讀不到回傳 None。"""
    try:
        if sys.platform.startswith("win"):
            import ctypes

            class MS(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            m = MS()
            m.dwLength = ctypes.sizeof(MS)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):
                return m.ullTotalPhys / 1024 ** 3
            return None
        if sys.platform == "darwin":
            out = subprocess.run(["sysctl", "-n", "hw.memsize"], capture_output=True, text=True, timeout=3).stdout
            return int(out.strip()) / 1024 ** 3
        gb = None
        with open("/proc/meminfo", encoding="utf-8") as f:
            for line in f:
                if line.startswith("MemTotal:"):
                    gb = int(line.split()[1]) / 1024 ** 2
                    break
        lim = _cgroup_limit()                         # 雲端測試的「慢電腦」用 cgroup 限制記憶體
        if gb is not None and lim is not None:
            gb = min(gb, lim)
        return gb
    except Exception:
        return None


def _cgroup_limit():
    paths = []
    try:                                              # 這個程式自己所在的 cgroup（systemd-run 限制的那一層）
        with open("/proc/self/cgroup", encoding="utf-8") as f:
            for line in f:
                if line.startswith("0::"):
                    rel = line.strip()[3:].lstrip("/")
                    while rel:
                        paths.append(f"/sys/fs/cgroup/{rel}/memory.max")
                        rel = rel.rpartition("/")[0]
    except OSError:
        pass
    vals = []
    for p in paths + ["/sys/fs/cgroup/memory.max", "/sys/fs/cgroup/memory/memory.limit_in_bytes"]:
        try:
            with open(p, encoding="utf-8") as f:
                v = f.read().strip()
            if v and v != "max" and int(v) < 1 << 50:
                vals.append(int(v) / 1024 ** 3)
        except (OSError, ValueError):
            continue
    return min(vals) if vals else None


def info():
    return {"cpu": cpu_count(), "mem_gb": memory_gb()}


def is_old_pc(inf=None, slow_ms=None):
    """CPU 只有 2 核以下、記憶體 4 GB 以下，或量到切換機台很慢（> 400 ms）：建議開舊電腦模式。"""
    inf = inf or info()
    reasons = []
    if inf.get("cpu") and inf["cpu"] <= 2:
        reasons.append(f"CPU 只有 {inf['cpu']} 核")
    if inf.get("mem_gb") and inf["mem_gb"] <= 4.2:
        reasons.append(f"記憶體 {inf['mem_gb']:.1f} GB")
    if slow_ms and slow_ms > 400:
        reasons.append(f"切換頁面要 {slow_ms:.0f} ms")
    return reasons


def describe(inf=None):
    inf = inf or info()
    mem = f"{inf['mem_gb']:.1f} GB" if inf.get("mem_gb") else "讀不到"
    return f"CPU {inf.get('cpu', '?')} 核、記憶體 {mem}"
