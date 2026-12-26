"""Flake 頁：⌗ 疊 Raman mapping。

把 Raman 頁畫好的分布圖（峰位、應變、層數…）放到設計圖上，和已對位的 OM 照片疊在一起：
拖曳移動、旋轉 / 比例 / 上下翻轉，或「兩點對齊」（分布圖上一個特徵 → 照片上同一個特徵，點兩組）。
放好之後：
  - 選一片描好的 flake →「◩ 選的 flake → Raman 區域」：Raman 頁只統計那片裡面的點、右下畫那片的平均光譜；
  - Raman 頁的「底圖」選 OM 照片：分布圖直接疊在照片上（Raman 頁的圖、匯出都看得到）。

位置存在設計檔（d["raman_maps"]）：place = 分布圖中心放在設計圖哪裡、旋轉、比例、上下翻轉。
"""
from __future__ import annotations

import os
import tkinter as tk
from tkinter import ttk

import numpy as np

from ..layout.raman_overlay import (footprint, norm, provider_snapshot, record_from_result,
                                    render, render_matrix, solve_two, to_design, to_map)
from . import theme as T
from .widgets import ScrollFrame, WrapRow, fit_label, fit_window

KEY = "Flake"
MAPS = "raman_maps"
MAP_NAME = "Raman mapping（分布圖）"


def raman_result(app):
    """Raman 頁最後一次畫的 mapping（第一個能讀的檔）：(row, params) 或 (None, 說明)。"""
    rp = app.pages.get("Raman")
    last = getattr(rp, "last", None) if rp is not None else None
    if not last or last["analysis"].name != MAP_NAME:
        return None, "先到 Raman 頁畫一次「Raman mapping（分布圖）」（想疊什麼就畫什麼：峰位、應變、層數…）"
    row = next((r for r in (last.get("data") or []) if "error" not in r), None)
    if row is None:
        return None, "Raman 頁的 mapping 沒有畫成功"
    return row, last["params"]


def layer_records(page):
    """給畫布的圖層（放在照片上面）。"""
    from ..layout.affine import Affine
    out = []
    cache = page.__dict__.setdefault("_map_imgs", {})
    for rec in page.d.get(MAPS, []):
        if not rec.get("visible", True):
            continue
        key = (rec["id"], rec.get("cmap"), tuple(rec.get("clim") or ()), len(rec["val"]))
        hit = cache.get(rec["id"])
        if hit is None or hit[0] != key:
            img, _ = render(rec)
            cache[rec["id"]] = hit = (key, img)
        _, M = render_matrix(rec, hit[1])
        out.append({"img": hit[1], "rgba": hit[1], "aff": Affine(M), "alpha": float(rec.get("alpha", 0.6)),
                    "visible": True, "id": rec["id"], "aligned": True, "raman_map": True})
    return out


def draw_overlay(page, cv):
    """目前選的分布圖：外框（虛線）、兩點對齊點到一半的記號。"""
    rec = current(page)
    if rec is None or not rec.get("visible", True):
        return
    fp = footprint(rec)
    cv.poly([tuple(q) for q in fp], outline="#7c3aed", width=2, dash=(6, 3))
    cv.text(fp[3][0], fp[3][1], f"⌗ {rec['label']}", "#5b21b6", 9, anchor="sw")
    pend = getattr(page, "_map_pairs", None) or []
    for k, (m, d) in enumerate(pend):
        q = to_design(rec, [m])[0]
        cv.cross(q[0], q[1], 7, "#7c3aed", f"{k + 1}")
        if d is not None:
            cv.cross(d[0], d[1], 7, "#dc2626", f"{k + 1}′")


def current(page):
    lst = page.d.get(MAPS, [])
    cid = getattr(page, "_map_cur", None)
    rec = next((r for r in lst if r["id"] == cid), None)
    return rec or (lst[-1] if lst else None)


# ============================================================================================ 給 Raman 頁疊 OM 用
def refresh_provider(page):
    """（主執行緒）整理每個 mapping 檔要用哪張照片、mapping 座標 → 照片 pixel；Raman 頁在背景計算時只讀這份。"""
    from ..raman import mapping as RM
    snap = provider_snapshot(page.d, page.photo())
    page._map_snap = snap
    RM.set_overlay_provider(lambda path, s=snap: s.get(norm(path)))
    return snap


