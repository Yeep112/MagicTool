"""✎ 分析筆記視窗：每個資料夾一份，記下這次分析的想法、參數為什麼這樣設；AI 的建議也存在這裡（標成「✱ AI」）。

‧ 筆記檔是資料夾裡的「Magic Tool 筆記.md」（magic/core/notebook.py），跟著資料走，換電腦、給學弟妹也看得到。
‧ 新增時自動記下：哪一頁、哪個分析、哪些檔案、參數；可以附上目前的圖（存在旁邊的「筆記圖」資料夾）。
‧ 打到一半每 8 秒自動暫存（drafts.py）：閃退、直接關掉，下次開啟問要不要復原。
‧ 讀寫檔案都在背景做；圖是直接複製畫面上已經畫好的那一張（很快），存 PNG 也在背景。
"""
from __future__ import annotations

import os
import subprocess
import sys
import time
import tkinter as tk
from tkinter import messagebox, ttk

from ..core import notebook as NB
from . import theme as T
from .drafts import DraftMixin, key_for
from .widgets import fit_label, fit_window

MAX_SHOW = 200            # 視窗裡最多列幾筆（最新的）；全部都在筆記檔裡


# ============================================================================================ 目前在做什麼
def page_title(key):
    from ..core.registry import INSTRUMENTS
    if key in INSTRUMENTS:
        return INSTRUMENTS[key].title
    from .app import SPECIAL
    return SPECIAL.get(key, (key,))[0]


def _short_params(texts, labels):
    out = {}
    for k, v in (texts or {}).items():
        if str(k).startswith("_") or not isinstance(v, (str, int, float, bool)):
            continue
        v = str(v).replace("\n", " ").strip()
        out[labels.get(k, k)] = v if len(v) <= 80 else v[:79] + "…"
    return out


def context(app, key=None):
    """現在這一頁的狀況（在主執行緒呼叫）：資料夾、分析、檔案、參數、圖。"""
    key = key or app.state.get("instrument") or ""
    p = app.pages.get(key)
    ctx = {"key": key, "title": page_title(key), "folder": "", "analysis": "", "files": [], "params": {}, "fig": None}
    if p is None:
        return ctx
    if hasattr(p, "inst") and hasattr(p, "analyses"):
        last = getattr(p, "last", None)
        if p.inst.source == "files":
            paths = [it.path for it in last["items"]] if last else list(p.data.selected_paths())
            ctx["folder"] = p.data.folder or (os.path.dirname(str(paths[0])) if paths else "")
            ctx["files"] = [os.path.basename(str(x)) for x in paths][:30]
        elif last:
            ctx["files"] = [os.path.basename(str(last["items"][0].path))]
        if last:
            a = last["analysis"]
            ctx["analysis"] = a.name
            ctx["params"] = _short_params(p._param_texts(last), {q.key: q.label for q in a.params})
            ctx["fig"] = p.right.fig
        elif p.current is not None:
            ctx["analysis"] = p.current.name
    elif key == "AFM":
        from .afm_page import MODE_TEXT
        ctx["folder"] = p.folder
        if p.img is not None:
            ctx["files"] = [os.path.basename(str(p.img.path))]
            ctx["analysis"] = MODE_TEXT.get(p.meas_var.get(), "")
            ctx["fig"] = p.fig
    return ctx


def where(ctx):
    return NB.notes_path(ctx.get("folder") or "", ctx.get("key") or "notes")


def book_title(ctx):
    f = ctx.get("folder") or ""
    return os.path.basename(os.path.normpath(f)) if f else ctx.get("title", "")


def snapshot(fig):
    """畫面上已經畫好的圖 → RGBA 陣列（主執行緒，只是複製一份，很快）；還沒畫過 → None。"""
    if fig is None:
        return None
    try:
        import numpy as np
        return np.asarray(fig.canvas.buffer_rgba()).copy()
    except Exception:
        return None


