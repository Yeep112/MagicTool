"""螢幕縮放時圖跟畫布一樣大（magic/gui/mpl_dpi.py）：用假的畫布測「調完解析度之後」要做的事。"""
from magic.gui import mpl_dpi as M


class _Widget:
    def __init__(self):
        self.opts = {"width": "600", "height": "700"}

    def cget(self, k):
        return self.opts[k]

    def configure(self, **kw):
        self.opts.update({k: str(v) for k, v in kw.items()})


class _Fig:
    dpi = 100.0


class _Canvas:
    def __init__(self):
        self.w = _Widget()
        self.figure = _Fig()

    def get_tk_widget(self):
        return self.w


def test_after_restores_requested_size_and_refits(monkeypatch):
    c = _Canvas()
    fitted = []
    monkeypatch.setattr(M, "fit", lambda cv: fitted.append(cv) or True)
    snap = M._snapshot(c)
    c.figure.dpi = 150.0                          # matplotlib 調高解析度、把要求的大小放大 1.5 倍
    c.w.configure(width=900, height=1050)
    assert M._after(c, snap) is True
    assert c.w.opts == {"width": "600", "height": "700"}, "要求的大小要改回原本的"
    assert fitted == [c], "要照畫布實際的大小重排"


def test_after_does_nothing_when_dpi_same(monkeypatch):
    c = _Canvas()
    monkeypatch.setattr(M, "fit", lambda cv: (_ for _ in ()).throw(AssertionError("不該重排")))
    assert M._after(c, M._snapshot(c)) is False


def test_app_installs_fixes():
    src = open("magic/gui/app.py", encoding="utf-8").read()
    assert "mpl_dpi.install()" in src and "cjk_wrap.install_tk()" in src
