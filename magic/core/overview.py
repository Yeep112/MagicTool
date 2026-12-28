"""整批存圖的「總表」（v0.33）：組會時一眼比較。

  ‧ contact_sheet：每個檔案的縮圖排成一張大圖（PNG），縮圖下面寫檔名和數值（例如厚度）。
  ‧ html_deck：網頁簡報（fab.html_deck，和樣品頁的網頁簡報同一套：← → 翻頁、F 全螢幕、E 直接改字）：
    第一頁（檔案多就好幾頁，每頁最多 12 個）是總表，之後一個檔案一頁（大圖 + 數值）。
  ‧ v0.34：values_csv（每個檔案的數值總表，給 Excel / Origin 畫趨勢）；arrange（照數值、檔名排序，依樣品編號、日期分組）。
  ‧ v0.35：pick_columns（只要哪幾欄：關鍵字）、trend_png（數值對樣品編號 / 日期 / 清單順序的趨勢圖；網頁簡報多一頁）。
縮圖、排版、存檔都可以在背景執行緒做（只用 PIL 和 matplotlib 的 Figure，不碰 Tk）。
entries = [{"name": 檔名, "info": 數值說明, "src": 圖檔路徑或 PNG bytes,
            "values": {欄名: 數值或文字}（選用）, "value": 排序用的數值（選用）, "group": 分組（選用）,
            "meta": {"sample": 樣品編號, "date": 日期}（選用，趨勢圖的 x）}]
"""
from __future__ import annotations

import csv
import io
import math
import os
import re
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


# ---------------------------------------------------------------------------------------------- 數值
_NUM = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")


_PM = re.compile(r"±\s*(\d+\.?\d*(?:[eE][-+]?\d+)?)\s*(%?)")


def split_number(text):
    """"3.21 K" → (3.21, "K")；"±0.05" → (0.05, "")；沒有數字 → (None, 原本的字)。"""
    t = str(text).strip()
    m = _NUM.search(t.replace("−", "-").replace(",", ""))
    if not m:
        return None, t
    try:
        v = float(m.group(0))
    except ValueError:
        return None, t
    unit = t.replace("−", "-").replace(",", "")[m.end():].strip()
    return v, unit


def card_values(card):
    """分析結果的大字卡片 [(名稱, 數值文字, 補充)] → {「名稱 (單位)」: 數值}（沒有數字的放原本的字）。"""
    out = {}
    for row in card or []:
        if not row:
            continue
        name, val = str(row[0]), (row[1] if len(row) > 1 else "")
        v, unit = split_number(val)
        key = f"{name} ({unit})" if (v is not None and unit and len(unit) <= 12) else name
        out[key] = v if v is not None else str(val)
        e = _PM.search(str(row[2]).replace(",", "")) if len(row) > 2 and v is not None else None      # v0.124：補充寫「± 0.95」→ 多一欄誤差
        if e:
            err = float(e.group(1)) * (abs(v) / 100 if e.group(2) == "%" else 1.0)
            out[f"{name} 誤差"] = err
    return out


def flat_values(d, prefix=""):
    """summary 這種 dict（可能一層一層）→ 一層的 {鍵: 數值}（只留數字）。"""
    out = {}
    for k, v in (d or {}).items():
        key = f"{prefix}{k}"
        if isinstance(v, dict):
            out.update(flat_values(v, key + "｜"))
        elif isinstance(v, bool):
            continue
        elif isinstance(v, (int, float)) and math.isfinite(float(v)):
            out[key] = float(v)
    return out


def first_number(values):
    for v in (values or {}).values():
        if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v)):
            return float(v)
    return None


def all_columns(entries):
    cols = []
    for e in entries:
        for k in (e.get("values") or {}):
            if k not in cols:
                cols.append(k)
    return cols


def pick_columns(entries, keys_text=""):
    """只要哪幾欄：關鍵字用逗號 / 頓號分開（不分大小寫，欄名裡有就算）；空的 = 全部。→ 欄名（照第一次出現的順序）。"""
    cols = all_columns(entries)
    terms = [t.strip().lower() for t in re.split(r"[,，、;；]", keys_text or "") if t.strip()]
    if not terms:
        return cols
    return [c for c in cols if any(t in c.lower() for t in terms)]


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v))


def numeric_columns(entries, cols):
    return [c for c in cols if any(_num((e.get("values") or {}).get(c)) for e in entries)]


