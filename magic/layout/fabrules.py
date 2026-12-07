"""v0.48 製程規則（做樣品會壞的地方）：兩次曝光、外圍引線間距、marker、髒東西。不碰 Tk。

  ‧ 不同次曝光（鍍不同金屬）的形狀碰在一起 → 錯誤（兩種金屬接在一起 = short）
  ‧ 同一次曝光：樣品周圍（目標 flake 和上下層外擴 zone µm）以外，間距 < outer_space → 錯誤（lift-off 會黏在一起）；
    樣品正上方照使用者自己判斷，不檢查
  ‧ 同一個 marker 被兩根（以上）電極壓到 → 錯誤（marker 是金屬，兩根會 short）；壓到一根可以（最後手段）
  ‧ 電極壓到髒東西（不是「只標記」的）→ 提醒
曝光：d["fab"]["exposures"] = {"層/datatype": 第幾次}；沒設的層 = 自己一次（不同層 = 不同次曝光）。
"""
from __future__ import annotations

import numpy as np

from . import boolean as B
from . import geom

DEFAULTS = {"outer_space": 2.0, "zone": 30.0, "exposures": {}, "allow_touch": []}


# ---- v0.50：故意連在一起（不同次曝光也不警告）：d["fab"]["allow_touch"] = [["free:id", "array:id"], …]
def shape_key(s):
    """電極形狀 → 是哪個東西（"array:id" / "free:id"）；文字、區塊 → None。"""
    m = s.meta or {}
    if "array" in m:
        return f"array:{m['array']}"
    if s.tag == "free" and m.get("id") is not None:
        return f"free:{m['id']}"
    return None


def pair_key(a, b):
    return tuple(sorted((str(a), str(b))))


def allow_set(allow):
    out = set()
    for p in allow or ():
        try:
            a, b = p
        except (TypeError, ValueError):
            continue
        out.add(pair_key(a, b))
    return out


def cross_touches(shapes, exposures=None, keys=None, allow=None):
    """不同次曝光碰在一起的（每一對東西只列一次）；keys：只看跟這些東西有關的；allow：故意連在一起的不算。
    → [dict(ka, kb, la, lb, at)]（la、lb = 層 "ly/dt"）"""
    al = allow_set(allow)
    keys = set(keys) if keys is not None else None
    sh = [(s, shape_key(s)) for s in shapes if len(s.pts) >= 3]
    sh = [(s, k) for s, k in sh if k is not None]
    boxes = [geom.bbox(s.pts) for s, _ in sh]
    exps = [exposure_of(s.layer, s.datatype, exposures) for s, _ in sh]
    seen, out = set(), []
    first = [i for i in range(len(sh)) if keys is None or sh[i][1] in keys]     # 只從有關的那幾個開始找
    for i in first:
        for j in range(len(sh)):
            if j == i or (keys is None and j < i):
                continue
            ki, kj = sh[i][1], sh[j][1]
            if ki == kj or exps[i] == exps[j]:
                continue
            pk = pair_key(ki, kj)
            if pk in seen or pk in al or not _overlap(boxes[i], boxes[j]):
                continue
            if geom.poly_dist(sh[i][0].pts, sh[j][0].pts) <= 1e-9:
                seen.add(pk)
                out.append(dict(ka=ki, kb=kj, la=_lab(sh[i][0]), lb=_lab(sh[j][0]),
                                at=_between(sh[i][0].pts, sh[j][0].pts)))
    return out


def fab_params(d):
    f = dict(DEFAULTS)
    f.update({k: v for k, v in (d.get("fab") or {}).items() if k in DEFAULTS})
    try:
        f["outer_space"] = max(0.0, float(f["outer_space"]))
    except (TypeError, ValueError):
        f["outer_space"] = DEFAULTS["outer_space"]
    try:
        f["zone"] = max(0.0, float(f["zone"]))
    except (TypeError, ValueError):
        f["zone"] = DEFAULTS["zone"]
    if not isinstance(f.get("exposures"), dict):
        f["exposures"] = {}
    if not isinstance(f.get("allow_touch"), list):
        f["allow_touch"] = []
    return f


def layer_key(ly, dt):
    return f"{int(ly)}/{int(dt)}"


def exposure_of(ly, dt, exposures):
    k = layer_key(ly, dt)
    v = (exposures or {}).get(k)
    try:
        return int(v)
    except (TypeError, ValueError):
        return "L" + k                                   # 沒設 = 這一層自己一次


def sample_zone(flakes, margin):
    """目標 flake 和上下層（hBN 等）合起來的範圍再外擴 margin → (x0, y0, x1, y1)；沒有 → None。"""
    boxes = [geom.bbox(f["pts"]) for f in flakes or [] if f.get("role") in ("target", "stack") and len(f.get("pts") or []) >= 3]
    if not boxes:
        return None
    x0, y0, x1, y1 = geom.bbox_union(boxes)
    m = float(margin)
    return (x0 - m, y0 - m, x1 + m, y1 + m)


