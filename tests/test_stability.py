"""v0.12 穩定性：自動暫存、電腦規格、卡頓紀錄（不需要 Tk 的部分）。"""
import json
import os
import sys
import threading
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


@pytest.fixture()
def data(tmp_path, monkeypatch):
    monkeypatch.setenv("MAGIC_DATA", str(tmp_path / "appdata"))
    return tmp_path


def test_autosave_roundtrip(data):
    from magic.core import autosave
    assert autosave.pending() == []
    autosave.write("flake", {"flakes": [{"id": 1, "pts": [[0.5, 1.25]]}]}, {"sample": "901", "flakes": 1})
    rec = autosave.read("flake")
    assert rec["kind"] == "flake" and rec["meta"]["sample"] == "901"
    assert rec["payload"]["flakes"][0]["pts"] == [[0.5, 1.25]]
    assert [r["kind"] for r in autosave.pending()] == ["flake"]
    assert not list(autosave.folder().glob("*.tmp")), "暫存寫完不能留下 .tmp"
    autosave.clear("flake")
    assert autosave.read("flake") is None and autosave.pending() == []
    autosave.clear("flake")                                   # 已經刪掉再刪一次也不會出錯


def test_autosave_broken_file_is_set_aside(data):
    from magic.core import autosave
    autosave.path("flake").write_text("{壞掉的", encoding="utf-8")
    assert autosave.read("flake") is None
    assert autosave.pending() == []                           # 壞掉的不會每次開啟都問
    assert autosave.path("flake").with_name("flake.json.bad").is_file()


def test_autosave_concurrent_writes(data):
    """背景寫暫存的同時又存一次：不能寫出壞掉的檔案。"""
    from magic.core import autosave
    big = {"flakes": [{"id": i, "pts": [[j * 0.1, j * 0.2] for j in range(200)]} for i in range(30)]}
    ths = [threading.Thread(target=autosave.write, args=("flake", big, {"n": k})) for k in range(8)]
    for t in ths:
        t.start()
    for t in ths:
        t.join()
    rec = autosave.read("flake")
    assert rec is not None and len(rec["payload"]["flakes"]) == 30
    json.loads(autosave.path("flake").read_text(encoding="utf-8"))


def test_machine_info_and_old_pc():
    from magic.core import machine
    inf = machine.info()
    assert inf["cpu"] >= 1
    assert inf["mem_gb"] is None or inf["mem_gb"] > 0.2
    assert machine.is_old_pc({"cpu": 2, "mem_gb": 16}) == ["CPU 只有 2 核"]
    assert machine.is_old_pc({"cpu": 8, "mem_gb": 4}) == ["記憶體 4.0 GB"]
    assert machine.is_old_pc({"cpu": 8, "mem_gb": 16}) == []
    assert machine.is_old_pc({"cpu": 8, "mem_gb": 16}, slow_ms=650) == ["切換頁面要 650 ms"]
    assert "核" in machine.describe(inf)


def test_stall_filters():
    from magic.gui import stallwatch as SW
    dlg = '  File "x/tkinter/filedialog.py", line 10, in askopenfilename\n    return x\n'
    assert SW.waiting_for_user(dlg)
    work = '  File "magic/gui/flake_page.py", line 845, in _image\n    im.load()\n'
    assert not SW.waiting_for_user(work) and not SW.in_tk(work)
    tk = '  File "magic/gui/launcher.py", line 300, in main\n    root.mainloop()\n' \
         '  File "tkinter/__init__.py", line 1458, in mainloop\n    self.tk.mainloop(n)\n'
    assert SW.in_tk(tk)


def test_stall_summary(tmp_path):
    from magic.gui import stallwatch as SW
    today = time.strftime("%Y-%m-%d")
    p = tmp_path / "stall.log"
    p.write_text(f"{today} 10:00:00  停住 1.4 秒　頁面：Flake　v0.12.0\n  File ...\n\n"
                 f"{today} 10:05:00  停住 3.2 秒　頁面：Flake　v0.12.0\n\n"
                 f"{today} 11:00:00  停住 1.1 秒　頁面：AFM　v0.12.0\n\n"
                 "2001-01-01 10:00:00  停住 9.9 秒　頁面：PPMS　v0.1.0\n", encoding="utf-8")
    n, worst, top = SW.summary(str(p))
    assert (n, worst, top) == (3, 3.2, "Flake")
    assert SW.summary(str(tmp_path / "none.log")) == (0, 0.0, "")


def test_report_includes_stall_log(data):
    import zipfile
    from magic.core import report
    from magic.core.settings import log_dir
    (log_dir() / "stall.log").write_text("2026-11-30 10:00:00  停住 1.4 秒\n", encoding="utf-8")
    fp = report.make_report(dest=data / "out")
    with zipfile.ZipFile(fp) as z:
        assert "logs/stall.log" in z.namelist()
        assert "電腦：CPU" in z.read("環境.txt").decode("utf-8")


def test_autosave_labels_and_dialog_drafts(data):
    from magic.core import autosave
    assert autosave.label("flake") == "Flake 定位的設計"
    assert autosave.label("step-3f2a9c01d4e5") == "樣品步驟（編輯到一半）"
    assert autosave.label("result") == "樣品結果（填到一半）"
    autosave.write("step-3f2a9c01d4e5", {"notes": "很長的備註" * 50}, {"dialog": "step", "sample": "901"})
    autosave.write("result", {"v": {"note": "等再量"}}, {"dialog": "result", "sample": "901"})
    kinds = sorted(r["kind"] for r in autosave.pending())
    assert kinds == ["result", "step-3f2a9c01d4e5"]


def test_draft_key_is_stable():
    pytest.importorskip("tkinter")
    from magic.gui.drafts import key_for
    a = key_for("step", "901", "s3")
    assert a == key_for("step", "901", "s3") and a.startswith("step-") and len(a) == 17
    assert a != key_for("step", "901", "s4") and a != key_for("step", "902", "s3")
    assert all(ch.isalnum() or ch == "-" for ch in a)                     # 檔名安全