# ============================================================================================ 動作（畫布、按鈕）
def add_from_raman(page):
    row, p = raman_result(page.app)
    if row is None:
        page.app.status(p, "warn")
        return None
    sel = page.flake(page.sel[1]) if page.sel and page.sel[0] == "flake" else None
    if sel is not None:
        center = np.asarray(sel["pts"], float).mean(axis=0)
    else:
        w, h = page.canvas.size()
        center = np.array(page.canvas.s2w(w / 2, h / 2), float)
    rec = record_from_result(row, p, center)
    page.snapshot()
    page.d.setdefault(MAPS, []).append(rec)
    page._map_cur = rec["id"]
    page._sync_photos()
    page.changed()
    page.app.status(f"已放上「{rec['label']}」的 {rec['qty']}：拖曳移動，或用「⊙ 兩點對齊」對準照片", "ok")
    return rec


def remove(page, rec):
    page.snapshot()
    page.d[MAPS] = [r for r in page.d.get(MAPS, []) if r["id"] != rec["id"]]
    page.__dict__.get("_map_imgs", {}).pop(rec["id"], None)
    page._map_cur = None
    page._sync_photos()
    page.changed()


def set_place(page, rec, pl, snapshot=True):
    if snapshot:
        page.snapshot()
    rec["place"] = pl
    page._sync_photos()
    page.changed()


def on_click(page, x, y):
    """畫布的「mapmove」「mapalign」模式。回傳 True = 處理了。"""
    rec = current(page)
    if rec is None:
        page.cancel_mode()
        return True
    if page.mode == "mapmove":
        page.snapshot()
        page._map_drag = (x, y, rec["place"]["cx"], rec["place"]["cy"])
        return True
    if page.mode == "mapalign":
        pairs = page.__dict__.setdefault("_map_pairs", [])
        if not pairs or pairs[-1][1] is not None:
            pairs.append((tuple(to_map(rec, [(x, y)])[0]), None))
            page.app.status(f"第 {len(pairs)} 組：現在點照片上「同一個」特徵", "info")
        else:
            pairs[-1] = (pairs[-1][0], (x, y))
            done = sum(1 for _, d in pairs if d is not None)
            if done >= 2:
                set_place(page, rec, solve_two(rec, pairs))
                page._map_pairs = []
                pl = rec["place"]
                page.cancel_mode()
                page.app.status(f"對齊好了：旋轉 {pl['rot']:.1f}°、比例 {pl['scale']:.3f}"
                                + ("（比例和 1 差很多：確認點的是同一個特徵）" if abs(pl["scale"] - 1) > 0.1 else ""), "ok")
                dlg = getattr(page, "_map_dlg", None)
                if dlg is not None and dlg.winfo_exists():
                    dlg.fill()
            else:
                set_place(page, rec, solve_two(rec, [q for q in pairs if q[1] is not None]))
                page.app.status("已經移過去了：再點一組（分布圖上另一個特徵 → 照片上同一個）就會轉正、對比例", "info")
        page.canvas.redraw_soon()
        return True
    return False


def on_drag(page, x, y):
    st = getattr(page, "_map_drag", None)
    rec = current(page)
    if page.mode != "mapmove" or st is None or rec is None:
        return False
    x0, y0, cx, cy = st
    rec["place"]["cx"], rec["place"]["cy"] = cx + (x - x0), cy + (y - y0)
    for r in page.canvas.photos:                            # 只換位置（照片不用重畫）
        if r.get("id") == rec["id"]:
            _, M = render_matrix(rec, r["img"])
            from ..layout.affine import Affine
            r["aff"] = Affine(M)
    page.canvas.redraw_soon(15)
    return True


def on_release(page, x, y):
    if page.mode != "mapmove" or getattr(page, "_map_drag", None) is None:
        return False
    page._map_drag = None
    page._sync_photos()
    page.changed()
    return True


def flake_roi(page, rec=None, fid=None):
    """選的 flake → Raman 頁 mapping 的「區域」（mapping 座標），切到 Raman 頁重畫。回傳區域字串。"""
    from ..raman.mapping import roi_text
    rec = rec or current(page)
    if rec is None:
        page.app.status("先放一張 Raman 分布圖", "warn")
        return None
    fid = fid or (page.sel[1] if page.sel and page.sel[0] == "flake" else None)
    f = page.flake(fid) if fid else None
    if f is None:
        page.app.status("先在畫布上點選一片描好的 flake", "warn")
        return None
    text = roi_text(to_map(rec, f["pts"]))
    app = page.app
    rp = app.pages["Raman"]
    app.segment.select("Raman")
    if rp.current is None or rp.current.name != MAP_NAME:
        rp.features.select(MAP_NAME)
        rp.select_analysis(MAP_NAME)
    path = rec["path"]
    have = {os.path.normcase(q) for q in rp.data.selected_paths()}
    if os.path.normcase(path) not in have:
        if rp.data.tree.exists(path):
            rp.data.tree.selection_set([path])
        elif os.path.isfile(path):
            rp.data.set_folder(os.path.dirname(path), select=[path])
        else:
            app.status(f"找不到 mapping 檔 {path}", "warn")
    rp.panel().set_texts({"roi": text})
    rp.schedule_plot(30)
    app.status(f"Raman 頁只算「{f.get('name', 'flake')}」裡面的點（右下是那片的平均光譜）；清空「區域」= 全部", "ok")
    return text