def save_png(rgba, path):
    """（背景）把複製下來的圖存成 PNG。"""
    from PIL import Image
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(rgba).convert("RGB").save(path, optimize=True)


def make_entry(ctx, text, author=NB.ME, with_info=True):
    e = NB.Entry(time=NB.now(), author=author, page=ctx.get("key", ""), analysis=ctx.get("analysis", ""),
                 text=str(text).strip())
    if with_info:
        e.files = list(ctx.get("files") or [])
        e.params = dict(ctx.get("params") or {})
    return e


def write_entry(path, entry, title, rgba=None):
    """（背景）有圖先存圖，再加進筆記檔。"""
    if rgba is not None:
        rel = NB.figure_name(entry.page or "fig", entry.time)
        save_png(rgba, path.parent / rel)
        entry.figure = rel
    return NB.add(path, entry, title)


def open_file(path):
    path = str(path)
    if os.name == "nt":
        os.startfile(path)                         # noqa: S606
    elif sys.platform == "darwin":
        subprocess.Popen(["open", path])
    else:
        subprocess.Popen(["xdg-open", path])


def refresh_open(app, path):
    """AI 加了筆記：開著的筆記視窗重新讀一次。"""
    for d in list(getattr(app, "_notes_dlgs", {}).values()):
        try:
            if d.winfo_exists() and os.path.normcase(str(d.path)) == os.path.normcase(str(path)):
                d.reload()
        except tk.TclError:
            pass


def open_notes(app, ctx=None, draft=None, draft_kind=None):
    """✎ 筆記：同一份筆記已經開著 → 叫到前面；不然開一個新的。"""
    ctx = ctx or context(app)
    path = where(ctx)
    dlgs = app.__dict__.setdefault("_notes_dlgs", {})
    k = os.path.normcase(str(path))
    d = dlgs.get(k)
    try:
        if d is not None and d.winfo_exists():
            d.deiconify()
            d.lift()
            d.editor.focus_set()
            if draft:
                d.apply_draft(draft)
            return d
    except tk.TclError:
        pass
    d = dlgs[k] = AnalysisNotes(app, ctx, path, draft=draft, draft_kind=draft_kind)
    return d


