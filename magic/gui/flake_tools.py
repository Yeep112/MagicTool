"""Flake 頁的其他工具：用 OM 顏色估厚度（實驗室自己的校正）、設計規則檢查（匯出前）。"""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

import numpy as np

from ..layout import drc as DRC
from ..layout import om_thickness as OM
from . import theme as T
from .widgets import fit_label, fit_window

KEY = "Flake"


# ============================================================================================ OM 顏色 → 厚度
def _selected_flake(page):
    if page.sel and page.sel[0] == "flake":
        return page.flake(page.sel[1])
    return page.target_flake()


def _contrast_job(page, done):
    """在背景算選的 flake 和旁邊基板的對比；done(結果 dict) 在主執行緒呼叫。"""
    f = _selected_flake(page)
    ph = page.photo()
    if f is None:
        page.app.status("先在左邊的清單選一片描好的 flake", "warn")
        return False
    if ph is None:
        page.app.status("這個設計還沒有 OM 照片（估厚度要用照片的顏色）", "warn")
        return False
    img = page._image(ph["path"])
    if img is None:
        return False
    pts_px = [page.photo_px(*q) for q in f["pts"]]
    if any(p is None for p in pts_px):
        page.app.status("照片還沒有對位：先完成「對位」那一步", "warn")
        return False
    others = [[page.photo_px(*q) for q in g["pts"]] for g in page.d["flakes"] if g is not f]
    others = [o for o in others if all(p is not None for p in o)]
    mat = f.get("name") or page.mat_var.get()

    def work():
        try:
            arr = np.asarray(img)                       # PIL 照片 → (H, W, 3)；在背景轉（大照片要一點時間）
            fm, sm = OM.masks_for(np.array(pts_px), arr.shape, others)
            c, sub = OM.contrast(arr, fm, sm)
            res = dict(ok=True, C=c, sub=sub, material=mat, flake=f, n_f=int(fm.sum()), n_s=int(sm.sum()))
        except Exception as e:
            res = dict(ok=False, note=str(e), material=mat, flake=f)
        page.app.post(("call", lambda: done(res)))
    page.app.submit(work)
    page.app.status("算 flake 和旁邊基板的顏色對比…", "info")
    return True


def om_estimate(page, done=None):
    def show(res):
        if not res["ok"]:
            page.om_lab.configure(text=f"⚠ {res['note']}", fg=T.WARNING)
            return done and done(res)
        from .flake_find_ui import current_setup
        setup = current_setup(page)
        est = OM.estimate(OM.load(), res["material"], res["C"], setup)
        c = res["C"]
        txt = f"對比 R {c[0]:+.3f}、G {c[1]:+.3f}、B {c[2]:+.3f}"
        if est["ok"]:
            sp = f"（± {est['spread']:.1f}）" if np.isfinite(est.get("spread", np.nan)) and est["spread"] > 0 else ""
            txt = f"{res['material']} 約 {est['t_nm']:.1f} nm{sp}，用「{setup}」的 {est['n']} 個校正點\n" + txt
            if est["note"]:
                txt += "\n⚠ " + est["note"]
            page.app.status(f"OM 顏色估厚度：{res['material']} 約 {est['t_nm']:.1f} nm（參考，最後請用 AFM 確認）", "ok")
        else:
            txt += "\n" + est["note"]
        page.om_lab.configure(text=txt, fg=T.TEXT if est["ok"] else T.MUTED)
        page._om_last = dict(res, est=est)
        if done:
            done(dict(res, est=est))
    return _contrast_job(page, show)


def om_add_point(page, t_nm=None, done=None):
    """把選的 flake 加成校正點（厚度 = AFM 量到的）。t_nm=None → 問使用者。"""
    if t_nm is None:
        t_nm = ask_thickness(page)
        if t_nm is None:
            return False

    def add(res):
        if not res["ok"]:
            page.om_lab.configure(text=f"⚠ {res['note']}", fg=T.WARNING)
            return done and done(res)
        d = OM.load()
        from .flake_find_ui import current_setup
        OM.add_point(d, res["material"], t_nm, res["C"], setup=current_setup(page), source=page.d.get("name", ""),
                     sub_rgb=res["sub"])
        try:
            OM.save(d)
        except OSError as e:
            page.om_lab.configure(text=f"⚠ 存不了校正檔：{e}", fg=T.ERROR)
            return done and done(dict(res, ok=False))
        n = len(OM.points_for(d, res["material"], current_setup(page)))
        page.om_lab.configure(text=f"已加入校正點：{res['material']} {t_nm:g} nm（「{current_setup(page)}」這個材料共 {n} 個）",
                              fg=T.SUCCESS)
        page.app.status(f"OM 厚度校正點已加入（{OM.path()}）", "ok")
        if done:
            done(dict(res, n=n))
    return _contrast_job(page, add)


def ask_thickness(page):
    from tkinter import simpledialog
    return simpledialog.askfloat("加入校正點", "這片 flake 用 AFM 量到的厚度（nm）：", parent=page.app.root,
                                 minvalue=0.1, maxvalue=5000)


# ============================================================================================ 設計規則檢查
def drc_params(page):
    def num(var, d):
        try:
            v = float(var.get())
            return v if v > 0 else d
        except (ValueError, tk.TclError, AttributeError):
            return d
    return num(getattr(page, "drc_w_var", None), DRC.DEFAULTS["min_width"]), \
        num(getattr(page, "drc_s_var", None), DRC.DEFAULTS["min_space"])


