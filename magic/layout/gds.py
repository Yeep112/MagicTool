"""GDSII 讀寫（資料庫單位 1 nm = 0.001 µm，和 KLayout 預設一樣）。

寫：一個 cell（TOP），每個形狀一個 BOUNDARY（封閉多邊形）或 PATH（開放折線，寬度 = meta['width']）。
讀：BOUNDARY、PATH、BOX，SREF / AREF 展開（平移、旋轉、鏡射、放大）。
"""
from __future__ import annotations

import datetime as _dt
import math
import os
import struct

import numpy as np

from . import geom
from .shapes import Shape

MAX_PTS = 8190          # 一個 BOUNDARY 最多的點數（XY 紀錄最長 65535 bytes）

# 紀錄種類
HEADER, BGNLIB, LIBNAME, UNITS, ENDLIB = 0x0002, 0x0102, 0x0206, 0x0305, 0x0400
BGNSTR, STRNAME, ENDSTR = 0x0502, 0x0606, 0x0700
BOUNDARY, PATH, SREF, AREF, TEXT, ENDEL = 0x0800, 0x0900, 0x0A00, 0x0B00, 0x0C00, 0x1100
LAYER, DATATYPE, WIDTH, XY, SNAME, COLROW = 0x0D02, 0x0E02, 0x0F03, 0x1003, 0x1206, 0x1302
TEXTTYPE, STRING, STRANS, MAG, ANGLE, PATHTYPE, BOX, BOXTYPE = 0x1602, 0x1906, 0x1A01, 0x1B05, 0x1C05, 0x2102, 0x2D00, 0x2E02


def real8(v):
    """IEEE double → GDS 的 8 bytes 實數（excess-64、16 進位指數）。"""
    if v == 0:
        return b"\x00" * 8
    sign = 0x80 if v < 0 else 0
    v = abs(v)
    e = 0
    while v >= 1:
        v /= 16.0
        e += 1
    while v < 1 / 16.0:
        v *= 16.0
        e -= 1
    mant = int(round(v * (1 << 56)))
    if mant >= (1 << 56):
        mant >>= 4
        e += 1
    return bytes([sign | (e + 64)]) + mant.to_bytes(7, "big")


def from_real8(b):
    sign = -1 if b[0] & 0x80 else 1
    e = (b[0] & 0x7F) - 64
    mant = int.from_bytes(b[1:8], "big")
    return sign * mant / float(1 << 56) * (16.0 ** e)


def _rec(kind, data=b""):
    if len(data) % 2:
        data += b"\x00"
    return struct.pack(">HH", 4 + len(data), kind) + data


def _str(s):
    b = s.encode("ascii", "replace")
    return b + (b"\x00" if len(b) % 2 else b"")


def _date():
    t = _dt.datetime.now()
    return struct.pack(">6h", t.year, t.month, t.day, t.hour, t.minute, t.second)


def write(path, shapes, cell="TOP", dbu=0.001, libname="MAGICTOOL"):
    """shapes：[Shape]（座標 µm）。dbu：資料庫單位（µm）。"""
    now = _date()
    out = [_rec(HEADER, struct.pack(">h", 600)),
           _rec(BGNLIB, now + now),
           _rec(LIBNAME, _str(libname)),
           _rec(UNITS, real8(dbu) + real8(dbu * 1e-6)),
           _rec(BGNSTR, now + now),
           _rec(STRNAME, _str(cell))]
    for s in shapes:
        pts = geom.dedupe(s.pts)
        if s.closed:
            if len(pts) < 3:
                continue
            if len(pts) > MAX_PTS:
                pts = _reduce(pts)
            q = np.round(np.vstack([pts, pts[:1]]) / dbu).astype(np.int64)
            out += [_rec(BOUNDARY), _rec(LAYER, struct.pack(">h", int(s.layer))),
                    _rec(DATATYPE, struct.pack(">h", int(s.datatype))),
                    _rec(XY, q.astype(">i4").tobytes()), _rec(ENDEL)]
        else:
            if len(pts) < 2:
                continue
            q = np.round(pts[:MAX_PTS] / dbu).astype(np.int64)
            w = int(round(float(s.meta.get("width", 0)) / dbu))
            out += [_rec(PATH), _rec(LAYER, struct.pack(">h", int(s.layer))),
                    _rec(DATATYPE, struct.pack(">h", int(s.datatype))),
                    _rec(PATHTYPE, struct.pack(">h", 0)), _rec(WIDTH, struct.pack(">i", w)),
                    _rec(XY, q.astype(">i4").tobytes()), _rec(ENDEL)]
    out += [_rec(ENDSTR), _rec(ENDLIB)]
    tmp = path + ".tmp"
    with open(tmp, "wb") as f:
        f.write(b"".join(out))
    os.replace(tmp, path)
    return path


