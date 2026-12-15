"""v0.65.0：別的 Yeep 軟體傳來的訊息（帶樣品編號打開、新版發佈）、Yeep Hub 共用的外觀（magic/core/yeeplink.py，yeep-core 1.7.0 yeepmsg）。"""
import types

from magic.core import yeeplink
from magic.gui import app as A
from magic.gui import theme as T
from magic.yeep_core import yeepmsg


def _env(monkeypatch, tmp_path):
    monkeypatch.delenv("YEEP_MSG_DIR", raising=False)
    monkeypatch.delenv("YEEPHUB_STATUS_DIR", raising=False)
    monkeypatch.setenv("MAGIC_DATA", str(tmp_path / "md"))
    return yeeplink.msg_base()


def test_inbox_never_real_in_tests(monkeypatch, tmp_path):
    base = _env(monkeypatch, tmp_path)
    assert base == str(tmp_path / "md" / "Yeep" / "inbox")
    monkeypatch.setenv("YEEP_MSG_DIR", str(tmp_path / "x"))
    assert yeeplink.msg_base() is None                       # yeepmsg 自己用 YEEP_MSG_DIR


def test_look_theme_and_sample_of():
    th = T.THEMES
    assert yeeplink.look_theme("B", {"theme": "dark"}, th) == "C"
    assert yeeplink.look_theme("C", {"theme": "dark"}, th) == "C"           # 本來就是深色：不動
    assert yeeplink.look_theme("C", {"theme": "light"}, th) == "B"
    assert yeeplink.look_theme("A", {"theme": "light"}, th) == "A"
    assert yeeplink.look_theme("A", {}, th) == "A"                          # 沒開共用：照自己的
    assert yeeplink.look_theme("??", {}, th) == "B"
    assert yeeplink.sample_of({"context": {"sample": "P038"}}) == "P038"
    assert yeeplink.sample_of({"context": {"sample": "../x"}}) is None
    assert yeeplink.sample_of({"context": {}}) is None


class _Tree:
    def __init__(self):
        self.rows, self.sel = set(), None

    def exists(self, k):
        return k in self.rows

    def selection_set(self, k):
        self.sel = k

    def see(self, k):
        pass


class _Var:
    def __init__(self, v):
        self.v = v

    def get(self):
        return self.v

    def set(self, v):
        self.v = v


def _fake_app(samples, hidden=()):
    page = types.SimpleNamespace(lib=types.SimpleNamespace(samples=samples), tree=_Tree(),
                                 filter_var=_Var("P0"), state_var=_Var("進行中"))
    page._filtered = lambda: [s for s in samples if s["key"] not in hidden and page.filter_var.get()] \
        if page.filter_var.get() else list(samples)
    page.refresh_list = lambda select=None: page.tree.rows.update(s["key"] for s in page._filtered())
    page.tree.rows.update(s["key"] for s in page._filtered())
    said, selected = [], []
    root = types.SimpleNamespace(deiconify=lambda: None, lift=lambda: None, after=lambda ms, fn: None)
    fk = types.SimpleNamespace(dead=False, root=root, page=lambda key: page, said=said, pg=page,
                               segment=types.SimpleNamespace(select=selected.append), selected=selected,
                               status=lambda text, kind="info", open_path=None: said.append((text, kind)),
                               INBOX_EVERY_S=A.App.INBOX_EVERY_S)
    for name in ("_check_inbox", "_handle_message", "open_sample"):
        setattr(fk, name, getattr(A.App, name).__get__(fk))
    return fk


def test_open_sample_updated_note_and_look(monkeypatch, tmp_path):
    base = _env(monkeypatch, tmp_path)
    samples = [{"key": "k1", "label": "P038"}, {"key": "k2", "label": "Q101"}]
    fk = _fake_app(samples, hidden={"k1"})                   # P038 被篩選藏起來
    yeepmsg.send("magictool", "open", "lowtempanalysis", {"sample": "p038"}, base=base)
    yeepmsg.send("magictool", "open", "yeephub", {"sample": "Z999"}, base=base)
    yeepmsg.send("magictool", "updated", "yeephub", {"version": "9.9.9"}, base=base)
    yeepmsg.send("magictool", "note", "yeephub", text="一句話", base=base)
    keep = dict(A.LOOK)
    try:
        A.LOOK["t"] = None
        got = fk._check_inbox(now=1000.0)
        assert [m["kind"] for m in got] == ["open", "open", "updated", "note"]
        assert fk.pg.tree.sel == "k1" and fk.selected == [A.SAMPLES]          # 清掉篩選、選到 P038、切到樣品頁
        assert fk.pg.filter_var.get() == ""
        assert any("LowTempAnalysis：打開樣品 P038" in t for t, _k in fk.said)
        assert any("Z999" in t and k == "warn" for t, k in fk.said)          # 樣品資料夾裡沒有：說，不亂開
        assert any("v9.9.9" in t and "關掉再打開" in t for t, _k in fk.said)
        assert ("一句話", "info") in fk.said
        assert yeepmsg.inbox("magictool", base=base) == []
        assert yeepmsg.announced(base=base)["magictool"]["msg"] == yeepmsg.FORMAT
        assert fk._check_inbox(now=1001.0) == []                              # 2 秒最多一次
        # 共用外觀改了：說一次要重開（Magic Tool 的外觀要重開才換）
        n = len(fk.said)
        assert yeepmsg.write_prefs("yeephub", theme="dark", base=base)
        fk._check_inbox(now=2000.0)
        assert len(fk.said) == n + 1 and "共用外觀" in fk.said[-1][0]
        fk._check_inbox(now=3000.0)
        assert len(fk.said) == n + 1                                          # 同一次改動只說一次
    finally:
        A.LOOK.update(keep)


def test_dead_app_ignores_inbox(monkeypatch, tmp_path):
    base = _env(monkeypatch, tmp_path)
    fk = _fake_app([{"key": "k1", "label": "P038"}])
    fk.dead = True
    yeepmsg.send("magictool", "note", "yeephub", text="x", base=base)
    assert fk._check_inbox(now=5000.0) == []
    assert len(yeepmsg.inbox("magictool", base=base)) == 1                   # 沒被拿走
