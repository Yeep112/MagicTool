"""v0.25.0 的數值功能：自訂擬合公式、Raman 處理流程（存檔分享）、AFM 處理紀錄（套到整批）、蝕刻配方速率總表。
全部用程式產生的合成資料。"""
import json
import types

import matplotlib

matplotlib.use("Agg")
import numpy as np
import pandas as pd
import pytest
from matplotlib.figure import Figure

from magic.core import customfit as CF
from magic.core.registry import Item, find, load_analyses


# ---------------------------------------------------------------------------------------------- 自訂擬合公式
def test_formula_is_safe():
    for bad in ["__import__('os').system('x')", "a.b + x", "x[0]", "open(x)", "(lambda: 1)()", "x if a else b",
                "'s' + x", "a*b", "exp", "x @ a", "x < a", "[x]", "{x: 1}", "f(x=1)"]:
        with pytest.raises(CF.FormulaError):
            CF.parse(bad, "x")
    f, names = CF.parse("R0 + A*T^2 − B·ln(T)", "T")             # ^、·、− 也可以
    assert names == ["R0", "A", "B"]
    assert np.allclose(f(np.array([1.0, np.e]), R0=1, A=2, B=3), [3, 1 + 2 * np.e ** 2 - 3])
    f, names = CF.parse("y = a + b*x", "T")                       # 「y =」可以寫；x 一律代表 X 軸
    assert names == ["a", "b"] and np.allclose(f(np.arange(3.0), a=1, b=2), [1, 3, 5])


def test_parse_params():
    spec = CF.parse_params("A = 1e-3 [0, 1]; n = 2 [1, ]\nEa = 100 固定；B")
    assert spec["A"] == dict(init=1e-3, lo=0.0, hi=1.0, fixed=False)
    assert spec["n"]["lo"] == 1 and spec["n"]["hi"] == np.inf and spec["Ea"]["fixed"] and spec["B"]["init"] is None
    for bad in ["A = [1, 0]", "1A = 3", "A = 1 [a, b]"]:
        with pytest.raises(CF.FormulaError):
            CF.parse_params(bad)


def test_fit_recovers_parameters_and_bounds():
    rng = np.random.default_rng(1)
    T = np.linspace(2, 300, 300)
    R = 5 + 2e-4 * T ** 2 + rng.normal(0, 0.01, T.size)
    r = CF.fit(T, R, "R0 + A*T^2", "T", "R0 = 1; A = 1e-3 [0, 1]")
    assert r["ok"] and abs(r["values"]["R0"] - 5) < 0.01 and abs(r["values"]["A"] / 2e-4 - 1) < 0.01
    assert 0 < r["errors"]["A"] < 1e-6 and r["r2"] > 0.9999 and r["n"] == 300
    # 範圍：A 被限制在 [0, 1e-4] → 停在上限，提醒
    r = CF.fit(T, R, "R0 + A*T^2", "T", "A = 5e-5 [0, 1e-4]")
    assert r["ok"] and np.isclose(r["values"]["A"], 1e-4) and "邊上" in r["note"]
    # 固定參數
    r = CF.fit(T, 3 * np.exp((5000 / T) ** 0.25), "R0*exp((T0/T)^p)", "T", "R0 = 2 [0, ]; T0 = 3000 [0, ]; p = 0.25 固定")
    assert r["ok"] and r["errors"]["p"] == 0 and abs(r["values"]["T0"] / 5000 - 1) < 1e-3
    # 寫錯的情況都給中文說明，不會丟例外
    assert "沒有出現在公式" in CF.fit(T, R, "R0 + A*T", "T", "Q = 1")["note"]
    assert "NaN" in CF.fit(T, R, "log(a - T)", "T", "a = 1")["note"]
    assert "太少" in CF.fit(T[:2], R[:2], "a + b*T + c*T^2", "T")["note"]


