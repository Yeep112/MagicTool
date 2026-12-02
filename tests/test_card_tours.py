"""說明卡片的「▶ 帶我走一次」（magic/gui/card_tours.py）：每一張卡片都有導覽，步驟格式正確。"""
import pytest

from magic.gui import card_tours as C


def test_steps_well_formed():
    tours = C.tours()
    assert set(tours) == {"PPMS", "SQUID", "Raman", "Etching", "AFM", "Flake", "Samples"}
    for key, cards in tours.items():
        for title, steps in cards.items():
            assert steps, (key, title)
            for st in steps:
                t, hint, done, targets, before = st[:5] if len(st) >= 5 else (*st, None)
                assert t and hint and callable(done) and targets, (key, title, t)
                assert before is None or callable(before), (key, title, t)
                for tg in targets:
                    assert isinstance(tg, str) and tg.strip(), (key, title, t)


def test_every_help_card_has_a_tour():
    pytest.importorskip("tkinter")
    from magic.gui import help_cards as H
    assert H.HINT_CARD[0] == C.HINT_TITLE and H.AI_CARD[0] == C.AI_TITLE and H.NOTES_CARD[0] == C.NOTES_TITLE
    for key, (_, cards) in H.HELP.items():
        for c in cards:
            assert C.steps_for(key, c[0]), f"{key}「{c[0]}」沒有「帶我走一次」（card_tours.py 加一段）"
        extra = set(C.tours().get(key, {})) - {c[0] for c in cards}
        assert not extra, f"{key} 的導覽對不到卡片（卡片改名了？）：{extra}"
