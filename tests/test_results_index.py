"""v0.74.0：樣品頁「量測結果」：找 Magic Tool 的 result.json 和 LowTempAnalysis 的 .mtres.json、挑這顆樣品的、抽重要數字。"""
import json
import os

from magic.fab import results_index as RI


def _w(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    return path


def _mt(root, name, sources, card=None, summary=None, t="2026-12-18 10:00:00", inst="PPMS"):
    rec = {"software": "Magic Tool", "version": "0.74.0", "time": t, "instrument": inst, "analysis": name,
           "params": {}, "sources": [{"path": s, "name": os.path.basename(s)} for s in sources],
           "summary": summary or {}, "warnings": [], "files": [], "schema": 2, "format": "magic-sample-result",
           "provenance": {"app": "Magic Tool", "app_version": "0.74.0", "params": {}}}
    if card:
        rec["card"] = card
    return _w(os.path.join(root, inst, f"{t[:10]}_{name}", "result.json"), rec)


def test_scan_matches_label_and_extracts(tmp_path):
    out = str(tmp_path / "out")
    lta = str(tmp_path / "lta")
    _mt(out, "R-T 找 Tc", ["D:/data/901_RT.dat"], card=[["Tc（50%）", "7.20 K", "中點"], ["RRR", "12.3"]],
        t="2026-12-17 09:00:00")
    _mt(out, "Hc2", ["D:/data/901_Hc2_By.dat"], card=[["Hc2(0)", "3.1 T"], ["ξ(0)", "10.3 nm"]], t="2026-12-18 11:00:00")
    _mt(out, "R-T 找 Tc", ["D:/data/9012_RT.dat"], card=[["Tc（50%）", "1.0 K"]])          # 9012 不是 901
    _mt(out, "舊格式", ["D:/data/901_old.dat"], summary={"Tc": 6.9, "rows": [1, 2], "note": "x" * 80},
        t="2026-12-01 08:00:00")
    _w(os.path.join(lta, "901 junction_run153_切換電流.mtres.json"),
       {"format": "magic-sample-result", "schema": 2, "created": "2026-12-18T12:30:00+08:00",
        "provenance": {"app": "LowTempAnalysis", "db_path": "D:/db/901.db", "params": {}},
        "analysis": {"name": "切換電流 Ic vs B", "category": "2D"},
        "results": {"cards": [{"label": "Ic+ 最大", "value": "1.28 mA"}], "text": ""}})
    _w(os.path.join(lta, "other.json"), {"x": 1})                                         # 不是結果檔名：不讀
    res = RI.scan("901", RI.folders(out, [lta], lta_base=str(tmp_path / "nolta")))
    names = [e["analysis"] for e in res]
    assert len(res) == 4, names
    assert res[0]["app"] == "LowTempAnalysis" and res[0]["values"] == [("Ic+ 最大", "1.28 mA")]
    assert names[1] == "PPMS：Hc2"
    old = [e for e in res if "舊格式" in e["analysis"]][0]
    assert old["values"] == [("Tc", "6.9")], "舊檔從 summary 挑純量（清單、太長的字不要）"
    hi = {k: v for k, v, *_ in RI.highlights(res)}
    assert hi["Tc"] == "7.20 K", "取最新的 Tc（舊格式的 6.9 比較舊）"
    assert hi["RRR"] == "12.3" and hi["Hc2(0)"] == "3.1 T" and hi["ξ(0)"] == "10.3 nm" and hi["Ic"] == "1.28 mA", hi


def test_cache_follows_mtime(tmp_path):
    out = str(tmp_path / "out")
    p = _mt(out, "R-T", ["901_a.dat"], card=[["Tc", "7 K"]])
    assert RI.scan("901", [out])[0]["values"] == [("Tc", "7 K")]
    with open(p, encoding="utf-8") as f:
        rec = json.load(f)
    rec["card"] = [["Tc", "8 K"]]
    _w(p, rec)
    os.utime(p, (os.path.getatime(p), os.path.getmtime(p) + 5))
    assert RI.scan("901", [out])[0]["values"] == [("Tc", "8 K")], "檔案改過就重讀"


def test_lta_result_dir(tmp_path):
    base = tmp_path / "LowTempAnalysis"
    rd = tmp_path / "results"
    rd.mkdir()
    _w(str(base / "gui_settings.json"), {"result_dir": str(rd)})
    assert RI.lta_result_dir(str(base)) == str(rd)
    assert RI.lta_result_dir(str(tmp_path / "none")) is None
    assert RI.lta_base_dir({"LOCALAPPDATA": "C:/L"}).replace("\\", "/") == "C:/L/LowTempAnalysis"
    assert RI.lta_base_dir({}, "darwin", "/Users/a").replace("\\", "/").endswith("Application Support/LowTempAnalysis")  # Windows 上模擬 Mac：os.path.join 用反斜線（v0.75.0）


def test_short_label_ignored(tmp_path):
    assert RI.scan("9", [str(tmp_path)]) == []


def test_export_writes_card(tmp_path):
    from magic.core.records import export_result
    from magic.core.registry import Result
    r = Result(text="t", summary={"Tc": 7.2}, card=[("Tc", "7.2 K", "中點"), ("RRR", "12", "")])
    out = export_result(str(tmp_path), "PPMS", "R-T", None, r, {}, [], "0.74.0")
    with open(os.path.join(out, "result.json"), encoding="utf-8") as f:
        rec = json.load(f)
    assert rec["card"] == [["Tc", "7.2 K", "中點"], ["RRR", "12"]]
