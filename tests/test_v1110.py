"""v0.111.0：只看圖、複製圖、拖放、清單多幾列、檔名省略中間、F1 先列主畫面的功能、穩定版。

不開視窗的部分（開視窗的在 magic/selftest.py 的 _gui_v1110）。全部用編的資料。
"""
import ast
import json
import os
import sys
import time
import zipfile

import pytest


# ---------------------------------------------------------------------------------------------- 檔名：省略中間
def test_fit_middle_keeps_head_and_tail():
    from magic.core.panes import fit_middle
    m = len                                                       # 一個字算 1 寬
    name = "hBN_graphene_TaS2_sampleA_cooldown3_RT_2K.dat"
    assert fit_middle(m, name, 100) == name, "放得下就不動"
    s = fit_middle(m, name, 24)
    assert len(s) <= 24 and "…" in s
    assert s.startswith("hBN_") and s.endswith("2K.dat"), s      # 頭尾都留著（差別常在最後面）
    assert fit_middle(m, name, 1) == "…" and fit_middle(m, name, 0) == ""
    for w in range(2, len(name) + 2):                             # 每一種寬度都不能超過
        assert len(fit_middle(m, name, w)) <= w


def test_modified_time_column_is_short_this_year():
    from magic.gui.files_panel import _when
    now = time.localtime()
    this = time.mktime((now.tm_year, 3, 5, 14, 7, 0, 0, 0, -1))
    old = time.mktime((now.tm_year - 2, 3, 5, 14, 7, 0, 0, 0, -1))
    assert _when(this) == "03-05 14:07"
    assert _when(old) == f"{now.tm_year - 2}-03-05"
    assert len(_when(this)) < len("2026-03-05 14:07")


# ---------------------------------------------------------------------------------------------- 複製圖
def test_clipboard_dib_is_bmp_without_file_header():
    import struct

    from PIL import Image

    from magic.gui import clip
    img = Image.new("RGBA", (7, 5), (10, 20, 30, 0))              # 全透明 → 鋪白色
    d = clip.dib_bytes(img)
    size, w, h, planes, bits = struct.unpack("<IiiHH", d[:16])
    assert (size, w, h, planes, bits) == (40, 7, 5, 1, 24)
    row = (7 * 3 + 3) // 4 * 4
    assert len(d) == 40 + row * 5 and d[40:43] == b"\xff\xff\xff", "透明的地方要是白的"


@pytest.mark.skipif(sys.platform == "win32", reason="Windows 上會真的動到剪貼簿：在介面自我測試（雲端）裡測")
def test_copy_image_says_unsupported_off_windows():
    from PIL import Image

    from magic.gui import clip
    ok, msg = clip.copy_image(Image.new("RGB", (2, 2)))
    assert ok is False and "存圖" in msg and clip.has_image() is None


# ---------------------------------------------------------------------------------------------- 拖放
def test_dropfiles_message_handler_never_touches_tk():
    """訊息處理（proc）裡不能碰 Tk：那時候 Tk 正在處理訊息，從裡面再叫 Tk 會把 tkinter 的執行狀態弄亂、之後當掉。
    只能把路徑記下來，另外由 poll 拿出來用。"""
    import magic.gui.dropfiles as DF
    tree = ast.parse(open(DF.__file__, encoding="utf-8").read())
    inst = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "install")
    proc = next(n for n in ast.walk(inst) if isinstance(n, ast.FunctionDef) and n.name == "proc")
    names = {n.id for n in ast.walk(proc) if isinstance(n, ast.Name)}
    assert "win" not in names and "on_drop" not in names, "proc 裡不能用到 Tk 的視窗、不能直接叫 on_drop"
    poll = next(n for n in ast.walk(inst) if isinstance(n, ast.FunctionDef) and n.name == "poll")
    assert "on_drop" in {n.id for n in ast.walk(poll) if isinstance(n, ast.Name)}


@pytest.mark.skipif(sys.platform == "win32", reason="Windows 的在介面自我測試裡用真的訊息測")
def test_dropfiles_is_a_noop_off_windows():
    import magic.gui.dropfiles as DF

    class W:
        pass
    assert DF.install(W(), lambda p: None) is False and DF.fake_drop(W(), ["x"]) is False
    DF.uninstall(W())


