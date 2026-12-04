"""v0.35.0：數值總表選欄位、趨勢圖、網頁簡報的趨勢圖頁、3D 比較圖的版面和視角。只用合成資料。"""
import csv
import datetime as dt
import io
import os
import types

import numpy as np
import pytest
from PIL import Image

from magic.core import overview as OV


def _es():
    out = []
    for k in range(7):
        out.append({"name": f"9{k % 3:02d}_{k}", "info": "", "src": None,
                    "values": {"Tc 50%（降溫） (K)": 3.0 + 0.1 * k, "Tc 10% (K)": 2.5 + 0.1 * k, "方法": "中點"},
                    "meta": {"sample": str(900 + k % 3) if k != 6 else "1000", "date": f"26101{k % 3 + 1}"}})
    return out


def test_pick_columns_and_numeric():
    es = _es()
    assert OV.pick_columns(es, "") == ["Tc 50%（降溫） (K)", "Tc 10% (K)", "方法"]
    assert OV.pick_columns(es, "tc 50%") == ["Tc 50%（降溫） (K)"]
    assert OV.pick_columns(es, "50%，方法") == ["Tc 50%（降溫） (K)", "方法"]          # 全形逗號也可以
    assert OV.pick_columns(es, "沒有這欄") == []
    assert OV.numeric_columns(es, OV.all_columns(es)) == ["Tc 50%（降溫） (K)", "Tc 10% (K)"]


def test_values_csv_columns(tmp_path):
    p = OV.values_csv(_es(), str(tmp_path / "v.csv"), cols=["Tc 10% (K)"])
    with open(p, encoding="utf-8-sig") as f:
        rows = list(csv.reader(f))
    assert rows[0] == ["檔案", "Tc 10% (K)"] and len(rows) == 8 and rows[1] == ["900_0", "2.5"]


def test_trend_points_kinds():
    es = _es()
    xs, ys, ticks, is_date = OV.trend_points(es, "Tc 50%（降溫） (K)", "sample")
    assert [lb for _, lb in ticks] == ["900", "901", "902", "1000"]                  # 數字照大小（不是字的順序）
    assert len(xs) == 7 and not is_date and xs[6] == 3
    xs, ys, ticks, is_date = OV.trend_points(es, "Tc 50%（降溫） (K)", "date")
    assert is_date and ticks is None and xs[0] == dt.date(2026, 10, 11)
    xs, ys, ticks, _ = OV.trend_points(es, "Tc 50%（降溫） (K)", "order")
    assert xs == list(range(7)) and ticks[0][1] == "900_0"
    assert OV.trend_points(es, "方法", "sample")[0] == []                                # 文字欄沒有點
    assert OV.parse_date("20261204") == dt.date(2026, 12, 4) and OV.parse_date("261332") is None
    bad = [dict(e, meta={"sample": "", "date": "x"}) for e in es]
    xs, _, ticks, is_date = OV.trend_points(bad, "Tc 10% (K)", "date")                  # 看不懂的日期：當作分類
    assert not is_date and len(ticks) == 1


def test_trend_png_and_deck_page(tmp_path):
    from magic.core import plotstyle
    plotstyle.apply()
    es = _es()
    one = OV.trend_png(es, ["Tc 10% (K)"], "sample", str(tmp_path / "t1.png"), "趨勢")
    two = OV.trend_png(es, ["Tc 50%（降溫） (K)", "Tc 10% (K)"], "date", str(tmp_path / "t2.png"))
    with Image.open(one) as a, Image.open(two) as b:
        assert b.size[1] > a.size[1]                                                     # 兩欄 = 上下兩張，比較高
    buf = io.BytesIO()
    OV.trend_png(es, ["Tc 10% (K)"], "order", buf)
    assert buf.getvalue()[:4] == b"\x89PNG"
    ents = []
    for k in range(2):
        b = io.BytesIO()
        Image.new("RGB", (100, 50), (k * 100, 50, 50)).save(b, "PNG")
        ents.append({"name": f"f{k}", "info": "", "src": b.getvalue()})
    d = OV.html_deck(ents, str(tmp_path / "d.html"), "整批", trends=[("趨勢圖：Tc 10% (K)", buf.getvalue())])
    h = open(d, encoding="utf-8").read()
    assert h.count("<section") == 1 + 1 + 2
    assert h.index("趨勢圖：Tc 10% (K)") < h.index('aria-label="f0"')                    # 總表 → 趨勢圖 → 每個檔案


