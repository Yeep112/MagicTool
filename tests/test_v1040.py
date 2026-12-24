"""v0.104.0：看資料建議分析、固定溫度的檔不算假的 Tc、圖上的字英文、畫不出來時說原因。"""
import os

import numpy as np
import pytest
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from matplotlib.text import Text

from magic.core import figlang as L
from magic.core.registry import find
from magic.core.suggest import for_dataset, steady_T
from magic.readers import load
from magic.runner import list_analyses, run
from magic.testdata import write_all


@pytest.fixture(scope="module")
def demo(tmp_path_factory):
    d = tmp_path_factory.mktemp("demo")
    write_all(str(d))
    return d


# 每個範例檔該建議什麼；None = 看不出來就不要猜（猜錯比不猜糟）
WANT = {
    "PPMS/synthetic_300K_2K_300K.dat": "R–T 與 Tc", "PPMS/synthetic_xHall_RH_2K.dat": "R–H：磁阻與 Hall",
    "PPMS/synthetic_xHc2_RT_fields.dat": "Hc2(T) 相圖與 GL 擬合", "PPMS/synthetic_xBKT_IV.dat": None,
    "SQUID/synthetic_In_MT_ZFC_FC.dat": "M–T 與 Tc", "SQUID/synthetic_In_MH_2K.dat": "M–H 迴線", "SQUID/synthetic_Si_substrate_bg.dat": None,
    "Raman/synthetic_monolayer.txt": "石墨烯 G / 2D 峰", "Raman/synthetic_line_scan.wdf": "線掃描 / 序列（色圖）",
    "Raman/synthetic_map_graphene.txt": ("Raman mapping（分布圖）", "石墨烯 / 石墨"), "Raman/synthetic_map_MoS2_long.csv": ("Raman mapping（分布圖）", "MoS₂"),
    "Raman/synthetic_tmd_MoS2_1L.txt": ("材料峰分析（選材料）", "MoS₂"), "Raman/synthetic_tmd_MoSe2_2L.txt": ("材料峰分析（選材料）", "MoSe₂"),
    "Raman/synthetic_tmd_NbSe2.txt": ("材料峰分析（選材料）", "NbSe₂（2H）"), "Raman/synthetic_pol_BP_000deg.txt": ("材料峰分析（選材料）", "黑磷（BP）"),
}


@pytest.mark.parametrize("rel", list(WANT))
def test_suggest(demo, rel):
    inst = rel.split("/")[0]
    s = for_dataset(load(str(demo / rel)), inst)
    want = WANT[rel]
    if want is None:
        assert s is None, s
        return
    name, mat = want if isinstance(want, tuple) else (want, None)
    assert s["analysis"] == name and find(inst, name) is not None and s["why"]
    assert mat is None or s["params"] == {"material": mat}


def test_every_demo_material_is_right_or_not_guessed(demo):
    for f in sorted((demo / "Raman").glob("synthetic_tmd_*")):
        s = for_dataset(load(str(f)), "Raman")
        mat = f.stem.split("_")[2].replace("2", "₂")
        assert s is None or s["params"]["material"].startswith(mat), (f.name, s)


def test_steady_temperature():
    rng = np.random.default_rng(1)
    assert steady_T(2 + rng.normal(0, 0.003, 500))[0] and steady_T(300 + rng.normal(0, 0.1, 500))[0]
    for T in (np.linspace(1.8, 2.2, 300), np.linspace(0.05, 0.12, 200), np.linspace(295, 300, 200)):   # 真的在掃溫度（包括很窄的）
        assert not steady_T(T)[0]


def test_no_fake_tc_from_a_field_sweep(demo):
    """以前：固定 2 K 掃磁場的 Hall 檔，用「R–T 與 Tc」會從控溫的抖動算出「Tc = 2 K」。"""
    fig, res = run("PPMS", "R–T 與 Tc", [str(demo / "PPMS/synthetic_xHall_RH_2K.dat")])
    assert not res.card and not fig.axes and "R–H" in res.text
    assert not np.isfinite(res.tables["Tc"].filter(like="Tc").to_numpy(float)).any()
    fig, res = run("SQUID", "M–T 與 Tc", [str(demo / "SQUID/synthetic_In_MH_2K.dat")])
    assert not res.card and "M–H" in res.text
    # 和正常的檔一起選：正常的照算
    _f, res = run("PPMS", "R–T 與 Tc", [str(demo / "PPMS/synthetic_xHall_RH_2K.dat"), str(demo / "PPMS/synthetic_300K_2K_300K.dat")])
    assert len(res.card) >= 2 and all("Hall" not in c[0] for c in res.card)


