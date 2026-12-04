"""AFM 3D 高度分析視窗（像 Gwyddion 的 3D 視窗，再加上高度分析）。

  ‧ 拖曳旋轉、Shift + 拖曳平移、滾輪縮放、雙擊回到初始；方向鍵也可以轉。斜看 / 正上方 / 側面 一鍵切換。
  ‧ Z 放大（自動 = 高低差畫成長邊的 25 %；1 = 真實比例）、色盤、光影、軸與 Z 比例尺、黑底。
  ‧ 高度平面：平面以下變藍；平面以上的面積、佔多少、平均高出多少、體積；「🪄 自動找台階」= 高度分兩群（基板 / flake），
    平面放在分界、寫出台階高度。
  ‧ 點表面讀 x / y / z；點兩點 = 高度差、距離。
  ‧ 存圖（2 倍解析度 PNG）、存旋轉 GIF（簡報、組會用）。
畫圖在 magic/afm/render3d.py（numpy + PIL）：拖曳時畫快速版（主執行緒，一格幾十 ms），停下來再在背景畫完整的。
"""
from __future__ import annotations

import math
import os
import time
import tkinter as tk
from tkinter import ttk

import numpy as np

from ..afm import render3d as R
from . import theme as T
from .widgets import Paned, ScrollFrame, WrapRow, fit_label, fit_window

KEY = "AFM"
CMAPS = ["afmhot", "gray", "cividis", "viridis", "magma", "copper"]
ZS = ["自動", "1", "2", "5", "10", "20", "50", "100", "500"]
VIEWS = {"斜看": (-55.0, 32.0), "正上方": (0.0, 90.0), "側面 x": (0.0, 2.0), "側面 y": (-90.0, 2.0)}