# ---------------------------------------------------------------------------------------------- F1：空白時
def test_feature_map_lists_main_window_features_before_dialog_ones(monkeypatch):
    from magic.gui import featuremap as FM
    from magic.gui import guide
    dlg = next(iter(guide.DIALOG_OPEN))
    page = guide.DIALOG_OPEN[dlg][0]
    name = guide.PAGE_NAMES.get(page, page)
    where_d = f"{name} →「x」裡面"
    index = [("小視窗的 A", where_d, "d", dlg, ("button", "A")), ("主畫面的 B", name, "d", page, ("button", "B")),
             ("小視窗的 C", where_d, "d", dlg, ("button", "C")), ("主畫面的 D", name, "d", page, ("button", "D"))]
    used = {}
    monkeypatch.setattr(FM, "counts", lambda app: used)
    monkeypatch.setattr(FM, "uses", lambda app, e, n=None: used.get(e[0], 0))
    g = dict(FM.groups(None, index, page))
    assert [e[0] for e in g[name]] == ["主畫面的 B", "主畫面的 D", "小視窗的 A", "小視窗的 C"]
    used["小視窗的 C"] = 3                                         # 用過的還是排最前面
    g = FM.groups(None, index, page)
    assert g[0][0].startswith("★") and g[0][1][0][0] == "小視窗的 C"
    assert [e[0] for e in dict(g)[name]][0] == "小視窗的 C"


def test_new_features_are_searchable_and_point_to_real_methods():
    from magic.gui import guide
    from magic.gui.app import App
    titles = {t: act for t, _p, _d, _k, act in guide.EXTRA_SEARCH}
    for label in ("只看圖", "複製圖", "把檔案拖進視窗"):
        kind, arg = titles[label]
        assert kind == "app" and callable(getattr(App, arg)), label
        assert any(lab == label for _s, lab, _t in guide.NEW["0.111.0"])
    assert "◐ 狀態 ▾" in guide.TIPS["Samples"]
    from magic.gui import hotkeys, navbar
    assert hotkeys.APP_KEYS["F11"] == "只看圖" and hotkeys.APP_KEYS["Ctrl+Shift+C"] == "複製圖"
    assert "Copy" in navbar.TIPS and "Focus" in navbar.TIPS


# ---------------------------------------------------------------------------------------------- 穩定版
SHA = "a" * 40


def _remote(tmp_path, stable=True):
    d = {"version": "0.9.0", "repo": "o/r", "branch": "main", "date": "2026-12-25", "notes": ["九"],
         "history": [{"version": "0.8.0", "date": "d", "notes": ["八"]}, {"version": "0.7.0", "date": "d", "notes": ["七"]},
                     {"version": "0.6.0", "date": "d", "notes": ["六"]}]}
    if stable:
        d["stable"] = {"version": "0.7.0", "commit": SHA}
    p = tmp_path / "remote.json"
    p.write_text(json.dumps(d), encoding="utf-8")
    return p.as_uri()


def _installed(tmp_path, version, monkeypatch):
    from magic import updater
    root = tmp_path / "inst"
    (root / "magic").mkdir(parents=True, exist_ok=True)
    (root / "magic" / "__main__.py").write_text("# old\n", encoding="utf-8")
    (root / "release.json").write_text(json.dumps({"version": version, "repo": "o/r", "branch": "main"}), encoding="utf-8")
    monkeypatch.setattr(updater, "TOOL_ROOT", str(root))
    return root


def test_stable_marker_format():
    from magic import updater as U
    assert U.stable_of({"version": "0.9.0", "stable": {"version": "v0.7.0", "commit": SHA.upper()}}) == ("0.7.0", SHA)
    assert U.stable_of({"version": "0.9.0"}) is None
    assert U.stable_of({"version": "0.6.0", "stable": {"version": "0.7.0", "commit": SHA}}) is None, "不能比這份的版本新"
    assert U.stable_of({"version": "0.9.0", "stable": {"version": "0.7.0", "commit": "abc"}}) is None, "要完整的 commit"
    assert U.stable_of({"version": "0.9.0", "stable": "0.7.0"}) is None


