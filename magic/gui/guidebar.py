"""上方的「下一步」提示列、⌕ 我想要…（功能搜尋）、▶ 帶我走一次（導覽）。

‧ v0.107：右邊的按鈕剩三個：指給我看、⌕ 我想要…、❏ 說明 ▾（▶ 帶我走一次、看這一步的說明、✸ 新功能 收在裡面）。
‧ 提示列：每一頁的基本流程（guide.STEPS），做完的打勾，寫出下一步要做什麼；「指給我看」閃一下那個按鈕。
  每秒看一次狀態（只比對幾個數值，有變才重畫），舊電腦也不會變慢；視窗窄時先收起步驟、按鈕只留圖示，字太長加「…」。
‧ 功能搜尋（F1 / Ctrl+K）：打幾個字找按鈕、分析、設定，點了直接帶過去閃一下。
‧ 導覽：用範例資料，一步一步亮起要按的按鈕；你按了（那一步做完了）自動到下一步。
"""
from __future__ import annotations

import os
import tempfile
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

from ..core.panes import fit_text
from . import guide
from . import theme as T
from .skin import Pill
from . import tips
from .guide import DIALOG_OPEN, MEAS, PAGE_NAMES, build_index, new_items, search  # noqa: F401

TICK_MS = 1000


# ---------------------------------------------------------------------------------------------- 提示列
class GuideBar(tk.Frame):
    def __init__(self, app, parent):
        super().__init__(parent, bg=T.BG)
        self.app = app
        self._sig = None
        self._hint_full = ""
        self._hint_cache = {}                  # {(整句, 寬度): 放得下的字}
        self._font = None
        self._fit_job = None
        self.key = None
        inner = tk.Frame(self, bg=T.BG)
        inner.pack(fill="x", padx=T.px(2), pady=2)
        self.inner = inner
        st = "Neutral.Small.TButton"
        self.close_btn = ttk.Button(inner, text="✕", width=3, style=st, command=self.hide_bar)
        self.close_btn.pack(side="right", padx=(4, 0))
        self.find_btn = ttk.Button(inner, text="⌕ 我想要…（F1）", style=st, command=app.open_finder)
        self.find_btn._tip_label = "⌕ 我想要…"
        self.find_btn.pack(side="right", padx=(4, 0))
        # v0.107：三個「教你怎麼用」的按鈕收進一個選單。真的按鈕還在（不排出來）：功能搜尋、導覽照字找得到，要指它時閃這一個
        self.menu_btn = ttk.Button(inner, text="❏ 說明 ▾", style=st, command=self.open_menu)
        self.menu_btn._tip_label = "❏ 說明"
        self.menu_btn.pack(side="right", padx=(4, 0))
        self.tour_btn = ttk.Button(inner, text="▶ 帶我走一次", style=st, command=lambda: app.start_tour())
        self.help_btn = ttk.Button(inner, text="❏ 看說明", style=st, command=self.open_step_help)
        self.new_btn = ttk.Button(inner, text="✸", style=st, command=lambda: app.open_finder(new=True))
        for b in (self.tour_btn, self.help_btn, self.new_btn):
            b._flash_proxy = self.menu_btn
        self.nnew = 0
        self._menu = None
        self.dots = tk.Label(inner, text="", bg=T.BG, fg=T.MUTED, font=T.font(9))
        self.badge = Pill(inner, bg=T.accent("_")["main"])
        self.badge.pack(side="left")
        self.hint = tk.Label(inner, text="", bg=T.BG, fg=T.TEXT, font=T.font(9), anchor="w")
        self.hint.pack(side="left", fill="x", expand=True, padx=(6, 4))
        self.show_btn = ttk.Button(inner, text="指給我看", style=st, command=self.point)
        self._compact = None
        self.bind("<Configure>", lambda e: self._fit_soon())
        self.after(TICK_MS, self._tick)

    # ---------------------------------------------------------------- 狀態
    def _tick(self):
        if self.app.dead:
            return
        try:
            if self.winfo_ismapped():
                self.refresh()
            self.after(TICK_MS, self._tick)
        except tk.TclError:
            pass

    def refresh(self, force=False):
        page = self.app.guide_page() if hasattr(self.app, "guide_page") else self.app.current
        key = getattr(page, "key", None) or self.app.state.get("instrument")
        done, nxt = guide.progress(key, page, self.app)
        nnew = len(new_items(self.app, key))
        sig = (key, tuple(d for _, d in done), nxt, nnew)
        if sig == self._sig and not force:
            return
        self._sig = sig
        self.key = key
        a = T.accent(key)
        self.badge.configure(bg=a["main"], fg=a.get("on", "white"))
        steps = guide.STEPS.get(key) or []
        if not steps:
            self.badge.configure(text="提示")
            self._hint_full = "想找功能：按右邊的「⌕ 我想要…」或 F1"
        elif nxt is None:
            self.badge.configure(text="✓ 都做過了")
            self._hint_full = "這一頁的基本流程都做過了。想找別的功能：按「⌕ 我想要…」或 F1；滑鼠停在按鈕上會說明它做什麼"
        else:
            self.badge.configure(text=f"第 {nxt + 1} / {len(steps)} 步")
            self._hint_full = f"下一步：{steps[nxt][1]}"
        self.dots.configure(text="　".join(f"{'✓' if ok else '○'} {t}" for t, ok in done))
        self.new_btn.configure(text=f"✸ {nnew}")
        self.new_btn._tip_text = ("這一頁有新功能（用過一次就不再標）：\n" +
                                  "\n".join(f"‧ {guide.norm(l)}：{d}" for _, _, l, d in new_items(self.app, key))) if nnew else ""
        self.nnew = nnew
        self._place_buttons(nxt is not None and bool(steps and steps[nxt][3]))
        self._menu_text()
        self._fit_soon()

    def _place_buttons(self, can_point):
        if can_point and not self.show_btn.winfo_manager():
            self.show_btn.pack(side="left", padx=(4, 0), after=self.badge)   # 緊跟著「第幾步」：它指的就是這一句
        elif not can_point and self.show_btn.winfo_manager():
            self.show_btn.pack_forget()

    def _menu_text(self):
        """❏ 說明 ▾；這一頁有新功能（還沒用過的）→ 換成 ✸。窄的時候只留圖示。"""
        mark = "✸" if self.nnew else "❏"
        t = f"{mark} ▾" if self._compact else f"{mark} 說明 ▾"
        if self.menu_btn.cget("text") != t:
            self.menu_btn.configure(text=t)

    def menu_items(self):
        """❏ 說明 ▾ 裡面：[(字, 做什麼)]。"""
        out = [("帶我走一次：一步一步亮起要按的地方", self.tour_btn.invoke), ("看這一步的說明卡片", self.help_btn.invoke)]
        if self.nnew:
            out.append((f"這一頁的新功能（{self.nnew} 個）", self.new_btn.invoke))
        return out

    def open_menu(self):
        m = self._menu
        if m is None:
            m = self._menu = tk.Menu(self, tearoff=False, font=T.font(10), bg=T.CARD, fg=T.TEXT, activebackground=T.SUBTLE, activeforeground=T.TEXT, bd=1)
        m.delete(0, "end")
        for t, fn in self.menu_items():
            m.add_command(label=t, command=fn)
        try:
            m.tk_popup(self.menu_btn.winfo_rootx(), self.menu_btn.winfo_rooty() + self.menu_btn.winfo_height())
        finally:
            m.grab_release()
        return m

    # ---------------------------------------------------------------- 版面：窄的時候收起來
    def _fit_soon(self):
        if self._fit_job is None:
            try:
                self._fit_job = self.after_idle(self._fit)
            except tk.TclError:
                self._fit_job = None

    def _fit(self):
        self._fit_job = None
        try:
            W = self.inner.winfo_width()
        except tk.TclError:
            return
        if W <= 1:
            return
        compact = W < T.px(900)
        if compact != self._compact:
            self._compact = compact
            self.find_btn.configure(text="⌕" if compact else "⌕ 我想要…（F1）")
            self._menu_text()
        others = sum(w.winfo_reqwidth() + 8 for w in self.inner.pack_slaves() if w not in (self.hint, self.dots))
        free = W - others - T.px(16)
        dots_w = self.dots.winfo_reqwidth() + 12
        want_dots = free - dots_w > T.px(420)
        if want_dots and not self.dots.winfo_manager():
            self.dots.pack(side="right", padx=(4, 4), before=self.hint)
        elif not want_dots and self.dots.winfo_manager():
            self.dots.pack_forget()
        if want_dots:
            free -= dots_w
        self._set_hint(max(free, T.px(60)))

    def _set_hint(self, width):
        if self._font is None:
            self._font = tkfont.Font(font=self.hint.cget("font"))
        key = (self._hint_full, int(width))
        text = self._hint_cache.get(key)                   # v0.99：每次切頁都會來；同一句、同一個寬度不用再量一次字
        if text is None:
            text = fit_text(self._font.measure, self._hint_full, width, always=True)
            if len(self._hint_cache) >= 60:
                self._hint_cache.clear()
            self._hint_cache[key] = text
        if self.hint.cget("text") != text:
            self.hint.configure(text=text)
        self.hint._tip_text = self._hint_full if text != self._hint_full else ""

    # ---------------------------------------------------------------- 動作
    def point(self):
        """閃一下下一步要按的地方。"""
        page = self.app.guide_page() if hasattr(self.app, "guide_page") else self.app.current
        key = getattr(page, "key", None)
        done, nxt = guide.progress(key, page, self.app)
        steps = guide.STEPS.get(key) or []
        if nxt is None or not steps:
            return False
        return point_at(self.app, page, steps[nxt][3])

    def step_card(self):
        """下一步（都做完了 → 最後一步）在這一頁說明卡片的第幾張；沒有 → None。"""
        from .help_cards import card_index
        page = self.app.guide_page() if hasattr(self.app, "guide_page") else self.app.current
        key = getattr(page, "key", None)
        steps = guide.STEPS.get(key) or []
        if not steps:
            return key, None
        done, nxt = guide.progress(key, page, self.app)
        st = steps[nxt if nxt is not None else len(steps) - 1]
        return key, card_index(key, st[0], st[1])

    def open_step_help(self):
        """❏ 看說明：打開這一頁的說明卡片，翻到下一步要做的那一張。"""
        from .help_cards import HELP, open_help
        key, i = self.step_card()
        if key not in HELP:
            return None
        tips.mark_used(self.app, scope="App", label="❏ 看說明")
        return open_help(self.app, key, card=i)

    def hide_bar(self):
        self.app.show_guide_bar(False)
        self.app.status("提示列收起來了：狀態列右邊的「? 提示列」可以再打開；F1 一樣可以找功能")


