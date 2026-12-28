"""DXF 讀寫。

寫：R12（AC1006）的 POLYLINE / VERTEX，圖層表和 marker_A 一樣（L{layer}D{datatype}_{名稱}），座標到小數第三位（1 nm）。
讀：POLYLINE（含圓弧 bulge）、LWPOLYLINE、SOLID / 3DFACE、BLOCK + INSERT（平移、旋轉、縮放、陣列）。
"""
from __future__ import annotations

import math
import os

import numpy as np

from . import geom
from .shapes import Shape, layer_name, layer_table, parse_layer_name

ACI = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 30, 40, 50, 140, 150, 200, 210, 220, 230, 250]


def fmt(v):
    s = "%.3f" % float(v)
    s = s.rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


# ---------------------------------------------------------------------------
# 寫
# ---------------------------------------------------------------------------
def write(path, shapes, layers=None):
    """shapes：[Shape]；layers：額外要放進圖層表的 [(layer, datatype, name)]（沒有形狀也列出來）。"""
    table = layer_table(shapes, layers or ())
    out = ["0", "SECTION", "2", "HEADER", "9", "$ACADVER", "1", "AC1006", "0", "ENDSEC",
           "0", "SECTION", "2", "TABLES", "0", "TABLE", "2", "LAYER", "70", str(len(table))]
    for i, (ly, dt, nm) in enumerate(table):
        out += ["0", "LAYER", "70", "0", "62", str(ACI[i % len(ACI)]), "6", "CONTINUOUS", "2", layer_name(ly, dt, nm)]
    out += ["0", "ENDTAB", "0", "ENDSEC", "0", "SECTION", "2", "BLOCKS", "0", "ENDSEC",
            "0", "SECTION", "2", "ENTITIES"]
    names = {(ly, dt): layer_name(ly, dt, nm) for ly, dt, nm in table}
    for s in shapes:
        pts = geom.dedupe(geom.snap(s.pts))
        if len(pts) < 2:
            continue
        ln = names.get((int(s.layer), int(s.datatype)), s.lname)
        out += ["0", "POLYLINE", "8", ln, "70", "1" if s.closed else "0", "40", "0", "41", "0", "66", "1"]
        for x, y in pts:
            out += ["0", "VERTEX", "8", ln, "10", fmt(x), "20", fmt(y)]
        out += ["0", "SEQEND"]
    out += ["0", "ENDSEC", "0", "EOF"]
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="ascii", errors="replace", newline="\r\n") as f:
        f.write("\n".join(out) + "\n")
    os.replace(tmp, path)
    return path


# ---------------------------------------------------------------------------
# 讀
# ---------------------------------------------------------------------------
def _pairs(path):
    with open(path, "rb") as f:
        raw = f.read()
    if raw.startswith(b"AutoCAD Binary DXF"):
        raise ValueError("二進位 DXF 不支援，請在 KLayout / AutoCAD 另存成文字 DXF（R12）")
    text = raw.decode("utf-8", errors="replace") if b"\xef\xbb\xbf" not in raw[:3] else raw[3:].decode("utf-8", "replace")
    lines = text.splitlines()
    out = []
    for i in range(0, len(lines) - 1, 2):
        c = lines[i].strip()
        try:
            out.append((int(c), lines[i + 1].strip()))
        except ValueError:
            continue
    return out


def _bulge_pts(p0, p1, b, seg_deg=10):
    """兩點之間的圓弧（bulge = tan(夾角/4)）→ 中間的點（不含頭尾）。"""
    if abs(b) < 1e-9:
        return []
    p0, p1 = np.asarray(p0, float), np.asarray(p1, float)
    ang = 4 * math.atan(b)
    chord = np.linalg.norm(p1 - p0)
    if chord < 1e-12:
        return []
    r = chord / (2 * math.sin(abs(ang) / 2))
    mid = (p0 + p1) / 2
    d = (p1 - p0) / chord
    nrm = np.array([-d[1], d[0]])
    h = math.sqrt(max(r * r - (chord / 2) ** 2, 0))
    c = mid + nrm * h * (1 if (b > 0) == (abs(ang) < math.pi) else -1)
    a0 = math.atan2(p0[1] - c[1], p0[0] - c[0])
    n = max(1, int(abs(math.degrees(ang)) / seg_deg))
    return [tuple(c + r * np.array([math.cos(a0 + ang * k / n), math.sin(a0 + ang * k / n)])) for k in range(1, n)]


class _Ent:
    __slots__ = ("kind", "codes")

    def __init__(self, kind):
        self.kind = kind
        self.codes = []


