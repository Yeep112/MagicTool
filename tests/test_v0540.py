"""v0.54：研究日誌和樣品紀錄的轉換、「-」= 放棄、工作表1 安全寫回（只寫自己的、被別人改過不覆蓋）、常用頁排序。
全部是合成資料。"""
import copy
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from magic.etching.gsync import GspreadSheet  # noqa: E402
from magic.fab import edit as E  # noqa: E402
from magic.fab import journal_link as JL  # noqa: E402
from magic.fab import records as R  # noqa: E402
from magic.fab import sheet as SH  # noqa: E402
from magic.fab import sheet_sync as SS  # noqa: E402
from magic.testdata import SAMPLE_SHEET, FakeWorksheet  # noqa: E402
from magic.yeep_core import journal as J  # noqa: E402


def _rec(label="901", user="tester"):
    row = next(r for r in SH.parse_table([list(x) for x in SAMPLE_SHEET]) if r["label"] == label)
    return R.build(label, user=user, sheet_row=row)


def test_dash_means_abandoned_without_review():
    st = SH.parse_status("-")
    assert st["state"] == "abandoned" and st["review"] == []
    rows = SH.parse_table([list(x) for x in SAMPLE_SHEET])
    r903 = next(r for r in rows if r["label"] == "903")
    assert r903["status"]["state"] == "abandoned" and not any("「-」" in i and "狀態" in i for i in r903["issues"])


def test_push_only_own_samples():
    ws = FakeWorksheet([list(r) for r in SAMPLE_SHEET])
    with pytest.raises(SS.NotMine):
        SS.push(_rec(user="Alice"), GspreadSheet(ws), owner="tester")
    act, row = SS.push(_rec(user="tester"), GspreadSheet(ws), owner="Tester")      # 不分大小寫
    assert act in ("same", "update")


def test_push_stops_when_someone_edited_the_row():
    ws = FakeWorksheet([list(r) for r in SAMPLE_SHEET])
    sh = GspreadSheet(ws)
    rec = _rec()
    SS.push(rec, sh, owner="tester")                         # 第一次：記下這一列的樣子
    assert isinstance(rec.get("sync_base"), dict) and rec["sync_base"]["status"]
    i = next(k for k, r in enumerate(ws.get_all_values()) if len(r) > 1 and r[1] == "901")
    ws.grid[i][0] = "R_1500 (SC) 別人手動加的備註"           # 有人直接在試算表改了 Status
    E.insert_step(rec, {"kind": "raman", "params": {}, "substeps": []}, rec["steps"][-1]["id"], "tester")
    rec["steps"][-1]["edited"] = True
    E.set_results(rec, r_ohm=1700, user="tester")
    with pytest.raises(SS.SyncConflict) as ei:
        SS.push(copy.deepcopy(rec), sh, owner="tester")
    assert any(n == "Status" and "別人手動加的備註" in now for n, now, want in ei.value.diff), ei.value.diff
    assert ws.grid[i][0] == "R_1500 (SC) 別人手動加的備註"      # 沒有被覆蓋
    act, _ = SS.push(rec, sh, owner="tester", force=True)       # 使用者選「用軟體的覆蓋」
    assert act == "update" and ws.grid[i][0].startswith("measured R_1700")
    # 覆蓋後 base 更新：下一次不再衝突
    assert SS.push(rec, sh, owner="tester")[0] == "same"


def test_push_no_conflict_when_edit_matches_or_legacy():
    ws = FakeWorksheet([list(r) for r in SAMPLE_SHEET])
    sh = GspreadSheet(ws)
    rec = _rec()
    rec.pop("sync_base", None)                                # 舊紀錄沒有 base：照舊寫（寫完開始記）
    i = next(k for k, r in enumerate(ws.get_all_values()) if len(r) > 1 and r[1] == "901")
    ws.grid[i][0] = "手改"
    assert SS.push(rec, sh, owner="tester")[0] in ("update", "same")
    assert rec["sync_base"]
    # 別人改的剛好和軟體要寫的一樣 → 不算衝突
    want = SS.status_text(rec)
    ws.grid[i][0] = want
    assert SS.push(rec, sh, owner="tester")[0] == "same"


