"""v0.53：KLayout 式的尺（九種）、尺規輸出、版本說明（合成資料）。"""
import json
import math
from pathlib import Path

import numpy as np
import pytest

from magic.layout import project as P
from magic.layout import rulers as RU

ROOT = Path(__file__).resolve().parents[1]


def test_kinds_follow_klayout_menu():
    keys = [k for k, _ in RU.KINDS]
    assert keys == ["line", "poly", "cross", "gap", "edge", "angle", "radius", "ellipse", "box"]
    assert set(RU.HELP) == set(keys)
    assert RU.CLICKS["radius"] == 3 and RU.CLICKS["box"] == 2 and RU.CLICKS["cross"] == 1


def test_circle_through_three_points():
    c, r = RU.circle3((5, 0), (0, 5), (-5, 0))
    assert np.allclose(c, (0, 0), atol=1e-9) and abs(r - 5) < 1e-9
    assert RU.circle3((0, 0), (1, 1), (2, 2)) is None            # 一直線：沒有圓
    arc = RU.arc3((5, 0), (0, 5), (-5, 0))
    assert np.allclose(arc[0], (5, 0)) and np.allclose(arc[-1], (-5, 0))
    assert all(abs(math.hypot(*q) - 5) < 1e-9 for q in arc)
    assert max(q[1] for q in arc) > 4.9, "要經過中間那一點（上半圓）"
    arc2 = RU.arc3((5, 0), (0, -5), (-5, 0))                    # 換成下半圓
    assert min(q[1] for q in arc2) < -4.9


def test_values_and_labels():
    assert abs(RU.values("box", [(0, 0), (3, 4)])["area"] - 12) < 1e-12
    assert "W 3.000" in RU.label("box", [(0, 0), (3, 4)])
    e = RU.values("ellipse", [(0, 0), (4, 2)])
    assert abs(e["area"] - math.pi * 2) < 1e-12
    assert RU.label("cross", [(1.5, -2)]).startswith("x 1.500")
    assert RU.label("radius", [(5, 0), (0, 5), (-5, 0)]).startswith("R = 5.000")
    p = RU.values("poly", [(0, 0), (3, 4), (3, 10)])
    assert p["segs"] == [5.0, 6.0] and p["total"] == 11.0
    assert abs(RU.values("angle", [(1, 0), (0, 0), (0, 1)])["deg"] - 90) < 1e-9
    assert RU.label_ascii("box", [(0, 0), (3, 4)]).isascii()
    for k in ("cross", "angle", "poly", "radius", "ellipse", "box"):
        pts = {"cross": [(1, 1)], "angle": [(1, 0), (0, 0), (0, 1)], "poly": [(0, 0), (1, 1), (2, 0)],
               "radius": [(5, 0), (0, 5), (-5, 0)]}.get(k, [(0, 0), (2, 3)])
        assert RU.label_ascii(k, pts).isascii(), k
        assert RU.outline(k, pts, arm=1.0), k


def test_parse_old_and_new():
    assert RU.parse([[0, 0], [1, 2]]) == ("line", [(0.0, 0.0), (1.0, 2.0)])
    assert RU.parse({"kind": "box", "pts": [[0, 0], [1, 1]]})[0] == "box"


def test_nearest_edge():
    sq = np.array([[0, 0], [10, 0], [10, 5], [0, 5]], float)
    assert RU.nearest_edge([sq], 5, 0.3, 1.0) == ((0.0, 0.0), (10.0, 0.0))
    assert RU.nearest_edge([sq], 5, 2.5, 1.0) is None


def test_ruler_export_each_kind():
    d = {"rulers": [[[0, 0], [10, 0]],
                    {"kind": "angle", "pts": [[1, 0], [0, 0], [0, 1]]},
                    {"kind": "poly", "pts": [[0, 0], [3, 4], [3, 10]]},
                    {"kind": "box", "pts": [[0, 0], [3, 4]]},
                    {"kind": "cross", "pts": [[2, 2]]},
                    {"kind": "radius", "pts": [[5, 0], [0, 5], [-5, 0]]},
                    {"kind": "ellipse", "pts": [[0, 0], [4, 2]]}]}
    shapes, texts = P.ruler_shapes(d)
    assert texts[0][2] == "10.000 um", "舊的尺照舊輸出"
    poly = next(s for s in shapes if len(s.pts) == 3 and np.allclose(s.pts[0], (0, 0)) and np.allclose(s.pts[1], (3, 4)))
    assert np.allclose(poly.pts[-1], (3, 10)), "多段尺要整條輸出（以前只有第一段）"
    assert any(t[2] == "total 11.000 um" for t in texts)
    assert any(t[2].startswith("R 5.000") for t in texts)
    assert all(t[2].isascii() for t in texts), "匯出的文字只用 ASCII"
    assert len(texts) == 7


