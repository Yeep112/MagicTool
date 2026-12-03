"""v0.20.0：實際樣品（hBN / graphene / hBN、光阻還在）的蝕刻率：每個算法各自一個區塊。全部是程式產生的數字。"""
import json

import pytest

from magic.etching import methods as MT
from magic.etching import store
from magic.etching.model import EtchInput, EtchInputError, compute

# 真值：d_h = 27.7、d_S = 13.6、t = 45 s；光阻原本 hBN 旁 351.5、marker 上 349.5，被吃掉 49.5
BASE = dict(sample_kind="stack", material="hBN", steps="45", instrument="RIE", gases=[("CHF3", "40"), ("O2", "4")],
            bot_before="59.1", top_before="33.8", marker_before="50", bot_out="45.0", tot_out="78.8", marker_out="63.6",
            ph_before="351.5", pm_before="349.5", ph_after="329.7", pm_after="300.0")


def run(**kw):
    return compute(EtchInput(**{**BASE, **kw}))


def test_all_methods_agree_on_consistent_data():
    r = run(r_sio2_ref="0.30, 0.31, 0.2967", r_resist_ref="1.1")
    st = r.stack
    got = {b.key: b for b in st.blocks}
    for k in ("R1b", "R1t", "R2", "R3b", "R3t", "R2n"):
        assert got[k].ok and abs(got[k].d - 27.7) < 0.1, (k, got[k].d)
    assert not got["R4"].ok and "H_res" in got["R4"].missing[0]
    assert st.primary.key == "R1b" and abs(r.r_mat - 27.7 / 45) < 1e-9
    assert abs(r.sr_mat - 2.0 / 45) < 1e-9                         # 4 個單點量測各 ±1 nm → ±2 nm
    assert abs(r.d_sio2 - 13.6) < 1e-9 and abs(r.selectivity - 27.7 / 13.6) < 1e-6
    assert abs(r.r_resist - 49.5 / 45) < 1e-9                      # R2 順便得到 r_PMMA
    assert all(b.agree for b in st.blocks if b.ok and not b.primary)
    assert not r.warnings and not r.through
    text = st.text()
    for s in ("【總表】", "用到的量", "假設", "公式", "計算", "順便得到", "d_h = (59.10 − 50.00) − (45.00 − 63.60)"):
        assert s in text
    assert "用到的量" not in st.text(expanded=False)               # 收起來：只有結果


def test_timing_and_punch_through():
    r = run()
    t = "\n".join(r.stack.timing)
    assert "到 graphene" in t and "再 10 s" in t                   # (33.8 − 27.7) / 0.6156
    assert "再 51 s" in t and "再 106 s" in t
    assert "再 273 s 就吃完" in t                                   # 光阻 300 / 1.1
    # bottom 單層區吃穿：H_bot 那一組只剩下限，自動改用 total
    r = run(steps="120", bot_out="12", tot_out="45.8")
    st = r.stack
    assert st.block("R1b").lower_bound and st.primary.key == "R1t"
    assert any("已經吃穿" in s for s in st.timing) and not r.through
    # 整疊吃穿
    r = run(steps="200", bot_out="", tot_out="5", ph_after="", pm_after="", ph_before="", pm_before="")
    assert r.through and r.stack.primary.lower_bound


def test_marker_height_change_option():
    r0 = run()
    r = run(marker_mode="delta", marker_delta="2")                 # marker 變高 2 nm
    assert abs(r.stack.block("R1b").d - (r0.stack.block("R1b").d - 2)) < 1e-9
    assert abs(r.stack.block("R2").d - (r0.stack.block("R2").d - 2)) < 1e-9
    assert abs(r.d_sio2 - (r0.d_sio2 - 2)) < 1e-9
    assert "Δ_m" in r.stack.block("R1b").formula
    # R3 不受 marker 影響，而且會反推 Δ_m
    r = run(marker_out="68.6", r_sio2_ref="0.30, 0.31, 0.2967")    # marker 其實變高 5 nm，但沒告訴軟體
    assert abs(r.stack.block("R3b").d - 27.7) < 0.1
    assert any("marker 可能變了" in s for s in r.stack.block("R3b").extras)
    assert r.stack.block("R3b").agree is False and r.warnings


