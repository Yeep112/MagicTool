"""讀檔：自動判斷檔案種類，讀過的檔案會快取（同一個檔案沒改過就不重讀）。

    from magic.readers import load, detect
    ds = load(path)            # Dataset：ds.kind（PPMS / SQUID / QD / Raman）、ds.df、ds.header、ds.notes
    detect(path)               # 只讀檔頭判斷種類（很快，列檔案清單用）
"""
from __future__ import annotations

import os
import threading
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any

KIND_LABELS = {"PPMS": "PPMS", "SQUID": "SQUID", "QD": "QD .dat", "Raman": "光譜", "?": "未知"}


@dataclass
class Dataset:
    path: str
    kind: str                       # PPMS / SQUID / QD / Raman
    df: Any                         # pandas DataFrame
    header: dict = field(default_factory=dict)
    notes: list = field(default_factory=list)     # 讀檔時的提醒（編碼、略過的行、文字欄位…）

    @property
    def name(self):
        return os.path.basename(self.path)

    @property
    def columns(self):
        return list(self.df.columns)

    @property
    def numeric_columns(self):
        import pandas as pd
        return [c for c in self.df.columns if pd.api.types.is_numeric_dtype(self.df[c])
                and self.df[c].notna().any()]


def detect(path, head_bytes=8192):
    """只讀檔案開頭判斷種類：'PPMS'、'SQUID'、'QD'、'Raman' 或 '?'。"""
    try:
        with open(path, "rb") as f:
            raw = f.read(head_bytes)
    except OSError:
        return "?"
    if raw[:4] == b"WDF1":                       # Renishaw WiRE 的原始檔（v0.101）
        return "Raman"
    text = raw.decode("utf-8", errors="replace")
    low = text.lower()
    if "[header]" in low or "[data]" in low:
        from .qd_dat import guess_kind
        return guess_kind(low, low)
    from .raman_txt import looks_like_spectrum, sniff_map, starts_like_map
    if looks_like_spectrum(text):
        return "Raman"
    if len(raw) >= head_bytes and starts_like_map(text):      # v0.116：mapping 的第一行就比 head_bytes 長
        try:
            with open(path, "rb") as f:
                return "Raman" if sniff_map(f.read(400_000).decode("utf-8", errors="replace")) else "?"
        except OSError:
            return "?"
    return "?"


# 讀過的檔案快取（每一頁共用：PPMS、SQUID、Raman 開同一個檔不會重讀；檔案改過就重讀）。
# 上限用記憶體算（大的 mapping 一個就幾十 MB）：一般 300 MB、舊電腦模式 100 MB；最多 64 個檔。
_CACHE: "OrderedDict[tuple, Dataset]" = OrderedDict()
_SIZES: dict = {}
_LOCK = threading.Lock()
CACHE_SIZE = 64
CACHE_BYTES = 300 * 1024 * 1024
_STATS = {"hit": 0, "miss": 0}


def set_budget(mb):
    """快取上限（MB）；舊電腦模式用小一點。"""
    global CACHE_BYTES
    CACHE_BYTES = int(max(16, mb) * 1024 * 1024)
    with _LOCK:
        _trim()


def nbytes(ds):
    """一個 Dataset 大約佔多少記憶體。"""
    n = 0
    try:
        n += int(ds.df.memory_usage(index=True, deep=False).sum())
    except Exception:
        pass
    mp = (ds.header or {}).get("map") if isinstance(ds.header, dict) else None
    if mp is not None:
        try:
            n += int(mp["cube"].nbytes)
        except Exception:
            pass
    return n + 2048


def _trim():
    total = sum(_SIZES.values())
    while _CACHE and (len(_CACHE) > CACHE_SIZE or total > CACHE_BYTES):
        k, _ = _CACHE.popitem(last=False)
        total -= _SIZES.pop(k, 0)


def cache_stats():
    """(檔案數, 佔用 bytes, 上限 bytes, 命中次數, 重讀次數)"""
    with _LOCK:
        return len(_CACHE), sum(_SIZES.values()), CACHE_BYTES, _STATS["hit"], _STATS["miss"]


def _key(path):
    st = os.stat(path)
    return (os.path.abspath(path), st.st_mtime_ns, st.st_size)


def load(path, use_cache=True) -> Dataset:
    """讀檔（自動判斷格式）。檔案正在被寫入或同步時，會稍等重試幾次。"""
    import time
    path = os.fspath(path)
    if not os.path.isfile(path):
        raise FileNotFoundError(f"找不到檔案：{path}")
    key = _key(path)
    if use_cache:
        with _LOCK:
            if key in _CACHE:
                _CACHE.move_to_end(key)
                _STATS["hit"] += 1
                return _CACHE[key]
            _STATS["miss"] += 1
    last = None
    for attempt in range(3):
        try:
            ds = _read(path)
            break
        except PermissionError as e:            # Synology / 量測程式正在寫入
            last = e
            time.sleep(0.4 * (attempt + 1))
    else:
        raise PermissionError(f"檔案正在被其他程式使用，稍後再試：{path}（{last}）")
    if use_cache:
        size = nbytes(ds)
        with _LOCK:
            if size <= CACHE_BYTES:                     # 比整個上限還大的就不留（每次重讀）
                _CACHE[key] = ds
                _SIZES[key] = size
                _trim()
    return ds


def _read(path):
    with open(path, "rb") as f:
        raw = f.read(8192)
    if raw[:4] == b"WDF1":
        from .renishaw_wdf import read_wdf
        return read_wdf(path)
    head = raw.decode("utf-8", errors="replace").lower()
    if "[header]" in head or "[data]" in head:
        from .qd_dat import read_qd_dat
        return read_qd_dat(path)
    name = os.path.basename(path)
    if not raw.strip(b"\x00 \t\r\n"):
        raise ValueError(f"{name} 是空的：量測可能剛開始，或同步還沒下載完")
    if name.lower().endswith(".dat"):                 # v0.123：以前 PPMS 的壞檔會說「找不到 Raman shift、intensity」
        try:
            from .raman_txt import read_spectrum
            return read_spectrum(path)
        except ValueError:
            raise ValueError(f"{name} 看不出是 PPMS / SQUID 的 .dat（裡面沒有 [Header] 或 [Data]）：檔案可能存壞了，或不是量測檔") from None
    from .raman_txt import read_spectrum
    return read_spectrum(path)


def clear_cache():
    with _LOCK:
        _CACHE.clear()
        _SIZES.clear()
