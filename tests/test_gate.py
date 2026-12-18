"""v0.72.0：樣品的閘極與幾何（magic/fab/gate.py，純函式）。"""
import math

from magic.fab import gate as G


def _rec(**kw):
    rec = {"steps": [{"kind": "transfer", "params": {"layers": [["hBN", 20], ["TaS2", 5], ["hBN", 40]]}}]}
    rec.update(kw)
    return rec


def test_sio2_280():
    c, n = G.capacitance(280, 3.9)
    assert math.isclose(c, 12.33, rel_tol=1e-3)            # nF/cm²
    assert math.isclose(n, 7.70e10, rel_tol=2e-3)          # cm⁻²/V


def test_bad_inputs():
    assert G.capacitance(0, 3.9) == (None, None)
    assert G.capacitance(None, 3.9) == (None, None)
    assert G.capacitance(280, "x") == (None, None)


def test_top_hbn_from_transfer_then_afm():
    assert G.top_hbn_nm(_rec()) == 40
    r = _rec()
    r["steps"].append({"kind": "afm", "params": {"hbn_nm": 37.5}})
    assert G.top_hbn_nm(r) == 37.5                         # AFM 量的優先
    assert G.top_hbn_nm({}) is None


def test_settings_defaults_and_saved():
    g = G.settings(_rec())
    assert g["bg"]["t_nm"] == 280 and g["bg"]["material"] == "SiO2"
    assert g["tg"]["t_auto"] == 40 and g["tg"]["on"] is False
    g = G.settings(_rec(gate={"tg": {"on": True, "material": "Al2O3", "eps": 9, "t_nm": 30}, "w_um": 2, "l_um": 6,
                              "holder": "vertical"}))
    r = G.compute(g)
    assert r["tg"]["t"] == 30 and r["tg"]["t_src"] == "填的"
    assert math.isclose(r["squares"], 3.0) and r["perp"] == "z" and r["inplane"] == ("x", "y")


def test_top_gate_auto_thickness():
    g = G.settings(_rec(gate={"tg": {"on": True}}))
    r = G.compute(g)
    assert r["tg"]["t"] == 40 and r["tg"]["t_src"] == "頂層 hBN"
    rows = dict(G.summary_rows(g))
    assert "自動" in rows["頂閘"] and "nF/cm²" in rows["頂閘"]


def test_to_record_roundtrip():
    g = G.settings(_rec(gate={"w_um": 1.5, "holder": "parallel"}))
    out = G.to_record(g)
    assert "t_auto" not in out["tg"] and out["w_um"] == 1.5
    assert G.settings(_rec(gate=out))["holder"] == "parallel"


def test_field_axis():
    assert G.field_axis("parallel", "y") == "⊥"
    assert G.field_axis("parallel", "z") == "∥"
    assert G.field_axis("vertical", "Z") == "⊥"
    assert G.field_axis("", "z") == "" and G.field_axis("parallel", "") == ""


def test_axis_from_name():
    assert G.axis_from_name("S12_By_2K.dat") == "y"
    assert G.axis_from_name("MR_Hz.dat") == "z"
    assert G.axis_from_name("field_x.dat") == "x"
    assert G.axis_from_name("abc.dat") == ""


def test_eps_of():
    assert G.eps_of("al2o3") == 9.0 and G.eps_of("h BN") == 3.4 and G.eps_of("??") is None


def test_sci():
    assert G.sci(7.7e10) == "7.7×10¹⁰" and G.sci(None) == "—"
