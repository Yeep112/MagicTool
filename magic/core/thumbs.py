"""清單裡的小圖（v0.114.0）：每一個檔案前面放一張這筆資料自己的縮圖，不用點開就看得出是哪一種。

  curve(ds)         讀好的資料 → (x, y)：掃溫度就對溫度、掃磁場就對磁場；光譜就是光譜；mapping 是平均光譜
  line_tile(...)    一條曲線 → 深色小圖（和首頁的卡片同一種樣子）
  image_tile(...)   AFM 影像 → 去掉傾斜、裁成一樣的比例
  stack_tile(...)   一顆樣品 → 照紀錄畫出來的剖面
  bar_tile(...)     一個數字佔最大值多少 → 橫條（蝕刻速率）
只算、只畫 PIL 圖，不碰 Tk，可以在背景執行緒叫。只給人看，不拿來算任何結果。
"""
from __future__ import annotations

import numpy as np

SS = 3
INK = "#231d3a"
GRID = 0.10
MAX_PTS = 260


def _rgb(c):
    c = str(c).lstrip("#")
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))


def _mix(a, b, t):
    return tuple(int(round(x + (y - x) * t)) for x, y in zip(a, b))


def _lanczos():
    from PIL import Image
    return getattr(getattr(Image, "Resampling", Image), "LANCZOS")


# ---------------------------------------------------------------------------------------------- 哪一條曲線
def _num(df, c):
    import pandas as pd
    return pd.to_numeric(df[c], errors="coerce").to_numpy(float)


def _moves(v):
    """這一欄掃了多少：全距 ÷ 中間大小（固定值附近的抖動很小）。資料太少 → 0。"""
    v = v[np.isfinite(v)]
    if v.size < 6:
        return 0.0
    lo, hi = np.percentile(v, [1, 99])
    return float((hi - lo) / max(abs(lo), abs(hi), 1e-30))


def _iv(ds):
    import re
    cur = [c for c in ds.numeric_columns if re.match(r"\s*(current|i[_ ]?bias|i\s*\()", c, re.I)]
    vol = [c for c in ds.numeric_columns if re.match(r"\s*(voltage|v\s*\()", c, re.I)]
    if not cur or not vol:
        return None
    x, y = _num(ds.df, cur[0]), _num(ds.df, vol[0])
    if _moves(x) < 0.05:
        return None
    ok = y[np.isfinite(y)]
    if ok.size and ok.min() > 0 and ok.max() / ok.min() > 1e4:       # 電壓跨很多個數量級：對數才看得出形狀
        y = np.log10(np.where(y > 0, y, np.nan))
    return x, y


def curve(ds):
    """→ (x, y) 或 None（看不出要畫什麼）。"""
    if ds is None or ds.df is None or not len(ds.df):
        return None
    if ds.kind == "Raman":
        from ..readers.raman_txt import xy
        return xy(ds)
    from .columns import find_col
    from .suggest import H_COL, T_COL, _signal, steady_T
    df = ds.df
    inst = "SQUID" if ds.kind == "SQUID" else "PPMS"
    ycol = _signal(ds, inst) or _signal(ds, "PPMS" if inst == "SQUID" else "SQUID")
    if ycol is None:                                            # 沒有電阻也沒有磁矩，但有電流和電壓 = I–V
        iv = _iv(ds)
        if iv is not None:
            return iv
    tc, hc = find_col(df, T_COL), find_col(df, H_COL)
    T = _num(df, tc) if tc else np.array([])
    H = _num(df, hc) if hc else np.array([])
    xcol = None
    if T.size and not steady_T(T)[0] and np.isfinite(T).sum() > 5:
        xcol = tc
    elif H.size and np.isfinite(H).any() and np.nanmax(H) - np.nanmin(H) > 20:
        xcol = hc
    skip = {tc, hc, ycol}
    if xcol is None or ycol is None:                            # 例如 I–V：剩下的欄位裡掃得最多的當 X
        import re
        best = sorted(((_moves(_num(df, c)), i, c) for i, c in enumerate(ds.numeric_columns)
                       if c not in skip and not re.search(r"time|comment|status|std|err|number|index|pressure", c, re.I)),
                      key=lambda r: (-r[0], r[1]))
        best = [c for m, _i, c in best if m > 0.05]
        if ycol is None:
            ycol = best.pop(0) if best else None
        if xcol is None:
            xcol = best[0] if best else None
    if ycol is None:
        return None
    y = _num(df, ycol)
    x = _num(df, xcol) if xcol else np.arange(y.size, dtype=float)
    return x, y


