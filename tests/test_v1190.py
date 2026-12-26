"""v0.119.0：外觀、配色用看的選；小視窗整理（樣品設定、待確認、日誌、快捷鍵…）；輸入框和介面同一種字。"""
import os

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _src(p):
    with open(os.path.join(ROOT, p), encoding="utf-8") as fh:
        return fh.read()


def test_every_look_has_its_own_picture():
    from magic.gui import look_cards as LC
    from magic.gui import theme as T
    from magic.gui.colors import to_rgb
    ims = {k: LC.theme_image(k, 150, 94) for _l, k in T.theme_choices()}
    assert set(ims) == set(T.THEMES) == set(LC.NOTES), "每一種外觀都要有小圖和一句說明"
    for k, im in ims.items():
        assert im.size == (150, 94) and im.mode == "RGB"
        head = im.getpixel((144, 5))
        assert max(abs(a - b) for a, b in zip(head, to_rgb(T.THEMES[k]["HEADER"]))) <= 6, f"{k}：標頭要是這種外觀的顏色"
    assert len({im.tobytes() for im in ims.values()}) == len(ims)


def test_palette_pictures_show_the_colours():
    from magic.core import plotstyle as PS
    from magic.gui import look_cards as LC
    from magic.gui.colors import to_rgb
    for name, cs in PS.PALETTES.items():
        im = LC.palette_image(tuple(cs), 150, 62)
        px = im.load()
        for c in cs[:7]:
            want = to_rgb(c)
            assert any(max(abs(a - b) for a, b in zip(px[x, y], want)) < 60 for x in range(0, 150, 2) for y in range(62)), (name, c)


def test_same_kind_of_review_goes_together():
    from magic.gui.samples_page import review_parts as f
    a = f("Marker #1（資料夾 03 Lift Off）在試算表沒有對應的步驟，種類是推測的")
    b = f("Contact #2（資料夾 07 Lithography、08 Lift Off）在試算表沒有對應的步驟，種類是推測的")
    assert a[0] == b[0] and a[1] == "Marker #1（資料夾 03 Lift Off）" and b[1] == "Contact #2（資料夾 07 Lithography、08 Lift Off）"
    c = f("試算表有、資料夾裡找不到對應資料夾的步驟：AFM、RIE（可能沒有拍照，或資料夾名稱看不出步驟）")
    assert c == ("試算表有，資料夾裡找不到", "AFM、RIE")
    assert f("別的話") == ("其他", "別的話") and f(None)[0] == "其他"


def test_the_messages_it_groups_are_the_ones_records_writes():
    """records.py 改了那兩句話，這裡就分不出來了：兩邊要一起改。"""
    s = _src("magic/fab/records.py")
    assert "在試算表沒有對應的步驟，種類是推測的" in s and "試算表有、資料夾裡找不到對應資料夾的步驟：" in s


def test_inputs_use_the_same_font_as_everything_else():
    s = _src("magic/gui/app.py")
    s = s[s.index("def prepare(root):"):s.index("def run_gui(")]
    assert "T.FONT_FAMILY" in s and "MONO_FAMILY" not in s, "輸入框、下拉選單用介面的字（等寬字的中文會換成另一種字型）"


def test_confirming_many_writes_each_sample_once(monkeypatch):
    from types import SimpleNamespace as N

    from magic.gui import samples_page as SP
    recs = {k: {"label": k, "review": [{"id": f"{k}{i}", "msg": "x"} for i in range(3)], "steps": []} for k in "ab"}
    saved = []
    monkeypatch.setattr(SP.R, "save", lambda rec, path: saved.append((rec["label"], path)))
    ss = {k: {"key": k, "label": k, "path": f"/{k}.json"} for k in "ab"}
    page = N(lib=N(preview=lambda s: recs[s["key"]]), sample=None, _update_review_btn=lambda: None)
    n = SP.SamplePage.resolve_many(page, [(ss["a"], "a0"), (ss["a"], "a2"), (ss["b"], "b1")])
    assert n == 3 and saved == [("a", "/a.json"), ("b", "/b.json")]
    assert [bool(r.get("resolved")) for r in recs["a"]["review"]] == [True, False, True]


@pytest.mark.parametrize("p", ["magic/gui/form.py", "magic/gui/look_cards.py", "magic/gui/photo_grid.py"])
def test_new_parts_stay_small_and_local(p):
    s = _src(p)
    for bad in ("urllib", "socket", "subprocess", " open(", "os.walk"):
        assert bad not in s, (p, bad)
