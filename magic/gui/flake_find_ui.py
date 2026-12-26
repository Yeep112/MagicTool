"""Flake 頁：◇ 拼接照片、⬚ 框選找 flake（用 OM 顏色校正挑目標厚度），和顯微鏡設定。

計算在 magic/layout/stitch.py、flake_find.py（背景執行緒）；這裡只管視窗、畫布上的預覽、把結果放進設計。
"""
from __future__ import annotations

import os
import time
import tkinter as tk
from tkinter import ttk

import numpy as np

from ..layout import geom
from ..layout import om_thickness as OM
from . import filehints as FH
from . import theme as T
from .widgets import ScrollFrame, WrapRow, fit_label, fit_window

KEY = "Flake"
NEW_SETUP = "＋ 新增設定…"


# ============================================================================================ 顯微鏡設定
def setup_values(extra=()):
    vals = OM.setups(OM.load())
    for v in extra:
        if v and v not in vals and v != NEW_SETUP:
            vals.append(v)
    return vals + [NEW_SETUP]


def setup_changed(page):
    v = page.setup_var.get()
    if v != NEW_SETUP:
        page.st["om_setup"] = v
        return v
    from tkinter import simpledialog
    name = simpledialog.askstring("新的顯微鏡設定", "名稱（例如「Olympus 100× 白光」「Nikon 50× 綠光濾片」）：",
                                  parent=page.app.root)
    name = (name or "").strip()
    if not name or name == NEW_SETUP:
        page.setup_var.set(page.st.get("om_setup", OM.DEFAULT_SETUP))
        return page.setup_var.get()
    return set_setup(page, name)


def set_setup(page, name):
    extra = page.st.setdefault("om_setups", [])
    if name not in extra:
        extra.append(name)                         # 還沒有校正點的新設定也記住（下次開還在）
    vals = setup_values(extra)
    page.setup_cb.configure(values=vals)
    page.setup_var.set(name)
    page.st["om_setup"] = name
    page.app.status(f"顯微鏡設定：{name}（校正點、估厚度都只用這個設定的）", "ok")
    return name


def current_setup(page):
    v = getattr(page, "setup_var", None)
    v = v.get() if v is not None else OM.DEFAULT_SETUP
    return OM.DEFAULT_SETUP if v in ("", NEW_SETUP) else v


