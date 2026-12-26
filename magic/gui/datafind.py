"""⌕ 我想要… 也找得到樣品和檔案（v0.118.0）：打「901」就列出樣品 901 和每一頁現在的資料夾裡檔名有 901 的檔，Enter 直接打開。

只找「已經列在畫面上的」：樣品頁的清單、PPMS／SQUID／Raman／AFM 現在的資料夾、首頁「接著上次」。不掃硬碟、不讀檔、不另外記錄。
每一筆和功能清單的項目同一種格式：(標題, 在哪裡, 說明, 頁面, (種類, 目標))，種類是 "sample" 或 "file"。
右邊的圖是使用者的資料：只在記憶體；AI 連線的截圖會把整個視窗塗掉（list_thumbs.cover → cover）。
"""
from __future__ import annotations

import os

KINDS = ("sample", "file")
FILES = ("PPMS", "SQUID", "Raman", "AFM")
MOST = 12                                                     # 一次最多列幾個（再多就再打幾個字）


def is_data(entry):
    return bool(entry) and entry[4][0] in KINDS


def _when(t):
    """修改時間 → 今天 13:40、昨天、3 天前、12/03、2025/12/03"""
    import datetime as dt
    try:
        d = dt.datetime.fromtimestamp(t)
    except (OSError, OverflowError, ValueError, TypeError):
        return ""
    n = (dt.date.today() - d.date()).days
    if n <= 0:
        return "今天 " + d.strftime("%H:%M")          # 中文不能放在 strftime 裡（Windows 的 Python 3.9 會出錯）
    if n < 8:
        return "昨天" if n == 1 else f"{n} 天前"
    return f"{d.month}/{d.day}" if d.year == dt.date.today().year else f"{d.year}/{d.month}/{d.day}"


def _size(n):
    return f"{n / 1e6:.1f} MB" if n >= 1e6 else f"{max(n, 1) / 1e3:.0f} KB"


def _score(name, words):
    """每個字都要在名稱裡 → 分數（越小越前面：開頭就是、整個字、只是出現）；沒有 → None。"""
    low, total = name.lower(), 0
    for w in words:
        i = low.find(w)
        if i < 0:
            return None
        edge = (i == 0 or not low[i - 1].isalnum()) + (i + len(w) == len(low) or not low[i + len(w)].isalnum())
        total += (0 if i == 0 else 1) + (2 - edge)
    return total


def samples(app, words):
    from ..fab import records as R
    from ..fab import steps as K
    sp = app.pages.get("Samples")
    out = []
    for s in (getattr(getattr(sp, "lib", None), "samples", None) or []):
        label = str(s.get("label", ""))
        n = _score(label, words)
        if n is None:
            continue
        try:
            state = K.state_label(R.state_of(s))
        except Exception:                                    # noqa: BLE001（只是補充的字）
            state = ""
        desc = "・".join(x for x in (str(s.get("project") or ""), state) if x) or "樣品"
        out.append((n, 0.0, (f"樣品 {label}", "樣品", desc, "Samples", ("sample", s["key"]))))
    return out


def files(app, words):
    out, seen = [], set()

    def add(path, key, t=None, size=None, note=""):
        path = os.path.normpath(str(path))
        if path in seen:
            return
        name = os.path.basename(path)
        n = _score(name, words)
        if n is None:
            return
        seen.add(path)
        if t is None:
            try:
                st = os.stat(path)
                t, size = st.st_mtime, st.st_size
            except OSError:
                return                                        # 雲端硬碟沒連上、檔案搬走了：先不列
        desc = "・".join(x for x in (_when(t), _size(size) if size else "", note) if x)
        out.append((n, -float(t), (name, key, desc, key, ("file", path))))
    for w in app.state.get("recent_work") or []:              # 最近看過的（可能在別的資料夾）
        if isinstance(w, dict) and w.get("key") in FILES and w.get("path") and _score(os.path.basename(str(w["path"])), words) is not None:
            add(w["path"], w["key"], note=f"上次用「{w['analysis']}」看" if w.get("analysis") else "最近看過")
    for key in FILES:
        pg = app.pages.get(key)
        fs = getattr(pg, "files", None) if key == "AFM" else getattr(getattr(pg, "data", None), "files", None)
        for f in fs or []:
            if f.get("kind", "") == "?" or (key == "AFM" and not pg.tree.exists(f["path"])):      # 清單上沒有的（只顯示高度）打不開
                continue
            add(f["path"], key, f.get("mtime"), f.get("size"))
    return out