def run_drc(page, for_export=False, on_answer=None):
    try:
        page._read_lead_params()
    except Exception:
        pass
    w, s = drc_params(page)
    page.st["drc_w"], page.st["drc_s"] = w, s
    issues = DRC.check(page.d, page.tpl, w, s)
    try:                                                   # v0.48：製程規則（曝光、外圍間距、marker、髒東西）
        from . import flake_fab as FF
        issues = sorted(issues + FF.check(page), key=lambda r: 0 if r["level"] == "error" else 1)
    except Exception:                                      # noqa: BLE001 - 規則檢查壞掉不能擋匯出
        pass
    page._drc_seen = (getattr(page, "_rev", 0), issues)      # v0.107：簡單模式那一句「檢查過沒有問題」用（之後又改 = 不算）
    page.say()
    page.drc_lab.configure(text=DRC.summary(issues), fg=T.SUCCESS if not issues else
                           (T.ERROR if any(r["level"] == "error" for r in issues) else T.WARNING))
    if not issues and for_export:
        if on_answer:
            on_answer(True)
        return issues, None
    dlg = DrcDialog(page, issues, w, s, for_export, on_answer)
    return issues, dlg


class DrcDialog(tk.Toplevel):
    def __init__(self, page, issues, w, s, for_export=False, on_answer=None):
        super().__init__(page.app.root)
        self.page, self.on_answer, self.result = page, on_answer, None
        self.title("設計規則檢查")
        self.configure(bg=T.CARD, padx=14, pady=12)
        self.transient(page.app.root)
        fit_window(self, T.px(620), T.px(460), T.px_min(400), T.px_min(280))
        bf = tk.Frame(self, bg=T.CARD)
        bf.pack(side="bottom", fill="x", pady=(8, 0))
        if for_export:
            ttk.Button(bf, text="先不要匯出", style=f"{KEY}.Ghost.TButton", command=lambda: self.answer(False)).pack(side="right")
            ttk.Button(bf, text="還是要匯出", style=f"{KEY}.Accent.TButton", command=lambda: self.answer(True)).pack(
                side="right", padx=(0, 6))
        else:
            ttk.Button(bf, text="關閉", style=f"{KEY}.Ghost.TButton", command=lambda: self.answer(None)).pack(side="right")
        ne = sum(1 for r in issues if r["level"] == "error")
        from .dialog_head import add_head
        add_head(self, "⌕ 設計規則檢查", KEY, sub=f"最小線寬 {w:g} µm、最小間距 {s:g} µm")
        head = (f"{ne} 個錯誤、{len(issues) - ne} 個提醒" if issues else "沒有問題 ✓") + "（規則在「匯出」那一步可以改）"
        fit_label(tk.Label(self, text=head, bg=T.CARD, fg=T.TEXT, font=T.font(11, "bold"), anchor="w",
                           justify="left")).pack(fill="x")
        self.issues = list(issues[:500])
        if self.issues:
            # v0.44：一行一個問題的清單（以前每個問題一個會換行的標籤：問題多的時候開視窗要半秒以上）；點一下跳到那裡
            fit_label(tk.Label(self, text="點一下就跳到畫布上那個位置（紅色 ✕）", bg=T.CARD, fg=T.MUTED, font=T.font(9),
                               anchor="w", justify="left")).pack(fill="x", pady=(4, 0))
            box = tk.Frame(self, bg=T.CARD)
            box.pack(fill="both", expand=True, pady=(4, 0))
            tv = self.tree = ttk.Treeview(box, columns=("lv", "kind", "msg", "at"), show="headings", height=8,
                                          selectmode="browse")
            for c_, t_, w_, st_ in (("lv", "", 30, False), ("kind", "種類", 70, False), ("msg", "說明", 330, True),
                                    ("at", "位置（µm）", 120, False)):
                tv.heading(c_, text=t_)
                tv.column(c_, width=T.px(w_), minwidth=T.px(24), stretch=st_, anchor="w")
            sb = ttk.Scrollbar(box, orient="vertical", command=tv.yview)
            sbx = ttk.Scrollbar(box, orient="horizontal", command=tv.xview)
            tv.configure(yscrollcommand=sb.set, xscrollcommand=sbx.set)
            sb.pack(side="right", fill="y")
            sbx.pack(side="bottom", fill="x")
            tv.pack(side="left", fill="both", expand=True)
            tv.tag_configure("error", foreground=T.ERROR)
            tv.tag_configure("warn", foreground=T.WARNING)
            for k, r in enumerate(self.issues):
                at = r.get("at")
                pos = f"{float(at[0]):.1f}, {float(at[1]):.1f}" if at is not None and len(at) >= 2 else "—"
                err = r["level"] == "error"
                tv.insert("", "end", iid=str(k), values=("✗" if err else "⚠", r["kind"], r["text"], pos),
                          tags=("error" if err else "warn",))
            tv.bind("<<TreeviewSelect>>", lambda e: self.goto())
            if len(issues) > 500:
                tk.Label(self, text=f"…還有 {len(issues) - 500} 個（先修上面的）", bg=T.CARD, fg=T.MUTED).pack(anchor="w")
        self.protocol("WM_DELETE_WINDOW", lambda: self.answer(False if for_export else None))

    def goto(self):
        """跳到選的那個問題（放大到附近、畫一個 ✕）。"""
        sel = self.tree.selection()
        if not sel:
            return False
        from .flake_more import goto_issue
        return goto_issue(self.page, self.issues[int(sel[0])])

    def answer(self, v):
        self.result = v
        if getattr(self.page, "_issue_mark", None) is not None:      # 關掉：畫布上的 ✕ 一起拿掉
            self.page._issue_mark = None
            self.page.canvas.redraw_soon()
        cb, self.on_answer = self.on_answer, None
        try:
            self.destroy()
        finally:
            if cb:
                cb(v)