def find_target(app, page, targets, frames=None):
    """要指的第一個找得到的元件（"@屬性…" 或按鈕文字）。"""
    for t in targets or []:
        w = None
        if str(t).startswith("@"):
            w = guide.resolve(page, t)
        else:
            for f in frames if frames is not None else _frames(app, page):
                w = tips.find_button(f, t)
                if w is not None:
                    break
        if isinstance(w, tk.Misc):
            return w
    return None


def point_at(app, page, targets, frames=None):
    for t in targets or []:
        w = find_target(app, page, [t], frames)
        if w is None:
            continue
        if _ensure_visible(page, w) and tips.flash(w):
            return True
    return False


def _frames(app, page):
    fr = []
    try:
        fr = list(page.frames())
    except Exception:
        pass
    gb = getattr(app, "guide_bar", None)
    return fr + [app.header] + ([gb] if gb is not None else [])


def _ensure_visible(page, w):
    try:
        if w.winfo_ismapped():
            return True
        fn = getattr(page, "reveal_for", None)
        if callable(fn) and fn(w):
            w.update_idletasks()
        return True
    except tk.TclError:
        return False


# ---------------------------------------------------------------------------------------------- 功能搜尋
def go(app, entry):
    """帶到那個功能：切到那一頁、閃一下那個按鈕（在小視窗裡的：先指打開它的按鈕）。回傳說明文字。"""
    title, where, desc, scope, (kind, arg) = entry
    if kind == "help":
        from .help_cards import open_help
        open_help(app, arg)
        return desc
    if kind == "settings":
        app.open_settings(tab=arg)
        return desc
    if kind == "home":                                # v0.104：今天想做什麼？
        if not getattr(getattr(app, "home", None), "shown", False):
            app.show_home()
        return desc
    if kind == "story":                               # v0.101：一顆樣品從頭到尾（另一個視窗）
        app.open_story()
        return desc
    if kind == "app":                                 # v0.111：直接做給你看（只看圖、複製圖…）：App 的那個方法
        fn = getattr(app, str(arg), None)
        if callable(fn):
            fn()
        return desc
    if kind == "status_log":                          # v0.64：狀態列的最近 30 則訊息
        app.open_status_log()
        return desc
    if scope in DIALOG_OPEN:
        page_key, opener = DIALOG_OPEN[scope]
        ok = _go_button(app, page_key, opener)
        app.status(f"先按「{guide.norm(opener)}」，裡面的「{title}」：{desc}", "ok" if ok else "warn")
        return desc
    if kind == "analysis":
        app.segment.select(scope)
        page = app.page(scope)
        try:
            page.features.select(arg)
            tips.flash(page.features)
        except Exception:
            pass
        app.status(f"{title}：{desc.split('　')[0]}", "ok")
        return desc
    pages = [scope]
    if scope == "_meas":
        cur = getattr(app.current, "key", None)
        pages = ([cur] if cur in MEAS else []) + [k for k in MEAS if k != cur]
    for pk in pages:
        if _go_button(app, pk, arg, switch=len(pages) == 1 or pk == pages[0] or _has_button(app, pk, arg)):
            app.status(f"{title}：{desc.split('　')[0]}", "ok")
            return desc
    app.status(f"{title}：{desc.split('　')[0]}（{where}）", "ok")
    return desc


