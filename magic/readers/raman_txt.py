"""Raman 光譜文字檔：兩欄（Raman shift、intensity）；也讀 mapping（很多點的光譜）。

mapping 的兩種常見匯出格式：
  ‧ 寬格式（HORIBA LabSpec 等）：第一列是波數（前面空兩格），之後每一列「x y 強度1 強度2 …」
  ‧ 長格式（Renishaw WiRE 等）：每一列「X Y 波數 強度」，同一點的光譜連續排在一起
讀進來後 ds.header["map"] = {x, y, w, cube（ny × nx × nw）}；ds.df 是所有點的平均光譜（一般的分析照樣能用）。

和 yeep_lab.raman.load_spectrum（np.loadtxt）的差別：
  ‧ 有標題列、說明文字的檔案也能讀（看不懂的行會略過，並記在 notes）
  ‧ 分隔符號可以是空白、Tab、逗號或分號
  ‧ 超過兩欄時用前兩欄；x 由大到小時自動排序成由小到大
"""
from __future__ import annotations

import re
from pathlib import Path

import numpy as np

_SPLIT = re.compile(r"[,\t;]+|\s+")
SHIFT = "Raman shift (cm-1)"
INTENSITY = "Intensity"


def _numbers(line):
    parts = [p for p in _SPLIT.split(line.strip()) if p]
    out = []
    for p in parts:
        try:
            out.append(float(p))
        except ValueError:
            return None
    return out


def looks_like_spectrum(text, need=5):
    good = 0
    for line in text.splitlines()[:60]:
        nums = _numbers(line) if line.strip() else None
        if nums is not None and len(nums) >= 2:
            good += 1
            if good >= need:
                return True
    return False


def starts_like_map(text):
    """檔案開頭就是一長串數字（mapping 的第一行 = 全部的波數，常常超過 8 KB）→ 值得多讀一點再判斷。"""
    line = next((ln for ln in text.splitlines() if ln.strip()), "")
    return sum(_isnum(t) for t in _toks(line)) >= 20


def read_spectrum(fp):
    import pandas as pd
    from . import Dataset

    fp = Path(fp)
    raw = fp.read_bytes()
    notes = []
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("latin-1")
        notes.append("檔案不是 UTF-8 編碼，已用 latin-1 讀取")
    fmt = sniff_map(text[:200000])
    if fmt:
        ds = read_map(fp, fmt, text)
        ds.notes[:0] = notes
        return ds
    xs, ys, skipped, ncols = [], [], 0, set()
    header_lines = []
    for line in text.splitlines():
        if not line.strip():
            continue
        nums = _numbers(line)
        if nums is None or len(nums) < 2 or not (np.isfinite(nums[0]) and np.isfinite(nums[1])):
            skipped += 1
            if len(header_lines) < 30:
                header_lines.append(line)
            continue
        ncols.add(len(nums))
        xs.append(nums[0])
        ys.append(nums[1])
    if len(xs) < 5:
        raise ValueError(f"{fp.name} 裡找不到兩欄數字（Raman shift、intensity）")
    if len(set(xs)) < 5:
        raise ValueError(f"{fp.name} 的 Raman shift 幾乎都是同一個數字（只有 {len(set(xs))} 種）：檔案可能存壞了，請重新匯出")
    if skipped:
        notes.append(f"略過 {skipped} 行非數字的內容（標題或說明）")
    if max(ncols) > 2:
        notes.append(f"檔案有 {max(ncols)} 欄，使用前兩欄")
    x = np.asarray(xs, float)
    y = np.asarray(ys, float)
    if x[0] > x[-1]:
        order = np.argsort(x, kind="stable")
        x, y = x[order], y[order]
    df = pd.DataFrame({SHIFT: x, INTENSITY: y})
    return Dataset(str(fp), "Raman", df, {"raw": header_lines}, notes)


def xy(ds):
    return ds.df[SHIFT].to_numpy(float), ds.df[INTENSITY].to_numpy(float)


# ============================================================================================ mapping
def _toks(line):
    return [t for t in _SPLIT.split(line.strip()) if t]


def _isnum(t):
    try:
        float(t)
        return True
    except ValueError:
        return False


