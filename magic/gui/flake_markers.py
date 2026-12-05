"""Flake 對位：每個 marker 的誤差箭頭（放大顯示），可以編輯。

自動對位 / 精修配到的每一對（照片上的 marker 中心 ↔ 設計圖上的 marker 中心）存在 photo["auto"]["pairs"]。
畫布上從設計圖的 marker 中心畫一支箭頭到「照片算出來的位置」，長度放大 ×N（自動：最長的箭頭約 40 個螢幕 pixel），
顏色：綠 < 1 個照片 pixel、橘 1–3、紅 > 3；不用的 marker 是灰色虛線。

編輯（第 2 步、選取模式）：
  ‧ 點箭頭（或下面清單的一列）→ 選這個 marker，看它的誤差；畫面上紫色十字 = 照片上量到的中心（真實位置）。
  ‧ 拖紫色十字（或箭頭尖端）→ 把量到的中心移到照片上 marker 真正的中心，放開後重新擬合。
  ‧ Delete（或「排除 / 加回」、清單上雙擊）→ 這個 marker 不用 / 再用，馬上重新擬合。
  ‧ 每一次編輯都可以 Ctrl+Z 復原。計算都很輕（最小平方），在主執行緒做。
"""
from __future__ import annotations

import math
import tkinter as tk
from tkinter import ttk

import numpy as np

from ..layout import autoalign as AA
from ..layout import project as P
from . import theme as T
from .widgets import WrapRow, fit_label

KEY = "Flake"
GAINS = ("自動", "×1", "×10", "×50", "×200", "×1000")
KS = ("2×", "2.5×", "3×", "4×", "關")              # 離群：誤差比其他的 RMS 大幾倍（「關」= 對位後不自動找）
COLORS = {"ok": "#16a34a", "warn": "#f59e0b", "bad": "#dc2626", "off": "#9ca3af"}
MEAS = "#7c3aed"
HIT_PX = 10


