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
    assert cv.run([]) == 1
    assert cv.run(["--bump"]) == 0
    r = json.loads(rel.read_text(encoding="utf-8"))
    assert r["version"] == "0.54.0" and r["history"][0]["version"] == "0.52.0"
    g = guide.read_text(encoding="utf-8")
    assert '"0.54.0": [' in g and '"0.52.0": [' in g and '"0.53.0"' not in g
    assert cv.run([]) == 0

