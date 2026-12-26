"""背景在算東西的時候，畫面照樣順（v0.115.0）。

Tk 的每一個小動作（改一個字、排一次版）都會放開 Python 的鎖、做完再拿回來；背景剛好有一條執行緒在算，拿回來就要等它換手。
Python 預設 5 ms 才換手一次，Windows 的計時器又是 15.6 ms 一格 → 切一頁有幾百個小動作，背景只要有一件事在算（讀檔、擬合），
切頁就從 45 ms 變成 2.3 秒（最久 9 秒），兩件事 6 秒。以前「有時候會卡住」、開軟體後 10 秒左右頓幾秒，多半是這個。

  一件背景工作：間隔調到最短 → 畫面要用馬上換手，背景的速度不變
  兩件以上：Windows 上最短的間隔會讓背景工作一直互相換手（慢 3～20 倍）→ 用 1 ms，並把這個程式的計時器調成 1 ms 一格

背景工作用 with working(): 包起來（App.submit、背景執行緒），這裡才知道同時有幾件。
Windows 上量的（切一頁的中位數，2026-12-27）：背景沒事 45 ms；一件事 2100–2700 → 70 ms；兩件事 7300–11000 → 575 ms；背景計算的速度都不變。
只有一顆核心的電腦不改：等的那一條會空轉，反而搶掉另一條的時間。
"""
from __future__ import annotations

import contextlib
import os
import sys
import threading

DEFAULT = 0.005                     # Python 原本的
SOLO = 0.0005                       # 背景最多一件事
MANY = 0.001 if os.name == "nt" else 0.0005          # 兩件以上（Linux、Mac 沒有上面說的問題）
_lock = threading.Lock()
_n = 0
_main = 0                           # 主執行緒正在畫圖（大量 Python 計算）的層數
_on = False
_free = threading.Event()           # 主執行緒沒有在畫圖：小圖、預覽這種不急的可以做
_free.set()


def install():
    """開軟體時叫一次（主執行緒）。→ 有沒有開。"""
    global _on
    if _on or (os.cpu_count() or 1) < 2:
        return _on
    if os.name == "nt":
        try:                                                # 只影響這個程式（Windows 10 2004 以後）；程式結束自動還原
            import ctypes
            ctypes.windll.winmm.timeBeginPeriod(1)
        except Exception:                                   # noqa: BLE001（調不了：1 ms 會和 5 ms 差不多，不會更差）
            pass
    _on = True
    _apply()
    return True


def uninstall():
    """還原（測試用）。"""
    global _on
    if _on and os.name == "nt":
        try:
            import ctypes
            ctypes.windll.winmm.timeEndPeriod(1)
        except Exception:                                   # noqa: BLE001
            pass
    _on = False
    sys.setswitchinterval(DEFAULT)


def _apply():
    if _on:
        sys.setswitchinterval(SOLO if _n <= 1 and not _main else MANY)


@contextlib.contextmanager
def drawing():
    """主執行緒要畫圖了（建圖、matplotlib 畫，幾百 ms 都在算 Python）：這時候最短的間隔會和背景那一條互相換手，
    Windows 上 250 ms 的圖要畫 1.2 秒（v0.115.0 第一次推的，雲端量到的）→ 改用 1 ms；不急的背景工作先停一下（give_way）。"""
    global _main
    if threading.current_thread() is not threading.main_thread():
        yield
        return
    with _lock:
        _main += 1
        _free.clear()
        _apply()
    try:
        yield
    finally:
        with _lock:
            _main -= 1
            if not _main:
                _free.set()
            _apply()


def give_way(limit=2.0):
    """不急的背景工作（一個檔一個檔做的小圖）：每做一個之前叫一次，主執行緒在畫圖就等它畫完。"""
    _free.wait(limit)


@contextlib.contextmanager
def working():
    """這條背景執行緒正在做事。"""
    global _n
    with _lock:
        _n += 1
        _apply()
    try:
        yield
    finally:
        with _lock:
            _n -= 1
            _apply()


def running():
    return _n
