"""v0.63 離線優先：待送清單、網路錯誤判斷、補送順序、Google Sheet 離線副本（只用合成資料，不連網）。"""
import socket
import urllib.error

import pytest

from magic.core import offline as OF


@pytest.fixture(autouse=True)
def _no_forced():
    OF.set_forced(False)
    yield
    OF.set_forced(False)


def test_outbox_persists_and_orders(tmp_path):
    p = tmp_path / "ob" / "etch.json"
    ob = OF.Outbox(p)
    a = ob.add("etch_append", {"rec": {"Record ID": "A"}}, note="A")
    b = ob.add("etch_update", {"rid": "A", "new": {"x": 1}})
    assert len(ob) == 2 and [j["id"] for j in ob.pending()] == [a, b]
    ob2 = OF.Outbox(p)                                   # 重開軟體也還在、順序一樣
    assert [j["id"] for j in ob2.pending()] == [a, b]
    assert ob2.mark_error(b, "找不到那一列")
    assert [j["id"] for j in ob2.failed()] == [b] and len(ob2.pending()) == 1
    assert ob2.retry_failed() == 1 and not ob2.failed()
    assert ob2.replace(a, {"rec": {"Record ID": "A", "Sample": "S2"}}, note="S2")
    assert OF.Outbox(p).pending()[0]["payload"]["rec"]["Sample"] == "S2"
    assert ob2.remove([a, b]) == 2 and len(OF.Outbox(p)) == 0


def test_outbox_broken_file_is_empty(tmp_path):
    p = tmp_path / "bad.json"
    p.write_text("{not json", encoding="utf-8")
    assert len(OF.Outbox(p)) == 0


def test_is_network_error():
    from magic.etching.store import SheetError
    assert OF.is_network_error(urllib.error.URLError("x"))
    assert OF.is_network_error(socket.timeout("timed out"))
    assert OF.is_network_error(ConnectionResetError())
    assert OF.is_network_error(urllib.error.HTTPError("u", 503, "busy", {}, None))
    assert not OF.is_network_error(urllib.error.HTTPError("u", 404, "nf", {}, None))
    try:                                                 # 包成 SheetError（在 except 裡丟出）也認得
        try:
            raise urllib.error.URLError("[Errno 11001] getaddrinfo failed")
        except OSError as e:
            raise SheetError(f"連不到 Apps Script：{e}")
    except SheetError as wrapped:
        assert OF.is_network_error(wrapped)
    assert not OF.is_network_error(SheetError("Google Sheet 裡找不到對應的那一列"))
    assert not OF.is_network_error(FileNotFoundError("service_account.json"))
    assert not OF.is_network_error(ValueError("bad"))


def test_flush_stops_on_network_and_skips_bad(tmp_path):
    ob = OF.Outbox(tmp_path / "o.json")
    ids = [ob.add("etch_append", {"n": i}) for i in range(4)]
    seen = []

    def send(p):
        seen.append(p["n"])
        if p["n"] == 1:
            raise ValueError("找不到那一列")              # 不是網路：標成送不出去，繼續送下一筆
        if p["n"] == 2:
            raise urllib.error.URLError("no network")    # 網路：停下來，後面的留著

    res = OF.flush(ob, {"etch_append": send})
    assert res == {"sent": 1, "failed": 1, "offline": True, "error": "<urlopen error no network>"}
    assert seen == [0, 1, 2]
    assert [j["id"] for j in ob.pending()] == ids[2:] and [j["id"] for j in ob.failed()] == [ids[1]]
    res = OF.flush(ob, {"etch_append": lambda p: None})  # 網路回來：剩下的照順序送完；送不出去的不自動再送
    assert res["sent"] == 2 and not res["offline"] and len(ob) == 1
    res = OF.flush(ob, {"etch_append": lambda p: None}, include_failed=True)   # 按「現在送出」：那一筆也再試
    assert res["sent"] == 1 and len(ob) == 0


def test_flush_unknown_kind(tmp_path):
    ob = OF.Outbox(tmp_path / "o.json")
    ob.add("mystery", {})
    assert OF.flush(ob, {})["failed"] == 1 and len(ob.failed()) == 1


def test_backoff_and_forced():
    b = OF.Backoff()
    assert [b.next() for _ in range(6)] == [60, 120, 300, 600, 600, 600]
    b.reset()
    assert b.next() == 60
    OF.set_forced(True)
    assert OF.forced() and OF.online(hosts=("www.google.com",)) is False      # 離線模式：不連網


def _settings():
    return {"etching": {"gsheet_key": "SYNTHETIC_KEY_123", "gsheet_gid": "0"}}


def test_sheet_read_uses_cache_when_offline(tmp_path, monkeypatch):
    from magic.etching import gsync
    from magic.etching.store import SheetError
    monkeypatch.setenv("MAGIC_DATA", str(tmp_path / "appdata"))
    values = [["Date", "Sample", "Record ID"], ["2026-01-02", "SynthA", "r1"]]
    monkeypatch.setattr(gsync, "read_values", lambda s: (values, "公開連結"))
    df, how = gsync.read(_settings())
    assert how == "公開連結" and len(df) == 1

    def boom(s):
        raise SheetError("讀不到 Google Sheet：連不到")
    monkeypatch.setattr(gsync, "read_values", boom)
    df, how = gsync.read(_settings())                   # 沒網路：用剛剛存的副本
    assert how.startswith("離線副本") and len(df) == 1 and df.iloc[0]["Sample"] == "SynthA"
    with pytest.raises(SheetError):                     # ☁ 同步比對：不能用舊副本
        gsync.read(_settings(), allow_cache=False)
    other = {"etching": {"gsheet_key": "OTHER_KEY_456"}}
    with pytest.raises(SheetError):                     # 別張表的副本不算
        gsync.read(other)
    OF.set_forced(True)
    monkeypatch.setattr(gsync, "read_values", lambda s: pytest.fail("離線模式不應該連網"))
    df, how = gsync.read(_settings())
    assert "離線模式" in how and len(df) == 1


def test_append_if_missing_skips_existing(monkeypatch):
    from magic.etching import gsync

    from magic.etching.store import HEADERS
    head = list(HEADERS)
    row = [""] * len(head)
    row[head.index("Record ID")] = "r1"

    class FakeSheet:
        def __init__(self):
            self.rows = [head, row]
            self.appended = []

        def values(self):
            return [list(r) for r in self.rows]

    sheet = FakeSheet()
    monkeypatch.setattr(gsync, "writer", lambda s: sheet)
    monkeypatch.setattr(gsync, "append_records", lambda sh, recs, values=None: sheet.appended.extend(recs))
    assert gsync.append_if_missing({"Record ID": "r1", "Sample": "SynthA"}, _settings()) is False
    assert gsync.append_if_missing({"Record ID": "r2", "Sample": "SynthB"}, _settings()) is True
    assert [r["Record ID"] for r in sheet.appended] == ["r2"]