def _zone_poly(z):
    x0, y0, x1, y1 = z
    return np.array([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], float)


def _outside(pts, zone):
    """多邊形在樣品周圍以外的部分（可能好幾塊）。"""
    if zone is None:
        return [np.asarray(pts, float)]
    b = geom.bbox(pts)
    x0, y0, x1, y1 = zone
    if b[0] >= x1 or b[2] <= x0 or b[1] >= y1 or b[3] <= y0:
        return [np.asarray(pts, float)]
    if b[0] >= x0 and b[2] <= x1 and b[1] >= y0 and b[3] <= y1:
        return []
    try:
        return [np.asarray(q, float) for q in B.subtract([pts], [_zone_poly(zone)]) if len(q) >= 3]
    except Exception:                                    # noqa: BLE001 - 切不出來：保守一點整個拿去比
        return [np.asarray(pts, float)]


def _overlap(b1, b2, pad=0.0):
    return not (b1[0] - pad > b2[2] or b2[0] - pad > b1[2] or b1[1] - pad > b2[3] or b2[1] - pad > b1[3])


def check(shapes, names=None, markers=(), dirt=(), exposures=None, zone=None, outer_space=2.0, allow=None):
    """shapes：電極形狀（Shape：layer、datatype、pts）；names：id(shape) → 名稱；markers：marker 多邊形；
    dirt：要避開的髒東西多邊形；allow：故意連在一起的（[["free:id", "array:id"], …]，不同次曝光碰到也不算錯）。
    → [dict(level, kind, text, at)]"""
    out = []
    al = allow_set(allow)
    names = names or {}
    nm = lambda s: names.get(id(s), "電極")             # noqa: E731
    shapes = [s for s in shapes if len(s.pts) >= 3]
    boxes = [geom.bbox(s.pts) for s in shapes]
    exps = [exposure_of(s.layer, s.datatype, exposures) for s in shapes]
    outer = {}

    def outer_of(i):
        if i not in outer:
            outer[i] = [(q, geom.bbox(q)) for q in _outside(shapes[i].pts, zone)]
        return outer[i]
    n = len(shapes)
    for i in range(n):
        for j in range(i + 1, n):
            if exps[i] != exps[j]:
                if not _overlap(boxes[i], boxes[j]):
                    continue
                ki, kj = shape_key(shapes[i]), shape_key(shapes[j])
                if al and ki and kj and pair_key(ki, kj) in al:
                    continue
                if geom.poly_dist(shapes[i].pts, shapes[j].pts) <= 1e-9:
                    out.append(dict(level="error", kind="不同次曝光碰在一起", at=_between(shapes[i].pts, shapes[j].pts),
                                    text=f"{nm(shapes[i])}（{_lab(shapes[i])}）和 {nm(shapes[j])}（{_lab(shapes[j])}）"
                                         "是不同次曝光（鍍不同金屬），碰在一起會 short"))
                continue
            if outer_space <= 0 or not _overlap(boxes[i], boxes[j], outer_space):
                continue
            best = None
            for qa, ba in outer_of(i):
                for qb, bb in outer_of(j):
                    if not _overlap(ba, bb, outer_space):
                        continue
                    dd = geom.poly_dist(qa, qb)
                    if best is None or dd < best[0]:
                        best = (dd, qa, qb)
            if best is not None and best[0] < outer_space - 1e-9:
                out.append(dict(level="error", kind="外圍間距", at=_between(best[1], best[2]),
                                text=f"{nm(shapes[i])} 和 {nm(shapes[j])} 在樣品周圍以外只差 {best[0]:.2f} µm"
                                     f" < {outer_space:g} µm（lift-off 會黏在一起）"))
    for m in markers or ():
        m = np.asarray(m, float)
        if len(m) < 3:
            continue
        mb = geom.bbox(m)
        hit = [k for k in range(n) if _overlap(boxes[k], mb) and geom.poly_dist(shapes[k].pts, m) <= 1e-9]
        if len(hit) >= 2:
            out.append(dict(level="error", kind="marker 被兩根壓到", at=tuple(geom.centroid(m)),
                            text="、".join(nm(shapes[k]) for k in hit) + " 壓在同一個 marker 上（marker 是金屬，會 short）"))
    for q in dirt or ():
        q = np.asarray(q, float)
        if len(q) < 3:
            continue
        qb = geom.bbox(q)
        for k in range(n):
            if _overlap(boxes[k], qb) and geom.poly_dist(shapes[k].pts, q) <= 1e-9:
                out.append(dict(level="warn", kind="壓到髒東西", at=tuple(geom.centroid(q)),
                                text=f"{nm(shapes[k])} 壓到髒東西（氣泡 / 殘膠）"))
                break
    order = {"error": 0, "warn": 1}
    out.sort(key=lambda r: order.get(r["level"], 2))
    return out


def _lab(s):
    return f"{s.layer}/{s.datatype}"


def _between(P_, Q_):
    a, b = geom.arr(P_), geom.arr(Q_)
    return tuple((a.mean(axis=0) + b.mean(axis=0)) / 2)
