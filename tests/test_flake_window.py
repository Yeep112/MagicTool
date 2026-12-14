"""v0.64：Flake 定位在自己的視窗：上次的位置還在螢幕上才照用（拔掉第二個螢幕後不會開在看不到的地方）。"""
import os

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class _FakeRoot:
    def __init__(self, w=1920, h=1080):
        self.w, self.h = w, h

    def winfo_vrootx(self):
        return 0

    def winfo_vrooty(self):
        return 0

    def winfo_vrootwidth(self):
        return self.w

    def winfo_vrootheight(self):
        return self.h

    def winfo_screenwidth(self):
        return self.w

    def winfo_screenheight(self):
        return self.h


def test_onscreen_geo_keeps_visible_and_drops_offscreen():
    pytest.importorskip("tkinter")
    from magic.gui.app import _onscreen_geo
    r = _FakeRoot()
    assert _onscreen_geo("900x700+40+30", r) == "900x700+40+30"
    assert _onscreen_geo("900x700+2500+30", r) is None          # 第二個螢幕拔掉了
    assert _onscreen_geo("900x700+-2000+30", r) is None
    assert _onscreen_geo("900x700+100+1070", r) is None          # 跑到螢幕下面
    assert _onscreen_geo("", r) is None and _onscreen_geo(None, r) is None
    assert _onscreen_geo("亂寫", r) is None


def test_app_source_has_flake_window_pieces():
    src = open(os.path.join(ROOT, "magic", "gui", "app.py"), encoding="utf-8").read()
    for s in ("def _build_flake_win", "def hide_flake", "def page_of_event", "def _mirror_keys", "self._mirror_keys()",
              "def is_main_top", "main_instrument"):
        assert s in src, s
    hk = open(os.path.join(ROOT, "magic", "gui", "hotkeys.py"), encoding="utf-8").read()
    assert "is not app.root" not in hk, "快捷鍵在 Flake 視窗也要能用（用 app.is_main_top）"
