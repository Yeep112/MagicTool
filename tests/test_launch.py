"""給別人用之前的 20 件事（v0.127.0，docs/上線檢查.md）：看得清楚、只用鍵盤、不偷連網路、送出去之前先問。"""
import os
import re
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def theme():
    from magic.gui import theme as T
    old = T.THEME
    yield T
    T.apply_theme(old)


def test_text_is_readable_in_every_theme(theme):
    from magic.gui.colors import contrast
    T = theme
    white = lambda c: "#ffffff" if c == "white" else c                                  # noqa: E731
    for k in T.THEMES:
        T.apply_theme(k)
        for bg in ("CARD", "BG", "CHIP", "SUBTLE", "HOVER", "BTN", "STRIPE", "TEXT_BG"):
            for fg in ("TEXT", "MUTED", "FAINT", "SUCCESS", "WARNING", "ERROR"):
                got = contrast(getattr(T, fg), white(getattr(T, bg)))
                assert got >= 4.5, f"{k} {fg} 在 {bg} 上只有 {got:.2f}"
        for fg in ("HEADER_TEXT", "HEADER_MUTED", "HEADER_SUB"):
            assert contrast(getattr(T, fg), T.HEADER) >= 4.5, (k, fg)
        assert contrast(T.WARN_FG, T.WARN_BG) >= 4.5, k


def test_slides_do_not_go_online():
    from magic.fab import html_deck as HD
    src = (ROOT / "magic" / "fab" / "html_deck.py").read_text(encoding="utf-8")
    assert not re.search(r"https?://(fonts|api\.fontshare|[a-z.]*gstatic)", src)
    for key, t in HD.THEMES.items():
        css = HD.theme_css(key, "body")
        for fam in (t["display"], t["body"]):
            assert HD._near(fam) in css, (key, fam)                    # 每一種風格都有電腦本來就有的字型可以接手


class _App:
    def __init__(self, applied=True):
        self.state = {"etch_team_file": "applied"} if applied else {}
        self.settings = {"etching": {"gsheet_enabled": True}}
        self.prompts, self.root, self.saved = True, None, 0

    def apply_settings(self, cfg):
        self.settings = cfg

    def save_state_soon(self):
        self.saved += 1


def test_first_shared_write_asks_once():
    from magic.gui.sheet_setup import ok_to_send
    said = []

    def ask(title, text, parent=None):
        said.append(text)
        return ask.yes
    a = _App()
    ask.yes = True
    assert ok_to_send(a, ask=ask) and ok_to_send(a, ask=ask) and len(said) == 1        # 說好了就不再問
    for word in ("操作者", "速率", "照片本身不會", "看得到的人"):
        assert word in said[0]
    b = _App()
    ask.yes = False
    assert ok_to_send(b, ask=ask) is False and b.settings["etching"]["gsheet_enabled"] is False
    assert a.settings["etching"]["gsheet_enabled"] is True
    n = len(said)
    assert ok_to_send(_App(applied=False), ask=ask) and len(said) == n                 # 自己接的：接的時候就說過了


@pytest.fixture
def root():
    tk = pytest.importorskip("tkinter")
    try:
        r = tk.Tk()
    except tk.TclError:
        pytest.skip("沒有螢幕")
    # 雲端 Windows（Python 3.12）：同一個程式開過很多次 Tk 之後，Tk 自己的 tcl 檔有時找不到（tk_focusNext 不認得）。直接讀那一個檔
    r.tk.eval('if {![llength [info commands ::tk_focusNext]] && [catch {auto_load tk_focusNext} ok]} {set ok 0}\n'
              'if {![llength [info commands ::tk_focusNext]]} {source [file join $tk_library focus.tcl]}')
    from magic.gui.app import prepare
    prepare(r)
    yield r
    r.destroy()
    import gc
    gc.collect()


def _keys(w, *names):
    w.focus_force()
    w.update()
    for n in names:
        w.event_generate(f"<KeyPress-{n}>")
        w.update()


def test_drawn_rows_work_with_keys_only(root):
    import tkinter as tk
    from magic.gui.canvas_rows import RadioFlow
    from magic.gui.widgets import NavBar
    got = []
    nav = NavBar(root, [("量測", [("PPMS", "PPMS", "電性"), ("SQUID", "SQUID", "磁性"), ("Raman", "Raman", "光譜")])], got.append)
    nav.pack()
    var = tk.StringVar(root, "a")
    flow = RadioFlow(root, [("a", "甲"), ("b", "乙"), ("c", "丙")], var)
    flow.pack(fill="x")
    root.geometry("600x200")
    root.update()
    assert nav.tk_focusNext() is flow                                                  # Tab 走得到
    _keys(nav, "Right", "Right", "Return")
    assert got[-1] == "Raman" and nav.find_withtag("keynav")
    _keys(flow, "Down", "space")
    assert var.get() == "b" and flow.find_withtag("keynav") and not nav.find_withtag("keynav")
    _keys(flow, "End", "Return")
    assert var.get() == "c"


def test_empty_row_is_skipped_by_tab(root):
    import tkinter as tk
    from magic.gui.canvas_rows import ChipFlow
    row = ChipFlow(root, "流程", "#336699", lambda n: None)
    row.pack(fill="x")
    after = tk.Entry(root)
    after.pack()
    root.update()
    assert root.tk_focusNext() is after
    row.set_items([("去宇宙射線：開", True, "cosmic")])
    root.update()
    assert root.tk_focusNext() is row


def test_images_dropped_in_the_background_do_not_wait(root):
    """以前只有變數先記下來；圖和字型在背景執行緒被回收時會停下來等主執行緒（互等＝整個停住）。"""
    import time
    import tkinter as tk
    from magic.yeep_core import tkgc
    tkgc.LEFT.clear()
    box, took = [tk.PhotoImage(master=root, width=4, height=4)], []

    def back():
        t = time.monotonic()
        box.clear()
        took.append(time.monotonic() - t)
    th = threading.Thread(target=back)
    th.start()
    th.join(5)
    assert took and took[0] < 0.5 and len(tkgc.LEFT) >= 1
    tkgc.drain()
    assert not tkgc.LEFT


def test_checklist_and_privacy_page_exist():
    text = (ROOT / "docs" / "上線檢查.md").read_text(encoding="utf-8")
    rows = re.findall(r"^\| (\d+) \| [^|]+ \| (有|不適用|還沒) \| (.+) \|$", text, re.M)
    assert [int(n) for n, _s, _w in rows] == list(range(1, 21)) and not [n for n, s, _w in rows if s == "還沒"]
    page = (ROOT / "docs" / "隱私.md").read_text(encoding="utf-8")
    for word in ("api.github.com", "Google 試算表", "127.0.0.1", "怎麼全部刪掉", os.path.basename("MagicTool")):
        assert word in page
    assert "docs/隱私.md" in (ROOT / "README.md").read_text(encoding="utf-8")