def test_says_why_instead_of_empty_axes(demo):
    fig, res = run("Raman", "Raman mapping（分布圖）", [str(demo / "Raman/synthetic_map_MoS2_long.csv")])
    assert not fig.axes and "改成 MoS₂" in res.text
    fig, res = run("SQUID", "超導體積分率（ZFC / FC）", [str(demo / "SQUID/synthetic_In_MT_ZFC_FC.dat")])
    assert not fig.axes and "長、寬、高" in res.text


@pytest.mark.parametrize("size", [(5.2, 2.6), (9.0, 5.0)])
def test_hc2_legend_clear_of_curves(demo, size):
    fig = Figure(figsize=size, layout="constrained")
    cv = FigureCanvasAgg(fig)
    run("PPMS", "Hc2(T) 相圖與 GL 擬合", [str(demo / "PPMS/synthetic_xHc2_RT_fields.dat")], fig=fig)
    cv.draw()
    ax = fig.axes[0]
    box = ax.get_legend().get_window_extent(cv.get_renderer())
    top = max(ax.transData.transform(np.column_stack(ln.get_data()))[:, 1].max() for ln in ax.lines)
    assert top <= box.y0 + 2, (top, box.y0)


# ------------------------------------------------------------------ 圖上的字
def _files(d, inst):
    return [str(p) for p in sorted((d / inst).glob("*")) if p.suffix in (".dat", ".txt", ".wdf", ".csv")]


@pytest.mark.parametrize("inst", ["PPMS", "SQUID", "Raman", "Etching"])
def test_english_figures_have_no_chinese(demo, inst):
    """每個分析、每個選項畫一次（一個代表檔），換成英文以後不能還有中文。新的分析忘了加字會在這裡沒過。"""
    left = {}
    pick = {"PPMS": ("300K", "Hall", "Hc2", "BKT_IV"), "SQUID": ("ZFC", "MH", "flake_on"), "Raman": ("monolayer", "map_gra", "line", "MoS2_1L"),
            "Etching": ("",)}[inst]
    for key in pick:
        f = next(x for x in _files(demo, inst) if key in os.path.basename(x))
        for name in list_analyses(inst):
            a = find(inst, name)
            todo = [{}] + [{p.key: c} for p in a.params if p.choices and p.key not in ("cmap", "material", "laser") for c in p.choices[1:]]
            for kw in todo:
                try:
                    fig, _r = run(inst, name, [f], **kw)
                except (ValueError, KeyError):
                    continue
                L.apply(fig, "English", protect=[os.path.splitext(os.path.basename(f))[0]])
                for t in fig.findobj(Text):
                    if L.CJK.search(t.get_text()):
                        left.setdefault(t.get_text(), (name, kw))
    assert not left, left


def test_language_goes_back_and_keeps_own_words(demo):
    fig, _r = run("PPMS", "R–T 與 Tc", [str(demo / "PPMS/synthetic_300K_2K_300K.dat")])
    texts = lambda: [t.get_text() for t in fig.findobj(Text)]                                   # noqa: E731
    before = texts()
    fig.suptitle("我自己打的標題：原始")
    try:
        L.set_lang("English")
        L.sync(fig, keep=["我自己打的標題：原始"])
        en = texts()
        assert "Full curve (yellow = analysis range)" in en and "我自己打的標題：原始" in en
        L.set_lang("中文")
        L.sync(fig)
        assert [t for t in texts() if t != "我自己打的標題：原始"] == before
    finally:
        L.set_lang("中文")
    assert L.tr("基板樣品：原始", protect=["基板樣品"]) == "基板樣品: raw", "檔名是中文時不能翻"


def test_run_in_english(demo):
    fig, _r = run("Raman", "石墨烯 G / 2D 峰", [str(demo / "Raman/synthetic_monolayer.txt")], fig_lang="en")
    assert not any(L.CJK.search(t.get_text()) for t in fig.findobj(Text))


def test_finder_groups_have_real_names():
    from magic.gui import guide as G
    assert not [k for k in G.TIPS if k not in G.DIALOG_OPEN and k not in G.PAGE_NAMES
                and k not in ("*", "OMSlot", "NotesDialog", "HelpCard", "FigTools")]
