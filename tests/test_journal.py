"""研究日誌的資料層（yeep_core/journal.py）與編號規則（yeep_core/numbering.py）。全部是合成資料。"""
import json
import shutil
import socket
import subprocess
import sys
import urllib.request
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from magic.yeep_core import gsync, journal as J, numbering as N  # noqa: E402


# ---------------------------------------------------------------------------- 編號規則
def test_learn_series():
    assert N.learn(["P038", "P039"]) == {"prefix": "P", "width": 3, "suffix": ""}
    assert N.learn(["150", "151"]) == {"prefix": "", "width": 0, "suffix": ""}
    assert N.learn(["al 005", "al 012"]) == {"prefix": "al ", "width": 3, "suffix": ""}
    with pytest.raises(ValueError, match="字首不一樣"):
        N.learn(["P038", "Q039"])
    with pytest.raises(ValueError, match="看不懂"):
        N.learn(["abc"])


def test_expand_shorthand():
    assert N.expand("P038,39,35,36") == ["P038", "P039", "P035", "P036"]
    assert N.expand("P038~41") == ["P038", "P039", "P040", "P041"]
    assert N.expand("P038-40") == ["P038", "P039", "P040"]
    assert N.expand("150、151，152") == ["150", "151", "152"]
    assert N.expand("al 011, 12") == ["al 011", "al 012"]
    with pytest.raises(ValueError):
        N.expand("P040~38")


def test_canonical_and_filenames():
    S = [N.learn(["150"]), N.learn(["al 005"]), N.learn(["P038"])]
    assert N.canonical("p 38", S) == "P038"
    assert N.canonical("al005", S) == "al 005"
    assert N.canonical(" 150 ", S) == "150"
    assert N.canonical("xyz", S) is None
    assert N.find_in_name("150_cooldown2.db", S) == "150"
    assert N.find_in_name(r"D:\data\me\150.db", S) == "150"
    assert N.find_in_name("P038_4K.db", S) == "P038"
    assert N.find_in_name("al005-gate.db", S) == "al 005"
    assert N.find_in_name("run_7.db", [N.learn(["150"])]) is None      # 純數字系列只看檔名開頭


def test_user_from_path():
    assert N.user_from_path(r"D:\data\Alice\P038.db", [r"D:\data"]) == "Alice"
    assert N.user_from_path("d:/DATA/Alice/sub/x.db", [r"D:\data"]) == "Alice"
    assert N.user_from_path(r"D:\data\x.db", [r"D:\data"]) == ""
    assert N.user_from_path(r"E:\other\Alice\x.db", [r"D:\data"]) == ""


# ---------------------------------------------------------------------------- 一筆紀錄、修改、刪除
def test_new_edit_delete_fold():
    a = J.new("rie", ["150"], user="me", author="me", time="2026-12-01 10:00", raw="RIE_18s OE_3nm",
              params={"time_s": 18, "oe_nm": 3})
    b = J.new("contact", ["150"], user="me", time="2026-12-02 09:00", n=1, aligns=1)
    a2 = J.edit(a, raw="RIE_19s OE_3nm", params={"time_s": 19, "oe_nm": 3})
    a3 = J.edit(a2, note="照片在 04 RIE")
    gone = J.delete(b)
    live = J.fold([a, b, a2, a3, gone])
    assert [e["id"] for e in live] == [a3["id"]]
    assert live[0]["raw"] == "RIE_19s OE_3nm" and live[0]["note"] == "照片在 04 RIE"
    with pytest.raises(KeyError):
        J.new("rie", ["150"], 不存在=1)


def test_marker_rule_blocks_contact():
    c = J.new("contact", ["150"], user="me", aligns=1)
    assert J.check([], c)[0][0] == "error"
    m = J.new("marker", ["150"], user="me", n=1)
    assert J.check([m], c) == []
    # 試算表匯入的舊步驟也算
    assert J.check([], c, existing_steps=[{"kind": "marker", "n": 1}]) == []
    bad = J.new("contact", ["150"], user="me", aligns=2)
    assert "不存在" in J.check([m], bad)[0][1]
    # 自動草稿（還沒確認）的 marker 不算
    draft = dict(m, state="draft")
    assert J.check([draft], c)[0][0] == "error"
    assert J.next_round([m], "marker") == 2
    assert J.next_round([], "contact", existing_steps=[{"kind": "contact", "n": 1}, {"kind": "contact", "n": 2}]) == 3


def test_for_sample_by_user_and_days():
    a = J.new("rie", ["150"], user="me", time="2026-12-01 10:00")
    b = J.new("rie", ["150"], user="Alice", time="2026-12-01 11:00")          # 別人的 150 是另一顆
    c = J.new("meeting", [], user="me", time="2026-12-02 14:00", note="組會")
    assert J.for_sample([a, b, c], "me", "150") == [a]
    days = J.by_day([a, b, c])
    assert list(days) == ["2026-12-02", "2026-12-01"] and len(days["2026-12-01"]) == 2


