"""v0.122.0：收更新時測試視窗被縮小——量的那次不算、不能變成假的通過；沒過一定看得出是哪一條；表格只畫看得到的欄位。"""
import ast
import os

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

pytest.importorskip("tkinter")
from magic import selftest as ST  # noqa: E402


def _src():
    with open(os.path.join(ROOT, "magic", "selftest.py"), encoding="utf-8") as f:
        return f.read()


# ------------------------------------------------------------------ 量的時候視窗被縮小
def test_measurement_with_hidden_window_does_not_count():
    """第一次量到一半被縮小（21 ms、速度基準 0）→ 丟掉；第二次才是真的（227 ms）。"""
    hid, results, settled = [0], iter([(0.0, 21.0), (323.0, 227.0)]), []

    def measure():
        r = next(results)
        if r[1] == 21.0:
            hid[0] += 1
        return r
    got = ST.measure_shown(measure, lambda: hid[0], lambda: True, settle=lambda: settled.append(1))
    assert got == (323.0, 227.0) and settled == [1]


def test_never_visible_is_a_failure_not_a_pass():
    n = []
    with pytest.raises(AssertionError, match="不算通過"):
        ST.measure_shown(lambda: n.append(1) or (0.0, 21.0), lambda: 0, lambda: False)
    assert not n, "看不到的時候連量都不用量"
    hid = [0]

    def always_hidden():
        hid[0] += 1
        return (0.0, 21.0)
    with pytest.raises(AssertionError, match="不算通過"):
        ST.measure_shown(always_hidden, lambda: hid[0], lambda: True)
    assert hid[0] == 3


def test_normal_measurement_is_measured_once():
    n = []
    assert ST.measure_shown(lambda: n.append(1) or (100.0, 90.0), lambda: 0, lambda: True) == (100.0, 90.0) and n == [1]


def test_speed_bench_is_none_when_hidden():
    class Root:
        def state(self):
            return "iconic"

        def winfo_viewable(self):
            return 0
    assert not ST.is_shown(Root()) and ST.speed_bench(None, Root()) is None


def test_keep_shown_restores_and_counts():
    class Win:
        def __init__(self, name):
            self.name, self.st, self.tags, self.calls = name, "normal", (name,), []

        def __str__(self):
            return self.name

        def state(self):
            return self.st

        def bindtags(self, t=None):
            if t is None:
                return self.tags
            self.tags = t

        def bind_class(self, tag, ev, fn):
            self.fn = fn

        def after_idle(self, f, *a):
            f(*a)

        def winfo_exists(self):
            return 1

        def deiconify(self):
            self.st = "normal"
            self.calls.append("deiconify")

        def lower(self):
            self.calls.append("lower")

    class Ev:
        def __init__(self, w):
            self.widget = w
    root, flake, logs = Win("."), Win(".f"), []
    k = ST.KeepShown(root, logs.append)
    k.watch(root, withdrawn=True)
    k.watch(flake)
    root.st = "iconic"
    root.fn(Ev(root))
    assert k.hidden == 1 and root.st == "normal" and len(logs) == 1
    flake.st = "withdrawn"                       # Flake 視窗按 ✕ 本來就是藏起來：不能硬放回來
    root.fn(Ev(flake))
    assert k.hidden == 1 and flake.st == "withdrawn"
    flake.st = "iconic"
    root.fn(Ev(flake))
    assert k.hidden == 2 and flake.st == "normal"


