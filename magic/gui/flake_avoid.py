"""Flake 描 flake：「要避開的東西」分級（必須避開 / 盡量避開 / 不用避開），門檻可以改、每一片可以手動指定。

分級的規則在 layout/obstacles.py（不碰 Tk）；這裡是面板、快取、畫布的顏色。門檻存在設計檔（d["avoid"]）。
"""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

import numpy as np

from ..layout import obstacles as OB
from . import theme as T
from .widgets import WrapRow, fit_label

KEY = "Flake"


def contrast_of(img, poly_px):
    """照片（RGB 陣列）上一個多邊形（pixel）和旁邊一圈基板的 OM 對比 (R, G, B)；量不到 → None。背景執行緒可以用。"""
    from ..layout import om_thickness as OM
    try:
        fm, sm = OM.masks_for(np.asarray(poly_px, float), np.asarray(img).shape[:2])
        c, _ = OM.contrast(img, fm, sm)
        return [round(float(v), 4) for v in c]
    except Exception:
        return None


def estimate_t(cal, material, c, setup):
    """有這個材料的校正點、顏色也在校正範圍裡 → 估的厚度（nm），不然 → None。"""
    if c is None or not material:
        return None
    from ..layout import om_thickness as OM
    try:
        est = OM.estimate(cal, material, c, setup)
    except Exception:
        return None
    # 顏色離校正線很遠（超出校正範圍）= 多半不是這種材料：不要硬套厚度，改用對比判斷
    if not est.get("ok") or est.get("note") or not np.isfinite(est.get("t_nm", np.nan)):
        return None
    return round(float(est["t_nm"]), 3)


ROWS = (("min_area", "太小，不用避開", "<", "µm²", 0.5),
        ("max_dist", "太遠，不用避開", ">", "µm", 10.0),
        ("near_dist", "必須避開（近）", "≤", "µm", 5.0),
        ("big_area", "很大，必須避開", "≥", "µm²", 10.0))