def search(app, query, most=MOST):
    """→ [功能清單格式的項目]：樣品在前面，檔案照符合的程度、新到舊。打不到兩個字不找（什麼都符合）。"""
    words = [w for w in str(query or "").lower().split() if w]
    if sum(len(w) for w in words) < 2:
        return []
    a = sorted(samples(app, words), key=lambda r: (r[0], r[2][0]))
    b = sorted(files(app, words), key=lambda r: r[:2])
    a = a[:most // 2 if b else most]
    return [r[2] for r in a + b[:most - len(a)]]


def looks_like_data(query):
    """打的是編號、檔名（有數字、底線、副檔名）→ 先看資料；「厚度」「Tc」→ 先看功能。"""
    q = str(query or "").strip()
    return any(c.isdigit() for c in q) or "_" in q or q.lower().endswith((".dat", ".txt", ".wdf", ".tif", ".tiff", ".spm", ".gwy", ".csv"))


def literal(entry, query):
    """這個功能的名稱、說明真的有打的那幾個字（不是同義字、不是「差一個字」）。"""
    text = f"{entry[0]} {entry[1]} {entry[2]}".lower()
    return all(w in text for w in str(query).lower().split())


def go(app, entry):
    """打開它。→ 說明文字"""
    kind, arg = entry[4]
    if kind == "sample":
        app.segment.select("Samples")
        sp = app.page("Samples")
        if not sp.tree.exists(arg):                           # 被上面的篩選濾掉了：清掉篩選再選
            sp.filter_var.set("")
            sp.state_var.set("全部")
            sp.refresh_list()
        if sp.tree.exists(arg):
            sp.tree.selection_set(arg)
            sp.tree.see(arg)
    else:
        app.open_path(arg)
    app.status(f"打開 {entry[0]}（{entry[1]}）", "ok")
    return entry[2]


def picture(app, entry, w, h):
    """右邊的大圖和說明（背景執行緒叫，不碰 Tk）→ (PIL 圖 或 None, [說明…])"""
    from . import quicklook as QL
    kind, arg = entry[4]
    if kind == "file":
        return QL.get(app, entry[3], arg, w, h, whole=True)
    from . import stepart as SA
    from . import theme as T
    sp = app.pages.get("Samples")
    rec = sp._thumb_rec(arg) if sp is not None else None
    if not rec:
        return None, []
    sec = SA.build(rec)
    ink = T.mix_color(T.CARD, "#ffffff", 0.07) if T.DARK else T.INK_ART
    steps = rec.get("steps") or []
    mats = "、".join(m for m, _c in SA.materials(rec, sec))
    last = next((str(s.get("date")) for s in reversed(steps) if s.get("date")), "")
    return SA.section_image(sec, w, h, ink), [x for x in (f"做了 {len(steps)} 步" + (f"，最後一步 {last}" if last else ""), mats) if x]


def cover(app, d, origin, scale):
    """AI 連線的截圖：找到資料的「我想要…」視窗整個塗掉（清單有檔名、右邊有圖）。"""

    from . import theme as T
    from .finder import Finder
    for w in app.root.winfo_children():
        if isinstance(w, Finder) and w.winfo_viewable() and getattr(w, "data_rows", None):
            x, y = w.winfo_rootx() - origin[0], w.winfo_rooty() - origin[1]
            d.rectangle([x * scale, y * scale, (x + w.winfo_width()) * scale, (y + w.winfo_height()) * scale], fill=T.CARD)


__all__ = ["KINDS", "cover", "files", "go", "is_data", "literal", "looks_like_data", "picture", "samples", "search"]