def test_presets_guess_initial_values():
    T = np.linspace(5, 300, 200)
    for preset, y in [("熱激發（Arrhenius）：R0·exp(Ea/x)", 3 * np.exp(150 / T)),
                      ("費米液體：R0 + A·x²", 1 + 1e-3 * T ** 2),
                      ("冪次：R0 + A·xⁿ", 1 + 1e-2 * T ** 1.5)]:
        formula, var, pars = CF.resolve("PPMS", {"preset": preset}, T, y)
        r = CF.fit(T, y, formula, var, pars)
        assert r["ok"] and r["r2"] > 0.9999, (preset, pars, r["note"])
    formula, var, pars = CF.resolve("SQUID", {"preset": "Curie–Weiss：C/(x − θ) + χ0"}, T, 0.02 / (T + 10))
    r = CF.fit(T, 0.02 / (T + 10), formula, var, pars)
    assert r["ok"] and abs(r["values"]["th"] + 10) < 0.1 and abs(r["values"]["C"] - 0.02) < 1e-4


def _item(df, label="a"):
    return Item(path=label, label=label, color="#0072B2", data=types.SimpleNamespace(df=df, path=label, meta={}))


@pytest.mark.parametrize("inst,ycol", [("PPMS", "Bridge 1 Resistance (Ohms)"), ("SQUID", "Moment (emu)")])
def test_custom_fit_analysis_result_json(inst, ycol):
    load_analyses()
    a = find(inst, "自訂公式擬合")
    assert a is not None and a.group == "參數萃取"
    T = np.linspace(2, 300, 150)
    df = pd.DataFrame({"Temperature (K)": T, ycol: 2 + 3e-4 * T ** 2})
    p = a.defaults()
    p.update(formula="a + b*T^2", var="T", pars="a = 1; b = 1e-3 [0, 1]", fit_range=(10.0, None))
    data = a.compute([_item(df)], p, lambda *_: None)
    fig = Figure()
    res = a.func(fig, [_item(df)], p, data)
    assert len(fig.axes) == 2, "下面要有殘差圖"
    s = res.summary
    assert s["公式"] == "a + b*T^2" and s["擬合範圍"] == [10.0, None] and s["rows"][0]["點數"] == int((T >= 10).sum())
    assert abs(s["rows"][0]["b"] - 3e-4) < 1e-8 and "σ b" in s["rows"][0] and s["rows"][0]["R²"] > 0.99999
    json.dumps(s, allow_nan=True)                                 # 存得進 result.json
    assert res.card and res.card[0][0] == "a" and "自訂公式擬合" in res.tables
    # 寫錯公式：警告，不會壞掉
    p.update(formula="a + b*", pars="")
    data = a.compute([_item(df)], p, lambda *_: None)
    res = a.func(Figure(), [_item(df)], p, data)
    assert any("公式寫錯" in w for w in res.warnings)


# ---------------------------------------------------------------------------------------------- Raman 處理流程
def test_flow_steps_save_load(tmp_path):
    from magic.core import flow as FL
    load_analyses()
    a = find("Raman", "石墨烯 G / 2D 峰")
    keys = [q.key for q in a.params]
    p = {q.key: q.to_text(q.default) for q in a.params}
    p.update(despike=True, smooth="9", si_cal=False)
    st = FL.steps(keys, p)
    assert [n for _, n, _, _ in st] == ["去宇宙射線", "Si 校正", "平滑", "背景", "擬合"]
    assert [h for _, _, h, _ in st][:3] == ["開", None, "9 點"] and st[3][3] == "baseline"
    txt = FL.steps_text(st)
    assert txt.startswith("① 去宇宙射線（開） → ② Si 校正（關） → ③ 平滑（9 點）")
    flow = FL.make("Raman", a.name, p, keys, note="同學用")
    path = FL.save(str(tmp_path / "我的流程"), flow)
    assert path.endswith(FL.EXT)
    d = FL.load(path)
    assert d["analysis"] == a.name and d["params"]["despike"] is True and d["params"]["smooth"] == "9"
    assert d["steps"][2] == "平滑：9 點" and d["app"].startswith("Magic Tool")
    (tmp_path / "bad.json").write_text("{\"x\": 1}", encoding="utf-8")
    with pytest.raises(ValueError):
        FL.load(str(tmp_path / "bad.json"))
    # 沒有前處理的分析：沒有步驟
    assert FL.steps(["x", "y"], {}) == []


