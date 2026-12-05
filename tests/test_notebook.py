"""分析筆記：寫進去、讀回來一樣；內容裡有「## 」不會被當成新的一筆；唯讀資料夾改存使用者資料夾；AI 寫的會標出來。"""
import os

from magic.core import notebook as NB


def test_roundtrip_and_escape(tmp_path):
    p = tmp_path / NB.NAME
    e1 = NB.Entry(time="2026-12-02 10:30:15", page="PPMS", analysis="R–T 與 Tc", files=["a.dat", "b.dat"],
                  params={"溫度範圍 (K)": "2, 12", "Tc 定義": "10–90%"}, figure="筆記圖/x.png",
                  text="第一行\n## 這不是新的一筆\n- 檔案：這也不是\n\n最後一行")
    NB.add(p, e1, "樣品 A")
    e2 = NB.add(p, NB.Entry(time="2026-12-02 10:30:15", author=NB.AI, page="PPMS", analysis="R–T 與 Tc",
                            text="建議把溫度範圍改成 2, 11"), "樣品 A")
    assert e2.time == "2026-12-02 10:30:16", "同一秒的兩筆要有不同的時間（當作編號）"
    got = NB.load(p)
    assert [e.time for e in got] == ["2026-12-02 10:30:15", "2026-12-02 10:30:16"]
    a, b = got
    assert a.files == ["a.dat", "b.dat"] and a.params == e1.params and a.figure == "筆記圖/x.png"
    assert a.text == e1.text and not a.by_ai
    assert b.by_ai and b.author == NB.AI and b.text == "建議把溫度範圍改成 2, 11"
    txt = p.read_text(encoding="utf-8")
    assert txt.startswith("# Magic Tool 分析筆記：樣品 A") and "✱ AI" in txt and "\\## 這不是新的一筆" in txt
    gone = NB.remove(p, a.time, "樣品 A")
    assert gone.text == e1.text and [e.time for e in NB.load(p)] == [b.time]


def test_user_edited_file(tmp_path):
    p = tmp_path / NB.NAME
    p.write_text("# 我的筆記\n\n隨便寫的開頭\n\n## 2026-12-01 09:00:00｜我｜Raman｜\n自己加的一段\n第二行\n",
                 encoding="utf-8")
    e = NB.load(p)
    assert len(e) == 1 and e[0].page == "Raman" and e[0].text == "自己加的一段\n第二行"


def test_notes_path(tmp_path, monkeypatch):
    monkeypatch.setenv("MAGIC_DATA", str(tmp_path / "data"))
    d = tmp_path / "sample"
    d.mkdir()
    assert NB.notes_path(str(d), "PPMS") == d / NB.NAME
    p = NB.notes_path(str(tmp_path / "沒有這個資料夾"), "PPMS")       # 不能寫：存使用者資料夾
    assert str(p).startswith(str(tmp_path / "data")) and p.suffix == ".md" and "PPMS" in p.name
    assert NB.notes_path("", "Etching").name == "Etching.md"
    if os.name != "nt":
        ro = tmp_path / "ro"
        ro.mkdir()
        os.chmod(ro, 0o555)
        try:
            if not os.access(ro, os.W_OK):                          # root 跑測試時一樣寫得進去
                assert NB.notes_path(str(ro), "SQUID").parent == tmp_path / "data" / "notes"
        finally:
            os.chmod(ro, 0o755)