def values_csv(entries, path, cols=None):
    """每個檔案一列：檔案、（分組）、各個數值（cols = 要哪幾欄，None = 全部，照第一次出現的順序）。Excel 打得開（utf-8-sig）。"""
    cols = all_columns(entries) if cols is None else list(cols)
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["檔案"] + (["分組"] if any(e.get("group") for e in entries) else []) + cols)
        for e in entries:
            vals = e.get("values") or {}
            row = [e["name"]] + ([e.get("group") or ""] if any(x.get("group") for x in entries) else [])
            for k in cols:
                v = vals.get(k, "")
                row.append(f"{v:.6g}" if isinstance(v, float) else v)
            w.writerow(row)
    return path


# ---------------------------------------------------------------------------------------------- 排序、分組
SORTS = {"order": "清單的順序", "name": "檔名", "up": "數值（小 → 大）", "down": "數值（大 → 小）"}
GROUPS = {"none": "不分組", "sample": "依樣品編號", "date": "依日期"}
_DATE = re.compile(r"(?<!\d)(\d{8}|\d{6})(?!\d)")


def guess_meta(name):
    """從檔名猜樣品編號、日期：「901_261014_xxx」→ sample 901、date 261014；「sampleB_cool」→ sample sampleB。"""
    stem = os.path.splitext(os.path.basename(str(name)))[0]
    toks = [t for t in re.split(r"[_\-\s]+", stem) if t]
    m = _DATE.search(stem)
    date = m.group(1) if m else ""
    sample = next((t for t in toks if t != date and not t.lower().startswith("synthetic")), toks[0] if toks else "")
    return {"sample": sample, "date": date}


def arrange(entries, sort="order", group="none"):
    """排序（同一組裡）、分組 → [(組名或 "", [entries])]；沒有數值的排最後。"""
    def key(e):
        if sort == "name":
            return (0, e["name"].lower())
        if sort in ("up", "down"):
            v = e.get("value")
            if v is None:
                return (1, 0.0)
            return (0, v if sort == "up" else -v)
        return (0, 0)
    items = list(entries)
    if sort != "order":
        items = sorted(items, key=key)                          # sorted 是穩定的：一樣的保持清單的順序
    if group == "none":
        return [("", items)]
    out, seen = [], {}
    for e in items:
        g = str(e.get("group") or "（沒有）")
        if g not in seen:
            seen[g] = len(out)
            out.append((g, []))
        out[seen[g]][1].append(e)
    return sorted(out, key=lambda kv: kv[0]) if group in ("sample", "date") else out


# ---------------------------------------------------------------------------------------------- 趨勢圖
TRENDS = {"none": "不畫", "sample": "對樣品編號", "date": "對日期", "order": "對清單順序"}
X_LABEL = {"sample": "樣品編號", "date": "日期", "order": "檔案"}


def parse_date(text):
    """"261014" → 2026-10-14、"20261014" → 2026-10-14；看不懂 → None。"""
    import datetime as dt
    t = str(text or "").strip()
    try:
        if len(t) == 8 and t.isdigit():
            return dt.date(int(t[:4]), int(t[4:6]), int(t[6:]))
        if len(t) == 6 and t.isdigit():
            return dt.date(2000 + int(t[:2]), int(t[2:4]), int(t[4:]))
    except ValueError:
        return None
    return None


def _natural(s):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", str(s))]


def trend_points(entries, col, xkind):
    """→ (xs, ys, 刻度 [(位置, 字)] 或 None, x 是不是日期)。同一個 x 的點都留著（畫平均線）。"""
    pts = [(e, (e.get("values") or {}).get(col)) for e in entries]
    pts = [(e, float(v)) for e, v in pts if _num(v)]
    if not pts:
        return [], [], None, False
    if xkind == "order":
        xs = list(range(len(pts)))
        return xs, [v for _, v in pts], [(i, e["name"]) for i, (e, _) in enumerate(pts)], False
    keys = [str((e.get("meta") or {}).get(xkind) or "") for e, _ in pts]
    if xkind == "date":
        ds = [parse_date(k) for k in keys]
        if all(ds):
            return ds, [v for _, v in pts], None, True
    cats = sorted(set(keys), key=_natural)
    pos = {c: i for i, c in enumerate(cats)}
    return [pos[k] for k in keys], [v for _, v in pts], [(i, c or "（沒有）") for i, c in enumerate(cats)], False


