"""Flake 定位頁的畫布：設計圖座標（µm，y 向上），可以放大縮小、平移，OM 照片依對位疊在下面。

‧ 滾輪：以游標為中心縮放；中鍵或右鍵拖曳：平移（「✥ 平移」工具時左鍵也可以）
‧ 圖層：draw_layers 由頁面提供（每次重畫時呼叫），畫布只負責座標轉換、照片、把手、游標座標
‧ 放大鏡：點對位點時，左上角顯示游標附近放大 8 倍的照片與十字線
"""
from __future__ import annotations

import math
import sys
import tkinter as tk

import numpy as np

from . import theme as T


def lighten(c, t):
    return T.mix_color("#ffffff", c, t)


class LayoutCanvas(tk.Frame):
    def __init__(self, parent, on_click=None, on_drag=None, on_release=None, on_motion=None, on_double=None,
                 bg=None, on_right=None):
        bg = bg or T.CANVAS                           # v0.40：跟著外觀
        super().__init__(parent, bg=bg)
        self.cv = tk.Canvas(self, bg=bg, highlightthickness=0, bd=0, cursor="crosshair")
        self.cv.pack(fill="both", expand=True)
        self.s = 1.0                 # pixel / µm
        self.ox = 0.0
        self.oy = 0.0
        self.bg = bg
        self._cmap = {}
        self._dark = self.is_dark()
        self.photos = []             # [{img (PIL), aff (Affine pixel→µm), visible, alpha}]
        self.layers_fn = None        # fn(canvas) → 畫設計圖
        self.overlay_fn = None       # fn(canvas) → 畫把手、選取框
        self.on_click, self.on_drag, self.on_release = on_click, on_drag, on_release
        self.on_motion, self.on_double = on_motion, on_double
        self.on_right = on_right     # 右鍵按一下（沒有拖；拖 = 平移）→ fn(event, x, y)
        self._right_btn = "2" if sys.platform == "darwin" else "3"      # macOS 的右鍵是 Button-2
        self._tk_imgs = []
        self._job = None
        self._content = True         # v0.44：下一次重畫設計有沒有可能改過（平移、縮放 = 沒改：形狀用快取）
        self.content_dirty = True    # 這一次重畫（給 layers_fn 看）
        self.serial = 0              # 第幾次重畫
        # v0.44 拖曳時只重畫會動的：整個重畫時先畫不會動的（照片、設計圖），放一個看不到的記號，之後畫會動的（dyn_fn）
        # 和選取框、把手（overlay_fn）。拖曳中（light=True）只刪掉記號之後的東西重畫。
        self.dyn_fn = None
        self._dyn_mark = None
        self._full_view = None
        self._need_full = True
        self._n_static_imgs = 0
        # v0.47 縮放先直接放大縮小畫面上的東西，但「圖」（照片、填色、很多範本合成的那張）不會跟著縮放 → 以前會疊影。
        # 現在縮放中：填色的圖先藏起來、外框暫時填實心淡色（zoom_fills：tag → 顏色）；照片用最快的方式重畫一張
        self.zoom_fills = {}
        self._zooming = False
        self._zoom_imgs = []
        self._photo_idle = None
        self._pan = None
        self._loupe = None
        self.loupe_on = False
        self.pan_tool = False
        self.coord_var = tk.StringVar(value="")
        self._fitted = False
        self.hist = []               # v0.38 視角記錄：[(中心 x, 中心 y, 比例)]；◀ ▶ 跳回上一個 / 下一個
        self.hist_i = -1
        self._hist_job = None
        self._hist_nav = False
        cv = self.cv
        self._pending_fit = None
        cv.bind("<Configure>", self._on_configure)
        cv.bind("<ButtonPress-1>", self._b1)
        cv.bind("<B1-Motion>", self._b1m)
        cv.bind("<ButtonRelease-1>", self._b1r)
        cv.bind("<Double-Button-1>", self._dbl)
        for b in ("2", "3"):
            cv.bind(f"<ButtonPress-{b}>", self._pan_start)
            cv.bind(f"<B{b}-Motion>", self._pan_move)
            cv.bind(f"<ButtonRelease-{b}>", self._pan_end)
        cv.bind("<Motion>", self._motion)
        cv.bind("<Leave>", lambda e: self._hide_loupe())
        from .zoom import wheel_under_pointer
        wheel_under_pointer(cv, self._wheel)          # 滾輪（或 Ctrl + 滾輪）縮放：滑鼠指著就有效，不用先點一下

    def _on_configure(self, e):
        wh = (max(int(e.width), 2), max(int(e.height), 2))
        self._wh = wh                                               # v0.44：記下大小（重畫時每個形狀都要問，問 Tk 很慢）
        if self._pending_fit is not None and e.width >= 40 and e.height >= 40:
            box, margin = self._pending_fit
            self.after_idle(lambda: self.fit(box, margin))
            return
        if self._job is None and self._full_view == (self.s, self.ox, self.oy, wh):
            return              # v0.54：切回這一頁（大小、視角都沒變）：畫好的還在，不用整個重畫（切換頁面比較快）
        self.redraw_soon(content=False)

    # ------------------------------------------------------------------ 座標
    def w2s(self, x, y):
        return self.ox + x * self.s, self.oy - y * self.s

    def s2w(self, u, v):
        return (u - self.ox) / self.s, (self.oy - v) / self.s

    def pts2s(self, pts):
        a = np.asarray(pts, float).reshape(-1, 2)
        out = np.empty_like(a)
        out[:, 0] = self.ox + a[:, 0] * self.s
        out[:, 1] = self.oy - a[:, 1] * self.s
        return out

    def view_box(self):
        w, h = self.size()
        x0, y1 = self.s2w(0, 0)
        x1, y0 = self.s2w(w, h)
        return x0, y0, x1, y1

    def size(self):
        wh = getattr(self, "_wh", None)
        if wh is not None:
            return wh
        return max(self.cv.winfo_width(), 2), max(self.cv.winfo_height(), 2)

    def fit(self, box, margin=0.08):
        """讓 (x0, y0, x1, y1) 整個看得到。"""
        if not box:
            return
        x0, y0, x1, y1 = box
        w, h = self.size()
        if w < 40 or h < 40:                     # 還沒顯示（頁面還沒切過來）：等有大小再對
            self._pending_fit = (box, margin)
            return
        self._pending_fit = None
        bw, bh = max(x1 - x0, 1e-3), max(y1 - y0, 1e-3)
        self.s = min(w / bw, h / bh) * (1 - 2 * margin)
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        self.ox = w / 2 - cx * self.s
        self.oy = h / 2 + cy * self.s
        self._fitted = True
        self.redraw(content=False)

    def center_on(self, x, y, scale=None):
        if scale:
            self.s = scale
        w, h = self.size()
        self.ox = w / 2 - x * self.s
        self.oy = h / 2 + y * self.s
        self.redraw(content=False)

    def zoom_at(self, u, v, f):
        """v0.44：先把畫面上的東西直接放大縮小（馬上看到），停一下再整個重畫（連續滾的時候不會每一格都重畫）。"""
        x, y = self.s2w(u, v)
        s0 = self.s
        self.s = min(max(self.s * f, 1e-4), 2e4)
        self.ox = u - x * self.s
        self.oy = v + y * self.s
        k = self.s / s0
        try:
            self.cv.scale("all", u, v, k, k)
            self._zoom_preview()
        except tk.TclError:
            pass
        # 滾輪停下來 90 ms 才整個重畫（以前滾到一半也會整個重畫：大視窗一次要好幾百 ms，滾起來卡）
        self._need_full = True
        if self._job is not None:
            try:
                self.after_cancel(self._job)
            except tk.TclError:
                pass
        self._job = self.after(90, self._redraw_job)

    ZOOM_HIDE = ("fills", "tplimg", "scalebar")

    def _zoom_preview(self):
        """v0.47：縮放中不能跟著縮放的東西：填色的圖、範本合成圖、比例尺 → 藏起來；外框暫時填淡色；照片下一個空檔快速重畫。"""
        cv = self.cv
        if not self._zooming:
            self._zooming = True
            for tag in self.ZOOM_HIDE:
                cv.itemconfigure(tag, state="hidden")
            has_photo = bool(cv.find_withtag("photo"))
            aqua = sys.platform == "darwin"
            if not (has_photo and aqua):                  # 有照片：用網點（看得到底下的照片）；Mac 沒有網點 → 只留外框
                st = "gray50" if has_photo else ""
                for tag, col in self.zoom_fills.items():
                    cv.itemconfigure(tag, fill=col, stipple=st)
        if self._photo_idle is None and cv.find_withtag("photo"):
            self._photo_idle = self.after_idle(self._zoom_photos)

    def _zoom_photos(self):
        self._photo_idle = None
        if not self._zooming:
            return
        cv = self.cv
        try:
            cv.delete("photo")
            self._zoom_imgs = []
            self._draw_photos(fast=True)
            if cv.find_withtag("photo"):
                cv.tag_lower("photo")
        except Exception:
            pass

    def _wheel(self, e):
        num = getattr(e, "num", None)
        if num in (4, 5):                              # Linux
            self.zoom_at(e.x, e.y, 1.25 if num == 4 else 0.8)
            return
        d = getattr(e, "delta", 0)
        if not d:
            return
        steps = d / 120.0 if abs(d) >= 120 else (1 if d > 0 else -1) * 0.5
        self.zoom_at(e.x, e.y, 1.2 ** steps)

    def _pan_start(self, e):
        self._pan = (e.x, e.y, self.ox, self.oy)
        self._pan_moved = False
        self.cv.configure(cursor="fleur")

    def _pan_move(self, e):
        """v0.44：平移時直接把畫面上的東西搬過去（馬上跟手），每 60 ms 才整個重畫一次（補上新露出來的照片）。"""
        if self._pan:
            x, y, ox, oy = self._pan
            if abs(e.x - x) + abs(e.y - y) >= 4:
                self._pan_moved = True
            nx, ny = ox + (e.x - x), oy + (e.y - y)
            ddx, ddy = nx - self.ox, ny - self.oy
            self.ox, self.oy = nx, ny
            if ddx or ddy:
                try:
                    self.cv.move("all", ddx, ddy)
                except tk.TclError:
                    pass
            self.redraw_soon(60, content=False)

    def _pan_end(self, e):
        click = self._pan is not None and not getattr(self, "_pan_moved", False)
        if self._pan is not None and getattr(self, "_pan_moved", False):
            self.redraw(content=False)                   # 放開：馬上補齊
        self._pan = None
        self.cv.configure(cursor="fleur" if self.pan_tool else "crosshair")
        if click and self.on_right and str(getattr(e, "num", "")) == self._right_btn and not self.pan_tool:
            self.on_right(e, *self.s2w(e.x, e.y))

    # ------------------------------------------------------------------ 滑鼠
    def _b1(self, e):
        self.cv.focus_set()
        if self.pan_tool:
            return self._pan_start(e)
        if self.on_click:
            self.on_click(e, *self.s2w(e.x, e.y))

    def _b1m(self, e):
        if self.pan_tool:
            return self._pan_move(e)
        if self.on_drag:
            self.on_drag(e, *self.s2w(e.x, e.y))

    def _b1r(self, e):
        if self.pan_tool:
            return self._pan_end(e)
        if self.on_release:
            self.on_release(e, *self.s2w(e.x, e.y))

    def _dbl(self, e):
        if self.on_double and not self.pan_tool:
            self.on_double(e, *self.s2w(e.x, e.y))

    def _motion(self, e):
        x, y = self.s2w(e.x, e.y)
        self.coord_var.set(f"x {x:,.3f}　y {y:,.3f} µm")
        if self.on_motion:
            self.on_motion(e, x, y)
        if self.loupe_on:
            self._show_loupe(e.x, e.y)

    # ------------------------------------------------------------------ 畫
    def redraw_soon(self, ms=15, content=True, light=False):
        """content=False：只有視角變了（平移、縮放），設計沒改 → 形狀可以用上一次算好的。
        light=True（v0.44）：只有會動的東西（拖曳中的形狀、選取框、框選的框）變了 → 只重畫記號之後的那些。"""
        if content and not light:
            self._content = True
        if not light:
            self._need_full = True
        if self._job is None:
            self._job = self.after(ms, self._redraw_job)

    def _redraw_job(self):
        self._job = None
        self.redraw(content=False, light=not self._need_full)

    def flush(self):
        """排好的重畫現在就做（照排的時候的種類：只重畫會動的 / 整個）。→ 有沒有做。"""
        if self._job is None:
            return False
        try:
            self.after_cancel(self._job)
        except tk.TclError:
            pass
        self._redraw_job()
        return True

    def redraw(self, content=True, light=False):
        if self._job is not None:
            try:
                self.after_cancel(self._job)
            except tk.TclError:
                pass
        self._job = None
        cv = self.cv
        view = (self.s, self.ox, self.oy, self.size())
        if light and not self._need_full and self._dyn_mark is not None and view == self._full_view:
            try:
                items = cv.find_all()
                k = items.index(self._dyn_mark)
            except (ValueError, tk.TclError):
                k = None
            if k is not None:
                if k + 1 < len(items):
                    cv.delete(*items[k + 1:])
                del self._tk_imgs[self._n_static_imgs:]
                self._draw_dynamic()
                return
        self.content_dirty = bool(content or self._content)
        self._content = False
        self._need_full = False
        self._full_view = view
        self.serial += 1
        cv.delete("all")
        self._tk_imgs = []
        self._zooming = False                     # v0.47：縮放的暫時樣子結束
        self._zoom_imgs = []
        self.zoom_fills = {}
        if self._photo_idle is not None:
            try:
                self.after_cancel(self._photo_idle)
            except tk.TclError:
                pass
            self._photo_idle = None
        self._loupe = None
        try:
            self._draw_photos()
        except Exception:
            pass
        if self.layers_fn:
            self.layers_fn(self)
        self._dyn_mark = cv.create_line(0, 0, 0, 0, state="hidden", tags=("dynmark",))
        self._n_static_imgs = len(self._tk_imgs)
        self._draw_dynamic()

    def _draw_dynamic(self):
        if self.dyn_fn:
            self.dyn_fn(self)
        if self.overlay_fn:
            self.overlay_fn(self)
        self._draw_scalebar()
        self._hist_soon()

    # ------------------------------------------------------------------ v0.38 視角上一步 / 下一步
    def view_state(self):
        w, h = self.size()
        cx, cy = self.s2w(w / 2, h / 2)
        return cx, cy, self.s

    def _same_view(self, a, b):
        if a is None or b is None:
            return False
        tol = 3.0 / max(a[2], 1e-12)                     # 中心差不到 3 pixel、比例差不到 1% = 同一個視角
        return abs(a[0] - b[0]) <= tol and abs(a[1] - b[1]) <= tol and abs(a[2] / b[2] - 1) < 0.01

    def _hist_soon(self, ms=500):
        """畫面停下來 0.5 秒才記（滾輪、拖曳的中間不記）。"""
        if self._hist_job is not None:
            try:
                self.after_cancel(self._hist_job)
            except tk.TclError:
                pass
        try:
            self._hist_job = self.after(ms, self.record_view)
        except tk.TclError:
            self._hist_job = None

    def record_view(self):
        self._hist_job = None
        w, h = self.size()
        if w < 40 or h < 40:
            return False
        v = self.view_state()
        if self._hist_nav:
            self._hist_nav = False
            return False
        cur = self.hist[self.hist_i] if 0 <= self.hist_i < len(self.hist) else None
        if self._same_view(v, cur):
            return False
        del self.hist[self.hist_i + 1:]
        self.hist.append(v)
        del self.hist[:-60]
        self.hist_i = len(self.hist) - 1
        return True

    def can_back(self):
        return self.hist_i > 0

    def can_forward(self):
        return self.hist_i < len(self.hist) - 1

    def _flush_hist(self):
        """還沒記的這個視角先記下來（不然按 ◀ 回不到現在這裡）。"""
        if self._hist_job is not None:
            try:
                self.after_cancel(self._hist_job)
            except tk.TclError:
                pass
            self.record_view()

    def _go_hist(self, i):
        if not (0 <= i < len(self.hist)):
            return False
        self.hist_i = i
        cx, cy, s = self.hist[i]
        self._hist_nav = True
        self.center_on(cx, cy, s)
        return True

    def view_back(self):
        self._flush_hist()
        return self._go_hist(self.hist_i - 1)

    def view_forward(self):
        self._flush_hist()
        return self._go_hist(self.hist_i + 1)

    FAST_BIG = 1_200_000          # v0.53：畫布超過這麼多 pixel（4K 螢幕）→ 縮放中的照片用一半解析度、合成一張

    def _draw_photos(self, fast=False):
        """fast（v0.47 縮放中）：最近鄰取樣、不存快取、圖放在 _zoom_imgs（整個重畫時丟掉）。
        v0.53：fast 時所有照片先合成一張（大螢幕再用一半解析度）才轉成 Tk 的圖：好幾張高解析照片疊在一起時，
        每一格只轉一次（以前每張都轉一次，4K 螢幕放大縮小會卡）。"""
        if fast:
            try:
                if self._draw_photos_fast():
                    return
            except Exception:                                   # noqa: BLE001 - 快速版失敗就用原本的畫法
                pass
        self._draw_photos_each(fast)

    def _photo_jobs(self, q=1):
        """每張要畫的照片 → [(src RGBA, 輸出大小, 轉換係數, 貼上位置, alpha)]；q = 輸出縮小幾倍。"""
        from PIL import ImageEnhance
        w, h = self.size()
        out = []
        for ph in self.photos:
            if not ph.get("visible", True) or ph.get("img") is None or ph.get("aff") is None:
                continue
            img = ph["img"]
            M = ph["aff"].inverse().M
            a = M[0, 0] / self.s
            b = -M[0, 1] / self.s
            c = M[0, 0] * (-self.ox / self.s) + M[0, 1] * (self.oy / self.s) + M[0, 2]
            d = M[1, 0] / self.s
            e = -M[1, 1] / self.s
            f = M[1, 0] * (-self.ox / self.s) + M[1, 1] * (self.oy / self.s) + M[1, 2]
            corners = ph["aff"](np.array([(0, 0), (img.width, 0), (0, img.height), (img.width, img.height)], float))
            sc = self.pts2s(corners)
            u0, v0 = max(0, int(sc[:, 0].min())), max(0, int(sc[:, 1].min()))
            u1, v1 = min(w, int(math.ceil(sc[:, 0].max()))), min(h, int(math.ceil(sc[:, 1].max())))
            u0, v0 = u0 - u0 % q, v0 - v0 % q
            if u1 - u0 < 2 or v1 - v0 < 2:
                continue
            key = (round(float(ph.get("bright", 1.0)), 3), round(float(ph.get("contrast", 1.0)), 3))
            src = ph.get("rgba")
            if src is None or ph.get("rgba_key", (1.0, 1.0)) != key:
                src = img.convert("RGBA")
                if key != (1.0, 1.0):
                    al_ = src.split()[3]
                    rgb = ImageEnhance.Contrast(ImageEnhance.Brightness(src.convert("RGB")).enhance(key[0])).enhance(key[1])
                    src = rgb.convert("RGBA")
                    src.putalpha(al_)
                ph["rgba"], ph["rgba_key"] = src, key
            size = ((u1 - u0 + q - 1) // q, (v1 - v0 + q - 1) // q)
            coef = (a * q, b * q, c + a * u0 + b * v0, d * q, e * q, f + d * u0 + e * v0)
            out.append((src, size, coef, (u0 // q, v0 // q), float(ph.get("alpha", 1.0))))
        return out

    def _draw_photos_fast(self):
        """縮放 / 平移中：全部照片合成一張（大螢幕用一半解析度）→ 一張 Tk 的圖。→ True = 畫好了。"""
        from PIL import Image, ImageTk
        w, h = self.size()
        q = 2 if w * h > self.FAST_BIG else 1
        jobs = self._photo_jobs(q)
        if not jobs:
            return True
        x0 = min(j[3][0] for j in jobs)
        y0 = min(j[3][1] for j in jobs)
        x1 = max(j[3][0] + j[1][0] for j in jobs)
        y1 = max(j[3][1] + j[1][1] for j in jobs)
        base = Image.new("RGBA", (max(1, x1 - x0), max(1, y1 - y0)), (0, 0, 0, 0))
        for src, size, coef, (px, py), alpha in jobs:
            part = src.transform(size, Image.AFFINE, coef, resample=Image.NEAREST)
            if alpha < 0.999:
                r, g, bb, al = part.split()
                part = Image.merge("RGBA", (r, g, bb, al.point(lambda v, k=alpha: int(v * k))))
            base.alpha_composite(part, (px - x0, py - y0))
        if q > 1:
            base = base.resize((base.width * q, base.height * q), Image.NEAREST)
        tkimg = ImageTk.PhotoImage(base)
        self._zoom_imgs.append(tkimg)
        self.cv.create_image(x0 * q, y0 * q, image=tkimg, anchor="nw", tags=("photo",))
        return True

    def _draw_photos_each(self, fast=False):
        from PIL import Image, ImageTk
        w, h = self.size()
        keep = self._zoom_imgs if fast else self._tk_imgs
        for ph in self.photos:
            if not ph.get("visible", True) or ph.get("img") is None or ph.get("aff") is None:
                continue
            img = ph["img"]
            inv = ph["aff"].inverse()
            # 畫面 (u, v) → 設計圖 → 照片 pixel
            # x = (u - ox)/s、y = (oy - v)/s；px = inv @ [x, y, 1]
            M = inv.M
            a = M[0, 0] / self.s
            b = -M[0, 1] / self.s
            c = M[0, 0] * (-self.ox / self.s) + M[0, 1] * (self.oy / self.s) + M[0, 2]
            d = M[1, 0] / self.s
            e = -M[1, 1] / self.s
            f = M[1, 0] * (-self.ox / self.s) + M[1, 1] * (self.oy / self.s) + M[1, 2]
            # 只畫照片範圍內的那一塊（照片很大、放大很多時比較快）
            corners = ph["aff"](np.array([(0, 0), (img.width, 0), (0, img.height), (img.width, img.height)], float))
            sc = self.pts2s(corners)
            u0, v0 = max(0, int(sc[:, 0].min())), max(0, int(sc[:, 1].min()))
            u1, v1 = min(w, int(math.ceil(sc[:, 0].max()))), min(h, int(math.ceil(sc[:, 1].max())))
            if u1 - u0 < 2 or v1 - v0 < 2:
                continue
            c2 = c + a * u0 + b * v0
            f2 = f + d * u0 + e * v0
            px_per_screen = math.hypot(a, d)
            resample = Image.NEAREST if (fast or px_per_screen < 0.5) else Image.BILINEAR
            key = (round(float(ph.get("bright", 1.0)), 3), round(float(ph.get("contrast", 1.0)), 3))
            # v0.44：視角、照片都沒變（拖形狀、選東西、畫到一半）→ 用上一次轉好的那張，不用再算一次
            ck = (id(img), key, round(float(ph.get("alpha", 1.0)), 3), u0, v0, u1, v1,
                  round(a, 12), round(b, 12), round(c2, 6), round(d, 12), round(e, 12), round(f2, 6), resample)
            hit = ph.get("_tkc")
            if hit is not None and hit[0] == ck:
                keep.append(hit[1])
                self.cv.create_image(u0, v0, image=hit[1], anchor="nw", tags=("photo",))
                continue
            src = ph.get("rgba")
            if src is None or ph.get("rgba_key", (1.0, 1.0)) != key:
                src = img.convert("RGBA")
                if key != (1.0, 1.0):                             # v0.43：照片亮度 / 對比（只改顯示）
                    from PIL import ImageEnhance
                    al_ = src.split()[3]
                    rgb = ImageEnhance.Contrast(ImageEnhance.Brightness(src.convert("RGB")).enhance(key[0])).enhance(key[1])
                    src = rgb.convert("RGBA")
                    src.putalpha(al_)
                ph["rgba"], ph["rgba_key"] = src, key
            out = src.transform((u1 - u0, v1 - v0), Image.AFFINE, (a, b, c2, d, e, f2), resample=resample)
            alpha = float(ph.get("alpha", 1.0))
            if alpha < 0.999:
                r, g, bb, al = out.split()
                al = al.point(lambda v, k=alpha: int(v * k))
                out = Image.merge("RGBA", (r, g, bb, al))
            tkimg = ImageTk.PhotoImage(out)
            if not fast:
                ph["_tkc"] = (ck, tkimg)
            keep.append(tkimg)
            self.cv.create_image(u0, v0, image=tkimg, anchor="nw", tags=("photo",))

    def _draw_scalebar(self):
        w, h = self.size()
        target = w / 6 / self.s           # µm
        if target <= 0:
            return
        e = 10 ** math.floor(math.log10(target))
        for m in (1, 2, 5, 10):
            if m * e >= target:
                L = m * e
                break
        px = L * self.s
        x1, y = w - 18, h - 18
        x0 = x1 - px
        bgc, ink = ("#1f232b", "#e5e7eb") if self._dark else ("#ffffff", "#111827")
        self.cv.create_rectangle(x0 - 6, y - 18, x1 + 6, y + 6, fill=bgc, outline="", stipple="", tags=("scalebar",))
        self.cv.create_line(x0, y, x1, y, fill=ink, width=3, tags=("scalebar",))
        txt = f"{L:g} µm" if L >= 1 else f"{L * 1000:g} nm"
        self.cv.create_text((x0 + x1) / 2, y - 9, text=txt, fill=ink, font=T.font_exact(8, "bold"), tags=("scalebar",))

    # ------------------------------------------------------------------ v0.40：深色底（外觀 C，像 KLayout 的黑底）
    def is_dark(self):
        try:
            from .colors import to_rgb
            r, g, b = to_rgb(self.bg)
            return (0.299 * r + 0.587 * g + 0.114 * b) < 90
        except (ValueError, TypeError):
            return False

    def _ink(self, c):
        """線、字：深色底時太暗的顏色調亮（不然看不到）。"""
        if not c or not self._dark or not str(c).startswith("#"):
            return c
        m = self._cmap.get(("i", c))
        if m is None:
            from .colors import mix, to_rgb
            r, g, b = to_rgb(c)
            lum = (0.299 * r + 0.587 * g + 0.114 * b) / 255
            m = mix(c, "#ffffff", 0.55) if lum < 0.42 else c
            self._cmap[("i", c)] = m
        return m

    def _paper(self, c):
        """填色：深色底時太亮的淡色改成暗一點的同色系（不然一片白）。"""
        if not c or not self._dark or not str(c).startswith("#"):
            return c
        m = self._cmap.get(("p", c))
        if m is None:
            from .colors import mix, to_rgb
            r, g, b = to_rgb(c)
            lum = (0.299 * r + 0.587 * g + 0.114 * b) / 255
            m = mix(c, self.bg, 0.7) if lum > 0.62 else c
            self._cmap[("p", c)] = m
        return m

    # ------------------------------------------------------------------ 畫圖小工具（給頁面用）
    def poly(self, pts, fill="", outline="#333", width=1, tags=(), dash=None, closed=True):
        if pts is None or len(pts) < 2:
            return None
        fill, outline = self._paper(fill), self._ink(outline)
        sp = self.pts2s(pts)
        flat = sp.ravel().tolist()
        if closed and len(pts) >= 3:
            return self.cv.create_polygon(flat, fill=fill, outline=outline, width=width, tags=tags,
                                          dash=dash or "")
        return self.cv.create_line(flat, fill=outline, width=width, tags=tags, dash=dash or "")

    def visible(self, box, pad=0.0):
        x0, y0, x1, y1 = self.view_box()
        return not (box[2] < x0 - pad or box[0] > x1 + pad or box[3] < y0 - pad or box[1] > y1 + pad)

    SEL_COLOR = "#2563eb"          # v0.49：選取的顏色（藍：在粉紅的電極、綠的 flake 上都看得清楚）

    def highlight(self, pts, closed=True, dash=None, fill=True):
        """v0.49：選到的形狀畫得很明顯：白色外暈 + 粗藍線 + 淡藍網點（Mac 沒有網點 → 只有線）。"""
        if pts is None or len(pts) < 2:
            return
        sp = self.pts2s(pts).ravel().tolist()
        col = self._ink(self.SEL_COLOR)
        if closed and len(pts) >= 3:
            if fill and sys.platform != "darwin":
                self.cv.create_polygon(sp, fill=col, outline="", stipple="gray25")
            self.cv.create_polygon(sp, fill="", outline="#ffffff", width=6)
            self.cv.create_polygon(sp, fill="", outline=col, width=3, dash=dash or "")
        else:
            self.cv.create_line(sp, fill="#ffffff", width=6)
            self.cv.create_line(sp, fill=col, width=3, dash=dash or "")

    def badge(self, x, y, text):
        """v0.49：選了好幾個時，每個上面標一個號碼（看得出選了哪幾個）。"""
        u, v = self.w2s(x, y)
        col = self._ink(self.SEL_COLOR)
        r = 8 if len(str(text)) < 2 else 10
        self.cv.create_oval(u - r, v - r, u + r, v + r, fill=col, outline="#ffffff", width=1.5)
        self.cv.create_text(u, v, text=str(text), fill="#ffffff", font=T.font_exact(8, "bold"))

    def handle(self, x, y, r=5, fill="#ffffff", outline="#111827", shape="square", tags=()):
        outline = self._ink(outline)
        u, v = self.w2s(x, y)
        if shape == "circle":
            return self.cv.create_oval(u - r, v - r, u + r, v + r, fill=fill, outline=outline, width=1.5, tags=tags)
        return self.cv.create_rectangle(u - r, v - r, u + r, v + r, fill=fill, outline=outline, width=1.5, tags=tags)

    def text(self, x, y, s, color="#111827", size=8, anchor="center", tags=()):
        color = self._ink(color)
        u, v = self.w2s(x, y)
        return self.cv.create_text(u, v, text=s, fill=color, font=T.font_exact(size, "bold"), anchor=anchor, tags=tags)

    def cross(self, x, y, r=8, color="#dc2626", label=None):
        color = self._ink(color)
        u, v = self.w2s(x, y)
        self.cv.create_line(u - r, v, u + r, v, fill=color, width=2)
        self.cv.create_line(u, v - r, u, v + r, fill=color, width=2)
        self.cv.create_oval(u - r * 0.6, v - r * 0.6, u + r * 0.6, v + r * 0.6, outline=color, width=1)
        if label:
            self.cv.create_text(u + r + 3, v - r, text=label, fill=color, anchor="w", font=T.font_exact(9, "bold"))

    # ------------------------------------------------------------------ 放大鏡
    def _hide_loupe(self):
        self.cv.delete("loupe")

    def _show_loupe(self, u, v, size=170, zoom=8):
        self.cv.delete("loupe")
        ph = next((p for p in self.photos[::-1] if p.get("visible", True) and p.get("img") is not None
                   and p.get("aff") is not None), None)
        if ph is None:
            return
        from PIL import Image, ImageTk
        x, y = self.s2w(u, v)
        px, py = ph["aff"].inverse()(np.array([x, y]))
        half = size / zoom / 2
        img = ph["img"]
        box = (int(px - half), int(py - half), int(px + half) + 1, int(py + half) + 1)
        crop = img.crop(box).resize((size, size), Image.NEAREST)
        tkimg = ImageTk.PhotoImage(crop)
        self._loupe = tkimg
        w, h = self.size()
        lx = 12 if u > size + 40 or v > size + 40 else w - size - 12
        ly = 12
        self.cv.create_rectangle(lx - 3, ly - 3, lx + size + 3, ly + size + 22, fill="#111827", outline="", tags="loupe")
        self.cv.create_image(lx, ly, image=tkimg, anchor="nw", tags="loupe")
        sz = crop.size[0] / max(box[2] - box[0], 1)       # 實際放大倍率
        cx = lx + (px - box[0]) * sz                     # 十字線對到游標所在的位置（含小數）
        cy = ly + (py - box[1]) * sz
        self.cv.create_line(lx, cy, lx + size, cy, fill="#ef4444", tags="loupe")
        self.cv.create_line(cx, ly, cx, ly + size, fill="#ef4444", tags="loupe")
        k = ph.get("scale", 1.0)                         # 縮小版的照片：換回原尺寸的 pixel
        self.cv.create_text(lx + 4, ly + size + 11, text=f"pixel ({px * k:.1f}, {py * k:.1f})　放大 ×{zoom}",
                            fill="#ffffff", anchor="w", font=T.font_exact(8), tags="loupe")