def test_resist_ruler_variants_and_missing():
    r = run(ph_before="", pm_before="", bot_before="", top_before="", marker_before="", marker_out="", bot_out="",
            tot_out="")
    st = r.stack
    assert st.primary.key == "R2" and abs(st.primary.d - 29.7) < 1e-9          # 沒扣原本的厚度差 2 nm
    assert any("厚度差" in w for w in st.primary.warnings)
    with pytest.raises(EtchInputError, match="還不能算"):
        compute(EtchInput(sample_kind="stack", steps="30"))
    r = run(primary_method="R2")
    assert r.stack.primary.key == "R2" and abs(r.d_mat - 27.7) < 1e-9


def test_residual_step_gives_selectivity():
    r = run(steps="120", bot_out="", tot_out="", res_step="29.0")              # T_bot / H_res = 2.04
    b = r.stack.block("R4")
    assert b.ok and abs(b.r - (13.6 / 120) * 59.1 / 29.0) < 1e-9


def test_record_roundtrip_and_test_piece_block(tmp_path):
    inp = EtchInput(**{**BASE, "name": "pytest"})
    res = compute(inp)
    rec = store.make_record(inp, res, version="t")
    assert rec["Material method"] == "stack:R1b" and rec["SiO2 method"] == "marker"
    assert abs(rec["R_hBN(nm/sec)"] - 27.7 / 45) < 1e-9 and abs(rec["H_hBN_before (nm)"] - 92.9) < 1e-9
    assert json.loads(rec["Raw inputs"])["bot_before"] == "59.1"
    inp2, res2 = store.record_result(rec)
    assert inp2.sample_kind == "stack" and abs(res2.r_mat - res.r_mat) < 1e-12
    # 測試片：原本的算法也包成一個區塊
    r = compute(EtchInput(steps="94", mat_method="inside", sio2_method="none", mat_step="57.7", mat_before="97.2"))
    assert r.stack.primary.key == "T1" and "57.70" in r.stack.text() and "再 64 s" in r.stack.timing[0]
    assert store.record_result({"Raw inputs": ""})[0] is None                    # 舊紀錄：說明原因，不會當掉


def test_reference_rates_same_recipe_only():
    import pandas as pd
    rows = [dict(Method="RIE", **{"Gas 1": "CHF3", "Flow 1 (sccm)": 40, "Gas 2": "O2", "Flow 2 (sccm)": 4,
                                 "RF power (W)": 58, "R_SiO2(nm/sec)": v, "R_resist (nm/sec)": 1.1, "Record ID": i})
            for i, v in enumerate((0.30, 0.31))]
    rows.append(dict(rows[0], **{"Flow 2 (sccm)": 8, "R_SiO2(nm/sec)": 0.9, "Record ID": 9}))      # 別的配方
    inp = EtchInput(instrument="RIE", gases=[("CHF3", "40"), ("O2", "4")], rf_power="58")
    ref = MT.reference_rates(pd.DataFrame(rows), inp)
    assert ref["sio2"] == [0.30, 0.31] and ref["resist"] == [1.1, 1.1]
    assert MT.reference_rates(pd.DataFrame(rows), inp, exclude_id=0)["sio2"] == [0.31]


def test_trend_lists_calculation():
    from magic.etching.trend import calc_lines
    import pandas as pd
    inp = EtchInput(**BASE)
    rec = store.make_record(inp, compute(inp), version="t")
    rec["#"] = 1
    lines = calc_lines(pd.DataFrame([rec, {"#": 2, "Raw inputs": ""}]))
    text = "\n".join(lines)
    assert "主要算法：R1 marker 當基準（bottom）" in text and "27.70 / 45" in text and "舊紀錄" in text


def test_perf_compare_says_why(tmp_path):
    """流暢度「和上一次比」：明顯變慢的那一項下面接著印出當時最慢那一格在做什麼；沒變慢的不印。"""
    from magic.core import perfhist
    a = perfhist.append({"switch_med": 30, "switch_max": 50, "bg_gap": 200, "draw_max": 80, "anim_max": 74},
                        "0.18.0", tmp_path)
    b = perfhist.append({"switch_med": 30, "switch_max": 50, "bg_gap": 200, "draw_max": 80, "anim_max": 921},
                        "0.20.0", tmp_path)
    why = {"anim_max": "最慢的是第 3 / 150 格（921 ms）。含呼叫：x.py:1:f 900", "switch_max": "不該印"}
    lines, slower = perfhist.compare(a, b, why)
    assert slower == ["蝕刻動畫最長一格"]
    i = next(k for k, l in enumerate(lines) if "蝕刻動畫" in l)
    assert "明顯變慢" in lines[i] and lines[i + 1].strip().startswith("└ 最慢的是第 3")
    assert not any("不該印" in l for l in lines)
    lines2, _ = perfhist.compare(a, b)                               # 沒有給原因：照舊
    assert not any("└" in l for l in lines2)