class AvoidPanel:
    def __init__(self, page):
        self.page = page
        self._cache = None
        self.vars = {}
        self.show_var = tk.BooleanVar(value=bool(page.st.get("show_ignored", True)))

    # ------------------------------------------------------------------ 資料
    def params(self):
        d = self.page.d
        p = d.get("avoid")
        if not isinstance(p, dict):
            p = d["avoid"] = dict(OB.DEFAULTS)
        for k, v in OB.DEFAULTS.items():
            p.setdefault(k, v)
        return p

    def invalidate(self):
        self._cache = None

    def grades(self):
        if self._cache is None:
            tgt = self.page.target_flake()
            self._cache = OB.grade_all(self.page.d["flakes"], None if tgt is None else np.asarray(tgt["pts"], float),
                                       self.params())
        return self._cache

    def level(self, f):
        g = self.grades()[0].get(f.get("id"))
        return g["level"] if g else "must"

    def info(self, f):
        return self.grades()[0].get(f.get("id"))

    def split(self):
        """建議路線用：(必須避開, 盡量避開) 的多邊形。"""
        tgt = self.page.target_flake()
        return OB.split(self.page.d["flakes"], None if tgt is None else np.asarray(tgt["pts"], float), self.params())

    def split3(self):
        """繞線預覽用：(必須, 盡量, 不用) 的多邊形。"""
        tgt = self.page.target_flake()
        return OB.split3(self.page.d["flakes"], None if tgt is None else np.asarray(tgt["pts"], float), self.params())

    def style(self, f):
        """畫布：(顏色, 線寬, 虛線, 要不要畫)。"""
        lv = self.level(f)
        if lv == "ignore":
            return OB.COLORS["ignore"], 1, (1, 3), bool(self.show_var.get())
        if lv == "soft":
            return OB.COLORS["soft"], 2, (4, 3), True
        return OB.COLORS["must"], 2, (4, 3), True

    # ------------------------------------------------------------------ 面板
    def build(self, f):
        pg = self.page
        tk.Label(f, text="要避開的東西：分級", bg=T.CARD, fg=T.TEXT, font=T.font(9, "bold"), anchor="w").pack(fill="x", pady=(6, 1))
        p = self.params()
        g = tk.Frame(f, bg=T.CARD)
        g.pack(fill="x")
        g.columnconfigure(0, weight=1)
        self.spins = {}
        for r, (k, label, op, unit, step) in enumerate(ROWS):
            tk.Label(g, text=label, bg=T.CARD, fg=OB.COLORS["ignore" if "不用" in label else "must"],
                     font=T.font(9), anchor="w").grid(row=r, column=0, sticky="w")
            tk.Label(g, text=op, bg=T.CARD, fg=T.TEXT, font=T.font(9)).grid(row=r, column=1, padx=(4, 2))
            v = tk.StringVar(value=f"{float(p[k]):g}")
            sp = ttk.Spinbox(g, textvariable=v, from_=0, to=100000, increment=step, width=6,
                             command=lambda k=k: self.set_param(k))
            sp.grid(row=r, column=2, pady=1)
            sp.bind("<Return>", lambda e, k=k: self.set_param(k))
            sp.bind("<FocusOut>", lambda e, k=k: self.set_param(k))
            tk.Label(g, text=unit, bg=T.CARD, fg=T.MUTED, font=T.font(8), anchor="w", width=4).grid(row=r, column=3, sticky="w",
                                                                                                    padx=(2, 0))
            self.vars[k] = v
            self.spins[k] = sp
        # v0.27：很薄的降一級（厚度：手動填的 → OM 顏色估的；都沒有 → OM 對比夠不夠淡）
        self.thin_var = tk.BooleanVar(value=bool(p.get("thin_down", 1.0)))
        tr = tk.Frame(f, bg=T.CARD)
        tr.pack(fill="x", pady=(4, 0))
        self.thin_chk = ttk.Checkbutton(tr, text="很薄的降一級（比較不會短路）", variable=self.thin_var,
                                        style=f"{KEY}.TCheckbutton", command=self._thin_changed)
        self.thin_chk.pack(side="left")
        g2 = tk.Frame(f, bg=T.CARD)
        g2.pack(fill="x")
        for r, (k, label, unit, step, mul) in enumerate((("thin_nm", "厚度 ≤", "nm", 0.1, 1.0),
                                                         ("thin_contrast", "沒有厚度：OM 對比 <", "%", 1.0, 100.0))):
            tk.Label(g2, text=label, bg=T.CARD, fg=T.TEXT, font=T.font(9), anchor="w").grid(row=r, column=0, sticky="w")
            v = tk.StringVar(value=f"{float(p[k]) * mul:g}")
            sp = ttk.Spinbox(g2, textvariable=v, from_=0, to=100000, increment=step, width=6,
                             command=lambda k=k: self.set_param(k))
            sp.grid(row=r, column=1, padx=(4, 2), pady=1)
            sp.bind("<Return>", lambda e, k=k: self.set_param(k))
            sp.bind("<FocusOut>", lambda e, k=k: self.set_param(k))
            tk.Label(g2, text=unit, bg=T.CARD, fg=T.MUTED, font=T.font(8), anchor="w").grid(row=r, column=2, sticky="w")
            self.vars[k] = v
            self.spins[k] = sp
        mr = WrapRow(f, bg=T.CARD, padx=4)
        mr.pack(fill="x", pady=(2, 0))
        mr.add(tk.Label(mr, text="估厚度用的校正", bg=T.CARD, fg=T.TEXT, font=T.font(9)))
        self.mat_var = tk.StringVar(value=self.thin_material())
        self.mat_cb = mr.add(ttk.Combobox(mr, textvariable=self.mat_var, values=self.materials(), width=10))
        self.mat_cb.bind("<<ComboboxSelected>>", lambda e: self._mat_changed())
        self.mat_cb.bind("<Return>", lambda e: self._mat_changed())
        self.thick_btn = mr.add(ttk.Button(mr, text="◐ 估外面的厚度", style=f"{KEY}.Small.TButton",
                                           command=self.measure_all))
        self.sum_lab = fit_label(tk.Label(f, text="", bg=T.CARD, fg=T.TEXT, font=T.font(9), anchor="w", justify="left",
                                          wraplength=T.px(250)), 14)
        self.sum_lab.pack(fill="x", pady=(3, 0))
        r = WrapRow(f, bg=T.CARD, padx=4)
        r.pack(fill="x", pady=(2, 0))
        self.show_chk = r.add(ttk.Checkbutton(r, text="畫布上也畫不用避開的", variable=self.show_var,
                                              style=f"{KEY}.TCheckbutton", command=self._show_changed))
        self.del_btn = r.add(ttk.Button(r, text="⌫ 刪掉不用避開的", style=f"{KEY}.Danger.TButton", command=self.delete_ignored))
        pg._hint(f, "距離 = 到目標 flake 的邊。紅 = 必須避開（建議路線保持安全距離）、橘 = 盡量避開（盡量不壓到）、"
                    "灰點線 = 不用避開（太小或太遠，路線不管它，走得比較直）。選一片可以在右邊手動改。")
        self.refresh()

    def _show_changed(self):
        self.page.st["show_ignored"] = bool(self.show_var.get())
        self.page.app.save_state_soon()
        self.page.canvas.redraw_soon()

    MUL = {"thin_contrast": 100.0}                       # 畫面上用 %，存的是比例

    def set_param(self, k, value=None):
        p = self.params()
        mul = self.MUL.get(k, 1.0)
        txt = str(value if value is not None else self.vars[k].get()).strip()
        try:
            v = max(0.0, float(txt)) / mul
        except ValueError:
            self.vars[k].set(f"{float(p[k]) * mul:g}")
            self.page.app.status("門檻要是數字", "warn")
            return False
        if abs(v - float(p[k])) < 1e-12:
            return False
        p[k] = v
        self.vars[k].set(f"{v * mul:g}")
        self.invalidate()
        self.page._fill_flakes()
        self.page.changed()
        self.refresh()
        return True

    def refresh(self):
        lab = getattr(self, "sum_lab", None)
        if lab is None:
            return
        grades, count = self.grades()
        n = sum(count.values())
        if not n:
            lab.configure(text="還沒有外面的 flake\n（按上面的「⌕ 全部照片一起找」）", fg=T.MUTED)
            self.del_btn.state(["disabled"])
            return
        tgt = self.page.target_flake()
        txt = OB.summary(count) + "\n建議路線只繞開前兩種"
        if tgt is None:
            txt += "\n還沒標目標 flake：距離沒辦法算"
        lab.configure(text=txt, fg=T.TEXT)
        self.del_btn.state(["!disabled"] if count.get("ignore") else ["disabled"])
        for k, v in self.vars.items():
            v.set(f"{float(self.params()[k]) * self.MUL.get(k, 1.0):g}")
        if hasattr(self, "thin_var"):
            self.thin_var.set(bool(self.params().get("thin_down", 1.0)))
        n_thin = sum(1 for g in grades.values() if g.get("thin"))
        if n_thin:
            lab.configure(text=lab.cget("text") + f"\n其中 {n_thin} 個很薄（降一級）")

    # ------------------------------------------------------------------ 很薄的降一級（v0.27）
    def _thin_changed(self):
        self.params()["thin_down"] = 1.0 if self.thin_var.get() else 0.0
        self.invalidate()
        self.page._fill_flakes()
        self.page.changed()

    def materials(self):
        from ..layout import om_thickness as OM
        mats = sorted({p.get("material") for p in OM.load().get("points", []) if p.get("material")})
        for m in ("graphene", "hBN"):
            if m not in mats:
                mats.append(m)
        return mats

    def thin_material(self):
        return self.page.st.get("thin_material") or "graphene"

    def _mat_changed(self):
        m = self.mat_var.get().strip()
        if m and m != self.page.st.get("thin_material"):
            self.page.st["thin_material"] = m
            self.page.app.save_state_soon()
            self.page.app.status(f"估厚度改用「{m}」的校正；按「◐ 估外面的厚度」重新估", "ok")

    def measure_all(self, on_done=None):
        """每一片外面的 flake：用看得到它、倍率最高的那張照片量 OM 對比，有校正點就估厚度（背景做）。"""
        from ..layout import geom
        from ..layout import project as P
        from .flake_autoalign import _load, to_small
        from .flake_find_ui import current_setup
        pg = self.page
        photos = []
        for ph in pg.d["photos"]:
            aff = P.photo_affine(ph)
            if aff is None or not ph.get("size"):
                continue
            W, H = ph["size"]
            foot = aff(np.array([[0, 0], [W, 0], [W, H], [0, H]], float))
            photos.append((aff.info()["um_per_px_x"], ph["path"], aff, foot))
        photos.sort(key=lambda t: t[0])                          # 高倍率先
        jobs = {}
        for f in pg.d["flakes"]:
            if f.get("role") != "other":
                continue
            c = geom.centroid(np.asarray(f["pts"], float))
            hit = next((t for t in photos if geom.inside(t[3], c[0], c[1])), None)
            if hit is not None:
                jobs.setdefault(hit[1], (hit[2], []))[1].append((f["id"], np.asarray(f["pts"], float)))
        if not jobs:
            pg.app.status("沒有外面的 flake，或照片還沒對位", "warn")
            return False
        mat, setup = self.thin_material(), current_setup(pg)
        app = pg.app
        self.thick_btn.state(["disabled"])
        pg.app.status(f"量外面的 flake 的 OM 對比中…（{sum(len(v[1]) for v in jobs.values())} 個，在背景做）")

        def work():
            from ..layout import om_thickness as OM
            cal = OM.load()
            out = {}
            try:
                for path, (aff, items) in jobs.items():
                    img, fsc, _ = _load(path)
                    inv = to_small(aff, fsc).inverse()
                    for fid, pts in items:
                        C = contrast_of(img, inv(pts))
                        out[fid] = (C, estimate_t(cal, mat, C, setup))
            except Exception as e:
                app.post(("call", lambda: self._measured(None, str(e), mat, on_done)))
                return
            app.post(("call", lambda: self._measured(out, None, mat, on_done)))
        app.submit(work)
        return True

    def _measured(self, out, err, mat, on_done=None):
        pg = self.page
        try:
            self.thick_btn.state(["!disabled"])
        except tk.TclError:
            pass
        if err is not None:
            pg.app.status(f"量不到 OM 對比：{err}", "error")
            if on_done:
                on_done(None)
            return
        pg.snapshot()
        n_t = 0
        for f in pg.d["flakes"]:
            if f.get("id") in out:
                C, t = out[f["id"]]
                f.pop("om_C", None)
                f.pop("om_t", None)
                if C is not None:
                    f["om_C"] = C
                if t is not None:
                    f["om_t"] = t
                    n_t += 1
        self.invalidate()
        pg._fill_flakes()
        pg.changed()
        n_thin = sum(1 for g in self.grades()[0].values() if g.get("thin"))
        pg.app.status(f"量好 {len(out)} 個的 OM 對比" + (f"、{n_t} 個用「{mat}」的校正估了厚度" if n_t else
                      f"（「{mat}」沒有校正點：用對比判斷薄不薄）") + f"；{n_thin} 個很薄、降一級", "ok")
        if on_done:
            on_done(out)

    def delete_ignored(self):
        grades, count = self.grades()
        ids = {i for i, g in grades.items() if g["level"] == "ignore"}
        if not ids:
            return 0
        pg = self.page
        pg.snapshot()
        pg.d["flakes"] = [f for f in pg.d["flakes"] if f.get("id") not in ids]
        if pg.sel and pg.sel[0] == "flake" and pg.sel[1] in ids:
            pg.sel = None
        self.invalidate()
        pg._fill_flakes()
        pg.fill_props()
        pg.changed()
        pg.app.status(f"刪掉 {len(ids)} 個不用避開的（太小或太遠）；Ctrl+Z 復原", "ok")
        return len(ids)

    def set_manual(self, f, choice):
        """choice：auto / must / soft / ignore。"""
        cur = f.get("avoid") if f.get("avoid") in OB.LEVELS else "auto"
        if choice == cur:
            return False
        self.page.snapshot()
        if choice == "auto":
            f.pop("avoid", None)
        else:
            f["avoid"] = choice
        self.invalidate()
        self.page._fill_flakes()
        self.page.changed()
        return True
