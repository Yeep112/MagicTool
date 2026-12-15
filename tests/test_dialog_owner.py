"""v0.64：在 Flake 視窗開的小視窗掛在 Flake 視窗上（magic/gui/dialog_owner.py 的判斷，不開視窗）。"""
import pytest

pytest.importorskip("tkinter")
from magic.gui import dialog_owner as D  # noqa: E402


class _Top:
    def __init__(self, shown=True):
        self.shown = shown

    def winfo_exists(self):
        return True

    def state(self):
        return "normal" if self.shown else "withdrawn"


class _W:
    def __init__(self, top):
        self.top = top

    def winfo_toplevel(self):
        return self.top


class _App:
    def __init__(self, fw):
        self.root = object()
        self.flake_win = fw
        self.pages = {"Flake": object(), "PPMS": object()}
        self.current = self.pages["PPMS"]


def test_owner_follows_focus_window():
    fw = _Top()
    app = _App(fw)
    assert D.owner(app, focus=_W(fw)) is fw                    # 焦點在 Flake 視窗
    assert D.owner(app, focus=_W(app.root)) is None            # 焦點在主視窗：照原本的
    assert D.owner(app, focus=_W(_Top())) is None              # 焦點在別的小視窗
    assert D.owner(app, focus=None) is None                    # 焦點不在軟體、現在操作主視窗那一頁
    app.current = app.pages["Flake"]
    assert D.owner(app, focus=None) is fw                      # 焦點不在軟體、現在操作 Flake


def test_owner_none_when_hidden_or_mac():
    app = _App(_Top(shown=False))
    assert D.owner(app, focus=_W(app.flake_win)) is None        # Flake 視窗藏著
    app = _App(None)                                            # Mac：Flake 在主視窗裡
    assert D.owner(app, focus=None) is None
