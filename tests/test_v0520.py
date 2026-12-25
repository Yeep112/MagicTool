"""v0.52：yeep_core（共用核心）規則與各模組、result.json schema 2、參數差異、identity.json、發佈前檢查、文件。
全部用程式產生的合成資料。"""
import ast
import json
import os
import pathlib

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
CORE = ROOT / "magic" / "yeep_core"


# ---------------------------------------------------------------------------- yeep_core 的規則
def _imports(path):
    t = ast.parse(path.read_text(encoding="utf-8"))
    out = []
    for n in ast.walk(t):
        if isinstance(n, ast.Import):
            out += [(a.name, 0) for a in n.names]
        elif isinstance(n, ast.ImportFrom):
            out.append((n.module or "", n.level))
    return out


def test_yeep_core_only_imports_itself_or_stdlib():
    bad = []
    for p in CORE.glob("*.py"):
        for mod, level in _imports(p):
            if level >= 2 or mod.startswith("magic"):
                bad.append(f"{p.name}: {'.' * level}{mod}")
    assert not bad, "yeep_core 不能 import magic 的其他地方：" + "、".join(bad)


def test_yeep_core_python39_syntax_and_utf8():
    for p in list(CORE.glob("*.py")) + [ROOT / "magic" / "updater.py"]:
        ast.parse(p.read_text(encoding="utf-8"), feature_version=(3, 9))
    for p in CORE.glob("*.py"):
        src = p.read_text(encoding="utf-8")
        for line in src.splitlines():
            if "popen(" in line and "PIPE" not in line:
                continue                                    # 只是叫起一個程式、不讀它印的字，沒有編碼的問題
            if "open(" in line and "encoding" not in line and '"rb"' not in line and "'rb'" not in line \
                    and "urlopen" not in line and "def " not in line:
                assert False, f"{p.name}：讀寫文字檔要寫 encoding=\"utf-8\"：{line.strip()}"


def test_every_module_has_usage_doc():
    for p in CORE.glob("*.py"):
        doc = ast.get_docstring(ast.parse(p.read_text(encoding="utf-8"))) or ""
        assert len(doc) > 40, f"{p.name} 開頭要有說明（做什麼、怎麼用、依賴什麼）"
        if p.name != "__init__.py":
            assert "依賴" in doc, f"{p.name} 的說明要寫依賴什麼"
    assert (CORE / "README.md").is_file() and (ROOT / "docs" / "core-modules.md").is_file()


def test_old_import_paths_still_work():
    from magic.core import autosave, reproduce, settings
    from magic.etching import gsync, store
    from magic.yeep_core import autosave as YA
    from magic.yeep_core import gsync as YG
    assert autosave is YA, "舊的 magic.core.autosave 要是同一個模組"
    assert store.SheetError is YG.SheetError and gsync.GspreadSheet is YG.GspreadSheet
    assert issubclass(gsync.ScriptSheet, YG.ScriptSheet) and gsync.ScriptSheet.user_agent == "MagicTool"
    assert callable(reproduce.locate) and callable(settings._merge) and settings.dumps({"a": 1}).startswith("#")
    assert autosave.label("flake").startswith("Flake")


# ---------------------------------------------------------------------------- 各模組
def test_settings_toml_round_trip(tmp_path):
    from magic.yeep_core import settings as YS
    d = {"a": 1, "b": "C:\\data\\x", "t": {"x": True, "y": [1, 2], "z": "it's"}}
    p = tmp_path / "s.toml"
    p.write_text(YS.dumps(d, "# hi"), encoding="utf-8")
    assert YS.load_toml(p) == d
    assert YS.load_toml_fallback(p) == d
    assert YS.merge({"t": {"x": False, "k": 1}}, {"t": {"x": True}}) == {"t": {"x": True, "k": 1}}
    YS.write_json(tmp_path / "j.json", {"名字": "測"})
    assert YS.read_json(tmp_path / "j.json") == {"名字": "測"}
    assert YS.read_json(tmp_path / "沒有.json", {"d": 1}) == {"d": 1}


def test_identity_missing_and_existing(tmp_path, monkeypatch):
    monkeypatch.setenv("YEEP_DATA", str(tmp_path / "Yeep"))
    from magic.yeep_core import identity
    assert identity.load() is None and identity.get_name("預設") == "預設"
    identity.save_name("  小明 ")
    assert identity.get_name() == "小明"
    p = identity.path()
    d = json.loads(p.read_text(encoding="utf-8"))
    d["other"] = 1
    p.write_text(json.dumps(d), encoding="utf-8")
    identity.save_name("小華")
    d = json.loads(p.read_text(encoding="utf-8"))
    assert d == {"name": "小華", "other": 1}, "其他欄位要保留"
    p.write_text("壞掉", encoding="utf-8")
    assert identity.get_name() == ""