def _entities(pairs):
    """切成 [(區段, 實體)]；BLOCK 裡的實體歸到那個 block。"""
    sections = {}
    blocks = {}
    i = 0
    sec = None
    cur_block = None
    ents = []
    while i < len(pairs):
        c, v = pairs[i]
        if c == 0 and v == "SECTION":
            if i + 1 < len(pairs) and pairs[i + 1][0] == 2:
                sec = pairs[i + 1][1]
                i += 2
                continue
        if c == 0 and v == "ENDSEC":
            sec = None
            i += 1
            continue
        if c == 0:
            e = _Ent(v)
            j = i + 1
            while j < len(pairs) and pairs[j][0] != 0:
                e.codes.append(pairs[j])
                j += 1
            if sec == "BLOCKS":
                if v == "BLOCK":
                    nm = next((x for k, x in e.codes if k == 2), "")
                    base = (_f(e.codes, 10), _f(e.codes, 20))
                    cur_block = blocks.setdefault(nm, {"base": base, "ents": []})
                elif v == "ENDBLK":
                    cur_block = None
                elif cur_block is not None:
                    cur_block["ents"].append(e)
            elif sec == "ENTITIES":
                ents.append(e)
            elif sec == "TABLES":
                sections.setdefault("TABLES", []).append(e)
            i = j
            continue
        i += 1
    return ents, blocks, sections.get("TABLES", [])


def _f(codes, k, d=0.0):
    for c, v in codes:
        if c == k:
            try:
                return float(v)
            except ValueError:
                return d
    return d


def _s(codes, k, d=""):
    for c, v in codes:
        if c == k:
            return v
    return d


def _polys(ents):
    """實體 → [(圖層名, 點, 封閉)]，INSERT 另外回傳。"""
    out, inserts = [], []
    i = 0
    while i < len(ents):
        e = ents[i]
        if e.kind == "POLYLINE":
            layer = _s(e.codes, 8, "0")
            closed = bool(int(_f(e.codes, 70)) & 1)
            w0, w1 = _f(e.codes, 40), _f(e.codes, 41)          # 預設的起點 / 終點寬度
            pts, bul, wid = [], [], []
            j = i + 1
            while j < len(ents) and ents[j].kind == "VERTEX":
                v = ents[j]
                flags = int(_f(v.codes, 70))
                if not (flags & 128 and not flags & 64):      # 跳過 polyface 的面定義
                    pts.append((_f(v.codes, 10), _f(v.codes, 20)))
                    bul.append(_f(v.codes, 42))
                    has = any(c in (40, 41) for c, _ in v.codes)
                    wid.append(max(_f(v.codes, 40, w0), _f(v.codes, 41, w1)) if has else max(w0, w1))
                j += 1
            if j < len(ents) and ents[j].kind == "SEQEND":
                j += 1
            out.append(_wide(layer, _with_bulges(pts, bul, closed), closed, wid if not any(bul) else None))
            i = j
            continue
        if e.kind == "LWPOLYLINE":
            layer = _s(e.codes, 8, "0")
            closed = bool(int(_f(e.codes, 70)) & 1)
            const = _f(e.codes, 43)                             # 固定寬度
            pts, bul, wid = [], [], []
            for c, v in e.codes:
                if c == 10:
                    pts.append([float(v), 0.0])
                    bul.append(0.0)
                    wid.append(const)
                elif c == 20 and pts:
                    pts[-1][1] = float(v)
                elif c == 42 and pts:
                    bul[-1] = float(v)
                elif c in (40, 41) and pts:
                    try:
                        wid[-1] = max(wid[-1], float(v))
                    except ValueError:
                        pass
            out.append(_wide(layer, _with_bulges([tuple(p) for p in pts], bul, closed), closed,
                             wid if not any(bul) else None))
        elif e.kind == "LINE":
            layer = _s(e.codes, 8, "0")
            out.append((layer, [(_f(e.codes, 10), _f(e.codes, 20)), (_f(e.codes, 11), _f(e.codes, 21))], None))
        elif e.kind in ("SOLID", "3DFACE", "TRACE"):
            layer = _s(e.codes, 8, "0")
            p = [(_f(e.codes, 10 + k), _f(e.codes, 20 + k)) for k in range(4)]
            if e.kind != "3DFACE":
                p = [p[0], p[1], p[3], p[2]]
            out.append((layer, p, True))
        elif e.kind == "INSERT":
            inserts.append(e)
        i += 1
    return out, inserts


def _wide(layer, pts, closed, wid):
    """v0.36：有寬度的線（AutoCAD 的粗線、KLayout 的 path）→ 填滿的封閉多邊形；頭尾接在一起的線 → 封閉。"""
    p = list(pts)
    if not closed and len(p) >= 4 and math.hypot(p[0][0] - p[-1][0], p[0][1] - p[-1][1]) < 1e-9:
        p, closed = p[:-1], True
        if wid:
            wid = wid[:-1]
    if wid and not closed and len(p) >= 2 and max(wid) > 0:
        w = [x if x > 0 else max(wid) for x in wid]
        return layer, [tuple(q) for q in geom.offset_polyline(p, w)], True
    return layer, p, closed


