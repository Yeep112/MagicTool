"""網頁簡報（HTML）：和 PPT 同一套版面，換風格只換顏色、字型、動畫；方向鍵翻頁、全螢幕、文字放不下自動縮小。"""
import copy
import re

import pytest

from magic import testdata
from magic.fab import edit as E
from magic.fab import html_deck as HD
from magic.fab import records as R
from magic.fab import report_ppt as RP
from magic.fab import sheet as SH
from magic.fab import visual as V


@pytest.fixture(scope="module")
def item(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("deck")
    p = testdata.write_samples(str(tmp / "demo"))
    lib = R.Library(str(tmp / "data"), "t", p["root"])
    lib.save_cache(SH.parse_table(SH.read_file(p["sheet"])), p["sheet"])
    lib.scan()
    s = next(x for x in lib.samples if x["label"] == "901")
    it = {"rec": copy.deepcopy(lib.preview(s)), "dir": s["dir"], "outlines": V.find_outlines(s["dir"])}
    E.set_results(it["rec"], r_ohm=1500, sc_contact=True, sc_on="TaS2", tc_k=4.2)
    it["rec"]["ppt"] = {"reporter": "Yeep", "problems": ["08 Lift-off 有殘膠"], "next": ["改 RIE 時間 18 s"]}
    return it


def test_every_theme_same_pages_as_ppt(item, tmp_path):
    _, n_ppt = RP.export([copy.deepcopy(item)], str(tmp_path / "a.pptx"), "zh")
    for key, t in HD.THEMES.items():
        path, n = RP.export([copy.deepcopy(item)], str(tmp_path / f"{key}.html"), "zh", fmt="html", theme=key)
        doc = open(path, encoding="utf-8").read()
        assert n == n_ppt and doc.count('<section class="slide') == n == doc.count("</section>"), key
        assert doc.startswith("<!DOCTYPE html>") and "{s}" not in doc and "{d}" not in doc, key
        for want in ("TaS2 901 樣品製程報告", "報告人　Yeep", "08 Lift-off 有殘膠", "ArrowRight", "requestFullscreen",
                     "prefers-reduced-motion", "1920px", "MIT License", "@keyframes", t["display"].strip('"')):
            assert want in doc, (key, want)
        assert 'class="slide cover"' in doc and doc.count('class="slide content"') == n - 1, key
        assert re.search(r'<img class="el im r[^"]*" alt="[^"]*" src="" data-src="m\d+"', doc), "圖片用 JS 換（同一張只存一次）"


def test_text_on_colour_is_readable():
    """強調色上的白字：顏色太淺時換成黑字（例如 Bold Signal 的橘色卡片、Dark Botanical 的暖色）。"""
    for key in HD.THEMES:
        pal = HD.Palette(key)
        for role in ("a1", "a2", "a3", "a4", "a5", "hdr"):
            fill = pal.c[role]
            col = pal.text("FFFFFF", "content", fill)
            assert HD.contrast(col, fill) >= 3.0, (key, role, col, fill)


def test_palette_mapping():
    pal = HD.Palette("signal")
    assert pal.text("231E57") == "#FFFFFF"                 # PPT 的深靛藍標題 → 深色風格的白色標題
    assert pal.fill("FFFFFF", "cover") == "#FF5722"        # 封面放剖面圖的卡片 → 橘色焦點卡片
    assert pal.fill("FFFFFF", "content") == pal.c["surf"]
    assert pal.fill("123456") == "#123456"                 # 不認得的顏色（樣品狀態）照原本
    soft = RP._soft(RP.CAT["etch"])
    assert pal.fill(soft) == HD.mix(pal.c["a4"], pal.c["base"], 0.78)   # 表格裡的淡色分類 → 這個風格的淡色


def test_legend_and_dark_card_text(item, tmp_path):
    """封面的材料圖例顏色要和剖面圖一樣（不換）；深色風格封面上淺色卡片裡的字要看得到。"""
    path, _ = RP.export([copy.deepcopy(item)], str(tmp_path / "b.html"), "zh", fmt="html", theme="botanical",
                        sections=["cover"])
    doc = open(path, encoding="utf-8").read()
    hbn = V.color_of("hBN", V.PPT_COLORS).upper()
    assert f"BACKGROUND:{hbn}" in doc.upper()
    m = re.search(r'<div class="el tx r"[^>]*? style="[^"]*color:(#[0-9A-Fa-f]{6})[^"]*"[^>]*>(?:<p>)?hBN', doc)
    assert m and HD.contrast(m.group(1), HD.THEMES["botanical"]["c"]["cover_card"]) >= 3, m and m.group(1)


def test_preview_and_estimate(item, tmp_path):
    choices = [("A", "swiss"), ("B", "notebook"), ("C", "botanical"), ("PPT", "ppt")]
    path = RP.preview_styles([copy.deepcopy(item)], str(tmp_path / "p.html"), choices)
    doc = open(path, encoding="utf-8").read()
    assert doc.count('class="card"') == 4 and all(f"th-{k}" in doc for _, k in choices)
    assert doc.count('<section class="slide') == 8                  # 每種風格：封面 + 第二頁
    assert "Option" not in doc and "preset" not in doc               # 投影片上不能出現流程用的字
    _, n = RP.export([copy.deepcopy(item)], str(tmp_path / "c.pptx"), "zh")
    assert abs(RP.estimate_pages([copy.deepcopy(item)]) - n) <= 1
    for mood in HD.MOOD_KEYS:
        keys = HD.trio(mood)
        assert len(set(keys)) == 3 and all(k in HD.THEMES for k in keys)
        assert len({HD.THEMES[k]["dark"] for k in keys}) == 2, mood     # 淺色深色都有


def test_big_photo_step(item, tmp_path):
    """「大照片」：那一步只放一張大的 OM 照片（投影用），頁數不變；PPT 和網頁簡報都一樣。"""
    it = copy.deepcopy(item)
    st = next(x for x in it["rec"]["steps"] if x["kind"] == "transfer")
    assert RP.big_photo_of(it, st), "測試資料的轉移步驟應該有照片"
    _, n0 = RP.export([copy.deepcopy(item)], str(tmp_path / "a.html"), "zh", fmt="html")
    it["rec"]["ppt"] = dict(it["rec"].get("ppt") or {}, big_photo=[st["id"]])
    path, n1 = RP.export([copy.deepcopy(it)], str(tmp_path / "b.html"), "zh", fmt="html")
    assert n1 == n0
    doc = open(path, encoding="utf-8").read()
    widths = [float(w) for w in re.findall(r'<img class="el im r[^"]*"[^>]*?width:([\d.]+)px', doc)]
    assert max(widths) > 1100, sorted(widths)[-3:]                     # 一般的步驟照片寬不到 900 px
    _, n2 = RP.export([copy.deepcopy(it)], str(tmp_path / "b.pptx"), "zh")
    assert n2 == n0