def test_raman_smoothing_in_prep():
    from magic.raman import _common as C
    x = np.linspace(1500, 1700, 801)
    rng = np.random.default_rng(3)
    clean = 100 / (1 + ((x - 1582) / 7) ** 2)
    from magic.readers.raman_txt import INTENSITY, SHIFT
    ds = types.SimpleNamespace(df=pd.DataFrame({SHIFT: x, INTENSITY: clean + rng.normal(0, 3, x.size)}), header={},
                               notes=[])
    x0, y0, n0 = C.prep(ds, {"smooth": 0})
    x1, y1, n1 = C.prep(ds, {"smooth": 8})                         # 偶數 → 9 點
    assert np.std(y1 - clean) < 0.6 * np.std(y0 - clean) and any("Savitzky–Golay 9 點" in n for n in n1)
    assert abs(x1[np.argmax(y1)] - 1582) < 0.6, "平滑不能讓峰位偏掉"
    assert C.smooth_points({"smooth": 2}) == 0 and C.smooth_points({"smooth": 3}) == 5
    assert C.prep_changed(ds, {"smooth": 7}) and not C.prep_changed(ds, {"smooth": 0})


# ---------------------------------------------------------------------------------------------- AFM 處理紀錄
def test_afm_recipe_batch(tmp_path):
    from magic import testdata
    from magic.afm import io as AIO
    from magic.afm import recipe as RC
    paths = []
    for k, h in enumerate((12.0, 20.0, 31.0)):
        d = tmp_path / f"s{k}"
        d.mkdir()
        paths.append(testdata.afm_flake(str(d), h=h, n=96 + 32 * k, seed=40 + k))
    img = AIO.read(paths[1])
    ny, nx = img.data.shape
    params = {"level": "three", "rows": "median", "mask": "auto", "mask_thr": None, "mask_grow": 2,
              "mask_invert": False, "scars": True, "zero": "substrate", "three": [(1, 1), (5, 5), (9, 1)], "three_r": 1}
    line = ((nx * 0.05, ny * 0.47), (nx * 0.95, ny * 0.47))
    rec = RC.make(params, {"mode": "line", "line": line, "width": 3, "nlines": 3, "spacing": 6, "method": "manual",
                           "margin": None, "stat": "median"}, (ny, nx), name="flake 台階")
    assert rec["process"]["level"] == "plane" and rec["measure"]["method"] == "baseline" and len(rec["note"]) == 2
    assert rec["measure"]["line"][0] == [pytest.approx(0.05), pytest.approx(0.47)]
    txt = RC.steps_text(rec)
    assert txt.startswith("整平（平面、逐行中位數、遮住 flake） → 去刮痕（開） → 量台階（同一條線")
    path = RC.save(str(tmp_path / "紀錄"), rec)
    assert path.endswith(RC.EXT) and RC.load(path)["name"] == "flake 台階"
    rows = RC.batch(paths + [str(tmp_path / "沒有這個檔.tiff")], RC.load(path))
    hs = [next(v for k, v in r.items() if k.startswith("台階")) for r in rows[:3]]
    assert np.allclose(hs, [12, 20, 31], atol=1.0), hs
    assert "讀不了" in rows[3]["備註"]
    s = RC.summary(rows)
    assert s["n"] == 3 and abs(s["mean"] - 21) < 1
    # 不用畫線：高度分布兩群
    rec2 = RC.make(params, {"mode": "hist"}, (ny, nx))
    rows2 = RC.batch(paths, rec2)
    hs2 = [next(v for k, v in r.items() if k.startswith("台階")) for r in rows2]
    assert np.allclose(hs2, [12, 20, 31], atol=1.5), hs2
    # 框：同樣的相對位置
    boxes = [("sub", nx * 0.05, ny * 0.05, nx * 0.2, ny * 0.2), ("top", nx * 0.4, ny * 0.35, nx * 0.65, ny * 0.6),
             ("sub", nx * 0.85, ny * 0.8, nx * 0.95, ny * 0.95)]
    rec3 = RC.make(params, {"mode": "boxes", "boxes": boxes, "box_level": True}, (ny, nx))
    hs3 = [next(v for k, v in r.items() if k.startswith("台階")) for r in RC.batch(paths, rec3)]
    assert np.allclose(hs3, [12, 20, 31], atol=1.0), hs3
    with pytest.raises(ValueError):
        (tmp_path / "x.json").write_text("[]", encoding="utf-8")
        RC.load(str(tmp_path / "x.json"))


