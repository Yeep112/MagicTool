"""讀 Renishaw WiRE 的 .wdf（單一光譜、mapping、線掃描 / 深度 / 溫度 / 時間序列）。

檔案是一塊一塊的：每塊開頭 16 個位元組（4 個字的名稱、編號 uint32、整塊長度 uint64）。用到的：
  WDF1 檔頭（每條幾點、幾條、雷射）、XLST 波數、DATA 強度（float32）、ORGN 每條的位置、WMAP 方格（起點、間距、點數）。
格式沒有公開說明；各欄的位置參考 py-wdf-reader（MIT，T. Tian）整理的，程式是自己寫的，
並用它附的真實檔案逐點比對過（tools/compare_formats.py）。
"""
from __future__ import annotations

import struct
from pathlib import Path

import numpy as np

MAGIC = b"WDF1"
_X, _Y, _Z, _TEMP, _TIME = 3, 4, 5, 9, 11   # ORGN 的資料種類：位置 X、Y、Z、溫度、時間
_SHIFT, _NM, _NM2 = 1, 2, 3                 # 單位：Raman shift（cm⁻¹）、奈米
MAX_BYTES = 1500 * 1024 * 1024


def _blocks(f, size):
    """→ {名稱: (資料開始的位置, 資料長度)}；同名的留第一個。檔案尾巴不完整就停在那裡。"""
    out, pos = {}, 0
    while pos + 16 <= size:
        f.seek(pos)
        name, _uid, n = struct.unpack("<4sIQ", f.read(16))
        if n < 16:
            break
        out.setdefault(name, (pos + 16, min(n, size - pos) - 16))
        pos += n
    return out


def _array(f, block, dtype, count, skip=0):
    pos, n = block
    f.seek(pos + skip)
    a = np.frombuffer(f.read(min(count * np.dtype(dtype).itemsize, max(n - skip, 0))), dtype)
    if a.size < count:
        raise ValueError(".wdf 檔不完整（資料比檔頭寫的短，可能還在複製或量測中斷）")
    return a


def _origins(f, block, n_list, capacity, count):
    """→ {資料種類: 每條光譜的值}（只留用得到的；時間換成從第一條開始的秒數）。每一項：種類、單位、16 個字的說明、capacity 個 float64。"""
    pos, n = block
    out = {}
    step = 24 + 8 * capacity
    for i in range(n_list):
        at = 4 + i * step                               # 最前面 4 個位元組不是資料
        if at + 24 + 8 * count > n:
            break
        f.seek(pos + at)
        kind = struct.unpack("<I", f.read(4))[0] & 0x7FFFFFFF
        if kind in (_X, _Y, _Z, _TEMP, _TIME):
            f.seek(pos + at + 24)
            raw = f.read(8 * count)
            if kind == _TIME:                           # 100 ns 為單位的整數
                t = np.frombuffer(raw, "<i8")
                out.setdefault(kind, (t - t[0]) / 1e7)
            else:
                out.setdefault(kind, np.frombuffer(raw, "<f8"))
    return out


def _to_shift(x, unit, laser):
    if unit == _SHIFT:
        return x
    if unit in (_NM, _NM2) and laser:
        return laser - 1e7 / x                          # 波長 → 和雷射差多少波數
    raise ValueError(".wdf 的 X 軸不是 Raman shift（可能是 PL 光譜、以電子伏特為單位）：請在 WiRE 匯出成文字檔")


