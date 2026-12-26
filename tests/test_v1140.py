"""v0.114.0：清單小圖、製程步驟的圖示、圖的樣子（清爽／期刊／經典）。資料都是合成的。"""
import os

import matplotlib
import numpy as np
import pytest

matplotlib.use("Agg")

from magic.core import figlook as FL  # noqa: E402
from magic.core import thumbs as TH  # noqa: E402
from magic.fab import steps as K  # noqa: E402


@pytest.fixture(scope="module")
def demo(tmp_path_factory):
    from magic.testdata import write_all
    d = tmp_path_factory.mktemp("demo")
    write_all(str(d))
    return d


# ------------------------------------------------------------------------------------------ 小圖：畫的是哪一條
def test_curve_picks_what_was_swept(demo):
    from magic.readers import load
    x, y = TH.curve(load(str(demo / "PPMS" / "synthetic_300K_2K_300K.dat")))          # 掃溫度
    assert np.nanmax(x) > 290 and np.nanmin(x) < 3 and np.nanmax(y) > 20
    x, _y = TH.curve(load(str(demo / "PPMS" / "synthetic_xHall_RH_2K.dat")))          # 掃磁場
    assert np.nanmax(x) > 1e4 and np.nanmin(x) < -1e4
    x, y = TH.curve(load(str(demo / "PPMS" / "synthetic_xBKT_IV.dat")))               # I–V：電流對電壓；跨很多數量級 → 對數
    assert np.nanmax(x) == 100 and np.nanmin(y) < -5
    x, _y = TH.curve(load(str(demo / "SQUID" / "synthetic_In_MH_2K.dat")))
    assert np.nanmin(x) < 0 < np.nanmax(x)
    x, y = TH.curve(load(str(demo / "Raman" / "synthetic_monolayer.txt")))
    assert x.min() > 1000 and y.size == x.size


def test_curve_gives_up_quietly():
    import pandas as pd
    from magic.readers import Dataset
    assert TH.curve(None) is None
    assert TH.curve(Dataset("a", "PPMS", pd.DataFrame({"Comment": ["a", "b"]}))) is None
    assert TH.curve(Dataset("a", "PPMS", pd.DataFrame())) is None


def test_sweeps_are_cut_where_x_jumps_back():
    one = np.linspace(10, 2, 400)
    x = np.concatenate([one] * 5)
    parts = TH.sweeps(x, np.sin(x))
    assert len(parts) == 5 and all(np.all(np.diff(p[0]) < 0) for p in parts)
    there_and_back = np.concatenate([np.linspace(0, 9, 300), np.linspace(9, -9, 600), np.linspace(-9, 0, 300)])
    assert len(TH.sweeps(there_and_back, there_and_back ** 2)) == 1                   # 來回掃沒有跳：一條


def test_thin_keeps_the_sharp_peak():
    x = np.linspace(0, 1, 20001)
    y = np.zeros_like(x)
    y[12345] = 7.0
    a, b = TH.thin(x, y)
    assert a.size <= TH.MAX_PTS + 2 and b.max() == 7.0 and np.all(np.diff(a) >= 0)


@pytest.mark.parametrize("on", ["#ffffff", "#171b22"])
def test_tiles_are_opaque_and_the_right_size(on):
    x = np.linspace(0, 1, 50)
    tiles = [TH.blank(44, 20, on=on), TH.line_tile(x, x ** 2, 44, 20, "#28b0dd", on=on), TH.line_tile(x, x * 0, 44, 20, "#28b0dd", on=on),
             TH.line_tile(x * np.nan, x, 44, 20, "#28b0dd", on=on), TH.bar_tile(0.5, 44, 20, "#28b0dd", on=on), TH.bar_tile(None, 44, 20, "#28b0dd", on=on),
             TH.bar_tile(0.9, 44, 20, "#28b0dd", on=on, open_end=True), TH.image_tile(np.random.default_rng(0).normal(size=(64, 64)), 44, 20, on=on),
             TH.image_tile(np.full((64, 64), np.nan), 44, 20, on=on), TH.stack_tile([], 10, 44, 20, K.material_color, on=on)]
    for im in tiles:
        assert im.size == (44, 20) and im.mode == "RGB"                               # 半透明的圖 Tk 畫起來慢很多倍
        assert max(abs(a - int(on[i:i + 2], 16)) for a, i in zip(im.getpixel((0, 0)), (1, 3, 5))) < 40      # 角落 = 底色


