"""開檔提示（magic/gui/filehints.py）：說明和實際讀得了的檔案一致；所有開檔視窗都經過它。"""
import os
import re

from magic.gui import filehints as FH

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_every_hint_complete():
    for k, h in FH.HINTS.items():
        assert h.what, k
        for label, pats in h.types:
            assert label and pats, k
            for p in pats.split():
                assert re.fullmatch(r"\*(\.[a-z0-9]+)+", p), (k, p)
        t = FH.text(k, folder=True)
        assert t.startswith("⇱ 可以讀：")
        if h.example:
            assert h.example in t
        assert FH.filetypes(k)[-1] == ("所有檔案", "*.*")
        assert FH.explain(k).startswith("這裡可以讀：")
        assert FH.short(k)


def test_instrument_patterns_match():
    from magic.core.registry import INSTRUMENTS
    for key in ("PPMS", "SQUID", "Raman"):
        exts = set(FH.exts_of([key]))
        pats = {p.lstrip("*") for p in INSTRUMENTS[key].patterns}
        assert pats <= exts and exts <= pats, (key, pats, exts)


def test_afm_and_photo_types_match_readers():
    from magic.afm import io as AIO
    from magic.fab import folders as F
    from magic.layout import project as P
    assert set(AIO.EXTS) == set(FH.exts_of(["afm"]))
    assert set(FH.exts_of(["om_slot"])) <= F.IMAGE_EXT
    assert set(FH.exts_of(["om_photo"])) <= F.IMAGE_EXT
    assert {".dxf", ".gds"} <= set(FH.exts_of(["flake_template"]))
    assert FH.get("flake_design").types[0][1] == "*" + P.EXT


def test_search_items_find_extensions():
    from magic.gui import guide
    idx = guide.build_index(None)
    for q, page in (("gwy", "AFM"), ("dxf", "Flake 定位"), ("dat", "PPMS"), ("xlsx", "樣品"), ("csv", "Raman")):
        hits = guide.search(idx, q)
        assert any(h[1] == page and h[0][:1] in "開選" for h in hits), (q, page)


def test_card_text():
    one = FH.card_text(["Raman"])
    assert "例如：" in one and "不行：" in one
    many = FH.card_text(["flake_template", "om_photo"])
    assert many.count("• ") == 2 and "marker_A.dxf" in many


def test_all_open_dialogs_go_through_filehints():
    """以後新增的開檔視窗也要寫出可以讀什麼：magic/gui 裡不要直接呼叫 askopenfilename / askdirectory。"""
    allowed = {"filehints.py", "settings_dialog.py"}          # 設定：沒有指定種類的那幾列（例如輸出資料夾）
    bad = []
    gui = os.path.join(ROOT, "magic", "gui")
    for n in sorted(os.listdir(gui)):
        if not n.endswith(".py") or n in allowed:
            continue
        with open(os.path.join(gui, n), encoding="utf-8") as f:
            for i, line in enumerate(f, 1):
                if re.search(r"filedialog\.ask(openfilenames?|directory)\b", line):
                    bad.append(f"{n}:{i}")
    assert not bad, "請改用 filehints.ask_open / ask_dir：" + "、".join(bad)
