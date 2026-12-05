"""參數化元件（PCell，v0.42）：填幾個數字就產生常用的元件圖形，產生後還能改參數重新產生。不碰 Tk。

每一種：(名稱, [(欄位, 說明, 預設), …], 產生函式)。產生函式拿到 {欄位: 數字}，回傳以 (0, 0) 為中心的多邊形清單；
放到設計圖上時再平移到 (x, y)、轉 angle 度。同一層連在一起的部分先合併（曝光不會重疊）。
"""
from __future__ import annotations

import math

import numpy as np

from . import boolean as B
from . import geom


def _rect(cx, cy, w, h):
    return geom.rect(cx, cy, abs(w), abs(h), 0.0)


def _union(polys):
    try:
        out = B.fast_union([np.asarray(p, float) for p in polys])
        return out or polys
    except Exception:
        return polys


def hallbar(p):
    """Hall bar：通道（長 L、寬 W），兩端電流 pad，上下各 n 支電壓臂（等間距）。"""
    L, W = p["L"], p["W"]
    aw, al, n, pad = p["arm_w"], p["arm_l"], max(1, int(round(p["n"]))), p["pad"]
    parts = [_rect(0, 0, L, W)]
    for sx in (-1, 1):
        parts.append(_rect(sx * (L / 2 + pad / 2), 0, pad, max(pad, W)))
    for i in range(n):
        x = -L / 2 + L * (i + 1) / (n + 1)
        for sy in (-1, 1):
            parts.append(_rect(x, sy * (W / 2 + al / 2), aw, al))
    return _union(parts)


def vdp(p):
    """van der Pauw（希臘十字）：中心正方形 + 四支臂，臂的末端可以加 pad。"""
    a, w, pad = p["arm"], p["w"], p["pad"]
    parts = [_rect(0, 0, 2 * a + w, w), _rect(0, 0, w, 2 * a + w)]
    if pad > 0:
        r = a + w / 2
        for dx, dy in ((r, 0), (-r, 0), (0, r), (0, -r)):
            parts.append(_rect(dx, dy, pad, pad))
    return _union(parts)


def tlm(p):
    """TLM：n 個 contact 排一排，間距從 g0 開始、每次加 dg（量接觸電阻）。"""
    n = max(2, int(round(p["n"])))
    cw, cl, g0, dg = p["cw"], p["cl"], p["g0"], p["dg"]
    xs, x = [], 0.0
    for i in range(n):
        xs.append(x + cw / 2)
        x += cw + max(0.0, g0 + dg * i)
    mid = (xs[0] + xs[-1]) / 2
    return [_rect(xi - mid, 0, cw, cl) for xi in xs]


def idt(p):
    """叉指電極：兩把梳子交錯（n 支指、指寬、間隙、重疊長度、匯流條寬）。"""
    n = max(2, int(round(p["n"])))
    fw, g, ol, bw = p["fw"], p["gap"], p["overlap"], p["bus"]
    pitch = fw + g
    total = n * fw + (n - 1) * g
    x0 = -total / 2 + fw / 2
    h = ol + g                                         # 每支指的長度：重疊 + 到對面匯流條的間隙
    top, bot = [], []
    ytop, ybot = ol / 2 + g + bw / 2, -(ol / 2 + g + bw / 2)
    top.append(_rect(0, ytop, total, bw))
    bot.append(_rect(0, ybot, total, bw))
    for i in range(n):
        x = x0 + i * pitch
        if i % 2 == 0:
            top.append(_rect(x, ytop - bw / 2 - h / 2, fw, h))
        else:
            bot.append(_rect(x, ybot + bw / 2 + h / 2, fw, h))
    return _union(top) + _union(bot)


def spiral(p):
    """方形螺旋線圈：圈數、線寬、間距、最裡面的邊長。"""
    from . import offset
    n, w, s, a = p["turns"], p["w"], p["s"], p["inner"]
    step = w + s
    pts, x, y, L = [(0.0, 0.0)], 0.0, 0.0, max(a, w)
    dirs = [(1, 0), (0, 1), (-1, 0), (0, -1)]
    k = 0
    for i in range(max(1, int(round(n * 4)))):
        dx, dy = dirs[k % 4]
        x, y = x + dx * L, y + dy * L
        pts.append((x, y))
        k += 1
        if k % 2 == 0:
            L += step
    c = np.mean(np.asarray(pts, float), axis=0)
    cl = np.asarray(pts, float) - c
    return [offset.path_polygon(cl, w, "square")]


