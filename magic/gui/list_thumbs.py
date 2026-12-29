"""清單前面的小圖（v0.114.0）：讀檔、畫圖都在背景，只做畫面上看得到的那幾列。

用法（在建好 Treeview、設好欄位之後）：
    self.thumbs = ListThumbs(app, tree, "PPMS", make)      # make(iid) → PIL 圖；在背景執行緒叫，不能碰 Tk
    tree.insert("", "end", iid=…, image=self.thumbs.blank(), …)
    self.thumbs.changed()                                   # 清單換過之後叫一次

不拖慢軟體的做法：
  · 一次只有一個背景工作，一個檔一個檔做；清單換了、離開這一頁就停
  · 太大的檔（> BIG）不為了小圖去讀，等你打開它之後再補；資料夾很慢（一個檔讀超過 SLOW 秒、連續兩次）就先停，REST 秒後再試一次；還是慢就不再讀
  · 做好的圖記在記憶體裡（最多 KEEP 張），關掉就沒有，不寫到硬碟、不傳到別的地方
  · 省電（舊電腦）模式、設定裡關掉、欄位很窄時都不顯示
"""
from __future__ import annotations

import os
import time
import tkinter as tk
from collections import OrderedDict
from tkinter import ttk

from . import theme as T

BIG = 4_000_000                    # 比這個大的檔不為了小圖讀
SLOW = 1.5                         # 一個檔讀這麼久 = 這個資料夾很慢（網路硬碟）
REST = 20.0                        # 停下來之後過幾秒再試一次（也可能只是電腦剛好在忙）
KEEP = 600
AGAIN = 20.0                       # 檔案變了：同一個檔至少隔這麼久才重畫小圖（邊量邊看時不要一直讀）
W0, H0 = 44, 20                    # 小圖的大小（100% 縮放時）
_MADE = OrderedDict()              # 做好的 PIL 圖：每一頁共用（key 有檔案的修改時間，改過就重做）


def colors():
    """小圖的底色、四個角的顏色。深色外觀：底比卡片亮一點，才看得出是一張小圖。"""
    return (T.mix_color(T.CARD, "#ffffff", 0.07) if T.DARK else T.INK_ART), T.CARD


def line_color(key):
    """線的顏色：這一頁的主色調亮，深色底上看得清楚。"""
    a = T.accent(key)
    return T.mix_color(a.get("bright") or a["main"], "#ffffff", 0.18)


def style_for(key, row=None, name="Thumb", pad=3):
    """有小圖的表格樣式（和那一頁的一樣，前面不留展開用的箭頭）→ 樣式名稱。row = 一列多高（100% 縮放時）。"""
    st = ttk.Style()
    name = f"{name}.{key}.Treeview"
    st.layout(f"{name}.Item", [("Treeitem.padding", {"sticky": "nswe", "children": [
        ("Treeitem.image", {"side": "left", "sticky": ""}), ("Treeitem.text", {"side": "left", "sticky": ""})]})])
    st.configure(f"{name}.Item", padding=(T.px(pad), 0, 0, 0))
    st.configure(name, rowheight=T.px(row or 26))
    return name


def refresh_all(app):
    """設定裡開 / 關小圖之後：全部的清單照新的設定（已經關掉的視窗、重建過的頁面順便拿掉）。"""
    alive = []
    for t in app.__dict__.get("_list_thumbs", []):
        try:
            if t.tree.winfo_exists():
                t.show(True)                                 # 關掉的話 show 會自己收起來
                alive.append(t)
        except tk.TclError:
            pass
    app._list_thumbs = alive


def cover(app, im, origin, scale=1.0):
    """拍好的視窗畫面 → 把每個清單的小圖塗掉（AI 連線的截圖用）。
    小圖是「還沒打開的檔案」的內容，AI 只該看到使用者打開的那一個 → 從圖上直接蓋掉，不是叫它不要看。
    origin = 圖的左上角在螢幕上的位置；scale = 圖的 pixel ÷ 螢幕的 pixel。出錯就往外丟：蓋不掉就不要給。"""
    from PIL import ImageDraw
    d = ImageDraw.Draw(im)
    for t in app.__dict__.get("_list_thumbs", []):
        if not t._shown or not t.tree.winfo_exists() or not t.tree.winfo_viewable():
            continue
        x, y = t.tree.winfo_rootx() - origin[0], t.tree.winfo_rooty() - origin[1]
        box = [x * scale, y * scale, (x + t.col + T.px(2)) * scale, (y + t.tree.winfo_height()) * scale]
        d.rectangle(box, fill=T.CARD)
    from . import quicklook
    quicklook.cover(app, d, origin, scale)
    from . import datafind
    datafind.cover(app, d, origin, scale)
    home = getattr(app, "home", None)                        # 首頁「接著上次」的圖
    if home is not None and home.shown:
        home.cover(d, origin, scale)
    return im


