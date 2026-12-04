"""最近開過的資料夾（magic/gui/recent.py）、說明卡片的「哪一張在講這個」（help_cards.card_index）。"""
import os

import pytest

from magic.gui import recent


class FakeApp:
    def __init__(self):
        self.state = {}
        self.saved = 0

    def save_state_soon(self):
        self.saved += 1


def test_recent_order_dedupe_max(tmp_path):
    app = FakeApp()
    a, b = str(tmp_path / "a"), str(tmp_path / "b")
    recent.add(app, "PPMS", a)
    recent.add(app, "PPMS", b)
    recent.add(app, "PPMS", a + os.sep)                       # 同一個（結尾多一個斜線）不重複，移到最前面
    assert recent.items(app, "PPMS") == [os.path.normpath(a), os.path.normpath(b)]
    for k in range(recent.MAX + 5):
        recent.add(app, "PPMS", str(tmp_path / f"x{k}"))
    assert len(recent.items(app, "PPMS")) == recent.MAX
    assert recent.items(app, "SQUID") == [] and app.saved > 0
    recent.remove(app, "PPMS", str(tmp_path / f"x{recent.MAX + 4}"))
    assert len(recent.items(app, "PPMS")) == recent.MAX - 1
    recent.clear(app, "PPMS")
    assert recent.items(app, "PPMS") == []
    app.state["recent"] = "壞掉的資料"                          # 狀態檔壞掉也不會出錯
    assert recent.items(app, "PPMS") == []
    recent.add(app, "PPMS", a)
    assert recent.items(app, "PPMS") == [os.path.normpath(a)]


def test_recent_label():
    p = os.path.join("D:" + os.sep, "Data", "2025 PPMS", "901 RT")
    lab = recent.label(p)
    assert lab.startswith("901 RT") and "2025 PPMS" in lab
    long = os.path.join(*(["很長的資料夾名稱"] * 12), "最後")
    assert len(recent.label(long)) < 70 and recent.label(long).startswith("最後")


def test_every_step_has_a_help_card():
    pytest.importorskip("tkinter")
    from magic.gui import guide
    from magic.gui import help_cards as H
    for key, steps in guide.STEPS.items():
        for st in steps:
            i = H.card_index(key, st[0], st[1])
            assert i is not None, f"{key}「{st[0]}」對不到說明卡片（help_cards.ALIASES 加一行）"
            assert H.HELP[key][1][i][0] != H.HINT_CARD[0]


def test_card_index_examples():
    pytest.importorskip("tkinter")
    from magic.gui import help_cards as H
    title = lambda k, i: H.HELP[k][1][i][0]
    assert title("AFM", H.card_index("AFM", "自動框")) == "自動框"
    assert title("Flake", H.card_index("Flake", "對位")) == "自動對位（各倍率一次）"   # v0.25：對位這一步先自動對位
    assert title("PPMS", H.card_index("PPMS", "R–T 與 Tc", kind="analysis")) == "選分析"
    assert H.card_index("PPMS", "完全不相干的東西") is None
    assert H.card_for_entry(None, ("收更新", "上方工具列", "", "App", ("button", "📥 收更新"))) is None
    r = H.card_for_entry(None, ("開 PPMS 量測檔（.dat）", "PPMS", "可以讀 dat", "PPMS", ("button", "選檔案")))
    assert r and title(*r) == H.FILE_CARD