def gate(p):
    """上閘極：蓋在通道上的長條（閘極長 × 寬），接一條引線到 pad。"""
    gl, gw, lw, ll, pad = p["gl"], p["gw"], p["lw"], p["ll"], p["pad"]
    parts = [_rect(0, 0, gl, gw), _rect(0, gw / 2 + ll / 2, lw, ll)]
    if pad > 0:
        parts.append(_rect(0, gw / 2 + ll + pad / 2, pad, pad))
    return _union(parts)


def mark(p):
    """對位標記：十字 + 四個角的小方塊（多層曝光對位用）。"""
    L, w, b, g = p["L"], p["w"], p["box"], p["gap"]
    parts = [_rect(0, 0, L, w), _rect(0, 0, w, L)]
    r = w / 2 + g + b / 2
    out = _union(parts)
    for sx in (-1, 1):
        for sy in (-1, 1):
            out.append(_rect(sx * r, sy * r, b, b))
    return out


def vernier(p):
    """游標尺（vernier）：一排 n 條刻度，間距 pitch（另一層用 pitch + 差值 再放一組，就能讀出對位誤差）。"""
    n = max(3, int(round(p["n"])))
    pitch, w, h = p["pitch"], p["w"], p["h"]
    out = []
    for i in range(n):
        x = (i - (n - 1) / 2) * pitch
        hh = h * (1.6 if i == (n - 1) // 2 else 1.0)          # 中間那條長一點
        out.append(_rect(x, hh / 2, w, hh))
    return out


PCELLS = {
    "hallbar": ("Hall bar", (("L", "通道長", "20"), ("W", "通道寬", "4"), ("arm_w", "電壓臂寬", "1"),
                             ("arm_l", "電壓臂長", "6"), ("n", "幾對電壓臂", "2"), ("pad", "兩端 pad", "8")), hallbar),
    "vdp": ("van der Pauw（十字）", (("arm", "臂長", "10"), ("w", "臂寬", "3"), ("pad", "臂末端 pad（0 = 不要）", "6")),
            vdp),
    "tlm": ("TLM（接觸電阻）", (("n", "幾個 contact", "6"), ("cw", "contact 寬", "4"), ("cl", "contact 長", "20"),
                            ("g0", "第一個間距", "2"), ("dg", "每次加", "2")), tlm),
    "idt": ("叉指電極", (("n", "幾支指", "10"), ("fw", "指寬", "1"), ("gap", "間隙", "1"), ("overlap", "重疊長度", "20"),
                     ("bus", "匯流條寬", "4")), idt),
    "spiral": ("螺旋線圈", (("turns", "圈數", "3"), ("w", "線寬", "1"), ("s", "間距", "1"), ("inner", "最裡面邊長", "4")),
               spiral),
    "mark": ("對位標記", (("L", "十字長", "40"), ("w", "十字寬", "4"), ("box", "角落方塊", "8"), ("gap", "方塊離十字", "4")),
             mark),
    "vernier": ("游標尺（vernier）", (("n", "幾條", "11"), ("pitch", "間距", "4"), ("w", "線寬", "1"), ("h", "線長", "10")),
                vernier),
    "gate": ("上閘極", (("gl", "閘極長（沿通道）", "2"), ("gw", "閘極寬（跨過通道）", "10"), ("lw", "引線寬", "2"),
                     ("ll", "引線長", "15"), ("pad", "pad（0 = 不要）", "10")), gate),
}


def defaults(kind):
    return {f: dv for f, _, dv in PCELLS[kind][1]}


def generate(kind, vals, x=0.0, y=0.0, angle=0.0):
    """→ 放好的多邊形清單。vals：{欄位: 數字}。參數不合理丟 ValueError。"""
    name, fields, fn = PCELLS[kind]
    p = {}
    for f, lab, _ in fields:
        v = vals.get(f)
        if v is None or not math.isfinite(float(v)):
            raise ValueError(f"{lab} 要填數字")
        p[f] = float(v)
    for f, lab, _ in fields:
        if f not in ("pad", "dg", "g0", "gap") and p[f] <= 0:
            raise ValueError(f"{lab} 要 > 0")
        if p[f] < 0:
            raise ValueError(f"{lab} 不能是負的")
    polys = fn(p)
    out = []
    for q in polys:
        q = geom.rotate(np.asarray(q, float), float(angle)) + np.array([float(x), float(y)])
        if len(q) >= 3 and abs(geom.area(q)) > 1e-12:
            out.append(geom.snap(q))
    if not out:
        raise ValueError("產生不出形狀")
    return out