def test_etching_buttons_never_icon_only():
    """Etching 頁的按鈕列窄的時候只換行、不縮成圖示（縮成圖示會和自動換行的文字互相牽動，Mac 小螢幕會卡住）。"""
    import re
    from pathlib import Path
    gui = Path(__file__).resolve().parent.parent / "magic" / "gui"
    assert re.search(r'NO_COMPACT = \{[^}]*"Etching"', (gui / "page.py").read_text(encoding="utf-8"))
    src = (gui / "records_panel.py").read_text(encoding="utf-8")
    assert not re.search(r"\bcompact\s*=", src), "蝕刻紀錄面板不能再用 compact="


def test_raman_background_hide_fit_panel(tmp_path):
    """背景扣除：「顯示原始」取消 → 只有一張扣背景後的圖；打開 → 兩張（上面有原始和背景擬合）。匯出的表格都一樣。"""
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure

    from magic import runner
    from magic import testdata as TD
    path = TD.raman(str(tmp_path / "synthetic_multilayer.txt"), "multilayer", seed=6, sep="\t")
    out = {}
    for show in (True, False):
        fig = Figure(figsize=(10, 6))
        FigureCanvasAgg(fig)
        _, res = runner.run("Raman", "背景扣除", [path], fig=fig, show_raw=show)
        out[show] = (fig, res)
    fig_on, res_on = out[True]
    fig_off, res_off = out[False]
    assert len(fig_on.axes) == 2 and len(fig_on.axes[0].lines) >= 2          # 原始 + 背景
    assert len(fig_off.axes) == 1, [a.get_ylabel() for a in fig_off.axes]
    assert "扣背景後" in fig_off.axes[0].get_ylabel()
    assert "Raman shift" in fig_off.axes[0].get_xlabel()
    assert set(res_on.tables) == set(res_off.tables)
    k = next(iter(res_on.tables))
    assert res_on.tables[k].equals(res_off.tables[k])
    assert "收起來了" in res_off.text and "收起來了" not in res_on.text


def test_derive_scripts_and_method_fields():
    """每個算法的推導動畫腳本：步驟格式對、亮的箭頭都是示意圖上有的量；選了算法要顯示的欄位都存在。"""
    from magic.etching import methods as M
    arrows = {f[3] for f in M.FIELDS.values()}
    assert set(M.DERIVE) == set(M.AUTO_ORDER) == set(M.METHOD_FIELDS)
    for key, steps in M.DERIVE.items():
        assert len(steps) >= 3, key
        assert steps[-1]["view"] == "compare" and "d_h" in steps[-1]["formula"] or "r_hBN" in steps[-1]["formula"], key
        for s in steps:
            assert s["view"] in ("before", "etch", "after", "compare") and s["caption"] and s["formula"], (key, s)
            assert set(s["hi"]) <= arrows, (key, s["hi"])
    for key, fields in M.METHOD_FIELDS.items():
        assert set(fields) <= set(M.FIELDS) | {"r_sio2_ref", "r_resist_ref"}, key
        assert set(M.METHOD_OPTIONAL.get(key, [])) <= set(fields), key
    assert "T_tot" in M.DERIVE["R3t"][0]["caption"] and ("before", "T_top") in M.DERIVE["R3t"][0]["hi"]
    from magic.etching.model import MAT_METHODS, SIO2_METHODS
    assert set(M.DERIVE_TEST_SIO2) == set(SIO2_METHODS) and set(M.DERIVE_TEST_MAT) == set(MAT_METHODS)
    for steps in list(M.DERIVE_TEST_SIO2.values()) + list(M.DERIVE_TEST_MAT.values()):
        for s in steps:
            assert 0 <= s["stage"] <= 6 and s["caption"] and s["formula"]
