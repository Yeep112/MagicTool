"""v0.47 自訂快捷鍵：任何一頁的任何按鈕都可以自己加一個快捷鍵（⌨ 快捷鍵設定）。

  ‧ 存在 app.state["hotkeys"] = {頁面 key: {按鈕文字: "Ctrl+Shift+R"}}（每一頁分開，同一個鍵在不同頁可以做不同的事）
  ‧ 一個 bind_all 的 <KeyPress> 照「現在這一頁」找按鈕、按下去（invoke）；按鈕還不能按 → 狀態列說為什麼
  ‧ 沒有 Ctrl / Alt / ⌘ 的鍵（單一字母、數字）在打字的欄位裡不會觸發；小視窗開著時也不會
  ‧ 已經有用途的鍵（Ctrl+Z、Ctrl+S、Flake 畫布的單一字母…）不能再設：會說已經是什麼
"""
from __future__ import annotations

import re
import sys
import tkinter as tk
from tkinter import ttk

from . import guide
from . import icons as I
from . import theme as T

STATE_KEY = "hotkeys"
_APP = None
BUTTON_CLASSES = ("TButton", "TCheckbutton", "TRadiobutton", "Button", "Checkbutton", "Radiobutton")
TEXT_CLASSES = ("Entry", "TEntry", "Text", "Spinbox", "TSpinbox", "TCombobox", "Listbox")
MOD_KEYSYMS = {"Shift_L", "Shift_R", "Control_L", "Control_R", "Alt_L", "Alt_R", "Meta_L", "Meta_R", "Super_L",
               "Super_R", "Caps_Lock", "Num_Lock", "Scroll_Lock", "ISO_Level3_Shift", "Win_L", "Win_R", "App",
               "Mode_switch", "Hyper_L", "Hyper_R", "Option_L", "Option_R", "Command_L", "Command_R"}
PUNCT = {"minus": "-", "equal": "=", "comma": ",", "period": ".", "slash": "/", "semicolon": ";",
         "apostrophe": "'", "bracketleft": "[", "bracketright": "]", "backslash": "\\", "grave": "`"}
NAMED = {"space": "Space", "Delete": "Delete", "Insert": "Insert", "Home": "Home", "End": "End", "Prior": "PageUp",
         "Next": "PageDown", "Left": "←", "Right": "→", "Up": "↑", "Down": "↓"}
MOD_ORDER = ("Ctrl", "Alt", "⌘", "Shift")
# 一定要有修飾鍵才能設的鍵（不然會和平常的操作打架）
NEED_MOD = {"Space", "Delete", "Home", "End", "PageUp", "PageDown", "←", "→", "↑", "↓", "Insert"}


def _aqua():
    return sys.platform == "darwin"


def _mods_of_state(state):
    out = set()
    if state & 0x0001:
        out.add("Shift")
    if state & 0x0004:
        out.add("Ctrl")
    if _aqua():
        if state & 0x0008:
            out.add("⌘")
        if state & 0x0010:
            out.add("Alt")
    elif sys.platform.startswith("win"):
        if state & 0x20000:                      # Windows 的 Alt；0x0008 是 NumLock，不能算
            out.add("Alt")
    else:
        if state & 0x0008:
            out.add("Alt")
    return out


def key_name(keysym):
    """Tk keysym → 顯示 / 存的名字；不能當快捷鍵的回傳 None。"""
    ks = str(keysym or "")
    if not ks or ks in MOD_KEYSYMS:
        return None
    if len(ks) == 1 and ks.isalpha() and ks.isascii():
        return ks.upper()
    if len(ks) == 1 and ks.isdigit():
        return ks
    if re.fullmatch(r"F([1-9]|1[0-9]|2[0-4])", ks):
        return ks
    if ks in PUNCT:
        return PUNCT[ks]
    if ks in NAMED:
        return NAMED[ks]
    if re.fullmatch(r"KP_[0-9]", ks):
        return ks[3:]
    return None


def make_seq(mods, key):
    return "+".join([m for m in MOD_ORDER if m in mods] + [key])


def split_seq(seq):
    parts = str(seq or "").split("+")
    if len(parts) > 1 and parts[-1] == "":                 # "Ctrl++" 不會出現（沒有 + 鍵），保險
        parts = parts[:-2] + ["+"]
    return set(parts[:-1]), parts[-1] if parts else ""