def sniff_map(text):
    """看檔案開頭：'wide'、'long' 或 None（一般的單一光譜）。"""
    lines = [ln for ln in text.splitlines()[:80] if ln.strip()]
    rows = [_toks(ln) for ln in lines]
    for i, t in enumerate(rows[:-1]):
        nums = [v for v in t if _isnum(v)]
        if len(nums) >= 20 and len(nums) >= len(t) - 2:
            nxt = rows[i + 1]
            if all(_isnum(v) for v in nxt) and len(nxt) == len(nums) + 2:
                return "wide"
    data = [t for t in rows if len(t) >= 4 and all(_isnum(v) for v in t[:4])]
    if len(data) >= 12 and all(len(t) == 4 for t in data[:40]):
        pairs = {(t[0], t[1]) for t in data[:40]}
        waves = {t[2] for t in data[:40]}
        if len(pairs) <= 3 and len(waves) >= 10:
            return "long"
    return None


def _sep_of(line):
    if "\t" in line:
        return "\t"
    if "," in line:
        return ","
    if ";" in line:
        return ";"
    return r"\s+"


def read_map(fp, fmt, text):
    import pandas as pd
    from . import Dataset

    lines = text.splitlines()
    notes = []
    if fmt == "wide":
        hi = next(i for i, ln in enumerate(lines) if len([v for v in _toks(ln) if _isnum(v)]) >= 20)
        w = np.array([float(v) for v in _toks(lines[hi]) if _isnum(v)])
        first = next(ln for ln in lines[hi + 1:] if ln.strip())
        df = pd.read_csv(fp, sep=_sep_of(first), header=None, skiprows=hi + 1, engine="c" if _sep_of(first) != r"\s+"
                         else "python", skip_blank_lines=True)
        df = df.dropna(axis=1, how="all")
        arr = df.to_numpy(float)
        if arr.shape[1] != w.size + 2:
            raise ValueError(f"mapping 每一列應該是 x、y 加 {w.size} 個強度，讀到 {arr.shape[1]} 欄")
        X, Y, I = arr[:, 0], arr[:, 1], arr[:, 2:]
        ux, ix = np.unique(np.round(X, 6), return_inverse=True)
        uy, iy = np.unique(np.round(Y, 6), return_inverse=True)
        cube = np.full((uy.size, ux.size, w.size), np.nan, np.float32)
        cube[iy, ix, :] = I
    else:
        hi = next(i for i, ln in enumerate(lines) if len(_toks(ln)) >= 4 and all(_isnum(v) for v in _toks(ln)[:4]))
        sep = _sep_of(lines[hi])
        df = pd.read_csv(fp, sep=sep, header=None, skiprows=hi, usecols=[0, 1, 2, 3],
                         engine="c" if sep != r"\s+" else "python")
        arr = df.to_numpy(float)
        X, Y, W, I = arr[:, 0], arr[:, 1], arr[:, 2], arr[:, 3]
        ux, ix = np.unique(np.round(X, 6), return_inverse=True)
        uy, iy = np.unique(np.round(Y, 6), return_inverse=True)
        w, iw = np.unique(np.round(W, 4), return_inverse=True)
        if w.size > 20000:
            raise ValueError("波數太多（每一點的波數不一樣？）：請在儀器軟體匯出時用同一組波數")
        cube = np.full((uy.size, ux.size, w.size), np.nan, np.float32)
        cube[iy, ix, iw] = I
    o = np.argsort(w)
    w, cube = w[o], cube[:, :, o]
    n_pts = int(np.isfinite(cube).any(axis=2).sum())
    with np.errstate(all="ignore"):
        mean = np.nanmean(cube.reshape(-1, w.size), axis=0)
    notes.append(f"Raman mapping：{ux.size} × {uy.size} 點（{n_pts} 條光譜）；一般的分析用的是全部點的平均光譜，"
                 "分布圖請用「Raman mapping（分布圖）」")
    if n_pts < ux.size * uy.size:
        notes.append(f"有 {ux.size * uy.size - n_pts} 點沒有資料（不是完整的方格）")
    df = pd.DataFrame({SHIFT: w, INTENSITY: mean})
    mp = dict(x=ux, y=uy, w=w, cube=cube, fmt=fmt)
    return Dataset(str(fp), "Raman", df, {"raw": [], "map": mp}, notes)
