"""v0.60：清理暫存（⚙ 設定 → 外觀 → 🧹 清理暫存…）、紀錄檔只留最近、收更新前留幾份舊版本。合成資料。"""
import os
import time

from magic.core import cleanup as CL


def _mk(p, n=100, age=0.0):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b"x" * n)
    if age:
        t = time.time() - age
        os.utime(p, (t, t))
        os.utime(p.parent, (t, t))


def test_scan_and_delete(tmp_path):
    tmpb, data, logs = tmp_path / "tmp", tmp_path / "data", tmp_path / "data" / "logs"
    _mk(tmpb / "magic_selftest_a" / "f.bin", 300, age=3600)
    _mk(tmpb / "magic_ppt_b" / "g.bin", 200, age=3600)
    _mk(tmpb / "magic_busy_c" / "h.bin", 50)                 # 剛動過：可能正在用 → 不碰
    _mk(tmpb / "magic_inuse_d" / "i.bin", 50, age=3600)      # 這次執行正在用 → 不碰
    _mk(tmpb / "lta_x" / "j.bin", 50, age=3600)              # 別的軟體 → 不碰
    _mk(logs / "app.log", 400)
    _mk(logs / "empty.log", 0)
    _mk(logs / "selftest_fail_1.png", 120)
    _mk(logs / "收更新報告.txt", 30)
    _mk(data / "demo" / "PPMS" / "a.dat", 500)
    _mk(data / "demo_samples" / "s.json", 70)
    _mk(data / "settings.toml", 10)
    _mk(data / "etching" / "etch_rate_log.csv", 10)
    _mk(data / "autosave" / "w.json", 10)
    g = {x["key"]: x for x in CL.scan(data, logs, tmp_base=str(tmpb), in_use=[str(tmpb / "magic_inuse_d")])}
    assert sorted(os.path.basename(p) for p in g["tmp"]["items"]) == ["magic_ppt_b", "magic_selftest_a"]
    assert g["tmp"]["bytes"] == 500
    assert sorted(os.path.basename(p) for p in g["logs"]["items"]) == ["app.log", "selftest_fail_1.png", "收更新報告.txt"]
    assert g["demo"]["n"] == 2 and g["demo"]["bytes"] == 570
    g2 = {x["key"]: x for x in CL.scan(data, logs, tmp_base=str(tmpb), in_use=[str(data / "demo" / "PPMS")])}
    assert g2["demo"]["n"] == 1                               # 正在看的範例資料夾不刪
    items = g["tmp"]["items"] + g["logs"]["items"] + g["demo"]["items"]
    n, freed, failed = CL.delete(items)
    assert n == len(items) and not failed and freed == 500 + 550 + 570
    assert (logs / "app.log").exists() and (logs / "app.log").stat().st_size == 0     # .log 清空、留檔
    assert not (logs / "selftest_fail_1.png").exists() and not (data / "demo").exists()
    for keep in (tmpb / "magic_busy_c", tmpb / "magic_inuse_d", tmpb / "lta_x", data / "settings.toml",
                 data / "etching" / "etch_rate_log.csv", data / "autosave" / "w.json"):
        assert keep.exists(), keep
    assert CL.human(1536) == "1.5 KB" and CL.human(10) == "10 B"


def test_trim_logs(tmp_path):
    logs = tmp_path / "logs"
    big = logs / "app.log"
    big.parent.mkdir(parents=True)
    big.write_bytes(b"".join(b"line %06d\n" % i for i in range(700000)))       # 約 7.7 MB
    _mk(logs / "small.log", 100)
    _mk(logs / "selftest_fail_old.png", 100, age=40 * 86400)
    _mk(logs / "selftest_fail_new.png", 100, age=1 * 86400)
    _mk(logs / "收更新報告.txt", 100, age=40 * 86400)
    n_del, n_trim = CL.trim_logs(logs)
    assert (n_del, n_trim) == (2, 1)
    data = big.read_bytes()
    assert len(data) < 1_100_000 and data.startswith("（".encode("utf-8")) and data.endswith(b"line 699999\n")
    assert b"\nline " in data[:400]                           # 從一整行開始
    assert (logs / "small.log").stat().st_size == 100 and (logs / "selftest_fail_new.png").exists()
    assert not (logs / "selftest_fail_old.png").exists() and not (logs / "收更新報告.txt").exists()


def test_backups_to_keep(tmp_path):
    from magic import updater as U
    assert U.backups_to_keep({}) == 3 and U.backups_to_keep({"update_backups": 5}) == 5
    assert U.backups_to_keep({"update_backups": 0}) == 1 and U.backups_to_keep({"update_backups": 99}) == 10
    assert U.backups_to_keep({"update_backups": "x"}) == 3
    b = tmp_path / "_backup"
    for i in range(6):
        d = b / f"v0.{i}"
        d.mkdir(parents=True)
        t = time.time() - (10 - i) * 60
        os.utime(d, (t, t))
    U._prune_backups(str(b), keep=2)
    assert sorted(p.name for p in b.iterdir()) == ["v0.4", "v0.5"]