# ---------------------------------------------------------------------------------------------- 配方速率總表
def _etch_df():
    from magic.etching._common import R_MAT, R_SIO2
    rng = np.random.default_rng(5)
    rows, k = [], 0
    for method, gas, power, pres, rates in (("ICP-RIE", "SF6", "30W", "10 mTorr", {"hBN": 1.2, "graphene": 0.4}),
                                            ("RIE", "CHF3+O2", "60W", "5 Pa", {"hBN": 0.3})):
        for mat, r in rates.items():
            for i in range(8):
                k += 1
                v = r + rng.normal(0, 0.01 * r)
                if method == "ICP-RIE" and mat == "hBN" and i == 7:
                    v = r * 1.5                                     # 最後一筆異常（超出 3σ）
                rows.append({"#": k, "Material": mat, "Method": method, "Gas": gas, "Power": power, "Pressure": pres,
                             R_MAT: v, R_SIO2: 0.05 + rng.normal(0, 0.001), "Etched through": i == 3 and mat == "graphene",
                             "Line width (nm)": 500.0, "DateTime_parsed": pd.Timestamp("2026-11-01") + pd.Timedelta(days=k)})
    return pd.DataFrame(rows)


def test_rates_table():
    from magic.etching import rates as RT
    t = RT.table(_etch_df(), recent=5)
    assert t["cols"] == ["hBN", "graphene", "SiO2"] and len(t["rows"]) == 2
    icp = next(r for r in t["rows"] if r.startswith("ICP-RIE"))
    rie = next(r for r in t["rows"] if r.startswith("RIE"))
    c = t["cells"][(icp, "hBN")]
    assert c["n"] == 8 and c["status"] == "warn" and 1 in c["flags"][-1] and c["last_date"] == "2026-11-09"
    assert t["cells"][(icp, "graphene")]["n"] == 7, "蝕穿的那筆不算"
    assert t["cells"][(icp, "graphene")]["status"] == "ok" and abs(t["cells"][(icp, "graphene")]["value"] - 0.4) < 0.01
    assert (rie, "graphene") not in t["cells"] and t["cells"][(rie, "SiO2")]["n"] == 8
    assert "⚠" in RT.cell_text(c) and "（8）" in RT.cell_text(c)
    txt = RT.cell_detail(c)
    assert "要注意" in txt and "超出 ±3σ" in txt and "管制圖：中心" in txt
    f = RT.to_frame(t)
    assert list(f.columns[:4]) == ["配方", "hBN (nm/s)", "hBN 筆數", "hBN 狀態"] and f["hBN 狀態"].tolist().count("要注意") == 1
    assert RT.table(None)["rows"] == [] and RT.table(_etch_df().iloc[:0])["rows"] == []


def test_rates_table_from_synthetic_log(tmp_path):
    from magic import testdata
    from magic.etching import rates as RT
    from magic.etching import store
    df = store.read_log(testdata.etching_csv_v2(str(tmp_path / "log.csv")))
    t = RT.table(df)
    assert len(t["rows"]) == 2 and "hBN" in t["cols"]
    cell = next(v for (r, m), v in t["cells"].items() if m == "hBN" and r.startswith("ICP"))
    assert cell["n"] == 12 and len(cell["widths"]) == 4 and "線寬" in RT.cell_detail(cell)
