"""⌧ 清理暫存（v0.60）：列出可以放心刪的東西（以前留下的暫存、紀錄檔和截圖、範例資料）和大小，勾了按一下就清掉。

設定、金鑰、蝕刻紀錄、筆記、還沒存檔的工作、紀錄檔旁的 _backup 都不在這裡（不會被刪）。
算大小在背景做（暫存資料夾可能很多檔案），算好再回主執行緒更新畫面。
"""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from . import theme as T
from ..core import cleanup as CL
from ..core import settings as S


def in_use_paths(app):
    """正在用的：這次執行建的暫存、正在看的範例資料夾（各機台目前的資料夾）。"""
    out = []
    try:
        from ..yeep_core import tmpfiles
        out += list(tmpfiles.tracked())
    except Exception:
        pass
    for key in ("PPMS", "SQUID", "Raman", "AFM"):
        try:
            pg = app.page(key) if hasattr(app, "page") else None
            for folder in (getattr(getattr(pg, "data", None), "folder", None), getattr(pg, "folder", None)):
                if folder:
                    out.append(str(folder))
        except Exception:
            continue
    return out


class CleanupDialog(tk.Toplevel):
    def __init__(self, app):
        super().__init__(app.root)
        from .widgets import WrapRow, fit_label, fit_window
        self.app = app
        self.title("清理暫存")
        self.configure(bg=T.CARD, padx=12, pady=10)
        self.transient(app.root)
        fit_window(self, T.px(560), T.px(400), T.px_min(420), T.px_min(320))
        self.minsize(T.px_min(420), T.px_min(320))
        self.groups = []
        self.vars = {}
        self._done = ""
        bot = tk.Frame(self, bg=T.CARD)                      # 按鈕先放最下面（視窗矮時不會被擠掉）
        bot.pack(side="bottom", fill="x", pady=(8, 0))
        self.msg = fit_label(tk.Label(bot, text="算大小中…", bg=T.CARD, fg=T.MUTED, font=T.font(9), anchor="w",
                                      justify="left"), 6)
        self.msg.pack(side="top", fill="x", pady=(0, 6))
        br = WrapRow(bot, bg=T.CARD, padx=4)
        br.pack(side="right")
        self.go_btn = br.add(ttk.Button(br, text="⌧ 清掉勾的", style="Neutral.Accent.TButton", command=self.clean))
        br.add(ttk.Button(br, text="↻ 重新算", style="Neutral.Ghost.TButton", command=self.rescan))
        br.add(ttk.Button(br, text="▢ 打開 logs 資料夾", style="Neutral.Ghost.TButton",
                          command=lambda: app.open_folder(str(S.log_dir()))))
        br.add(ttk.Button(br, text="關閉", style="Neutral.Ghost.TButton", command=self.destroy))
        self.go_btn.state(["disabled"])
        fit_label(tk.Label(self, text="這些都可以放心刪：刪了軟體會重新產生，或本來就只是除錯用。"
                                      "超過 90 天的錯誤紀錄、舊版本備份預設不勾，看過清單再自己勾。"
                                      "設定、金鑰、蝕刻紀錄、筆記、還沒存檔的工作、紀錄檔旁的 _backup 不在這裡，不會被刪。",
                           bg=T.CARD, fg=T.MUTED, font=T.font(9), anchor="w", justify="left"), 6).pack(fill="x")
        from .widgets import ScrollFrame
        sf = ScrollFrame(self, bg=T.CARD)                    # 視窗縮小時可以捲（不會被切掉）
        sf.pack(fill="both", expand=True, pady=(8, 0))
        self.body = sf.body
        self.bind("<Escape>", lambda e: self.destroy())
        self.rescan()

    # ------------------------------------------------------------------ 算大小（背景）
    def rescan(self):
        self.msg.configure(text="算大小中…")
        self.go_btn.state(["disabled"])
        in_use = in_use_paths(self.app)
        data, logs = S.data_dir(), S.log_dir()
        import os as _os
        from .. import updater
        bk = getattr(self.app, "_backup_dir_override", None) or _os.path.join(updater.TOOL_ROOT, "_backup")

        def work():
            res = CL.scan(data, logs, in_use=in_use, backup_dir=bk)
            self.app.post(("call", lambda: self.show(res)))
        if hasattr(self.app, "submit"):
            self.app.submit(work)
        else:
            self.show(CL.scan(data, logs, in_use=in_use, backup_dir=bk))

    def show(self, groups):
        try:
            if not self.winfo_exists():
                return
        except tk.TclError:
            return
        from .widgets import fit_label
        self.groups = groups
        for w in self.body.winfo_children():
            w.destroy()
        total = 0
        for g in groups:
            old = self.vars.get(g["key"])
            dflt = bool(g["n"]) and g.get("default", True)       # 舊紀錄、舊備份：預設不勾，看過清單自己勾
            v = tk.BooleanVar(value=dflt if old is None else (old.get() and bool(g["n"])))
            self.vars[g["key"]] = v
            row = tk.Frame(self.body, bg=T.CARD)
            row.pack(fill="x", pady=(0, 6))
            cb = ttk.Checkbutton(row, text=f"{g['title']}　{g['n']} 個、{CL.human(g['bytes'])}", variable=v,
                                 command=self._update_msg)
            cb.pack(anchor="w")
            if not g["n"]:
                cb.state(["disabled"])
            fit_label(tk.Label(row, text=g["why"], bg=T.CARD, fg=T.FAINT, font=T.font(8), anchor="w",
                               justify="left"), 24).pack(fill="x", padx=(T.px(22), 0))
            names = g.get("names") or []
            if names:                                         # 要自己確認的：列出會刪哪些
                more = f"\n…還有 {len(names) - 8} 個" if len(names) > 8 else ""
                fit_label(tk.Label(row, text="會刪：\n" + "\n".join("‧ " + x for x in names[:8]) + more, bg=T.CARD,
                                   fg=T.MUTED, font=T.font(8), anchor="w", justify="left"), 24).pack(
                    fill="x", padx=(T.px(22), 0))
            total += g["bytes"]
        self._update_msg()

    def _picked(self):
        return [g for g in self.groups if g["n"] and self.vars.get(g["key"]) is not None and self.vars[g["key"]].get()]

    def _update_msg(self):
        pk = self._picked()
        b = sum(g["bytes"] for g in pk)
        pre = (self._done + "\n") if self._done else ""
        if not any(g["n"] for g in self.groups):
            self.msg.configure(text=pre + "沒有可以清的東西")
        else:
            self.msg.configure(text=pre + (f"勾的這些一共 {CL.human(b)}；按「⌧ 清掉勾的」就刪掉。" if pk else "勾要清的項目"))
        self.go_btn.state(["!disabled"] if pk else ["disabled"])

    # ------------------------------------------------------------------ 清
    def clean(self):
        picked = self._picked()
        if not any(g["items"] for g in picked):
            return 0
        n, freed, failed = CL.delete_groups(picked)
        txt = f"清掉 {n} 個，空出 {CL.human(freed)}"
        if failed:
            txt += f"；{len(failed)} 個正在使用，先留著（關掉其他 Magic Tool 視窗再試一次）"
        self.app.status(txt, "ok" if not failed else "warn")
        self._done = "✓ " + txt
        self.rescan()
        return n


def open_dialog(app):
    d = getattr(app, "_cleanup_dlg", None)
    try:
        if d is not None and d.winfo_exists():
            d.lift()
            return d
    except tk.TclError:
        pass
    app._cleanup_dlg = CleanupDialog(app)
    return app._cleanup_dlg
