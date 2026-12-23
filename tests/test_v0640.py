"""v0.64：yeep-core 1.0.0 複製進來（vendor）、輸入框游標放最後、整列可點、狀態列訊息紀錄、
存圖不受畫圖加速影響、自動更新記「實際裝的那一份」commit、離線模式只存在共用的 network.json。"""
import io
import json
import os
import zipfile

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CORE = os.path.join(ROOT, "magic", "yeep_core")


# ---------------------------------------------------------------------------------------------- yeep-core（複製來的固定版本）
def test_yeep_core_matches_vendor_manifest():
    from magic.yeep_core import vendor
    bad = vendor.verify(CORE)
    assert bad == [], ("magic/yeep_core 裡從 yeep-core 複製來的檔被直接改過或不見了："
                       + "、".join(f"{n}（{why}）" for n, why in bad)
                       + "。不要直接改複製來的檔：先到 Yeep112/yeep-core 改、發新版本，"
                         "再用 yeep-core 的 tools/vendor.py 重新複製進來（見 docs/shared-code.md）")


def test_yeep_core_manifest_lists_every_module_and_version():
    from magic import yeep_core
    from magic.yeep_core import vendor
    man = vendor.read_manifest(CORE)
    assert man and man["package"] == "yeep-core" and man["version"] == yeep_core.__version__
    have = {n for n in os.listdir(CORE) if n.endswith(".py") or n == "README.md"}
    assert have == set(man["files"]), ("magic/yeep_core 的檔案和 _yeep_core.json 列的不一樣："
                                       f"多了 {sorted(have - set(man['files']))}，少了 {sorted(set(man['files']) - have)}")


def test_shared_code_doc_points_to_yeep_core():
    text = open(os.path.join(ROOT, "docs", "shared-code.md"), encoding="utf-8").read()
    assert "Yeep112/yeep-core" in text and "_yeep_core.json" in text
    for f in ("CLAUDE.md", "AGENTS.md", os.path.join("docs", "core-modules.md")):
        t = open(os.path.join(ROOT, f), encoding="utf-8").read()
        assert "yeep-core" in t and "vendor" in t, f"{f} 要寫：正本在 yeep-core，這裡是複製的（要改先改 yeep-core 再 vendor）"


def test_claude_and_agents_have_shared_rules():
    for f in ("CLAUDE.md", "AGENTS.md"):
        t = open(os.path.join(ROOT, f), encoding="utf-8").read()
        assert "游標" in t and "整列" in t, f"{f} 的共用固定規則要有：輸入框游標放最後、展開收起點整列"
        assert "## 好幾個對話同時更新" in t and "claim/" in t, f"{f} 要有多對話更新規則"
    wl = open(os.path.join(ROOT, "docs", "worklog.md"), encoding="utf-8").read()
    assert "## 進行中" in wl.split("\n## v")[0], "docs/worklog.md 最上面要有「## 進行中」"


# ---------------------------------------------------------------------------------------------- 游標放最後、整列可點
def test_app_installs_caret_for_all_inputs():
    src = open(os.path.join(ROOT, "magic", "gui", "app.py"), encoding="utf-8").read()
    assert "caret.install(root)" in src, "App.__init__ 要用 caret.install 套到全部的輸入框"
    car = open(os.path.join(ROOT, "magic", "gui", "caret.py"), encoding="utf-8").read()
    for cls in ("TEntry", "Entry", "TCombobox", "TSpinbox", "Text"):
        assert f'"{cls}"' in car, cls


def test_collapse_rows_are_whole_row_clickable():
    gui = os.path.join(ROOT, "magic", "gui")
    need = {"figure_panel.py": "on_blank=self.toggle_style",   # v0.64：畫在 Canvas 上，空白處點一下
            "etch_wizard.py": "row_toggle(mh, self.toggle_process)",
            "afm_page.py": "on_blank=self.toggle_calib",         # v0.97：標題列畫在 Canvas 上（SectionHead）
            "params_panel.py": "if kind == \"adv\":"}   # v0.64：畫在 Canvas 上，「進階設定」整列是一格
    for fn, s in need.items():
        assert s in open(os.path.join(gui, fn), encoding="utf-8").read(), f"{fn}：展開 / 收起要整列都可以點"
    afm = open(os.path.join(gui, "afm_page.py"), encoding="utf-8").read()
    for k in ("tools", "hist"):
        assert f'on_blank=lambda: self.toggle_fold("{k}")' in afm, f"AFM 的「{k}」標題整列都要可以點"
    fp = open(os.path.join(gui, "flake_page.py"), encoding="utf-8").read()
    assert "群組點一下" in fp, "Flake 圖層群組要點一下就展開 / 收起（不用雙擊）"