def trend_png(entries, cols, xkind, fp, title="", size=(9.0, 5.0), dpi=150):
    """數值對樣品編號 / 日期 / 清單順序的趨勢圖：每個欄一張小圖（上下排、x 一樣）；點 = 每個檔案、線 = 同一個 x 的平均。→ fp。"""
    import numpy as np
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure
    cols = list(cols)[:6]
    n = max(1, len(cols))
    w, h = size
    fig = Figure(figsize=(w, max(h, 2.3 * n + 0.8)) if n > 1 else (w, h))
    FigureCanvasAgg(fig)
    axs = fig.subplots(n, 1, sharex=True, squeeze=False)[:, 0]
    for ax, col in zip(axs, cols or [""]):
        xs, ys, ticks, is_date = trend_points(entries, col, xkind)
        if not xs:
            ax.text(0.5, 0.5, "沒有數值", ha="center", va="center", transform=ax.transAxes, color="#" + MUT)
            continue
        ax.plot(xs, ys, "o", color="#2563eb", ms=6, alpha=0.85, zorder=3)
        ux = sorted(set(xs))
        if len(ux) >= 2:
            means = [float(np.mean([y for x, y in zip(xs, ys) if x == u])) for u in ux]
            ax.plot(ux, means, "-", color="#db2777", lw=1.6, zorder=2)
        ax.set_ylabel(col, fontsize=9)
        ax.grid(True, alpha=0.3, lw=0.6)
        ax.tick_params(labelsize=8)
        if ticks is not None:
            ax.set_xticks([t for t, _ in ticks])
            many = len(ticks) > 8 or max(len(str(lb)) for _, lb in ticks) > 8
            ax.set_xticklabels([str(lb) for _, lb in ticks], rotation=35 if many else 0, ha="right" if many else "center",
                               fontsize=7 if many else 8)
        if is_date:
            fig.autofmt_xdate()
    axs[-1].set_xlabel(X_LABEL.get(xkind, ""), fontsize=9)
    if title:
        fig.suptitle(title, fontsize=12, color="#" + DK)
    fig.tight_layout()
    fig.savefig(fp, dpi=dpi, facecolor="white", **({} if isinstance(fp, str) else {"format": "png"}))
    return fp


def _prepared(entries):
    out = []
    for e in entries:
        data = thumb_png(e["src"])
        w, h = png_size(data)
        out.append(dict(e, png=data, aspect=w / max(h, 1)))
    return out


def contact_sheet(entries, path, title="", subtitle="", dpi=150, cell_in=3.4, sort="order", group="none"):
    """縮圖排成一張大圖（PNG）；分組的話每一組從新的一列開始、上面寫組名。→ path。"""
    import numpy as np
    from PIL import Image
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure
    groups = [(g, _prepared(es)) for g, es in arrange(entries, sort, group)]
    allit = [it for _, es in groups for it in es]
    n = len(allit)
    aspect = float(np.median([it["aspect"] for it in allit])) if allit else 1.0
    cols = max(1, min(max(len(es) for _, es in groups) if groups else 1,
                      math.ceil(math.sqrt(n * 1.6 / max(aspect, 0.2)))))
    img_h = cell_in / aspect
    cap = 0.5
    ghead = 0.38 if group != "none" else 0.0
    head = 0.75 if (title or subtitle) else 0.15
    rows_total = sum(math.ceil(len(es) / cols) for _, es in groups)
    W = cols * cell_in + 0.3
    H = rows_total * (img_h + cap) + len(groups) * ghead + head + 0.15
    fig = Figure(figsize=(W, H))
    FigureCanvasAgg(fig)
    if title:
        fig.text(0.15 / W, 1 - 0.32 / H, title, fontsize=14, fontweight="bold", color="#" + DK, va="center")
    if subtitle:
        fig.text(0.15 / W, 1 - 0.6 / H, subtitle, fontsize=9, color="#" + MUT, va="center")
    y = H - head
    for g, es in groups:
        if ghead:
            fig.text(0.15 / W, (y - ghead / 2) / H, f"{g}（{len(es)} 個）", fontsize=11, fontweight="bold",
                     color="#" + DK, va="center")
            y -= ghead
        for k, it in enumerate(es):
            r, c = divmod(k, cols)
            x0 = 0.15 + c * cell_in
            y_top = y - r * (img_h + cap)
            ax = fig.add_axes([(x0 + 0.06) / W, (y_top - img_h) / H, (cell_in - 0.12) / W, (img_h - 0.06) / H])
            ax.imshow(np.asarray(Image.open(io.BytesIO(it["png"])).convert("RGB")), interpolation="antialiased")
            ax.set_xticks([])
            ax.set_yticks([])
            for sp in ax.spines.values():
                sp.set_color("#" + LINE)
            lines = [it["name"]] + ([it["info"]] if it.get("info") else [])
            fig.text((x0 + cell_in / 2) / W, (y_top - img_h - 0.06) / H, "\n".join(lines), ha="center", va="top",
                     fontsize=8, color="#" + TXT, linespacing=1.3)
        y -= math.ceil(len(es) / cols) * (img_h + cap)
    fig.savefig(path, dpi=dpi, facecolor="white")
    return path


