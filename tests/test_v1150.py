"""v0.115.0：開軟體變快（scipy、pandas 晚一點載入）、背景在算東西時畫面照樣順。"""
import ast
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _top_level_imports(path):
    """這個檔一載入就會 import 的（函式裡面的不算）。"""
    with open(path, encoding="utf-8") as fh:
        tree = ast.parse(fh.read())
    out, todo = set(), list(tree.body)
    while todo:
        n = todo.pop()
        if isinstance(n, ast.Import):
            out |= {a.name.split(".")[0] for a in n.names}
        elif isinstance(n, ast.ImportFrom) and not n.level:
            out.add((n.module or "").split(".")[0])
        elif not isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            todo += [c for c in ast.iter_child_nodes(n) if isinstance(c, ast.stmt) or isinstance(c, ast.excepthandler)]
    return out


def test_opening_the_app_does_not_load_scipy_or_pandas():
    """看到視窗之前不要載入 scipy、pandas（佔開軟體時間的一半）。分析模組：pandas 用 from ..core.lazy import pd，scipy 寫在函式裡。
    下面那幾個是建 AFM、Flake 頁時才會載入的（那時候 scipy 已經在背景載好了）。"""
    later = {"magic/gui/afm_page.py", "magic/afm/measure.py", "magic/afm/process.py", "magic/layout/router.py", "magic/layout/dirt.py",
             "magic/layout/flakes.py", "magic/layout/autoalign.py", "magic/layout/flake_find.py"}
    bad = []
    for d, _s, names in os.walk(os.path.join(ROOT, "magic")):
        for n in names:
            p = os.path.join(d, n)
            rel = os.path.relpath(p, ROOT).replace(os.sep, "/")
            if n.endswith(".py") and rel not in later and n != "selftest.py" and _top_level_imports(p) & {"scipy", "pandas"}:
                bad.append(rel)
    assert not bad, f"一載入就用到 scipy／pandas：{bad}"
    for rel in later:                                        # 名單裡的不能被開軟體時就會載入的檔用到
        mod = rel.rsplit("/", 1)[1][:-3]
        for first in ("app", "page", "figure_panel", "files_panel", "records_panel", "params_panel", "launcher", "widgets", "samples_page"):
            with open(os.path.join(ROOT, "magic", "gui", first + ".py"), encoding="utf-8") as fh:
                for n in ast.parse(fh.read()).body:
                    names = {a.name for a in n.names} | {(n.module or "").rsplit(".", 1)[-1]} if isinstance(n, ast.ImportFrom) else set()
                    assert mod not in names, f"{first}.py 一載入就會載入 {rel}"


def test_lazy_pandas_is_the_real_one():
    import pandas

    from magic.core.lazy import pd
    assert pd.DataFrame is pandas.DataFrame and isinstance(pandas.DataFrame(), pd.DataFrame) and pd.__version__ == pandas.__version__
    with pytest.raises(AttributeError):
        pd.no_such_thing


def test_skipping_the_long_docs_puts_the_function_back(monkeypatch):
    """載入 matplotlib 時不產生給 help() 看的說明：載完（或載入失敗）都要放回去。"""
    import matplotlib
    import matplotlib.artist as A

    from magic.gui import launcher as L
    keep = A.kwdoc
    monkeypatch.setattr(matplotlib, "use", lambda *a, **k: seen.append(A.kwdoc("x")))
    seen = []
    try:
        L._load_matplotlib()
    except ImportError:                                      # 沒有螢幕的雲端
        pass
    assert seen == [""] and A.kwdoc is keep and len(A.kwdoc(A.Artist)) > 100

    def broken(*a, **k):
        raise RuntimeError("壞了")
    monkeypatch.setattr(matplotlib, "use", broken)
    with pytest.raises(RuntimeError):
        L._load_matplotlib()
    assert A.kwdoc is keep


