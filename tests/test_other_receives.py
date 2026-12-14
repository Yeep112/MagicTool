"""v0.64：同一台電腦上別的 Yeep 軟體正在收更新時，先等它收完再量流暢度（兩個一起跑數字會慢好幾倍）。"""
import json
import os
import time

from magic import selftest as S
from magic.yeep_core import tmpfiles


def _mark(folder, state, pid):
    os.makedirs(os.path.join(folder, ".git"), exist_ok=True)
    rec = {"state": state, "pid": pid, "by": "folder", "version": "2.53.0", "started": time.time()}
    with open(os.path.join(folder, ".git", "yeep-receive.json"), "w", encoding="utf-8") as f:
        json.dump(rec, f)


def test_other_receives_finds_running_sibling(monkeypatch):
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    root = tmpfiles.mkdtemp("magic_recv_")
    try:
        here = os.path.join(root, "MagicTool")
        other = os.path.join(root, "LowTempAnalysis")
        done = os.path.join(root, "pennyworth")
        os.makedirs(here)
        _mark(here, "running", os.getpid())                  # 自己不算
        _mark(other, "running", os.getpid())                 # 這個行程還活著 → 正在收
        _mark(done, "finished", os.getpid())
        got = S.other_receives(here)
        assert [n for n, _d in got] == ["LowTempAnalysis"], got
        assert "正在收" in got[0][1]
    finally:
        tmpfiles.remove(root)


def test_wait_other_receives_waits_then_reports(monkeypatch):
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)       # 雲端不等；這裡測使用者電腦上的行為
    seq = [[("LowTempAnalysis", "x")], [("LowTempAnalysis", "x")], []]
    t = [0.0]
    logs = []

    def check():
        return seq.pop(0) if seq else []

    def sleep(dt):
        t[0] += dt
    left = S.wait_other_receives(logs.append, max_wait=60, poll=10, check=check, sleep=sleep, clock=lambda: t[0])
    assert left == [] and t[0] == 20 and "先等它收完" in logs[0] and "開始量" in logs[-1]
    # 一直沒收完：等到上限照樣量，說清楚數字可能偏慢
    t[0] = 0.0
    left = S.wait_other_receives(logs.append, max_wait=30, poll=10, check=lambda: [("Tallomi", "y")],
                                 sleep=sleep, clock=lambda: t[0])
    assert left and "偏慢" in logs[-1]
    assert S.wait_other_receives(None, check=lambda: []) == []


def test_cloud_does_not_wait(monkeypatch):
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    assert S.wait_other_receives(None, check=lambda: [("X", "y")]) == []