def read_wdf(fp):
    import pandas as pd

    from . import Dataset
    from .raman_txt import INTENSITY, SHIFT
    fp = Path(fp)
    size = fp.stat().st_size
    notes = []
    with open(fp, "rb") as f:
        h = f.read(512)
        if h[:4] != MAGIC or len(h) < 512:
            raise ValueError("不是 Renishaw 的 .wdf 檔")
        npts, capacity, count = struct.unpack_from("<IQQ", h, 60)
        n_x, n_org = struct.unpack_from("<II", h, 88)
        laser, = struct.unpack_from("<f", h, 156)         # 雷射的波數（cm⁻¹）
        title = h[240:512].split(b"\x00")[0].decode("utf-8", "replace").strip()
        if npts < 5 or count < 1:
            raise ValueError(".wdf 裡沒有光譜")
        if npts * count * 4 > MAX_BYTES:
            raise ValueError(f".wdf 太大（{count} 條光譜）：請在 WiRE 裡切成幾份")
        bl = _blocks(f, size)
        if b"DATA" not in bl or b"XLST" not in bl:
            raise ValueError(".wdf 裡沒有光譜資料")
        pos, _n = bl[b"XLST"]
        f.seek(pos)
        unit = struct.unpack("<II", f.read(8))[1] or struct.unpack_from("<I", h, 152)[0]     # 沒寫單位：看檔頭的
        w = _to_shift(_array(f, bl[b"XLST"], "<f4", n_x or npts, 8).astype(float), unit, laser)
        if w.size != npts:
            raise ValueError(".wdf 的波數點數和光譜對不起來")
        spec = _array(f, bl[b"DATA"], "<f4", npts * count).reshape(count, npts)
        org = _origins(f, bl[b"ORGN"], n_org, capacity, count) if b"ORGN" in bl else {}
        grid = None
        if b"WMAP" in bl and bl[b"WMAP"][1] >= 44:
            f.seek(bl[b"WMAP"][0])
            v = struct.unpack("<II6f3I", f.read(44))
            grid = dict(x0=v[2], y0=v[3], dx=v[5], dy=v[6], nx=v[8], ny=v[9])
    o = np.argsort(w, kind="stable")
    w, spec = w[o], spec[:, o]
    if count < capacity:
        notes.append(f"量測沒有做完：預定 {capacity} 條光譜，檔案裡有 {count} 條")
    head = {"raw": [s for s in (title, f"雷射 {1e7 / laser:.1f} nm" if laser > 0 else "", f"{count} 條光譜") if s]}
    mp = _map(w, spec, org, grid)
    if mp is not None:
        head["map"] = mp
        ny, nx = mp["cube"].shape[:2]
        notes.append(f"Raman mapping：{nx} × {ny} 點（{count} 條光譜）；一般的分析用的是全部點的平均光譜，"
                     "分布圖請用「Raman mapping（分布圖）」")
        if count < nx * ny:
            notes.append(f"有 {nx * ny - count} 點沒有資料（不是完整的方格）")
    elif count > 1:
        head["series"] = sr = _series(w, spec, org)
        if laser > 0:
            sr["laser_nm"] = 1e7 / laser                  # 應變 / 摻雜的原點會跟著雷射移動
        notes.append(f"檔案裡有 {count} 條光譜（{sr['kind']}）；一般的分析用的是平均光譜，"
                     "一條一條看請用「線掃描 / 序列（色圖）」")
    y = spec[0] if count == 1 else spec.mean(axis=0, dtype=float)
    return Dataset(str(fp), "Raman", pd.DataFrame({SHIFT: w, INTENSITY: y.astype(float)}), head, notes)


def _series(w, spec, org):
    """不是方格的好幾條光譜 → {kind, label, x（每條的位置 / 深度 / 溫度 / 時間）, w, spec}。看哪一個量真的有在變。"""
    def moving(k):
        v = org.get(k)
        return v if v is not None and np.isfinite(v).all() and np.ptp(v) > 1e-6 else None
    x, y = moving(_X), moving(_Y)
    if x is not None or y is not None:
        dx = org[_X] - org[_X][0] if x is not None else 0.0
        dy = org[_Y] - org[_Y][0] if y is not None else 0.0
        kind, label, v = "線掃描", "距離 (µm)", np.hypot(dx, dy)
    elif moving(_Z) is not None:
        kind, label, v = "深度", "Z (µm)", org[_Z]
    elif moving(_TEMP) is not None:
        kind, label, v = "變溫", "溫度", org[_TEMP]
    elif moving(_TIME) is not None:
        kind, label, v = "時間序列", "時間 (s)", org[_TIME]
    else:
        kind, label, v = "序列", "第幾條", np.arange(1, len(spec) + 1)
    return dict(kind=kind, label=label, x=np.asarray(v, float), w=w, spec=spec)


def _map(w, spec, org, grid):
    """兩個方向都有兩點以上的方格 → 和文字檔 mapping 一樣的 {x, y, w, cube}；不是方格 → None。"""
    x, y = org.get(_X), org.get(_Y)
    if x is None or y is None or grid is None or grid["nx"] < 2 or grid["ny"] < 2 or not grid["dx"] or not grid["dy"]:
        return None
    ix = np.rint((x - grid["x0"]) / grid["dx"]).astype(int)
    iy = np.rint((y - grid["y0"]) / grid["dy"]).astype(int)
    nx, ny = grid["nx"], grid["ny"]
    if ix.min() < 0 or iy.min() < 0 or ix.max() >= nx or iy.max() >= ny or len(set(zip(ix, iy))) < len(ix):
        return None
    gx, gy = grid["x0"] + grid["dx"] * np.arange(nx), grid["y0"] + grid["dy"] * np.arange(ny)
    cube = np.full((ny, nx, w.size), np.nan, np.float32)
    cube[iy, ix] = spec
    if grid["dx"] < 0:
        gx, cube = gx[::-1], cube[:, ::-1]
    if grid["dy"] < 0:
        gy, cube = gy[::-1], cube[::-1]
    return dict(x=gx, y=gy, w=w, cube=cube, fmt="wdf")