def test_check_follows_stable_by_default_and_never_downgrades(tmp_path, monkeypatch):
    from magic import updater as U
    url = _remote(tmp_path)
    _installed(tmp_path, "0.6.0", monkeypatch)
    i = U.check(url=url)
    assert (i["latest"], i["newer"], i["channel"], i["newest"], i["commit"]) == ("0.7.0", True, "stable", "0.9.0", SHA)
    assert [v for v, _d, _n in i["since"]] == ["0.7.0"] and i["notes"] == ["七"], "只給到穩定版為止的說明"
    assert "0.9.0" in U.trial_text(i)
    j = U.check(url=url, channel="latest")                        # 勾了「也收還在試用的新版本」
    assert (j["latest"], j["newer"], j.get("channel")) == ("0.9.0", True, None)
    _installed(tmp_path, "0.8.0", monkeypatch)                    # 已經比穩定版新：不通知、不降回去
    k = U.check(url=url)
    assert k["newer"] is False and "不用更新" in U.up_to_date_text(k) and "0.9.0" in U.up_to_date_text(k)
    _installed(tmp_path, "0.7.0", monkeypatch)
    assert U.check(url=url)["newer"] is False


def test_check_without_marker_is_unchanged(tmp_path, monkeypatch):
    from magic import updater as U
    url = _remote(tmp_path, stable=False)
    _installed(tmp_path, "0.6.0", monkeypatch)
    i = U.check(url=url)
    assert (i["latest"], i["newer"]) == ("0.9.0", True) and "channel" not in i and "stable" not in i
    assert U.up_to_date_text({"current": "0.9.0"}) == "已經是最新版 v0.9.0"


def test_dev_folder_always_looks_at_latest(tmp_path, monkeypatch):
    """開發用資料夾（發佈要比的是最新的版本號）：有標穩定版也看最新的。"""
    from magic import updater as U
    url = _remote(tmp_path)
    root = _installed(tmp_path, "0.6.0", monkeypatch)
    (root / ".git").mkdir()
    assert U.default_channel(str(root)) == "latest"
    assert U.check(url=url)["latest"] == "0.9.0"


def test_stable_commit_must_be_published_and_tested():
    from magic import updater as U
    ahead, ok = (lambda u, t: {"status": "ahead"}), (lambda *a: ("success", ""))
    assert U.stable_blocked("o/r", "main", SHA, get_json=ahead, ci=ok) == ""
    assert U.stable_blocked("o/r", "main", SHA, get_json=lambda u, t: {"status": "identical"}, ci=ok) == ""
    for status in ("diverged", "behind", ""):
        assert "不在發佈過的版本裡" in U.stable_blocked("o/r", "main", SHA, get_json=lambda u, t, s=status: {"status": s}, ci=ok)
    for state in ("failure", "running", "none"):                  # 中間的 commit 沒測過、沒過：不裝
        assert "雲端測試全部通過" in U.stable_blocked("o/r", "main", SHA, get_json=ahead, ci=lambda *a, s=state: (s, "x"))
    for state in ("ratelimit", "error"):                          # 查不到：不裝，晚一點再試
        assert "晚一點再試" in U.stable_blocked("o/r", "main", SHA, get_json=ahead, ci=lambda *a, s=state: (s, "x"))

    def boom(u, t):
        raise OSError("沒網路")
    assert "先不更新" in U.stable_blocked("o/r", "main", SHA, get_json=boom, ci=ok)
    assert "寫錯" in U.stable_blocked("o/r", "main", "abc", get_json=ahead, ci=ok)
    seen = []
    U.stable_blocked("o/r", "main", SHA, get_json=lambda u, t: seen.append(u) or {"status": "ahead"}, ci=ok)
    assert seen == [f"https://api.github.com/repos/o/r/compare/{SHA}...main"], "只問 GitHub 原本就在用的那一台"


def _zip(path, version, comment=b""):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("MagicTool-x/magic/__main__.py", "# new\n")
        z.writestr("MagicTool-x/release.json", json.dumps({"version": version, "repo": "o/r"}))
        z.comment = comment