def test_new_sample_append_sets_base():
    ws = FakeWorksheet([list(r) for r in SAMPLE_SHEET])
    rec = {"label": "960", "user": "tester", "type": "Tri-TaS2", "start": "2026-12-07", "status": {"state": "active"},
           "results": {}, "steps": [], "notes": ""}
    act, row = SS.push(rec, GspreadSheet(ws), owner="tester")
    assert act == "append" and rec["sync_base"]["type"] == "Tri-TaS2"


# ---------------------------------------------------------------------------- 日誌 ↔ 樣品紀錄
def test_step_entry_and_markers():
    rec = _rec()
    contact = next(s for s in rec["steps"] if s["kind"] == "contact")
    e = JL.step_entry(rec, contact, "tester", "我")
    assert e["kind"] == "contact" and e["samples"] == ["901"] and e["params"]["step_id"] == contact["id"]
    assert e["aligns"] == 1 and e["n"] == 1 and "contact" in e["raw"] and e["source"] == "MagicTool"
    first = rec["steps"][0]["id"]
    assert JL.markers_before(rec, first) == 0
    assert JL.markers_before(rec, rec["steps"][-1]["id"]) >= 1
    assert JL.find_step_entry([e], "tester", "901", contact["id"]) is e
    assert JL.find_step_entry([e], "Alice", "901", contact["id"]) is None
    t, smp, what, who = JL.line(e)
    assert smp == "901" and what.startswith("Contact #1（對準 marker #1）") and who == "我"


def test_status_result_entries():
    rec = _rec()
    E.set_results(rec, r_ohm=1700, sc_contact=True, tc_k=4.2, user="tester")
    r = JL.result_entry(rec, "tester", "我")
    assert r["kind"] == "result" and r["result"]["r_ohm"] == 1700
    assert "R 1700 Ω" in JL.line(r)[2] and "Tc 4.2 K" in JL.line(r)[2]
    E.set_state(rec, "hold", "等 Raith", "2026-12-20", user="tester")
    s = JL.state_entry(rec, "tester")
    assert s["kind"] == "status" and s["params"]["next_date"] == "2026-12-20"


def test_import_entries_once_per_sample():
    recs = [(lab, _rec(lab)) for lab in ("901", "902", "903")]
    first = JL.import_entries(recs, [], user="tester")
    assert len(first) == 3 and all(e["kind"] == "import" and e["source"] == "import" for e in first)
    assert first[0]["time"] == "2025-03-30" and "transfer" in first[0]["raw"]
    assert JL.import_entries(recs, first, user="tester") == []              # 不重複
    assert len(J.by_day(first)) == 3


def test_journal_writer_uses_journal_tab():
    w = JL.writer({"sheet_script_url": "https://script.google.com/macros/s/x/exec", "sheet_token": "t"})
    assert w.worksheet == J.SHEET_NAME


# ---------------------------------------------------------------------------- 常用頁
def test_favourite_pages_go_first():
    pytest.importorskip("tkinter")
    from magic.gui.app import AFM, FLAKE, SAMPLES, all_keys
    fab, meas = all_keys()
    assert fab[0] == SAMPLES and meas[0] == AFM
    fab2, meas2 = all_keys([FLAKE, "PPMS", "不存在"])
    assert fab2[0] == FLAKE and sorted(fab2) == sorted(fab)
    if "PPMS" in meas:
        assert meas2[0] == "PPMS" and sorted(meas2) == sorted(meas)


