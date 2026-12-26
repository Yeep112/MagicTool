"""v0.115.0：開軟體變快（scipy、pandas 晚一點載入）、背景在算東西時畫面照樣順。"""
import os
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _run(code):
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    r = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env, capture_output=True, text=True, encoding="utf-8", timeout=120)
    assert r.returncode == 0, r.stderr[-1500:]
    return r.stdout.strip()


def test_opening_the_app_does_not_load_scipy_or_pandas():
    """看到視窗之前不要載入 scipy、pandas（佔開軟體時間的一半）：分析模組只在真的要算時才 import。"""
    out = _run("import sys\n"
               "from magic.gui import launcher as L\n"
               "import matplotlib; matplotlib.use('Agg'); matplotlib.use = lambda *a, **k: None\n"        # 沒有螢幕的雲端也能跑
               "try:\n    L._load_matplotlib()\nexcept ImportError:\n    pass\n"
               "from magic.core.registry import load_analyses, LOAD_ERRORS\n"
               "n = sum(len(v) for v in load_analyses().values())\n"
               "import magic.gui.app\n"
               "print(n, [m for m in ('scipy', 'pandas') if m in sys.modules], LOAD_ERRORS)")
    n, rest = out.splitlines()[-1].split(" ", 1)
    assert int(n) >= 35 and rest == "[] {}", f"開軟體時多載入了：{rest}（分析模組用 from ..core.lazy import pd，scipy 寫在函式裡）"


def test_lazy_pandas_is_the_real_one():
    import pandas

    from magic.core.lazy import Lazy, pd
    assert pd.DataFrame is pandas.DataFrame and isinstance(pandas.DataFrame(), pd.DataFrame) and pd.__version__ == pandas.__version__
    fresh = Lazy("json")
    assert "還沒載入" in repr(fresh) and fresh.loads("[1]") == [1] and "載入了" in repr(fresh)
    with pytest.raises(AttributeError):
        fresh.no_such_thing
    with pytest.raises(ModuleNotFoundError):
        Lazy("no_such_package_xyz").anything


def test_skipping_the_long_docs_changes_nothing_else():
    """載入 matplotlib 時不產生給 help() 看的說明：函式要放回去，圖形的設定照常。"""
    out = _run("from magic.gui import launcher as L\n"
               "import matplotlib; matplotlib.use('Agg'); matplotlib.use = lambda *a, **k: None\n"
               "try:\n    L._load_matplotlib()\nexcept ImportError:\n    pass\n"
               "import matplotlib.artist as A\nfrom matplotlib.lines import Line2D\nfrom matplotlib.figure import Figure\n"
               "ax = Figure().add_subplot(); ln, = ax.plot([1, 2], lw=3, marker='o', ms=4); ln.set(color='red', alpha=0.5)\n"
               "print(len(A.kwdoc(Line2D)) > 500, ln.get_linewidth(), ln.get_markersize(), ln.get_color())")
    assert out.splitlines()[-1] == "True 3.0 4.0 red"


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
