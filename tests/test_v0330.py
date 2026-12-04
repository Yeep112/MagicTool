"""v0.33.0：整批的總表（縮圖大圖、網頁簡報）、量測頁的整批、3D 畫面的存圖。只用合成資料。"""
import io
import os
import types

import numpy as np
import pytest
from PIL import Image

from magic.core import overview as OV


def _png(w, h, val):
    a = np.zeros((h, w, 3), np.uint8)
    a[..., 0] = val
    a[h // 4:h // 2, w // 4:w // 2] = 255
    b = io.BytesIO()
    Image.fromarray(a).save(b, "PNG")
    return b.getvalue()


def test_thumb_and_grid():
    big = _png(3000, 1300, 40)
    t = OV.thumb_png(big)
    assert max(OV.png_size(t)) == OV.MAX_THUMB
    small = _png(300, 200, 40)
    assert OV.png_size(OV.thumb_png(small)) == (300, 200)              # 小的不放大
    rgba = Image.new("RGBA", (50, 40), (255, 0, 0, 0))
    b = io.BytesIO()
    rgba.save(b, "PNG")
    with Image.open(io.BytesIO(OV.thumb_png(b.getvalue()))) as im:
        assert im.mode == "RGB" and im.getpixel((5, 5)) == (255, 255, 255)   # 透明 → 白底
    assert OV.best_grid(12, 2.27, 12.33, 5.65, 0.55) == (4, 3)
    assert OV.best_grid(1, 1.0, 12.0, 5.0, 0.5) == (1, 1)
    c, r = OV.best_grid(7, 1.0, 12.33, 5.65, 0.55)
    assert c * r >= 7 and (c - 1) * r < 7


def test_contact_sheet_and_html_deck(tmp_path):
    from magic.core import plotstyle
    plotstyle.apply()
    files = []
    for k in range(3):
        p = tmp_path / f"f{k}.png"
        p.write_bytes(_png(800, 350, 60 * k))
        files.append(str(p))
    ents = [{"name": f"90{k}_Z_Height", "info": f"{20 + k:.2f} nm", "src": files[k]} for k in range(3)]
    ents.append({"name": "現在這個", "info": "", "src": _png(800, 350, 200)})          # bytes 也可以
    sh = OV.contact_sheet(ents, str(tmp_path / "總表.png"), "AFM 整批：測試", "4 個檔案")
    with Image.open(sh) as im:
        w, h = im.size
        assert w > 600 and h > 300
    deck = OV.html_deck(ents, str(tmp_path / "總表.html"), "AFM 整批：測試", "4 個檔案")
    html = open(deck, encoding="utf-8").read()
    assert html.count("<section") == 1 + 4                                 # 總表 1 頁 + 一個檔案一頁
    for e in ents:
        assert e["name"] in html
    assert "21.00 nm" in html and "data:image/png;base64," in html
    # 檔案多：總表分好幾頁（每頁 12 個）
    many = [{"name": f"n{k}", "info": "", "src": _png(200, 100, k)} for k in range(14)]
    d2 = OV.html_deck(many, str(tmp_path / "多.html"), "多", per_page=12)
    h2 = open(d2, encoding="utf-8").read()
    assert h2.count("<section") == 2 + 14 and "多（1 / 2）" in h2 and "多（2 / 2）" in h2


def _fake_w3(tmp_path, posted):
    from magic.afm import render3d as R
    n = 64
    yy, xx = np.mgrid[:n, :n]
    z = 20.0 * ((xx > 20) & (xx < 44) & (yy > 18) & (yy < 46)) + np.random.default_rng(1).normal(0, 0.2, (n, n))
    sc = R.Scene(z, 8.0, 8.0, "nm")
    app = types.SimpleNamespace(settings={"dpi": 200}, status=lambda *a, **k: None,
                                submit=lambda fn: fn(), post=lambda m: posted.append(m) or m[1]())
    page = types.SimpleNamespace(img=types.SimpleNamespace(path=str(tmp_path / "931_Z.tiff")), st={}, app=app,
                                 _out_dir=lambda: str(tmp_path))
    params = dict(az=-55.0, el=32.0, zscale="auto", zoom=1.4, pan=(30.0, -10.0), light=True, cmap="afmhot", axes=True,
                  bg=(255, 255, 255), plane=10.0, marks=[(30, 30, "A")], font_px=12, line=((32, 5), (32, 60)),
                  box=None, excl=[((2, 2), (10, 10))], plines=[])
    return types.SimpleNamespace(page=page, scene=sc, res={"img": 1}, zs_var=types.SimpleNamespace(get=lambda: "自動"),
                                 _params=lambda: dict(params), _size=lambda: (600, 400), winfo_exists=lambda: True)


def test_view3d_provider_preview_and_save(tmp_path):
    pytest.importorskip("tkinter")
    from magic.gui.afm_3d_save import View3DProvider, font_for, title_height
    from magic.gui.save_fig import SAMPLE_SIZES, _px
    posted = []
    w3 = _fake_w3(tmp_path, posted)
    pv = View3DProvider(w3)
    assert [g[1] for g in pv.groups] == ["view", "zs", "bg", "over", "count"] and pv.default_name({}) == "931_Z_3D"
    o = {"view": "now", "zs": "now", "bg": "now", "over": "all"}
    p = pv.params(o, 1200, 800)
    assert p["pan"] == (60.0, -20.0) and p["zoom"] == 1.4 and p["font_px"] == font_for(800)   # 平移跟著放大
    p2 = pv.params({"view": "正上方", "zs": "1", "bg": "black", "over": "none"}, 600, 400)
    assert (p2["az"], p2["el"]) == (0.0, 90.0) and p2["zoom"] == 1.0 and p2["pan"] == (0.0, 0.0)
    assert p2["zscale"] == 1.0 and p2["bg"] == (16, 17, 20) and not p2["axes"]
    assert p2["line"] is None and p2["plane"] is None and p2["excl"] == []
    # 預覽：大小 = 英寸 × 預覽 dpi；寫的存出來大小 = 英寸 × 存檔 dpi
    buf = io.BytesIO()
    dpi, save_dpi, exact = pv.render(o, buf, lambda w, h: 40.0)
    buf.seek(0)
    size = SAMPLE_SIZES[pv.sizes[0]]
    with Image.open(buf) as im:
        assert im.size == _px(*size, 40.0)
        prev = np.asarray(im.convert("RGB"), float)
    assert exact == _px(*size, save_dpi) and save_dpi == 200
    # 黑底、只有表面：預覽不一樣
    buf2 = io.BytesIO()
    pv.render({"view": "正上方", "zs": "now", "bg": "black", "over": "none"}, buf2, lambda w, h: 40.0)
    buf2.seek(0)
    with Image.open(buf2) as im:
        dark = np.asarray(im.convert("RGB"), float)
    assert dark.mean() < prev.mean() - 30
    # 存：背景畫（這裡同步）、大小和寫的一樣；標題、期刊尺寸、PDF / JPG
    pv.set_size("期刊單欄 89 mm")
    pv.set_title(True, "3D 測試")
    out = pv.save(o, str(tmp_path / "a.png"))
    assert out and pv.jobs[-1]["done"] and pv.jobs[-1]["error"] is None
    with Image.open(out) as im:
        assert im.size == _px(*SAMPLE_SIZES["期刊單欄 89 mm"], 600)
        top = np.asarray(im.convert("L"))[: title_height(im.size[1])]
        assert top.min() < 128                                            # 標題有字
    assert open(pv.save(o, str(tmp_path / "a.pdf")), "rb").read(4) == b"%PDF"
    with Image.open(pv.save(o, str(tmp_path / "a.jpg"))) as im:
        assert im.format == "JPEG"


def test_meas_provider_batch_logic():
    pytest.importorskip("tkinter")
    from magic.gui.save_fig import MeasProvider
    pv = object.__new__(MeasProvider)
    it = lambda p: types.SimpleNamespace(path=p)                            # noqa: E731
    pg = types.SimpleNamespace(busy=None, _plot_job=None, last=None, inst=types.SimpleNamespace(source="files"))
    pv.page = pg
    pv._target = "/d/b.dat"
    assert pv.batch and pv.batch_failed() == "畫不出來" and not pv.batch_ready()
    pg.last = {"items": [it("/d/a.dat")], "result": types.SimpleNamespace(text="\n  Tc = 3.2 K（中點）\n其他")}
    assert not pv.batch_ready() and pv.batch_failed() == ""                # 還是上一個檔案的圖
    pg._plot_job = "after#1"
    pg.last = {"items": [it("/d/b.dat")], "result": pg.last["result"]}
    assert not pv.batch_ready()                                            # 還有排隊的重畫
    pg._plot_job = None
    assert pv.batch_ready() and pv.batch_info() == "Tc = 3.2 K（中點）"
    pv.default_name = lambda o: "PPMS R-T"
    assert pv.batch_default({}, "/d/b.dat") == "b_PPMS R-T"
    pv.default_name = lambda o: "b 的 R-T"
    assert pv.batch_default({}, "/d/b.dat") == "b 的 R-T"
    pg.inst.source = "records"
    assert not pv.batch                                                    # Etching（紀錄表）不能整批
