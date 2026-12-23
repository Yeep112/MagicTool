"""v0.86.0：Raman 背景扣除的「低於 0 的點很多」只在真的很多時才寫。合成資料。"""
import numpy as np

from magic import testdata  # noqa: F401  （確認套件載得起來）
from magic.raman import background as B


def test_neg_hint_only_when_many():
    import inspect
    src = inspect.getsource(B.raman_background)
    assert "neg_max > NEG_MANY" in src and 0 < B.NEG_MANY < 0.5
    i = src.index("低於 0 的點很多")
    assert "if neg_max > NEG_MANY" in src[max(0, i - 200):i], "那句話要在判斷裡面，不能每次都寫"
