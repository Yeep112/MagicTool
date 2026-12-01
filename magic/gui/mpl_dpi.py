"""螢幕縮放（125%、150%）時，matplotlib 的圖要跟畫布一樣大。

Windows 開了螢幕縮放時，matplotlib 第一次顯示圖的時候會把圖的解析度（dpi）調高（100% → 150%）。
3.10 以前只把畫布「要求的大小」放大，沒有照畫布實際的大小重排：圖比畫布大 1.5 倍，
右邊（色條）和下面（profile）被切掉，要拉一下視窗才恢復（開啟程式時最明顯）。
3.11 會照實際大小重排，但一樣會把畫布要求的大小放大（可能把旁邊的東西擠掉）。

install() 之後，matplotlib 每次調完解析度：
- 畫布要求的大小改回原本的（版面不會因為換解析度而變）
- 圖照畫布實際的大小重排、重畫
"""
from __future__ import annotations

import weakref

_CANVASES = weakref.WeakSet()       # 建過的圖（自我測試用：每一張都檢查）
_installed = False


def installed():
    return _installed


def canvases():
    out = []
    for c in list(_CANVASES):
        try:
            if c.get_tk_widget().winfo_exists():
                out.append(c)
        except Exception:
            pass
    return out


def _snapshot(c):
    w = c.get_tk_widget()
    try:
        req = (w.cget("width"), w.cget("height"))
    except Exception:
        req = None
    return req, float(c.figure.dpi)


def fit(c):
    """圖照畫布實際的大小重排、重畫（不經過 SmoothCanvas 的延遲與「大小沒變就略過」）。"""
    w = c.get_tk_widget()
    try:
        aw, ah = int(w.winfo_width()), int(w.winfo_height())
    except Exception:
        return False
    if aw < 2 or ah < 2:
        return False
    relayout = getattr(c, "relayout", None)          # SmoothCanvas：字變大了，子圖位置要重新算
    if callable(relayout):
        relayout()

    class _Event:
        pass
    ev = _Event()
    ev.width, ev.height = aw, ah
    try:
        from matplotlib.backends._backend_tk import FigureCanvasTk
        FigureCanvasTk.resize(c, ev)
    except Exception:
        return False
    return True


def _after(c, snap):
    """matplotlib 調完解析度之後：要求的大小改回原本的，圖照實際大小重排。"""
    req, dpi0 = snap
    if float(c.figure.dpi) == dpi0:
        return False
    if req is not None:
        try:
            c.get_tk_widget().configure(width=req[0], height=req[1])
        except Exception:
            pass
    fit(c)
    return True


def simulate(c, ratio, fix=True):
    """自我測試用：照 matplotlib 3.10 在 Windows 螢幕縮放時做的事（只調解析度、放大要求的大小），
    fix=True 再接著做我們的修正。回傳解析度有沒有變。"""
    snap = _snapshot(c)
    if not c._set_device_pixel_ratio(ratio):
        return False
    w, h = c.get_width_height(physical=True)
    try:
        c.get_tk_widget().configure(width=w, height=h)
    except Exception:
        pass
    if fix:
        _after(c, snap)
    return True


def install():
    """在建立任何圖之前呼叫一次（App 一開始）。"""
    global _installed
    if _installed:
        return
    try:
        from matplotlib.backends import _backend_tk as B
        cls = B.FigureCanvasTk
    except Exception:
        return
    orig_init = cls.__init__

    def __init__(self, *args, **kwargs):
        orig_init(self, *args, **kwargs)
        try:
            _CANVASES.add(self)
        except Exception:
            pass
    cls.__init__ = __init__
    orig_upd = getattr(cls, "_update_device_pixel_ratio", None)
    if orig_upd is not None:
        def _update_device_pixel_ratio(self, event=None):
            snap = _snapshot(self)
            orig_upd(self, event)
            try:
                _after(self, snap)
            except Exception:
                pass
        cls._update_device_pixel_ratio = _update_device_pixel_ratio
    _installed = True