def test_stable_install_refuses_anything_that_is_not_the_marked_copy(tmp_path, monkeypatch):
    from magic import updater as U
    root = _installed(tmp_path, "0.6.0", monkeypatch)
    info = {"channel": "stable", "stable": {"version": "0.7.0", "commit": SHA}}
    zp = str(tmp_path / "u.zip")

    def untouched():
        return (root / "magic" / "__main__.py").read_text(encoding="utf-8") == "# old\n" and not (root / "_backup").exists()
    _zip(zp, "0.9.0", comment=SHA.encode())                       # 版本號不對（標 0.7.0，下載到 0.9.0）
    with pytest.raises(RuntimeError, match="沒有安裝"):
        U.apply_update(info, log=lambda m: None, zip_source=zp, root=str(root))
    assert untouched()
    _zip(zp, "0.7.0", comment=SHA.encode())                       # 對的那一份：裝
    assert U.apply_update(info, log=lambda m: None, zip_source=zp, root=str(root)) == "0.7.0"
    assert U.installed_commit(str(root)) == SHA
    with pytest.raises(RuntimeError, match="寫錯"):               # 標記壞掉
        U.apply_update({"channel": "stable", "stable": {"version": "0.7.0", "commit": "abc"}}, log=lambda m: None,
                       zip_source=zp, root=str(root))


def test_stable_download_asks_github_first_and_stops_when_blocked(tmp_path, monkeypatch):
    from magic import updater as U
    root = _installed(tmp_path, "0.6.0", monkeypatch)
    info = {"channel": "stable", "stable": {"version": "0.7.0", "commit": SHA}}
    got = []
    monkeypatch.setattr(U, "_get", lambda url, timeout=10: got.append(url) or b"")
    with pytest.raises(RuntimeError, match="擋下來"):
        U.apply_update(info, log=lambda m: None, root=str(root), verify=lambda repo, branch, sha: "擋下來")
    assert got == [], "沒確認過就不下載"
    zp = tmp_path / "u.zip"
    _zip(str(zp), "0.7.0", comment=b"b" * 40)                     # 下載到的不是標的那個 commit
    monkeypatch.setattr(U, "_get", lambda url, timeout=10: got.append(url) or zp.read_bytes())
    with pytest.raises(RuntimeError, match="不是穩定版標的那一份"):
        U.apply_update(info, log=lambda m: None, root=str(root), verify=lambda *a: "")
    assert got == [f"https://github.com/o/r/archive/{SHA}.zip"], "只下載標的那一個 commit"
    assert (root / "magic" / "__main__.py").read_text(encoding="utf-8") == "# old\n"


def test_publish_refuses_a_marker_that_is_not_on_main():
    from magic import updater as U

    class R:
        def __init__(self, code=0, out=""):
            self.returncode, self.stdout = code, out
    rel = {"version": "0.9.0", "stable": {"version": "0.7.0", "commit": SHA}}
    calls = []

    def git_ok(*a):
        calls.append(a)
        return R(0, json.dumps({"version": "0.7.0"})) if a[0] == "show" else R(0)
    assert U.stable_problem(rel, git_ok, "main") == ""
    assert calls[0] == ("merge-base", "--is-ancestor", SHA, "origin/main"), "要已經在 GitHub 的 main 上（發佈過）"
    assert "不在 GitHub 的 main 上" in U.stable_problem(rel, lambda *a: R(1), "main")
    assert "那一份是 v0.8.0" in U.stable_problem(rel, lambda *a: R(0, json.dumps({"version": "0.8.0"})), "main")
    assert U.stable_problem({"version": "0.9.0"}, lambda *a: R(1), "main") == "", "沒寫 = 每個人都收最新的"
    assert "要寫成" in U.stable_problem({"version": "0.9.0", "stable": {"version": "0.7.0"}}, git_ok, "main")


def test_this_repo_marker_is_well_formed():
    """repo 自己的 release.json：有寫 stable 就要是對的格式（在不在 main 上，發佈時用 git 查）。"""
    from magic import updater as U
    rel = json.load(open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "release.json"), encoding="utf-8"))
    if "stable" in rel:
        assert U.stable_of(rel) is not None


def test_publish_still_runs_the_marker_check_and_the_gate():
    """發佈、收更新的那幾關都還在（這一版動了 updater.py）。"""
    src = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "magic", "updater.py"), encoding="utf-8").read()
    assert "why = stable_problem(rel, lambda *a: run(*a, check=False, quiet=True), branch)" in src
    assert 'if not gate_check(root, old, pend, new.get("version", "?"), log, git):' in src
    assert "problems = YR.issues(root, files, email)" in src
