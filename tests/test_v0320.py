"""v0.32.0：整批存圖的檔名、3D 剖面圖的畫法和存圖（大小、格式）。只用合成資料。"""
import os
import types

import numpy as np
import pytest


def _data(n_lines=3, spans=True, pts=True):
    d = np.linspace(0, 3.0, 121)
    base = np.where(d > 1.5, 20.0, 0.0)
    hs = [base + np.random.default_rng(k).normal(0, 0.3, d.size) for k in range(n_lines)]
    h = np.mean(hs, axis=0)
    pm = None
    if spans or pts:
        pm = {"pts": [(0.4, float(np.interp(0.4, d, h))), (2.2, float(np.interp(2.2, d, h)))] if pts else [],
              "spans": [], "dh": None, "step": None}
        if spans:
            from magic.afm import render3d as R
            pm["spans"] = [R.span_stats(d, h, 0.1, 1.2), R.span_stats(d, h, 1.8, 2.9)]
            pm["step"] = pm["spans"][1]["mean"] - pm["spans"][0]["mean"]
    return {"d": d, "h": h, "hs": hs, "main": n_lines // 2, "how": "mean", "pm": pm, "unit": "nm", "name": "合成.tiff"}


def test_draw_profile_contents():
    pytest.importorskip("tkinter")
    from matplotlib.figure import Figure
    from magic.gui.afm_profile import draw_profile
    data = _data()
    fig = Figure()
    ax = fig.add_subplot(111)
    draw_profile(ax, data, "full", "all")
    assert len(ax.lines) >= 3 + 1 + 2                     # 3 條淡的 + 平均 + P1、P2
    import re
    nums = [float(m) for t in ax.texts for m in re.findall(r"\d+\.\d+", t.get_text())]
    assert any(abs(v - 20.0) < 0.5 for v in nums), nums   # 台階的字
    assert len(ax.patches) >= 2                           # 兩段
    fig2 = Figure()
    ax2 = fig2.add_subplot(111)
    draw_profile(ax2, data, "plain", "main")
    assert len(ax2.lines) == 1 and not ax2.texts and not ax2.patches
    lo, hi = ax2.get_ylim()
    assert lo < 0 < 20 < hi and ax2.get_xlim() == (0.0, 3.0)


def test_profile_provider_render_and_save(tmp_path):
    pytest.importorskip("tkinter")
    import io

    from PIL import Image
    from magic.gui.afm_profile import ProfileProvider
    from magic.gui.save_fig import SAMPLE_MM, SAMPLE_SIZES, _px
    data = _data()
    st = {}
    app = types.SimpleNamespace(settings={"dpi": 200}, status=lambda *a, **k: None)
    page = types.SimpleNamespace(img=types.SimpleNamespace(path=str(tmp_path / "901_Z.tiff")), st=st, app=app,
                                 _out_dir=lambda: str(tmp_path))
    w3 = types.SimpleNamespace(page=page, prof=(data["d"], data["h"]), profile_data=lambda: data, winfo_exists=lambda: True)
    pv = ProfileProvider(w3)
    assert [g[1] for g in pv.groups] == ["what", "lines"]
    assert pv.default_name({}) == "901_Z_3D剖面" and pv.ready()
    o = {"what": "full", "lines": "all"}
    buf = io.BytesIO()
    dpi, save_dpi, exact = pv.render(o, buf, lambda w, h: 50.0)
    buf.seek(0)
    with Image.open(buf) as im:
        assert im.size == _px(*SAMPLE_SIZES[pv.sizes[0]], 50.0)
    assert exact == _px(*SAMPLE_SIZES[pv.sizes[0]], save_dpi) and save_dpi == 200
    pv.set_size("期刊單欄 89 mm")
    assert st["prof_save_size"] == "期刊單欄 89 mm" and pv.save_dpi() == 600 and pv.mm("期刊單欄 89 mm") == SAMPLE_MM["期刊單欄 89 mm"]
    pv.set_title(True, "測試剖面")
    p = pv.save(o, str(tmp_path / "a.png"))
    with Image.open(p) as im:
        assert im.size == _px(*SAMPLE_SIZES["期刊單欄 89 mm"], 600)
    assert open(pv.save(o, str(tmp_path / "a.pdf")), "rb").read(4) == b"%PDF"
    assert "<svg" in open(pv.save({"what": "plain"}, str(tmp_path / "a.svg")), encoding="utf-8").read()
    # 只有一條：沒有「好幾條時」
    one = _data(n_lines=1)
    w1 = types.SimpleNamespace(page=page, prof=(one["d"], one["h"]), profile_data=lambda: one, winfo_exists=lambda: True)
    assert [g[1] for g in ProfileProvider(w1).groups] == ["what"]


def test_batch_stem():
    pytest.importorskip("tkinter")
    from magic.gui.save_fig import batch_stem
    # 檔名裡有現在這個檔名：換成那個檔案的
    assert batch_stem("901_A_分析_對比", "901_A", "902_B", "902_B_分析") == "902_B_分析_對比"
    assert batch_stem("報告_901_A_影像", "901_A", "903:C", "x") == "報告_903_C_影像"
    # 自己取的檔名裡沒有：用那個檔案的預設檔名
    assert batch_stem("批次A", "901_A", "902_B", "902_B_分析_處理後") == "902_B_分析_處理後"
    assert batch_stem("批次A", "901_A", "902_B", "") == "902_B"
