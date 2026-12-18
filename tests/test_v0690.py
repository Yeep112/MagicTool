"""v0.69.0：pptx 共用 yeep-core、樣品頁「▶ 在 LowTempAnalysis 打開」。"""
from __future__ import annotations

import json
import os
import zipfile


def test_pptx_writer_is_yeep_core(tmp_path):
    from magic.fab import pptx_writer as W
    from magic.yeep_core import pptx as P
    assert W.Deck is P.Deck and W._esc is P._esc and W.image_size is P.image_size
    d = W.Deck(title="t")
    d.slide("a").text(1, 1, 5, 1, ["x"])
    out = tmp_path / "x.pptx"
    d.save(str(out))
    z = zipfile.ZipFile(str(out))
    assert "Magic Tool" in z.read("docProps/app.xml").decode("utf-8")       # 輸出和以前一樣
    assert 'name="Magic Tool"' in z.read("ppt/theme/theme1.xml").decode("utf-8")


def test_open_in_lta_sends_sample(tmp_path, monkeypatch):
    monkeypatch.setenv("YEEP_MSG_DIR", str(tmp_path))
    from magic.yeep_core import yeepmsg
    mid = yeepmsg.send("lowtempanalysis", "open", "magictool", {"sample": "P038"})
    assert mid
    msgs = yeepmsg.take("lowtempanalysis")
    assert msgs and msgs[0]["context"] == {"sample": "P038"} and msgs[0]["from"] == "magictool"


def test_samples_page_has_lta_button():
    src = open(os.path.join(os.path.dirname(__file__), "..", "magic", "gui", "samples_page.py"), encoding="utf-8").read()
    assert "def open_in_lta" in src and '"lowtempanalysis", "open", "magictool"' in src
    from magic.gui import guide as G
    assert "▶ 在 LowTempAnalysis 打開" in G.TIPS["Samples"]
    rel = json.load(open(os.path.join(os.path.dirname(__file__), "..", "release.json"), encoding="utf-8"))
    assert "0.69.0" in [rel["version"]] + [h["version"] for h in rel.get("history", [])]