def _fake_w3(tmp_path):
    from magic.afm import render3d as R
    n = 48
    yy, xx = np.mgrid[:n, :n]
    z = 20.0 * ((xx > 14) & (xx < 34) & (yy > 12) & (yy < 36)) + np.random.default_rng(1).normal(0, 0.2, (n, n))
    app = types.SimpleNamespace(settings={"dpi": 200}, status=lambda *a, **k: None, submit=lambda fn: fn(),
                                post=lambda m: m[1]())
    page = types.SimpleNamespace(img=types.SimpleNamespace(path=str(tmp_path / "981_Z.tiff")), st={}, app=app,
                                 _out_dir=lambda: str(tmp_path))
    params = dict(az=-30.0, el=40.0, zscale="auto", zoom=1.5, pan=(10.0, 0.0), light=True, cmap="afmhot", axes=True,
                  bg=(255, 255, 255), plane=None, marks=[], font_px=12, line=None, box=None, excl=[], plines=[])
    return types.SimpleNamespace(page=page, scene=R.Scene(z, 6.0, 6.0, "nm"), res={"img": 1},
                                 zs_var=types.SimpleNamespace(get=lambda: "自動"), _params=lambda: dict(params),
                                 _size=lambda: (600, 400), winfo_exists=lambda: True)


def test_view3d_layout_and_slots(tmp_path):
    pytest.importorskip("tkinter")
    from magic.gui.afm_3d_save import NOW, View3DProvider, grid_boxes, slot_file
    from magic.gui.save_fig import _px
    b4 = grid_boxes(1000, 600, "4")
    assert len(b4) == 4 and sum(w * h for _, _, w, h in b4) == 1000 * 600
    pv = View3DProvider(_fake_w3(tmp_path))
    assert pv.layout == "3" and pv.views() == ["斜看", "正上方", "側面 x"]
    pv.set_grid("4", ["斜看（另一邊）", NOW, "沒有這個", "正上方"])
    assert pv.views() == ["斜看（另一邊）", NOW, "正上方", "側面 y"]                    # 不認得的丟掉、補預設
    assert pv.page.st["v3d_grid"] == {"layout": "4", "slots": pv.views()}
    p_now = pv.params({"view": NOW}, 600, 400)
    assert (p_now["az"], p_now["el"], p_now["zoom"]) == (-30.0, 40.0, 1.5)              # 現在的視角 = 視窗的
    p_other = pv.params({"view": "斜看（另一邊）"}, 600, 400)
    assert (p_other["az"], p_other["el"], p_other["zoom"]) == (125.0, 32.0, 1.0)
    o = {"view": "now", "zs": "now", "bg": "now", "over": "all", "count": "grid"}
    buf = io.BytesIO()
    dpi, sd, exact = pv.render(o, buf, lambda w, h: 40.0)
    g = pv.save(o, str(tmp_path / "g.png"))
    with Image.open(g) as im:
        assert im.size == exact
    pv.save(dict(o, count="set3"), str(tmp_path / "s.png"))
    paths = pv.jobs[-1]["paths"]
    assert [os.path.basename(p) for p in paths] == [f"s_{slot_file(n)}.png" for n in pv.views()]
    assert os.path.basename(paths[0]) == "s_斜看另一邊.png" and os.path.basename(paths[1]) == "s_現在的視角.png"
    for p in paths:
        with Image.open(p) as im:
            assert im.size == exact