def _reduce(pts):
    tol = 0.002
    while len(pts) > MAX_PTS and tol < 10:
        pts = geom.simplify(pts, tol)
        tol *= 2
    return pts[:MAX_PTS]


# ---------------------------------------------------------------------------
# 讀
# ---------------------------------------------------------------------------
def _records(data):
    i = 0
    n = len(data)
    while i + 4 <= n:
        ln, kind = struct.unpack_from(">HH", data, i)
        if ln < 4:
            break
        yield kind, data[i + 4:i + ln]
        i += ln


def _parse(path):
    """→ (cells {名稱: {"name", "els"}}, 資料庫單位換成 µm 的倍數)。"""
    with open(path, "rb") as f:
        data = f.read()
    cells = {}
    cur = None
    el = None
    uu, dbu_m = 0.001, 1e-9
    for kind, d in _records(data):
        if kind == UNITS:
            uu, dbu_m = from_real8(d[:8]), from_real8(d[8:16])
        elif kind == BGNSTR:
            cur = {"name": "", "els": []}
        elif kind == STRNAME and cur is not None:
            cur["name"] = d.rstrip(b"\x00").decode("ascii", "replace")
            cells[cur["name"]] = cur
        elif kind == ENDSTR:
            cur = None
        elif kind in (BOUNDARY, PATH, SREF, AREF, BOX, TEXT):
            el = {"kind": kind, "layer": 0, "dt": 0, "xy": None, "w": 0, "sname": "", "strans": 0,
                  "mag": 1.0, "angle": 0.0, "colrow": (1, 1)}
        elif el is not None:
            if kind == LAYER:
                el["layer"] = struct.unpack(">h", d[:2])[0]
            elif kind in (DATATYPE, BOXTYPE, TEXTTYPE):
                el["dt"] = struct.unpack(">h", d[:2])[0]
            elif kind == XY:
                el["xy"] = np.frombuffer(d, ">i4").astype(float).reshape(-1, 2)
            elif kind == WIDTH:
                el["w"] = abs(struct.unpack(">i", d[:4])[0])
            elif kind == SNAME:
                el["sname"] = d.rstrip(b"\x00").decode("ascii", "replace")
            elif kind == STRANS:
                el["strans"] = struct.unpack(">H", d[:2])[0]
            elif kind == MAG:
                el["mag"] = from_real8(d[:8])
            elif kind == ANGLE:
                el["angle"] = from_real8(d[:8])
            elif kind == COLROW:
                el["colrow"] = struct.unpack(">hh", d[:4])
            elif kind == STRING:
                el["string"] = d.rstrip(b"\x00").decode("utf-8", "replace")
            elif kind == ENDEL:
                if cur is not None:
                    cur["els"].append(el)
                el = None
    return cells, dbu_m * 1e6           # 資料庫單位 → µm


def _top(cells):
    refd = {e["sname"] for c in cells.values() for e in c["els"] if e["kind"] in (SREF, AREF)}
    tops = [c for n, c in cells.items() if n not in refd] or list(cells.values())
    return max(tops, key=lambda c: len(c["els"])) if tops else None


def read(path):
    """→ (shapes, layers, info)。多個 cell 時取最上層（沒有被別人引用的、最大的那個）。"""
    cells, scale = _parse(path)
    refd = {e["sname"] for c in cells.values() for e in c["els"] if e["kind"] in (SREF, AREF)}
    tops = [c for n, c in cells.items() if n not in refd] or list(cells.values())
    if not tops:
        return [], [], {"cell": "", "dbu": scale}
    top = max(tops, key=lambda c: len(c["els"]))
    shapes = []
    _flat(cells, top, np.eye(3), shapes, scale, 0)
    layers = sorted({(s.layer, s.datatype, "") for s in shapes})
    return shapes, layers, {"cell": top["name"], "dbu": scale}