def thin(x, y, n=MAX_PTS):
    """留下 n 個點左右（每一段留最高和最低的，尖峰不會不見），照原本的順序。"""
    x, y = np.asarray(x, float), np.asarray(y, float)
    ok = np.isfinite(x) & np.isfinite(y)
    x, y = x[ok], y[ok]
    if x.size <= n:
        return x, y
    edge = np.linspace(0, x.size, n // 2 + 1).astype(int)
    keep = set()
    for a, b in zip(edge[:-1], edge[1:]):
        if b > a:
            keep.add(a + int(np.argmin(y[a:b])))
            keep.add(a + int(np.argmax(y[a:b])))
    i = np.array(sorted(keep))
    return x[i], y[i]


# ---------------------------------------------------------------------------------------------- 畫
def blank(w, h, ink=INK, on="#ffffff"):
    """還沒讀到內容時的底（和其他小圖同一個樣子，換上去時不會跳）。"""
    im, _d = _start(w, h, ink)
    return _done(im, w, h, on)


def _start(w, h, ink):
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (w * SS, h * SS), _rgb(ink))
    d = ImageDraw.Draw(im)
    g = _mix(_rgb(ink), (255, 255, 255), GRID)
    for k in (1, 2, 3):
        d.line([w * SS * k // 4, 0, w * SS * k // 4, h * SS], fill=g, width=1)
    d.line([0, h * SS // 2, w * SS, h * SS // 2], fill=g, width=1)
    return im, d


def _done(im, w, h, on, r=3.0):
    """縮回原來的大小；四個角照底色修圓（圖是不透明的，Tk 畫起來才快）。"""
    from PIL import Image, ImageDraw
    if im.size != (w, h):
        im = im.resize((w, h), _lanczos())
    k = 4
    m = Image.new("L", (w * k, h * k), 0)
    ImageDraw.Draw(m).rounded_rectangle([0, 0, w * k - 1, h * k - 1], radius=r * k, fill=255)
    out = Image.new("RGB", (w, h), _rgb(on))
    out.paste(im, (0, 0), m.resize((w, h), _lanczos()))
    return out


def sweeps(x, y, most=24):
    """一個檔裡掃了好幾次（每個磁場各掃一次溫度）：X 跳回去的地方切開，才不會畫出一堆斜線。→ [(x, y), …]"""
    x, y = np.asarray(x, float), np.asarray(y, float)
    ok = np.isfinite(x) & np.isfinite(y)
    x, y = x[ok], y[ok]
    if x.size < 2:
        return []
    span = float(np.ptp(x))
    cut = np.flatnonzero(np.abs(np.diff(x)) > 0.4 * span) + 1 if span > 0 else np.array([], int)
    if cut.size == 0 or cut.size > 60:                          # 沒有跳；或跳太多次（不是掃描）→ 當一條
        return [thin(x, y)]
    parts = [(x[a:b], y[a:b]) for a, b in zip(np.r_[0, cut], np.r_[cut, x.size]) if b - a >= 2]
    if len(parts) > most:
        parts = [parts[i] for i in np.linspace(0, len(parts) - 1, most).astype(int)]
    n = max(24, MAX_PTS // max(1, len(parts)))
    return [thin(a, b, n) for a, b in parts] or [thin(x, y)]


def line_tile(x, y, w, h, color, ink=INK, on="#ffffff"):
    """曲線的小圖。上下留一點邊；離群的一兩點不會把整條線壓扁（真的是壞點才裁，尖峰照樣留著）。"""
    parts = sweeps(x, y)
    if not parts or parts[0][0].size < 2:
        return blank(w, h, ink, on)
    im, d = _start(w, h, ink)
    X, Y = np.concatenate([p[0] for p in parts]), np.concatenate([p[1] for p in parts])
    lo, hi = float(np.min(Y)), float(np.max(Y))
    if Y.size > 200:
        a, b = np.percentile(Y, [0.5, 99.5])
        if b > a and (hi - lo) > 6 * (b - a):
            lo, hi = float(a), float(b)
    x0, x1 = float(np.min(X)), float(np.max(X))
    W, H, m = w * SS, h * SS, 3 * SS
    flat = hi - lo <= 1e-12 * max(abs(hi), abs(lo), 1e-300)
    c, paper = _rgb(color), _rgb(ink)
    for k, (u, v) in enumerate(parts):
        px = m + (u - x0) / ((x1 - x0) or 1.0) * (W - 2 * m)
        py = np.full(u.size, H / 2.0) if flat else H - m - np.clip((v - lo) / (hi - lo), 0, 1) * (H - 2 * m)
        pts = list(zip(px.tolist(), py.tolist()))
        if len(parts) == 1:
            d.polygon([(pts[0][0], H)] + pts + [(pts[-1][0], H)], fill=_mix(paper, c, 0.20))
        t = 1.0 if len(parts) == 1 else 0.45 + 0.55 * (k + 1) / len(parts)      # 好幾條：由淡到濃，看得出順序
        d.line(pts, fill=_mix(paper, c, t), width=max(2, int(round((1.5 if len(parts) < 4 else 1.1) * SS))), joint="curve")
    return _done(im, w, h, on)


def image_tile(z, w, h, on="#ffffff", lut=None):
    """AFM 影像 → 小圖：先抽點，去掉平面傾斜，再裁成 w:h。lut = 256×3 的色盤（沒給 = 灰階）。"""
    from PIL import Image
    z = np.asarray(z, float)
    if z.ndim != 2 or min(z.shape) < 4:
        return blank(w, h, on=on)
    k = max(1, min(z.shape[0] // (h * 3), z.shape[1] // (w * 3)))
    z = z[::k, ::k]
    ny, nx = z.shape
    want = h / w                                                # 中間裁一塊
    if ny / nx > want:
        n = max(4, int(round(nx * want)))
        z = z[(ny - n) // 2:(ny - n) // 2 + n]
    else:
        n = max(4, int(round(ny / want)))
        z = z[:, (nx - n) // 2:(nx - n) // 2 + n]
    ny, nx = z.shape
    med = np.nanmedian(z, axis=1) if np.isfinite(z).any() else np.zeros(ny)
    z = z - np.where(np.isfinite(med), med, 0)[:, None]          # 每一條掃描線先對齊
    gx = np.nanmedian(np.diff(z, axis=1)) if nx > 1 else 0.0
    z = z - (gx if np.isfinite(gx) else 0.0) * np.arange(nx)[None, :]
    z = np.where(np.isfinite(z), z, 0.0)
    lo, hi = np.percentile(z, [1, 99.5])
    g = np.clip((z - lo) / ((hi - lo) or 1.0) * 255, 0, 255).astype(np.uint8)
    im = Image.fromarray(np.asarray(lut, np.uint8)[g] if lut is not None else np.repeat(g[..., None], 3, 2), "RGB")
    return _done(im.resize((w, h), _lanczos()), w, h, on)


def stack_tile(rects, W, w, h, color_of, ink=INK, on="#ffffff"):
    """剖面的小圖。rects = [(x0, x1, y0, y1, 材料, 步驟)]（fab.visual.Section.rects()），W = 剖面寬度。
    厚度差很多（1 nm 和 70 nm）時照平方根畫，薄的那一層才看得到。"""
    im, d = _start(w, h, ink)
    X, Y = w * SS, h * SS
    base = Y * 0.80
    d.rectangle([0, base, X, Y], fill=_mix(_rgb(ink), _rgb("#8574c4"), 0.75))
    if not rects:
        return _done(im, w, h, on)
    cols = _sqrt_columns(rects)
    top = max([r[3] for r in cols] or [1.0]) or 1.0
    k = (base - 2 * SS) / top
    for x0, x1, y0, y1, m in cols:
        a, b = x0 / W * X, x1 / W * X
        d.rectangle([a, base - y1 * k, max(a, b - 1), base - y0 * k], fill=_rgb(color_of(m)))
    return _done(im, w, h, on)


def _sqrt_columns(rects):
    """每一層的高度開根號再往上疊（同一個 x 上，照原本由下往上的順序）。"""
    xs = sorted({r[0] for r in rects} | {r[1] for r in rects})
    out = []
    for a, b in zip(xs[:-1], xs[1:]):
        here = sorted((r for r in rects if r[0] <= a + 1e-9 and r[1] >= b - 1e-9), key=lambda r: r[2])
        y = 0.0
        for r in here:
            t = max(r[3] - r[2], 0.0) ** 0.5 + 0.8
            out.append((a, b, y, y + t, r[4]))
            y += t
    return out


def bar_tile(frac, w, h, color, ink=INK, on="#ffffff", open_end=False):
    """橫條：frac = 佔最大值的比例（None = 沒有數字）。open_end = 只是下限（右邊用斷開的線收尾）。"""
    im, d = _start(w, h, ink)
    if frac is None or not np.isfinite(frac):
        return _done(im, w, h, on)
    X, Y, m = w * SS, h * SS, 4 * SS
    a, b = 6 * SS, Y - 6 * SS
    x1 = m + max(0.04, min(1.0, float(frac))) * (X - 2 * m)
    c = _rgb(color)
    d.rounded_rectangle([m, a, X - m, b], radius=(b - a) / 2, fill=_mix(_rgb(ink), (255, 255, 255), 0.08))
    d.rounded_rectangle([m, a, max(x1, m + (b - a)), b], radius=(b - a) / 2, fill=c)
    if open_end:
        g = _rgb(ink)
        for k in (1, 2):
            x = max(x1, m + (b - a)) - 4 * k * SS
            if x > m + 2 * SS:
                d.line([x, a - 1, x - 2 * SS, b + 1], fill=g, width=SS)
    return _done(im, w, h, on)
