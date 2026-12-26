"""樣品頁的圖（v0.114.0）：製程時間軸上的節點、樣品的剖面大圖。只畫 PIL 圖，不讀檔。"""
from __future__ import annotations

import functools

from ..fab import steps as K
from . import icons as I
from . import theme as T

SS = 4


@functools.lru_cache(maxsize=400)
def node_image(kind, w, h, first, last, solid, color, line, on, fg="#ffffff"):
    """時間軸上的一格（寬 w、高 = 一列的高度）：上下連著的線 + 圓形節點 + 這一步的圖示。
    線畫到格子的邊，每一列接起來就是一條連續的線；第一步、最後一步只畫半截。solid=False（只有試算表有寫的）= 空心。"""
    from PIL import Image, ImageDraw

    from .colors import to_rgb
    im = Image.new("RGB", (w * SS, h * SS), to_rgb(on))
    d = ImageDraw.Draw(im)
    cx, cy, r = w * SS / 2, h * SS / 2, (min(w, h) - 8) * SS / 2
    lw = max(2 * SS, int(round(h * SS / 12)))
    if not (first and last):
        d.rectangle([cx - lw / 2, cy if first else 0, cx + lw / 2 - 1, cy if last else h * SS], fill=to_rgb(line))
    d.ellipse([cx - r - 2 * SS, cy - r - 2 * SS, cx + r + 2 * SS, cy + r + 2 * SS], fill=to_rgb(on))     # 節點和線之間留一圈
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=to_rgb(color))
    if not solid:
        q = r - 1.6 * SS
        d.ellipse([cx - q, cy - q, cx + q, cy + q], fill=to_rgb(on))
    im = im.resize((w, h), getattr(getattr(Image, "Resampling", Image), "LANCZOS"))
    s = max(10, int(round(2 * r / SS * 0.68)))
    m = I.mask("step:" + kind, s)
    im.paste(to_rgb(fg if solid else color), ((w - s) // 2, (h - s) // 2), m)
    return im


def step_color(kind):
    """這一步的顏色（類別色）；深色外觀調亮一點。"""
    c = K.color(kind)
    return T.mix_color(c, "#ffffff", 0.18) if T.DARK else c


def node(tree, kind, w, h, first, last, solid=True):
    """→ PhotoImage（同樣的節點只做一張）。"""
    from PIL import ImageTk
    root = tree._root()
    cache = root.__dict__.setdefault("_magic_nodes", {})
    k = (kind, w, h, bool(first), bool(last), bool(solid), step_color(kind), T.mix_color(T.LINE, T.TEXT, 0.22), T.CARD)
    if k not in cache:
        cache[k] = ImageTk.PhotoImage(node_image(*k), master=root)
    return cache[k]


# ---------------------------------------------------------------------------------------------- 樣品的剖面大圖
def build(rec):
    """紀錄 → 剖面（示意版面）。沒有步驟、看不懂的紀錄 → 空的剖面（只有基板）。"""
    from ..fab import visual as V
    try:
        return V.build_section(rec or {})
    except Exception:                                        # noqa: BLE001（只是圖，畫不出來不要影響紀錄）
        return V.Section()


def stages(rec):
    """樣品是怎麼長出來的：剖面有變化的每一步 → [(第幾步, 步驟, 做到那一步的剖面)]（清潔、AFM 這種看起來沒變的不算）。"""
    from ..fab import visual as V
    out, last = [], None
    for i, st in enumerate((rec or {}).get("steps") or []):
        try:
            sec = V.build_section(rec, upto=i)
        except Exception:                                    # noqa: BLE001（只是圖）
            break
        now = tuple(tuple((m, round(t, 3)) for m, t, _s in c) for c in sec.cols)
        if any(now) and now != last:
            out.append((i, st, sec))
        last = now
    return out


def pick(items, n):
    """太多時平均挑 n 個：第一個和最後一個一定在。"""
    if len(items) <= n:
        return list(items)
    if n < 2:
        return items[-1:]
    return [items[round(k * (len(items) - 1) / (n - 1))] for k in range(n)]


def signature(rec):
    """紀錄裡會影響剖面的部分（改了就重畫小圖）。"""
    import hashlib
    import json
    key = [rec.get("type"), [(s.get("kind"), s.get("params"), [(x.get("kind"), x.get("params")) for x in s.get("subs") or s.get("substeps") or []])
                             for s in rec.get("steps") or []]]
    return hashlib.md5(json.dumps(key, sort_keys=True, default=str).encode()).hexdigest()


def materials(rec, sec):
    """剖面上看得到的材料，由上往下 → [(名稱, 顏色)]（同一種只列一次）。"""
    from ..fab.visual import color_of
    top = {}
    for _x0, _x1, _y0, y1, m, _s in sec.rects():
        top[m] = max(top.get(m, 0), y1)
    return [("樣品材料" if m == "sample" else m, color_of(m)) for m in sorted(top, key=lambda m: -top[m])]


def section_image(sec, w, h, ink, scale=2):
    """剖面 → w × h 的圖：深色底、有格線（和首頁的卡片同一種樣子）。厚度照平方根畫（1 nm 的石墨烯才看得到）。"""
    from PIL import Image, ImageDraw

    from ..core import thumbs as TH
    from ..fab.visual import color_of
    from .colors import to_rgb
    X, Y = w * scale, h * scale
    im = Image.new("RGB", (X, Y), to_rgb(ink))
    d = ImageDraw.Draw(im)
    g = TH._mix(to_rgb(ink), (255, 255, 255), 0.07)
    for k in range(1, 10):
        d.line([X * k / 10, 0, X * k / 10, Y], fill=g, width=scale)
    for k in range(1, 4):
        d.line([0, Y * k / 4, X, Y * k / 4], fill=g, width=scale)
    base = Y * 0.80
    d.rectangle([0, base, X, Y], fill=to_rgb("#8574c4"))
    d.rectangle([0, base + (Y - base) * 0.55, X, Y], fill=to_rgb("#5d4f94"))
    cols = TH._sqrt_columns(sec.rects())
    if cols:
        k = (base - Y * 0.14) / max(r[3] for r in cols)
        k = min(k, Y * 0.045)                                    # 只有一兩層的時候不要放大到整張
        for x0, x1, y0, y1, m in cols:
            a, b = x0 / sec.W * X, x1 / sec.W * X
            c = to_rgb(color_of(m))
            d.rectangle([a, base - y1 * k, max(a, b), base - y0 * k], fill=c)
    return im.resize((w, h), getattr(getattr(Image, "Resampling", Image), "LANCZOS"))