# ============================================================================================ 視窗
class AnalysisNotes(DraftMixin, tk.Toplevel):
    def __init__(self, app, ctx, path, draft=None, draft_kind=None):
        super().__init__(app.root)
        self.app, self.ctx, self.path = app, ctx, path
        self.entries = []
        self._mtime = None
        self._deleted = []                 # 刪掉的（Ctrl+Z 放回來）
        self._busy = False
        key = ctx.get("key", "")
        st = f"{key}." if key and key in app.keys() else "Neutral."
        self.title(f"✎ 分析筆記：{book_title(ctx)}")
        self.configure(bg=T.CARD, padx=14, pady=12)
        self.transient(app.root)
        fit_window(self, T.px(760), T.px(640), T.px_min(460), T.px_min(380))
        # ---- 下：寫新的一筆（先放：視窗再矮也看得到「加入筆記」）
        bf = tk.Frame(self, bg=T.CARD)
        bf.pack(side="bottom", fill="x", pady=(8, 0))
        ttk.Button(bf, text="關閉", style=f"{st}Ghost.TButton", command=self.close).pack(side="right")
        self.add_btn = ttk.Button(bf, text="加入筆記", style=f"{st}Accent.TButton", command=self.add)
        self.add_btn.pack(side="right", padx=(0, 6))
        self.msg = tk.Label(bf, text="Ctrl+Enter 也可以加入", bg=T.CARD, fg=T.FAINT, font=T.font(9), anchor="w",
                            justify="left")
        fit_label(self.msg)
        self.msg.pack(side="left", fill="x", expand=True)
        opt = tk.Frame(self, bg=T.CARD)
        opt.pack(side="bottom", fill="x", pady=(6, 0))
        has_info = bool(ctx.get("files") or ctx.get("params") or ctx.get("analysis"))
        self.info_var = tk.BooleanVar(value=has_info)
        self.fig_var = tk.BooleanVar(value=False)
        self.ai_var = tk.BooleanVar(value=False)
        self.info_cb = ttk.Checkbutton(opt, text="記下分析、檔案和參數", variable=self.info_var, style=f"{st}TCheckbutton")
        self.fig_cb = ttk.Checkbutton(opt, text="附上目前的圖", variable=self.fig_var, style=f"{st}TCheckbutton")
        self.ai_cb = ttk.Checkbutton(opt, text="這段是 AI 的建議（貼上的）", variable=self.ai_var,
                                     style=f"{st}TCheckbutton")
        for i, cb in enumerate((self.info_cb, self.fig_cb, self.ai_cb)):
            cb.grid(row=i // 2, column=i % 2, sticky="w", padx=(0, 14))
        if not has_info:
            self.info_cb.state(["disabled"])
        if ctx.get("fig") is None:
            self.fig_cb.state(["disabled"])
        eb = tk.Frame(self, bg=T.CARD, highlightthickness=1, highlightbackground=T.BORDER)
        eb.pack(side="bottom", fill="x")
        self.editor = tk.Text(eb, height=4, wrap="char", undo=True, bd=0, highlightthickness=0, padx=8, pady=6,
                              bg=T.FIELD, fg=T.TEXT, font=T.font(10))
        esb = ttk.Scrollbar(eb, orient="vertical", command=self.editor.yview)
        self.editor.configure(yscrollcommand=esb.set)
        esb.pack(side="right", fill="y")
        self.editor.pack(side="left", fill="both", expand=True)
        for seq in ("<Control-Return>", "<Command-Return>"):
            try:
                self.editor.bind(seq, lambda e: (self.add(), "break")[1])
            except tk.TclError:
                pass
        what = "、".join(x for x in (ctx.get("title", ""), ctx.get("analysis", ""),
                                     f"{len(ctx['files'])} 個檔" if ctx.get("files") else "") if x)
        self.ctx_lab = tk.Label(self, text=f"新增一筆（{what}）" if what else "新增一筆", bg=T.CARD, fg=T.TEXT,
                                font=T.font(10, "bold"), anchor="w", justify="left")
        fit_label(self.ctx_lab)
        self.ctx_lab.pack(side="bottom", fill="x", pady=(10, 4))
        # ---- 上：標題、存在哪裡
        from .dialog_head import DialogHead
        DialogHead(self, "✎ 筆記", ctx.get("key"), sub="想法、參數為什麼這樣設、下一步要量什麼").pack(fill="x", pady=(0, T.px(8)))
        head = tk.Frame(self, bg=T.CARD)
        head.pack(fill="x")
        self.open_btn = ttk.Button(head, text="✎ 用編輯器開", style=f"{st}Small.TButton", command=self.open_md)
        self.open_btn.pack(side="right")
        self.undo_btn = ttk.Button(head, text="↶ 放回刪掉的", style=f"{st}Small.TButton", command=self.undo_delete)
        self.where_lab = tk.Label(head, text=f"存在：{path}", bg=T.CARD, fg=T.MUTED, font=T.font(9), anchor="w",
                                  justify="left")
        fit_label(self.where_lab)
        self.where_lab.pack(side="left", fill="x", expand=True)
        # ---- 中：已經寫的（最新的在最上面，可以捲動）
        box = tk.Frame(self, bg=T.CARD, highlightthickness=1, highlightbackground=T.BORDER)
        box.pack(fill="both", expand=True, pady=(8, 0))
        self.text = tk.Text(box, wrap="char", bd=0, highlightthickness=0, padx=10, pady=8, bg=T.TEXT_BG, fg=T.TEXT,
                            font=T.font(10), spacing1=1, spacing3=1, cursor="arrow", height=8)
        sb = ttk.Scrollbar(box, orient="vertical", command=self.text.yview)
        self.text.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.text.pack(side="left", fill="both", expand=True)
        a = T.accent(key if key in app.keys() else "_")
        self.text.tag_configure("head", font=T.font(10, "bold"), spacing1=T.px(10))
        self.text.tag_configure("me", foreground=a["text"])
        self.text.tag_configure("ai", foreground="#6d28d9", background="#f3e8ff")
        self.text.tag_configure("meta", font=T.font(9), foreground=T.MUTED, lmargin1=T.px(12), lmargin2=T.px(12))
        self.text.tag_configure("body", lmargin1=T.px(12), lmargin2=T.px(12))
        self.text.tag_configure("empty", foreground=T.MUTED)
        for tg, fg in (("link", a["text"]), ("del", T.ERROR)):
            self.text.tag_configure(tg, foreground=fg, underline=True, font=T.font(9))
            self.text.tag_bind(tg, "<Enter>", lambda e: self.text.configure(cursor="hand2"))
            self.text.tag_bind(tg, "<Leave>", lambda e: self.text.configure(cursor="arrow"))
        self.text.insert("end", "讀取中…", "empty")
        self.text.configure(state="disabled")
        for seq in ("<Control-z>", "<Command-z>"):
            try:
                self.bind(seq, self._ctrl_z, add="+")
            except tk.TclError:
                pass
        self.bind("<FocusIn>", self._on_focus, add="+")
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.start_draft(app, draft_kind)
        if draft:
            self.apply_draft(draft)
            self.msg.configure(text="已放回自動暫存的內容：確認沒問題後按「加入筆記」", fg=T.SUCCESS)
        self.editor.focus_set()
        self.reload()

    # ---------------------------------------------------------------- 自動暫存（drafts.py）
    def draft_key(self):
        return key_for("note", os.path.normcase(str(self.path)))

    def draft_meta(self):
        c = self.ctx
        return {"dialog": "note", "page": c.get("key", ""), "folder": c.get("folder", ""), "title": book_title(c),
                "path": str(self.path), "notes_len": len(self.editor.get("1.0", "end-1c"))}

    def draft_payload(self):
        return {"text": self.editor.get("1.0", "end-1c"), "ai": bool(self.ai_var.get())}

    def apply_draft(self, p):
        self.editor.delete("1.0", "end")
        self.editor.insert("1.0", p.get("text", ""))
        self.ai_var.set(bool(p.get("ai")))

    # ---------------------------------------------------------------- 讀、顯示
    def _file_mtime(self):
        try:
            return os.path.getmtime(self.path)
        except OSError:
            return None

    def reload(self):
        path, gen = self.path, object()
        self._gen = gen

        def work():
            mt = self._file_mtime()
            try:
                ents, err = NB.load(path), None
            except (OSError, UnicodeDecodeError) as e:
                ents, err = [], e
            self.app.post(("call", lambda: self._loaded(gen, ents, mt, err)))
        self.app.submit(work)

    def _loaded(self, gen, entries, mtime, err):
        if gen is not self._gen or not self._alive():
            return
        self.entries, self._mtime = entries, mtime
        if err is not None:
            self.msg.configure(text=f"筆記檔讀不了：{err}", fg=T.ERROR)
        self.render()

    def _alive(self):
        try:
            return bool(self.winfo_exists())
        except tk.TclError:
            return False

    def render(self):
        t = self.text
        t.configure(state="normal")
        t.delete("1.0", "end")
        shown = sorted(self.entries, key=lambda e: e.time, reverse=True)[:MAX_SHOW]
        if not shown:
            t.insert("end", "還沒有筆記。\n\n在下面寫這次分析的想法、參數為什麼這樣設、下一步要量什麼；"
                            "AI 給的建議也可以貼進來（勾「這段是 AI 的建議」），之後打開資料夾就看得到。", "empty")
        for i, e in enumerate(shown):
            who = "ai" if e.by_ai else "me"
            t.insert("end", ("\n" if i else "") + e.time[:16] + "　", "head")
            t.insert("end", f" {e.author} ", ("head", who))
            t.insert("end", "　" + "｜".join(x for x in (page_title(e.page) if e.page else "", e.analysis) if x), "head")
            t.insert("end", "　")
            t.insert("end", "刪除", ("del", f"del:{e.time}"))
            t.insert("end", "\n")
            if e.files:
                t.insert("end", "檔案：" + "、".join(e.files[:8]) + (f"…（共 {len(e.files)} 個）" if len(e.files) > 8 else "")
                         + "\n", "meta")
            if e.params:
                t.insert("end", "參數：" + "；".join(f"{k} = {v}" for k, v in list(e.params.items())[:12]) + "\n", "meta")
            if e.figure:
                t.insert("end", "圖：", "meta")
                t.insert("end", os.path.basename(e.figure), ("link", f"fig:{e.time}"))
                t.insert("end", "\n")
            if e.text:
                t.insert("end", e.text + "\n", "body")
        if len(self.entries) > MAX_SHOW:
            t.insert("end", f"\n（只列最新的 {MAX_SHOW} 筆；全部在筆記檔裡，按「✎ 用編輯器開」看）", "empty")
        for e in shown:
            t.tag_bind(f"del:{e.time}", "<Button-1>", lambda ev, w=e.time: self.delete(w))
            if e.figure:
                t.tag_bind(f"fig:{e.time}", "<Button-1>", lambda ev, f=e.figure: self.open_fig(f))
        t.configure(state="disabled")
        self.title(f"✎ 分析筆記：{book_title(self.ctx)}（{len(self.entries)} 筆）")

    def _on_focus(self, e):
        try:
            if e.widget.winfo_toplevel() is not self:
                return
        except (tk.TclError, AttributeError):
            return
        mt = self._file_mtime()                     # 用編輯器改過筆記檔：回來時重新讀
        if mt != self._mtime and not self._busy:
            self.reload()

    # ---------------------------------------------------------------- 加、刪
    def add(self):
        if self._busy:
            return None
        text = self.editor.get("1.0", "end-1c").strip()
        if not text:
            self.msg.configure(text="先在上面的框裡寫內容", fg=T.WARNING)
            self.editor.focus_set()
            return None
        ctx = context(self.app, self.ctx.get("key")) if self.app.pages.get(self.ctx.get("key")) else self.ctx
        if where(ctx) != self.path:                 # 這期間換了資料夾：還是寫進這份筆記，只是不記檔案和參數
            ctx = dict(self.ctx, files=[], params={}, fig=None)
        entry = make_entry(ctx, text, NB.AI if self.ai_var.get() else NB.ME, bool(self.info_var.get()))
        rgba = snapshot(ctx.get("fig")) if self.fig_var.get() else None
        if self.fig_var.get() and rgba is None:
            self.msg.configure(text="目前沒有畫好的圖：這筆先不附圖", fg=T.WARNING)
        self._set_busy(True)
        path, title = self.path, book_title(self.ctx)

        def work():
            try:
                e, err = write_entry(path, entry, title, rgba), None
            except OSError as ex:
                e, err = None, ex
            self.app.post(("call", lambda: self._added(e, err)))
        self.app.submit(work)
        return entry

    def _set_busy(self, on):
        self._busy = on
        try:
            self.add_btn.state(["disabled"] if on else ["!disabled"])
        except tk.TclError:
            pass

    def _added(self, entry, err):
        if not self._alive():
            return
        self._set_busy(False)
        if err is not None:
            self.msg.configure(text=f"寫不進筆記檔：{err}（內容還在框裡，自動暫存也留著）", fg=T.ERROR)
            return
        self.editor.delete("1.0", "end")
        self.editor.edit_reset()
        self.ai_var.set(False)
        self.fig_var.set(False)
        self.clear_draft()
        self.start_draft(self.app)                 # 下一筆一樣自動暫存
        self.msg.configure(text=f"已加入（{entry.time[11:16]}）" + ("，標成 AI 的建議" if entry.by_ai else ""),
                           fg=T.SUCCESS)
        self.app.status(f"分析筆記已加入：{self.path}", "ok")
        self.reload()

    def delete(self, when):
        e = next((x for x in self.entries if x.time == when), None)
        if e is None or self._busy:
            return
        first = (e.text or "").strip().splitlines()[0][:40] if (e.text or "").strip() else e.time
        if not messagebox.askyesno("刪除筆記", f"刪掉這一筆？\n\n{e.time}　{e.author}\n{first}\n\n"
                                               "（刪錯了可以按「↶ 放回刪掉的」或 Ctrl+Z）", parent=self):
            return
        self._set_busy(True)
        path, title = self.path, book_title(self.ctx)

        def work():
            try:
                gone, err = NB.remove(path, when, title), None
            except OSError as ex:
                gone, err = None, ex
            self.app.post(("call", lambda: self._deleted_done(gone, err)))
        self.app.submit(work)

    def _deleted_done(self, gone, err):
        if not self._alive():
            return
        self._set_busy(False)
        if err is not None:
            self.msg.configure(text=f"刪不掉：{err}", fg=T.ERROR)
            return
        if gone is not None:
            self._deleted.append(gone)
            self.undo_btn.pack(side="right", padx=(0, 6), before=self.where_lab)   # 先分到寬度（路徑很長時不會被擠掉）
            self.msg.configure(text="已刪除（↶ 放回刪掉的 或 Ctrl+Z 可以放回來）", fg=T.MUTED)
        self.reload()

    def _ctrl_z(self, e):
        if e.widget is self.editor:                 # 打字框：它自己的復原
            return None
        self.undo_delete()
        return "break"

    def undo_delete(self):
        if not self._deleted or self._busy:
            return
        e = self._deleted.pop()
        if not self._deleted:
            self.undo_btn.pack_forget()
        self._set_busy(True)
        path, title = self.path, book_title(self.ctx)

        def work():
            try:
                NB.add(path, e, title)
                err = None
            except OSError as ex:
                err = ex
            self.app.post(("call", lambda: self._undo_done(e, err)))
        self.app.submit(work)

    def _undo_done(self, e, err):
        if not self._alive():
            return
        self._set_busy(False)
        if err is not None:
            self._deleted.append(e)
            self.undo_btn.pack(side="right", padx=(0, 6), before=self.where_lab)   # 先分到寬度（路徑很長時不會被擠掉）
            self.msg.configure(text=f"放不回去：{err}", fg=T.ERROR)
            return
        self.msg.configure(text="已放回刪掉的那一筆", fg=T.SUCCESS)
        self.reload()

    # ---------------------------------------------------------------- 其他
    def open_md(self):
        if not os.path.exists(self.path):
            self.msg.configure(text="還沒有筆記檔（加入第一筆之後才會建立）", fg=T.WARNING)
            return
        try:
            open_file(self.path)
        except Exception as ex:
            self.msg.configure(text=f"打不開：{ex}", fg=T.ERROR)

    def open_fig(self, rel):
        p = self.path.parent / rel
        try:
            if not p.exists():
                raise FileNotFoundError(str(p))
            open_file(p)
        except Exception as ex:
            self.msg.configure(text=f"打不開圖：{ex}", fg=T.ERROR)

    def close(self, confirm=True):
        if confirm and self.editor.get("1.0", "end-1c").strip() and not messagebox.askyesno(
                "關閉筆記", "下面寫的內容還沒加入筆記，要放棄嗎？", parent=self):
            return False
        self.clear_draft()
        self.destroy()
        return True

    def destroy(self):
        try:
            self.app._notes_dlgs.pop(os.path.normcase(str(self.path)), None)
        except AttributeError:
            pass
        super().destroy()
        for k in ("info_var", "fig_var", "ai_var"):
            setattr(self, k, None)
