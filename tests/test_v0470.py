"""v0.47：自訂快捷鍵（不碰 Tk 的部分）、release / guide 的更新說明。"""
import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)



def _hk():
    try:
        import tkinter  # noqa: F401
    except ImportError:
        pytest.skip("沒有 tkinter")
    from magic.gui import hotkeys
    return hotkeys


class _Root:
    def bind(self, *a):
        return ("<Control-Key-s>", "<Control-z>", "<Control-Z>", "<F5>", "<Control-Key-1>")


class _App:
    def __init__(self):
        self.state = {}
        self.pages = {}
        self.root = _Root()
        self.saved = 0

    def save_state_soon(self):
        self.saved += 1


def test_key_names():
    hk = _hk()
    assert hk.key_name("a") == "A" and hk.key_name("A") == "A"
    assert hk.key_name("7") == "7" and hk.key_name("F12") == "F12"
    assert hk.key_name("Shift_L") is None and hk.key_name("Return") is None
    assert hk.key_name("comma") == "," and hk.key_name("Prior") == "PageUp"
    assert hk.make_seq({"Shift", "Ctrl"}, "R") == "Ctrl+Shift+R"
    assert hk.norm_seq("shift+ctrl+r") == "Ctrl+Shift+R"


def test_tk_seq():
    hk = _hk()
    assert hk.tk_seq_to_norm("<Control-Key-z>") == "Ctrl+Z"
    assert hk.tk_seq_to_norm("<Control-Z>") == "Ctrl+Shift+Z"
    assert hk.tk_seq_to_norm("<KeyPress-b>") == "B"
    assert hk.tk_seq_to_norm("<KeyPress-B>") == "Shift+B"
    assert hk.tk_seq_to_norm("<F5>") == "F5"
    assert hk.tk_seq_to_norm("<Button-1>") is None
    assert hk.tk_seq_to_norm("<<ComboboxSelected>>") is None
    assert hk.tk_seq_to_norm("<Key>") is None


def test_check_seq():
    hk = _hk()
    assert hk.check_seq("Ctrl+R") == ""
    assert hk.check_seq("F6") == "" and hk.check_seq("Shift+F6") == ""
    assert hk.check_seq("Shift+R")             # 打字會用到
    assert hk.check_seq("Delete")              # 要配修飾鍵
    assert hk.check_seq("Ctrl+Delete") == ""
    assert hk.has_strong_mod("Ctrl+J") and hk.has_strong_mod("F3") and not hk.has_strong_mod("J")


def test_set_and_conflict():
    hk = _hk()
    app = _App()
    assert "復原" in hk.set_hotkey(app, "PPMS", "▶ 畫圖", "Ctrl+Z")
    assert "本來" in hk.set_hotkey(app, "PPMS", "▶ 畫圖", "Ctrl+1")
    assert hk.set_hotkey(app, "PPMS", "▶ 畫圖", "Ctrl+Shift+P") == ""
    assert hk.seq_for(app, "PPMS", "畫圖") == "Ctrl+Shift+P"
    assert "已經是" in hk.set_hotkey(app, "PPMS", "存圖", "Ctrl+Shift+P")
    assert hk.set_hotkey(app, "SQUID", "存圖", "Ctrl+Shift+P") == ""        # 不同頁可以一樣
    assert hk.set_hotkey(app, "PPMS", "▶ 畫圖", "Q") == ""
    assert hk.set_hotkey(app, "PPMS", "存圖", "Shift+Q")                      # Shift + 字母不行
    assert hk.set_hotkey(app, "PPMS", "▶ 畫圖", "") == ""
    assert hk.seq_for(app, "PPMS", "畫圖") == ""
    assert "PPMS" not in app.state["hotkeys"]
    assert json.loads(json.dumps(app.state))                               # 存得進設定檔
    hk.clear_page(app, "SQUID")
    assert app.state["hotkeys"] == {}


def test_release_v0470():
    r = json.load(open(os.path.join(ROOT, "release.json"), encoding="utf-8"))
    ent = r if r["version"] == "0.47.0" else next(h for h in r["history"] if h["version"] == "0.47.0")
    txt = "".join(ent["notes"])
    assert "疊影" in txt and "快捷鍵" in txt
    assert any(h["version"] == "0.46.0" for h in r["history"])
    from magic.gui import guide
    assert "0.47.0" in guide.NEW
    assert "HotkeysDialog" in guide.TIPS and "⌨ 打開快捷鍵設定…" in guide.TIPS["SettingsDialog"]
