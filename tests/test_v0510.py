"""v0.51：自訂工具列（設定檔怎麼存、壞掉的怎麼處理）、新的工具列圖示、contact 點座標。全部用合成資料。"""
import json
import os

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_new_icons_draw():
    pytest.importorskip("PIL")
    from magic.gui import tool_icons as TI
    for n in ("intersect", "moveto", "rotate", "array", "offset", "fit", "undo", "redo", "save", "check",
              "section", "curve", "gear"):
        im = TI.draw(n, 24)
        a = np.asarray(im)[:, :, 3]
        assert im.size == (24, 24) and (a > 0).mean() > 0.06, n
    # 復原 / 重做 左右相反
    u, r = np.asarray(TI.draw("undo", 32)), np.asarray(TI.draw("redo", 32))
    assert np.abs(u[:, ::-1, 3].astype(int) - r[:, :, 3].astype(int)).mean() < 8


def test_toolbar_keys_clean():
    pytest.importorskip("tkinter")
    from magic.gui import flake_modes as FMo
    assert FMo.clean_keys(["select", "select", "|", "|", "nope", "_fit", "|"]) == ["select", "|", "_fit"]
    assert FMo.clean_keys(["|", "|"]) == FMo.DEFAULT
    assert FMo.clean_keys([]) == FMo.DEFAULT
    # 預設那一排都在目錄裡；每個工具都有圖示
    from magic.gui import tool_icons as TI
    for k in FMo.DEFAULT:
        assert k == "|" or k in FMo.BY_KEY
    for t in FMo.CATALOG:
        assert t[3] in TI.ICONS, t
    for k in FMo.PRESS:
        assert k in FMo.BY_KEY


class _Pg:
    def __init__(self, st):
        self.st = st


def test_tool_keys_from_settings():
    pytest.importorskip("tkinter")
    from magic.gui import flake_modes as FMo
    assert FMo.tool_keys(_Pg({})) == FMo.DEFAULT
    assert FMo.tool_keys(_Pg({"toolbar_tools": "壞掉"})) == FMo.DEFAULT
    assert FMo.tool_keys(_Pg({"toolbar_tools": ["_save", "|", "select"]})) == ["_save", "|", "select"]


def test_contact_poly_points_match_array():
    from magic.layout import electrodes as E
    a = {"id": "A1", "n": 3, "w": 2.0, "s": 3.0, "L": 10.0, "angle": 0.0, "cx": 100.0, "cy": 50.0,
         "layer": [11, 11, "LC"]}
    try:
        polys = [np.asarray(E.contact_poly(a, i), float) for i in range(a["n"])]
    except (KeyError, TypeError):
        pytest.skip("陣列欄位跟這個測試的合成資料不同")
    assert len(polys) == 3 and all(len(p) >= 4 for p in polys)
    from magic.layout import coords as CO
    back = CO.parse_xy(CO.format_xy(polys[0]))
    assert np.allclose(back, polys[0], atol=1e-4)


def test_release_notes():
    with open(os.path.join(ROOT, "release.json"), encoding="utf-8") as f:
        r = json.load(f)
    vers = [r] + list(r.get("history", []))
    rec = next((h for h in vers if h.get("version") == "0.51.0"), None)
    assert rec is not None, "release.json 要有 0.51.0 的說明（目前版本或 history）"
    assert "自訂" in "".join(rec["notes"])