def test_image_tile_removes_the_tilt():
    yy, xx = np.mgrid[0:128, 0:128]
    z = 5.0 * xx + 9.0 * yy
    z[40:90, 40:90] += 60.0
    lut = np.stack([np.arange(256)] * 3, 1)
    im = np.asarray(TH.image_tile(z, 40, 40, lut=lut))[..., 0].astype(float)
    assert im[18:22, 18:22].mean() - im[18:22, 4:7].mean() > 120                      # 台階看得到，不是一片斜坡
    assert abs(im[4:7, 5:8].mean() - im[4:7, 32:35].mean()) < 40


def test_stack_tile_shows_the_atomically_thin_layer():
    rects = [(2, 8, 0, 30, "hBN", 0), (2, 8, 30, 31, "graphene", 0), (2, 8, 31, 71, "hBN", 0)]
    im = np.asarray(TH.stack_tile(rects, 10, 44, 20, K.material_color)).reshape(-1, 3).astype(int)
    want = np.array([int(K.material_color("graphene")[i:i + 2], 16) for i in (1, 3, 5)])
    assert (np.abs(im - want).sum(1) < 60).sum() >= 20                                # 1 nm 和 40 nm 照比例畫就看不到


# ------------------------------------------------------------------------------------------ 製程步驟的圖示
def test_every_step_kind_has_its_own_icon():
    from magic.gui import icons as I
    from magic.gui import stepart as SA
    assert set(K.KINDS) <= set(I.STEP), set(K.KINDS) - set(I.STEP)
    for k in K.KINDS:
        m = np.asarray(I.mask("step:" + k, 14))
        assert m.shape == (14, 14) and m.max() > 150, k
    a = np.asarray(SA.node_image("rie", 30, 28, False, False, True, "#e4572e", "#888888", "#ffffff")).astype(int)
    assert abs(a[0, 15] - 0x88).max() < 30 and abs(a[-1, 15] - 0x88).max() < 30       # 線畫到上下的邊：每一列接起來是連續的
    a = np.asarray(SA.node_image("rie", 30, 28, True, False, True, "#e4572e", "#888888", "#ffffff")).astype(int)
    assert a[0, 15].min() > 240 and abs(a[-1, 15] - 0x88).max() < 30                  # 第一步上面沒有線


def test_signature_changes_only_with_the_section():
    from magic.gui import stepart as SA
    rec = {"type": "Tri-TaS2", "steps": [{"kind": "transfer", "params": {}}, {"kind": "contact", "substeps": [{"kind": "rie", "params": {"oe_nm": 2}}]}]}
    s0 = SA.signature(rec)
    assert SA.signature(dict(rec, notes="別的")) == s0
    rec2 = {"type": "Tri-TaS2", "steps": [rec["steps"][0], {"kind": "contact", "substeps": [{"kind": "rie", "params": {"oe_nm": 5}}]}]}
    assert SA.signature(rec2) != s0
    assert SA.build({"steps": [{"kind": "transfer", "params": {"layers": "壞掉的"}}]}).rects() is not None         # 看不懂的紀錄不會出錯


# ------------------------------------------------------------------------------------------ 圖的樣子
def _fig(twin=False):
    from matplotlib.figure import Figure
    f = Figure()
    ax = f.add_subplot()
    x = np.linspace(0, 10, 900)
    ax.plot(x, x ** 2, ".-", label="a")
    ax.set_xlabel("T (K)")
    ax.legend()
    if twin:
        ax.twinx().plot(x, x)
    return f, ax


def _state(ax):
    ln = ax.lines[0]
    return ([s.get_visible() for s in ax.spines.values()], [s.get_edgecolor() for s in ax.spines.values()], ln.get_markersize(),
            ax.xaxis.label.get_color(), ax.get_legend().get_frame_on(), ax.xaxis.label.get_fontfamily())


def test_looks_can_be_switched_back_and_forth():
    f, ax = _fig()
    lim, data = ax.get_xlim(), ax.lines[0].get_ydata().copy()
    FL.dress(f, "經典")
    old = _state(ax)
    FL.dress(f, "清爽")
    vis = {k: s.get_visible() for k, s in ax.spines.items()}
    assert vis == {"left": True, "bottom": True, "top": False, "right": False}
    assert ax.lines[0].get_markersize() < 3 and ax.get_legend().get_frame_on()
    FL.dress(f, "期刊", grid=False)
    assert all(s.get_visible() for s in ax.spines.values()) and len(ax.get_xticks(minor=True))
    FL.dress(f, "經典")
    assert _state(ax) == old and not len(ax.get_xticks(minor=True))
    assert ax.get_xlim() == lim and np.array_equal(ax.lines[0].get_ydata(), data)     # 只有外觀，資料和範圍不動


