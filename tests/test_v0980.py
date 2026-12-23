"""v0.98.0：樣品頁「▶ 在 Daybook 看紀錄」。"""
from __future__ import annotations


class _App:
    def __init__(self):
        self.said = []

    def status(self, text, *a):
        self.said.append(text)


def _page(sample=None):
    from magic.gui.samples_page import SamplePage
    page = SamplePage.__new__(SamplePage)              # 不開視窗：只測傳訊息這一段
    page.app, page.sample = _App(), sample
    return page


def test_sends_only_the_sample_number(tmp_path, monkeypatch):
    monkeypatch.setenv("YEEP_MSG_DIR", str(tmp_path))
    from magic.yeep_core import yeepmsg
    page = _page({"label": "A012", "key": "a012", "dir": "D:/private/A012"})
    assert page.open_in_daybook()
    msgs = yeepmsg.take("daybook")
    assert len(msgs) == 1 and msgs[0]["kind"] == "open" and msgs[0]["from"] == "magictool"
    assert msgs[0]["context"] == {"sample": "A012"}
    assert "#A012" in page.app.said[0]


def test_nothing_selected_sends_nothing(tmp_path, monkeypatch):
    monkeypatch.setenv("YEEP_MSG_DIR", str(tmp_path))
    from magic.yeep_core import yeepmsg
    assert _page().open_in_daybook() is None
    assert yeepmsg.take("daybook") == []


def test_button_has_a_tip():
    from magic.gui import guide as G
    assert "▶ 在 Daybook 看紀錄" in G.TIPS["Samples"]
