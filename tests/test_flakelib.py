"""Flake 資料庫（magic/fab/flakelib）：存在這台電腦、同步到試算表的「Flake 資料庫」分頁（用假的 Apps Script）。"""
from magic.fab import flakelib as FLB


class _App:
    pages = {}
    settings = {}


class _Fake:
    def __init__(self, fail=None):
        self.calls = []
        self.fail = fail

    def call(self, action, **kw):
        if self.fail:
            raise RuntimeError(self.fail)
        self.calls.append((action, kw))
        return {"ok": True, "rows": [2]}


def test_add_and_sync(tmp_path, monkeypatch):
    p = str(tmp_path / "lib.json")
    f = {"name": "graphene", "pts": [[0, 0], [10, 0], [10, 5], [0, 5]], "thickness": 1.2}
    r = FLB.add_local(_App(), f, {"sample": "901", "name": "d1"}, p)
    assert r["material"] == "graphene" and r["size"] == "10.0 × 5.0" and r["area_um2"] == 50.0
    assert FLB.load(p)[0]["synced"] is False
    fake = _Fake()
    monkeypatch.setattr(FLB, "writer", lambda settings: fake)
    n, err = FLB.sync({}, p)
    assert (n, err) == (1, None)
    action, kw = fake.calls[0]
    assert action == "append" and kw["create"] is True and kw["header"][1] == FLB.COLUMNS
    cells = dict(kw["rows"][0])
    assert cells[2] == "901" and cells[3] == "graphene" and cells[4] == "1.2"
    assert FLB.load(p)[0]["synced"] is True
    assert FLB.sync({}, p) == (0, None)                      # 已經同步過的不會再寫


def test_sync_missing_tab_message(tmp_path, monkeypatch):
    p = str(tmp_path / "lib.json")
    FLB.add_local(_App(), {"name": "hBN", "pts": [[0, 0], [1, 0], [1, 1]]}, {}, p)
    monkeypatch.setattr(FLB, "writer", lambda settings: _Fake("Apps Script：找不到工作表「Flake 資料庫」"))
    n, err = FLB.sync({}, p)
    assert n == 0 and "Flake 資料庫" in err and "分頁" in err
    monkeypatch.setattr(FLB, "writer", lambda settings: None)
    assert FLB.sync({}, p) == (0, None)                      # 沒設定 Apps Script：不同步
