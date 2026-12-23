"""v0.102.0：線掃描 / 序列、蝕刻紀錄連到樣品（不加欄位）。"""
import json

import numpy as np
import pytest
from matplotlib.backends.backend_agg import FigureCanvasAgg

from magic.etching import store
from magic.readers import load
from magic.runner import run
from magic.testdata import TRUTH, etching_csv_v2, raman_line, renishaw_wdf

NAME = "線掃描 / 序列（色圖）"
W = np.linspace(1500.0, 2800.0, 260)


def _sp(p):
    return 100 + 900 / (1 + ((W - p) / 15) ** 2)


def test_line_scan_follows_the_peak(tmp_path):
    p = raman_line(str(tmp_path / "line.wdf"))
    s = load(p).header["series"]
    assert s["kind"] == "線掃描" and s["x"][0] == 0 and s["x"][-1] == pytest.approx(30.0)
    _fig, res = run("Raman", NAME, [p])
    t = res.tables["series"]
    lo, hi = TRUTH["line_2D"]
    want = lo + (hi - lo) * t["距離 (µm)"].to_numpy() / 30.0
    err = np.abs(t["峰位 (cm⁻¹)"].to_numpy() - want)[1:]
    assert err.max() < 2.0 and err.mean() < 0.6, (err.max(), err.mean())
    assert res.summary["n"] == 60 and res.summary["n_ok"] == 59               # 第一條是空的：留白、不算
    assert any("1 條光譜是空的" in w for w in res.warnings)


@pytest.mark.parametrize("extra,kind,label", [({5: [-1, 0, 1]}, "深度", "Z (µm)"), ({9: [300, 200, 100]}, "變溫", "溫度"),
                                              ({11: [0, 5, 12.5]}, "時間序列", "時間 (s)"), ({5: [2, 2, 2]}, "序列", "第幾條")])
def test_series_axis(tmp_path, extra, kind, label):
    p = renishaw_wdf(str(tmp_path / "s.wdf"), W, [_sp(2670), _sp(2680), _sp(2690)], extra=extra)
    s = load(p).header["series"]
    assert (s["kind"], s["label"]) == (kind, label)
    assert np.allclose(s["x"], [1, 2, 3] if kind == "序列" else next(iter(extra.values())), atol=1e-5)
    _fig, res = run("Raman", NAME, [p], qty="峰位")
    t = res.tables["series"].sort_values(label)
    assert t[label].is_monotonic_increasing and res.summary["n_ok"] == 3
    order = np.argsort(s["x"])
    assert np.allclose(t["峰位 (cm⁻¹)"], np.array([2670, 2680, 2690])[order], atol=1.0)


def test_series_on_single_spectrum_says_why(tmp_path):
    _fig, res = run("Raman", NAME, [renishaw_wdf(str(tmp_path / "a.wdf"), W, _sp(2680))])
    assert "只有一條光譜" in res.text and res.warnings


def test_etch_records_of_a_sample(tmp_path):
    p = etching_csv_v2(str(tmp_path / "log.csv"), sample="901")
    df = store.read_log(p)
    assert open(p, encoding="utf-8-sig").readline().count(",") == len(store.HEADERS) - 1 and not [c for c in df.columns if "sample" in c.lower()]     # 欄位不變
    hit = store.for_sample(df, "901")
    assert len(hit) == 3 and set(hit["Line width (nm)"]) == {2000.0}
    assert list(hit["#"]) == sorted(hit["#"], reverse=True)                                         # 新的在前面
    assert len(store.for_sample(df, "90")) == 0 and len(store.for_sample(df, "")) == 0
    df.loc[0, "Notes"] = "這次在 #902 上做"
    df.loc[1, "Notes"] = "#9021"
    assert list(store.for_sample(df, "902").index) == [0]
    assert len(store.for_sample(df.iloc[0:0], "901")) == 0


def test_old_records_still_count_as_duplicates():
    """以前的紀錄沒有「樣品編號」這一格：和現在沒填的算一樣；填了不同樣品就不是重複。"""
    old = json.dumps({"material": "hBN", "steps": "30"})
    new = json.dumps({"material": "hBN", "steps": "30", "sample": ""})
    a, b = (json.dumps({"material": "hBN", "steps": "30", "sample": s}) for s in ("901", "902"))
    assert store._raw_key(old) == store._raw_key(new) != store._raw_key(a) != store._raw_key(b)


def test_reverse_titles_do_not_overlap(tmp_path):
    """好幾個配方時，配方清單和「★ = …」不能疊在一起（首頁動畫看到的）。"""
    p = etching_csv_v2(str(tmp_path / "e.csv"))
    fig, _res = run("Etching", "反推蝕刻時間", [p], depth=48.5)
    fig.set_size_inches(5.2, 4.6)
    canvas = FigureCanvasAgg(fig)
    canvas.draw()
    r = canvas.get_renderer()
    boxes = [t.get_window_extent(r) for ax in fig.axes for t in (ax.title, ax._left_title, ax._right_title) if t.get_text()]
    assert boxes and not any(a.overlaps(b) for i, a in enumerate(boxes) for b in boxes[i + 1:])
    assert any("★ = 蝕刻 48.5 nm" in t.get_text() for ax in fig.axes for t in (ax.title, ax._left_title))
