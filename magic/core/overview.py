"""整批存圖的「總表」（v0.33）：組會時一眼比較。

  ‧ contact_sheet：每個檔案的縮圖排成一張大圖（PNG），縮圖下面寫檔名和數值（例如厚度）。
  ‧ html_deck：網頁簡報（fab.html_deck，和樣品頁的網頁簡報同一套：← → 翻頁、F 全螢幕、E 直接改字）：
    第一頁（檔案多就好幾頁，每頁最多 12 個）是總表，之後一個檔案一頁（大圖 + 數值）。
縮圖、排版、存檔都可以在背景執行緒做（只用 PIL 和 matplotlib 的 Figure，不碰 Tk）。
entries = [{"name": 檔名, "info": 數值說明, "src": 圖檔路徑或 PNG bytes}]
"""
from __future__ import annotations

import io
import math
import os
import tempfile

DK, TXT, MUT, LINE = "231E57", "1C1B33", "7C8BA1", "E4E1F5"
MAX_THUMB = 1400                 # 縮圖最長邊（網頁簡報的大圖也用這張；30 張也只有幾 MB）
PER_PAGE = 12                    # 網頁簡報的總表一頁最多幾張


def thumb_png(src, max_px=MAX_THUMB):
    """圖檔路徑或 PNG / JPG bytes → 縮小過的 PNG bytes（白底 RGB）。"""
    from PIL import Image
    im = Image.open(io.BytesIO(src) if isinstance(src, (bytes, bytearray)) else src)
    im.load()
    if im.mode in ("RGBA", "LA", "P"):
        im = im.convert("RGBA")
        bg = Image.new("RGB", im.size, (255, 255, 255))
        bg.paste(im, mask=im.split()[-1])
        im = bg
    else:
        im = im.convert("RGB")
    f = min(1.0, max_px / max(im.size))
    if f < 1.0:
        im = im.resize((max(1, int(im.width * f)), max(1, int(im.height * f))), Image.LANCZOS)
    out = io.BytesIO()
    im.save(out, format="PNG", optimize=True)
    return out.getvalue()


def png_size(data):
    from PIL import Image
    with Image.open(io.BytesIO(data)) as im:
        return im.size


def best_grid(n, aspect, w, h, cap):
    """n 張寬高比 aspect 的圖排在 w × h 裡（每格下面留 cap 寫字）：圖最大的 (欄, 列)。"""
    best = None
    for c in range(1, max(1, n) + 1):
        r = math.ceil(n / c)
        cw, ch = w / c, h / r - cap
        if ch <= 0:
            continue
        iw = min(cw * 0.94, ch * aspect)
        area = iw * iw / aspect
        if best is None or area > best[0] + 1e-9:
            best = (area, c, r)
    return (best[1], best[2]) if best else (1, max(1, n))


def _prepared(entries):
    out = []
    for e in entries:
        data = thumb_png(e["src"])
        w, h = png_size(data)
        out.append(dict(e, png=data, aspect=w / max(h, 1)))
    return out


