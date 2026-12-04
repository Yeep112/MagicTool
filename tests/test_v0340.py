"""v0.34.0：總表的排序 / 分組、數值總表 CSV、網頁簡報合併、3D 一組視角、AFM 的數值。只用合成資料。"""
import csv
import io
import json
import os
import re
import types

import numpy as np
import pytest
from PIL import Image

from magic.core import overview as OV


def _png(v, w=160, h=90):
    b = io.BytesIO()
    Image.fromarray(np.full((h, w, 3), v, np.uint8)).save(b, "PNG")
    return b.getvalue()


def test_numbers_from_cards_and_summary():
    assert OV.split_number("3.21 K") == (3.21, "K")
    assert OV.split_number("−0.5 cm⁻¹") == (-0.5, "cm⁻¹")
    assert OV.split_number("1,234.5 Ω") == (1234.5, "Ω")
    assert OV.split_number("單層") == (None, "單層")
    v = OV.card_values([("Tc 50%（降溫）", "3.21 K", ""), ("I(2D)/I(G)", "0.62", ""), ("層數參考", "單層", "")])
    assert v == {"Tc 50%（降溫） (K)": 3.21, "I(2D)/I(G)": 0.62, "層數參考": "單層"}
    assert OV.first_number(v) == 3.21 and OV.first_number({"a": "x"}) is None
    f = OV.flat_values({"s1": {"G_pos": 1582.1, "ok": True, "name": "x"}, "n": 3})
    assert f == {"s1｜G_pos": 1582.1, "n": 3.0}
    assert OV.guess_meta("901_261014_Z_Height_Forward_001.tiff") == {"sample": "901", "date": "261014"}
    assert OV.guess_meta("synthetic_sampleB_cool.dat")["sample"] == "sampleB"
    assert OV.guess_meta("20261204_flakeA.txt")["date"] == "20261204"


def test_arrange_sort_and_group():
    es = [{"name": "b", "value": 3.0, "group": "901"}, {"name": "a", "value": None, "group": "902"},
          {"name": "c", "value": 1.0, "group": "901"}, {"name": "d", "value": 2.0, "group": "902"}]
    assert [e["name"] for _, x in OV.arrange(es) for e in x] == ["b", "a", "c", "d"]
    assert [e["name"] for _, x in OV.arrange(es, "up") for e in x] == ["c", "d", "b", "a"]    # 沒有數值的最後
    assert [e["name"] for _, x in OV.arrange(es, "down") for e in x] == ["b", "d", "c", "a"]
    assert [e["name"] for _, x in OV.arrange(es, "name") for e in x] == ["a", "b", "c", "d"]
    g = OV.arrange(es, "up", "sample")
    assert [(k, [e["name"] for e in x]) for k, x in g] == [("901", ["c", "b"]), ("902", ["d", "a"])]


def test_values_csv_and_grouped_overview(tmp_path):
    from magic.core import plotstyle
    plotstyle.apply()
    es = [{"name": f"f{k}", "info": "", "src": _png(40 * k), "group": "901" if k < 2 else "902",
           "values": {"厚度 (nm)": 10.0 + k, "方法": "平台"} | ({"層數 hBN": 31.0} if k == 2 else {}),
           "value": 10.0 + k} for k in range(3)]
    p = OV.values_csv(es, str(tmp_path / "v.csv"))
    with open(p, encoding="utf-8-sig") as f:
        rows = list(csv.reader(f))
    assert rows[0] == ["檔案", "分組", "厚度 (nm)", "方法", "層數 hBN"]
    assert rows[1] == ["f0", "901", "10", "平台", ""] and rows[3][4] == "31"
    # 分組：網頁簡報一組一頁起、標題寫組名；大圖每組一列起（比不分組高）
    d = OV.html_deck(es, str(tmp_path / "g.html"), "整批", sort="down", group="sample")
    h = open(d, encoding="utf-8").read()
    assert h.count("<section") == 2 + 3 and "整批　901" in h and "整批　902" in h
    i1, i0 = h.index('aria-label="f1"'), h.index('aria-label="f0"')
    assert i1 < i0, "同一組裡照數值大 → 小"
    s1 = OV.contact_sheet(es, str(tmp_path / "a.png"))
    s2 = OV.contact_sheet(es, str(tmp_path / "b.png"), group="sample")
    with Image.open(s1) as a, Image.open(s2) as b:
        assert b.size[1] > a.size[1]


