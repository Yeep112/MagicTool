"""v0.64.0：Yeep Hub 的 Magic Tool 卡片（magic/core/hubcard.py，寫檔用 yeep-core 1.1.0 hubstatus）。"""
import json
import os

from magic.core import hubcard
from magic.etching import store


def _status(d):
    with open(os.path.join(d, "magictool.json"), encoding="utf-8") as f:
        return json.load(f)


def test_status_dir_never_real_in_tests(monkeypatch, tmp_path):
    monkeypatch.delenv("YEEPHUB_STATUS_DIR", raising=False)
    monkeypatch.setenv("MAGIC_DATA", str(tmp_path / "data"))
    assert hubcard.status_dir() == str(tmp_path / "data" / "Yeep" / "status")
    monkeypatch.setenv("YEEPHUB_STATUS_DIR", str(tmp_path / "s"))
    assert hubcard.status_dir() == str(tmp_path / "s")


def test_samples_etch_and_sample_merge(monkeypatch, tmp_path):
    monkeypatch.setenv("MAGIC_DATA", str(tmp_path / "data"))
    sdir = tmp_path / "status"
    monkeypatch.setenv("YEEPHUB_STATUS_DIR", str(sdir))
    assert hubcard.update(samples=18, active=3)
    d = _status(sdir)
    assert d["items"][0] == {"label": "樣品", "value": "18 個"}
    assert d["items"][1]["value"] == "3 個"
    hubcard.update(etch={"rate": "1.23 nm/s", "material": "hBN", "date": "2026-12-14 09:30", "through": False})
    hubcard.update(sample="P038")
    d = _status(sdir)                                   # 三次分開更新，前面的值都還在
    labels = [it["label"] for it in d["items"]]
    assert labels == ["樣品", "進行中", "最近蝕刻速率"]
    assert d["items"][2]["value"] == "1.23 nm/s hBN"
    assert "2026-12-14 09:30" in d["line"] and "P038" in d["line"]
    assert d["context"] == {"sample": "P038"}
    hubcard.update(etch={"rate": "0.5 nm/s", "material": "", "through": True})
    assert _status(sdir)["items"][2]["value"] == "≥ 0.5 nm/s"
    assert not [p for p in sdir.iterdir() if p.name.endswith(".tmp")]


def test_etch_from_log(monkeypatch, tmp_path):
    monkeypatch.setenv("MAGIC_DATA", str(tmp_path / "data"))
    monkeypatch.setenv("YEEPHUB_STATUS_DIR", str(tmp_path / "status"))
    path = tmp_path / "etch_rate_log.csv"
    assert hubcard.etch_from_log(path) is None                     # 還沒有紀錄
    rows = [{"DateTime": "2026-12-01 10:00", "R_hBN(nm/sec)": "0.8", "Material": "hBN"},
            {"DateTime": "2026-12-14 09:30", "R_hBN(nm/sec)": "1.234", "Material": "Graphite"}]
    import csv
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=store.HEADERS)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in store.HEADERS})
    got = hubcard.etch_from_log(path)
    assert got["rate"].endswith("nm/s")
    assert got["rate"] == "1.23 nm/s" and got["material"] == "Graphite" and got["date"].startswith("2026-12-14")
    assert hubcard.update_etch(path)
    assert "最近蝕刻速率" in json.dumps(_status(tmp_path / "status"), ensure_ascii=False)
    assert hubcard.update_etch(tmp_path / "nope" / "x.csv")       # 沒有檔：寫空的，不出錯


def test_errors_never_raise(monkeypatch, tmp_path):
    monkeypatch.setenv("MAGIC_DATA", str(tmp_path / "data"))
    monkeypatch.setenv("YEEPHUB_STATUS_DIR", str(tmp_path / "status"))
    monkeypatch.setattr(hubcard, "_save", lambda d: (_ for _ in ()).throw(OSError("disk full")))
    assert hubcard.update(samples=1) is None
    monkeypatch.setattr(hubcard, "etch_from_log", lambda p: (_ for _ in ()).throw(ValueError("bad csv")))
    assert hubcard.update_etch("x") is None


def test_result_item():
    """v0.74.0：最近匯出的結果也上卡片。"""
    items, line, ctx = hubcard.build({"samples": 3, "result": {"sample": "901", "value": "Tc 7.2 K",
                                                               "analysis": "R–T 與 Tc", "date": "12/18 10:00"}})
    assert ("最近結果", "901 Tc 7.2 K") in items
    assert "最近匯出 R–T 與 Tc（12/18 10:00）" in line
    items, line, _ = hubcard.build({"result": {"value": "x"}})
    assert ("最近結果", "x") in items and line == ""