def test_magic_user_name_uses_identity_in_test_folder(tmp_path, monkeypatch):
    monkeypatch.setenv("MAGIC_DATA", str(tmp_path / "md"))
    monkeypatch.delenv("YEEP_DATA", raising=False)
    from magic.core import settings as S
    assert S.user_name({"samples": {"user": "舊名字"}}) == "舊名字"
    assert not S.identity_exists()
    S.set_user_name("新名字")
    assert (tmp_path / "md" / "Yeep" / "identity.json").is_file(), "測試時身分檔放在 MAGIC_DATA 裡"
    assert S.user_name({"samples": {"user": "舊名字"}}) == "新名字"


def test_backup_keep_and_restore(tmp_path):
    from magic.yeep_core import backup
    f = tmp_path / "log.csv"
    assert backup.backup_file(f) is None
    for i in range(5):
        f.write_text(f"v{i}", encoding="utf-8")
        backup.backup_file(f, keep=3)
    bs = backup.list_backups(f)
    assert len(bs) == 3 and bs[0].read_text(encoding="utf-8") == "v4"
    backup.restore(bs[-1], f)
    assert f.read_text(encoding="utf-8") == "v2"


def test_help_tipbook():
    from magic.yeep_core import help as YH
    tips = {"Page": {"⇩ 存檔…": "存起來", "re:^刪除": ("刪掉", "先選一筆")}, "*": {"關閉": "關掉"}}
    b = YH.TipBook(tips, {"Dialog": "Page"})
    assert b.lookup("⇩ 存檔", ["Dialog"]) == ("存起來", "")
    assert b.lookup("刪除這筆", ["Page"]) == ("刪掉", "先選一筆")
    assert b.lookup("關閉", ["Page"]) == ("關掉", "")
    assert b.lookup("沒有", ["Page"]) == ("", "")
    assert YH.norm("  ⇩ 存檔… ") == "存檔" and YH.norm("↻") == "↻"
    idx = [("存檔", "Flake", "存設計"), ("匯出", "Flake", "存成 GDS")]
    assert YH.search(idx, "存")[0][0] == "存檔"


def test_gsync_helpers():
    from magic.yeep_core import gsync as YG
    assert YG.a1(1, 0) == "A1" and YG.a1(3, 27) == "AB3"
    assert YG.runs([(0, "a"), (1, "b"), (3, "c")]) == [(0, ["a", "b"]), (3, ["c"])]
    assert YG.parse_sheet_key("https://docs.google.com/spreadsheets/d/abc_DEF-1/edit") == "abc_DEF-1"
    assert YG.last_content_row([["h"], ["x"], [""], [" "]], [0]) == 2
    with pytest.raises(YG.SheetError):
        YG.ScriptSheet("https://example.com/x", "t")


def test_updater_base():
    from magic import updater
    from magic.yeep_core import updater_base as UB
    assert UB.parse_version("v0.52.0") > UB.parse_version("0.9.9") > UB.parse_version("0.9")
    assert updater.parse_version is UB.parse_version
    rel = {"version": "0.52.0", "notes": ["新"], "history": [{"version": "0.51.0", "notes": ["舊"]}]}
    assert [v for v, _, _ in UB.notes_since(rel, "0.50.0")] == ["0.52.0", "0.51.0"]


# ---------------------------------------------------------------------------- result.json schema 2
def test_result_stamp_and_read(tmp_path):
    from magic.yeep_core import result as YR
    old = {"software": "Magic Tool", "version": "0.51.0", "instrument": "PPMS", "analysis": "R(T)",
           "params": {"a": "1"}, "sources": [{"path": "x.dat", "qcodes_guid": "aaaa-1"}, "y.dat"]}
    p1 = tmp_path / "old.json"
    p1.write_text(json.dumps(old), encoding="utf-8")
    r1 = YR.read(p1)
    assert YR.schema_of(r1) == 1 and r1["provenance"]["app"] == "Magic Tool" and r1["provenance"]["params"] == {"a": "1"}
    new = YR.stamp(old, "Magic Tool", "0.52.0", "小明")
    assert new["schema"] == 2 and new["format"] == "magic-sample-result"
    assert new["provenance"] == {"params": {"a": "1"}, "app": "Magic Tool", "app_version": "0.52.0", "user": "小明",
                                 "qcodes_guid": ["aaaa-1"]}
    assert new["params"] == old["params"] and new["version"] == "0.51.0", "舊的欄位不動"
    other = {"schema": 2, "provenance": {"app": "LowTempAnalysis", "app_version": "2.43.0", "params": {}}}
    assert YR.app_of(YR.upgrade(other)) == "LowTempAnalysis"


