"""v0.63：蝕刻紀錄表的蝕穿小圖示、配方速率總表「只有下限，估計約多少」、結果卡「⧉ 複製結果」（合成資料）。"""
import json

import numpy as np
import pandas as pd

from magic.etching import rates as RT
from magic.etching._common import R_MAT, R_SIO2
from magic.etching.model import EtchInput, compute, result_text
from magic.etching.store import through_state


def test_through_state():
    assert through_state({"Etched through": True}) == "through"
    assert through_state({"Etched through": "TRUE"}) == "through"
    assert through_state({"Etched through": False, "H_hBN_before (nm)": 30.0}) == "ok"
    assert through_state({"Etched through": "", "Raw inputs": json.dumps({"bot_before": "12"})}) == "ok"
    assert through_state({"Etched through": "", "Raw inputs": "{broken"}) == ""
    assert through_state({}) == ""


def _raw(mat_step):
    return json.dumps({"material": "hBN", "steps": "30", "sio2_method": "afm_step", "sio2_step": "20",
                       "mat_method": "inside", "mat_before": "30", "mat_step": mat_step, "sample_kind": "test"})


def _df():
    rows = []
    for i, (step, thr) in enumerate((("35", True), ("38", True), ("33", True))):    # 這個配方三筆都蝕穿
        rows.append({"#": i + 1, "Material": "hBN", "Method": "ICP-RIE", "Gas": "SF6", "Power": "30W",
                     "Pressure": "10 mTorr", R_MAT: 1.0, R_SIO2: 20 / 30, "Etched through": thr,
                     "Raw inputs": _raw(step), "DateTime_parsed": pd.Timestamp("2026-11-01") + pd.Timedelta(days=i)})
    for i in range(4):                                                              # 另一個配方：正常
        rows.append({"#": 10 + i, "Material": "hBN", "Method": "RIE", "Gas": "CHF3", "Power": "60W", "Pressure": "5 Pa",
                     R_MAT: 0.3 + 0.001 * i, R_SIO2: 0.05, "Etched through": False, "Raw inputs": "",
                     "DateTime_parsed": pd.Timestamp("2026-11-10") + pd.Timedelta(days=i)})
    return pd.DataFrame(rows)


def test_rates_bound_cell_with_estimate():
    t = RT.table(_df())
    icp = next(r for r in t["rows"] if r.startswith("ICP"))
    rie = next(r for r in t["rows"] if r.startswith("RIE"))
    c = t["cells"][(icp, "hBN")]
    assert c["status"] == "bound" and c["n"] == 3 and c["value"] == 1.0
    # 每一筆：多吃 (step − 30) nm ÷ r_SiO2 0.667 → t* → T / t*；三筆的中位數 = step 35 那一筆 → 30 / 22.5
    assert c["n_est"] == 3 and abs(c["est"] - 30 / 22.5) < 1e-6
    txt = RT.cell_text(c)
    assert txt.startswith("≥ 1") and "只有下限" in txt and "估約 1.33" in txt
    det = RT.cell_detail(c)
    assert "都蝕穿了" in det and "估計真正的約 1.333" in det and "縮短時間" in det
    assert t["cells"][(rie, "hBN")]["status"] in ("ok", "few", "warn")
    f = RT.to_frame(t)
    assert "只有下限" in f["hBN 狀態"].tolist() and np.isfinite(f["hBN 估計 (nm/s)"].dropna()).all()


def test_rates_bound_without_estimate():
    df = _df()
    df["Raw inputs"] = ""                                   # 沒有原始輸入 → 估不出來，只寫下限
    t = RT.table(df)
    c = next(v for (r, m), v in t["cells"].items() if r.startswith("ICP"))
    assert c["status"] == "bound" and c["est"] is None and "估約" not in RT.cell_text(c)
    assert "算不出估計值" in RT.cell_detail(c)


def test_result_text_for_copy():
    res = compute(EtchInput(material="hBN", steps="30", sio2_method="afm_step", sio2_step="20",
                            mat_method="inside", mat_before="30", mat_step="35", sample_kind="test"))
    txt = result_text(res, "hBN", "Yeep")
    first, *rest = txt.splitlines()
    assert first == "蝕刻結果：hBN　Yeep"
    assert "蝕刻率：r_hBN = ≥ 1" in txt and "有沒有蝕穿：⚠ 已蝕穿" in txt and "又往下吃了 5.0 nm" in txt
    assert "計算方法與過程" in txt and "① 用的量法" in txt and "④ 有沒有蝕穿" in txt


def test_rates_bound_lists_each_estimate_and_spread():
    t = RT.table(_df())
    c = next(v for v in t["cells"].values() if v["status"] == "bound")
    assert len(c["ests"]) == 3 and all(e for e in c["ests"])
    # 35 → 30/22.5、38 → 30/18、33 → 30/25.5：最大和最小差 (1.667 − 1.176) / 1.333 ≈ 37%
    assert abs(c["spread"] - (30 / 18 - 30 / 25.5) / (30 / 22.5)) < 1e-6
    det = RT.cell_detail(c)
    assert "每一筆各自的估計：#1 1.33、#2 1.67、#3 1.18" in det and "差很多" in det and "假設" in det


def test_journal_etch_entry():
    from magic.fab import journal_link as JL
    res = compute(EtchInput(material="hBN", steps="30", sio2_method="afm_step", sio2_step="20",
                            mat_method="inside", mat_before="30", mat_step="12", sample_kind="test"))
    row = {"#": 7, "Material": "hBN", "Method": "ICP-RIE", "Gas": "SF6", "Power": "30W", "Pressure": "10 mTorr",
           "Record ID": "rid7", "DateTime": "2026-12-01 10:00"}
    e = JL.etch_entry("P038", row, res, "hBN", user="Yeep", author="Yeep")
    assert e["kind"] == "etch_result" and e["samples"] == ["P038"]
    assert e["params"] == {"record_no": 7, "record_id": "rid7", "date": "2026-12-01 10:00",
                           "recipe": "ICP-RIE SF6 30W 10 mTorr"}
    assert e["result"]["through"] is False and abs(e["result"]["r_mat"] - 12 / 30) < 1e-9
    _t, sample, what, who = JL.line(e)
    assert sample == "P038" and who == "Yeep"
    assert what.startswith("蝕刻結果：r_hBN = 0.4") and "✓ 沒蝕穿（還剩 18.0 nm" in what
    assert e["note"].startswith("蝕刻結果：hBN　蝕刻紀錄 #7") and "計算方法與過程" in e["note"]
    assert JL.kind_label("etch_result") == "蝕刻結果"