# ---------------------------------------------------------------------------------------------- 狀態列訊息紀錄
def test_status_history_keeps_30_newest_first_and_merges_repeats():
    from magic.gui import status_history as SH
    h = SH.History()
    for i in range(40):
        h.add(f"訊息 {i}", "info", t=1000 + i)
    assert len(h) == SH.KEEP == 30
    lines = h.lines()
    assert "訊息 39" in lines[0] and "訊息 10" in lines[-1]
    assert not h.add("訊息 39", "info") and "（×2）" in h.lines()[0]      # 連續一樣的：只記一次
    assert not h.add("   ")                                               # 空的不記
    h.add("寫入失敗", "error")
    assert h.lines()[0].split("　", 1)[1].startswith("✗ 寫入失敗")
    assert "點一下" in SH.tip_text("很長的訊息") and SH.tip_text("很長的訊息").startswith("很長的訊息")


# ---------------------------------------------------------------------------------------------- 畫圖加速、存圖不變
def test_plot_speedups_do_not_change_saved_figures():
    pytest.importorskip("matplotlib")
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np
    from magic.core import plotstyle as PS
    PS.apply(force=True)
    rc = matplotlib.rcParams
    assert rc["path.simplify"] and rc["path.simplify_threshold"] == PS.SCREEN_SIMPLIFY
    assert rc["agg.path.chunksize"] == PS.AGG_CHUNK
    x = np.linspace(0, 1, 50000)
    y = np.sin(80 * x) + 0.02 * np.random.default_rng(1).normal(size=x.size)

    def render(**rcp):
        with matplotlib.rc_context(rcp):
            fig, ax = plt.subplots(figsize=(4, 3))
            ln, = ax.plot(x, y)
        b = io.BytesIO()
        fig.savefig(b, format="png", dpi=150)
        th = ln.get_path().simplify_threshold
        plt.close(fig)
        return plt.imread(io.BytesIO(b.getvalue())), th
    fast, th = render()
    assert th == PS.SCREEN_SIMPLIFY, "存完圖要改回螢幕用的（畫面一樣快）"
    plain, _ = render(**{"path.simplify_threshold": 1 / 9, "agg.path.chunksize": 0})
    assert fast.shape == plain.shape and float(np.abs(fast - plain).max()) == 0.0, "存出來的圖要和沒加速時一模一樣"
    assert len(x) == 50000                                            # 計算照用全部資料（只影響畫面）


# ---------------------------------------------------------------------------------------------- 自動更新：記實際裝的那一份
def _fake_zip(path, version, comment=b""):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("MagicTool-x/magic/__main__.py", "# new\n")
        z.writestr("MagicTool-x/release.json", json.dumps({"version": version, "repo": "Yeep112/MagicTool"}))
        z.comment = comment


def _installed(tmp_path):
    root = tmp_path / "inst"
    (root / "magic").mkdir(parents=True)
    (root / "magic" / "__main__.py").write_text("# old\n", encoding="utf-8")
    (root / "release.json").write_text(json.dumps({"version": "0.1.0", "repo": "Yeep112/MagicTool", "branch": "main"}),
                                       encoding="utf-8")
    (root / ".installed_commit").write_text("a" * 40, encoding="utf-8")
    return root


def test_update_records_commit_written_in_the_zip(tmp_path, monkeypatch):
    from magic import updater
    calls = []
    monkeypatch.setattr(updater, "remote_commit", lambda *a, **k: calls.append(a) or ("c" * 40, "newer push"))
    root = _installed(tmp_path)
    zp = str(tmp_path / "u.zip")
    _fake_zip(zp, "0.2.0", comment=b"b" * 40)
    assert updater.apply_update({"commit": "d" * 40}, log=lambda m: None, zip_source=zp, root=str(root)) == "0.2.0"
    assert updater.installed_commit(str(root)) == "b" * 40, "記的要是 zip 本身那一份（不是下載後才去問的最新 commit）"
    assert not calls, "給了 zip 就不用再問 GitHub"