def test_window_goes_behind_while_waiting():
    """等電腦變快的那幾分鐘，測試視窗不能擋在最上層（v0.121.0 就是擋著，使用者才把它縮小）。"""
    t = ast.parse(_src())
    f = next(n for n in ast.walk(t) if isinstance(n, ast.FunctionDef) and n.name == "wait_behind")
    names = [n.func.id for n in ast.walk(f) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)]
    assert {"_foreground_off", "wait_pc_better", "_foreground_on"} <= set(names), names
    lines = {n.func.id: n.lineno for n in ast.walk(f) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
    assert lines["_foreground_off"] < lines["wait_pc_better"] < lines["_foreground_on"]


def test_limits_did_not_change():
    """修的是「量不量得到」，門檻一個都不能放寬。"""
    from magic.core.perfhist import BUSY, BUSY_CAP
    s = _src()
    assert (BUSY, BUSY_CAP) == (1.25, 1.5) and "lim_sw, lim_bg, lim_anim = 150 * k, 600 * k, 100 * k" in s


# ------------------------------------------------------------------ 沒過的時候看得出是哪一條
def test_empty_assertion_still_says_where():
    try:
        assert 1 + 1 == 3
    except AssertionError as e:
        e.args = ()
        why = ST.why_failed(e)
    assert "test_v1220.py" in why and "1 + 1 == 3" in why
    assert ST.why_failed(ValueError("壞了")) == "ValueError: 壞了"


def test_every_check_in_the_receive_run_has_a_reason():
    """收更新（輕量）會跑到的檢查：每一個 assert 都要寫原因，貼最後 30 行就看得懂。"""
    s = _src()
    t = ast.parse(s)
    bad = []
    for f in t.body:
        if isinstance(f, ast.FunctionDef) and f.name in ("run_gui", "_gui_layout"):
            bad += [f"{n.lineno}: {ast.get_source_segment(s, n)[:90]}" for n in ast.walk(f) if isinstance(n, ast.Assert) and n.msg is None]
    assert not bad, bad


def test_minutes_text():
    assert ST._mins(30) == "30 秒" and ST._mins(300) == "5 分鐘"


# ------------------------------------------------------------------ 只畫看得到的欄位
class _Tree:
    """假的表格：16 欄、每欄 100 點，看得到 350 點。"""

    def __init__(self, n=16, w=100, view=350):
        self.cols, self.w, self.view, self.off = [f"c{i}" for i in range(n)], w, view, 0.0
        self.disp = tuple(self.cols)

    def __getitem__(self, k):
        return tuple(self.cols)

    def cget(self, k):
        return "headings"

    def column(self, c, what):
        return 0 if c == "#0" else self.w

    def configure(self, displaycolumns=None, **k):
        if displaycolumns is not None:
            self.disp = displaycolumns

    def bind(self, *a, **k):
        pass

    def winfo_width(self):
        return self.view

    def xview(self):
        t = len(self.disp) * self.w
        return self.off / t, min((self.off + self.view) / t, 1.0)

    def xview_moveto(self, f):
        t = len(self.disp) * self.w
        self.off = max(0.0, min(f * t, t - self.view))


class _Bar:
    def configure(self, **k):
        pass

    def set(self, lo, hi):
        self.v = (lo, hi)


def test_lazy_columns_draw_only_what_is_seen():
    from magic.gui.widgets import LazyColumns
    t, b = _Tree(), _Bar()
    z = LazyColumns(t, b)
    z._moved(*t.xview())
    assert len(t.disp) == 5, "看得到 4 欄（最後一欄一半）＋多留一欄"
    assert b.v == pytest.approx((0, 350 / 1600)), "捲軸照全部 16 欄算"
    z.xview("moveto", 1.0)
    z._moved(*t.xview())
    assert len(t.disp) == 16 and t.off == pytest.approx(1250) and b.v[1] == pytest.approx(1.0)
    for f in (0.0, 0.2, 0.37, 0.61, 0.78):       # 捲到哪裡都要對得準、右邊都有欄位
        z.xview("moveto", f)
        z._moved(*t.xview())
        assert t.off == pytest.approx(min(f * 1600, 1250), abs=0.01) and len(t.disp) * 100 >= t.off + 350, f
        assert b.v[0] == pytest.approx(t.off / 1600)
    z.xview("moveto", 0.0)
    z.xview("scroll", "1", "pages")
    assert t.off == pytest.approx(315)


def test_lazy_columns_wide_window_shows_all():
    from magic.gui.widgets import LazyColumns
    t, b = _Tree(view=2000), _Bar()
    t.xview_moveto = lambda f: None
    z = LazyColumns(t, b)
    z._moved(0.0, 1.0)
    assert len(t.disp) == 16 and b.v == (0.0, 1.0)
