"""v0.22.0：每個量的物理意義 / 為什麼要它、R1b 和 R1t 差太多（graphene 擋了一下）、開口寬度（RIE lag、探針伸不到底）。
全部是程式產生的數字。"""
import pandas as pd
import pytest

from magic.etching import methods as MT
from magic.etching.model import EtchInput, compute

# 真值：d_h = 27.7 nm、d_S = 13.6 nm、t = 45 s（和 selftest 同一組合成數字）
BASE = dict(sample_kind="stack", steps="45", bot_before="59.1", top_before="33.8", marker_before="50",
            bot_out="45.0", tot_out="78.8", marker_out="63.6", ph_before="351.5", pm_before="349.5",
            ph_after="329.7", pm_after="300.0", r_sio2_ref="0.30, 0.31, 0.2967", r_resist_ref="1.1")


def stack(**kw):
    return compute(EtchInput(**{**BASE, **kw})).stack


def outs(d_bot, d_tot, d_s=13.6):
    """只有 bottom 的地方吃了 d_bot、整疊吃了 d_tot 時，蝕刻後量到的 H_bot、H_tot。"""
    return dict(bot_out=f"{59.1 - d_bot + d_s:.3f}", tot_out=f"{59.1 + 33.8 - d_tot + d_s:.3f}")


# ---------------------------------------------------------------------------------------------- 參數卡
@pytest.mark.parametrize("key", MT.AUTO_ORDER)
def test_param_cards_cover_every_field(key):
    cards = MT.param_cards(key)
    keys = [c["key"] for c in cards]
    assert keys == MT.METHOD_FIELDS[key] + ["t"]
    for c in cards:
        assert c["meaning"] and c["why"], c
        assert c["optional"] == (c["key"] in MT.METHOD_OPTIONAL.get(key, []))
        if c["key"] in MT.FIELDS:
            assert c["arrow"] == MT.FIELDS[c["key"]][3] and c["sym"] == MT.FIELDS[c["key"]][0]
        else:
            assert c["arrow"] is None
    with_delta = [c["key"] for c in MT.param_cards(key, delta=True)]
    assert ("marker_delta" in with_delta) == (key in MT.USES_MARKER)


def test_why_is_specific_to_the_method():
    """同一個量在不同算法裡「為什麼要它」不一樣：T_m 在 R1 是基準尺、在 R4 是拿來算 r_SiO2。"""
    r1 = next(c for c in MT.param_cards("R1b") if c["key"] == "marker_before")
    r4 = next(c for c in MT.param_cards("R4") if c["key"] == "marker_before")
    assert "基準" in r1["why"] and "r_SiO2" in r4["why"] and r1["meaning"] == r4["meaning"]
    t_top = next(c for c in MT.param_cards("R1t") if c["key"] == "top_before")
    assert "T_tot = T_bot + T_top" in t_top["why"]


@pytest.mark.parametrize("sm,mm,want", [
    ("afm_step", "outside", ["mat_before", "mat_out", "sio2_step", "t"]),
    ("ellipsometer", "outside", ["mat_before", "mat_out", "sio2_before", "sio2_after", "t"]),
    ("marker", "inside", ["mat_step", "mat_before", "marker_before", "marker_out", "marker_after_own", "t"]),
    ("none", "inside", ["mat_step", "mat_before", "t"]),
])
def test_param_cards_test_piece(sm, mm, want):
    cards = MT.param_cards_test(sm, mm)
    assert [c["key"] for c in cards] == want
    assert all(c["meaning"] and c["why"] for c in cards)
    if mm == "inside":                                    # 圖案內台階：SiO2 只拿來算選擇比（選填）
        assert all(c["optional"] for c in cards if c["key"] not in ("mat_step", "t"))


def test_blocks_carry_params_and_values():
    st = stack()
    b = st.block("R1b")
    assert [c["key"] for c in b.params] == MT.METHOD_FIELDS["R1b"] + ["t"]
    vals = {c["key"]: MT.card_value(c, st) for c in b.params}
    assert vals["bot_before"].startswith("59.10") and vals["t"] == "45 s"
    r3 = st.block("R3b")
    ref = next(c for c in r3.params if c["key"] == "r_sio2_ref")
    assert MT.card_value(ref, st).startswith("0.3")
    st2 = stack(marker_mode="delta", marker_delta="-3")
    dm = next(c for c in st2.block("R1b").params if c["key"] == "marker_delta")
    assert MT.card_value(dm, st2) == "-3.00 nm"
    assert "marker_delta" not in [c["key"] for c in st2.block("R3b").params]   # R3 不用 marker
    txt = st.text("hBN", expanded=True, params=True)
    assert "每個量的物理意義、為什麼要它" in txt and "為什麼要它：marker 是金屬" in txt
    assert "為什麼要它" not in st.text("hBN", expanded=True)                     # 精靈下面的算式不變


def test_test_piece_block_params():
    r = compute(EtchInput(sample_kind="test", steps="30", mat_method="inside", sio2_method="afm_step",
                          mat_step="12", mat_before="40", sio2_step="6"))
    b = r.stack.primary
    assert [c["key"] for c in b.params] == ["mat_step", "mat_before", "sio2_step", "t"]
    assert MT.card_value(b.params[0], r.stack).startswith("12.00") and MT.card_value(b.params[-1], r.stack) == "30 s"


# ---------------------------------------------------------------------------------------------- R1b vs R1t
def test_same_depth_no_warning():
    st = stack()
    assert any(ok and "R1b 和 R1t" in s for ok, s in st.checks)
    assert not any("graphene" in w for w in st.warnings)