def test_a_missing_package_is_still_reported_when_opening(monkeypatch):
    """scipy、pandas 晚一點才載入，沒裝的話還是開軟體時就要說，不是等到要畫圖才壞掉。"""
    import importlib.util as U

    from magic.gui import launcher as L
    L._check_packages()
    real = U.find_spec
    monkeypatch.setattr(U, "find_spec", lambda n, *a: None if n == "scipy" else real(n, *a))
    with pytest.raises(ModuleNotFoundError, match="scipy"):
        L._check_packages()


def test_erf_still_works_in_custom_formulas():
    import numpy as np

    from magic.core import customfit as C
    f, names = C.parse("a*erf(x)")
    assert names == ["a"] and np.allclose(f(np.array([0.0, 1.0]), a=2.0), [0.0, 2 * 0.8427007929])


# ---------------------------------------------------------------------------------------------- 背景在算東西時畫面照樣順
@pytest.fixture
def share():
    from magic.core import gilshare as G
    was = G._on
    G.uninstall()
    yield G
    G.uninstall()
    if was:
        G.install()


def test_one_job_switches_fast_and_many_jobs_do_not_fight(share, monkeypatch):
    """一件背景工作用最短的間隔；兩件以上在 Windows 用 1 ms（最短的會讓它們一直互相換手，慢 3～20 倍）。"""
    monkeypatch.setattr(share.os, "cpu_count", lambda: 4)
    assert (share.MANY == 0.001) == (os.name == "nt") and share.SOLO < 0.001
    share.MANY, many = 0.001, share.MANY
    try:
        assert share.install() and sys.getswitchinterval() == pytest.approx(share.SOLO)
        with share.working():
            assert share.running() == 1 and sys.getswitchinterval() == pytest.approx(share.SOLO)
            with share.working():
                assert share.running() == 2 and sys.getswitchinterval() == pytest.approx(0.001)
            assert sys.getswitchinterval() == pytest.approx(share.SOLO)
        with pytest.raises(ZeroDivisionError):
            with share.working():
                1 / 0
        assert share.running() == 0
    finally:
        share.MANY = many


def test_a_single_core_computer_is_left_alone(share, monkeypatch):
    monkeypatch.setattr(share.os, "cpu_count", lambda: 1)
    assert not share.install()
    with share.working():
        assert sys.getswitchinterval() == pytest.approx(share.DEFAULT)


def test_every_background_job_is_counted():
    """新加的背景執行緒如果會算東西，要包 gilshare.working()；純粹等網路的不用。這裡列出目前看過的。"""
    import re
    seen = {"magic/gui/app.py": 5, "magic/gui/flake_page.py": 1, "magic/gui/sheet_setup.py": 1, "magic/fab/flakelib.py": 1, "magic/ai/link.py": 2,
            "magic/gui/startup_trace.py": 1, "magic/gui/stallwatch.py": 1}
    got = {}
    for d, _s, names in os.walk(os.path.join(ROOT, "magic")):
        for n in names:
            if n.endswith(".py") and n != "selftest.py" and "yeep_core" not in d:
                p = os.path.join(d, n)
                with open(p, encoding="utf-8") as fh:
                    k = len(re.findall(r"threading\.Thread\(", fh.read()))
                if k:
                    got[os.path.relpath(p, ROOT).replace(os.sep, "/")] = k
    assert got == seen, "背景執行緒的數目變了：會算東西的要用 gilshare.working() 包起來，再改這張表"


def test_pages_get_their_button_styles_when_needed():
    from magic.gui import theme as T
    asked = []
    keep, T.LATER = T.LATER, {"PPMS": "style"}
    real, T.setup_ttk = T.setup_ttk, lambda st, k, p: asked.append((st, k, p))
    try:
        T.need_style("Raman")
        T.need_style("PPMS")
        T.need_style("PPMS")
        assert asked == [("style", "PPMS", "PPMS.")] and not T.LATER
    finally:
        T.LATER, T.setup_ttk = keep, real
