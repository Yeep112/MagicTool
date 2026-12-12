"""共用的待同步摘要（yeep_core/sharedqueue.py）與說明對照介面（yeep_core/helprefs.py）。全部在暫存資料夾，不碰你電腦上的。"""
import time

import pytest

from magic.yeep_core import helprefs as H
from magic.yeep_core import sharedqueue as SQ


@pytest.fixture()
def qdir(tmp_path, monkeypatch):
    monkeypatch.setenv("YEEP_QUEUES", str(tmp_path / "queues"))
    return tmp_path / "queues"


def test_write_read_and_skip_unchanged(qdir):
    now = time.time()
    items = [{"kind": "Telegram 通知", "t": now - 60, "label": "run 1"}, {"kind": "Telegram 通知", "t": now, "label": "run 2"}]
    assert SQ.write("lta", items, now=now)
    assert not SQ.write("lta", items, now=now)              # 沒變：不寫
    d = SQ.read("lta", now=now)
    assert d["count"] == 2 and d["name"] == "LowTempAnalysis" and d["items"][0]["label"] == "run 1"
    assert set(SQ.read_all(now=now)) == {"lta"} and SQ.read_all(exclude="lta", now=now) == {}
    assert SQ.others_text(exclude="magic", now=now) == "LowTempAnalysis 有 2 筆待送"
    assert SQ.read("lta", now=now + 31 * 86400) is None    # 一個月沒更新的不算
    assert SQ.write("lta", [], now=now) and SQ.read("lta", now=now) is None


def test_many_items_counted_but_capped(qdir):
    items = [{"kind": "k", "t": i + 1, "label": str(i)} for i in range(SQ.MAX_ITEMS + 30)]
    SQ.write("magic", items, now=100)
    d = SQ.read("magic", now=100)
    assert d["count"] == SQ.MAX_ITEMS + 30 and len(d["items"]) == SQ.MAX_ITEMS


def test_stale_reminds_once_per_batch(qdir):
    now = 1_000_000_000.0
    old = [{"kind": "k", "t": now - 8 * 86400, "label": "a"}, {"kind": "k", "t": now - 60, "label": "b"}, {"kind": "k", "t": 0}]
    assert SQ.stale(old, now) == 1 and SQ.oldest(old) == now - 8 * 86400
    assert SQ.remind_due("magic", old, now)
    assert not SQ.remind_due("magic", old, now + 3600)      # 同一批不再提醒
    new = [{"kind": "k", "t": now - 7.5 * 86400, "label": "c"}]
    assert SQ.remind_due("magic", new, now)                 # 換了一批又排太久：再提醒
    assert not SQ.remind_due("magic", [{"kind": "k", "t": now - 60}], now)
    assert SQ.stale_text(2) == "有 2 筆排了超過 7 天還沒送出"
    assert SQ.recovered_text(3) == "已連線，補送 3 筆" and "1 筆送不出去" in SQ.recovered_text(3, 1)


def test_parse_time():
    t = SQ.parse_time("2026-12-11 13:05")
    assert t and time.strftime("%Y-%m-%d %H:%M", time.localtime(t)) == "2026-12-11 13:05"
    assert SQ.parse_time("昨天") is None


def test_helprefs_find_and_check():
    tabs = {"外觀": ["離線模式", "⌫ 清理暫存", "曲線配色"], "AI 連線": ["權限"], "更新": ["檢查更新"]}
    src = [("a:1", "按 ⚙ 設定 →「外觀」勾「離線模式」就好"), ("a:2", "⚙ 設定 → AI 連線 打開"),
           ("a:3", "⚙ 設定 → 外觀「清理暫存」"), ("a:4", "⚙ 設定 裡修改"), ("a:5", "⚙ 設定 → 外觀 →「曲線配色…」")]
    assert H.find_refs(src[0][1], tabs) == [("外觀", "離線模式")]
    assert H.find_refs(src[1][1], tabs) == [("AI 連線", None)]
    assert H.check(src, tabs) == []
    bad = H.check([("b:1", "⚙ 設定 →「外觀」勾「自動關機」"), ("b:2", "⚙ 設定 → 網路 打開")], tabs)
    assert [w for w, _ in bad] == ["b:1", "b:2"] and "自動關機" in bad[0][1] and "網路" in bad[1][1]
