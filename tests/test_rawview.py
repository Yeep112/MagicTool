"""原始 / 修正後：每個會修改原始資料的分析，「顯示原始」開關和存圖的三種選擇都畫得出來、畫的東西對。全部是合成資料。"""
import matplotlib

matplotlib.use("Agg")
import pytest  # noqa: E402
from matplotlib.backends.backend_agg import FigureCanvasAgg  # noqa: E402
from matplotlib.figure import Figure  # noqa: E402

from magic import runner  # noqa: E402
from magic import testdata as TD  # noqa: E402
from magic.core import rawview as RV  # noqa: E402
from magic.core.registry import load_analyses  # noqa: E402


@pytest.fixture(scope="module")
def paths(tmp_path_factory):
    return TD.write_all(str(tmp_path_factory.mktemp("raw")))


def _run(inst, name, files, **kw):
    fig = Figure(figsize=(10, 6))
    FigureCanvasAgg(fig)
    _, res = runner.run(inst, name, files, fig=fig, **kw)
    fig.canvas.draw()                                     # 畫得出來（不會在存圖時才出錯）
    return fig, res


def _labels(fig):
    return [ln.get_label() for ax in fig.axes for ln in ax.lines]


def _ylabels(fig):
    return [ax.get_ylabel() for ax in fig.axes if ax.get_ylabel()]


def test_view_helper():
    assert RV.view({}) == RV.BOTH and RV.view({"show_raw": False}) == RV.CORRECTED
    assert RV.view({"show_raw": False, "_view": RV.RAW}) == RV.RAW            # 存圖的選擇優先
    assert RV.suffix(RV.CORRECTED) == "_修正後" and RV.suffix(RV.RAW) == "_原始" and RV.suffix(RV.BOTH) == "_對比"


def test_which_analyses_have_raw_toggle():
    have = {(k, a.name) for k, lst in load_analyses().items() for a in lst if RV.has(a)}
    for want in [("Raman", "石墨烯 G / 2D 峰"), ("Raman", "背景扣除"), ("Raman", "光譜檢視"), ("Raman", "材料峰分析（選材料）"),
                 ("SQUID", "扣基板背景"), ("SQUID", "M–H 迴線"), ("SQUID", "超導體積分率（ZFC / FC）"),
                 ("PPMS", "R–H：磁阻與 Hall")]:
        assert want in have, want


@pytest.mark.parametrize("files_key", ["raman_multi", "multi2"])
def test_graphene_views(paths, files_key):
    files = [paths["raman_multi"]] if files_key == "raman_multi" else [paths["raman_multi"], paths["raman_mono"]]
    both, _ = _run("Raman", "石墨烯 G / 2D 峰", files)
    corr, _ = _run("Raman", "石墨烯 G / 2D 峰", files, show_raw=False)
    raw, _ = _run("Raman", "石墨烯 G / 2D 峰", files, show_raw=False, _view=RV.RAW)
    assert len(both.axes) == 2 and len(corr.axes) == 1 and len(raw.axes) == 1
    assert "扣背景後" in corr.axes[0].get_ylabel() and "Raman shift" in corr.axes[0].get_xlabel()
    assert "扣背景後" not in raw.axes[0].get_ylabel() and "Raman shift" in raw.axes[0].get_xlabel()
    if files_key == "raman_multi":
        assert "原始" in _labels(raw) and corr.axes[0].get_title()          # 只看修正後：檔名標題移到這張


def test_background_views(paths):
    f = [paths["raman_multi"]]
    assert len(_run("Raman", "背景扣除", f)[0].axes) == 2
    c = _run("Raman", "背景扣除", f, show_raw=False)[0]
    r = _run("Raman", "背景扣除", f, _view=RV.RAW)[0]
    assert len(c.axes) == 1 and "扣背景後" in c.axes[0].get_ylabel()
    assert len(r.axes) == 1 and r.axes[0].get_ylabel() == "Intensity" and "Raman shift" in r.axes[0].get_xlabel()


def test_spectrum_views(paths):
    f = [paths["raman_multi"], paths["raman_mono"]]
    plain = _run("Raman", "光譜檢視", f, show_raw=True)[0]
    assert len(plain.axes) == 1                                    # 沒有任何修正：原始 = 修正後，只有一張
    kw = dict(baseline="多項式（只用無峰區）", normalize="最大值 = 1")
    assert len(_run("Raman", "光譜檢視", f, **kw)[0].axes) == 1    # 預設不顯示原始（照舊）
    both = _run("Raman", "光譜檢視", f, show_raw=True, **kw)[0]
    assert len(both.axes) == 2 and "原始" in both.axes[0].get_ylabel()
    raw = _run("Raman", "光譜檢視", f, _view=RV.RAW, **kw)[0]
    assert len(raw.axes) == 1 and "原始" in raw.axes[0].get_ylabel()
    top = max(max(ln.get_ydata()) for ln in raw.axes[0].lines)
    assert top > 10, "原始：沒有正規化（強度還是原本的大小）"


