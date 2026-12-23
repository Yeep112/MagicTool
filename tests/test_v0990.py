"""v0.99.0：縮字改二分搜尋（結果和一個字一個字試一樣、量的次數少很多）；頁面分段建。不開視窗。"""
import random

from magic.core.panes import fit_text
from magic.gui.stepbuild import StepBuild


def _slow(measure, text, width):
    if width <= 0:
        return ""
    if measure(text) <= width:
        return text
    for n in range(len(text) - 1, 0, -1):
        t = text[:n].rstrip() + "…"
        if measure(t) <= width:
            return t
    return ""


def test_fit_text_same_as_one_by_one():
    rnd = random.Random(1)
    size = {c: rnd.randint(3, 14) for c in "abcdefg 中文字寬度不一樣…（）"}

    def measure(t):
        return sum(size[c] for c in t)
    for _ in range(400):
        text = "".join(rnd.choice(list(size)[:-3]) for _ in range(rnd.randint(0, 40)))
        w = rnd.randint(-5, 400)
        assert fit_text(measure, text, w) == _slow(measure, text, w), (text, w)


def test_fit_text_measures_few_times_and_always():
    n = [0]

    def measure(t):
        n[0] += 1
        return 10 * len(t)
    assert fit_text(measure, "字" * 200, 300) == "字" * 29 + "…"
    assert n[0] <= 12, n[0]
    assert fit_text(measure, "一二三", 5) == "" and fit_text(measure, "一二三", 5, always=True) == "…"
    assert fit_text(measure, "", 5, always=True) == ""


class _Page(StepBuild):
    def __init__(self, steps=False, bad=False):
        self.did = []
        self.bad = bad
        self.start_build(self._build(), steps)

    def _build(self):
        self.did.append(1)
        yield
        if self.bad:
            raise ValueError("x")
        self.did.append(2)
        yield
        self.did.append(3)


def test_step_build():
    assert _Page().did == [1, 2, 3]                      # 平常：一次建完
    p = _Page(steps=True)
    assert p.did == [1]
    assert p.build_more() is True and p.did == [1, 2]
    p.finish_build()                                     # 建到一半就點過去：當場做完
    assert p.did == [1, 2, 3] and p.build_more() is False
    b = _Page(steps=True, bad=True)
    try:
        b.build_more()
    except ValueError:
        pass
    else:
        raise AssertionError("建的時候出錯要往外丟")
    assert b.build_more() is False