def norm_seq(seq):
    mods, key = split_seq(seq)
    if not key:
        return ""
    k = key.upper() if len(key) == 1 and key.isalpha() else key
    alias = {"ctrl": "Ctrl", "control": "Ctrl", "alt": "Alt", "option": "Alt", "shift": "Shift", "cmd": "⌘",
             "command": "⌘", "⌘": "⌘"}
    return make_seq({alias.get(m.strip().lower(), m.strip()) for m in mods} & set(MOD_ORDER), k)


def seq_of_event(e):
    """KeyPress 事件 → "Ctrl+Shift+R"；純修飾鍵、不能用的鍵 → None。"""
    k = key_name(getattr(e, "keysym", ""))
    if k is None:
        return None
    try:
        st = int(getattr(e, "state", 0) or 0)
    except (TypeError, ValueError):
        st = 0
    return make_seq(_mods_of_state(st), k)


def has_strong_mod(seq):
    mods, key = split_seq(seq)
    return bool(mods & {"Ctrl", "Alt", "⌘"}) or bool(re.fullmatch(r"F\d+", key))


def check_seq(seq):
    """→ 錯誤訊息或 ""（這個組合本身可不可以用；不看有沒有被用掉）。"""
    mods, key = split_seq(seq)
    if not key:
        return "沒有按到可以用的鍵"
    if key in NEED_MOD and not (mods & {"Ctrl", "Alt", "⌘"}):
        return f"「{key}」要配 Ctrl / Alt 才能當快捷鍵（不然平常的操作會被吃掉）"
    if mods == {"Shift"} and not re.fullmatch(r"F\d+", key):
        return "Shift + 一個鍵 打字時會用到，請加 Ctrl 或 Alt（或用單一字母 / F 鍵）"
    return ""


# ---------------------------------------------------------------------------------------------- Tk 的綁定 → 名字
_TK_MODS = {"Control": "Ctrl", "Shift": "Shift", "Alt": "Alt", "Option": "Alt", "Meta": "Alt", "Command": "⌘",
            "Mod1": "⌘" if sys.platform == "darwin" else "Alt"}


def tk_seq_to_norm(seq):
    """"<Control-Key-z>" → "Ctrl+Z"；"<KeyPress-b>" → "B"；不是鍵盤的 → None。"""
    s = str(seq or "")
    if not (s.startswith("<") and s.endswith(">")) or "<<" in s:
        return None
    toks = s[1:-1].split("-")
    mods, rest = set(), []
    for t in toks:
        if t in _TK_MODS:
            mods.add(_TK_MODS[t])
        elif t in ("Key", "KeyPress"):
            continue
        elif t in ("KeyRelease", "Button", "ButtonPress", "ButtonRelease", "Motion", "Double", "Triple", "B1", "B2",
                   "B3", "Enter", "Leave", "FocusIn", "FocusOut", "Configure", "MouseWheel", "Destroy", "Map",
                   "Unmap", "Expose", "Visibility", "Activate", "Deactivate"):
            return None
        else:
            rest.append(t)
    if len(rest) != 1:
        return None
    ks = rest[0]
    if len(ks) == 1 and ks.isalpha() and ks.isupper():      # <Control-Z> = Ctrl+Shift+Z
        mods.add("Shift")
    k = key_name(ks)
    if k is None:
        return None
    return make_seq(mods, k)


# ---------------------------------------------------------------------------------------------- 存
def table(app):
    t = app.state.get(STATE_KEY)
    if not isinstance(t, dict):
        t = {}
        app.state[STATE_KEY] = t
    return t


def page_map(app, key):
    m = table(app).get(key)
    return m if isinstance(m, dict) else {}


def seq_for(app, key, label):
    n = guide.norm(label)
    for lab, s in page_map(app, key).items():
        if guide.norm(lab) == n:
            return s
    return ""


