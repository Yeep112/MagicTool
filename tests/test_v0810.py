"""v0.81.0：量流暢度之前等電腦安靜（不管是哪個程式在吃 CPU）、開軟體紀錄的日期提醒。"""
import os
import time

import pytest

from magic import selftest as ST
from magic.yeep_core import tmpfiles


def _clock():
    t = {"now": 0.0}

    def clock():
        t["now"] += 10.0
        return t["now"]
    return clock


def test_wait_cpu_quiet(monkeypatch):
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    logs = []
    assert ST.wait_cpu_quiet(logs.append, sample=lambda: None) is None and not logs, "量不到（不是 Windows）就不等"
    assert ST.wait_cpu_quiet(logs.append, sample=lambda: 0.3) == 0.3 and not logs, "電腦不忙：不等、不印"
    seq = iter([3.0, 2.5, 0.4, 2.0, 0.5, 0.6])              # 中間安靜一次不算，要連續兩次
    v = ST.wait_cpu_quiet(logs.append, sample=lambda: next(seq), clock=_clock())
    assert v == 0.6 and "⏸" in logs[0] and "安靜下來了" in logs[-1]
    logs.clear()
    v = ST.wait_cpu_quiet(logs.append, max_wait=45, sample=lambda: 4.0, clock=_clock())
    assert v == 4.0 and "照樣量" in logs[-1], "一直很忙：等到時間就照樣量（不會卡住收更新）"
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    assert ST.wait_cpu_quiet(logs.append, sample=lambda: 9.0) is None, "雲端不等"


def test_cpu_busy_cores_shape():
    v = ST.cpu_busy_cores(0.05)
    assert v is None or 0.0 <= v <= (os.cpu_count() or 1) + 0.01
    if os.name != "nt":
        assert v is None


def test_startup_summary_says_when_old():
    pytest.importorskip("tkinter")
    from magic.gui import startup_trace as STR
    d = tmpfiles.mkdtemp("magic_v0810_")
    try:
        p = os.path.join(d, "startup.log")
        old = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(time.time() - 12 * 86400))
        with open(p, "w", encoding="utf-8") as f:
            f.write(f"{STR.HEAD}{old}　v0.61.0\n  [      0 ms] 載入：5 ms\n  前 20 秒最長卡住：2142 ms\n\n")
        assert "12 天前的紀錄" in STR.last_summary(p)[0]
        new = time.strftime("%Y-%m-%d %H:%M:%S")
        with open(p, "a", encoding="utf-8") as f:
            f.write(f"{STR.HEAD}{new}　v0.81.0\n  前 20 秒最長卡住：80 ms\n\n")
        head = STR.last_summary(p)[0]
        assert "v0.81.0" in head and "天前" not in head
    finally:
        tmpfiles.remove(d)


def test_wait_pc_normal():
    logs = []
    assert ST.wait_pc_normal(lambda: 120.0, 110.0, logs.append) == (120.0, None) and not logs, "不慢：不等、不印"
    assert ST.wait_pc_normal(lambda: 300.0, None, logs.append) == (300.0, None), "沒有平常的數字可以比：不等"
    seq = iter([230.0, 220.0, 150.0])
    slept = []
    b, slow = ST.wait_pc_normal(lambda: next(seq), 110.0, logs.append, sleep=slept.append, clock=_clock())
    assert (b, slow) == (150.0, None) and len(slept) == 2 and "恢復了" in logs[-1] and "⏸" in logs[0]
    logs.clear()
    b, slow = ST.wait_pc_normal(lambda: 225.0, 110.0, logs.append, max_wait=45, sleep=lambda s: None, clock=_clock())
    assert b == 225.0 and abs(slow - 225 / 110) < 1e-9 and "重新開機" in logs[-1], "一直慢：照樣量，但要明講"

    def boom():
        raise RuntimeError("量不到")
    assert ST.wait_pc_normal(boom, 110.0, logs.append) == (None, None)
    assert 0 < ST.CPU_QUIET <= 0.6 and ST.PC_SLOW == 1.5
