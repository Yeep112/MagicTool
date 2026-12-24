"""v0.103.0：整批填樣品編號、反推只看這顆樣品的配方、線掃描的位置範圍和應變 / 摻雜。"""
import csv

import numpy as np
import pytest
from matplotlib.backends.backend_agg import FigureCanvasAgg

from magic.etching import store
from magic.raman.series import DOPING, STRAIN
from magic.runner import run
from magic.testdata import etching_csv_v2, renishaw_wdf

SERIES = "線掃描 / 序列（色圖）"
REVERSE = "反推蝕刻時間"


def _rows(p):
    with open(p, encoding="utf-8-sig", newline="") as f:
        return list(csv.reader(f))


def test_set_sample_changes_only_the_sample(tmp_path):
    p = etching_csv_v2(str(tmp_path / "e.csv"))
    before, df = _rows(p), store.read_log(p)
    ids = [str(v) for v in df["Record ID"].iloc[[1, 4]]]
    done = store.set_sample(p, ids, "902")
    assert len(done) == 2
    after, h = _rows(p), before[0]
    assert after[0] == h, "欄位不能變"
    free = {h.index(c) for c in ("Raw inputs", "Revision", "Modified at")}
    for i, (a, b) in enumerate(zip(before[1:], after[1:])):
        diff = {k for k, (x, y) in enumerate(zip(a, b)) if x != y}
        assert (diff <= free and diff) if i in (1, 4) else not diff, (i, [h[k] for k in diff])
    df = store.read_log(p)
    assert set(store.for_sample(df, "902")["Record ID"]) == set(ids)
    assert store.sample_text(df.iloc[1]) == "902" and store.sample_text(df.iloc[0]) == ""
    hist = store.read_history(p)
    assert len(hist) == 2 and "樣品編號: （空） → 902" in hist["Changed fields"].iloc[0]
    assert store.set_sample(p, ids, "902") == [], "已經是了就不要再寫一次"
    store.restore_history(p, hist.iloc[0].to_dict())
    assert len(store.for_sample(store.read_log(p), "902")) == 1


def test_set_sample_on_old_records_and_missing_id(tmp_path):
    p = etching_csv_v2(str(tmp_path / "e.csv"))
    rows = store._read_rows(p)
    rows[0]["Raw inputs"], rows[0]["Notes"] = "", "舊紀錄 #9021"       # 很舊的紀錄：沒有原始輸入
    store._write_rows(p, rows)
    rid = rows[0]["Record ID"]
    store.set_sample(p, [rid], "902")
    df = store.read_log(p)
    assert df["Notes"].iloc[0] == "舊紀錄 #9021 #902" and list(store.for_sample(df, "902")["Record ID"]) == [rid]
    old = _rows(p)
    with pytest.raises(store.RecordNotFound):
        store.set_sample(p, [rows[1]["Record ID"], "沒有這筆"], "902")
    assert _rows(p) == old, "有一筆找不到就都不要改"


def test_reverse_only_recipes_of_a_sample(tmp_path):
    p = etching_csv_v2(str(tmp_path / "e.csv"), sample="901")
    _f, full = run("Etching", REVERSE, [p], depth=48.5)
    _f, one = run("Etching", REVERSE, [p], depth=48.5, sample="901")
    a, b = full.tables["reverse"], one.tables["reverse"]
    assert 1 <= len(b) < len(a)
    same = a[a["配方"] == b["配方"].iloc[0]].iloc[0]
    assert same["建議時間 (s)"] == pytest.approx(b["建議時間 (s)"].iloc[0]), "同配方、別顆樣品的紀錄照樣要用"
    _f, none = run("Etching", REVERSE, [p], depth=48.5, sample="777")
    assert "777" in none.text and none.warnings


def test_reverse_legend_does_not_cover_points(tmp_path):
    fig, _r = run("Etching", REVERSE, [etching_csv_v2(str(tmp_path / "e.csv"))], depth=48.5)
    fig.set_size_inches(5.6, 4.6)
    cv = FigureCanvasAgg(fig)
    cv.draw()
    ax = fig.axes[0]
    box = ax.get_legend().get_window_extent(cv.get_renderer())
    for c in ax.containers:
        for x, y in ax.transData.transform(np.column_stack(c[0].get_data())):
            assert not box.contains(x, y), "圖例蓋到資料點"


def _graphene(path, eps, n, laser_nm, x=None):
    ev = 1239.842 / laser_nm
    wg = 1581.6 - 69.1 * eps + 1.04 * n
    wd = 2676.9 + 100 * (ev - 2.410) - 69.1 * 2.2 * eps + 1.04 * 0.7 * n
    w = np.arange(1450.0, 2800.0, 1.5)
    rng = np.random.default_rng(3)
    sp = [200 + 900 / (1 + ((w - g) / 7) ** 2) + 1800 / (1 + ((w - d) / 14) ** 2) + rng.normal(0, 3, w.size) for g, d in zip(wg, wd)]
    x = np.linspace(0, 10, len(eps)) if x is None else x
    return renishaw_wdf(str(path), w, sp, xy=np.c_[x, 0 * x], laser_nm=laser_nm)


@pytest.mark.parametrize("nm", [532.0, 633.0])
def test_strain_and_doping_along_a_line(tmp_path, nm):
    eps, n = np.linspace(-0.2, 0.2, 11), np.linspace(2.0, 8.0, 11)
    p = _graphene(tmp_path / "g.wdf", eps, n, nm)
    _f, res = run("Raman", SERIES, [p], qty=STRAIN)
    t = res.tables["series"]
    assert np.abs(t["應變 ε (%)"] - eps).max() < 0.01 and np.abs(t["電洞摻雜 n (10¹² cm⁻²)"] - n).max() < 0.5
    assert f"雷射 {nm:.1f} nm" in res.text and not res.warnings, "雷射要照檔案寫的"
    _f, res = run("Raman", SERIES, [p], qty=DOPING, pos_range="4, 7")
    t = res.tables["series"]
    assert list(t["距離 (µm)"]) == pytest.approx([4, 5, 6, 7]) and res.summary["n"] == 4
    assert np.abs(t["電洞摻雜 n (10¹² cm⁻²)"] - n[4:8]).max() < 0.5


def test_series_says_why_it_cannot(tmp_path):
    p = _graphene(tmp_path / "g.wdf", np.zeros(5), np.zeros(5), 532.0)
    assert "沒有光譜" in run("Raman", SERIES, [p], pos_range="50, 60")[1].text
    w = np.linspace(300, 600, 200)
    q = renishaw_wdf(str(tmp_path / "m.wdf"), w, [100 + 50 * np.exp(-((w - 400) / 5) ** 2) + i for i in range(3)], xy=np.c_[[0, 1, 2], [0, 0, 0]])
    assert "G" in run("Raman", SERIES, [q], qty=STRAIN)[1].text