def set_hotkey(app, key, label, seq):
    """→ 錯誤訊息或 ""；seq 空白 = 拿掉。"""
    t = table(app)
    m = dict(page_map(app, key))
    n = guide.norm(label)
    for lab in [lab for lab in m if guide.norm(lab) == n]:
        m.pop(lab)
    if seq:
        seq = norm_seq(seq)
        err = check_seq(seq)
        if err:
            return err
        used = conflict(app, key, seq, label)
        if used:
            return used
        m[label] = seq
    if m:
        t[key] = m
    else:
        t.pop(key, None)
    try:
        app.save_state_soon()
    except Exception:
        pass
    return ""


def clear_page(app, key):
    table(app).pop(key, None)
    try:
        app.save_state_soon()
    except Exception:
        pass


# ---------------------------------------------------------------------------------------------- 已經有用途的鍵
APP_KEYS = {"Ctrl+S": "存圖", "Ctrl+E": "匯出結果", "Ctrl+K": "找功能", "F1": "找功能", "F5": "重畫", "F11": "只看圖", "Ctrl+Shift+C": "複製圖",
            "Ctrl+Z": "復原", "Ctrl+Y": "重做", "Ctrl+Shift+Z": "重做", "Ctrl+C": "複製", "Ctrl+V": "貼上",
            "Ctrl+X": "剪下", "Ctrl+A": "全選", "Alt+F4": "關閉視窗"}