def test_graphene_delay():
    """整疊那邊少吃 5.5 nm、而且已經吃到 graphene 的深度 → graphene 可能擋了一下，延遲 ≈ 5.5 / r。"""
    st = stack(**outs(40.0, 34.5), ph_after="340")
    b1, b2 = st.block("R1b"), st.block("R1t")
    assert b1.d == pytest.approx(40.0) and b2.d == pytest.approx(34.5)
    w = next(w for w in st.warnings if "graphene 可能擋了一下" in w)
    assert "R1b 和 R1t 差 +5.50 nm" in w and "R1b" in w
    assert st.graphene_delay == pytest.approx(5.5 / (40.0 / 45))
    assert f"晚了 {5.5 / (40.0 / 45):.0f} 秒" in w
    assert any("graphene 可能擋了一下" in x for x in b2.warnings)
    assert any("graphene 可能擋了一下" in x for x in st.block("R3t").warnings)
    assert not any("graphene" in x for x in b1.warnings)
    assert any((not ok) and "R1b 和 R1t" in s for ok, s in st.checks)


def test_not_yet_at_graphene():
    st = stack(**outs(20.0, 14.0), ph_after="320")
    w = next(w for w in st.warnings if w.startswith("R1b 和 R1t"))
    assert "還沒吃到 graphene" in w and "不是 graphene" in w and st.graphene_delay is None


def test_stack_etched_more():
    st = stack(**outs(20.0, 26.0), ph_after="320")
    w = next(w for w in st.warnings if w.startswith("R1b 和 R1t"))
    assert "反而多吃了 6.0 nm" in w and "吃穿" in w


def test_graphene_check_without_marker():
    """沒有 marker：H_tot − H_bot − T_top 還是比得出來（d_S 一樣會消掉）。"""
    st = stack(**outs(40.0, 34.5), marker_before="", marker_out="", ph_after="", pm_after="", ph_before="",
               pm_before="")
    assert st.block("R1b").ok is False
    w = next(w for w in st.warnings if "H_tot − H_bot" in w)
    assert "graphene 可能擋了一下" in w                    # R3b 給了 bottom 被吃的深度


def test_bottom_through_is_not_compared():
    st = stack(**outs(70.0, 60.0), ph_after="370")
    assert st.block("R1b").lower_bound
    assert any("只有 bottom 的地方已經吃穿" in w for w in st.warnings)
    assert not any("graphene 可能擋了一下" in w for w in st.warnings)


# ---------------------------------------------------------------------------------------------- 開口寬度
@pytest.mark.parametrize("text,nm", [("3 um", 3000), ("3µm", 3000), ("0.6 μm", 600), ("600 nm", 600), ("600", 600),
                                     ("3", 3000), ("", None), ("abc", None), ("0", None)])
def test_parse_width(text, nm):
    assert MT.parse_width_nm(text) == (pytest.approx(nm) if nm else None)


def test_narrow_opening_rie_lag():
    st = stack(meas_width="600 nm", ref_width="20 um")
    w = next(w for w in st.warnings if "RIE lag" in w)
    assert "窄 33 倍" in w and "R3" in w and "R2" in w
    assert any((not ok) and "窄了 33 倍" in s for ok, s in st.checks)
    st2 = stack(meas_width="3 um", ref_width="5 um")
    assert not any("RIE lag" in w for w in st2.warnings)
    assert any(ok and "寬度差不多" in s for ok, s in st2.checks)


def test_tip_reach():
    """探針側壁 20°：碰得到底的寬度 = w − 2·D·tan20°，D = P_h + H_tot（光阻頂 → 地板）。"""
    import math
    D = 329.7 + 78.8
    flat = 400 - 2 * D * math.tan(math.radians(20))
    st = stack(meas_width="400 nm")
    w = next(w for w in st.warnings if "平坦區" in w)
    assert f"約 {flat:.0f} nm" in w
    st2 = stack(meas_width="250 nm")
    assert any("探針可能伸不到底" in w for w in st2.warnings)
    st3 = stack(meas_width="3 um")
    assert any(ok and "探針碰得到底的寬度約" in s for ok, s in st3.checks)
    assert not any("探針" in w for w in st3.warnings)
    st4 = stack(meas_width="what")
    assert any("看不懂" in w for w in st4.warnings)


def test_reference_widths():
    inp = EtchInput(**BASE, instrument="RIE", rf_power="58", gases=[("CHF3", "40"), ("O2", "4")])
    rows = []
    for rs, lw in ((0.30, 20000), (0.31, 10000), (0.29, None)):
        rows.append({"Method": "RIE", "Gas 1": "CHF3", "Flow 1 (sccm)": 40, "Gas 2": "O2", "Flow 2 (sccm)": 4,
                     "ICP power (W)": None, "RF power (W)": 58, "R_SiO2(nm/sec)": rs, "Line width (nm)": lw})
    rows.append({"Method": "RIE", "Gas 1": "SF6", "Flow 1 (sccm)": 40, "RF power (W)": 58, "R_SiO2(nm/sec)": 0.9,
                 "Line width (nm)": 500})
    ref = MT.reference_rates(pd.DataFrame(rows), inp)
    assert ref["sio2"] == [0.30, 0.31, 0.29] and sorted(ref["width"]) == [10000, 20000]
    assert MT.width_text(ref["width"]) == "15 um" and MT.width_text([800]) == "800 nm" and MT.width_text([]) == ""