def _chain_lines(lines, tol=1e-6):
    """一段一段的 LINE（同一個圖層）接起來：接回起點的 → 封閉多邊形，其他 → 折線。"""
    def key(q):
        return (round(q[0] / tol), round(q[1] / tol))
    by = {}
    for k, (a, b) in enumerate(lines):
        by.setdefault(key(a), []).append(k)
        by.setdefault(key(b), []).append(k)
    used = [False] * len(lines)
    out = []
    for k0 in range(len(lines)):
        if used[k0]:
            continue
        used[k0] = True
        a, b = lines[k0]
        path = [a, b]
        for end in (1, 0):                                  # 往兩頭接
            while True:
                tip = path[-1] if end else path[0]
                nxt = next((k for k in by.get(key(tip), []) if not used[k]), None)
                if nxt is None:
                    break
                used[nxt] = True
                p0, p1 = lines[nxt]
                q = p1 if key(p0) == key(tip) else p0
                if end:
                    path.append(q)
                else:
                    path.insert(0, q)
        closed = len(path) >= 4 and key(path[0]) == key(path[-1])
        out.append((path[:-1] if closed else path, closed))
    return out


def _with_bulges(pts, bul, closed):
    if not any(abs(b) > 1e-9 for b in bul):
        return pts
    res = []
    n = len(pts)
    for k in range(n):
        res.append(pts[k])
        if k < n - 1 or closed:
            res += _bulge_pts(pts[k], pts[(k + 1) % n], bul[k])
    return res


def _flatten(ents, blocks, depth=0, xf=None):
    polys, inserts = _polys(ents)
    lines = {}
    rest = []
    for layer, pts, closed in polys:
        if closed is None:                                  # LINE：同一層的接起來
            lines.setdefault(layer, []).append(pts)
        else:
            rest.append((layer, pts, closed))
    for layer, segs in lines.items():
        rest += [(layer, pts, closed) for pts, closed in _chain_lines(segs)]
    polys = rest
    out = []
    for layer, pts, closed in polys:
        a = np.asarray(pts, float).reshape(-1, 2)
        if xf is not None:
            a = xf(a)
        out.append((layer, a, closed))
    if depth > 12:
        return out
    for e in inserts:
        nm = _s(e.codes, 2)
        b = blocks.get(nm)
        if not b:
            continue
        ins = np.array([_f(e.codes, 10), _f(e.codes, 20)])
        sx, sy = _f(e.codes, 41, 1.0) or 1.0, _f(e.codes, 42, 1.0) or 1.0
        rot = math.radians(_f(e.codes, 50))
        ncol, nrow = int(_f(e.codes, 70, 1) or 1), int(_f(e.codes, 71, 1) or 1)
        dc, dr = _f(e.codes, 44), _f(e.codes, 45)
        base = np.array(b["base"])
        for r in range(max(1, nrow)):
            for cidx in range(max(1, ncol)):
                off = np.array([cidx * dc, r * dr])

                def local(a, base=base, sx=sx, sy=sy, rot=rot, ins=ins, off=off):
                    q = (a - base + off) * np.array([sx, sy])
                    c, s = math.cos(rot), math.sin(rot)
                    q = np.c_[c * q[:, 0] - s * q[:, 1], s * q[:, 0] + c * q[:, 1]] + ins
                    return xf(q) if xf is not None else q
                out += _flatten(b["ents"], blocks, depth + 1, local)
    return out


def read(path):
    """→ (shapes, layers)。shapes：[Shape]（圖層名稱不是 L#D# 格式的，依名稱給一個新的編號）；
    layers：[(layer, datatype, name)]（含圖層表裡沒有形狀的圖層）。"""
    pairs = _pairs(path)
    ents, blocks, tables = _entities(pairs)
    names = [_s(t.codes, 2) for t in tables if t.kind == "LAYER"]
    flat = _flatten(ents, blocks)
    mapping = {}
    used = set()
    for nm in names + [f[0] for f in flat]:
        ly, dt, base = parse_layer_name(nm)
        if ly is not None:
            mapping[nm] = (ly, dt, base)
            used.add(ly)
    nxt = 100
    for nm in names + [f[0] for f in flat]:
        if nm not in mapping:
            while nxt in used:
                nxt += 1
            mapping[nm] = (nxt, 0, nm)
            used.add(nxt)
    shapes = []
    for layer, a, closed in flat:
        if len(a) < 2:
            continue
        ly, dt, base = mapping[layer]
        shapes.append(Shape(ly, dt, geom.dedupe(a) if closed else a, base, closed))
    layers = sorted({mapping[n] for n in names if n in mapping} | {(s.layer, s.datatype, s.name) for s in shapes})
    # 同一個 (layer, datatype) 只留一個名稱
    uniq = {}
    for ly, dt, nm in layers:
        if (ly, dt) not in uniq or (not uniq[(ly, dt)] and nm):
            uniq[(ly, dt)] = nm
    return shapes, [(k[0], k[1], v) for k, v in sorted(uniq.items())]