class ListThumbs:
    def __init__(self, app, tree, key, make, sig=None, size=(W0, H0), row=None, local=False):
        """local = 不用讀檔（從記憶體裡的紀錄直接畫），不受檔案大小、省電模式限制。"""
        self.app, self.tree, self.key, self.make, self.sig, self.local = app, tree, key, make, sig or self._file_sig, local
        self.w, self.h = T.px(size[0]), T.px(size[1])
        self._gen = 0
        self._job = None
        self._busy = False
        self._again = False                     # 正在畫的時候又有人叫（捲動、排好版面）：畫完再看一次
        self._slow = 0
        self._rested = False
        self._photos = {}                       # iid → (key, PhotoImage)：畫面上在用的
        self._when = {}                         # iid → (修改時間, 什麼時候畫的)
        self._stale = set()                     # 要重畫的
        self._skip = set()                      # 太大、讀不懂的：不要一直重試（打開過之後 redo 會再試）
        self._blank = None
        self._shown = None
        app.__dict__.setdefault("_list_thumbs", []).append(self)      # 設定裡的開關：一次開／關全部
        tree.configure(style=style_for(key, row))
        self.col = self.w + T.px(8)
        tree.heading("#0", text="")
        tree.column("#0", width=self.col, minwidth=self.col, stretch=False, anchor="w")
        self.show(self.wanted())
        self._hooked = False
        tree.bind("<Map>", lambda e: (self._hook_scroll(), self.soon()), add="+")
        tree.bind("<Configure>", lambda e: self.soon(), add="+")
        for ev in ("<MouseWheel>", "<Button-4>", "<Button-5>", "<KeyRelease>", "<ButtonRelease-1>"):
            tree.bind(ev, lambda e: self.soon(), add="+")

    def _hook_scroll(self):
        """v0.116：拖捲軸、程式捲動清單時也補畫新露出來的列（以前只有滾輪、按鍵才會補，拖捲軸會看到一排空的）。"""
        if self._hooked:
            return
        self._hooked = True
        t = self.tree
        old = str(t.cget("yscrollcommand"))

        def setter(lo, hi):
            if old:
                t.tk.call(old, lo, hi)
            self.soon()
        t.configure(yscrollcommand=setter)

    # ------------------------------------------------------------------ 要不要顯示
    def wanted(self):
        if self.app.state.get("list_thumbs", True) is False:
            return False
        return self.local or not getattr(self.app, "low_power", False)

    def show(self, on):
        """打開 / 收起小圖那一欄（欄位太窄時收起來，位置讓給檔名）。"""
        on = bool(on) and self.wanted()
        if on == self._shown:
            return False
        self._shown = on
        self.tree.configure(show="tree headings" if on else "headings")
        if on:
            self.soon()
        return True

    @property
    def width(self):
        return self.col if self._shown else 0

    # ------------------------------------------------------------------ 圖
    @staticmethod
    def _file_sig(iid):
        try:
            st = os.stat(iid)
            return (st.st_mtime_ns, st.st_size)
        except OSError:
            return None

    def _photo(self, im):
        from PIL import ImageTk
        return ImageTk.PhotoImage(im, master=self.tree)

    def blank(self):
        """還沒畫好時的底：每一列共用一張。"""
        if self._blank is None:
            from ..core import thumbs as TH
            ink, on = colors()
            self._blank = self._photo(TH.blank(self.w, self.h, ink, on))
        return self._blank

    def image(self, iid):
        """這一列現在該放哪張圖（做好的就用做好的，沒有就是底）。清單重新填的時候用，不會閃一下。"""
        p = self._photos.get(iid)
        return p[1] if p else self.blank()

    # ------------------------------------------------------------------ 看得到哪幾列
    def visible(self):
        t = self.tree
        h, out, y, last = t.winfo_height(), [], 1, None
        while y < h and len(out) < 80:
            iid = t.identify_row(y)
            if iid and iid != last:
                out.append(iid)
                last = iid
            y += max(8, self.h // 2)
        return out

    def changed(self, when=None):
        """清單換過了：不在清單上的圖丟掉，看得到的重新排。
        when = {iid: 修改時間}：正在量的檔一直變長，小圖跟著換，但同一個檔 AGAIN 秒內只重畫一次。"""
        now = time.monotonic()
        for i, w in (when or {}).items():
            old = self._when.get(i)
            if old is None:
                self._when[i] = (w, now)
            elif old[0] != w and i in self._photos and now - old[1] > AGAIN:
                self._when[i] = (w, now)
                self._stale.add(i)
        self._gen += 1
        self._slow, self._rested = 0, False
        self._skip.clear()
        t = self.tree
        self._photos = {i: p for i, p in self._photos.items() if t.exists(i)}
        self.soon()

    def soon(self, ms=140):
        if self._job is None and self._shown:
            try:
                self._job = self.tree.after(ms, self._start)
            except tk.TclError:
                self._job = None

    def _start(self):
        self._job = None
        if self._busy:                                       # v0.125：以前直接略過，正在畫的時候捲動，新露出來的列就一直空著
            self._again = True
            return
        if not self._shown or getattr(self.app, "dead", False):
            return
        try:
            if not self.tree.winfo_ismapped():
                return
            rows = self.visible()
        except tk.TclError:
            return
        todo = [i for i in rows if (i not in self._photos or i in self._stale) and i not in self._skip]
        if not todo or self._slow >= 2:
            return
        self._busy = True
        self._stale.difference_update(todo)
        gen = self._gen
        base = (self.key, self.w, self.h, line_color(self.key)) + colors()

        redo = [i for i in todo if i in self._photos]
        from ..core import gilshare

        def work():
            got, left = [], set(redo)
            try:
                for iid in todo:
                    gilshare.give_way()                      # 主執行緒在畫圖：等它畫完（小圖不急）
                    if gen != self._gen or getattr(self.app, "dead", False):
                        break
                    left.discard(iid)
                    s = self.sig(iid)
                    k = base + (iid, s)
                    im = _MADE.get(k)
                    if im is None and s is not None:
                        t0 = time.perf_counter()
                        im = self._make(iid, s)
                        if time.perf_counter() - t0 > SLOW and not self.local:      # 不讀檔的（樣品）慢只是電腦在忙
                            self._slow += 1
                            if self._slow >= 2:
                                break
                        else:
                            self._slow = 0                   # v0.125：要「連續」兩次；以前累計兩次就停，電腦忙的時候小圖永遠補不齊
                        if im is not None:
                            _MADE[k] = im
                            while len(_MADE) > KEEP:
                                _MADE.popitem(last=False)
                        time.sleep(0.004)                    # 讓一下：畫面、使用者按的東西先做
                    if im is not None:
                        got.append((iid, k, im))
                    else:
                        self._skip.add(iid)
                    if len(got) >= 6:
                        self.app.post(("call", lambda g=got: self._put(gen, g)))
                        got = []
            finally:
                self.app.post(("call", lambda g=got: self._finish(gen, g, left)))
        self.app.submit(work)

    def _make(self, iid, s):
        if not self.local and s and s[1] > BIG and not self._loaded(iid):
            return None
        try:
            return self.make(iid)
        except Exception:                                    # noqa: BLE001（讀不懂的檔：留著底，不打擾）
            return None

    def _loaded(self, iid):
        """這個檔已經打開過（讀檔快取裡有）→ 不用再讀一次，大檔也可以畫。"""
        try:
            from .. import readers as RD
            return RD._key(iid) in RD._CACHE
        except Exception:                                    # noqa: BLE001
            return False

    def _put(self, gen, got):
        try:
            for iid, k, im in got:
                if self.tree.exists(iid):
                    ph = self._photo(im)
                    self._photos[iid] = (k, ph)
                    self.tree.item(iid, image=ph)
        except tk.TclError:
            pass

    def _finish(self, gen, got, left=()):
        self._busy = False
        self._stale.update(left)                             # 做到一半停下來：還沒重畫的下次再做
        self._put(gen, got)
        if self._slow >= 2 and not self._rested:             # 只再試一次：真的是很慢的網路硬碟就不要一直讀
            self._rested = True
            try:
                self.tree.after(int(REST * 1000), self._rest)
            except tk.TclError:
                pass
        again, self._again = self._again, False
        if gen != self._gen or again:
            self.soon(20)                                    # 做到一半清單換了、捲動了：接著做新的

    def _rest(self):
        self._slow = 0
        self.soon(20)

    # ------------------------------------------------------------------ 檔名太長：省略中間、留住尾巴
    def names(self, col, full, keep=0.45):
        """「col」那一欄顯示的字照寬度省略中間（full(iid) = 完整的字）；停在上面看得到完整的。"""
        self._names, self._keep = (col, full), keep
        self._names_w = 0
        t = self.tree

        def tip(e):
            iid = t.identify_row(e.y)
            whole = full(iid) if iid else ""
            t._tip_text = whole if whole and t.set(iid, col) != whole else ""
        t.bind("<Motion>", tip, add="+")
        t.bind("<Configure>", lambda e: t.after_idle(self.fit_names), add="+")

    def fit_names(self, force=False):
        try:
            col, full = self._names
            w = int(self.tree.column(col, "width"))
            if w == self._names_w and not force:
                return
            self._names_w = w
            if getattr(self, "_measure", None) is None:
                from tkinter import font as tkfont

                from ..core.panes import char_measure
                self._name_f = tkfont.Font(root=self.tree, font=ttk.Style().lookup(str(self.tree.cget("style")), "font") or T.font(10))
                self._measure = char_measure(self._name_f.measure)
            from ..core.panes import fit_middle
            for iid in self.tree.get_children():
                show = fit_middle(self._measure, full(iid), w - T.px(10), self._keep)
                if self.tree.set(iid, col) != show:
                    self.tree.set(iid, col, show)
        except tk.TclError:
            pass

    def redo(self, iid):
        """這一列剛打開（大檔現在讀過了）或內容改過：再畫一次（畫好之前先留著舊的，不會閃）。"""
        self._skip.discard(iid)
        self._stale.add(iid)
        self.soon()

    def opened(self, paths):
        """使用者打開了這些檔：以前因為太大沒有畫的，現在補上。"""
        for p in paths:
            if p in self._skip:
                self.redo(p)