def html_deck(entries, path, title, subtitle="", per_page=PER_PAGE, theme="ppt", sort="order", group="none", trends=()):
    """網頁簡報：總表頁（每頁最多 per_page 張；分組的話一組一頁起）+ 趨勢圖頁（trends = [(標題, PNG bytes)]）
    + 一個檔案一頁（照排好的順序）。→ path。"""
    from ..fab.html_deck import HtmlDeck
    groups = [(g, _prepared(es)) for g, es in arrange(entries, sort, group)]
    items = [it for _, es in groups for it in es]
    deck = HtmlDeck(title=title)
    pages = []                                                  # [(組名, [(全部裡的第幾個, it)])]
    k = 0
    for g, es in groups:
        idx = list(range(k, k + len(es)))
        k += len(es)
        for i in range(0, len(es), per_page):
            pages.append((g, [(j, items[j]) for j in idx[i:i + per_page]]))
    pages = pages or [("", [])]
    with tempfile.TemporaryDirectory(prefix="magic_overview_") as tmp:
        files = []
        for j, it in enumerate(items):
            p = os.path.join(tmp, f"{j:03d}.png")
            with open(p, "wb") as f:
                f.write(it["png"])
            files.append(p)
        X0, Y0, GW, GH, CAP = 0.5, 1.4, 12.33, 5.65, 0.55
        for pi, (g, chunk) in enumerate(pages):
            head = title + (f"　{g}" if g else "") + (f"（{pi + 1} / {len(pages)}）" if len(pages) > 1 else "")
            s = deck.slide(f"總表 {g}" if g else (f"總表 {pi + 1}" if len(pages) > 1 else "總表"))
            s.text(0.6, 0.3, 12.1, 0.66, head, size=24, bold=True, color=DK, anchor="m", autofit=True, inset=0,
                   name="Title")
            if subtitle:
                s.text(0.6, 0.94, 12.1, 0.34, subtitle, size=11, color=MUT, autofit=False, inset=0, anchor="m")
            if not chunk:
                continue
            aspect = sorted(it["aspect"] for _, it in chunk)[len(chunk) // 2]
            cols, rows = best_grid(len(chunk), aspect, GW, GH, CAP)
            cw, ch = GW / cols, GH / rows
            for jj, (j, it) in enumerate(chunk):
                r, c = divmod(jj, cols)
                x, y = X0 + c * cw, Y0 + r * ch
                s.image(files[j], x + 0.06, y, cw - 0.12, ch - CAP, fit=True, border=LINE)
                s.text(x, y + ch - CAP + 0.03, cw, CAP - 0.05, [it["name"]] + ([it["info"]] if it.get("info") else []),
                       size=9.5 if cols <= 4 else 8, color=TXT, align="c", autofit=True, inset=0)
        for k, (head, data) in enumerate(trends or ()):
            tp = os.path.join(tmp, f"trend_{k}.png")
            with open(tp, "wb") as f:
                f.write(data)
            s = deck.slide(f"趨勢圖 {k + 1}" if len(trends) > 1 else "趨勢圖")
            s.text(0.6, 0.3, 12.1, 0.66, head, size=22, bold=True, color=DK, anchor="m", autofit=True, inset=0,
                   name="Title")
            s.image(tp, 0.6, 1.15, 12.13, 5.9, fit=True)
        n_tr = len(trends or ())
        for j, it in enumerate(items):
            s = deck.slide(it["name"])
            s.text(0.6, 0.3, 12.1, 0.66, it["name"], size=22, bold=True, color=DK, anchor="m", autofit=True, inset=0,
                   name="Title")
            s.image(files[j], 0.6, 1.15, 12.13, 5.45, fit=True, border=LINE)
            if it.get("info"):
                s.text(0.6, 6.7, 12.1, 0.42, it["info"], size=14, bold=True, color=TXT, align="c", anchor="m",
                       autofit=True, inset=0)
            s.text(11.73, 7.05, 1.0, 0.28, str(len(pages) + n_tr + j + 1), size=8, color=MUT, align="r", autofit=False,
                   inset=0, name="PageNo")
        deck.save(path, theme=theme)
    return path