class MarkerErrors:
    def __init__(self, page):
        self.page = page
        self.sel = None                  # 選取的 pair 編號
        self.drag = None
        self._fit = None
        self._fit_key = None
        self.var = tk.BooleanVar(value=bool(page.st.get("mk_show", True)))
        self.gain_var = tk.StringVar(value=page.st.get("mk_gain", "自動"))
        if self.gain_var.get() not in GAINS:
            self.gain_var.set("自動")
        self.k_var = tk.StringVar(value=page.st.get("mk_k", "3×"))
        if self.k_var.get() not in KS:
            self.k_var.set("3×")

    # ------------------------------------------------------------------ 面板
    def build(self, f):
        pg = self.page
        pg._sec(f, "⊙ 每個 marker 的誤差（箭頭放大）")
        r = WrapRow(f, bg=T.CARD, padx=4)
        r.pack(fill="x")
        self.show_chk = r.add(ttk.Checkbutton(r, text="畫誤差箭頭", variable=self.var, style=f"{KEY}.TCheckbutton",
                                              command=self._show_changed))
        lab = tk.Label(r, text="放大", bg=T.CARD, fg=T.TEXT, font=T.font(9))
        r.add(lab)
        self.gain_cb = r.add(ttk.Combobox(r, textvariable=self.gain_var, values=GAINS, state="readonly", width=7))
        self.gain_cb.bind("<<ComboboxSelected>>", lambda e: self._gain_changed())
        tf = tk.Frame(f, bg=T.CARD)
        tf.pack(fill="x", pady=(4, 0))
        self.tree = ttk.Treeview(tf, columns=("n", "err", "dx", "dy", "use"), show="headings", height=5,
                                 style=f"{KEY}.Treeview", selectmode="browse")
        for c, t, w in (("n", "#", 34), ("err", "誤差 µm", 70), ("dx", "x", 60), ("dy", "y", 60), ("use", "用", 36)):
            self.tree.heading(c, text=t)
            self.tree.column(c, width=T.px(w), minwidth=T.px(28), anchor="center", stretch=c == "err")
        ys = ttk.Scrollbar(tf, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=ys.set)
        self.tree.pack(side="left", fill="x", expand=True)
        ys.pack(side="right", fill="y")
        for c, col in COLORS.items():
            self.tree.tag_configure(c, foreground=col)
        self.tree.bind("<<TreeviewSelect>>", lambda e: self._tree_pick())
        self.tree.bind("<Double-1>", lambda e: self.toggle())
        self.tree.bind("<space>", lambda e: (self.toggle(), "break")[1])
        self.tree.bind("<Delete>", lambda e: (self.toggle(), "break")[1])
        # v0.27：離群的 marker（誤差 > k × 其他的 RMS）對位後自動標灰，確認一下
        self.pend = tk.Frame(f, bg=T.mix_color(T.WARNING, "#ffffff", 0.85), padx=6, pady=4)
        self.pend_lab = fit_label(tk.Label(self.pend, text="", bg=self.pend.cget("bg"), fg=T.TEXT, font=T.font(9),
                                           anchor="w", justify="left", wraplength=T.px(240)), 12)
        self.pend_lab.pack(fill="x")
        pr = WrapRow(self.pend, bg=self.pend.cget("bg"), padx=4)
        pr.pack(fill="x", pady=(3, 0))
        self.confirm_btn = pr.add(ttk.Button(pr, text="✓ 確認排除", style=f"{KEY}.Accent.TButton", command=self.confirm))
        self.restore_btn = pr.add(ttk.Button(pr, text="↺ 加回來", style=f"{KEY}.Small.TButton", command=self.restore))
        r3 = WrapRow(f, bg=T.CARD, padx=4)
        r3.pack(fill="x", pady=(4, 0))
        self.out_btn = r3.add(ttk.Button(r3, text="⌧ 找離群的", style=f"{KEY}.Small.TButton", command=self.find_outliers))
        r3.add(tk.Label(r3, text="誤差 >", bg=T.CARD, fg=T.TEXT, font=T.font(9)))
        self.k_cb = r3.add(ttk.Combobox(r3, textvariable=self.k_var, values=KS, state="readonly", width=5))
        self.k_cb.bind("<<ComboboxSelected>>", lambda e: self._k_changed())
        r3.add(tk.Label(r3, text="× 其他的 RMS", bg=T.CARD, fg=T.TEXT, font=T.font(9)))
        self._r3 = r3
        r2 = WrapRow(f, bg=T.CARD, padx=4)
        r2.pack(fill="x", pady=(4, 0))
        self.toggle_btn = r2.add(ttk.Button(r2, text="排除 / 加回", style=f"{KEY}.Small.TButton", command=self.toggle))
        self.look_btn = r2.add(ttk.Button(r2, text="⌕ 看這個 marker", style=f"{KEY}.Small.TButton", command=self.look))
        self.all_btn = r2.add(ttk.Button(r2, text="↺ 全部加回", style=f"{KEY}.Small.TButton", command=self.all_on))
        self.sum_lab = fit_label(tk.Label(f, text="", bg=T.CARD, fg=T.TEXT, font=T.font(9), anchor="w", justify="left",
                                          wraplength=T.px(250)), 14)
        self.sum_lab.pack(fill="x", pady=(2, 0))
        pg._hint(f, "箭頭從設計圖的 marker 指向照片算出來的位置（放大顯示）：綠 < 1 pixel、橘 1–3、紅 > 3。"
                    "點箭頭選它；拖紫色十字到照片上 marker 真正的中心；Delete 不用這個 marker。放開或排除後馬上重新擬合。")
        self.refresh()

    def _show_changed(self):
        self.page.st["mk_show"] = bool(self.var.get())
        self.page.app.save_state_soon()
        self.page.canvas.redraw_soon()

    def _k_changed(self):
        self.page.st["mk_k"] = self.k_var.get()
        self.page.app.save_state_soon()

    def k(self):
        v = self.k_var.get()
        return None if v == "關" else float(v.rstrip("×"))

    def _gain_changed(self):
        self.page.st["mk_gain"] = self.gain_var.get()
        self.page.app.save_state_soon()
        self.page.canvas.redraw_soon()

    # ------------------------------------------------------------------ 資料
    def photo(self):
        ph = self.page.photo()
        if ph is None or not ph.get("affine"):
            return None
        return ph if (ph.get("auto") or {}).get("pairs") else None

    def pairs(self, ph=None):
        ph = ph if ph is not None else self.photo()
        return ((ph or {}).get("auto") or {}).get("pairs") or []

    def fit(self, ph=None):
        """目前的誤差（不改照片）；拖曳中用拖之前的轉換算（十字才會跟著滑鼠）。"""
        ph = ph if ph is not None else self.photo()
        if ph is None:
            return None
        aff0 = P.photo_affine(ph)
        if self.drag is not None:
            pairs = self.pairs(ph)
            res = [tuple(aff0(np.asarray(p["px"], float)) - np.asarray(p["um"], float)) for p in pairs]
            err = [math.hypot(*r) for r in res]
            on = [e for e, p in zip(err, pairs) if p.get("on", True)]
            return {"aff": aff0, "res": res, "err": err, "n": len(on),
                    "rms": float(np.sqrt(np.mean(np.square(on)))) if on else float("nan"), "max": max(on) if on else float("nan")}
        return AA.fit_pairs(self.pairs(ph), fallback=aff0)

    def um_per_px(self, ph):
        return float(math.sqrt(abs(np.linalg.det(np.asarray(ph["affine"], float)[:, :2]))))

    def gain(self, fit):
        g = self.gain_var.get()
        if g != "自動":
            return float(g.lstrip("×"))
        return float(AA.arrow_gain(fit["err"], 1.0 / max(self.page.canvas.s, 1e-12)))

    def level(self, ph, p, err):
        return AA.err_level(err, self.um_per_px(ph)) if p.get("on", True) else "off"

    # ------------------------------------------------------------------ 清單
    def refresh(self):
        tree = getattr(self, "tree", None)
        if tree is None:
            return
        ph = self.photo()
        tree.delete(*tree.get_children())
        if ph is None:
            cur = self.page.photo()
            if cur is None:
                txt = "先開照片、自動對位"
            elif not cur.get("affine"):
                txt = "這張還沒對位"
            elif (cur.get("auto") or {}).get("ref"):
                txt = "這張沒有完整的 marker（從別張照片接過來的），沒有誤差箭頭"
            else:
                txt = "按「⊛ 自動對位」或「◎ 用所有 marker 精修」後，這裡會列出每個 marker 的誤差"
            self.sum_lab.configure(text=txt, fg=T.MUTED)
            for b in (self.toggle_btn, self.look_btn, self.all_btn, self.out_btn):
                b.state(["disabled"])
            self.sel = None
            self.pend.pack_forget()
            return
        pairs = self.pairs(ph)
        fit = self.fit(ph)
        if self.sel is not None and self.sel >= len(pairs):
            self.sel = None
        for i, (p, r, e) in enumerate(zip(pairs, fit["res"], fit["err"])):
            tree.insert("", "end", iid=str(i), values=(i + 1, f"{e:.3f}", f"{r[0]:+.3f}", f"{r[1]:+.3f}",
                                                      "✓" if p.get("on", True) else ("待確認" if p.get("auto_off") else "—")),
                        tags=(self.level(ph, p, e),))
        if self.sel is not None:
            self._prog = str(self.sel)                # 程式選的：等一下的 <<TreeviewSelect>> 不要當成點了清單
            tree.selection_set(str(self.sel))
            tree.see(str(self.sel))
        n_on = sum(1 for p in pairs if p.get("on", True))
        worst = int(np.argmax([e if p.get("on", True) else -1 for p, e in zip(pairs, fit["err"])])) if n_on else None
        txt = (f"用 {n_on} / {len(pairs)} 個 marker\nRMS {fit['rms']:.3g} µm、最大 {fit['max']:.3g} µm（#{worst + 1}）"
               if n_on else "全部都排除了：至少要用 2 個")
        if fit.get("note"):
            txt += f"\n{fit['note']}"
        lv = AA.err_level(fit["max"], self.um_per_px(ph)) if n_on else "bad"
        self.sum_lab.configure(text=txt, fg={"ok": T.SUCCESS, "warn": T.WARNING, "bad": T.ERROR}[lv])
        self.toggle_btn.state(["!disabled"] if self.sel is not None else ["disabled"])
        self.look_btn.state(["!disabled"] if self.sel is not None else ["disabled"])
        self.all_btn.state(["!disabled"] if n_on < len(pairs) else ["disabled"])
        self.out_btn.state(["!disabled"] if n_on >= 5 else ["disabled"])
        pend = [i for i, p in enumerate(pairs) if p.get("auto_off")]
        if pend:
            k = (ph.get("auto") or {}).get("out_k") or self.k() or 3
            es = "、".join(f"#{i + 1}（{fit['err'][i]:.2f} µm）" for i in pend[:6]) + ("…" if len(pend) > 6 else "")
            self.pend_lab.configure(text=f"⚠ 自動排除了 {len(pend)} 個離群的 marker（誤差 > {k:g} × 其他的 RMS）：{es}。"
                                         "看一下灰色的箭頭，沒問題就確認；不對就加回來。")
            if not self.pend.winfo_manager():
                self.pend.pack(fill="x", pady=(4, 0), before=self._r3)
        else:
            self.pend.pack_forget()

    def _tree_pick(self):
        s = self.tree.selection()
        prog, self._prog = getattr(self, "_prog", None), None
        if not s or s[0] == prog:
            return
        i = int(s[0])
        if i != self.sel:
            self.sel = i
            self.toggle_btn.state(["!disabled"])
            self.look_btn.state(["!disabled"])
            self.page.canvas.redraw_soon()
            self.say(i)

    def say(self, i):
        ph = self.photo()
        if ph is None or i is None:
            return
        fit = self.fit(ph)
        p = self.pairs(ph)[i]
        r, e = fit["res"][i], fit["err"][i]
        self.page.app.status(f"marker #{i + 1}：誤差 {e:.3f} µm（x {r[0]:+.3f}、y {r[1]:+.3f}；"
                             f"{e / self.um_per_px(ph):.2f} 個 pixel）{'' if p.get('on', True) else '　（沒有用）'}；"
                             "拖紫色十字修正位置，Delete 排除 / 加回", "ok")

    # ------------------------------------------------------------------ 畫
    def visible_now(self):
        pg = self.page
        return bool(self.var.get()) and pg.step == 1 and pg.mode == "select" and self.photo() is not None

    def draw(self, cv):
        if not self.visible_now():
            return
        ph = self.photo()
        fit = self.fit(ph)
        if fit is None or not fit["res"]:
            return
        g = self.gain(fit)
        pairs = self.pairs(ph)
        many = len(pairs) > 40
        x0, y0, x1, y1 = cv.view_box()
        for i, (p, r, e) in enumerate(zip(pairs, fit["res"], fit["err"])):
            c = p["um"]
            tip = (c[0] + g * r[0], c[1] + g * r[1])
            if not (min(c[0], tip[0]) <= x1 and max(c[0], tip[0]) >= x0 and min(c[1], tip[1]) <= y1 and max(c[1], tip[1]) >= y0):
                continue
            lv = self.level(ph, p, e)
            col = COLORS[lv]
            sel = i == self.sel
            u0, v0 = cv.w2s(*c)
            u1, v1 = cv.w2s(*tip)
            cv.cv.create_oval(u0 - 3, v0 - 3, u0 + 3, v0 + 3, fill=col, outline="#ffffff", tags=("mkerr",))
            if math.hypot(u1 - u0, v1 - v0) >= 3:
                cv.cv.create_line(u0, v0, u1, v1, fill="#ffffff", width=5 if sel else 4, tags=("mkerr",))
                cv.cv.create_line(u0, v0, u1, v1, fill=col, width=3 if sel else 2, arrow="last", arrowshape=(10, 12, 4),
                                  dash=() if lv != "off" else (4, 3), tags=("mkerr", f"mk{i}"))
            if sel:
                cv.cv.create_oval(u0 - 9, v0 - 9, u0 + 9, v0 + 9, outline="#f97316", width=2, tags=("mkerr",))
                m = (c[0] + r[0], c[1] + r[1])
                cv.cross(m[0], m[1], 10, MEAS)
                cv.text(c[0], c[1], f"  #{i + 1}  {e:.3f} µm", "#7c2d12", 9, anchor="w")
            elif not many or p.get("auto_off"):
                cv.cv.create_text(u0 + 6, v0 - 6, text=f"{i + 1}" + ("？" if p.get("auto_off") else ""),
                                  fill="#6b7280" if p.get("auto_off") else col, anchor="sw", font=T.font_exact(8, "bold"),
                                  tags=("mkerr",))
        n_on = fit["n"]
        txt = f"marker 誤差箭頭 ×{g:g}（綠 < 1 px、橘 1–3、紅 > 3）　用 {n_on} / {len(pairs)} 個、RMS {fit['rms']:.3g} µm"
        tid = cv.cv.create_text(14, 18, text=txt, anchor="w", fill="#111827", font=T.font_exact(9, "bold"), tags=("mkerr",))
        bb = cv.cv.bbox(tid)
        if bb:
            rid = cv.cv.create_rectangle(bb[0] - 6, bb[1] - 3, bb[2] + 6, bb[3] + 3, fill="#ffffff", outline="#e5e7eb",
                                         tags=("mkerr",))
            cv.cv.tag_lower(rid, tid)

    # ------------------------------------------------------------------ 點、拖
    def hit(self, u, v):
        """螢幕 (u, v) 附近的 marker → (編號, "meas" / "tip" / "des") 或 None。"""
        if not self.visible_now():
            return None
        ph = self.photo()
        fit = self.fit(ph)
        cv = self.page.canvas
        g = self.gain(fit)
        best = None
        for i, (p, r) in enumerate(zip(self.pairs(ph), fit["res"])):
            c = p["um"]
            cands = [("des", c), ("tip", (c[0] + g * r[0], c[1] + g * r[1]))]
            if i == self.sel:
                cands.insert(0, ("meas", (c[0] + r[0], c[1] + r[1])))
            for kind, q in cands:
                su, sv = cv.w2s(*q)
                d = math.hypot(su - u, sv - v)
                if d <= HIT_PX and (best is None or d < best[0] - 0.5 or (kind == "meas" and d <= best[0] + 2)):
                    best = (d, i, kind)
        return (best[1], best[2]) if best else None

    def click(self, u, v, x, y):
        """選取模式的點擊：點到 marker 就處理（回傳 True），沒點到回傳 False 給原本的選取。"""
        h = self.hit(u, v)
        if h is None:
            return False
        i, kind = h
        self.sel = i
        ph = self.photo()
        if kind in ("meas", "tip"):
            fit = self.fit(ph)
            self.page.snapshot()
            self.drag = {"i": i, "kind": kind, "aff": P.photo_affine(ph), "gain": self.gain(fit),
                         "x0": x, "y0": y, "px0": list(self.pairs(ph)[i]["px"]), "moved": False}
        self.refresh()
        self.page.canvas.redraw_soon()
        self.say(i)
        return True

    def drag_to(self, x, y):
        dr = self.drag
        if dr is None:
            return False
        if not dr["moved"] and math.hypot(x - dr["x0"], y - dr["y0"]) * self.page.canvas.s < 3:
            return True
        dr["moved"] = True
        ph = self.photo()
        p = self.pairs(ph)[dr["i"]]
        c = np.asarray(p["um"], float)
        w = np.array([x, y], float)
        target = w if dr["kind"] == "meas" else c + (w - c) / max(dr["gain"], 1e-9)
        q = dr["aff"].inverse()(target)
        p["px"] = [round(float(q[0]), 2), round(float(q[1]), 2)]
        self.page.canvas.redraw_soon(20)
        return True

    def release(self):
        dr = self.drag
        if dr is None:
            return False
        self.drag = None
        ph = self.photo()
        if not dr["moved"]:
            if self.page.undo_stack:
                self.page.undo_stack.pop()             # 沒有拖：不用記復原
            self.page.canvas.redraw_soon()
            return True
        d_px = math.hypot(self.pairs(ph)[dr["i"]]["px"][0] - dr["px0"][0], self.pairs(ph)[dr["i"]]["px"][1] - dr["px0"][1])
        self.refit(ph, f"移動了 marker #{dr['i'] + 1} 量到的中心（{d_px:.1f} pixel）")
        return True

    # ------------------------------------------------------------------ 編輯
    def toggle(self, i=None):
        ph = self.photo()
        i = self.sel if i is None else i
        if ph is None or i is None:
            return False
        pairs = self.pairs(ph)
        if not (0 <= i < len(pairs)):
            return False
        on = not pairs[i].get("on", True)
        if not on and sum(1 for p in pairs if p.get("on", True)) <= 2:
            self.page.app.status("至少要用 2 個 marker 才能擬合", "warn")
            return False
        self.page.snapshot()
        pairs[i]["on"] = on
        pairs[i].pop("auto_off", None)                 # 自己決定了：不用再確認
        self.sel = i
        self.refit(ph, f"marker #{i + 1} {'加回來了' if on else '不用了'}")
        return True

    def all_on(self):
        ph = self.photo()
        if ph is None or all(p.get("on", True) for p in self.pairs(ph)):
            return False
        self.page.snapshot()
        for p in self.pairs(ph):
            p["on"] = True
            p.pop("auto_off", None)
        self.refit(ph, "全部 marker 都加回來了")
        return True

    def look(self, i=None):
        ph = self.photo()
        i = self.sel if i is None else i
        if ph is None or i is None:
            return False
        c = self.pairs(ph)[i]["um"]
        um_px = self.um_per_px(ph)
        cv = self.page.canvas
        cv.center_on(c[0], c[1], scale=max(cv.s, 6.0 / max(um_px, 1e-9)))   # 照片 1 pixel ≈ 6 個螢幕 pixel
        cv.redraw_soon()
        return True

    # ------------------------------------------------------------------ 離群（v0.27）
    def auto_outliers(self, ph, k=None, ui=True):
        """要用的 marker 裡找離群的 → 標灰（on=False、auto_off=True）、重新擬合，等你確認。→ 標了幾個。
        ui=False：只改資料（自動對位的 apply 裡呼叫，畫面之後一起更新）。"""
        k = self.k() if k is None else k
        pairs = self.pairs(ph)
        if k is None or sum(1 for p in pairs if p.get("on", True)) < 5:
            return 0
        um_px = float(math.sqrt(abs(np.linalg.det(np.asarray(ph["affine"], float)[:, :2]))))
        out = AA.outliers(pairs, k=k, um_per_px=um_px)
        if not out:
            return 0
        for i in out:
            pairs[i]["on"] = False
            pairs[i]["auto_off"] = True
        ph.setdefault("auto", {})["out_k"] = k
        self._refit_data(ph)
        if ui:
            self.sel = out[0]
            self._after_edit(ph, None, f"自動排除了 {len(out)} 個離群的 marker（{'、'.join(f'#{i + 1}' for i in out)}）")
        return len(out)

    def find_outliers(self):
        ph = self.photo()
        if ph is None:
            return 0
        k = self.k() or 3.0
        self.page.snapshot()
        n = self.auto_outliers(ph, k=k)
        if not n:
            if self.page.undo_stack:
                self.page.undo_stack.pop()
            self.page.app.status(f"沒有離群的 marker（誤差都沒有超過 {k:g} × 其他的 RMS，或不到 1 個 pixel）", "ok")
        return n

    def pending(self, ph=None):
        return [i for i, p in enumerate(self.pairs(ph)) if p.get("auto_off")]

    def confirm(self):
        ph = self.photo()
        pend = self.pending(ph)
        if not pend:
            return 0
        self.page.snapshot()
        for i in pend:
            self.pairs(ph)[i].pop("auto_off", None)
        self.page.changed()
        self.refresh()
        self.page.canvas.redraw_soon()
        self.page.app.status(f"確認排除 {len(pend)} 個 marker（之後還是可以選了按「排除 / 加回」）", "ok")
        return len(pend)

    def restore(self):
        ph = self.photo()
        pend = self.pending(ph)
        if not pend:
            return 0
        self.page.snapshot()
        for i in pend:
            p = self.pairs(ph)[i]
            p.pop("auto_off", None)
            p["on"] = True
        self.refit(ph, f"{len(pend)} 個自動排除的 marker 加回來了")
        return len(pend)

    # ------------------------------------------------------------------ 重新擬合
    def _refit_data(self, ph):
        pairs = self.pairs(ph)
        r = AA.fit_pairs(pairs, fallback=P.photo_affine(ph))
        if r["ok"]:
            ph["affine"] = r["aff"].to_list()
            on = [(p["px"], p["um"]) for p in pairs if p.get("on", True)]
            pts = AA.pick_points(on) if len(on) >= 3 else list(on)
            ph["points"] = [{"px": [round(float(a[0]), 2), round(float(a[1]), 2)],
                             "um": [round(float(b[0]), 3), round(float(b[1]), 3)]} for a, b in pts[:4]]
            while len(ph["points"]) < 4:
                ph["points"].append({"px": None, "um": None})
            a = ph.setdefault("auto", {})
            a.update(n=r["n"], rms=round(float(r["rms"]), 4) if np.isfinite(r["rms"]) else None, edited=True)
        return r

    def _after_edit(self, ph, r, why):
        pg = self.page
        r = r or AA.fit_pairs(self.pairs(ph), fallback=P.photo_affine(ph))
        pg._fill_points()
        pg._fill_photos()
        pg._sync_photos()
        pg.changed()
        self.refresh()
        pg.canvas.redraw_soon()
        msg = (f"{why}：重新擬合，用 {r['n']} 個 marker、RMS {r['rms']:.3g} µm" if r["ok"] else f"{why}：{r['note']}")
        pg.app.status(msg + "（Ctrl+Z 復原）", "ok" if r["ok"] else "warn")

    def refit(self, ph, why=""):
        r = self._refit_data(ph)
        self._after_edit(ph, r, why)
        try:
            self.page.auto_status(self.page.auto.describe(ph) + "（手動改過 marker）", "ok")
        except Exception:
            pass
        return r
