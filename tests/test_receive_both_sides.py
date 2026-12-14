"""v0.64.0：資料夾雙擊的收更新和 Yeep Hub 的收更新互相提醒（yeep-core receivemark，開發資料夾的 .git/yeep-receive.json）；
等雲端測試時，連「整個 workflow 還在排隊」也要等（測試、AI 程式審查是兩個 workflow）。"""
import json
import subprocess
import sys
from unittest import mock

from magic import updater as U
from magic.yeep_core import receivemark as RM


def _api_for(check_runs, workflow_runs):
    def fake(url, timeout=10):
        if "/actions/runs?" in url:
            return json.dumps({"workflow_runs": workflow_runs}).encode()
        return json.dumps({"check_runs": check_runs}).encode()
    return fake


def test_queued_workflow_is_not_success():
    review = [{"name": "AI 程式審查", "status": "completed", "conclusion": "success"}]
    with mock.patch.object(U, "_api", side_effect=_api_for(review, [{"name": "測試", "status": "queued"}])):
        st, msg = U.ci_status("o/r", "abc")
    assert st == "running" and "測試（排隊中）" in msg
    with mock.patch.object(U, "_api", side_effect=_api_for(review, [{"name": "測試", "status": "completed"}])):
        assert U.ci_status("o/r", "abc")[0] == "success"


def test_other_side_receiving_blocks(tmp_path):
    (tmp_path / ".git").mkdir()
    other = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        RM.start(str(tmp_path), "0.64.0", by="yeephub", pid=other.pid)
        logs = []
        called = []
        ok = U.receive(log=logs.append, root=str(tmp_path), do_publish=lambda *a, **k: called.append(1),
                       notify=lambda *a, **k: None)
        assert ok is False and not called
        assert any("Yeep Hub正在收" in x and "不要同時收" in x for x in logs), logs
        assert RM.read(str(tmp_path))["pid"] == other.pid          # 對方的紀錄沒被動到
    finally:
        other.kill()
        other.wait()


def test_nothing_received_keeps_last_record(tmp_path):
    (tmp_path / ".git").mkdir()
    root = str(tmp_path)
    RM.start(root, "0.63.0", by="yeephub", pid=None)
    RM.finish(root, "published", "0.63.0")
    before = RM.read(root)
    logs = []
    with mock.patch.object(U, "net_ok", return_value=False), mock.patch.object(U, "find_git", return_value="git"), \
            mock.patch.object(U.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, "", "")):
        assert U.receive(log=logs.append, root=root, notify=lambda *a, **k: None) is False
    assert any("上次收更新：" in x and "從Yeep Hub收了 v0.63.0（已發佈）" in x for x in logs), logs
    assert RM.read(root) == before                                  # 離線、什麼都沒收：不蓋掉上一次


def test_receive_keeps_last_lines_for_yeep_hub(tmp_path):
    """收完把印出來的最後幾行存進 .git/yeep-receive.json（yeep-core 1.5.0）：在資料夾雙擊收的那次沒發佈，Yeep Hub 卡片和 AI 也看得到原因。"""
    (tmp_path / ".git").mkdir()
    root = str(tmp_path)

    def fake(log=print, state=None, **kw):
        log("3/4 套用並測試…")
        log("✗ 介面流暢度沒過：SQUID → Raman 192 ms")
        state["version"] = "0.64.0"
        return False
    with mock.patch.object(U, "_receive", side_effect=fake):
        assert U.receive(log=lambda *a, **k: None, root=root, notify=lambda *a, **k: None) is False
    rec = RM.read(root)
    assert rec["result"] == "not_published" and rec["version"] == "0.64.0", rec
    assert "介面流暢度沒過" in "\n".join(rec.get("tail") or []), rec
