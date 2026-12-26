"""清單上的快速預覽（v0.116.0）：滑鼠停在檔案前面的小圖上、或選了檔按空白鍵，旁邊跳出這筆資料的大圖和一兩句話
（電阻在 7.2 K 附近掉到 0、2–300 K、1332 點）。不用打開，不會換掉現在畫的圖。

收起來：滑鼠移開、再按一次空白鍵、Esc、點別的地方。空白鍵打開的，按 ↑ ↓ 會跟著換下一個檔。
不拖慢軟體：背景讀、讀過的留在讀檔快取（之後點它就不用再讀）；太大的檔不為了預覽去讀；省電模式只有按空白鍵才會跳。
圖只在記憶體裡。AI 連線的截圖會把它塗掉（list_thumbs.cover）：這是還沒打開的檔案。
"""
from __future__ import annotations

import os
import re
import tkinter as tk
from collections import OrderedDict

from . import theme as T

W, H = 336, 168                     # 圖的大小（100% 縮放時）
WAIT, NEXT = 320, 70                # 停多久才跳；已經開著的時候換下一列
BIG, HOME_BIG = 20_000_000, 4_000_000      # 比這個大、又還沒打開過的檔：不為了預覽去讀（首頁自己會去讀，更保守）
_MADE = OrderedDict()               # (檔案, 修改時間, 大小, 顏色) → (PIL 圖, [說明…])


# ---------------------------------------------------------------------------------------------- 內容（背景執行緒叫，不碰 Tk）
def _span(v, unit, digits=4):
    import numpy as np
    v = np.asarray(v, float)
    v = v[np.isfinite(v)]
    if not v.size:
        return ""
    a, b = float(v.min()), float(v.max())
    return f"{a:.{digits}g} {unit}" if abs(b - a) <= 0.005 * max(abs(a), abs(b), 1e-12) else f"{a:.{digits}g}–{b:.{digits}g} {unit}"


def look_at(app, key, path, w, h, whole=False):
    """→ (PIL 圖, [一行一行的說明])；看不出要畫什麼 → (None, [說明])。whole = AFM 影像照原本的比例（不裁）。"""
    from ..core import thumbs as TH
    from .list_thumbs import colors, line_color
    ink, on = colors()
    if key == "AFM":
        import numpy as np
        from matplotlib import colormaps

        from ..afm import io as AIO
        img = AIO.read(path)
        st = getattr(app.pages.get("AFM"), "st", None) or {}
        lut = (np.asarray(colormaps.get_cmap(st.get("cmap", "afmhot"))(np.arange(256)))[:, :3] * 255).astype("uint8")
        if whole:                                            # 整張看得到：高一點，寬度照掃描範圍的比例
            r = min(3.0, max(0.33, float(img.xreal or 1) / float(img.yreal or 1)))
            h = int(h * 1.5)
            w, h = (int(h * r), h) if h * r <= w else (w, int(w / r))
        return TH.image_tile(img.data, w, h, on, lut), [f"{img.xreal:g} × {img.yreal:g} µm　{img.shape[1]} × {img.shape[0]} pixel", str(img.channel)]
    from ..readers import load
    ds = load(path)
    xy, lines = TH.curve(ds), []
    if key == "Raman":
        n = next((m.group(1) for m in (re.search(r"(\d+) 條光譜", s) for s in ds.notes) if m), "")      # mapping、線掃描：讀檔時已經數過了
        if xy is not None:
            lines.append(_span(xy[0], "cm⁻¹") + (f"　{n} 條光譜，圖是平均" if n else f"　{len(xy[0])} 點"))
    else:
        from ..core.suggest import H_COL, T_COL, _col
        t, f = _span(_col(ds, T_COL), "K"), _span(_col(ds, H_COL), "Oe")
        lines.append("　".join(s for s in (t, f, f"{len(ds.df)} 點") if s))
    try:
        from ..core.suggest import for_dataset
        sg = for_dataset(ds, key)
        if sg:
            lines.insert(0, sg["why"])
    except Exception:                                        # noqa: BLE001（看不出來就不寫，圖照樣給）
        pass
    return (TH.line_tile(xy[0], xy[1], w, h, line_color(key), ink, on) if xy is not None else None), lines


def _sig(path):
    try:
        s = os.stat(path)
        return s.st_mtime_ns, s.st_size
    except OSError:
        return None


def loaded(path):
    try:
        from .. import readers as RD
        return RD._key(path) in RD._CACHE
    except Exception:                                        # noqa: BLE001
        return False