def test_look_respects_what_the_analysis_drew():
    f, ax = _fig(twin=True)
    ax2 = f.axes[1]
    ax2.tick_params(axis="y", colors="#9ca3af")
    ax.spines["bottom"].set_visible(False)
    FL.dress(f, "清爽")
    assert ax2.spines["right"].get_visible() and not ax2.spines["left"].get_visible()       # 右邊的軸要留著
    assert not ax.spines["bottom"].get_visible()                                            # 分析自己藏的不要放回來
    assert ax2.yaxis.get_major_ticks()[0].label2.get_color() == "#9ca3af"
    assert FL.norm("沒有這種") == FL.DEFAULT == "清爽"


def test_apply_style_uses_the_look():
    from magic.core.plotstyle import apply_style
    f, ax = _fig()
    apply_style(f, {"look": "期刊", "grid": False, "ticks": 7})
    assert ax.spines["top"].get_visible() and ax.xaxis.get_major_ticks()[0].label1.get_size() == 7


def test_math_strings_never_turn_into_boxes():
    """有 $…$ 的字串 matplotlib 不會找備援字型：Arial 沒有的字要留在 DejaVu Sans（v0.114 做到一半時 cm⁻¹ 變方塊）。"""
    if FL.sans() is None:
        pytest.skip("這台電腦沒有 Arial 類的字型")
    odd = next(c for c in "⁻₋ₓ⟂→" if ord(c) not in FL._glyphs(FL.sans()))
    f, ax = _fig()
    ax.set_xlabel("$\\rho$ (cm" + odd + ")")
    ax.set_ylabel("$\\rho_{xx}$ (T)")
    FL.dress(f, "清爽")
    assert ax.xaxis.label.get_fontfamily()[0] == "DejaVu Sans" and ax.xaxis.label.get_math_fontfamily() == "dejavusans"
    assert ax.yaxis.label.get_fontfamily()[0] == FL.sans()
    FL.dress(f, "經典")
    assert ax.yaxis.label.get_fontfamily()[0] == "DejaVu Sans"


@pytest.mark.parametrize("look", FL.LOOKS)
def test_chinese_next_to_a_formula_is_readable(look):
    """「臨界電流 $I_c$」：中文和數學式寫在同一串時以前中文全部變方塊（應變／摻雜那張圖的軸標題就是這樣）→ 換成有中文的字型。"""
    from magic.core.plotstyle import cjk_fonts
    have = [f for f in cjk_fonts()[:2] if ord("臨") in FL._glyphs(f)]
    if not have:
        pytest.skip("這台電腦沒有中文字型")
    f, ax = _fig()
    ax.set_xlabel("臨界電流 $I_c$ (mA)")
    FL.dress(f, look)
    assert ax.xaxis.label.get_fontfamily()[0] in have
    ax.set_xlabel("Temperature (K)")                         # 改回沒有數學式的字：字型也要回來
    FL.words(f, look)
    assert ax.xaxis.label.get_fontfamily() == FL.fonts(look)
    ax.yaxis.label.set_fontfamily(["Arial", "DejaVu Sans"])  # 使用者自己選的字型不動
    FL.dress(f, look)
    assert ax.yaxis.label.get_fontfamily() == ["Arial", "DejaVu Sans"]


def test_no_analysis_mixes_chinese_and_formulas():
    """分析自己寫的標籤不要把中文和 $…$ 放在同一串（notebook 用的 runner.run 不換字型，中文會是方塊）：上標用 ⁻¹、¹²。"""
    import ast
    import re
    here = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "magic")
    bad = []
    for sub in ("ppms", "squid", "raman", "etching", "core", "afm", "fab"):
        for d, _s, names in os.walk(os.path.join(here, sub)):
            for n in names:
                if not n.endswith(".py") or n == "figlook.py":
                    continue
                with open(os.path.join(d, n), encoding="utf-8") as fh:
                    tree = ast.parse(fh.read())
                for x in ast.walk(tree):
                    if isinstance(x, ast.Constant) and isinstance(x.value, str) and re.search(r"\$[^$\n]+\$", x.value) \
                            and re.search(r"[\u3000-\u9fff]", x.value) and len(x.value) < 120:
                        bad.append(f"{n}:{x.lineno} {x.value!r}")
    assert not bad, bad


