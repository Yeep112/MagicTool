"""v0.92.0：收更新一開始就記電腦當下的狀況；診斷給沒過說明的開頭和收更新紀錄的重點行。合成資料。"""
from magic import selftest
from magic.ai import devinfo


def test_pc_now_line_never_raises():
    assert "速度基準約 205 ms" in selftest.pc_now_line(lambda: 205.4, lambda: "高效能、開機 6.2 天了")
    assert "開機 6.2 天了" in selftest.pc_now_line(lambda: 205.4, lambda: "高效能、開機 6.2 天了")

    def boom():
        raise AssertionError("TkStuck")
    line = selftest.pc_now_line(boom, lambda: "")
    assert line.strip().startswith("這台電腦現在") and "查不到" in line


def test_head_tail_and_marks():
    text = "\n".join(f"第 {i} 行" for i in range(200))
    out = devinfo._head_tail(text, 3, 2).splitlines()
    assert out[:3] == ["第 0 行", "第 1 行", "第 2 行"] and out[-2:] == ["第 198 行", "第 199 行"]
    assert "省略 195 行" in out[3]
    assert devinfo._head_tail("a\nb", 3, 2) == "a\nb"
    log = "  ✓ 程式載入\n    這台電腦現在（測試一開始）：速度基準約 210 ms\n  ✗ 軟體視窗：TkStuck\n  ✓ 其他"
    m = devinfo._marks(log)
    assert "速度基準約 210 ms" in m and "✗ 軟體視窗" in m and "程式載入" not in m


def test_diagnostics_gives_fail_head_and_marks(tmp_path, monkeypatch):
    monkeypatch.setenv("MAGIC_DATA", str(tmp_path))
    monkeypatch.setenv("YEEP_DATA", str(tmp_path))
    from magic.core.settings import log_dir
    logs = log_dir()
    logs.mkdir(parents=True, exist_ok=True)
    (logs / "selftest_fail.txt").write_text("開頭的錯誤訊息\n" + "\n".join(f"細節 {i}" for i in range(300)) + "\n最後一行\n",
                                            encoding="utf-8")
    (logs / "receive.log").write_text("  ✓ 很前面\n" + "普通的一行\n" * 100 + "  ✗ 軟體視窗：TkStuck\n" + "普通\n" * 80,
                                      encoding="utf-8")
    d = devinfo.diagnostics()
    assert d["selftest_fail"].startswith("開頭的錯誤訊息") and d["selftest_fail"].rstrip().endswith("最後一行")
    assert "✗ 軟體視窗" in d["receive_marks"]