def test_update_without_known_commit_keeps_old_record(tmp_path, monkeypatch):
    from magic import updater
    monkeypatch.setattr(updater, "remote_commit", lambda *a, **k: ("c" * 40, ""))
    root = _installed(tmp_path)
    zp = str(tmp_path / "u.zip")
    _fake_zip(zp, "0.2.0")
    msgs = []
    updater.apply_update({}, log=msgs.append, zip_source=zp, root=str(root))
    assert updater.installed_commit(str(root)) == "a" * 40, "不知道裝的是哪一份：不要亂記（寧可之後多收一次）"
    assert any("再收一次" in m for m in msgs)


def test_pinned_zip_downloads_that_exact_commit(monkeypatch):
    from magic import updater
    monkeypatch.setattr(updater, "remote_commit", lambda *a, **k: ("E" * 40, ""))
    url, sha = updater.pinned_zip("Yeep112/MagicTool", "main")
    assert sha == "E" * 40 and url.endswith(f"/archive/{'E' * 40}.zip")
    monkeypatch.setattr(updater, "remote_commit", lambda *a, **k: (None, ""))      # 問不到（離線、API 次數用完）
    url, sha = updater.pinned_zip("Yeep112/MagicTool", "main", {"commit": "f" * 40})
    assert sha == "f" * 40 and url.endswith(f"{'f' * 40}.zip")
    url, sha = updater.pinned_zip("Yeep112/MagicTool", "main", {})
    assert sha is None and url.endswith("refs/heads/main.zip")
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.comment = b"0123456789abcdef0123456789abcdef01234567"
    assert updater.zip_commit(zipfile.ZipFile(io.BytesIO(b.getvalue()))) == "0123456789abcdef0123456789abcdef01234567"


def test_publish_gate_not_relaxed():
    """自動更新的修改不能碰「沒通過雲端測試不能發佈」：收更新的檢查程式還在、沒有新的略過選項。"""
    src = open(os.path.join(ROOT, "magic", "updater.py"), encoding="utf-8").read()
    assert "skip_ci" not in src and "force_publish" not in src


# ---------------------------------------------------------------------------------------------- 離線模式只存一個地方
def test_offline_mode_only_in_shared_network_json(tmp_path, monkeypatch):
    from magic.core import offline as OF
    from magic.yeep_core import netstate as NS
    p = tmp_path / "Yeep" / "network.json"
    monkeypatch.setenv("YEEP_NETWORK", str(p))
    st = {"offline_mode": True, "other": 1}
    assert OF.migrate_mode(st) and "offline_mode" not in st and st["other"] == 1
    assert NS.offline_mode() and OF.mode(fresh=True) and OF.forced(), "舊設定（開著）要搬到共用的開關"
    assert OF.set_mode(False) and not NS.offline_mode() and not OF.mode() and not OF.forced()
    st = {"offline_mode": True}                     # 共用的已經有設定（關）：以共用的為準
    OF.migrate_mode(st)
    assert not OF.mode(fresh=True) and st == {}
    NS.set_offline_mode(True)                        # LowTempAnalysis 打開：這邊讀得到
    assert OF.mode(fresh=True)
    OF.set_mode(False)
    OF.set_forced(False)


def test_online_uses_shared_probe_and_network_errors(monkeypatch):
    import urllib.error
    from magic.core import offline as OF
    from magic.yeep_core import netstate as NS
    OF.set_forced(False)
    seen = []
    monkeypatch.setattr(NS, "probe", lambda timeout=4, **k: seen.append(timeout) or True)
    assert OF.online(timeout=2) is True and seen == [2], "網路檢查要用共用的 netstate.probe"
    OF.set_forced(True)
    assert OF.online() is False and seen == [2], "離線模式：不連網"
    OF.set_forced(False)
    assert OF.is_network_error(urllib.error.URLError(OSError(101, "Network is unreachable")))
    assert OF.is_network_error(urllib.error.HTTPError("u", 503, "busy", {}, None))      # 伺服器忙：之後再試
    assert not OF.is_network_error(urllib.error.HTTPError("u", 404, "nope", {}, None))
    assert not OF.is_network_error(ValueError("Google Sheet 裡找不到對應的那一列"))
