"""v0.62：開發途中只跑某幾項（python -m magic selftest --only 關鍵字）；發佈前一定整套跑。"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from magic import selftest as S  # noqa: E402


def test_run_only_picks_matching(monkeypatch):
    called = []
    monkeypatch.setattr(S, "_nongui_checks", lambda paths, tmp: [("蝕刻速率", lambda: called.append("蝕刻")),
                                                                ("讀檔", lambda: 1 / 0)])
    monkeypatch.setattr(S, "_rerunnable", lambda: set())
    monkeypatch.setattr(S, "check_imports", lambda: None)
    import magic.testdata as TD
    monkeypatch.setattr(TD, "write_all", lambda d: {})
    lines = []
    assert S.run_only(["蝕刻"], log=lines.append) is True
    assert called == ["蝕刻"], "沒選到的（讀檔）不能跑"
    assert any("發佈前一定要整套跑" in x for x in lines)


def test_run_only_reports_failure(monkeypatch):
    monkeypatch.setattr(S, "_nongui_checks", lambda paths, tmp: [("讀檔", lambda: 1 / 0)])
    monkeypatch.setattr(S, "_rerunnable", lambda: set())
    monkeypatch.setattr(S, "check_imports", lambda: None)
    import magic.testdata as TD
    monkeypatch.setattr(TD, "write_all", lambda d: {})
    assert S.run_only(["讀檔"], log=lambda m: None) is False


def test_list_items_names():
    lines = []
    ng, gf = S.list_items(log=lines.append)
    assert "蝕刻速率" in ng and "讀檔" in ng and len(gf) > 20
    out = "\n".join(lines)
    assert "--only" in out and gf[0] in out
