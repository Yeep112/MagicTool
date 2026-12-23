"""v0.96.0：AFM 頁還沒選檔時的提示不能比圖寬（最小視窗下以前往左超出 4–6 px）。不開視窗：讀程式。"""
import ast
import os

ROOT = os.path.dirname(os.path.dirname(__file__))


def _src(path, name):
    tree = ast.parse(open(os.path.join(ROOT, *path), encoding="utf-8").read())
    return next(ast.unparse(n) for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == name)


def test_afm_empty_hint_is_centered_on_the_figure_and_split():
    src = _src(("magic", "gui", "afm_page.py"), "_empty")
    assert "transform=self.fig.transFigure" in src, "對著整張圖置中：影像那一格在最小視窗只有 180 px 寬"
    assert "transAxes" not in src
    assert src.count("\\n") >= 2, "提示要分成三行（一行太長）"


def test_light_run_checks_layout_with_afm_still_empty():
    src = open(os.path.join(ROOT, "magic", "selftest.py"), encoding="utf-8").read()
    part = src.split("if _LIGHT[\"on\"]:", 1)[1].split("return", 1)[0]
    assert "_gui_layout(app, root, pump)" in part and "_gui_afm(" not in part
