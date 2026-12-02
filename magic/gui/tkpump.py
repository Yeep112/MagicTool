"""處理排隊的畫面事件，有時間上限（取代 Tk 的 update 指令）。

Mac 版 Tk 和系統的事件迴圈接在一起，update() 偶爾會一直有新的重畫要做、停不下來（雲端的 Mac 測試遇過）。
軟體自己需要「先把畫面畫出來」的地方（載入畫面、AI 截圖前）改用這個：最多做 budget 秒就回來。
"""
from __future__ import annotations

import time


def pump_events(w, budget=0.1):
    """把排隊的事件做完（像 update()），但最多 budget 秒。回傳是不是做完了。"""
    try:
        import _tkinter
        flags = _tkinter.DONT_WAIT
    except Exception:
        flags = 2
    t0 = time.perf_counter()
    try:
        while w.tk.dooneevent(flags):
            if time.perf_counter() - t0 > budget:
                return False
    except Exception:
        return False
    return True
