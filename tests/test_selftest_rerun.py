"""發佈前檢查：沒過的記下來、下次先重跑（magic/selftest.py 的 save_last / load_last / quick_rerun）。"""
import os

from magic import selftest as ST


def test_save_and_load_last(tmp_path):
    rep = ST.Report(lambda m: None)
    rep.check("會過的", lambda: None)
    assert rep.fail_info == []

    def bad():
        raise AssertionError("沒過")
    rep.check("不會過的", bad)
    assert rep.failed == ["不會過的"] and rep.fail_info == [{"check": "不會過的", "gui": []}]
    ST.save_last(str(tmp_path), rep)
    d = ST.load_last(str(tmp_path))
    assert d and d["failed"][0]["check"] == "不會過的" and d["version"]
    ok = ST.Report(lambda m: None)                                  # 全部過了：紀錄刪掉
    ST.save_last(str(tmp_path), ok)
    assert ST.load_last(str(tmp_path)) is None and not os.path.exists(tmp_path / ST.LAST_FILE)


def test_report_records_gui_function_from_traceback():
    rep = ST.Report(lambda m: None)

    def go():
        ST._gui_wheel(None, None, None)                             # 會在 _gui_wheel 裡面出錯
    rep.check("軟體視窗", go)
    assert rep.fail_info[0]["gui"] == ["_gui_wheel"]


def test_quick_rerun_nongui(tmp_path, monkeypatch):
    monkeypatch.setenv("MAGIC_DATA", str(tmp_path / "appdata"))
    lines = []
    res, still = ST.quick_rerun({"time": "t", "version": "v", "failed": [{"check": "設定與工具", "gui": []}]},
                                lines.append, str(tmp_path))
    assert res is True, "\n".join(lines)
    assert any("上次沒過的都過了" in l for l in lines)
    res, still = ST.quick_rerun({"failed": [{"check": "介面流暢度", "gui": []}]}, lines.append, str(tmp_path))
    assert res is None                                              # 流暢度沒辦法單獨重跑：直接跑完整的


def test_quick_rerun_reports_still_failing(tmp_path, monkeypatch):
    monkeypatch.setenv("MAGIC_DATA", str(tmp_path / "appdata"))

    def boom(tmp):
        raise AssertionError("還是壞的")
    monkeypatch.setattr(ST, "check_settings_and_tools", boom)
    lines = []
    res, still = ST.quick_rerun({"failed": [{"check": "設定與工具", "gui": []}]}, lines.append, str(tmp_path))
    assert res is False and still[0]["check"] == "設定與工具"