def contact_sheet(entries, path, title="", subtitle="", dpi=150, cell_in=3.4):
    """縮圖排成一張大圖（PNG）。→ path。"""
    import numpy as np
    from PIL import Image
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure
    items = _prepared(entries)
    n = len(items)
    aspect = float(np.median([it["aspect"] for it in items])) if items else 1.0
    cols = max(1, min(n, math.ceil(math.sqrt(n * 1.6 / max(aspect, 0.2)))))
    rows = math.ceil(n / cols)
    img_h = cell_in / aspect
    cap = 0.5
    head = 0.75 if (title or subtitle) else 0.15
    W, H = cols * cell_in + 0.3, rows * (img_h + cap) + head + 0.15
    fig = Figure(figsize=(W, H))
    FigureCanvasAgg(fig)
    if title:
        fig.text(0.15 / W, 1 - 0.32 / H, title, fontsize=14, fontweight="bold", color="#" + DK, va="center")
    if subtitle:
        fig.text(0.15 / W, 1 - 0.6 / H, subtitle, fontsize=9, color="#" + MUT, va="center")
    for k, it in enumerate(items):
        r, c = divmod(k, cols)
        x0 = 0.15 + c * cell_in
        y_top = H - head - r * (img_h + cap)
        ax = fig.add_axes([(x0 + 0.06) / W, (y_top - img_h) / H, (cell_in - 0.12) / W, (img_h - 0.06) / H])
        ax.imshow(np.asarray(Image.open(io.BytesIO(it["png"])).convert("RGB")), interpolation="antialiased")
        ax.set_xticks([])
        ax.set_yticks([])
        for sp in ax.spines.values():
            sp.set_color("#" + LINE)
        lines = [it["name"]] + ([it["info"]] if it.get("info") else [])
        fig.text((x0 + cell_in / 2) / W, (y_top - img_h - 0.06) / H, "\n".join(lines), ha="center", va="top",
                 fontsize=8, color="#" + TXT, linespacing=1.3)
    fig.savefig(path, dpi=dpi, facecolor="white")
    return path


def html_deck(entries, path, title, subtitle="", per_page=PER_PAGE, theme="ppt"):
    """網頁簡報：總表頁（每頁最多 per_page 張）+ 一個檔案一頁。→ path。"""
    from ..fab.html_deck import HtmlDeck
    items = _prepared(entries)
    deck = HtmlDeck(title=title)
    pages = [items[i:i + per_page] for i in range(0, len(items), per_page)] or [[]]
    with tempfile.TemporaryDirectory(prefix="magic_overview_") as tmp:
        files = []
        for k, it in enumerate(items):
            p = os.path.join(tmp, f"{k:03d}.png")
            with open(p, "wb") as f:
                f.write(it["png"])
            files.append(p)
        X0, Y0, GW, GH, CAP = 0.5, 1.4, 12.33, 5.65, 0.55
        for pi, chunk in enumerate(pages):
            head = title + (f"（{pi + 1} / {len(pages)}）" if len(pages) > 1 else "")
            s = deck.slide(f"總表 {pi + 1}" if len(pages) > 1 else "總表")
            s.text(0.6, 0.3, 12.1, 0.66, head, size=24, bold=True, color=DK, anchor="m", autofit=False, inset=0,
                   name="Title")
            if subtitle:
                s.text(0.6, 0.94, 12.1, 0.34, subtitle, size=11, color=MUT, autofit=False, inset=0, anchor="m")
            if not chunk:
                continue
            aspect = sorted(it["aspect"] for it in chunk)[len(chunk) // 2]
            cols, rows = best_grid(len(chunk), aspect, GW, GH, CAP)
            cw, ch = GW / cols, GH / rows
            for j, it in enumerate(chunk):
                r, c = divmod(j, cols)
                x, y = X0 + c * cw, Y0 + r * ch
                s.image(files[pi * per_page + j], x + 0.06, y, cw - 0.12, ch - CAP, fit=True, border=LINE)
                s.text(x, y + ch - CAP + 0.03, cw, CAP - 0.05, [it["name"]] + ([it["info"]] if it.get("info") else []),
                       size=9.5 if cols <= 4 else 8, color=TXT, align="c", autofit=True, inset=0)
        for k, it in enumerate(items):
            s = deck.slide(it["name"])
            s.text(0.6, 0.3, 12.1, 0.66, it["name"], size=22, bold=True, color=DK, anchor="m", autofit=True, inset=0,
                   name="Title")
            s.image(files[k], 0.6, 1.15, 12.13, 5.45, fit=True, border=LINE)
            if it.get("info"):
                s.text(0.6, 6.7, 12.1, 0.42, it["info"], size=14, bold=True, color=TXT, align="c", anchor="m",
                       autofit=True, inset=0)
            s.text(11.73, 7.05, 1.0, 0.28, str(len(pages) + k + 1), size=8, color=MUT, align="r", autofit=False,
                   inset=0, name="PageNo")
        deck.save(path, theme=theme)
    return path
