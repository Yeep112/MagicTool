"""圖上同樣的字只排一次（magic/core/mpltext.py）：畫出來要和 matplotlib 原本的每一個 pixel 都一樣。"""
import matplotlib
import numpy as np
import pytest

matplotlib.use("Agg")

from magic.core import mpltext as MT  # noqa: E402
from magic.core import plotstyle as PS  # noqa: E402

KNOWN = tuple(matplotlib.__version_info__[:2]) in MT.TESTED


@pytest.fixture(autouse=True)
def clean():
    PS.apply()
    was = bool(MT._on)
    MT.uninstall()
    yield
    MT.uninstall()
    if was:
        MT.install()


def _figure(dpi=80, scale=1.0):
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure
    f = Figure(figsize=(7 * scale, 5 * scale), dpi=dpi, layout="constrained")
    FigureCanvasAgg(f)
    a, b = f.subplots(1, 2)
    a.bar(range(6), range(6))
    a.set_xticks(range(6))
    a.set_xticklabels([f"樣品 {i} synthetic" for i in range(6)], rotation=35, ha="right")
    a.set_title("兩行的\n標題 fi ﬂ AVAW", loc="left")
    a.text(0.5, 3, "Δν = 1580.3 cm⁻¹", rotation=90, weight="bold", style="italic", alpha=0.6)
    b.loglog([1, 1e4], [1e-3, 1e5], label="$R_{xx}$ (Ω)")
    b.set_ylabel("$\\rho$ (cm$^{-1}$)", fontsize=13)
    b.set_xlabel("", fontsize=9)
    b.text(10, 10, "Courier", family="monospace")
    b.text(10, 100, "picked by hand", family=["Arial", "DejaVu Sans"], antialiased=False)
    b.legend(title="圖例")
    return f


def _pixels(f):
    f.canvas.draw()
    return np.asarray(f.canvas.buffer_rgba()).copy()


@pytest.mark.parametrize("dpi", [80, 100, 144])
def test_every_pixel_is_the_same(dpi):
    f = _figure(dpi)
    first, again = _pixels(f), _pixels(f)
    f.set_size_inches(7.6, 5.4)
    wide = _pixels(f)
    MT.install()
    for _ in range(2):                                       # 第二輪全部是記著的
        g = _figure(dpi)
        assert np.array_equal(_pixels(g), first) and np.array_equal(_pixels(g), again)
        g.set_size_inches(7.6, 5.4)
        assert np.array_equal(_pixels(g), wide)


def test_changing_fonts_or_words_is_noticed():
    MT.install()
    f = _figure()
    _pixels(f)
    f.set_layout_engine("none")                              # 版面固定住：差別只會來自那段字
    seen = [_pixels(f)]

    def changed():
        p = _pixels(f)
        assert all(p.shape != q.shape or not np.array_equal(p, q) for q in seen)
        seen.append(p)
    t = f.axes[0].texts[0]
    t.set_text("Δν = 1580.4 cm⁻¹")
    changed()
    t.set_size(17)
    changed()
    t.set_weight("normal")
    changed()
    t.set_fontfamily(["DejaVu Serif"])
    changed()
    want = seen[-1]
    MT.uninstall()
    assert np.array_equal(_pixels(f), want)


@pytest.mark.skipif(not KNOWN, reason="這個版本的 matplotlib 沒有換（照原本的）")
def test_the_second_draw_lays_out_nothing(monkeypatch):
    from matplotlib.backends.backend_agg import RendererAgg
    MT.install()
    f = _figure()
    _pixels(f)
    calls = []
    orig = RendererAgg._prepare_font
    monkeypatch.setattr(RendererAgg, "_prepare_font", lambda self, p: (calls.append(1), orig(self, p))[1])
    _pixels(f)
    assert not calls, f"重畫時又重新排了 {len(calls)} 段字"
    f.axes[0].texts[0].set_text("換一段字")
    _pixels(f)
    assert 1 <= len(calls) <= 3, "只有換掉的那一段要重新排"


def test_unknown_versions_are_left_alone(monkeypatch):
    from matplotlib.backends.backend_agg import RendererAgg
    draw0 = RendererAgg.draw_text
    monkeypatch.setattr(MT, "TESTED", set())
    assert MT.install()["agg"] is False
    assert RendererAgg.draw_text is draw0 and not hasattr(RendererAgg, "_get_font_height_metrics")


def test_threads_do_not_share_font_objects():
    """背景執行緒也會畫圖（整批、小圖）：字型物件每條執行緒各自一份，同時畫也不會畫錯。"""
    from concurrent.futures import ThreadPoolExecutor
    want = _pixels(_figure())
    MT.install()
    with ThreadPoolExecutor(3) as ex:
        for got in ex.map(lambda _i: _pixels(_figure()), range(9)):
            assert np.array_equal(got, want)


def test_font_lookup_is_remembered_and_unchanged():
    from matplotlib import font_manager as FM
    fm, fams = FM.fontManager, [["DejaVu Sans"], ["Arial", "DejaVu Sans"], ["DejaVu Sans", *PS.cjk_fonts()[:2]]]
    props = [FM.FontProperties(**kw) for kw in ({}, {"weight": "bold"}, {"style": "italic"}, {"size": 20}, {"family": ["sans-serif"]},
                                                *({"family": f} for f in fams), {"family": fams[1], "weight": "bold"})]
    want = [list(fm._find_fonts_by_props(p)) for p in props]
    assert MT.install()["fonts"]
    for _ in range(2):
        assert [list(fm._find_fonts_by_props(p)) for p in props] == want
    fm._find_fonts_by_props(props[0]).append("亂加的")        # 拿到的是自己的一份，改了不會影響下一次
    assert "亂加的" not in fm._find_fonts_by_props(props[0])
    now = FM.FontManager._find_fonts_by_props
    MT.install()
    assert FM.FontManager._find_fonts_by_props is now, "裝第二次不要再包一層"
