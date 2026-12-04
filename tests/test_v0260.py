"""v0.26.0：marker 誤差（重新擬合、箭頭放大）、要避開的東西分級（大小、離目標 flake 多遠）。只用合成資料。"""
import math

import numpy as np
import pytest

from magic.layout import autoalign as AA
from magic.layout import drc as DRC
from magic.layout import obstacles as OB
from magic.layout import project as P


def _circle(c, r, n=36):
    t = np.linspace(0, 2 * np.pi, n, endpoint=False)
    return np.c_[c[0] + r * np.cos(t), c[1] + r * np.sin(t)]


def _pairs(seed=1, n=8, bad=None, shift=3.0):
    rng = np.random.default_rng(seed)
    px = rng.uniform(0, 600, (n, 2))
    A = np.array([[0.40, 0.01, 100.0], [0.005, -0.41, 900.0]])
    um = px @ A[:, :2].T + A[:, 2]
    pairs = [{"px": p.tolist(), "um": q.tolist(), "on": True} for p, q in zip(px, um)]
    if bad is not None:
        pairs[bad]["um"][0] += shift
    return pairs, A


def test_fit_pairs_exclude_and_move():
    pairs, A = _pairs(bad=2)
    r = AA.fit_pairs(pairs)
    assert r["ok"] and r["n"] == 8 and r["rms"] > 0.3
    assert int(np.argmax(r["err"])) == 2                  # 壞的那一個誤差最大
    pairs[2]["on"] = False                                 # 排除 → 其他的幾乎沒有誤差，壞的還是算得出來
    r = AA.fit_pairs(pairs)
    assert r["n"] == 7 and r["rms"] < 1e-6 and r["err"][2] == pytest.approx(3.0, abs=1e-6)
    assert np.allclose(r["aff"].M, A, atol=1e-9)
    # 「拖曳修正」：把照片上量到的中心移到對的地方 → 誤差變 0
    pairs[2]["on"] = True
    pairs[2]["px"] = list(r["aff"].inverse()(np.array(pairs[2]["um"], float)))
    r = AA.fit_pairs(pairs)
    assert r["n"] == 8 and r["rms"] < 1e-6
    # 只剩 2 個：相似轉換；剩 1 個：不擬合，用原本的
    two = [dict(p, on=k < 2) for k, p in enumerate(pairs)]
    r2 = AA.fit_pairs(two)
    assert r2["ok"] and "相似" in r2["note"] and r2["n"] == 2
    one = [dict(p, on=k < 1) for k, p in enumerate(pairs)]
    r1 = AA.fit_pairs(one, fallback=r["aff"])
    assert not r1["ok"] and r1["aff"] is r["aff"] and len(r1["err"]) == len(pairs)


def test_arrow_gain_and_levels():
    # 最大誤差 0.2 µm、畫面 0.5 µm / pixel：40 px → ×100
    assert AA.arrow_gain([0.05, 0.2], 0.5) == 100
    assert AA.arrow_gain([0.0], 0.5) == 1
    assert AA.arrow_gain([float("nan"), 3.0], 0.5) == 5
    assert AA.err_level(0.1, 0.4) == "ok" and AA.err_level(0.8, 0.4) == "warn" and AA.err_level(1.3, 0.4) == "bad"


def test_obstacle_levels():
    tgt = _circle((0, 0), 10)
    small = _circle((30, 0), 0.8)                          # 約 2 µm²
    near = _circle((35, 0), 3)                             # 離邊 22 µm
    mid = _circle((80, 0), 3)                              # 離邊 67 µm
    big = _circle((90, 0), 9)                              # 約 250 µm²、離邊 71 µm
    far = _circle((300, 0), 9)
    lv = {k: OB.classify(v, tgt)["level"] for k, v in
          dict(small=small, near=near, mid=mid, big=big, far=far).items()}
    assert lv == {"small": "ignore", "near": "must", "mid": "soft", "big": "must", "far": "ignore"}, lv
    assert "太小" in OB.classify(small, tgt)["why"] and "太遠" in OB.classify(far, tgt)["why"]
    # 門檻可以改
    assert OB.classify(far, tgt, {"max_dist": 500})["level"] == "must"     # 很大、在 500 µm 內
    assert OB.classify(mid, tgt, {"near_dist": 70})["level"] == "must"
    assert OB.classify(small, tgt, {"min_area": 0.5})["level"] == "must"
    # 沒有目標 flake：只看大小
    assert OB.classify(mid, None)["level"] == "must" and OB.classify(small, None)["level"] == "ignore"
    # 手動指定優先
    flakes = [{"id": f"o{k}", "role": "other", "pts": v.tolist()} for k, v in enumerate((small, near, mid, big, far))]
    flakes[0]["avoid"] = "must"
    flakes[1]["avoid"] = "ignore"
    g, count = OB.grade_all(flakes + [{"id": "t", "role": "target", "pts": tgt.tolist()}], tgt)
    assert g["o0"]["level"] == "must" and g["o0"]["manual"] and g["o1"]["level"] == "ignore"
    assert count == {"must": 2, "soft": 1, "ignore": 2} and "t" not in g
    must, soft = OB.split(flakes, tgt)
    assert len(must) == 2 and len(soft) == 1
    assert OB.summary(count).startswith("必須避開 2")
    assert OB.params({"max_dist": "abc", "min_area": "-3"})["min_area"] == 0.0


def test_drc_skips_ignored_obstacles():
    d = P.new_design()
    tgt = _circle((5000, 5000), 10)
    d["flakes"] = [{"id": "t", "role": "target", "name": "g", "layer": [2, 0, "g"], "pts": tgt.tolist()},
                   {"id": "o", "role": "other", "name": "外面的 flake", "layer": [99, 0, ""],
                    "pts": _circle((5300, 5000), 2).tolist()}]          # 太遠 → 不用避開
    d["free"] = [{"id": "f1", "layer": [10, 0, "Au"], "pts": [[5290, 4990], [5310, 4990], [5310, 5010], [5290, 5010]]}]
    kinds = [i["kind"] for i in DRC.check(d)]
    assert "外面的 flake" not in kinds
    d["flakes"][1]["avoid"] = "must"
    assert "外面的 flake" in [i["kind"] for i in DRC.check(d)]