def test_export_result_writes_schema2(tmp_path, monkeypatch):
    monkeypatch.setenv("MAGIC_DATA", str(tmp_path / "md"))
    monkeypatch.setenv("YEEP_DATA", str(tmp_path / "Yeep"))
    from magic.core.records import export_result
    from magic.core import reproduce
    from magic.yeep_core import identity
    identity.save_name("測試者")
    src = tmp_path / "data.dat"
    src.write_text("1 2\n", encoding="utf-8")

    class R:
        tables, text, summary, warnings = {}, "", {"k": 1}, []
    out = export_result(tmp_path / "out", "PPMS", "R(T)", None, R(), {"T": "300"}, [str(src)], "0.52.0")
    rec = json.loads((out / "result.json").read_text(encoding="utf-8"))
    assert rec["schema"] == 2 and rec["provenance"]["user"] == "測試者" and rec["provenance"]["app_version"] == "0.52.0"
    assert reproduce.load(out / "result.json")["analysis"] == "R(T)"
    other = tmp_path / "lta.json"
    other.write_text(json.dumps({"schema": 2, "software": "LowTempAnalysis", "analysis": "x",
                                 "provenance": {"app": "LowTempAnalysis"}}), encoding="utf-8")
    with pytest.raises(ValueError, match="LowTempAnalysis"):
        reproduce.load(other)


def test_diff_params():
    from magic.yeep_core import result as YR
    used = {"a": "1e-3", "b": "5", "gone": "x", "flag": True, "_internal": {"x": 1}}
    defaults = {"a": "0.001", "b": "3", "flag": "True", "new": "7"}
    d = {r["key"]: r for r in YR.diff_params(used, defaults, {"flag": "bool"}, {"b": "點數"})}
    assert set(d) == {"b", "gone", "new"}, d
    assert d["b"]["what"] == "changed" and d["b"]["label"] == "點數" and d["b"]["used"] == "5"
    assert d["gone"]["what"] == "removed" and d["new"]["what"] == "added"
    assert YR.diff_params({"a": "1"}, {"a": "1"}) == []


# ---------------------------------------------------------------------------- 發佈前檢查
def test_release_checks(tmp_path):
    from magic.yeep_core import release as YR
    assert YR.check_email("x@users.noreply.github.com") == []
    assert YR.check_email("someone@gmail.com") and YR.check_email("")
    assert len(YR.check_docs(tmp_path)) == 2
    (tmp_path / "CLAUDE.md").write_text("x", encoding="utf-8")
    (tmp_path / "docs").mkdir()
    assert YR.check_docs(tmp_path) == []
    ip = ".".join(["192", "168", "50", "54"])                       # 測試資料用拼的，不要讓檢查掃到這個檔
    sheet = "docs.google.com/spreadsheets/d/" + "A" * 30
    tok = "ghp_" + "x" * 36
    (tmp_path / "a.py").write_text(f"HOST = '{ip}'\nURL = '{sheet}'\nT = '{tok}'\n", encoding="utf-8")
    (tmp_path / "ok.py").write_text("HOST = '127.0.0.1'  # 本機\nVER = '0.52.0'\nEX = '192.0.2.10'\n", encoding="utf-8")
    (tmp_path / "m.db").write_bytes(b"x")
    bad = YR.scan_files(tmp_path, ["a.py", "ok.py", "m.db", "沒有.py"])
    txt = "\n".join(bad)
    assert "寫死的 IP" in txt and "Google Sheet 網址" in txt and "GitHub token" in txt and "m.db" in txt
    assert "ok.py" not in txt
    assert tok not in txt, "找到的 token 要遮掉中間"
    assert YR.issues(tmp_path, ["ok.py"], "x@users.noreply.github.com") == []


def test_repo_itself_passes_release_scan():
    from magic.yeep_core import release as YR
    import subprocess
    try:
        files = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True,
                               encoding="utf-8").stdout.split()
    except OSError:
        pytest.skip("沒有 git")
    if not files:
        pytest.skip("不是 git 資料夾")
    assert YR.check_docs(ROOT) == []
    assert YR.scan_files(ROOT, files) == []


# ---------------------------------------------------------------------------- 文件
def test_docs_present_and_agents_matches_claude():
    for f in ("README.md", "core-modules.md", "pec.md", "etch-rate-methods.md", "research-log.md"):
        assert (ROOT / "docs" / f).is_file(), f
    claude = (ROOT / "CLAUDE.md").read_text(encoding="utf-8")
    agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    assert agents.endswith(claude), "AGENTS.md 要和 CLAUDE.md 同內容（改的時候兩份一起改）"
    em = (ROOT / "docs" / "etch-rate-methods.md").read_text(encoding="utf-8")
    for k in ("R1", "R2", "R2n", "R3", "R4", "time_fit", "管制圖"):
        assert k in em, k


def test_ci_has_python39_windows():
    wf = (ROOT / ".github" / "workflows" / "test.yml").read_text(encoding="utf-8")
    assert 'python: "3.9"' in wf and "Windows Python 3.9" in wf


def test_release_notes():
    r0 = json.loads((ROOT / "release.json").read_text(encoding="utf-8"))
    r = next((v for v in [r0] + list(r0.get("history", [])) if v.get("version") == "0.52.0"), None)
    assert r is not None, "release.json 要有 0.52.0 的說明（目前版本或 history）"
    assert "yeep_core" in "".join(r["notes"]) or "共用" in "".join(r["notes"])