def test_merge_decks(tmp_path):
    from magic.fab.html_deck import HtmlDeck, merge_decks
    img = tmp_path / "x.png"
    img.write_bytes(_png(30))
    deck = HtmlDeck(title="樣品 901")
    s = deck.slide("封面")
    s.text(1, 1, 5, 1, "901 製程報告")
    s.image(str(img), 1, 2, 4, 3)
    base = deck.save(str(tmp_path / "base.html"), theme="swiss")
    add = OV.html_deck([{"name": "a", "info": "1 nm", "src": _png(100)}, {"name": "b", "info": "", "src": _png(200)}],
                       str(tmp_path / "add.html"), "整批")
    before = open(base, encoding="utf-8").read()
    out, n = merge_decks(base, add, str(tmp_path / "m.html"), tag="t1")
    assert n == 3 and open(base, encoding="utf-8").read() == before            # 原本那份沒有改
    h = open(out, encoding="utf-8").read()
    main = re.search(r'<main\b[^>]*id="deckStage"[^>]*>(.*?)</main>', h, re.S).group(1)
    assert main.count("<section") == 4 and "901 製程報告" in main and "整批" in main
    assert main.index("901 製程報告") < main.index("整批")
    med = json.loads(re.search(r'<script id="media" type="application/json">(.*?)</script>', h, re.S).group(1))
    assert set(re.findall(r'data-src="([^"]+)"', main)) <= set(med) and len(med) == 3
    assert 'id="count">1 / 4<' in h and re.search(r'const DECK_ID = "[^"]*-plus-t1"', h)
    # 再加一次（合併過的也可以再合併）：圖片的名字不會撞
    out2, n2 = merge_decks(out, add, str(tmp_path / "m2.html"), tag="t1")
    h2 = open(out2, encoding="utf-8").read()
    med2 = json.loads(re.search(r'<script id="media" type="application/json">(.*?)</script>', h2, re.S).group(1))
    assert len(med2) == 5 and h2.count("<section") == 7
    with pytest.raises(ValueError):
        (tmp_path / "bad.html").write_text("<html>不是簡報</html>", encoding="utf-8")
        merge_decks(str(tmp_path / "bad.html"), add, str(tmp_path / "m3.html"))


def _fake_w3(tmp_path):
    from magic.afm import render3d as R
    n = 64
    yy, xx = np.mgrid[:n, :n]
    z = 20.0 * ((xx > 20) & (xx < 44) & (yy > 18) & (yy < 46)) + np.random.default_rng(1).normal(0, 0.2, (n, n))
    app = types.SimpleNamespace(settings={"dpi": 200}, status=lambda *a, **k: None, submit=lambda fn: fn(),
                                post=lambda m: m[1]())
    page = types.SimpleNamespace(img=types.SimpleNamespace(path=str(tmp_path / "931_Z.tiff")), st={}, app=app,
                                 _out_dir=lambda: str(tmp_path))
    params = dict(az=-55.0, el=32.0, zscale="auto", zoom=1.0, pan=(0.0, 0.0), light=True, cmap="afmhot", axes=True,
                  bg=(255, 255, 255), plane=None, marks=[], font_px=12, line=None, box=None, excl=[], plines=[])
    return types.SimpleNamespace(page=page, scene=R.Scene(z, 8.0, 8.0, "nm"), res={"img": 1},
                                 zs_var=types.SimpleNamespace(get=lambda: "自動"), _params=lambda: dict(params),
                                 _size=lambda: (600, 400), winfo_exists=lambda: True)


def test_view3d_set_of_views(tmp_path):
    pytest.importorskip("tkinter")
    from magic.gui.afm_3d_save import SET3, View3DProvider, grid_boxes
    from magic.gui.save_fig import SAMPLE_SIZES, _px
    bx = grid_boxes(1800, 1000)
    assert sum(w * h for _, _, w, h in bx) == 1800 * 1000 and bx[0][2] > bx[1][2]
    pv = View3DProvider(_fake_w3(tmp_path))
    o = {"view": "now", "zs": "now", "bg": "now", "over": "all", "count": "grid"}
    buf = io.BytesIO()
    dpi, sd, exact = pv.render(o, buf, lambda w, h: 40.0)
    buf.seek(0)
    with Image.open(buf) as im:
        assert im.size == _px(*SAMPLE_SIZES[pv.sizes[0]], 40.0)
    # 比較圖：一個檔、整張的大小
    g = pv.save(o, str(tmp_path / "g.png"))
    with Image.open(g) as im:
        assert im.size == exact
    # 一組三張分開存：三個檔、每張都是整張的大小、檔名加視角
    first = pv.save(dict(o, count="set3"), str(tmp_path / "s.png"))
    paths = pv.jobs[-1]["paths"]
    assert first == paths[0] and [os.path.basename(p) for p in paths] == [f"s_{n.replace(' ', '')}.png" for n in SET3]
    sizes = []
    arrs = []
    for p in paths:
        with Image.open(p) as im:
            sizes.append(im.size)
            arrs.append(np.asarray(im.convert("L"), float))
    assert set(sizes) == {exact}
    assert np.abs(arrs[0] - arrs[1]).mean() > 1, "斜看和正上方要不一樣"
    again = pv.save(dict(o, count="set3"), str(tmp_path / "s.png"))      # 再存一次：不蓋掉（加 _2）
    assert os.path.basename(again) == "s_斜看_2.png"


def test_afm_batch_values_and_meta():
    pytest.importorskip("tkinter")
    from magic.gui.save_fig import AfmProvider
    pv = object.__new__(AfmProvider)
    pv.page = types.SimpleNamespace(_result_info=lambda: (20.04, 0.12, "平台框選"), img=types.SimpleNamespace(unit="nm"))
    v = pv.batch_values()
    assert v == {"厚度 (nm)": 20.04, "± (nm)": 0.12, "層數 hBN": 60.0, "方法": "平台框選"}
    pv.page._result_info = lambda: (None, None, "")
    assert pv.batch_values() == {"方法": ""}
    m = pv.batch_meta("/x/901_261014_Z_Height_Forward_001.tiff")
    assert m == {"sample": "901", "date": "261014"} or m["sample"] == "901"
