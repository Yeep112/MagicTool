"""v0.108.0：Flake 說明卡片分組、步驟小動畫（gui/step_demo.py）用說明卡片的畫法。"""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
pytest.importorskip("tkinter")


def test_every_card_in_exactly_one_group():
    from magic.gui import help_cards as H
    for key, groups in H.GROUPS.items():
        names = [c[0] for c in H.HELP[key][1]]
        listed = [n for _t, ns in groups for n in ns]
        assert sorted(names) == sorted(listed), (key, set(names) ^ set(listed))
        assert all(H.group_of(key, i) is not None for i in range(len(names)))
    from magic.gui.flake_page import STEPS
    assert [t.split(" ", 1)[1] for t, _ in H.GROUPS["Flake"][:5]] == [s[1] for s in STEPS]
    assert max(len(ns) for _t, ns in H.GROUPS["Flake"][:5]) <= 10          # 一步太多張，目錄又要捲了


def test_part_of_route():
    from magic.gui.step_demo import _part
    r = [(0, 0), (10, 0), (10, 10)]
    assert _part(r, 0) == []
    assert _part(r, .25) == [(0, 0), (5, 0)]
    assert _part(r, .75) == [(0, 0), (10, 0), (10, 5)]
    assert _part(r, 1)[-1] == (10, 10)


def test_demo_frames_draw_and_reuse_the_base():
    import tkinter as tk
    try:
        r = tk.Tk()
    except tk.TclError:
        pytest.skip("沒有畫面")
    from magic.gui import step_demo as S
    try:
        for key in S.DURATION:
            d = S.StepDemo(r, key)
            d.pack()
            r.update()
            d.draw(0.0)
            base, im = d._base[1], d._img
            seen = set()
            for t in (0.0, .2, .4, .6, .8, 1.0):
                d.draw(t)
                assert d._base[1] is base and d._img is im, "底圖、PhotoImage 要重複用（不然每一格都慢）"
                from PIL import ImageTk
                seen.add(ImageTk.getimage(d._img).convert("RGB").tobytes())
            assert len(seen) >= 4, (key, "沒有在動")
            d.destroy()
    finally:
        r.destroy()