class KeySheet(tk.Canvas):
    """快捷鍵小抄（v0.121，⚙ 設定 → 快捷鍵）：畫成一顆一顆鍵帽＋做什麼，照寬度排幾欄。一張畫布。"""

    def __init__(self, parent, items, col=200):
        from .canvas_rows import MFont
        super().__init__(parent, bg=str(parent.cget("bg")), highlightthickness=0, bd=0, width=T.px(200), height=10)
        self.items, self.col, self._w0 = list(items), T.px(col), 0
        self._f, self._fk = MFont(root=self, font=T.font(10)), MFont(root=self, font=T.font(9, "bold"))
        self.bind("<Configure>", lambda e: self._draw(), add="+")

    def texts(self):
        return [f"{k} {t}" for k, t in self.items]

    def _draw(self):
        from . import skin as K
        w = self.winfo_width()
        if w == self._w0 or w < T.px(120):
            return
        self._w0 = w
        self.delete("all")
        cols = max(1, min(4, w // self.col))
        rows, line, cap, cw = -(-len(self.items) // cols), T.px(30), T.px(21), w / cols
        self.configure(height=rows * line)
        for n, (keys, what) in enumerate(self.items):
            x, y = int((n // rows) * cw), (n % rows) * line + T.px(4)
            for k in keys.split("+"):
                kw = max(cap, self._fk.measure(k) + T.px(12))
                K.rr(self, x, y + T.px(2), x + kw, y + cap + T.px(2), T.LINE, r=T.px(5))           # 鍵帽下面那一條邊
                K.rr(self, x, y, x + kw, y + cap, T.CARD, T.LINE, r=T.px(5))
                self.create_text(x + kw / 2, y + cap / 2, text=k, font=self._fk, fill=T.TEXT)
                x += kw + T.px(4)
            self.create_text(x + T.px(5), y + cap / 2, text=what, font=self._f, fill=T.TEXT, anchor="w")


def sheet_items():
    """小抄上的：同一件事只留第一個鍵；Alt+F4 這種系統的不列。"""
    out, seen = [], set()
    for k, what in APP_KEYS.items():
        if what not in seen and what not in ("關閉視窗", "剪下", "全選", "複製", "貼上"):
            seen.add(what)
            out.append((k.replace("Ctrl", "⌘") if _aqua() and k != "Ctrl+Shift+Z" else k, what))
    return out


def _walk(w):
    st = [w]
    while st:
        x = st.pop()
        yield x
        try:
            st.extend(x.winfo_children())
        except tk.TclError:
            pass


def builtin_keys(app, key):
    """這一頁已經在用的鍵 → 做什麼（軟體本來的 + 這一頁元件上綁的，例如 Flake 畫布的單一字母）。"""
    out = dict(APP_KEYS)
    if _aqua():
        out.update({k.replace("Ctrl+", "⌘+"): v for k, v in APP_KEYS.items() if k.startswith("Ctrl+")})
    roots = [app.root]
    p = app.pages.get(key)
    if p is not None:
        try:
            roots += list(p.frames())
        except Exception:
            pass
    for i, r in enumerate(roots):
        ws = [r] if i == 0 else _walk(r)
        for w in ws:
            try:
                seqs = w.bind()
            except tk.TclError:
                continue
            for s in seqs:
                n = tk_seq_to_norm(s)
                if n and n not in out:
                    out[n] = "這一頁本來的快捷鍵"
    names = getattr(p, "builtin_key_names", None)          # 頁面可以給更好懂的名字（Flake：畫矩形、量距離…）
    if callable(names):
        try:
            out.update(names())
        except Exception:
            pass
    return out


def conflict(app, key, seq, label=None):
    """→ "「X」已經是…" 或 ""。"""
    seq = norm_seq(seq)
    alts = {seq}
    mods, k = split_seq(seq)
    if not mods and len(k) == 1 and k.isalpha():          # 單一字母：大小寫（Shift）算同一個
        alts.add(make_seq({"Shift"}, k))
    n = guide.norm(label) if label else None
    for lab, s in page_map(app, key).items():
        if norm_seq(s) in alts and guide.norm(lab) != n:
            return f"「{seq}」已經是「{guide.norm(lab)}」的快捷鍵"
    bk = builtin_keys(app, key)
    for a in alts:
        if a in bk:
            return f"「{seq}」已經是「{bk[a]}」（軟體本來的快捷鍵）"
    return ""


# ---------------------------------------------------------------------------------------------- 找按鈕
def label_of(w):
    from .tips import label_of as lo
    return lo(w).strip()


def buttons_of(page):
    """→ [(按鈕文字, 元件)]（同樣文字只留一個；看得到的優先）。"""
    seen = {}
    try:
        roots = list(page.frames())
    except Exception:
        roots = []
    for r in roots:
        for w in _walk(r):
            try:
                cls = w.winfo_class()
            except tk.TclError:
                continue
            if cls not in BUTTON_CLASSES:
                continue
            lab = label_of(w)
            if not lab or len(guide.norm(lab)) < 1:
                continue
            n = guide.norm(lab)
            old = seen.get(n)
            if old is None or (not _viewable(old[1]) and _viewable(w)):
                seen[n] = (lab, w)
    return sorted(seen.values(), key=lambda t: guide.norm(t[0]))


def _viewable(w):
    try:
        return bool(w.winfo_viewable())
    except tk.TclError:
        return False


def find_button(page, label):
    n = guide.norm(label)
    best = None
    try:
        roots = list(page.frames())
    except Exception:
        return None
    for r in roots:
        for w in _walk(r):
            try:
                if w.winfo_class() not in BUTTON_CLASSES:
                    continue
            except tk.TclError:
                continue
            if guide.norm(label_of(w)) != n:
                continue
            if _viewable(w):
                return w
            best = best or w
    return best


def _disabled(w):
    try:
        if str(w.cget("state")) == "disabled":
            return True
    except (tk.TclError, AttributeError):
        pass
    try:
        return bool(w.instate(["disabled"]))
    except (tk.TclError, AttributeError):
        return False


# ---------------------------------------------------------------------------------------------- 按下去
def install(app):
    global _APP
    _APP = app
    if getattr(app, "_hotkeys_installed", False):
        return
    app._hotkeys_installed = True
    app.root.bind_all("<KeyPress>", lambda e: dispatch(app, e), add="+")


def _main_top(app, top):
    """主視窗或 Flake 定位視窗（v0.64 起 Flake 在自己的視窗）。"""
    f = getattr(app, "is_main_top", None)
    return f(top) if callable(f) else top is app.root


def dispatch(app, e):
    pe = getattr(app, "page_of_event", None)              # v0.64：在哪個視窗按的就給那個視窗的頁面
    page = pe(e) if callable(pe) else getattr(app, "current", None)
    if page is None:
        return None
    m = page_map(app, getattr(page, "key", None))
    if not m:
        return None
    seq = seq_of_event(e)
    if not seq:
        return None
    label = next((lab for lab, s in m.items() if norm_seq(s) == seq), None)
    if label is None:
        mods, k = split_seq(seq)
        if mods == {"Shift"} and len(k) == 1 and k.isalpha():    # 單一字母開著 Caps Lock / 按著 Shift
            label = next((lab for lab, s in m.items() if norm_seq(s) == k), None)
    if label is None:
        return None
    w = getattr(e, "widget", None)
    try:
        if w is not None and not _main_top(app, w.winfo_toplevel()):   # 小視窗開著：不搶它的鍵
            return None
    except (tk.TclError, AttributeError):
        return None
    try:
        cls = w.winfo_class() if w is not None else ""
    except tk.TclError:
        cls = ""
    if cls in TEXT_CLASSES and not has_strong_mod(seq):                 # 在打字
        return None
    return press(app, page, label, seq)


def press(app, page, label, seq=""):
    b = find_button(page, label)
    if b is None:
        app.status(f"⌨ {seq}：這一頁現在沒有「{guide.norm(label)}」這個按鈕（⌨ 快捷鍵設定 可以改）", "warn")
        return "break"
    if _disabled(b):
        _t, need = guide.lookup(label, ["App"])
        try:
            from .tips import tip_of
            tt = tip_of(b)
            if "還不能按：" in tt:
                need = tt.split("還不能按：", 1)[1].strip()
        except Exception:
            pass
        app.status(f"⌨ {seq}：「{guide.norm(label)}」現在還不能按" + (f"（{need}）" if need else ""), "warn")
        return "break"
    try:
        b.invoke()
    except tk.TclError as ex:
        app.status(f"⌨ {seq}：按「{guide.norm(label)}」失敗：{ex}", "error")
        return "break"
    return "break"


def hint_of(w):
    """按鈕說明後面加「⌨ 快捷鍵 Ctrl+R」（有設的話）。"""
    app = _APP
    if app is None:
        return ""
    try:
        page = app.current
        if page is None:
            return ""
        lab = label_of(w)
        s = seq_for(app, page.key, lab) if lab else ""
        if not s:
            return ""
        top = w.winfo_toplevel()
        if not _main_top(app, top):
            return ""
        return f"⌨ 快捷鍵 {s}"
    except (tk.TclError, AttributeError):
        return ""


# ---------------------------------------------------------------------------------------------- 設定視窗
class HotkeysDialog(tk.Toplevel):
    """⌨ 快捷鍵設定：選一頁 → 找按鈕 → 按「設定快捷鍵…」→ 按下想要的鍵。"""

    def __init__(self, app, key=None):
        super().__init__(app.root)
        from .form import button_row
        from .widgets import fit_label, fit_window
        self.app = app
        self.title("快捷鍵設定")
        self.configure(bg=T.CARD, padx=12, pady=10)
        self.transient(app.root)
        fit_window(self, T.px(700), T.px(580), T.px_min(420), T.px_min(380))
        self.minsize(T.px_min(420), T.px_min(380))
        self.capturing = None
        names = guide.PAGE_NAMES
        self.keys = [k for k in app.keys() if k in app.pages] if hasattr(app, "keys") else list(app.pages)
        for k in app.pages:
            if k not in self.keys:
                self.keys.append(k)
        cur = key or getattr(getattr(app, "current", None), "key", None)
        if cur not in self.keys and self.keys:
            cur = self.keys[0]
        self.key = cur
        # 下面的按鈕先放（視窗矮的時候不會被擠掉）
        bot = tk.Frame(self, bg=T.CARD)
        bot.pack(side="bottom", fill="x", pady=(8, 0))
        from .dialog_head import DialogHead
        DialogHead(self, "⌨ 快捷鍵設定", self.key).pack(fill="x", pady=(0, T.px(8)))
        self.msg = fit_label(tk.Label(bot, text="", bg=T.CARD, fg=T.MUTED, font=T.font(9), anchor="w",
                                      justify="left"), 6)
        self.msg.pack(side="top", fill="x", pady=(0, 6))
        br, _m, (_a, _b, self.letters_btn) = button_row(bot, self.destroy, ("⌨ 設定快捷鍵…", self.start_capture), [
            ("✕ 拿掉", self.clear_one), ("↺ 這一頁全部拿掉", self.clear_all), ("✎ Flake 畫圖的單一字母…", self.open_letters)])
        br.pack(fill="x")
        top = tk.Frame(self, bg=T.CARD)
        top.pack(side="top", fill="x")
        fit_label(tk.Label(top, text="幫常用的按鈕加快捷鍵：選一頁 → 點一個按鈕 → 按「設定快捷鍵…」（或雙擊）→ 按下想要的鍵。"
                                     "建議用 Ctrl / Alt + 字母，或 F2～F12；單一字母只在不打字的時候有效。",
                           bg=T.CARD, fg=T.MUTED, font=T.font(9), anchor="w", justify="left"), 6).pack(fill="x")
        row = tk.Frame(top, bg=T.CARD)
        row.pack(fill="x", pady=(6, 4))
        tk.Label(row, text="頁面", bg=T.CARD, fg=T.TEXT, font=T.font(10)).pack(side="left")
        self.page_var = tk.StringVar(value=names.get(cur, cur or ""))
        self.page_cb = ttk.Combobox(row, textvariable=self.page_var, state="readonly", width=11,
                                    values=[names.get(k, k) for k in self.keys])
        self.page_cb.pack(side="left", padx=(6, 12))
        self.page_cb.bind("<<ComboboxSelected>>", lambda e: self.pick_page())
        tk.Label(row, text="找", bg=T.CARD, fg=T.TEXT, font=T.font(10)).pack(side="left")
        self.q = tk.StringVar()
        ent = ttk.Entry(row, textvariable=self.q, width=8)
        ent.pack(side="left", padx=(6, 8), fill="x", expand=True)
        self.q.trace_add("write", lambda *a: self.fill())
        self.only = tk.BooleanVar(value=False)
        row2 = tk.Frame(top, bg=T.CARD)                    # 自己一行：視窗窄（最小、Windows 字比較寬）時才不會被擠掉
        row2.pack(fill="x", pady=(0, 4))
        ttk.Checkbutton(row2, text="只看有設的", variable=self.only, command=self.fill).pack(side="left")
        body = tk.Frame(self, bg=T.CARD)
        body.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(body, columns=("key", "tip"), show="tree headings", selectmode="browse")
        self.tree.heading("#0", text="按鈕")
        self.tree.heading("key", text="快捷鍵")
        self.tree.heading("tip", text="說明")
        self.tree.column("#0", width=T.px(170), minwidth=T.px(90), stretch=False)
        self.tree.column("key", width=T.px(100), minwidth=T.px(70), stretch=False)
        self.tree.column("tip", width=T.px(300), minwidth=T.px(120), stretch=True)
        ys = ttk.Scrollbar(body, orient="vertical", command=self.tree.yview)
        xs = ttk.Scrollbar(body, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=ys.set, xscrollcommand=xs.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        ys.grid(row=0, column=1, sticky="ns")
        xs.grid(row=1, column=0, sticky="ew")
        body.rowconfigure(0, weight=1)
        body.columnconfigure(0, weight=1)
        self.tree.bind("<Double-1>", lambda e: self.start_capture())
        self.bind("<KeyPress>", self._key, add="+")
        self.bind("<Escape>", lambda e: self._esc())
        self.rows = {}
        self.pick_page(fill_only=True)

    # ---- 列表
    def pick_page(self, fill_only=False):
        names = guide.PAGE_NAMES
        lab = self.page_var.get()
        if not fill_only:
            self.key = next((k for k in self.keys if names.get(k, k) == lab), self.key)
        self._cancel_capture()
        self.btns = []
        p = self.app.pages.get(self.key)
        if p is not None:
            self.btns = [(lab_, w) for lab_, w in buttons_of(p) if guide.norm(lab_) not in ("", "?")]
        try:
            if self.key == "Flake":
                self.letters_btn.state(["!disabled"])
            else:
                self.letters_btn.state(["disabled"])
        except tk.TclError:
            pass
        self.fill()

    def fill(self):
        tr = self.tree
        sel = self.selected()
        tr.delete(*tr.get_children())
        self.rows = {}
        q = self.q.get().strip().lower()
        m = page_map(self.app, self.key)
        labels = [lab for lab, _w in self.btns]
        have = {guide.norm(lab) for lab in labels}
        for lab in m:                                           # 設過、但現在這一頁找不到的（介面改過）也列出來
            if guide.norm(lab) not in have:
                labels.append(lab)
        from .tips import scopes_of
        scope_w = {guide.norm(lab): w for lab, w in self.btns}
        for lab in labels:
            n = guide.norm(lab)
            s = seq_for(self.app, self.key, lab)
            if self.only.get() and not s:
                continue
            w = scope_w.get(n)
            tip = ""
            if w is not None:
                try:
                    tip, _need = guide.lookup(lab, scopes_of(w))
                except Exception:
                    tip = ""
            else:
                tip = "（這一頁現在找不到這個按鈕）"
            if q and q not in lab.lower() and q not in tip.lower() and q not in s.lower():
                continue
            name, rest = I.split(lab)                            # v0.119：符號換成和按鈕上一樣的圖示；只有圖示的按鈕寫它做什麼
            im = I.photo(tr, name, T.px(15), T.TEXT) if name else ""     # 選到的那一列底色會變：這裡用透明的（只有這個小視窗的幾十列）
            short = rest if name else lab
            iid = tr.insert("", "end", text=" " + (short or re.split(r"[（。；，:：]", tip)[0][:14]), image=im or "", values=(s or "—", tip.replace("\n", " ")))
            self.rows[iid] = lab
            if sel and guide.norm(sel) == n:
                tr.selection_set(iid)
                tr.see(iid)
        n_set = len(m)
        self.say(f"{guide.PAGE_NAMES.get(self.key, self.key)}：{len(self.btns)} 個按鈕，設了 {n_set} 個快捷鍵")

    def selected(self):
        s = self.tree.selection()
        return self.rows.get(s[0]) if s else None

    def say(self, text, kind="info"):
        col = {"warn": T.WARNING, "ok": T.SUCCESS}.get(kind, T.MUTED)
        self.msg.configure(text=text, fg=col)

    # ---- 設定
    def start_capture(self):
        lab = self.selected()
        if not lab:
            self.say("先在上面的表點一個按鈕", "warn")
            return False
        self.capturing = lab
        self.say(f"請按下要給「{guide.norm(lab)}」的鍵（Esc = 取消，Backspace = 拿掉）…", "ok")
        self.focus_set()
        return True

    def _cancel_capture(self):
        self.capturing = None

    def _esc(self):
        if self.capturing:
            self._cancel_capture()
            self.say("取消了")
            return "break"
        self.destroy()
        return "break"

    def _key(self, e):
        if not self.capturing:
            return None
        if getattr(e, "keysym", "") == "Escape":
            return None
        if getattr(e, "keysym", "") in ("BackSpace",):
            self.assign(self.capturing, "")
            return "break"
        seq = seq_of_event(e)
        if seq is None:
            if getattr(e, "keysym", "") not in MOD_KEYSYMS:
                self.say("這個鍵不能當快捷鍵：請用字母、數字、F1～F24（可以配 Ctrl / Alt / Shift）", "warn")
            return "break"
        self.assign(self.capturing, seq)
        return "break"

    def assign(self, lab, seq):
        err = set_hotkey(self.app, self.key, lab, seq)
        if err:
            self.say(err, "warn")
            return False
        self.capturing = None
        self.fill()
        self.say(f"「{guide.norm(lab)}」= {seq}" if seq else f"拿掉了「{guide.norm(lab)}」的快捷鍵", "ok")
        return True

    def clear_one(self):
        lab = self.selected()
        if not lab:
            self.say("先在上面的表點一個按鈕", "warn")
            return
        self.assign(lab, "")

    def clear_all(self):
        clear_page(self.app, self.key)
        self._cancel_capture()
        self.fill()
        self.say("這一頁的自訂快捷鍵都拿掉了", "ok")

    def open_letters(self):
        p = self.app.pages.get("Flake")
        if p is None:
            return None
        from . import flake_more as FM
        return FM.KeysEditDialog(p)


def open_dialog(app, key=None):
    d = getattr(app, "_hotkeys_dlg", None)
    try:
        if d is not None and d.winfo_exists():
            d.lift()
            if key and key != d.key:
                d.page_var.set(guide.PAGE_NAMES.get(key, key))
                d.pick_page()
            return d
    except tk.TclError:
        pass
    app._hotkeys_dlg = HotkeysDialog(app, key)
    return app._hotkeys_dlg