def test_release_notes():
    r0 = json.loads((ROOT / "release.json").read_text(encoding="utf-8"))
    rel = next((v for v in [r0] + list(r0.get("history", [])) if v.get("version") == "0.53.0"), None)
    assert rel is not None, "release.json 要有 0.53.0 的說明（目前版本或 history）"
    txt = " ".join(rel["notes"])
    assert "範本形狀" in txt and "移動距離" in txt and "KLayout" in txt and "座標" in txt and "組合方式" in txt
    assert any(h.get("version") == "0.52.0" for h in r0["history"])


def test_new_ui_has_tips():
    pytest.importorskip("tkinter")
    from magic.gui import guide as G
    for lab in ("↦ 移動距離…", "▾ 尺的種類", "⧉ 複製座標"):
        assert G.lookup(lab, ["Flake"])[0], lab
    for scope, labs in (("MoveByDialog", ("✓ 套用", "套用，繼續移", "取消")),
                        ("ShapePropsDialog", ("✓ 確定", "⧉ 複製座標", "取消"))):
        for lab in labs:
            assert lab in G.TIPS[scope], (scope, lab)
    assert "0.53.0" in G.NEW


def test_combine_modes():
    from magic.layout import boolean as B
    from magic.layout import combine as C
    from magic.layout import geom
    a = geom.rect(0, 0, 10, 10)
    far = geom.rect(100, 0, 10, 10)
    new = geom.rect(5, 0, 10, 4)
    assert C.combine(new, [a, far], "add") == ([], [], True)
    hit, res, keep = C.combine(new, [a, far], "merge")
    assert hit == [0] and not keep and abs(B.area(res) - 120) < 1e-6, "合併：碰到的那一個合成一塊，遠的不動"
    hit, res, keep = C.combine(new, [a, far], "erase")
    assert hit == [0] and abs(B.area(res) - 80) < 1e-6 and not keep
    hit, res, keep = C.combine(new, [a, far], "mask")
    assert hit == [0] and abs(B.area(res) - 20) < 1e-6
    hit, res, keep = C.combine(new, [a, far], "diff")
    assert hit == [0] and abs(B.area(res) - 100) < 1e-6
    assert C.combine(geom.rect(10, 0, 10, 10), [a], "merge")[0] == [0], "剛好貼著也合併"
    L = np.array([[0, 0], [10, 0], [10, 1], [1, 1], [1, 10], [0, 10]], float)
    assert C.combine(geom.rect(6, 6, 4, 4), [L], "mask")[0] == [], "外框重疊但沒有真的碰到：遮罩不能把它刪掉"
    assert C.combine(far, [a], "merge") == ([], [], True), "合併沒碰到：照樣加上"
    assert C.combine(far, [a], "erase")[2] is False, "擦掉沒碰到：畫的不留"


def test_combine_toolbar_default():
    pytest.importorskip("tkinter")
    from magic.gui import flake_modes as FMo
    from magic.gui import tool_icons as TI
    assert "_combine" in FMo.DEFAULT and "_union" not in FMo.DEFAULT, "工具列預設：合併 / 相減整合成組合方式"
    assert "_union" in FMo.BY_KEY and "_subtract" in FMo.BY_KEY, "自訂工具列還是可以加回來"
    for icon in FMo.COMBINE_ICON.values():
        assert icon in TI.ICONS


def test_selftest_background_mode(monkeypatch):
    from magic import selftest as ST
    monkeypatch.delenv("MAGIC_SELFTEST_BG", raising=False)
    assert not ST._bg()
    monkeypatch.setenv("MAGIC_SELFTEST_BG", "1")
    assert ST._bg()
    b = ST._cpu_busy(0.05)
    assert b is None or 0.0 <= b <= 1.0
    src = (ROOT / "magic" / "updater.py").read_text(encoding="utf-8")
    assert 'MAGIC_SELFTEST_BG' in src, "收更新 / 發佈跑的自我測試要用背景模式"