def test_row_roundtrip_keeps_text():
    e = J.new("deposit", ["al 005", "038"], user="me", time="2026-12-07 18:05", n=2,
              params={"method": "E", "layers": [["Cr", 10], ["Au", 60]]}, result={"r_ohm": 1700, "sc": True},
              files=["09 TaS2 project/150/05 Contact/a.jpg"], links=["yeep://lowtemp/run?db=150.db&id=12"])
    row = J.to_row(e)
    assert len(row) == len(J.COLUMNS) and all(v == "" or v.startswith("'") for v in row)
    shown = [J.COLUMNS] + [[v.lstrip("'") for v in row]]                       # Google Sheet 顯示時沒有 '
    back = J.from_rows(shown)[0]
    for k in ("id", "time", "samples", "kind", "n", "params", "result", "files", "links", "state"):
        assert back[k] == e[k], k
    # 欄位順序不同、多了別的欄也讀得到
    head = list(reversed(J.COLUMNS)) + ["自己加的欄"]
    vals = [head, list(reversed(shown[1])) + ["x"]]
    assert J.from_rows(vals)[0]["id"] == e["id"]


# ---------------------------------------------------------------------------- 本機快取 + 送出
class FakeWriter:
    def __init__(self):
        self.rows = []
        self.fail_after_write = False

    def values(self):
        return [list(r) for r in self.rows]

    def append(self, rows, key_cols, header=None, values=None):
        if not self.rows:
            self.rows.append(list(header[1]))
        for cells in rows:
            r = [""] * len(J.COLUMNS)
            for j, v in cells:
                r[j] = v.lstrip("'")
            self.rows.append(r)
        if self.fail_after_write:
            raise OSError("網路斷掉")


def test_journal_offline_then_sync(tmp_path):
    j = J.Journal(tmp_path)
    e = j.add(J.new("raman", ["150"], user="me"))
    assert [x["id"] for x in j.all()] == [e["id"]] and len(j.pending()) == 1
    w = FakeWriter()
    w.fail_after_write = True
    with pytest.raises(OSError):
        j.sync(w)                                   # 寫進去了但沒收到回應
    assert len(J.Journal(tmp_path).pending()) == 1  # 重開還在
    w.fail_after_write = False
    sent, total = j.sync(w)
    assert (sent, total) == (0, 1)                 # 比對 ID：不會送第二次
    assert j.pending() == [] and len(w.rows) == 2
    j2 = J.Journal(tmp_path)
    assert [x["id"] for x in j2.all()] == [e["id"]]


# ---------------------------------------------------------------------------- 真的 Apps Script 程式（Node 模擬）
def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_journal_through_apps_script(tmp_path, monkeypatch):
    node = shutil.which("node")
    if not node:
        pytest.skip("沒有 Node.js")
    monkeypatch.setenv("no_proxy", "127.0.0.1,localhost")
    monkeypatch.setenv("NO_PROXY", "127.0.0.1,localhost")
    seed = tmp_path / "seed.json"
    seed.write_text(json.dumps({"title": "Sample Tracking（測試）", "sheets": [
        {"name": "工作表1", "id": 0, "rows": [["Status", "Label", "Type", "Start Time", "Process"]]}]}), encoding="utf-8")
    port = _free_port()
    proc = subprocess.Popen([node, str(HERE / "apps_script_harness.js"), "serve", str(port), str(seed)],
                            stdout=subprocess.PIPE, text=True)
    try:
        line = proc.stdout.readline().split()
        assert line and line[0] == "ready", line
        url = f"http://127.0.0.1:{port}"
        s = gsync.ScriptSheet("https://script.google.com/macros/s/test/exec", line[1], worksheet=J.SHEET_NAME)
        s.url = url
        j = J.Journal(tmp_path / "cache")
        a = j.add(J.new("marker", ["150"], user="me", time="2026-12-07 18:05", n=1, raw="marker"))
        b = j.add(J.new("contact", ["150"], user="me", time="2026-12-08 09:30", n=1, aligns=1))
        assert j.sync(s) == (2, 2)
        with urllib.request.urlopen(url + "/__state") as r:
            st = json.loads(r.read().decode("utf-8"))
        names = [x["name"] for x in st["sheets"]]
        assert J.SHEET_NAME in names                                          # 第一次寫入時自動新增分頁
        rows = next(x for x in st["sheets"] if x["name"] == J.SHEET_NAME)["rows"]
        assert rows[0] == J.COLUMNS and rows[1][1] == "2026-12-07 18:05"      # 時間存成文字
        sheet1 = next(x for x in st["sheets"] if x["name"] == "工作表1")["rows"]
        assert len(sheet1) == 1                                                # 工作表1 沒被動到
        assert [e["id"] for e in J.Journal(tmp_path / "cache").all()] == [a["id"], b["id"]]
    finally:
        proc.terminate()
        proc.wait(5)


def test_new_modules_follow_yeep_core_rules():
    import ast
    for name in ("journal.py", "numbering.py"):
        src = (HERE.parent / "magic" / "yeep_core" / name).read_text(encoding="utf-8")
        ast.parse(src, feature_version=(3, 9))
        assert "import magic" not in src and "from magic" not in src and "from .." not in src


def test_yeep_core_extracts_as_standalone_package(tmp_path):
    """試抽：magic/yeep_core 複製成獨立的 yeep_core 套件，每個模組不靠 Magic Tool 也能 import。"""
    sys.path.insert(0, str(HERE.parent / "tools"))
    try:
        import extract_yeep_core as X
    finally:
        sys.path.pop(0)
    pkg = X.extract(tmp_path / "out")
    assert (pkg / "journal.py").is_file() and (pkg / "numbering.py").is_file()
    assert 'name = "yeep-core"' in (tmp_path / "out" / "pyproject.toml").read_text(encoding="utf-8")
    assert X.check(tmp_path / "out") == []