def _xf(el, origin):
    m = np.eye(3)
    if el["strans"] & 0x8000:            # 對 x 軸鏡射（先鏡射、再放大、再旋轉）
        m = np.diag([1.0, -1.0, 1.0]) @ m
    m = np.diag([el["mag"], el["mag"], 1.0]) @ m
    a = math.radians(el["angle"])
    r = np.array([[math.cos(a), -math.sin(a), 0], [math.sin(a), math.cos(a), 0], [0, 0, 1]])
    m = r @ m
    t = np.eye(3)
    t[0, 2], t[1, 2] = origin
    return t @ m


def _apply(M, a):
    q = np.c_[a, np.ones(len(a))] @ M.T
    return q[:, :2]


def _flat(cells, cell, M, out, scale, depth):
    if depth > 20:
        return
    for el in cell["els"]:
        k = el["kind"]
        xy = el["xy"]
        if xy is None:
            continue
        if k in (BOUNDARY, BOX):
            a = _apply(M, xy) * scale
            out.append(Shape(el["layer"], el["dt"], geom.dedupe(a), ""))
        elif k == PATH:
            a = _apply(M, xy) * scale
            w = el["w"] * scale * abs(np.linalg.det(M[:2, :2])) ** 0.5
            if w > 0 and len(a) >= 2:
                out.append(Shape(el["layer"], el["dt"], geom.offset_polyline(a, [w] * len(a)), ""))
            elif len(a) >= 2:
                out.append(Shape(el["layer"], el["dt"], a, "", closed=False))
        elif k == SREF:
            sub = cells.get(el["sname"])
            if sub:
                _flat(cells, sub, M @ _xf(el, xy[0]), out, scale, depth + 1)
        elif k == AREF:
            sub = cells.get(el["sname"])
            if sub and len(xy) >= 3:
                nc, nr = el["colrow"]
                o, pc, pr = xy[0], xy[1], xy[2]
                dc, dr = (pc - o) / max(nc, 1), (pr - o) / max(nr, 1)
                base = _xf(el, (0.0, 0.0))
                for r in range(nr):
                    for c in range(nc):
                        p = o + c * dc + r * dr
                        t = np.eye(3)
                        t[0, 2], t[1, 2] = p
                        _flat(cells, sub, M @ t @ base, out, scale, depth + 1)


# ---------------------------------------------------------------------------- v0.43：保留區塊（階層）
def _ref_of(el, scale):
    """SREF / AREF → {cell, x, y, angle, mirror, mag, cols, rows, dx, dy}（µm）。"""
    xy = el["xy"] * scale
    r = {"cell": el["sname"], "x": float(xy[0][0]), "y": float(xy[0][1]), "angle": float(el["angle"]),
         "mirror": bool(el["strans"] & 0x8000), "mag": float(el["mag"]), "cols": 1, "rows": 1, "dx": 0.0, "dy": 0.0}
    if el["kind"] == AREF and len(xy) >= 3:
        nc, nr = el["colrow"]
        r["cols"], r["rows"] = max(1, int(nc)), max(1, int(nr))
        r["dx"] = float(math.hypot(*(xy[1] - xy[0])) / r["cols"])
        r["dy"] = float(math.hypot(*(xy[2] - xy[0])) / r["rows"])
    return r


def read_cells(path):
    """讀 GDS、保留區塊：→ {"cells": {名稱: {"shapes": [Shape（區塊自己的座標）], "refs": [引用], "texts": [...]}},
    "top": 最上層的名稱, "dbu": µm}。路徑變成多邊形；文字標籤留著（layer, texttype, 字, x, y）。"""
    cells, scale = _parse(path)
    out = {}
    for name, c in cells.items():
        shapes, refs, texts = [], [], []
        for el in c["els"]:
            k, xy = el["kind"], el["xy"]
            if xy is None:
                continue
            if k in (BOUNDARY, BOX):
                shapes.append(Shape(el["layer"], el["dt"], geom.dedupe(xy * scale), ""))
            elif k == PATH and el["w"] > 0 and len(xy) >= 2:
                a = xy * scale
                shapes.append(Shape(el["layer"], el["dt"], geom.offset_polyline(a, [el["w"] * scale] * len(a)), ""))
            elif k in (SREF, AREF):
                refs.append(_ref_of(el, scale))
            elif k == TEXT and el.get("string"):
                texts.append((el["layer"], el["dt"], el["string"], float(xy[0][0] * scale), float(xy[0][1] * scale)))
        out[name] = {"shapes": shapes, "refs": refs, "texts": texts}
    top = _top(cells)
    return {"cells": out, "top": top["name"] if top else "", "dbu": scale}


