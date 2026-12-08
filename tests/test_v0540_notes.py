"""v0.54（續）：研究日誌的自由筆記（想法、組會、文獻）、推 pending 前的版本號檢查。全部是合成資料。"""
import importlib.util
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from magic.fab import journal_link as JL  # noqa: E402
from magic.testdata import FakeWorksheet  # noqa: E402
from magic.etching.gsync import GspreadSheet  # noqa: E402
from magic.yeep_core import journal as J  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


def _cv():
    spec = importlib.util.spec_from_file_location("check_version", ROOT / "tools" / "check_version.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


# ---------------------------------------------------------------------------------------------- 自由筆記
def test_note_kinds_and_split():
    assert JL.NOTE_KINDS == ["idea", "meeting", "literature"]
    assert all(JL.kind_label(k) == J.FREE_KINDS[k] for k in JL.NOTE_KINDS)
    assert JL.split_list("150、151, 152，153") == ["150", "151", "152", "153"]
    assert JL.split_list("https://doi.org/10.1/x 10.2/y\n10.3/z", links=True) == ["https://doi.org/10.1/x", "10.2/y", "10.3/z"]
    assert JL.split_list("") == []


def test_check_note():
    assert JL.check_note("idea", "標題", "", "2026-12-07") == ""
    assert JL.check_note("meeting", "", "內容", "2026-12-07 15:30") == ""
    assert "至少" in JL.check_note("idea", " ", "\n", "2026-12-07")
    assert "格式" in JL.check_note("idea", "x", "", "12/7")
    assert "種類" in JL.check_note("marker", "x", "", "2026-12-07")


def test_note_entry_roundtrip_and_edit():
    e = JL.note_entry("literature", " 論文 A ", "重點\n第二行\n", ["150", "151"], ["10.1/x"], "2026-12-07 10:00",
                      user="tester", author="合成使用者")
    assert e["kind"] == "literature" and e["raw"] == "論文 A" and e["note"] == "重點\n第二行"
    assert e["samples"] == ["150", "151"] and e["links"] == ["10.1/x"] and e["time"] == "2026-12-07 10:00"
    assert e["n"] is None and e["aligns"] is None
    back = J.from_rows([J.COLUMNS, J.to_row(e)])[0]
    for k in ("kind", "raw", "note", "samples", "links", "time", "user", "author"):
        assert back[k] == e[k], k
    t, smp, what, who = JL.line(e)
    assert t == "10:00" and smp == "150、151" and what.startswith("文獻：論文 A — 重點") and "連結 1" in what
    e2 = J.edit(e, author="合成使用者", **JL.note_changes("idea", "論文 A", "改過", ["150"], [], "2026-12-08"))
    assert e2["supersedes"] == e["id"] and e2["kind"] == "idea" and e2["links"] == []
    assert [x["id"] for x in J.fold([e, e2])] == [e2["id"]]
    assert J.fold([e, e2, J.delete(e2)]) == []
    # 筆記不是製程步驟：重複時間不提醒、不需要 marker
    assert J.check([e], dict(e, id="other")) == []


def test_note_without_sample_offline_then_sync(tmp_path):
    jr = J.Journal(tmp_path)
    e = jr.add(JL.note_entry("idea", "之後試試看 hBN 更薄", "", [], [], None, user="tester", author="合成使用者"))
    assert e["samples"] == [] and jr.pending() == [e]          # 沒網路：先存在這台電腦
    jr2 = J.Journal(tmp_path)                                  # 重新開軟體也還在
    assert [x["id"] for x in jr2.all()] == [e["id"]]
    ws = FakeWorksheet([], title=J.SHEET_NAME)
    sent, total = jr2.sync(GspreadSheet(ws))
    assert sent == 1 and total == 1 and not jr2.pending()
    assert JL.line(jr2.all()[0])[1] == "—"


# ---------------------------------------------------------------------------------------------- 版本號檢查
def test_check_version_verdict():
    cv = _cv()
    assert cv.next_minor("0.53.0") == "0.54.0" and cv.next_minor("1.9.3") == "1.10.0"
    ok, msg = cv.verdict("0.54.0", "0.53.0")
    assert ok and "可以推" in msg
    ok, msg = cv.verdict("0.53.0", "0.53.0")
    assert not ok and "0.54.0" in msg
    ok, _ = cv.verdict("0.52.1", "0.53.0")
    assert not ok
    ok, msg = cv.verdict("0.54.0", None)                      # 離線：只提醒不擋
    assert ok and "讀不到" in msg
    assert cv.parse("0.10.0") > cv.parse("0.9.9")


def test_check_version_bump(tmp_path, monkeypatch):
    cv = _cv()
    rel = tmp_path / "release.json"
    rel.write_text(json.dumps({"version": "0.53.0", "history": [{"version": "0.52.0"}]}, ensure_ascii=False, indent=2),
                   encoding="utf-8")
    guide = tmp_path / "guide.py"
    guide.write_text('NEW = {\n    "0.53.0": [\n    ],\n    "0.52.0": [\n    ],\n}\n', encoding="utf-8")
    monkeypatch.setattr(cv, "REL", rel)
    monkeypatch.setattr(cv, "GUIDE", guide)
    monkeypatch.setattr(cv, "main_version", lambda ref="origin/main": "0.53.0")
    monkeypatch.setattr(cv, "TESTS", tmp_path / "no_tests")
    monkeypatch.setattr(cv, "_main_file", lambda rel, ref="origin/main": None)
    assert cv.run([]) == 1
    assert cv.run(["--bump"]) == 0
    r = json.loads(rel.read_text(encoding="utf-8"))
    assert r["version"] == "0.54.0" and r["history"][0]["version"] == "0.52.0"
    g = guide.read_text(encoding="utf-8")
    assert '"0.54.0": [' in g and '"0.52.0": [' in g and '"0.53.0"' not in g
    assert cv.run([]) == 0



def test_check_version_consistency(tmp_path, monkeypatch):
    """NEW 最上面要是目前版本、history 不能已經有這一號；測試寫死目前版本只提醒。"""
    cv = _cv()
    rel = tmp_path / "release.json"
    guide = tmp_path / "guide.py"
    tests = tmp_path / "tests"
    tests.mkdir()
    monkeypatch.setattr(cv, "REL", rel)
    monkeypatch.setattr(cv, "GUIDE", guide)
    monkeypatch.setattr(cv, "TESTS", tests)
    rel.write_text(json.dumps({"version": "0.55.0", "history": [{"version": "0.54.0"}]}), encoding="utf-8")
    guide.write_text('TIPS = {}\nNEW = {\n    "0.54.0": [\n    ],\n}\n', encoding="utf-8")
    err, warn = cv.problems("0.55.0")
    assert len(err) == 1 and "NEW" in err[0] and not warn
    guide.write_text('NEW = {\n    "0.55.0": [\n    ],\n    "0.54.0": [\n    ],\n}\n', encoding="utf-8")
    assert cv.problems("0.55.0") == ([], [])
    rel.write_text(json.dumps({"version": "0.55.0", "history": [{"version": "0.55.0"}]}), encoding="utf-8")
    assert "兩次" in cv.problems("0.55.0")[0][0]
    rel.write_text(json.dumps({"version": "0.55.0", "history": []}), encoding="utf-8")
    pinned = (
        "ROOT = Path(__file__).resolve().parents[1]\n\n"
        "def test_a():\n    rel = json.loads((ROOT / 'release.json').read_text(encoding='utf-8'))\n"
        "    assert rel[\"version\"] == \"0.55.0\"\n\n"
        "def test_b():\n    r = json.loads((ROOT / 'release.json').read_text(encoding='utf-8'))\n"
        "    ent = r if r[\"version\"] == \"0.50.0\" else None\n"
        "    assert r[\"version\"] == \"0.55.0\"  # version-check: ok\n\n"
        "def test_c(tmp_path):\n    r = {'version': '1.0.1'}  # release.json ROOT\n    assert r[\"version\"] == \"1.0.1\"\n")
    (tests / "test_x.py").write_text(pinned, encoding="utf-8")
    err, warn = cv.problems("0.55.0")
    assert not err and len(warn) == 1 and "test_x.py:5" in warn[0], warn


# ---------------------------------------------------------------------------------------------- 篩選、附件
def test_filter_entries_sample_and_dates():
    a = JL.note_entry("idea", "a", "", ["150"], [], "2026-12-01 10:00")
    b = JL.note_entry("meeting", "b", "", ["150", "151"], [], "2026-12-05")
    c = JL.note_entry("idea", "c", "", [], [], "2026-11-20 09:00")
    d = dict(JL.note_entry("idea", "d", "", ["P038"], []), time="")          # 舊資料：沒有日期
    es = [a, b, c, d]
    ids = lambda xs: [x["raw"] for x in xs]                                    # noqa: E731
    assert ids(JL.filter_entries(es, "150")) == ["a", "b"]
    assert ids(JL.filter_entries(es, "151、p038")) == ["b", "d"]
    assert ids(JL.filter_entries(es, "", "2026-12-01", "2026-12-05")) == ["a", "b"]
    assert ids(JL.filter_entries(es, "", "2026-12-02", "")) == ["b"]
    assert ids(JL.filter_entries(es, "", "", "2026-11-30")) == ["c"]
    assert ids(JL.filter_entries(es)) == ["a", "b", "c", "d"]


def test_period_and_dates():
    from datetime import date
    t = date(2026, 12, 7)
    assert JL.period_range("最近 7 天", t) == ("2026-12-01", "2026-12-07")
    assert JL.period_range("最近 30 天", t) == ("2026-11-08", "2026-12-07")
    assert JL.period_range("今年", t) == ("2026-01-01", "2026-12-31")
    assert JL.period_range("全部期間", t) == ("", "") and JL.period_range("自訂", t) == ("", "")
    assert JL.norm_date("2026/12/7") == "2026-12-07" and JL.norm_date("20261207") == "2026-12-07"
    assert JL.norm_date("") == "" and JL.norm_date("12/7") is None and JL.norm_date("2026-13-01") is None


def test_attachment_paths(tmp_path):
    base = tmp_path / "SynologyDrive"
    root = base / "00 Users" / "01 Yeep" / "00 Samples"
    root.mkdir(parents=True)
    assert JL.sync_base(str(root)) == str(base)
    plain = tmp_path / "Samples"
    plain.mkdir()
    assert JL.sync_base(str(plain)) == str(plain)                           # 沒有 SynologyDrive：用樣品根目錄
    assert JL.sync_base("") == ""
    f = base / "00 Users" / "Papers" / "a.pdf"
    f.parent.mkdir(parents=True)
    f.write_bytes(b"%PDF")
    rel = JL.to_rel(str(f), str(base))
    assert rel == "00 Users/Papers/a.pdf"
    assert Path(JL.to_abs(rel, str(base))) == f
    assert JL.to_rel(str(tmp_path / "x.pdf"), str(base)) is None            # 同步資料夾外面：不收
    assert JL.to_rel(str(base), str(base)) is None
    e = JL.note_entry("literature", "a", "", [], [], "2026-12-07", files=[rel])
    back = J.from_rows([J.COLUMNS, J.to_row(e)])[0]
    assert back["files"] == [rel] and "檔案 1" in JL.line(e)[2]
    e2 = J.edit(e, **JL.note_changes("literature", "a", "", [], [], "2026-12-07", []))
    assert e2["files"] == []


def test_absorbed_template_shape_meta():
    """v0.55：被合併吃掉的範本形狀 meta 帶 absorbed（畫面不畫虛線）；Delete 刪的只有 deleted。"""
    from magic.layout import project as P
    from magic.layout.shapes import Shape
    import numpy as np
    tpl = type("T", (), {})()
    tpl.shapes = [Shape(1, 1, np.array([[0, 0], [10, 0], [10, 10], [0, 10]], float), "m"),
                  Shape(1, 1, np.array([[20, 0], [30, 0], [30, 10], [20, 10]], float), "m")]
    tpl.field = None
    tpl.auto_center = [0.0, 0.0]
    d = {"template": {"pos": None, "layers": [[1, 1]], "edits": {"0": {"del": True, "absorbed": True}, "1": {"del": True}}}}
    out = P.placed_template(d, tpl, include_deleted=True)
    assert out[0].meta.get("absorbed") and out[0].meta.get("deleted")
    assert out[1].meta.get("deleted") and not out[1].meta.get("absorbed")
    assert P.placed_template(d, tpl) == []


def test_bump_splits_published_notes_and_new():
    """v0.56：main 已經發佈 0.55.0 時往 0.56.0：發佈過的說明搬到 history、NEW 發佈過的留在 0.55.0。"""
    cv = _cv()
    main = {"version": "0.55.0", "date": "2026-12-08", "notes": ["a", "b"], "history": [{"version": "0.54.0", "notes": ["x"]}]}
    cur = {"version": "0.55.0", "date": "2026-12-08", "notes": ["c", "a", "b"], "history": [{"version": "0.54.0", "notes": ["x"]}]}
    out = cv.split_release(cur, main, "0.56.0")
    assert out["version"] == "0.56.0" and out["notes"] == ["c"]
    assert [h["version"] for h in out["history"]] == ["0.55.0", "0.54.0"] and out["history"][0]["notes"] == ["a", "b"]
    main_g = '\nNEW = {\n    "0.55.0": [\n        ("A", "x", "old1"),\n        ("A", "y", "old2"),\n    ],\n}\n'
    cur_g = '\nNEW = {\n    "0.55.0": [\n        ("A", "z", "new1"),\n        ("A", "x", "old1"),\n        ("A", "y", "old2"),\n    ],\n}\n'
    g = cv.split_new(cur_g, main_g, "0.55.0", "0.56.0")
    assert cv.new_keys(g) == ["0.56.0", "0.55.0"]
    i, j, items = cv._new_block(g, "0.56.0")
    assert items == ['        ("A", "z", "new1"),']
    assert cv._new_block(g, "0.55.0")[2] == ['        ("A", "x", "old1"),', '        ("A", "y", "old2"),']
    assert cv.split_new(cur_g, None, "0.55.0", "0.56.0").count('"0.56.0"') == 1          # 讀不到 main：整段改名
