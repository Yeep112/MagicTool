"""還沒有資料時，圖區（整頁最大的一塊）放「開始」卡片：
選資料夾、先用範例資料、一顆樣品從頭到尾、最近開過的資料夾（點一下就開）、這一頁可以讀哪些檔案。

最小視窗時一層一層省略（最近清單 → 例子 → 說明），不會切掉一半。
"""
from __future__ import annotations

import os
import tkinter as tk
from tkinter import ttk

from . import filehints as FH
from . import recent as R
from . import theme as T
from .widgets import WrapRow, iconize

N_RECENT = 5


def short_path(p, n=46):
    p = os.path.normpath(str(p))
    return p if len(p) <= n else "…" + p[-(n - 1):]


PIC_H = 120                     # 薄片圖的高度（100% 縮放）


class StartCard(tk.Frame):
    def __init__(self, host, app, key, on_folder, on_pick, on_demo, title="", hint_key=None):
        super().__init__(host, bg=T.CARD, padx=T.px(4), pady=T.px(4))
        self.host, self.app, self.key = host, app, key
        self.on_folder = on_folder
        a = T.accent(key)
        h = FH.get(hint_key or key)
        self.title = tk.Label(self, text=title or f"開始：{key}", bg=T.CARD, fg=a["text"], font=T.font(13, "bold"),
                              anchor="w")
        self.pic = tk.Label(self, bg=T.CARD, bd=0)           # v0.106.0：空白的頁面放一條「顯微鏡下的薄片」，不要整片空白
        self.title.pack(fill="x")
        self.what = tk.Label(self, text=f"⇱ 可以讀：{h.what}", bg=T.CARD, fg=T.TEXT, font=T.font(9), anchor="w",
                             justify="left")
        iconize(self.what)
        self.what.pack(fill="x", pady=(4, 0))
        self.btns = WrapRow(self, bg=T.CARD, padx=6)
        self.btns.pack(fill="x", pady=(10, 0))
        self.pick_btn = self.btns.add(FH.attach(ttk.Button(self.btns, text="⇱ 選資料夾", style=f"{key}.Accent.TButton",
                                                           command=on_pick), hint_key or key, folder=True))
        self.demo_btn = self.btns.add(ttk.Button(self.btns, text="⚗ 先用範例資料試試看", style=f"{key}.Ghost.TButton",
                                                 command=on_demo))
        self.demo_btn._tip_text = "產生一份範例資料（程式合成的，不是真的量測），先試每個功能"
        self.story_btn = ttk.Button(self, text="▶ 一顆樣品從頭到尾", style=f"{key}.Ghost.TButton", command=app.open_story)
        self.story_btn._tip_text = ("用一顆合成樣品，從 Raman、AFM、電極、蝕刻一路看到 Tc（7 步）；"
                                    "開在另一個視窗，不動你的資料")
        self.story_btn.pack(anchor="w", pady=(6, 0))
        self.rec_title = iconize(tk.Label(self, text="◷ 最近開過的資料夾（點一下就開）", bg=T.CARD, fg=T.MUTED, font=T.font(9),
                                          anchor="w"))
        self.rec_box = tk.Frame(self, bg=T.CARD)
        self.rec_btns = []
        self._example = f"例如：{h.example}" if h.example else ""
        self.example = tk.Label(self, text=self._example, bg=T.CARD, fg=T.FAINT,
                                font=T.font(8), anchor="w", justify="left")
        for lab in (self.what, self.example):
            lab._no_wrap = True                   # 換行寬度由 _fit 依卡片寬度設定
        self._level = None
        self._shown = False
        self._job = None
        self._watch_job = None
        self._fitted = None
        host.bind("<Configure>", lambda e: self._fit_soon(), add="+")

    def _picture(self, w, h):
        if getattr(self, "_pic_size", None) == (w, h):
            return
        self._pic_size = (w, h)
        try:
            from PIL import Image, ImageTk

            from . import art, skin
            im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            name = art.START.get(self.key)                   # v0.114：每一頁放自己會畫出來的那種圖（以前每一頁都是同一張）
            a = T.accent(self.key)
            pic = art.picture(name, w, h, a.get("bright") or a["main"]) if name else art.hero(w, h)
            im.paste(pic, (0, 0), skin.pil_rr(w, h, T.px(12), "#ffffff").getchannel("A"))
            self._pic_img = ImageTk.PhotoImage(im, master=self)
            self.pic.configure(image=self._pic_img)
        except Exception:                                    # noqa: BLE001 - 圖畫不出來就沒有圖
            pass

    # ---------------------------------------------------------------- 顯示
    def refresh(self):
        for b in self.rec_btns:
            b.destroy()
        self.rec_btns = []
        for p in R.items(self.app, self.key)[:N_RECENT]:
            b = ttk.Button(self.rec_box, text="  " + short_path(p), style=f"{self.key}.Small.TButton",
                           command=lambda p=p: self._open_recent(p))
            b._full = os.path.normpath(str(p))
            b._tip_text = f"打開 {p}"
            b._tip_label = "最近的資料夾"
            b.pack(fill="x", pady=1)
            self.rec_btns.append(b)
        # v0.111：可以拖放的電腦（Windows）才寫這一句；別的電腦不寫（寫了拖不進來更糟）
        drop = "也可以把檔案或資料夾直接拖進這個視窗" if getattr(self.app, "drop_ready", False) else ""
        text = "\n".join(t for t in (self._example, drop) if t)
        if str(self.example.cget("text")) != text:
            self.example.configure(text=text)
        self._level = None

    def _open_recent(self, p):
        if not os.path.isdir(p):
            self.app.status(f"找不到 {p}（搬走了、或隨身碟沒插），從清單拿掉", "warn")
            R.remove(self.app, self.key, p)
            self.refresh()
            self._fit()
            return
        self.on_folder(p)

    def show(self):
        self.refresh()
        self._shown = True
        self.place(relx=0.5, rely=0.46, anchor="center")
        self.lift()
        self._fit()
        self._watch()

    def hide(self):
        if self._shown:
            self._shown = False
            self.place_forget()
        if self._watch_job is not None:
            try:
                self.after_cancel(self._watch_job)
            except tk.TclError:
                pass
            self._watch_job = None

    def _place(self, hw, hh, w):
        """用圖區現在的大小算好位置（左上角座標），不靠相對位置自動更新（有的電腦會沒更新到）。"""
        try:
            self.update_idletasks()
            h = int(self.winfo_reqheight())
        except tk.TclError:
            return
        x = max(0, (hw - w) // 2)
        y = max(0, min(int(hh * 0.46 - h / 2), hh - h))
        self.place_configure(relx=0, rely=0, x=x, y=y, anchor="nw", width=w)

    def _watch(self):
        """顯示的時候每 0.4 秒看一次圖區大小：視窗拉大拉小時一定會重新排（有些電腦的大小改變通知會漏掉）。"""
        self._watch_job = None
        if not self._shown:
            return
        try:
            size = (int(self.host.winfo_width()), int(self.host.winfo_height()))
        except tk.TclError:
            return
        if size != self._fitted and self._job is None:
            self._fit()
        self._watch_job = self.after(400, self._watch)

    @property
    def shown(self):
        return self._shown

    def _fit_paths(self, avail):
        """最近的資料夾：路徑太長就省略前面（留最後面的資料夾名稱），按鈕不會被切掉。"""
        if not self.rec_btns:
            return
        import tkinter.font as tkfont
        try:
            spec = ttk.Style(self).lookup(str(self.rec_btns[0].cget("style")), "font") or "TkDefaultFont"
            f = tkfont.Font(root=self, font=spec)
        except tk.TclError:
            return
        avail = max(int(avail), 60)
        for b in self.rec_btns:
            full = getattr(b, "_full", "")
            text = "  " + full
            if f.measure(text) > avail:
                lo, hi = 1, len(full)                       # 二分搜尋：尾巴留最多字
                while lo < hi:
                    mid = (lo + hi + 1) // 2
                    if f.measure("  …" + full[-mid:]) <= avail:
                        lo = mid
                    else:
                        hi = mid - 1
                text = "  …" + full[-lo:]
            b.configure(text=text)

    # ---------------------------------------------------------------- 依空間省略
    def _fit_soon(self):
        if not self._shown or self._job is not None:
            return
        self._job = self.after(60, self._fit)

    def _fit(self):
        self._job = None
        if not self._shown:
            return
        try:
            hw, hh = int(self.host.winfo_width()), int(self.host.winfo_height())
        except tk.TclError:
            return
        if hw < 50 or hh < 50:
            return
        self._fitted = (hw, hh)
        w = max(T.px(200), min(hw - T.px(24), T.px(560)))
        inner = w - T.px(40)
        for lab in (self.what, self.example):
            lab.configure(wraplength=max(inner, T.px(120)))
        self._fit_paths(inner - T.px(24))
        self._place(hw, hh, w)
        has_rec = bool(self.rec_btns)

        def need(level):
            n = 0
            for wdg, lv in ((self.title, 9), (self.what, 3), (self.btns, 9), (self.story_btn, 3), (self.example, 2)):
                if lv >= level:
                    n += wdg.winfo_reqheight() + T.px(6)
            if has_rec and level <= 1:
                n += self.rec_title.winfo_reqheight() + self.rec_box.winfo_reqheight() + T.px(10)
            return n + T.px(14) + (T.px(PIC_H + 14) if level < 1 else 0)
        self.update_idletasks()
        level = next((lv for lv in (0, 1, 2, 3, 4) if need(lv) <= hh - T.px(12)), 4)
        if level == self._level:
            if level < 1:                            # v0.111：卡片寬度變了，圖也要照新的寬度重畫（以前沿用舊的，右邊兩個圓角被切掉）
                self._picture(w - T.px(8), T.px(PIC_H))
            self._place(hw, hh, w)
            return
        self._level = level
        for wdg in (self.pic, self.what, self.story_btn, self.rec_title, self.rec_box, self.example):
            wdg.pack_forget()
        if level < 1:                                # 放得下才有圖
            self._picture(w - T.px(8), T.px(PIC_H))
            self.pic.pack(fill="x", pady=(0, T.px(14)), before=self.title)
        if level <= 3:
            self.what.pack(fill="x", pady=(4, 0), after=self.title)
            self.story_btn.pack(anchor="w", pady=(6, 0), after=self.btns)
        if level <= 1 and has_rec:
            self.rec_title.pack(fill="x", pady=(12, 2))
            self.rec_box.pack(fill="x")
        if level <= 2 and self.example.cget("text"):
            self.example.pack(fill="x", pady=(8, 0))
        self._place(hw, hh, w)                       # 內容變了（高度不一樣）：位置再算一次