# ---- 換來換去、怎麼畫出來的，結果都要一樣；而且不能變慢
def _busy_figure(look):
    """各種軸都有：線＋圖例、左右兩個軸、對數軸、影像＋色條、自己給刻度文字。"""
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure
    FL.set_default(look)
    f = Figure(figsize=(8, 6), dpi=60)
    FigureCanvasAgg(f)
    FL.mark(f)
    x = np.linspace(1, 10, 900)
    a = f.add_subplot(2, 2, 1)
    a.plot(x, x ** 2, ".-", label="a")
    a.set_xlabel("T (K)")
    a.legend()
    a2 = a.twinx()
    a2.plot(x, x, color="#9ca3af")
    a2.tick_params(axis="y", colors="#9ca3af")
    b = f.add_subplot(2, 2, 2)
    b.loglog(x, x ** 3)
    b.set_ylabel("$\\rho$ (cm⁻¹)")
    c = f.add_subplot(2, 2, 3)
    f.colorbar(c.imshow(np.arange(12).reshape(3, 4)), ax=c)
    d = f.add_subplot(2, 2, 4)
    d.bar(range(3), [1, 2, 3])
    d.set_xticks(range(3))
    d.set_xticklabels(["一", "二", "$x_3$"])
    return f


def _pixels(f):
    f.canvas.draw()
    return np.asarray(f.canvas.buffer_rgba())[..., :3].astype(int)


@pytest.fixture
def rc_back():
    from magic.core import plotstyle as PS
    PS.apply()                                               # 先在外面設好：在 rc_context 裡第一次設的話，離開時會被還原
    now = FL._now
    with matplotlib.rc_context():
        PS.apply(force=True)
        yield
    FL._now = now


@pytest.mark.parametrize("a", FL.LOOKS)
@pytest.mark.parametrize("b", FL.LOOKS)
def test_every_way_to_a_look_gives_the_same_picture(a, b, rc_back):
    from magic.core.plotstyle import apply_style

    def through(first):
        f = _busy_figure(first)
        apply_style(f, {"look": first, "grid": first != "期刊"})
        f.axes[2].set_xticks(range(1, 10))                   # 建了九個刻度 …
        f.axes[2].set_yticks([1, 10, 100, 1000])
        _pixels(f)
        f.axes[2].set_xticks([1, 9])                         # … 現在只用兩個：換樣子時，多出來的也要換到
        f.axes[2].set_yticks([1])
        FL.set_default(b)
        apply_style(f, {"look": b, "grid": b != "期刊"})
        f.axes[2].set_xticks(range(1, 10))
        f.axes[2].set_yticks([1, 10, 100, 1000])
        return _pixels(f)
    diff = np.abs(through(a) - through(b)).max(2) > 8
    assert not diff.any(), f"{a} → {b}：{int(diff.sum())} 個 pixel 不一樣"


def test_classic_is_exactly_the_picture_before_looks_existed(rc_back):
    """選「經典」存出來的圖，和 v0.113 以前每一個 pixel 都一樣。"""
    f, g = _busy_figure("經典"), _busy_figure("經典")
    for ax in g.axes:
        ax.grid(True)
    f.axes[3].grid(True)
    FL.dress(f, "經典")
    bars = {ax for ax in f.axes if ax.get_label() == "<colorbar>"}
    for ax, old in zip(f.axes, g.axes):
        if ax in bars:
            old.grid(False)
            ax.grid(False)
    assert not (np.abs(_pixels(f) - _pixels(g)).max(2) > 8).any()


def test_styling_a_figure_stays_cheap(rc_back, monkeypatch):
    """v0.114 第一次做完，Windows 上每畫一次多 65 ms：同一批刻度改了五、六遍，最後又把每個字找一遍。數次數，不看時間（每台電腦都準）。"""
    from matplotlib.axis import Axis
    from matplotlib.figure import Figure

    from magic.core.plotstyle import apply_style
    calls, walks = [], []
    set0, find0 = Axis.set_tick_params, Figure.findobj
    f = _busy_figure("清爽")
    monkeypatch.setattr(Axis, "set_tick_params", lambda self, *a, **k: (calls.append(k.get("which")), set0(self, *a, **k))[1])
    monkeypatch.setattr(Figure, "findobj", lambda self, *a, **k: (walks.append(1), find0(self, *a, **k))[1])
    apply_style(f, {"look": "清爽"})
    n = 2 * len(f.axes)                                      # 每個座標軸兩個方向，一個方向一次
    assert calls.count("major") <= n and len(calls) <= n + 4, f"{len(f.axes)} 個座標軸改了 {len(calls)} 次刻度"
    assert not walks, "用同一組字型建的圖，不要再整張找每一個字"
    FL.set_default("期刊")
    apply_style(f, {"look": "期刊"})
    assert not walks, "清爽、期刊用同一組字型：互換不用整張找"
    FL.set_default("經典")
    apply_style(f, {"look": "經典"})
    assert len(walks) == 1
    apply_style(f, {"look": "經典", "ticks": 8})
    assert len(walks) == 1, "只改大小：不用再找一次"