def get(app, key, path, w, h, big=None, whole=False):
    """look_at，做過的記著（背景叫）。"""
    s = _sig(path)
    if s is None:
        return None, ["檔案不在了（雲端硬碟沒連上？）"]
    if s[1] > (BIG if big is None else big) and not loaded(path):
        return None, [f"檔案比較大（{s[1] / 1e6:.0f} MB），打開之後才看得到預覽"]
    from .list_thumbs import colors, line_color
    st = getattr(app.pages.get("AFM"), "st", None) or {}
    k = (path, s, w, h, whole, line_color(key), colors(), st.get("cmap") if key == "AFM" else "")
    if k not in _MADE:
        try:
            _MADE[k] = look_at(app, key, path, w, h, whole)
        except Exception as e:                               # noqa: BLE001（讀不懂的檔）
            _MADE[k] = None, [f"讀不懂這個檔（{type(e).__name__}）"]
        while len(_MADE) > 40:
            _MADE.popitem(last=False)
    return _MADE[k]


# ---------------------------------------------------------------------------------------------- 跳出來的小視窗
class QuickLook:
    def __init__(self, thumbs, name_of=None):
        """thumbs = 那份清單的 ListThumbs；name_of(iid) → 完整的檔名"""
        self.t, self.tree, self.app = thumbs, thumbs.tree, thumbs.app
        self.name_of = name_of or (lambda p: os.path.basename(str(p)))
        self.win = self.cv = None
        self.path, self.pinned = None, False                 # pinned = 空白鍵打開的（滑鼠移開不收）
        self._job, self._gen = None, 0
        self.app.__dict__.setdefault("_quicklooks", []).append(self)
        tr, tag = self.tree, f"QuickLook{id(self)}"          # 用自己的 bindtag：那一頁之後再 bind 同一個事件也不會把這裡的蓋掉
        tr.bindtags((tag,) + tuple(tr.bindtags()))

        def on(ev, fn):
            tr.bind_class(tag, ev, fn)
        on("<Motion>", self._motion)
        on("<Leave>", lambda e: self._leave())
        on("<space>", self._space)
        on("<Escape>", lambda e: self.hide())
        on("<<TreeviewSelect>>", lambda e: self._follow())
        for ev in ("<ButtonPress>", "<MouseWheel>", "<Button-4>", "<Button-5>", "<Unmap>", "<Destroy>"):
            on(ev, lambda e: self.hide())
        on("<FocusOut>", lambda e: self.pinned and tr.after(80, self._focus_gone))

    @property
    def shown(self):
        try:
            return self.win is not None and bool(self.win.winfo_viewable())
        except tk.TclError:
            return False

    # ---------------------------------------------------------------- 什麼時候跳
    def _motion(self, e):
        if self.pinned or getattr(self.app, "low_power", False) or not self.t.width:
            return
        iid = self.tree.identify_row(e.y) if self.tree.identify_column(e.x) == "#0" and self.tree.identify_region(e.x, e.y) != "heading" else ""
        if not iid:
            self._leave()
        elif iid != self.path or not self.shown:
            self._later(iid, NEXT if self.shown else WAIT)

    def _leave(self):
        if not self.pinned:
            self.hide()

    def _focus_gone(self):
        """空白鍵打開的：真的換到別的地方才收（v0.120）。小視窗跳出來的那一下，系統會先說「離開」又馬上「回來」，以前預覽就自己收掉了。"""
        try:
            if self.pinned and self.tree.focus_displayof() is not self.tree:
                self.hide()
        except (tk.TclError, KeyError):                      # KeyError：焦點在 ttk 下拉選單的清單裡（Tk 的老問題）
            self.hide()

    def _later(self, iid, ms):
        self._cancel()
        self._job = self.tree.after(ms, lambda: self.show(iid))

    def _cancel(self):
        if self._job is not None:
            try:
                self.tree.after_cancel(self._job)
            except tk.TclError:
                pass
            self._job = None

    def _space(self, e=None):
        sel = self.tree.selection()
        if self.shown and self.pinned:
            self.hide()
        elif sel:
            self.show(sel[-1], pinned=True)
        return "break"

    def _follow(self):
        """空白鍵打開著：選別的檔（↑ ↓）就跟著換。"""
        sel = self.tree.selection()
        if self.pinned and self.shown and sel and sel[-1] != self.path:
            self._later(sel[-1], NEXT)

    # ---------------------------------------------------------------- 顯示
    def show(self, iid, pinned=None):
        self._job = None
        if getattr(self.app, "dead", False):
            return
        if not self.tree.exists(iid):                        # 等的時候清單換了（換資料夾、篩選）：那一列不在了
            self.hide()
            return
        if pinned is not None:
            self.pinned = pinned
        if self.pinned:                                      # v0.118：打開著時換到清單外面的那一列：先捲過去（以前預覽會自己收起來）
            try:
                self.tree.see(iid)
            except tk.TclError:
                pass
        self.path = iid
        self._gen += 1
        gen, key, w, h = self._gen, self.t.key, T.px(W), T.px(H)
        k = next((k for k in reversed(_MADE) if k[0] == iid and k[2:5] == (w, h, True) and k[1] == _sig(iid)), None)
        self._paint(iid, *(_MADE[k] if k is not None else (None, ["讀取中…"])))
        if k is None:
            def work():
                r = get(self.app, key, iid, w, h, whole=True)
                self.app.post(("call", lambda: gen == self._gen and self.shown and self._paint(iid, *r)))
            self.app.submit(work)

    def hide(self):
        self._cancel()
        self._gen += 1
        self.pinned, self.path = False, None
        try:
            if self.win is not None:
                self.win.withdraw()
        except tk.TclError:
            self.win = None

    def _paint(self, iid, im, lines):
        from PIL import ImageTk

        from ..core import thumbs as TH
        from .canvas_rows import MFont
        from .list_thumbs import colors
        tr = self.tree
        try:
            box = tr.bbox(iid)
            if not box:                                      # 那一列捲出去了
                self.hide()
                return
            if self.win is None or not self.win.winfo_exists():
                self.win = tk.Toplevel(tr)
                self.win._auto_wrapped = True
                self.win.wm_overrideredirect(True)
                self.win.withdraw()
                self.cv = tk.Canvas(self.win, bg=T.CARD, highlightthickness=1, highlightbackground=T.LINE, bd=0, takefocus=0)
                self.cv.pack()
                self._f = [MFont(root=self.win, font=T.font(*f)) for f in ((10, "bold"), (9,))]
            cv, (ft, fd) = self.cv, self._f
            w, h, pad = T.px(W), T.px(H), T.px(8)
            if im is not None:
                h = im.size[1]
                w = max(T.px(220), im.size[0])
            ink, on = colors()
            self._ph = ImageTk.PhotoImage(im if im is not None else TH.blank(w, h, ink, on), master=cv)
            cv.delete("all")
            cv.create_image(pad, pad, anchor="nw", image=self._ph)
            y = pad + h + T.px(7)
            if im is None and lines:
                cv.create_text(pad + w / 2, pad + h / 2, text=lines[0], font=fd, fill=T.ART_MUTED, width=w - 4 * pad, justify="center")
                lines = lines[1:]
            it = cv.create_text(pad, y, text=self.name_of(iid), font=ft, fill=T.TEXT, anchor="nw", width=w)      # 長檔名換行，不省略
            y = cv.bbox(it)[3] + T.px(2)
            for i, s in enumerate(lines):
                main = T.accent(self.t.key)["text"] if i == 0 and len(lines) > 1 else T.MUTED
                it = cv.create_text(pad, y, text=s, font=fd, fill=main, anchor="nw", width=w)
                y = cv.bbox(it)[3] + T.px(1)
            cv.configure(width=w + 2 * pad - 2, height=y + T.px(5))
            self.win.update_idletasks()
            tw, th = self.win.winfo_reqwidth(), self.win.winfo_reqheight()
            sw, sh = tr.winfo_screenwidth(), tr.winfo_screenheight()
            x = tr.winfo_rootx() + self.t.width + T.px(10)
            yy = tr.winfo_rooty() + box[1] + box[3] + T.px(2)        # 放在那一列下面：檔名還看得到
            if yy + th > sh - 8:
                yy = tr.winfo_rooty() + box[1] - th - T.px(2)
            self.win.wm_geometry(f"+{max(4, min(x, sw - tw - 4))}+{max(4, yy)}")
            if not self.win.winfo_viewable():
                self.win.deiconify()
            self.win.lift()
        except tk.TclError:
            self.win = None


def cover(app, d, origin, scale):
    """AI 的截圖：預覽小視窗整塊塗掉（和小圖一樣，是還沒打開的檔案）。"""
    for q in app.__dict__.get("_quicklooks", []):
        if q.shown:
            x, y = q.win.winfo_rootx() - origin[0], q.win.winfo_rooty() - origin[1]
            d.rectangle([x * scale, y * scale, (x + q.win.winfo_width()) * scale, (y + q.win.winfo_height()) * scale], fill=T.CARD)


__all__ = ["QuickLook", "cover", "get", "look_at"]
