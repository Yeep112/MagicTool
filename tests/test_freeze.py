"""整個停住再也沒回來（v0.125.0）：下次打開記下停在哪裡；只在這台電腦、AI 連線讀不到。"""
import os
import re
import zipfile

import pytest


class FakeRoot:
    def after(self, ms, fn):
        return 1

    def after_cancel(self, job):
        pass


LEFT = """Timeout (0:00:30)!
Thread 0x01 (most recent call first):
  File "D:\\people\\someone\\MagicTool\\magic\\gui\\afm_page.py", line 93 in draw
  File "D:\\people\\someone\\anaconda3\\lib\\tkinter\\__init__.py", line 1504 in mainloop
"""


@pytest.fixture
def logs(tmp_path, monkeypatch):
    pytest.importorskip("tkinter")
    from magic.core import settings
    from magic.gui import launcher
    monkeypatch.setattr(settings, "data_dir", lambda: tmp_path)
    monkeypatch.setattr(settings, "log_dir", lambda: tmp_path / "logs")
    monkeypatch.setattr(launcher, "log_dir", lambda: str(tmp_path / "logs"))
    monkeypatch.setattr(launcher, "LAST_HANG", False)
    (tmp_path / "logs").mkdir()
    return tmp_path / "logs"


def test_killed_while_frozen_is_kept_once(logs):
    from magic.gui import launcher
    (logs / "hang.log").write_text(LEFT, encoding="utf-8")
    launcher.watch_hang(FakeRoot()).stop()
    text = (logs / "freeze.log").read_text(encoding="utf-8")
    assert launcher.LAST_HANG and 'File "gui/afm_page.py", line 93 in draw' in text
    assert "someone" not in text, "資料夾裡有使用者名稱：不寫進去"
    launcher.watch_hang(FakeRoot()).stop()                       # 正常關掉：下次不再說
    assert (logs / "freeze.log").read_text(encoding="utf-8") == text
    assert not (logs / "hang.log").exists()


def test_ai_cannot_read_it_but_the_report_has_it(logs, tmp_path):
    from magic.ai import devinfo
    from magic.core import report
    (logs / "freeze.log").write_text("停在 XYZZY\n", encoding="utf-8")
    assert "XYZZY" not in str(devinfo.diagnostics())
    fp = report.make_report(tmp_path / "out")
    with zipfile.ZipFile(fp) as z:
        assert "停在 XYZZY" in z.read("logs/freeze.log").decode("utf-8")


def test_the_window_starts_and_stops_it():
    from magic.gui import launcher
    with open(launcher.__file__, encoding="utf-8") as f:
        src = f.read()
    assert re.search(r"watch = watch_hang\(root\)\n.*?root\.mainloop\(\)\n.*?watch\.stop\(\)", src, re.S)
    assert os.path.basename(launcher.__file__) == "launcher.py"