def test_material_raw_view(paths):
    f = [paths["tmd_MoS2_1L"]]
    corr = _run("Raman", "材料峰分析（選材料）", f, material="MoS₂")[0]
    raw, res = _run("Raman", "材料峰分析（選材料）", f, material="MoS₂", _view=RV.RAW)
    assert len(raw.axes) == 1 and "原始" in raw.axes[0].get_ylabel() and "原始檔" in res.text
    assert len(corr.axes) >= 1


def test_squid_bg_views(paths):
    f = [paths["squid_flake"], paths["squid_bg"]]
    assert len(_run("SQUID", "扣基板背景", f)[0].axes) == 2
    c = _run("SQUID", "扣基板背景", f, show_raw=False)[0]
    r = _run("SQUID", "扣基板背景", f, _view=RV.RAW)[0]
    assert len(c.axes) == 1 and c.axes[0].get_title() == "扣完背景"
    assert len(r.axes) == 1 and r.axes[0].get_title() == "原始與背景"


def test_squid_mh_views(paths):
    f = [paths["squid_mh"]]
    both = _run("SQUID", "M–H 迴線", f, bg_field=250.0)[0]
    corr = _run("SQUID", "M–H 迴線", f, bg_field=250.0, show_raw=False)[0]
    raw = _run("SQUID", "M–H 迴線", f, bg_field=250.0, _view=RV.RAW)[0]
    nb = sum("（原始）" in x for x in _labels(both))
    assert nb >= 1 and not any("（原始）" in x for x in _labels(corr))
    assert all("（原始）" in x for x in _labels(raw) if x and not x.startswith("_"))
    plain = _run("SQUID", "M–H 迴線", f)[0]                       # 沒扣背景：沒有原始線
    assert not any("（原始）" in x for x in _labels(plain))


def test_ppms_rh_views(paths):
    f = [paths["ppms_hall"]]
    both, rb = _run("PPMS", "R–H：磁阻與 Hall", f)
    corr, rc = _run("PPMS", "R–H：磁阻與 Hall", f, show_raw=False)
    raw, rr = _run("PPMS", "R–H：磁阻與 Hall", f, _view=RV.RAW)
    n_b = sum(len(ax.lines) for ax in both.axes)
    n_c = sum(len(ax.lines) for ax in corr.axes)
    assert n_b > n_c, "對比要多畫原始的點"
    assert "原始資料" in rr.hint and "原始" in rb.hint and "對稱化" in rc.hint
    assert any("（原始）" in x for x in _labels(raw)) and not any("對稱化" in x for x in _labels(raw))
    assert rb.tables["RH"].equals(rr.tables["RH"])                 # 換顯示方式，算出來的數字不變


def test_squid_shielding_views(paths):
    f = [paths["squid_mt"]]
    kw = dict(a_mm=2.0, b_mm=2.0, c_mm=0.5)
    both = _run("SQUID", "超導體積分率（ZFC / FC）", f, **kw)[0]
    corr = _run("SQUID", "超導體積分率（ZFC / FC）", f, show_raw=False, **kw)[0]
    raw = _run("SQUID", "超導體積分率（ZFC / FC）", f, _view=RV.RAW, **kw)[0]
    lb, lc, lr = (_labels(x) for x in (both, corr, raw))
    assert any("沒有退磁修正" in x for x in lb) and not any("沒有退磁修正" in x for x in lc)
    assert any("沒有退磁修正" in x for x in lr) and "沒有退磁修正" in raw.axes[0].get_ylabel()


def test_runner_view_and_save_views(paths, tmp_path):
    """Jupyter：run(..., view="修正後" / "原始" / "對比")、save_views 一次存三張（只算一次）。"""
    f = [paths["raman_multi"]]
    assert runner.has_raw("Raman", "石墨烯 G / 2D 峰") and not runner.has_raw("PPMS", "R–T 與 Tc")
    fig, _ = runner.run("Raman", "石墨烯 G / 2D 峰", f, view="修正後")
    assert len(fig.axes) == 1 and "扣背景後" in fig.axes[0].get_ylabel()
    fig, _ = runner.run("Raman", "石墨烯 G / 2D 峰", f, view="原始")
    assert len(fig.axes) == 1 and "扣背景後" not in fig.axes[0].get_ylabel()
    assert len(runner.run("Raman", "石墨烯 G / 2D 峰", f, view="對比")[0].axes) == 2
    with pytest.raises(ValueError):
        runner.run("Raman", "石墨烯 G / 2D 峰", f, view="處理後")
    out = runner.save_views("Raman", "石墨烯 G / 2D 峰", f, folder=str(tmp_path), basename="g2d")
    assert set(out) == {"修正後", "原始", "對比"}
    import os
    assert [os.path.basename(out[k]) for k in ("修正後", "原始", "對比")] == ["g2d_修正後.png", "g2d_原始.png", "g2d_對比.png"]
    assert all(os.path.getsize(p) > 2000 for p in out.values())
    one = runner.save_views("PPMS", "R–T 與 Tc", [paths["ppms"]], folder=str(tmp_path), basename="rt")
    assert list(one) == ["圖"] and one["圖"].endswith("rt.png")
