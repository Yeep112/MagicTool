"""捲動區塊：別的程式碼綁 ScrollFrame 的 body / canvas 的 <Configure> 時要用 add="+"，
不然會蓋掉 ScrollFrame 自己更新捲動範圍的綁定（說明卡片就是這樣捲不動的）。"""
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_scrollframe_configure_not_replaced():
    bad = []
    gui = os.path.join(ROOT, "magic", "gui")
    pat = re.compile(r"\.(body|sf\.canvas|canvas)\.bind\(\s*\"<Configure>\"")
    for n in sorted(os.listdir(gui)):
        if not n.endswith(".py") or n == "widgets.py":
            continue
        with open(os.path.join(gui, n), encoding="utf-8") as f:
            for i, line in enumerate(f, 1):
                if pat.search(line) and 'add="+"' not in line:
                    bad.append(f"{n}:{i}")
    assert not bad, "綁 ScrollFrame 的 <Configure> 要加 add=\"+\"：" + "、".join(bad)


def test_wheel_units():
    import pytest
    pytest.importorskip("tkinter")
    from magic.gui.widgets import wheel_units

    class E:
        def __init__(self, delta=0, num=None):
            self.delta, self.num = delta, num
    assert wheel_units(E(-120)) == 2 and wheel_units(E(240)) == -4
    assert wheel_units(E(3)) == -1 and wheel_units(E(-1)) == 1 and wheel_units(E(0)) == 0
    assert wheel_units(E(num=4)) == -2 and wheel_units(E(num=5)) == 2
