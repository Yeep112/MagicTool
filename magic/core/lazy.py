"""用到才載入的套件（v0.115.0）：開軟體時不用等它。

pandas 載入要 0.2 秒（慢的電腦 0.5 秒以上），可是打開視窗的當下沒有一個地方用得到。分析模組寫
    from ..core.lazy import pd
用起來和 import pandas as pd 一樣，第一次真的用到（pd.DataFrame …）才載入。
自己寫的分析照舊 import pandas as pd 也可以，只是開軟體時會先載入。
"""
from __future__ import annotations

import importlib


class Lazy:
    """第一次拿裡面的東西時才 import（同時好幾條執行緒用到也沒關係：Python 的 import 自己會排隊）。"""
    __slots__ = ("_name", "_mod")

    def __init__(self, name):
        self._name, self._mod = name, None

    def __getattr__(self, k):
        if self._mod is None:
            self._mod = importlib.import_module(self._name)
        return getattr(self._mod, k)

    def __repr__(self):
        return f"<用到才載入的 {self._name}（{'載入了' if self._mod is not None else '還沒載入'}）>"


pd = Lazy("pandas")