def _has_button(app, page_key, label):
    try:
        page = app.page(page_key)
    except Exception:
        return False
    return any(tips.find_button(f, label) is not None for f in _frames(app, page))


def _go_button(app, page_key, label, switch=True):
    if page_key == "App":
        w = tips.find_button(app.header, label) or tips.find_button(app.guide_bar, label)
        return bool(w is not None and tips.flash(w))
    if not switch:
        return False
    if getattr(app.current, "key", None) != page_key:
        app.segment.select(page_key)
    page = app.page(page_key)
    try:
        app.root.update_idletasks()
    except tk.TclError:
        pass
    return point_at(app, page, [label])


class Finder(tk.Toplevel):
    """⌕ 我想要…：打幾個字找功能（按鈕、分析、設定），Enter 或雙擊帶過去。"""

    def __init__(self, app, new=False):
        super().__init__(app.root)
        from .widgets import fit_label, fit_window
        self.app = app
        self.title("⌕ 我想要…（找功能）")
        self.configure(bg=T.CARD, padx=12, pady=10)
        self.transient(app.root)
        fit_window(self, T.px(760), T.px(500), T.px_min(460), T.px_min(320))
        self.index = build_index(app)
        newk = {(guide.norm(l), s) for _, s, l, _ in new_items(app)}
        self.new_titles = {t for t, s in newk}
        bf = tk.Frame(self, bg=T.CARD)
        bf.pack(side="bottom", fill="x", pady=(8, 0))
        ttk.Button(bf, text="關閉", style="Neutral.Ghost.TButton", command=self.destroy).pack(side="right")
        self.go_btn = ttk.Button(bf, text="帶我去", style="Neutral.Accent.TButton", command=self.go)
        self.go_btn._tip_text = "切到那一頁、閃一下那個按鈕（Enter 或雙擊也可以）"
        self.go_btn.pack(side="right", padx=(0, 6))
        self.help_btn = ttk.Button(bf, text="❏ 看說明", style="Neutral.Small.TButton", command=self.open_help)
        self.help_btn._tip_text = "打開講這個功能的那一張說明卡片（Ctrl+Enter）；沒有說明卡片的功能不能按"
        self.help_btn.pack(side="right", padx=(0, 6))
        hf = tk.Frame(self, bg=T.CARD)                      # v0.66：說明自己一行（按鈕多了一個，擠在同一行小視窗會切掉）
        hf.pack(side="bottom", fill="x", pady=(6, 0))
        fit_label(tk.Label(hf, text="沒打字 = 功能地圖（點頁名展開 / 收起）；打幾個字（「厚度」「DXF」「Tc」）找功能；"
                                    "↑↓ 選、Enter 帶過去、Esc 關閉",
                           bg=T.CARD, fg=T.MUTED, font=T.font(8), anchor="w", justify="left")).pack(
            side="left", fill="x", expand=True)
        self.var = tk.StringVar()
        er = tk.Frame(self, bg=T.CARD)                      # v0.66：搜尋框右邊放「⇩ 匯出清單」（下面那一行在小視窗放不下）
        er.pack(fill="x")
        self.csv_btn = ttk.Button(er, text="⇩ 匯出清單", style="Neutral.Small.TButton", command=self.export)
        self.csv_btn._tip_text = "全部功能和你每個用過幾次存成 CSV（放在輸出資料夾；整理介面、盤點用，次數只記在這台電腦）"
        self.csv_btn.pack(side="right", padx=(6, 0))
        self.entry = ttk.Entry(er, textvariable=self.var, font=T.font(12))
        self.entry.pack(side="left", fill="x", expand=True)
        box = tk.Frame(self, bg=T.CARD)
        box.pack(fill="both", expand=True, pady=(8, 0))
        # v0.66：#0 欄 = 功能地圖的頁面分組（打字搜尋時是一般清單）
        self.tree = ttk.Treeview(box, columns=("w", "k", "n", "d"), show="tree headings", selectmode="browse")
        self.tree.heading("#0", text="功能", anchor="w")
        self.tree.column("#0", width=T.px(190), minwidth=T.px(80), stretch=False, anchor="w")
        for c, t, wd, st in (("w", "在哪裡", 170, False), ("k", "快捷鍵", 80, False), ("n", "用過", 44, False),
                             ("d", "做什麼", 300, True)):
            self.tree.heading(c, text=t, anchor="w")
            self.tree.column(c, width=T.px(wd), minwidth=T.px(36), stretch=st, anchor="w")
        sb = ttk.Scrollbar(box, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.tree.pack(side="left", fill="both", expand=True)
        self.rows = {}
        self.var.trace_add("write", lambda *a: self.fill())
        self.entry.bind("<Down>", lambda e: self._move(1))
        self.entry.bind("<Up>", lambda e: self._move(-1))
        self.entry.bind("<Return>", lambda e: self.go())
        self.tree.bind("<Double-1>", lambda e: self.go())
        self.tree.bind("<Button-1>", self._click_group, add="+")
        self.tree.bind("<Return>", lambda e: self.go())
        self.tree.bind("<<TreeviewSelect>>", lambda e: self._update_help_btn())
        for w in (self.entry, self.tree):
            w.bind("<Control-Return>", lambda e: (self.open_help(), "break")[1])
        self.bind("<Escape>", lambda e: self.destroy())
        self.only_new = new
        self.fill()
        self.entry.focus_set()

    def results(self):
        from . import featuremap
        q = self.var.get().strip()
        res = featuremap.search(self.app, self.index, q)
        if self.only_new and not q:
            res = [e for e in self.index if e[0] in self.new_titles] or res
        new = [e for e in res if e[0] in self.new_titles]
        return new + [e for e in res if e[0] not in self.new_titles]

    def map_mode(self):
        """沒打字、不是「只看新功能」→ 功能地圖（照頁面分組）。"""
        return not self.var.get().strip() and not (self.only_new and self.new_titles)

    def _insert(self, parent, iid, e, n):
        from . import featuremap
        self.rows[iid] = e
        k = featuremap.uses(self.app, e, n)
        self.tree.insert(parent, "end", iid=iid, text=("✸ " if e[0] in self.new_titles else "") + e[0],
                         values=(e[1], featuremap.keys_of(e), k or "", e[2].split("　")[0]))

    def fill(self):
        from . import featuremap
        self.tree.delete(*self.tree.get_children())
        self.rows = {}
        self.groups = {}
        n = featuremap.counts(self.app)
        first = None
        if self.map_mode():
            cur = getattr(self.app.current, "key", None)
            for gi, (name, es) in enumerate(featuremap.groups(self.app, self.index, cur)):
                gid = f"g{gi}"
                self.groups[gid] = name
                self.tree.insert("", "end", iid=gid, text=f"{name}（{len(es)}）", open=gi == 0,
                                 values=("", "", "", "點一下展開 / 收起"))
                for i, e in enumerate(es):
                    self._insert(gid, f"{gid}.{i}", e, n)
            first = "g0" if self.groups else None
        else:
            for i, e in enumerate(self.results()):
                self._insert("", str(i), e, n)
            kids = self.tree.get_children()
            first = kids[0] if kids else None
            if getattr(self.app, "_finder_nearest", False):     # 找不到：列的是最接近的（字也記下來了）
                self.app.status(f"找不到「{self.var.get().strip()}」，列出最接近的 {len(kids)} 個", "info")
        if first:
            self.tree.selection_set(first)
            self.tree.see(first)
        self._update_help_btn()

    def toggle_group(self, gid):
        """功能地圖：頁面那一列點一下展開 / 收起（整列都可以點，不用點小三角形）。"""
        if gid not in self.groups:
            return False
        self.tree.item(gid, open=not self.tree.item(gid, "open"))
        return True

    def _click_group(self, e):
        iid = self.tree.identify_row(e.y)
        if iid and iid in self.groups:
            self.tree.selection_set(iid)
            self.toggle_group(iid)
            return "break"
        return None

    def export(self):
        """⇩ 匯出清單：全部功能＋使用次數 → 輸出資料夾的 CSV。"""
        import os
        import time as _t
        from . import featuremap
        from ..core import settings as S
        try:
            folder = str(S.output_root(getattr(self.app, "settings", None)))
        except Exception:
            folder = os.path.expanduser("~")
        path = os.path.join(folder, f"MagicTool_功能清單_{_t.strftime('%Y%m%d_%H%M')}.csv")
        try:
            os.makedirs(folder, exist_ok=True)
            k = featuremap.export_csv(self.app, self.index, path)
        except OSError as ex:
            self.app.status(f"功能清單存不了：{ex}", "error")
            return None
        self.app.status(f"功能清單存好了（{k} 項，含你每個用過幾次）：{path}", "ok")
        return path

    def help_target(self):
        """選到的那一筆 → (頁面, 第幾張說明卡片)；沒有 → None。"""
        from .help_cards import card_for_entry
        sel = self.tree.selection()
        e = self.rows.get(sel[0]) if sel else None
        if e is None:
            return None
        r = card_for_entry(self.app, e)
        return r if r is not None and r[1] is not None else None

    def _update_help_btn(self):
        try:
            self.help_btn.state(["!disabled"] if self.help_target() else ["disabled"])
        except tk.TclError:
            pass

    def open_help(self):
        """❏ 看說明：打開講這個功能的那一張說明卡片。"""
        from .help_cards import open_help
        r = self.help_target()
        if r is None:
            return None
        self.destroy()
        tips.mark_used(self.app, scope="App", label="⌕ 我想要")
        return open_help(self.app, r[0], card=r[1])

    def _visible(self):
        """畫面上看得到的列（功能地圖：展開的組才算它裡面的功能）。"""
        out = []
        for k in self.tree.get_children():
            out.append(k)
            if self.tree.item(k, "open"):
                out.extend(self.tree.get_children(k))
        return out

    def _move(self, d):
        kids = self._visible()
        if not kids:
            return "break"
        sel = self.tree.selection()
        i = kids.index(sel[0]) if sel else -1
        i = max(0, min(len(kids) - 1, i + d))
        self.tree.selection_set(kids[i])
        self.tree.see(kids[i])
        return "break"

    def go(self):
        sel = self.tree.selection()
        if not sel:
            return None
        if self.toggle_group(sel[0]):
            return None
        e = self.rows.get(sel[0])
        self.destroy()
        if e is None:
            return None
        tips.mark_used(self.app, scope="App", label="⌕ 我想要")
        return go(self.app, e)


# ---------------------------------------------------------------------------------------------- 導覽
class Tour(tk.Toplevel):
    """▶ 帶我走一次：照這一頁（或小視窗 host）的步驟，一步一步亮起要按的地方。那一步做完了自動到下一步。

    host = 小視窗（蝕刻精靈、匯出 PPT）：步驟用 guide.DIALOG_STEPS，導覽視窗掛在小視窗底下
    （精靈會擋住其他視窗的點擊，掛在它底下才按得到），小視窗關掉導覽就結束。"""

    def __init__(self, app, key, host=None, parent=None, ctx=None, steps=None, label="▶ 帶我走一次"):
        """ctx / steps：頁面裡一段比較細的導覽（例如 Flake 對位）：ctx = 那一頁、steps = 那一段的步驟。"""
        super().__init__(host if host is not None else app.root)
        self.app = app
        self.key = key
        self.host = host
        self.parent_tour = parent
        self.page = ctx if ctx is not None else (host if host is not None else app.page(key))
        self.steps = steps if steps is not None else (
            (guide.DIALOG_STEPS if host is not None else guide.STEPS).get(key) or [])
        self.sub = steps is not None
        self.i = 0
        self._job = None
        self._flash_job = None
        self._was_done = False
        self._finished = False
        self.title("帶我走一次")
        acc_key = guide.DIALOG_PAGE.get(key, key) if host is not None else key
        self.configure(bg=T.CARD, padx=12, pady=10, highlightthickness=2,
                       highlightbackground=T.accent(acc_key)["main"])
        self.transient(host if host is not None else app.root)
        self.resizable(False, False)
        a = T.accent(acc_key)
        hf = tk.Frame(self, bg=T.CARD)
        hf.pack(fill="x")
        self.hf = hf
        self.size_btn = ttk.Button(hf, text="▴ 縮小", style="Neutral.Ghost.TButton", command=self.toggle_compact)
        self.size_btn._tip_text = "縮成一行（小螢幕不擋畫面）／展開看完整說明"
        self.size_btn.pack(side="right", padx=(6, 0))
        self.c_end = ttk.Button(hf, text="✕", width=3, style="Neutral.Ghost.TButton", command=self.finish)
        self.c_end._tip_text = "結束導覽"
        self.c_next = ttk.Button(hf, text="下一步 ▶", style="Neutral.Accent.TButton", command=self.next)
        self.c_next._tip_text = "跳到下一步（做完這一步時也會自動跳過去）"
        self.head = tk.Label(hf, text="", bg=T.CARD, fg=a["text"], font=T.font(10, "bold"), anchor="w")
        self.head._no_wrap = True            # 標題固定一行（自動換行會讓一行模式的標題被擠成好幾行、切掉）
        self.head.pack(side="left", fill="x", expand=True)
        self.compact = False
        self.outside = False
        self._user_compact = None            # 使用者自己按過縮小 / 展開：之後照他的
        self.body = tk.Label(self, text="", bg=T.CARD, fg=T.TEXT, font=T.font(10), anchor="w", justify="left",
                             wraplength=T.px(360))
        self.body._no_wrap = True            # 已經自己設好換行寬度
        self.body.pack(fill="x", pady=(4, 8))
        bf = tk.Frame(self, bg=T.CARD)
        bf.pack(fill="x")
        self.end_btn = ttk.Button(bf, text="結束導覽", style="Neutral.Ghost.TButton", command=self.finish)
        self.end_btn._tip_text = "不走了（之後可以在提示列再按「▶ 帶我走一次」）"
        self.end_btn.pack(side="right")
        self.next_btn = ttk.Button(bf, text="下一步 ▶", style="Neutral.Accent.TButton", command=self.next)
        self.next_btn._tip_text = "跳到下一步（做完這一步時也會自動跳過去）"
        self.next_btn.pack(side="right", padx=(0, 6))
        self.again_btn = ttk.Button(bf, text="再指一次", style="Neutral.Ghost.TButton", command=self.point)
        self.again_btn._tip_text = "再閃一次要按的地方"
        self.again_btn.pack(side="left")
        self.bf = bf
        self.bind("<Escape>", lambda e: self.finish())
        self.bind("<Destroy>", self._on_destroy)            # 小視窗關掉時導覽跟著被關：一樣要收尾
        self.protocol("WM_DELETE_WINDOW", self.finish)
        tips.mark_used(app, scope=key if (host is not None or ctx is not None) else "App", label=label)
        self.show(0)

    def frames(self):
        return [self.host] if self.host is not None else _frames(self.app, self.page)

    # ---------------------------------------------------------------- 小螢幕：縮成一行
    def set_compact(self, on):
        """一行：「第 3 / 5 步：標題」＋ 下一步 ＋ 展開 ＋ ✕（完整說明在滑鼠停上去的提示裡）。"""
        on = bool(on)
        if on == self.compact:
            return
        self.compact = on
        if on:
            self.body.pack_forget()
            self.bf.pack_forget()
            self.c_end.pack(side="right", padx=(4, 0), before=self.size_btn)
            self.c_next.pack(side="right", padx=(6, 0), before=self.c_end)
            self.size_btn.configure(text="▾ 展開")
            self.head._tip_text = self.body.cget("text")
        else:
            self.c_next.pack_forget()
            self.c_end.pack_forget()
            self.body.pack(fill="x", pady=(4, 8))
            self.bf.pack(fill="x")
            self.size_btn.configure(text="▴ 縮小")
            self.head._tip_text = ""
        done = self.i >= len(self.steps)
        self.c_next.configure(text="關閉" if done else "下一步 ▶", command=self.finish if done else self.next)

    def toggle_compact(self):
        self._user_compact = not self.compact
        self.set_compact(self._user_compact)
        self.point()

    def show(self, i):
        self.i = i
        if i >= len(self.steps):
            self.head.configure(text="完成了 ✶")
            self.body.configure(text=("這個視窗的步驟走完了。" if self.host is not None else
                                      "這一段的步驟走完了。" if self.sub else "這一頁的基本流程走完了。") +
                                "之後滑鼠停在任何按鈕上會說明它做什麼；想找功能按 F1（⌕ 我想要…）。")
            self.next_btn.configure(text="關閉", command=self.finish)
            self.c_next.configure(text="關閉", command=self.finish)
            if self.compact:
                self.head._tip_text = self.body.cget("text")
            self.again_btn.pack_forget()
            self._place(None)
            return
        t, hint, done, targets = self.steps[i][:4]
        before = self.steps[i][4] if len(self.steps[i]) > 4 else None
        if before is not None:
            try:
                before(self.page)
            except Exception:
                pass
        try:
            self._was_done = bool(done(self.page, self.app))
        except Exception:
            self._was_done = False
        self.head.configure(text=f"第 {i + 1} / {len(self.steps)} 步：{t}" + ("　✓ 已經做過" if self._was_done else ""))
        self.body.configure(text=hint + ("\n（這一步已經做過了，看一下位置，按「下一步」繼續）" if self._was_done else
                                         "\n（做完這一步會自動到下一步）"))
        if self.compact:
            self.head._tip_text = self.body.cget("text")
        self.update_idletasks()
        self.point()
        if not self._was_done:
            self._watch()

    def point(self):
        if self.i >= len(self.steps):
            return False
        targets = self.steps[self.i][3]
        fr = self.frames()
        tips.clear_flash()                                    # 上一步的框先收掉（很快按「下一步」時不會留好幾圈）
        ok = point_at(self.app, self.page, targets, fr)
        w = None
        for t in targets:                                     # 放在「看得到的」那一個旁邊（例如沒選到的量法欄位是藏起來的）
            c = find_target(self.app, self.page, [t], fr)
            try:
                if c is not None and c.winfo_ismapped():
                    w = c
                    break
            except tk.TclError:
                continue
        self._place(w)
        return ok

    def _place(self, w):
        """導覽視窗放哪裡：
        1. 小視窗的導覽：先試著放在小視窗「外面」（右、左、下、上），完全不擋內容；
        2. 放不到外面（小視窗佔滿螢幕）而且是小螢幕（高度 < 900）→ 自動縮成一行，再放在要按的地方旁邊；
        3. 要按的地方旁邊：右、左（整個欄位區的左邊）、下、上；找不到要按的地方就放在右下角。"""
        try:
            self.update_idletasks()
            sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
            self.outside = bool(self.host is not None and self._outside(sw, sh))
            if self.outside:
                return
            if self._user_compact is None:
                self.set_compact(sh < 900)
                self.update_idletasks()
            tw, th = self.winfo_reqwidth(), self.winfo_reqheight()
            r = self.app.root
            if w is not None and w.winfo_ismapped():
                wx, wy, ww, wh = w.winfo_rootx(), w.winfo_rooty(), w.winfo_width(), w.winfo_height()
                lx = _column_left(w)                          # 放左邊時：放在整個欄位區的左邊（不蓋住欄位名稱）
                # 依序試：右邊、左邊、下面、上面；放得下（不超出螢幕、不蓋住要按的地方）就用那個
                spots = [(wx + ww + 16, wy - 10), (lx - tw - 16, wy - 10), (wx, wy + wh + 12), (wx, wy - th - 12)]
                x, y = next(((cx, cy) for cx, cy in spots if 8 <= cx <= sw - tw - 8 and 8 <= cy <= sh - th - 40),
                            spots[0])
                x = max(8, min(x, sw - tw - 8))
                y = max(8, min(y, sh - th - 40))
            else:
                if self.host is not None:
                    r = self.host
                x = r.winfo_rootx() + r.winfo_width() - tw - 30
                y = r.winfo_rooty() + r.winfo_height() - th - 60
            self.geometry(f"+{max(0, x)}+{max(0, y)}")
            self.lift()
        except tk.TclError:
            pass

    def _outside(self, sw, sh):
        """放在小視窗外面（右、左、下、上；完整的說明）。放得下就放好、回傳 True。"""
        if self._user_compact is None and self.compact:
            self.set_compact(False)
            self.update_idletasks()
        tw, th = self.winfo_reqwidth(), self.winfo_reqheight()
        h = self.host
        hx, hy, hw, hh = h.winfo_rootx(), h.winfo_rooty(), h.winfo_width(), h.winfo_height()
        title = 32                                            # 視窗標題列大約的高度
        for x, y in ((hx + hw + 12, hy), (hx - tw - 12, hy), (hx, hy + hh + 12), (hx, hy - th - title - 12)):
            if 4 <= x <= sw - tw - 4 and 4 <= y <= sh - th - 40:
                self.geometry(f"+{int(x)}+{int(y)}")
                self.lift()
                return True
        return False

    def _watch(self):
        if self._job is not None:
            try:
                self.after_cancel(self._job)
            except tk.TclError:
                pass
        self._job = self.after(500, self._check)

    def _check(self):
        self._job = None
        try:
            if self.host is not None and not self.host.winfo_exists():   # 小視窗關掉了（例如已經寫入）
                self.finish()
                return
        except tk.TclError:
            self.finish()
            return
        if self.i >= len(self.steps) or not self.winfo_exists():
            return
        try:
            ok = bool(self.steps[self.i][2](self.page, self.app))
        except Exception:
            ok = False
        if ok:
            self.show(self.i + 1)
        else:
            self._job = self.after(500, self._check)

    def next(self):
        self.show(self.i + 1)

    def finish(self):
        self._cleanup()
        try:
            self.destroy()
        except tk.TclError:
            pass

    def _on_destroy(self, e):
        if e.widget is self:
            self._cleanup()

    def _cleanup(self):
        if self._finished:
            return
        self._finished = True
        tips.clear_flash()
        if self._job is not None:
            try:
                self.after_cancel(self._job)
            except tk.TclError:
                pass
            self._job = None
        if getattr(self.app, "_tour", None) is self:
            self.app._tour = None
        if getattr(self.app, "_dlg_tour", None) is self:
            self.app._dlg_tour = None
        p = self.parent_tour                                  # 從頁面的導覽接過來的：回到頁面的導覽
        if p is not None:
            try:
                self.app.root.after_idle(p.resume)
            except tk.TclError:
                pass

    def resume(self):
        """小視窗的導覽結束後回到頁面的導覽：這一步做完了就直接到下一步。"""
        try:
            if self._finished or not self.winfo_exists():
                return
            self.deiconify()
        except tk.TclError:
            return
        i = self.i
        if i < len(self.steps):
            try:
                if self.steps[i][2](self.page, self.app):
                    i += 1
            except Exception:
                pass
        self.show(i)


def _column_left(w):
    """元件所在的那一欄（可以捲動的區塊或分頁）的左邊；找不到就用元件自己的左邊。"""
    from .widgets import ScrollFrame
    left = w.winfo_rootx()
    m = getattr(w, "master", None)
    while m is not None and not isinstance(m, tk.Toplevel) and not isinstance(m, tk.Tk):
        if isinstance(m, (ScrollFrame, ttk.Notebook)):
            try:
                return min(left, m.winfo_rootx())
            except tk.TclError:
                return left
        m = getattr(m, "master", None)
    return left


def demo_for(app, key):
    """導覽前要不要先載入範例資料：回傳 (說明, 載入的函式) 或 None（已經有資料）。"""
    page = app.page(key)
    if key in MEAS:
        if guide._files(page):
            return None
        return "這一頁還沒有資料：要先載入範例資料（程式合成的，不是真的量測）嗎？", app.open_demo
    if key == "Samples":
        if guide._samples_loaded(page):
            return None
        return "還沒有樣品：要先載入範例樣品（程式合成的）嗎？", page.open_demo
    if key == "AFM":
        if getattr(page, "img", None) is not None or getattr(page, "files", None):
            return None

        def load():
            from ..testdata import afm_flake
            d = os.path.join(tempfile.gettempdir(), "magic_demo_afm")
            afm_flake(d)
            page.set_folder(d)
        return "還沒有 AFM 檔：要先載入範例 AFM 影像（程式合成的）嗎？", load
    if key == "Flake":
        if page.tpl is not None or page.d.get("photos"):
            return None

        def load():
            from ..testdata import flake_scene
            sc = flake_scene(os.path.join(tempfile.gettempdir(), "magic_demo_flake"))
            page.load_template(sc["template"])
            page._demo_scene = sc
        return "還沒有設計：要先載入範例的 marker 範本和 OM 照片（程式合成的）嗎？", load
    return None
