"""v0.107.0：AFM / Flake / 樣品頁一句話說結論（core/plain_pages.py）、說明卡片的插圖（gui/help_art.py、help_pics.py）。"""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from magic.core import plain_pages as PP  # noqa: E402


def step(h, s=0.02, ok=True):
    return {"step": {"ok": ok, "h": h, "s_h": s}}


@pytest.mark.parametrize("t,want", [(20.02, "20 nm 厚。如果是 hBN，大約 60 層"), (3.4, "3.4 nm 厚。如果是 hBN，大約 10 層"),
                                    (0.7, "要用 Raman 確認"), (450.0, "高低差大約 450 nm")])
def test_afm_thickness(t, want):
    assert want in PP.afm("line", step(t), t)[0]


def test_afm_says_when_it_cannot_tell():
    assert "看不出來" in PP.afm("line", step(0.5, s=0.4), 0.5)[0]                # 比雜訊的 3 倍小
    assert "看不出來" in PP.afm("line", step(0.1), 0.1)[0]                       # 不到一層
    assert "看不出厚度" in PP.afm("boxes", {"boxes": {"ok": False}}, None)[0]
    assert "先不要用" in PP.afm("line", step(20), 22, pair=(20.0, 24.0))[0]       # 來回差很多
    assert "先不要用" not in PP.afm("line", step(20), 20, pair=(20.0, 20.3))[0]
    assert PP.afm("line", {}, None) == ("", "")
    assert PP.afm("line", step(20), 20, unit="V")[0] == ""                       # 不是高度的影像：不講厚度
    multi = dict(step(5.0), multi_h=[3.0, 5.0, 7.0])                              # 幾條平行線差很多：雜訊照散布算
    assert PP.step_noise(multi) == pytest.approx(6.0)
    assert "看不出來" in PP.afm("line", multi, 5.0)[0]


def test_afm_map_and_rough():
    mp = {"map": {"ok": True, "mean": 20, "p5": 19.5, "p95": 20.5}}
    assert "差不多一樣厚" in PP.afm("map", mp, 20)[0]
    mp["map"].update(p5=12, p95=28)
    assert "不均勻" in PP.afm("map", mp, 20)[0] and "12 到 28 nm" in PP.afm("map", mp, 20)[0]
    r = {"rough": {"n": 10, "Sq": 0.2}, "grains": {"ok": True, "n": 3}}
    assert "很平" in PP.afm("rough", r)[0] and "3 個突起" in PP.afm("rough", r)[0]
    r["rough"]["Sq"] = 5
    assert "可能有殘膠" in PP.afm("rough", r)[0]


@pytest.mark.parametrize("h,want", [(20.0, "20 nm 厚"), (5.0, "5.0 nm 厚"), (0.0, "看不出")])
def test_afm_from_a_real_measurement(h, want):
    """合成影像（h nm 高的方塊＋雜訊）從頭量到尾：句子裡的數字要對；沒有東西的時候要說看不出來。"""
    import numpy as np
    from magic.afm import measure as M
    for seed in range(5):
        z = np.random.default_rng(seed).normal(0, 0.15, (128, 128))
        z[40:90, 40:90] += h
        d, v = M.profile(z, (10, 64), (118, 64), width=5, dx=0.1, dy=0.1)[:2]
        st = M.profile_step(d, v)
        s = PP.afm("line", {"step": st}, abs(st["h"]) if st.get("ok") else None)[0]
        assert want in s, (seed, h, st.get("h"), st.get("s_h"), s)


def test_flake_sentences():
    F = PP.flake
    assert "從第 1 步開始" in F([False] * 5)[0]
    assert "還沒有畫電極" in F([True, True, True, False, False])[0]
    d = [True, True, True, True, False]
    assert "都接到外面了。還沒檢查" in F(d, 4, 4)[0]
    assert "還有 2 條沒有接到外面" in F(d, 4, 2)[0]
    assert "可以匯出" in F(d, 4, 4, issues=[])[0]
    assert "可以匯出" not in F(d, 4, 0, issues=[])[0]                            # 線沒接好：不說可以匯出
    assert "2 個一定要改" in F(d, 4, 4, issues=[{"level": "error"}] * 2 + [{"level": "warn"}])[0]
    assert "1 個提醒" in F(d, 4, 4, issues=[{"level": "warn"}])[0]
    assert "沒有對準" in F(d, 4, 4, photo=2, issues=[])[0]                       # 對位有錯：先講這個


def test_sample_sentences():
    from magic.fab import steps as K
    rec = {"steps": [{"kind": "transfer", "date": "2025-04-01"}, {"kind": "contact", "n": 2, "date": "2025-04-15"}, {"kind": "afm"}]}
    assert PP.sample(rec, K.step_name)[0] == "做到「AFM」，一共 3 步。"            # 沒寫日期也照時間軸最下面那一步
    rec["steps"].pop()
    assert "「Contact #2」（2025/04/15）" in PP.sample(rec, K.step_name)[0]
    rec["status"] = {"state": "hold", "reason": "等機台", "next": "鍍膜"}
    s = PP.sample(rec, K.step_name)[0]
    assert "先放著" in s and "等機台" in s and "接下來：鍍膜" in s
    rec["status"] = {"state": "measured"}
    rec["results"] = {"r_ohm": 1500, "tc_k": 7.2}
    s = PP.sample(rec, K.step_name)[0]
    assert "量完了" in s and "1500 Ω" in s and "7.2 K" in s
    assert "還沒有任何步驟" in PP.sample({})[0]


def test_pictures_scale_and_contrast():
    """插圖：100% / 125% / 150% 都是同一張放大；字和底下的顏色分得開；沒有人自己寫死主色以外的底。"""
    from magic.gui import help_art as HA
    from magic.gui import help_cards as H
    seen = set()
    for _k, (_t, cards) in H.HELP.items():
        for title, _x, draw in cards:
            if draw in seen:
                continue
            seen.add(draw)
            ink = HA.Ink("#0c7ea2", 1.0)
            draw(ink, HA.W, HA.H, "#0c7ea2")
            im, ts = ink.finish("#ffffff")
            assert im.size == (220, 110) and im.getcolors(200000), title
            for x, y, text, *_ in ts:
                assert -1 <= x <= 221 and -1 <= y <= 111 and text, (title, text)
    assert len(seen) >= 60
    d = H.P._hc2
    assert HA.render(d, "#0c7ea2", "#ffffff", 1.5)[0].size == (330, 165)
    assert HA.contrast("#ffffff", "#000000") == pytest.approx(21, abs=.1)


def test_pages_use_the_same_band():
    from magic.gui.afm_page import AfmPage
    from magic.gui.flake_page import FlakePage
    from magic.gui.plain_band import PlainBand
    from magic.gui.samples_page import SamplePage
    for c in (AfmPage, FlakePage, SamplePage):
        assert issubclass(c, PlainBand) and c.KEY in ("AFM", "Flake", "Samples")