def test_font_lookup_is_remembered_and_unchanged():
    """量每一個字之前 matplotlib 都重新查一次整串字型：記起來要和原本查到的一樣，字型清單變了要重查。"""
    from matplotlib import font_manager as FM
    cls = FM.FontManager
    now = cls._find_fonts_by_props
    orig = getattr(now, "__wrapped__", now)
    FL.install_font_cache()
    fm = FM.fontManager
    for kw in ({}, {"weight": "bold"}, {"style": "italic"}, {"size": 20}, {"family": FL.fonts("清爽")}, {"family": FL.fonts("經典"), "weight": "bold"},
               {"family": ["sans-serif"]}):
        p = FM.FontProperties(**kw)
        want = list(orig(fm, p))
        assert fm._find_fonts_by_props(p) == want and fm._find_fonts_by_props(p) == want, kw
    got = fm._find_fonts_by_props(FM.FontProperties())
    got.append("亂加的")                                      # 拿到的是自己的一份，改了不會影響下一次
    assert "亂加的" not in fm._find_fonts_by_props(FM.FontProperties())
    assert not FL.install_font_cache(), "裝第二次不要再包一層"


def test_other_windows_are_not_affected_by_the_look(rc_back):
    """外框、刻度、格線不放進全域設定：AFM 剖面、蝕刻速率那些小視窗自己的圖不會跟著變（邊緣的字才不會被切到）。"""
    import magic.core.plotstyle as PS
    PS.apply()
    keys = ("axes.edgecolor", "axes.linewidth", "axes.labelcolor", "grid.color", "xtick.direction", "ytick.direction", "xtick.color", "xtick.top",
            "ytick.right", "xtick.major.size")
    old = {k: matplotlib.rcParams[k] for k in keys}
    for look in FL.LOOKS:
        FL.set_default(look)
        assert {k: matplotlib.rcParams[k] for k in keys} == old


def test_scripts_are_not_restyled(demo):
    """runner.run（notebook 用）畫的圖和以前一樣，沒有套新的樣子。"""
    from magic.runner import run
    f, _r = run("PPMS", "曲線檢視", [str(demo / "PPMS" / "synthetic_300K_2K_300K.dat")])
    assert all("_magic_look0" not in a.__dict__ for a in f.axes)


# ------------------------------------------------------------------------------------------ 規矩
def test_thumbnails_stay_in_memory():
    """小圖是使用者的資料畫出來的：只在記憶體，不寫到硬碟、不連網、不進 AI 工具。"""
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    for p in ("magic/gui/list_thumbs.py", "magic/core/thumbs.py", "magic/gui/stepart.py", "magic/gui/sample_hero.py"):
        with open(os.path.join(here, p), encoding="utf-8") as fh:
            s = fh.read()
        for bad in ("open(", ".save(", "urllib", "socket", "subprocess", "savefig"):
            assert bad not in s, (p, bad)
    with open(os.path.join(here, "magic/ai/spec.py"), encoding="utf-8") as fh:
        assert "thumbs" not in fh.read()


def test_ai_screenshot_never_carries_thumbnails():
    """AI 的截圖工具只能從 _grab 拿圖，而 _grab 一定先塗掉小圖（塗不掉會丟例外，不會退回沒塗的那張）。"""
    import ast
    import inspect
    import textwrap
    from magic.gui import ai_link as AL
    cls = next(v for v in vars(AL).values() if isinstance(v, type) and "t_screenshot" in vars(v))
    body = textwrap.dedent(inspect.getsource(cls._grab))
    fn = ast.parse(body).body[0]
    assert isinstance(fn.body[-1], ast.Return) and "cover(" in ast.unparse(fn.body[-1]) and "try" not in body
    src = inspect.getsource(AL)
    assert src.count("_grab_raw(") == 2 and src.count("grab_windows(") == 2          # 定義一次、用一次：沒有別的地方直接拿沒塗的圖


def test_empty_pages_have_their_own_picture():
    from magic.gui import art
    for key in ("PPMS", "SQUID", "Raman", "AFM", "Etching", "Samples", "Flake"):
        assert art.picture(art.START[key], 200, 60, "#28b0dd").size == (200, 60)