class Height3D(tk.Toplevel):
    def __init__(self, page):
        super().__init__(page.app.root)
        self.page, self.app = page, page.app
        img, z = page.img, page.z
        self.title(f"3D 高度：{os.path.basename(img.path)}")
        self.configure(bg=T.CARD)
        self.transient(page.app.root)
        fit_window(self, T.px(1120), T.px(740), T.px_min(660), T.px_min(480))
        self.scene = R.Scene(z, img.xreal, img.yreal, img.unit, cmap=page.st.get("cmap", "afmhot"))
        st = page.st.setdefault("v3d", {})
        self.az, self.el = float(st.get("az", -55.0)), float(st.get("el", 32.0))
        self.zoom, self.pan = 1.0, (0.0, 0.0)
        low = bool(getattr(page.app, "low_power", False))
        self.fast_n = 80 if low else 110
        self.full_cap = 360 if low else 900
        self.zs_var = tk.StringVar(value=st.get("z", "自動") if st.get("z", "自動") in ZS else "自動")
        self.cmap_var = tk.StringVar(value=page.st.get("cmap", "afmhot"))
        self.light_var = tk.BooleanVar(value=bool(st.get("light", True)))
        self.axes_var = tk.BooleanVar(value=bool(st.get("axes", True)))
        self.dark_var = tk.BooleanVar(value=bool(st.get("dark", False)))
        self.plane_var = tk.BooleanVar(value=False)
        self.step = R.auto_step(self.scene.z)
        h0 = self.step["h"] if np.isfinite(self.step["h"]) else (self.scene.lo + self.scene.hi) / 2
        self.h_var = tk.DoubleVar(value=float(h0))
        self.marks = []                       # [(列, 行)]
        self.res = None
        self.gen = 0
        self.frames = 0
        self.slowest = 0.0
        self.full_done = 0
        self._img_tk = None
        self._drag = None
        self._fast_job = None
        self._full_job = None
        self._last_fast = 0.0
        self._inflight = False
        self._again = False
        self._build()
        self.bind("<Destroy>", lambda e: self._remember() if e.widget is self else None, add="+")
        self.after(30, lambda: self.request(full=True))

    # ------------------------------------------------------------------ 版面
    def _build(self):
        a = T.accent(KEY)
        top = WrapRow(self, bg=T.CARD, padx=4)
        top.pack(fill="x", padx=10, pady=(8, 4))
        self.view_btns = {}
        for name, icon in (("斜看", "↗"), ("正上方", "⬇"), ("側面 x", "→"), ("側面 y", "↓")):
            self.view_btns[name] = top.add(ttk.Button(top, text=f"{icon} {name}", style=f"{KEY}.Small.TButton",
                                                      command=lambda n=name: self.set_view(n)))
        top.add(tk.Label(top, text="Z 放大", bg=T.CARD, fg=T.TEXT, font=T.font(9)))
        self.zs_cb = top.add(ttk.Combobox(top, textvariable=self.zs_var, values=ZS, state="readonly", width=6))
        self.zs_cb.bind("<<ComboboxSelected>>", lambda e: self.request(full=True))
        top.add(tk.Label(top, text="色盤", bg=T.CARD, fg=T.TEXT, font=T.font(9)))
        self.cmap_cb = top.add(ttk.Combobox(top, textvariable=self.cmap_var, values=CMAPS, state="readonly", width=8))
        self.cmap_cb.bind("<<ComboboxSelected>>", lambda e: self.request(full=True))
        for text, var in (("光影", self.light_var), ("軸、比例尺", self.axes_var), ("黑底", self.dark_var)):
            top.add(ttk.Checkbutton(top, text=text, variable=var, style=f"{KEY}.TCheckbutton",
                                    command=lambda: self.request(full=True)))
        bot = tk.Frame(self, bg=T.CARD)
        bot.pack(side="bottom", fill="x", padx=10, pady=(4, 8))
        br = WrapRow(bot, bg=T.CARD, padx=4)
        br.pack(side="right")
        self.png_btn = br.add(ttk.Button(br, text="💾 存圖…", style=f"{KEY}.Small.TButton", command=self.save_png))
        self.gif_btn = br.add(ttk.Button(br, text="🎞 存旋轉 GIF…", style=f"{KEY}.Small.TButton", command=self.save_gif))
        br.add(ttk.Button(br, text="關閉", style=f"{KEY}.Ghost.TButton", command=self.destroy))
        self.info = fit_label(tk.Label(bot, text="拖曳旋轉、Shift + 拖曳平移、滾輪縮放、雙擊回到初始；點表面讀高度（點兩點 = 高度差）",
                                       bg=T.CARD, fg=T.MUTED, font=T.font(9), anchor="w", justify="left"), 8)
        self.info.pack(side="left", fill="x", expand=True)
        pw = Paned(self, orient="horizontal")
        pw.pack(fill="both", expand=True, padx=10)
        left = tk.Frame(pw, bg=T.BORDER, padx=1, pady=1)
        self.cv = tk.Canvas(left, bg="#ffffff", highlightthickness=0, cursor="fleur", width=T.px(420), height=T.px(300))
        self.cv.pack(fill="both", expand=True)
        right = ScrollFrame(pw, bg=T.CARD)
        pw.add_pane(left, stretch=True, minsize=T.px(320))
        pw.add_pane(right, stretch=False, size=T.px(290), minsize=T.px(230))
        self.panel = right
        b = right.body
        self._sec(b, "高度平面", a)
        ttk.Checkbutton(b, text="顯示高度平面（平面以下變藍）", variable=self.plane_var, style=f"{KEY}.TCheckbutton",
                        command=self._plane_changed).pack(anchor="w")
        lo, hi = self.scene.lo, self.scene.hi
        self.h_scale = ttk.Scale(b, from_=lo, to=hi, variable=self.h_var, command=lambda v: self._plane_moved())
        self.h_scale.pack(fill="x", pady=(4, 0))
        hr = WrapRow(b, bg=T.CARD, padx=4)
        hr.pack(fill="x", pady=(2, 0))
        self.h_lab = hr.add(tk.Label(hr, text="", bg=T.CARD, fg=T.TEXT, font=T.font(9, "bold")))
        self.auto_btn = hr.add(ttk.Button(hr, text="🪄 自動找台階", style=f"{KEY}.Accent.TButton", command=self.auto_plane))
        self.stats_lab = fit_label(tk.Label(b, text="", bg=T.CARD, fg=T.TEXT, font=T.font(9), anchor="w", justify="left",
                                            wraplength=T.px(240)), 6)
        self.stats_lab.pack(fill="x", pady=(4, 0))
        self._sec(b, "量兩點", a)
        self.pick_lab = fit_label(tk.Label(b, text="在表面上點一下 = A，再點一下 = B（高度差、距離）", bg=T.CARD,
                                           fg=T.TEXT, font=T.font(9), anchor="w", justify="left",
                                           wraplength=T.px(240)), 6)
        self.pick_lab.pack(fill="x")
        cr = WrapRow(b, bg=T.CARD, padx=4)
        cr.pack(fill="x", pady=(2, 0))
        self.clear_btn = cr.add(ttk.Button(cr, text="清除點", style=f"{KEY}.Small.TButton", command=self.clear_marks))
        self._sec(b, "這張", a)
        s = self.step
        z = self.scene.z
        fit_label(tk.Label(b, text=f"{self.scene.xreal:.3g} × {self.scene.yreal:.3g} µm、{self.scene.W} × {self.scene.H} 點\n"
                                   f"高度 {np.min(z):.3g} – {np.max(z):.3g} {self.scene.unit}（色盤 1–99.5 %："
                                   f"{self.scene.lo:.3g} – {self.scene.hi:.3g}）",
                           bg=T.CARD, fg=T.MUTED, font=T.font(8), anchor="w", justify="left", wraplength=T.px(240)),
                  6).pack(fill="x")
        if np.isfinite(s["step"]):
            fit_label(tk.Label(b, text=f"自動分兩群：台階約 {s['step']:.3g} {self.scene.unit}（上面佔 {s['frac'] * 100:.0f} %）",
                               bg=T.CARD, fg=T.MUTED, font=T.font(8), anchor="w", justify="left",
                               wraplength=T.px(240)), 6).pack(fill="x")
        cv = self.cv
        cv.bind("<Configure>", lambda e: self.request(full=True))
        cv.bind("<ButtonPress-1>", self._press)
        cv.bind("<B1-Motion>", self._move)
        cv.bind("<ButtonRelease-1>", self._release)
        cv.bind("<Double-Button-1>", lambda e: self.reset())
        cv.bind("<Motion>", self._hover)
        cv.bind("<MouseWheel>", lambda e: self.zoom_by(1.12 if e.delta > 0 else 1 / 1.12))
        cv.bind("<Button-4>", lambda e: self.zoom_by(1.12))
        cv.bind("<Button-5>", lambda e: self.zoom_by(1 / 1.12))
        for k, (da, de) in (("Left", (-10, 0)), ("Right", (10, 0)), ("Up", (0, 5)), ("Down", (0, -5))):
            self.bind(f"<{k}>", lambda e, da=da, de=de: self.rotate(da, de))
        self._plane_text()

    def _sec(self, parent, text, a):
        tk.Label(parent, text=text, bg=T.CARD, fg=a["text"], font=T.font(10, "bold"), anchor="w").pack(fill="x", pady=(10, 2))

    # ------------------------------------------------------------------ 視角
    def set_view(self, name):
        self.az, self.el = VIEWS[name]
        self.zoom, self.pan = 1.0, (0.0, 0.0)
        self.request(full=True)

    def reset(self):
        self.set_view("斜看")

    def rotate(self, daz, del_):
        self.az = (self.az + daz) % 360.0
        self.el = float(np.clip(self.el + del_, 0.0, 90.0))
        self.request(full=False)

    def zoom_by(self, f):
        self.zoom = float(np.clip(self.zoom * f, 0.3, 12.0))
        self.request(full=False)

    def _remember(self):
        st = self.page.st.setdefault("v3d", {})
        st.update(az=round(self.az, 1), el=round(self.el, 1), z=self.zs_var.get(), light=bool(self.light_var.get()),
                  axes=bool(self.axes_var.get()), dark=bool(self.dark_var.get()))
        try:
            self.app.save_state_soon()
        except Exception:
            pass

    # ------------------------------------------------------------------ 畫
    def _params(self):
        zs = self.zs_var.get()
        return dict(az=self.az, el=self.el, zscale="auto" if zs == "自動" else float(zs), zoom=self.zoom, pan=self.pan,
                    light=bool(self.light_var.get()), cmap=self.cmap_var.get(), axes=bool(self.axes_var.get()),
                    bg=(16, 17, 20) if self.dark_var.get() else (255, 255, 255),
                    plane=float(self.h_var.get()) if self.plane_var.get() else None,
                    marks=[(r, c, "AB"[i]) for i, (r, c) in enumerate(self.marks)], font_px=max(10, T.px(12)))

    def _size(self):
        return max(64, self.cv.winfo_width()), max(64, self.cv.winfo_height())

    def request(self, full=True):
        """full=False：馬上畫快速版（拖曳中），停下來 0.18 秒後在背景畫完整的。"""
        if not self.winfo_exists():
            return
        if not full:
            now = time.perf_counter()
            if now - self._last_fast < 0.03:
                if self._fast_job is None:
                    self._fast_job = self.after(30, self._fast_now)
            else:
                self._fast_now()
        if self._full_job is not None:
            self.after_cancel(self._full_job)
        self._full_job = self.after(40 if full else 180, self._full)

    def _fast_now(self):
        self._fast_job = None
        w, h = self._size()
        p = self._params()
        t0 = time.perf_counter()
        res = R.render(self.scene, w, h, n=self.fast_n, **p)
        dt = time.perf_counter() - t0
        self.frames += 1
        self.slowest = max(self.slowest, dt)
        self._last_fast = time.perf_counter()
        self.gen += 1
        self._show(res, self.gen)

    def _full(self):
        self._full_job = None
        if not self.winfo_exists():
            return
        if self._inflight:                               # 上一張還在畫：畫完再畫最新的（舊電腦不會疊好幾張一起算）
            self._again = True
            return
        self._inflight = True
        self.gen += 1
        gen = self.gen
        w, h = self._size()
        p = self._params()
        n = int(min(self.full_cap, max(self.scene.H, self.scene.W), max(96, 0.9 * max(w, h) * max(1.0, self.zoom))))
        scene, app = self.scene, self.app

        def work():
            try:
                res = R.render(scene, w, h, n=n, **p)
            except Exception as e:                       # pragma: no cover
                res = e
            app.post(("call", lambda: self._full_done(res, gen)))
        app.submit(work)

    def _full_done(self, res, gen):
        self._inflight = False
        try:
            if not self.winfo_exists():
                return
        except tk.TclError:
            return
        if self._again:
            self._again = False
            self._full()
            return
        self._show(res, gen, full=True)

    def _show(self, res, gen, full=False):
        if isinstance(res, Exception):
            self.info.configure(text=f"畫不出來：{res}", fg=T.ERROR)
            return
        if gen != self.gen or not self.winfo_exists():
            return                                       # 期間又轉了：這張已經過時
        from PIL import ImageTk
        self.res = res
        self._img_tk = ImageTk.PhotoImage(res["img"])
        self.cv.delete("all")
        self.cv.create_image(0, 0, image=self._img_tk, anchor="nw")
        self.cv.configure(bg="#101114" if self.dark_var.get() else "#ffffff")
        if full:
            self.full_done += 1

    # ------------------------------------------------------------------ 滑鼠
    def _press(self, e):
        self.cv.focus_set()
        self._drag = {"x": e.x, "y": e.y, "az": self.az, "el": self.el, "pan": self.pan, "moved": False,
                      "shift": bool(e.state & 0x0001)}

    def _move(self, e):
        d = self._drag
        if d is None:
            return
        dx, dy = e.x - d["x"], e.y - d["y"]
        if not d["moved"] and math.hypot(dx, dy) < 3:
            return
        d["moved"] = True
        if d["shift"]:
            self.pan = (d["pan"][0] + dx, d["pan"][1] + dy)
        else:
            self.az = (d["az"] - dx * 0.5) % 360.0
            self.el = float(np.clip(d["el"] + dy * 0.35, 0.0, 90.0))
        self.request(full=False)

    def _release(self, e):
        d, self._drag = self._drag, None
        if d is None:
            return
        if d["moved"]:
            self.request(full=True)
            return
        self.pick_at(e.x, e.y)

    def _hover(self, e):
        rc = R.pick(self.res, e.x, e.y) if self.res is not None else None
        if rc is None:
            return
        self.info.configure(text=self._xyz(rc), fg=T.TEXT)

    def _xyz(self, rc):
        r, c = rc
        sc = self.scene
        x = (c + 0.5) * sc.xreal / sc.W
        y = (r + 0.5) * sc.yreal / sc.H
        return f"x {x:.3f} µm　y {y:.3f} µm　z {sc.z[r, c]:.3f} {sc.unit}"

    # ------------------------------------------------------------------ 量兩點
    def pick_at(self, u, v):
        rc = R.pick(self.res, u, v) if self.res is not None else None
        if rc is None:
            return None
        if len(self.marks) >= 2:
            self.marks = []
        self.marks.append(rc)
        self._pick_text()
        self.request(full=True)
        return rc

    def two_point(self):
        if len(self.marks) < 2:
            return None
        sc = self.scene
        (r1, c1), (r2, c2) = self.marks
        dz = float(sc.z[r2, c2] - sc.z[r1, c1])
        dxy = math.hypot((c2 - c1) * sc.xreal / sc.W, (r2 - r1) * sc.yreal / sc.H)
        return {"dz": dz, "dxy": dxy}

    def _pick_text(self):
        if not self.marks:
            self.pick_lab.configure(text="在表面上點一下 = A，再點一下 = B（高度差、距離）")
            return
        lines = [f"{'AB'[i]}：{self._xyz(rc)}" for i, rc in enumerate(self.marks)]
        tp = self.two_point()
        if tp:
            lines.append(f"B − A：高度差 {tp['dz']:+.3f} {self.scene.unit}、水平距離 {tp['dxy']:.3f} µm")
        self.pick_lab.configure(text="\n".join(lines))
        if tp:
            self.app.status(f"3D 兩點：高度差 {tp['dz']:+.3f} {self.scene.unit}、距離 {tp['dxy']:.3f} µm", "ok")

    def clear_marks(self):
        self.marks = []
        self._pick_text()
        self.request(full=True)

    # ------------------------------------------------------------------ 高度平面
    def _plane_changed(self):
        self._plane_text()
        self.request(full=True)

    def _plane_moved(self):
        self._plane_text()
        if self.plane_var.get():
            self.request(full=False)

    def plane_stats(self):
        sc = self.scene
        return R.plane_stats(sc.z, sc.xreal, sc.yreal, float(self.h_var.get()), sc.to_um)

    def _plane_text(self):
        sc = self.scene
        h = float(self.h_var.get())
        self.h_lab.configure(text=f"{h:.3g} {sc.unit}")
        s = self.plane_stats()
        txt = (f"平面以上：{s['area']:.3g} µm²（{s['frac'] * 100:.1f} %）\n"
               f"平均高出 {s['mean']:.3g} {sc.unit}、最高高出 {s['max']:.3g} {sc.unit}\n"
               f"體積 {s['volume']:.3g} µm³")
        st = self.step
        if np.isfinite(st["step"]) and abs(h - st["h"]) < 1e-9:
            txt = f"台階高度（自動）：{st['step']:.3g} {sc.unit}（下面 {st['low']:.3g}、上面 {st['high']:.3g}）\n" + txt
        self.stats_lab.configure(text=txt)

    def auto_plane(self):
        st = self.step
        if not np.isfinite(st["h"]):
            self.app.status("高度分不成兩群（這張可能沒有台階）", "warn")
            return None
        self.h_var.set(float(st["h"]))
        self.plane_var.set(True)
        self._plane_changed()
        self.app.status(f"自動找台階：分界 {st['h']:.3g} {self.scene.unit}、台階高度約 {st['step']:.3g} {self.scene.unit}"
                        "（參考；要準請用平台框選）", "ok")
        return st

    # ------------------------------------------------------------------ 存檔
    def _default(self, ext):
        base = os.path.splitext(os.path.basename(self.page.img.path))[0]
        return os.path.join(self.page._out_dir(), f"{base}_3D{ext}")

    def save_png(self, path=None, on_done=None, scale=2):
        if path is None:
            from tkinter import filedialog
            d = self._default(".png")
            path = filedialog.asksaveasfilename(parent=self, title="存 3D 圖（檔名可以直接改）", initialdir=os.path.dirname(d),
                                                initialfile=os.path.basename(d), defaultextension=".png",
                                                filetypes=[("PNG", "*.png")])
            if not path:
                return None
        w, h = self._size()
        p = self._params()
        p["font_px"] = int(p["font_px"] * scale)
        p["pan"] = (self.pan[0] * scale, self.pan[1] * scale)
        scene, app = self.scene, self.app
        self.png_btn.state(["disabled"])
        self.app.status("存 3D 圖中…（2 倍解析度，在背景畫）")

        def work():
            try:
                res = R.render(scene, w * scale, h * scale, n=min(self.full_cap * 2, max(scene.H, scene.W)), **p)
                res["img"].save(path)
                out = path
            except Exception as e:
                out = e
            app.post(("call", lambda: self._saved(out, on_done, self.png_btn)))
        app.submit(work)
        return path

    def save_gif(self, path=None, on_done=None, frames=36, width=560):
        if path is None:
            from tkinter import filedialog
            d = self._default(".gif")
            path = filedialog.asksaveasfilename(parent=self, title="存旋轉 GIF（檔名可以直接改）",
                                                initialdir=os.path.dirname(d), initialfile=os.path.basename(d),
                                                defaultextension=".gif", filetypes=[("GIF", "*.gif")])
            if not path:
                return None
        w, h = self._size()
        W = int(width)
        H = int(width * h / max(w, 1))
        p = self._params()
        scene, app = self.scene, self.app
        self.gif_btn.state(["disabled"])
        last = [0.0]

        def prog(k, n):
            if time.perf_counter() - last[0] > 0.3:
                last[0] = time.perf_counter()
                app.post(("call", lambda: self.app.status(f"存旋轉 GIF 中…（{k} / {n} 張）")))

        def work():
            try:
                fr = R.turntable(scene, W, H, frames=frames, el=max(15.0, min(self.el, 60.0)), zscale=p["zscale"],
                                 cmap=p["cmap"], light=p["light"], n=min(260, max(scene.H, scene.W)), progress=prog,
                                 plane=p["plane"], axes=p["axes"])
                R.save_gif(fr, path)
                out = path
            except Exception as e:
                out = e
            app.post(("call", lambda: self._saved(out, on_done, self.gif_btn)))
        app.submit(work)
        return path

    def _saved(self, out, on_done, btn):
        try:
            btn.state(["!disabled"])
        except tk.TclError:
            pass
        if isinstance(out, Exception):
            self.app.status(f"存不了：{out}", "error")
            out = None
        else:
            self.app.status(f"已存：{out}", "ok", open_path=out)
        if on_done:
            on_done(out)
