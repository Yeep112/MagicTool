"""簡單模式圖上面那一塊：「一句話說結論」＋「這張圖怎麼看」（v0.105.0）。整塊一張畫布，點哪裡都能打開 / 收起詳細數字。"""
from __future__ import annotations

import tkinter as tk

from . import skin as K
from . import theme as T
from .canvas_rows import _CanvasRow


NO_HEAD = "，。、；：！？）」』%％…"                         # 不能放在一行的開頭


def wrap_cjk(measure, text, width):
    """中英文混排換行：中文字之間都可以換，英文字、數字和單位不拆開，標點不放在行首。
    （Tk 自己只在空格換行：「攝氏 −270 度」會從空格斷開，前一行留下一大塊空白。）"""
    import re
    toks = re.findall(r"[\x21-\u02ff\u0370-\u03ff\u2070-\u209f\u2212\u00d7]+(?: [\x21-\u02ff\u2070-\u209f\u2212\u00d7]+)*|\s+|.", text)
    out, line = [], ""
    for t in toks:
        if line and measure(line + t) > width and t[0] not in NO_HEAD:
            out.append(line.rstrip())
            line = t.lstrip()
        else:
            line += t
    return "\n".join(out + [line.rstrip()])


class AnswerBand(_CanvasRow):
    def __init__(self, parent, key, on_click):
        super().__init__(parent, bg=T.CARD, height=10, width=1)
        self.key, self.on_click = key, on_click
        self.answer = self.about = self.more = ""
        self.warn = 0
        self.hot = False
        self._tip_text = "點一下打開 / 收起詳細數字"
        self.bind("<Button-1>", lambda e: self.on_click())
        self.bind("<Enter>", lambda e: self._hover(True), add="+")
        self.bind("<Leave>", lambda e: self._hover(False), add="+")

    def _hover(self, on):
        on = on and bool(self.more)                          # 點了沒作用的時候不變色
        if on != self.hot:
            self.hot = on
            self.redraw()

    note = None

    def set(self, answer, about, warn=0, open_=False, more=None, note=None, tip=None):
        """more = 右下角那幾個字（沒給 = 詳細數字；空的 = 不顯示、點了沒作用）；note = 提醒的寫法（沒給 = 「N 則提醒」）。"""
        new = (answer, about, int(warn), ("▾ 收起數字" if open_ else "▸ 詳細數字") if more is None else more, note)
        if tip is not None:
            self._tip_text = tip
        if new != (self.answer, self.about, self.warn, self.more, self.note):
            self.answer, self.about, self.warn, self.more, self.note = new
            self.redraw()

    def redraw(self):
        try:
            w = self.winfo_width()
        except tk.TclError:
            return
        if w <= 1:
            return
        self.delete("all")
        a = T.accent(self.key)
        px, pad = T.px, T.px(16)
        bg = self.create_image(0, 0, anchor="nw")
        big = self._font(15, "bold")
        if big.measure(self.answer) > w - 2 * pad:           # 大字放不下一行：小一級（不要第二行只剩兩個字）
            big = self._font(13 if w >= px(340) else 11, "bold")   # Flake 右欄很窄：再小一點，不然一句話要三行
        fm = self._font(9, "bold")
        foot = [(self.more, a["text"])] if self.more else []
        if self.warn:
            foot.insert(0, (f"⚠ {self.note or f'{self.warn} 則提醒'}", T.WARNING))
        fw = sum(fm.measure(t) + px(14) for t, _c in foot)
        y = px(11)
        if self.answer:
            i = self.create_text(pad, y, anchor="nw", font=big, fill=a["text"],
                                 text=wrap_cjk(big.measure, self.answer, max(w - 2 * pad, 60)))
            y = self.bbox(i)[3] + px(4)
        side = bool(self.about) and w - 2 * pad - fw >= px(220)                     # 夠寬：「詳細數字」放在說明的右邊；窄的話放下一行
        bottom = y - px(2)
        if self.about:
            i = self.create_text(pad, y, font=self._font(9), fill=T.TEXT if not self.answer else T.MUTED, anchor="nw",
                                 text=wrap_cjk(self._font(9).measure, self.about, max(w - 2 * pad - (fw if side else 0), 60)))
            bottom = self.bbox(i)[3]
        fy = bottom if side else bottom + px(4)
        x = w - pad
        for t, c in reversed(foot):
            j = self.create_text(x, fy, text=t, font=fm, fill=c, anchor="se" if side else "ne")
            x = self.bbox(j)[0] - px(14)
            bottom = max(bottom, self.bbox(j)[3])
        h = int(bottom + px(10))
        K.rr_set(self, bg, w, h, T.mix_color(a["soft"], a["main"], 0.10) if self.hot else a["soft"], r=px(10))
        if int(float(self.cget("height"))) != h:
            self.configure(height=h)