# ---------------------------------------------------------------------------- 收更新：開著的 Magic Tool、完成提醒
def test_heartbeat_and_wait_others(tmp_path, monkeypatch):
    import os
    import time
    from magic import updater as U
    monkeypatch.setenv("MAGIC_DATA", str(tmp_path))
    assert U.others_running() == 0
    d = tmp_path / U.HEARTBEAT_DIR
    d.mkdir()
    (d / "99999.txt").write_text("x", encoding="utf-8")                      # 別的 Magic Tool（剛寫心跳）
    old = d / "88888.txt"
    old.write_text("x", encoding="utf-8")
    os.utime(old, (time.time() - 3 * 86400,) * 2)                            # 很久以前沒關乾淨的：不算、順便刪掉
    assert U.others_running() == 1 and not old.exists()
    U.heartbeat_write()
    assert U.others_running() == 1                                           # 自己不算
    U.heartbeat_clear()
    logs, notes = [], []
    t = [0.0]
    left = U.wait_others_closed(log=logs.append, notify=lambda *a, **k: notes.append(a), sleep=lambda s: t.__setitem__(0, t[0] + s),
                                clock=lambda: t[0], timeout=10, count=iter([1, 1, 0]).__next__)
    assert left == 0 and notes and any("關掉" in x for x in logs) and "已經關掉" in logs[-1]
    t[0] = 0.0
    left = U.wait_others_closed(log=logs.append, notify=lambda *a, **k: None, sleep=lambda s: t.__setitem__(0, t[0] + s),
                                clock=lambda: t[0], timeout=6, count=lambda: 2)
    assert left == 2 and "照樣測試" in logs[-1]                               # 沒關也照樣測（不會卡住）


def test_receive_summary_lines():
    from magic import updater as U
    out = ["雲端測試：全部通過", "...", "✗ 2 / 120 項沒有通過：介面流暢度、排版", "（完整的紀錄存在 x）"]
    assert U.summarize_failure(out) == "本機測試沒過：介面流暢度、排版"
    assert U.summarize_failure(["→ 沒有通過，所以不會發佈。詳細：https://x"]).startswith("沒有通過")
    assert U.summarize_failure(["✗ 上次沒過的還是沒過：設定與工具。這次先停在這裡"]) == "本機測試沒過：設定與工具"
    assert U.summarize_success(["✓ 全部 131 項通過"]) == "本機測試全部 131 項通過"
    assert U.summarize_failure(["沒事"]) == ""


def test_release_notes_v054():
    import json
    r0 = json.loads((Path(__file__).resolve().parents[1] / "release.json").read_text(encoding="utf-8"))
    rel = next((v for v in [r0] + list(r0.get("history", [])) if v.get("version") == "0.54.0"), None)
    assert rel is not None, "release.json 要有 0.54.0 的說明（目前版本或 history）"
    txt = " ".join(rel["notes"])
    assert "研究日誌" in txt and "marker" in txt and "工作表1" in txt and "常用頁" in txt
    assert any(h.get("version") == "0.53.0" for h in r0["history"])


def test_perf_hint_summary_v059():
    """v0.59：流暢度沒過 → 摘要直接寫最慢的是切到哪一頁、哪一欄（不用往上捲）。"""
    from magic import selftest as S
    from magic import updater as U
    stats = {"panes": {"Flake": [(45.0, 201)], "Raman": [(10, 59), (25, 82), (13, 52)]},
             "flake_parts": ["整頁 43 ms / 201 個", "左欄 15 ms / 89 個", "中間（工具列＋畫布） 19 ms / 85 個",
                             "右欄 7 ms / 25 個"], "anim_gap": 0.01}
    mv = [((None, "Samples"), 0.0), (("Samples", "Flake"), 180.0), (("Flake", "Raman"), 60.0)]
    h = S._perf_hint(stats, mv, 150, 305, 600, 100)
    assert h[0].startswith("最慢的是切到 Flake（從 Samples 切過去）180 ms") and "整頁 45 ms / 201 個元件" in h[0], h
    assert h[1].startswith("Flake 細分：左欄 15 ms") and "右欄 7 ms" in h[1] and len(h) == 2
    mv2 = [(("Samples", "Raman"), 170.0)]
    h2 = S._perf_hint(stats, mv2, 150, 700, 600, 100)
    assert "中 25 ms / 82 個元件" in h2[0] and h2[1].startswith("背景計算時畫面最多卡住 700 ms")
    assert S._perf_hint(stats, mv, 200, 100, 600, 100) == []
    out = ["…", "✗ 1 / 15 項沒有通過：介面流暢度", "  → " + h[0], "  → " + h[1]]
    assert U.summarize_failure(out) == "本機測試沒過：介面流暢度（" + h[0] + "）"