# ============================================================================================ 拼接
class StitchDialog(tk.Toplevel):
    """選好幾張有重疊的照片 → 背景拼接 → 預覽 → 存成一張、加進照片。"""

    def __init__(self, page, paths=None):
        super().__init__(page.app.root)
        self.page, self.app = page, page.app
        self.paths, self.result, self.saved = [], None, None
        self.title("拼接照片")
        self.configure(bg=T.CARD, padx=14, pady=12)
        self.transient(page.app.root)
        fit_window(self, T.px(720), T.px(560), T.px_min(440), T.px_min(340))
        from .dialog_head import add_head
        add_head(self, "拼接照片", KEY, sub="同一個倍率、互相有重疊", icon="stitch")
        bf = tk.Frame(self, bg=T.CARD)
        bf.pack(side="bottom", fill="x", pady=(8, 0))
        ttk.Button(bf, text="關閉", style=f"{KEY}.Ghost.TButton", command=self.destroy).pack(side="right")
        self.use_btn = ttk.Button(bf, text="✓ 存成一張、加進照片", style=f"{KEY}.Accent.TButton", command=self.use)
        self.use_btn.pack(side="right", padx=(0, 6))
        self.use_btn.state(["disabled"])
        self.pick_btn = FH.attach(ttk.Button(bf, text="選照片…", style=f"{KEY}.Small.TButton", command=self.pick),
                                  "om_tiles")
        self.pick_btn.pack(side="left")
        self.msg = fit_label(tk.Label(self, text="選好幾張互相有重疊的照片（同一個倍率、平台只有平移）。"
                                                 "順序不重要，會自動找哪張接哪張。", bg=T.CARD, fg=T.MUTED,
                                      font=T.font(9), anchor="w", justify="left"))
        self.msg.pack(fill="x")
        self.cv = tk.Canvas(self, bg=T.CHIP, highlightthickness=0)
        self.cv.pack(fill="both", expand=True, pady=(8, 0))
        self.cv.bind("<Configure>", lambda e: self._draw())
        self._tk = None
        if paths:
            self.start(paths)

    def pick(self):
        init = self.page._sample_dir() or None
        ps = FH.ask_open("om_tiles", self, "選要拼接的照片（可以多選）", multiple=True, initialdir=init)
        if ps:
            self.start(list(ps))

    def start(self, paths):
        from ..layout import stitch as S
        self.paths = [p for p in paths if p]
        if len(self.paths) < 2:
            self.msg.configure(text="至少要 2 張照片", fg=T.WARNING)
            return False
        self.result = None
        self.use_btn.state(["disabled"])
        self.pick_btn.state(["disabled"])
        self.msg.configure(text=f"拼接 {len(self.paths)} 張…（在背景做）", fg=T.MUTED)
        app, paths = self.app, list(self.paths)
        low = bool(getattr(app, "low_power", False))

        def prog(k, n, what):
            app.post(("call", lambda: self._alive() and self.msg.configure(text=f"{what}：{k} / {n}")))

        def work():
            try:
                res = S.stitch(paths, prog, max_pixels=S.MAX_PIXELS // (3 if low else 1))
                err = None
            except Exception as e:                       # 讀不了的檔、只有 1 張…
                res, err = None, e
            app.post(("call", lambda: self._done(res, err)))
        app.submit(work)
        return True

    def _alive(self):
        try:
            return bool(self.winfo_exists())
        except tk.TclError:
            return False

    def _done(self, res, err):
        if not self._alive():
            return
        self.pick_btn.state(["!disabled"])
        if err is not None:
            self.msg.configure(text=f"拼接失敗：{err}", fg=T.ERROR)
            return
        self.result = res
        names = [os.path.basename(self.paths[i]) for i in res["excluded"]]
        txt = f"拼好了：{len(res['used'])} 張 → {res['size'][0]} × {res['size'][1]} pixel。"
        if names:
            txt += f"\n⚠ 這幾張找不到重疊，沒有放進去：{'、'.join(names[:6])}" + ("…" if len(names) > 6 else "")
        if res["note"]:
            txt += "\n" + res["note"]
        self.msg.configure(text=txt, fg=T.WARNING if names else T.TEXT)
        self.use_btn.state(["!disabled"])
        self._draw()

    def _draw(self):
        cv = self.cv
        cv.delete("all")
        if not self.result:
            return
        from PIL import Image, ImageTk
        W, H = max(cv.winfo_width(), 50), max(cv.winfo_height(), 50)
        img = self.result["image"]
        s = min(W / img.shape[1], H / img.shape[0])
        im = Image.fromarray(img)
        im.thumbnail((max(1, int(img.shape[1] * s)), max(1, int(img.shape[0] * s))))
        self._tk = ImageTk.PhotoImage(im, master=cv)
        ox, oy = (W - im.width) / 2, (H - im.height) / 2
        cv.create_image(ox, oy, image=self._tk, anchor="nw")
        k = im.width / img.shape[1]
        for i, b in enumerate(self.result["boxes"]):
            if b is None:
                continue
            x, y, w, h = b
            cv.create_rectangle(ox + x * k, oy + y * k, ox + (x + w) * k, oy + (y + h) * k, outline="#f59e0b", dash=(3, 2))
            cv.create_text(ox + x * k + 4, oy + y * k + 3, text=str(i + 1), anchor="nw", fill="#f59e0b",
                           font=T.font_exact(8, "bold"))

    def use(self, path=None):
        if not self.result:
            return None
        from ..layout import stitch as S
        d = os.path.dirname(self.paths[0])
        name = f"拼接_{time.strftime('%Y%m%d_%H%M%S')}.jpg"
        if path is None:                                 # v0.49：選存到哪裡
            from . import export_dest as XD
            path = XD.ask_file(self.app, "stitch", self, os.path.join(d, name), "拼好的照片存到哪裡")
            if not path:
                return None
        try:
            S.save(self.result["image"], path)
        except OSError:
            from ..core.settings import output_root
            alt = os.path.join(str(output_root(self.app.settings)), "拼接")
            os.makedirs(alt, exist_ok=True)
            path = S.save(self.result["image"], os.path.join(alt, name))
        self.saved = path
        self.destroy()
        self.page.show_step(1)
        self.page.add_photo(path)
        self.app.status(f"已存拼好的照片並加進來：{path}（接著點三個對位點）", "ok", open_path=os.path.dirname(path))
        return path


# ============================================================================================ 框選找 flake
def _num(var):
    try:
        v = float(str(var.get()).strip())
        return v
    except (ValueError, tk.TclError, AttributeError):
        return None


def run_find(page, box_um, done=None):
    """box_um：(x0, y0, x1, y1) 設計圖座標。背景找 → done(結果) 或打開挑選視窗。"""
    from ..layout import flake_find as FF
    from ..layout import flakes as FL
    from ..layout import project as P
    ph = page.photo()
    if ph is None or not ph.get("affine"):
        page.app.status("框選找 flake 要先有已對位的照片（第 2 步）", "warn")
        return False
    img = page._image(ph["path"])
    if img is None:
        return False
    aff = P.photo_affine(ph)
    inv = aff.inverse()
    x0, y0, x1, y1 = box_um
    corners = inv(np.array([[x0, y0], [x1, y0], [x1, y1], [x0, y1]], float))
    bx = (corners[:, 0].min(), corners[:, 1].min(), corners[:, 0].max(), corners[:, 1].max())
    excl = [inv(np.asarray(f["pts"], float)) for f in page.d["flakes"] if f.get("role") != "other"]
    material = (page.mat_var.get() or "").strip()
    setup = current_setup(page)
    tmin, tmax = _num(page.find_min_var), _num(page.find_max_var)
    cal = OM.load()
    app = page.app
    page._find_preview = []
    page.canvas.redraw_soon()

    def work():
        try:
            arr = np.asarray(img)
            mask = FL.rasterize(excl, arr.shape) if excl else None
            res = FF.find_in_box(arr, bx, cal, material, setup, tmin, tmax, exclude=mask)
            for f in res["flakes"]:
                f["um"] = aff(np.asarray(f["poly"], float))
            err = None
        except Exception as e:
            res, err = None, e
        app.post(("call", lambda: _found(page, res, err, done, material, setup, tmin, tmax)))
    app.submit(work)
    app.status("找框裡的 flake…（在背景做）", "info")
    return True


def _found(page, res, err, done, material, setup, tmin, tmax):
    if err is not None:
        page.app.status(f"找不到：{err}", "warn")
        return done and done(None)
    if done:
        return done(res)
    if not res["flakes"]:
        page.app.status("框裡沒有找到和基板顏色不一樣的區域（框大一點，或確認照片已對位）", "warn")
        return None
    page._find_dlg = FindFlakeDialog(page, res, material, setup, tmin, tmax)
    return page._find_dlg


class FindFlakeDialog(tk.Toplevel):
    """找到的 flake：勾要的（預設勾在目標厚度裡的），加進設計；畫布上同時畫虛線預覽。
    下面一列：AFM 量過其中一片 → 填厚度按「＋ 加入校正」，那片的顏色加進目前顯微鏡設定的 OM 校正，其他片馬上重算厚度。"""

    def __init__(self, page, res, material, setup, tmin, tmax):
        super().__init__(page.app.root)
        self.page, self.res = page, res
        self.material, self.setup, self.tmin, self.tmax = material, setup, tmin, tmax
        self.added_cal = []                                  # 這個視窗加的校正點（可以取消）
        self.afm = {}                                        # 第幾片 → AFM 厚度（加過校正的）
        self.title("框選找到的 flake")
        self.configure(bg=T.CARD, padx=14, pady=12)
        self.transient(page.app.root)
        fit_window(self, T.px(540), T.px(500), T.px_min(380), T.px_min(320))
        from .dialog_head import add_head
        add_head(self, "⌕ 框選找到的 flake", KEY)
        bf = tk.Frame(self, bg=T.CARD)
        bf.pack(side="bottom", fill="x", pady=(8, 0))
        ttk.Button(bf, text="關閉", style=f"{KEY}.Ghost.TButton", command=self.close).pack(side="right")
        ttk.Button(bf, text="✓ 加入勾選的", style=f"{KEY}.Accent.TButton", command=self.add).pack(side="right", padx=(0, 6))
        tf = tk.Frame(self, bg=T.CARD)                       # 自己一行：最小視窗也放得下
        tf.pack(side="bottom", fill="x", pady=(6, 0))
        ttk.Button(tf, text="全部勾 / 全部不勾", style=f"{KEY}.Small.TButton", command=self.toggle_all).pack(side="left")
        # ---- AFM 量過的那一片 → 加進 OM 校正
        cf = tk.Frame(self, bg=T.CHIP, padx=8, pady=6)
        cf.pack(side="bottom", fill="x", pady=(8, 0))
        fit_label(tk.Label(cf, text="其中一片用 AFM 量過？選它、填厚度 → 加進「OM 顏色」校正（其他片馬上重算）",
                           bg=T.CHIP, fg=T.TEXT, font=T.font(9), anchor="w", justify="left")).pack(fill="x")
        row = WrapRow(cf, bg=T.CHIP, padx=4)
        row.pack(fill="x", pady=(4, 0))
        row.add(tk.Label(row, text="第", bg=T.CHIP, font=T.font(9)), padx=0)
        self.cal_pick = tk.StringVar()
        self.cal_cb = ttk.Combobox(row, textvariable=self.cal_pick, state="readonly", width=4)
        self.cal_cb.bind("<<ComboboxSelected>>", lambda e: self._preview())
        row.add(self.cal_cb)
        row.add(tk.Label(row, text="片　AFM", bg=T.CHIP, font=T.font(9)))
        self.cal_t = tk.StringVar()
        ent = ttk.Entry(row, textvariable=self.cal_t, width=7)
        ent.bind("<Return>", lambda e: self.add_cal())
        row.add(ent)
        row.add(tk.Label(row, text="nm", bg=T.CHIP, font=T.font(9)))
        row.add(ttk.Button(row, text="＋ 加入校正", style=f"{KEY}.Small.TButton", command=self.add_cal))
        self.undo_btn = ttk.Button(row, text="↶ 取消剛加的", style=f"{KEY}.Small.TButton", command=self.undo_cal)
        self.undo_btn.state(["disabled"])
        row.add(self.undo_btn)
        self.head = fit_label(tk.Label(self, text="", bg=T.CARD, fg=T.TEXT, font=T.font(10), anchor="w", justify="left"))
        self.head.pack(fill="x")
        self.sf = ScrollFrame(self, bg=T.CARD)
        self.sf.pack(fill="both", expand=True, pady=(8, 0))
        self.vars = []
        self.protocol("WM_DELETE_WINDOW", self.close)
        self._build(first=True)

    def _build(self, first=False):
        """（重新）列出每一片：第一次照目標範圍勾；之後校正變了 → 剛變成知道厚度時重新照範圍勾，不然保留使用者的勾。"""
        res, material, setup, tmin, tmax = self.res, self.material, self.setup, self.tmin, self.tmax
        old = [v.get() for v in self.vars]
        for w in self.sf.body.winfo_children():
            w.destroy()
        rng = "" if tmin is None and tmax is None else f"目標 {tmin if tmin is not None else '…'}–{tmax if tmax is not None else '…'} nm；"
        if res["calibrated"]:
            head = f"{material}（{setup}）：找到 {len(res['flakes'])} 片。{rng}在範圍裡的已經勾好。"
        else:
            n = len(OM.points_for(OM.load(), material, setup))
            head = (f"找到 {len(res['flakes'])} 片（依顏色分）。「{material}」在「{setup}」有 {n} 個校正點（要 2 個以上）"
                    "，所以還不知道厚度：用下面那一列把 AFM 量過的加進校正。")
        self.head.configure(text=head)
        self.vars = []
        self.row_labels = []
        for i, f in enumerate(res["flakes"]):
            if first or self._refresh_checks or i >= len(old):
                on = bool(f["in_range"]) if f["in_range"] is not None else False
            else:
                on = old[i]
            v = tk.BooleanVar(value=on)
            area = abs(geom.area(f["um"]))
            if f["t_nm"] is not None:
                t = f"≈ {f['t_nm']:.1f} nm" + (f"（± {f['spread']:.1f}）" if f.get("spread") else "")
                tag = "✓ 在範圍裡" if f["in_range"] else "範圍外"
            else:
                t, tag = "厚度不明", f"顏色 {', '.join(f'{c:+.2f}' for c in f['C'])}"
            if i in self.afm:
                tag += f"　⟷ AFM {self.afm[i]:g} nm（已加入校正）"
            detail = f"{area:.1f} µm²　{tag}" + (f"　⚠ {f['note'][:24]}…" if f.get("note") else "")
            row = tk.Frame(self.sf.body, bg=T.CARD)              # 勾選框只放編號和厚度，其他字放旁邊會換行（小視窗不會被切掉）
            row.pack(fill="x", pady=1)
            ttk.Checkbutton(row, text=f"{i + 1}. {t}", variable=v, style=f"{KEY}.TCheckbutton",
                            command=self._preview).pack(side="left", anchor="n")
            lab = fit_label(tk.Label(row, text=detail, bg=T.CARD, fg=T.MUTED, font=T.font(9), anchor="w", justify="left"))
            lab.pack(side="left", fill="x", expand=True, padx=(6, 0))
            self.row_labels.append(lab)
            self.vars.append(v)
        nums = [str(i + 1) for i in range(len(res["flakes"]))]
        cur = self.cal_pick.get()
        self.cal_cb.configure(values=nums)
        if cur not in nums and nums:
            self.cal_cb.current(0)
        self._refresh_checks = False
        self._preview()

    _refresh_checks = False

    def _preview(self):
        self.page._find_preview = [(f["um"], v.get(), i + 1) for i, (f, v) in enumerate(zip(self.res["flakes"], self.vars))]
        try:
            self.page._find_hi = int(self.cal_pick.get())     # 要加校正的那一片：畫布上用橘色框
        except (ValueError, tk.TclError):
            self.page._find_hi = None
        self.page.canvas.redraw_soon()

    def _recalc(self):
        from ..layout import flake_find as FF
        was = self.res["calibrated"]
        FF.reestimate(self.res, OM.load(), self.material, self.setup, self.tmin, self.tmax)
        self._refresh_checks = self.res["calibrated"] and not was
        self._build()

    def add_cal(self, idx=None, t_nm=None):
        """idx：第幾片（0 起算；None = 選單選的）；t_nm：AFM 厚度（None = 輸入框）。"""
        if idx is None:
            try:
                idx = int(self.cal_pick.get()) - 1
            except ValueError:
                idx = -1
        if not 0 <= idx < len(self.res["flakes"]):
            self.page.app.status("先選是第幾片", "warn")
            return False
        if t_nm is None:
            try:
                t_nm = float(self.cal_t.get().strip())
            except ValueError:
                t_nm = None
        if t_nm is None or not 0 < t_nm < 5000:
            self.page.app.status("填 AFM 量到的厚度（nm）", "warn")
            return False
        f = self.res["flakes"][idx]
        d = OM.load()
        src = f"框選 {self.page.d.get('name', '')} 第 {idx + 1} 片".strip()
        OM.add_point(d, self.material, t_nm, f["C"], setup=self.setup, source=src, sub_rgb=self.res.get("sub"))
        pt = d["points"][-1]
        try:
            OM.save(d)
        except OSError as e:
            self.page.app.status(f"存不了校正檔：{e}", "error")
            return False
        self.added_cal.append((dict(pt), idx))
        self.afm[idx] = t_nm
        self.undo_btn.state(["!disabled"])
        self.cal_t.set("")
        self._recalc()
        n = len(OM.points_for(d, self.material, self.setup))
        self.page.app.status(f"已加入 OM 校正點：{self.material} {t_nm:g} nm（「{self.setup}」共 {n} 點）"
                             + ("" if self.res["calibrated"] else "；再加 1 片就能換算厚度"), "ok")
        return True

    def undo_cal(self):
        """取消這個視窗最後加的那個校正點（從校正檔刪掉）。"""
        if not self.added_cal:
            return False
        pt, idx = self.added_cal.pop()
        d = OM.load()
        for k in range(len(d.get("points", [])) - 1, -1, -1):
            q = d["points"][k]
            if all(q.get(key) == pt.get(key) for key in ("material", "t_nm", "C", "setup", "source", "time")):
                del d["points"][k]
                break
        OM.save(d)
        self.afm.pop(idx, None)
        if not self.added_cal:
            self.undo_btn.state(["disabled"])
        self._recalc()
        self.page.app.status(f"已取消剛加的校正點（{pt['t_nm']:g} nm）", "ok")
        return True

    def toggle_all(self):
        on = not all(v.get() for v in self.vars)
        for v in self.vars:
            v.set(on)
        self._preview()

    def add(self):
        page = self.page
        picked = [f for f, v in zip(self.res["flakes"], self.vars) if v.get()]
        if not picked:
            page.app.status("沒有勾任何一片", "warn")
            return []
        page.snapshot()
        out = []
        for f in picked:
            nf = page.add_flake(f["um"], source="boxfind")
            if nf is not None:
                if f["t_nm"] is not None:
                    nf["t_nm"] = round(float(f["t_nm"]), 1)
                out.append(nf)
        if out:
            page.sel = ("flake", out[0]["id"])
        page._fill_flakes()
        page.fill_props()
        page.changed()
        page.app.status(f"已加入 {len(out)} 片 flake（點一下選取，拖頂點調邊框；雙擊邊加點、選頂點按 Delete 刪點）", "ok")
        self.close()
        return out

    def close(self):
        self.page._find_preview = []
        self.page._find_hi = None
        try:
            self.page.canvas.redraw_soon()
        except tk.TclError:
            pass
        self.destroy()