def _struct(name, shapes, refs, texts, dbu, now):
    out = [_rec(BGNSTR, now + now), _rec(STRNAME, _str(name))]
    for s in shapes:
        pts = geom.dedupe(s.pts)
        if s.closed:
            if len(pts) < 3:
                continue
            if len(pts) > MAX_PTS:
                pts = _reduce(pts)
            q = np.round(np.vstack([pts, pts[:1]]) / dbu).astype(np.int64)
            out += [_rec(BOUNDARY), _rec(LAYER, struct.pack(">h", int(s.layer))),
                    _rec(DATATYPE, struct.pack(">h", int(s.datatype))), _rec(XY, q.astype(">i4").tobytes()), _rec(ENDEL)]
        elif len(pts) >= 2:
            q = np.round(pts[:MAX_PTS] / dbu).astype(np.int64)
            w = int(round(float(s.meta.get("width", 0)) / dbu))
            out += [_rec(PATH), _rec(LAYER, struct.pack(">h", int(s.layer))),
                    _rec(DATATYPE, struct.pack(">h", int(s.datatype))), _rec(PATHTYPE, struct.pack(">h", 0)),
                    _rec(WIDTH, struct.pack(">i", w)), _rec(XY, q.astype(">i4").tobytes()), _rec(ENDEL)]
    for r in refs:
        strans = 0x8000 if r.get("mirror") else 0
        cols, rows = int(r.get("cols", 1) or 1), int(r.get("rows", 1) or 1)
        x, y = float(r["x"]), float(r["y"])
        head = [_rec(AREF if (cols > 1 or rows > 1) else SREF), _rec(SNAME, _str(r["cell"]))]
        if strans or r.get("angle"):
            head += [_rec(STRANS, struct.pack(">H", strans))]
            if r.get("angle"):
                head += [_rec(ANGLE, real8(float(r["angle"])))]
        if cols > 1 or rows > 1:
            a = math.radians(float(r.get("angle", 0.0)))
            ux, uy = math.cos(a), math.sin(a)
            vx, vy = -math.sin(a), math.cos(a)
            dx, dy = float(r.get("dx", 0.0)), float(r.get("dy", 0.0))
            pts = [(x, y), (x + ux * dx * cols, y + uy * dx * cols), (x + vx * dy * rows, y + vy * dy * rows)]
            head += [_rec(COLROW, struct.pack(">hh", cols, rows))]
        else:
            pts = [(x, y)]
        q = np.round(np.asarray(pts, float) / dbu).astype(np.int64)
        out += head + [_rec(XY, q.astype(">i4").tobytes()), _rec(ENDEL)]
    for ly, tt, txt, x, y in texts:
        q = np.round(np.asarray([[x, y]], float) / dbu).astype(np.int64)
        out += [_rec(TEXT), _rec(LAYER, struct.pack(">h", int(ly))), _rec(TEXTTYPE, struct.pack(">h", int(tt))),
                _rec(XY, q.astype(">i4").tobytes()), _rec(STRING, _str(str(txt))), _rec(ENDEL)]
    out.append(_rec(ENDSTR))
    return out


def write_hier(path, top_shapes, cells=None, top_refs=(), top_texts=(), cell="TOP", dbu=0.001, libname="MAGICTOOL"):
    """有階層的 GDS：cells = {名稱: {"shapes": [...], "refs": [...], "texts": [...]}}；最上層 = top_shapes + top_refs。"""
    now = _date()
    out = [_rec(HEADER, struct.pack(">h", 600)), _rec(BGNLIB, now + now), _rec(LIBNAME, _str(libname)),
           _rec(UNITS, real8(dbu) + real8(dbu * 1e-6))]
    for name, c in (cells or {}).items():
        out += _struct(name, c.get("shapes", []), c.get("refs", []), c.get("texts", []), dbu, now)
    out += _struct(cell, top_shapes, list(top_refs), list(top_texts), dbu, now)
    out.append(_rec(ENDLIB))
    tmp = path + ".tmp"
    with open(tmp, "wb") as f:
        f.write(b"".join(out))
    os.replace(tmp, path)
    return path