def test_receive_report_v060():
    """v0.60：收更新的重點另外存成純文字：沒過的項目 + 錯誤訊息、→ 提示、流暢度和上一版比；中間的細節不抄。"""
    from magic import updater as U
    lines = ["收更新 2026-12-08 21:40:00", "下載…", "  ✓ 程式載入", "  切到 Raman 最花時間的地方（三次合計）：",
             "      10 ms（自己 0 ms, 3 次）magic/gui/widgets.py:834 select",
             "  ✗ 介面流暢度：AssertionError: 切換機台最慢 180 ms（> 150 ms）",
             "    Traceback (most recent call last):", '      File "D:\\\\MagicTool\\\\magic\\\\selftest.py", line 73, in check',
             "        extra = fn()", "    AssertionError: 切換機台最慢 180 ms（> 150 ms）", "",
             "  和上一次比（v0.58.0, 2026-12-08 19:34）：", "      切換機台最慢：127 → 180 ms　⚠明顯變慢",
             "      背景計算時畫面停頓：244 → 305 ms", "",
             "  ✓ 說明卡片", "很多不相關的行", "",
             "✗ 1 / 15 項沒有通過：介面流暢度",
             "  → 最慢的是切到 Flake（從 Samples 切過去）180 ms（門檻 150）",
             "  → Flake 細分：左欄 15 ms / 89 個", "",
             "自我測試沒有通過，所以沒有上傳（避免把壞掉的版本推給同事）。"]
    r = U.make_report(lines, False, "0.59.0", when="T", full_log="C:\\\\x\\\\receive.log")
    assert r.startswith("Magic Tool 收更新報告　T\n結果：✗ 沒有完成　版本 v0.59.0\n原因：本機測試沒過：介面流暢度（最慢的是切到 Flake")
    for must in ("切換機台最慢 180 ms（> 150 ms）", "extra = fn()", "127 → 180 ms", "244 → 305 ms",
                 "→ Flake 細分：左欄 15 ms", "完整紀錄：C:\\\\x\\\\receive.log"):
        assert must in r, must
    assert "很多不相關的行" not in r and "說明卡片" not in r and "widgets.py:834" in r   # 切到哪一頁最花時間：要抄
    ok = U.make_report(["✓ 全部 15 項通過", "已發佈 v0.60.0"], True, "0.60.0", when="T")
    assert "結果：✓ 通過" in ok


def test_sweep_old_tmp_v060(tmp_path):
    """v0.60：系統暫存裡以前測試留下的 magic_… （超過 6 小時）會被清掉；收更新正在用的、新的、別人的不碰。"""
    import os
    import time as _t
    from magic import selftest as S
    old = _t.time() - 7 * 3600
    for nm in ("magic_selftest_abc", "magic_v0350_x", "magic_flake_q", "magic_update_z", "other_dir", "magic_cal_new"):
        d = tmp_path / nm
        d.mkdir()
        (d / "f.txt").write_text("x" * 100, encoding="utf-8")
        if nm != "magic_cal_new":
            os.utime(d, (old, old))
    (tmp_path / "magic_hang_12.txt").write_text("y", encoding="utf-8")
    os.utime(tmp_path / "magic_hang_12.txt", (old, old))
    n, size = S.sweep_old_tmp(str(tmp_path))
    left = sorted(p.name for p in tmp_path.iterdir())
    assert n == 4 and size >= 300 and left == ["magic_cal_new", "magic_update_z", "other_dir"], (n, left)
