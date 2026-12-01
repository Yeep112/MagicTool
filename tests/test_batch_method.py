"""整批（分析範本套到很多檔案）與處理方法（方法.txt、圖檔說明）：只用合成資料。"""
import json
import os

import pytest

pytest.importorskip("matplotlib")

from magic.core import batch as B
from magic.core import method as MT
from magic.core.registry import find
from magic.testdata import write_all


@pytest.fixture(scope="module")
def demo(tmp_path_factory):
    return write_all(str(tmp_path_factory.mktemp("demo") / "d"))


def _defaults(a):
    return {q.key: q.parse(q.to_text(q.default)) for q in a.params}


def test_batch_rt_tc_summary_and_errors(demo, tmp_path):
    a = find("PPMS", "R–T 與 Tc")
    seen = []
    r = B.run_batch("PPMS", a, [demo["ppms"], demo["ppms2"], demo["raman_mono"]], _defaults(a), tmp_path, "9.9",
                    progress=lambda k, n, f: seen.append((k, n)))
    assert r["n"] == 3 and r["n_ok"] == 2
    assert len(r["errors"]) == 1 and "Temperature" in r["errors"][0]["原因"]     # 放錯的檔案記下來，不會整批停
    t = r["table"]
    assert t.columns[0] == "檔案" and set(t["檔案"]) == {os.path.basename(demo["ppms"]), os.path.basename(demo["ppms2"])}
    assert any("Tc" in c for c in t.columns)
    out = r["out"]
    assert {"summary.csv", "方法.txt", "batch.json", "errors.csv", "figures"} <= set(os.listdir(out))
    assert len(os.listdir(out / "figures")) == 2
    rec = json.loads((out / "batch.json").read_text(encoding="utf-8"))
    assert rec["n_ok"] == 2 and len(rec["sources"]) == 3 and rec["sources"][0].get("sha256")
    txt = (out / "方法.txt").read_text(encoding="utf-8")
    assert "Tc" in txt and "2 / 3" in txt and "9.9" in txt
    assert seen[0] == (0, 3) and seen[-1] == (3, 3)


def test_batch_cancel_and_no_figs(demo, tmp_path):
    a = find("Raman", "石墨烯 G / 2D 峰")
    calls = []
    r = B.run_batch("Raman", a, [demo["raman_mono"], demo["raman_hybrid"]], _defaults(a), tmp_path, "9.9",
                    save_figs=False, cancelled=lambda: len(calls) > 0, progress=lambda k, n, f: calls.append(k))
    assert r["n_ok"] == 1 and "停止" in r["errors"][-1]["檔案"]
    assert not (r["out"] / "figures").exists()


def test_summary_rows_fallback_to_summary():
    class R:
        tables = {}
        summary = {"files": 2, "rows": [1, 2], "name": "x"}
    df = B.summary_rows("/a/b.dat", R())
    assert list(df.columns) == ["檔案", "files", "name"] and df.iloc[0]["檔案"] == "b.dat"


def test_templates():
    t1 = B.make_template(" Tc 50% ", "R–T 與 Tc", {"method": "50%（中點）", "_x": 1})
    assert t1["name"] == "Tc 50%" and "_x" not in t1["params"]
    lst = B.upsert_template([], t1)
    lst = B.upsert_template(lst, B.make_template("onset", "R–T 與 Tc", {"method": "90%（onset）"}))
    lst = B.upsert_template(lst, B.make_template("Tc 50%", "R–T 與 Tc", {"method": "10%（零電阻 / 完全抗磁）"}))
    assert [t["name"] for t in lst] == ["Tc 50%", "onset"]
    assert lst[0]["params"]["method"].startswith("10%")


def test_method_text_and_sentence():
    p = {"method": "90%（onset）", "normal_range": (12.0, 20.0), "smooth": 0, "_編修": {"x": 1}}
    en, zh = MT.paper_sentence("PPMS", "R–T 與 Tc", p, "1.2.3")
    assert "90% of the normal-state value" in en and "12–20 K" in en and "1.2.3" in en
    assert "90%（onset）" in zh
    txt = MT.method_text("PPMS", "R–T 與 Tc", p, "1.2.3", [{"name": "a.dat", "size": 5, "sha256": "f" * 64}],
                         {"method": "Tc 定義"})
    assert "Tc 定義：90%（onset）" in txt and "a.dat" in txt and "_編修" not in txt and "SHA-256" in txt
    assert "可以直接貼" in txt
    en2, _ = MT.paper_sentence("Raman", "石墨烯 G / 2D 峰", {"fit": True, "G_win": (1550.0, 1620.0)}, "1")
    assert "Lorentzian" in en2 and "1550–1620" in en2
    en3, _ = MT.paper_sentence("Etching", "線寬比較", {}, "1")
    assert "Etching" in en3
    steps = MT.method_text("AFM", "Line profile", {}, "1", steps=["平面校正", "逐行校正（中位數）"])
    assert "1. 平面校正" in steps


def test_figure_metadata_formats(tmp_path):
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib.figure import Figure
    for fmt in ("png", "pdf", "svg", "jpg"):
        md = MT.figure_metadata("PPMS", "R–T 與 Tc", {"method": "50%（中點）"}, "1", ["/x/a.dat"], fmt)
        fig = Figure()
        fig.add_subplot().plot([0, 1])
        fig.savefig(tmp_path / f"f.{fmt}", metadata=md)               # 每種格式都不會出錯
        assert (md is None) == (fmt == "jpg")
    from PIL import Image
    assert "a.dat" in Image.open(tmp_path / "f.png").info.get("Description", "")
