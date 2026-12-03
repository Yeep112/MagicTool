"""v0.23.0：新增蝕刻紀錄先選「樣品種類」→「怎麼量」，只有必填的格子攤開（magic/etching/plans.py）。"""
import pytest

from magic.etching import methods as MT
from magic.etching import plans as PL
from magic.etching.model import EtchInput, EtchInputError, compute


def test_kinds_and_plans():
    assert list(PL.KINDS) == ["test", "stack"]
    assert set(PL.STACK_PLANS) == {"auto"} | set(MT.METHOD_FIELDS)
    for k, p in {**PL.TEST_PLANS, **PL.STACK_PLANS}.items():
        assert p["title"] and p["what"], k
    for k, p in PL.TEST_PLANS.items():
        if k != "custom":
            assert PL.test_plan_of(p["sio2"], p["mat"]) == k
    assert PL.test_plan_of("marker", "inside") == "custom"


def test_every_field_has_a_label():
    for k in ["steps"] + PL.TEST_MEASURE + PL.TEST_EXTRA + PL.STACK_MEASURE + PL.STACK_EXTRA + ["marker_delta"]:
        assert k in PL.LABELS, k
        assert PL.label(k)
    assert PL.symbol("marker_out", "test") == "H_m,out" and PL.symbol("marker_out", "stack") == "H_m"
    assert PL.label("mat_before", phase=True).endswith("（蝕刻前）")
    assert PL.label("mat_out", phase=True).endswith("（蝕刻後）")


@pytest.mark.parametrize("plan,req", [
    ("marker", ["steps", "mat_before", "mat_out", "marker_before", "marker_out"]),
    ("inside", ["steps", "mat_step"]),
    ("sio2_step", ["steps", "mat_before", "mat_out", "sio2_step"]),
    ("ellipsometer", ["steps", "mat_before", "mat_out", "sio2_before", "sio2_after"]),
])
def test_test_piece_required(plan, req):
    p = PL.TEST_PLANS[plan]
    f = PL.fields("test", plan, p["sio2"], p["mat"])
    assert f["req"] == req
    every = set(f["req"]) | set(f["opt"]) | set(f["other"])
    assert every == {"steps"} | set(PL.TEST_MEASURE), "每一格不是必填就是在選填裡"
    assert not set(f["req"]) & (set(f["opt"]) | set(f["other"]))


def test_test_piece_required_is_enough_to_compute():
    """必填都填了就算得出來；少任何一格就算不出來（或沒有 T 時只警告）。"""
    vals = dict(steps="30", mat_before="80", mat_out="45", marker_before="50", marker_out="53", mat_step="35",
                sio2_step="3", sio2_before="300", sio2_after="297")
    for plan, p in PL.TEST_PLANS.items():
        if plan == "custom":
            continue
        req = PL.fields("test", plan, p["sio2"], p["mat"])["req"]
        kw = {k: vals[k] for k in req}
        r = compute(EtchInput(sample_kind="test", sio2_method=p["sio2"], mat_method=p["mat"], **kw))
        assert r.r_mat is not None, plan
        for drop in req:
            k2 = {k: v for k, v in kw.items() if k != drop}
            if drop == "steps":                           # EtchInput 的蝕刻時間預設 30 s：清空才算缺
                k2["steps"] = ""
            with pytest.raises(EtchInputError):
                compute(EtchInput(sample_kind="test", sio2_method=p["sio2"], mat_method=p["mat"], **k2))
        assert PL.missing("test", kw, plan, p["sio2"], p["mat"]) == []
        assert PL.missing("test", {}, plan, p["sio2"], p["mat"]) == req


@pytest.mark.parametrize("key", list(MT.METHOD_FIELDS))
def test_stack_required(key):
    f = PL.fields("stack", key)
    assert f["req"][0] == "steps"
    assert set(f["req"][1:]) | set(f["opt"]) == set(MT.METHOD_FIELDS[key])
    assert set(f["opt"]) == set(MT.METHOD_OPTIONAL.get(key, []))
    assert set(f["req"]) | set(f["opt"]) | set(f["other"]) == {"steps"} | set(PL.STACK_MEASURE)


def test_stack_auto_shows_everything():
    f = PL.fields("stack", "auto")
    assert f["req"] == ["steps"] and f["main"] == PL.STACK_MEASURE and not f["other"]


def test_stack_required_is_enough_to_compute():
    """實際樣品：每個算法只填必填就能算（R4 另外要 r_SiO2 的來源，這裡給以前的紀錄）。"""
    base = dict(steps="45", bot_before="59.1", top_before="33.8", marker_before="50", bot_out="45.0", tot_out="78.8",
                marker_out="63.6", ph_before="351.5", pm_before="349.5", ph_after="329.7", pm_after="300.0",
                r_sio2_ref="0.30", r_resist_ref="1.1", res_step="5")
    for key in MT.METHOD_FIELDS:
        req = PL.fields("stack", key)["req"]
        kw = {k: base[k] for k in req}
        if key == "R4":
            kw["r_sio2_ref"] = "0.30"
        r = compute(EtchInput(sample_kind="stack", primary_method=key, **kw))
        assert r.stack.primary.key == key, (key, r.stack.primary.key)
