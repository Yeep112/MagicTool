"""v0.68.0（使用者 2026-12-18）：預設外觀 A（白色標題列）、☆ 簡單 / ☰ 完整、樣品標籤和 LowTempAnalysis 共用。"""
import json
import os


def test_default_theme():
    """v0.106.0：沒選過外觀的用 D「薄膜」（使用者 2026-12-24）；A 還在，還是白色標題列。"""
    from magic.gui import theme as T
    assert T.DEFAULT_THEME == "D" and [k for k, v in T.THEMES.items() if "（預設）" in v["label"]] == ["D"]
    key = T.apply_theme("A")
    try:
        assert key == "A" and T.HEADER == "#ffffff"
    finally:
        T.apply_theme("B")


def test_sampletags_shared_file(tmp_path, monkeypatch):
    monkeypatch.setenv("YEEP_DATA", str(tmp_path))
    from magic.yeep_core import sampletags as STG
    STG.set_tags("p038", ["論文"], by="LowTempAnalysis")
    STG.add("P038", ["降溫 2"], by="Magic Tool")
    data = json.loads((tmp_path / "sample_tags.json").read_text(encoding="utf-8"))
    assert data["samples"]["P038"]["tags"] == ["論文", "降溫 2"] and data["samples"]["P038"]["by"] == "Magic Tool"
    assert STG.samples_with("論") == ["P038"]


def test_new_entries_and_tips():
    from magic.gui import guide
    labels = [lab for _p, lab, _t in guide.NEW["0.68.0"]]
    assert "☆ 簡單 / ☰ 完整" in labels and "✎ 標籤" in labels
    assert "☆ 簡單" in guide.TIPS["App"] and "✎ 標籤" in guide.TIPS["Samples"]


def test_shared_code_lists_sampletags():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(root, "docs", "shared-code.md"), encoding="utf-8") as f:
        assert "`sampletags.py`" in f.read()