# ============================================================================================ 視窗
class RamanOverlayDialog(tk.Toplevel):
    """放分布圖：選哪一張、不透明度、旋轉 / 比例 / 上下翻轉、拖曳移動、兩點對齊、flake 當區域。"""

    def __init__(self, page):
        super().__init__(page.app.root)
        self.page = page
        self.title("疊 Raman mapping")
        self.configure(bg=T.CARD, padx=14, pady=12)
        self.transient(page.app.root)
        fit_window(self, T.px(520), T.px(470), T.px_min(380), T.px_min(320))
        from .dialog_head import add_head
        add_head(self, "◫ 疊 Raman mapping", KEY, sub="分布圖放到照片上")
        bf = tk.Frame(self, bg=T.CARD)
        bf.pack(side="bottom", fill="x", pady=(8, 0))
        ttk.Button(bf, text="關閉", style=f"{KEY}.Ghost.TButton", command=self.destroy).pack(side="right")
        self.msg = fit_label(tk.Label(self, text="", bg=T.CARD, fg=T.MUTED, font=T.font(9), anchor="w", justify="left"))
        self.msg.pack(side="bottom", fill="x", pady=(6, 0))
        sf = ScrollFrame(self, bg=T.CARD)
        sf.pack(fill="both", expand=True)
        b = sf.body
        fit_label(tk.Label(b, text="把 Raman 頁畫好的分布圖放到照片上：先「＋ 加入」，再拖曳或兩點對齊。放好之後可以拿描好的 "
                                   "flake 當 Raman 的區域，Raman 頁的「底圖」也能選 OM 照片。",
                           bg=T.CARD, fg=T.MUTED, font=T.font(9), anchor="w", justify="left")).pack(fill="x")
        r1 = WrapRow(b, bg=T.CARD, padx=4)
        r1.pack(fill="x", pady=(8, 0))
        self.pick = tk.StringVar()
        self.pick_cb = ttk.Combobox(r1, textvariable=self.pick, state="readonly", width=26)
        self.pick_cb.bind("<<ComboboxSelected>>", lambda e: self._picked())
        r1.add(self.pick_cb, padx=0)
        r1.add(ttk.Button(r1, text="＋ 從 Raman 頁加入", style=f"{KEY}.Small.TButton", command=self.add))
        self.rm_btn = ttk.Button(r1, text="移除", style=f"{KEY}.Small.TButton", command=self.remove)
        r1.add(self.rm_btn)
        r2 = tk.Frame(b, bg=T.CARD)
        r2.pack(fill="x", pady=(8, 0))
        tk.Label(r2, text="不透明度", bg=T.CARD, font=T.font(9)).pack(side="left")
        self.alpha = tk.DoubleVar(value=0.6)
        ttk.Scale(r2, from_=0.1, to=1.0, variable=self.alpha, command=lambda v: self.set_alpha()).pack(
            side="left", fill="x", expand=True, padx=6)
        self.show_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(r2, text="顯示", variable=self.show_var, style=f"{KEY}.TCheckbutton",
                        command=self.set_visible).pack(side="left")
        r3 = WrapRow(b, bg=T.CARD, padx=4)
        r3.pack(fill="x", pady=(8, 0))
        self.rot = tk.StringVar(value="0")
        self.scale = tk.StringVar(value="1")
        self.flip = tk.BooleanVar(value=False)
        r3.add(tk.Label(r3, text="旋轉", bg=T.CARD, font=T.font(9)), padx=0)
        e1 = ttk.Entry(r3, textvariable=self.rot, width=6)
        r3.add(e1)
        r3.add(tk.Label(r3, text="°　比例", bg=T.CARD, font=T.font(9)))
        e2 = ttk.Entry(r3, textvariable=self.scale, width=6)
        r3.add(e2)
        r3.add(ttk.Checkbutton(r3, text="上下翻轉", variable=self.flip, style=f"{KEY}.TCheckbutton",
                               command=self.apply_place))
        r3.add(ttk.Button(r3, text="套用", style=f"{KEY}.Small.TButton", command=self.apply_place))
        for e in (e1, e2):
            e.bind("<Return>", lambda ev: self.apply_place())
        r4 = WrapRow(b, bg=T.CARD, padx=4)
        r4.pack(fill="x", pady=(8, 0))
        r4.add(ttk.Button(r4, text="✥ 拖曳移動", style=f"{KEY}.Ghost.TButton", command=lambda: self.mode("mapmove")),
               padx=0)
        r4.add(ttk.Button(r4, text="⊙ 兩點對齊", style=f"{KEY}.Ghost.TButton", command=lambda: self.mode("mapalign")))
        r4.add(ttk.Button(r4, text="◩ 選的 flake → Raman 區域", style=f"{KEY}.Accent.TButton", command=self.roi))
        fit_label(tk.Label(b, text="兩點對齊：先點分布圖上一個認得出來的地方（flake 的角、邊），再點照片上同一個地方；"
                                   "點兩組就會自動轉正、對比例。Raman 的 y 方向和照片相反時勾「上下翻轉」。",
                           bg=T.CARD, fg=T.MUTED, font=T.font(9), anchor="w", justify="left")).pack(fill="x", pady=(6, 0))
        self.fill()

    def fill(self):
        lst = self.page.d.get(MAPS, [])
        self.pick_cb.configure(values=[f"{r['label']}：{r['qty']}" for r in lst])
        rec = current(self.page)
        if rec is None:
            self.pick.set("")
            self.rm_btn.state(["disabled"])
            self.msg.configure(text="還沒有放分布圖：先到 Raman 頁畫 mapping，再按「＋ 從 Raman 頁加入」", fg=T.MUTED)
            return
        self.rm_btn.state(["!disabled"])
        self.pick_cb.current(lst.index(rec))
        pl = rec["place"]
        self.rot.set(f"{pl.get('rot', 0):.2f}".rstrip("0").rstrip("."))
        self.scale.set(f"{pl.get('scale', 1):.4f}".rstrip("0").rstrip("."))
        self.flip.set(bool(pl.get("flip")))
        self.alpha.set(float(rec.get("alpha", 0.6)))
        self.show_var.set(bool(rec.get("visible", True)))

    def _picked(self):
        i = self.pick_cb.current()
        lst = self.page.d.get(MAPS, [])
        if 0 <= i < len(lst):
            self.page._map_cur = lst[i]["id"]
        self.fill()
        self.page.canvas.redraw_soon()

    def add(self):
        rec = add_from_raman(self.page)
        if rec is not None:
            self.fill()
            self.msg.configure(text=f"已放上：中心在{'選的 flake' if self.page.sel else '畫面中間'}。接著拖曳或兩點對齊。",
                               fg=T.SUCCESS)
        return rec

    def remove(self):
        rec = current(self.page)
        if rec is not None:
            remove(self.page, rec)
            self.fill()

    def set_alpha(self):
        rec = current(self.page)
        if rec is None:
            return
        rec["alpha"] = round(float(self.alpha.get()), 2)
        for r in self.page.canvas.photos:
            if r.get("id") == rec["id"]:
                r["alpha"] = rec["alpha"]
        self.page.canvas.redraw_soon(30)
        self.page.dirty = True

    def set_visible(self):
        rec = current(self.page)
        if rec is None:
            return
        rec["visible"] = bool(self.show_var.get())
        self.page._sync_photos()
        self.page.changed()

    def apply_place(self):
        rec = current(self.page)
        if rec is None:
            return False
        try:
            rot = float(self.rot.get())
            sc = float(self.scale.get())
        except ValueError:
            self.msg.configure(text="旋轉、比例要填數字", fg=T.WARNING)
            return False
        if not 0.01 < sc < 100:
            self.msg.configure(text="比例要在 0.01–100 之間（1 = Raman 的 1 µm 等於設計圖的 1 µm）", fg=T.WARNING)
            return False
        pl = dict(rec["place"], rot=rot, scale=sc, flip=bool(self.flip.get()))
        set_place(self.page, rec, pl)
        self.msg.configure(text="已套用（中心位置不變）", fg=T.SUCCESS)
        return True

    def mode(self, m):
        if current(self.page) is None:
            self.msg.configure(text="先「＋ 從 Raman 頁加入」一張分布圖", fg=T.WARNING)
            return
        self.page._map_pairs = []
        self.page.start_mode(m)
        self.msg.configure(text={"mapmove": "在畫布上按住拖曳，分布圖跟著移動；Esc 結束",
                                 "mapalign": "先點分布圖上的特徵，再點照片上同一個特徵（兩組）；Esc 取消"}[m], fg=T.TEXT)

    def roi(self):
        return flake_roi(self.page)
