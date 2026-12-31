"""scipy 只從這裡載入第一次（v0.126.0）。

兩個執行緒同時第一次 import scipy 的不同部分（開軟體後在背景載入的那個、和第一張圖），Python 為了不卡死，會讓其中一個拿到
「載入到一半」的模組 → ImportError: cannot import name … from partially initialized module。實際試 25 次有 4 次。
以前以為 Python 會自己等，對 scipy 這種互相 import 的套件不成立。所以用一個鎖：先來的載完，後來的才繼續。"""
from __future__ import annotations

import sys
import threading

_lock = threading.RLock()
_done = False


def ensure():
    """把常用的幾塊載好（已經載好就馬上回來）。在背景執行緒叫。"""
    global _done
    if _done:
        return
    with _lock:
        if _done:
            return
        import scipy.interpolate  # noqa: F401
        import scipy.ndimage  # noqa: F401
        import scipy.optimize  # noqa: F401
        import scipy.signal  # noqa: F401
        _done = True


def wait_if_loading():
    """別的執行緒正在載入 → 等它載完；還沒有人開始就不等（不用 scipy 的工作不要多花這個時間）。"""
    if not _done and "scipy" in sys.modules:
        ensure()
