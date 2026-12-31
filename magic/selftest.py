"""發佈前自我測試：python -m magic selftest（publish.bat 上傳前會自動執行）。

只用程式產生的合成資料（magic.testdata），不需要、也不會碰到真實資料；設定與紀錄寫在暫存資料夾。
  1. 所有程式檔沒有語法錯誤、每個分析功能都能載入
  2. 讀檔：QD .dat（文字欄位、檔頭、編碼）、Raman（標題列、逗號 / Tab、由大到小）
  3. 每個分析功能都能算、能畫，關鍵數值和合成資料的正確答案一致（Tc、峰位、FWHM、Hc…）
  4. 蝕刻速率：正負號、缺值、負值提醒、重複紀錄
  5. 設定檔讀寫、notebook 清除輸出、自動更新（用本機 zip 模擬）
  6. 軟體視窗：開啟、切換機台、每個功能實際畫一次；量測切換與畫面卡住的時間
任何一項失敗 → 回傳失敗，publish 不會上傳。
"""
from __future__ import annotations

import compileall
import os
import shutil
import sys
import tempfile
import time
import traceback
from .yeep_core import tmpfiles as TMP

TOL = {"Tc": 0.03, "peak": 1.0, "fwhm": 1.5, "Hc": 6.0}


def perf_factor():
    """流暢度門檻的倍數。只有 GitHub 的雲端測試機（共用的虛擬機，時間抖動大）會設 MAGIC_PERF_FACTOR；
    你電腦上的 publish / 收更新 一律用原本的門檻（1 倍）。"""
    try:
        return max(1.0, float(os.environ.get("MAGIC_PERF_FACTOR", "1")))
    except ValueError:
        return 1.0


_PERF_BASE = {"dir": None}      # 真正的設定資料夾（流暢度紀錄在那裡）；發佈前檢查開始時設定，其他時候 None = 門檻不換算


def _record_perf(values, base, log=print, why=None):
    """發佈前檢查（你電腦上）量到的流暢度存起來，並和這台電腦上一次比較（明顯變慢的項目附上當時在做什麼）。"""
    try:
        from . import __version__
        from .core import perfhist
        prev = perfhist.last(base)
        cur = perfhist.append(values, __version__, base)
        lines, slower = perfhist.compare(prev, cur, why)
        log("")
        for line in lines:
            log("  " + line)
        if slower:
            log(f"  ⚠ {'、'.join(slower)} 比上一版明顯變慢（有沒有超過門檻看上面的 ✓ / ✗；把這段貼給 Claude 可以查原因）")
        r = perfhist.busy(prev, cur)
        if r:                                # v0.80：電腦這次本身比較慢 → 先排除電腦在忙，再查程式（門檻不變）
            log(f"  ⚠ 這次電腦本身比上次慢 {(r - 1) * 100:.0f}%（同時在跑別的程式、省電模式、剛開機都會）："
                f"關掉其他程式、測試時先不要用電腦，再收一次；數字還是一樣再貼給 Claude")
    except Exception as e:
        log(f"  （流暢度紀錄沒有存成功：{e}）")


def _has_tk(python):
    import subprocess
    try:
        return subprocess.run([python, "-c", "import tkinter"], capture_output=True, timeout=60).returncode == 0
    except Exception:
        return False


# ---------------------------------------------------------------------------------------------- 花多久、還要多久（v0.62）
# 計時本身在 yeep_core/testtiming.py（和 LowTempAnalysis 共用）；這裡只是 Magic Tool 用的名字。
from .yeep_core import testtiming as TT                # noqa: E402

TIMES_FILE = "selftest_times.json"          # 上次通過的完整測試每一項花多久（在你電腦上：算「預計還要幾分鐘」）
ETA_EVERY_S = TT.ETA_EVERY_S                # 最多每 45 秒印一次「預計還要約 N 分鐘」
_ETA = TT.new_state()
eta_minutes = TT.eta_minutes
eta_text = TT.eta_text
slowest = TT.slowest


def eta_reset(log=None, hist=None):
    TT.reset(_ETA, log, hist, ETA_EVERY_S)


def _eta_begin():
    return TT.begin(_ETA)


def _eta_end(key, t0, label=None):
    """一項做完：記下花了多久（不含裡面其他測試的時間），需要時印「預計還要約 N 分鐘」。"""
    TT.end(_ETA, key, t0, label)


def _gui_label(fn):
    d = (fn.__doc__ or "").strip().splitlines()
    first = d[0].strip() if d else ""
    for cut in ("：", "。", "（"):
        if 6 < first.find(cut) < 40:
            first = first[:first.find(cut)]
            break
    return (first[:40] or fn.__name__) + f"（{fn.__name__}）"


def _timed_gui(fn):
    """GUI 測試函式包一層：記下每一段花多久（給「最花時間的 5 項」和「預計還要幾分鐘」）。"""
    return TT.timed(_ETA, fn, "gui:" + fn.__name__, _gui_label(fn))


def load_times(folder):
    return TT.load_times(os.path.join(folder, TIMES_FILE))


def save_times(folder, rec):
    from . import __version__
    TT.save_times(os.path.join(folder, TIMES_FILE), rec, __version__)


def why_failed(e):
    """v0.122：✗ 那一行要看得出是哪裡沒過。assert 沒寫原因（訊息是空的）→ 用出錯的那一行程式：
    v0.121.0 收更新只看到「AssertionError:」，要另外翻紀錄才知道是哪一條。"""
    msg = str(e).strip()
    if msg:
        return f"{type(e).__name__}: {e}"
    tb = traceback.extract_tb(e.__traceback__)
    if not tb:
        return type(e).__name__
    return f"{type(e).__name__}（{os.path.basename(tb[-1].filename)} 第 {tb[-1].lineno} 行：{(tb[-1].line or '').strip()[:160]}）"


class Report:
    def __init__(self, log):
        self.log = log
        self.failed = []
        self.fail_info = []          # [{"check": 名稱, "gui": [哪些 _gui_ 測試]}]：下次收更新先重跑這些
        self.n = 0
        self.on_fail = None          # 沒過時呼叫（開著視窗時：截一張當時的畫面）
        self.root_for_state = None   # 沒過時印出畫面狀態用的主視窗

    def check(self, name, fn):
        self.n += 1
        t0 = time.perf_counter()
        te = _eta_begin() if _ETA["on"] and getattr(self, "timed", False) else None
        _beat()
        try:
            extra = fn()
            self.log(f"  ✓ {name}" + (f"　{extra}" if extra else "") + f"（{time.perf_counter() - t0:.2f} 秒）")
            if te is not None:
                _eta_end("check:" + name, te, name)
            return True
        except Exception as e:
            if te is not None:
                _eta_end("check:" + name, te, name)
            self.failed.append(name)
            self.fail_info.append({"check": name, "gui": _gui_in_traceback(e.__traceback__)})
            self.log(f"  ✗ {name}：{why_failed(e)}")
            self.log("    " + traceback.format_exc().strip().replace("\n", "\n    "))
            if self.on_fail is not None:
                if not isinstance(e, TkStuck):          # 卡住的那種已經印過了
                    try:
                        self.log("    ⎚ 當時的畫面狀態：\n      " + "\n      ".join(_ui_state(self.root_for_state)))
                    except Exception:
                        pass
                try:
                    fp = self.on_fail(name, e)
                    if fp:
                        self.log(f"    ◙ 當時的畫面：{fp}")
                except Exception:
                    pass
            return False


# ---------------------------------------------------------------------------------------------- 沒過時的截圖、下次先重跑
_SHOT_DIR = None             # 沒過時的截圖存在哪（真正的 logs 資料夾，receive.log 旁邊）；None = 不截
_SHOTS = []                  # [(檔案, 說明)]
_SHOT_MAX = 6
_FAIL_SRC = set()            # 排版檢查找到問題的 _gui_ 測試（下次收更新先重跑）
LAST_FILE = "selftest_last.json"


def _rerunnable():
    """可以單獨重跑的 GUI 測試：參數剛好是 (app, root, pump) 的 _gui_ 函式。"""
    import inspect
    out = set()
    for n, f in globals().items():
        if n.startswith("_gui_") and callable(f):
            try:
                if list(inspect.signature(f).parameters) == ["app", "root", "pump"]:
                    out.add(n)
            except (TypeError, ValueError):
                pass
    return out


def _gui_in_traceback(tb):
    names = []
    ok = _rerunnable()
    for fr, _ in traceback.walk_tb(tb):
        n = fr.f_code.co_name
        if n in ok and n not in names:
            names.append(n)
    return names


def _caller_gui():
    import inspect
    ok = _rerunnable()
    for fr in inspect.stack()[1:]:
        if fr.function in ok:
            return fr.function
    return None


def _fail_shot(win, title, rects=()):
    """截一張沒過時的畫面（那個視窗），被切掉的地方畫紅框；存在 logs 資料夾。回傳檔案路徑或 None。"""
    if _SHOT_DIR is None or len(_SHOTS) >= _SHOT_MAX:
        return None
    try:
        from PIL import ImageDraw, ImageGrab
        top = win.winfo_toplevel()
        x, y, w, h = top.winfo_rootx(), top.winfo_rooty(), top.winfo_width(), top.winfo_height()
        if w < 20 or h < 20 or not top.winfo_ismapped():
            return None
        img = None
        if _bg() and sys.platform.startswith("win"):         # v0.53 背景模式：被蓋住也拍得到，不用放到最上面
            try:
                from .gui.ai_link import grab_windows
                img = grab_windows(top)
            except Exception:
                img = None
        if img is None:
            try:
                top.attributes("-topmost", True)             # 截圖時放在最上面（不然可能被你正在用的視窗擋住）
                top.lift()
                _upd(top)
                img = ImageGrab.grab(bbox=(x, y, x + w, y + h))
            finally:
                try:
                    top.attributes("-topmost", False)
                except Exception:
                    pass
        if rects:
            d = ImageDraw.Draw(img)
            for rx, ry, rw, rh in list(rects)[:12]:
                d.rectangle([rx - x - 3, ry - y - 3, rx - x + rw + 3, ry - y + rh + 3], outline=(239, 68, 68), width=3)
        os.makedirs(_SHOT_DIR, exist_ok=True)
        fp = os.path.join(_SHOT_DIR, f"selftest_fail_{len(_SHOTS) + 1}.png")
        img.save(fp)
        _SHOTS.append((fp, title))
        with open(os.path.join(_SHOT_DIR, "selftest_fail.txt"), "w", encoding="utf-8") as f:
            f.write("自我測試沒過時的畫面（紅框 = 被切掉的地方）：\n" +
                    "\n".join(f"{os.path.basename(a)}：{b}" for a, b in _SHOTS) + "\n")
        return fp
    except Exception:
        return None


def _clear_shots(folder):
    import glob
    for fp in glob.glob(os.path.join(folder, "selftest_fail_*.png")) + [os.path.join(folder, "selftest_fail.txt")]:
        try:
            os.remove(fp)
        except OSError:
            pass


def _shot_windows(root, title):
    """出錯時：截最上面那個小視窗（有的話）和主視窗。回傳第一張的路徑。"""
    import tkinter as tk
    wins = []
    try:
        for w in root.winfo_children():
            if isinstance(w, tk.Toplevel) and w.winfo_ismapped() and not w.overrideredirect():
                wins.append(w)
    except Exception:
        pass
    first = None
    for w in ([wins[-1]] if wins else []) + [root]:
        fp = _fail_shot(w, title)
        first = first or fp
    return first


def load_last(folder):
    """上次發佈前檢查沒過的項目（{"failed": [{"check", "gui"}], …}）；沒有 → None。"""
    import json
    try:
        with open(os.path.join(folder, LAST_FILE), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) and d.get("failed") else None
    except (OSError, ValueError):
        return None


def save_last(folder, rep):
    import json
    fp = os.path.join(folder, LAST_FILE)
    try:
        if rep.failed:
            from . import __version__
            with open(fp, "w", encoding="utf-8") as f:
                json.dump({"time": time.strftime("%Y-%m-%d %H:%M:%S"), "version": __version__,
                           "failed": rep.fail_info}, f, ensure_ascii=False, indent=1)
        elif os.path.exists(fp):
            os.remove(fp)
    except OSError:
        pass


def _near(v, target, tol, what):
    if not (abs(v - target) <= tol):
        raise AssertionError(f"{what} = {v:.4g}，預期 {target:.4g} ± {tol}")


def check_imports():
    from .core.settings import TOOL_ROOT
    ok = compileall.compile_dir(str(TOOL_ROOT / "magic"), quiet=1, force=False)
    if not ok:
        raise AssertionError("有程式檔語法錯誤")
    from .core.registry import LOAD_ERRORS, load_analyses
    a = load_analyses(reload=True)
    if LOAD_ERRORS:
        raise AssertionError("載入失敗：" + "；".join(LOAD_ERRORS))
    return "、".join(f"{k} {len(v)} 個" for k, v in a.items())


def check_readers(paths):
    from .readers import detect, load
    ds = load(paths["ppms"])
    assert ds.kind == "PPMS", ds.kind
    assert "Comment" in ds.df.columns and ds.df["Comment"].astype(str).str.contains("Start cooling").any(), \
        "Comment 欄的文字不見了"
    assert ds.header.get("BYAPP", "").startswith("Resistivity"), ds.header.get("BYAPP")
    assert detect(paths["squid_mt"]) == "SQUID"
    from .core.columns import find_col
    warns = []
    assert find_col(ds.df, "Resistance", warn=warns.append) == "Bridge 1 Resistance (Ohms)"
    assert warns, "好幾個欄位符合時應該要提醒"
    for k in ("raman_mono", "raman_multi", "raman_hybrid"):
        r = load(paths[k])
        assert r.kind == "Raman" and len(r.df) > 1000, (k, r.kind, len(r.df))
        x = r.df.iloc[:, 0].to_numpy()
        assert x[0] < x[-1], "Raman 應該自動排成由小到大"
    # 非 UTF-8 的 .dat
    tmp = os.path.join(os.path.dirname(paths["ppms"]), "_latin1.dat")
    with open(tmp, "wb") as f:
        f.write("[Header]\nTITLE,Probe \xb0C\n[Data]\nTemperature (K),Bridge 1 Resistance (Ohms)\n1,2\n3,4\n".encode("latin-1"))
    d2 = load(tmp, use_cache=False)
    assert any("編碼" in n for n in d2.notes), d2.notes
    os.remove(tmp)
    return "QD / Raman / 編碼"


V0170 = {"R–H：磁阻與 Hall", "Hc2(T) 相圖與 GL 擬合", "BKT 轉變（2D 超導）", "扣基板背景", "超導體積分率（ZFC / FC）",
         "Curie–Weiss 擬合", "應變 / 摻雜分解（ωG–ω2D）", "管制圖（製程穩定度）", "反推蝕刻時間"}


V0180 = {"材料峰分析（選材料）", "Raman mapping（分布圖）", "偏振（XX / XY、角度）", "線掃描 / 序列（色圖）"}


def _check_v0190(paths):
    """v0.19：mapping 只看某幾類、區域統計；厚度校正的偏離點；分布圖放到設計圖上的兩點對齊（合成資料）。"""
    import numpy as np
    from .layout import raman_overlay as RO
    from .raman import materials as M
    from .runner import run
    _, r = run("Raman", "Raman mapping（分布圖）", [paths["map_long"]], material="MoS₂", qty="峰位", peak="A1g",
                      only="1 層", roi="-0.5,-0.5; 3.5,-0.5; 3.5,3.5; -0.5,3.5")
    assert r.summary["n"] == 48 and r.summary["roi_n"] == 16, r.summary
    d = {"points": []}
    for t, q in ((5, 0.03), (12, 0.072), (25, 0.15), (18, 0.25)):
        M.add_cal(d, "hBN", "x", t, q)
    assert [c["flag"] for c in M.cal_check(d, "hBN", "x")] == [False, False, True, False]
    rec = {"grid": [0.0, 1.0, 12, 0.0, 1.0, 8], "place": {"cx": 0.0, "cy": 0.0, "rot": 0.0, "scale": 1.0, "flip": True}}
    truth = dict(rec, place=dict(rec["place"], rot=25.0, scale=0.98, cx=40.0, cy=-12.0))
    pairs = [(m, RO.to_design(truth, [m])[0]) for m in ((1.0, 2.0), (9.0, 6.0))]
    pl = RO.solve_two(rec, pairs)
    assert abs(pl["rot"] - 25) < 1e-6 and abs(pl["scale"] - 0.98) < 1e-6, pl
    return f"mapping 1 層 48 點、區域 16 點；校正偏離點 1 個；兩點對齊 {pl['rot']:.0f}°"


def _check_v0180(paths):
    """v0.18：Raman 材料資料庫（層數規則）、強度比 → 厚度、mapping（應變 / 摻雜、層數）、偏振；
    OM 拼接、框選找 flake（合成資料，正確答案在 TRUTH）。"""
    import tempfile
    import numpy as np
    from .raman import materials as M
    from .runner import run
    from .testdata import TRUTH, map_truth
    out = []
    # ---- 材料峰分析：MoS₂ 1 層 / 塊材（A1g − E2g）、MoSe₂ 看 B2g
    for key, mat, want, diff in (("tmd_MoS2_1L", "MoS₂", "1 層", TRUTH["tmd_mos2_1l_diff"]),
                                 ("tmd_MoS2_bulk", "MoS₂", "5 層以上", TRUTH["tmd_mos2_bulk_diff"]),
                                 ("tmd_MoSe2_1L", "MoSe₂", "可能是 1 層", None), ("tmd_MoSe2_2L", "MoSe₂", "2 層以上", None)):
        _, res = run("Raman", "材料峰分析（選材料）", [paths[key]], material=mat)
        row = res.summary["rows"][0]
        assert row["層數"].startswith(want), f"{key}：層數判斷 {row['層數']}（應該是 {want}）"
        if diff is not None:
            d = row["A1g_pos"] - row["E2g_pos"]
            assert abs(d - diff) < 0.3, f"{key}：A1g − E2g = {d:.2f}（應該是 {diff}）"
    out.append("MoS₂ 1L / 塊材、MoSe₂ 1L / 2L 判斷正確")
    _, res = run("Raman", "材料峰分析（選材料）", [paths["tmd_NbSe2"]], material="NbSe₂（2H）")
    r0 = res.summary["rows"][0]
    assert abs(r0["A1g_pos"] - 229.0) < 0.5 and abs(r0["E2g_pos"] - 240.0) < 1.0, r0
    # ---- 強度比 → 厚度（校正檔用暫存的，不碰使用者的）
    tmp = TMP.mkdtemp(prefix="magic_cal_")
    old = M.cal_path
    M.cal_path = lambda: os.path.join(tmp, M.CAL_FILE)
    try:
        _, res = run("Raman", "材料峰分析（選材料）", paths["bn"], material="hBN")
        ratios = [r["ratio"] for r in res.summary["rows"]]
        for t, r in zip((5, 12, 25), ratios):
            assert abs(r / (TRUTH["bn_k"] * t) - 1) < 0.05, f"hBN {t} nm 的 E2g / Si = {r:.4g}（應該是 {TRUTH['bn_k'] * t:.4g}）"
        d = M.load_cal()
        M.add_cal(d, "hBN", "預設", 5, ratios[0])
        M.add_cal(d, "hBN", "預設", 25, ratios[2])
        M.save_cal(d)
        _, res = run("Raman", "材料峰分析（選材料）", [paths["bn"][1]], material="hBN")
        t12 = res.summary["rows"][0]["t_nm"]
        assert t12 is not None and abs(t12 - 12) < 1.0, f"hBN 12 nm 換算成 {t12}"
        assert any("厚度" in c[0] for c in res.card), res.card
        _, res = run("Raman", "材料峰分析（選材料）", [paths["bn"][1]], material="hBN", setup="別台")
        assert res.summary["rows"][0]["t_nm"] is None, "別的量測設定不能用這個校正"
        out.append(f"hBN 強度比換算 12 nm → {t12:.1f}")
    finally:
        M.cal_path = old
    # ---- mapping：石墨烯應變 / 摻雜（寬格式）、MoS₂ 層數（長格式）
    xs, ys, eps, n, on = map_truth()
    _, res = run("Raman", "Raman mapping（分布圖）", [paths["map_wide"]], material="石墨烯 / 石墨", qty="應變 ε（石墨烯）")
    t = res.tables["map"]
    v = t["應變 ε（石墨烯）"].to_numpy().reshape(eps.shape)
    err = np.nanmax(np.abs(v[on] - eps[on]))
    assert err < 0.03 and np.isfinite(v[on]).mean() > 0.97, f"mapping 應變誤差 {err:.3f}"
    _, res = run("Raman", "Raman mapping（分布圖）", [paths["map_wide"]], material="石墨烯 / 石墨", qty="摻雜 n（石墨烯）")
    v = res.tables["map"]["摻雜 n（石墨烯）"].to_numpy().reshape(n.shape)
    assert np.nanmean(np.abs(v[on] - n[on])) < 0.4, f"mapping 摻雜平均誤差 {np.nanmean(np.abs(v[on] - n[on])):.2f}"
    _, res = run("Raman", "Raman mapping（分布圖）", [paths["map_long"]], material="MoS₂", qty="層數（依材料規則）")
    c = res.summary["counts"]
    assert c["1 層"] == 48 and c["2 層"] == 48, c
    _, res = run("Raman", "Raman mapping（分布圖）", [paths["map_long"]], material="MoS₂", qty="兩峰間距",
                 method="Lorentz 擬合（慢）")
    assert abs(res.summary["median"] - 20.3) < 1.5, res.summary
    out.append(f"mapping 應變誤差 {err:.3f}%、MoS₂ 1L / 2L 各 48 點")
    # ---- 偏振：黑磷主軸、MoS₂ XX / XY
    _, res = run("Raman", "偏振（XX / XY、角度）", paths["pol"])
    by = {r["峰"]: r for r in res.summary["rows"]}
    axis = by["A2g"]["θ2 (°)"]
    assert abs(axis - TRUTH["pol_theta"]) < 3, by["A2g"]
    assert abs(by["A1g"]["θ2 (°)"] - (TRUTH["pol_theta"] + 90)) < 3, by["A1g"]
    _, res = run("Raman", "偏振（XX / XY、角度）", [paths["pol_xx"], paths["pol_xy"]], material="MoS₂")
    by = {r["峰"]: r for r in res.summary["rows"]}
    assert by["A1g"]["XY/XX"] < 0.25 and by["E2g"]["XY/XX"] > 0.6, by
    out.append(f"黑磷偏振主軸 {axis:.1f}°（正確 {TRUTH['pol_theta']:g}°）")
    # ---- v0.102 線掃描：2D 峰從一頭移到另一頭
    fig, res = run("Raman", "線掃描 / 序列（色圖）", [paths["line"]])
    t = res.tables["series"].dropna(subset=["峰位 (cm⁻¹)"])
    ends = np.polyval(np.polyfit(t.iloc[1:, 0].astype(float), t["峰位 (cm⁻¹)"].iloc[1:].astype(float), 1), [0.0, 30.0])
    assert fig.axes and abs(ends[0] - TRUTH["line_2D"][0]) < 1 and abs(ends[1] - TRUTH["line_2D"][1]) < 1, ends
    out.append(f"線掃描 2D {ends[0]:.1f} → {ends[1]:.1f}")
    return "；".join(out)


def _check_v0170(paths):
    """v0.17 新分析：用合成資料（正確答案在 TRUTH）比對數值。"""
    import numpy as np
    from .core.magnet import demag_prism
    from .runner import run
    from .testdata import TRUTH
    # R–H：對稱化後 n、μ（混進來的 Rxx / Rxy 要被去掉）；有磁滯的分開處理也要一樣
    for br in ("全部一起（沒有磁滯）", "上升 / 下降支分開"):
        _, res = run("PPMS", "R–H：磁阻與 Hall", [paths["ppms_hall"]], w_um=TRUTH["hall_W"], l_um=TRUTH["hall_L"],
                     branch=br)
        row = res.tables["RH"].iloc[0]
        assert abs(row["n (cm⁻²)"] / TRUTH["hall_n"] - 1) < 0.02, f"Hall n = {row['n (cm⁻²)']:.3g}（{br}）"
        assert abs(row["μ (cm²/Vs)"] / TRUTH["hall_mu"] - 1) < 0.03, f"μ = {row['μ (cm²/Vs)']:.4g}（{br}）"
        assert row["類型"] == "電洞", row["類型"]
    _, res = run("PPMS", "R–H：磁阻與 Hall", [paths["ppms_hall"]], geom="片電阻 R□（填寬、長）")
    assert any("寬" in w for w in res.warnings), "片電阻沒有填寬、長要提醒"
    # Hc2：ξ(0)、Tc
    _, res = run("PPMS", "Hc2(T) 相圖與 GL 擬合", [paths["ppms_hc2"]])
    _near(res.summary["xi_nm"], TRUTH["hc2_xi"], 0.3, "GL ξ(0)")
    _near(res.summary["Tc"], TRUTH["hc2_Tc"], 0.05, "Hc2 外插 Tc")
    assert len(res.summary["points"]) >= 4
    # BKT：R–T（Halperin–Nelson 直線法）、I–V（α = 3）
    _, res = run("PPMS", "BKT 轉變（2D 超導）", [paths["ppms_bkt_rt"]])
    _near(res.summary["rows"][0]["T_BKT 直線法 (K)"], TRUTH["bkt_T"], 0.05, "BKT（R–T 直線法）")
    _, res = run("PPMS", "BKT 轉變（2D 超導）", [paths["ppms_bkt_iv"]], source="I–V（V ∝ I^α）")
    ts = [r for r in res.card if r[0] == "T_BKT"]
    assert ts, res.text
    _near(float(ts[0][1].split()[0]), TRUTH["bkt_T"], 0.03, "BKT（I–V α = 3）")
    # R–T 換算片電阻：Tc 不變、數值乘上 W/L
    _, res = run("PPMS", "R–T 與 Tc", [paths["ppms"]], T_range="2, 12", geom="片電阻 R□（填寬、長）", w_um=2.0, l_um=6.0)
    _near(res.tables["Tc"].iloc[0, 2], TRUTH["ppms_Tc_cool"], TOL["Tc"], "片電阻的 Tc")
    assert res.card, "R–T 要有結果卡片"
    # SQUID：檔頭質量換算（emu/g）
    _, res = run("SQUID", "M–T 與 Tc", [paths["squid_mt"]], norm="emu/g（除以質量）")
    assert any("12.3 mg" in w for w in res.warnings), res.warnings
    # 扣基板背景 → Tc 回來
    _, res0 = run("SQUID", "扣基板背景", [paths["squid_flake"], paths["squid_bg"]])
    assert not [v for v in res0.summary["Tc"].values() if np.isfinite(v)], "找 Tc 是輔助（v0.67.0 預設關）"
    _, res = run("SQUID", "扣基板背景", [paths["squid_flake"], paths["squid_bg"]], aux_tc=True)
    tcs = [v for v in res.summary["Tc"].values() if np.isfinite(v)]
    assert tcs, res.text
    _near(tcs[0], TRUTH["squid_Tc"], 0.05, "扣背景後的 Tc")
    # 退磁因子：立方體 = 1/3、三軸加總 = 1；分率公式
    _near(demag_prism(1, 1, 1), 1 / 3, 1e-9, "立方體退磁因子")
    _near(demag_prism(2, 1, 0.5) + demag_prism(1, 0.5, 2) + demag_prism(0.5, 2, 1), 1.0, 1e-9, "退磁因子加總")
    _, res = run("SQUID", "超導體積分率（ZFC / FC）", [paths["squid_mt"]], a_mm=1.0, b_mm=1.0, c_mm=1.0)
    zfc = [r for r in res.summary["rows"] if "ZFC" in r["段落"]][0]
    expect = -4 * np.pi * zfc["M (emu)"] / (1e-3 * zfc["H (Oe)"]) * (2 / 3) * 100
    _near(zfc["分率 (%)"], expect, 1e-6, "超導體積分率")
    # Curie–Weiss：基板的 Curie 尾巴 C、χ0
    _, res = run("SQUID", "Curie–Weiss 擬合", [paths["squid_bg"]])
    row = res.summary["rows"][0]
    assert abs(row["C (emu·K/Oe)"] / TRUTH["si_curie"] - 1) < 0.15, row
    assert abs(row["χ0 (emu/Oe)"] / TRUTH["si_chi"] - 1) < 0.05, row
    # Raman：應變 / 摻雜分解（構造一個已知的點）、Voigt、Si 校正
    from .raman.strain_doping import decompose
    eps, n = decompose(1581.6 - 69.1 * 0.2 + 1.04 * 3, 2676.9 - 69.1 * 2.2 * 0.2 + 1.04 * 0.7 * 3, (1581.6, 2676.9))
    _near(float(eps), 0.2, 1e-9, "應變分解")
    _near(float(n), 3.0, 1e-9, "摻雜分解")
    _, res = run("Raman", "應變 / 摻雜分解（ωG–ω2D）", [paths["raman_mono"], paths["raman_hybrid"]])
    assert len(res.summary["rows"]) == 2
    _, res = run("Raman", "石墨烯 G / 2D 峰", [paths["raman_mono"]], profile="Voigt（pseudo-Voigt）")
    _near(list(res.summary.values())[0]["2D_pos"], TRUTH["raman_2D"], TOL["peak"], "Voigt 2D 位置")
    assert any(c[0].endswith("層數參考") for c in res.card), res.card
    # 蝕刻：反推時間（2 µm 線寬：蝕刻率、延遲）、管制圖
    _, res = run("Etching", "反推蝕刻時間", [paths["etching"]], depth=20.0)
    wide = [r for r in res.summary["rows"] if r["配方"].endswith("2000 nm") and "ICP" in r["配方"]][0]
    _near(wide["r (nm/s)"], TRUTH["etch_r_inf"], 0.03, "反推：蝕刻率")
    _near(wide["t0 (s)"], TRUTH["etch_delay"], 0.5, "反推：延遲")
    _near(wide["建議時間 (s)"], 20 / wide["r (nm/s)"] + wide["t0 (s)"], 1e-9, "反推：時間")
    _, res = run("Etching", "管制圖（製程穩定度）", [paths["etching"]], min_n=3)
    assert "flagged" in res.summary
    return f"Hall n {TRUTH['hall_n']:.0e}、ξ {TRUTH['hc2_xi']:g} nm、T_BKT {TRUTH['bkt_T']:g} K"


def check_analyses(paths):
    from .runner import run
    from .testdata import TRUTH
    out = []
    _, res = run("PPMS", "R–T 與 Tc", [paths["ppms"]])                    # 溫度範圍空白 = 自動
    t = res.tables["Tc"]
    _near(t.iloc[0, 2], TRUTH["ppms_Tc_cool"], TOL["Tc"], "PPMS 降溫 Tc（自動範圍）")
    _, res = run("PPMS", "R–T 與 Tc", [paths["ppms"]], T_range="2, 12")
    t = res.tables["Tc"]
    _near(t.iloc[0, 2], TRUTH["ppms_Tc_cool"], TOL["Tc"], "PPMS 降溫 Tc")
    _near(t.iloc[1, 2], TRUTH["ppms_Tc_warm"], TOL["Tc"], "PPMS 升溫 Tc")
    out.append(f"PPMS Tc {t.iloc[0, 2]:.3f}/{t.iloc[1, 2]:.3f} K")
    _, res = run("SQUID", "M–T 與 Tc", [paths["squid_mt"]])
    t = res.tables["Tc"]
    assert len(t) == 2, f"應該分成 ZFC / FC 兩段，得到 {len(t)} 段"
    for i in range(2):
        _near(t.iloc[i, 2], TRUTH["squid_Tc"], TOL["Tc"], f"SQUID 第 {i + 1} 段 Tc")
        _near(t.iloc[i, 7], TRUTH["squid_Tc"], 0.05, f"SQUID 第 {i + 1} 段最大斜率處")
    assert "ZFC" in t.iloc[0, 1] and "FC" in t.iloc[1, 1], list(t.iloc[:, 1])
    out.append(f"SQUID Tc {t.iloc[0, 2]:.3f} K")
    _, res = run("SQUID", "M–H 迴線", [paths["squid_mh"]])
    t = res.tables["MH_fields"]
    hc = t["H_c,10% (Oe)"].dropna().abs()
    for v in hc:
        _near(v, TRUTH["squid_Hc"], TOL["Hc"], "M–H Hc")
    out.append(f"Hc {hc.mean():.0f} Oe")
    _, res = run("Raman", "石墨烯 G / 2D 峰", [paths["raman_mono"], paths["raman_hybrid"]], hbn=True)
    t = res.tables["peaks"]
    _near(t["G 位置 (cm⁻¹)"].iloc[0], TRUTH["raman_G"], TOL["peak"], "G 位置")
    _near(t["2D 位置 (cm⁻¹)"].iloc[0], TRUTH["raman_2D"], TOL["peak"], "2D 位置")
    _near(t["2D FWHM (cm⁻¹)"].iloc[0], TRUTH["raman_2D_fwhm"], TOL["fwhm"], "2D FWHM")
    _near(t["G FWHM (cm⁻¹)"].iloc[0], TRUTH["raman_G_fwhm"], TOL["fwhm"], "G FWHM")
    _near(t["I(2D)/I(G) 高度比"].iloc[0], TRUTH["raman_ratio"], 0.15, "I(2D)/I(G)")
    _near(t["hBN 位置 (cm⁻¹)"].iloc[1], TRUTH["raman_hBN"], TOL["peak"], "hBN 位置")
    import numpy as np
    assert not np.isfinite(t["hBN 位置 (cm⁻¹)"].iloc[0]) or "最大值" not in str(t["hBN 方法"].iloc[0]), \
        "沒有 hBN 的光譜不應該找到 hBN"
    out.append(f"2D/G {t['I(2D)/I(G) 高度比'].iloc[0]:.2f}")
    # 蝕刻：多個時間線性擬合 → 斜率 = 蝕刻率、截距 → 起始延遲；蝕穿的那筆要排除
    from .testdata import etch_rate_A
    _, res = run("Etching", "多時間線性擬合", [paths["etching"]])
    t = res.tables["time_fit"]
    assert len(t) == 4, f"應該有 4 個線寬各一條擬合，得到 {len(t)}"
    for _, row in t.iterrows():
        truth = etch_rate_A(row["線寬 (nm)"])
        assert abs(row["蝕刻率 (nm/s)"] - truth) < max(0.03, 3 * row["σ 蝕刻率"]), \
            f"線寬 {row['線寬 (nm)']:g} nm：擬合 {row['蝕刻率 (nm/s)']:.3f}，正確 {truth:.3f}"
        _near(row["起始延遲 (s)"], TRUTH["etch_delay"], 1.0, "起始延遲")
    assert t["排除（蝕穿）"].sum() == 1, "蝕穿的紀錄要被排除"
    rates = list(t.sort_values("線寬 (nm)")["蝕刻率 (nm/s)"])
    assert rates == sorted(rates), "線寬越小蝕刻率應該越低"
    out.append(f"蝕刻率 {rates[-1]:.3f} nm/s（2 µm）")
    _, res = run("Etching", "線寬比較", [paths["etching"]])
    t = res.tables["linewidth"]
    assert t["配方"].nunique() == 2 and not t["含蝕穿（下限）"].any(), t
    # v0.17：R–H（Hall、MR、遷移率）、Hc2(T) + GL、BKT、SQUID 換算 / 背景 / 分率 / Curie–Weiss、Raman 應變 / 摻雜、蝕刻
    if "ppms_hall" in paths:
        out.append(_check_v0170(paths))
    if "tmd_MoS2_1L" in paths:
        out.append(_check_v0180(paths))
    if "map_long" in paths:
        out.append(_check_v0190(paths))
    out.append(_check_v0200())
    out.append(_check_v0730())
    # 其他功能：能算、能畫
    others = [("PPMS", "曲線檢視", [paths["ppms"], paths["ppms2"]], {}),
              ("PPMS", "多樣品 R–T 比較", [paths["ppms"], paths["ppms2"]], {}),
              ("SQUID", "曲線檢視", [paths["squid_mt"], paths["squid_mh"]], {}),
              ("SQUID", "多樣品 M–T 比較", [paths["squid_mt"]], {}),
              ("Raman", "光譜檢視", [paths["raman_mono"], paths["raman_multi"]], {"baseline": "ALS（自動）"}),
              ("Raman", "背景扣除", [paths["raman_multi"]], {}),
              ("Raman", "多檔峰值總表", [paths["raman_mono"], paths["raman_multi"], paths["raman_hybrid"]], {}),
              ("Etching", "蝕刻速率趨勢", [paths["etching"]], {"x": "日期", "y": "兩個都畫"}),
              ("Etching", "條件比較（平均 ± 標準差）", [paths["etching"]], {}),
              ("Etching", "蝕刻速率趨勢", [paths["etching_v1"]], {"x": "日期", "y": "材料蝕刻率"}),
              ("Etching", "線寬比較", [paths["etching"]], {"log_x": True, "normalize": True}),
              ("PPMS", "自訂公式擬合", [paths["ppms"]], {"fit_range": (150.0, 300.0)}),
              ("SQUID", "自訂公式擬合", [paths["squid_mt"]], {"preset": "直線：a + b·x"})]
    for inst, name, src, kw in others:
        fig, res = run(inst, name, src, **kw)
        assert fig.axes, f"{inst}「{name}」沒有畫出任何圖"
        if name == "自訂公式擬合":                       # v0.25：公式、參數、誤差都要進 result.json
            row = res.summary["rows"][0]
            assert res.summary["公式"] and "R²" in row and any(k.startswith("σ ") for k in row), res.summary
    from .core.registry import load_analyses
    n_all = sum(len(v) for v in load_analyses().values())
    tested = ({"R–T 與 Tc", "M–T 與 Tc", "M–H 迴線", "石墨烯 G / 2D 峰", "多時間線性擬合"} | {o[1] for o in others} | V0170
              | V0180 | V0730)
    missing = [f"{k}:{a.name}" for k, v in load_analyses().items() for a in v if a.name not in tested]
    if missing:
        raise AssertionError(f"這些功能還沒有測試：{missing}")
    return "；".join(out) + f"；共 {n_all} 個功能"


def check_etching(paths):
    import math
    import pandas as pd
    from .etching import store
    from .etching.model import (EtchInput, EtchInputError, compute, parse_length_nm, parse_pressure_pa,
                                parse_steps, parse_values)
    out = []
    # --- 讀輸入的小工具 ---
    assert parse_steps("20+20+20") == [20, 20, 20] and parse_steps("3x20") == [20, 20, 20]
    assert parse_steps("1.5min") == [90] and parse_steps("10, 20") == [10, 20], parse_steps("10, 20")
    _near(parse_pressure_pa("10", "mTorr"), 1.3332, 1e-3, "10 mTorr → Pa")
    _near(parse_length_nm("0.5um"), 500, 1e-9, "0.5 um → nm")
    m = parse_values("100, 101, 99")
    assert m.n == 3 and abs(m.mean - 100) < 1e-12 and abs(m.std - 1) < 1e-12, (m.mean, m.std)
    for bad in ("abc", "1, x"):
        try:
            parse_values(bad, "測試")
            raise AssertionError(f"「{bad}」應該要看不懂")
        except EtchInputError:
            pass
    # --- marker 量 SiO2 + 從基板量材料：d_SiO2 = H_m,out − T'_m，d = T + d_SiO2 − H_out ---
    base = dict(material="hBN", steps="20+20", sio2_method="marker", marker_before="50",
                marker_out="55", mat_method="outside", mat_before="100", mat_out="40")
    r = compute(EtchInput(**base))
    _near(r.d_sio2, 5, 1e-9, "d_SiO2（marker）")
    _near(r.d_mat, 65, 1e-9, "d_材料（從基板量）")
    _near(r.r_mat, 65 / 40, 1e-9, "r_材料（分段時間加總）")
    _near(r.r_sio2, 5 / 40, 1e-9, "r_SiO2")
    _near(r.selectivity, 13, 1e-9, "選擇比")
    assert not r.through and r.t_steps == [20, 20]
    # 有量 T'_m：用量到的值
    r = compute(EtchInput(**{**base, "marker_after_own": "49"}))
    _near(r.d_sio2, 6, 1e-9, "d_SiO2（有 T'_m）")
    _near(r.marker_etched, 1, 1e-9, "marker 被蝕刻量")
    # --- 多點平均與誤差傳遞 σ_d = √(Σσ²)、σ_r = σ_d / t ---
    r = compute(EtchInput(**{**base, "mat_before": "99, 100, 101", "mat_out": "39, 40, 41", "marker_out": "54, 55, 56"}))
    _near(r.d_mat, 65, 1e-9, "多點平均 d")
    _near(r.s_mat, math.sqrt(3), 1e-9, "σ_d 誤差傳遞")
    _near(r.sr_mat, math.sqrt(3) / 40, 1e-9, "σ_r")
    # --- AFM 台階 / 橢偏儀 + 圖案內台階 ---
    r = compute(EtchInput(material="WSe2", steps="30", sio2_method="afm_step", sio2_step="3",
                          mat_method="inside", mat_before="50", mat_step="30"))
    _near(r.r_mat, 1.0, 1e-9, "r（圖案內台階）")
    _near(r.remaining, 20, 1e-9, "剩下厚度")
    r = compute(EtchInput(steps="30", sio2_method="ellipsometer", sio2_before="300", sio2_after="297",
                          mat_method="inside", mat_step="30"))
    _near(r.r_sio2, 0.1, 1e-9, "r_SiO2（橢偏儀）")
    assert any("無法判斷" in w for w in r.warnings), "沒有 T 時要提醒無法判斷蝕穿"
    # --- 從基板量但沒有量 SiO2 → 要說明 ---
    try:
        compute(EtchInput(**{**base, "sio2_method": "none"}))
        raise AssertionError("從基板量卻沒有 SiO2 深度，應該要說明")
    except EtchInputError as e:
        assert "SiO2" in str(e)
    # --- 蝕穿：剩下 ≤ 0.5 nm → 下限 r ≥ T / t ---
    r = compute(EtchInput(**{**base, "mat_out": "5.2"}))
    assert r.through and r.lower_bound, "應該判斷為蝕穿"
    _near(r.r_mat, 100 / 40, 1e-9, "蝕穿時的下限 T / t")
    out.append("算式、分段時間、誤差傳遞、蝕穿")
    # --- 新格式 CSV：寫入、讀回、重複 ---
    folder = os.path.dirname(paths["etching"])
    inp = EtchInput(**{**base, "icp_power": "100", "rf_power": "30",
                       "gases": [("SF6", "40"), ("O2", "5")], "line_width": "0.5um"})
    rec = store.make_record(inp, compute(inp), version="selftest")
    assert set(rec) <= set(store.HEADERS), f"紀錄有表頭沒有的欄位：{set(rec) - set(store.HEADERS)}"
    _near(float(rec["R_hBN(nm/sec)"]), 65 / 40, 1e-9, "舊欄位 R_hBN")
    _near(float(rec["Δ_hBN (nm)"]) + float(rec["Δ_marker (nm)"]), 65, 1e-9, "舊公式 R = (Δ_hBN + Δ_marker)/t 仍成立")
    assert rec["Gas"] == "SF6+O2" and rec["Power"].startswith("ICP 100"), (rec["Gas"], rec["Power"])
    tmp = os.path.join(folder, "_new.csv")
    store.append_record(rec, tmp)
    df = store.read_log(tmp)
    assert store.file_schema(tmp) == "v2" and len(df) == 1
    _near(df["Line width (nm)"].iloc[0], 500, 1e-9, "線寬存檔")
    assert store.find_duplicates(df, rec) == [1], store.find_duplicates(df, rec)
    inp2 = EtchInput(**{**inp.__dict__, "notes": "另一個備註", "name": "別人"})
    assert store.find_duplicates(df, store.make_record(inp2, compute(inp2))) == [1], "只改備註、名字仍算重複"
    inp3 = EtchInput(**{**inp.__dict__, "mat_out": "41"})
    assert store.find_duplicates(df, store.make_record(inp3, compute(inp3))) == [], "量測值不同不算重複"
    os.remove(tmp)
    # --- 舊格式（v1）：不能直接寫，要先備份再升級；舊值不變 ---
    v1 = paths["etching_v1"]
    old = pd.read_csv(v1, dtype=str, keep_default_na=False)
    assert store.file_schema(v1) == "v1"
    try:
        store.append_record(rec, v1)
        raise AssertionError("舊格式不應該直接寫入")
    except store.NeedsUpgrade:
        pass
    legacy = store.read_log(v1)
    assert len(legacy) == len(old) and (legacy["Schema"].astype(str) == "1").all()
    i = 0
    d_old = float(old["Δ_hBN (nm)"].iloc[i]) + float(old["Δ_marker (nm)"].iloc[i])
    _near(legacy["d_material (nm)"].iloc[i], d_old, 1e-9, "舊紀錄換算的 d_材料")
    backup = store.upgrade_file(v1)
    assert os.path.exists(backup) and store.file_schema(v1) == "v2"
    new = pd.read_csv(v1, dtype=str, keep_default_na=False)
    for c in old.columns:
        assert (new[c] == old[c]).all(), f"升級後舊欄位「{c}」被改到"
    store.append_record(rec, v1)
    assert len(store.read_log(v1)) == len(old) + 1
    out.append(f"舊格式備份並升級（{len(old)} 筆不變）")
    # --- Google Sheet 表頭（用假的工作表測，不連網路） ---

    from .testdata import FakeWorksheet

    class FakeWS(FakeWorksheet):
        @property
        def rows(self):
            return self.grid

    ws = FakeWS([])
    assert store.ensure_sheet_header(ws) == "new" and ws.rows[0] == store.HEADERS
    ws = FakeWS([store.V1, ["x"] * len(store.V1)])
    assert store.ensure_sheet_header(ws) == "upgraded" and ws.rows[0] == store.HEADERS
    assert store.ensure_sheet_header(ws) == "ok"
    store.gsheet_append(rec, "k", "sa.json", ws=ws)
    assert len(ws.rows) == 3 and ws.rows[2][store.HEADERS.index("Material")] == "hBN"
    back = store.gsheet_read("k", "sa.json", ws=ws)
    assert len(back) == 2 and back["Material"].iloc[1] == "hBN" and back["Schema"].iloc[0] == "1", back
    _near(back["R_hBN(nm/sec)"].iloc[1], 65 / 40, 1e-9, "從 Google Sheet 讀回的 R")
    try:
        store.ensure_sheet_header(FakeWS([["A", "B"]]))
        raise AssertionError("看不懂的表頭應該要停下來")
    except store.SheetError:
        pass
    out.append("Google Sheet 表頭（模擬）")
    out.append(_check_etching_03(paths, FakeWS))
    out.append(_check_gsync(paths))
    return "；".join(out)


def _check_gsync(paths):
    """v0.7：團隊共用的 Google Sheet（合成的舊試算表：20 欄 + 自己加的 note）。"""
    import math
    from .etching import gsync, store
    from .etching.model import EtchInput, compute
    from .testdata import FakeWorksheet, team_sheet_values
    vals = team_sheet_values()
    df = gsync.rows_to_df(vals)
    assert len(df) == 5 and df["Notes"].iloc[2] == "baked 60 min", "讀舊試算表：空白列略過、note → Notes"
    assert df["RF power (W)"].iloc[2] == 8 and df["DC bias (V)"].iloc[0] == 10, "Bias 的 8W / 10V 要分開"
    inp = EtchInput(material="hBN", steps="20+20", sio2_method="marker", marker_before="50", marker_out="55",
                    mat_method="outside", mat_before="100", mat_out="40", name="Cat")
    rec = store.make_record(inp, compute(inp))
    rec.update({"Record ID": "12e45", "Revision": 1})
    ws = FakeWorksheet(vals)
    assert gsync.append_records(gsync.GspreadSheet(ws), [rec]) == [7], "新紀錄寫在最後一筆資料下面"
    v = ws.get_all_values()
    assert v[0][:21] == vals[0] and [r[20] for r in v[1:6]] == [r[20] for r in vals[1:6]], "原本的欄位（含 note）不能動"
    assert v[6][v[0].index("Record ID")] == "12e45", "Record ID 要保持文字"
    gsync.update_record(gsync.GspreadSheet(ws), "12e45", dict(rec, Notes="改過"), rec)
    assert gsync.rows_to_df(ws.get_all_values())["Notes"].iloc[-1] == "改過"
    folder = os.path.join(os.path.dirname(paths["etching"]), "gsync_test")
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, "log.csv")
    if os.path.exists(path):
        os.remove(path)
    store.append_record(rec, path)
    only_sheet, only_local = gsync.diff(store.read_log(path), df)
    assert (len(only_sheet), len(only_local)) == (5, 1), (len(only_sheet), len(only_local))
    gsync.import_to_local(only_sheet, path)
    loc = store.read_log(path)
    assert len(loc) == 6 and loc["Name"].iloc[0] == "Ann" and gsync.diff(loc, df)[0] == [], "匯入後不能重複"
    assert math.isclose(loc["R_hBN(nm/sec)"].iloc[0], 14.8 / 45, rel_tol=1e-9)
    assert gsync.parse_code(gsync.make_code({"etching": {"gsheet_key": "k", "gsheet_token": "t"}}))["gsheet_token"] == "t"
    assert "function doPost" in gsync.script_code(), "Apps Script 程式碼要跟著軟體"
    return "團隊 Google Sheet（名稱對應、保留 note、匯入 / 上傳比對）"


def _check_etching_03(paths, FakeWS):
    """v0.3：交叉檢查、光阻蝕刻率、修改 / 刪除 / 歷史、0.2 格式自動升級、Google Sheet 同步、AFM profile、
    每段延遲模型、線寬模型擬合。"""
    import csv as _csv
    import numpy as np
    import pandas as pd
    from .etching import store
    from .etching.afm import read_profiles, step_height
    from .etching.model import EtchInput, compute
    from .testdata import TRUTH, afm_profile
    from .runner import run
    out = []
    base = dict(material="hBN", steps="20+20", sio2_method="marker", marker_before="50", marker_out="55",
                mat_method="outside", mat_before="100", mat_out="40")
    # --- 交叉檢查 ---
    r = compute(EtchInput(**base, cross_check=True, sio2_step="5.3, 5.1", mat_step="64.5, 65.5"))
    assert len(r.sio2_cross) == 1 and r.sio2_cross[0][5] and len(r.mat_cross) == 1 and r.mat_cross[0][5], \
        (r.sio2_cross, r.mat_cross)
    _near(r.sio2_cross[0][1], 5.2, 1e-9, "交叉檢查 d_SiO2（AFM）")
    assert not r.warnings, r.warnings
    r = compute(EtchInput(**base, cross_check=True, sio2_step="8"))
    assert r.sio2_cross and not r.sio2_cross[0][5] and any("兩種量法" in w for w in r.warnings), "差太多要提醒"
    r = compute(EtchInput(**base, sio2_step="8"))
    assert not r.sio2_cross, "沒勾交叉檢查就不比對"
    # --- 光阻蝕刻率 ---
    r = compute(EtchInput(**base, resist_thickness="300", resist_after="280, 282"))
    _near(r.r_resist, 19 / 40, 1e-9, "r_光阻")
    _near(r.sel_resist, (65 / 40) / (19 / 40), 1e-9, "材料 / 光阻選擇比")
    _near(r.resist_life, 300 / (19 / 40), 1e-6, "光阻可以撐的時間")
    r = compute(EtchInput(**base, resist_thickness="300", resist_after="20"))
    assert any("光阻只剩" in w for w in r.warnings) and any("光阻不夠厚" in w for w in r.warnings), r.warnings
    r = compute(EtchInput(**base, resist_thickness="300", resist_after="0.2"))
    assert r.resist_through and any("光阻已經被蝕刻完" in w for w in r.warnings)
    out.append("交叉檢查、光阻蝕刻率")
    # --- 修改 / 刪除 / 歷史 / 還原 ---
    folder = os.path.join(os.path.dirname(paths["etching"]), "edit_test")
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, "log.csv")
    recs = []
    for k, mo in enumerate(("40", "41", "42")):
        inp = EtchInput(**{**base, "mat_out": mo, "name": f"P{k}"})
        recs.append(store.append_record(store.make_record(inp, compute(inp)), path))
    df = store.read_log(path)
    ids = list(df["Record ID"])
    assert len(set(ids)) == 3 and all(ids), "每筆都要有 Record ID"
    row = df.iloc[1].to_dict()
    back = store.record_to_inputs(row)
    assert back["mat_out"] == "41" and back["sio2_method"] == "marker", back
    inp = EtchInput(**{**back, "mat_out": "45"})
    old, new = store.replace_record(path, ids[1], store.make_record(inp, compute(inp)))
    df2 = store.read_log(path)
    assert len(df2) == 3 and list(df2["Record ID"]) == ids, "修改不能改變順序和 ID"
    assert df2["Revision"].iloc[1] == "2" and df2["DateTime"].iloc[1] == df["DateTime"].iloc[1]
    _near(df2["H_hBN_after (nm)"].iloc[1], 45, 1e-9, "修改後的值")
    hist = store.read_history(path)
    assert len(hist) == 1 and hist["Action"].iloc[0] == "修改" and "H_hBN_after" in hist["Changed fields"].iloc[0]
    store.delete_record(path, ids[0])
    assert list(store.read_log(path)["Record ID"]) == ids[1:]
    hist = store.read_history(path).to_dict("records")
    store.restore_history(path, hist[-1])                       # 還原刪除 → 回到第 1 筆
    assert list(store.read_log(path)["Record ID"]) == ids, "還原刪除要放回原來的位置"
    store.restore_history(path, hist[0])                        # 還原修改 → 41
    df3 = store.read_log(path)
    _near(df3["H_hBN_after (nm)"].iloc[1], 41, 1e-9, "還原修改")
    assert df3["Revision"].iloc[1] == "3"
    try:
        store.replace_record(path, "不存在", recs[0])
        raise AssertionError("找不到的 ID 要停下來")
    except store.RecordNotFound:
        pass
    out.append("修改 / 刪除 / 歷史還原")
    # --- OM 照片：複製到 _images、相對路徑、換照片時舊的留著 ---
    import numpy as _np
    from PIL import Image
    src_dir = os.path.join(folder, "photos")
    os.makedirs(src_dir, exist_ok=True)
    pics = []
    for k in range(2):
        fp = os.path.join(src_dir, f"om{k}.png")
        Image.fromarray((_np.random.default_rng(k).random((40, 60, 3)) * 255).astype("uint8")).save(fp)
        pics.append(fp)
    rel = store.attach_image(path, ids[1], "before", pics[0])
    assert rel == f"log_images/{ids[1]}_before.png", rel
    assert store.resolve_image(path, rel) is not None and os.path.exists(pics[0]), "原始照片要留著"
    assert store.attach_image(path, ids[1], "before", str(store.resolve_image(path, rel))) == rel, "同一張不要重複複製"
    store.attach_image(path, ids[1], "before", pics[1])
    olds = [n for n in os.listdir(store.images_dir(path)) if "_old_" in n]
    assert len(olds) == 1, "換照片時舊的要改名留著"
    assert store.resolve_image(path, "log_images/不存在.png") is None
    inp = EtchInput(**{**back, "mat_out": "41"})
    rec = store.make_record(inp, compute(inp))
    rec["OM before"] = rel
    store.replace_record(path, ids[1], rec)
    assert store.read_log(path)["OM before"].iloc[1] == rel
    out.append("OM 照片")
    # --- 0.2 寫的檔案（少了後面的欄位）→ 自動備份、補欄位 ---
    old_head = store.HEADERS[:len(store.HEADERS) - len(store.EXTRA_03) - len(store.EXTRA_04)]
    p02 = os.path.join(folder, "v02.csv")
    with open(p02, "w", encoding="utf-8-sig", newline="") as f:
        w = _csv.writer(f)
        w.writerow(old_head)
        w.writerow([store._cell(recs[0].get(c, "")) for c in old_head])
    assert store.file_schema(p02) == "v2old"
    store.append_record(recs[1], p02)
    assert store.file_schema(p02) == "v2" and len(store.read_log(p02)) == 2
    assert any("升級前備份" in n for n in os.listdir(folder)), "0.2 的檔案升級前要備份"
    assert all(store.read_log(p02)["Record ID"]), "升級時要補上 Record ID"
    # --- Google Sheet：修改、刪除對到正確的列 ---
    ws = FakeWS([store.HEADERS] + [[str(store._cell(r.get(c, ""))) for c in store.HEADERS] for r in recs])
    new_rec = dict(recs[2], **{"Notes": "改過"})
    i = store.gsheet_update(recs[2]["Record ID"], new_rec, recs[2], "k", "sa", ws=ws)
    assert i == 4 and ws.rows[3][store.HEADERS.index("Notes")] == "改過", "Google Sheet 要改對的那一列"
    store.gsheet_delete(recs[0]["Record ID"], recs[0], "k", "sa", ws=ws)
    assert len(ws.rows) == 3 and ws.rows[1][store.HEADERS.index("Record ID")] == recs[1]["Record ID"]
    try:
        store.gsheet_update("沒有這個", new_rec, None, "k", "sa", ws=ws)
        raise AssertionError("Google Sheet 找不到時要停下來，不能改錯列")
    except store.SheetError:
        pass
    out.append("0.2 格式自動升級、Google Sheet 修改 / 刪除（模擬）")
    # --- AFM profile ---
    for kind, trench in (("gwyddion", False), ("gwyddion", True), ("nanoscope", False)):
        fp = afm_profile(os.path.join(folder, f"afm_{kind}_{trench}.txt"), h=37.5, kind=kind, trench=trench)
        profs = read_profiles(fp)
        assert len(profs) == (2 if kind == "gwyddion" else 1), len(profs)
        for k, pr in enumerate(profs):
            _near(pr.x.max(), 6000, 1.0, f"AFM x 單位換算（{kind}）")
            r = step_height(pr.x, pr.z)
            assert r["ok"] and not r["reason"], r["reason"]
            _near(r["h"], 37.5, 0.3, f"AFM 台階（{kind}{'，溝槽' if trench else ''}）")
            assert len(r["edges"]) == (2 if trench else 1), r["edges"]
    pr = read_profiles(os.path.join(folder, "afm_nanoscope_False.txt"))[0]
    r = step_height(pr.x, pr.z, low_range=(300, 2600), high_range=(3400, 5800))
    _near(r["h"], 37.5, 0.3, "AFM 手動範圍")
    flat = step_height(pr.x, 20 + np.random.default_rng(1).normal(0, 0.3, pr.x.size))
    assert not flat["ok"] or flat["reason"], "平的 profile 不應該找到可靠的台階"
    out.append("AFM profile 找台階")
    # --- 每段延遲模型：d = r·(t − N·t0) ---
    rr, t0 = 1.0, 3.0
    rows = []
    for steps, t, n in (("20", 20, 1), ("40", 40, 1), ("2x20", 40, 2), ("3x20", 60, 3), ("60", 60, 1)):
        inp = EtchInput(material="hBN", line_width="1000", steps=steps, sio2_method="none", mat_method="inside",
                        mat_before="200", mat_step=f"{rr * (t - n * t0):.4f}")
        rows.append(store.make_record(inp, compute(inp)))
    df = store.normalize(pd.DataFrame(rows))
    _, res = run("Etching", "多時間線性擬合", [df], model="每段都有延遲（d = r·(t − N·t₀)）")
    t = res.tables["time_fit"]
    _near(t["蝕刻率 (nm/s)"].iloc[0], rr, 1e-6, "每段延遲模型的蝕刻率")
    _near(t["每段延遲 t₀ (s)"].iloc[0], t0, 1e-6, "每段延遲 t₀")
    _, res = run("Etching", "多時間線性擬合", [df])
    assert abs(res.tables["time_fit"]["蝕刻率 (nm/s)"].iloc[0] - rr) > 0.01, "整段延遲模型應該擬合不好（對照）"
    # --- 線寬模型 r(w) = r∞(1 − e^(−w/w0)) ---
    _, res = run("Etching", "線寬比較", [paths["etching"]], source="多時間擬合的斜率（扣掉起始延遲）")
    f = res.tables["linewidth_fit"]
    _near(f["r∞"].iloc[0], TRUTH["etch_r_inf"], 0.04, "線寬模型 r∞")
    _near(f["w₀ (nm)"].iloc[0], TRUTH["etch_w0"], 15, "線寬模型 w₀")
    out.append(f"每段延遲 t₀ = {t0:g} s、線寬模型 r∞ = {f['r∞'].iloc[0]:.3f}、w₀ = {f['w₀ (nm)'].iloc[0]:.0f} nm")
    return "；".join(out)


def check_mac_support(tmp):
    """macOS：.command / .sh 啟動檔（LF 換行、可執行）、找 Python、Magic Tool.app 的內容。
    （這台不是 Mac 時只檢查檔案與 app 結構；找 Python 的腳本在 macOS / Linux 上實際跑一次）"""
    import plistlib
    import subprocess
    from .core.settings import TOOL_ROOT
    from .install import make_mac_app, mac_launcher_script
    from .updater import make_executable
    out = []
    names = ("run_magic.command", "install.command", "publish.command", "收更新.command", "magic_env.sh")
    for name in names:
        fp = os.path.join(TOOL_ROOT, name)
        data = open(fp, "rb").read()
        assert data.startswith(b"#!/bin/bash"), f"{name} 第一行要是 #!/bin/bash"
        assert b"\r" not in data, f"{name} 不能有 Windows 換行（Mac 會無法執行）"
    out.append(f"啟動檔 {len(names)} 個")
    app = make_mac_app(os.path.join(tmp, "Applications", "Magic Tool.app"), python=sys.executable)
    with open(os.path.join(app, "Contents", "Info.plist"), "rb") as f:
        info = plistlib.load(f)
    assert info["CFBundleExecutable"] == "MagicTool" and info["CFBundleIdentifier"]
    exe = os.path.join(app, "Contents", "MacOS", "MagicTool")
    assert os.path.exists(os.path.join(app, "Contents", "Resources", "icon.icns")), "app 沒有圖示"
    script = mac_launcher_script("/路徑 有 空白/Magic'Tool", "/opt/anaconda3/bin/python")
    bash = shutil.which("bash")
    if os.name != "nt" and bash:
        assert os.stat(exe).st_mode & 0o111, "app 的啟動腳本要可以執行"
        for code in (open(exe, encoding="utf-8").read(), script):
            r = subprocess.run([bash, "-n"], input=code, text=True, encoding="utf-8", capture_output=True)
            assert r.returncode == 0, r.stderr
        # 啟動檔沒有執行權限時（例如從 zip 解壓縮）→ 更新後補上
        d = os.path.join(tmp, "exec_test")
        os.makedirs(d, exist_ok=True)
        fp = os.path.join(d, "a.command")
        open(fp, "w", encoding="utf-8").write("#!/bin/bash\n")
        os.chmod(fp, 0o644)
        assert make_executable(d) == ["a.command"] and os.stat(fp).st_mode & 0o100
        # 找 Python 的腳本：用目前這個 Python 的資料夾當 PATH，要找得到
        # （magic_env.sh 只接受有 tkinter 的 Python；這台的 Python 沒有 tkinter 時，這一小項略過）
        if _has_tk(sys.executable):
            env = dict(os.environ, MAGIC_DATA=os.path.join(tmp, "envtest"),
                       PATH=os.path.dirname(sys.executable) + os.pathsep + "/usr/bin:/bin")
            env.pop("CONDA_PREFIX", None)
            r = subprocess.run([bash, "-c", 'source "$1" && echo "PY=$PYEXE"', "_",
                                os.path.join(TOOL_ROOT, "magic_env.sh")],
                               env=env, capture_output=True, text=True, encoding="utf-8", timeout=120, input="n\n")
            assert r.returncode == 0 and "PY=" in r.stdout and r.stdout.strip() != "PY=", r.stdout + r.stderr
            out.append("找 Python 的腳本、app 腳本語法")
        else:
            out.append("app 腳本語法（這台的 Python 沒有 tkinter，略過找 Python 的腳本）")
        # App 殼：pythonw 一開就失敗 → 改用 python 再試；還是失敗 → 跳出說明（這台沒有 osascript 時印出 ALERT）
        fake = os.path.join(tmp, "fakepy")
        os.makedirs(fake, exist_ok=True)
        for name in ("pythonw", "python"):
            fp = os.path.join(fake, name)
            with open(fp, "w", newline="\n", encoding="utf-8") as f:
                f.write(f"#!/bin/bash\necho 'Traceback: {name} 測試失敗' >&2\nexit 1\n")
            os.chmod(fp, 0o755)
        home = os.path.join(tmp, "machome")
        app2 = make_mac_app(os.path.join(home, "Applications", "T.app"), python=os.path.join(fake, "python"))
        r = subprocess.run([os.path.join(app2, "Contents", "MacOS", "MagicTool")], capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=60, env={"HOME": home, "PATH": "/usr/bin:/bin", "MAGIC_NO_ALERT": "1"})
        log = open(os.path.join(home, "Library", "Application Support", "MagicTool", "logs", "app_launch.log"),
                   encoding="utf-8").read()
        assert r.returncode == 1 and "改用 python 再試一次" in log, log
        assert "ALERT:" in r.stderr and "python 測試失敗" in r.stderr, r.stderr
        out.append("App 殼：失敗時改用 python 重試、顯示錯誤")
        # 程式放在「文件」裡：安裝時複製到不受 macOS 隱私權限制的位置
        from .install import copy_program, mac_protected
        fake_home = os.path.realpath(os.path.join(tmp, "machome"))
        old_home = os.environ.get("HOME")
        os.environ["HOME"] = fake_home
        try:
            assert mac_protected(os.path.join(fake_home, "Documents", "MagicTool-main"))
            assert mac_protected(os.path.join(fake_home, "Downloads", "x"))
            assert not mac_protected(os.path.join(fake_home, "MagicTool"))
            assert not mac_protected(os.path.join(fake_home, "Library", "Application Support", "MagicTool", "program"))
        finally:
            if old_home is None:
                os.environ.pop("HOME", None)
            else:
                os.environ["HOME"] = old_home
        dst = copy_program(TOOL_ROOT, os.path.join(tmp, "program"))
        assert os.path.exists(os.path.join(dst, "magic", "__main__.py")) and not os.path.exists(os.path.join(dst, ".git"))
        assert os.stat(os.path.join(dst, "run_magic.command")).st_mode & 0o100, "複製後啟動檔要可以執行"
        dst = copy_program(TOOL_ROOT, os.path.join(tmp, "program"))          # 再裝一次：覆蓋舊的
        assert not os.path.exists(dst + ".old") and not os.path.exists(dst + ".new")
        r = subprocess.run([sys.executable, "-c", "import magic, sys; print(magic.__file__)"], cwd=tmp,
                           env=dict(os.environ, PYTHONPATH=dst), capture_output=True, text=True, encoding="utf-8", timeout=60)
        assert r.returncode == 0 and r.stdout.strip().startswith(dst), r.stdout + r.stderr
        out.append("文件資料夾 → 複製程式")
    out.append("Magic Tool.app")
    return "、".join(out)


def check_report(tmp):
    """▢ 錯誤回報：log 與環境資訊打包成 zip，金鑰路徑與 Google Sheet 網址要遮掉。"""
    import zipfile
    from .core import settings as S
    from .core.report import make_report
    logs = S.log_dir()
    (logs / "error.log").write_text("Traceback 測試\n", encoding="utf-8")
    (logs / "crash.log").write_text("crash 測試\n", encoding="utf-8")
    cfg = S.load_settings()
    cfg["etching"]["gsheet_key"] = "https://docs.google.com/spreadsheets/d/SECRET123/edit"
    cfg["etching"]["service_account"] = r"D:\secret\sa.json"
    S.save_settings(cfg)
    fp = make_report(os.path.join(tmp, "report"), note="測試")
    with zipfile.ZipFile(fp) as z:
        names = z.namelist()
        assert {"環境.txt", "logs/error.log", "logs/crash.log"} <= set(names), names
        st = next(n for n in names if n.startswith("settings"))
        text = z.read(st).decode("utf-8")
        assert "SECRET123" not in text and "sa.json" not in text, "金鑰、試算表網址要遮掉"
        assert "Magic Tool v" in z.read("環境.txt").decode("utf-8")
    return f"{fp.name}（{len(names)} 個檔案，金鑰已遮掉）"


def check_raman_tools(paths):
    """Raman 編修（橡皮擦、手動背景）與峰標註。"""
    import numpy as np
    from matplotlib.figure import Figure
    from .raman import edits as E
    from .raman import labels as L
    from .readers import load
    from .readers.raman_txt import xy
    from .runner import run
    from .testdata import TRUTH
    p = paths["raman_mono"]
    ds = load(p)
    x, y = xy(ds)
    # 橡皮擦：指定的點被拿掉、原始資料不變
    i = int(np.argmin(np.abs(x - 2000)))
    ed = {"erase": [float(x[i]), float(x[i + 1])], "anchors": [], "sig": E.signature(x)}
    d2 = E.apply(ds, ed)
    assert len(d2.df) == len(ds.df) - 2 and len(load(p).df) == len(ds.df), "橡皮擦不能改到原始資料"
    assert any("橡皮擦" in n for n in d2.notes)
    bad = E.apply(ds, {**ed, "sig": [1, 2, 3]})
    assert len(bad.df) == len(ds.df) and any("不同" in n for n in bad.notes), "檔案換了就不套用"
    # 手動背景：通過每個錨點
    anchors = [[1100.0, 10.0], [1800.0, 30.0], [2400.0, 25.0], [3000.0, 5.0]]
    for interp in E.INTERPS:
        bg = E.manual_baseline(np.array([a for a, _ in anchors]), anchors, interp)
        assert np.allclose(bg, [b for _, b in anchors]), f"背景要通過錨點（{interp}）"
    # 用 ALS 背景上的點當錨點 → G、2D 位置仍正確；加一個假的宇宙射線尖峰 → 擦掉後結果不變
    from .core.peaks import baseline_als
    bgals = baseline_als(y)
    idx = np.linspace(0, x.size - 1, 10).round().astype(int)
    anchors = [[float(x[k]), float(bgals[k])] for k in idx]
    _, res = run("Raman", "石墨烯 G / 2D 峰", [p], baseline="手動（錨點）",
                 edits={p: {"erase": [], "anchors": anchors, "interp": "平滑"}})
    t = res.tables["peaks"]
    _near(t["G 位置 (cm⁻¹)"].iloc[0], TRUTH["raman_G"], TOL["peak"], "手動背景的 G 位置")
    _near(t["2D 位置 (cm⁻¹)"].iloc[0], TRUTH["raman_2D"], TOL["peak"], "手動背景的 2D 位置")
    _, res = run("Raman", "石墨烯 G / 2D 峰", [p], edits=False)
    _, res2 = run("Raman", "石墨烯 G / 2D 峰", [p], edits={p: {"erase": [float(x[i])], "anchors": []}})
    _near(res2.tables["peaks"]["G 位置 (cm⁻¹)"].iloc[0], res.tables["peaks"]["G 位置 (cm⁻¹)"].iloc[0], 0.05,
          "擦掉一個無關的點不影響 G")
    # 背景扣除分析：選手動但沒有錨點 → 說明，不會當掉
    _, res = run("Raman", "背景扣除", [p], method="手動（錨點）", edits=False)
    assert any("錨點" in w for w in res.warnings), res.warnings
    # 峰標註
    fig = Figure()
    run("Raman", "石墨烯 G / 2D 峰", [p], fig=fig, edits=False)
    defs = L.defaults() + [L.make(L.defaults(), "Si", 520.7), L.make(L.defaults(), "D'", 1620.0)]
    defs[0].update(text="G peak", size=15, color="#111111", bold=True)
    n = L.draw(fig, defs)
    texts = [(t.get_text(), t.get_fontsize()) for ax in fig.axes for t in ax.texts if getattr(t, "magic_key", None)]
    names = [t.split("\n")[0] for t, _ in texts]
    assert "G peak" in names and "2D" in names and "D'" in names, names
    assert "Si" not in names, "顯示範圍外的標註不畫"
    assert "hBN" not in names and "D" not in names, "沒有擬合到的峰（預設）不畫"
    assert dict(texts)[next(t for t, _ in texts if t.startswith("G peak"))] == 15
    g = next(t for t, _ in texts if t.startswith("G peak"))
    _near(float(g.split("\n")[1]), TRUTH["raman_G"], TOL["peak"], "標註上的 G 位置")
    # 疊圖方式
    fig, res = run("Raman", "光譜檢視", [paths["raman_mono"], paths["raman_multi"]], stack="自動往上平移（不重疊）")
    l0, l1 = [ln.get_ydata() for ln in fig.axes[0].lines[:2]]
    assert np.nanmin(l1) >= np.nanmax(l0), "自動平移後不能重疊"
    return f"橡皮擦、手動背景、峰標註 {n} 個、疊圖"


def check_settings_and_tools(tmp):
    from .core import settings as S
    cfg = S.load_settings()
    cfg["folders"]["PPMS"] = r"D:\Yeep\01 Magic Tool\PPMS\Data"
    cfg["etching"]["gsheet_key"] = "https://docs.google.com/spreadsheets/d/ABC_def-123/edit#gid=0"
    S.save_settings(cfg)
    back = S.load_settings()
    assert back["folders"]["PPMS"] == cfg["folders"]["PPMS"], back["folders"]
    from .etching.store import parse_sheet_key
    assert parse_sheet_key(back["etching"]["gsheet_key"]) == "ABC_def-123"
    from .tools_nb import strip_notebook, suspicious
    import json
    nb = os.path.join(tmp, "t.ipynb")
    with open(nb, "w", encoding="utf-8") as f:
        json.dump({"cells": [{"cell_type": "code", "source": "1", "metadata": {}, "execution_count": 3,
                              "outputs": [{"output_type": "stream", "text": "secret"}]}],
                   "metadata": {}, "nbformat": 4, "nbformat_minor": 5}, f)
    assert strip_notebook(nb) and "secret" not in open(nb, encoding="utf-8").read()
    assert suspicious(["magic/a.py", "Data/x.dat", "notebooks/y.ipynb", "assets/icon_40.png"]) == ["Data/x.dat"]
    return "settings.toml、notebook、資料檔檢查"


def check_update(tmp):
    """把目前的程式打包成 zip，裝到一個假的舊版資料夾，確認更新流程正常、使用者檔案不會被動到。"""
    import json
    import zipfile
    from . import updater
    from .core.settings import TOOL_ROOT
    src = str(TOOL_ROOT)
    zpath = os.path.join(tmp, "repo.zip")
    with zipfile.ZipFile(zpath, "w") as z:
        for root, dirs, files in os.walk(src):
            dirs[:] = [d for d in dirs if d not in (".git", "__pycache__", "_backup", ".ipynb_checkpoints")]
            for fn in files:
                fp = os.path.join(root, fn)
                z.write(fp, os.path.join("MagicTool-main", os.path.relpath(fp, src)))
    old = os.path.join(tmp, "installed")
    os.makedirs(os.path.join(old, "magic"))
    with open(os.path.join(old, "magic", "__main__.py"), "w", encoding="utf-8") as f:
        f.write("# old\n")
    with open(os.path.join(old, "magic", "obsolete.py"), "w", encoding="utf-8") as f:
        f.write("# should disappear\n")
    with open(os.path.join(old, "release.json"), "w", encoding="utf-8") as f:
        json.dump({"version": "0.0.1", "repo": "Yeep112/MagicTool", "branch": "main"}, f)
    with open(os.path.join(old, "settings.toml"), "w", encoding="utf-8") as f:
        f.write("keep = true\n")
    ver = updater.apply_update({"commit": None}, log=lambda m: None, zip_source=zpath, root=old)
    assert ver == updater.read_release(os.path.join(src, "release.json"))["version"], ver
    assert os.path.exists(os.path.join(old, "magic", "registry.py")) is False
    assert os.path.exists(os.path.join(old, "magic", "core", "registry.py")), "新程式沒有裝進去"
    assert not os.path.exists(os.path.join(old, "magic", "obsolete.py")), "舊模組應該被移除"
    assert open(os.path.join(old, "settings.toml"), encoding="utf-8").read() == "keep = true\n", "使用者檔案被覆蓋了"
    assert updater.list_backups(old), "沒有備份"
    return f"0.0.1 → {ver}，備份與使用者檔案正常"


# ---------------------------------------------------------------------------
# 介面
# ---------------------------------------------------------------------------
class KeepShown:
    """v0.122：測試視窗被縮到工作列 → 馬上放回來（背景模式放在你的視窗後面），記下被縮小幾次。
    v0.121.0 收更新（使用者電腦 2026-12-27）：量到一半視窗被縮小，後面「按鈕有沒有顯示」全部變成沒有 → 沒過；
    而且縮小的時候什麼都不用畫，切換只要 21 ms、速度基準 0 ms，流暢度會變成假的通過。
    KeepShown(root, log).watch(視窗, 藏起來也算？)；.hidden = 到目前為止被縮小幾次。"""

    TAG = "MagicKeepShown"

    def __init__(self, root, log=None):
        self.root, self.log, self.hidden, self.top = root, log, 0, False
        self.wins = {}
        root.bind_class(self.TAG, "<Unmap>", self._gone)

    def watch(self, win, withdrawn=False):
        """withdrawn=True：連「藏起來」也放回來（主視窗）；Flake 視窗本來就會自己藏起來，只管縮到工作列。"""
        if win is None or str(win) in self.wins:
            return
        self.wins[str(win)] = (win, ("iconic", "withdrawn") if withdrawn else ("iconic",))
        win.bindtags((self.TAG,) + tuple(win.bindtags()))         # 只收這個視窗自己的 <Unmap>（綁在視窗上會收到裡面每個元件的）

    def _gone(self, e):
        w = self.wins.get(str(e.widget))
        if w is None:
            return
        try:
            if str(w[0].state()) not in w[1]:
                return
            self.hidden += 1
            if self.log is not None and self.hidden <= 3:
                self.log("    ↥ 測試視窗被縮小了：自己放回來，繼續測（縮小的時候什麼都不會畫，量不到速度）")
            self.root.after_idle(self._back, w)
        except Exception:                                    # noqa: BLE001 - 視窗正在關
            pass

    def _back(self, w):
        try:
            if w[0].winfo_exists() and str(w[0].state()) in w[1]:
                w[0].deiconify()
                if _bg() and not self.top:
                    w[0].lower()
        except Exception:                                    # noqa: BLE001
            pass


def is_shown(root):
    """主視窗現在真的有在畫（沒有縮小、沒有藏起來）。"""
    try:
        return str(root.state()) not in ("iconic", "withdrawn") and bool(root.winfo_viewable())
    except Exception:                                        # noqa: BLE001
        return False


def measure_shown(measure, hidden, shown, settle=None, log=None, tries=3):
    """v0.122：量的途中視窗被縮小過（hidden() 變多）、或量之前 / 之後根本看不到（shown() 是 False）→ 那一次不算，整段重量；
    連續 tries 次都量不到 → 沒通過（不能拿「什麼都沒畫」的數字當作很快）。→ 有效的那一次的結果"""
    for k in range(tries):
        n0 = hidden()
        if shown():
            got = measure()
            if hidden() == n0 and shown():
                return got
        if log is not None:
            log(f"    ↻ 量切換速度的時候測試視窗被縮小了：這次不算，重量（第 {k + 1} / {tries} 次）")
        if settle is not None:
            settle()
    raise AssertionError(f"量切換速度的時候測試視窗一直被縮小，{tries} 次都量不到，所以不算通過。"
                         "再收一次，跑到「量切換速度」時（約 1 分鐘）先不要縮小那個視窗")


def _foreground_on(root):
    """v0.64：量切換時間的那一小段（約 10–20 秒）把測試視窗放到最前面、這個程式的優先順序調成「高於一般」：
    你實際用 Magic Tool 時它就是最前面的視窗，Windows 會優先分 CPU 給它；放在別的視窗後面量，數字會偏慢。
    門檻不變（150 ms）。→ 原本的狀態（_foreground_off 用來還原）
    只在 Windows 做（使用者的電腦）：Mac 切「最上層」會讓之後開的小視窗拿不到鍵盤（雲端 Mac 的 Ctrl+Z 測試因此沒過）。"""
    st = {"ok": False}
    if not sys.platform.startswith("win"):
        return st
    try:
        st["topmost"] = bool(root.attributes("-topmost"))
        root.attributes("-topmost", True)
        root.lift()
        try:
            root.focus_force()
        except Exception:
            pass
        st["ok"] = True
    except Exception:
        pass
    if sys.platform.startswith("win"):
        try:
            import ctypes
            k32 = ctypes.windll.kernel32
            h = k32.GetCurrentProcess()
            st["prio"] = k32.GetPriorityClass(h)
            k32.SetPriorityClass(h, 0x8000)                  # ABOVE_NORMAL_PRIORITY_CLASS
        except Exception:
            pass
    return st


def _foreground_off(root, st):
    """量完：優先順序和「最上層」還原，視窗放回你正在用的視窗後面（不搶畫面）。"""
    if sys.platform.startswith("win") and st.get("prio"):
        try:
            import ctypes
            k32 = ctypes.windll.kernel32
            k32.SetPriorityClass(k32.GetCurrentProcess(), st["prio"])
        except Exception:
            pass
    if not st.get("ok"):
        return
    try:
        root.attributes("-topmost", bool(st.get("topmost", False)))
        if not os.environ.get("GITHUB_ACTIONS"):
            root.lower()
    except Exception:
        pass


def load_widget_budget():
    """v0.64：每頁切過去要畫的元件數上限（magic/perf_budget.json）。→ {頁: 上限}"""
    try:
        import json as _json
        p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "perf_budget.json")
        with open(p, encoding="utf-8") as fh_:
            d_ = _json.load(fh_)
        return {k: int(v) for k, v in (d_.get("pages") or {}).items()}
    except Exception:
        return {}


def widget_budget_check(panes, budget, slack=3):
    """每頁切過去要畫的元件數（左＋中＋右）和上限比。→ (超過的 [(頁, 數, 上限)], 可以降上限的 [(頁, 數, 上限)])
    上限只准往下降：瘦下來以後把 perf_budget.json 改小，之後任何改動讓那頁變重，雲端就擋下來（不用等收更新）。
    slack：不同平台、縮放差幾個元件（例如換行多一列）不算。"""
    over, lower = [], []
    for key, cells in (panes or {}).items():
        if key not in budget:
            continue
        n = sum(int(c) for _t, c in cells)
        if n > budget[key] + slack:
            over.append((key, n, budget[key]))
        elif n < budget[key] - 10:
            lower.append((key, n, budget[key]))
    return over, lower


def other_receives(here=None):
    """v0.64：同一台電腦上，別的 Yeep 軟體正在收更新嗎（收更新會跑自我測試、整台電腦很忙，量流暢度會偏慢好幾倍）。
    看開發資料夾旁邊（例如 D:\\ 底下）每個資料夾的 .git/yeep-receive.json（yeep-core receivemark）。→ [(資料夾名稱, 說明)]"""
    try:
        from .yeep_core import receivemark as RM
    except Exception:
        return []
    here = here or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    parent = os.path.dirname(os.path.abspath(here))
    try:
        names = sorted(os.listdir(parent))
    except OSError:
        return []
    out = []
    for n in names:
        d = os.path.join(parent, n)
        if os.path.normcase(os.path.abspath(d)) == os.path.normcase(os.path.abspath(here)):
            continue
        try:
            if not os.path.isfile(RM.path(d)):
                continue
            rec = RM.busy(d)
        except Exception:
            rec = None
        if rec:
            try:
                out.append((n, RM.describe(rec)))
            except Exception:
                out.append((n, "正在收更新"))
    return out


def wait_other_receives(log=None, max_wait=900.0, poll=10.0, check=other_receives, sleep=time.sleep, clock=time.time):
    """別的軟體正在收更新：先等它收完再量流暢度（最多 max_wait 秒，每 poll 秒看一次）。雲端不等。
    → 等完還在收的 [(名稱, 說明)]（空 = 沒有別人在收）"""
    if os.environ.get("GITHUB_ACTIONS"):
        return []
    busy = check()
    if not busy:
        return []
    end = clock() + max_wait
    if log is not None:
        log("    ⏸ " + "、".join(f"{n}：{d}" for n, d in busy) +
            f"——先等它收完再量流暢度（兩個一起跑，數字會慢好幾倍；最多等 {max_wait / 60:.0f} 分鐘）")
    while busy and clock() < end:
        sleep(poll)
        busy = check()
    if log is not None:
        log("    ▶ 別的軟體收完了，開始量" if not busy else
            "    ⚠ 等太久，照樣量（" + "、".join(n for n, _d in busy) + " 還在收更新，數字可能偏慢）")
    return busy


def cpu_busy_cores(interval=1.0, sleep=time.sleep):
    """v0.81：這台電腦上「別的程式」現在佔了幾顆 CPU（量 interval 秒，這段時間自己在睡，所以不算自己）。
    只有 Windows 量得到（kernel32.GetSystemTimes，不用多裝套件）；其他系統、量不到 → None。"""
    if os.name != "nt":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        def snap():
            idle, kern, user = wintypes.FILETIME(), wintypes.FILETIME(), wintypes.FILETIME()
            if not ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kern), ctypes.byref(user)):
                raise OSError("GetSystemTimes")
            v = [(f.dwHighDateTime << 32) | f.dwLowDateTime for f in (idle, kern, user)]
            return v[0], v[1] + v[2]                     # kernel 的時間已經包含 idle
        i0, t0 = snap()
        sleep(interval)
        i1, t1 = snap()
        if t1 <= t0:
            return None
        return max(0.0, 1.0 - (i1 - i0) / (t1 - t0)) * (os.cpu_count() or 1)
    except Exception:
        return None


def power_info(run=None):
    """v0.85：這台電腦現在的電源計畫、是不是插著電（Windows）：收更新報告印一行，查「不同天速度差很多」用。
    其他系統、查不到 → ""。不用多裝套件。"""
    if os.name != "nt":
        return ""
    out = []
    try:
        import subprocess
        run = run or (lambda: subprocess.run(["powercfg", "/getactivescheme"], capture_output=True, timeout=5,
                                             creationflags=0x08000000).stdout)
        raw = run() or b""
        txt = ""
        for enc in ("utf-8", "cp950", "mbcs"):
            try:
                txt = raw.decode(enc)
                break
            except (UnicodeDecodeError, LookupError):
                continue
        i, j = txt.rfind("("), txt.rfind(")")
        if 0 <= i < j:
            out.append("電源計畫「" + txt[i + 1:j].strip() + "」")
    except Exception:
        pass
    try:
        import ctypes

        class _SPS(ctypes.Structure):
            _fields_ = [("ac", ctypes.c_ubyte), ("flag", ctypes.c_ubyte), ("pct", ctypes.c_ubyte), ("saver", ctypes.c_ubyte),
                        ("life", ctypes.c_ulong), ("full", ctypes.c_ulong)]
        st = _SPS()
        if ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(st)):
            if st.ac in (0, 1):
                out.append("插著電" if st.ac == 1 else "用電池")
            if st.saver == 1:
                out.append("省電模式開著")
    except Exception:
        pass
    up = uptime_text()
    if up:
        out.append(up)
    return "、".join(out)


def pc_now_line(bench=None, power=None):
    """v0.92：測試一開始就寫一行這台電腦現在的狀況（速度基準、電源、開機多久）。
    以前這些只在量完流暢度才寫：前面的項目先沒過（v0.90.0 收更新 12/23 13:41）就完全沒有，看不出電腦當下慢不慢。
    量不到的部分就不寫，不會讓測試失敗。"""
    parts = []
    try:
        b = bench() if bench is not None else None
        if b:
            parts.append(f"速度基準約 {b:.0f} ms（頁面還在背景準備，會偏慢一點）")
    except Exception:
        pass
    try:
        pw = (power or power_info)()
        if pw:
            parts.append(pw)
    except Exception:
        pass
    return "    這台電腦現在（測試一開始）：" + ("、".join(parts) if parts else "查不到")


def uptime_text(ms=None):
    """v0.89：這台電腦開機多久了（Windows；查「不同天速度差很多」用：12-22～23 速度基準 165 → 225 → 209 ms、別的程式只佔 0.3 顆 CPU，
    懷疑是很久沒重開機）。其他系統、查不到 → ""。"""
    if ms is None:
        if os.name != "nt":
            return ""
        try:
            import ctypes
            fn = ctypes.windll.kernel32.GetTickCount64
            fn.restype = ctypes.c_ulonglong
            ms = int(fn())
        except Exception:
            return ""
    h = ms / 3600000.0
    if h < 0:
        return ""
    return f"開機 {h / 24:.1f} 天了" if h >= 24 else f"開機 {h:.1f} 小時"


CPU_QUIET = 0.6          # 別的程式佔超過這麼多顆 CPU = 電腦在忙。v0.88：1.2 → 0.6（12-23 02:05 那次才 1.1 顆，速度基準就慢了一倍）
CPU_WAIT_S = 240.0       # 最多等多久


def wait_cpu_quiet(log=None, max_wait=CPU_WAIT_S, limit=CPU_QUIET, need=2, sample=cpu_busy_cores, clock=time.time):
    """量流暢度之前：別的程式正在吃 CPU（不管是哪個軟體，Tallomi 收更新、瀏覽器在跑東西都算）→ 等它安靜下來再量。
    連續 need 次都低於 limit 才算安靜；最多等 max_wait 秒，還是忙就照樣量（報告會寫）。雲端不等。門檻不變。
    → 最後量到別的程式佔幾顆 CPU（量不到 → None）"""
    if os.environ.get("GITHUB_ACTIONS"):
        return None
    v = sample()
    if v is None or v <= limit:
        return v
    if log is not None:
        log(f"    ⏸ 別的程式正在用約 {v:.1f} 顆 CPU：等電腦安靜下來再量流暢度（最多等 {max_wait / 60:.0f} 分鐘；"
            f"有別的軟體在收更新、在跑計算的話，數字會慢很多）")
    end, quiet = clock() + max_wait, 0
    while quiet < need and clock() < end:
        v = sample()
        if v is None:
            return None
        quiet = quiet + 1 if v <= limit else 0
    if log is not None:
        log("    ▶ 電腦安靜下來了，開始量" if quiet >= need else
            f"    ⚠ 等了 {max_wait / 60:.0f} 分鐘還是忙（別的程式約 {v:.1f} 顆 CPU），照樣量：數字可能偏慢")
    return v


PC_SLOW = 1.5            # 速度基準比這台電腦不忙的時候慢超過這個倍數 = 電腦現在太慢，量到的流暢度不可信
PC_SLOW_WAIT_S = 300.0   # 最多等多久讓它恢復
PC_SLOW_STEP_S = 30.0


def _mins(sec):
    """30 → 「30 秒」、300 → 「5 分鐘」（以前 30 秒寫成「0 分鐘」）。"""
    return f"{sec:.0f} 秒" if sec < 90 else f"{sec / 60:.0f} 分鐘"


def wait_pc_normal(measure, usual, log=None, max_wait=PC_SLOW_WAIT_S, step=PC_SLOW_STEP_S, ratio=PC_SLOW,
                   sleep=time.sleep, clock=time.time):
    """v0.88：量流暢度之前先量一次速度基準。比這台電腦不忙的時候（usual）慢超過 ratio 倍 → 每 step 秒再量一次，
    最多等 max_wait 秒；恢復了就開始量，還是慢就照樣量（門檻不變），但明講「電腦現在太慢，建議重新開機再收」。
    最近 8 次收更新 6 次沒過，多半是這個原因，報告卻只寫「測試沒過」。
    → (最後量到的速度基準, 慢幾倍（不慢 / 沒得比 → None）)"""
    try:
        b = measure()
    except Exception:
        return None, None
    if not b or not usual or b <= usual * ratio:
        return b, None
    if log is not None:
        log(f"    ⏸ 電腦現在比平常慢 {b / usual:.1f} 倍（速度基準 {b:.0f} ms，不忙的時候 {usual:.0f} ms）："
            f"先等它恢復再量流暢度（每 {step:.0f} 秒看一次，最多等 {_mins(max_wait)}）")
    end = clock() + max_wait
    while clock() < end:
        sleep(step)
        try:
            b = measure() or b
        except Exception:
            break
        if b <= usual * ratio:
            if log is not None:
                log(f"    ▶ 電腦恢復了（速度基準 {b:.0f} ms），開始量")
            return b, None
    if log is not None:
        log(f"    ⚠ 等了 {_mins(max_wait)}，電腦還是比平常慢 {b / usual:.1f} 倍（速度基準 {b:.0f} ms）：照樣量，但數字不可信。"
            f"這種情況重新開機後再收一次通常就好（不是程式變慢）")
    return b, b / usual


def wait_pc_better(measure, ok, log=None, max_wait=PC_SLOW_WAIT_S, step=PC_SLOW_STEP_S, sleep=time.sleep, clock=time.time):
    """v0.112：等到 ok(這次的速度基準) 成立，或等滿 max_wait 秒。→ 最後量到的速度基準（量不到 → None）"""
    b, end = None, clock() + max_wait
    while clock() < end:
        sleep(step)
        try:
            b = measure() or b
        except Exception:
            return b
        if b and ok(b):
            break
    if log is not None and b:
        log(f"    ▶ 現在的速度基準 {b:.0f} ms，重量一次")
    return b


def remeasure_if_slow(measure, first, usual, limit, log=None, wait=None, ratio=PC_SLOW, cap=None, max_wait=PC_SLOW_WAIT_S):
    """v0.112（使用者 2026-12-26）：切換超過門檻、而且量的時候電腦比平常慢超過 ratio 倍 → 等電腦快一點，整段重量「一次」。
    以前只在開始量之前看電腦忙不忙，量到一半才變慢就直接沒過，前面 5 分鐘白跑。
    **門檻不變**：第二次的數字直接取代第一次（不是挑比較好的），還是超過就照樣沒過；電腦不慢卻超過（頁面真的變重）不重量。
    first = (速度基準, 最慢的切換 ms)；limit = 沒換算的門檻（150）；measure() → 同樣格式的第二次。→ None（沒重量）或 {兩次的數字}。"""
    from .core.perfhist import BUSY, BUSY_CAP
    cap = BUSY_CAP if cap is None else cap
    b0, w0 = first
    if not b0 or not usual or b0 <= usual * ratio:
        return None
    if w0 <= limit * (min(b0 / usual, cap) if b0 > usual * BUSY else 1.0):
        return None
    if log is not None:
        log(f"    ⏸ 切換最慢 {w0:.0f} ms 超過門檻，但電腦這時候比平常慢 {b0 / usual:.1f} 倍（速度基準 {b0:.0f} ms）："
            f"等電腦快一點再整段重量一次（最多等 {_mins(max_wait)}，測試視窗先放到後面；門檻不變，第二次還是超過就算沒過）")
    if wait is not None:
        wait(lambda b: b <= max(usual * ratio, b0 * 0.7))        # 回到平常，或比剛剛明顯快（這台電腦可能一直都比基準慢）
    b1, w1 = measure()
    if log is not None:
        log(f"    ↻ 重量的結果：切換最慢 {w0:.0f} → {w1:.0f} ms，速度基準 {b0:.0f} → {b1 or 0:.0f} ms（用第二次的數字判定）")
    return {"bench": (b0, b1), "worst": (w0, w1)}


_LIGHT = {"on": False}      # v0.95：收更新的輕量模式（只量流暢度、檢查排版；完整測試以雲端為準）
LIGHT_NOTE = ("［輕量：這台電腦只把每個功能畫一次、量流暢度、檢查排版；其他測試以雲端為準"
              "（雲端全部通過才會走到這裡；使用者 2026-12-23 決定）。要整套跑：收更新.bat full］")


def _cloud_win():
    """雲端的 Windows 測試機（和使用者的電腦同一種系統，核心也夠）。"""
    return bool(os.environ.get("GITHUB_ACTIONS")) and sys.platform.startswith("win")


def run_gui(rep, timeout=90):
    wait_other_receives(rep.log)                     # v0.64：別的軟體正在收更新（也在跑測試）→ 先等它收完，流暢度才準
    try:
        import tkinter as tk
        root = tk.Tk()
    except Exception as e:
        if getattr(rep, "require_gui", False):
            rep.n += 1
            rep.failed.append("軟體視窗（發佈前一定要實際開視窗測流暢度）")
            rep.log(f"  ✗ 沒辦法開視窗測試（{e}）：發佈前一定要實際跑過介面與流暢度，請在有螢幕的電腦上執行")
            return
        rep.log(f"  － 略過介面測試（這台電腦沒有可用的 Tk 顯示：{e}）")
        return
    root.withdraw()
    import matplotlib
    matplotlib.use("TkAgg")
    from .gui.app import App, prepare
    from .gui import theme as _T0
    from .core.registry import INSTRUMENTS
    from .gui.app import all_keys
    ALL_KEYS = [k for grp in all_keys() for k in grp]
    stats = {}
    keep = KeepShown(root, rep.log)                       # v0.122：測試視窗被縮小 → 自己放回來

    def go():
        prepare(root)
        app = App(root, check_updates=False)
        app.offline.probe = lambda: False          # v0.63：自我測試不真的連網（待送清單的自動補送只會看到「連不上」）
        # v0.76.0：不真的去 GitHub 看 pending（雲端的 repo 是開發資料夾：v0.74.0 雲端 Mac 讀到真的「v0.74.0 雲端測試沒過」提示列，
        # 兩行字把 PPMS 的圖擠到 212 px 高，排版檢查就說圖被切掉）。提示列自己的測試直接呼叫 _on_pending_info
        app.check_pending = lambda *a, **k: None
        _CUR["app"], _CUR["keep"] = app, keep
        app.state["export_ask"] = False                  # v0.49：匯出不問存到哪裡（測試會開檔案視窗卡住）；v0.49 的測試自己打開
        root.deiconify()
        keep.watch(root, withdrawn=True)
        _geo(root, "1500x900+0+0")
        if _bg():                                         # v0.53：放到你正在用的視窗後面（不搶畫面）
            try:
                root.lower()
            except Exception:
                pass
        _gui_safe_destroy(root)
        if _PERF_BASE.get("dir") is not None and not os.environ.get("GITHUB_ACTIONS"):
            rep.log(pc_now_line(lambda: speed_bench(root, root)))    # v0.92：一開始就記（後面沒過、量不到流暢度時也有這一行）
        gaps = []
        last = [time.perf_counter()]

        def beat():
            now = time.perf_counter()
            gaps.append(now - last[0])
            last[0] = now
            if not app.dead:
                root.after(10, beat)
        root.after(10, beat)

        def pump(cond, limit=30.0):
            t0 = time.perf_counter()
            while time.perf_counter() - t0 < limit:
                _upd(root)
                if cond():
                    return True
                time.sleep(0.005)
            return False

        try:
            pump(lambda: all(k in app.pages for k in ALL_KEYS), 15)
        except TkStuck as e:                              # v0.91：說清楚是哪個階段、建到第幾頁（門檻沒變）
            built = [k for k in ALL_KEYS if k in app.pages]
            raise TkStuck(f"開軟體後在背景建其他頁面的時候（建好 {len(built)} / {len(ALL_KEYS)} 頁："
                          f"{'、'.join(built)}）：{e}") from None
        app.open_demo()
        pump(lambda: all(p.data.files for k, p in app.pages.items() if getattr(p, "inst", None) and p.inst.source == "files"), 15)
        pump(lambda: app.pages["Etching"].data.df is not None, 10)
        switch_ms, results = [], []
        for key in INSTRUMENTS:
            app.segment.select(key)
            for _ in range(3):
                _upd(root)
            page = app.pages[key]
            for a in page.analyses:
                page.features.select(a.name)
                if page.inst.source == "files":
                    kids = page.data.tree.get_children()
                    names = {page.data.tree.set(i, "name"): i for i in kids}
                    pick = [i for n, i in names.items() if _wanted(key, a, n)] or list(kids)[:2]
                    page.data.tree.selection_set(pick)
                else:
                    page.data.tree.selection_set(())
                gen0 = page.gen
                page.plot()
                ok = pump(lambda: page.gen > gen0 and page.busy is None and page.last is not None
                          and page.last["analysis"] is a, 30)
                if not ok:
                    raise AssertionError(f"{key}「{a.name}」沒有畫完（{page.right.text.get('1.0', 'end').strip()[:200]}）")
                _gui_values(key, a.name, page.last["result"])        # 介面用預設參數算出來的數值也要對
                results.append(f"{key}:{a.name}")
        # 樣品頁上面沒有畫圖，還沒顯示過：先顯示一次（和機台頁一樣，量的是第二次以後的切換）
        app.segment.select("Samples")
        _upd(root)
        app._settle_gc()                    # 和實際使用一樣：頁面建好後回收一次、凍結常駐物件
        # 再切換一輪（頁面都建好了），量切換時間。先等最後一張圖畫完（剛畫完馬上切走的頁面，回來時才補畫一次）
        pump(lambda: False, 0.8)
        stats["other_recv"] = wait_other_receives(rep.log)   # v0.64：別的軟體正在收更新 → 先等它收完再量
        stats["cpu_busy"] = wait_cpu_quiet(rep.log)          # v0.81：不管是誰，別的程式在吃 CPU → 等安靜再量
        stats["pc_slow"], usual_ = None, None
        if _PERF_BASE.get("dir") is not None and not os.environ.get("GITHUB_ACTIONS"):
            try:                                             # v0.88：電腦現在比平常慢很多 → 先等它恢復；還是慢就在報告明講
                import json as _json

                from .core import perfhist as _ph
                with open(os.path.join(os.path.dirname(__file__), "perf_baseline.json"), encoding="utf-8") as f_:
                    usual_ = _ph.usual_bench(_PERF_BASE["dir"], _json.load(f_).get("user_bench_ms"))
                host_ = app.right_host if hasattr(app, "right_host") else root
                kw_ = {}
                if _ph.always_slow(_PERF_BASE["dir"], usual_, PC_SLOW):   # v0.95：最近 3 次都這麼慢 → 等也沒用，只再看一次
                    kw_["max_wait"] = stats["pc_wait"] = PC_SLOW_STEP_S
                    stats["always_slow"] = True
                    rep.log("    （最近 3 次收更新這台電腦都比平常慢很多：等幾分鐘也不會恢復，這次只再看一次就開始量。"
                            "門檻沒有變；重新開機可能會恢復）")
                _b, stats["pc_slow"] = wait_pc_normal(lambda: speed_bench(host_, root), usual_, rep.log,
                                                      sleep=lambda s_: pump(lambda: False, s_), **kw_)
            except Exception:
                stats["pc_slow"] = None
        keep.watch(getattr(app, "flake_win", None))
        if sys.platform.startswith("win") and _bg():
            rep.log("    ⇧ 接下來量切換速度：測試視窗會放到最前面（約 1 分鐘），不用理它；縮小了會自己放回來、重量一次")
        fg_state = _foreground_on(root)                      # v0.64：量切換時視窗放最前面（和實際使用時一樣）
        keep.top = bool(fg_state.get("ok"))
        def measure_switch():
            """切換一輪、各量一次速度基準，結果放進 stats 和 switch_ms（v0.112：包成一段，電腦太慢時可以整段重量一次）。"""
            switch_ms.clear()
            try:                                                 # v0.64：速度基準在切換前、後各量一次取平均（測試機忽快忽慢）
                bench0 = speed_bench(app.right_host if hasattr(app, "right_host") else root, root)
            except Exception:
                bench0 = None
            gaps.clear()
            t0 = time.perf_counter()
            moves = []
            prev = app.state.get("instrument")                 # 現在這一頁（切換前）
            for _ in range(3):
                for key in ALL_KEYS:
                    t1 = time.perf_counter()
                    app.segment.select(key)
                    _upd(root)                       # 包含重新排版與畫面更新的時間
                    switch_ms.append((time.perf_counter() - t1) * 1000)
                    moves.append((prev, key))
                    prev = key
            switch_total = time.perf_counter() - t0
            stats["switch_moves"] = moves                    # v0.59：哪一次是從哪一頁切到哪一頁（摘要寫最慢的）
            # 偶發變慢（Windows 背景程式、防毒、記憶體回收剛好遇到）：比門檻的 8 成慢的那幾次，同樣的切換再量兩次取最快的。
            # 真的變慢（每次都慢）重量也一樣慢，照樣不會通過；原始數字會印在報告裡
            lim_sw = 150 * perf_factor()
            stats["switch_raw"] = list(switch_ms)
            stats["busy"] = []
            for i, (a, b) in enumerate(moves):
                if switch_ms[i] <= lim_sw * 0.8 or a is None:
                    continue
                again = []
                for k_ in range(4):                          # v0.53：電腦正忙（你在用別的程式）時先等一下再量，最多量 4 次
                    if k_ >= 2 and min([switch_ms[i]] + again) <= lim_sw * 0.8:
                        break
                    busy = _wait_idle()
                    if busy is not None:
                        stats["busy"].append(busy)
                    app.segment.select(a)
                    _upd(root)
                    pump(lambda: False, 0.15)
                    t1 = time.perf_counter()
                    app.segment.select(b)
                    _upd(root)
                    again.append((time.perf_counter() - t1) * 1000)
                switch_ms[i] = min([switch_ms[i]] + again)
            # 拆開量：每一欄（左 / 中 / 右）拿掉再放回去要多久，和元件數（找出切換最花時間的地方）
            def count(w):
                return 1 + sum(count(c) for c in w.winfo_children() if c.winfo_manager())
            panes = {}
            for key in ALL_KEYS:
                app.segment.select(key)
                _upd(root)
                cells = []
                for f in app.pages[key].frames():
                    ts = []
                    for _ in range(3):
                        f.grid_remove()
                        _upd(root)
                        t = time.perf_counter()
                        f.grid()
                        _upd(root)
                        ts.append((time.perf_counter() - t) * 1000)
                    cells.append((sorted(ts)[1], count(f)))
                panes[key] = cells
            stats["panes"] = panes
            try:                                                 # v0.64：固定的小測試（100 個元件顯示一次）＝這台電腦的速度基準
                bench1 = speed_bench(app.right_host if hasattr(app, "right_host") else root, root)
            except Exception:                                    # 只是換算用
                bench1 = None
            bs_ = [b_ for b_ in (bench0, bench1) if b_]
            stats["bench"] = sum(bs_) / len(bs_) if bs_ else None
            stats["bench_parts"] = (bench0, bench1)
            stats["switch_total"] = switch_total
            return stats["bench"], max(switch_ms)

        def measure_ok():
            """量一輪；途中視窗被縮小過就不算、重量（v0.122）。"""
            return measure_shown(measure_switch, lambda: keep.hidden, lambda: is_shown(root),
                                 settle=lambda: pump(lambda: is_shown(root), 5.0), log=rep.log)

        def wait_behind(ok):
            """等電腦快一點的時候（可能好幾分鐘）：測試視窗放回你的視窗後面，要重量了才再放到前面。
            v0.112～v0.121 等的時候還擋在最上層，使用者只好把它縮小（v0.121.0 就是這樣沒收成的）。"""
            nonlocal fg_state
            _foreground_off(root, fg_state)
            keep.top = False
            try:
                return wait_pc_better(lambda: speed_bench(app.right_host if hasattr(app, "right_host") else root, root), ok, rep.log,
                                      sleep=lambda s_: pump(lambda: False, s_), **({"max_wait": 2 * PC_SLOW_STEP_S} if stats.get("always_slow") else {}))
            finally:
                fg_state = _foreground_on(root)
                keep.top = bool(fg_state.get("ok"))

        measure_ok()
        keep_ = ({k_: stats.get(k_) for k_ in ("bench", "bench_parts", "switch_moves", "switch_raw", "busy", "panes", "switch_total")},
                 list(switch_ms))
        try:                                                 # v0.112：量完才發現電腦這次特別慢、而且超過門檻 → 等一下整段重量一次
            stats["remeasure"] = remeasure_if_slow(
                measure_ok, (stats["bench"], max(switch_ms)), usual_, 150 * perf_factor(), rep.log, wait=wait_behind,
                max_wait=2 * PC_SLOW_STEP_S if stats.get("always_slow") else PC_SLOW_WAIT_S)
        except Exception as e:                               # noqa: BLE001 - 重量不成：照第一次的數字判定
            rep.log(f"    （想重量一次但量不到：{type(e).__name__}: {e}；照第一次的數字判定）")
            stats.update(keep_[0])
            switch_ms[:] = keep_[1]
        _foreground_off(root, fg_state)
        keep.top = False
        stats["foreground"] = bool(fg_state.get("ok"))
        # v0.54：切換最慢的三頁，切進去時最花時間的是哪些函式（cProfile；只算 Python，Tk 自己排版的時間算在 update 裡）
        try:
            stats["flake_parts"] = _flake_breakdown(app, root)
        except Exception as e:                               # 只是線索
            stats["flake_parts"] = [f"（量不到：{type(e).__name__}: {e}）"]
        try:
            stats["switch_prof"] = _switch_profile(app, root, stats["switch_moves"], switch_ms)
        except Exception as e:                               # 只是線索：量不到不影響測試
            stats["switch_prof"] = [("", [f"（量不到：{type(e).__name__}: {e}）"])]
        stats["screen"] = f"{root.winfo_width()}×{root.winfo_height()}，介面縮放 {getattr(_T0, 'UI_FACTOR', 1):g}"
        # 四頁疊在一起：切換後滑鼠指到的地方，一定要是這一頁的元件（不能被別頁蓋住）
        _raise_for_check(root)
        try:
            for key in ALL_KEYS:
                app.segment.select(key)
                _upd(root)
                # v0.64：Flake 在自己的視窗：主視窗在最上層時，檢查 Flake 那一下把它的視窗放到最上層
                fw_ = _flake_win(root) if getattr(app.pages[key], "full", False) else None
                if fw_ is not None:
                    _raise_for_check(fw_)
                try:
                    for f in app.pages[key].frames():
                        w = _shown_at(root, f)
                        assert w is not None and str(w).startswith(str(f)), \
                            f"切換到 {key} 後，畫面上看到的是 {w}（應該在 {f} 裡）：頁面被蓋住了"
                finally:
                    if fw_ is not None:
                        _raise_for_check(fw_, False)
        finally:
            _raise_for_check(root, False)
        # 背景計算時畫面不能卡住：選很多 Raman 檔一次算
        page = app.pages["Raman"]
        app.segment.select("Raman")

        def bg_measure():
            page.features.select("多檔峰值總表")
            page.data.select_all()
            gaps.clear()
            last[0] = time.perf_counter()
            gen0_ = page.gen
            page.plot()
            pump(lambda: page.gen > gen0_ and page.busy is None, 30)
            return sorted(gaps)
        bg_gaps = bg_measure()
        if _cloud_win() and bg_gaps and bg_gaps[-1] * 1000 > 600:   # v0.117：雲端 Windows 改用和使用者電腦一樣的 600 ms；雲端偶爾會頓一下，超過就再量一次
            page.features.select("光譜檢視")
            pump(lambda: page.busy is None, 15)
            again = bg_measure()
            rep.log(f"    （背景計算時最長停頓 {bg_gaps[-1] * 1000:.0f} ms，再量一次 {(again or [0])[-1] * 1000:.0f} ms：兩次都超過 600 ms 才算沒過）")
            bg_gaps = min(bg_gaps, again or bg_gaps, key=lambda g_: g_[-1])
        # 圖的大小：固定大小時要出現捲軸、圖不被壓縮
        app.view.update(size_mode="固定大小", fig_w=2400, fig_h=1400)
        app.on_view_change()
        pump(lambda: False, 0.5)
        w = page.right.canvas.get_tk_widget()
        from .gui import theme as _T
        fixed_ok = w.winfo_width() >= _T.px(2400) * 0.95 and page.right.hsb.winfo_ismapped()   # 小螢幕介面會縮放
        app.view.update(size_mode="填滿視窗")
        app.on_view_change()
        pump(lambda: False, 0.3)
        # 改參數 → 自動重畫；打錯字 → 紅框、不會當掉
        page = app.pages["PPMS"]
        app.segment.select("PPMS")
        page.features.select("R–T 與 Tc")
        page.data.tree.selection_set([i for i in page.data.tree.get_children() if "300K" in i])
        pump(lambda: page.busy is None and page.last is not None and page.last["analysis"].name == "R–T 與 Tc", 20)
        gen0 = page.gen
        page.panel().vars["T_range"].set("2, 12")
        assert pump(lambda: page.gen > gen0 and page.busy is None and page.last["params"]["T_range"] == (2.0, 12.0), 20), \
            "改參數後沒有自動重畫"
        gen1 = page.gen
        page.panel().vars["smooth"].set("abc")
        pump(lambda: False, 0.6)
        assert page.gen == gen1 and str(page.panel().widgets["smooth"].cget("style")) == "Bad.TEntry", "打錯字應該顯示紅框"
        page.panel().vars["smooth"].set("0")
        # 匯出結果：圖、CSV、result.json
        app.settings["output_root"] = os.path.join(os.environ["MAGIC_DATA"], "out")
        pump(lambda: page.busy is None, 10)
        page.export()
        import glob
        outs = glob.glob(os.path.join(app.settings["output_root"], "PPMS", "*", "result.json"))
        assert outs, "匯出結果沒有產生 result.json"
        import json as _json
        rec = _json.load(open(outs[0], encoding="utf-8"))
        assert rec["sources"][0].get("sha256") and rec["params"]["T_range"] == "2, 12", rec["params"]
        # 設定視窗：開啟、儲存
        from .gui.settings_dialog import SettingsDialog
        dlg = SettingsDialog(app)
        pump(lambda: False, 0.3)
        assert str(dlg.vars["update_backups"].get()).isdigit(), f"設定「收更新前留幾份」不是數字：{dlg.vars['update_backups'].get()!r}"
        dlg.vars["update_backups"].set("4")                            # v0.60：收更新前留幾份舊版本
        cdl = dlg.open_cleanup()                                       # v0.60：⌧ 清理暫存
        pump(lambda: bool(getattr(cdl, "groups", None)), 5.0)
        assert [g_["key"] for g_ in cdl.groups] == ["tmp", "logs", "demo", "old_logs", "backups"], cdl.groups
        assert not cdl.vars["old_logs"].get() and not cdl.vars["backups"].get(), "舊紀錄、舊備份要使用者自己勾"
        _audit_window(cdl, "清理暫存", root)
        from .yeep_core import tmpfiles as _tf                          # 清的動作：只清自己做的合成檔（不碰真的暫存）
        _d = _tf.mkdtemp("magic_cleantest_")
        with open(os.path.join(_d, "x.bin"), "wb") as _f:
            _f.write(b"x" * 2048)
        cdl.groups = [{"key": "tmp", "title": "t", "why": "", "items": [_d], "bytes": 2048, "n": 1}]
        import tkinter as _tk
        cdl.vars = {"tmp": _tk.BooleanVar(value=True)}
        n_ = cdl.clean()
        assert n_ == 1 and not os.path.exists(_d), f"清理暫存：清了 {n_} 個（應該 1 個），資料夾還在：{os.path.exists(_d)}"
        _tf.remove(_d)
        pump(lambda: False, 0.3)
        cdl.destroy()
        dlg.save()
        from .core import settings as _S
        assert int(_S.load_settings().get("update_backups")) == 4, f"設定沒存進去：{_S.load_settings().get('update_backups')!r}"
        # 新增蝕刻紀錄（精靈）：填值 → 預覽 → 動畫不卡 → 寫入暫存的 CSV
        ep = app.pages["Etching"]
        app.segment.select("Etching")
        from .etching import store as _store
        local = ep.data.csv_path()
        n0 = len(_store.read_log(local)) if os.path.exists(local) else 0      # 寫入後表格會切到本機 CSV
        wz = ep.data.new_record()
        for k, v in dict(material="hBN", line_width="200", icp_power="100", rf_power="30", pressure="10",
                         steps="3x20", mat_before="80.1, 79.9, 80.3", mat_out="45.2, 45.8, 45.0",
                         marker_before="50.2 50.0", marker_out="53.1, 52.9", name="selftest").items():
            wz.vars[k].set(v)
        wz.vars["pressure_unit"].set("mTorr")
        wz.gas_vars[0][1].set("40")
        assert pump(lambda: wz.result is not None, 5), f"精靈沒有算出結果：{wz.small.cget('text')}"
        # d_SiO2 = 53.0 − 50.1 = 2.9；d = 80.1 + 2.9 − 45.333 = 37.667；t = 60
        _near(wz.result.r_mat, (80.1 + 2.9 - 136.0 / 3) / 60, 1e-6, "精靈算出的 r_hBN")
        assert "nm/s" in wz.big.cget("text"), f"精靈的大字沒有寫蝕刻率：{wz.big.cget('text')!r}"
        # v0.63 結果卡：一眼看到有沒有蝕穿；「計算方法與過程」可以打開 / 收起（記住），打開時排版不能被切掉
        card = wz.card.text()
        assert "沒蝕穿" in card and "還剩" in card and "r_SiO2" in card, card
        was_open = bool(app.state.get("etch_process_open", False))
        wz.set_process(False)
        _upd(root)
        assert not wz.proc.winfo_ismapped() and wz.proc_btn.cget("text").startswith("▸"), \
            f"「計算方法與過程」收不起來：顯示中 {wz.proc.winfo_ismapped()}、按鈕「{wz.proc_btn.cget('text')}」"
        assert wz.toggle_process() is True, "「計算方法與過程」按了沒有打開"
        pump(lambda: wz.proc.winfo_ismapped(), 5)             # v0.122：這時候視窗剛好被縮小的話，等它自己放回來
        assert wz.proc.winfo_ismapped() and app.state.get("etch_process_open") is True, \
            f"「計算方法與過程」沒有顯示：視窗 {root.state()} / 精靈 {wz.state()}、記住的 {app.state.get('etch_process_open')!r}"
        proc = wz.explain.get("1.0", "end")
        assert "① 用的量法" in proc and "④ 有沒有蝕穿" in proc and "max(0.5 nm, 2σ)" in proc, proc[:300]
        _audit_window(wz, "Etching 精靈（計算方法與過程打開）", root)
        wz.vars["mat_out"].set("1.0, 1.2")                 # 量到的比 SiO2 還低 → 蝕穿了，還往下吃
        assert pump(lambda: wz.result is not None and wz.result.through, 5), f"5 秒內沒有判定成蝕穿：{wz.card.text()!r}"
        card = wz.card.text()
        assert "已蝕穿" in card and "≥" in card and "又往下吃了" in card, card
        _audit_window(wz, "Etching 精靈（蝕穿）", root)
        clip = []                                          # v0.122：收更新時你可能正在複製貼上別的東西：不動真的剪貼簿，只看放進去的對不對
        wz.clipboard_clear, wz.clipboard_append = clip.clear, clip.append
        txt = wz.copy_result()                             # ⧉ 複製結果：結果卡 ＋ 計算方法與過程
        del wz.clipboard_clear, wz.clipboard_append
        assert txt and "有沒有蝕穿：⚠ 已蝕穿" in txt and "④ 有沒有蝕穿" in txt, f"複製的內容少了蝕穿那一段：{txt!r}"
        assert clip == [txt], f"複製到剪貼簿的和畫面上的不一樣：{clip!r}"
        wz.vars["mat_out"].set("45.2, 45.8, 45.0")
        assert pump(lambda: wz.result is not None and not wz.result.through, 5), f"5 秒內沒有改回沒蝕穿：{wz.card.text()!r}"
        wz.set_process(was_open)
        for i in range(7):
            wz.select_stage(i)
            _upd(root)
            _audit_window(wz, f"Etching 精靈（第 {i + 1} 段）", root)
        aw = wz.import_afm("mat_out")
        aw._no_ask = True                      # 不要跳出選檔視窗（雲端沒有人按）
        _audit_window(aw, "AFM 匯入", root)
        aw.destroy()
        wz.focus_field("mat_out")
        pump(lambda: False, 0.5)              # 讓切換頁面時排隊的重畫先做完，只量動畫本身
        import cProfile

        def measure_anim():
            frame = []
            slow = [0.0, None, 0]              # 最慢那一格：時間、當時在做什麼（cProfile）、第幾格
            wz.play_etch()
            t0 = last_t = time.perf_counter()
            while wz._anim is not None and time.perf_counter() - t0 < 15:
                pr = cProfile.Profile()
                pr.enable()
                _upd(root)
                pr.disable()
                now = time.perf_counter()
                frame.append(now - last_t)
                if frame[-1] > slow[0]:
                    slow[:] = [frame[-1], pr, len(frame)]
                last_t = now
                time.sleep(0.002)
            assert wz._anim is None, "蝕刻動畫沒有結束"
            return frame, slow
        frame, slow = measure_anim()
        if max(frame) * 1000 > 100 * perf_factor():
            # v0.63：偶爾整台電腦卡一下（雲端 Mac 最常見）→ 自動重量一次，兩次都超過才算沒過（門檻不變，和切換機台重量同一種做法）
            first = max(frame) * 1000
            pump(lambda: False, 0.5)
            f2, s2 = measure_anim()
            stats["anim_redo"] = (first, max(f2) * 1000)
            if max(f2) < max(frame):
                frame, slow = f2, s2
        sc_ = wz.canvas                                   # v0.59：重畫時一樣的字留著（Mac 建文字很慢），畫面不變
        ids1 = set(sc_.find_withtag("_txt"))
        sc_.redraw()
        ids2 = set(sc_.find_withtag("_txt"))
        assert ids1 and ids1 == ids2, f"示意圖重畫要沿用文字物件：{len(ids1)} → {len(ids2)}"
        assert len({sc_.itemcget(i, "text") for i in ids2}) >= 2, "示意圖上的字都變成一樣的"
        stats["anim_why"] = _slow_frame_why(slow, len(frame))
        wz.save()
        assert pump(lambda: ep.data.df is not None and len(ep.data.df) == n0 + 1
                    and ep.data.source_var.get() == "本機 CSV", 10), "新增的紀錄沒有出現在表格"
        last_row = ep.data.df.iloc[-1]
        assert last_row["Material"] == "hBN" and abs(last_row["Line width (nm)"] - 200) < 1e-9, last_row
        iid = str(int(last_row["#"]))                       # v0.63：紀錄表每一筆前面 ✓ 沒穿 / ⚠ 已穿
        assert pump(lambda: ep.data.tree.exists(iid), 5) and ep.data.tree.set(iid, "Etched through") == "✓", \
            ep.data.tree.item(iid, "values")
        stats["anim_gap"] = max(frame)
        if _LIGHT["on"]:                                  # v0.95 輕量：流暢度量完了，再跑排版檢查就結束（其他的以雲端為準）
            # v0.96：不先跑 AFM 那一項：排版檢查看到的是「AFM 頁還沒選檔」的樣子（整套測試看的是載入過檔案的樣子，兩種都有人看）。
            # v0.95.0 雲端第二輪就是這個狀態沒過（提示文字超出圖 4–6 px），v0.96 修掉了；這一步等於它的回歸測試
            stats["layout"] = _gui_layout(app, root, pump)
            stats.update(results=results, switch_ms=switch_ms, switch_total=stats["switch_total"], bg_gaps=bg_gaps,
                         timings=list(app.timings), fixed_ok=fixed_ok)
            app.close()
            return
        _gui_03(app, root, pump, ep)
        _gui_samples(app, root, pump)
        _gui_sheet(app, root, pump)
        stats["flake"] = _gui_flake(app, root, pump)
        stats["afm"] = _gui_afm(app, root, pump)
        stats["layout"] = _gui_layout(app, root, pump)
        _gui_samples_left_fit(app, root, pump)
        _gui_samples_mid_fit(app, root, pump)
        _gui_stall(app, root, pump)
        _gui_guide(app, root, pump)
        _gui_drafts(app, root, pump)
        _gui_dialog_tours(app, root, pump)
        _gui_flake_align_tour(app, root, pump)
        _gui_file_hints(app, root, pump)
        _gui_wheel(app, root, pump)
        _gui_help_nav(app, root, pump)
        _gui_recent(app, root, pump)
        _gui_card_tours(app, root, pump)
        _gui_v0140(app, root, pump)
        _gui_ai_link(app, root, pump)
        _gui_notes(app, root, pump)
        _gui_v0170(app, root, pump)
        _gui_v0180(app, root, pump)
        _gui_v0190(app, root, pump)
        _gui_v0200(app, root, pump)
        _gui_v0250(app, root, pump)
        _gui_v0270(app, root, pump)
        _gui_v0280(app, root, pump)
        _gui_v0290(app, root, pump)
        _gui_v0300(app, root, pump)
        _gui_v0310(app, root, pump)
        _gui_v0320(app, root, pump)
        _gui_v0330(app, root, pump)
        _gui_v0340(app, root, pump)
        _gui_v0350(app, root, pump)
        _gui_rawview(app, root, pump)
        _gui_warm(app, root, pump)
        _gui_startup_trace(app, root, pump)
        _gui_hidpi(app, root, pump)
        _gui_cjk_wrap(app, root, pump)
        _gui_stuck_diag(app, root, pump)
        _gui_v0540(app, root, pump)
        _gui_v0630(app, root, pump)
        _gui_v0640(app, root, pump)
        _gui_v0670_aux(app, root, pump)
        _gui_v0680(app, root, pump)
        _gui_v0720(app, root, pump)
        _gui_v0730(app, root, pump)
        _gui_v0740(app, root, pump)
        _gui_v0640_flakewin(app, root, pump)
        _gui_v0640_filehead(app, root, pump)
        _gui_v0970(app, root, pump)
        _gui_v0990(app, root, pump)
        _gui_v1000(app, root, pump)
        _gui_v1050(app, root, pump)
        _gui_v1060(app, root, pump)
        _gui_v1070(app, root, pump)
        _gui_v1080(app, root, pump)
        _gui_v1110(app, root, pump)
        _gui_v1120(app, root, pump)
        _gui_v1140(app, root, pump)
        _gui_v1150(app, root, pump)
        _gui_v1160(app, root, pump)
        _gui_v1170(app, root, pump)
        _gui_v1180(app, root, pump)
        _gui_v1190(app, root, pump)
        _gui_v1200(app, root, pump)
        _gui_v1210(app, root, pump)
        _gui_v1220(app, root, pump)
        _gui_v1230(app, root, pump)
        _gui_v1240(app, root, pump)
        _gui_v1260(app, root, pump)
        _gui_v1040(app, root, pump)
        _gui_v1030(app, root, pump)
        _gui_v1010(app, root, pump)
        _gui_v1020(app, root, pump)
        _gui_help_refs(app, root, pump)
        _gui_fail_shot(app, root, pump)
        stats.update(results=results, switch_ms=switch_ms, switch_total=stats["switch_total"], bg_gaps=bg_gaps,
                     timings=list(app.timings), fixed_ok=fixed_ok)
        app.close()

    rep.on_fail = lambda name, e: _shot_windows(root, f"{name}：{why_failed(e)}")
    rep.root_for_state = root
    try:
        ok = rep.check("軟體視窗：每台機台、每個功能實際畫一次", lambda: (go(), f"{len(stats['results'])} 個功能")[1])
    finally:
        rep.on_fail = None
    if not ok:
        try:
            root.destroy()
        except Exception:
            pass
        return
    def layout():
        bad = list(stats.get("layout") or [])
        for b in _LAYOUT_EXTRA:
            if b not in bad:
                bad.append(b)
        if bad:
            raise AssertionError(f"{len(bad)} 個地方被切掉或超出視窗：\n      " + "\n      ".join(bad[:40]))
        return "小視窗與大視窗：每一頁、每個對話框都沒有被切掉"
    if not rep.check("排版：文字、按鈕沒有被切掉，超出的內容可以捲動", layout):
        rep.fail_info[-1]["gui"] = sorted(_FAIL_SRC)              # 哪些測試找到被切掉的（下次先重跑）

    def tipcheck():
        if _TIP_MISSING:
            raise AssertionError(f"{len(_TIP_MISSING)} 個按鈕沒有說明（在 magic/gui/guide.py 的 TIPS 加一行）：\n      " +
                                 "\n      ".join(_TIP_MISSING[:40]))
        return "每一頁、每個對話框的按鈕滑鼠停上去都有說明"
    if _LIGHT["on"]:
        pass                                             # 輕量：沒有逐頁檢查按鈕說明（雲端有），不列這一項，免得看起來像檢查過
    elif not rep.check("提示：每個按鈕都有說明", tipcheck):
        rep.fail_info[-1]["gui"] = sorted(_FAIL_SRC)
    sw = sorted(stats["switch_ms"])
    worst_draw = max(t[3] for t in stats["timings"]) if stats["timings"] else 0
    max_gap = stats["bg_gaps"][-1] if stats["bg_gaps"] else 0

    k = perf_factor()
    lim_sw, lim_bg, lim_anim = 150 * k, 600 * k, 100 * k
    if _cloud_win():
        # v0.117：這一項雲端 Windows 不放寬。v0.114.0 第一次推的（+40%）、v0.115.0（280 → 1170 ms）雲端都是「全過」，收更新才會擋下來；
        # 雲端 Windows 平常 180～440 ms，600 ms 綽綽有餘。
        lim_bg = 600
    busy_f, busy_ref = 1.0, None
    if _PERF_BASE.get("dir") is not None and k == 1.0 and not os.environ.get("GITHUB_ACTIONS"):
        try:                                             # v0.80：你電腦這次本身比較慢 → 切換門檻照比例換算（最多 1.5 倍）
            import json as _json

            from .core import perfhist
            with open(os.path.join(os.path.dirname(__file__), "perf_baseline.json"), encoding="utf-8") as f_:
                seed_ = _json.load(f_).get("user_bench_ms")
            busy_f, busy_ref = perfhist.busy_factor(stats.get("bench"), _PERF_BASE["dir"], seed_)
        except Exception:
            busy_f, busy_ref = 1.0, None
        lim_sw *= busy_f
        try:                                             # v0.90：摘要第一行要講「電腦這次慢幾倍」
            if busy_ref and stats.get("bench"):
                stats["pc_ratio"], stats["pc_usual"] = float(stats["bench"]) / float(busy_ref), float(busy_ref)
        except (TypeError, ValueError, ZeroDivisionError):
            pass

    def moves_ms():
        return list(zip(stats.get("switch_moves") or [], stats["switch_ms"]))

    def perf():
        rep.perf = {"switch_med": sw[len(sw) // 2], "switch_max": sw[-1], "bg_gap": max_gap * 1000,
                    "draw_max": worst_draw * 1000, "anim_max": stats.get("anim_gap", 0) * 1000}
        rep.perf_why = {"anim_max": stats.get("anim_why", "")}
        rep.log(f"    切換時間（ms）：{', '.join(f'{v:.0f}' for v in stats['switch_ms'])}")
        raw = stats.get("switch_raw") or []
        redo = [(r, v) for r, v in zip(raw, stats["switch_ms"]) if abs(r - v) > 0.5]
        if redo:
            rep.log("    （偶發變慢的那幾次已重量：" + "、".join(f"{r:.0f} → {v:.0f}" for r, v in redo) + " ms）")
        busy = stats.get("busy") or []
        if busy and max(busy) > 0.35:
            rep.log(f"    （重量時電腦的 CPU 最忙 {max(busy) * 100:.0f}%：有別的程式在跑，數字可能偏慢）")
        if stats.get("panes"):
            rep.log(f"    每一欄重新顯示（ms / 顯示中的元件數；視窗 {stats.get('screen', '')}）：")
            for key, cells in stats["panes"].items():
                rep.log(f"      {key:8s} " + "　".join(f"{n} {t:.0f} ms / {c} 個"
                                                     for n, (t, c) in zip(("左", "中", "右"), cells)))
            for ln in widget_rank(stats["panes"]):
                rep.log(ln)
        if stats.get("anim_redo"):
            a_, b_ = stats["anim_redo"]
            rep.log(f"    （蝕刻動畫第一次最長一格 {a_:.0f} ms 超過門檻，自動重量一次：{b_:.0f} ms；兩次都超過才算沒過）")
        if stats.get("flake_parts"):
            rep.log("    Flake 細分（重新顯示要多久；找出切到 Flake 最慢的是哪一塊）：")
            for ln in stats["flake_parts"]:
                rep.log(f"      {ln}")
        for key_, lines_ in stats.get("switch_prof") or []:
            rep.log(f"    切到 {key_} 最花時間的地方（三次合計）：" if key_ else "    切換的分析：")
            for ln in lines_:
                rep.log(f"      {ln}")
        if stats.get("bench"):
            parts_ = " / ".join(f"{b_:.1f}" for b_ in (stats.get("bench_parts") or ()) if b_)
            rep.log(f"    速度基準：{stats['bench']:.1f} ms（固定的 100 個元件顯示一次，切換前後各量一次：{parts_}；"
                    f"用來把雲端的數字換算成你電腦的速度）")
            rep.perf["bench"] = stats["bench"]
            if busy_f > 1.0:
                rep.log(f"    ⚠ 這次電腦本身比較慢（速度基準 {stats['bench']:.0f} ms，不忙的時候 {busy_ref:.0f} ms）：切換門檻照比例換算 "
                        f"150 × {busy_f:.2f} = {lim_sw:.0f} ms（最多 1.5 倍；頁面變重不會改變速度基準，程式變慢照樣會擋）")
            elif busy_ref:
                rep.log(f"    這台電腦不忙時的速度基準 {busy_ref:.0f} ms：這次差不多，切換門檻照舊 {lim_sw:.0f} ms")
        meds_ = page_medians(moves_ms())
        if getattr(_CUR.get("app"), "flake_win", None) is not None:   # v0.64：Flake 在自己的視窗：「拉到前面」另外寫
            fl_ = [v_ for (a_, b_), v_ in moves_ms() if b_ == "Flake"]
            meds_ = [(k_, v_) for k_, v_ in meds_ if k_ != "Flake"]
            if fl_:
                fl_ = sorted(fl_)
                rep.log(f"    Flake 拉到前面：{fl_[len(fl_) // 2]:.0f} ms（最慢 {fl_[-1]:.0f} ms；Flake 在自己的視窗，"
                        f"不算主視窗切頁）")
                rep.perf["flake_raise"] = fl_[len(fl_) // 2]
        if meds_:                                            # v0.64：各頁切換的中位數（和雲端逐頁對照、校正換算倍數）
            rep.log("    各頁切換中位數：" + "、".join(f"{k_} {v_:.0f}" for k_, v_ in meds_) + " ms")
        if k != 1:
            rep.log(f"    （雲端測試機：切換、動畫的門檻放寬 {k:g} 倍，真正的門檻在你電腦上的 publish / 收更新 檢查；背景計算時的停頓在 Windows 上不放寬）")
            if sys.platform.startswith("win"):          # v0.64：雲端 Windows 的數字換算成你電腦的速度（只提醒）
                ratio, why = user_pc_ratio(stats.get("bench"))
                est_ = user_pc_estimate(moves_ms(), stats.get("panes"), ratio=ratio, why=why)
                cloud_warning(est_)
                for ln in est_:
                    rep.log(ln)
        rep.perf_hint = _perf_hint(stats, moves_ms(), lim_sw, max_gap * 1000, lim_bg, lim_anim)   # v0.59：摘要直接寫
        budget = load_widget_budget()                        # v0.64：每頁元件數上限（雲端擋：任何改動讓某頁變重就不能推）
        over, lower = widget_budget_check(stats.get("panes"), budget)
        if budget:
            rep.log("    元件數上限（magic/perf_budget.json）：" + "、".join(
                f"{k_} {sum(int(c) for _t, c in (stats.get('panes') or {}).get(k_, []))}/{v_}" for k_, v_ in budget.items()))
        for k_, n_, b_ in lower:
            rep.log(f"    ↓ {k_} 現在 {n_} 個，上限 {b_}：可以把 perf_budget.json 的上限降到 {n_}")
        if not stats.get("foreground", True):
            rep.log("    （量切換時沒辦法把視窗放到最前面：數字可能偏慢）")
        pw_ = power_info()
        if pw_:
            rep.log(f"    這台電腦現在：{pw_}（速度基準 {stats.get('bench') or 0:.0f} ms；不同天差很多時對照這一行）")
        if stats.get("cpu_busy") is not None:
            rep.log(f"    量之前別的程式佔了約 {stats['cpu_busy']:.1f} 顆 CPU"
                    + ("　⚠ 電腦在忙，數字可能偏慢" if stats["cpu_busy"] > CPU_QUIET else "（電腦不忙）"))
        if over and os.environ.get("GITHUB_ACTIONS") and sys.platform.startswith("win"):   # 和你的電腦同一種（Windows）的數字
            raise AssertionError("元件數超過上限（切頁會變慢）：" + "、".join(f"{k_} {n_} 個（上限 {b_}）" for k_, n_, b_ in over))
        others = stats.get("other_recv") or other_receives()
        if others:                                           # v0.64：量的時候別的軟體也在收更新（測試吃滿 CPU）
            rep.log("    ⚠ 量的時候 " + "、".join(n for n, _d in others) + " 也在收更新：數字會慢好幾倍，"
                    "等它收完再收一次這個（一次收一個軟體）")
        if sw[-1] > lim_sw:
            tail = ("；量的時候 " + "、".join(n for n, _d in others) + " 也在收更新，等它收完再收一次") if others else ""
            if stats.get("remeasure"):
                tail += "。已經等電腦快一點、整段重量過一次，還是超過"
            if stats.get("pc_slow"):                             # v0.88：分清楚「電腦太慢」和「程式變慢」
                tail += (f"。電腦這次比平常慢 {stats['pc_slow']:.1f} 倍，等了 {_mins(stats.get('pc_wait') or PC_SLOW_WAIT_S)}也沒恢復："
                         f"多半不是程式的問題，重新開機後再收一次")
            raise AssertionError(f"切換機台最慢 {sw[-1]:.0f} ms（> {lim_sw:.0f} ms）{tail}")
        if max_gap * 1000 > lim_bg:
            raise AssertionError(f"背景計算時畫面最多卡住 {max_gap * 1000:.0f} ms（> {lim_bg:.0f} ms）")
        if stats.get("anim_gap", 0) * 1000 > lim_anim:
            raise AssertionError(f"蝕刻動畫最多卡住 {stats['anim_gap'] * 1000:.0f} ms（> {lim_anim:.0f} ms）"
                                 f"\n      {stats.get('anim_why', '')}")
        if not stats["fixed_ok"]:
            raise AssertionError("固定大小時圖被壓縮或沒有出現捲軸")
        return (f"切換機台 中位數 {sw[len(sw) // 2]:.1f} ms、最慢 {sw[-1]:.1f} ms；"
                f"背景計算時畫面最長停頓 {max_gap * 1000:.0f} ms；單張圖最久繪製 {worst_draw * 1000:.0f} ms；"
                f"蝕刻動畫最長一格 {stats.get('anim_gap', 0) * 1000:.0f} ms"
                + (f"\n      {stats.get('anim_why', '')}" if stats.get("anim_gap", 0) > 0.05 else ""))
    rep.check("介面流暢度", perf)


class _Ev:
    def __init__(self, x, y, button=1):
        self.x, self.y, self.button = x, y, button
        self.inaxes = self.xdata = self.ydata = None


def _texts(w):
    out = []
    try:
        t = w.cget("text")
        if t:
            out.append(str(t))
    except Exception:
        pass
    for c in w.winfo_children():
        out += _texts(c)
    return out


def _bg():
    """v0.53：背景模式（收更新、發佈時預設）：測試視窗放在你正在用的視窗後面，不搶畫面、不放到最上層。"""
    return os.environ.get("MAGIC_SELFTEST_BG") == "1"


def _raise_for_check(root, on=True):
    """檢查「畫面上看到什麼」時把軟體視窗放到最上層（執行測試的命令列視窗常常蓋在上面）。
    背景模式：只放到這個軟體自己的主視窗上面（不蓋住你正在用的程式）；被蓋住時那幾個螢幕位置的測試會自己跳過。"""
    try:
        if _bg():
            if on:
                main = getattr(_CUR.get("app"), "root", None)
                if main is not None and main is not root:
                    root.lift(main)
            _upd(root)
            return
        root.attributes("-topmost", bool(on))
        if on:
            root.lift()
        _upd(root)
    except Exception:
        pass


def _cpu_busy(dt=0.25):
    """整台電腦的 CPU 有多忙（0～1；Windows 用 GetSystemTimes，其他系統用 load average；不知道 = None）。"""
    try:
        if sys.platform.startswith("win"):
            import ctypes
            from ctypes import wintypes

            def times():
                i, k, u = wintypes.FILETIME(), wintypes.FILETIME(), wintypes.FILETIME()
                if not ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(i), ctypes.byref(k), ctypes.byref(u)):
                    return None
                f = lambda t: (t.dwHighDateTime << 32) | t.dwLowDateTime      # noqa: E731
                return f(i), f(k), f(u)
            a = times()
            time.sleep(dt)
            b = times()
            if a is None or b is None:
                return None
            idle, kern, user = (b[j] - a[j] for j in range(3))
            tot = kern + user                                  # kernel 時間包含 idle
            return None if tot <= 0 else max(0.0, min(1.0, 1 - idle / tot))
        if hasattr(os, "getloadavg"):
            return min(1.0, os.getloadavg()[0] / max(1, os.cpu_count() or 1))
    except Exception:
        return None
    return None


def _wait_idle(limit=0.35, max_wait=4.0):
    """電腦很忙（你正在用別的程式）時，等一下再量（最多 max_wait 秒）。→ 最後量到的忙碌程度。"""
    end = time.time() + max_wait
    busy = _cpu_busy()
    while busy is not None and busy > limit and time.time() < end:
        time.sleep(0.4)
        busy = _cpu_busy()
    return busy


def _flake_win(root):
    app = _CUR.get("app")
    fw = getattr(app, "flake_win", None) if app is not None else None
    try:
        return fw if fw is not None and fw.winfo_exists() and fw.winfo_toplevel() is not root else None
    except Exception:
        return None


def _geo(root, size):
    """改主視窗大小；v0.64 起 Flake 定位在自己的視窗，一起改成一樣大（最小視窗、125%、150% 的版面檢查也包含 Flake）。"""
    root.geometry(size)
    fw = _flake_win(root)
    if fw is not None:
        try:
            fw.geometry(size)
        except Exception:
            pass


def _minsize(root, *wh):
    root.minsize(*wh)
    fw = _flake_win(root)
    if fw is not None:
        try:
            fw.minsize(*wh)
        except Exception:
            pass


def _shown_at(root, f):
    """f 中間（只算螢幕上看得到的部分）那一點，畫面上看到的是哪個元件。

    那一點被別的程式（例如執行測試的命令列）蓋住、或在螢幕外面時，winfo_containing 會是 None：
    改用 Tk 自己的疊放順序判斷，只看這個軟體自己的元件有沒有蓋住 f。"""
    x0, y0 = f.winfo_rootx(), f.winfo_rooty()
    x1, y1 = x0 + f.winfo_width(), y0 + f.winfo_height()
    sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
    vx0, vy0, vx1, vy1 = max(x0, 0), max(y0, 0), min(x1, sw), min(y1, sh)
    if vx1 - vx0 > 4 and vy1 - vy0 > 4:
        x, y = (vx0 + vx1) // 2, (vy0 + vy1) // 2
    else:
        x, y = (x0 + x1) // 2, (y0 + y1) // 2
    w = root.winfo_containing(x, y)
    if w is not None:
        return w
    cover = _covering(f, x, y)
    return f if cover is None else cover


def _covering(f, x, y):
    """這個軟體裡蓋在 f 上面（疊放順序比較高、而且包含 (x, y)）的元件；沒有就是 None。"""
    import tkinter as tk
    def inside(w):
        try:
            if not w.winfo_ismapped():
                return False
            wx, wy = w.winfo_rootx(), w.winfo_rooty()
            return wx <= x < wx + w.winfo_width() and wy <= y < wy + w.winfo_height()
        except Exception:
            return False
    cur = f
    while getattr(cur, "master", None) is not None:
        parent = cur.master
        kids = parent.winfo_children()                     # Tk：由下往上的疊放順序
        if cur in kids:
            for s in kids[kids.index(cur) + 1:]:
                if s.winfo_class() in ("Toplevel", "Menu") or isinstance(s, tk.Toplevel):
                    continue
                if inside(s):
                    return s
        cur = parent
    return None


_LAYOUT_EXTRA = []          # 其他小視窗（Etching 精靈、Raman 編修、AFM 匯入、峰標註）的排版問題
_TIP_MISSING = []           # 沒有說明的按鈕（滑鼠停上去什麼都沒有）


def _missing_tips(container, name):
    """container 裡每個有字的按鈕都要有說明（guide.TIPS 或 Tooltip）。"""
    from .gui import tips
    out = []
    for w in tips.walk(container):
        try:
            if w.winfo_class() not in ("TButton", "Button"):
                continue
        except Exception:
            continue
        label = tips.label_of(w).strip()
        if not label:
            continue
        if not tips.has_tip(w):
            out.append(f"{name}：「{label}」（{'、'.join(tips.scopes_of(w)[:3])}）")
    if out:
        src = _caller_gui()
        if src:
            _FAIL_SRC.add(src)
    for m in out:
        if m not in _TIP_MISSING:
            _TIP_MISSING.append(m)
    return out



def _tknum(v, default=0.0):
    from .gui.widgets import tknum
    return tknum(v, default)

def _clip_diag(w):
    """被切掉的時候多寫一點線索（v0.52：在 magic/yeep_core/layoutcheck.py）。"""
    from .yeep_core import layoutcheck as LC
    return LC.clip_diag(w)


def _wait_fit_fuse(win, root, limit=1.5):
    """fit_label 的保險絲（一秒內重排太多次先不排、過 0.45 秒再排）還沒重排完的話，等到排完（最多 limit 秒）。"""
    from .gui import tips as _tp
    t_end = time.perf_counter() + limit
    while time.perf_counter() < t_end:
        try:
            pend = any(getattr(w, "_fit_retry", False) for w in _tp.walk(win))
        except Exception:
            return
        if not pend:
            return
        time.sleep(0.03)
        _upd(root)


def _audit_window(win, name, root):
    """小視窗的排版：原本大小、縮到最小的大小，各看一次。"""
    try:
        _upd(root)
        _LAYOUT_EXTRA.extend(_layout_audit(win, name))
        _missing_tips(win, name)
        mw, mh = win.minsize()
        if mw > 1 and mh > 1:
            geo = win.geometry()
            win.geometry(f"{mw}x{mh}")
            _upd(root)
            _wait_fit_fuse(win, root)                      # 會換行的字的保險絲斷了：等它自己重排完再看（和主視窗一樣）
            _LAYOUT_EXTRA.extend(_layout_audit(win, f"{name}（縮到最小 {mw}×{mh}）"))
            win.geometry(geo)
            _upd(root)
    except Exception as e:
        _LAYOUT_EXTRA.append(f"{name}：排版檢查失敗 {e}")


_SWEEP_TIMES = []          # v0.44：每個按鈕按下去主執行緒停了多久 [(哪裡, 按鈕, ms)]
_SWEPT_DIALOGS = set()     # v0.44：小視窗裡的按鈕按過的（同一種小視窗只按一輪）
_DIALOG_SKIP = ("關閉", "取消", "✕", "完成", "帶我", "KLayout", "收更新")


def _sweep_buttons(app, root, pump, name, find, after=None, skip=(), wait=None, limit=30.0, dialogs=False):
    """v0.36：把 find() 找到的每個有字的按鈕都實際按一次（照文字找：按了之後介面可能重建，每次重新找）。
    開檔 / 選資料夾 / 存檔 / 問是不是 / 輸入框 / 開瀏覽器、資料夾都先換成「取消」；按完等背景工作做完、關掉跳出來的小視窗、
    呼叫 after()（例如取消模式、把設計檔放回去）。按鈕的程式出錯（Tk callback 的例外）都記下來，最後一起報。
    dialogs=True（v0.44）：按了跳出小視窗 → 小視窗裡的每個按鈕、勾選框也按一次（勾選框按兩次 = 放回原樣）。
    每次按下去主執行緒停多久記在 _SWEEP_TIMES。→ 按了哪些按鈕。"""
    import tkinter as tk
    import webbrowser
    from tkinter import colorchooser, filedialog, messagebox, simpledialog
    from .gui import filehints as FH
    from .gui import tips
    errs, pressed, cur = [], [], [None]
    labels = []
    known = {}                                           # v0.62：文字 → 按鈕（還在、字沒變就直接用，不用每按一下都重找整頁）
    for w in find():
        lab = tips.label_of(w).strip()
        if lab and lab not in labels:
            labels.append(lab)
            known[lab] = w

    def find_one(lab):
        w0 = known.get(lab)
        try:
            if w0 is not None and w0.winfo_exists() and w0.winfo_ismapped() and tips.label_of(w0).strip() == lab:
                return w0
        except tk.TclError:
            pass
        w1 = next((b for b in find() if tips.label_of(b).strip() == lab), None)
        if w1 is not None:
            known[lab] = w1
        return w1
    futs = []
    patches = [
        (filedialog, "askopenfilename", lambda *a, **k: ""), (filedialog, "askopenfilenames", lambda *a, **k: ()),
        (filedialog, "askdirectory", lambda *a, **k: ""), (filedialog, "asksaveasfilename", lambda *a, **k: ""),
        (FH, "ask_open", lambda *a, **k: () if k.get("multiple", True) else ""),
        (FH, "ask_dir", lambda *a, **k: ""), (FH, "ask_save", lambda *a, **k: ""),
        (messagebox, "askyesno", lambda *a, **k: False), (messagebox, "askokcancel", lambda *a, **k: False),
        (messagebox, "askyesnocancel", lambda *a, **k: None), (messagebox, "askquestion", lambda *a, **k: "no"),
        (messagebox, "showinfo", lambda *a, **k: "ok"), (messagebox, "showwarning", lambda *a, **k: "ok"),
        (messagebox, "showerror", lambda *a, **k: "ok"),
        (simpledialog, "askstring", lambda *a, **k: None), (simpledialog, "askfloat", lambda *a, **k: None),
        (simpledialog, "askinteger", lambda *a, **k: None), (colorchooser, "askcolor", lambda *a, **k: (None, None)),
        (webbrowser, "open", lambda *a, **k: True), (app, "open_folder", lambda *a, **k: None),
        (app, "open_path", lambda *a, **k: None),
        (app, "place_side_by_side", lambda *a, **k: None),     # v0.64：⇆ 並排會搬主視窗，按鈕巡一遍時不要真的搬
        # 下拉選單（◷ 最近…）：Windows 的 tk_popup 會停住等人按 → 不彈出來
        (tk.Menu, "tk_popup", lambda self, *a, **k: None), (tk.Menu, "post", lambda self, *a, **k: None),
        # v0.44：小視窗裡的按鈕再開一個要等人回答的小視窗（wait_window）→ 不等（當成取消）
        (tk.Misc, "wait_window", lambda self, w=None: None),
    ]
    real_submit = app.submit
    patches.append((app, "submit", lambda fn: (futs.append(real_submit(fn)), futs[-1])[1]))
    saved = [(o, n, getattr(o, n)) for o, n, _ in patches if hasattr(o, n)]
    import copy as _copy
    try:
        state0 = _copy.deepcopy(app.state)                # 按完把「用過的功能」、最近清單…放回去（不影響後面的測試）
    except Exception:                                    # noqa: BLE001
        state0 = None
    old_cb = root.report_callback_exception

    def collect(exc, val, tb):
        errs.append((cur[0], "".join(traceback.format_exception(exc, val, tb))))
    root.report_callback_exception = collect
    for o, n, f in patches:
        setattr(o, n, f)

    def idle():
        return (all(f.done() for f in futs) and app.queue.empty() and not any(p.busy for p in app.pages.values())
                and (wait is None or wait()))

    def press(w, where, lab):
        """按一下（勾選框按兩下放回去）；→ 主執行緒停了幾 ms。"""
        t0 = time.perf_counter()
        try:
            w.invoke()
        except Exception:                                # noqa: BLE001
            errs.append((lab, traceback.format_exc()))
        ms = (time.perf_counter() - t0) * 1000
        _SWEEP_TIMES.append((where, lab, ms))
        pump(idle, limit)
        _upd(root)                                       # v0.62：原本固定等 30 ms（按 300 多下 = 10 秒）；畫面好了就往下
        try:
            if w.winfo_exists() and "Checkbutton" in w.winfo_class():
                w.invoke()
                pump(idle, limit)
        except Exception:                                # noqa: BLE001
            errs.append((f"{lab}（再按一次放回去）", traceback.format_exc()))
        return ms

    def tops_now():
        return {str(t) for t in root.winfo_children() if isinstance(t, tk.Toplevel)}

    def sweep_top(t):
        """小視窗裡每個有字的按鈕、勾選框都按一次（同一種小視窗只按一輪）。"""
        try:
            kind = f"{type(t).__name__}｜{t.title()}"
        except tk.TclError:
            return
        if kind in _SWEPT_DIALOGS:
            return
        _SWEPT_DIALOGS.add(kind)

        def kids():
            try:
                return [w for w in tips.walk(t) if w.winfo_class() in
                        ("TButton", "Button", "TCheckbutton", "Checkbutton") and tips.label_of(w).strip()]
            except tk.TclError:
                return []
        labs = []
        for w in kids():
            lab = tips.label_of(w).strip()
            if lab not in labs and not any(k in lab for k in _DIALOG_SKIP + tuple(skip)):
                labs.append(lab)
        for lab in labs:
            try:
                if not t.winfo_exists():
                    break
            except tk.TclError:
                break
            w = next((b for b in kids() if tips.label_of(b).strip() == lab), None)
            if w is None:
                continue
            try:
                st = w.state() if w.winfo_class().startswith("T") else ()
                if "disabled" in st or (not w.winfo_class().startswith("T") and str(w.cget("state")) == "disabled"):
                    continue
            except tk.TclError:
                continue
            before = tops_now()
            cur[0] = f"{kind} › {lab}"
            press(w, kind, lab)
            for t2 in root.winfo_children():             # 小視窗裡又開的小視窗：關掉
                if isinstance(t2, tk.Toplevel) and str(t2) not in before and t2 is not t:
                    try:
                        t2.destroy()
                    except tk.TclError:
                        pass
            pressed.append(cur[0])
    try:
        for lab in labels:
            if any(k in lab for k in skip):
                continue
            w = find_one(lab)
            if w is None:
                continue
            try:
                if not w.winfo_exists():
                    continue
                if w.winfo_class() == "TButton" and w.instate(["disabled"]):
                    continue
                if w.winfo_class() == "Button" and str(w.cget("state")) == "disabled":
                    continue
            except tk.TclError:
                continue
            tops0 = {str(t) for t in root.winfo_children() if isinstance(t, tk.Toplevel)}
            cur[0] = lab
            press(w, name, lab)                              # 按完等背景工作（找 flake、繞線…）做完、結果回到畫面
            pressed.append(lab)
            if dialogs:
                for t in list(root.winfo_children()):
                    if isinstance(t, tk.Toplevel) and str(t) not in tops0:
                        _upd(root)
                        sweep_top(t)
            for t in root.winfo_children():
                if isinstance(t, tk.Toplevel) and str(t) not in tops0:
                    try:
                        t.destroy()
                    except tk.TclError:
                        pass
            if after is not None:
                try:
                    after()
                except Exception:                            # noqa: BLE001
                    errs.append((f"{lab}（按完整理時）", traceback.format_exc()))
    finally:
        for o, n, f in saved:
            setattr(o, n, f)
        root.report_callback_exception = old_cb
        if state0 is not None:
            app.state.clear()
            app.state.update(state0)
    if errs:
        msg = "\n".join(f"按「{lab}」出錯：{tb.strip().splitlines()[-1]}\n{tb}" for lab, tb in errs[:6])
        raise AssertionError(f"{name}：{len(errs)} 個按鈕一按就出錯（共按了 {len(pressed)} 個）\n{msg}")
    return pressed


def _in_scroll(w):
    from .yeep_core import layoutcheck as LC
    return LC.in_scroll(w)


def _layout_audit(widget, where=""):
    """找出被切掉的文字 / 按鈕、超出視窗的元件（v0.52：檢查本身在 magic/yeep_core/layoutcheck.py）。
    回傳 ["位置：說明", …]；找到的話截一張畫面（紅框標出來）、記下是哪個測試找到的。"""
    from .yeep_core import layoutcheck as LC
    out, rects = LC.audit(widget, where)
    o2, r2 = _side_clipped(widget, where)
    t0 = time.perf_counter()
    while o2 and time.perf_counter() - t0 < 2.0:             # 剛改大小：長文字晚一點點才照新的寬度換行（auto_wrap）。等一下再看，真的切掉的還是會在
        try:
            widget.update()
        except Exception:                                    # noqa: BLE001（視窗關了）
            break
        time.sleep(0.02)
        o2, r2 = _side_clipped(widget, where)
    out, rects = out + o2, rects + r2
    if out:
        src = _caller_gui()
        if src:
            _FAIL_SRC.add(src)
        _fail_shot(widget, out[0] + (f"（等 {len(out)} 處）" if len(out) > 1 else ""), rects)
    return out


def _side_clipped(widget, where=""):
    """v0.119：只能上下捲的區塊（ScrollFrame）裡，右邊被切掉的字、按鈕、輸入框。
    共用的檢查（layoutcheck）把「在捲動區塊裡」的都當成捲得到，但左右捲不到：⚙ 樣品設定的說明、輸入框右邊一直被切掉都沒發現。"""
    from .gui.widgets import ScrollFrame
    from .yeep_core.layoutcheck import TEXTY
    out, rects = [], []

    def walk(w, edge):
        try:
            if not w.winfo_ismapped():
                return
            if isinstance(w, ScrollFrame):
                e = w.canvas.winfo_rootx() + w.canvas.winfo_width()
                edge = e if edge is None else min(edge, e)
            cls = w.winfo_class()
            if edge is not None and (cls in TEXTY or cls in ("TEntry", "TCombobox", "Entry", "Text")):
                x, ww = w.winfo_rootx(), w.winfo_width()
                if ww > 1 and x + ww > edge + 3:
                    try:
                        t = str(w.cget("text") or "")
                    except Exception:                        # noqa: BLE001（輸入框沒有 text）
                        t = ""
                    if t.strip() or cls not in TEXTY:
                        t = t.replace("\n", " ")[:24] or "輸入框"
                        out.append(f"{where}：「{t}」右邊被切掉（超出捲動區塊 {x + ww - edge}，左右不能捲）")
                        rects.append((x, w.winfo_rooty(), max(ww, 1), max(w.winfo_height(), 1)))
            for c in w.winfo_children():
                walk(c, edge)
        except Exception:                                    # noqa: BLE001
            pass
    walk(widget, None)
    return out, rects


def _figure_problem(out, canvas):
    """圖的檢查找到問題：記下是哪個測試、截一張當時的畫面（紅框是那張圖）。"""
    src = _caller_gui()
    if src:
        _FAIL_SRC.add(src)
    try:
        w = canvas.get_tk_widget()
        _fail_shot(w, out[0], [(w.winfo_rootx(), w.winfo_rooty(), max(w.winfo_width(), 1), max(w.winfo_height(), 1))])
    except Exception:
        pass


def _figure_fits(canvas, where, quiet=False):
    """matplotlib 的圖和畫布一樣大（不然右邊、下面會被切掉）。"""
    out = []
    try:
        w = canvas.get_tk_widget()
        if not w.winfo_ismapped():
            return []
        try:
            fw, fh = canvas.get_width_height(physical=True)
        except TypeError:
            fw, fh = (int(v) for v in canvas.figure.bbox.size)
        ww, wh = w.winfo_width(), w.winfo_height()
        if ww > 20 and (abs(fw - ww) > 2 or abs(fh - wh) > 2):
            out.append(f"{where}：圖 {fw}×{fh} 和畫布 {ww}×{wh} 不一樣大（右邊、下面會被切掉）")
    except Exception:
        pass
    if out and not quiet:
        _figure_problem(out, canvas)
    return out


def _axes_inside(canvas, where):
    """每個子圖（含刻度、標籤、色條）都在圖裡面，沒有跑出去被切掉。"""
    out = []
    try:
        w = canvas.get_tk_widget()
        if not w.winfo_ismapped():
            return []
        fig = canvas.figure
        W, H = fig.bbox.width, fig.bbox.height
        r = canvas.get_renderer()
        for i, ax in enumerate(fig.axes):
            if not ax.get_visible():
                continue
            bb = ax.get_tightbbox(r)
            if bb is None:
                continue
            tol = 3
            if bb.x0 < -tol or bb.y0 < -tol or bb.x1 > W + tol or bb.y1 > H + tol:
                name = ax.get_label() or ax.get_title(loc="left") or ax.get_ylabel() or f"第 {i + 1} 個子圖"
                chain, p_ = [], w                            # v0.40：附上外面幾層的高度（找是誰把圖擠矮的）
                for _ in range(6):
                    p_ = p_.master
                    if p_ is None:
                        break
                    try:
                        kids = [f"{c.winfo_class()}:{c.winfo_height()}" for c in p_.winfo_children()
                                if c.winfo_ismapped()][:6]
                        chain.append(f"{p_.winfo_class()}{p_.winfo_height()}[{' '.join(kids)}]")
                    except Exception:                       # noqa: BLE001
                        break
                out.append(f"{where}：「{str(name)[:20]}」跑出圖外（{bb.x0:.0f},{bb.y0:.0f}–{bb.x1:.0f},{bb.y1:.0f}，"
                           f"圖 {W:.0f}×{H:.0f}）〔{' < '.join(chain)}〕")
    except Exception:
        pass
    if out:
        _figure_problem(out, canvas)
    return out


def _page_canvas(page):
    """這一頁的主要圖（共用圖區的、AFM 自己的）。"""
    cv = getattr(getattr(page, "right", None), "canvas", None)
    if cv is None:
        cv = getattr(page, "canvas", None)
    return cv if hasattr(cv, "get_tk_widget") else None


def _gui_layout(app, root, pump):
    """排版檢查（每次更新都跑）：最小視窗與大視窗，每一頁、樣品頁的細節 / 示意圖、每個對話框。"""
    from tkinter import messagebox
    from .gui import samples_edit as SE
    from .gui import samples_page as SPM
    from .gui.settings_dialog import SettingsDialog
    from .gui import sheet_setup as SS
    from .testdata import write_samples
    bad = []
    # 按鈕列：很窄時先改成只顯示圖示（同一行），變寬再顯示完整文字
    import tkinter as tk
    from tkinter import ttk as _ttk
    from .gui.widgets import WrapRow
    tw = tk.Toplevel(root)
    row = WrapRow(tw)
    row.pack(fill="x")
    full = ["＋ 新增步驟", "✎ 編輯", "⌫ 刪除"]
    btns = [row.add(_ttk.Button(row, text=t), compact=t.split(" ")[0], side="right") for t in full]
    tw.geometry("170x60")
    pump(lambda: False, 0.3)
    if [b.cget("text") for b in btns] != ["＋", "✎", "⌫"] or len(row._plan[0]) != 1:
        bad.append(f"按鈕列很窄時沒有改成只顯示圖示（{[b.cget('text') for b in btns]}，{len(row._plan[0])} 行）")
    tw.geometry("700x60")
    pump(lambda: False, 0.3)
    if [b.cget("text") for b in btns] != full:
        bad.append("按鈕列變寬後沒有恢復完整文字")
    tw.destroy()
    old_geo = root.geometry()
    pg = app.page("Samples")
    p = write_samples(TMP.mkdtemp(prefix="magic_layout_"))
    pg.save_cfg(root=p["root"], sheet=p["sheet"], user="layout")
    assert pump(lambda: not pg.scanning and pg.lib is not None and pg.lib.root == p["root"], 20), "樣品頁 20 秒內沒有讀完合成的樣品資料夾"
    rows = SPM.SH.parse_table(SPM.SH.read_file(p["sheet"]))
    pg.use_lib(pg.apply_sheet(rows, p["sheet"]))
    saved = messagebox.askyesno
    messagebox.askyesno = lambda *a, **k: True
    try:
        from .gui.app import default_window, min_window
        sw_, sh_ = root.winfo_screenwidth(), root.winfo_screenheight()
        mw_, mh_ = min_window(sw_, sh_)
        tight = "%dx%d" % (mw_, mh_ - 16)        # 再矮 16 px：每台電腦字型高度不一樣（你電腦的 Windows 字型比雲端高）
        from .gui import theme as _T
        big = "%dx%d" % (_T.px(2550), _T.px(1350))       # 大螢幕放到最大（你的 4K 螢幕 150%：圖的位置、色條要對）
        sizes = ["%dx%d" % (mw_, mh_), tight, "%dx%d" % default_window(sw_, sh_), big]   # 最小、再矮一點、開啟時、最大
        old_min = root.minsize()
        old_max = root.maxsize()
        root.maxsize(max(old_max[0], _T.px(2600)), max(old_max[1], _T.px(1400)))
        _minsize(root, mw_, mh_ - 16)
        for size in dict.fromkeys(sizes):
            _geo(root, size)
            pump(lambda: False, 0.4)
            for key in list(app.pages):
                app.segment.select(key)
                _upd(root)
                pump(lambda: False, 0.15)
                page = app.pages[key]
                for f in page.frames():
                    bad += _layout_audit(f, f"{size} {key}")
                    _missing_tips(f, key)
                if app.guide_bar.winfo_ismapped():
                    app.guide_bar._fit()
                    _upd(root)
                    bad += _layout_audit(app.guide_bar, f"{size} {key} 提示列")
                cv = _page_canvas(page)                    # AFM 的圖也要看（以前只看共用圖區的）
                if cv is not None:
                    pump(lambda: False, 0.2)
                    bad += _figure_fits(cv, f"{size} {key}")
                    bad += _axes_inside(cv, f"{size} {key}")
            ap = app.pages.get("AFM")
            if ap is not None and getattr(ap, "z", None) is not None:      # AFM 的每一種量測面板（含自動框的建議）
                from .gui import afm_page as _AP
                app.segment.select("AFM")
                folds_ = {k_: ap._fold_parts[k_]["open"] for k_ in ap._fold_parts}
                for k_ in folds_:                                   # v0.64：收起來的兩段也要檢查（打開來看）
                    ap.toggle_fold(k_, True, save=False)
                _upd(root)
                for mode in ("line", "boxes", "map", "rect", "rough"):
                    ap.meas_var.set(mode)
                    ap._meas_changed()
                    if mode == "boxes":
                        ap.boxes = []
                        ap.suggest_boxes()
                    _upd(root)
                    pump(lambda: False, 0.15)
                    bad += _layout_audit(ap.mid, f"{size} AFM（{_AP.MODE_TEXT[mode]}）")
                ap.dismiss_suggest()
                ap.meas_var.set("line")
                ap._meas_changed()
                for k_, v_ in folds_.items():
                    ap.toggle_fold(k_, v_, save=False)
            app.segment.select("Samples")
            s = pg.find("901")
            pg.refresh_list(select=s["key"])
            _upd(root)
            sid = next(x["id"] for x in pg.record()["steps"] if x["kind"] == "contact")
            pg.set_view("detail")
            pg.select_step(sid)
            pump(lambda: False, 0.4)
            for f in pg.frames():
                bad += _layout_audit(f, f"{size} 樣品頁（步驟細節）")
            pg.set_view("visual")
            pump(lambda: len(pg._outlines.get(s["key"], [])) > 0, 5)
            pump(lambda: False, 0.6)
            bad += _layout_audit(pg.detail, f"{size} 樣品頁（示意圖）")
            bad += _figure_fits(pg.vis["canvas"], f"{size} 示意圖")
            sfc = pg.vis["sf"].canvas
            region = sfc.bbox("all")
            if region and region[3] > sfc.winfo_height() + 2:
                top, bottom = sfc.yview()
                if top <= 0 and bottom >= 1:
                    bad.append(f"{size} 示意圖：圖比畫面高但不能捲動")
            pg.set_view("detail")
            dialogs = [("步驟編輯", lambda: pg.edit_selected_step()), ("匯出 PPT", pg.open_export),
                       ("樣品設定", lambda: SPM.SampleSettings(pg)), ("從試算表匯入", lambda: SPM.ImportDialog(pg)),
                       ("待確認", lambda: SPM.ReviewDialog(pg)), ("新樣品", pg.open_new_sample),
                       ("樣品結果", pg.open_results), ("擱置", lambda: SE.StateDialog(pg, s, "hold")),
                       ("試算表", pg.open_sync), ("設定", lambda: SettingsDialog(app)),
                       ("貼上團隊設定碼", lambda: SS.TeamCodePrompt(app)), ("一步一步接 Apps Script", lambda: SS.ScriptGuide(app))]
            for name, make in (dialogs if size != big else []):     # 對話框跟主視窗大小無關：最大那次不用再看
                d = make()
                _upd(root)
                pump(lambda: False, 0.25)
                bad += _layout_audit(d, f"{size} {name}")
                if hasattr(d, "nb"):                        # 有分頁的：每一頁都看
                    for tab in d.nb.tabs()[1:]:
                        d.nb.select(tab)
                        _upd(root)
                        bad += _layout_audit(d, f"{size} {name}（{d.nb.tab(tab, 'text')}）")
                try:
                    if d.winfo_height() > d.winfo_screenheight() or d.winfo_width() > d.winfo_screenwidth():
                        bad.append(f"{size} {name}：視窗比螢幕大")
                except Exception:
                    pass
                d.destroy()
    finally:
        messagebox.askyesno = saved
        try:
            _minsize(root, *old_min)
            root.maxsize(*old_max)
        except NameError:
            pass
        _geo(root, old_geo)
        pg.save_cfg(root="", sheet="", user="")
        _upd(root)
    seen, out = set(), []
    for b in bad:
        if b not in seen:
            seen.add(b)
            out.append(b)
    return out


def _walk(w):
    yield w
    for c in w.winfo_children():
        yield from _walk(c)


class _MplEv:
    """假的 matplotlib 滑鼠事件。"""

    def __init__(self, ax, xdata, ydata, x, y):
        self.inaxes, self.xdata, self.ydata, self.x, self.y = ax, xdata, ydata, x, y
        self.button = 1


class _MouseEv:
    """假的滑鼠事件（給 Flake 定位畫布的點選 / 拖曳用）。"""

    def __init__(self, x=0, y=0, state=0):
        self.x, self.y, self.state = x, y, state


class _KeyEv:
    """假的按鍵事件（v0.47 自訂快捷鍵）。"""

    def __init__(self, keysym, state=0, widget=None):
        self.keysym, self.state, self.widget = keysym, state, widget
        self.char = keysym if len(keysym) == 1 else ""


def _gui_guide(app, root, pump):
    """v0.12 提示：按鈕說明、下一步提示列、⌕ 我想要…、▶ 帶我走一次、新功能、舊電腦模式。"""
    from .core import machine
    from .gui import guide, guidebar, tips
    from .gui.theme import px as T_px
    if os.environ.get("MAGIC_OLD_PC"):                   # 雲端的「舊電腦」那一台：真的限制成 1 顆 CPU
        inf = machine.info()
        assert inf["cpu"] == 1, inf
        assert machine.is_old_pc(inf), inf
    # ---- 按鈕說明：滑鼠停上去出現、還不能按時說原因
    app.segment.select("PPMS")
    pump(lambda: False, 0.3)
    pp = app.pages["PPMS"]
    b = tips.find_button(pp.mid, "▶ 繪圖")
    assert b is not None and "勾選的檔案" in tips.tip_of(b), b and tips.tip_of(b)
    mgr = tips.manager()
    # v0.122：「▶ 繪圖」畫在畫布上：滑鼠移到那一格，停一下要跳出說明（畫布上的按鈕從 v0.64 起都沒跳出來過）
    bf_ = pp._p_bf
    bf_._set_hover(b)
    mgr.canvas_moved(bf_)
    assert mgr.job is not None and mgr.cur is bf_, "指到「▶ 繪圖」要排好說明"
    mgr._cancel()
    mgr.show(bf_, pointer=True)
    _upd(root)
    assert mgr.win.winfo_ismapped() and "繪圖" not in mgr.lab.cget("text") and mgr.lab.cget("text"), mgr.lab.cget("text")
    mgr.canvas_pressed()
    mgr.canvas_moved(bf_)
    assert mgr.job is None and not mgr.win.winfo_ismapped(), "按過的那一格，移到別格之前不能再跳說明"
    bf_._set_hover(pp.res_menu_btn)
    mgr.canvas_moved(bf_)
    assert mgr.job is not None and "繪圖" not in mgr.cell and mgr.cell, "移到旁邊那一格要換成它的說明"
    bf_._set_hover(None)
    mgr._leave()
    assert mgr.job is None
    b = tips.find_button(pp.data, "含子資料夾") or b          # 下面看的是真的（沒有畫在畫布上的）按鈕
    mgr.show(b)
    _upd(root)
    mgr.hide()

    class _Ev:                                            # v0.40：按了按鈕（跳出小視窗、焦點換來換去）又「進來」：不再跳提示
        def __init__(self, w):
            self.widget = w
    mgr._press(_Ev(b))
    mgr._enter(_Ev(b))
    assert mgr.job is None and mgr.quiet is b, "按過的按鈕在滑鼠離開前不能再跳提示（會蓋住剛打開的小視窗）"
    mgr.quiet = None
    mgr._cancel()
    app._last_input = time.monotonic()
    assert app._busy_hands(), "剛按過鍵盤 / 滑鼠：「這版新增了什麼」要等一下再跳"
    sp = app.page("Samples")
    sp.tree.selection_remove(sp.tree.selection())
    sp.sample = None
    sp._show_sample(None)
    t = tips.tip_of(sp.ppt_btn)
    assert "還不能按：先在左邊選一個樣品" in t, t
    # ---- 下一步提示列
    gb = app.guide_bar
    assert gb.winfo_ismapped(), "提示列沒有出現"
    gb.refresh(force=True)
    _upd(root)
    done, nxt = guide.progress("PPMS", pp, app)
    assert done[0][1], "PPMS 有範例資料了：第一步要打勾"
    assert "下一步" in gb._hint_full or nxt is None, gb._hint_full
    app.state.get("used", []).clear()
    pp.save_figure = lambda: None
    app._shortcut("存圖")                                # Ctrl+S 也算用過
    assert "PPMS:存圖" in app.state["used"]
    pump(lambda: False, 0.2)
    gb.refresh(force=True)
    assert guide.progress("PPMS", pp, app)[0][2][1], "存過圖：第三步要打勾"
    del pp.save_figure
    app.segment.select("Flake")
    pump(lambda: False, 0.3)
    gb.refresh(force=True)
    fp = app.pages["Flake"]
    fp.show_step(4)
    _upd(root)
    assert guidebar.point_at(app, fp, ["✧ 魔術棒"]), "指給我看：魔術棒在第 3 步的面板，要先切過去再閃"
    assert fp.step == 2, fp.step
    pump(lambda: False, 0.2)
    # ---- 提示列在最小視窗：步驟收起來、按鈕只留圖示，字加「…」，不能被切掉
    from .gui.app import min_window
    geo = root.geometry()
    _geo(root, "%dx%d" % min_window(root.winfo_screenwidth(), root.winfo_screenheight()))
    pump(lambda: False, 0.4)
    gb._fit()
    _upd(root)
    _LAYOUT_EXTRA.extend(_layout_audit(gb, "提示列（最小視窗）"))
    assert gb.hint.winfo_width() >= gb.hint.winfo_reqwidth() - 1, (gb.hint.winfo_width(), gb.hint.winfo_reqwidth())
    assert all(w.winfo_ismapped() for w in (gb.badge, gb.find_btn, gb.menu_btn, gb.close_btn)), "提示列的按鈕被擠掉了"
    gb._compact = None
    old_w = gb.inner.winfo_width
    gb.inner.winfo_width = lambda: T_px(700)          # 再窄一點（例如介面縮放 150% 的小螢幕）：按鈕只留圖示、步驟收起來
    try:
        gb._fit()
    finally:
        gb.inner.winfo_width = old_w
    assert gb.find_btn.cget("text") == "⌕" and not gb.dots.winfo_manager(), (gb.find_btn.cget("text"), gb.dots.winfo_manager())
    gb._compact = None
    gb._fit()
    _geo(root, geo)
    pump(lambda: False, 0.4)
    # ---- ⌕ 我想要…
    fd = app.open_finder()
    pump(lambda: False, 0.2)
    _audit_window(fd, "我想要…（找功能）", root)
    fd.var.set("厚度")
    _upd(root)
    rows = [fd.rows[i] for i in fd.tree.get_children()]
    assert rows and any(r[3] == "AFM" for r in rows), [r[:2] for r in rows][:8]
    fd.var.set("自動框")
    _upd(root)
    fd.go()
    pump(lambda: False, 0.4)
    ap = app.pages["AFM"]
    assert app.current is ap and ap.meas_var.get() == "boxes", (app.current, ap.meas_var.get())
    fd = app.open_finder()
    fd.var.set("大照片")
    _upd(root)
    first = fd.rows[fd.tree.get_children()[0]]
    assert "大照片" in first[0], first
    fd.go()
    pump(lambda: False, 0.4)
    assert app.current is app.pages["Samples"], app.current
    fd = app.open_finder()
    fd.var.set("Tc")
    _upd(root)
    assert any(fd.rows[i][4] == ("analysis", "R–T 與 Tc") for i in fd.tree.get_children())
    # v0.66 功能地圖：沒打字 = 照頁面分組；點頁名那一列展開 / 收起；同義字；用過的次數
    fd.var.set("輸出 csv")
    _upd(root)
    assert any("匯出" in fd.rows[i][0] for i in fd.tree.get_children()), "打「輸出」要找得到「匯出」"
    from .gui import featuremap as _FMx
    _lgx = _FMx.usage_log(app)                            # v0.66：次數在 findhelp.UseLog（usage.json）
    saved_n = dict(_lgx.n)
    _lgx.n.clear()
    ent = next(e for e in fd.index if e[0] == "自動框" and e[4][0] == "button")
    tips.mark_used(app, scope=ent[3], label=ent[4][1])
    tips.mark_used(app, scope=ent[3], label=ent[4][1])
    fd.var.set("")
    _upd(root)
    gids = list(fd.groups)
    assert len(gids) >= 6 and fd.groups[gids[0]] == "★ 你最常用的", list(fd.groups.values())[:4]
    first = fd.rows[fd.tree.get_children(gids[0])[0]]
    assert fd.tree.set(fd.tree.get_children(gids[0])[0], "n") in ("2", 2), first
    g1 = gids[1]
    was = bool(fd.tree.item(g1, "open"))
    fd.tree.selection_set(g1)
    fd.go()                                               # Enter / 雙擊在頁名上 = 展開 / 收起，不關視窗
    assert fd.winfo_exists() and bool(fd.tree.item(g1, "open")) != was, "功能地圖：頁名那一列要能展開 / 收起"
    path = fd.export()
    try:
        assert path and os.path.isfile(path), path
        with open(path, encoding="utf-8-sig") as f:
            head = f.readline()
        assert "用過幾次" in head, head
    finally:
        if path and os.path.isfile(path):
            os.remove(path)
    _lgx.n.clear()
    _lgx.n.update(saved_n)
    fd.var.set("zzqq 自動框")                              # 找不到：列最接近的、字記下來
    _upd(root)
    assert getattr(app, "_finder_nearest", False) and fd.rows, "找不到時要列最接近的"
    assert "zzqq 自動框" in [m_["q"] for m_ in _FMx.misses(app).list()]
    _FMx.misses(app).remove("zzqq 自動框")
    fd.destroy()
    # ---- 新功能：更新後標「新」，用過就不標
    app.state["used"] = []
    app.state["new_from"] = "0.11.1"
    items = guidebar.new_items(app)
    assert any(l == "⌕ 我想要" for _, _, l, _ in items), items
    gb.refresh(force=True)
    _upd(root)
    assert gb.nnew and gb.menu_btn.cget("text").startswith("✸") and len(gb.menu_items()) == 3, (gb.nnew, gb.menu_btn.cget("text"))
    fd = app.open_finder(new=True)
    _upd(root)
    assert any(fd.tree.item(i, "text").startswith("✸") for i in fd.tree.get_children())
    fd.var.set("我想要")
    _upd(root)
    fd.go()
    assert not any(l == "⌕ 我想要" for _, _, l, _ in guidebar.new_items(app)), "用過的新功能還在標「新」"
    app.state.pop("new_from", None)
    # ---- ▶ 帶我走一次
    app.segment.select("PPMS")
    pump(lambda: False, 0.3)
    tour = app.start_tour("PPMS", demo=False)
    pump(lambda: False, 0.8)
    _audit_window(tour, "帶我走一次", root)
    assert tour.i == 0 and "已經做過" in tour.head.cget("text"), "做過的步驟也要停下來給人看（按「下一步」才走）"
    tour.next()
    tour.next()
    _upd(root)
    assert tour.i == 2 and not tour._was_done, tour.i
    pp.save_figure = lambda: None
    app._shortcut("存圖")
    del pp.save_figure
    assert pump(lambda: tour.i == 3, 3), "做完那一步（存圖）要自動到下一步"
    while tour.i < len(tour.steps):
        tour.next()
        _upd(root)
    assert "完成" in tour.head.cget("text")
    tour.finish()
    assert app._tour is None
    app.segment.select("AFM")
    pump(lambda: False, 0.3)
    tour = app.start_tour("AFM", demo=False)
    pump(lambda: False, 0.3)
    tour.finish()
    # ---- 舊電腦模式的建議
    dlg = app.suggest_low_power(["CPU 只有 2 核", "記憶體 4.0 GB"])
    _audit_window(dlg, "舊電腦模式", root)
    dlg.done("no")
    assert app.state.get("low_power_asked") and not app.state.get("low_power")
    # ---- 提示列可以收起來、再打開
    app.show_guide_bar(False)
    _upd(root)
    assert not gb.winfo_ismapped()
    app.show_guide_bar(True)
    _upd(root)
    assert gb.winfo_ismapped()


def _sample_with_steps(pg, pump=None):
    """樣品頁清單裡有步驟的第一顆（優先 901、有紀錄檔的）。前面的測試把暫存的樣品資料夾清掉了 → 先產生範例樣品。"""
    def pick():
        allx = [x for x in (pg.lib.samples if pg.lib else []) if x.get("has_folder") and (pg.record(x) or {}).get("steps")]
        cands = [x for x in allx if x.get("rec") is not None] or allx
        return next((x for x in cands if x["label"] == "901"), None) or (cands[0] if cands else None)
    s = pick()
    if s is None and pump is not None:
        pg.open_demo()
        pump(lambda: pick() is not None, 30)
        s = pick()
    assert s is not None, f"樣品頁沒有有步驟的樣品：{[x['label'] for x in (pg.lib.samples if pg.lib else [])][:10]}"
    return s


def _gui_drafts(app, root, pump):
    """v0.12.1：樣品步驟、結果的編輯視窗自動暫存 → 閃退、直接關掉後，下次開啟問要不要復原。"""
    from .core import autosave
    from .gui import drafts
    from .gui import samples_edit as SE
    app.segment.select("Samples")
    pump(lambda: False, 0.3)
    pg = app.pages["Samples"]
    s = _sample_with_steps(pg, pump)
    pg.refresh_list(select=s["key"])
    assert pump(lambda: pg.sample is s, 5), f"選不到 {s['label']}"
    rec = pg.record(s)
    step = rec["steps"][0]
    ed = pg.open_step_editor(s, rec, step)
    _upd(root)
    _audit_window(ed, "編輯步驟", root)
    assert not ed.draft_dirty() and not ed.write_draft(sync=True), "還沒改就不用暫存"
    long = "給教授：這一步重做過一次，第二次的參數比較好。" * 15
    ed.notes.delete("1.0", "end")
    ed.notes.insert("1.0", long)
    ed.d1.set("2026/11/30")
    assert ed.draft_dirty() and ed.write_draft(sync=True)
    name = ed.draft_key()
    r = autosave.read(name)
    assert r and r["payload"]["notes"] == long and r["meta"]["step_id"] == step["id"], r and r["meta"]
    assert not ed.write_draft(sync=True), "沒有再改就不用再寫一次"
    ed._d_tick()                                          # 8 秒到了：沒有改就不會寫
    ed.destroy()                                          # 閃退：沒有儲存、沒有取消
    _upd(root)
    assert autosave.read(name) is not None, "視窗不見了，暫存要留著"
    dlg = app.show_recover(autosave.pending())
    _audit_window(dlg, "復原沒存檔的工作（樣品步驟）", root)
    assert "樣品步驟" in dlg.text.get("1.0", "end") and f"備註 {len(long)} 個字" in dlg.text.get("1.0", "end")
    dlg.buttons[0].invoke()

    def editor(cls):
        return next((w for w in root.winfo_children() if isinstance(w, cls) and w.winfo_exists()), None)
    assert pump(lambda: editor(SE.StepEditor) is not None, 8), "復原後要打開編輯視窗"
    ed2 = editor(SE.StepEditor)
    assert ed2.notes.get("1.0", "end-1c") == long and ed2.d1.get() == "2026/11/30", ed2.d1.get()
    assert ed2.draft_dirty() and "已放回" in ed2.err.cget("text"), "放回暫存的內容要算還沒儲存"
    ed2.save()
    _upd(root)
    assert autosave.read(name) is None, "儲存之後暫存要刪掉"
    assert pg.record(s)["steps"][0]["notes"] == long and pg.record(s)["steps"][0]["date"] == "2026-11-30"
    # 取消：確定放棄 → 刪除暫存
    ed3 = pg.new_step()
    _upd(root)
    ed3.notes.insert("1.0", "還沒想好")
    assert ed3.write_draft(sync=True)
    n3 = ed3.draft_key()
    assert autosave.read(n3) is not None and ed3.cancel(confirm=False)
    assert autosave.read(n3) is None
    # 關程式時還開著：寫最後一份（不用等 8 秒）
    ed4 = pg.new_step()
    _upd(root)
    ed4.notes.insert("1.0", "關程式前一秒打的")
    assert drafts.flush_all(app) >= 1
    assert autosave.read(ed4.draft_key())["payload"]["notes"] == "關程式前一秒打的"
    ed4.cancel(confirm=False)
    # 結果視窗
    rd = pg.open_results()
    _upd(root)
    rd.v["note"].set("等 PPMS 再量一次")
    assert rd.write_draft(sync=True)
    rd.destroy()
    _upd(root)
    dlg = app.show_recover(autosave.pending())
    dlg.buttons[0].invoke()
    assert pump(lambda: editor(SE.ResultDialog) is not None, 8), "復原後要打開結果視窗"
    rd2 = editor(SE.ResultDialog)
    assert rd2.v["note"].get() == "等 PPMS 再量一次" and rd2.current() is s
    rd2.cancel(confirm=False)
    left = [x["kind"] for x in autosave.pending() if (x.get("meta") or {}).get("dialog") in ("step", "result")]
    assert autosave.read("result") is None and not left, left
    # ---- v0.12.3 蝕刻精靈：填到一半閃退 → 復原 → 數字回來；取消（確定放棄）→ 刪除暫存
    from tkinter import messagebox as _mb
    from .gui import tips
    from .gui.etch_wizard import EtchWizard
    app.segment.select("Etching")
    pump(lambda: False, 0.3)
    ep = app.pages["Etching"]
    wz = ep.data.new_record()
    pump(lambda: False, 0.3)
    assert not wz.draft_dirty(), "剛打開（帶入上次的條件）不算改過"
    wz.vars["mat_before"].set("80.1, 79.9")
    wz.vars["notes"].set("精靈暫存測試")
    wz.gas_vars[1][0].set("O2")
    wz.gas_vars[1][1].set("5")
    assert wz.draft_dirty() and wz.write_draft(sync=True)
    name = wz.draft_key()
    assert autosave.read(name)["meta"]["dialog"] == "etch"
    wz.close()                                            # 程式自己關掉（例如閃退）：暫存留著
    _upd(root)
    assert autosave.read(name) is not None
    dlg = app.show_recover([autosave.read(name)])
    _audit_window(dlg, "復原沒存檔的工作（蝕刻紀錄）", root)
    assert "蝕刻紀錄" in dlg.text.get("1.0", "end")
    dlg.buttons[0].invoke()

    def wizard():
        return next((w for w in tips.walk(root) if isinstance(w, EtchWizard) and w.winfo_exists()), None)
    assert pump(lambda: wizard() is not None, 8), "復原後要打開蝕刻精靈"
    wz2 = wizard()
    assert wz2.vars["mat_before"].get() == "80.1, 79.9" and wz2.vars["notes"].get() == "精靈暫存測試"
    assert (wz2.gas_vars[1][0].get(), wz2.gas_vars[1][1].get()) == ("O2", "5") and wz2.draft_dirty()
    saved_ask = _mb.askyesno
    asked = []
    _mb.askyesno = lambda *a, **k: (asked.append(a), True)[1]
    try:
        assert wz2.cancel() and asked, "填了還沒寫入就取消：要先問"
    finally:
        _mb.askyesno = saved_ask
    assert autosave.read(name) is None, "確定放棄：暫存要刪掉"


def _gui_dialog_tours(app, root, pump):
    """v0.12.1：小視窗裡的導覽（匯出 PPT、蝕刻精靈）；頁面的導覽走到那一步時自動接過去，走完再回來。"""
    import tempfile
    from .gui import guide, tips
    pg = app.pages["Samples"]
    app.segment.select("Samples")
    pump(lambda: False, 0.3)
    s = _sample_with_steps(pg, pump)
    pg.refresh_list(select=s["key"])
    pump(lambda: pg.sample is s, 5)
    tmp = TMP.mkdtemp(prefix="magic_tour_")
    # ---- 匯出 PPT 視窗裡的導覽
    dlg = pg.open_export()
    pump(lambda: False, 0.6)
    tour = dlg.start_tour()
    _upd(root)
    _audit_window(tour, "匯出 PPT 的導覽", root)
    assert tour.host is dlg and tour.steps is guide.DIALOG_STEPS["ExportDialog"] and app._dlg_tour is tour
    # 閃的框要圍住元件：匯出視窗有內距（padx / pady），框不能整個偏掉
    e0 = dlg.t_entries[0]
    tips.clear_flash()
    assert tips.flash(e0)
    _upd(root)
    bar = tips._FLASHING[-1][0]
    dx, dy = bar.winfo_rootx() - (e0.winfo_rootx() - 3), bar.winfo_rooty() - (e0.winfo_rooty() - 3)
    assert abs(dx) <= 1 and abs(dy) <= 1, f"閃的框偏掉了（差 {dx}, {dy} px）"
    tips.clear_flash()
    assert not tips._FLASHING
    # v0.12.3：大螢幕放在視窗外面（不擋內容）；小螢幕縮成一行；可以自己縮小 / 展開
    sw_, sh_ = root.winfo_screenwidth(), root.winfo_screenheight()
    if sw_ - dlg.winfo_width() > 2 * tour.winfo_reqwidth() + 60:
        assert tour.outside, "螢幕夠寬：導覽要放在匯出視窗外面"
    elif sh_ < 900:
        assert tour.compact or tour.outside, "小螢幕：導覽要縮成一行（或放在視窗外面）"
    if tour.compact:
        tour.toggle_compact()                          # 先展開，再像使用者一樣按「▴ 縮小」
        _upd(root)
    tour.toggle_compact()
    _upd(root)
    assert tour.compact and tour._user_compact is True
    _audit_window(tour, "匯出 PPT 的導覽（一行）", root)
    assert not tour.body.winfo_ismapped() and tour.c_next.winfo_ismapped() and tour.head._tip_text
    assert int(_tknum(tour.head.cget("wraplength"))) == 0 and tour.head.winfo_width() >= tour.head.winfo_reqwidth(), \
        f"一行模式：標題要完整一行（{tour.head.cget('text')}：寬 {tour.head.winfo_width()} < 需要 {tour.head.winfo_reqwidth()}）"
    assert tour.winfo_rootx() >= 0 and tour.winfo_rootx() + tour.winfo_width() <= sw_, "一行模式的導覽不能超出螢幕"
    tour.toggle_compact()
    _upd(root)
    assert not tour.compact and tour.body.winfo_ismapped() and tour._user_compact is False
    kids = dlg.steps.get_children()
    acts = {1: lambda: dlg.t_rep.set("導覽測試"), 2: lambda: dlg.toggle_big(kids[-1]),
            3: lambda: (dlg.steps.selection_set(kids[0]), _upd(root), dlg.note.insert("1.0", "導覽"), dlg._note_changed()),
            4: lambda: dlg.story.insert("1.0", "導覽測試的摘要"), 5: lambda: dlg.export(os.path.join(tmp, "tour.pptx"))}
    while tour.i < len(tour.steps):
        i = tour.i
        if tour._was_done or i not in acts:
            tour.next()
        else:
            acts[i]()
            assert pump(lambda: tour.i == i + 1, 40), f"匯出 PPT 導覽：第 {i + 1} 步做完沒有自動到下一步（{tour.head.cget('text')}）"
        _upd(root)
    assert "完成" in tour.head.cget("text") and dlg._exported
    tour.finish()
    assert app._dlg_tour is None
    dlg.destroy()
    # ---- 頁面的導覽走到「匯出簡報」：打開匯出視窗 → 接著在視窗裡帶，關掉視窗再回到頁面的導覽
    t = app.start_tour("Samples", demo=False)
    while t.i < 3:
        t.next()
    dlg = pg.open_export()
    assert pump(lambda: app._dlg_tour is not None, 3), "頁面的導覽走到匯出：打開視窗要接著帶"
    dt = app._dlg_tour
    assert dt.parent_tour is t and t.state() == "withdrawn", t.state()
    dlg.destroy()
    assert pump(lambda: app._dlg_tour is None and t.state() != "withdrawn", 3), "關掉匯出視窗要回到頁面的導覽"
    t.finish()
    # ---- 蝕刻精靈裡的導覽
    ep = app.pages["Etching"]
    app.segment.select("Etching")
    pump(lambda: False, 0.3)
    wz = ep.data.new_record()
    pump(lambda: False, 0.6)
    wz.choose_kind("test")
    wz.choose_plan("marker")
    for k in ("mat_before", "mat_out", "marker_before", "marker_out"):
        wz.vars[k].set("")
    pump(lambda: wz.result is None, 3)
    tour = wz.start_tour()
    _upd(root)
    _audit_window(tour, "蝕刻精靈的導覽", root)
    assert tour.host is wz and wz.stage == 0 and tour.steps is guide.DIALOG_STEPS["EtchWizard"]
    fill = dict(steps="3x20", mat_before="80.1, 79.9, 80.3", mat_out="45.2, 45.8, 45.0", marker_before="50.2 50.0",
                marker_out="53.1, 52.9")
    acts = {2: lambda: [wz.vars[k].set(v) for k, v in fill.items()], 3: lambda: wz.toggle_fold("proc", True)}
    stage_of = {0: 0, 1: 6, 2: 6, 3: 4}
    while tour.i < len(tour.steps) - 1:
        i = tour.i
        assert wz.stage == stage_of[i], (i, wz.stage)
        if tour._was_done or i not in acts:
            tour.next()
        else:
            acts[i]()
            assert pump(lambda: tour.i == i + 1, 10), f"蝕刻精靈導覽：第 {i + 1} 步做完沒有自動到下一步（{wz.small.cget('text')}）"
        _upd(root)
    assert wz.result is not None and "寫入" in tour.head.cget("text")
    wz.close()
    assert pump(lambda: app._dlg_tour is None, 3), "精靈關掉，導覽要跟著結束"


def _gui_hidpi(app, root, pump):
    """v0.13.1：螢幕縮放（Windows 150%）：每一頁的圖和畫布一樣大，AFM 的色條、profile 不會被切掉。

    matplotlib 3.10 在 Windows 開了螢幕縮放時，第一次顯示圖會把解析度調高、卻不照畫布大小重排（你電腦上 AFM 的色條、
    profile 被切掉）。雲端的 Windows 是 100%、Linux 的 matplotlib 比較新，都碰不到，所以這裡照 3.10 的做法模擬一次。"""
    from .gui import mpl_dpi
    assert mpl_dpi.installed(), "螢幕縮放的修正沒有裝上（App 一開始要呼叫 mpl_dpi.install()）"
    bad = []
    ap = app.pages.get("AFM")
    if ap is not None and ap.z is None:                     # 單獨重跑時：先開一個 AFM 範例檔（合成資料）
        from .testdata import afm_flake
        p = afm_flake(os.path.join(TMP.mkdtemp(prefix="magic_hidpi_"), "afm"))
        app.segment.select("AFM")
        _upd(root)
        ap.set_folder(os.path.dirname(p), select=p)
        assert pump(lambda: ap.z is not None, 20), "AFM 範例檔沒有打開"
    from .gui.app import default_window
    old_geo = root.geometry()
    _geo(root, "%dx%d" % default_window(root.winfo_screenwidth(), root.winfo_screenheight()))
    _upd(root)
    pump(lambda: False, 0.3)
    checked = []
    first = True
    try:
        _hidpi_pages(app, root, pump, mpl_dpi, bad, checked, first)
    finally:
        _geo(root, old_geo)
        _upd(root)
    assert "AFM" in checked, f"AFM 的圖沒有檢查到（{checked}）"
    _LAYOUT_EXTRA.extend(bad)
    return checked


def _hidpi_pages(app, root, pump, mpl_dpi, bad, checked, first):
    """每一頁的圖：模擬 matplotlib 3.10 把解析度調高 0.5 倍，圖要和畫布一樣大、要求的大小不變。
    （只模擬圖的解析度、介面沒有跟著放大，所以不看刻度有沒有跑出去：那個在「排版」的各種縮放裡看）"""
    def upd(what):
        try:
            _upd(root)
        except TkStuck as e:                        # 說出是哪一頁
            raise TkStuck(f"{what}：{e}") from None
    for key in list(app.pages):
        if os.environ.get("CI"):                    # 雲端：Mac 偶爾卡在 Tk 裡面，記下是哪一頁
            print(f"    （高解析度檢查：切到 {key}，{_winsys(root)}，視窗 {root.winfo_width()}×{root.winfo_height()}）", flush=True)
        app.segment.select(key)
        upd(f"切到 {key}")
        pump(lambda: False, 0.3)
        page = app.pages[key]
        cv = _page_canvas(page)
        if cv is None or not cv.get_tk_widget().winfo_ismapped():
            continue
        w = cv.get_tk_widget()
        r0 = float(getattr(cv, "device_pixel_ratio", 1.0) or 1.0)
        r1 = round(r0 + 0.5, 2)
        req0 = (str(w.cget("width")), str(w.cget("height")))
        if first:                                           # 先確定檢查有效：不修正的話一定抓得到
            first = False

            def quiet():                                    # 沒有排隊中的重排（不然模擬到一半圖被重排、量不準）
                return getattr(page.right, "_layout_job", None) is None and getattr(cv, "_resize_job", None) is None
            why = ""
            for attempt in range(4):                        # 慢電腦：模擬到一半剛好有重排（重排會把圖修正回來），就重試
                pump(quiet, 6)
                pump(lambda: False, 0.2)
                was_quiet = quiet()
                snap = mpl_dpi._snapshot(cv)
                mpl_dpi.simulate(cv, r1, fix=False)
                upd(f"{key} 模擬縮放")
                caught = bool(_figure_fits(cv, key, quiet=True))
                if caught or attempt == 3:
                    break
                mpl_dpi._after(cv, snap)                    # 可能被重排打斷（排隊的、或剛好在這時候跑完的）：改回來再試
                upd(f"{key} 模擬縮放")
                mpl_dpi.simulate(cv, r0)
                upd(f"{key} 模擬縮放")
                pump(lambda: False, 0.5)
            if not caught:
                try:                                        # 為什麼沒抓到：圖、畫布的大小，有沒有排隊中的重排
                    fw, fh = cv.get_width_height(physical=True)
                    why = (f"圖 {fw}×{fh}、畫布 {w.winfo_width()}×{w.winfo_height()}、"
                           f"重排排隊 {getattr(page.right, '_layout_job', None) is not None}（模擬前 {not was_quiet}）、"
                           f"卡片 {bool(getattr(page.right, '_card_items', None))}／收起 {getattr(page.right, '_card_squeezed', None)}")
                except Exception as e:
                    why = str(e)
                bad.append(f"{key}：模擬 matplotlib 3.10 的螢幕縮放，圖和畫布應該不一樣大（檢查沒有效；{why}）")
            mpl_dpi._after(cv, snap)
            upd(f"{key} 模擬縮放")
            mpl_dpi.simulate(cv, r0)
            upd(f"{key} 模擬縮放")
            pump(lambda: False, 0.2)
        assert mpl_dpi.simulate(cv, r1), f"{key}：解析度沒有變（{r0} → {r1}）"
        upd(f"{key} 模擬縮放")
        pump(lambda: False, 0.35)
        where = f"{key}（螢幕縮放 {round(r1 * 100)}%）"
        bad += _figure_fits(cv, where)
        req = (str(w.cget("width")), str(w.cget("height")))
        if req != req0:
            bad.append(f"{where}：畫布要求的大小被放大 {req0} → {req}（會把旁邊的東西擠掉）")
        if key == "AFM" and page.z is not None:
            bad += _afm_axes_ok(page, where)
        mpl_dpi.simulate(cv, r0)
        upd(f"{key} 模擬縮放")
        pump(lambda: False, 0.3)
        bad += _figure_fits(cv, f"{key}（改回 {round(r0 * 100)}%）")
        if key == "AFM" and page.z is not None:
            bad += _afm_axes_ok(page, f"{key}（改回）")
        checked.append(key)


class TkStuck(AssertionError):
    """畫面一直有事情做、停不下來（以前 Mac 偶爾在 root.update() 卡 20 分鐘）。仍然算沒通過，只是馬上停、說清楚。"""


_CUR = {"app": None}        # 正在測的軟體（沒過時印出畫面狀態用）
UPD_LIMIT = 8.0             # 一次「把排隊的事件做完」最多幾秒（舊電腦最慢的重排也遠小於這個）


def _drain(root, limit=UPD_LIMIT):
    """把排隊的事件做完（等於 root.update()），但最多 limit 秒。回傳 (做完了嗎, 處理了幾個事件)。"""
    import _tkinter
    t0 = time.perf_counter()
    n = 0
    _beat()
    while root.tk.dooneevent(_tkinter.DONT_WAIT):
        n += 1
        if not n % 50:
            _beat()
        if time.perf_counter() - t0 > limit:
            return False, n
    _beat()
    return True, n


# 「一個事件做不完」（Tk 卡在系統裡面，Python 拿不回控制權）時 _upd 的時間上限沒用：
# 雲端另外開一個小程式（監看員）看主程式多久沒有「等畫面」，超過 HANG_LIMIT 秒就：Mac 用 sample 記下 Tk / 系統內部
# 卡在哪裡，再送 SIGABRT（faulthandler 印出每個執行緒的 Python 呼叫堆疊）結束主程式 = 判定沒通過，不用等到被取消。
# 監看員是另一個程式：主程式卡住時拿著 GIL 也沒關係。每 60 秒也印一行「還在跑」。
HANG_LIMIT = 150.0
_HB = {"file": None, "w": 0.0}

_SUPERVISOR = r"""
import os, signal, subprocess, sys, tempfile, time
pid, hb, limit = int(sys.argv[1]), sys.argv[2], float(sys.argv[3])
t0 = last = time.time()
seen = False
try:                                   # -I 會忽略 PYTHONUTF8：Windows 的主控台是 cp1252，印「◔」會讓監看員自己當掉
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass
def say(t):
    sys.stdout.write(t + "\n"); sys.stdout.flush()
def idle_summary(lines):
    # sample 的呼叫樹：Tk 空檔工作（TclServiceIdle）底下各花了多少取樣，往下看兩層；有沒有 Python
    import re
    pat = re.compile(r"^([\s+!:|]*)(\d+)\s+(.+?)\s+\(in ")
    rows = []
    for x in lines:
        m = pat.match(x)
        if m:
            rows.append((len(m.group(1)), int(m.group(2)), m.group(3)))
    k = next((j for j, r in enumerate(rows) if r[2].startswith("TclServiceIdle")), None)
    if k is None:
        return "（sample 裡沒有 TclServiceIdle）"
    d0 = rows[k][0]
    sub = []
    for r in rows[k + 1:]:
        if r[0] <= d0:
            break
        sub.append(r)
    lv = sorted({r[0] for r in sub})
    out = [f"== Tk 空檔工作（TclServiceIdle，{rows[k][1]} 個取樣）底下 =="]
    if lv:
        agg = {}
        for r in sub:
            if r[0] == lv[0]:
                agg[r[2]] = agg.get(r[2], 0) + r[1]
        out.append("第一層：" + "、".join(f"{n} {c}" for n, c in sorted(agg.items(), key=lambda t: -t[1])[:10]))
    if len(lv) > 1:
        agg = {}
        for r in sub:
            if r[0] == lv[1]:
                agg[r[2]] = agg.get(r[2], 0) + r[1]
        out.append("第二層：" + "、".join(f"{n} {c}" for n, c in sorted(agg.items(), key=lambda t: -t[1])[:12]))
    py = max([r[1] for r in sub if "PythonCmd" in r[2] or "_PyEval" in r[2] or "_PyObject" in r[2]] or [0])
    out.append(f"裡面有 Python 的取樣：{py}（0 = 都在 Tk 內部，沒有叫到我們的程式）")
    return "\n".join(out)
def alive():
    if os.name != "nt":
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False
    import ctypes                      # Windows：os.kill(pid, 0) 會送 Ctrl+C（CTRL_C_EVENT = 0）給整個主控台，不能用
    k = ctypes.windll.kernel32
    h = k.OpenProcess(0x1000, False, pid)
    if not h:
        return False
    code = ctypes.c_ulong()
    ok = k.GetExitCodeProcess(h, ctypes.byref(code))
    k.CloseHandle(h)
    return bool(ok) and code.value == 259
while True:
    time.sleep(3)
    if not alive():
        break
    try:
        idle = time.time() - os.path.getmtime(hb)
        seen = True
    except OSError:
        if seen:
            break
        continue
    if time.time() - last >= 60:
        last = time.time()
        say(f"  ◔ 自我測試還在跑（{(last - t0) / 60:.1f} 分鐘）：上一次等畫面是 {idle:.0f} 秒前")
    if idle < limit:
        continue
    say(f"\n‼ 卡住了：主程式 {idle:.0f} 秒沒有回來等畫面（卡在一個 Tk 或系統呼叫裡面）。")
    if sys.platform == "darwin":
        out = os.path.join(tempfile.gettempdir(), f"magic_hang_{pid}.txt")
        try:
            subprocess.run(["sample", str(pid), "3", "-mayDie", "-file", out], timeout=90,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            lines = open(out, encoding="utf-8", errors="replace").read().splitlines()
            i = next((k for k, x in enumerate(lines) if x.lstrip().startswith("Call graph")), 0)
            say("== Mac：主執行緒卡在哪裡（sample）==\n" + "\n".join(x.rstrip() for x in lines[i:i + 60]))
            say(idle_summary(lines))
        except Exception as e:
            say(f"（sample 跑不起來：{e}）")
        try:
            os.remove(out)                                         # 看完就刪（暫存資料用完就刪）
        except OSError:
            pass
    try:
        if os.name == "nt":            # Windows 沒有 SIGABRT 可以讓 faulthandler 印堆疊：直接結束（判定沒通過）
            os.kill(pid, signal.SIGTERM)
        else:
            say("== 每個執行緒的 Python 呼叫堆疊（faulthandler）==")
            os.kill(pid, signal.SIGABRT)
            time.sleep(15)
            if alive():
                os.kill(pid, signal.SIGKILL)
    except OSError:
        pass
    break
"""


def _beat():
    """主程式還活著：最多每秒碰一下心跳檔（監看員看它多久沒更新）。"""
    f = _HB["file"]
    if f is None:
        return
    now = time.monotonic()
    if now - _HB["w"] < 1.0:
        return
    _HB["w"] = now
    try:
        with open(f, "a", encoding="utf-8"):
            pass
        os.utime(f, None)
    except OSError:
        pass


def _py_sampler():
    """雲端 Mac：主程式 60 秒沒有回來等畫面時，看 10 秒主執行緒「正在跑哪個 Python 函式」（Tk 卡在重畫迴圈裡時，
    中間偶爾會叫到我們的程式：是誰一直讓畫面重排）。主程式在 Tk 裡面時不拿 GIL，這個執行緒才看得到。"""
    from collections import Counter
    main = threading_main_ident()
    while _HB["file"] is not None:
        time.sleep(1)
        if time.monotonic() - _HB["w"] < 60:
            continue
        calls, n, tk_only = Counter(), 0, 0
        t0 = time.monotonic()
        while time.monotonic() - t0 < 10:
            f = sys._current_frames().get(main)
            chain = []
            while f is not None and len(chain) < 4:
                co = f.f_code
                name = f"{os.path.basename(co.co_filename)}:{co.co_name}"
                if name.endswith((":_drain", ":_upd")):
                    break
                if not name.startswith("__init__.py:"):
                    chain.append(name)
                f = f.f_back
            n += 1
            if chain:
                calls[" ← ".join(chain)] += 1
            else:
                tk_only += 1
            time.sleep(0.005)
        top = "\n    ".join(f"{c} 次：{k}" for k, c in calls.most_common(10)) or "（沒有）"
        print(f"\n== 卡住時主執行緒在跑的 Python（10 秒看了 {n} 次；{tk_only} 次在 Tk 內部）==\n    {top}", flush=True)
        try:                                   # v0.84：再印一次每個執行緒完整的呼叫堆疊（卡在同一個呼叫裡時，上面的取樣只會是「在 Tk 內部」）
            import faulthandler
            print("== 卡住時每個執行緒的呼叫堆疊 ==", file=sys.stderr, flush=True)
            faulthandler.dump_traceback(file=sys.stderr, all_threads=True)
            sys.stderr.flush()
        except Exception:
            pass
        return


def threading_main_ident():
    import threading
    return threading.main_thread().ident


def _start_supervisor(log):
    import faulthandler
    import subprocess
    if _HB["file"] is not None:
        return
    try:
        faulthandler.enable(all_threads=True)                 # 監看員送 SIGABRT 時印出每個執行緒在做什麼
        f = os.path.join(tempfile.gettempdir(), f"magic_selftest_hb_{os.getpid()}")
        if os.path.exists(f):
            os.remove(f)
        kw = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {}
        subprocess.Popen([sys.executable, "-I", "-c", _SUPERVISOR, str(os.getpid()), f, str(HANG_LIMIT)], **kw)
        _HB["file"] = f                                       # 第一次等畫面時才建立心跳檔（之前的檢查沒有視窗）
        if sys.platform in ("darwin", "win32") and os.environ.get("CI"):     # v0.84：雲端 Windows 也看（v0.83.0 第一輪卡了 152 秒，沒有線索）
            import threading
            threading.Thread(target=_py_sampler, name="magic-py-sampler", daemon=True).start()
    except Exception as e:
        log(f"（卡住監看員開不起來：{e}）")


def _stop_supervisor():
    f, _HB["file"] = _HB["file"], None
    if f:
        try:
            os.remove(f)
        except OSError:
            pass


def _upd(w, limit=UPD_LIMIT):
    """自我測試統一用這個等畫面（取代 root.update()）：事件一直來、做不完時，limit 秒後判定沒通過，
    並印出當時在忙什麼（哪些 Python 函式一直被叫、排隊的工作、開著的視窗），不會整個卡住。"""
    ok, n = _drain(w, limit)
    if not ok:
        raise TkStuck(f"畫面一直有事情做、停不下來（{limit:.0f} 秒內處理了 {n} 個事件）\n      " +
                      "\n      ".join(_stuck_info(w) + _ui_state(w)))
    if _winsys(w) != "aqua":
        w.update()          # Windows、Linux：再呼叫一次真的 update（Linux 會和 X 同步，視窗大小才是最新的）；從沒卡過


_WINSYS = {}


def _winsys(w):
    if "v" not in _WINSYS:
        try:
            _WINSYS["v"] = str(w.tk.call("tk", "windowingsystem"))
        except Exception:
            _WINSYS["v"] = ""
    return _WINSYS["v"]


def _slow_frame_why(slow, n):
    """動畫最慢那一格在做什麼：花最多時間的函式（自己花的時間），給 Claude 查原因。"""
    dt, pr, k = slow
    if pr is None:
        return ""
    try:
        import pstats
        st = pstats.Stats(pr)
        rows = []
        for (fn, line, name), (cc, nc, tt, ct, callers) in st.stats.items():
            rows.append((ct, tt, f"{os.path.basename(fn)}:{line}:{name}" if line else name))
        top_ct = sorted(rows, reverse=True)[:8]
        top_tt = sorted(rows, key=lambda r: r[1], reverse=True)[:5]
        return (f"最慢的是第 {k} / {n} 格（{dt * 1000:.0f} ms）。含呼叫：" +
                "、".join(f"{nm} {ct * 1000:.0f}" for ct, tt, nm in top_ct) +
                "。自己花：" + "、".join(f"{nm} {tt * 1000:.0f}" for ct, tt, nm in top_tt) + "（ms）")
    except Exception as e:
        return f"（讀不到最慢那一格在做什麼：{e}）"


def _stuck_info(w, budget=1.5):
    """卡住的時候再看 budget 秒：一直被叫的 Python 函式（沒有 = 都在 Tk 內部：重畫或排版）、排隊中的工作。"""
    import _tkinter
    from collections import Counter
    calls, jobs, wids, geo = Counter(), Counter(), Counter(), Counter()
    seq = Counter()
    t0 = time.perf_counter()
    geo_names = {"configure", "config", "pack_configure", "grid_configure", "place_configure", "pack_forget",
                 "grid_remove", "grid_forget", "place_forget", "paneconfigure", "sash_place", "itemconfigure",
                 "coords", "geometry", "wm_geometry", "update_idletasks", "lift", "tkraise"}

    def prof(frame, event, arg):
        if event == "call":
            co = frame.f_code
            calls[f"{os.path.basename(co.co_filename)}:{co.co_name}"] += 1
            if co.co_name in geo_names and co.co_filename.endswith("__init__.py"):   # 誰在改版面（呼叫的那一行）
                b = frame.f_back
                if b is not None and not b.f_code.co_filename.endswith("__init__.py"):
                    geo[f"{os.path.basename(b.f_code.co_filename)}:{b.f_lineno} {co.co_name}"] += 1
                    if time.perf_counter() - t0 > budget / 2:          # 後半段（穩定一直重複的那一圈）的完整呼叫鏈
                        chain, f_ = [], b
                        while f_ is not None and len(chain) < 6:
                            fn_ = os.path.basename(f_.f_code.co_filename)
                            if fn_ not in ("selftest.py",):
                                chain.append(f"{fn_}:{f_.f_lineno}")
                            f_ = f_.f_back
                        tgt = frame.f_locals.get("self")
                        seq[f"{co.co_name} {str(tgt)[-45:] if tgt is not None else ''} ← {' ← '.join(chain)}"] += 1
            if not co.co_filename.endswith("__init__.py"):          # v0.64：一直被碰的是哪些元件（找出互相擠來擠去的那一塊）
                loc = frame.f_locals
                o = loc.get("self", loc.get("w"))
                if o is not None and hasattr(o, "_w") and hasattr(o, "tk"):
                    wids[f"{type(o).__name__}.{co.co_name}@{os.path.basename(co.co_filename)}:{co.co_firstlineno} "
                         f"{str(o)[-70:]}"] += 1
    evs = Counter()                                         # v0.64：哪些元件一直收到 <Configure> / <Map>（誰在一直改大小）
    geos = {}
    seqs = ("<Configure>", "<Map>", "<Unmap>", "<Visibility>", "<Expose>")
    bids = []
    for sq in seqs:
        try:
            def cnt(e, sq=sq):
                try:
                    evs[f"{sq} {e.widget} {getattr(e, 'width', '')}x{getattr(e, 'height', '')}"] += 1
                    if sq == "<Configure>":                            # 大小或位置一直在兩種以上之間跳的元件
                        geos.setdefault(str(e.widget), set()).add(
                            f"{e.width}x{e.height}+{getattr(e, 'x', '?')}+{getattr(e, 'y', '?')}")
                except Exception:
                    pass
            bids.append((sq, w.bind_all(sq, cnt, add="+")))
        except Exception:
            pass
    t0 = time.perf_counter()
    n = 0
    sys.setprofile(prof)
    try:
        while time.perf_counter() - t0 < budget:
            try:
                for aid in w.tk.splitlist(w.tk.call("after", "info")):
                    script, kind = w.tk.splitlist(w.tk.call("after", "info", aid))
                    jobs[f"{kind}:{str(script)[-40:]}"] += 1
            except Exception:
                pass
            for _ in range(300):
                if not w.tk.dooneevent(_tkinter.DONT_WAIT):
                    break
                n += 1
    finally:
        sys.setprofile(None)
        for sq, bid in bids:
            try:
                w.unbind_all(sq) if not bid else w.tk.call("bind", "all", sq,
                                                           "\n".join(ln for ln in str(w.tk.call("bind", "all", sq)).split("\n")
                                                                     if bid not in ln))
            except Exception:
                pass
    out = [f"再看 {budget:.1f} 秒又處理了 {n} 個事件"]
    top = [f"{k} ×{v}" for k, v in calls.most_common(8) if not k.startswith(("__init__.py:_", "threading.py"))]
    out.append("一直被叫的 Python 函式：" + ("、".join(top) if top else "沒有（都在 Tk 內部：重畫、排版或系統的視窗事件）"))
    out.append("排隊中的工作：" + ("、".join(f"{k} ×{v}" for k, v in jobs.most_common(6)) or "沒有"))
    if wids:
        out.append("一直被碰的元件：" + "、".join(f"{k} ×{v}" for k, v in wids.most_common(12)))
    if geo:
        out.append("一直在改版面的地方：" + "、".join(f"{k} ×{v}" for k, v in geo.most_common(10)))
    if seq:
        out.append("後半段一直在改版面的呼叫鏈：\n        " + "\n        ".join(f"×{v} {k}" for k, v in seq.most_common(20)))
    jump = sorted(((k, v) for k, v in geos.items() if len(v) > 1), key=lambda kv: (kv[0].count("."), kv[0]))
    if jump:
        out.append("大小 / 位置一直在變的元件（最外層的先列）：\n        " + "\n        ".join(
            f"{k[-80:]}：{' / '.join(sorted(v)[:4])}" for k, v in jump[:12]))
    if evs:
        top_ = Counter()
        for k, v in evs.items():
            sq, path = k.split(" ", 1)[0], k.split(" ")[1]
            top_[f"{sq} {'.'.join(path.split('.')[:4])}"] += v
        out.append("視窗事件（依上層分）：" + "、".join(f"{k} ×{v}" for k, v in top_.most_common(8)))
        out.append("一直收到的視窗事件：" + "、".join(f"{k.split(' ')[0]} …{k.split(' ')[1][-50:]} {k.split(' ')[-1]} ×{v}"
                                                   for k, v in evs.most_common(10)))
    return out


def _ui_state(w):
    """畫面當時的狀態（文字）：Tk 版本、主視窗、頁面、狀態列、誰在算、開著的小視窗、焦點、排隊的工作。"""
    import tkinter as tk
    out = []
    try:
        root = w.winfo_toplevel()
        while root.master is not None:
            root = root.master
        out.append(f"Tk {root.tk.call('info', 'patchlevel')}（{root.tk.call('tk', 'windowingsystem')}）"
                   f"　主視窗 {root.winfo_width()}×{root.winfo_height()}（{root.state()}）")
    except Exception as e:
        return [f"（讀不到畫面狀態：{e}）"]
    app = _CUR.get("app")
    if app is not None and not getattr(app, "dead", False):
        try:
            out.append(f"頁面：{app.state.get('instrument')}　狀態列：{app.status_var.get()[:150]}")
            busy = [k for k, p in app.pages.items() if getattr(p, "busy", None) is not None]
            jobs = [k for k, p in app.pages.items() if getattr(p, "_plot_job", None) is not None]
            if busy or jobs:
                out.append(f"正在算：{'、'.join(busy) or '—'}　等著重畫：{'、'.join(jobs) or '—'}")
            ai = getattr(app, "ai", None)
            if ai is not None and ai.level != "off":
                out.append(f"AI 連線：{ai.level}（正在做：{(ai.active or {}).get('title', '—')}）")
        except Exception as e:
            out.append(f"（讀軟體狀態時出錯：{e}）")
    try:
        tops = [t for t in _walk(root) if isinstance(t, tk.Toplevel) and t.winfo_exists() and t.winfo_ismapped()]
        for t in tops[:8]:
            out.append(f"開著的小視窗：{t.title() or '（沒有標題）'}［{t.winfo_class()}］{t.winfo_width()}×{t.winfo_height()}")
        f = root.focus_get()
        out.append(f"焦點：{f.winfo_class() + ' ' + str(f) if f is not None else '沒有（軟體不在最前面）'}")
        n_after = len(root.tk.splitlist(root.tk.call("after", "info")))
        out.append(f"排隊中的工作：{n_after} 個")
    except Exception as e:
        out.append(f"（讀視窗時出錯：{e}）")
    return out


def _afm_axes_ok(page, where):
    """AFM：色條緊貼在影像右邊、影像和 profile 都在圖裡面。"""
    out = []
    fig = page.fig
    W = fig.bbox.width
    a, c = page.ax_img.get_position(), page.ax_cb.get_position()
    gap = (c.x0 - a.x1) * W
    if not (0 <= gap <= 0.3 * fig.dpi):
        out.append(f"{where}：AFM 的色條離影像 {gap:.0f} px（應該緊貼在右邊）")
    for name, ax in (("影像", page.ax_img), ("色條", page.ax_cb), ("profile", page.ax_pr)):
        if not ax.get_visible():
            continue
        p = ax.get_position()
        if p.x0 < -0.001 or p.y0 < -0.001 or p.x1 > 1.001 or p.y1 > 1.001:
            out.append(f"{where}：AFM 的{name}跑出圖外 {tuple(round(v, 3) for v in p.bounds)}")
    if out:
        _figure_problem(out, page.canvas)
    return out


def _gui_cjk_wrap(app, root, pump):
    """v0.13.1：中英混排換行：不會在空白處斷開、第一行只剩幾個字；「，」「）」不放行首；讀文字拿到原本的。"""
    import tkinter as tk
    from .gui import cjk_wrap
    from .gui import theme as _T
    assert cjk_wrap._installed, "中英混排的換行沒有裝上（App 一開始要呼叫 cjk_wrap.install_tk()）"
    t = ("⚠ 左右邊緣差 3.54 nm：頂面不平（可能是楔形、氣泡、殘膠，或校正沒有去乾淨），可以換位置、或用平台框選比較；"
         "像 Gwyddion 的 Three Point Level：在影像上拖綠色十字移動（或打座標）")
    win = tk.Toplevel(root)
    try:
        wl = _T.px(300)
        lab = tk.Label(win, text=t, wraplength=wl, justify="left", anchor="w", font=_T.font(9))
        lab._no_wrap = True                    # 小視窗會自動把長文字設成跟著寬度換行：這個標籤要自己控制寬度
        lab.pack(fill="x")
        _upd(root)
        spec = lab.cget("font")

        def meas(x):
            return int(lab.tk.call("font", "measure", spec, "-displayof", lab, x))

        def check(src, width, what):
            shown = str(lab.tk.call(lab._w, "cget", "-text"))
            assert lab.cget("text") == src, f"{what}：cget 應該拿到原本的文字"
            lines = shown.split("\n")
            assert shown.replace("\n", "").replace(" ", "") == src.replace(" ", ""), f"{what}：換行時字被改掉了"
            assert len(lines) >= 2, f"{what}：應該換行（{len(lines)} 行）"
            for ln in lines:
                assert meas(ln) <= width + 1, f"{what}：「{ln}」比換行寬度 {width} 寬（{meas(ln)}）"
            for ln in lines[:-1]:
                assert meas(ln) >= 0.7 * width, f"{what}：「{ln}」太短（{meas(ln)} / {width}）：在空白處斷開了"
            for ln in lines[1:]:
                assert ln[:1] not in cjk_wrap.CLOSE, f"{what}：「{ln[:6]}…」標點在行首"
            for ln in lines[:-1]:
                assert ln[-1:] not in cjk_wrap.OPEN, f"{what}：「…{ln[-6:]}」括號在行尾"
        check(t, wl, "建立時")
        t2 = t + "，再多一點字看看會不會重排"
        lab.configure(text=t2)
        _upd(root)
        check(t2, wl, "改文字")
        lab["wraplength"] = _T.px(220)
        _upd(root)
        check(t2, _T.px(220), "改寬度")
        lab.configure(wraplength=0)
        _upd(root)
        assert str(lab.tk.call(lab._w, "cget", "-text")) == t2, "不換行時應該顯示原本的文字"
        # fit_label 的元件（跟著欄位寬度換行）也一樣
        from .gui.widgets import fit_label
        lab2 = fit_label(tk.Label(win, text=t, justify="left", anchor="w", font=_T.font(9)))
        lab2.pack(fill="x")
        win.geometry(f"{_T.px(320)}x{_T.px(300)}")
        _upd(root)
        pump(lambda: False, 0.3)
        shown = str(lab2.tk.call(lab2._w, "cget", "-text"))
        assert lab2.cget("text") == t
        wl2 = int(float(str(lab2.tk.call(lab2._w, "cget", "-wraplength")) or 0))
        assert wl2 > 0 and "\n" in shown, f"fit_label 的元件應該換行（寬 {wl2}）"
        for ln in shown.split("\n")[:-1]:
            assert meas(ln) >= 0.6 * wl2, f"fit_label：「{ln}」太短（{meas(ln)} / {wl2}）"
    finally:
        win.destroy()


def _gui_stuck_diag(app, root, pump):
    """畫面卡住時的說明：故意做一個停不下來的事件（after(0) 一直排自己），等畫面的函式要在時間內停下、
    判定沒通過，並說出是哪個函式一直被叫、畫面當時的狀態（以前 Mac 會整個卡 20 分鐘，什麼都看不到）。

    不能用 after_idle：Mac 的 Tk 在系統叫它重畫時（drawRect → generateExposeEvents）會在裡面把 idle 工作做到
    一個都不剩才回來，after_idle 一直排自己 = 那一次呼叫永遠不會回來，Python 拿不回控制權（雲端 sample 看到的）。
    這也是 Mac 偶爾卡住的機制：idle 工作一直產生新的 idle 工作（例如排版 → 大小變了 → 又排一次）。"""
    stop = {"v": False}
    t_end = time.perf_counter() + 20                       # 保險：最多 20 秒一定停

    def magic_storm():
        if not stop["v"] and time.perf_counter() < t_end:
            root.after(0, magic_storm)
    root.after(0, magic_storm)
    t0 = time.perf_counter()
    msg = ""
    try:
        _upd(root, limit=1.0)
    except TkStuck as e:
        msg = str(e)
    finally:
        stop["v"] = True
    _upd(root)
    assert msg, "事件一直來的時候，等畫面的函式沒有停下來"
    assert time.perf_counter() - t0 < 8, f"停下來花太久：{time.perf_counter() - t0:.1f} 秒"
    assert "magic_storm" in msg and "主視窗" in msg and "頁面：" in msg, msg[:600]


def _gui_fail_shot(app, root, pump):
    """v0.13.0：排版沒過時會截一張那個視窗的畫面，被切掉的地方畫紅框（存在 logs，receive.log 旁邊）。"""
    global _SHOT_DIR
    import tkinter as tk
    saved_dir, saved_shots = _SHOT_DIR, _SHOTS[:]
    del _SHOTS[:]                                  # 前面已經截滿 6 張（別的項目沒過）時也要能測
    n0 = 0
    folder = TMP.mkdtemp(prefix="magic_shot_")
    _SHOT_DIR = folder
    win = tk.Toplevel(root)
    try:
        win.geometry("+40+40")
        box = tk.Frame(win, width=60, height=30, bg="white")
        box.pack(padx=20, pady=20)
        box.pack_propagate(False)
        tk.Label(box, text="這一行字很長一定會被切掉的標籤", bg="white").pack(side="left")
        pump(lambda: win.winfo_ismapped(), 3)
        pump(lambda: False, 0.3)
        bad = _layout_audit(win, "截圖測試")
        assert bad and "截圖測試" in bad[0], f"這個標籤應該被判定成被切掉：{bad}"
        if len(_SHOTS) == n0:
            if sys.platform in ("win32", "darwin"):
                raise AssertionError("排版沒過時沒有截到畫面")
            return "（這台電腦不能截圖，略過）"
        fp, title = _SHOTS[-1]
        assert os.path.dirname(fp) == folder and os.path.isfile(fp) and "截圖測試" in title, _SHOTS[-1]
        assert os.path.isfile(os.path.join(folder, "selftest_fail.txt"))
        from PIL import Image
        im = Image.open(fp).convert("RGB")
        red = sum(1 for px in im.getdata() if px[0] > 200 and 40 < px[1] < 100 and 40 < px[2] < 100)
        assert red > 30, f"截圖上要有紅框標出被切掉的地方（紅色點 {red} 個）"
        return f"{os.path.basename(fp)} {im.size[0]}×{im.size[1]}，紅框 {red} 點"
    finally:
        _SHOTS[:] = saved_shots
        _FAIL_SRC.discard("_gui_fail_shot")
        _SHOT_DIR = saved_dir
        win.destroy()
        shutil.rmtree(folder, ignore_errors=True)


def _gui_safe_destroy(root):
    """v0.12.8：別的程式排了「script 是 Tcl 物件」的 after（例如 matplotlib 工具列的提示框）時，
    刪掉元件不能出錯（你電腦上：unhashable type: '_tkinter.Tcl_Obj'，滑鼠移過 Raman 圖的工具列時跳出來）。"""
    import tkinter as tk
    aid = root.tk.call("after", 600000, ("set", "magic_selftest_x", "1"))      # tuple → Tcl 的 list 物件
    try:
        script = root.tk.splitlist(root.tk.call("after", "info", aid))[0]
        w = tk.Frame(root)
        w.bind("<Configure>", lambda e: None)                                  # 有註冊 Tcl 指令的元件
        w.after(600000, lambda: None)                                          # 自己的 after：刪掉時要一起取消
        mine = [a_ for a_ in root.tk.splitlist(root.tk.call("after", "info"))
                if str(root.tk.splitlist(root.tk.call("after", "info", a_))[0]) in {str(c) for c in w._tclCommands}]
        w.destroy()                                                            # 以前這裡會 TypeError
        left = [str(a_) for a_ in root.tk.splitlist(root.tk.call("after", "info"))]
        assert all(str(a_) not in left for a_ in mine), "刪掉元件時，它自己的 after 要一起取消"
        assert str(aid) in left, "別人的 after 不能被取消"
        del script
    finally:
        root.tk.call("after", "cancel", aid)


def _gui_samples_mid_fit(app, root, pump):
    """v0.44：樣品頁中間的「⚠ 待確認」區塊：視窗矮、或記住的分隔線拉得很低時，「✎ 修改這一步」不能被切一半
    （你電腦上 1101x664 出現過高 19 < 需要 27）。分隔線往上移、上面的時間軸讓出空間。"""
    from .gui.app import min_window
    pg = app.pages["Samples"]
    app.segment.select("Samples")
    vp = pg._mid_paned
    geo, old_min = root.geometry(), root.minsize()
    mw_, mh_ = min_window(root.winfo_screenwidth(), root.winfo_screenheight())
    old_sel = tuple(pg.tree.selection())
    fake, open0 = None, pg.st.get("rv_open")
    pg.st["rv_open"] = True                              # v0.108：視窗矮時預設收成一行，這裡看展開的時候
    pg._rv_fit()
    if pg._rv_empty:                                     # v0.70：沒有待確認時整塊收起來 → 先放一筆假的（不存檔）
        import copy as _copy
        from .fab import records as R_
        assert not pg.rv_edit.winfo_ismapped(), "沒有待確認時「✎ 修改這一步」要收起來"
        if not old_sel and pg.tree.get_children():
            pg.tree.selection_set(pg.tree.get_children()[0])
            pump(lambda: False, 0.3)
        fake = _copy.deepcopy(pg.record() or {})
        fake.setdefault("review", [])
        R_.add_review(fake, "自我測試：假的待確認（不存檔）")
        pg._fill_reviews(fake)
        pump(lambda: False, 0.3)
        _upd(root)
        assert not pg._rv_empty and pg.rv_edit.winfo_ismapped(), "有待確認時「✎ 修改這一步」要出現"
    try:
        _minsize(root, 400, 300)
        for hh in (mh_ - 16, mh_ - 80):
            _geo(root, "%dx%d" % (mw_, hh))
            pump(lambda: False, 0.3)
            _upd(root)
            H = vp.winfo_height()
            vp.set_sash(0, H - 12)                       # 像記住的位置拉到最下面
            pump(lambda: False, 0.3)
            _upd(root)
            pump(lambda: False, 0.2)
            b = pg.rv_edit
            assert b.winfo_ismapped(), "「✎ 修改這一步」不見了"
            assert b.winfo_height() + 3 >= b.winfo_reqheight(), \
                f"{mw_}x{hh}：「✎ 修改這一步」被切掉（高 {b.winfo_height()} < 需要 {b.winfo_reqheight()}）"
            bad = _layout_audit(pg.mid, f"{mw_}x{hh} 樣品頁中間（分隔線拉到最下面）")
            assert not bad, bad
    finally:
        if open0 is None:
            pg.st.pop("rv_open", None)
        else:
            pg.st["rv_open"] = open0
        _minsize(root, *old_min)
        _geo(root, geo)
        if fake is not None:
            pg._fill_reviews(pg.record() or {})
        if tuple(pg.tree.selection()) != old_sel:
            pg.tree.selection_set(old_sel)
        pump(lambda: False, 0.3)
        _upd(root)


def _gui_samples_left_fit(app, root, pump):
    """v0.12.4：樣品頁左欄很擠時（字型比較高的 Windows、視窗最小再矮一點），縮的是樣品清單，
    下面的「⚠ 待確認」「範例樣品」「⇓ 從試算表匯入」不能被切掉（你電腦上 1101x664 出現過「✓ 沒有待確認」被切掉）。
    雲端的字型比較矮、看不出來：這裡讓清單「要」很高來模擬。"""
    from .gui.app import min_window
    pg = app.pages["Samples"]
    app.segment.select("Samples")
    geo, old_min = root.geometry(), root.minsize()
    mw_, mh_ = min_window(root.winfo_screenwidth(), root.winfo_screenheight())
    old_h = pg.tree.cget("height")
    try:
        _minsize(root, mw_, mh_ - 16)
        _geo(root, "%dx%d" % (mw_, mh_ - 16))
        pg.tree.configure(height=40)
        pump(lambda: False, 0.4)
        _upd(root)
        # v0.70：上面兩行畫在一張畫布上（FileHead，固定兩行高）：「選資料夾 / ◷ / ↻ / ⚙ / ?」都畫得出來、按得到
        _upd(root)
        pg.head.redraw()
        for b_ in [w for w, _l in pg.head.items]:
            assert pg.head.box_of(b_) is not None, f"樣品頁左上「{b_.cget('text')}」沒有畫出來"
        bottom = pg.left.winfo_rooty() + pg.left.winfo_height()
        bar = pg.tools                                       # v0.124：這一排畫在一張畫布上
        bar.redraw()
        _upd(root)
        for b in [b_ for b_, _s in bar.items if b_ not in bar.hidden]:
            t, bx = b.cget("text"), bar.box_of(b)
            assert bar.winfo_ismapped() and bx is not None, f"樣品頁左欄很擠時「{t}」不見了"
            assert bx[3] <= bar.winfo_height() + 1 and bx[2] <= bar.winfo_width() + 1, f"樣品頁左欄很擠時「{t}」被切掉（{bx}，畫布 {bar.winfo_width()}×{bar.winfo_height()}）"
            assert bar.winfo_rooty() + bx[3] <= bottom + 1, f"樣品頁左欄很擠時「{t}」超出左欄"
    finally:
        pg.tree.configure(height=old_h)
        _minsize(root, *old_min)
        _geo(root, geo)
        _upd(root)
    pump(lambda: False, 0.3)
    _upd(root)
    assert pg.head.winfo_ismapped() and pg.head.box_of(pg.recent_btn) is not None


def _gui_v1060(app, root, pump):
    """v0.106「薄膜」外觀：分頁列一張畫布＋干涉色帶、圓角按鈕（字照舊）、圖都是不透明的（切頁快）、表頭對齊。"""
    import tkinter as tk
    from tkinter import ttk

    from .gui import icons as I
    from .gui import skin as K
    from .gui import theme as T
    from .gui import tips as _tp
    keep = app.state.get("instrument")
    try:
        # 1. 分頁列：一個元件；七頁都在；色帶在現在這一頁那一段是那一頁的顏色
        nav = app.segment
        assert not nav.winfo_children() and len(nav.buttons) == 7 == len(nav.boxes)
        app.switch("PPMS")
        nav.select("PPMS", notify=False)
        _upd(root)
        if T.FILM:
            from PIL import ImageTk
            i = nav.active
            assert nav.buttons[i][0] == "PPMS"
            im = ImageTk.getimage(app.film._imgs[i]).convert("RGB")
            x = nav.winfo_x() + (nav.boxes[i][0] + nav.boxes[i][2]) // 2
            got, want = im.getpixel((x, 0)), T.to_rgb_(T.FILM["PPMS"])
            assert max(abs(a - b) for a, b in zip(got, want)) <= 3, (got, want)
            assert im.size[0] == app.film.winfo_width()
        # 2. 按鈕：程式拿到的字、樣式都照舊；畫面上的符號換成圖
        top = tk.Toplevel(root)
        top.configure(bg=T.BG)
        b = ttk.Button(top, text="⇩ 存圖", style="Neutral.Small.TButton")
        b.pack()
        t = ttk.Button(top, text="沒有符號", style="Neutral.Small.TButton")
        t.pack()
        _upd(root)
        assert b.cget("text") == "⇩ 存圖" and b.cget("style") == "Neutral.Small.TButton" and b.cget("image") == ""
        assert str(top.tk.call(str(b), "cget", "-text")) == "存圖" and str(top.tk.call(str(b), "cget", "-image"))
        assert abs(b.winfo_reqheight() - t.winfo_reqheight()) <= 1, "有圖示的按鈕要一樣高"
        b.configure(text="⚙")
        assert b.cget("text") == "⚙" and str(top.tk.call(str(b), "cget", "-text")) == ""
        b.configure(text="關閉")
        assert not str(top.tk.call(str(b), "cget", "-image")) and str(top.tk.call(str(b), "cget", "-text")) == "關閉"
        # 3. 表格：欄位名稱和內容對齊
        tv = ttk.Treeview(top, columns=("a", "b"), show="headings")
        for c, an in (("a", "w"), ("b", "e")):
            tv.heading(c, text=c)
            tv.column(c, anchor=an)
        tv.pack()
        _upd(root)
        assert pump(lambda: str(tv.heading("a", "anchor")) == "w" and str(tv.heading("b", "anchor")) == "e", 3)
        top.destroy()
        # 4. 半透明的圖每次畫都要讀回畫面混色（切頁會慢好幾倍）：按鈕、欄位、圓角方塊的圖都要是不透明的
        from PIL import ImageTk
        bad = [k for k, v in K._cache(root).items() if isinstance(v, ImageTk.PhotoImage) and k[0] in ("el", "rr", "ck", "cc")
               and "A" in ImageTk.getimage(v).getbands() and ImageTk.getimage(v).getchannel("A").getextrema()[0] < 255]
        assert len(bad) <= 6, ("這些圖要給底色（on=）", bad[:5])            # 首頁大圖上的按鈕除外
        # 5. 點了下拉、馬上收起來：清單不能自己留在畫面上（下一次點擊會被它吃掉）
        pan = app.page("PPMS").panel()
        key = next((k for k in pan.visible_keys() if pan.defs[k].kind in ("choice", "column")), None)
        assert key is not None
        pop = str(pan.widgets[key]) + ".popdown"
        posted = lambda: bool(int(root.tk.call("winfo", "exists", pop))) and bool(int(root.tk.call("winfo", "ismapped", pop)))     # noqa: E731
        pan.edit(key)
        pan.end_edit()
        pump(lambda: False, 0.2)
        assert not posted(), "收起來之後清單又自己打開"
        # 6. 分析清單：每個功能一張自己的小圖
        fl = app.page("PPMS").features
        assert fl.cards and all(c.get("drawn") for n, c in fl.cards.items() if n in I.FEATURE)
        assert _tp.label_of(app.set_btn).strip() == "⚙ 設定"
    finally:
        if keep:
            app.segment.select(keep)


def _gui_v1070(app, root, pump):
    """v0.107：說明卡片的插圖重畫（字不超出、看得清楚）、提示列的說明收成一個選單、AFM / Flake / 樣品頁一句話說結論。"""
    from .gui import guidebar as GB
    from .gui.app import min_window
    from .gui.help_cards import HELP, open_help
    mode0, inst0, geo0 = app.state.get("ui_mode"), app.state.get("instrument"), root.winfo_geometry()
    ap = app.page("AFM")
    afm0 = (ap.folder, ap.st.get("file"), ap.meas_var.get())
    tmp = TMP.mkdtemp("magic_v1070_")
    try:
        # 1. 每一頁的說明卡片：圖都畫好了、字在圖裡面
        for k in HELP:
            win = open_help(app, k)
            assert pump(lambda: not win.pics, 40), (k, len(win.pics))
            for (card, _lab), (title, _t, _d) in zip(win.cards, HELP[k][1]):
                cv = next(w for w in card.winfo_children() if w.winfo_class() == "Canvas" and hasattr(w, "_art"))
                W, H = int(_tknum(cv.cget("width"))), int(_tknum(cv.cget("height")))
                assert abs(cv._art.width() - W) <= 1 and abs(cv._art.height() - H) <= 1, (k, title)
                for i in cv.find_all():
                    if cv.type(i) == "text":
                        b = cv.bbox(i)
                        assert b[0] >= -1 and b[1] >= -2 and b[2] <= W + 1 and b[3] <= H + 2, (k, title, cv.itemcget(i, "text"), b, (W, H))
            win.destroy()
        # 2. 提示列：排出來的按鈕最多四個；收起來的照樣找得到、閃得到
        gb = app.guide_bar
        app.switch("PPMS")
        gb.refresh(force=True)
        _upd(root)
        shown = [w for w in (gb.show_btn, gb.menu_btn, gb.find_btn, gb.close_btn, gb.tour_btn, gb.help_btn, gb.new_btn) if w.winfo_manager()]
        assert gb.menu_btn in shown and len(shown) <= 4 and gb.tour_btn not in shown, [str(w.cget("text")) for w in shown]
        assert len(gb.menu_items()) == (3 if gb.nnew else 2)
        assert GB._go_button(app, "App", "▶ 帶我走一次") and GB._go_button(app, "App", "❏ 看說明"), "功能搜尋要指得到收在選單裡的"
        # 3. AFM：一句話、數字收起來；點一下打開；完整模式和以前一樣
        app.set_ui_mode("完整")
        app.switch("AFM")
        from .testdata import afm_flake
        fp_ = afm_flake(os.path.join(tmp, "AFM"))
        ap.set_folder(os.path.dirname(fp_), select=fp_)
        assert pump(lambda: bool(ap.result), 30)
        ap.meas_var.set("line")
        ap._meas_changed()
        _upd(root)
        assert ap.res_box.winfo_ismapped() and (ap.band is None or not ap.band.winfo_manager())
        app.set_ui_mode("簡單")
        _upd(root)
        t = ap.thickness()[0]
        assert t and f"{t:.0f} nm" in ap.band.answer and "如果是 hBN" in ap.band.answer, (t, ap.band.answer)
        assert ap.band.winfo_ismapped() and not ap.res_box.winfo_manager()
        ap._band_click()
        _upd(root)
        assert ap.res_box.winfo_ismapped() and "收起" in ap.band.more
        ap._band_click()
        # 4. 樣品頁：做到哪一步 = 時間軸最下面那一步
        sp = app.page("Samples")
        app.switch("Samples")
        if sp.sample is not None:
            _upd(root)
            last = (sp.record(sp.sample).get("steps") or [None])[-1]
            state = (sp.record(sp.sample).get("status") or {}).get("state", "active")
            assert sp.band.winfo_ismapped() and (last is None or state == "measured" or K_step_name(last) in sp.band.answer), sp.band.answer
        else:
            assert sp.band is None or not sp.band.winfo_manager()
        # 5. Flake：檢查過才說檢查過；之後又改 → 又變成還沒檢查
        fp = app.page("Flake")
        assert fp.band is not None and fp.band.answer
        n = sum(a["n"] for a in fp.d["arrays"])
        fp._drc_seen = (fp._rev, [])
        fp.st["live_drc"], live0 = False, fp.st.get("live_drc")
        said = fp.say()["answer"]
        assert ("檢查過沒有問題" in said) == bool(n), (n, said)
        fp._rev += 1
        said = fp.say()["answer"]
        assert "檢查過" not in said, said
        if live0 is not None:
            fp.st["live_drc"] = live0
        # 6. 最小視窗：三頁都沒有被切掉；字在那一塊裡面
        _geo(root, "%dx%d" % min_window(root.winfo_screenwidth(), root.winfo_screenheight()))
        for k in ("AFM", "Samples"):
            app.segment.select(k)
            pump(lambda: False, 0.5)
            pg = app.page(k)
            _LAYOUT_EXTRA.extend(_layout_audit(pg.frames()[1], f"{k}（簡單模式、最小視窗）"))
            if pg.band is not None and pg.band.winfo_ismapped():
                for i in pg.band.find_all():
                    b = pg.band.bbox(i)
                    assert not b or (b[0] >= -1 and b[2] <= pg.band.winfo_width() + 2 and b[3] <= pg.band.winfo_height() + 2), (k, b)
        app.set_ui_mode("完整")
        _upd(root)
        assert not ap.band.winfo_manager() and ap.res_box.winfo_manager(), "完整模式要和以前一樣"
        assert not fp.band.winfo_manager()
    finally:
        app.state["ui_mode"] = mode0
        app.apply_ui_mode()
        _geo(root, geo0)
        ap.meas_var.set(afm0[2])
        if afm0[0] and os.path.isdir(afm0[0]):
            ap.set_folder(afm0[0], select=afm0[1])
            pump(lambda: ap.img is not None, 10)
        if inst0:
            app.segment.select(inst0)
        _upd(root)
        TMP.remove(tmp)


def _gui_v1080(app, root, pump):
    """v0.108：樣品頁「待確認」在時間軸看不到幾步時收成一行；Flake 說明卡片照步驟分組，打開不用捲目錄；步驟小動畫每一格夠快。"""
    import copy

    from .fab import records as R_
    from .gui import theme as T
    from .gui.app import min_window
    from .gui.help_cards import GROUPS, open_help
    sp = app.page("Samples")
    inst0, geo0, open0 = app.state.get("instrument"), root.winfo_geometry(), sp.st.pop("rv_open", None)
    try:
        # 1. 樣品頁：放一份假的紀錄（不存檔），10 步、3 個待確認
        app.segment.select("Samples")
        _upd(root)
        fake = {"steps": [], "review": []}
        for i in range(3):
            R_.add_review(fake, f"自我測試 {i}（不存檔）")
        sp.tl.delete(*sp.tl.get_children())
        for i in range(10):
            sp.tl.insert("", "end", iid=f"t{i}", values=(f"步驟 {i}", "", "", ""))
        sp._fill_reviews(fake)

        def rows():
            return sum(1 for i in sp.tl.get_children() if sp.tl.bbox(i))
        for size in (min_window(root.winfo_screenwidth(), root.winfo_screenheight()), (root.winfo_screenwidth() - 60, root.winfo_screenheight() - 80)):
            _geo(root, "%dx%d" % size)
            pump(lambda: False, 0.6)
            _upd(root)
            assert sp._rv_shown == sp._rv_wanted() and sp.rv_edit.winfo_ismapped() == sp._rv_shown == bool(sp.rv_list.winfo_ismapped()), size
            assert rows() >= sp.ROWS_MIN or not sp._rv_shown, (size, rows())
            _LAYOUT_EXTRA.extend(_layout_audit(sp.mid, f"樣品頁中間（待確認{'展開' if sp._rv_shown else '收起'}，{size[0]}x{size[1]}）"))
            for want in (not sp._rv_shown, sp._rv_shown) * 3:                   # 點一下展開 / 收起，來回三輪（第二次以後也要收得下去）
                sp.toggle_reviews()
                pump(lambda: False, 0.4)
                _upd(root)
                assert sp._rv_shown == want == bool(sp.rv_edit.winfo_ismapped()), (size, want)
                if want:
                    assert sp.rv_list.winfo_height() > 20, "展開要看得到清單"
                else:
                    assert sp._rvf.winfo_height() <= sp._rv_head.winfo_reqheight() + T.px(14), (sp._rvf.winfo_height(), "收起來只剩標題那一行")
            sp.st.pop("rv_open", None)
        fake2 = copy.deepcopy(fake)
        fake2["review"] = []
        sp._fill_reviews(fake2)                                                 # 都確認完了：一行，不能點開
        pump(lambda: False, 0.4)
        sp.toggle_reviews()
        assert not sp._rv_shown and "rv_open" not in sp.st and "沒有" in sp.rv_title.cget("text")
        # 2. 說明卡片：每一步打開，目錄不用捲
        fp = app.page("Flake")
        step0 = fp.step
        try:
            for i in range(5):
                fp.step = i
                win = open_help(app, "Flake")
                pump(lambda: False, 0.4)
                _upd(win)
                assert win.group == i and len(win.visible) == len(GROUPS["Flake"][i][1]), (i, win.visible)
                assert not win.toc_sf.sb.winfo_manager(), f"第 {i + 1} 步的目錄還要捲"
                win.destroy()
            win = open_help(app, "Flake", card=len(win.texts) - 1)
            pump(lambda: False, 0.4)
            assert win.group == len(GROUPS["Flake"]) - 1, "指定某一張 → 打開那一張在的那一組"
            _audit_window(win, "說明卡片（分組）", root)
            win.search_var.set("CSV")
            _upd(win)
            assert len({GB_ for GB_ in map(lambda k: next(g for g, (_t, ns) in enumerate(GROUPS["Flake"]) if any(
                win.texts[k].startswith(n_.lower() + " ") for n_ in ns)), win.visible)}) > 1, "打字要找全部的卡片，不是只找這一組"
            win.destroy()
        finally:
            fp.step = step0
        # 3. 步驟小動畫：字都在畫面裡
        for d in fp.demos:
            for t in (0.0, 0.5, 1.0):
                d.draw(t)
                for i in d.find_all():
                    b = d.bbox(i)
                    assert b[0] >= -1 and b[2] <= max(d.winfo_width(), T.px(220)) + 2, (d.key, t, b, d.winfo_width())
            d.draw(d.t)
    finally:
        if open0 is not None:
            sp.st["rv_open"] = open0
        if sp.sample is not None:
            sp._show_sample(sp.sample)
        else:
            sp._show_sample(None)
        _geo(root, geo0)
        if inst0:
            app.segment.select(inst0)
        _upd(root)


def _gui_v1110(app, root, pump):
    """v0.111：只看圖（F11、⤢）、複製圖、Tab 走得出文字結果、小螢幕清單多幾列、檔名省略中間、樣品頁按鈕都有字、
    F1 先列主畫面的功能、把檔案拖進來、開始卡片的圖、Raman 處理流程、AFM 影像不畫格線、設定的「也收試用版」。"""
    import shutil
    import tkinter as tk

    from .gui import clip as CL
    from .gui import dropfiles as DF
    from .gui import featuremap as FM
    from .gui import theme as T
    from .gui.app import min_window
    from .testdata import write_all as _wa
    tmp = TMP.mkdtemp("magic_v1110_")
    inst0, geo0, mode0 = app.state.get("instrument"), root.winfo_geometry(), app.state.get("ui_mode")
    used0, chan0 = list(app.state.get("used", [])), app.state.get("update_channel")
    pp, sq, ep, sp, af = (app.page(k) for k in ("PPMS", "SQUID", "Etching", "Samples", "AFM"))
    keep = (pp.data.folder, list(pp.data.selected_paths()), pp.current.name)
    keep_sq = (sq.data.folder, list(sq.data.selected_paths()))
    touched0 = {pg: pg.vpaned.touched for pg in (pp, ep)}
    grid0 = af.st.get("img_grid")

    def wait(sec=0.5):
        pump(lambda: False, sec)
        _upd(root)

    def rows(tree):
        h = tree.winfo_height()
        return sum(1 for i in tree.get_children() if tree.bbox(i) and tree.bbox(i)[1] + tree.bbox(i)[3] <= h + 1)
    try:
        d = os.path.join(tmp, "all")
        _wa(d)
        rt = os.path.join(d, "PPMS", "synthetic_300K_2K_300K.dat")
        app.set_ui_mode("完整")
        app.switch("PPMS")
        pp.select_analysis("R–T 與 Tc")
        pp.data.set_folder(os.path.join(d, "PPMS"), select=[rt])
        assert pump(lambda: pp.last is not None and pp.last["items"][0].path == rt, 30)
        wait()
        # 1. 只看圖：左邊兩欄收起來、圖變寬；再一次回到原本的位置；切到別頁會自己回來
        cw = app.right_host                              # 右邊那一欄（圖本身有最小大小，視窗小的時候比欄寬、用捲的看，不能拿來比）
        w0, sash0 = cw.winfo_width(), [app.paned.get_sash(0), app.paned.get_sash(1)]
        def txt_h():
            return pp.right.vpaned.winfo_height() - pp.right.vpaned.get_sash(0)
        ts0 = txt_h()
        assert [t[0] for t in pp.right.toolbar.toolitems if t[0]][-2:] == ["Copy", "Focus"], "圖的工具列最後要有 ⧉ 複製、⤢ 只看圖"
        assert app.toggle_focus() is True
        wait()
        assert cw.winfo_width() >= w0 + sash0[1] - T.px(60), (w0, cw.winfo_width(), sash0)
        assert pp.right.toolbar.focus_on and not app.left_host.winfo_ismapped() and not app.mid_host.winfo_ismapped()
        _LAYOUT_EXTRA.extend(_layout_audit(app.right_host, "只看圖"))
        assert txt_h() < ts0 or ts0 <= T.px(80), "只看圖的時候文字結果要縮小、高度讓給圖"
        assert app.toggle_focus() is False
        wait(1.0)
        assert max(abs(app.paned.get_sash(i) - sash0[i]) for i in (0, 1)) <= 3 and abs(cw.winfo_width() - w0) <= 4, \
            ("左邊兩欄要回到原本的寬度", sash0, [app.paned.get_sash(0), app.paned.get_sash(1)])
        assert abs(txt_h() - ts0) <= 4 and not pp.right.toolbar.focus_on, ("文字結果要回到原本的高度", ts0, txt_h())
        app.toggle_focus(True)
        wait(0.3)
        app.switch("SQUID")
        wait(0.4)
        assert not app.focus_on and app.mid_host.winfo_ismapped(), "切到別頁：左邊兩欄要回來"
        app.switch("PPMS")
        wait(0.4)
        # 2. 複製圖：照存圖的解析度畫得出來；真的放進剪貼簿只在雲端的 Windows 試（不動使用者的剪貼簿）
        img = CL.figure_image(pp.right.fig, dpi=80)
        assert img.size[0] > 100 and img.size[1] > 60 and len(CL.dib_bytes(img)) > 40
        if sys.platform != "win32":
            assert pp.copy_figure() is False, "不是 Windows：說清楚不能複製、請用存圖"
        elif os.environ.get("GITHUB_ACTIONS"):
            assert pp.copy_figure() is True and CL.has_image(), "Windows：圖要真的在剪貼簿裡"
        # 3. Tab：走到「文字結果」要出得來
        txt = pp.right.text
        assert getattr(txt, "_tab_out", False)
        txt.focus_force()
        wait(0.2)
        if root.focus_get() is txt:                       # 有的雲端電腦視窗拿不到鍵盤
            txt.event_generate("<Tab>")
            wait(0.2)
            assert root.focus_get() is not txt, "按 Tab 還卡在文字結果裡"
        # 4. 檔名：很長的省略中間、頭尾留著；「種類」都一樣就收起來；滑鼠停上去看得到完整的
        d2 = os.path.join(tmp, "long")
        os.makedirs(d2)
        long_name = "synthetic_" + "hBN_graphene_TaS2_" * 5 + "cooldown3_RT_2K.dat"
        shutil.copy(rt, os.path.join(d2, long_name))
        shutil.copy(rt, os.path.join(d2, "short_RT.dat"))
        pp.data.set_folder(d2, select=[os.path.join(d2, "short_RT.dat")])
        t = pp.data.tree
        assert pump(lambda: len(t.get_children()) == 2, 10)
        wait(0.6)
        iid = os.path.join(d2, long_name)
        show = t.set(iid, "show")
        assert t.set(iid, "name") == long_name, "完整的檔名要留著（別的程式照這一欄讀）"
        assert show != long_name and "…" in show and show.startswith("synthetic_") and show.endswith("2K.dat"), show
        assert t.set(os.path.join(d2, "short_RT.dat"), "show") == "short_RT.dat"
        assert "kind" not in list(t.cget("displaycolumns")) and list(t.cget("displaycolumns"))[0] == "show", t.cget("displaycolumns")
        assert t.xview() == (0.0, 1.0), "清單不能多一條橫向捲軸（會蓋住最後一列）"
        box = t.bbox(iid)
        if box:
            pp.data._name_tip(type("E", (), {"x": box[0] + 5, "y": box[1] + 3})())
            assert str(t._tip_text).split("\n")[0] == long_name, f"提示的第一行要是完整檔名：{t._tip_text!r}"
        pp.data.set_folder(os.path.join(d, "PPMS"), select=[rt])
        assert pump(lambda: len(t.get_children()) > 2 and pp.last is not None and pp.last["items"][0].path == rt, 30)
        # 5. 小螢幕：清單至少看得到 6 列（或參數區已經讓到最小）；蝕刻紀錄再把路徑那一行收起來。放大回來要復原
        if not ep.data.tree.get_children():
            app._demo_etching()
            wait(0.8)
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        small = min_window(sw, sh)
        big = (sw - 60, sh - 80)
        for size in (small, big):
            _geo(root, "%dx%d" % size)
            wait(0.8)
            for pg in (pp, ep):
                app.switch(pg.key)
                pg.vpaned.touched = False                 # 前面的測試指定過位置：這裡看的是「沒人動過」的時候
                pg._auto_sig = None
                pg._fit_split()
                wait(0.9)
                tree = pg.data.tree
                n = len(tree.get_children())
                if pg.vpaned.user_placed() or n == 0:
                    continue
                at_floor = pg._p_bottom.winfo_height() <= T.px(pg.BOTTOM_FLOOR) + 8
                assert rows(tree) >= min(n, pg.LIST_ROWS) or at_floor, \
                    (pg.key, size, rows(tree), n, pg._p_bottom.winfo_height(), pg.vpaned.winfo_height())
                assert pg._p_bottom.winfo_height() >= T.px(170) - 2 and pg._p_bf.winfo_ismapped(), "參數區的按鈕列不能被擠掉"
                _LAYOUT_EXTRA.extend(_layout_audit(app.mid_host, f"{pg.key} 中間欄（清單自動讓位，{size[0]}x{size[1]}）"))
            if getattr(ep.data, "_short", False):
                assert not ep.data.path_lab.winfo_manager() and "資料來源：" in (ep.data.source_cb._tip_text or ""), \
                    "路徑那一行收起來的時候，完整的路徑要在資料來源的提示裡"
            else:
                assert ep.data.path_lab.winfo_manager()
        # 5b. 有人指定過分隔線的位置（使用者拖的、別的程式放的）：自動讓位就不再動它
        app.switch("PPMS")
        wait(0.4)
        vp = pp.vpaned
        vp.set_sash(0, vp.fixed_need())
        wait(0.4)
        h1 = pp._p_bottom.winfo_height()
        pp._auto_sig = None
        pp._fit_split()
        wait(0.4)
        assert vp.touched and abs(pp._p_bottom.winfo_height() - h1) <= 3, "指定過的位置不能被自動改掉"
        vp.touched = False
        pp._auto_sig = None
        pp._fit_split()
        wait(0.5)
        # 6. 樣品頁：每個按鈕都有字；「擱置」「放棄」在「◐ 狀態 ▾」裡（真的按鈕還在、找得到）
        app.switch("Samples")
        wait(0.6)
        for size in (small, big):
            _geo(root, "%dx%d" % size)
            wait(0.8)
            for b in (sp.open_btn, sp.flake_btn, sp.ppt_btn, sp.qr_btn, sp.res_btn, sp.state_btn):
                bx = sp.cbtn.box_of(b)                       # v0.124：畫在畫布上
                assert bx is not None and bx[2] <= sp.cbtn.winfo_width() + 1 and bx[3] <= sp.cbtn.winfo_height() + 1, f"「{b.cget('text')}」沒有畫出來或被切掉：{bx}"
                for s_ in (str(b.cget("text")).strip(), sp.cbtn._short.get(b, "").strip() or "短的字"):
                    assert len(s_) >= 3 and sum(1 for ch in s_ if ch.isalnum()) >= 2, f"樣品頁的按鈕只剩圖示：{s_!r}"
            _LAYOUT_EXTRA.extend(_layout_audit(sp.cbtn, f"樣品頁按鈕列（{size[0]}x{size[1]}）"))
        assert not sp.hold_btn.winfo_manager() and not sp.ab_btn.winfo_manager() and sp.hold_btn._flash_proxy is sp.state_btn
        m = sp.build_state_menu()
        assert [m.entrycget(i, "label") for i in range(m.index("end") + 1)] == [str(sp.hold_btn.cget("text")), str(sp.ab_btn.cget("text"))]
        m.destroy()
        # 7. F1 沒打字：最前面 10 個是主畫面上的功能（或你用過的），不是小視窗裡的
        app.switch("PPMS")
        wait(0.4)
        f = app.open_finder()
        wait(0.4)
        g0 = f.tree.get_children()[0]
        first = [f.rows[c] for c in f.tree.get_children(g0)[:10]]
        cnt = FM.counts(app)
        assert first and all(not FM.in_dialog(e) or FM.uses(app, e, cnt) > 0 for e in first), [e[0] for e in first if FM.in_dialog(e)]
        f.var.set("只看圖")
        wait(0.3)
        assert any(f.rows[c][0] == "只看圖" for c in f.tree.get_children()), "F1 要找得到「只看圖」"
        f.destroy()
        # 8. 把檔案拖進來：和按「選檔案」一樣（自動認是哪一種、切到那一頁）。Windows 另外走一次真的拖放訊息
        sq_dir = os.path.join(d, "SQUID")
        sq_file = os.path.join(sq_dir, sorted(os.listdir(sq_dir))[0])
        assert app.drop_paths([sq_file]) >= 1
        assert pump(lambda: app.current is sq and sq_file in sq.data.selected_paths(), 20), "拖 SQUID 的檔：要切到 SQUID、選好那個檔"
        assert app.drop_paths([os.path.join(tmp, "沒有這個檔.dat")]) == 0
        assert app.drop_hint() == app.drop_ready
        if sys.platform == "win32":
            assert pump(lambda: app.drop_ready, 5), "Windows：主視窗要收得到拖進來的檔案"
            assert DF.fake_drop(root, [rt])
            assert pump(lambda: app.current is pp and rt in pp.data.selected_paths(), 20), "真的拖放訊息：要切到 PPMS、選好那個檔"
        else:
            assert not app.drop_ready
        app.switch("PPMS")
        wait(0.4)
        # 9. 開始卡片：圖跟著卡片的寬度重畫（以前沿用舊的寬度，右邊兩個圓角被切掉）
        from .gui.start_card import StartCard
        host = tk.Toplevel(root, bg=T.CARD)
        try:
            host.geometry("%dx%d" % (T.px(720), T.px(560)))
            sc = StartCard(host, app, "PPMS", lambda p_: None, lambda: None, lambda: None, title="開始：自我測試")
            sc.show()
            for w_ in (720, 520, 640):
                host.geometry("%dx%d" % (T.px(w_), T.px(560)))
                pump(lambda: False, 0.5)
                _upd(host)
                if sc._level == 0 and getattr(sc, "_pic_size", None):
                    assert abs(sc._pic_size[0] - (sc.winfo_width() - T.px(8))) <= 2, (w_, sc._pic_size, sc.winfo_width())
            assert ("拖進" in str(sc.example.cget("text"))) == bool(app.drop_ready), "可以拖放的電腦才寫那一句"
            sc.hide()
        finally:
            host.destroy()
        # 10. Raman 處理流程：格子前面不寫「→」
        rp = app.page("Raman")
        if rp.flow is not None and rp.flow.head.items:
            assert not any(str(t_).startswith("→") for t_, _o, _n in rp.flow.head.items)
        # 11. AFM 影像：預設不畫格線；打開才有，會記住
        app.switch("AFM")
        wait(0.5)
        if af.z is None:
            af.open_demo()
            assert pump(lambda: af.z is not None, 30)
            wait(0.8)

        def grid_lines():
            return sum(1 for ln in af.ax_img.get_xgridlines() + af.ax_img.get_ygridlines() if ln.get_visible())
        for on in (False, True, False):
            af.grid_var.set(on)
            af._grid_changed()
            wait(0.3)
            assert (grid_lines() > 0) == on and bool(af.st.get("img_grid")) == on, (on, grid_lines())
        # 12. 設定：「也收還在試用的新版本」
        from .gui.settings_dialog import SettingsDialog
        dlg = SettingsDialog(app, "連線與更新")
        wait(0.5)
        try:
            assert dlg.vars["_update_latest"].get() == (app.state.get("update_channel") == "latest")
            _audit_window(dlg, "設定（連線與更新，穩定版）", root)
        finally:
            dlg.destroy()
    finally:
        if grid0 is None:
            af.st.pop("img_grid", None)
        else:
            af.st["img_grid"] = grid0
        try:
            af.grid_var.set(bool(grid0))
        except Exception:                                    # noqa: BLE001
            pass
        if app.focus_on:
            app.toggle_focus(False)
        app.state["used"] = used0
        if chan0 is None:
            app.state.pop("update_channel", None)
        else:
            app.state["update_channel"] = chan0
        app.set_ui_mode(mode0 or "完整")
        pp.select_analysis(keep[2])
        if keep[0]:
            pp.data.set_folder(keep[0], select=keep[1])
        if keep_sq[0]:
            sq.data.set_folder(keep_sq[0], select=keep_sq[1])
        _geo(root, geo0)
        if inst0:
            app.switch(inst0)
        _upd(root)
        for pg, v in touched0.items():
            pg.vpaned.touched = v
        TMP.remove(tmp)


def _gui_v1120(app, root, pump):
    """v0.112：很多檔案的清單不卡、開設計檔時大照片在背景讀（復原、換設計都對）、AFM／樣品／Flake 的複製圖、AFM 按鈕列畫在畫布上。"""
    import json as _json

    from PIL import Image

    from .gui import clip as CL
    from .gui import flake_page as FPG
    from .gui import theme as T
    from .gui.app import min_window
    from .testdata import write_all as _wa
    tmp = TMP.mkdtemp("magic_v1120_")
    inst0, geo0, used0 = app.state.get("instrument"), root.winfo_geometry(), list(app.state.get("used", []))
    pp, af, sp, fp = (app.page(k) for k in ("PPMS", "AFM", "Samples", "Flake"))
    keep = (pp.data.folder, list(pp.data.selected_paths()))
    fk = (fp.d, fp.path, fp.dirty, fp.st.get("last_design"), fp.st.get("template"))
    big0, copy0 = FPG.BG_PHOTO_BYTES, CL.copy_image
    got = []

    def wait(sec=0.4):
        pump(lambda: False, sec)
        _upd(root)
    try:
        # 1. 400 個檔：整份清單更新一次要很快（v0.111.0 在雲端 Linux 300 個檔要 1.9 秒）
        d = os.path.join(tmp, "all")
        _wa(d)
        many = os.path.join(tmp, "many")
        os.makedirs(many)
        for i in range(400):
            with open(os.path.join(many, f"hBN_graphene_TaS2_cooldown{i:03d}_sampleA_RT_sweep_{i % 7}K.dat"), "w", encoding="utf-8") as fh_:
                fh_.write("x")
        app.switch("PPMS")
        pp.data.set_folder(many)
        assert pump(lambda: len(pp.data.tree.get_children()) == 400, 20)
        wait(0.6)
        ts = []
        for _ in range(3):
            t0 = time.perf_counter()
            pp.data._refit_names(force=True)
            ts.append((time.perf_counter() - t0) * 1000)
        assert min(ts) < 250 * perf_factor(), f"400 個檔名重新省略一次要 {min(ts):.0f} ms"
        first = pp.data.tree.get_children()[0]
        assert pp.data.tree.set(first, "show") and pp.data.tree.set(first, "name").endswith(".dat")
        pp.data.set_folder(os.path.join(d, "PPMS"))
        wait()
        # 2. Flake：照片大 → 先開好設計、背景讀照片，讀好自己放上來
        p1, p2 = os.path.join(tmp, "a.png"), os.path.join(tmp, "b.png")
        Image.new("RGB", (900, 700), "#7c5aa6").save(p1)
        Image.new("RGB", (800, 600), "#5a8fa6").save(p2)
        dd = _json.loads(_json.dumps(FPG.P._jsonable(FPG.P.new_design())))
        for p_ in (p1, p2):
            ph = FPG.P.new_photo(p_)
            ph["size"] = list(Image.open(p_).size)
            ph["affine"] = [[0.5, 0.0, 100.0], [0.0, -0.5, 600.0]]
            dd["photos"].append(ph)
        design = os.path.join(tmp, "x.flake.json")
        FPG.P.save(dd, design)
        app.switch("Flake")
        wait()
        FPG.BG_PHOTO_BYTES = 10
        fp.open_design(design, quiet=True)
        assert fp._photo_wait == {p1, p2} and not fp.canvas.photos, "大的照片不能在主執行緒讀"
        fp.d = _json.loads(_json.dumps(FPG.P._jsonable(fp.d)))          # 還在讀的時候按復原（設計換成另一份物件）：照片照樣要放上來
        assert pump(lambda: not fp._photo_wait and len(fp.canvas.photos) == 2, 20), (fp._photo_wait, len(fp.canvas.photos))
        fp._imgs.clear()
        fp._disp.clear()
        fp.open_design(design, quiet=True)                               # 讀到一半開別的設計：前一份的不能跑出來
        empty = _json.loads(_json.dumps(FPG.P._jsonable(FPG.P.new_design())))
        fp._load_d(empty, None, True)
        wait(1.0)
        assert not fp.canvas.photos and not fp._photo_wait and not fp._loading
        with open(p2, "wb") as fh_:
            fh_.write(b"not a picture, just some bytes")
        fp._imgs.clear()
        fp._disp.clear()
        fp.open_design(design, quiet=True)                               # 壞掉的照片：其他的照樣放上來，不會一直重讀
        assert pump(lambda: not fp._photo_wait, 20) and len(fp.canvas.photos) == 1 and fp._photo_bad == {p2}
        FPG.BG_PHOTO_BYTES = big0
        fp._imgs.clear()
        fp._disp.clear()
        fp.open_design(design, quiet=True)
        assert len(fp.canvas.photos) == 1 and not fp._photo_wait, "小的照片當場讀，和以前一樣"
        # 3. 複製圖：三頁都有（這裡攔下來看圖，不碰使用者的剪貼簿）
        CL.copy_image = lambda im, **k: got.append(im) or (True, "測試")
        fp.zoom_all()
        wait()
        assert fp.copy_figure() and got[-1].size == tuple(2 * v for v in fp.canvas.size())
        app.switch("AFM")
        if af.img is None:
            af.open_demo()
            assert pump(lambda: af.img is not None, 30)
        wait(0.8)
        n0 = len(got)
        app._copy_figure(None)                                           # Ctrl+Shift+C 走的那條
        assert len(got) == n0 + 1 and min(got[-1].size) > 300
        app.switch("Samples")
        wait(0.4)
        if sp.sample is None:
            assert sp.copy_figure() is False
        else:
            assert sp.copy_figure() and min(got[-1].size) > 300
        # 4. AFM 按鈕列：每顆都畫得出來、按得到；兩種視窗大小都不超出
        app.switch("AFM")
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        for size in (min_window(sw, sh), (sw - 60, sh - 80)):
            _geo(root, "%dx%d" % size)
            wait(0.7)
            row = af._out_row
            for b, _s in row.items:
                bx = row.box_of(b)
                assert bx is not None and bx[0] >= 0 and bx[2] <= row.winfo_width() + 1 and bx[3] <= row.winfo_height() + 1, (size, str(b.cget("text")), bx)
            assert row.winfo_height() <= T.px(110), row.winfo_height()
    finally:
        FPG.BG_PHOTO_BYTES, CL.copy_image = big0, copy0
        fp._load_d(fk[0], fk[1], True)
        fp.dirty = fk[2]
        for k_, v_ in (("last_design", fk[3]), ("template", fk[4])):
            if v_ is None:
                fp.st.pop(k_, None)
            else:
                fp.st[k_] = v_
        app.state["used"] = used0
        if keep[0]:
            pp.data.set_folder(keep[0], select=keep[1])
        _geo(root, geo0)
        if inst0:
            app.switch(inst0)
        _upd(root)
        TMP.remove(tmp)


def K_step_name(st):
    from .fab import steps as K
    return K.step_name(st)


def _gui_v1180(app, root, pump):
    """v0.118：⌕ 我想要… 也找得到樣品和檔案（編號、檔名），右邊有那筆資料的圖，Enter 直接打開；打的編號不會被記下來；AI 的截圖要塗掉。"""
    from .gui import datafind as DF
    from .gui import featuremap as FM
    from .gui import list_thumbs as LT
    from .gui import theme as T
    from .testdata import write_all as _wa
    tmp = TMP.mkdtemp("magic_v1180_")
    pp, sp = app.page("PPMS"), app.page("Samples")
    keep = (pp.data.folder, list(pp.data.selected_paths()), pp.current.name)
    inst0, used0, work0, filt0, st0 = app.state.get("instrument"), list(app.state.get("used", [])), app.state.get("recent_work"), sp.filter_var.get(), sp.state_var.get()
    f = None
    try:
        app.state["recent_work"] = []
        _wa(os.path.join(tmp, "all"))
        app.switch("PPMS")
        pp.data.set_folder(os.path.join(tmp, "all", "PPMS"))
        assert pump(lambda: _listed(pp.data, os.path.join(tmp, "all", "PPMS")), 15)
        if sp.lib is None or not sp.lib.samples:
            sp.open_demo()
        assert pump(lambda: sp.lib is not None and sp.lib.samples, 15)
        label, key = sp.lib.samples[-1]["label"], sp.lib.samples[-1]["key"]
        miss0 = [x["q"] for x in FM.misses(app).list()]
        f = app.open_finder()
        _upd(root)
        # 1. 檔名：列出來、先選它、右邊有那筆資料的圖和說明
        f.var.set("300k_2k")
        _upd(root)
        assert f.data_rows and f.tree.selection() == ("d0",) and f.rows["d0"][4] == ("file", os.path.normpath(
            next(i for i in pp.data.tree.get_children() if "300K_2K" in i))), (f.data_rows, f.tree.selection())
        _LAYOUT_EXTRA.extend(_layout_audit(f, "⌕ 我想要…（找到檔案）"))
        if f.preview.winfo_manager():
            assert pump(lambda: any("7.2 K" in f.preview.itemcget(i, "text").replace("\u00a0", " ") for i in f.preview.find_all() if f.preview.type(i) == "text"), 15), "右邊要有這個檔的說明"
        # 給 AI 的截圖：整個視窗塗掉
        from PIL import Image
        im = Image.new("RGB", (400, 300), "#ff0000")
        LT.cover(app, im, (f.winfo_rootx() - 50, f.winfo_rooty() - 50), 1.0)
        assert im.getpixel((60, 60)) != (255, 0, 0) and im.getpixel((10, 10)) == (255, 0, 0), "AI 的截圖不能有找到的檔名和圖"
        # 2. 功能的字照舊先選功能；兩種都有時，資料那一組收著、點一下打開
        f.var.set("hall")
        _upd(root)
        assert f.data_rows and f.tree.selection() == ("0",) and not f.tree.item("data", "open")
        f.toggle_group("data")
        _upd(root)
        assert f.tree.item("data", "open") and "d0" in f.tree.visible()
        f.pick_page("樣品與檔案")
        _upd(root)
        assert all(DF.is_data(e) for e in f.rows.values()) and f.rows, "只看樣品與檔案"
        f.pick_page("樣品與檔案")
        # 3. 樣品編號：Enter 到那一顆（被篩選濾掉了也找得到）；打的編號不記
        f.var.set("沒有這個編號_12345")
        _upd(root)
        assert not f.data_rows
        assert [x["q"] for x in FM.misses(app).list()] == miss0, "打的編號、檔名不要記下來"
        sp.filter_var.set("完全不會有的字")
        _upd(root)
        f.var.set(label)
        _upd(root)
        assert f.rows[f.tree.selection()[0]][4] == ("sample", key), (label, f.tree.selection(), f.rows)
        f.go()
        f = None
        assert pump(lambda: app.current is sp and sp.sample is not None and sp.sample["key"] == key, 10), "Enter 要到那顆樣品"
        # 4. 檔案：Enter 打開它，用看得出來的那個分析
        f = app.open_finder()
        f.var.set("xhall")
        _upd(root)
        assert f.rows[f.tree.selection()[0]][4][0] == "file"
        f.go()
        f = None
        assert pump(lambda: app.current is pp and pp.busy is None and pp.last is not None and "xHall" in pp.last["items"][0].path, 20), "Enter 要打開那個檔"
        # 5. 樣品：點時間軸的一步，看得到這一步改了剖面的哪裡；按「下一步」到下一步
        from .gui.sample_hero import StepBand
        app.switch("Samples")
        sp.filter_var.set("")
        assert pump(lambda: sp.tree.get_children(), 10)
        sp.tree.selection_set(sp.tree.get_children()[0])
        assert pump(lambda: sp.sample is not None and len(sp.tl.get_children()) >= 3, 10)

        def band():
            return next((w for w in _walk(sp.body) if isinstance(w, StepBand) and w.boxes), None)
        ids = sp.tl.get_children()
        sp.select_step(ids[1])
        assert pump(lambda: band() is not None and band().i == 1, 10), "點了一步要有這一步的剖面"
        b = band()
        assert [x[4] for x in b.boxes] == [0, 2] and b.says(), (b.boxes, b.says())
        _LAYOUT_EXTRA.extend(_layout_audit(sp, "樣品（一步的剖面）"))
        x0, y0, x1, y1 = b.boxes[1][:4]
        b.event_generate("<Motion>", x=(x0 + x1) // 2, y=(y0 + y1) // 2)
        b.event_generate("<Button-1>", x=(x0 + x1) // 2, y=(y0 + y1) // 2)
        assert pump(lambda: band() is not None and band().i == 2 and sp.tl.selection() == (ids[2],), 10), "按下一步要到下一步"
        assert T.px(1) >= 1
    finally:
        if f is not None:
            f.destroy()
        sp.filter_var.set(filt0)
        sp.state_var.set(st0)
        if work0 is None:
            app.state.pop("recent_work", None)
        else:
            app.state["recent_work"] = work0
        pp.select_analysis(keep[2])
        if keep[0]:
            pp.data.set_folder(keep[0], select=keep[1])
        app.state["used"] = used0
        if inst0:
            app.switch(inst0)
        _upd(root)
        TMP.remove(tmp)


def _gui_v1260(app, root, pump):
    """v0.126.0：算的時候畫骨架、沒選檔不留上一個檔的結論；檔名標籤點一下就篩選；下拉選單打字找；清單最後一列不切一半；時間軸的字收尾。"""
    import tkinter as tk
    from tkinter import ttk

    from .gui import cjk_wrap
    inst0, geo = app.state.get("instrument"), root.geometry()
    pp, sp = app.page("Raman"), app.page("Samples")
    data, fp = pp.data, pp.right
    files0, q0 = data.files, data.filter_var.get()
    top = tk.Toplevel(root)
    try:
        app.switch("Raman")
        _upd(root)
        # 骨架、空狀態：都還算「沒有圖」
        fp.waiting("正在計算…", "第一次會久一點")
        assert not fp.fig.axes and any("正在計算" in t.get_text() for t in fp.fig.texts), "骨架要寫正在計算"
        fp.message("還沒有選資料", "在中間選一個檔案")
        assert not fp.fig.axes and any("還沒有選資料" in t.get_text() for t in fp.fig.texts)
        fp.set_suggest("這個檔：看得到 G", "改用", lambda: None, lambda: None)
        pp._clear_old_result()
        _upd(root)
        assert "看得到 G" not in _shown_text(fp), "沒選檔了：上一個檔的結論要收起來"
        # 檔名標籤
        data._is_low = lambda: False
        data.files = [dict(path=f"/x/{n}", name=n, size=1, mtime=1.0, kind="Raman")
                      for n in [f"a_MoS2_{i}.txt" for i in range(5)] + [f"a_hBN_{i}.txt" for i in range(4)]]
        data.head.redraw()
        data._show_chips()
        data.head.redraw()
        chips = {b[1]: bx for bx, b in data.head.boxes if isinstance(b, tuple)}
        assert "MoS2" in chips and "hBN" in chips and "a" not in chips, chips
        assert all(bx[2] <= data.head.winfo_width() + 1 for bx in chips.values()), "標籤超出畫面"
        x0, y0, x1, y1 = chips["MoS2"]
        data.head.event_generate("<Button-1>", x=int((x0 + x1) / 2), y=int((y0 + y1) / 2))
        assert data.filter_var.get() == "MoS2" and len(data.visible_files()) == 5, data.filter_var.get()
        data._chip("MoS2")
        assert data.filter_var.get() == "", "再點一次 = 取消"
        data._is_low = lambda: True
        data._show_chips()
        assert not data.head.chips, "視窗矮：不放標籤"
        # 下拉選單：點開打字
        top.geometry("360x200+40+40")
        vals = ["Temperature (K)", "Magnetic Field (Oe)", "Bridge 1 Resistance (Ohms)", "Bridge 2 Resistance (Ohms)"]
        cb = ttk.Combobox(top, values=vals, state="readonly")
        cb.pack()
        assert pump(lambda: cb.winfo_ismapped(), 5), "小視窗沒有出來"
        root.tk.call("ttk::combobox::Post", cb)
        lb = f"{root.tk.call('ttk::combobox::PopdownWindow', cb)}.f.l"
        from .gui.combo_find import _Finder, _Key
        f = _Finder(root)
        for ch in "res":
            assert f.on_list(_Key(lb, ch, 0)) == "break"
        assert root.tk.splitlist(root.tk.call(lb, "curselection")) in (("2",), (2,)), root.tk.call(lb, "curselection")
        assert f.on_list(_Key(lb, "\r", 0)) is None and f.on_list(_Key(lb, "", 0)) is None, "Enter、方向鍵照舊"
        root.tk.call("ttk::combobox::Unpost", cb)
        _upd(root)
        f2 = _Finder(root)                                   # 還沒點開就打字：先幫忙點開，那個字也算
        assert f2.on_box(_Key(cb, "m", 0)) == "break" and str(root.tk.call(lb, "curselection")).strip("()',") == "1"
        root.tk.call("ttk::combobox::Unpost", cb)
        cb.configure(state="normal")
        assert f2.on_box(_Key(cb, "m", 0)) is None, "可以打字的選單照舊"
        # 清單：最後一列是完整的
        t = ttk.Treeview(top, columns=("a",), show="headings")
        t.heading("a", text="a")
        t.pack(fill="both", expand=True)
        for i in range(40):
            t.insert("", "end", iid=str(i), values=(i,))
        for h in (200, 211, 223):
            top.geometry(f"360x{h}")
            assert pump(lambda: t._sk_job is None and top.winfo_height() == h, 5), "視窗大小沒有換"
            _upd(root)
            y, rh = [t.bbox(i) for i in t.get_children() if t.bbox(i)][-1][1::2]
            part = t.winfo_height() - int(t._sk_pad or 0) - y      # 最下面那一列露出幾點（外框最多 2 點）
            assert part <= 3 or part >= rh, f"最後一列只有一半（露出 {part} / {rh} 點）：高 {h}、留白 {t._sk_pad}"
        # 留白會改變外面大小的地方（捲軸跟著出現、消失）：不能來回跳個不停
        t2 = ttk.Treeview(top, columns=("a",), show="headings")
        n = []
        t2.configure = lambda **kw: n.append(1)
        t2._keep_padding, t2._sk_pad = False, 0
        t2.winfo_ismapped, t2.bbox = (lambda: True), (lambda i: (0, 30, 100, 26))
        t2.insert("", "end", iid="x")
        for k in range(20):
            t2.winfo_height = lambda k=k: 371 if k % 2 else 353
            t2._sk_whole()
        assert len(n) <= 4 and t2._keep_padding, f"表格的留白來回跳了 {len(n)} 次"
        t2.destroy()
        # 時間軸：放不下寫 …，讀到的還是完整的
        app.switch("Samples")
        _upd(root)
        sp.tl.insert("", "end", iid="t_long", values=("AFM", "", "", "很長的內容" * 30))
        sp.tl._clamp()
        _upd(root)
        assert str(sp.tl.set("t_long", "info_s")).endswith("…") and str(sp.tl.set("t_long", "info")) == "很長的內容" * 30
        sp.tl.delete("t_long")
        # 兩行的句子不要第二行只有幾個字
        two = cjk_wrap.balanced("下面是自動產生的初版，按建立紀錄檔存起來。", 15, len)
        assert two.split("\n")[0].endswith("，"), two
    finally:
        top.destroy()
        data.__dict__.pop("_is_low", None)
        data.files = files0
        data.filter_var.set(q0)
        data._show_chips()
        app.switch(inst0 or "PPMS")
        root.geometry(geo)
        _upd(root)


def _shown_text(w):
    """w 裡面排在畫面上的字（Label、按鈕、畫布上的字）。"""
    out = []
    for c in _walk_all(w):
        if not c.winfo_ismapped():
            continue
        if c.winfo_class() == "Canvas":
            out += [str(c.itemcget(i, "text")) for i in c.find_all() if c.type(i) == "text"]
        else:
            try:
                out.append(str(c.cget("text")))
            except Exception:                                # noqa: BLE001
                pass
    return "\n".join(out)


def _gui_v1240(app, root, pump):
    """v0.124.0：很長的提醒收成一行、點一下展開，複製的是完整的；樣品頁三排按鈕畫在畫布上、放得下時都有字；矮視窗標題右邊至少一個數字。"""
    inst0 = app.state.get("instrument")
    pp, sp = app.page("PPMS"), app.page("Samples")
    try:
        app.switch("PPMS")
        _upd(root)
        fp = pp.right
        long = "參數不同：" + "；".join(f"第 {i} 項參數（{i}、{i + 1}）" for i in range(40))
        fp.toggle_warnings(False)
        fp.set_text("Tc = 7 K", [long, "短的提醒", "第三則", "第四則", "第五則"])

        def seen():
            return fp.text.get("1.0", "end") if fp.warn_open else "".join(
                fp.text.get(a, b) for a, b in _shown_ranges(fp.text))
        txt = seen()
        assert "看全部" in txt and "第 39 項" not in txt and "還有 2 則" in txt and "第五則" not in txt and "Tc = 7 K" in txt, txt[:300]
        full = fp.full_text()
        assert long in full and "第五則" in full and "看全部" not in full and "還有 2 則" not in full and "收起" not in full, full[-200:]
        fp.toggle_warnings()
        _upd(root)
        assert not fp.text.tag_cget("wmore", "elide") in ("1", 1, True) and str(fp.text.tag_cget("wmark", "elide")) == "1", "點一下要展開"
        fp.toggle_warnings()
        fp.set_text("Tc = 7 K", ["短的提醒"])
        assert "收起" not in fp.full_text() and not fp.text.tag_ranges("wless"), "短的提醒不用收"
        # 樣品頁：真的按鈕不排出來，畫出來的按得到
        app.switch("Samples")
        _upd(root)
        for bar in (sp.tools, sp.cbtn, sp.v_bar):
            bar.redraw()
            for b in [b_ for b_, _s in bar.items if b_ not in bar.hidden]:
                assert bar.box_of(b) is not None and not b.winfo_ismapped(), f"樣品頁「{b.cget('text')}」沒有畫在畫布上"
        mode0 = sp.view_mode
        for mode, b in (("visual", sp.v_visual), ("detail", sp.v_detail)):
            x0, y0, x1, y1 = sp.v_bar.box_of(b)
            sp.v_bar.event_generate("<Button-1>", x=int((x0 + x1) / 2), y=int((y0 + y1) / 2))
            _upd(root)
            assert sp.view_mode == mode and getattr(b, "_main_color", None), f"按「{b.cget('text')}」沒有換過去"
        sp.set_view(mode0)
        # 標題右邊：矮視窗（partial）放不下全部時，至少放第一個
        import tkinter as tk

        from .gui.canvas_bars import HeadCanvas
        tw = tk.Toplevel(root)
        tw.geometry("360x120")
        hc = HeadCanvas(tw, "SQUID")
        hc.pack(fill="x")
        assert pump(lambda: hc.winfo_width() == 360, 5), "小視窗沒有排好"
        hc.set("M–H 迴線", "a.dat")
        cards = [("Hc", "199.62 Oe", "± 0.95"), ("Mr", "9.280×10⁻⁶ emu", "± 0.037×10⁻⁶"), ("Ms", "9.956×10⁻⁶ emu", "± 0.056×10⁻⁶")]
        hc.set_cards(cards)
        assert not hc.cards_shown, "放不下又不是矮視窗：放到下面那一列"
        hc.partial, hc.cards = True, []
        hc.set_cards(cards)
        assert hc.cards_shown and 1 <= len(hc._card_boxes) < 3 and "199.62" in hc._card_boxes[0][4], hc._card_boxes
        tw.destroy()
    finally:
        pp.right.toggle_warnings(False)
        pp.right.set_text("")
        app.switch(inst0 or "PPMS")
        _upd(root)


def still_there(cleanup, wait_s=20.0, sleep=time.sleep, clock=time.monotonic):
    """刪暫存 → (還刪不掉的, 試了幾秒)。Windows 上別的程式（防毒、索引）可能剛好正在讀剛寫好的檔，那一下刪不掉；過幾秒就可以。
    測試自己忘了關的檔案會一直刪不掉，照樣不通過（v0.124.0：雲端 Windows Python 3.9 遇過一次，只試一次、也沒寫是哪個檔）。"""
    t0 = clock()
    left = cleanup()
    while left and clock() - t0 < wait_s:
        sleep(0.5)
        left = cleanup()
    return left, clock() - t0


def _leftovers(dirs, most=5):
    """刪不掉的資料夾裡還剩哪些檔案（相對路徑，最多 most 個）。"""
    out = []
    for d in dirs:
        for dp, _dn, files in os.walk(d):
            out += [os.path.relpath(os.path.join(dp, f), d) for f in files]
    return out[:most] + ([f"…共 {len(out)} 個"] if len(out) > most else [])


def _shown_ranges(text):
    """Text 裡沒有被 elide 藏起來的範圍（照標籤算）。"""
    out, hidden = [], [t for t in ("wmore", "wmark", "wless") if str(text.tag_cget(t, "elide")) in ("1", "True", "true")]
    i = "1.0"
    end = text.index("end-1c")
    while text.compare(i, "<", end):
        j = text.index(f"{i}+1c")
        if not any(t in hidden for t in text.tag_names(i)):
            out.append((i, j))
        i = j
    return out


def _gui_v1230(app, root, pump):
    """v0.123.0：結果旁邊標可信度；檔名放不下先收起「大小」；動作列一個一個縮（⇩ 結果最後）；蝕刻紀錄不用捲就看得到速率。"""
    import types

    from .core.confidence import verdict
    inst0, geo0 = app.state.get("instrument"), root.geometry()
    pp, ep = app.page("PPMS"), app.page("Etching")
    try:
        app.switch("PPMS")
        _upd(root)
        th = pp.right.text_head
        for card, warns, text, want in (([("Tc", "7 K", "")], [], "Tc = 7 K", "✓"), ([("Tc", "7 K", "")], ["沒有降到 0"], "Tc = 7 K", "⚠"),
                                        ([], [], "✗ 看不到振盪", "✗"), ([], [], "1332 點", "")):
            pp.right.set_text(text, warns)
            pp.right.set_trust(*verdict(types.SimpleNamespace(text=text, card=card, warnings=warns)))
            assert pump(lambda: not th._pending, 3), "小標題沒有重畫"
            got = " ".join(th.itemcget(i, "text") for i in th.find_all() if th.type(i) == "text")
            assert (want in got) if want else not any(k in got for k in "✓⚠✗"), f"可信度沒有標對：要「{want}」，畫面是「{got}」"
        # 檔名放不下 → 收起「大小」；放得下 → 回來
        d = pp.data
        if d.tree.get_children():
            iid = d.tree.get_children()[0]
            name0 = d.tree.set(iid, "name")
            d.tree.set(iid, "name", "很長的檔名_" * 12 + ".dat")
            d._refit_names(force=True)
            assert "size" not in d.tree.cget("displaycolumns"), "檔名放不下：要先收起「大小」"
            for i in d.tree.get_children():
                d.tree.set(i, "name", "a.dat")
            d._refit_names(force=True)
            assert "size" in d.tree.cget("displaycolumns"), "檔名都放得下：「大小」要回來"
            d.tree.set(iid, "name", name0)
            d.refresh_list() if hasattr(d, "refresh_list") else None
        # 動作列：差一點點放不下時只縮後面的
        import tkinter as tk
        from tkinter import ttk

        from .gui.canvas_bars import ActionFlow, _btn_text
        tw = tk.Toplevel(root)
        fl = ActionFlow(tw, "PPMS")
        fl.pack(fill="x")
        bs = [fl.add(ttk.Button(fl, text="▶ 繪圖", style="PPMS.Accent.TButton")),
              fl.add(ttk.Button(fl, text="⇩ 結果 ▾", style="PPMS.Ghost.TButton"), compact="⇩ ▾"),
              fl.add(ttk.Button(fl, text="↻ 重做 ▾", style="PPMS.Ghost.TButton"), compact="↻ ▾")]
        tw.geometry("900x200")
        assert pump(lambda: fl.winfo_width() == 900 and all(fl.box_of(b) for b in bs), 5), "動作列沒有畫出來"
        full = {b: fl.box_of(b)[2] - fl.box_of(b)[0] for b in bs}
        need = int(max(fl.box_of(b)[2] for b in bs))
        tw.geometry(f"{need - 6}x200")
        assert pump(lambda: fl.winfo_width() == need - 6 and not fl._pending and fl.box_of(bs[2])[2] - fl.box_of(bs[2])[0] < full[bs[2]] - 1, 5), "放不下時要先縮「重做」"
        assert abs((fl.box_of(bs[1])[2] - fl.box_of(bs[1])[0]) - full[bs[1]]) < 2, f"「{_btn_text(bs[1])}」不用縮，只縮後面的就放得下"
        tw.destroy()
        # 蝕刻紀錄：速率的數字不用往右捲
        app.switch("Etching")
        assert pump(lambda: ep.data.tree.get_children(), 10), "範例紀錄沒有出現"
        _upd(root)
        t = ep.data.tree
        ep.data.lazy.xview("moveto", 0.0)
        t.see(t.get_children()[0])
        _upd(root)
        bb = t.bbox(t.get_children()[0], "R_hBN(nm/sec)")
        assert bb and bb[0] + bb[2] <= t.winfo_width(), f"速率那一欄看不到：{bb}，表格寬 {t.winfo_width()}"
    finally:
        root.geometry(geo0)
        app.switch("PPMS")
        pp.plot()
        pump(lambda: pp.busy is None, 10)
        app.switch(inst0 or "PPMS")
        _upd(root)
    return "可信度標示、檔名優先、動作列逐個縮、速率不用捲"


def _gui_v1220(app, root, pump):
    """v0.122：測試視窗被縮小會自己放回來、量的那一次不算；參數區的動作列畫在一張畫布上（按得到、勾得到、窄了換短的字）；
    蝕刻紀錄只畫看得到的欄位（捲到最右邊每一欄都還在）。"""
    import tkinter as tk
    from tkinter import ttk

    from .gui import theme as T
    from .gui import tips as _tp
    from .gui.canvas_bars import ActionFlow
    from .gui.canvas_rows import menu_xy
    inst0, geo0 = app.state.get("instrument"), root.geometry()
    pp, ep = app.page("PPMS"), app.page("Etching")
    auto0, plot0 = bool(pp.auto_var.get()), pp.plot
    try:
        # ---- 視窗縮到工作列（Linux 雲端沒有視窗管理員，用藏起來代替；Mac 縮小有動畫、會搶焦點，不測）
        keep = _CUR.get("keep")
        if keep is not None and sys.platform != "darwin":
            n0 = keep.hidden
            (root.iconify if sys.platform.startswith("win") else root.withdraw)()
            assert pump(lambda: keep.hidden > n0 and is_shown(root), 5), f"視窗被縮小沒有自己放回來：{root.state()}，記到 {keep.hidden - n0} 次"
            assert (speed_bench(app.right_host, root) or 0) > 0, "放回來之後要量得到"
        # ---- 動作列
        app.switch("PPMS")
        _upd(root)
        bf = pp._p_bf
        plot_b, chk = _tp.find_button(pp.mid, "▶ 繪圖"), _tp.find_button(pp.mid, "自動重畫")
        cells = {b.cget("text"): bf.box_of(b) for b in (plot_b, pp.res_menu_btn, pp.redo_menu_btn, pp.live_chk, chk)}
        assert all(cells.values()), f"動作列少畫了：{[k for k, v in cells.items() if not v]}"
        assert sum(1 for w in _walk(bf) if w.winfo_ismapped()) == 1, "動作列應該只有一張畫布，沒有另外排出來的元件"
        for t, (x0, y0, x1, y1) in cells.items():
            assert x0 >= 0 and x1 <= bf.winfo_width() + 1 and y1 <= bf.winfo_height(), \
                f"「{t}」超出動作列：{(x0, y0, x1, y1)}，畫布 {bf.winfo_width()}×{bf.winfo_height()}"

        def click(b):
            x0, y0, x1, y1 = bf.box_of(b)
            bf.event_generate("<Button-1>", x=int((x0 + x1) / 2), y=int((y0 + y1) / 2))
            _upd(root)
        click(chk)
        assert bool(pp.auto_var.get()) != auto0 and pp.st.get("auto") == pp.auto_var.get(), "點「自動重畫」要切換、記住"
        drawn = bf._drawn
        pp.auto_var.set(auto0)                                   # 從別的地方改（AI 連線、範本）：勾選框要跟著變
        assert pump(lambda: bf._drawn != drawn, 5), "變數改了，勾選框沒有重畫"
        hits = []
        plot_b.configure(command=lambda: hits.append(1))
        click(plot_b)
        plot_b.configure(command=plot0)
        assert hits == [1], "點「▶ 繪圖」沒有反應"
        assert (getattr(app, "_last_press", None) or (None,))[0] is plot_b, "按了之後開始背景計算的話，那一格要轉圈圈"
        app._last_press = None
        from .gui.motion import Spinner
        was = [bf.box_of(b) for b in (plot_b, pp.res_menu_btn, chk)]
        sp_ = Spinner(plot_b).start()
        assert pump(lambda: bf._spin(plot_b) and bf._spin(plot_b) in {bf.itemcget(i, "image") for i in bf.find_all() if bf.type(i) == "image"}, 3), \
            "計算中「▶ 繪圖」那一格沒有轉圈圈"
        assert [bf.box_of(b) for b in (plot_b, pp.res_menu_btn, chk)] == was, "轉圈圈的時候旁邊的按鈕不能動"
        sp_.stop()
        assert pump(lambda: not bf._spin(plot_b) and not bf._pending, 3), "算完沒有停"
        bx = bf.box_of(pp.res_menu_btn)
        assert menu_xy(pp.res_menu_btn) == (bf.winfo_rootx() + int(bx[0]), bf.winfo_rooty() + int(bx[3])), "選單要從畫出來的那一格下面跳出來"
        assert _tp.flash(pp.save_btn, times=1), "要指收在「⇩ 結果 ▾」裡的「存圖」：閃那一格"
        _tp.clear_flash()
        # 很窄：先換短的字，每一個都還在、沒有超出去
        tw = tk.Toplevel(root)
        fl = ActionFlow(tw, "PPMS")
        fl.pack(fill="x")
        v = tk.BooleanVar(root, value=True)
        bs = [fl.add(ttk.Button(fl, text="▶ 繪圖", style="PPMS.Accent.TButton")),
              fl.add(ttk.Button(fl, text="⇩ 結果 ▾", style="PPMS.Ghost.TButton"), compact="⇩ ▾"),
              fl.add(ttk.Checkbutton(fl, text="自動重畫", variable=v), side="right", var=v)]
        one, hs = sum(b.winfo_reqwidth() for b in bs), []
        for w_ in (int(one * 1.5), one, int(one * 0.6)):
            tw.geometry(f"{w_}x{T.px(200)}")
            pump(lambda: fl.winfo_width() == w_, 3)
            pump(lambda: False, 0.1)
            boxes = [fl.box_of(b) for b in bs]
            assert all(b and b[0] >= 0 and b[2] <= fl.winfo_width() + 1 for b in boxes), (w_, boxes, fl.winfo_width())
            assert fl.winfo_height() >= max(b[3] for b in boxes), f"寬 {w_}：動作列不夠高，最下面一行會被切掉"
            hs.append(fl.winfo_height())
        assert hs[0] <= hs[1] < hs[2], f"很窄的時候要換行：{hs}"
        tw.destroy()
        # ---- 蝕刻紀錄：捲到畫面外的欄位不畫
        app.switch("Etching")
        assert pump(lambda: ep.data.tree.get_children(), 10), "範例紀錄沒有出現"
        _upd(root)
        t, lz = ep.data.tree, ep.data.lazy
        cols, ends = list(t["columns"]), lz._ends()
        if ends[-1] > 1.5 * t.winfo_width():
            assert len(t.cget("displaycolumns")) < len(cols), "看不到的欄位還是全部在畫"
        row = t.get_children()[0]
        t.see(row)
        lz.xview("moveto", 1.0)
        _upd(root)
        bb = t.bbox(row, cols[-1])
        assert bb and bb[0] + bb[2] <= t.winfo_width() + 2, f"捲到最右邊看不到最後一欄：{bb}，表格寬 {t.winfo_width()}"
        lo, hi = (float(x) for x in lz.bar.get())
        assert hi > 0.99 and abs((hi - lo) - min(t.winfo_width() / ends[-1], 1)) < 0.02, f"捲軸的長度要照全部欄位算：{lo}–{hi}"
        lz.xview("moveto", 0.0)
        _upd(root)
        assert float(lz.bar.get()[0]) == 0.0 and t.bbox(row, cols[0]), "捲回最左邊：第一欄要看得到"
        lz._wheel(1)
        _upd(root)
        assert ends[-1] <= t.winfo_width() or lz.left() > 5, "Shift＋滾輪要捲得動"
        lz.xview("moveto", 0.0)
    finally:
        pp.auto_var.set(auto0)
        pp.remember(auto=auto0)
        root.geometry(geo0)
        app.switch(inst0 or "PPMS")
        _upd(root)
    return "縮小會放回來、動作列一張畫布、只畫看得到的欄位"


def _gui_v1210(app, root, pump):
    """v0.121：圖卡（圖＋重點數字）：量測、AFM、樣品都做得出來；換形狀、改字會重排；存成 PNG；畫面上的圖不會動。"""
    from PIL import Image

    from .gui import share_card as RC
    from .gui.save_fig import SaveFigDialog
    from .testdata import write_all as _wa
    tmp = TMP.mkdtemp("magic_v1210_")
    inst0, used0, card0 = app.state.get("instrument"), list(app.state.get("used", [])), app.state.get("share_card")
    pp, af, sp = (app.page(k) for k in ("PPMS", "AFM", "Samples"))
    keep, work0 = (pp.data.folder, list(pp.data.selected_paths()), pp.current.name), app.state.get("recent_work")
    dlgs = []
    try:
        _wa(os.path.join(tmp, "all"))
        d = os.path.join(tmp, "all", "PPMS")
        rt = os.path.join(d, "synthetic_300K_2K_300K.dat")
        app.state["share_card"] = None
        app.switch("PPMS")
        pp.select_analysis("R–T 與 Tc")
        pp.data.set_folder(d, select=[rt])
        assert pump(lambda: pp.last is not None and pp.last["items"][0].path == rt and pp.busy is None, 30)
        pump(lambda: False, 0.4)
        fig = pp.right.fig

        def where():
            return [tuple(round(float(v), 3) for v in a.get_position().bounds) for a in fig.axes], [round(float(v), 3) for v in fig.get_size_inches()]
        was = where()
        dlg = pp.share_card()
        dlgs.append(dlg)
        _upd(root)
        assert isinstance(dlg, RC.ShareCardDialog) and dlg.image.width == RC.W, dlg
        assert any("K" in v for _n, v, *_r in dlg.now()["nums"]) and dlg.v["sub"].get().startswith("synthetic_300K")
        # 換成橫的：1600 × 900；畫面上那張圖的大小、每個軸的位置都不變
        dlg.shape.set("wide")
        assert pump(lambda: dlg.image.size == (1600, 900), 10), dlg.image.size
        assert pump(lambda: where() == was, 10), ("畫面上的圖被動到了", was, where())
        # 改字：停一下就重排；不要數字、不要一句話：圖變寬
        a = dlg.image
        dlg.v["title"].set("我的 Tc")
        assert pump(lambda: dlg.image is not a and dlg.now()["title"] == "我的 Tc", 10)
        n = len(dlg._pics)
        for k in ("nums", "say"):
            dlg.on[k].set(False)
        assert pump(lambda: len(dlg._pics) > n, 10), "沒有字的時候圖要用整個寬度"
        _audit_window(dlg, "圖卡", root)                       # 排版＋每個按鈕都有說明
        w0, h0 = dlg.minsize()
        dlg.geometry(f"{w0}x{h0}")
        _upd(root)
        _LAYOUT_EXTRA.extend(_layout_audit(dlg, "圖卡（最小）"))
        out = dlg.save(os.path.join(tmp, "card.png"))
        with Image.open(out) as im:
            assert im.size == dlg.image.size
        assert app.state["share_card"]["shape"] == "wide", "記住上次選的形狀"
        assert pp.share_card() is dlg and dlg.v["title"].get() != "我的 Tc", "再按一次：同一個視窗，換成現在的圖和字"
        dlg.destroy()
        # 存圖小視窗裡也有
        s = SaveFigDialog(pp)
        dlgs.append(s)
        _audit_window(s, "存圖（有圖卡）", root)
        c = s.share_card()
        dlgs.append(c)
        assert isinstance(c, RC.ShareCardDialog) and not s.winfo_exists() and c.shape.get() == "wide"
        c.destroy()
        # AFM（影像在左、曲線在右）、樣品（示意圖）
        app.switch("AFM")
        if af.img is None:
            af.open_demo()
            assert pump(lambda: af.img is not None and af.result is not None, 30)
        for shape in ("tall", "wide"):
            info, draw = af.card_info()
            size = RC.room(info, shape)
            pic = draw(*size)
            assert info["title"].startswith("AFM") and info["nums"] and RC.compose(info, pic, shape).width == RC.W
            assert shape == "tall" or pic.size == tuple(int(v) for v in size), (pic.size, size)
        rec = dict(steps=[dict(id="s1", kind="transfer", params={"layers": [{"material": "hBN", "t_nm": 20}]})], results={"tc_k": 3.2})
        sam0, rec0 = sp.sample, sp.__dict__.get("record")
        try:
            sp.sample, sp.record = dict(label="t121", key="t121", has_folder=False), lambda s=None: rec
            info, draw = sp.card_info()
            assert info["title"] == "樣品 t121" and [v for _n, v, _x in info["nums"]] == ["1 步", "3.2 K"]
            assert RC.compose(info, draw(*RC.room(info, "wide")), "wide").size == (1600, 900)
            sp.record = lambda s=None: None
            assert sp.card_info() is None
        finally:
            sp.sample = sam0
            sp.__dict__.pop("record", None)
            if rec0 is not None:
                sp.record = rec0
    finally:
        for w in dlgs:
            try:
                w.destroy()
            except Exception:                                # noqa: BLE001（已經關了）
                pass
        pp.select_analysis(keep[2])
        if keep[0]:
            pp.data.set_folder(keep[0], select=keep[1])
        app.state.update(used=used0, recent_work=work0, share_card=card0)
        app.switch(inst0 or "PPMS")
        pump(lambda: pp.busy is None, 10)
        TMP.remove(tmp)


def _gui_v1200(app, root, pump):
    """v0.120：小視窗的按鈕放得下就在同一行、數字調整框和輸入框一樣高、標題列可以指定圖示、欄位名稱和格子不分家。"""
    import tkinter as tk
    from tkinter import ttk

    from .gui import theme as T
    from .gui.dialog_head import DialogHead, add_head
    from .gui.widgets import WrapRow
    w = tk.Toplevel(root, bg=T.CARD, padx=12, pady=10)
    try:
        w.geometry(f"{T.px(360)}x{T.px(240)}+60+60")
        body = tk.Frame(w, bg=T.CARD)
        body.pack(fill="both", expand=True)
        head = add_head(w, "加文字", "Flake", sub="樣品編號", icon="text", before=body)
        bot = tk.Frame(w, bg=T.CARD)
        bot.pack(side="bottom", fill="x")
        r = WrapRow(bot, bg=T.CARD, padx=4)
        r.pack(side="right")
        bs = [r.add(ttk.Button(r, text=t, style=f"Flake.{s}.TButton")) for t, s in (("✓ 套用", "Accent"), ("套用，繼續轉", "Small"), ("取消", "Ghost"))]
        def mid():
            return [b.winfo_rooty() + b.winfo_height() / 2 for b in bs]
        assert pump(lambda: len(r._plan[0]) == 1 and max(mid()) - min(mid()) <= 2, 5), f"放得下就要在同一行：{r._plan} {mid()}"      # 高度不一樣的按鈕置中會差 1 點（Mac）
        assert r.winfo_width() == r.winfo_reqwidth() and bs[-1].winfo_rootx() + bs[-1].winfo_width() <= w.winfo_rootx() + w.winfo_width()
        w.geometry(f"{T.px(190)}x{T.px(240)}")
        assert pump(lambda: len(r._plan[0]) >= 2, 5), "真的放不下才換行"
        w.geometry(f"{T.px(360)}x{T.px(240)}")
        assert pump(lambda: len(r._plan[0]) == 1, 5)
        # 標題列：指定的圖示、之後改字、讀得到字
        assert isinstance(head, DialogHead) and head.cget("text") == "加文字" and head.winfo_y() < body.winfo_y()
        head.configure(text="改文字")
        _upd(root)
        assert any(head.itemcget(i, "text") == "改文字" for i in head.find_all() if head.type(i) == "text")
        # 數字調整框：和輸入框、下拉選單一樣高；上下箭頭都按得到
        v = tk.StringVar(value="5")
        sp = ttk.Spinbox(body, from_=0, to=9, textvariable=v, width=6)
        en, cb = ttk.Entry(body, width=6), ttk.Combobox(body, width=6)
        for x in (sp, en, cb):
            x.pack(anchor="w", pady=2)
        _upd(root)
        assert sp.winfo_reqheight() == en.winfo_reqheight() == cb.winfo_reqheight(), (sp.winfo_reqheight(), en.winfo_reqheight(), cb.winfo_reqheight())
        x, h = sp.winfo_width() - T.px(11), sp.winfo_height()
        for dy, want in ((-T.px(4), "6"), (T.px(4), "5")):
            sp.event_generate("<ButtonPress-1>", x=x, y=h // 2 + dy)
            sp.event_generate("<ButtonRelease-1>", x=x, y=h // 2 + dy)
            _upd(root)
            assert v.get() == want, (v.get(), want, sp.identify(x, h // 2 + dy))
        # 名稱（_wrap_head）和它的格子一起換行
        r2 = WrapRow(body, bg=T.CARD, padx=4)
        r2.pack(fill="x")
        for k in range(5):
            lab = tk.Label(r2, text=f"欄位名稱 {k}", bg=T.CARD, font=T.font(10))
            lab._wrap_head = True
            r2.add(lab)
            r2.add(ttk.Entry(r2, width=7))
        _upd(root)
        assert len(r2._plan[0]) >= 2 and all(r2._items[row[-1]][0].winfo_class() == "TEntry" for row in r2._plan[0]), r2._plan
        # 沒有設底色的視窗（Windows 是「SystemButtonFace」這種名稱，不是 #rrggbb）：圓角方塊、圖示、空白說明照樣畫得出來（v0.119.0 雲端 Windows）
        from .gui import icons as I
        from .gui import skin as K
        from .gui.form import EmptyNote, GroupHead
        w2 = tk.Toplevel(root, bg="gray85")
        try:
            assert I.hexof(w2, "gray85") == "#d9d9d9" and I.hexof(w2, "#123456") == "#123456" and I.hexof(w2, "") == ""
            g, n = GroupHead(w2, "⇱ 測試"), EmptyNote(w2, "journal", "沒有東西", "一句話")
            c = tk.Canvas(w2, bg="gray85", width=80, height=40)
            for x in (g, n, c):
                x.pack(fill="x")
            _upd(root)
            K.rr(c, 4, 4, 60, 30, T.CARD, T.BORDER)
            assert g.find_all() and n.find_all() and c.find_all()
        finally:
            w2.destroy()
        # 清單按空白鍵打開的預覽：小視窗跳出來的那一下焦點閃一下（離開又馬上回來），不能自己收起來；真的換到別的地方才收
        q = app.page("PPMS").data.look
        keep_, q.pinned, got = q.hide, True, []
        try:
            q.hide = lambda: got.append(1)
            for where, want in ((q.tree, 0), (None, 1)):
                q.tree.focus_displayof, back = (lambda where=where: where), q.tree.__dict__.get("focus_displayof")
                try:
                    q._focus_gone()
                finally:
                    if back is None:
                        del q.tree.focus_displayof
                assert len(got) == want, (where, got)
        finally:
            q.hide, q.pinned = keep_, False
            q.__dict__.pop("hide", None)
    finally:
        w.destroy()
        _upd(root)


def _gui_v1190(app, root, pump):
    """v0.119：外觀、配色用看的選（換了就有「儲存並重新開啟」）、樣品設定的「選…」看得到、待確認同一種放一起、照片格照寬度排、日誌空的時候說怎麼開始、輸入框和介面同一種字。"""
    import tkinter as tk
    from tkinter import messagebox
    from tkinter import ttk

    from .core import plotstyle as PS
    from .gui import samples_page as SP
    from .gui import theme as T
    from .gui.photo_grid import PhotoGrid
    from .gui.settings_dialog import SettingsDialog
    from .gui.widgets import ScrollFrame
    sp = app.page("Samples")
    inst0, used0, jf0 = app.state.get("instrument"), list(app.state.get("used", [])), app.state.get("journal_filters")
    wins, ask0, many0 = [], messagebox.askyesno, sp.resolve_many
    try:
        # 1. 排版檢查：只能上下捲的區塊裡，右邊被切掉的要抓得到（⚙ 樣品設定以前就是這樣沒抓到）
        w = tk.Toplevel(root)
        wins.append(w)
        w.geometry(f"{T.px(240)}x{T.px(120)}+40+40")
        sf = ScrollFrame(w)
        sf.pack(fill="both", expand=True)
        tk.Label(sf.body, text="這一句話比視窗寬很多，右邊看不到也不能左右捲", font=T.font(10)).grid(row=0, column=0)
        e = ttk.Entry(sf.body, width=70)
        e.grid(row=1, column=0)
        _upd(root)
        got = _side_clipped(w, "測試")[0]
        assert len(got) == 2 and all("右邊被切掉" in x for x in got), got
        w.geometry(f"{T.px(900)}x{T.px(120)}")
        assert pump(lambda: not _side_clipped(w, "測試")[0], 5), "夠寬就不算"
        for c in (e, ttk.Combobox(sf.body)):
            assert T.FONT_FAMILY in str(c.cget("font")), c.cget("font")
        # 2. 照片格：寬度多少排幾欄；點一張打開那一張
        hit = []
        g = PhotoGrid(w, [(f"0{k} 資料夾", os.path.join("x", f"photo_{k}.png")) for k in range(5)], (100, 70), lambda p, f: hit.append((p, f)), "Samples")
        for width, cols in ((330, 3), (120, 1), (1000, 5)):
            g.place(x=0, y=0, width=width)
            _upd(root)
            assert g.cols == cols and all(g.bbox(i)[2] <= width + 2 for i in g.find_all()), (width, g.cols)
        p2 = g.items[2][1]
        g.cells[p2].configure(text="（無法預覽）")
        assert "無法" in g.cells[p2].cget("text")
        x, y = g.at[p2]
        g.event_generate("<Motion>", x=x + 9, y=y + 9)
        assert "photo_2" in g._tip_text
        g.event_generate("<Button-1>", x=x + 9, y=y + 9)
        assert hit == [(p2, "02 資料夾")], hit
        w.destroy()
        # 3. 設定 → 外觀：點一張就選；和現在用的不一樣才有「儲存並重新開啟」
        d = SettingsDialog(app, "外觀")
        wins.append(d)
        _upd(root)
        cards, was = d.theme_cards, d.vars["_theme"].get()
        assert not d.restart_btn.winfo_manager()
        for value, name, _n in cards.items:
            k = [x[0] for x in cards.items].index(value)
            x, y = cards.spot(k)
            cards.event_generate("<Button-1>", x=x + 12, y=y + 12)
            _upd(root)
            assert d.vars["_theme"].get() == value and bool(d.restart_btn.winfo_manager()) == (value != was), (value, was)
        cards.focus_force()
        cards.event_generate("<Left>")
        assert d.vars["_theme"].get() == cards.items[-2][0], "方向鍵也可以換"
        d.vars["_theme"].set(was)
        _upd(root)
        assert not d.restart_btn.winfo_manager(), "換回原本的：不用重新開啟"
        pc = d.palette_cards
        x, y = pc.spot(1)
        pc.event_generate("<Button-1>", x=x + 9, y=y + 9)
        assert d.vars["_palette"].get() == list(PS.PALETTES)[1]
        _audit_window(d, "設定（外觀，用看的選）", root)
        d.destroy()
        # 4. 樣品設定：一打開每個「選…」都在看得到的寬度裡
        d = SP.SampleSettings(sp)
        wins.append(d)
        _upd(root)
        right = d.sf.canvas.winfo_rootx() + d.sf.canvas.winfo_width()
        picks = [b for b in _walk(d.sf.body) if b.winfo_class() == "TButton" and "選" in str(b.cget("text"))]
        assert len(picks) >= 5 and all(b.winfo_rootx() + b.winfo_width() <= right + 1 for b in picks), "「選…」在視窗外面"
        _audit_window(d, "樣品設定（v0.119）", root)
        d.destroy()
        # 5. 待確認：同一種放一起；選那一種的標題 = 裡面全部，先問再寫
        app.switch("Samples")
        if sp.lib is None or not sp.lib.reviews():
            sp.open_demo()
        assert pump(lambda: sp.lib is not None and sp.lib.reviews(), 15)
        rd = SP.ReviewDialog(sp)
        wins.append(rd)
        _upd(root)
        assert not rd.picked() and rd.b_ok.instate(["disabled"])
        kind = rd.tree.get_children()[0]
        kids = rd.tree.get_children(kind)
        rd.tree.selection_set(kind)
        _upd(root)
        assert rd.picked() == list(kids) and (len(kids) < 2 or str(len(kids)) in str(rd.b_ok.cget("text")))
        told, asked = [], []
        sp.resolve_many = lambda pairs: told.extend(pairs) or len(pairs)
        messagebox.askyesno = lambda *a, **k: asked.append(a) or True
        rd.resolve()
        assert len(told) == len(kids) and len(asked) == (1 if len(kids) > 1 else 0), (told, asked)
        _audit_window(rd, "待確認（同一種放一起）", root)
        rd.destroy()
        # 6. 日誌：空的時候說怎麼開始；有紀錄但篩掉了：說可以清掉
        jw = sp.open_journal()
        wins.append(jw)
        _upd(root)
        jw.find_var.set("完全不會有的字_12345")
        _upd(root)
        assert not jw.items and jw._empty is not None and jw._empty.winfo_ismapped()
        jw.clear_filters()
        _upd(root)
        assert (jw._empty is None) == bool(jw.items)
        _audit_window(jw, "研究日誌（v0.119）", root)
        jw.destroy()
    finally:
        messagebox.askyesno = ask0
        sp.__dict__.pop("resolve_many", None)
        assert sp.resolve_many == many0
        for w in wins:
            try:
                w.destroy()
            except tk.TclError:
                pass
        if jf0 is None:
            app.state.pop("journal_filters", None)
        else:
            app.state["journal_filters"] = jf0
        app.state["used"] = used0
        if inst0:
            app.switch(inst0)
        _upd(root)


def _listed(data, d, least=5):
    """清單真的是資料夾 d 的了嗎（v0.118）。只等「有五列」不夠：電腦慢的時候，等到的是上一個資料夾的清單，
    從裡面挑的檔等新的清單來了就不見（v0.117.0 雲端的 Mac、Windows 3.9 各有一項這樣沒過）。"""
    ch, d = data.tree.get_children(), os.path.normpath(d)
    return len(ch) >= least and all(str(i).startswith(d) for i in ch)


def _gui_v1170(app, root, pump):
    """v0.117：最重要的數字放在標題右邊（放不下才用另外一列、點一格複製）、長說明只留第一句、處理流程變矮時下面不留空。"""
    import tkinter as tk

    from .gui import theme as T
    from .gui.canvas_rows import ChipFlow
    from .testdata import write_all as _wa
    tmp = TMP.mkdtemp("magic_v1170_")
    pp, rp = app.page("PPMS"), app.page("Raman")
    keep = [(p, p.data.folder, list(p.data.selected_paths()), p.current.name) for p in (pp, rp)]
    inst0, geo0, used0, long0 = app.state.get("instrument"), root.geometry(), list(app.state.get("used", [])), app.state.get("long_help")
    r, h = pp.right, pp.right.head_cv
    try:
        app.state["long_help"] = False
        _wa(os.path.join(tmp, "all"))
        app.switch("PPMS")
        d = os.path.join(tmp, "all", "PPMS")
        pp.data.set_folder(d)
        assert pump(lambda: _listed(pp.data, d), 15)
        tc = next(i for i in pp.data.tree.get_children() if "300K_2K" in i)
        pp.data.tree.selection_set(tc)
        pp.select_analysis("R–T 與 Tc")
        assert pump(lambda: pp.busy is None and pp.last is not None and pp.last["analysis"].name == "R–T 與 Tc" and pp.last["items"][0].path == tc, 20)
        _upd(root)
        # 1. 標題右邊放得下：數字在那裡、另外那一列收著；放不下：反過來。兩種都看得到（或圖區太矮時收起來），不會兩邊都有
        assert r._card_items and r._card_items[0][1].startswith("7.2"), r._card_items

        def ok():
            shown, row = h.cards_shown, bool(r.card_row.winfo_manager())
            return not (shown and row) and (shown or row or getattr(r, "_card_squeezed", False))
        assert ok(), (h.cards_shown, r.card_row.winfo_manager())
        h._place_cards = lambda w, right: []                 # 當作放不下：換成另外那一列；放得下了再換回來
        h.redraw()
        assert pump(lambda: not h.cards_shown and ok(), 5), (h.cards_shown, r.card_row.winfo_manager())
        del h._place_cards
        h.redraw()
        assert pump(ok, 5), (h.cards_shown, r.card_row.winfo_manager())
        from .gui.canvas_bars import HeadCanvas
        win = tk.Toplevel(root)                               # 不管這台螢幕多大：直接給它寬、窄的寬度
        try:
            win.geometry(f"{T.px(1000)}x{T.px(120)}+10+10")
            hc = HeadCanvas(win, "PPMS")
            hc.set(h.title, h.sub, "一行提示：在圖上點一下", h.chip)
            hc.set_cards(r._card_items)
            hc.on_copy = r._copy_number
            for w in (T.px(1000), T.px(230), T.px(1000)):
                hc.place(x=0, y=0, width=w)
                _upd(root)
                assert hc.cards_shown == (w > T.px(500)), (w, hc.cards_shown)
                for i in hc.find_all():
                    b = hc.bbox(i)
                    assert b is None or (b[0] >= -2 and b[2] <= w + 2 and b[3] <= int(float(hc.cget("height"))) + 2), f"標題列（寬 {w}）有東西超出去：{b}"
                assert not hc.cards_shown or max(hc.bbox(i)[2] for i in hc.find_all() if hc.type(i) == "text" and hc.itemcget(i, "text") in (
                    hc.title, hc.sub)) < min(b[0] for b in hc._card_boxes), "數字蓋到標題了"
            x0, y0, x1, y1, text = hc._card_boxes[0]
            hc.event_generate("<Motion>", x=int(x0 + 9), y=int(y0 + 9))
            assert "複製" in hc._tip_text
            hc.event_generate("<Button-1>", x=int(x0 + 9), y=int(y0 + 9))
            _upd(root)
            assert root.clipboard_get() == text and "7.2" in text
        finally:
            win.destroy()
        # 2. 長說明只留第一句；點一下看全部，記住；再點收起來
        full = pp.current.help
        assert str(pp.p_help.cget("text")).endswith("⋯") and full.startswith(str(pp.p_help.cget("text"))[:20]) and pp.p_help._tip_text == full
        pp.p_help._fold_click()
        _upd(root)
        assert str(pp.p_help.cget("text")) == full and app.state["long_help"] is True
        pp.select_analysis("BKT 轉變（2D 超導）")
        _upd(root)
        assert str(pp.p_help.cget("text")) == pp.current.help, "打開過全部的說明：換分析還是打開"
        pp.p_help._fold_click()
        assert str(pp.p_help.cget("text")).endswith("⋯") and app.state["long_help"] is False
        # 3. Raman 處理流程：格子變少（變矮）之後，下面不能留一塊空的
        app.switch("Raman")
        _upd(root)
        flows = [w for w in _walk_all(root) if isinstance(w, ChipFlow)]
        assert flows
        f = flows[0]
        items0 = list(f.items)
        f.set_items([(f"① 很長很長的名稱 {k}", True, f"n{k}") for k in range(9)])
        _upd(root)
        tall = f.master.winfo_reqheight()
        f.set_items(items0[:2])
        assert pump(lambda: f.master.winfo_reqheight() < tall and f.master.winfo_reqheight() <= max(f.winfo_reqheight(), T.px(40)) + T.px(12), 5), \
            (tall, f.master.winfo_reqheight(), f.winfo_reqheight())
        f.set_items(items0)
    finally:
        if long0 is None:
            app.state.pop("long_help", None)
        else:
            app.state["long_help"] = long0
        root.geometry(geo0)
        for p, folder, sel, an in keep:
            p.select_analysis(an)
            if folder:
                p.data.set_folder(folder, select=sel)
        app.state["used"] = used0
        if inst0:
            app.switch(inst0)
        _upd(root)
        TMP.remove(tmp)


def _gui_v1160(app, root, pump):
    """v0.116：清單的快速預覽、首頁「接著上次」的圖、⌕ 我想要…（新的樣子）、樣品「怎麼長出來的」、Flake 右欄的四格、圖表樣式的小圖、拖捲軸也補小圖。"""
    from .core import figlook as FL
    from .gui import list_thumbs as LT
    from .gui import quicklook as QL
    from .gui import theme as T
    from .testdata import write_all as _wa
    tmp = TMP.mkdtemp("magic_v1160_")
    pp = app.page("PPMS")
    keep = (pp.data.folder, list(pp.data.selected_paths()))
    inst0, used0, work0, thumbs0 = app.state.get("instrument"), list(app.state.get("used", [])), app.state.get("recent_work"), app.state.get("list_thumbs")
    low0, big0, look0, grid0, open0 = getattr(app, "low_power", False), QL.BIG, app.view.get("look"), app.view.get("grid", True), app.view.get("style_open", False)
    geo0, an0 = root.geometry(), pp.current.name
    t, q = pp.data.tree, pp.data.look

    def hover(i, x=None):
        t.see(i)                                             # 清單很短的時候（125%）：先捲到看得到
        _upd(root)
        b = t.bbox(i)
        t.event_generate("<Motion>", x=T.px(10) if x is None else x, y=int(b[1] + b[3] // 2))
    try:
        root.event_generate("<Motion>", warp=True, x=3, y=3)     # 滑鼠先移到角落：雲端沒有視窗管理員，預覽剛好跳在滑鼠底下時焦點會跑掉（1500×900、125%）
        app.low_power = False
        app.state["list_thumbs"] = True
        LT.refresh_all(app)
        _wa(os.path.join(tmp, "all"))
        d = os.path.join(tmp, "all", "PPMS")
        app.switch("PPMS")
        pp.data.set_folder(d)
        assert pump(lambda: _listed(pp.data, d), 15)
        pump(lambda: pp.busy is None, 10)
        tc = next(i for i in t.get_children() if "300K_2K" in i)
        t.see(tc)
        _upd(root)
        # 1. 滑鼠停在小圖上 → 大圖＋一句話；移到檔名上、移開就收
        shown, sel0 = pp.right.fig, list(pp.data.selected_paths())
        if pp.data.thumbs.width:
            hover(tc)
        else:                                                # 清單太窄（125%、150%）：小圖那一欄收起來了，只能按空白鍵
            hover(tc)
            pump(lambda: False, 0.5)
            assert not q.shown
            q.show(tc)
        assert pump(lambda: q.shown and q.path == tc, 5), "停在小圖上沒有跳出預覽"
        assert pump(lambda: any("掉到 0" in q.cv.itemcget(i, "text") for i in q.cv.find_all() if q.cv.type(i) == "text"), 10), "預覽要用一句話說這是什麼"
        words = [q.cv.itemcget(i, "text") for i in q.cv.find_all() if q.cv.type(i) == "text"]
        assert os.path.basename(tc) in words and any(" K" in s and "點" in s for s in words), words
        for i in q.cv.find_all():
            b = q.cv.bbox(i)
            assert b[0] >= 0 and b[1] >= 0 and b[2] <= q.cv.winfo_width() and b[3] <= q.cv.winfo_height(), f"預覽裡有東西被切掉：{b}"
        assert pp.right.fig is shown and pp.data.selected_paths() == sel0, "預覽不能動到現在選的檔、畫的圖"
        if pp.data.thumbs.width:
            hover(tc, x=T.px(120))
        else:
            t.event_generate("<Leave>")
        _upd(root)
        assert not q.shown, "滑到檔名上、移開要收起來"
        # 2. 選了檔按空白鍵：打開、↑↓ 跟著換、再按一次收
        t.focus_force()
        t.selection_set(tc)
        _upd(root)
        t.event_generate("<space>")
        assert pump(lambda: q.shown and q.pinned and q.path == tc, 5)
        t.event_generate("<Leave>")
        _upd(root)
        assert q.shown, "空白鍵打開的，滑鼠移開不收"
        other = next(i for i in t.get_children() if i != tc)
        fill = [t.insert("", "end", iid=f"_fill{k}") for k in range(60)]     # 那一列捲到看不到的地方也要跟著換（v0.117.0 雲端 125%：清單很短，預覽自己收起來）
        t.see(fill[-1])
        assert not t.bbox(other) and q.shown
        t.selection_set(other)
        assert pump(lambda: q.path == other and q.shown, 5), "換了選的檔，預覽要跟著換"
        t.delete(*fill)
        t.event_generate("<space>")
        _upd(root)
        assert not q.shown and not q.pinned
        # 3. 太大的檔不為了預覽去讀；省電模式滑過去不跳、按空白鍵才跳
        from . import readers as RD
        RD._CACHE.clear()
        QL._MADE.clear()
        QL.BIG = 1000
        im, lines = QL.get(app, "PPMS", tc, 100, 50)
        assert im is None and "MB" in lines[0] and not QL.loaded(tc), lines
        QL.BIG = big0
        app.low_power = True
        hover(tc)
        pump(lambda: False, 0.5)
        assert not q.shown, "省電模式：滑過去不讀檔"
        app.low_power = low0
        # 4. 拖捲軸（沒有滾輪、按鍵的事件）：新露出來的列也要有小圖
        many = os.path.join(tmp, "many")
        os.makedirs(many)
        with open(other, "rb") as fh_:
            raw = fh_.read()
        for k in range(120):
            with open(os.path.join(many, f"file_{k:03d}.dat"), "wb") as fh_:
                fh_.write(raw)
        pp.data.set_folder(many)
        assert pump(lambda: len(t.get_children()) == 120, 15)
        th = pp.data.thumbs
        assert pump(lambda: len(th._photos) >= 3 and not th._busy, 15)
        t.yview_moveto(0.6)
        assert pump(lambda: all(i in th._photos for i in th.visible()), 15), "捲過去的那幾列沒有補上小圖"
        # 5. 首頁「接著上次」：每張卡片是那筆資料自己的圖；給 AI 的截圖要塗掉；關掉小圖就不讀檔
        rm = os.path.join(tmp, "all", "Raman", "synthetic_monolayer.txt")
        app.state["recent_work"] = [{"path": tc, "key": "PPMS", "analysis": "R–T 與 Tc", "t": "2026-01-02 03:04"},
                                    {"path": rm, "key": "Raman", "analysis": "", "t": "2026-01-01 03:04"}]
        root.geometry(f"{T.px(1400)}x{T.px(860)}")
        _upd(root)
        h = app.show_home()
        _upd(root)
        if h.winfo_height() >= T.px(690):                    # 這台螢幕夠高才有圖（矮的只有一行字）
            # 看「這兩個檔有沒有圖」，不要數有幾張：慢的電腦上，前面還在算的那一個算完會多一張卡片（v0.119.0 雲端 125%）
            # 視窗剛改大小，首頁停一下才照新的大小重畫：要等，不能只看當下有沒有圖（v0.120.0 雲端 125%）
            assert pump(lambda: h._work and {tc, rm} <= {k[1] for k in h._real}, 20), \
                f"「接著上次」要有那筆資料自己的圖（{len(h._work)} 張卡片，問過 {len(h._asked)} 個，有圖的：{sorted(os.path.basename(k[1]) for k in h._real)}）"
            from PIL import Image
            im = Image.new("RGB", (root.winfo_width(), root.winfo_height()), "#ff0000")
            LT.cover(app, im, (root.winfo_rootx(), root.winfo_rooty()), 1.0)
            x, y, w, hh = h._work[0]
            at = (h.winfo_rootx() - root.winfo_rootx() + x + w // 2, h.winfo_rooty() - root.winfo_rooty() + y + hh // 2)
            assert im.getpixel(at) != (255, 0, 0), "給 AI 的截圖：首頁的圖要塗掉"
            app.state["list_thumbs"] = False
            app.show_home()
            QL._MADE.clear()
            app.show_home()
            pump(lambda: False, 0.4)
            assert not h._real and not QL._MADE, "設定裡關掉小圖：首頁也不為了圖去讀檔"
            app.state["list_thumbs"] = True
        assert not [b for b in h.boxes if b[2] > h.winfo_width() + 1], "首頁有東西超出右邊"
        h.go(next(b[4] for b in h.boxes if isinstance(b[4], tuple) and b[4][1]["path"] == tc))
        assert pump(lambda: pp.busy is None and not h.shown and pp.current.name == "R–T 與 Tc", 15), "點「接著上次」要回到那個檔、那個分析"
        # 6. 圖表樣式：點小圖就換；樣式列平常是畫的，也看得到三張小圖
        rp = pp.right
        if not app.view.get("style_open", False):
            rp.toggle_style()
        _upd(root)
        lp = rp.look_cb
        g = rp.style_bar.group_of(lp)
        assert rp.style_bar.activate(g)
        _upd(root)
        for k, look in enumerate(lp.looks):
            lp.event_generate("<Button-1>", x=k * (lp.tw + lp.gap) + lp.tw // 2, y=lp.th // 2)
            _upd(root)
            assert FL.norm(app.view.get("look")) == look == rp.look_var.get(), look
            assert pump(lambda: pp.busy is None, 10)
        # 7. ⌕ 我想要…：打字、選頁、Enter 帶過去；原本大小和縮到最小都放得下
        f = app.open_finder()
        _upd(root)
        _audit_window(f, "⌕ 我想要…（v0.116）", root)
        f.var.set("Tc")
        _upd(root)
        assert f.rows and f.tree.selection(), "打了字要先選好最像的那一個"
        n_all = len(f.rows)
        f.pick_page("PPMS")
        _upd(root)
        assert 0 < len(f.rows) <= n_all and all(e[1] == "PPMS" for e in f.rows.values()), "只看 PPMS 的"
        assert f.preview.find_all(), "右邊要有選到的那一個的圖和說明"
        f.destroy()
        # 8. 樣品頁：夠寬時右邊有「怎麼長出來的」，點哪一張就到那一步
        from .gui import stepart as SA
        from .gui.sample_hero import SampleHero
        sp = app.page("Samples")
        app.switch("Samples")
        if sp.lib is None or not sp.lib.samples:
            sp.open_demo()
        assert pump(lambda: sp.tree.get_children(), 15)
        sp.tree.selection_set(sp.tree.get_children()[0])
        assert pump(lambda: sp.tl.get_children() and [w for w in sp.body.winfo_children() if isinstance(w, SampleHero)], 10)
        hero = next(w for w in sp.body.winfo_children() if isinstance(w, SampleHero))
        rec = sp.record()
        st = SA.stages(rec)
        assert len(st) >= 2 and [s[0] for s in st] == sorted(s[0] for s in st)
        hero.place(x=0, y=0, width=T.px(1100))               # 不管這台螢幕多寬，直接給它夠寬的空間
        assert pump(lambda: len(hero.tiles) >= 2, 5), "夠寬時要畫出每一步的小圖"
        assert hero.tiles[-1][4] == st[-1][0] and hero.tiles[0][4] == st[0][0], "第一張 = 第一次長出東西，最後一張 = 現在"
        assert hero.tiles[-1][2] <= T.px(1100), "小圖超出右邊"
        x0, y0, x1, y1 = hero.tiles[0][:4]
        hero.event_generate("<Motion>", x=int(x0 + 9), y=int(y0 + 9))
        assert "點一下" in hero._tip_text and hero._hot is hero.tiles[0]
        hero.event_generate("<Button-1>", x=int(x0 + 9), y=int(y0 + 9))
        assert pump(lambda: sp.step_id == st[0][1]["id"], 5), "點小圖要到時間軸的那一步"
        # 9. Flake 右欄：還沒選東西時四格數字，點一格到那一步
        fp = app.page("Flake")
        from .gui.canvas_rows import StatTiles
        app.switch("Flake")
        _upd(root)
        fp.sel = None
        fp.gs.items = []
        fp._props_sig_shown = None
        fp.fill_props()
        _upd(root)
        tiles = [w for w in fp.prop_host.body.winfo_children() if isinstance(w, StatTiles)]
        assert len(tiles) == 1 and [i[1] for i in tiles[0].items] == ["照片", "flake", "contact", "引線"]
        assert tiles[0].items[0][2] == str(len(fp.d["photos"]))
        tw = tiles[0]
        assert len(tw.boxes) == 4 and max(b[2] for b in tw.boxes) <= tw.winfo_width() and max(b[3] for b in tw.boxes) <= tw.winfo_height() + 1, "四格超出去了"
        step0 = fp.step
        b = tw.boxes[1]
        tw.event_generate("<Button-1>", x=int(b[0] + 9), y=int(b[1] + 9))
        _upd(root)
        assert fp.step == 2, "點 flake 那一格要到「描 flake」"
        fp.show_step(step0)
    finally:
        QL.BIG = big0
        app.low_power = low0
        q.hide()
        app.hide_home()
        for k, v in (("recent_work", work0), ("list_thumbs", thumbs0)):
            if v is None:
                app.state.pop(k, None)
            else:
                app.state[k] = v
        LT.refresh_all(app)
        pp.right.set_look(look0)
        app.view["grid"] = grid0
        app.view["style_open"] = open0
        pp.right.sync_style_open()
        pp.right.sync_view()
        root.geometry(geo0)
        pp.select_analysis(an0)
        if keep[0]:
            pp.data.set_folder(keep[0], select=keep[1])
        app.state["used"] = used0
        if inst0:
            app.switch(inst0)
        _upd(root)
        TMP.remove(tmp)


def _gui_v1150(app, root, pump):
    """v0.115：背景在算東西時切頁不用等、開軟體時背景工作等視窗出來才開始、別頁的按鈕樣式用到才做。"""
    import statistics
    import threading
    from tkinter import ttk

    from .core import gilshare as G
    from .gui import theme as T
    keys = [k for k in ("PPMS", "SQUID", "Raman", "AFM", "Samples") if k in app.pages]
    pump(lambda: all(p.busy is None for p in app.pages.values()), 20)

    def switching():
        out = []
        for k in keys * 2:
            t = time.perf_counter()
            app.switch(k)
            _upd(root, 60)                                   # 故意讓背景一直算：偶爾一次超過 8 秒不算卡死（v0.118.0 雲端 Windows 3.9），看的是中位數
            out.append((time.perf_counter() - t) * 1000)
            pump(lambda: False, 0.02)
        return statistics.median(out)
    stop = threading.Event()

    def burn():
        x = 0
        while not stop.is_set():
            for i in range(2000):
                x = (x * 31 + i) % 1000003
    try:
        # 1. 背景有一件、兩件事在算：切頁還是很快（以前一件事 1–2 秒、兩件事 2–11 秒）
        idle = switching()
        msg = f"切頁：背景沒事 {idle:.0f} ms"
        for n in (1, 2) if G._on else ():
            stop.clear()
            jobs = [app.submit(burn) for _ in range(n)]
            pump(lambda: G.running() >= n, 5)
            ms = switching()
            stop.set()
            for j in jobs:
                j.result(20)
            msg += f"、{n} 件事在算 {ms:.0f} ms"
            # 這裡只看「gilshare 有沒有作用」：沒有作用時雲端 Windows 是 2100–2700、7300–11000 ms，有作用是 60、600–1750 ms（Mac 660、1630）。
            # v0.115.0 第一次寫的 600、1500 太貼近平常的數字，v0.116.0 有兩台剛好超過一點點
            assert ms < (1200, 3500)[n - 1] + 4 * idle, f"背景在算東西時切頁太慢：{msg}（gilshare 沒有作用？以前是 2–11 秒）"
        print(f"    {msg}")
        assert pump(lambda: G.running() == 0, 10)
        # 2. 開軟體：視窗畫出來之前背景工作先等；之後開始做，並在背景載入 scipy，載完才預先建頁
        done, libs = [], app._libs
        app._go.clear()
        app._libs = ""
        fut = app.submit(lambda: done.append(1))
        pump(lambda: False, 0.3)
        assert not done, "視窗還沒畫出來，背景工作不要開始"
        app.start_background()
        assert pump(lambda: done, 5), "視窗出來之後背景工作要開始"
        assert pump(lambda: app._libs == "done", 20), "背景載入 scipy 沒有做完"
        fut.result(5)
        assert libs == "done"
        # 3. 別頁的樣式還沒做就用到（開軟體的前幾秒）：當場做好
        T.LATER["SQUID"] = app.style
        b = ttk.Button(root, text="⟳ 試試看", style="SQUID.Accent.TButton")
        assert "SQUID" not in T.LATER and str(b.cget("style")) == "SQUID.Accent.TButton"
        b.destroy()
    finally:
        stop.set()
        app._go.set()
        app._libs = "done"
        T.LATER.pop("SQUID", None)
        app.switch("PPMS")
        _upd(root)


def _gui_v1140(app, root, pump):
    """v0.114：清單小圖（只讀看得到的、讀不懂的不重試、大檔打開過才有、可以關掉）、樣品的時間軸／剖面／看板、圖的三種樣子、小視窗標題列。"""
    from .gui import list_thumbs as LT
    from .gui import settings_dialog as SD
    from .gui import theme as T
    from .gui.dialog_head import DialogHead
    from .testdata import write_all as _wa
    tmp = TMP.mkdtemp("magic_v1140_")
    inst0, used0, state0 = app.state.get("instrument"), list(app.state.get("used", [])), app.state.get("list_thumbs")
    pp, sp = app.page("PPMS"), app.page("Samples")
    keep = (pp.data.folder, list(pp.data.selected_paths()))
    slow0 = LT.SLOW
    big0, look0, grid0, low0 = LT.BIG, app.view.get("look"), app.view.get("grid", True), app.low_power
    th, t = pp.data.thumbs, pp.data.tree
    read = []
    make0 = th.make
    th.make = lambda p: (read.append(p), make0(p))[1]

    def img(tree, i):
        v = tree.item(i, "image")
        return str(v[0] if isinstance(v, (tuple, list)) and v else v)

    def drawn(tr, i, tree):
        return i in tr._photos and img(tree, i) == str(tr._photos[i][1])
    try:
        app.switch("PPMS")
        # 1. 每個檔一張；讀不懂的留著底、不會一直重試；太大的不讀
        _wa(os.path.join(tmp, "all"))
        d = os.path.join(tmp, "all", "PPMS")
        with open(os.path.join(d, "zz_broken.dat"), "w", encoding="utf-8") as fh_:
            fh_.write("這不是量測檔")
        LT.BIG = 100_000                                     # synthetic_300K_2K_300K.dat 約 120 KB
        LT.SLOW = 60.0                                       # 雲端很忙時讀一個檔也會超過 1.5 秒；「很慢就停」在 tests/test_list_thumbs.py 用假的時鐘測
        pp.data.set_folder(d)
        assert pump(lambda: len(t.get_children()) == 7, 15), t.get_children()
        good = [i for i in t.get_children() if "broken" not in i and "300K_2K" not in i]
        bad = next(i for i in t.get_children() if "broken" in i)
        large = next(i for i in t.get_children() if "300K_2K" in i)
        assert pump(lambda: all(drawn(th, i, t) for i in good), 20), ("清單前面要有小圖", [i for i in good if not drawn(th, i, t)])
        pump(lambda: not th._busy, 5)
        assert img(t, bad) == str(th.blank()) and img(t, large) == str(th.blank()), "讀不懂、太大的檔：留著底"
        assert large not in read, "太大的檔不要為了小圖去讀"
        n = len(read)
        for _ in range(3):
            th.soon(1)
            pump(lambda: False, 0.1)
        assert len(read) == n, f"讀不懂的檔不要一直重試：{read[n:]}"
        LT.BIG = big0
        th.opened([large])                                   # 打開過（或不算大了）→ 補上
        assert pump(lambda: drawn(th, large, t), 10), "大檔打開過之後要補上小圖"
        # 正在量的檔變長了：小圖跟著換（同一個檔不會每次更新都重讀）
        live = next(i for i in good if "BKT_RT" in i)
        old_ph = th._photos[live][1]
        with open(live, encoding="utf-8") as fh_:
            rows = fh_.read().rstrip("\n").split("\n")
        with open(live, "w", encoding="utf-8") as fh_:
            fh_.write("\n".join(rows[:-200]) + "\n")
        os.utime(live, (1, 1))
        read.clear()
        pp.data.rescan()
        assert pump(lambda: any(f["path"] == live and f["mtime"] < 100 for f in pp.data.files), 10)
        pump(lambda: False, 0.5)
        assert live not in read, "剛畫過的檔不要馬上又讀一次"
        again0, LT.AGAIN = LT.AGAIN, 0.0
        try:
            os.utime(live, (50, 50))
            pp.data.rescan()
            assert pump(lambda: live in read and th._photos[live][1] is not old_ph, 10), "檔案變了，小圖要跟著換"
        finally:
            LT.AGAIN = again0
        # 2. 400 個檔：只讀看得到的那幾個；清單換掉就停
        many = os.path.join(tmp, "many")
        os.makedirs(many)
        src = open(os.path.join(d, "synthetic_xBKT_RT.dat"), encoding="utf-8").read()
        for i in range(400):
            with open(os.path.join(many, f"run{i:03d}.dat"), "w", encoding="utf-8") as fh_:
                fh_.write(src)
        read.clear()
        pp.data.set_folder(many)
        assert pump(lambda: len(t.get_children()) == 400, 20)
        assert pump(lambda: len(th._photos) >= 3, 15)
        pump(lambda: not th._busy, 10)
        see = len(th.visible())
        assert len(set(read)) <= see + 3 < 60, f"看得到 {see} 個，卻讀了 {len(set(read))} 個"
        # AI 連線的截圖：沒打開的檔案的小圖要塗掉（用真的那一條路拍：Windows 是 PrintWindow，座標從視窗的外框算）
        from .gui import ai_link as AL
        cls = next(v for v in vars(AL).values() if isinstance(v, type) and "t_screenshot" in vars(v))
        shooter = type("Shooter", (), {"app": app, "_grab_raw": cls._grab_raw})()
        root.lift()
        _upd(root)
        try:
            raw, (ox, oy), f_ = shooter._grab_raw()
        except Exception:                                    # noqa: BLE001（這台電腦不能拍螢幕）
            raw = None
        if raw is not None:
            bx = (t.winfo_rootx() - ox + T.px(4), t.winfo_rooty() - oy + T.px(40), t.winfo_rootx() - ox + th.w, t.winfo_rooty() - oy + T.px(90))
            bx = tuple(int(v * f_) for v in bx)
            before = len(raw.crop(bx).getcolors(100000))
            LT.cover(app, raw, (ox, oy), f_)
            assert before > 3, f"拍到的位置應該要有小圖（不然座標算錯了）：{before} 種顏色"
            assert len(raw.crop(bx).getcolors(100000)) == 1, "給 AI 的截圖不能有沒打開的檔案的小圖"
        # 3. 關掉：整欄收起來，不讀檔；打開又回來
        app.state["list_thumbs"] = False
        LT.refresh_all(app)
        read.clear()
        _upd(root)
        assert "tree" not in str(t.cget("show")) and not th.width, t.cget("show")
        t.yview_moveto(0.5)
        th.soon(1)
        pump(lambda: False, 0.3)
        assert not read, "關掉之後不要再為了小圖讀檔"
        app.state["list_thumbs"] = True
        LT.refresh_all(app)
        assert "tree" in str(t.cget("show"))
        app.low_power = True
        assert not th.wanted() and sp.thumbs.wanted(), "省電模式：不為了小圖讀檔；從紀錄直接畫的（樣品、蝕刻）照舊"
        app.low_power = low0
        # 4. 圖的樣子：三種都換得過去、換得回來；格線跟著（期刊沒有格線）；其他頁也記得
        pp.data.set_folder(d, select=[next(i for i in good if "BKT_RT" in i)])
        assert pump(lambda: pp.right.fig.axes and pp.right.fig.axes[0].lines, 20)
        rp = pp.right
        rp.set_look("經典")
        _upd(root)

        def edges():
            return [s.get_visible() for s in rp.fig.axes[0].spines.values()]
        assert all(edges())
        old = (rp.fig.axes[0].get_xlim(), len(rp.fig.axes[0].lines[0].get_xdata()))
        rp.set_look("期刊")
        _upd(root)
        assert all(edges()) and app.view["look"] == "期刊" and app.view["grid"] is False and not rp.grid_var.get()
        rp.set_look("清爽")
        _upd(root)
        assert edges().count(True) == 2 and app.view["grid"] is True and rp.look_var.get() == "清爽"
        assert (rp.fig.axes[0].get_xlim(), len(rp.fig.axes[0].lines[0].get_xdata())) == old, "換樣子不能動到資料和範圍"
        app.page("SQUID").right.sync_view()
        assert app.page("SQUID").right.look_var.get() == "清爽"
        # AFM 頁自己畫圖：在別頁換了樣子，切回來時已經畫好的剖面和字也要換（不用重量一次）
        from .core import figlook as FL
        from .testdata import afm_flake
        ap = app.page("AFM")
        keep_afm = (ap.folder, ap.st.get("file"))
        try:
            fp_ = afm_flake(os.path.join(tmp, "afm"))
            app.switch("AFM")
            ap.set_folder(os.path.dirname(fp_), select=fp_)
            assert pump(lambda: ap.img is not None and ap.result is not None and ap.ax_pr.lines, 20), "AFM 檔沒有打開"
            for look, sides in (("經典", 4), ("清爽", 2)):
                app.switch("PPMS")
                rp.set_look(look)
                app.switch("AFM")
                assert pump(lambda: sum(s.get_visible() for s in ap.ax_pr.spines.values()) == sides, 5), f"AFM 的剖面沒有換成「{look}」"
                assert ap.ax_pr.xaxis.label.get_fontfamily() == FL.fonts(look) == ap.ax_img.xaxis.label.get_fontfamily(), look
        finally:
            if keep_afm[0]:
                ap.set_folder(keep_afm[0], select=keep_afm[1])
            app.switch("PPMS")
        # 5. 樣品頁：時間軸每一步有節點、右邊有剖面大圖、清單有小圖、看板的卡片
        app.switch("Samples")
        if sp.lib is None or not sp.lib.samples:
            sp.open_demo()
        assert pump(lambda: sp.tree.get_children(), 15)
        sp.tree.selection_set(sp.tree.get_children()[0])
        assert pump(lambda: sp.tl.get_children(), 10)
        assert all(img(sp.tl, i) for i in sp.tl.get_children()), "時間軸每一步都要有節點"
        assert not any(str(sp.tl.set(i, "step"))[:1] in "✎≡✧✚⊓△◎↗⌇Σ" for i in sp.tl.get_children()), "圖示已經是畫的，不要再放符號"
        from .gui.sample_hero import SampleHero
        hero = [w for w in sp.body.winfo_children() if isinstance(w, SampleHero)]
        assert len(hero) == 1 and hero[0].mats, "右邊最上面要有這顆樣品的剖面"
        first = sp.tree.get_children()[0]
        assert pump(lambda: drawn(sp.thumbs, first, sp.tree), 10), "樣品清單要有剖面小圖"
        kb = sp.open_kanban()
        assert pump(lambda: sum(len(c._photos) for c in set(kb.cards.values())) == len(kb.cards), 20), "看板每張卡片都要有剖面"
        _audit_window(kb, "樣品看板（v0.114）", root)
        col = kb.cards[first]
        y0, _y1 = col.boxes[first]
        col.yview_moveto(0)
        _upd(root)
        got = []
        col.on_pick = got.append
        col.event_generate("<Button-1>", x=20, y=int(y0 + 10))
        _upd(root)
        assert got and got[0]["key"] == first, "點看板的卡片要選到那顆"
        kb.destroy()
        # 6. 小視窗的標題列：每個視窗同一種；很矮時自動變窄
        dlg = SD.SettingsDialog(app)
        _upd(root)
        head = next(w for w in dlg.winfo_children() if isinstance(w, DialogHead))
        assert head.winfo_height() >= T.px(30) and head.cget("text") == "⚙ 設定"
        dlg.vars["_list_thumbs"].set(False)
        dlg.save()
        _upd(root)
        assert app.state["list_thumbs"] is False and not th._shown, "設定裡關掉要馬上生效"
    finally:
        th.make = make0
        LT.BIG, LT.SLOW = big0, slow0
        app.low_power = low0
        for w in [w for w in root.winfo_children() if isinstance(w, (SD.SettingsDialog,))]:
            w.destroy()
        if state0 is None:
            app.state.pop("list_thumbs", None)
        else:
            app.state["list_thumbs"] = state0
        LT.refresh_all(app)
        pp.right.set_look(look0)
        app.view["grid"] = grid0
        pp.right.sync_view()
        if keep[0]:
            pp.data.set_folder(keep[0], select=keep[1])
        app.state["used"] = used0
        if inst0:
            app.switch(inst0)
        _upd(root)
        TMP.remove(tmp)


def _gui_v1050(app, root, pump):
    """v0.105：簡單模式一句話說結論（點一下看詳細數字、切回完整和以前一樣）、只接 Bridge 3 的檔、首頁「接著上次」。"""
    import numpy as np
    import pandas as _pd
    from .testdata import write_all as _wa
    tmp = TMP.mkdtemp("magic_v1050_")
    prev = app.state.get("instrument")
    pp = app.page("PPMS")
    keep = (pp.data.folder, list(pp.data.selected_paths()), pp.current.name)
    mode0, work0, prompts0 = app.state.get("ui_mode"), app.state.get("recent_work"), app.prompts
    r, geo0 = pp.right, root.winfo_geometry()
    try:
        d = os.path.join(tmp, "all")
        _wa(d)
        rt = os.path.join(d, "PPMS", "synthetic_300K_2K_300K.dat")
        app.set_ui_mode("完整")
        app.switch("PPMS")
        pp.select_analysis("R–T 與 Tc")
        pp.data.set_folder(os.path.join(d, "PPMS"), select=[rt])
        assert pump(lambda: pp.last is not None and pp.last["analysis"].name == "R–T 與 Tc" and pp.last["items"][0].path == rt, 30)
        _upd(root)
        panel, h0 = pp.panel(), pp._p_bottom.winfo_height()
        full = (list(panel.order), list(panel.adv_keys), bool(r._txtf.winfo_manager()), str(pp.p_help.cget("text")))
        assert r.band is None or not r.band.winfo_manager(), "完整模式沒有那一塊"
        # 0. 切到簡單再切回來高度要一樣；檔案清單被拉到最小的時候也是（還原時不能另外規定最小高度）
        vp, sash0 = pp.vpaned, pp.vpaned.get_sash(0)
        for pos in (sash0, vp.fixed_need()):
            vp.set_sash(0, pos)
            pump(lambda: False, 0.3)
            h1 = pp._p_bottom.winfo_height()
            for m_ in ("簡單", "完整"):
                app.set_ui_mode(m_)
                pump(lambda: False, 0.8)
            assert abs(pp._p_bottom.winfo_height() - h1) <= 4, (pos, h1, pp._p_bottom.winfo_height(), vp.winfo_height())
        vp.set_sash(0, sash0)
        _upd(root)
        # 1. 簡單：圖上面有一句話，文字結果收起來；選欄位的收進進階設定
        app.set_ui_mode("簡單")
        pump(lambda: False, 0.8)
        assert r.band.winfo_ismapped() and "攝氏" in r.band.answer and r.band.winfo_height() > 20
        assert not r._txtf.winfo_manager(), "簡單模式文字結果先收起來"
        assert "y" not in panel.visible_keys() and "T_range" in panel.visible_keys()
        assert pp._p_bf.box_of(pp.quick_save) and not pp._p_bf.box_of(pp.redo_menu_btn), "簡單模式：要看得到「存圖」、「重做」收起來"
        assert pp.features.plain is not None and str(pp.p_help.cget("text")) == "幾度會變成超導？"
        for i in r.band.find_all():
            b = r.band.bbox(i)
            assert b[0] >= -1 and b[2] <= r.band.winfo_width() + 2 and b[3] <= r.band.winfo_height() + 2, "結論那一塊的字超出去"
        style0 = r.view.get("style_open", False)
        for size, style in ((None, False), ("1028x700", False), ("1028x700", True)):      # 視窗矮、樣式列也開著時，點「詳細數字」也要看得到
            r.view["style_open"] = style
            r.sync_style_open()
            if size:
                root.geometry(size)
                pump(lambda: False, 0.5)
            r.toggle_details()
            pump(lambda: False, 0.4)
            assert r._txtf.winfo_ismapped() and "收起" in r.band.more
            line = r.text.dlineinfo("1.0")
            assert line and r.text.winfo_height() > 2 * line[3], ("文字結果看不到兩行", size, r.text.winfo_height(), r.vpaned.winfo_height())
            assert r.host.winfo_height() > 30, ("圖不能整個不見", size, r.host.winfo_height(), r.vpaned.winfo_height(), r.winfo_height(), r.band.winfo_height(),
                                                r.style_bar.winfo_ismapped(), r.aux_row.winfo_ismapped(), root.winfo_geometry(), app.root.minsize())
            r.toggle_details()
            pump(lambda: False, 0.2)
            assert not r._txtf.winfo_manager()
        r.view["style_open"] = style0
        r.sync_style_open()
        root.geometry(geo0)
        pump(lambda: False, 0.4)
        # 2. 只接 Bridge 3：自動換，寫成一則提醒
        t = np.linspace(2, 30, 80)
        with open(os.path.join(tmp, "b3.dat"), "w", encoding="utf-8") as f:
            f.write("[Header]\nTITLE,x\nBYAPP,Resistivity\n[Data]\n")
            _pd.DataFrame({"Temperature (K)": t, "Magnetic Field (Oe)": 0 * t, "Bridge 3 Resistance (Ohms)": 5 / (1 + np.exp(-(t - 7) * 6))}).to_csv(f, index=False)
        p3 = os.path.join(tmp, "b3.dat")
        pp.data.set_folder(tmp, select=[p3])
        assert pump(lambda: pp.last is not None and pp.last["items"][0].path == p3, 30)
        assert "Bridge 3" in r.text.get("1.0", "end") and r.band.warn >= 1 and "7" in r.band.answer, (r.band.answer, r.band.warn)
        # 3. 沒有電阻的檔：說清楚是什麼檔，結論那一塊收起來
        with open(os.path.join(tmp, "log.dat"), "w", encoding="utf-8") as f:
            f.write("[Header]\nTITLE,x\nBYAPP,Resistivity\n[Data]\n")
            _pd.DataFrame({"Temperature (K)": t, "Magnetic Field (Oe)": 0 * t, "Sample Position (deg)": 0 * t}).to_csv(f, index=False)
        pp.data.set_folder(tmp, select=[os.path.join(tmp, "log.dat")])
        assert pump(lambda: "環境紀錄" in r.text.get("1.0", "end"), 30), r.text.get("1.0", "end")[:200]
        _upd(root)
        assert not r.band.winfo_manager() and r._txtf.winfo_manager(), "出錯時要看得到原因"
        # 4. 首頁「接著上次」
        app.prompts = True
        app.state["recent_work"] = []
        app.note_work(rt, "PPMS", "曲線檢視")
        app.note_work(os.path.join(tmp, "不見了.dat"), "PPMS", "曲線檢視")
        app.note_work(p3, "PPMS", "R–T 與 Tc")
        app.prompts = prompts0
        assert [w["path"] for w in app.recent_work()] == [os.path.abspath(p3), os.path.abspath(rt)]
        h = app.show_home()
        pump(lambda: False, 0.4)
        chips = [b for b in h.boxes if isinstance(b[4], tuple)]
        assert len(chips) == 2 and all(b[2] <= h.winfo_width() for b in chips)
        h.go(chips[1][4])
        assert pump(lambda: pp.last is not None and pp.last["items"][0].path == os.path.abspath(rt) and pp.current.name == "曲線檢視", 30)
        assert not h.shown
        # 5. 切回完整：一模一樣
        pp.select_analysis("R–T 與 Tc")
        app.set_ui_mode("完整")
        pump(lambda: pp.last is not None and pp.last["analysis"].name == "R–T 與 Tc", 30)
        pump(lambda: False, 0.8)
        assert (list(panel.order), list(panel.adv_keys), bool(r._txtf.winfo_manager()), str(pp.p_help.cget("text"))) == full
        assert not r.band.winfo_manager() and pp._p_bf.box_of(pp.redo_menu_btn) and not pp._p_bf.box_of(pp.quick_save), "回到完整模式：「重做」要回來、「存圖」收進選單"
        assert abs(pp._p_bottom.winfo_height() - h0) <= 12, (pp._p_bottom.winfo_height(), h0)
    finally:
        app.prompts = prompts0
        root.geometry(geo0)
        app.hide_home()
        if work0 is None:
            app.state.pop("recent_work", None)
        else:
            app.state["recent_work"] = work0
        app.set_ui_mode(mode0 or "完整")
        pp.select_analysis(keep[2])
        if keep[0]:
            pp.data.set_folder(keep[0], select=keep[1])
        pump(lambda: False, 0.6)
        if prev:
            app.switch(prev)
        _upd(root)
        TMP.remove(tmp)


def _gui_v1040(app, root, pump):
    """v0.104：首頁「今天想做什麼？」、看資料建議分析、圖上的字中英切換（切回來一模一樣）、沒資料的頁面有開始按鈕。"""
    from matplotlib.text import Text as _Text
    from .core import figlang as _L
    from .testdata import write_all as _wa
    from .gui import welcome as _W
    tmp = TMP.mkdtemp("magic_v1040_")
    prev = app.state.get("instrument")
    pp, rp, ep = app.page("PPMS"), app.page("Raman"), app.page("Etching")
    keep = [(p, p.data.folder, list(p.data.selected_paths()), p.current.name) for p in (pp, rp)]
    lang0, src0 = app.view.get("fig_lang"), ep.data.source_var.get()
    nos = [(p, list(p.st.get("no_suggest", []))) for p in (pp, rp)]
    geo = root.winfo_geometry()
    try:
        d = os.path.join(tmp, "all")
        _wa(d)
        # 1. 首頁：每張卡片都在畫面裡，小視窗放不下可以捲
        app.switch("PPMS")
        h = app.show_home()
        assert h.shown and pump(lambda: len(h.boxes) == len(_W.CARDS) + 2, 5)
        for size in ("1440x900", "1000x620"):
            root.geometry(size)
            pump(lambda: False, 0.4)
            W, H = h.winfo_width(), h.winfo_height()
            end = max(b[3] for b in h.boxes)
            assert all(b[0] >= 0 and b[2] <= W for b in h.boxes), (size, W, h.boxes)
            assert end <= H or h._tall, "放不下又不能捲"
            for i in h.find_all():
                if h.type(i) == "text":
                    b = h.bbox(i)
                    assert b[0] >= 0 and b[2] <= W, ("首頁的字超出去", h.itemcget(i, "text"), b, W)
        root.geometry(geo)
        pump(lambda: False, 0.3)
        app.show_home()                                    # 再按一次 = 收起來
        assert not h.shown
        app.show_home()
        app.switch("Raman")
        assert not h.shown, "切頁要收起首頁"
        # 2. 選一個檔：自動認、自動挑分析
        for rel, page, want in (("PPMS/synthetic_xHall_RH_2K.dat", pp, "R–H：磁阻與 Hall"),
                                ("Raman/synthetic_map_MoS2_long.csv", rp, "Raman mapping（分布圖）")):
            app.show_home()
            assert app.pick_any(os.path.join(d, *rel.split("/")))
            assert pump(lambda: page.last is not None and page.last["analysis"].name == want
                        and page.last["items"][0].path.endswith(os.path.basename(rel)), 30), (rel, page.current.name)
            assert not h.shown and app.current is page
        assert rp.last["params"]["material"] == "MoS₂"
        # 3. 快速檢視：只建議，不自己換；按了才換
        app.switch("PPMS")
        pp.st["no_suggest"] = []
        pp.select_analysis(pp.analyses[0].name)
        pp.data.set_folder(os.path.join(d, "PPMS"), select=[os.path.join(d, "PPMS", "synthetic_xHall_RH_2K.dat")])
        row = lambda: getattr(pp.right, "sug_row", None) is not None and bool(pp.right.sug_row.winfo_manager())   # noqa: E731
        assert pump(lambda: row() and pp.last is not None, 30), "沒有出現建議"
        assert pp.current is pp.analyses[0], "不能自己換掉使用者選的分析"
        assert "R–H" in pp.right.sug_btn.cget("text")
        pp.right.sug_btn.invoke()
        assert pump(lambda: pp.last is not None and pp.last["analysis"].name == "R–H：磁阻與 Hall", 30) and not row()
        # 4. 圖上的字：English → 沒有中文；切回來一模一樣
        texts = lambda: sorted(t.get_text() for t in pp.right.fig.findobj(_Text) if t.get_text())      # noqa: E731
        pp.select_analysis("R–T 與 Tc")
        rt = os.path.join(d, "PPMS", "synthetic_300K_2K_300K.dat")
        pp.data.set_folder(os.path.join(d, "PPMS"), select=[rt])
        assert pump(lambda: pp.last is not None and pp.last["analysis"].name == "R–T 與 Tc" and pp.last["items"][0].path == rt, 30)
        zh = texts()
        assert any(_L.CJK.search(t) for t in zh)
        pp.right.lang_var.set("English")
        pp.right._style_changed()
        pump(lambda: False, 0.8)
        assert not [t for t in texts() if _L.CJK.search(t)], texts()
        pp.right.lang_var.set("中文")
        pp.right._style_changed()
        pump(lambda: False, 0.8)
        assert texts() == zh, "切回中文和原本不一樣"
        # 5. Etching 沒有紀錄：有開始按鈕（不是只有一行字）
        import pandas as _pd
        app.switch("Etching")
        real = ep.data.df
        ep.data.source_var.set("本機 CSV")
        ep.data.df = _pd.DataFrame(columns=real.columns if real is not None else [])
        assert ep._start_records() and ep._start.shown
        _upd(root)
        assert ep._start.pick_btn.cget("text") == "＋ 新增紀錄" and ep._start.pick_btn.winfo_ismapped()
        ep.data.df = real
    finally:
        app.hide_home()
        app.view["fig_lang"] = lang0 or "中文"
        _L.set_lang(app.view["fig_lang"])
        root.geometry(geo)
        ep.data.source_var.set(src0)
        ep.data.reload()
        for p, v in nos:
            p.st["no_suggest"] = v
        for p, folder, sel, name in keep:
            p.right.set_suggest("")
            p.select_analysis(name)
            if folder:
                p.data.set_folder(folder, select=sel)
        pump(lambda: False, 0.5)
        if prev:
            app.switch(prev)
        _upd(root)
        TMP.remove(tmp)


def _gui_v1030(app, root, pump):
    """v0.103：大張 AFM 改校正參數在背景算（要用結果時當場算完）；選好幾筆蝕刻紀錄一起填樣品編號；編修光譜打開時不白畫。"""
    import threading
    import numpy as _np
    from .core import settings as _S
    from .etching import store as _store
    from .gui import afm_page as _AP
    from .testdata import afm_flake as _flk
    from .testdata import etching_csv_v2 as _csv
    tmp = TMP.mkdtemp("magic_v1030_")
    prev = app.state.get("instrument")
    ap, ep, rp = app.page("AFM"), app.page("Etching"), app.page("Raman")
    keep = (ap.folder, ap.st.get("file"), bool(ap.pair_var.get()))
    var, opts = ap.vars["rows"]
    rows0 = var.get()
    real = _AP.PR.process
    log_path = _S.etching_csv(app.settings)
    old_log = log_path.read_bytes() if log_path.exists() else None
    hist_path = _store.history_path(log_path)
    old_hist = hist_path.read_bytes() if hist_path.exists() else None
    src, main = ep.data.source_var.get(), threading.main_thread()
    try:
        # 1. 大張 AFM 改「逐行校正」
        app.switch("AFM")
        ap.pair_var.set(False)
        ap.open_file(_flk(os.path.join(tmp, "big"), n=640, sample="901"))
        assert ap.img.data.size >= ap.BIG_PX
        names = [t for _k, t in opts]
        a, b = names[0], names[1]
        want = {}
        for t in (a, b):
            var.set(t)
            ap.reprocess()
            want[t] = ap.z.copy()
        assert not _np.array_equal(want[a], want[b])
        where = []

        def spy(*x, **k):
            where.append(threading.current_thread() is main)
            return real(*x, **k)
        _AP.PR.process = spy
        var.set(a)
        ap._combo_changed("rows")
        assert _np.array_equal(ap.z, want[b]), "大張的要在背景算，不能當場停住"
        assert pump(lambda: _np.array_equal(ap.z, want[a]), 60), "背景算好沒有換上去"
        assert where and not any(where), where
        var.set(b)
        ap._combo_changed("rows")
        var.set(a)
        ap._combo_changed("rows")                          # 馬上又改：以最後的為準
        pump(lambda: ap._soon_p is None, 60)
        pump(lambda: False, 1.0)
        assert _np.array_equal(ap.z, want[a]), "比較早的那次不能蓋掉後來改的"
        var.set(b)
        ap._combo_changed("rows")
        ap.settle()                                        # 寫入樣品、匯出、存量測前都會叫
        assert _np.array_equal(ap.z, want[b]), "要用結果時還是舊參數的數字"
        _AP.PR.process = real
        pump(lambda: False, 0.5)
        # 2. 一起填樣品編號
        _csv(str(log_path))
        app.switch("Etching")
        ep.data.source_var.set("本機 CSV")
        ep.data.reload()
        assert pump(lambda: ep.data.df is not None and len(ep.data.df) == len(_store.read_log(log_path))
                    and ep.data.tree.exists("2") and not ep.data.tree.set("2", "_sample"), 20)
        ep.data.tree.selection_set(["2", "5"])
        d = ep.data.assign_sample()
        _upd(root)
        assert d.box.winfo_ismapped() and all(w_.winfo_x() + w_.winfo_width() <= d.winfo_width() for w_ in d.winfo_children()), "視窗被切掉"
        d.var.set("#902")
        d.ok()
        assert pump(lambda: ep.data.tree.exists("5") and ep.data.tree.set("5", "_sample") == "902", 20)
        assert set(ep.data.tree.selection()) == {"2", "5"} and ep.data.tree.set("2", "_sample") == "902"
        assert len(_store.for_sample(ep.data.df, "902")) == 2 and not ep.data.tree.set("1", "_sample")
        ep.data.filter_var.set("902")
        ep.data.populate()
        assert len(ep.data.tree.get_children()) == 2, "篩選要找得到樣品編號"
        ep.data.filter_var.set("")
        ep.data.populate()
        # 3. 編修光譜：排好才畫
        app.switch("Raman")
        if not rp.data.files:                              # 只跑這一項時還沒有資料
            from .testdata import write_all as _wa
            rp.data.set_folder(os.path.dirname(_wa(os.path.join(tmp, "all"))["line"]))
            assert pump(lambda: bool(rp.data.files), 20)
        ed = rp.open_raman_editor()
        n = []
        ed.canvas.mpl_connect("draw_event", lambda e: n.append(1))
        root.update_idletasks()
        assert not n, "視窗還在排的時候不要畫"
        assert pump(lambda: bool(n), 10), "排好之後要畫出來"
        ed.destroy()
    finally:
        _AP.PR.process = real
        for path_, old in ((log_path, old_log), (hist_path, old_hist)):
            if old is not None:
                path_.write_bytes(old)
            elif path_.exists():
                path_.unlink()
        ep.data.source_var.set(src)
        ep.data.reload()
        var.set(rows0)
        ap.pair_var.set(keep[2])
        if keep[0]:
            ap.set_folder(keep[0], select=keep[1])
        pump(lambda: False, 0.5)
        if prev:
            app.switch(prev)
        _upd(root)
        TMP.remove(tmp)


def _gui_v1020(app, root, pump):
    """v0.102：大張 AFM 在背景開（結果和直接開一樣、點別的檔不會換錯）；樣品頁列出這顆樣品的蝕刻、帶到 Etching；送到蝕刻精靈帶樣品編號。"""
    import threading
    import numpy as _np
    from .core import settings as _S
    from .etching import store as _store
    from .gui import afm_page as _AP
    from .gui.etch_wizard import EtchWizard as _EW
    from .testdata import afm_flake as _flk
    from .testdata import etching_csv_v2 as _csv
    tmp = TMP.mkdtemp("magic_v1020_")
    prev = app.state.get("instrument")
    ap = app.page("AFM")
    keep = (ap.folder, ap.st.get("file"), bool(ap.pair_var.get()))
    real = _AP.PR.process
    log_path = _S.etching_csv(app.settings)
    old_log = log_path.read_bytes() if log_path.exists() else None
    ep = app.page("Etching")
    src = ep.data.source_var.get()
    main = threading.main_thread()
    try:
        # 1. 大張 AFM
        app.switch("AFM")
        ap.pair_var.set(True)
        big = _flk(os.path.join(tmp, "big"), n=640, sample="901")
        small = _flk(os.path.join(tmp, "small"), sample="901")
        assert os.path.getsize(big) >= ap.BIG_BYTES > os.path.getsize(small)
        ap.open_file(big)
        want, wt = ap.z.copy(), ap.thickness()
        ap.open_file(small)
        where = []

        def spy(*a, **k):
            where.append(threading.current_thread() is main)
            return real(*a, **k)
        _AP.PR.process = spy
        ap.open_soon(big)
        assert ap.img.path == small, "大張的要在背景開，不能當場停住"
        assert pump(lambda: ap.img.path == big, 60), "背景開檔沒有換上去"
        assert where and not any(where), f"校正要在背景算（{where}）"
        assert _np.array_equal(ap.z, want) and ap.thickness() == wt, "背景開的結果要和直接開的一樣"
        ap.open_file(small)
        ap.open_soon(big)
        ap.open_soon(small)                                # 馬上又點了別的檔
        pump(lambda: False, 3)
        assert ap.img.path == small, "前一個檔算好不能蓋掉後來點的"
        _AP.PR.process = real
        # 2. 樣品頁 ↔ 蝕刻紀錄
        sp = app.page("Samples")
        if sp.lib is None or sp.find("901") is None:       # 只跑這一項時還沒有樣品
            from .fab import sheet as _SH
            from .testdata import write_samples as _ws
            w_ = _ws(os.path.join(tmp, "samples"))
            sp.save_cfg(rescan=False, root=w_["root"], sheet=w_["sheet"], user="tester")
            lib_ = sp.apply_sheet(_SH.parse_table(_SH.fetch(w_["sheet"], "")), w_["sheet"])
            lib_.import_all()
            sp.use_lib(lib_)
        assert sp.find("901") is not None
        _csv(str(log_path), sample="901")
        ep.data.source_var.set("本機 CSV")
        ep.data.reload()
        assert pump(lambda: ep.data.df is not None and len(_store.for_sample(ep.data.df, "901")) == 3, 20)
        app.switch("Samples")
        sp.set_view("detail")
        sp._etch_lab = None
        sp.step_id = None
        sp.sample = None
        sp.refresh_list(select=sp.find("901")["key"])
        sp._on_pick_sample()
        assert pump(lambda: sp._etch_lab is not None and sp._etch_lab.winfo_exists(), 20), "樣品頁沒有列出這顆樣品的蝕刻"
        txt = str(sp._etch_lab.cget("text"))
        assert len(txt.splitlines()) == 3 and "nm/s" in txt and "秒" in txt, txt
        btn = next(w_ for w_ in _walk_all(sp.body) if w_.winfo_class() == "TButton" and str(w_.cget("text")) == "⇢ 在 Etching 看")
        btn.invoke()
        assert pump(lambda: app.current is ep and len(ep.data.tree.selection()) == 3, 20), ep.data.tree.selection()
        ids = {str(ep.data.df[ep.data.df["#"] == int(i)]["Record ID"].iloc[0]) for i in ep.data.tree.selection()}
        assert ids == {str(x) for x in _store.for_sample(ep.data.df, "901")["Record ID"]}
        # 3. AFM → 蝕刻精靈：檔名的編號是一顆樣品就帶過去
        app.switch("AFM")
        d = _AP.SendEtchDialog(ap)
        d.lb.selection_clear(0, "end")
        d.lb.selection_set(d.keys.index("mat_before"))
        d.ok()
        wiz = _AP._find(root, _EW)
        assert wiz is not None and pump(lambda: wiz.vars["sample"].get() == "901", 5), wiz and wiz.vars["sample"].get()
        assert wiz.inputs().sample == "901"
        wiz.close()
    finally:
        _AP.PR.process = real
        if old_log is None:
            if log_path.exists():
                log_path.unlink()
        else:
            log_path.write_bytes(old_log)
        ep.data.source_var.set(src)
        ep.data.reload()
        ap.pair_var.set(keep[2])
        if keep[0]:
            ap.set_folder(keep[0], select=keep[1])
        pump(lambda: False, 0.5)
        if prev:
            app.switch(prev)
        _upd(root)
        TMP.remove(tmp)


def _gui_v1010(app, root, pump):
    """v0.101：AFM 讀 NanoScope、Raman 讀 .wdf；「▶ 一顆樣品從頭到尾」在另一個程式自己走完 7 步，不動這裡的設定。"""
    import json as _json
    import subprocess as _sp
    import numpy as _np
    from .gui import story as _ST
    from .testdata import nanoscope_spm as _spm
    from .testdata import renishaw_wdf as _wdf
    tmp = TMP.mkdtemp("magic_v1010_")
    prev = app.state.get("instrument")
    ap, rp = app.page("AFM"), app.page("Raman")
    keep_afm = (ap.folder, ap.st.get("file"), bool(ap.only_h.get()))
    keep_raman = (rp.data.folder, list(rp.data.selected_paths()), rp.current.name)
    try:
        z = _np.zeros((64, 64))
        z[20:44, 16:48] = 25.0
        f1 = _spm(os.path.join(tmp, "afm", "flake_a.spm"), z)
        f2 = _spm(os.path.join(tmp, "afm", "flake_b.002"), z * 2)
        with open(os.path.join(tmp, "afm", "notes.001"), "w", encoding="utf-8") as f:
            f.write("不是 AFM 檔")
        app.switch("AFM")
        ap.only_h.set(True)
        ap.set_folder(os.path.join(tmp, "afm"), select=f2)
        assert pump(lambda: ap.img is not None and ap.img.path == f2, 10), "打不開 .002"
        assert set(ap.tree.get_children()) == {f1, f2}, ap.tree.get_children()
        assert ap.img.channel == "Height Sensor" and abs(_np.ptp(ap.img.data) - 50) < 0.1, (ap.img.channel, _np.ptp(ap.img.data))
        w = _np.linspace(1200, 2900, 400)
        sp = 100 + 900 * _np.exp(-((w - 2680) / 15) ** 2) + 300 * _np.exp(-((w - 1582) / 8) ** 2)
        g = _wdf(os.path.join(tmp, "raman", "one.wdf"), w[::-1], sp[::-1])
        app.switch("Raman")
        rp.data.set_folder(os.path.dirname(g), select=[g])
        rp.select_analysis("石墨烯 G / 2D 峰")
        assert pump(lambda: rp.busy is None and rp.last is not None and rp.last["items"] and
                    os.path.basename(rp.last["items"][0].path) == "one.wdf" and rp.last["analysis"].name == "石墨烯 G / 2D 峰", 30), "畫不出 .wdf"
        assert abs(rp.last["result"].tables["peaks"]["2D 位置 (cm⁻¹)"].iloc[0] - 2680) < 1
        # 一顆樣品從頭到尾：真的開另一個程式
        before = _settings_text()
        out = os.path.join(tmp, "story.json")
        env = dict(os.environ, MAGIC_STORY_AUTO=out)
        p = _sp.Popen([sys.executable, "-m", "magic", "story"], cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                      env=env, stdout=_sp.DEVNULL, stderr=_sp.DEVNULL)
        try:
            assert pump(lambda: p.poll() is not None, 240), "範例視窗沒有走完"
        finally:
            if p.poll() is None:
                p.kill()
        with open(out, encoding="utf-8") as f:
            log = _json.load(f)
        assert [r["page"] for r in log] == ["Samples", "Raman", "AFM", "Flake", "Etching", "PPMS", "Samples"], log
        assert all(r["shown"] and r["panel"] and "沒有算完" not in r["text"] for r in log), log
        if sys.platform != "darwin":                       # Mac 的 Flake 在主視窗裡
            assert [r["flake_on_top"] for r in log] == [False, False, False, True, False, False, False], "Flake 視窗會蓋住後面的步驟"
        text = "".join(r["text"] for r in log)
        assert "48.5 nm" in log[2]["text"] and "48.5 nm" in log[4]["text"] and "4 條引線" in text and "Tc = 7.2" in text, text
        assert "簡報做好了" in log[6]["text"], log[6]
        assert _settings_text() == before, "範例視窗動到了這裡的設定"
        got = []
        assert _ST.launch(spawn=lambda a, **k: got.append(a)) and got[0][-1] == "story"
    finally:
        if keep_afm[0]:
            ap.only_h.set(keep_afm[2])
            ap.set_folder(keep_afm[0], select=keep_afm[1])
        if keep_raman[0]:
            rp.data.set_folder(keep_raman[0], select=keep_raman[1])
        rp.select_analysis(keep_raman[2])
        pump(lambda: rp.busy is None and rp._plot_job is None, 15)
        if prev:
            app.switch(prev)
        _upd(root)
        TMP.remove(tmp)


def _settings_text():
    """設定檔現在的內容（範例視窗不能動到）。"""
    from .core import settings as _S
    try:
        return _S.settings_path().read_text(encoding="utf-8")
    except (OSError, AttributeError):
        return ""


def _gui_v1000(app, root, pump):
    """v0.100：Flake 頁「▶ 看範例」從頭做到尾；不換掉使用者的範本、不留自動暫存；中途按新設計會停。"""
    from .core import autosave as _AS
    from .gui import flake_demo as _FD
    prev = app.state.get("instrument")
    app.switch("Flake")
    _upd(root)
    pg = app.pages["Flake"]
    # 從別的頁指定分析（樣品頁 →「依製程步驟比較」）：左邊清單亮的要跟著換
    rp = app.page("Raman")
    was = rp.current.name
    rp.select_analysis(next(a_.name for a_ in rp.analyses if a_.name != was))
    assert rp.features.selected == rp.current.name != was
    rp.select_analysis(was)
    assert rp.features.selected == was
    # 第一次打開 Flake 視窗（頁面剛建好、還收著）：內容要排得出來。前面量速度的項目會先把它排好，
    # 所以這裡自己收起來再打開（v0.64 ~ v0.99 第一次打開是空白的，就是這樣沒抓到）
    app.switch("PPMS")
    app.hide_flake()
    for f_ in pg.frames():
        f_.grid_remove()
    _upd(root)
    app.switch("Flake")
    assert pump(lambda: all(f_.winfo_ismapped() and f_.winfo_width() > 300 for f_ in pg.frames()), 5), "第一次打開 Flake 視窗是空白的"
    keep_d, keep_path, keep_dirty = pg.d, pg.path, pg.dirty
    mine = pg.st.get("template")
    lay = [dict(e_) for e_ in pg.layers.to_list()]
    kept = {k_: pg.st.get(k_) for k_ in _FD.KEEP}
    done = []
    try:
        pg.dirty = False
        assert _FD.start(pg, step_ms=20, on_done=lambda: done.append(1)) is True
        assert pump(lambda: done, 40), "範例沒有做完"
        assert pg.tpl is not None and len(pg.d["photos"]) == 1 and pg.photo().get("affine"), "對位沒有做"
        roles = [f_.get("role") for f_ in pg.d["flakes"]]
        assert "target" in roles and len(roles) >= 2, roles
        assert len(pg.d["arrays"]) == 1 and len(pg.d["leads"]) == 4, (len(pg.d["arrays"]), len(pg.d["leads"]))
        assert {k_: pg.st.get(k_) for k_ in _FD.KEEP} == kept, "不能換掉使用者記住的範本和設定"
        assert app.state["flake_layers"] == lay, "使用者存起來的圖層表不能多出範例的圖層"
        assert not pg.dirty and not _AS.read("flake"), "範例不能變成「還沒存檔的設計」"
        assert "●" not in str(pg.name_lab.cget("text"))
        assert any(w_.winfo_class() == "TButton" and str(w_.cget("text")) == "▶ 看範例" for w_ in _walk_all(pg.panels[0])), \
            "第 1 步要有「▶ 看範例」"
        # 中途換掉設計：停下來，不會繼續往新的設計上加東西
        done.clear()
        # v0.108：每一步停 0.4 秒。以前 0.06 秒，電腦忙的時候一次 update 就跑完好幾步，抓不到「做到一半」（Mac 雲端沒過）
        assert _FD.start(pg, step_ms=400, on_done=lambda: done.append(1))
        assert pump(lambda: len(pg.d["photos"]) == 1 and pg.tpl is not None and not pg.d["arrays"], 30)
        pg.new_design(ask=False)
        fresh = pg.d
        assert pump(lambda: done, 10) and pg.d is fresh and not fresh["photos"] and not fresh["arrays"]
        assert pg.layers.to_list() == lay and (pg.d["template"].get("path") or None) == (mine or None), "新設計不能帶著範例的東西"
    finally:
        pg._load_d(keep_d, keep_path, quiet=True)
        pg.dirty = keep_dirty
        if prev:
            app.switch(prev)
        _upd(root)


def _walk_all(w):
    yield w
    for c in w.winfo_children():
        yield from _walk_all(c)


def _settle(win, sf, limit=2.0):
    """等說明卡片的版面排好：內容和視窗高度連續幾次都一樣。"""
    t0, last, same = time.perf_counter(), None, 0
    while time.perf_counter() - t0 < limit:
        _upd(win)
        h = (sf.body.winfo_height(), sf.canvas.winfo_height())
        same = same + 1 if h == last else 0
        last = h
        if same >= 3:
            return True
        time.sleep(0.03)
    return False


def _gui_wheel(app, root, pump):
    """v0.12.4：說明卡片、功能搜尋這些小視窗，滑鼠指著轉滾輪就會捲（不用先點一下；焦點還在主視窗也可以）。"""
    import tkinter as tk
    from .gui.help_cards import open_help
    from .gui import widgets as W

    class _Wheel:
        def __init__(self, widget, x, y, delta=-120, state=0):
            self.widget, self.x_root, self.y_root, self.delta, self.state, self.num = widget, x, y, delta, state, None

    def center(w):
        return w.winfo_rootx() + w.winfo_width() // 2, w.winfo_rooty() + w.winfo_height() // 2

    app.segment.select("PPMS")
    _upd(root)
    focus = app.pages["PPMS"].frames()[1]                # 焦點還在主視窗（Windows 的滾輪事件會送到這裡）
    win = open_help(app, "Flake")
    pump(lambda: False, 0.4)
    _raise_for_check(win, True)       # 要看「滑鼠底下是哪個元件」：先放到最上層（收更新的命令列視窗常常蓋在上面）
    _upd(win)
    sf = win.sf

    def vis_center(w):
        """w 在說明卡片看得到的範圍裡那一塊的中心（文字比可見範圍高時，整個的中心可能在視窗外面）。"""
        x0, y0 = w.winfo_rootx(), w.winfo_rooty()
        c = sf.canvas
        cx0, cy0 = c.winfo_rootx(), c.winfo_rooty()
        ax0, ay0 = max(x0, cx0), max(y0, cy0)
        ax1, ay1 = min(x0 + w.winfo_width(), cx0 + c.winfo_width()), min(y0 + w.winfo_height(), cy0 + c.winfo_height())
        if ax1 - ax0 < 4 or ay1 - ay0 < 4:
            return center(w)
        return (ax0 + ax1) // 2, (ay0 + ay1) // 2
    top0, bot0 = sf.canvas.yview()
    assert bot0 < 1, f"Flake 說明卡片應該要比視窗長（{sf.canvas.yview()}）"
    # 「還有 N 張」是排好版之後才算（Mac 上卡片排版比較慢）：等一下；下面藏起來的只有邊界（沒有整張卡片）就不算
    pump(lambda: win.more.cget("text").startswith("還有"), 1.5)
    if not win.more.cget("text").startswith("還有"):
        win._update_more()
        _upd(win)
    hidden = (1 - sf.canvas.yview()[1]) * max(sf.body.winfo_height(), 1)
    assert win.more.cget("text").startswith("還有") or hidden < 24, \
        f"下面還有卡片時，標題列要寫「還有 N 張 ↓」（下面還有 {hidden:.0f} pixel 沒看到）"
    card, lab = win.cards[1]
    assert "\u00a0" in lab.cget("text") and " " not in lab.cget("text"), "說明卡片的文字要用不換行空白（換行才整齊）"
    # 滑鼠在文字上、在小圖上：都要捲；Ctrl + 滾輪不捲（讓給圖縮放）
    for target in (lab, [c for c in card.winfo_children() if c.winfo_class() == "Canvas"][0]):
        sf.canvas.yview_moveto(0)
        _upd(win)
        pt = vis_center(target)
        hit = win.winfo_containing(*pt)
        if hit is None:                  # 放到最上層了還是被別的程式蓋住（或在螢幕外面）：沒辦法用螢幕位置測這一個
            print(f"（說明卡片的{target.winfo_class()}被別的視窗蓋住，這一個滾輪位置測試跳過）", flush=True)
            continue
        assert W.wheel_dispatch(_Wheel(focus, *pt)) == "break", \
            f"說明卡片：滑鼠在 {target.winfo_class()} 上轉滾輪沒有被處理（滑鼠底下是 {hit.winfo_class()} {str(hit)[-40:]}）"
        _upd(win)
        assert sf.canvas.yview()[0] > 0, f"說明卡片：滑鼠在 {target.winfo_class()} 上轉滾輪沒有捲"
    sf.canvas.yview_moveto(0)
    _upd(win)
    y = sf.canvas.yview()[0]
    W.wheel_dispatch(_Wheel(focus, *vis_center(lab), state=4))
    assert sf.canvas.yview()[0] == y, "Ctrl + 滾輪不應該捲說明卡片"
    # 真的送一個滾輪事件給主視窗（模擬 Windows：事件送到有焦點的元件），滑鼠在說明卡片上
    try:
        x, y_ = center(sf.canvas)
        y0 = sf.canvas.yview()[0]
        if win.winfo_containing(x, y_) is None:          # 被別的程式蓋住：螢幕位置的測試沒辦法做
            raise tk.TclError("covered")
        focus.event_generate("<MouseWheel>", delta=-120, x=x - focus.winfo_rootx(), y=y_ - focus.winfo_rooty(),
                             rootx=x, rooty=y_, when="now")
        _upd(win)
        assert sf.canvas.yview()[0] > y0 or sf.canvas.yview()[1] >= 1, "滾輪事件送到主視窗時，說明卡片沒有跟著滑鼠捲"
    except tk.TclError:
        pass                                             # 這個平台不能產生 MouseWheel 事件：上面直接呼叫已經測過
    # 鍵盤：直接叫綁定的處理（不用 event_generate：鍵盤事件只送到「有焦點」的視窗，
    # 測試跑的時候你在用別的視窗，事件就送不到——你電腦上收更新時「按 End 要到最下面」就是這樣沒過的）
    for seq in ("<End>", "<Home>", "<Next>", "<Prior>", "<Up>", "<Down>", "<Escape>"):
        assert win.bind(seq), f"說明卡片沒有綁 {seq}"
    _settle(win, sf)                                     # 等版面排好（字型比較慢的電腦，卡片會晚一點才長高）
    win._key_end(1)
    _upd(win)
    assert sf.canvas.yview()[1] >= 0.999 and win.more.cget("text") == "", \
        f"按 End 要到最下面，「還有 N 張」要消失（{sf.canvas.yview()}，{win.more.cget('text')!r}）"
    win._key_end(0)
    _upd(win)
    assert sf.canvas.yview()[0] <= 0.001, "按 Home 要回到最上面"
    win._key_scroll(1, "pages")
    _upd(win)
    assert sf.canvas.yview()[0] > 0, "PageDown 要往下捲一頁"
    _raise_for_check(win, False)
    win.destroy()
    # 功能搜尋的清單：滑鼠指著就捲
    fd = app.open_finder()
    fd.var.set("")
    pump(lambda: False, 0.3)
    _raise_for_check(fd, True)
    _upd(fd)
    t0 = fd.tree.yview()
    if t0[1] < 1 and fd.winfo_containing(*center(fd.tree)) is not None:
        W.wheel_dispatch(_Wheel(focus, *center(fd.tree)))
        _upd(fd)
        assert fd.tree.yview()[0] > t0[0], "功能搜尋：滑鼠在清單上轉滾輪沒有捲"
    _raise_for_check(fd, False)
    fd.destroy()


def _gui_help_nav(app, root, pump):
    """v0.12.7：說明卡片的目錄、搜尋；提示列和功能搜尋的「❏ 看說明」直接翻到那一張。"""
    from .gui.help_cards import HELP, card_index, open_help

    def in_view(win, i):
        win.update_idletasks()
        c = win.cards[i][0]
        top, h = win.sf.canvas.canvasy(0), win.sf.canvas.winfo_height()
        return c.winfo_ismapped() and top - 8 <= c.winfo_y() < top + h

    n = len(HELP["Flake"][1])
    win = open_help(app, "Flake")
    pump(lambda: False, 0.4)
    _upd(win)
    assert win.group == app.pages["Flake"].step and 0 < len(win.visible) < 12, "Flake 的卡片先只看現在這一步的（v0.108）"
    assert all(b.winfo_ismapped() == (i in win.visible) for i, b in enumerate(win.toc_btns)), "目錄也只列這一組"
    win.show_group(None)                                       # 「全部」
    _upd(win)
    assert len(win.toc_btns) == n and all(b.winfo_ismapped() for b in win.toc_btns), "說明卡片的目錄要列出每一張"
    _audit_window(win, "說明卡片（目錄、搜尋）", root)
    win.toc_btns[-1].invoke()                                  # 目錄：點最後一張 → 跳過去、閃一下框
    _upd(win)
    assert in_view(win, n - 1), "點目錄的最後一張，要捲到看得到那一張"
    assert int(_tknum(win.cards[-1][0].cget("highlightthickness"))) == 3, "跳過去的那一張要閃一下框"
    win.search_var.set("CSV")                                  # 搜尋：只留下有提到的
    _upd(win)
    vis = list(win.visible)
    assert 0 < len(vis) < n and all("csv" in win.texts[i] for i in vis), f"搜尋 CSV 應該只留下有提到的卡片（{vis}）"
    assert all(not win.cards[i][0].winfo_manager() for i in range(n) if i not in vis), "沒提到的卡片要藏起來"
    assert all(win.toc_btns[i].winfo_ismapped() == (i in vis) for i in range(n)), "目錄也只留下有提到的"
    assert "有提到" in win.count.cget("text")
    win.search_var.set("不會有的字qqq")
    _upd(win)
    assert not win.visible and win.empty.winfo_ismapped() and "沒有卡片提到" in win.count.cget("text")
    win._escape()                                              # Esc：先清掉搜尋（不是關掉視窗）
    _upd(win)
    assert win.winfo_exists() and win.search_var.get() == "" and len(win.visible) == n
    win.destroy()
    i = card_index("Flake", "對位")                            # 直接開到某一張
    assert i is not None and "對位" in HELP["Flake"][1][i][0]
    win = open_help(app, "Flake", card=i)
    pump(lambda: False, 0.5)
    assert in_view(win, i), "open_help(card=…) 要直接翻到那一張"
    win.destroy()
    # 提示列「❏ 看說明」：翻到下一步那一張
    app.segment.select("AFM")
    _upd(root)
    key, i = app.guide_bar.step_card()
    assert key == "AFM" and i is not None, "AFM 的下一步要對得到說明卡片"
    win = app.guide_bar.open_step_help()
    pump(lambda: False, 0.5)
    assert win.key == "AFM" and in_view(win, i), "提示列的「❏ 看說明」要翻到下一步那一張"
    win.destroy()
    # 功能搜尋「❏ 看說明」：有卡片的功能可以按，沒有的不能按
    fd = app.open_finder()
    fd.var.set("自動框")
    _upd(root)
    assert not fd.help_btn.instate(["disabled"]), "「自動框」有說明卡片，「❏ 看說明」要能按"
    win = fd.open_help()
    pump(lambda: False, 0.5)
    k = next(j for j, c in enumerate(HELP["AFM"][1]) if c[0] == "自動框")
    assert win.key == "AFM" and in_view(win, k), "功能搜尋的「❏ 看說明」要翻到「自動框」那一張"
    win.destroy()
    fd = app.open_finder()
    fd.var.set("收更新")
    _upd(root)
    assert fd.help_btn.instate(["disabled"]), "沒有說明卡片的功能，「❏ 看說明」不能按"
    fd.destroy()


def _gui_card_tours(app, root, pump):
    """v0.12.9：說明卡片的每一張都可以「▶ 帶我走一次」；每一步都找得到要指的地方。"""
    from .gui.card_tours import tours
    from .gui.guidebar import find_target
    from .gui.help_cards import HELP, open_help
    # 說明卡片上的按鈕：關掉說明視窗、開始那一張的導覽
    win = open_help(app, "AFM")
    pump(lambda: False, 0.4)
    k = next(j for j, c in enumerate(HELP["AFM"][1]) if c[0] == "自動框")
    assert len(win.tour_btns) == len(HELP["AFM"][1]), "每一張說明卡片都要有「▶ 帶我走一次」"
    btn = [b for b in win.tour_btns if b.master is win.cards[k][0]][0]
    btn.invoke()
    pump(lambda: False, 0.3)
    assert not win.winfo_exists(), "按卡片的「▶ 帶我走一次」要先關掉說明視窗（不擋畫面）"
    t = app._tour
    assert t is not None and t.sub and t.key == "AFM" and t.steps[0][0] == "選平台框選", "要開始「自動框」那一段的導覽"
    t.finish()
    # 每一頁、每一張、每一步：要指的地方都找得到
    bad = []
    n = 0
    for key, cards in tours().items():
        for title, steps in cards.items():
            tour = app.start_card_tour(key, title)
            assert tour is not None, (key, title)
            try:
                for i, st in enumerate(steps):
                    tour.show(i)
                    root.update_idletasks()
                    n += 1
                    if find_target(app, tour.page, st[3], tour.frames()) is None:
                        bad.append(f"{key}「{title}」第 {i + 1} 步「{st[0]}」：{st[3]}")
            finally:
                tour.finish()
            _upd(root)
    assert not bad, f"這些導覽步驟找不到要指的地方（{len(bad)} / {n}）：\n" + "\n".join(bad)
    assert app._tour is None


def _gui_ai_link(app, root, pump):
    """v0.15.0 AI 連線（MCP）：預設關閉、同意視窗、權限（擁有者可以操作；其他人的電腦只能看）、
    每個工具實際跑一次（截圖、狀態、改參數、繪圖、匯出、AFM）、Ctrl+Z 退回 AI 改的參數、■ 停止 AI、操作紀錄。"""
    import base64
    import threading
    from .ai import link, spec
    from .core import settings as S
    from .gui import ai_link as AL
    from .gui.settings_dialog import SettingsDialog
    ai = app.ai
    assert ai.level == spec.OFF and link.read_conn() is None, "AI 連線預設要關閉"
    assert ai.lab is None or not ai.lab.winfo_ismapped()
    owner0 = ai.owner

    def ask(tool, args=None, timeout=90):
        box = {}

        def run():
            try:
                box["r"] = link.call(tool, args or {}, timeout=timeout)
            except Exception as e:
                box["e"] = e
        th = threading.Thread(target=run, daemon=True)
        th.start()
        assert pump(lambda: not th.is_alive(), timeout + 10), f"AI 工具「{tool}」沒有回應"
        return box

    def ok(tool, args=None, timeout=90):
        b = ask(tool, args, timeout)
        assert "e" not in b, f"AI 工具「{tool}」失敗：{b.get('e')}"
        return b["r"]

    def png(img):
        raw = base64.b64decode(img["data"])
        assert raw[:8] == b"\x89PNG\r\n\x1a\n" and len(raw) > 2000, "截圖不是 PNG"
        return raw
    saved = {k: app.state.get(k) for k in ("ai_consent", "ai_autostart", "ai_level")}
    try:
        # ---- 同意視窗：沒勾「我了解」不能打開；其他人的電腦沒有「可以操作」
        for own in (True, False):
            ai.owner = own
            d = AL.AIConsentDialog(app, spec.OPERATE)
            _audit_window(d, f"AI 連線：同意視窗（{'擁有者' if own else '其他人'}的電腦）", root)
            radios = [w for w in _walk(d) if w.winfo_class() == "TRadiobutton"]
            assert len(radios) == (3 if own else 1), f"同意視窗的權限選項不對（{len(radios)} 個）"
            assert str(d.ok_btn.cget("state")) == "disabled", "沒勾「我了解」不能打開"
            d.agree.set(True)
            d._sync()
            d.ok()
            assert d.result == (spec.OPERATE if own else spec.READ) and app.state.get("ai_consent")
        # ---- 其他人的電腦：最多只能看；操作和擁有者的工具都被拒絕
        ai.owner = False
        assert ai.set_level(spec.OPERATE, ask=False) and ai.level == spec.READ, "其他人的電腦最多只能看"
        _upd(root)
        assert ai.lab.winfo_ismapped() and ai.stop_btn.winfo_ismapped(), "狀態列要顯示 AI 連線和「■ 停止 AI」"
        st = ok("get_state")
        assert st["page"] == app.state.get("instrument") and st["owner_computer"] is False
        b = ask("set_params", {"params": {"T_range": "1, 2"}})
        assert "e" in b and "擁有者" in str(b["e"]), b
        b = ask("get_diagnostics")
        assert "e" in b and "擁有者" in str(b["e"]), b
        ai.set_level(spec.OFF)
        # ---- 擁有者：可以操作
        ai.owner = True
        assert ai.set_level(spec.OPERATE, ask=False) and ai.level == spec.OPERATE
        d = link.read_conn()
        assert d and d["level"] == spec.OPERATE
        fp = ok("flake_photos")                            # v0.53：Flake 照片清單（背景看）
        assert "photos" in fp and "auto_status" in fp, fp
        fp2 = ok("flake_photo_action", {"action": "zoom_all"})
        assert "photos" in fp2
        b = ask("flake_photo_action", {"action": "select", "photo": "不存在的照片"})
        assert "e" in b or not fp2["photos"], b
        assert ok("switch_page", {"page": "ppms"})["page"] == "PPMS"
        _upd(root)
        pp = app.pages["PPMS"]
        r = ok("select_analysis", {"name": "R–T 與 Tc"})
        assert r["analysis"] == "R–T 與 Tc" and "T_range" in r["params"]
        st = ok("get_state")
        names = [f["name"] for f in st["files"] if f["kind"] in ("PPMS", "")]
        assert names, st["files"][:5]

        def _has_r(name):                                   # 要選有電阻欄的檔（資料夾排序在不同電腦上不一定一樣；v0.60）
            p_ = next((f_["path"] for f_ in pp.data.files if f_.get("name") == name), None)
            try:
                with open(p_, encoding="utf-8", errors="ignore") as f_:
                    return "Bridge 1 Resistance" in f_.read(20000)
            except (OSError, TypeError):
                return False
        names = sorted(names, key=lambda n_: not _has_r(n_))
        assert ok("select_files", {"names": names[:1]})["selected"] == names[:1]
        t0 = pp.panel().vars["T_range"].get()
        tx = "2, 11.5" if t0 != "2, 11.5" else "2, 11"
        r = ok("set_params", {"params": {"T_range": tx, "溫度欄位": "Temperature (K)", "nope": 1}})
        assert pp.panel().vars["T_range"].get() == tx and r["unknown"] == ["nope"], r
        assert any(v["to"] == tx for v in r["changed"].values()), r
        root.focus_set()
        assert app.undo_key() == "break" and pp.panel().vars["T_range"].get() == t0, "AI 改的參數要能 Ctrl+Z 退回"
        ok("set_params", {"params": {"T_range": "2, 12"}})
        b = ask("set_params", {"params": {"method": "不存在的選項"}})
        assert "e" not in b and "method" in b["r"]["invalid"], b
        r = ok("run_analysis", {}, timeout=120)
        assert "Tc" in r["text"] and r.get("images"), r.get("text", "")[:300]
        png(r["images"][0])
        data = ok("get_data", {"max_rows": 10})["data"]
        assert data and "rows" in data[0], data
        assert data[0]["rows"] > 10 and any("Temperature" in c for c in data[0]["columns"]), data
        assert len(data[0]["sample_rows"]) <= 10
        r = ok("export_result")
        assert os.path.isfile(os.path.join(r["folder"], "方法.txt")), r
        shot = ok("screenshot", {"target": "figure"})
        png(shot["images"][0])
        shot = ok("screenshot", {"target": "window"})
        png(shot["images"][0])
        if sys.platform.startswith("win"):                      # Windows：視窗被擋住也拍得到（PrintWindow）
            img = AL.grab_windows(root)
            assert img.width >= root.winfo_width() * 0.9, (img.size, root.winfo_width())
            assert "截不到" not in shot["text"], shot["text"]
        la = ok("list_analyses", {"page": "PPMS"})
        assert any(a["name"] == "R–T 與 Tc" for a in la["PPMS"])
        r = ok("afm_measure", {"mode": "rough"})
        assert "Sq" in r["result"] and app.state.get("instrument") == "AFM", r.get("result")
        r = ok("afm_measure", {"mode": "line"})
        assert r["line_um"], r
        dg = ok("get_diagnostics")
        assert "Magic Tool" in dg["environment"]
        # ---- 每次先問我：跳視窗問，按「允許」才做；按「拒絕」不做，AI 會收到說明
        ai.set_level(spec.ASK, ask=False)
        app.segment.select("PPMS")
        _upd(root)
        for allow, val in ((True, "2, 13"), (False, "2, 9")):
            box = {}

            def run(v=val):
                try:
                    box["r"] = link.call("set_params", {"params": {"T_range": v}}, timeout=60)
                except Exception as e:
                    box["e"] = e
            th = threading.Thread(target=run, daemon=True)
            th.start()
            assert pump(lambda: ai._ask is not None, 15), "每次先問我：沒有跳出問的視窗"
            d = ai._ask
            if allow:
                _audit_window(d, "AI 連線：每次先問我", root)
            assert val in d.desc.cget("text") and "→" in d.desc.cget("text"), d.desc.cget("text")
            d.answer(allow)
            assert pump(lambda: not th.is_alive(), 30)
            if allow:
                assert "e" not in box and pp.panel().vars["T_range"].get() == val, box
            else:
                assert "拒絕" in str(box.get("e")) and pp.panel().vars["T_range"].get() == "2, 13", box
        # ---- 改成只能看：操作被拒絕，看還可以
        ai.set_level(spec.READ, ask=False)
        b = ask("set_params", {"params": {"T_range": "1, 2"}})
        assert "e" in b and "可以修改" in str(b["e"]), b
        assert ok("get_state")["access"] == spec.LEVEL_TEXT[spec.READ]
        # ---- 設定的「AI 連線」分頁
        dlg = SettingsDialog(app, "AI 連線")
        _upd(root)
        _missing_tips(dlg, "設定（AI 連線）")
        assert dlg.ai_level_var.get() == spec.READ
        dlg.destroy()
        # ---- ■ 停止 AI：馬上關掉，連不上
        ai.stop()
        _upd(root)
        assert ai.level == spec.OFF and link.read_conn() is None and not ai.stop_btn.winfo_ismapped()
        b = ask("get_state")
        assert isinstance(b.get("e"), link.NotRunning), b
        log = (S.log_dir() / "ai.log").read_text(encoding="utf-8")
        assert "set_params" in log and "拒絕" in log and "使用者拒絕" in log and "權限：" in log, "AI 做的事要記在 ai.log"
        assert ai.history and any("拒絕" in h[2] for h in ai.history)
    finally:
        ai.owner = owner0
        if ai.level != spec.OFF:
            ai.set_level(spec.OFF)
        app.state.update(saved)
        _upd(root)



def _gui_notes(app, root, pump):
    """v0.16.0 分析筆記：寫一筆（記下分析、檔案、參數、圖）→ 存在資料夾的「Magic Tool 筆記.md」；
    貼上的 AI 建議標成「✱ AI」；刪除、放回；寫到一半閃退 → 復原；AI 的 get_notes / add_note（其他人的電腦只能看）。"""
    import threading
    from pathlib import Path
    from tkinter import messagebox as _mb
    from .ai import link, spec
    from .core import autosave
    from .core import notebook as NB
    from .gui import analysis_notes as AN
    app.segment.select("PPMS")
    _upd(root)
    pp = app.pages["PPMS"]
    if pp.last is None:
        pp.plot()
    assert pump(lambda: pp.busy is None and pp.last is not None, 30), "PPMS 要先有圖"
    ctx = AN.context(app)
    path = AN.where(ctx)
    assert ctx["folder"] and path.parent == Path(ctx["folder"]) and path.name == NB.NAME, path
    assert ctx["analysis"] and ctx["files"] and ctx["params"] and ctx["fig"] is not None, ctx
    if path.exists():
        path.unlink()
    dlg = app.open_notes()
    _upd(root)
    assert pump(lambda: "還沒有筆記" in dlg.text.get("1.0", "end"), 10), "空的筆記要寫怎麼用"
    _audit_window(dlg, "分析筆記", root)
    assert app.open_notes() is dlg, "同一份筆記再按一次：叫到前面，不要開第二個"
    assert "disabled" not in dlg.fig_cb.state() and dlg.info_var.get(), "有圖、有參數：可以附上"
    # ---- 寫一筆貼上的 AI 建議，附圖
    txt = "Tc 附近的資料點太少，建議把溫度範圍改成 2, 11。\n## 這行不是新的一筆"
    dlg.editor.insert("1.0", txt)
    dlg.ai_var.set(True)
    dlg.fig_var.set(True)
    assert dlg.add() is not None
    assert pump(lambda: len(dlg.entries) == 1 and not dlg._busy, 10), f"加入筆記沒有出現：{dlg.msg.cget('text')}"
    e = NB.load(path)[0]
    assert e.by_ai and e.text == txt and e.page == "PPMS" and e.analysis == ctx["analysis"], e
    assert e.files and e.params and e.figure and (path.parent / e.figure).is_file(), e
    shown = dlg.text.get("1.0", "end")
    assert "✱ AI" in shown and "這行不是新的一筆" in shown and "已加入" in dlg.msg.cget("text")
    assert not dlg.editor.get("1.0", "end-1c") and not dlg.ai_var.get(), "加入之後框要清空、AI 的勾要拿掉"
    # ---- 寫到一半閃退 → 下次開啟復原
    dlg.editor.insert("1.0", "下次量 R–H 要先確認接觸電阻")
    assert dlg.draft_dirty() and dlg.write_draft(sync=True)
    name = dlg.draft_key()
    assert autosave.read(name)["meta"]["dialog"] == "note"
    dlg.destroy()
    _upd(root)
    rd = app.show_recover([autosave.read(name)])
    _audit_window(rd, "復原沒存檔的工作（分析筆記）", root)
    assert "分析筆記" in rd.text.get("1.0", "end"), rd.text.get("1.0", "end")
    rd.buttons[0].invoke()
    assert pump(lambda: app._notes_dlgs.get(os.path.normcase(str(path))) is not None, 8), "復原後要打開筆記"
    dlg = app._notes_dlgs[os.path.normcase(str(path))]
    assert dlg.editor.get("1.0", "end-1c") == "下次量 R–H 要先確認接觸電阻" and "已放回" in dlg.msg.cget("text")
    dlg.add()
    assert pump(lambda: len(dlg.entries) == 2 and not dlg._busy, 10)
    assert autosave.read(name) is None, "加入之後暫存要刪掉"
    me = sorted(dlg.entries, key=lambda x: x.time)[-1]
    assert not me.by_ai and me.author == NB.ME
    # ---- 刪除、放回（Ctrl+Z）
    saved_ask = _mb.askyesno
    _mb.askyesno = lambda *a, **k: True
    try:
        dlg.delete(me.time)
        assert pump(lambda: len(dlg.entries) == 1 and not dlg._busy, 10), "刪除沒有生效"
        _upd(root)
        assert dlg.undo_btn.winfo_ismapped(), "刪掉之後要有「↶ 放回刪掉的」"
        _missing_tips(dlg, "分析筆記")
        # 雲端 Mac 軟體常常不在前景：focus_set 不一定生效，按鍵會送到別的視窗（偶爾沒過）→ focus_force 並等焦點真的到了再按
        dlg.lift()
        dlg.text.focus_force()
        pump(lambda: dlg.focus_get() is dlg.text, 3)
        dlg.text.event_generate("<Control-z>")
        assert pump(lambda: len(dlg.entries) == 2 and not dlg._busy, 10), \
            ("Ctrl+Z 沒有放回刪掉的那一筆", str(dlg.focus_get()))
    finally:
        _mb.askyesno = saved_ask
    # ---- 最小視窗也放得下（按鈕在下面不會被擠掉）
    geo = dlg.geometry()
    mw, mh = dlg.minsize()
    dlg.geometry(f"{mw}x{mh}")
    pump(lambda: False, 0.3)
    _audit_window(dlg, "分析筆記（最小視窗）", root)
    assert dlg.add_btn.winfo_ismapped() and dlg.editor.winfo_ismapped()
    dlg.geometry(geo)
    # ---- AI：其他人的電腦只能看；擁有者「每次先問我」會把要寫的內容給使用者看
    ai = app.ai
    owner0, saved = ai.owner, {k: app.state.get(k) for k in ("ai_consent", "ai_autostart", "ai_level")}

    def call(tool, args=None, timeout=60):
        box = {}

        def run():
            try:
                box["r"] = link.call(tool, args or {}, timeout=timeout)
            except Exception as ex:
                box["e"] = ex
        th = threading.Thread(target=run, daemon=True)
        th.start()
        return th, box
    try:
        ai.owner = False
        ai.set_level(spec.READ, ask=False)
        th, box = call("get_notes", {"limit": 5})
        assert pump(lambda: not th.is_alive(), 30) and "e" not in box, box
        r = box["r"]
        assert r["total"] == 2 and r["notes_file"] == NB.NAME and any(n["by_ai"] for n in r["notes"]), r
        th, box = call("add_note", {"text": "不該寫進去"})
        assert pump(lambda: not th.is_alive(), 30) and "擁有者" in str(box.get("e")), box
        ai.set_level(spec.OFF)
        ai.owner = True
        ai.set_level(spec.ASK, ask=False)
        for allow in (False, True):
            th, box = call("add_note", {"text": f"AI 測試建議（{allow}）", "attach_figure": True})
            assert pump(lambda: ai._ask is not None, 15), "每次先問我：AI 要寫筆記時要先問"
            d = ai._ask
            assert f"AI 測試建議（{allow}）" in d.desc.cget("text") and "✱ AI" in d.desc.cget("text"), d.desc.cget("text")
            d.answer(allow)
            assert pump(lambda: not th.is_alive(), 30)
            assert ("e" not in box) == allow, box
        assert box["r"]["author"] == NB.AI and box["r"]["figure"], box
        assert pump(lambda: len(dlg.entries) == 3, 10), "AI 加的筆記：開著的筆記視窗要自己更新"
        assert sum(1 for x in NB.load(path) if x.by_ai) == 2
    finally:
        ai.owner = owner0
        if ai.level != spec.OFF:
            ai.set_level(spec.OFF)
        app.state.update(saved)
    assert dlg.close(confirm=False)
    _upd(root)
    assert not app._notes_dlgs, "關掉的筆記視窗要從清單拿掉"


def _gui_v0170(app, root, pump):
    """v0.17.0：期刊尺寸的圖（存實際大小）、結果卡片；AFM 色盤、PSD / 3D、論文用圖、整批；
    Flake 用 OM 顏色估厚度、設計規則檢查（匯出前）；樣品 QR 標籤、看板、進階搜尋、相關量測檔。"""
    import numpy as np
    from tkinter import messagebox as _mb
    from PIL import Image
    from .gui import figure_panel as FP
    from .gui import page as PG
    from .layout import om_thickness as OM
    from .testdata import afm_flake, flake_scene
    tmp = TMP.mkdtemp(prefix="magic_v0170_")

    def plot_with(page, name, want):
        page.features.select(name)
        _upd(root)
        kids = page.data.tree.get_children()
        pick = [i for i in kids if want(page.data.tree.set(i, "name").lower())]
        assert pick, f"{page.key}「{name}」找不到要用的範例檔"
        page.data.tree.selection_set(pick)
        pump(lambda: page.busy is None, 15)
        g0 = page.gen
        page.plot()
        assert pump(lambda: page.gen > g0 and page.busy is None and page.last is not None
                    and page.last["analysis"].name == name, 30), f"{page.key}「{name}」沒有畫完"
        _upd(root)
        return page.last["result"]

    # ---- 結果卡片：R–H 算出 n；卡片在圖上面、看得到
    app.segment.select("PPMS")
    _upd(root)
    pp = app.pages["PPMS"]
    res = plot_with(pp, "R–H：磁阻與 Hall", lambda n: "xhall" in n)
    assert res.card and res.card[0][0] == "n", res.card
    assert pp.right._card_items and (pp.right.card_row.winfo_manager() or pp.right.head_cv.cards_shown or getattr(pp.right, "_card_squeezed", False)), \
        "結果卡片沒有出現（圖區夠高時要顯示）"
    txt = "\n".join(pp.right.card_row.texts())               # v0.64：結果卡片畫在 Canvas 上
    assert "5.00×10¹²" in txt, txt
    _LAYOUT_EXTRA.extend(_layout_audit(pp.right.card_row, "PPMS 結果卡片"))
    _LAYOUT_EXTRA.extend(_layout_audit(pp.right.head_cv, "PPMS 標題右邊的重點數字"))
    res = plot_with(pp, "R–T 與 Tc", lambda n: not any(k in n for k in ("xhall", "xhc2", "xbkt")))
    assert pp.right._card_items, "R–T 與 Tc 也要有結果卡片"
    # ---- 期刊尺寸：圖的大小 = mm / 25.4 × dpi；字自動換成 7 pt；存圖 600 dpi 不裁邊
    rp = pp.right
    mode0, font0 = rp.size_var.get(), rp.font_var.get()
    open0 = bool(rp.view.get("style_open", False))
    if not open0:
        rp.toggle_style()
    _upd(root)
    try:
        rp.size_var.set(FP.SIZE_MODES[2])
        assert pump(lambda: rp.font_var.get() == FP.JOURNAL_FONT, 5), "換成期刊尺寸：字體要自動換成 7 pt"
        assert pump(lambda: pp._plot_job is None and pp.busy is None, 20)
        _upd(root)
        rp.compute_need()
        want = int(round(89 / 25.4 * rp.fig.dpi))
        assert abs(rp.need[0] - want) <= 1, (rp.need, want)
        assert "89" in rp.journal_lab.cget("text") and "disabled" in rp._size_entries[0].state()
        assert pump(lambda: abs(rp.fig.get_size_inches()[0] * 25.4 - 89) < 0.6, 10), \
            (f"期刊單欄：圖寬 {rp.fig.get_size_inches()[0] * 25.4:.1f} mm（應該是 89）；need {rp.need}、dpi {rp.fig.dpi:g}、"
             f"上次設的 {rp.canvas._last_size}、圖區 {rp.host.winfo_width()}×{rp.host.winfo_height()}、"
             f"畫布 {rp.canvas.get_tk_widget().winfo_width()}×{rp.canvas.get_tk_widget().winfo_height()}、"
             f"fixed {rp.fixed()}、active {rp.is_active()}、排版排隊 {rp._layout_job is not None}")
        _LAYOUT_EXTRA.extend(_layout_audit(rp.style_bar, "PPMS 圖的樣式（期刊尺寸）"))
        out = os.path.join(tmp, "journal.png")
        saved = PG.filedialog.asksaveasfilename
        PG.filedialog.asksaveasfilename = lambda *a, **k: out
        try:
            pp._save_figure()
        finally:
            PG.filedialog.asksaveasfilename = saved
        w_px = Image.open(out).size[0]
        dpi = max(600, int(app.settings.get("dpi", 200)))
        assert abs(w_px - 89 / 25.4 * dpi) <= 3, f"期刊單欄存出來 {w_px} px（應該是 {89 / 25.4 * dpi:.0f}）"
    finally:
        rp.size_var.set(mode0)
        rp.font_var.set(font0)
        rp._preset()
        if not open0 and rp.view.get("style_open", False):
            rp.toggle_style()
        pump(lambda: pp._plot_job is None and pp.busy is None, 20)
        _upd(root)

    # ---- AFM：色盤、PSD / 自相關、3D、論文用圖、整批粗糙度
    p = afm_flake(os.path.join(tmp, "afm"))
    app.segment.select("AFM")
    _upd(root)
    ap = app.pages["AFM"]
    ap.set_folder(os.path.dirname(p), select=p)
    assert pump(lambda: ap.img is not None and ap.z is not None, 20), "AFM 檔沒有打開"
    cm0 = ap.cmap_var.get()
    ap.cmap_var.set("viridis")
    ap._cmap_changed()
    assert ap.st["cmap"] == "viridis" and ap.ax_img.images and ap.ax_img.images[0].get_cmap().name == "viridis"
    if ap.meas_var.get() != "line":
        ap.meas_var.set("line")
        ap._meas_changed()
    pump(lambda: "層 hBN" in ap.res_small.cget("text") and "台階函數擬合" in ap.res_small.cget("text"), 10)
    rtxt = ap.res_small.cget("text")
    assert "層 hBN" in rtxt and "台階函數擬合" in rtxt, f"line profile 的結果要有層數換算、台階函數擬合：{rtxt}"
    w = ap.open_psd()
    assert w is not None and np.isfinite(w.result["corr_um"]), "PSD / 自相關沒有算出相關長度"
    _audit_window(w, "AFM：PSD / 自相關", root)
    w.destroy()
    t0 = time.perf_counter()
    w = ap.open_3d()
    _upd(root)
    assert pump(lambda: w.full_done >= 1, 20 * perf_factor()), "3D 高度沒有畫出來"
    assert (time.perf_counter() - t0) < 8 * perf_factor(), "3D 視窗開太久"
    _audit_window(w, "AFM：3D 高度", root)
    w.zs_var.set("5")
    w.request(full=True)
    w.destroy()
    got = {}
    path = ap.export_paper(folder=tmp, on_done=lambda r: got.update(paper=r))
    assert path and pump(lambda: "paper" in got, 30), "論文用圖沒有存好"
    assert got["paper"] == path and os.path.exists(path[:-4] + ".pdf")
    wp = Image.open(path).size[0]
    assert abs(wp - 89 / 25.4 * 600) <= 4, f"論文用圖寬 {wp} px（單欄 89 mm、600 dpi 應該是 2102）"
    out = ap.run_batch(on_done=lambda recs, o: got.update(batch=(recs, o)))
    assert out and pump(lambda: "batch" in got, 60), "整批粗糙度沒有做完"
    recs, o = got["batch"]
    assert o == out and os.path.isfile(os.path.join(out, "summary.csv")) and len(recs) == len(ap.files), recs
    assert any(r.get("Sq") for r in recs), recs
    ap.cmap_var.set(cm0)
    ap._cmap_changed()

    # ---- Flake：OM 顏色估厚度（校正點）、設計規則檢查、匯出前檢查
    sc = flake_scene(os.path.join(tmp, "scene"))
    app.segment.select("Flake")
    _upd(root)
    fp = app.pages["Flake"]
    fp.new_design(ask=False)
    fp.load_template(sc["template"])
    fp.set_sample_pos(6000.0, 4000.0)
    fp.show_step(1)
    assert fp.add_photo(sc["photo"]) is not None
    for i, (px, um) in enumerate(sc["markers"][:4]):
        fp.set_point(i, px, um)
    assert fp.solve_alignment() is not None
    fp.show_step(2)
    fp.mat_var.set("graphene")
    fp.role_var.set(pg_roles()["target"])
    f = fp.wand_at(*sc["flake_center"])
    assert f is not None
    _upd(root)
    # v0.64：「厚度（OM 顏色）」預設收起來；點小標題打開後看得到
    from .gui.flake_page import FOLD_DEFAULT
    sec_ = fp.fold("厚度（OM 顏色）")
    assert sec_ is not None and "厚度（OM 顏色）" in FOLD_DEFAULT, "厚度那一段預設收起來"
    fp.toggle_fold(sec_, False, save=False)
    _upd(root)
    assert not fp.om_btn.winfo_ismapped()
    assert str(sec_["head"].cget("text")).startswith("▸ ")
    # 雲端 Mac：_upd 不呼叫 update()，剛排好的小標題還沒 mapped 時送點擊會被丟掉 → 等它排出來再點
    head_mapped_ = pump(lambda: sec_["head"].winfo_ismapped(), 3)
    sec_["head"].event_generate("<Button-1>", x=5, y=3)
    _upd(root)
    if not sec_["open"] and _winsys(root) == "aqua" and root.focus_get() is None:
        # 雲端 Mac 軟體不在最前面時，Tk 會丟掉模擬的滑鼠點擊（Windows、Linux 照樣用真的點擊測）→ 照綁定的那一行做
        assert sec_["head"].bind("<Button-1>"), "小標題要綁點擊"
        fp.toggle_fold(sec_)
        _upd(root)
    assert sec_["open"], ("點「厚度（OM 顏色）」小標題要打開那一段", head_mapped_)
    # 雲端 Mac：_upd 不呼叫 update()，剛排出來的按鈕要等一下才算「看得到」（偶爾沒過）
    assert pump(lambda: fp.om_btn.winfo_ismapped(), 3), "「◐ 估厚度」要在描 flake 那一步看得到（打開那一段）"
    assert fp.st["flake_folds"]["厚度（OM 顏色）"] is False
    fp.toggle_fold("厚度（OM 顏色）", False)
    _upd(root)
    assert not fp.om_btn.winfo_ismapped()
    assert fp.reveal_for(fp.om_btn) and fp.fold("厚度（OM 顏色）")["open"], "功能搜尋要指收起來的按鈕：先打開那一段"
    _upd(root)
    assert fp.om_btn.winfo_manager() == "pack" or fp.om_btn.winfo_ismapped()
    fp.toggle_fold("厚度（OM 顏色）", False)
    fp.st["flake_folds"].pop("厚度（OM 顏色）", None)
    fp.open_fold("厚度（OM 顏色）")
    _upd(root)
    got = {}
    assert fp.om_estimate(done=lambda r: got.update(e0=r))
    assert pump(lambda: "e0" in got, 20) and got["e0"]["ok"], got
    # v0.64：電極那一步：「▸ 新的 contact 陣列」的數字收起來（旁邊一行寫目前的數字），點那一列打開；「往外的引線」那一段可以收起來
    fp.show_step(3)
    fp.toggle_na(False, save=False)
    _upd(root)
    assert not fp.na_box.winfo_ismapped() and "條" in str(fp.na_sum.cget("text")), fp.na_sum.cget("text")
    pump(lambda: fp.na_head.winfo_ismapped(), 3)
    fp.na_head.event_generate("<Button-1>", x=200, y=3)
    _upd(root)
    if not fp._na_open and _winsys(root) == "aqua" and root.focus_get() is None:
        # 雲端 Mac 軟體不在最前面時，Tk 會丟掉模擬的滑鼠點擊（Windows、Linux 照樣用真的點擊測）→ 照綁定做
        assert fp.na_head.bind("<Button-1>") or fp.na_head.bind_class(fp.na_head.winfo_class(), "<Button-1>")
        fp.toggle_na(True, save=False)
        _upd(root)
    assert fp._na_open and pump(lambda: fp.na_box.winfo_ismapped(), 3) and str(fp.na_sum.cget("text")) == "", \
        ("點「▸ 新的 contact 陣列」那一列要打開", fp._na_open, str(fp.na_sum.cget("text")))
    fp.toggle_na(False, save=False)
    sec_lead = fp.fold("往外的引線")
    assert sec_lead is not None and sec_lead["step"] == "electrode"
    was_ = fp.toggle_fold(sec_lead, True, save=False)
    _upd(root)
    assert was_ and all(m_.winfo_manager() == "pack" for m_, _i in sec_lead["members"])
    fp.toggle_fold(sec_lead, False, save=False)
    _upd(root)
    assert not any(m_.winfo_ismapped() for m_, _i in sec_lead["members"])
    fp.show_step(2)
    _upd(root)
    assert not got["e0"]["est"]["ok"] and "不到 2 個" in fp.om_lab.cget("text"), fp.om_lab.cget("text")
    assert fp.om_add_point(t_nm=1.0, done=lambda r: got.update(a1=r))
    assert pump(lambda: "a1" in got, 20) and got["a1"]["ok"] and got["a1"]["n"] == 1, got.get("a1")
    d = OM.load()
    c = np.asarray(got["a1"]["C"], float)
    OM.add_point(d, got["a1"]["material"], 10.0, list(c * 3 + 0.05), source="selftest")
    OM.save(d)
    assert fp.om_estimate(done=lambda r: got.update(e1=r))
    assert pump(lambda: "e1" in got, 20) and got["e1"]["est"]["ok"], got.get("e1")
    assert abs(got["e1"]["est"]["t_nm"] - 1.0) < 0.5, got["e1"]["est"]
    assert "nm" in fp.om_lab.cget("text")
    _LAYOUT_EXTRA.extend(_layout_audit(fp.panels[2], "Flake 描 flake（估厚度）"))
    fp.show_step(3)
    fp.add_array(n=2, w=0.15, s=3.0, angle=0.0)
    fp.show_step(4)
    _upd(root)
    assert fp.drc_btn.winfo_ismapped(), "「⌕ 檢查」要在匯出那一步看得到"
    issues, dlg = fp.run_drc()
    assert any(r["kind"] == "線寬" for r in issues), issues
    assert "線寬" in fp.drc_lab.cget("text") or "錯誤" in fp.drc_lab.cget("text"), fp.drc_lab.cget("text")
    _audit_window(dlg, "Flake：設計規則檢查", root)
    dlg.answer(None)
    _upd(root)
    out = os.path.join(tmp, "flake_export")
    fp.base_var.set("v0170_selftest")
    dlg = fp.export_checked(out)
    assert dlg is not None and dlg.winfo_exists(), "有問題時匯出前要先問"
    _audit_window(dlg, "Flake：匯出前的設計規則檢查", root)
    dlg.answer(False)
    _upd(root)
    assert not os.path.exists(os.path.join(out, "v0170_selftest.dxf")), "選「先不要匯出」就不能匯出"
    dlg = fp.export_checked(out)
    dlg.answer(True)
    assert pump(lambda: os.path.exists(os.path.join(out, "v0170_selftest.dxf")), 20), "選「還是要匯出」要匯出"
    fp.dirty = False

    # ---- 樣品：進階搜尋、QR 標籤、看板、相關量測檔
    sp = app.page("Samples")
    app.segment.select("Samples")
    _upd(root)
    if sp.lib is None or not sp.lib.samples:
        from .testdata import write_samples
        ps = write_samples(TMP.mkdtemp(prefix="magic_fab_"))
        sp.save_cfg(root=ps["root"], sheet="", user="tester")
        assert pump(lambda: not sp.scanning and sp.lib is not None, 20)
    sp.state_var.set("全部")
    sp.filter_var.set("")
    sp.refresh_list()
    _upd(root)
    n_all = len(sp._filtered())
    sp.filter_var.set("狀態:擱置")
    _upd(root)
    assert len(sp._filtered()) < n_all, "「狀態:擱置」沒有篩掉別的"
    sp.filter_var.set("")
    _upd(root)
    s0 = next(s for s in sp.lib.samples if s["label"] == "901")
    rel = os.path.join(tmp, "PPMS_data")
    os.makedirs(rel)
    for n in ("901_RT_2K.dat", "9010_RT.dat"):
        with open(os.path.join(rel, n), "w", encoding="utf-8") as fh:
            fh.write("x")
    kb = sp.open_kanban()
    _upd(root)
    _audit_window(kb, "樣品看板", root)
    assert s0["key"] in kb.cards, "看板上要有每一顆樣品"
    folders0 = dict(app.settings.get("folders") or {})
    app.settings["folders"] = dict(folders0, selftest=rel)
    try:
        sp.step_id = None
        sp.related = None
        kb.pick(s0)                                           # 看板點一張卡片 = 在樣品頁選那顆
        kb.destroy()
        _upd(root)
        assert sp.sample is not None and sp.sample["key"] == s0["key"], "看板點卡片沒有選到那顆樣品"
        assert pump(lambda: sp.related is not None, 20), "相關量測檔沒有找完"
        names = [os.path.basename(x) for _, x in sp.related]
        assert "901_RT_2K.dat" in names and "9010_RT.dat" not in names, names
        txt = "\n".join(_texts(sp.body))
        assert "相關量測檔" in txt and "901_RT_2K.dat" in txt
    finally:
        app.settings["folders"] = folders0
    assert "disabled" not in sp.qr_btn.state(), "選了樣品：「＃ QR 標籤」要可以按"
    got = {}
    path = sp.make_labels("selected", os.path.join(tmp, "labels.pdf"), on_done=lambda r: got.update(lab=r))
    assert pump(lambda: "lab" in got, 30) and got["lab"] == path and os.path.getsize(path) > 2000, got
    shutil.rmtree(tmp, ignore_errors=True)


def _gui_v0180(app, root, pump):
    """v0.18.0：Raman 材料資料庫（加材料、暫存復原）、厚度校正、mapping（點地圖換點）、偏振；result.json 重現；
    配色、快取；Flake 拼接照片、框選找 flake（顯微鏡設定、目標厚度）、頂點加 / 刪。"""
    import numpy as np
    from matplotlib.backend_bases import MouseEvent
    from PIL import Image
    from .core import autosave
    from .core import plotstyle as PS
    from .layout import geom
    from .layout import om_thickness as OM
    from .raman import materials as M
    from .testdata import flake_scene
    tmp = TMP.mkdtemp(prefix="magic_v0180_")

    def plot_with(page, name, want, params=None):
        page.features.select(name)
        _upd(root)
        if params:
            page.panel().set_texts(params)
        kids = page.data.tree.get_children()
        pick = [i for i in kids if want(page.data.tree.set(i, "name").lower())]
        assert pick, f"{page.key}「{name}」找不到要用的範例檔"
        page.data.tree.selection_set(pick)
        pump(lambda: page.busy is None, 15)
        g0 = page.gen
        page.plot()
        assert pump(lambda: page.gen > g0 and page.busy is None and page.last is not None
                    and page.last["analysis"].name == name, 60), f"{page.key}「{name}」沒有畫完"
        _upd(root)
        return page.last["result"]

    # ---- Raman：材料峰分析（MoS₂ 1 層）
    app.segment.select("Raman")
    _upd(root)
    rp = app.pages["Raman"]
    res = plot_with(rp, "材料峰分析（選材料）", lambda n: "tmd_mos2_1l" in n, {"material": "MoS₂"})
    assert ("層數參考", "1 層") in [c[:2] for c in res.card], res.card
    # v0.64：光譜工具收進「✎ 光譜工具 ▾」：選單有 4 項、按鈕本身不排出來但找得到；要指它時閃「光譜工具 ▾」
    sm = rp.spec_menu(popup=False)
    assert sm.index("end") == 3 and "材料資料庫" in str(sm.entrycget(2, "label")), "光譜工具選單要有 4 項"
    assert all(not b.winfo_ismapped() and b._flash_proxy is rp.spec_btn for b in rp.spec_btns)
    sm.destroy()
    # ---- 材料資料庫：加一個材料 → 分析的選單更新；寫到一半閃退 → 復原；刪掉
    dlg = rp.open_material_db()
    _upd(root)
    _audit_window(dlg, "Raman 材料資料庫", root)
    dlg.new()
    dlg.name_var.set("自我測試材料")
    dlg.main_var.set("X1")
    dlg.txt.delete("1.0", "end")
    dlg.txt.insert("1.0", "X1 300 8 測試\nX2 450 6\n")
    assert dlg.save(), dlg.msg.cget("text")
    vals = list(rp.param_panels["材料峰分析（選材料）"].widgets["material"].cget("values"))
    assert "自我測試材料" in M.NAMES and "自我測試材料" in vals, "加了材料：分析的「材料」選單要馬上更新"
    dlg.name_var.set("寫到一半的材料")
    assert dlg.draft_dirty() and dlg.write_draft(sync=True)
    name = dlg._draft_name()
    assert autosave.read(name)["meta"]["dialog"] == "raman_material"
    dlg.destroy()
    _upd(root)
    rd = app.show_recover([autosave.read(name)])
    _audit_window(rd, "復原沒存檔的工作（Raman 材料）", root)
    rd.buttons[0].invoke()
    assert pump(lambda: getattr(rp, "_matdb", None) is not None and rp._matdb.winfo_exists()
                and rp._matdb.name_var.get() == "寫到一半的材料", 8), "復原後要打開材料資料庫、放回打到一半的內容"
    dlg = rp._matdb
    assert dlg.draft_dirty(), "放回來的內容還沒存：要算「改過」（之後繼續暫存）"
    assert dlg.close(confirm=False) and autosave.read(name) is None, "確定關掉：暫存要刪掉"
    _upd(root)
    dlg = rp.open_material_db()
    _upd(root)
    names = list(dlg.mats)
    for nm in ("MoS₂", "自我測試材料"):                  # 只是點來看：不能產生暫存
        dlg.lst.selection_clear(0, "end")
        dlg.lst.selection_set(names.index(nm))
        dlg.show()
        assert not dlg.draft_dirty(), f"點「{nm}」來看不算修改"
    assert dlg.name_var.get() == "自我測試材料" and dlg.delete(confirm=False) and "自我測試材料" not in M.NAMES
    assert dlg.close() and not [x for x in autosave.pending() if (x.get("meta") or {}).get("dialog") == "raman_material"]
    _upd(root)
    # ---- 厚度校正（hBN E2g / Si）：5、25 nm 當校正點 → 12 nm 換算出來
    res = plot_with(rp, "材料峰分析（選材料）", lambda n: "bn_flake" in n, {"material": "hBN", "setup": "selftest"})
    cal = rp.open_thickness_cal()
    _upd(root)
    _audit_window(cal, "Raman 厚度校正", root)
    labels = [r[0] for r in cal._rows]
    assert len(labels) == 3, labels
    for tag, t in (("05nm", 5), ("25nm", 25)):
        cal.src_cb.current(next(i for i, lb in enumerate(labels) if tag in lb))
        assert cal.add(t_nm=t)
    cal.destroy()
    res = plot_with(rp, "材料峰分析（選材料）", lambda n: "bn_flake_12" in n, {"material": "hBN", "setup": "selftest"})
    th = [c for c in res.card if c[0].startswith("厚度")]
    assert th and abs(float(th[0][1].split()[0]) - 12) < 1.0, res.card
    # ---- mapping：石墨烯應變；點地圖換點
    res = plot_with(rp, "Raman mapping（分布圖）", lambda n: "map_graphene" in n,
                    {"material": "石墨烯 / 石墨", "qty": "應變 ε（石墨烯）"})
    assert res.summary["n"] > 300 and abs(res.summary["mean"] - 0.11) < 0.03, res.summary
    fig = rp.right.fig
    ax = fig.axes[0]
    axs = next(a for a in fig.axes if a.get_title().startswith("("))
    sx, sy = ax.transData.transform((10.0, 5.0))
    for nm in ("button_press_event", "button_release_event"):     # 點一下（按下 + 放開；按住拖才是圈區域）
        fig.canvas.callbacks.process(nm, MouseEvent(nm, fig.canvas, sx, sy, button=1))
    assert axs.get_title().startswith("(10, 5)"), axs.get_title()
    _LAYOUT_EXTRA.extend(_layout_audit(rp.right.card_row, "Raman mapping 結果卡片"))
    # ---- 偏振：黑磷角度掃描
    res = plot_with(rp, "偏振（XX / XY、角度）", lambda n: "pol_bp" in n, {"material": "黑磷（BP）"})
    axis = next(c for c in res.card if c[0] == "A2g 主軸")
    assert abs(float(axis[1].rstrip("°")) - 30) <= 3, res.card
    # ---- result.json 重現：PPMS 匯出 → 換分析 → 從 Raman 頁重現（自動切到 PPMS、選同樣的檔、同樣的分析）
    app.segment.select("PPMS")
    _upd(root)
    pp = app.pages["PPMS"]
    plot_with(pp, "R–T 與 Tc", lambda n: not any(k in n for k in ("xhall", "xhc2", "xbkt")), {"T_range": "2, 12"})
    sel0 = sorted(pp.data.selected_paths())
    out = pp.export()
    assert out and os.path.isfile(os.path.join(str(out), "result.json")), out
    plot_with(pp, "曲線檢視", lambda n: "xhall" in n)
    got = {}
    app.segment.select("Raman")
    _upd(root)
    rp.reproduce(os.path.join(str(out), "result.json"), done=lambda plan: got.update(plan=plan))
    assert pump(lambda: "plan" in got, 20), "重現沒有完成"
    assert app.current is pp and pp.current.name == "R–T 與 Tc", "重現要切到 PPMS、選回 R–T 與 Tc"
    assert sorted(pp.data.selected_paths()) == sel0, "重現要選回同樣的檔案"
    assert pp.panel().texts()["T_range"] == "2, 12"
    assert pump(lambda: pp.busy is None and pp.last is not None and pp.last["analysis"].name == "R–T 與 Tc", 30)
    assert not got["plan"]["changed"] and not got["plan"]["missing"], got["plan"]
    # v0.52：當時的參數和現在的預設不一樣 → 列出差在哪裡（小視窗，可以複製）
    q_ = next(q for q in pp.current.params if q.key == "T_range")
    diff_ = pp._repro_last.get("diff") or []
    if q_.to_text(q_.default) != "2, 12":
        assert any(r["key"] == "T_range" and r["what"] == "changed" for r in diff_), f"參數差異要列出 T_range：{diff_}"
    dlg_ = getattr(pp, "_repro_dlg", None)
    if diff_:
        assert dlg_ is not None and dlg_.winfo_exists(), "有參數不一樣時要跳出差異表"
        assert any("不一樣" in w for w in pp._repro_last.get("warn", [])), "狀態列要寫幾個參數不一樣"
        _audit_window(dlg_, "重現：參數和預設的差異", root)
        t_ = dlg_.copy()
        assert t_.count("\n") == len(diff_) and q_.label in t_
        dlg_.destroy()
    # ---- 配色（⚙ 設定 → 外觀）、快取（⚙ 設定 → 效能與清理）
    from . import readers
    from .gui.settings_dialog import SettingsDialog
    assert PS.PLOT_CYCLE[0] == "#0072B2", "預設要是色盲友善配色"
    assert readers.cache_stats()[0] > 0, "讀過的檔案要留在快取（每一頁共用）"
    sd = SettingsDialog(app, "外觀")
    _upd(root)
    for title, tab in sd._tabs.items():                  # 每一頁都縮到最小看一次
        if title != "外觀":
            sd.nb.select(tab)
            _audit_window(sd, f"設定（{title}）", root)
    sd.nb.select(sd._tabs["外觀"])
    _audit_window(sd, "設定（外觀：配色、快取）", root)
    assert "快取" in sd.cache_lab.cget("text")
    for _ in range(200):                                    # 按鈕旁邊先顯示「目前有 N 個可以清」（背景算）
        _upd(root)
        if getattr(sd, "temp_count_n", None) is not None:
            break
        time.sleep(0.02)
    assert sd.temp_count_n is not None and "可以清" in sd.tmp_count.cget("text") or "沒有要清" in sd.tmp_count.cget("text")
    # ⌫ 清理暫存：在背景找、刪，顯示找到幾個、刪了幾個（用假的暫存資料夾，不動電腦真的暫存）
    fake_tmp = TMP.mkdtemp(prefix="magic_fakeroot_")
    for n_ in ("magic_old_1", "tmp_3uqqey1", "tmpab12cd34", "keep_other_app"):
        os.makedirs(os.path.join(fake_tmp, n_))
    with open(os.path.join(fake_tmp, "magic_old_1", "a.bin"), "wb") as f_:
        f_.write(b"x" * 4096)
    with open(os.path.join(fake_tmp, "tmpab12cd34", "keep.txt"), "w", encoding="utf-8") as f_:
        f_.write("別的程式的")
    old_t = time.time() - 2 * 3600
    for n_ in ("magic_old_1", "tmp_3uqqey1", "tmpab12cd34", "keep_other_app"):
        os.utime(os.path.join(fake_tmp, n_), (old_t, old_t))
    real_clean = TMP.clean
    TMP.clean = lambda prefix, age, root=None, now=None, empty_tmp=False: real_clean(prefix, age, fake_tmp, now, empty_tmp)
    try:
        sd.clean_temp()
        for _ in range(200):
            _upd(root)
            if getattr(sd, "last_clean", None):
                break
            time.sleep(0.02)
    finally:
        TMP.clean = real_clean
    assert sd.last_clean and sd.last_clean["deleted"] == 2, sd.last_clean
    assert "刪了 2 個" in sd.tmp_lab.cget("text"), sd.tmp_lab.cget("text")
    assert sorted(os.listdir(fake_tmp)) == ["keep_other_app", "tmpab12cd34"], "有東西的、別的程式的不能刪"
    TMP.remove(fake_tmp)
    _audit_window(sd, "設定（外觀：清理暫存的結果）", root)
    sd.vars["_palette"].set("鮮豔（舊版）")
    sd.save()
    _upd(root)
    try:
        assert app.state.get("palette") == "鮮豔（舊版）" and PS.PLOT_CYCLE[0] == "#2563eb"
    finally:
        app.state.pop("palette", None)
        PS.set_palette(None)
    # ---- Flake：拼接照片 → 對位 → 顯微鏡設定 → 框選找 flake（目標厚度）→ 加入 → 頂點加 / 刪
    sc = flake_scene(os.path.join(tmp, "scene"))
    full = np.asarray(Image.open(sc["photo"]).convert("RGB"))
    tiles = []
    for k, (x0, y0) in enumerate(((400, 300), (0, 0), (400, 0), (0, 300))):
        fp_ = os.path.join(tmp, f"tile_{k}.png")
        Image.fromarray(full[y0:y0 + 420, x0:x0 + 560]).save(fp_)
        tiles.append(fp_)
    app.segment.select("Flake")
    _upd(root)
    fp = app.pages["Flake"]
    fp.new_design(ask=False)
    fp.load_template(sc["template"])
    fp.set_sample_pos(6000.0, 4000.0)
    fp.show_step(1)
    _upd(root)
    sd = fp.stitch_dialog(tiles)
    assert pump(lambda: sd.result is not None, 30), f"拼接沒有完成：{sd.msg.cget('text')}"
    w_, h_ = sd.result["size"]
    assert not sd.result["excluded"] and abs(w_ - 960) <= 1 and abs(h_ - 720) <= 1, (sd.result["excluded"], sd.result["size"])
    _audit_window(sd, "Flake：拼接照片", root)
    n_ph = len(fp.d["photos"])
    path = sd.use(os.path.join(tmp, "mosaic.png"))
    assert path and len(fp.d["photos"]) == n_ph + 1, "拼好的照片要加進設計"
    for i, (px, um) in enumerate(sc["markers"][:4]):
        fp.set_point(i, px, um)
    assert fp.solve_alignment() is not None, "拼好的照片要能對位"
    fp.show_step(2)
    _upd(root)
    from .gui.flake_find_ui import set_setup
    set_setup(fp, "selftest 顯微鏡")
    assert "selftest 顯微鏡" in fp.setup_cb.cget("values")
    sub = np.array([122.0, 92.0, 165.0])
    ct = np.array([98.0, 128.0, 120.0]) / sub - 1
    d = OM.load()
    for t, f in ((5, 0.5), (10, 1.0), (20, 1.6)):
        OM.add_point(d, "graphene", t, list(ct * f), setup="selftest 顯微鏡")
    OM.save(d)
    fp.mat_var.set("graphene")
    fp.role_var.set(pg_roles()["target"])
    fp.find_min_var.set("8")
    fp.find_max_var.set("12")
    fc = sc["flake_center"]
    fp._find_dlg = None
    n_fl = len(fp.d["flakes"])
    fp.zoom_photo()
    _upd(root)
    fp.start_mode("boxfind")

    class _E:
        x = y = state = 0
    fp._click(_E, fc[0] - 25, fc[1] - 18)
    fp._drag(_E, fc[0] + 25, fc[1] + 18)
    fp._release(_E, fc[0] + 25, fc[1] + 18)
    assert pump(lambda: getattr(fp, "_find_dlg", None) is not None, 30), "框選找 flake 沒有出現結果"
    fd = fp._find_dlg
    _audit_window(fd, "Flake：框選找到的 flake", root)
    info = [(f["t_nm"], f["in_range"], abs(geom.area(f["um"]))) for f in fd.res["flakes"]]
    inr = [f for f in fd.res["flakes"] if f["in_range"]]
    assert inr and fd.res["calibrated"], info
    assert all(v.get() == bool(f["in_range"]) for f, v in zip(fd.res["flakes"], fd.vars)), "在範圍裡的要先勾好"
    assert fp._find_preview, "畫布上要有虛線預覽"
    added = fd.add()
    assert len(added) == len(inr) and len(fp.d["flakes"]) == n_fl + len(added)
    f = max(added, key=lambda g: abs(geom.area(g["pts"])))
    assert abs(f["t_nm"] - 10) < 1.0, info
    A = abs(geom.area(f["pts"]))
    assert abs(A - sc["flake_area"]) / sc["flake_area"] < 0.15, (A, sc["flake_area"])
    assert not fp._find_preview, "加入後預覽要清掉"
    # 頂點：邊上雙擊加點、點頂點 Delete 刪點
    fp.sel = ("flake", f["id"])
    n0 = len(f["pts"])
    q = (np.asarray(f["pts"][0]) + np.asarray(f["pts"][1])) / 2
    u, v = fp.canvas.w2s(*q)
    idx = fp.insert_vertex(u, v, q[0], q[1])
    assert idx is not None and len(f["pts"]) == n0 + 1 and fp.sel_vertex == (f["id"], idx)
    fp.delete_selected()
    assert len(f["pts"]) == n0 and fp.flake(f["id"]) is not None, "選了頂點按 Delete：只刪那一點"
    fp.setup_var.set(OM.DEFAULT_SETUP)
    fp.setup_changed()
    fp.dirty = False
    shutil.rmtree(tmp, ignore_errors=True)


def _plot_with(root, pump, page, name, want, params=None):
    """選分析、放參數、選範例檔（want(檔名小寫)）、畫完。回傳結果。"""
    page.features.select(name)
    _upd(root)
    if params:
        page.panel().set_texts(params)
    kids = page.data.tree.get_children()
    pick = [i for i in kids if want(page.data.tree.set(i, "name").lower())]
    assert pick, f"{page.key}「{name}」找不到要用的範例檔"
    page.data.tree.selection_set(pick)
    pump(lambda: page.busy is None, 15)
    g0 = page.gen
    page.plot()
    assert pump(lambda: page.gen > g0 and page.busy is None and page.last is not None
                and page.last["analysis"].name == name, 60), f"{page.key}「{name}」沒有畫完"
    _upd(root)
    return page.last["result"]


def _gui_v0190(app, root, pump):
    """v0.19.0：Raman 厚度校正的圖（偏離的點、點圖選列、刪）；mapping 只看某幾類、圈區域；
    框選找 flake 的結果加 AFM 校正（重算、取消）；Raman 分布圖疊到 Flake 的照片上（兩點對齊、拖曳、flake 當區域、Raman 疊 OM）。"""
    import numpy as np
    from matplotlib.backend_bases import MouseEvent
    from .gui.flake_find_ui import set_setup
    from .layout import om_thickness as OM
    from .layout import raman_overlay as RO
    from .raman import mapping as MP
    from .testdata import flake_scene
    tmp = TMP.mkdtemp(prefix="magic_v0190_")
    app.segment.select("Raman")
    _upd(root)
    rp = app.pages["Raman"]
    # ---- 厚度校正：5、25 nm（v0.18 加的）＋ 一個填錯的 → 紅色、點圖上的點選到那一列、刪掉
    _plot_with(root, pump, rp, "材料峰分析（選材料）", lambda n: "bn_flake" in n, {"material": "hBN", "setup": "selftest"})
    cal = rp.open_thickness_cal()
    _upd(root)
    assert cal.current_group() == ("hBN", "selftest"), cal.current_group()
    assert not any(c["flag"] for c in cal.checks.values()), cal.checks
    labels = [r[0] for r in cal._rows]
    cal.src_cb.current(next(i for i, lb in enumerate(labels) if "12nm" in lb))
    assert cal.add(t_nm=40)                                   # 12 nm 那片填成 40
    bad = len(cal.d["points"]) - 1
    assert cal.checks[bad]["flag"] and "bad" in cal.tree.item(str(bad), "tags"), cal.checks.get(bad)
    assert "差很多" in cal.msg.cget("text")
    _audit_window(cal, "Raman 厚度校正（校正圖）", root)
    cal.canvas.draw()
    art = next(a for a in cal.ax.lines if getattr(a, "_cal_i", None) == bad)
    sx, sy = cal.ax.transData.transform((art.get_xdata()[0], art.get_ydata()[0]))
    cal.canvas.callbacks.process("button_press_event", MouseEvent("button_press_event", cal.canvas, sx, sy, button=1))
    _upd(root)
    assert cal.tree.selection() == (str(bad),), cal.tree.selection()
    assert cal.delete(confirm=False) and len(cal.d["points"]) == bad
    assert not any(c["flag"] for c in cal.checks.values())
    cal.destroy()
    # ---- mapping：只看 1 層；在圖上圈一塊 → 填進「區域」、重畫
    res = _plot_with(root, pump, rp, MP_NAME, lambda n: "map_mos2" in n,
                     {"material": "MoS₂", "qty": "峰位", "peak": "A1g", "only": "1 層", "roi": "", "om": MP.OM_CHOICES[0]})
    assert res.summary["n"] == 48 and res.summary.get("region_spectrum_n") == 48, res.summary
    fig = rp.right.fig
    ax = fig.axes[0]

    def ev(nm, x, y):
        X, Y = ax.transData.transform((x, y))
        fig.canvas.callbacks.process(nm, MouseEvent(nm, fig.canvas, X, Y, button=1))
    g0 = rp.gen
    ev("button_press_event", 0.5, 0.5)
    for x, y in ((3.5, 0.5), (3.5, 3.5), (0.5, 3.5)):
        ev("motion_notify_event", x, y)
    ev("button_release_event", 0.5, 0.6)
    assert MP.parse_roi(rp.panel().texts()["roi"]) is not None, "圈的範圍要填進「區域」"
    assert pump(lambda: rp.gen > g0 and rp.busy is None and rp.last and rp.last["result"].summary.get("roi_n") == 9, 30), \
        (rp.last and rp.last["result"].summary)
    _LAYOUT_EXTRA.extend(_layout_audit(rp.right.card_row, "Raman mapping 結果卡片（區域）"))
    rp.panel().set_texts({"only": "", "roi": ""})
    assert pump(lambda: rp.busy is None and rp.last and rp.last["params"].get("roi") == "", 30)
    # ---- Flake：照片對位好 → 框選找 flake（還沒有校正點的顯微鏡）→ 用 AFM 量過的那片加校正
    sc = flake_scene(os.path.join(tmp, "scene"))
    app.segment.select("Flake")
    _upd(root)
    fp = app.pages["Flake"]
    fp.new_design(ask=False)
    fp.load_template(sc["template"])
    fp.set_sample_pos(6000.0, 4000.0)
    fp.show_step(1)
    _upd(root)
    assert fp.add_photo(sc["photo"]) is not None
    for i, (px, um) in enumerate(sc["markers"][:4]):
        fp.set_point(i, px, um)
    assert fp.solve_alignment() is not None
    fp.show_step(2)
    _upd(root)
    setup = "selftest C"
    set_setup(fp, setup)
    fp.mat_var.set("graphene")
    fp.find_min_var.set("8")
    fp.find_max_var.set("12")
    fc = sc["flake_center"]
    fp._find_dlg = None
    fp.zoom_photo()
    _upd(root)
    fp.start_mode("boxfind")

    class _E:
        x = y = state = 0
    fp._click(_E, fc[0] - 25, fc[1] - 18)
    fp._drag(_E, fc[0] + 25, fc[1] + 18)
    fp._release(_E, fc[0] + 25, fc[1] + 18)
    assert pump(lambda: getattr(fp, "_find_dlg", None) is not None, 30), "框選找 flake 沒有出現結果"
    fd = fp._find_dlg
    assert not fd.res["calibrated"] and "0 個校正點" in fd.head.cget("text"), fd.head.cget("text")
    big = max(range(len(fd.res["flakes"])), key=lambda k: fd.res["flakes"][k]["area_px"])
    assert fd.add_cal(idx=big, t_nm=10) and not fd.res["calibrated"], "1 個校正點還不夠"
    assert fp._find_hi is not None and "AFM 10 nm" in fd.row_labels[big].cget("text")
    d = OM.load()
    OM.add_point(d, "graphene", 20, list(np.array(fd.res["flakes"][big]["C"]) * 1.6), setup=setup, source="selftest")
    OM.save(d)
    fd._recalc()
    f = fd.res["flakes"][big]
    assert fd.res["calibrated"] and abs(f["t_nm"] - 10) < 0.5 and f["in_range"], (f["t_nm"], f["in_range"])
    assert fd.vars[big].get(), "剛知道厚度、在範圍裡的要自動勾好"
    _audit_window(fd, "Flake：框選結果（加 AFM 校正）", root)
    assert fd.undo_cal() and not fd.res["calibrated"]
    assert len(OM.points_for(OM.load(), "graphene", setup)) == 1
    fd.close()
    d = OM.load()
    d["points"] = [q for q in d["points"] if (q.get("setup") or "") != setup]
    OM.save(d)
    # ---- Raman 分布圖疊到照片上：加入、兩點對齊、拖曳、旋轉；flake 當區域；Raman 頁疊 OM
    app.segment.select("Raman")
    _upd(root)
    _plot_with(root, pump, rp, MP_NAME, lambda n: "map_mos2" in n, {"material": "MoS₂", "qty": "峰位", "peak": "A1g"})
    app.segment.select("Flake")
    _upd(root)
    fp.sel = None
    dlg = fp.raman_overlay()
    _upd(root)
    _audit_window(dlg, "Flake：疊 Raman mapping", root)
    rec = dlg.add()
    assert rec is not None and fp.d["raman_maps"] and any(r.get("raman_map") for r in fp.canvas.photos)
    m1, m2 = (1.0, 1.0), (10.0, 6.0)
    d1 = (fc[0] - 4.0, fc[1] - 2.0)
    d2 = (d1[0] + 8.0 * np.cos(np.radians(20)), d1[1] + 8.0 * np.sin(np.radians(20)))
    dlg.mode("mapalign")
    assert fp.mode == "mapalign"
    for m, dd in ((m1, d1), (m2, d2)):
        q = RO.to_design(rec, [m])[0]
        fp._click(_E, q[0], q[1])
        fp._click(_E, dd[0], dd[1])
    assert fp.mode == "select"
    pl = rec["place"]
    assert np.allclose(RO.to_design(rec, [m1])[0], d1, atol=1e-6) and np.allclose(RO.to_design(rec, [m2])[0], d2, atol=1e-6)
    want_rot = 20 - np.degrees(np.arctan2(5, 9))
    assert abs(pl["rot"] - want_rot) < 1e-6 and abs(pl["scale"] - 8 / np.hypot(9, 5)) < 1e-6, pl
    assert abs(float(dlg.rot.get()) - pl["rot"]) < 0.01, "對齊後視窗裡的旋轉角度要跟著更新"
    dlg.mode("mapmove")
    cx0 = pl["cx"]
    fp._click(_E, fc[0], fc[1])
    fp._drag(_E, fc[0] + 3.0, fc[1])
    fp._release(_E, fc[0] + 3.0, fc[1])
    assert abs(rec["place"]["cx"] - cx0 - 3.0) < 1e-9
    fp.cancel_mode()
    dlg.rot.set("0")
    dlg.scale.set("1")
    assert dlg.apply_place() and rec["place"]["rot"] == 0 and rec["place"]["scale"] == 1
    fp.undo()
    rec = RO_current(fp)
    assert abs(rec["place"]["rot"] - want_rot) < 1e-6, "Ctrl+Z 要能退回分布圖的位置"
    fp.redo()
    rec = RO_current(fp)
    # flake 當區域：3 × 3 格
    corners = RO.to_design(rec, [(-0.5, -0.5), (2.5, -0.5), (2.5, 2.5), (-0.5, 2.5)])
    nf = fp.add_flake([tuple(q) for q in corners], source="selftest")
    fp.sel = ("flake", nf["id"])
    g0 = rp.gen
    text = dlg.roi()
    assert text and app.current is rp, "要切到 Raman 頁"
    assert pump(lambda: rp.gen > g0 and rp.busy is None and rp.last and rp.last["result"].summary.get("roi_n") == 9, 30), \
        (rp.last and rp.last["result"].summary)
    # Raman 頁疊 OM 照片
    assert RO.norm(rec["path"]) in fp._map_snap, fp._map_snap
    g0 = rp.gen
    rp.panel().set_texts({"om": MP.OM_CHOICES[1], "roi": ""})
    assert pump(lambda: rp.gen > g0 and rp.busy is None and rp.last and rp.last["result"].summary.get("om"), 30), \
        (rp.last and (rp.last["result"].summary, rp.last["result"].warnings))
    rp.panel().set_texts({"om": MP.OM_CHOICES[0]})
    pump(lambda: rp.busy is None, 30)
    app.segment.select("Flake")
    _upd(root)
    dlg = fp.raman_overlay()
    dlg.remove()
    assert not fp.d["raman_maps"] and not any(r.get("raman_map") for r in fp.canvas.photos)
    dlg.destroy()
    fp.setup_var.set(OM.DEFAULT_SETUP)
    fp.setup_changed()
    fp.dirty = False
    shutil.rmtree(tmp, ignore_errors=True)


MP_NAME = "Raman mapping（分布圖）"


def RO_current(fp):
    from .gui.flake_raman_ui import current
    return current(fp)


V0730 = {"SdH 量子振盪（FFT、有效質量）", "弱局域化 / 反弱局域化（HLN）", "兩種載子擬合（ρxx + ρxy）", "Hc2 異向性（⊥ 與 ∥）",
         "依製程步驟比較（同一片）"}


def _check_v0730():
    """v0.73：量子傳輸 —— SdH 的頻率和有效質量、HLN 的 α 和 lφ、兩種載子的 n、μ 都回到合成資料的真值。"""
    import numpy as np
    import pandas as pd

    from .core import quantum as Q
    from .runner import run
    folder = TMP.mkdtemp(prefix="magic_quantum_")
    try:
        def dat(name, df):
            fp = os.path.join(folder, name)
            with open(fp, "w", encoding="latin-1", newline="") as f:
                f.write("[Header]\nTITLE,synthetic\n[Data]\n")
                df.to_csv(f, index=False)
            return fp
        B = np.linspace(-9, 9, 3001)
        ab = np.abs(B) + 1e-9
        frames = [pd.DataFrame({"Temperature (K)": t, "Magnetic Field (Oe)": B * 1e4,
                                "Bridge 1 Resistance (Ohms)": 100 + 5 * B ** 2 + 2 * Q.lk_factor(t, 0.05, ab)
                                * np.exp(-1.5 / ab) * np.cos(2 * np.pi * 30 / ab)}) for t in (2, 5, 10, 15)]
        _, res = run("PPMS", "SdH 量子振盪（FFT、有效質量）", [dat("sdh.dat", pd.concat(frames))], bwin="2, 9")
        card = {k: v for k, v, *_ in res.card}
        f0 = float(card["F"].split()[0])
        m = float(card["m*"].split()[0])
        assert abs(f0 - 30) < 1.5 and abs(m - 0.05) < 0.012, res.text
        b = np.linspace(-0.4, 0.4, 401)
        wl = dat("wl.dat", pd.DataFrame({"Magnetic Field (Oe)": b * 1e4,
                                         "Bridge 1 Resistance (Ohms)": 2 / (1e-3 + Q.hln(b, -0.5, 0.02))}))
        _, res = run("PPMS", "弱局域化 / 反弱局域化（HLN）", [wl], w_um=2, l_um=4, bmax=0.4)
        row = res.summary["rows"][0]
        assert abs(row["α"] + 0.5) < 0.02 and abs(row["Bφ (T)"] - 0.02) < 0.001, res.text
        bb = np.linspace(-9, 9, 361)
        rxx, rxy = Q.two_band(np.abs(bb), -2e12, 2000.0, 5e11, 20000.0)
        tb = dat("tb.dat", pd.DataFrame({"Magnetic Field (Oe)": bb * 1e4, "Bridge 1 Resistance (Ohms)": rxx * 2,
                                         "Bridge 2 Resistance (Ohms)": np.sign(bb) * rxy}))
        _, res = run("PPMS", "兩種載子擬合（ρxx + ρxy）", [tb], w_um=2, l_um=4)
        r = res.summary["rows"][0]
        assert abs(r["n1 (cm⁻²)"] / -2e12 - 1) < 0.05 and abs(r["μ2 (cm²/Vs)"] / 2e4 - 1) < 0.05, res.text
        # Hc2 異向性：⊥ 的 ξ(0) = 10 nm、∥ 的薄膜厚度 d = 5 nm
        from .core.transport import PHI0
        a_t = PHI0 / (2 * np.pi * 1e-16)
        sc = np.sqrt(12) * PHI0 / (2 * np.pi * 1e-8 * 5e-9)
        tt = np.linspace(1.8, 9, 400)

        def rt(kind):
            hs = np.linspace(0.3, 2.0, 6) if kind == "perp" else np.linspace(3, 16, 6)
            return pd.concat([pd.DataFrame({"Temperature (K)": tt, "Magnetic Field (Oe)": h * 1e4,
                                            "Bridge 1 Resistance (Ohms)": 50 / (1 + np.exp(-(tt - 7 * (
                                                1 - (h / a_t if kind == "perp" else h ** 2 / sc ** 2))) / 0.03))})
                              for h in hs])
        _, res = run("PPMS", "Hc2 異向性（⊥ 與 ∥）", [dat("S1_perp.dat", rt("perp")), dat("S1_para.dat", rt("para"))])
        hc = {k: v for k, v, *_ in res.card}
        dn = float(hc["d"].split()[0])
        assert abs(res.summary["perp_xi_nm"] - 10) < 0.5 and abs(dn - 5) < 0.4 and float(hc["γ"]) > 1, res.text
        # Raman 依製程步驟：檔名順序亂的，照 轉移 → 退火 → 蝕刻 排
        xr = np.arange(1100.0, 3000.0, 1.05)

        def spec(name, g, d2):
            lor = lambda x0, w, a: a * (w / 2) ** 2 / ((xr - x0) ** 2 + (w / 2) ** 2)  # noqa: E731
            y = 1800 + 0.05 * (xr - 1100) + lor(g, 14, 300) + lor(d2, 30, 900)
            fp = os.path.join(folder, name)
            with open(fp, "w", encoding="utf-8") as f:
                f.write("Raman shift (cm-1) Intensity\n" + "\n".join(f"{a:.3f} {b:.3f}" for a, b in zip(xr, y)) + "\n")
            return fp
        _, res = run("Raman", "依製程步驟比較（同一片）", [spec("901_etch.txt", 1590, 2690), spec("901_transfer.txt", 1582, 2678),
                                                       spec("901_anneal.txt", 1586, 2682)])
        assert res.summary["steps"] == ["轉移後", "退火後", "蝕刻後"], res.summary
        assert dict((k, v) for k, v, *_ in res.card)["ΔG"].startswith("+8"), res.card
        return (f"SdH F {f0:.3g} T、m* {m:.3g}；HLN α {row['α']:.3g}、lφ {row['lφ (nm)']:.3g} nm；兩種載子 n1 {r['n1 (cm⁻²)']:.2g}；"
                f"Hc2 異向性 d {dn:.3g} nm、γ {hc['γ']}；Raman 步驟順序 {'→'.join(res.summary['steps'])}")
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def _check_v0200():
    """v0.20：實際樣品（疊層、光阻還在）每個算法都回到同一個真值；吃穿提示；marker 高度會變。"""
    from .etching.model import EtchInput, compute
    base = dict(sample_kind="stack", steps="45", bot_before="59.1", top_before="33.8", marker_before="50",
                bot_out="45.0", tot_out="78.8", marker_out="63.6", ph_before="351.5", pm_before="349.5",
                ph_after="329.7", pm_after="300.0", r_sio2_ref="0.30, 0.31, 0.2967", r_resist_ref="1.1")
    r = compute(EtchInput(**base))
    ds = [b.d for b in r.stack.blocks if b.ok]
    assert len(ds) == 6 and max(abs(d - 27.7) for d in ds) < 0.1, ds
    assert r.stack.primary.key == "R1b" and abs(r.r_mat - 27.7 / 45) < 1e-9
    assert any("再 51 s" in s for s in r.stack.timing), r.stack.timing
    r2 = compute(EtchInput(**{**base, "marker_mode": "delta", "marker_delta": "-3"}))
    assert abs(r2.d_mat - 30.7) < 1e-9
    return f"疊層 6 種算法都是 27.7 nm（{r.r_mat:.3f} nm/s）；marker 變矮 3 nm → {r2.d_mat:.1f} nm"


def _gui_v0250(app, root, pump):
    """v0.25.0：PPMS 自訂公式擬合（result.json）、Raman 處理流程（步驟列、存檔 / 讀檔）、AFM 處理紀錄（整批）、
    Etching 配方速率總表（點格子 → 管制圖）、Flake 自動對位（各倍率一鍵、精修、帶入座標、全部照片找避開）、步驟動畫。"""
    import glob
    import json as _json
    import tempfile

    import numpy as np
    from .testdata import afm_flake, flake_multiscale
    tmp = TMP.mkdtemp(prefix="magic_v0250_")
    # ---- PPMS：自訂公式擬合
    page = app.pages["PPMS"]
    app.segment.select("PPMS")
    _upd(root)
    page.features.select("自訂公式擬合")
    page.select_analysis("自訂公式擬合")
    kids = page.data.tree.get_children()
    page.data.tree.selection_set([i for i in kids if "300K" in i] or kids[:1])
    page.panel().set_texts({"formula": "a + b*T", "var": "T", "pars": "a = 1; b = 0.01 [0, 10]",
                            "fit_range": "150, 300", "preset": "自己打公式（下面的「公式」）"})
    assert pump(lambda: page.busy is None and page.last is not None and page.last["analysis"].name == "自訂公式擬合"
                and page.last["params"].get("formula") == "a + b*T", 30), "自訂公式擬合沒有畫出來"
    res = page.last["result"]
    assert res.summary["公式"] == "a + b*T" and res.summary["rows"] and "σ b" in res.summary["rows"][0], res.summary
    out_root0 = app.settings.get("output_root")
    app.settings["output_root"] = os.path.join(tmp, "out")
    page.export()
    app.settings["output_root"] = out_root0
    outs = glob.glob(os.path.join(tmp, "out", "PPMS", "*", "result.json"))
    assert outs, "自訂公式擬合匯出沒有 result.json"
    rec = _json.load(open(outs[0], encoding="utf-8"))
    assert rec["params"]["formula"] == "a + b*T" and "a + b*T" in _json.dumps(rec, ensure_ascii=False), \
        "result.json 要有公式和參數設定"
    _LAYOUT_EXTRA.extend(_layout_audit(page.mid, "PPMS 自訂公式擬合（參數欄）"))
    # ---- Raman：處理流程（步驟列、點一格跳到設定、存檔 / 讀檔）
    rp = app.pages["Raman"]
    app.segment.select("Raman")
    _upd(root)
    rp.features.select("石墨烯 G / 2D 峰")
    rp.select_analysis("石墨烯 G / 2D 峰")
    _upd(root)
    assert rp.flow is not None and rp.flow.winfo_ismapped(), "Raman 參數上方要看得到處理流程"
    st = rp.flow.refresh_steps()
    assert [n for _, n, _, _ in st] == ["去宇宙射線", "Si 校正", "平滑", "背景", "擬合"], st
    w = rp.flow.jump("平滑")
    _upd(root)
    assert w is not None and w.winfo_ismapped(), "點「平滑」要展開進階設定、看得到那一格"
    rp.panel().set_texts({"smooth": "9", "despike": True})
    _upd(root)
    assert "9 點" in rp.flow.text and "去宇宙射線（開）" in rp.flow.text, rp.flow.text
    path = rp.save_flow(os.path.join(tmp, "我的流程"))
    assert path and os.path.isfile(path) and path.endswith(".magicflow.json")
    rp.panel().set_texts({"smooth": "0", "despike": False})
    assert rp.load_flow(path) is not None
    assert rp.panel().texts()["smooth"] == "9" and rp.panel().texts()["despike"] in (True, "True", 1), rp.panel().texts()
    _LAYOUT_EXTRA.extend(_layout_audit(rp.mid, "Raman 處理流程（步驟列）"))
    for b in (rp.flow.save_b, rp.flow.load_b):
        assert b.winfo_ismapped(), "「⇩ 存流程…」「⇱ 讀流程…」要看得到"
    # ---- AFM：處理紀錄 → 套到整批
    d = os.path.join(tmp, "afm")
    files = [afm_flake(os.path.join(d, f"s{k}"), h=h, n=96, seed=60 + k) for k, h in enumerate((10.0, 25.0))]
    import shutil
    flat = os.path.join(tmp, "afm_flat")
    os.makedirs(flat, exist_ok=True)
    for k, f in enumerate(files):                        # 檔名照 Park 的格式（樣品_日期_通道_方向_編號）
        shutil.copy(f, os.path.join(flat, f"90{k}_261014_Z_Height_Forward_001.tiff"))
    ap = app.pages["AFM"]
    app.segment.select("AFM")
    _upd(root)
    ap.set_folder(flat, select=os.path.join(flat, "900_261014_Z_Height_Forward_001.tiff"))
    assert pump(lambda: ap.img is not None and ap.z is not None, 20), "AFM 檔沒有打開"
    dlg = ap.open_recipe()
    _upd(root)
    _audit_window(dlg, "AFM 處理紀錄", root)
    dlg.mode.set("hist")
    rec0 = dlg.refresh()
    assert rec0["measure"]["mode"] == "hist" and len(dlg.chips) == 3
    rp_path = dlg.save(os.path.join(tmp, "flake 台階"))
    assert rp_path and rp_path.endswith(".afmrecipe.json")
    assert dlg.load(rp_path) is not None and dlg.apply_btn.instate(["!disabled"])
    dlg.pick_folder(flat)
    got = {}
    assert dlg.run(on_done=lambda rows, out: got.update(rows=rows, out=out))
    assert pump(lambda: "rows" in got, 60), "處理紀錄套到整批沒有做完"
    hs = sorted(v for r in got["rows"] for k, v in r.items() if k.startswith("台階") and v == v)
    assert len(hs) == 2 and abs(hs[0] - 10) < 2 and abs(hs[1] - 25) < 2, got["rows"]
    assert os.path.isfile(os.path.join(got["out"], "summary.csv"))
    _upd(root)
    assert len(dlg.tree.get_children()) == 2 and "平均" in dlg.sum_lab.cget("text")
    dlg.destroy()
    # ---- Etching：配方速率總表
    ep = app.pages["Etching"]
    app.segment.select("Etching")
    _upd(root)
    win = ep.data.show_rates()
    assert pump(lambda: bool(win.t["rows"]), 15), "配方速率總表沒有內容"
    _audit_window(win, "Etching 配方速率總表", root)
    r0 = win.t["rows"][0]
    c0 = next(c for c in win.t["cols"] if (r0, c) in win.t["cells"])
    cell = win.show_cell(r0, c0)
    _upd(root)
    assert cell is not None and len(win.hist.get_children()) == cell["n"] and win.go_btn.instate(["!disabled"])
    assert win.open_control(), "→ 在 Etching 頁看管制圖"
    assert pump(lambda: ep.current is not None and ep.current.name == "管制圖（製程穩定度）", 5)
    assert set(ep.data.tree.selection()) == {str(i) for i in cell["ids"]}
    path = win.export_csv(os.path.join(tmp, "rates.csv"))
    assert path and os.path.isfile(path)
    win.destroy()
    # ---- Flake：各倍率一鍵自動對位、精修、帶入座標、全部照片找避開、步驟動畫
    sc = flake_multiscale(os.path.join(tmp, "ms"))
    app.segment.select("Flake")
    _upd(root)
    fp = app.pages["Flake"]
    fp.new_design(ask=False)
    fp.load_template(sc["template"])
    from .layout import project as _PJ
    fp.set_sample_pos(*_PJ.template_center(fp.d, fp.tpl))     # 不平移：設計圖座標 = 合成照片的真值座標
    assert np.allclose(_PJ.template_offset(fp.d, fp.tpl), 0, atol=1e-3)
    fp.show_step(1)
    _upd(root)
    for k in range(5):                                   # 每一步的動畫都畫得出來、每格夠快
        fp.show_step(k)
        _upd(root)
        f0 = fp.demos[k].frames
        fp.demos[k].play()
        assert pump(lambda: not fp.demos[k].playing, 8), f"第 {k + 1} 步的動畫沒有播完"
        assert fp.demos[k].frames - f0 >= 5 and fp.demos[k].slowest < 0.1 * perf_factor(), \
            (k, fp.demos[k].frames - f0, fp.demos[k].slowest)
    fp.show_step(1)
    _upd(root)
    assert fp.auto_btn.winfo_ismapped() and fp.auto_all_btn.winfo_ismapped(), "⊛ 自動對位要在第 2 步看得到"
    fp.add_photos(sc["photos"])
    assert pump(lambda: len(fp.d["photos"]) == len(sc["photos"]), 20), "照片沒有開好"
    got = {}
    assert fp.auto_align_all(on_done=lambda ok: got.update(all=ok))
    assert pump(lambda: "all" in got, 180 * perf_factor()), "全部照片一鍵對位沒有做完"
    assert got["all"], fp.auto_lab.cget("text")
    for ph, truth, s in zip(fp.d["photos"], sc["affines"], sc["scales"]):
        assert ph.get("affine"), f"{ph['name']} 沒有對好：{fp.auto_lab.cget('text')}"
        A, Tm = np.asarray(ph["affine"], float), np.asarray(truth, float)
        W, H = ph["size"]
        pts = np.array([[0, 0], [W, 0], [W, H], [0, H], [W / 2, H / 2]], float)
        err = np.max(np.linalg.norm(pts @ A[:, :2].T + A[:, 2] - (pts @ Tm[:, :2].T + Tm[:, 2]), axis=1))
        assert err < max(2.0 * s, 0.6), f"{ph['name']}：自動對位誤差 {err:.2f} µm（{s} µm/pixel）"
        assert all(p.get("px") and p.get("um") for p in ph["points"][:3]), "三個對位點要自動填好"
    _upd(root)
    assert "張照片對好了" in fp.auto_lab.cget("text"), fp.auto_lab.cget("text")
    assert [r["id"] for r in fp.canvas.photos[-1:]] and fp.photo_tree.get_children(), "右邊要有照片清單"
    # 不在對位那一步時，倍率最高的照片疊在最上面（拉近看得到細節）
    fp.show_step(2)
    _upd(root)
    tops = [r for r in fp.canvas.photos if r.get("aligned")]
    um_px = [r["aff"].info()["um_per_px_x"] / r["scale"] for r in tops]     # 原尺寸的 µm/pixel（縮小版要換回來）
    assert tops and um_px[-1] == min(um_px), um_px
    fp.show_step(1)
    fp.pick_photo(1)
    got.clear()
    assert fp.auto_refine(on_done=lambda ok: got.update(ref=ok))
    assert pump(lambda: "ref" in got, 60) and got["ref"], fp.auto_lab.cget("text")
    assert "marker" in fp.auto_lab.cget("text") and "µm" in fp.auto_lab.cget("text")
    ph = fp.photo()
    um = fp.auto.predict_um(ph, ph["points"][0]["px"])
    assert um is not None and np.hypot(um[0] - ph["points"][0]["um"][0], um[1] - ph["points"][0]["um"][1]) < 1e-3, \
        "點照片上的 marker 要自動帶入設計圖上那個 marker 的座標"
    _LAYOUT_EXTRA.extend(_layout_audit(fp.panels[1], "Flake 對位（自動對位）"))
    fp.show_step(2)
    n0 = sum(1 for f in fp.d["flakes"] if f.get("role") == "other")
    got.clear()
    assert fp.auto_others_all(on_done=lambda added: got.update(obs=added))
    assert pump(lambda: "obs" in got, 120 * perf_factor()), "全部照片找要避開的東西沒有做完"
    assert len(got["obs"]) >= 3 and sum(1 for f in fp.d["flakes"] if f.get("role") == "other") > n0
    _LAYOUT_EXTRA.extend(_layout_audit(fp.frame, "Flake（照片清單、動畫）"))
    _gui_v0260_flake(app, root, pump, fp, sc)
    fp.new_design(ask=False)


def _gui_v0260_flake(app, root, pump, fp, sc):
    """v0.26：marker 誤差箭頭（清單、選、排除、Delete、拖曳修正、復原、放大倍數）；
    要避開的東西分級（目標 flake → 必須 / 盡量 / 不用、門檻、手動指定、建議路線只繞開要避開的、刪除不用避開的）。"""
    import math as _m
    import types

    import numpy as np
    from .layout import obstacles as OB
    E = types.SimpleNamespace
    # ---- marker 誤差箭頭
    fp.show_step(1)
    fp.pick_photo(0)
    _upd(root)
    mk = fp.mk
    ph = fp.photo()
    pairs = mk.pairs(ph)
    assert mk.photo() is ph and len(pairs) >= 9, (len(pairs), {k: v for k, v in (ph.get("auto") or {}).items() if k != "pairs"})
    assert len(mk.tree.get_children()) == len(pairs), "清單要列出每個 marker"
    assert "RMS" in mk.sum_lab.cget("text"), mk.sum_lab.cget("text")
    fp.canvas.redraw()
    cv = fp.canvas.cv
    assert cv.find_withtag("mkerr"), "對位這一步要畫 marker 誤差箭頭"
    mk.gain_var.set("×50")
    mk._gain_changed()
    fp.canvas.redraw()
    txt = [cv.itemcget(i, "text") for i in cv.find_withtag("mkerr") if cv.type(i) == "text"]
    assert any("×50" in t for t in txt), txt
    mk.gain_var.set("自動")
    mk._gain_changed()
    mk.tree.selection_set("0")
    _upd(root)
    assert mk.sel == 0, "點清單的一列要選那個 marker"
    n0 = ph["auto"]["n"]
    assert mk.toggle()
    ph = fp.photo()
    assert ph["auto"]["pairs"][0]["on"] is False and ph["auto"]["n"] == n0 - 1 and ph["auto"].get("edited")
    assert mk.tree.set("0", "use") == "—"
    fp.undo()
    _upd(root)
    assert fp.photo()["auto"]["pairs"][0]["on"] is True and fp.photo()["auto"]["n"] == n0, "排除要可以復原"
    mk.tree.selection_set("1")
    _upd(root)
    assert mk.sel == 1
    fp.delete_selected()                                 # Delete：選的是 marker → 排除
    assert fp.photo()["auto"]["pairs"][1]["on"] is False
    assert mk.all_on() and all(p["on"] for p in fp.photo()["auto"]["pairs"])
    # 拖紫色十字（量到的中心）3 個照片 pixel → 放開後重新擬合
    mk.tree.selection_set("2")                           # 點清單的第 3 列
    _upd(root)
    assert mk.sel == 2
    mk.look()
    _upd(root)
    fp.canvas.redraw()
    ph = fp.photo()
    fit = mk.fit(ph)
    c, r = ph["auto"]["pairs"][2]["um"], fit["res"][2]
    m = (c[0] + r[0], c[1] + r[1])
    u, v = fp.canvas.w2s(*m)
    px0 = list(ph["auto"]["pairs"][2]["px"])
    um_px = mk.um_per_px(ph)
    fp._click(E(x=u, y=v, state=0), *fp.canvas.s2w(u, v))
    assert mk.drag is not None and mk.drag["kind"] == "meas", mk.drag
    w = m
    for k in (1, 2, 3):
        w = (m[0] + 3 * um_px * k / 3, m[1])
        uu, vv = fp.canvas.w2s(*w)
        fp._drag(E(x=uu, y=vv, state=0), *w)
    fp._release(E(x=uu, y=vv, state=0), *w)
    px1 = fp.photo()["auto"]["pairs"][2]["px"]
    assert mk.drag is None and abs(_m.hypot(px1[0] - px0[0], px1[1] - px0[1]) - 3.0) < 0.6, (px0, px1)
    assert fp.photo()["auto"].get("edited")
    fp.undo()
    _upd(root)
    assert fp.photo()["auto"]["pairs"][2]["px"] == px0, "拖曳修正要可以復原"
    _LAYOUT_EXTRA.extend(_layout_audit(fp.panels[1], "Flake 對位（marker 誤差清單）"))
    # ---- 要避開的東西分級
    fp.show_step(2)
    _upd(root)
    assert sum(1 for f in fp.d["flakes"] if f.get("role") == "other") >= 3
    fc = sc["flake_center"]
    t = np.linspace(0, 2 * np.pi, 40, endpoint=False)
    fp.add_flake(np.c_[fc[0] + 16 * np.cos(t), fc[1] + 16 * np.sin(t)], name="graphene", role="target")
    fp._fill_flakes()
    fp.changed()
    _upd(root)
    grades, count = fp.av.grades()
    assert count["must"] and count["soft"] and count["ignore"], count
    assert "必須避開" in fp.av.sum_lab.cget("text"), fp.av.sum_lab.cget("text")
    assert any(fp.flake_tree.set(i, "role").startswith("外面·") for i in fp.flake_tree.get_children())
    ctx = fp.route_context()
    assert len(ctx["others"]) == count["must"], "建議路線只用必須避開的當障礙（盡量避開的當 soft）"
    n_ign = count["ignore"]
    fp.av.vars["max_dist"].set("1000")
    assert fp.av.set_param("max_dist")
    assert fp.av.grades()[1]["ignore"] < n_ign, "門檻改大：遠的也要避開"
    assert fp.av.set_param("max_dist", 120)
    f0 = next(f for f in fp.d["flakes"] if f.get("role") == "other" and fp.av.level(f) == "ignore")
    fp.sel = ("flake", f0["id"])
    fp.fill_props()
    _upd(root)
    assert fp.avoid_cb.winfo_ismapped(), "外面的 flake 的屬性要可以手動改分級"
    fp.avoid_cb.set(OB.CHOICES["must"])
    fp.avoid_cb.event_generate("<<ComboboxSelected>>")
    _upd(root)
    assert f0.get("avoid") == "must" and fp.av.level(f0) == "must"
    _LAYOUT_EXTRA.extend(_layout_audit(fp.frame, "Flake 外面的 flake（手動分級）"))
    fp.sel = None
    fp.fill_props()
    fp.av.show_var.set(False)
    fp.av._show_changed()
    fp.canvas.redraw()
    fp.av.show_var.set(True)
    fp.av._show_changed()
    n_before = len(fp.d["flakes"])
    k = fp.av.delete_ignored()
    assert k > 0 and len(fp.d["flakes"]) == n_before - k
    fp.undo()
    _upd(root)
    assert len(fp.d["flakes"]) == n_before, "刪除不用避開的要可以復原"
    _LAYOUT_EXTRA.extend(_layout_audit(fp.panels[2], "Flake 描 flake（要避開的分級）"))
    _gui_v0270_flake(app, root, pump, fp, sc)


def _gui_v0270_flake(app, root, pump, fp, sc):
    """v0.27：離群 marker（自動標灰 → 確認 / 加回來）、很薄的降一級（OM 對比、估外面的厚度）、繞線預覽的盡量避開。"""
    import numpy as np
    from .gui.flake_dialogs import RoutePreview
    # ---- 離群的 marker
    fp.show_step(1)
    fp.pick_photo(0)
    _upd(root)
    mk = fp.mk
    ph = fp.photo()
    pairs = mk.pairs(ph)
    assert len(pairs) >= 9 and not mk.pending(ph), "合成照片的 marker 很準：對位後不應該有離群的"
    um_px = mk.um_per_px(ph)
    pairs[4]["px"] = [pairs[4]["px"][0] + 8.0, pairs[4]["px"][1]]          # 量錯 8 個 pixel
    mk.k_var.set("3×")
    assert mk.find_outliers() >= 1 and 4 in mk.pending(), [p.get("auto_off") for p in pairs]
    _upd(root)
    assert mk.pend.winfo_ismapped() and "#5" in mk.pend_lab.cget("text"), mk.pend_lab.cget("text")
    assert mk.tree.set("4", "use") == "待確認"
    assert fp.photo()["auto"]["rms"] < 2 * um_px, "排除後重新擬合，誤差要變小"
    _LAYOUT_EXTRA.extend(_layout_audit(fp.panels[1], "Flake 對位（離群的 marker 確認列）"))
    assert mk.restore() and not mk.pending() and fp.photo()["auto"]["pairs"][4]["on"]
    _upd(root)
    assert not mk.pend.winfo_ismapped()
    assert mk.find_outliers() >= 1 and mk.confirm() >= 1
    assert not mk.pending() and fp.photo()["auto"]["pairs"][4]["on"] is False, "確認後就是排除（不用再確認）"
    # ---- 很薄的降一級：找避開物時已經量了 OM 對比；按「◐ 估外面的厚度」重新量
    fp.show_step(2)
    _upd(root)
    others = [f for f in fp.d["flakes"] if f.get("role") == "other"]
    assert others and sum(1 for f in others if f.get("om_C")) >= len(others) // 2, "找避開物時要順便量 OM 對比"
    got = {}
    assert fp.av.measure_all(on_done=lambda out: got.update(out=out))
    assert pump(lambda: "out" in got, 60 * perf_factor()), "估外面的厚度沒有做完"
    vals = list(got["out"].values())
    assert vals and sum(1 for v in vals if v[0] is not None) >= len(vals) // 2, vals[:5]
    assert fp.av.set_param("thin_contrast", 100)                # 對比 < 100 %：量得到對比的都算很薄 → 降一級
    g, n1 = fp.av.grades()
    assert any(v.get("thin") for v in g.values()), "很薄的要標出來"
    assert all(v["level"] != "must" or v["manual"] or not v.get("thin") for v in g.values()), "很薄的不能還是必須避開"
    assert "很薄" in fp.av.sum_lab.cget("text"), fp.av.sum_lab.cget("text")
    fp.av.thin_var.set(False)
    fp.av._thin_changed()
    assert all("降一級" not in v["why"] for v in fp.av.grades()[0].values()), "關掉「很薄的降一級」就不降"
    fp.av.thin_var.set(True)
    fp.av._thin_changed()
    assert fp.av.set_param("thin_contrast", 8)
    _LAYOUT_EXTRA.extend(_layout_audit(fp.panels[2], "Flake 描 flake（很薄的降一級）"))
    # ---- 繞線預覽：盡量避開（橘）的範圍、哪一條壓過去
    t = np.linspace(0, 2 * np.pi, 24, endpoint=False)
    soft = [np.c_[5100 + 4 * np.cos(t), 5000 + 4 * np.sin(t)], np.c_[5100 + 4 * np.cos(t), 5040 + 4 * np.sin(t)]]
    route = np.array([[5000, 4998], [5200, 4998], [5200, 5002], [5000, 5002]], float)
    res = {"routes": {"k1": {"poly": route, "pts": [[5000, 5000], [5200, 5000]], "tip": "T1", "length": 200.0,
                             "turns": [0.0], "clear": (float("inf"), None)}},
           "failed": [], "params": {"flake_margin": 5.0}, "keepout": []}
    ctx = {"order": ["k1"], "names": {"k1": "A1"}, "template": [], "stack": [], "target": None, "others": [],
           "contacts": [], "segs": {}, "soft_others": soft, "ignored": [np.c_[5300 + 2 * np.cos(t), 5000 + 2 * np.sin(t)]]}
    pv = RoutePreview(fp, res, ctx)
    _upd(root)
    row = pv.tree.get_children()[0]
    assert pv.tree.set(row, "soft") == "壓過 橘1", pv.tree.set(row, "soft")
    assert "不得不壓過去" in pv.msg.cget("text") and "不用避開 1" in pv.msg.cget("text"), pv.msg.cget("text")
    assert pv.soft_hits == [0]
    _audit_window(pv, "建議路線預覽（盡量避開）", root)
    pv.destroy()


def _gui_v0270(app, root, pump):
    """v0.27：AFM 3D 高度（畫出來、拖曳旋轉夠快、視角、自動找台階、平面統計、讀高度、兩點高度差、存圖、存旋轉 GIF）。"""
    import tempfile
    import types

    import numpy as np
    from .afm import render3d as R
    from .testdata import afm_flake
    tmp = TMP.mkdtemp(prefix="magic_v0270_")
    p = afm_flake(os.path.join(tmp, "afm"), h=20.0, n=128, seed=71)
    ap = app.pages["AFM"]
    app.segment.select("AFM")
    _upd(root)
    ap.set_folder(os.path.dirname(p), select=p)
    assert pump(lambda: ap.img is not None and ap.z is not None
                and os.path.basename(ap.img.path) == os.path.basename(p), 20), "AFM 檔沒有打開"
    w = ap.open_3d()
    assert w is not None and pump(lambda: w.full_done >= 1, 20 * perf_factor()), "3D 高度沒有畫出來"
    arr = np.asarray(w.res["img"])
    assert np.any(arr != 255, axis=2).mean() > 0.15, "3D 圖是空的"
    # 拖曳旋轉：快速版每一格要夠快
    E = types.SimpleNamespace
    cw, ch = w._size()
    az0 = w.az
    w._press(E(x=cw // 2, y=ch // 2, state=0))
    for k in range(1, 9):
        w._move(E(x=cw // 2 + 12 * k, y=ch // 2 - 4 * k, state=0))
        w._fast_now()
    w._release(E(x=cw // 2 + 96, y=ch // 2 - 32, state=0))
    assert w.frames >= 8 and w.slowest < 0.1 * perf_factor(), (w.frames, w.slowest)
    assert abs(w.az - (az0 - 48.0) % 360.0) < 1e-6, (az0, w.az)
    n_full = w.full_done
    assert pump(lambda: w.full_done > n_full, 20 * perf_factor()), "放開後要畫完整的"
    # 自動找台階、平面統計
    st = w.auto_plane()
    assert st is not None and abs(st["step"] - 20.0) < 2.0, st
    assert w.plane_var.get() and "台階高度" in w.stats_lab.cget("text")
    ps = w.plane_stats()
    assert 0.1 < ps["frac"] < 0.4 and ps["volume"] > 0
    # 正上方看：點 flake 中間、點基板 → 高度差約 20 nm
    w.set_view("正上方")
    n_full = w.full_done
    assert pump(lambda: w.full_done > n_full, 20 * perf_factor())
    vw = w.res["view"]
    sc = w.scene

    def scr(r, c):
        x, y = R._xy(sc, np.array(float(r)), np.array(float(c)))
        u, v, _ = vw.to_screen(np.array([float(x), float(y), float(vw.world_z(sc.z[r, c]))]))
        return int(round(float(u))), int(round(float(v)))
    w.clear_marks()
    a = w.pick_at(*scr(int(sc.H * 0.12), int(sc.W * 0.12)))
    n_full = w.full_done
    b = w.pick_at(*scr(int(sc.H * 0.47), int(sc.W * 0.54)))
    assert a is not None and b is not None, (a, b)
    tp = w.two_point()
    assert tp and abs(tp["dz"] - 20.0) < 3.0, tp
    assert "高度差" in w.pick_lab.cget("text")
    assert pump(lambda: w.full_done > n_full, 20 * perf_factor())
    _audit_window(w, "AFM：3D 高度（平面、兩點）", root)
    # 存圖、存旋轉 GIF
    got = {}
    w.save_png(os.path.join(tmp, "3d.png"), on_done=lambda r: got.update(png=r))
    w.save_gif(os.path.join(tmp, "3d.gif"), on_done=lambda r: got.update(gif=r), frames=6, width=200)
    assert pump(lambda: "png" in got and "gif" in got, 60 * perf_factor()), "存圖 / GIF 沒有做完"
    from PIL import Image
    with Image.open(got["png"]) as im:
        assert im.size[0] >= 2 * cw - 2, im.size
    with Image.open(got["gif"]) as im:
        assert im.n_frames == 6
    w.destroy()


def _gui_v0290(app, root, pump):
    """v0.29：3D 剖面線（在表面拉一條線 → 右邊畫高度、存 CSV）、框範圍（自動找台階只算框裡）、
    AFM 頁的存圖預覽小視窗（處理後 / 原始 / 對比、只存影像；預覽寫的大小 = 存出來的大小）。"""
    import csv as _csv
    import tempfile
    import types

    import numpy as np
    from PIL import Image
    from .afm import render3d as R
    from .core import rawview as RV
    from .gui.save_fig import AfmSaveDialog
    from .testdata import afm_flake
    tmp = TMP.mkdtemp(prefix="magic_v0290_")
    p = afm_flake(os.path.join(tmp, "afm"), h=20.0, n=128, seed=72)
    ap = app.pages["AFM"]
    app.segment.select("AFM")
    _upd(root)
    ap.set_folder(os.path.dirname(p), select=p)
    assert pump(lambda: ap.img is not None and ap.z is not None
                and os.path.basename(ap.img.path) == os.path.basename(p), 20), "AFM 檔沒有打開"
    w = ap.open_3d()
    assert w is not None and pump(lambda: w.full_done >= 1, 20 * perf_factor()), "3D 高度沒有畫出來"
    w.set_view("正上方")
    n_full = w.full_done
    assert pump(lambda: w.full_done > n_full, 20 * perf_factor())
    sc = w.scene
    E = types.SimpleNamespace

    def scr(fr, fc):                                      # 用現在畫面上那張圖的視角（排版檢查會改視窗大小）
        vw = w.res["view"]
        r, c = int(sc.H * fr), int(sc.W * fc)
        x, y = R._xy(sc, np.array(float(r)), np.array(float(c)))
        u, v, _ = vw.to_screen(np.array([float(x), float(y), float(vw.world_z(sc.z[r, c]))]))
        return int(round(float(u))), int(round(float(v)))

    def settle():
        """等畫面上的圖是現在視窗大小的完整版（排版檢查縮放視窗後，滑鼠的位置才對得上）。"""
        def ok():
            if w._inflight or w._full_job is not None or w._fast_job is not None or w.res is None:
                return False
            cw, ch = w._size()
            return (w.res["view"].w, w.res["view"].h) == (int(max(16, cw)), int(max(16, ch)))
        for _ in range(3):
            _upd(root)
            if pump(ok, 20 * perf_factor()):
                return
            w.request(full=True)
        raise AssertionError("3D 圖沒有畫成現在的視窗大小")
    settle()

    def drag(a, b):
        w._press(E(x=a[0], y=a[1], state=0))
        for k in range(1, 7):
            w._move(E(x=a[0] + (b[0] - a[0]) * k // 6, y=a[1] + (b[1] - a[1]) * k // 6, state=0))
        w._release(E(x=b[0], y=b[1], state=0))

    # 剖面線：從基板拉到 flake 上 → 右邊的高度圖、高低差約 20 nm；只重畫線很快
    w.set_tool("line")
    az0, el0 = w.az, w.el
    drag(scr(0.47, 0.12), scr(0.47, 0.55))
    assert (w.az, w.el) == (az0, el0), "剖面線工具拉線時不能旋轉"
    assert w.line is not None and w.prof is not None, "拉完要有剖面線"
    d, h = w.prof
    dz = float(np.median(h[-8:]) - np.median(h[:8]))
    assert abs(dz - 20.0) < 3.0, dz
    assert d[-1] > 4.0 and "高度差" in w.prof_lab.cget("text"), (d[-1], w.prof_lab.cget("text"))
    assert len(w.pline.get_xdata()) == len(d)
    t0 = time.perf_counter()
    for _ in range(5):
        w._overlay_now()
    per = (time.perf_counter() - t0) / 5
    assert per < 0.1 * perf_factor(), f"只重畫剖面線一次要 {per * 1000:.0f} ms"
    fp = w.save_profile(os.path.join(tmp, "剖面.csv"))
    with open(fp, encoding="utf-8") as f:
        rows = [r for r in _csv.reader(f) if r and not r[0].startswith("#")]
    assert rows[0][0] == "distance_um" and len(rows) == len(d) + 1, rows[:2]
    _audit_window(w, "AFM：3D 高度（剖面線）", root)
    w.clear_line()
    assert w.line is None and w.prof is None
    settle()
    # 框範圍：框一塊（基板 + flake）→ 自動找台階只算框裡
    w.set_tool("box")
    drag(scr(0.15, 0.16), scr(0.85, 0.9))
    assert w.box is not None and w.box_step is not None, "框完要自動找台階"
    assert abs(w.box_step["step"] - 20.0) < 2.5, w.box_step
    assert "只算框裡" in w.stats_lab.cget("text") and "台階高度" in w.stats_lab.cget("text"), w.stats_lab.cget("text")
    z, xr, yr, _keep = w.region()
    assert z.shape[0] < sc.H and z.shape[1] < sc.W and xr < sc.xreal
    n_full = w.full_done
    assert pump(lambda: w.full_done > n_full, 20 * perf_factor())
    _audit_window(w, "AFM：3D 高度（框範圍）", root)
    w.clear_box()
    assert w.box is None and "只算框裡" not in w.stats_lab.cget("text")
    w.set_tool("rotate")
    w.destroy()
    # AFM 頁的存圖：預覽小視窗
    app.state["save_preview"] = True
    app.state.pop("save_dlg", None)
    raw0 = ap.showing_raw()
    dlg = ap.export_png()
    assert isinstance(dlg, AfmSaveDialog), "AFM 的存圖要先開預覽的小視窗"
    assert pump(lambda: dlg.renders >= 1, 20), "預覽沒有畫出來"
    assert dlg.last_ms < 2500 * perf_factor(), f"預覽畫太久（{dlg.last_ms:.0f} ms）"
    _audit_window(dlg, "AFM：存圖（預覽）", root)
    im_all = np.asarray(dlg.prev_img.convert("RGB"), float)
    dlg.vars["part"].set("image")
    dlg.refresh()
    im_img = np.asarray(dlg.prev_img.convert("RGB"), float)
    assert im_img.shape != im_all.shape or np.abs(im_img - im_all).mean() > 2, "只存影像的預覽要和整張不一樣"
    dlg.vars["view"].set(RV.RAW)
    dlg.refresh()
    assert ap.showing_raw() == raw0, "預覽完要畫回原本的樣子"
    dlg.vars["part"].set("all")
    dlg.vars["view"].set(RV.BOTH)
    out = dlg.refresh()
    assert out == (2000, 880), out
    assert "2000 × 880" in dlg.info.cget("text"), dlg.info.cget("text")
    fp = dlg.save(os.path.join(tmp, "afm_預覽.png"))
    assert fp and os.path.exists(fp) and not dlg.winfo_exists(), "存完要關掉小視窗"
    with Image.open(fp) as im:
        assert im.size == out, (im.size, out)
    _upd(root)


def _gui_v0300(app, root, pump):
    """v0.30：3D 剖面圖上量測（點兩點、拖兩段 = 台階）、平行線（平均 / 中位數 / 各自畫）、排除框（好幾塊）、
    剖面線送到 AFM 頁 profile（台階、層數）→ 寫入樣品；存圖小視窗記住上次的選擇、回到預設。"""
    import csv as _csv
    import tempfile
    import types

    import numpy as np
    from .afm import render3d as R
    from .core import rawview as RV
    from .gui.afm_page import WriteSampleDialog
    from .testdata import afm_flake
    tmp = TMP.mkdtemp(prefix="magic_v0300_")
    p = afm_flake(os.path.join(tmp, "afm"), h=20.0, n=128, seed=73)
    ap = app.pages["AFM"]
    app.segment.select("AFM")
    _upd(root)
    ap.set_folder(os.path.dirname(p), select=p)
    assert pump(lambda: ap.img is not None and ap.z is not None
                and os.path.basename(ap.img.path) == os.path.basename(p), 20), "AFM 檔沒有打開"
    w = ap.open_3d()
    assert w is not None and pump(lambda: w.full_done >= 1, 20 * perf_factor()), "3D 高度沒有畫出來"
    w.nl_var.set("1")
    w._lines_changed()
    w.set_view("正上方")
    n_full = w.full_done
    assert pump(lambda: w.full_done > n_full, 20 * perf_factor())
    sc = w.scene
    E = types.SimpleNamespace

    def scr(fr, fc):                                      # 用現在畫面上那張圖的視角（排版檢查會改視窗大小）
        vw = w.res["view"]
        r, c = int(sc.H * fr), int(sc.W * fc)
        x, y = R._xy(sc, np.array(float(r)), np.array(float(c)))
        u, v, _ = vw.to_screen(np.array([float(x), float(y), float(vw.world_z(sc.z[r, c]))]))
        return int(round(float(u))), int(round(float(v)))

    def settle():
        """等畫面上的圖是現在視窗大小的完整版（排版檢查縮放視窗後，滑鼠的位置才對得上）。"""
        def ok():
            if w._inflight or w._full_job is not None or w._fast_job is not None or w.res is None:
                return False
            cw, ch = w._size()
            return (w.res["view"].w, w.res["view"].h) == (int(max(16, cw)), int(max(16, ch)))
        for _ in range(3):
            _upd(root)
            if pump(ok, 20 * perf_factor()):
                return
            w.request(full=True)
        raise AssertionError("3D 圖沒有畫成現在的視窗大小")
    settle()

    def drag(a, b):
        w._press(E(x=a[0], y=a[1], state=0))
        for k in range(1, 7):
            w._move(E(x=a[0] + (b[0] - a[0]) * k // 6, y=a[1] + (b[1] - a[1]) * k // 6, state=0))
        w._release(E(x=b[0], y=b[1], state=0))

    # 剖面線穿過整片 flake（基板 → flake → 基板）
    w.set_tool("line")
    drag(scr(0.47, 0.12), scr(0.47, 0.92))
    assert w.prof is not None
    L = float(w.prof[0][-1])
    # 剖面圖上：拖兩段（基板、flake 頂）→ 台階；點兩點 → 高度差
    w.add_span(0.02 * L, 0.15 * L)
    pm = w.add_span(0.4 * L, 0.7 * L)
    assert pm and pm["step"] is not None and abs(pm["step"] - 20.0) < 1.5, pm
    txt = w.pm_lab.cget("text")
    assert "台階（段 2 − 段 1）" in txt and "層 hBN" in txt, txt
    w.add_point(0.08 * L)
    pm = w.add_point(0.55 * L)
    assert pm["dh"] is not None and abs(pm["dh"] - 20.0) < 3.0, pm
    # 用滑鼠（matplotlib 的事件）：點一下 = 第三點（重新開始）、拖一段 = 第三段（重新開始）
    ev = lambda x, px: E(inaxes=w.pax, xdata=x, x=px, button=1)     # noqa: E731
    w._p_press(ev(0.1 * L, 100))
    w._p_release(ev(0.1 * L, 101))
    assert len(w.pm["pts"]) == 1 and len(w.pm["spans"]) == 2
    w._p_press(ev(0.05 * L, 90))
    w._p_move(ev(0.2 * L, 130))
    w._p_release(ev(0.2 * L, 131))
    assert len(w.pm["spans"]) == 1, w.pm
    w.add_span(0.4 * L, 0.7 * L)
    # 平行線：5 條、中位數 / 平均 / 各自畫
    w.nl_var.set("5")
    w.sp_var.set(3)
    w.comb_var.set("中位數（避開髒點）")
    w._lines_changed()
    assert len(w.profs["hs"]) == 5 and len(w._plines()) == 4, len(w.profs["hs"])
    assert "5 條" in w.band_lab.cget("text") and "5 條" in w.prof_lab.cget("text")
    h_med = w.prof[1].copy()
    assert np.allclose(h_med, R.combine(w.profs["hs"], "median"))
    assert w.pm and abs(w.pm["step"] - 20.0) < 1.5, w.pm
    w.comb_var.set("各自畫")
    w._lines_changed()
    assert len(w._pextra) == 4 and np.allclose(w.prof[1], w.profs["hs"][w.profs["main"]])
    w.comb_var.set("平均")
    w._lines_changed()
    assert len(w._pextra) == 5 and np.allclose(w.prof[1], np.mean(w.profs["hs"], axis=0))   # 5 條淡的 + 平均（粗）
    t0 = time.perf_counter()
    for _ in range(5):
        w._overlay_now()
    per = (time.perf_counter() - t0) / 5
    assert per < 0.12 * perf_factor(), f"重畫 5 條剖面線一次要 {per * 1000:.0f} ms"
    fp = w.save_profile(os.path.join(tmp, "剖面5條.csv"))
    with open(fp, encoding="utf-8") as f:
        rows = [r for r in _csv.reader(f) if r and not r[0].startswith("#")]
    assert rows[0][2:] == [f"line{k}_nm" for k in range(1, 6)] and len(rows) == len(w.prof[0]) + 1, rows[0]
    _audit_window(w, "AFM：3D 高度（平行線、剖面量測）", root)
    settle()
    # 排除框：兩塊（基板的角）→ 自動找台階不算框起來的
    w.box_mode.set("drop")
    w._box_mode_changed()
    w.set_tool("box")
    drag(scr(0.05, 0.05), scr(0.18, 0.2))
    drag(scr(0.8, 0.06), scr(0.95, 0.25))
    assert len(w.excl) == 2 and w.box is None, (w.excl, w.box)
    assert w.box_step is not None and abs(w.box_step["step"] - 20.0) < 2.5, w.box_step
    stx = w.stats_lab.cget("text")
    assert "排除 2 塊" in stx and "台階高度" in stx, stx
    ps = w.plane_stats()
    assert ps["kept"] < sc.H * sc.W
    n_full = w.full_done
    assert pump(lambda: w.full_done > n_full, 20 * perf_factor())
    _audit_window(w, "AFM：3D 高度（排除框）", root)
    w.clear_box()
    assert not w.excl and w.box is None and "排除" not in w.stats_lab.cget("text")
    w.box_mode.set("keep")
    w._box_mode_changed()
    w.set_tool("rotate")
    # 送到 AFM 頁的 profile：同一條線、5 條平行線 → 台階、層數；寫入樣品帶厚度
    st = w.send_to_page()
    assert ap.meas_var.get() == "line" and ap._n_lines() == 5 and w._sent_same()
    assert st and st.get("ok") and abs(abs(st["h"]) - 20.0) < 2.0, st
    assert "AFM 頁 profile" in w.send_lab.cget("text") and "層 hBN" in w.send_lab.cget("text"), w.send_lab.cget("text")
    dlg = w.write_sample()
    assert isinstance(dlg, WriteSampleDialog) and abs(float(dlg.v_var.get()) - 20.0) < 2.0, dlg
    dlg.destroy()
    w.destroy()
    ap.nlines.set(1)
    ap.measure()
    # 存圖小視窗：記住上次的選擇 → 打開就是那個設定；回到預設；存了再記
    from .gui.save_fig import AfmSaveDialog
    app.state["save_preview"] = True
    app.state["save_dlg"] = {"AFM": {"vars": {"view": RV.BOTH, "part": "image"}, "fmt": "pdf"}}
    dlg = ap.export_png()
    assert isinstance(dlg, AfmSaveDialog) and pump(lambda: dlg.renders >= 1, 20)
    assert dlg.view_var.get() == RV.BOTH and dlg.vars["part"].get() == "image" and dlg.fmt_var.get() == "pdf"
    assert dlg.used_memory and "上次" in dlg.mem_lab.cget("text")
    _audit_window(dlg, "AFM：存圖（記住上次的選擇）", root)
    dlg.reset()
    assert dlg.vars["part"].get() == "all" and dlg.fmt_var.get() == "png" and "AFM" not in app.state.get("save_dlg", {})
    assert dlg.view_var.get() in (RV.CORRECTED, RV.RAW) and "預設" in dlg.mem_lab.cget("text")
    dlg.view_var.set(RV.BOTH)
    fp = dlg.save(os.path.join(tmp, "記住.png"))
    assert fp and os.path.exists(fp)
    assert app.state["save_dlg"]["AFM"] == {"vars": {"view": RV.BOTH, "part": "all"}, "fmt": "png"}, app.state["save_dlg"]
    dlg = ap.export_png()
    assert dlg.view_var.get() == RV.BOTH and dlg.used_memory
    dlg.destroy()
    app.state.pop("save_dlg", None)
    _upd(root)


def _gui_v0310(app, root, pump):
    """v0.31：3D「⟂ 垂直邊緣」（點邊緣 → 垂直的剖面 + 兩段 = 台階）；3D 的線、框、段存成這個檔案的紀錄
    （關掉再開、換檔案再回來都放回去）；存圖小視窗的「存到」（最近的資料夾、檔名）和「⇩ 直接存」（同名加 _2）。"""
    import tempfile
    import types

    import numpy as np
    from .afm import render3d as R
    from .core import rawview as RV
    from .gui.save_fig import AfmSaveDialog
    from .testdata import afm_flake
    tmp = TMP.mkdtemp(prefix="magic_v0310_")
    p = afm_flake(os.path.join(tmp, "afm"), h=20.0, n=128, sample="931", seed=74)
    p2 = afm_flake(os.path.join(tmp, "afm2"), h=12.0, n=96, sample="932", seed=75)
    ap = app.pages["AFM"]
    app.segment.select("AFM")
    _upd(root)
    ap.auto_restore.set(True)

    def open_afm(path):
        ap.set_folder(os.path.dirname(path), select=path)
        assert pump(lambda: ap.img is not None and ap.z is not None
                    and os.path.basename(ap.img.path) == os.path.basename(path), 20), f"{path} 沒有打開"
    open_afm(p)
    E = types.SimpleNamespace

    def open3d():
        w = ap.open_3d()
        assert w is not None and pump(lambda: w.full_done >= 1, 20 * perf_factor()), "3D 高度沒有畫出來"
        w.set_view("正上方")
        settle(w)
        return w

    def scr(w, fr, fc):
        vw, sc = w.res["view"], w.scene
        r, c = int(sc.H * fr), int(sc.W * fc)
        x, y = R._xy(sc, np.array(float(r)), np.array(float(c)))
        u, v, _ = vw.to_screen(np.array([float(x), float(y), float(vw.world_z(sc.z[r, c]))]))
        return int(round(float(u))), int(round(float(v)))

    def settle(w):
        def ok():
            if w._inflight or w._full_job is not None or w._fast_job is not None or w.res is None:
                return False
            cw, ch = w._size()
            return (w.res["view"].w, w.res["view"].h) == (int(max(16, cw)), int(max(16, ch)))
        for _ in range(3):
            _upd(root)
            if pump(ok, 20 * perf_factor()):
                return
            w.request(full=True)
        raise AssertionError("3D 圖沒有畫成現在的視窗大小")

    def drag(w, a, b):
        w._press(E(x=a[0], y=a[1], state=0))
        for k in range(1, 7):
            w._move(E(x=a[0] + (b[0] - a[0]) * k // 6, y=a[1] + (b[1] - a[1]) * k // 6, state=0))
        w._release(E(x=b[0], y=b[1], state=0))

    w = open3d()
    assert not w.restored, "新的檔案不應該有上次的線"
    # ⟂ 垂直邊緣：點 flake 左邊的邊（滑鼠點一下，不拖）→ 水平的剖面、從基板往 flake、兩段 = 台階
    w.set_tool("edge")
    az0, el0 = w.az, w.el
    u, v = scr(w, 0.47, 0.31)
    w._press(E(x=u, y=v, state=0))
    w._release(E(x=u, y=v, state=0))
    assert (w.az, w.el) == (az0, el0)
    assert w.line is not None and w.pm and w.pm["step"] is not None, "點邊緣要拉出剖面、放好兩段"
    (r0, c0), (r1, c1) = w.line
    assert abs(r1 - r0) < 4 and c1 > c0, w.line
    assert abs(w.pm["step"] - 20.0) < 1.5, w.pm
    assert "垂直切" in w.info.cget("text") and "台階（段 2 − 段 1）" in w.pm_lab.cget("text")
    line0 = w.line
    assert w.edge_at(*scr(w, 0.1, 0.1)) is None and w.line == line0, "平平的基板上不是邊緣"
    w.cut_var.set(2.0)
    got = w.edge_at(*scr(w, 0.25, 0.55))                    # 上面的邊：垂直的剖面（列的方向）
    assert got and abs(got["len_um"] - 2.0) < 1e-6 and abs(float(w.prof[0][-1]) - 2.0) < 1e-6
    (r0, c0), (r1, c1) = w.line
    assert abs(c1 - c0) < 4 and r1 > r0, w.line
    assert abs(w.pm["step"] - 20.0) < 1.5, w.pm
    _audit_window(w, "AFM：3D 高度（垂直邊緣）", root)
    settle(w)
    # 排除框一塊
    w.box_mode.set("drop")
    w._box_mode_changed()
    w.set_tool("box")
    drag(w, scr(w, 0.05, 0.05), scr(w, 0.15, 0.18))
    assert len(w.excl) == 1
    rec = ap.v3d
    assert rec and rec["line"] and len(rec["spans"]) == 2 and len(rec["excl"]) == 1 and rec["box_mode"] == "drop", rec
    line1, excl1 = w.line, list(w.excl)
    w.destroy()
    # 關掉再開：放回去
    w = open3d()
    assert w.restored and "放回上次" in w.info.cget("text")
    assert np.allclose(np.array(w.line), np.array(line1), atol=1e-2) and len(w.excl) == 1
    assert w.pm and abs(w.pm["step"] - 20.0) < 1.5 and w.box_mode.get() == "drop"
    assert "排除 1 塊" in w.stats_lab.cget("text")
    n_full = w.full_done
    assert pump(lambda: w.full_done > n_full or w.full_done >= 1, 20 * perf_factor())
    w.destroy()
    # 換別的檔案再回來（量測紀錄的「最後一次的設定」）：還是放回去；別的檔案沒有
    open_afm(p2)
    assert ap.v3d is None
    w = open3d()
    assert not w.restored and w.line is None
    w.destroy()
    open_afm(p)
    assert ap.v3d and ap.v3d.get("line"), "回到原本的檔案要拿回 3D 的紀錄"
    w = open3d()
    assert w.restored and np.allclose(np.array(w.line), np.array(line1), atol=1e-2)
    assert [tuple(map(tuple, b)) for b in w.excl] == [tuple(map(tuple, b)) for b in excl1]
    w.clear_line()
    w.clear_box()
    assert not (ap.v3d or {}).get("line") and not (ap.v3d or {}).get("excl")
    w.box_mode.set("keep")
    w._box_mode_changed()
    w.set_tool("rotate")
    w.destroy()
    # 存圖小視窗：存到（最近的資料夾、檔名）、直接存（同名加 _2）
    out_dir = os.path.join(tmp, "圖")
    os.makedirs(out_dir)
    app.state["save_preview"] = True
    app.state.pop("save_dlg", None)
    app.state.pop("save_recent", None)
    dlg = ap.export_png()
    assert isinstance(dlg, AfmSaveDialog) and pump(lambda: dlg.renders >= 1, 20)
    assert os.path.normcase(dlg.dir_var.get()) == os.path.normcase(str(ap._out_dir())), dlg.dir_var.get()
    n0 = dlg.name_var.get()
    assert n0 == dlg.p.default_name(dlg.opts())
    dlg.vars["view"].set(RV.BOTH)
    dlg.refresh()
    assert dlg.name_var.get() == dlg.p.default_name(dlg.opts()) != n0, "沒改過檔名：跟著要存的換"
    _audit_window(dlg, "AFM：存圖（存到、直接存）", root)
    dlg.dir_var.set(out_dir)
    dlg.name_var.set("批次A")
    dlg.vars["part"].set("image")
    dlg.refresh()
    assert dlg.name_var.get() == "批次A", "改過的檔名不要被換掉"
    fp = dlg.save(direct=True)
    assert fp and os.path.normcase(fp) == os.path.normcase(os.path.join(out_dir, "批次A.png")) and os.path.exists(fp)
    assert not dlg.winfo_exists()
    assert app.state["save_recent"][0]["key"] == "AFM"
    dlg = ap.export_png()
    assert pump(lambda: dlg.renders >= 1, 20)
    assert os.path.normcase(dlg.dir_var.get()) == os.path.normcase(out_dir), "這一頁上次存的資料夾"
    assert "批次A" in root.tk.splitlist(dlg.name_cb.cget("values"))
    assert out_dir in root.tk.splitlist(dlg.dir_cb.cget("values"))
    dlg.name_var.set("批次A.png")
    fp2 = dlg.save(direct=True)
    assert os.path.basename(fp2) == "批次A_2.png" and os.path.exists(fp) and os.path.exists(fp2), fp2
    app.state.pop("save_dlg", None)
    app.state.pop("save_recent", None)
    _upd(root)


def _gui_v0320(app, root, pump):
    """v0.32：存圖小視窗「一次存整批」（同資料夾的其他 AFM 檔案、各自的檔名、可以停、做完回到原本的檔案）；
    3D 剖面圖放大成獨立視窗（跟著更新、上面也能量）、用存圖小視窗存（期刊尺寸、標題、和 AFM 頁分開記）。"""
    import tempfile
    import types

    import numpy as np
    from PIL import Image
    from .core import rawview as RV
    from .gui.save_fig import SAMPLE_SIZES, AfmSaveDialog, PreviewSaveDialog, _px
    from .testdata import afm_flake
    tmp = TMP.mkdtemp(prefix="magic_v0320_")
    folder = os.path.join(tmp, "afm")
    p1 = afm_flake(folder, h=20.0, n=128, sample="941", seed=81)
    afm_flake(folder, h=12.0, n=96, sample="942", seed=82)
    afm_flake(folder, h=30.0, n=128, sample="943", seed=83)
    ap = app.pages["AFM"]
    app.segment.select("AFM")
    _upd(root)
    ap.set_folder(folder, select=p1)
    assert pump(lambda: ap.img is not None and os.path.basename(ap.img.path) == os.path.basename(p1), 20), "AFM 檔沒有打開"
    out = os.path.join(tmp, "整批")
    os.makedirs(out)
    app.state["save_preview"] = True
    app.state.pop("save_dlg", None)
    dlg = ap.export_png()
    assert isinstance(dlg, AfmSaveDialog) and pump(lambda: dlg.renders >= 1, 20)
    shown = list(ap.tree.get_children())
    assert dlg.batch_list.size() == len(shown) >= 4, (dlg.batch_list.size(), len(shown))
    assert len(dlg.batch_list.curselection()) == len(shown) - 1, "預設選其他全部（不含現在這個）"
    assert "現在這個" in dlg.batch_list.get(shown.index(p1))
    _audit_window(dlg, "AFM：存圖（一次存整批）", root)
    dlg.dir_var.set(out)
    dlg.vars["view"].set(RV.CORRECTED)
    dlg.vars["part"].set("image")
    dlg.refresh()
    got = {}
    n = dlg.run_batch(on_done=lambda B: got.update(B=B))
    assert n == len(shown) - 1
    assert pump(lambda: "B" in got, 90 * perf_factor()), "整批存圖沒有做完"
    B = got["B"]
    assert not B["errors"] and len(B["done"]) == n, B["errors"]
    for path in B["paths"]:
        want = os.path.join(out, os.path.splitext(os.path.basename(path))[0] + "_分析" + RV.suffix(RV.CORRECTED) + "_影像.png")
        assert os.path.exists(want), want
    ims = [np.asarray(Image.open(f).convert("L").resize((64, 64)), float) for f in B["done"][:2]]
    assert np.abs(ims[0] - ims[1]).mean() > 1, "不同的檔案存出來要不一樣"
    assert ap.img.path == p1, "做完要回到原本的檔案"
    assert dlg.winfo_exists() and "整批存好" in dlg.batch_lab.cget("text")
    assert B["slowest"] < 3.0 * perf_factor(), f"整批一步卡了 {B['slowest']:.2f} 秒"
    assert os.path.dirname(app.state["save_recent"][0]["path"]) == out
    # 停止：按了馬上停 → 沒存、回到原本的檔案
    got.clear()
    dlg.run_batch(paths=[x for x in shown if x != p1], on_done=lambda B: got.update(B=B))
    dlg.stop_batch()
    assert pump(lambda: "B" in got, 30 * perf_factor())
    assert len(got["B"]["done"]) < n and ap.img.path == p1 and "停止" in dlg.batch_lab.cget("text")
    dlg.destroy()
    # 3D 剖面圖：放大、存
    w = ap.open_3d()
    assert w is not None and pump(lambda: w.full_done >= 1, 20 * perf_factor())
    w.set_view("正上方")
    _upd(root)
    pump(lambda: not w._inflight and w._full_job is None, 20 * perf_factor())
    sc = w.scene
    w.nl_var.set("1")
    w._lines_changed()
    got3 = w.edge_cut((int(sc.H * 0.47), int(sc.W * 0.31)))
    assert got3 and w.prof is not None and w.pm and w.pm["step"] is not None
    pw = w.open_profile_window()
    assert pump(lambda: pw.draws >= 1, 10) and len(pw.ax.lines) >= 1
    assert "台階" in pw.info.cget("text")
    _audit_window(pw, "AFM：3D 剖面圖（放大）", root)
    assert w.open_profile_window() is pw, "已經開了就不要再開一個"
    E = types.SimpleNamespace
    L = float(w.prof[0][-1])
    pw._press(E(inaxes=pw.ax, xdata=0.2 * L, x=200, button=1))
    pw._release(E(inaxes=pw.ax, xdata=0.2 * L, x=201, button=1))
    assert w.pm and len(w.pm["pts"]) == 1, "在大圖上點一下 = 3D 視窗的 P1"
    k0 = pw.draws
    w.add_span(0.05 * L, 0.4 * L)
    assert pump(lambda: pw.draws > k0, 5), "3D 的量測改了，大圖要跟著畫"
    # 存剖面圖（存圖小視窗）：期刊尺寸、標題；記住的選擇和 AFM 頁分開
    app.state["save_dlg"] = {"AFM": {"vars": {"view": RV.BOTH, "part": "all"}, "fmt": "png"}}
    d2 = w.save_profile_fig()
    assert isinstance(d2, PreviewSaveDialog) and pump(lambda: d2.renders >= 1, 20)
    assert set(d2.vars) == {"what"} and not d2.used_memory
    _audit_window(d2, "AFM：存 3D 剖面圖", root)
    d2.size_var.set("期刊單欄 89 mm")
    d2._size_changed()
    o2 = d2.refresh()
    assert o2 == _px(*SAMPLE_SIZES["期刊單欄 89 mm"], max(600, int(app.settings.get("dpi", 200)))), o2
    d2.show_title.set(True)
    d2.title_var.set("剖面測試")
    d2._apply_title()
    d2.refresh()
    assert "剖面測試" in d2.info.cget("text")
    fp = d2.save(os.path.join(tmp, "剖面圖.png"))
    with Image.open(fp) as im:
        assert im.size == o2
    assert app.state["save_dlg"]["AFM 3D 剖面"]["vars"] == {"what": "full"}
    assert app.state["save_dlg"]["AFM"]["vars"]["view"] == RV.BOTH, "AFM 頁記住的選擇不要被蓋掉"
    d3 = pw.save_fig()
    assert isinstance(d3, PreviewSaveDialog) and d3.used_memory is not None
    d3.destroy()
    w.destroy()
    assert not pw.winfo_exists(), "3D 視窗關掉時大的剖面圖也要關"
    app.state.pop("save_dlg", None)
    app.state.pop("save_recent", None)
    _upd(root)


def _gui_v0330(app, root, pump):
    """v0.33：整批做完的總表（縮圖大圖 PNG、網頁簡報 HTML，含現在這個、厚度）；Raman 頁的整批（同一個分析套到其他檔、
    做完選回原本的檔案）；3D 畫面用存圖小視窗存（視角、Z 放大、背景、要畫的東西、標題、期刊尺寸；存出來和寫的一樣大）。"""
    import tempfile

    import numpy as np
    from PIL import Image
    from .core import rawview as RV
    from .gui.afm_3d_save import View3DProvider
    from .gui.save_fig import SAMPLE_SIZES, AfmSaveDialog, PreviewSaveDialog, SaveFigDialog, _px
    from .testdata import afm_flake
    tmp = TMP.mkdtemp(prefix="magic_v0330_")
    app.state["save_preview"] = True
    app.state.pop("save_dlg", None)
    app.state["batch_overview"] = {"sheet": True, "deck": True, "trend": "none"}
    # ---- AFM：整批 + 總表
    folder = os.path.join(tmp, "afm")
    p1 = afm_flake(folder, h=20.0, n=96, sample="951", seed=91)
    p2 = afm_flake(folder, h=12.0, n=96, sample="952", seed=92)
    ap = app.pages["AFM"]
    app.segment.select("AFM")
    _upd(root)
    ap.set_folder(folder, select=p1)
    assert pump(lambda: ap.img is not None and os.path.basename(ap.img.path) == os.path.basename(p1), 20)
    if ap.meas_var.get() != "line":                    # 總表要寫厚度：用 line profile
        ap.meas_var.set("line")
        ap._meas_changed()
    out = os.path.join(tmp, "AFM整批")
    os.makedirs(out)
    dlg = ap.export_png()
    assert isinstance(dlg, AfmSaveDialog) and pump(lambda: dlg.renders >= 1, 20)
    assert dlg.sheet_var.get() and dlg.deck_var.get()
    dlg.dir_var.set(out)
    dlg.vars["view"].set(RV.CORRECTED)
    dlg.vars["part"].set("all")
    dlg.refresh()
    got = {}
    dlg.run_batch(paths=[p2], on_done=lambda B: got.update(B=B))
    assert pump(lambda: "B" in got, 90 * perf_factor()), "整批（含總表）沒有做完"
    B = got["B"]
    assert not B["errors"] and len(B["done"]) == 1, B["errors"]
    assert len(B["entries"]) == 2 and B["entries"][0]["name"] == os.path.splitext(os.path.basename(p1))[0], \
        [e["name"] for e in B["entries"]]
    assert all("nm" in e["info"] for e in B["entries"]), [e["info"] for e in B["entries"]]
    assert B["sheet"] and os.path.exists(B["sheet"]) and B["deck"] and os.path.exists(B["deck"]), (B["sheet"], B["deck"])
    with Image.open(B["sheet"]) as im:
        assert im.size[0] > 500
    html = open(B["deck"], encoding="utf-8").read()
    assert html.count("<section") == 3 and os.path.splitext(os.path.basename(p2))[0] in html
    assert "總表" in dlg.batch_lab.cget("text") and ap.img.path == p1
    dlg.destroy()
    # ---- Raman：整批（同一個分析、同樣的參數）
    rp = app.pages["Raman"]
    app.segment.select("Raman")
    _upd(root)
    rp.features.select("石墨烯 G / 2D 峰")
    rp.select_analysis("石墨烯 G / 2D 峰")
    _upd(root)
    kids = list(rp.data.tree.get_children())
    multi = next(i for i in kids if "multilayer" in rp.data.tree.set(i, "name").lower())
    others = [i for i in kids if any(k in rp.data.tree.set(i, "name") for k in ("monolayer", "hBN_graphene"))]
    assert len(others) == 2, [rp.data.tree.set(i, "name") for i in kids]
    rp.data.tree.selection_set([multi])
    pump(lambda: rp.busy is None, 15)
    g0 = rp.gen
    rp.plot()
    assert pump(lambda: rp.gen > g0 and rp.busy is None and rp.last is not None, 30)
    _upd(root)
    d2 = rp.save_figure()
    assert isinstance(d2, SaveFigDialog) and pump(lambda: d2.renders >= 1, 20)
    assert d2.batch_list.size() == len(kids) and "現在這個" in d2.batch_list.get(kids.index(multi))
    _audit_window(d2, "Raman：存圖（一次存整批）", root)
    rout = os.path.join(tmp, "Raman整批")
    os.makedirs(rout)
    d2.dir_var.set(rout)
    d2.fmt_var.set("png")
    got.clear()
    d2.run_batch(paths=others, on_done=lambda B: got.update(B=B))
    assert pump(lambda: "B" in got, 120 * perf_factor()), "Raman 整批沒有做完"
    B = got["B"]
    assert not B["errors"] and len(B["done"]) == 2, B["errors"]
    for path, f in zip(others, B["done"]):
        assert os.path.splitext(os.path.basename(path))[0] in os.path.basename(f), (path, f)
    ims = [np.asarray(Image.open(f).convert("L").resize((80, 60)), float) for f in B["done"]]
    assert np.abs(ims[0] - ims[1]).mean() > 0.5, "不同的光譜存出來要不一樣"
    assert len(B["entries"]) == 3 and B["deck"] and os.path.exists(B["deck"])
    assert list(rp.data.tree.selection()) == [multi], "做完要選回原本的檔案"
    assert pump(lambda: rp.busy is None and rp._plot_job is None and rp.last is not None
                and [it.path for it in rp.last["items"]] == [multi], 30), "做完要重畫原本的檔案"
    d2.destroy()
    # ---- 3D 畫面：存圖小視窗
    app.segment.select("AFM")
    _upd(root)
    w = ap.open_3d()
    assert w is not None and pump(lambda: w.full_done >= 1, 20 * perf_factor())
    az_el0 = (w.az, w.el)
    d3 = w.save_view()
    assert isinstance(d3, PreviewSaveDialog) and isinstance(d3.p, View3DProvider)
    assert pump(lambda: d3.renders >= 1, 20 * perf_factor()), "3D 預覽沒有畫出來"
    assert d3.last_ms < 2500 * perf_factor(), f"3D 預覽畫太久（{d3.last_ms:.0f} ms）"
    _audit_window(d3, "AFM：存 3D 畫面", root)
    im0 = np.asarray(d3.prev_img.convert("RGB"), float)
    d3.vars["view"].set("正上方")
    d3.vars["bg"].set("black")
    d3.vars["over"].set("none")
    d3.refresh()
    im1 = np.asarray(d3.prev_img.convert("RGB"), float)
    assert im1.mean() < im0.mean() - 20, "黑底的預覽要比較暗"
    assert (w.az, w.el) == az_el0, "預覽不能改到 3D 視窗本身的視角"
    d3.vars["bg"].set("now")
    d3.vars["over"].set("all")
    d3.size_var.set("期刊單欄 89 mm")
    d3._size_changed()
    d3.show_title.set(True)
    d3.title_var.set("3D 測試")
    d3._apply_title()
    o3 = d3.refresh()
    dpi = max(600, int(app.settings.get("dpi", 200)))
    assert o3 == _px(*SAMPLE_SIZES["期刊單欄 89 mm"], dpi), o3
    assert "3D 測試" in d3.info.cget("text")
    prov = d3.p
    fp = d3.save(os.path.join(tmp, "3D.png"))
    assert fp and not d3.winfo_exists()
    assert pump(lambda: prov.jobs and prov.jobs[-1]["done"], 60 * perf_factor()), "3D 大圖沒有存好"
    assert prov.jobs[-1]["error"] is None, prov.jobs[-1]["error"]
    with Image.open(fp) as im:
        assert im.size == o3, (im.size, o3)
    assert app.state["save_dlg"]["AFM 3D 畫面"]["vars"]["view"] == "正上方"
    w.destroy()
    app.state.pop("save_dlg", None)
    app.state.pop("save_recent", None)
    app.state.pop("batch_overview", None)
    _upd(root)


def _gui_v0340(app, root, pump):
    """v0.34：整批清單的篩選 / 全選；總表照數值排序、依樣品編號分組；數值總表 CSV；整批的網頁簡報加進樣品頁的那份；
    3D 存一組視角（比較圖、三張分開存）。"""
    import csv as _csv
    import tempfile

    from PIL import Image
    from .core import rawview as RV
    from .fab.html_deck import HtmlDeck
    from .gui.afm_3d_save import SET3, View3DProvider
    from .gui.save_fig import SAMPLE_SIZES, AfmSaveDialog, PreviewSaveDialog, _px
    from .testdata import afm_flake
    tmp = TMP.mkdtemp(prefix="magic_v0340_")
    app.state["save_preview"] = True
    app.state.pop("save_dlg", None)
    app.state["batch_overview"] = {"sheet": False, "deck": True, "csv": True, "sort": "up", "group": "sample",
                                   "trend": "none"}
    folder = os.path.join(tmp, "afm")
    p1 = afm_flake(folder, h=30.0, n=96, sample="961", seed=101)
    afm_flake(folder, h=10.0, n=96, sample="962", seed=102)
    afm_flake(folder, h=20.0, n=96, sample="963", seed=103)
    ap = app.pages["AFM"]
    app.segment.select("AFM")
    _upd(root)
    ap.set_folder(folder, select=p1)
    assert pump(lambda: ap.img is not None and os.path.basename(ap.img.path) == os.path.basename(p1), 20)
    if ap.meas_var.get() != "line":
        ap.meas_var.set("line")
        ap._meas_changed()
    dlg = ap.export_png()
    assert isinstance(dlg, AfmSaveDialog) and pump(lambda: dlg.renders >= 1, 20)
    n_all = len(dlg.batch_files)
    assert n_all >= 6 and dlg.sort_var.get() == "數值（小 → 大）" and dlg.group_var.get() == "依樣品編號"
    # 篩選：只列高度的 Forward（兩個字都要有；現在這個不選）；全不選、全選；再篩樣品編號
    dlg.filter_var.set("height forward")
    dlg._fill_list()
    assert dlg.batch_list.size() == 3 and len(dlg.selected_batch()) == 2, dlg.batch_list.get(0, "end")
    assert all("Height_Forward" in os.path.basename(p) for p, _ in dlg._shown)
    assert "篩選後 3 /" in dlg.batch_lab.cget("text")
    dlg.select_batch(False)
    assert not dlg.selected_batch()
    dlg.select_batch(True)
    assert len(dlg.selected_batch()) == 3
    dlg.filter_var.set("962")
    dlg._fill_list()
    assert dlg.batch_list.size() >= 2 and all("962" in p for p in dlg.selected_batch())
    dlg.filter_var.set("Height Forward")
    dlg._fill_list()
    _audit_window(dlg, "AFM：存圖（整批：篩選、排序、分組）", root)
    out = os.path.join(tmp, "整批")
    os.makedirs(out)
    dlg.dir_var.set(out)
    dlg.vars["view"].set(RV.CORRECTED)
    dlg.vars["part"].set("image")
    dlg.refresh()
    got = {}
    assert dlg.run_batch(on_done=lambda B: got.update(B=B)) == 2
    assert pump(lambda: "B" in got, 90 * perf_factor()), "整批沒有做完"
    B = got["B"]
    assert not B["errors"] and B["csv"] and os.path.exists(B["csv"]) and B["deck"], (B["errors"], B["csv"], B["deck"])
    assert B["sheet"] is None, "沒勾總表大圖就不做"
    with open(B["csv"], encoding="utf-8-sig") as f:
        rows = list(_csv.reader(f))
    assert rows[0][:3] == ["檔案", "分組", "厚度 (nm)"], rows[0]
    assert [r[1] for r in rows[1:]] == ["961", "962", "963"], rows
    th = {r[1]: float(r[2]) for r in rows[1:]}
    assert abs(th["961"] - 30) < 3 and abs(th["962"] - 10) < 3 and abs(th["963"] - 20) < 3, th
    html = open(B["deck"], encoding="utf-8").read()
    assert html.count("<section") == 3 + 3 and "　962" in html, html.count("<section")
    # 加進樣品頁做的網頁簡報（一鍵）、加進別份
    img = os.path.join(tmp, "x.png")
    Image.new("RGB", (60, 40), (90, 120, 200)).save(img)
    sd = HtmlDeck(title="961 製程報告")
    sl = sd.slide("封面")
    sl.text(1, 1, 6, 1, "961 製程報告（selftest）")
    sl.image(img, 1, 2.2, 4, 3)
    base = sd.save(os.path.join(tmp, "961_製程報告.html"))
    app.state["last_web_deck"] = base
    dlg._merge_state()
    assert dlg.merge_btn.instate(["!disabled"]) and "961_製程報告.html" in dlg.merge_lab.cget("text")
    m1 = dlg.merge_into_last()
    assert m1 and os.path.basename(m1) == "961_製程報告_含整批.html", m1
    hm = open(m1, encoding="utf-8").read()
    assert hm.count("<section") == 1 + 6 and "961 製程報告（selftest）" in hm and "已加進 6 頁" in dlg.merge_lab.cget("text")
    assert open(base, encoding="utf-8").read().count("<section") == 1, "原本那份不能改"
    m2 = dlg.merge_into_other(path=base)
    assert os.path.basename(m2) == "961_製程報告_含整批_2.html"
    dlg.destroy()
    # 3D：一組視角（比較圖、三張分開存）
    w = ap.open_3d()
    assert w is not None and pump(lambda: w.full_done >= 1, 20 * perf_factor())
    d3 = w.save_view()
    assert isinstance(d3, PreviewSaveDialog) and isinstance(d3.p, View3DProvider)
    assert pump(lambda: d3.renders >= 1, 20 * perf_factor())
    d3.vars["count"].set("grid")
    o3 = d3.refresh()
    assert o3 == _px(*SAMPLE_SIZES[d3.size_var.get()], d3.p.save_dpi())
    _audit_window(d3, "AFM：存 3D 畫面（一組視角）", root)
    prov = d3.p
    gp = d3.save(os.path.join(tmp, "比較.png"))
    assert pump(lambda: prov.jobs and prov.jobs[-1]["done"], 60 * perf_factor()) and prov.jobs[-1]["error"] is None
    with Image.open(gp) as im:
        assert im.size == o3
    d3 = w.save_view()
    assert pump(lambda: d3.renders >= 1, 20 * perf_factor())
    assert d3.vars["count"].get() == "grid", "記住上次存幾張"
    d3.vars["count"].set("set3")
    d3.refresh()
    prov = d3.p
    first = d3.save(os.path.join(tmp, "三張.png"))
    assert pump(lambda: prov.jobs and prov.jobs[-1]["done"], 90 * perf_factor()) and prov.jobs[-1]["error"] is None
    paths = prov.jobs[-1]["paths"]
    assert first == paths[0] and [os.path.basename(p) for p in paths] == [f"三張_{n.replace(' ', '')}.png" for n in SET3]
    for p in paths:
        with Image.open(p) as im:
            assert im.size == o3
    w.destroy()
    for k in ("save_dlg", "save_recent", "batch_overview", "last_web_deck"):
        app.state.pop(k, None)
    _upd(root)


def _gui_v0350_attach(app, root, pump, dlg, n_ppt):
    """v0.35：做簡報視窗「附上整批總表」：勾一份整批做的網頁簡報 → 接在這份網頁簡報後面。"""
    import io
    import tempfile

    from PIL import Image
    from .core import overview as OV
    tmp = TMP.mkdtemp(prefix="magic_v0350a_")
    ents = []
    for k in range(2):
        b = io.BytesIO()
        Image.new("RGB", (120, 60), (40 + 80 * k, 90, 160)).save(b, "PNG")
        ents.append({"name": f"整批附件 {k}", "info": f"{20 + k} nm", "src": b.getvalue()})
    deck = OV.html_deck(ents, os.path.join(tmp, "總表_附件.html"), "AFM 整批：附件測試")
    saved = app.state.get("batch_decks")
    app.state["batch_decks"] = [{"path": deck, "title": "附件測試", "kind": "AFM", "n": 2, "time": "12/04 20:00"},
                                {"path": os.path.join(tmp, "不見了.html"), "title": "不見了", "kind": "AFM", "n": 1}]
    try:
        dlg.refresh_batch_decks()
        assert dlg.blist.size() == 1 and "附件測試" in dlg.blist.get(0), dlg.blist.get(0, "end")
        assert not dlg.chosen_decks(), "預設不附上"
        dlg.blist.selection_set(0)
        _audit_window(dlg, "做簡報（附上整批總表）", root)
        out = os.path.join(tmp, "附上.html")
        dlg.info.configure(text="")
        dlg.export_html(out)
        assert pump(lambda: "網頁簡報" in dlg.info.cget("text") and "中…" not in dlg.info.cget("text")
                    or "失敗" in dlg.info.cget("text"), 60), dlg.info.cget("text")
        assert "已做好" in dlg.info.cget("text"), dlg.info.cget("text")
        doc = open(out, encoding="utf-8").read()
        assert doc.count('<section class="slide') == n_ppt + 3, (doc.count('<section class="slide'), n_ppt)
        assert "整批附件 1" in doc and "901 製程報告（selftest）" in doc
        assert doc.index("901 製程報告（selftest）") < doc.index("整批附件 1"), "整批總表接在後面"
        assert dlg.add_batch_deck(deck) == deck and dlg.blist.size() == 1, "同一份不要列兩次"
        dlg.blist.selection_clear(0, "end")
    finally:
        if saved is None:
            app.state.pop("batch_decks", None)
        else:
            app.state["batch_decks"] = saved


def _gui_v0350(app, root, pump):
    """v0.35：常用的篩選；數值總表只要幾欄、趨勢圖頁（也存 PNG）；「↻ 重做總表」不用重存；整批做的網頁簡報記下來；
    3D 比較圖自己選每一格的視角、2 × 2 四格、分開存照這些視角。"""
    import csv as _csv
    import tempfile

    from PIL import Image
    from .core import rawview as RV
    from .gui.afm_3d_save import LAYOUTS, View3DProvider, slot_file
    from .gui.save_fig import SAMPLE_SIZES, AfmSaveDialog, PreviewSaveDialog, _px
    from .testdata import afm_flake
    tmp = TMP.mkdtemp(prefix="magic_v0350_")
    app.state["save_preview"] = True
    for k in ("save_dlg", "batch_filters", "batch_decks"):
        app.state.pop(k, None)
    app.state["batch_overview"] = {"sheet": False, "deck": True, "csv": True, "sort": "up", "group": "sample",
                                   "cols": "厚度", "trend": "sample"}
    folder = os.path.join(tmp, "afm")
    p1 = afm_flake(folder, h=25.0, n=96, sample="971", seed=111)
    afm_flake(folder, h=10.0, n=96, sample="972", seed=112)
    afm_flake(folder, h=18.0, n=96, sample="973", seed=113)
    ap = app.pages["AFM"]
    app.segment.select("AFM")
    _upd(root)
    ap.set_folder(folder, select=p1)
    assert pump(lambda: ap.img is not None and os.path.basename(ap.img.path) == os.path.basename(p1), 20)
    if ap.meas_var.get() != "line":
        ap.meas_var.set("line")
        ap._meas_changed()
    dlg = ap.export_png()
    assert isinstance(dlg, AfmSaveDialog) and pump(lambda: dlg.renders >= 1, 20)
    assert dlg.cols_var.get() == "厚度" and dlg.trend_var.get() == "對樣品編號"
    # 常用的篩選：存起來、下拉裡有、取消
    dlg.filter_var.set("height  forward")
    dlg._fill_list()
    assert dlg.preset_btn.cget("text") == "☆ 存成常用"
    assert dlg.toggle_preset() == ["height forward"] and dlg.preset_btn.cget("text") == "★ 取消常用"
    assert "height forward" in root.tk.splitlist(dlg.filter_entry.cget("values"))
    dlg.filter_var.set("")
    dlg._fill_list()
    assert dlg.preset_btn.instate(["disabled"])
    dlg.filter_var.set("height forward")                 # 從下拉選常用的 = 套用
    dlg.filter_entry.event_generate("<<ComboboxSelected>>")
    _upd(root)
    assert dlg.batch_list.size() == 3 and len(dlg.selected_batch()) == 2
    _audit_window(dlg, "AFM：存圖（常用篩選、欄位、趨勢圖）", root)
    out = os.path.join(tmp, "整批")
    os.makedirs(out)
    dlg.dir_var.set(out)
    dlg.vars["view"].set(RV.CORRECTED)
    dlg.vars["part"].set("image")
    dlg.refresh()
    got = {}
    assert dlg.run_batch(on_done=lambda B: got.update(B=B)) == 2
    assert pump(lambda: "B" in got, 90 * perf_factor()), "整批沒有做完"
    B = got["B"]
    assert not B["errors"] and B["trend"] and os.path.exists(B["trend"]) and B["csv"] and B["deck"], \
        (B["errors"], B["trend"], B["csv"])
    with open(B["csv"], encoding="utf-8-sig") as f:
        rows = list(_csv.reader(f))
    assert rows[0] == ["檔案", "分組", "厚度 (nm)"], rows[0]
    assert [r[1] for r in rows[1:]] == ["971", "972", "973"]
    html = open(B["deck"], encoding="utf-8").read()
    assert html.count("<section") == 3 + 1 + 3 and "趨勢圖：厚度 (nm)" in html, html.count("<section")
    assert "這次的欄位" in dlg.cols_lab.cget("text") and "【厚度 (nm)】" in dlg.cols_lab.cget("text")
    assert app.state["batch_decks"][0]["path"] == B["deck"] and app.state["batch_decks"][0]["n"] == 3
    assert dlg.remake_btn.instate(["!disabled"])
    with Image.open(B["trend"]) as im:
        assert im.size[0] > 600
    # 改設定、重做總表：不用重存每張圖
    n_files = len(os.listdir(out))
    dlg.cols_var.set("")
    dlg.trend_var.set("不畫")
    dlg.group_var.set("不分組")
    got.clear()
    assert dlg.remake_overview(on_done=lambda B: got.update(B=B))
    assert pump(lambda: "B" in got, 60 * perf_factor()), "重做總表沒有做完"
    B2 = got["B"]
    with open(B2["csv"], encoding="utf-8-sig") as f:
        rows2 = list(_csv.reader(f))
    assert rows2[0][0] == "檔案" and "分組" not in rows2[0] and len(rows2[0]) > 2 and "方法" in rows2[0], rows2[0]
    h2 = open(B2["deck"], encoding="utf-8").read()
    assert h2.count("<section") == 1 + 3 and B2["trend"] is None, h2.count("<section")
    assert len(os.listdir(out)) == n_files + 2, "重做只多了新的網頁簡報和 CSV（圖沒有重存）"
    assert len(app.state["batch_decks"]) == 2
    dlg.destroy()
    # 重開：常用的篩選還在
    dlg = ap.export_png()
    assert "height forward" in root.tk.splitlist(dlg.filter_entry.cget("values"))
    dlg.filter_var.set("height forward")
    dlg._fill_list()
    dlg.toggle_preset()
    assert not dlg.filter_presets() and dlg.preset_btn.cget("text") == "☆ 存成常用"
    dlg.destroy()
    # 3D 比較圖：2 × 2、自己選視角；分開存照這些視角
    w = ap.open_3d()
    assert w is not None and pump(lambda: w.full_done >= 1, 20 * perf_factor())
    d3 = w.save_view()
    assert isinstance(d3, PreviewSaveDialog) and isinstance(d3.p, View3DProvider)
    assert pump(lambda: d3.renders >= 1, 20 * perf_factor())
    prov = d3.p
    prov.layout_var.set(LAYOUTS["4"])
    for v, name in zip(prov.slot_vars, ("斜看", "斜看（另一邊）", "正上方", "現在的視角")):
        v.set(name)
    prov._grid_changed()
    assert prov.views() == ["斜看", "斜看（另一邊）", "正上方", "現在的視角"] and prov.slot_cbs[3].instate(["!disabled"])
    assert ap.st["v3d_grid"]["layout"] == "4"
    d3.vars["count"].set("grid")
    o3 = d3.refresh()
    assert o3 == _px(*SAMPLE_SIZES[d3.size_var.get()], prov.save_dpi())
    _audit_window(d3, "AFM：存 3D 畫面（比較圖的視角）", root)
    gp = d3.save(os.path.join(tmp, "四格.png"))
    assert pump(lambda: prov.jobs and prov.jobs[-1]["done"], 90 * perf_factor()) and prov.jobs[-1]["error"] is None
    with Image.open(gp) as im:
        assert im.size == o3
    d3 = w.save_view()
    assert pump(lambda: d3.renders >= 1, 20 * perf_factor())
    prov = d3.p
    assert prov.layout == "4" and prov.slot_vars[1].get() == "斜看（另一邊）", "記住版面和視角"
    d3.vars["count"].set("set3")
    d3.refresh()
    first = d3.save(os.path.join(tmp, "分開.png"))
    assert pump(lambda: prov.jobs and prov.jobs[-1]["done"], 120 * perf_factor()) and prov.jobs[-1]["error"] is None
    paths = prov.jobs[-1]["paths"]
    assert len(paths) == 4 and first == paths[0]
    assert [os.path.basename(p) for p in paths] == [f"分開_{slot_file(n)}.png" for n in prov.views()]
    for p in paths:
        with Image.open(p) as im:
            assert im.size == o3
    prov.set_grid("3", ["斜看", "正上方", "側面 x", "側面 y"])     # 回到預設（後面的測試用）
    w.destroy()
    for k in ("save_dlg", "save_recent", "batch_overview", "batch_filters", "batch_decks"):
        app.state.pop(k, None)
    _upd(root)


def _gui_v0290_samples(app, root, pump, pg):
    """v0.29：樣品頁示意圖的存圖預覽小視窗（剖面 / 俯視、期刊尺寸、標題；預覽寫的大小 = 存出來的大小）。"""
    import tempfile

    import numpy as np
    from PIL import Image
    from .gui.save_fig import SampleSaveDialog
    tmp = TMP.mkdtemp(prefix="magic_v0290s_")
    app.state["save_preview"] = True
    app.state.pop("save_dlg", None)
    st0 = pg.st.get("save_size")
    dlg = pg.save_visual()
    assert isinstance(dlg, SampleSaveDialog), "示意圖的存圖要先開預覽的小視窗"
    assert pump(lambda: dlg.renders >= 1, 20), "預覽沒有畫出來"
    _audit_window(dlg, "樣品：存示意圖（預覽）", root)
    im_both = np.asarray(dlg.prev_img.convert("RGB"), float)
    dlg.vars["what"].set("section")
    dlg.refresh()
    im_sec = np.asarray(dlg.prev_img.convert("RGB"), float)
    assert im_sec.shape != im_both.shape or np.abs(im_sec - im_both).mean() > 2, "只存剖面的預覽要和兩張不一樣"
    dlg.size_var.set("期刊單欄 89 mm")
    dlg._size_changed()
    out = dlg.refresh()
    dpi = max(600, int(app.settings.get("dpi", 200)))
    assert out[0] == int(89 / 25.4 * dpi), (out, dpi)
    assert "89 × 66 mm" in dlg.info.cget("text"), dlg.info.cget("text")
    dlg.show_title.set(True)
    dlg.title_var.set("示意圖預覽測試")
    dlg._apply_title()
    dlg.refresh()
    assert "示意圖預覽測試" in dlg.info.cget("text")
    fp = dlg.save(os.path.join(tmp, "示意圖預覽.png"))
    assert fp and os.path.exists(fp) and not dlg.winfo_exists(), "存完要關掉小視窗"
    with Image.open(fp) as im:
        assert im.size == out, (im.size, out)
    if st0 is None:
        pg.st.pop("save_size", None)
    else:
        pg.st["save_size"] = st0


def _gui_v0280(app, root, pump):
    """v0.28：存圖小視窗（預覽縮圖）：要存的（修正後 / 原始 / 對比）、只存其中一張、標題、大小（期刊尺寸）、格式；
    預覽和存出來的一樣大；圖會畫回原本的樣子；「每次先看預覽」可以關。"""
    import tempfile

    from PIL import Image
    from .core import rawview as RV
    from .gui.save_fig import SaveFigDialog
    tmp = TMP.mkdtemp(prefix="magic_v0280_")
    rp = app.pages["Raman"]
    app.segment.select("Raman")
    _upd(root)
    rp.features.select("石墨烯 G / 2D 峰")
    rp.select_analysis("石墨烯 G / 2D 峰")
    _upd(root)
    pick = [i for i in rp.data.tree.get_children() if "multilayer" in rp.data.tree.set(i, "name").lower()]
    assert pick, "Raman 範例資料裡找不到 multilayer"
    rp.data.tree.selection_set(pick[:1])
    panel = rp.panel()
    panel.vars["show_raw"].set(True)
    pump(lambda: rp.busy is None, 15)
    g0 = rp.gen
    rp.plot()
    assert pump(lambda: rp.gen > g0 and rp.busy is None and rp.last is not None, 30), "G / 2D 沒有畫完"
    _upd(root)
    n_axes = len([a for a in rp.right.fig.axes if a.get_visible() and (a.get_xlabel() or a.get_ylabel())])
    view0 = rp._view_now
    ov0 = dict(rp._ov())
    mode0 = rp.right.size_var.get()
    app.state["save_preview"] = True
    app.state.pop("save_dlg", None)                      # v0.30 起會記上次的選擇：從預設開始測
    dlg = rp.save_figure()
    assert isinstance(dlg, SaveFigDialog), "按「存圖」要先開預覽的小視窗"
    assert pump(lambda: dlg.renders >= 1, 20), "預覽沒有畫出來"
    assert dlg.out_px and dlg.out_px[0] > 100 and "存出來" in dlg.info.cget("text"), dlg.info.cget("text")
    assert dlg.last_ms < 1500 * perf_factor(), f"預覽畫太久（{dlg.last_ms:.0f} ms）"
    _audit_window(dlg, "存圖（預覽）", root)
    assert dlg.has_views and len(dlg.panels) == 2
    # 要存的：原始；範圍：只存第 2 張 → 預覽改變、圖畫回原本的樣子
    import numpy as _np
    im_all = _np.asarray(dlg.prev_img.convert("RGB"), float)
    dlg.view_var.set(RV.RAW)
    dlg.refresh()
    assert rp._view_now == view0, "預覽完要畫回原本的樣子"
    dlg.view_var.set(RV.BOTH)
    dlg.panel_var.set("1")
    dlg.refresh()
    im_one = _np.asarray(dlg.prev_img.convert("RGB"), float)
    assert im_one.shape != im_all.shape or _np.abs(im_one - im_all).mean() > 2, "只存一張的預覽要和整張不一樣"
    assert len([a for a in rp.right.fig.axes if a.get_visible() and (a.get_xlabel() or a.get_ylabel())]) == n_axes
    dlg.panel_var.set("all")
    # 標題：改字 → 圖上、預覽都改；取消勾 → 沒有標題
    dlg.show_title.set(True)
    dlg.title_var.set("預覽測試 {功能}")
    dlg._apply_title()
    assert rp.figure_title() == "預覽測試 石墨烯 G / 2D 峰", rp.figure_title()
    dlg.refresh()
    assert "預覽測試" in dlg.info.cget("text")
    dlg.show_title.set(False)
    dlg._title_toggled()
    assert rp.figure_title() == ""
    # 大小：期刊單欄 → 預覽寫的大小 = 89 mm × dpi
    dlg.size_var.set("期刊單欄 89 mm")
    dlg._size_changed()
    pump(lambda: False, 0.8)
    out = dlg.refresh()
    dpi = max(600, int(app.settings.get("dpi", 200)))
    assert abs(out[0] - 89 / 25.4 * dpi) < 0.02 * 89 / 25.4 * dpi, (out, dpi)
    assert "89 × 66 mm" in dlg.info.cget("text")
    # 存：和預覽寫的一樣大
    dlg.fmt_var.set("png")
    fp = dlg.save(os.path.join(tmp, "預覽存圖.png"))
    assert fp and os.path.exists(fp) and not dlg.winfo_exists(), "存完要關掉小視窗"
    with Image.open(fp) as im:
        assert abs(im.size[0] - out[0]) <= 3 and abs(im.size[1] - out[1]) <= 3, (im.size, out)
    assert rp._view_now == view0
    # 每次先看預覽：取消勾就不開小視窗（直接選檔名）
    dlg = rp.save_figure()
    assert pump(lambda: dlg.renders >= 1, 20)
    dlg.pref_var.set(False)
    dlg._pref_changed()
    assert app.state["save_preview"] is False
    dlg.destroy()
    app.state["save_preview"] = True
    # 還原：標題、大小、只看修正後
    rp._ov().pop("suptitle", None)
    if "suptitle" in ov0:
        rp._ov()["suptitle"] = ov0["suptitle"]
    rp.right.sync_title()
    rp.right.size_var.set(mode0)
    rp.right._style_changed()
    panel.vars["show_raw"].set(False)
    _upd(root)


def _gui_v0200(app, root, pump):
    """v0.20.0：精靈的「實際樣品」：示意圖的箭頭、每個算法的區塊（展開 / 收起）、marker 高度會變、帶入同配方紀錄、
    寫入後從紀錄表開「∑ 計算過程」；測試片的紀錄也有計算過程。"""
    from .etching import methods as MT_
    from .etching import store as _store
    from .gui.etch_methods_ui import ARROW_FIELD
    app.segment.select("Etching")
    _upd(root)
    ep = app.pages["Etching"]
    from .gui.widgets import WrapRow as _WR                  # Etching 頁的按鈕列只換行、不縮成圖示（Mac 小螢幕會卡住）
    icon_rows = [str(w) for top in (ep.left, ep.mid) for w in _walk_all(top)
                 if isinstance(w, _WR) and getattr(w, "_compact", None)]
    assert not icon_rows, f"Etching 頁還有會縮成圖示的按鈕列：{icon_rows}"
    mm = ep.data._more_menu()                                # 不常用的收進「⋯ 更多」
    try:
        got = [mm.entrycget(i, "label") for i in range(mm.index("end") + 1)]
    finally:
        mm.destroy()
    assert got == ["＃ 填樣品編號…", "◷ 修改歷史", "複製條件", "匯出 Excel"], got
    local = ep.data.csv_path()
    n0 = len(_store.read_log(local)) if os.path.exists(local) else 0
    wz = ep.data.new_record()
    wz._ignore_hover = True                                 # 你的滑鼠剛好停在算法小卡上也不影響測試
    wz._hover_method = None
    pump(lambda: False, 0.4)
    # v0.23：新增一筆 = ① 樣品種類（兩張大卡片）→ ② 怎麼量（小卡）→ ③ 必填（沒填 = 紅色）；其他收在 ④ 選填
    from . import gui as _gui_pkg                            # noqa: F401
    from .gui import theme as T_
    wz.toggle_fold("opt", False)
    wz.choose_kind("test")
    wz.choose_plan("marker")
    _upd(root)
    assert wz.current_plan() == "marker" and wz.vars["sio2_method"].get() == "marker"
    assert wz.kind_cards["test"][0].cget("bg") == wz.acc["main"], "選到的樣品種類要是主色"
    req = wz._spec["req"]
    assert req == ["steps", "mat_before", "mat_out", "marker_before", "marker_out"], req
    assert all(wz.widgets[k][1].winfo_manager() for k in req), "必填的格子要攤開"
    assert not wz.widgets["sio2_step"][1].winfo_manager() and not wz.widgets["bot_before"][1].winfo_manager(), \
        "其他量法、實際樣品的格子要收起來"
    for k in ("mat_out", "marker_out"):
        wz.vars[k].set("")
    wz._mark_fields()
    lab = wz.widgets["mat_out"][0]
    assert str(lab.cget("fg")).lower() == T_.ERROR.lower() and "＊" in lab.cget("text"), "沒填的必填要紅色、有 ＊"
    assert wz._need_chips["mat_out"].cget("text").startswith("✗"), wz._need_chips["mat_out"].cget("text")
    assert "marker" in wz.plan_what.cget("text")
    # v0.24：測試片的小卡也寫 ✓ 可以算 / 缺幾格；必填都填好 →「寫入紀錄」變綠色、前面加 ✓
    assert wz.test_chips["marker"].cget("text").startswith("缺"), wz.test_chips["marker"].cget("text")
    assert pump(lambda: wz.result is None and not getattr(wz, "_ready", False), 5)
    for k, v in dict(steps="30", mat_before="80", mat_out="45", marker_before="50", marker_out="53").items():
        wz.vars[k].set(v)
    assert pump(lambda: wz.result is not None and getattr(wz, "_ready", False), 5), wz.small.cget("text")
    assert wz.ok_btn.cget("text") == "✓ 寫入紀錄" and wz.ok_btn._tip_label == "寫入紀錄"
    assert pump(lambda: str(wz.ok_btn.cget("style")) == "Ready.TButton", 3), "閃完要停在綠色"
    wz._mark_fields()
    assert wz.test_chips["marker"].cget("text") == "✓ 可以算" and wz.test_chips["inside"].cget("text").startswith("缺")
    wz.vars["mat_out"].set("")
    assert pump(lambda: not wz._ready and wz.ok_btn.cget("text") == "寫入紀錄", 5), "少一格就變回原本的按鈕"
    _audit_window(wz, "Etching 精靈（測試片，marker 當基準）", root)
    wz.choose_plan("inside")
    _upd(root)
    assert wz._spec["req"] == ["steps", "mat_step"] and wz.widgets["mat_step"][1].winfo_manager()
    assert not wz.widgets["mat_out"][1].winfo_manager(), "圖案內台階：H_out 收到選填"
    wz.toggle_fold("opt", True)
    _upd(root)
    assert wz.widgets["mat_out"][1].winfo_manager() and wz.widgets["sio2_step"][1].winfo_manager(), "打開選填：其他格子都在"
    assert "格" in wz.opt_head.summary.cget("text")
    _audit_window(wz, "Etching 精靈（測試片，選填打開）", root)
    wz.toggle_fold("opt", False)
    wz.choose_plan("custom")
    _upd(root)
    assert wz.custom_box.winfo_manager() and wz.current_plan() == "custom", "自訂：要能自己選 SiO2 / 材料的量法"
    wz.choose_plan("marker")
    _upd(root)
    assert not wz.custom_box.winfo_manager()
    wz.toggle_fold("proc", True)
    _upd(root)
    assert wz.proc_grid.winfo_manager() and wz.widgets["instrument"][1].winfo_ismapped()
    _audit_window(wz, "Etching 精靈（製程條件打開）", root)
    wz.toggle_fold("proc", False)
    _upd(root)
    assert not wz.proc_grid.winfo_manager() and "點一下修改" in wz.proc_head.summary.cget("text")
    wz.vars["sample_kind"].set("stack")                      # 直接改值（例如復原暫存）也要跟著換
    _upd(root)
    assert pump(lambda: wz.left_stack.winfo_manager() and not wz.left_test.winfo_manager(), 3), "左邊要換成蝕刻前 / 後的剖面圖"
    wz.choose_kind("stack")
    wz.choose_plan("auto")
    _upd(root)
    assert wz.kind_cards["stack"][0].cget("bg") == wz.acc["main"]
    assert wz.widgets["bot_before"][1].winfo_manager() and wz.widgets["ph_after"][1].winfo_manager(), "自動：量到的都可以填"
    assert not wz.widgets["mat_out"][1].winfo_manager(), "實際樣品：測試片的格子要收起來"
    assert pump(lambda: wz.result is None and "還不能算" in wz.small.cget("text"), 5), wz.small.cget("text")
    for k, v in dict(material="hBN", instrument="RIE", rf_power="58", steps="45", bot_before="59.1", top_before="33.8",
                     marker_before="50", bot_out="45.0", tot_out="78.8", marker_out="63.6", ph_before="351.5, 351.5",
                     pm_before="349.5", ph_after="329.7", pm_after="300.0", meas_width="3 um", name="selftest").items():
        wz.vars[k].set(v)
    wz.vars["marker_resist"].set("half")
    wz._stack_opts_changed()
    assert pump(lambda: wz.result is not None and wz.result.stack is not None, 5), wz.small.cget("text")
    _near(wz.result.r_mat, 27.7 / 45, 1e-9, "實際樣品 R1 的 r_hBN")
    st = wz.result.stack
    assert st.primary.key == "R1b" and st.block("R2").ok and "再 51 s" in wz.explain.get("1.0", "end")
    _audit_window(wz, "Etching 精靈（實際樣品）", root)
    # ② 的小卡：★ 現在用、✓ 可以算、缺幾格，點一下就換；滑鼠停上去亮那個算法的量
    assert "★" in wz.method_chips["R1b"].cget("text") and "R1" in wz.method_now.cget("text"), wz.method_now.cget("text")
    assert "✓" in wz.method_chips["R2"].cget("text"), wz.method_chips["R2"].cget("text")
    assert "缺" in wz.method_chips["R4"].cget("text") and "R1b" in wz.method_chips["auto"].cget("text")
    wz.choose_plan("R2")
    assert pump(lambda: wz.result is not None and wz.result.stack.primary.key == "R2", 5), "點 R2 要改用 R2"
    assert "R2" in wz.method_now.cget("text") and "你選的" in wz.method_now.cget("text"), wz.method_now.cget("text")
    assert wz.plan_chips[("stack", "R2")][0].cget("bg") == wz.acc["main"]
    # 選了 R2：必填只有 R2 要的格子，其他收在選填；圖上只畫 R2 的箭頭
    assert wz._spec["req"] == ["steps", "ph_after", "pm_after"], wz._spec["req"]
    assert not wz.widgets["bot_before"][1].winfo_manager() and wz.widgets["ph_after"][1].winfo_manager(), \
        "選了 R2：用不到的 T_bot 要收起來、要用的 P_h 要留著"
    assert not wz.widgets["r_sio2_ref"][1].winfo_manager() and not wz.ref_btn.winfo_manager()
    assert wz.stack_canvas.only == set(MT_.method_arrows("R2"))
    _audit_window(wz, "Etching 精靈（實際樣品，R2）", root)
    wz.choose_plan("R3b")
    _upd(root)
    assert wz.widgets["r_sio2_ref"][1].winfo_manager() and wz.widgets["bot_out"][1].winfo_manager()
    assert wz.ref_btn.winfo_manager(), "R3 要用以前的 r_SiO2：「⤓ 帶入同配方的紀錄」要在旁邊"
    last2 = app.state.get("etch_last2", {})                  # v0.24：記住樣品種類、怎麼量，下次新增直接停在這裡
    assert last2.get("sample_kind") == "stack" and last2.get("primary_method") == "R3b", last2
    assert app.state["etch_form"]["open"] == {"opt": False, "proc": False, "om": False}, app.state["etch_form"]
    assert not wz.widgets["ph_after"][1].winfo_manager(), "R3 用不到的光阻台階收到選填"
    wz.toggle_fold("opt", True)
    _upd(root)
    assert wz.widgets["ph_after"][1].winfo_manager() and wz._marker_resist_cb.winfo_manager()
    assert wz.stack_canvas.only == set(MT_.method_arrows("R3b"))
    _audit_window(wz, "Etching 精靈（實際樣品，選填打開）", root)
    wz.toggle_fold("opt", False)
    # 每個算法的推導動畫：按一下就自動播；先介紹每個量（圖上只亮那一支箭頭），再推導，最後代入數字
    from .gui.etch_methods_ui import MethodAnimDialog as _MAD
    _MAD.intro_default = True
    dlg = wz.open_method_anim("R1b")
    _upd(root)
    assert dlg.playing and dlg.play_btn.cget("text") == "‖ 暫停", "按「▶ 這個算法怎麼算」要直接開始播（一鍵）"
    dlg.stop()
    steps = dlg.steps()
    cards = MT_.param_cards("R1b")
    n_intro = len(dlg.intro_steps())
    assert n_intro == len(cards) and [c["key"] for c in cards][-1] == "t", cards
    assert len(steps) == n_intro + len(MT_.DERIVE["R1b"]) + 1
    s0 = dlg.go(0)
    assert dlg.diagram.winfo_manager() and dlg.diagram.highlight == {("before", "T_bot")}, dlg.diagram.highlight
    assert "物理意義" in dlg.caption.cget("text") and "為什麼要它" in dlg.caption.cget("text")
    assert "① 要量的量 1 /" in dlg.phase_lab.cget("text") and "T_bot = 59.10" in dlg.formula.get("1.0", "end")
    assert dlg.diagram.only == set(MT_.method_arrows("R1b")), "推導動畫只畫這個算法用到的箭頭"
    longest = max(range(n_intro), key=lambda k: len(steps[k]["caption"]))
    dlg.go(longest)
    _audit_window(dlg, "這個算法怎麼算（介紹每個量，字最多的一步）", root)
    dlg.go(n_intro - 1)                                     # 蝕刻時間：沒有箭頭 → 小圖
    assert dlg.icon.winfo_manager() and not dlg.diagram.winfo_manager() and dlg.icon.key == "t"
    dlg.go(len(steps) - 1)
    txt = dlg.formula.get("1.0", "end")
    assert "d_h = (T_bot − T_m) − (H_bot − H_m)" in txt and "d_h = (59.10 − 50.00)" in txt, txt
    assert "③ 代入你的數字" in dlg.phase_lab.cget("text")
    _audit_window(dlg, "這個算法怎麼算（動畫）", root)
    dlg.go(n_intro + 1)
    assert dlg.anim.winfo_manager() and dlg.anim.stage == 2
    dlg.intro.set(False)                                    # 取消「先介紹每個量」：直接從推導開始
    dlg._intro_changed()
    assert len(dlg.steps()) == len(MT_.DERIVE["R1b"]) + 1 and dlg.i == 0
    dlg.intro.set(True)
    dlg._intro_changed()
    assert _MAD.intro_default is True
    t1 = dlg.step_ms(steps[0])                              # 播放速度：2× 每一步停的時間減半
    assert t1 <= 7000, f"1× 一步不能停太久（{t1} ms）"
    dlg.speed.set("2×")
    dlg._speed_changed()
    assert abs(dlg.step_ms(steps[0]) - t1 / 2) <= 1 and _MAD.speed_default == "2×"
    dlg.speed.set("1×")
    dlg._speed_changed()
    dlg.step_ms = lambda s: 40                              # 一鍵播到最後（測試時每一步只停 40 ms）
    dlg.play()
    assert pump(lambda: dlg.finished, 10), f"自動播沒有播完：第 {dlg.i + 1} / {len(dlg.steps())} 步"
    assert dlg.i == len(dlg.steps()) - 1 and dlg.play_btn.cget("text") == "↻ 再播一次"
    dlg.set_method("R4")
    assert "還缺" in "\n".join(dlg.steps()[-1]["nums"])
    dlg.toggle_play()
    pump(lambda: False, 0.3)
    dlg.stop()
    dlg.close()
    wz.choose_method("auto")
    assert pump(lambda: wz.result is not None and wz.result.stack.primary.key == "R1b", 5)
    wz._method_hover("R3b")
    assert wz.stack_canvas.highlight == set(wz.result.stack.block("R3b").arrows)
    wz._method_hover(None)
    # 流程分頁：② 探針掃過去、上面的 profile 標出量到的台階；③ 蝕刻；④ 再掃一次
    wz.select_sstage(1)
    wz.play_sstage()
    assert pump(lambda: wz.stack_anim.tip is not None and wz.stack_anim.tip >= 1.0, 8), "② 的探針動畫沒有跑完"
    _upd(root)
    wz.stack_anim.redraw()
    keys = {k for *_, k in wz.stack_anim._hit}
    assert {("before", "T_bot"), ("before", "T_top"), ("before", "P_h")} <= keys, keys
    _audit_window(wz, "Etching 精靈（實際樣品，② 掃 AFM）", root)
    x0, y0, x1, y1, key = next(h for h in wz.stack_anim._hit if h[4] == ("before", "T_top"))

    class _E2:
        pass
    _E2.x, _E2.y = (x0 + x1) / 2, (y0 + y1) / 2
    wz.stack_anim._click(_E2)
    wz.select_sstage(2)
    wz.play_sstage()
    assert pump(lambda: wz.stack_anim.tau >= 1.0, 8), "③ 的蝕刻動畫沒有跑完"
    wz.select_sstage(3)
    _upd(root)
    wz.stack_anim.redraw()
    assert {("after", "H_bot"), ("after", "H_tot")} <= {k for *_, k in wz.stack_anim._hit}
    wz.play_stack_all()
    pump(lambda: False, 0.5)
    assert wz.sstage in (0, 1)
    wz.stop_stack()
    wz.select_sstage(4)
    tour = wz.start_tour()
    from .gui import guide as _guide
    assert tour.steps is _guide.DIALOG_STEPS["EtchWizardStack"], "實際樣品的「帶我走一次」要用實際樣品的步驟"
    tour.finish()
    _upd(root)
    wz._hi_field = None                                     # 上面點過動畫裡的名字（游標跳到那一格）：回到「亮主要算法」
    wz._stack_highlight()
    # 示意圖：主要算法用到的箭頭是紅的；游標到某一格 → 那支箭頭；點箭頭 → 跳到那一格
    cv = wz.stack_canvas
    cv.redraw()
    assert ("after", "H_bot") in cv.highlight and "bot_before" in cv.filled
    assert {k for *_, k in cv._hit} >= {("before", "T_bot"), ("before", "T_top"), ("after", "H_tot"), ("after", "P_m")}
    wz._focus("ph_after")
    assert cv.highlight == {("after", "P_h")}
    x0, y0, x1, y1, key = next(h for h in cv._hit if h[4] == ("after", "H_m"))
    cv.redraw()

    class _E:
        pass
    _E.x, _E.y = (x0 + x1) / 2, (y0 + y1) / 2
    cv._click(_E)
    _upd(root)
    assert ARROW_FIELD[key] == "marker_out"
    # marker 高度會變
    assert not wz.widgets["marker_delta"][1].winfo_manager()
    wz.vars["marker_mode"].set("delta")
    wz._stack_opts_changed()
    wz.vars["marker_delta"].set("2")
    assert pump(lambda: wz.result is not None and abs(wz.result.d_mat - 25.7) < 1e-6, 5), wz.result and wz.result.d_mat
    assert wz.widgets["marker_delta"][1].winfo_manager()
    wz.vars["marker_mode"].set("fixed")
    wz._stack_opts_changed()
    assert pump(lambda: wz.result is not None and abs(wz.result.d_mat - 27.7) < 1e-6, 5)
    ref = wz.fill_reference()
    assert ref is not None and set(ref) == {"sio2", "resist", "width"}
    # 每個算法的區塊
    md = wz.open_methods()
    _upd(root)
    _audit_window(md, "計算過程（每個算法，收起來）", root)
    v = md.view
    assert len(v.sections) == len(st.blocks) == 7
    opened = [s.block.key for s in v.sections if s.open]
    assert opened == ["R1b"], f"預設只展開主要的算法：{opened}"
    v.expand_all(True)
    _upd(root)
    assert all(s.open and s.body is not None for s in v.sections)
    assert all(getattr(s, "anim_btn", None) is not None for s in v.sections), "每個算法的區塊都要有「▶ 看這個算法怎麼算」"
    # 每個量一張卡：小圖只亮那一支箭頭；游標停在卡上，上面的大圖只亮那一個
    sec = v.sections[0]
    assert [c["key"] for c in sec.cards.cards] == [c["key"] for c in sec.block.params] and sec.cards.rows
    row, th, c0 = sec.cards.rows[0]
    assert th.only == {c0["arrow"]} and th.phases == (c0["arrow"][0],)
    assert any("= 59.10" in w.cget("text") for w in row.winfo_children() if w.winfo_class() == "Label")
    sec.cards._hover(c0["arrow"])
    big = sec.body.winfo_children()[0]
    assert big.highlight == {c0["arrow"]}, big.highlight
    sec.cards._hover(None)
    assert big.highlight == set(sec.block.arrows)
    _audit_window(md, "計算過程（每個算法，全部展開）", root)
    assert "d_h = (59.10 − 50.00) − (45.00 − 63.60)" in v.sections[0].text.get("1.0", "end")
    v.expand_all(False)
    assert not any(s.open for s in v.sections)
    full = v.copy_all()
    assert "【總表】" in full and "R2　光阻當尺" in full and "順便得到" in full and "為什麼要它" in full
    md.destroy()
    wz.save()
    assert pump(lambda: ep.data.df is not None and len(ep.data.df) == n0 + 1, 10), "實際樣品的紀錄沒有寫進去"
    last = ep.data.df.iloc[-1]
    assert str(last["Material method"]) == "stack:R1b" and abs(float(last["R_hBN(nm/sec)"]) - 27.7 / 45) < 1e-6, last
    # 紀錄表 → ∑ 計算過程（用存下來的輸入重算）
    ep.data.tree.selection_set([str(n0 + 1)])
    _upd(root)
    md = ep.data.show_methods()
    assert md is not None and md.view.sections[0].block.key == "R1b"
    _audit_window(md, "紀錄表的計算過程", root)
    md.destroy()
    # 趨勢的文字結果：列出每一筆的計算過程
    ep.features.select("蝕刻速率趨勢")
    g0 = ep.gen
    ep.plot()
    assert pump(lambda: ep.gen > g0 and ep.busy is None and ep.last is not None, 30)
    assert "每一筆的計算過程" in ep.last["result"].text and "主要算法：R1" in ep.last["result"].text
    # 修改那一筆：欄位、樣品情境都帶回來
    wz = ep.data.edit_selected()
    wz._ignore_hover = True
    pump(lambda: False, 0.4)
    assert wz.is_stack() and wz.vars["bot_before"].get() == "59.1" and wz.widgets["bot_before"][1].winfo_manager()
    wz.vars["sample_kind"].set("test")
    wz._kind_changed()
    _upd(root)
    assert wz.kind_cards["test"][0].cget("bg") == wz.acc["main"] and wz.left_test.winfo_manager() \
        and not wz.left_stack.winfo_manager()
    assert not wz.widgets["bot_before"][1].winfo_manager(), "換成測試片：實際樣品的格子要收起來"
    # 測試片：圖上只畫選的量法用到的量；「▶ 這個量法怎麼算」一步一步播
    wz.vars["sio2_method"].set("marker")
    wz.vars["mat_method"].set("inside")
    wz._method_changed()
    assert wz.canvas.only >= {"marker_out", "mat_step"} and "sio2_step" not in wz.canvas.only, wz.canvas.only
    ta = wz.open_test_anim()
    _upd(root)
    assert ta.playing, "按「▶ 這個量法怎麼算」要直接開始播"
    ta.stop()
    n = len(ta.steps())
    ni = len(ta.intro_steps())
    assert ni == len(MT_.param_cards_test("marker", "inside"))
    assert n == ni + len(MT_.DERIVE_TEST_SIO2["marker"]) + len(MT_.DERIVE_TEST_MAT["inside"]) + 1
    s0 = ta.go(0)
    assert s0["card"]["key"] == "mat_step" and ta.sch.highlight == {"mat_step"} and ta.sch.stage == 6
    assert "物理意義" in ta.caption.cget("text")
    _audit_window(ta, "這個量法怎麼算（測試片，介紹每個量）", root)
    ta.go(n - 1)
    assert "d_SiO2 = H_m,out − T'_m" in ta.formula.get("1.0", "end")
    _audit_window(ta, "這個量法怎麼算（測試片）", root)
    ta.go(ni + 3)
    ta.close()
    wz.close()
    ep.data.tree.selection_set([str(n0 + 1)])
    _upd(root)
    assert ep.data.delete_selected(confirm=False) == 1
    assert pump(lambda: ep.data.df is not None and len(ep.data.df) == n0, 10)
    last2 = dict(app.state.get("etch_last2", {}))          # 後面的測試開精靈要回到測試片
    last2["sample_kind"] = "test"
    app.state["etch_last2"] = last2
    # Raman 背景扣除：取消「顯示原始」→ 只剩扣背景後的一張圖；再打開 → 兩張
    app.segment.select("Raman")
    _upd(root)
    rp = app.pages["Raman"]
    rp.features.select("背景扣除")
    _upd(root)
    pick = [i for i in rp.data.tree.get_children() if "multilayer" in rp.data.tree.set(i, "name").lower()]
    assert pick, "Raman 範例資料裡找不到 multilayer"
    rp.data.tree.selection_set(pick[:1])
    for show, n_ax in ((False, 1), (True, 2)):
        pump(lambda: rp.busy is None, 15)
        rp.panel().vars["show_raw"].set(show)
        g0 = rp.gen
        rp.plot()
        assert pump(lambda: rp.gen > g0 and rp.busy is None and rp.last is not None, 30), "背景扣除沒有畫完"
        _upd(root)
        axes = [a for a in rp.right.fig.axes if a.get_visible() and a.get_xlabel() + a.get_ylabel()]
        assert len(axes) == n_ax, f"背景扣除「顯示原始」= {show}：應該 {n_ax} 張圖，實際 {len(axes)}"
        _LAYOUT_EXTRA.extend(_layout_audit(rp.mid, f"Raman 背景扣除（顯示原始 = {show}）"))


def _gui_rawview(app, root, pump):
    """原始 / 修正後：顯示原始開關、存圖選修正後 / 原始 / 對比；圖上按右鍵加 / 刪峰標註、雙擊改標題，Ctrl+Z / Ctrl+Y 照順序復原；
    AFM 看原始（整平前）、存對比。"""
    from PIL import Image
    from .core import rawview as RV
    from .gui import page as PG
    tmp = TMP.mkdtemp(prefix="magic_raw_")
    app.segment.select("Raman")
    _upd(root)
    rp = app.pages["Raman"]
    rp.features.select("石墨烯 G / 2D 峰")
    _upd(root)
    pick = [i for i in rp.data.tree.get_children() if "multilayer" in rp.data.tree.set(i, "name").lower()]
    assert pick, "Raman 範例資料裡找不到 multilayer"
    rp.data.tree.selection_set(pick[:1])
    panel = rp.panel()

    def replot():
        pump(lambda: rp.busy is None, 15)
        g0 = rp.gen
        rp.plot()
        assert pump(lambda: rp.gen > g0 and rp.busy is None and rp.last is not None, 30), "G / 2D 沒有畫完"
        _upd(root)

    def axes():
        return [a for a in rp.right.fig.axes if a.get_visible() and (a.get_xlabel() or a.get_ylabel())]
    panel.vars["show_raw"].set(True)
    replot()
    assert len(axes()) == 2 and rp._view_now == RV.BOTH
    panel.vars["show_raw"].set(False)
    replot()
    assert len(axes()) == 1 and rp._view_now == RV.CORRECTED and "扣背景後" in axes()[0].get_ylabel()
    _LAYOUT_EXTRA.extend(_layout_audit(rp.mid, "Raman G / 2D（只看修正後）"))
    # 存圖：三種
    m = rp._save_menu()
    labels = [m.entrycget(i, "label") for i in range(m.index("end") + 1)]
    m.destroy()
    assert len(labels) == 3 and labels[0].startswith("存修正後") and "現在畫的" in labels[0], labels
    sizes = {}
    for v in RV.VIEWS:
        fp = rp._save_figure(v, os.path.join(tmp, f"g2d_{v}.png"))
        assert fp and os.path.getsize(fp) > 2000, f"存圖（{v}）沒有存出來"
        sizes[v] = Image.open(fp).size
        assert rp._view_now == RV.CORRECTED and len(axes()) == 1, "存完要畫回原本的樣子（只看修正後）"
    assert sizes[RV.BOTH][1] > sizes[RV.CORRECTED][1] * 1.1 or sizes[RV.BOTH] != sizes[RV.CORRECTED], sizes
    # 好幾張圖：可以只存其中一張（放大成一整張、保留它的標題）；工具列的 ⇩ 也走同一個存圖
    panel.vars["show_raw"].set(True)
    replot()
    m = rp._save_menu()
    labels = [m.entrycget(i, "label") for i in range(m.index("end") + 1) if m.type(i) == "command"]
    m.destroy()
    assert any("只存其中一張" in t for t in labels) and sum(t.startswith("　") for t in labels) == 2, labels
    fp1 = rp._save_figure(path=os.path.join(tmp, "panel2.png"), panel=1)
    assert fp1 and len(axes()) == 2, "只存一張之後要畫回原本的兩張"
    assert rp.right.toolbar.save_cb == rp.save_figure
    panel.vars["show_raw"].set(False)
    replot()
    saved = PG.filedialog.asksaveasfilename
    seen = {}
    PG.filedialog.asksaveasfilename = lambda *a, **k: (seen.update(k), os.path.join(tmp, "named.png"))[1]
    try:
        assert rp._save_figure(RV.RAW) and os.path.exists(os.path.join(tmp, "named.png"))
    finally:
        PG.filedialog.asksaveasfilename = saved
    assert seen.get("initialfile", "").endswith("_原始.png"), seen.get("initialfile")
    # 右鍵：在 2D 峰加一個標註 → Ctrl+Z → Ctrl+Y；刪掉 → Ctrl+Z
    ax = axes()[0]
    defs0 = [d["id"] for d in rp.peak_label_defs()]
    x0 = 2350.0
    px, py = ax.transData.transform((x0, sum(ax.get_ylim()) / 2))
    ev = _Ev(px, py, 3)
    ev.inaxes, ev.xdata, ev.ydata = ax, x0, sum(ax.get_ylim()) / 2
    m = rp.fig_menu(ev, popup=False)
    items = [m.entrycget(i, "label") if m.type(i) in ("command", "cascade") else "" for i in range(m.index("end") + 1)]
    k = next((i for i, t in enumerate(items) if "在這裡加峰標註" in t), None)
    assert k is not None, items
    assert any("收起原始圖" in t or "顯示原始圖" in t for t in items) and any("標題" in t for t in items), items
    m.invoke(k)
    _upd(root)
    new = [d for d in rp.peak_label_defs() if d["id"] not in defs0]
    assert len(new) == 1, "右鍵「在這裡加峰標註」沒有加上去"
    nid = new[0]["id"]
    _upd(root)
    anns = [t for t in rp.right.tools.texts() if t.magic_key.startswith(f"peak:{nid}:")]
    assert anns, "新加的峰標註沒有畫在圖上"
    assert rp.undo() and nid not in [d["id"] for d in rp.peak_label_defs()], "Ctrl+Z 沒有拿掉剛加的峰標註"
    assert rp.redo() and nid in [d["id"] for d in rp.peak_label_defs()], "Ctrl+Y 沒有放回峰標註"
    _upd(root)
    ann = next(t for t in rp.right.tools.texts() if t.magic_key.startswith(f"peak:{nid}:"))
    bb = ann.get_window_extent()
    ev = _Ev((bb.x0 + bb.x1) / 2, (bb.y0 + bb.y1) / 2, 3)
    ev.inaxes = ann.axes
    m = rp.fig_menu(ev, popup=False)
    items = [m.entrycget(i, "label") if m.type(i) in ("command", "cascade") else "" for i in range(m.index("end") + 1)]
    k = next((i for i, t in enumerate(items) if "刪除峰標註" in t), None)
    assert k is not None, items
    m.invoke(k)
    _upd(root)
    assert nid not in [d["id"] for d in rp.peak_label_defs()], "右鍵「刪除峰標註」沒有刪掉"
    rp.peak_rename(rp.peak_label_defs()[0]["id"], "G 峰")
    assert rp.peak_label_defs()[0]["text"] == "G 峰"
    assert rp.undo() and rp.peak_label_defs()[0]["text"] != "G 峰", "改峰標註文字也要能復原"
    assert rp.undo() and nid in [d["id"] for d in rp.peak_label_defs()], "Ctrl+Z 沒有放回刪掉的峰標註"
    rp.peak_delete(nid)
    # 參數和圖的改動照順序復原：先改參數（顯示原始）→ 再加標註 → Ctrl+Z 先拿掉標註、再改回參數
    panel.vars["show_raw"].set(True)
    replot()
    d2 = rp.peak_add(1800.0, "順序測試")
    assert rp.undo() and d2["id"] not in [d["id"] for d in rp.peak_label_defs()]
    assert rp.undo() and panel.vars["show_raw"].get() is False, "第二次 Ctrl+Z 要改回「顯示原始」"
    replot()
    # 雙擊標題：改成別的字 → Ctrl+Z 回來
    ax = axes()[0]
    t0 = ax.get_title()
    assert t0, "只看修正後時，檔名標題要在這張圖上"
    bb = ax.title.get_window_extent()
    ev = _Ev((bb.x0 + bb.x1) / 2, (bb.y0 + bb.y1) / 2, 1)
    assert rp.edit_title_at(ev, "自我測試標題") == "ax"
    _upd(root)
    assert axes()[0].get_title() == "自我測試標題"
    assert rp.undo()
    _upd(root)
    assert axes()[0].get_title() == t0, (axes()[0].get_title(), t0)
    panel.vars["show_raw"].set(True)
    replot()
    # 圖上面的「▴ 收起原始圖」「＃ 隱藏標題」
    rf = rp.right
    sh_ = rf.style_head                                      # v0.64：這一列畫在 Canvas 上（真的按鈕不排出來）
    assert sh_.is_visible(rf.raw_btn) and rf.raw_btn.cget("text") == "▴ 收起原始圖", rf.raw_btn.cget("text")
    assert sh_.is_visible(rf.title_btn) and rf.title_btn.cget("text") == "＃ 隱藏標題"
    _upd(root)
    assert sh_.box_of(rf.raw_btn) is not None and sh_.box_of(rf.title_btn) is not None, "按鈕要畫出來"
    bx_ = sh_.box_of(rf.title_btn)
    assert bx_[2] <= sh_.winfo_width() + 1, (bx_, sh_.winfo_width())
    _LAYOUT_EXTRA.extend(_layout_audit(rf.style_head, "Raman 圖上面的按鈕列（收起原始圖、隱藏標題）"))
    g0 = rp.gen
    rf.raw_btn.invoke()
    assert pump(lambda: rp.gen > g0 and rp.busy is None and len(axes()) == 1, 20), "按「▴ 收起原始圖」要只剩分析完的圖"
    _upd(root)
    assert rf.raw_btn.cget("text") == "▾ 顯示原始圖" and axes()[0].get_title(), "收起原始圖後，標題要在分析完的圖上"
    for want_ in ("＃ 顯示標題", "＃ 隱藏標題"):                 # 點畫出來的按鈕 = 按真的按鈕（換字後自動重畫）
        bx_ = sh_.box_of(rf.title_btn)
        sh_._click(_MouseEv((bx_[0] + bx_[2]) / 2, (bx_[1] + bx_[3]) / 2))
        _upd(root)
        assert rf.title_btn.cget("text") == want_, rf.title_btn.cget("text")
    rf.title_btn.invoke()
    _upd(root)
    assert not axes()[0].get_title() and rf.title_btn.cget("text") == "＃ 顯示標題", "按「＃ 隱藏標題」標題要不見"
    fp = rp._save_figure(RV.CORRECTED, os.path.join(tmp, "notitle.png"))
    assert fp and os.path.getsize(fp) > 2000
    assert rp.undo() and axes()[0].get_title(), "Ctrl+Z 要把標題放回來"
    _upd(root)
    rf.raw_btn.invoke()
    assert pump(lambda: rp.busy is None and len(axes()) == 2, 20), "再按一下要打開原始圖"
    # AFM：看原始（整平前）、存處理後 / 原始 / 對比
    pg = app.pages["AFM"]
    if pg.img is not None:
        app.segment.select("AFM")
        _upd(root)
        pg.raw_var.set(True)
        pg._raw_changed()
        _upd(root)
        assert "原始" in pg.ax_img.get_title(loc="left"), pg.ax_img.get_title(loc="left")
        out = {v: pg.export_png(os.path.join(tmp, f"afm_{v}.png"), view=v) for v in RV.VIEWS}
        assert all(os.path.getsize(f) > 2000 for f in out.values())
        assert Image.open(out[RV.BOTH]).size[0] > Image.open(out[RV.CORRECTED]).size[0] * 0.9
        assert "原始" in pg.ax_img.get_title(loc="left"), "存完要回到原本看的（原始）"
        m = pg._png_menu()
        labels = [m.entrycget(i, "label") for i in range(m.index("end") + 1) if m.type(i) == "command"]
        m.destroy()
        assert any("影像" in t for t in labels) and any("profile" in t for t in labels), labels
        fi = pg.export_png(os.path.join(tmp, "afm_img.png"), view=RV.CORRECTED, part="image")
        fa = pg.export_png(os.path.join(tmp, "afm_all.png"), view=RV.CORRECTED)
        assert Image.open(fi).size[1] < Image.open(fa).size[1], "只存影像要比整張矮"
        pg.raw_var.set(False)
        pg._raw_changed()
        _upd(root)
        assert "原始" not in pg.ax_img.get_title(loc="left")


def _gui_warm(app, root, pump):
    """v0.16.0：空檔先把還沒顯示過的頁面排版、建好（藏在現在這一頁下面）；使用者正在用時不做；做完不能露出來。"""
    cur = app.current
    others = [p for k, p in app.pages.items() if p is not cur]
    assert others, "要有別的頁面"
    full = next((p for p in others if getattr(p, "full", False)), None)
    # v0.64：Flake 在自己的視窗（藏著時排不了版）：暖身直接跳過、不會把視窗打開；這裡測主視窗的頁面
    p = next((x for x in others if not getattr(x, "full", False)), others[0])
    fl_shown0 = app.flake_shown()
    assert pump(lambda: all(getattr(x, "busy", None) is None for x in app.pages.values()), 20)
    p._warmed = False
    app._last_input = time.monotonic()                    # 剛按過鍵盤：晚一點再暖身
    app._warm_pages()
    assert not p._warmed, "使用者正在用：不要暖身"
    # v0.22.1：下拉選單打開時（grab 在 Tk 內部的 popdown 上），暖身不能出錯（以前 KeyError: 'popdown'）
    import tkinter as tk
    from tkinter import ttk as _ttk
    from .gui.widgets import focused, grab_active
    cb = _ttk.Combobox(root, values=["a", "b", "c"], state="readonly")
    cb.place(x=40, y=40)
    _upd(root)
    try:
        try:
            root.tk.call("ttk::combobox::Post", str(cb))
        except tk.TclError:
            pass
        _upd(root)
        focused(root)                                     # 焦點在 popdown 上也不能出錯
        if grab_active(root):
            p._warmed, p._warm_i = False, 0
            app._last_input = 0
            app._warm_pages()                             # 會出錯的地方：要安靜地晚一點再暖身
            assert not p._warmed and p._warm_i == 0, "下拉選單打開時不要暖身"
            p._warmed = True
    finally:
        try:
            root.tk.call("ttk::combobox::Unpost", str(cb))
        except tk.TclError:
            pass
        cb.destroy()
        _upd(root)
    app._last_input = 0
    for _ in range(len(list(p.frames())) + 1):               # 一次暖身一欄（左 / 中 / 右）
        if p._warmed:
            break
        app._last_input = 0
        app._warm_pages()
    assert p._warmed, "空檔要暖身還沒顯示過的頁面"
    _upd(root)
    assert all(not f.winfo_ismapped() for f in p.frames()), "暖身完的頁面要收起來（不能蓋住現在這一頁）"
    assert all(f.winfo_ismapped() for f in cur.frames()), "現在這一頁要一直看得到"
    if full is not None:
        full._warmed, full._warm_i = False, 0
        for _ in range(len(app.pages) + 2):
            app._last_input = 0
            app._warm_pages()
            if full._warmed:
                break
        assert full._warmed and app.flake_shown() == fl_shown0, "暖身不能把 Flake 定位視窗打開 / 關掉"


def _gui_startup_trace(app, root, pump):
    """v0.24：開軟體的紀錄（logs/startup.log）：慢的回呼、Tk 自己忙的空檔、每一段花多久；20 秒後把包裝拿掉。"""
    import tempfile
    import tkinter
    from .gui import startup_trace as ST
    orig = tkinter.CallWrapper.__call__
    fp = os.path.join(TMP.mkdtemp(prefix="magic_startup_"), "startup.log")
    tr = ST.StartupTrace(root, fp, seconds=30)
    t = time.perf_counter()
    time.sleep(0.01)
    tr.phase("載入測試", t)
    tr.mainloop_started()

    def slow_one():
        time.sleep(0.12)
    root.after(10, slow_one)
    assert pump(lambda: any("slow_one" in e[3] for e in tr.events), 5), tr.events
    assert tr.first_idle is not None, "要記下第一次空檔（視窗第一次畫完）"
    tr.note("建好 測試 頁", 0.08)
    w, why = tr.worst()
    assert w >= 0.1 and "slow_one" in why, (w, why)

    def small_one():                                   # v0.70：很多個小回呼加起來卡住，不能被算成「Tk 自己忙」
        time.sleep(0.02)
    def many_small():
        return any("很多個小回呼" in g[2] and "small_one" in g[2] for g in tr.gaps)
    for _try in range(2):                              # v0.77.0：雲端 Mac 軟體不在最前面時，計時器偶爾被系統拆開排 → 再排一次
        for _i in range(25):
            root.after(5, small_one)
        if pump(many_small, 5):
            break
    if not many_small():
        # v0.85：雲端 Mac 軟體不在最前面時，系統把計時器一個一個隔開排，心跳從來不會晚到（v0.77、v0.81、v0.85 各沒過一次，都和改動無關）。
        # 排程的時機測不準，就直接驗「判斷」本身：心跳晚了 0.5 秒、這 0.5 秒裡有 25 個小回呼 → 要算成「很多個小回呼」，不是「Tk 自己忙」。
        now_ = time.perf_counter()
        a_ = now_ - 0.5 - tr.t0
        with tr._lock:
            tr.small += [(a_ + k * 0.02, 0.018, small_one) for k in range(25)]
        tr._expect = now_ - 0.5
        n_gaps = len(tr.gaps)
        tr._beat()
        assert len(tr.gaps) > n_gaps and not any("Tk 自己忙" in g[2] for g in tr.gaps[n_gaps:]), tr.gaps
    assert many_small(), tr.gaps
    tr.finish()
    assert tkinter.CallWrapper.__call__ is orig, "記完要把 tkinter 的回呼包裝拿掉"
    assert pump(lambda: os.path.isfile(fp) and os.path.getsize(fp) > 0, 5), "startup.log 沒有寫進去"
    with open(fp, encoding="utf-8") as f:
        text = f.read()
    assert "載入測試" in text and "slow_one" in text and "建好 測試 頁" in text, text
    lines = ST.last_summary(fp)
    # v0.74.0：雲端 Mac 慢的時候 25 個 small_one 每個都比 slow_one（0.12 s）久，「最慢的幾件事」只列得下前 5 名 →
    # 不指定是哪一個，只要求列出來的是這裡排的回呼（v0.72.0 Mac 就是這樣沒過）
    assert lines and lines[0].startswith("最近一次開軟體") and \
        any(("slow_one" in ln or "small_one" in ln) for ln in lines), lines


def _gui_v0140(app, root, pump):
    """v0.14.0：開始卡片、參數「進階設定」＋復原（Ctrl+Z）、分析範本、處理方法、整批、即時更新；
    AFM：粗糙度 / 顆粒、結果固定在上面、校正收起來、線的復原。"""
    import glob
    import json as _json
    import shutil
    import numpy as np
    from . import __version__
    from .gui import recent
    from .gui.app import min_window
    app.segment.select("PPMS")
    _upd(root)
    pp = app.pages["PPMS"]
    pump(lambda: pp.busy is None, 15)
    a = next(x for x in pp.analyses if x.name == "R–T 與 Tc")
    pp.features.select(a.name)
    _upd(root)
    assert pp.current is a

    def plot_now(what):
        if not pp.data.selected_paths():
            kids = pp.data.tree.get_children()
            pp.data.tree.selection_set([i for i in kids if _wanted("PPMS", a, pp.data.tree.set(i, "name"))][:2]
                                       or list(kids)[:1])
        pump(lambda: pp.busy is None, 15)
        g0 = pp.gen
        pp.plot()
        assert pump(lambda: pp.gen > g0 and pp.busy is None and pp.last is not None and pp.last["analysis"] is a, 30), \
            f"{what}：沒有畫完（{pp.right.text.get('1.0', 'end').strip()[:200]}）"
    plot_now("R–T 與 Tc")

    # ---- 開始卡片：有資料夾就不顯示；沒有資料夾時放在圖區，最小視窗也放得下、按鈕都有說明
    pump(lambda: pp._plot_job is None and pp.busy is None, 10)    # 排隊中的重畫先做完（重畫時會收起卡片）
    assert pp.update_start() is False and (pp._start is None or not pp._start.shown), "已經有資料夾了：開始卡片不要蓋住圖"
    old = (pp.data.folder, pp.data.files)
    old_sel = tuple(pp.data.tree.selection())
    geo = root.geometry()
    try:
        pp.data.tree.selection_set(())                  # 和真的沒有資料夾一樣：沒有選檔案（不然中途重畫會收起卡片）
        pp.data.folder, pp.data.files = "", []
        assert pp.update_start() and pp._start.shown, "沒有資料夾時要顯示開始卡片"
        card = pp._start
        _upd(root)
        fp = pp.right                                   # v0.16：還沒有圖時收起圖的工具列、圖標題與樣式、文字結果
        assert fp._empty and not fp.toolbar.winfo_ismapped() and not fp.style_head.winfo_ismapped() and \
            str(fp._txtf) not in [str(x) for x in fp.vpaned.panes()], "還沒有圖：圖的工具列、圖標題與樣式、文字結果要收起來"
        assert card.winfo_ismapped() and card.pick_btn.winfo_ismapped() and card.demo_btn.winfo_ismapped()
        assert getattr(card.pick_btn, "_file_hint", None), "開始卡片的「⇱ 選資料夾」要接上「可以讀什麼」的說明"
        _missing_tips(card, "開始卡片")
        mw, mh = min_window(root.winfo_screenwidth(), root.winfo_screenheight())
        for g in (f"{mw}x{mh}", geo):
            _geo(root, g)
            pump(lambda: False, 0.4)
            # 卡片等視窗停下來 0.06 秒才重新排（舊電腦重排比較久）：等它排好再量
            pump(lambda: card.winfo_width() <= card.host.winfo_width() + 2 and
                 card.winfo_height() <= card.host.winfo_height() + 2, 4.0)
            assert card.shown and card.place_info(), f"開始卡片不見了（{g}）"
            host = card.host
            hx, hy, hw, hh = host.winfo_rootx(), host.winfo_rooty(), host.winfo_width(), host.winfo_height()
            cx, cy, cw, ch = card.winfo_rootx(), card.winfo_rooty(), card.winfo_width(), card.winfo_height()
            assert hx - 2 <= cx and cx + cw <= hx + hw + 2 and hy - 2 <= cy and cy + ch <= hy + hh + 2, \
                (f"開始卡片超出圖區（{g}：卡片 {cx},{cy} {cw}×{ch}，圖區 {hx},{hy} {hw}×{hh}；"
                 f"排過的大小 {card._fitted}、排隊 {card._job}、位置 {card.place_info()}、視窗 {root.winfo_width()}×{root.winfo_height()}）")
            _LAYOUT_EXTRA.extend(_layout_audit(card, f"PPMS 開始卡片（{g}）"))
    finally:
        pp.data.folder, pp.data.files = old
        if old_sel:
            pp.data.tree.selection_set(old_sel)
        _geo(root, geo)
        _upd(root)
    assert pp.update_start() is False and not pp._start.shown, "選了資料夾，開始卡片要收起來"
    _upd(root)
    assert not fp._empty and fp.toolbar.winfo_ismapped() and fp.style_head.winfo_ismapped() and \
        str(fp._txtf) in [str(x) for x in fp.vpaned.panes()], "有資料夾了：圖的工具列、圖標題與樣式、文字結果要再出現"
    # v0.64：圖的工具列是一個 Canvas（原本 11 個小視窗）；放大 / 平移照樣能開關、Home 回到全部範圍、右邊顯示座標
    tb = fp.toolbar
    from .gui.navbar import CanvasToolbar
    assert isinstance(tb, CanvasToolbar) and not tb.winfo_children(), "圖的工具列要是一個 Canvas"
    assert [it["name"] for it in tb._items][:5] == ["Home", "Back", "Forward", "Pan", "Zoom"], tb._items
    tb.click("Zoom")
    assert str(tb.mode) == "zoom rect" and tb.itemcget(tb.item("Zoom")["bg"], "fill") != tb.cget("bg")
    tb.click("Zoom")
    assert str(tb.mode) == "", tb.mode
    tb.click("Pan")
    assert str(tb.mode) == "pan/zoom"
    tb.click("Pan")
    assert str(tb.mode) == ""
    tb.set_message("x=1.00 y=2.00")
    _upd(root)
    assert "x=1.00" in tb.itemcget(tb._msg_id, "text") or tb.winfo_width() < 300, tb.itemcget(tb._msg_id, "text")
    tb._set_hover(tb.item("Home"))
    assert "回到全部範圍" in tb.itemcget(tb._msg_id, "text") or tb.winfo_width() < 300
    tb._set_hover(None)
    tb.set_message("")
    ap = app.pages["AFM"]
    assert ap.img is not None and ap.update_start() is False

    # ---- v0.64：參數表是一個 Canvas：元件平常不排出來；點值那一格才放輸入框 / 下拉；開 / 關點一下切換；Tab 跳下一格
    import tkinter as tk
    pan = pp.panel()
    assert isinstance(pan, tk.Canvas) and not any(w_.winfo_ismapped() for w_ in pan.widgets.values())
    ks_ = [k_ for k_ in pan.visible_keys() if pan.defs[k_].kind not in ("bool",)]
    b_ = pan.box_of(ks_[0])
    pan._click(_MouseEv((b_[0] + b_[2]) / 2, (b_[1] + b_[3]) / 2))
    _upd(root)
    assert pan.editing is not None and pan.editing[0] == ks_[0], ("點值那一格要放上輸入框", pan.editing, root.focus_get())
    assert pump(lambda: pan.widgets[ks_[0]].winfo_ismapped(), 3), "放上去的輸入框要看得到"
    if len(ks_) > 1:
        assert pan._tab(ks_[0], 1) == "break"
        _upd(root)
        assert pan.editing is not None and pan.editing[0] == ks_[1]
    pan.end_edit()
    _upd(root)
    assert pan.editing is None and not any(w_.winfo_ismapped() for w_ in pan.widgets.values())
    # 改過的值：名稱粗體＋「↺」；點 ↺ 只還原那一格（Ctrl+Z 可以退回）
    ke_ = next((k_ for k_ in ks_ if pan.defs[k_].kind not in ("choice", "column")), None)
    if ke_ is not None:
        d_ = pan.defs[ke_].to_text(pan.defs[ke_].default)
        pan.vars[ke_].set(str(d_) + "1" if str(d_) else "1")
        pan.redraw()
        assert pan.is_changed(ke_) and pan.reset_box(ke_) is not None, "改過的值要有「↺」"
        rb_ = pan.reset_box(ke_)
        assert pan.hit((rb_[0] + rb_[2]) / 2, (rb_[1] + rb_[3]) / 2) == ("reset", ke_)
        pan._click(_MouseEv((rb_[0] + rb_[2]) / 2, (rb_[1] + rb_[3]) / 2))
        _upd(root)
        pan.redraw()
        assert str(pan.vars[ke_].get()) == str(d_) and not pan.is_changed(ke_) and pan.reset_box(ke_) is None, \
            ("點「↺」要只還原那一格", pan.vars[ke_].get(), d_)
    kb_ = next((k_ for k_ in pan.visible_keys() if pan.defs[k_].kind == "bool"), None)
    if kb_ is not None:
        v0_ = bool(pan.vars[kb_].get())
        bb_ = pan.box_of(kb_)
        pan._click(_MouseEv(bb_[0] + 5, (bb_[1] + bb_[3]) / 2))
        _upd(root)
        assert bool(pan.vars[kb_].get()) is (not v0_)
        pan.vars[kb_].set(v0_)
    # ---- 參數：「進階設定」收起來（記住）；格式錯的在收起來的地方會自己展開
    assert pan.adv_keys and pan.adv_btn is not None, "R–T 與 Tc 的參數應該分「常用」和「進階設定」"
    k_adv = pan.adv_keys[0]
    pan.toggle_adv(False)
    _upd(root)
    assert not pan.shown(k_adv) and pan.adv_btn.cget("text").startswith("▸"), "進階設定沒有收起來"
    assert pp.st.get("adv_open") is False
    pan.toggle_adv(True)
    _upd(root)
    assert pan.shown(k_adv) and pan.box_of(k_adv) is not None and pp.st.get("adv_open") is True, "進階設定沒有展開"
    pan.toggle_adv(False)
    t0, m0 = pan.vars["T_range"].get(), pan.vars["method"].get()
    m1 = next(c for c in pan.defs["method"].choices if c != m0)
    try:
        if "smooth" in pan.adv_keys:
            s0 = pan.vars["smooth"].get()
            pan.vars["smooth"].set("abc")
            _upd(root)
            assert pan.adv_open and pan.shown("smooth") and "smooth" in pan.bad, "格式錯的參數在「進階設定」裡：要自己展開"
            assert "項改過" in pan.adv_btn.cget("text"), pan.adv_btn.cget("text")
            assert pp.undo() and pan.vars["smooth"].get() == s0
            pan.toggle_adv(False)
        # ---- 復原（Ctrl+Z）／重做（Ctrl+Y）：每次改參數都記下來，連續打字算一次
        pan._last_key = None
        pan.vars["T_range"].set("3, 11")
        pan.vars["method"].set(m1)
        assert pp.undo() and pan.vars["method"].get() == m0 and pan.vars["T_range"].get() == "3, 11", "復原要先退回最後改的"
        root.focus_set()
        _upd(root)
        assert app.undo_key() == "break" and pan.vars["T_range"].get() == t0, "Ctrl+Z 要退回上一次的參數"
        assert app.undo_key(redo=True) == "break" and pan.vars["T_range"].get() == "3, 11", "Ctrl+Y 要重做"
        assert pp.redo() and pan.vars["method"].get() == m1
        assert pp.redo() is False, "沒有可以重做的時候要說一聲"
        pan.vars["T_range"].set("3, 1")
        pan.vars["T_range"].set("3, 12")                       # 同一格連續打字：復原一次就退回
        assert pp.undo() and pan.vars["T_range"].get() == "3, 11", pan.vars["T_range"].get()
        assert any(root.bind(f"<{m}-z>") for m in ("Control", "Command")), "Ctrl+Z 沒有接上"
        assert getattr(pp, "undo_btn", None) is not None and pp.p_head.box_of(pp.undo_btn), "上面要有「↶」按鈕（v0.99：畫在標題列的畫布上）"

        # ---- 分析範本：存起來、從別的分析一鍵套用（換分析＋放參數）、可以復原、刪除
        saved_tpl = _json.loads(_json.dumps(app.state.get("templates", {}).get("PPMS", [])))
        try:
            pan.set_texts({"T_range": "2.5, 11.5", "method": m0})
            tpl = pp.save_template("自我測試範本")
            assert tpl and tpl["analysis"] == a.name and tpl["params"]["T_range"] == "2.5, 11.5", tpl
            pan.set_texts({"T_range": t0})
            other = next(x for x in pp.analyses if x is not a)
            pp.features.select(other.name)
            _upd(root)
            assert pp.current is other
            assert pp.apply_template("自我測試範本"), "範本沒有套用"
            assert pp.current is a and pp.panel().vars["T_range"].get() == "2.5, 11.5", "套用範本要換到範本的分析、放進參數"
            assert pp.undo() and pp.panel().vars["T_range"].get() == t0, "套用範本要能 Ctrl+Z 退回"
            m = pp._template_menu()
            labs = [m.entrycget(i, "label") for i in range(int(m.index("end")) + 1) if m.type(i) == "command"]
            m.destroy()
            assert any("自我測試範本" in x for x in labs), labs
            pp.delete_template("自我測試範本")
            assert not any(t["name"] == "自我測試範本" for t in pp.templates())
        finally:
            app.state.setdefault("templates", {})["PPMS"] = saved_tpl
    finally:
        pp.panel().set_texts({"T_range": t0, "method": m0})
        pump(lambda: pp.busy is None, 15)

    # ---- 處理方法：複製（貼進論文）、匯出結果時附上 方法.txt
    plot_now("處理方法")
    txt = pp.method_text()
    assert f"Magic Tool v{__version__}" in txt and a.name in txt, txt[:300]
    assert pp.copy_method() == txt
    t_exp = time.time() - 2
    pp.export()
    news = [f for f in glob.glob(os.path.join(app.settings["output_root"], "PPMS", "*", "方法.txt"))
            if os.path.getmtime(f) >= t_exp]
    assert news, "匯出結果要附上 方法.txt"
    body = open(news[0], encoding="utf-8").read()
    lab_t = next(q.label for q in a.params if q.key == "T_range")
    assert f"Magic Tool v{__version__}" in body and f"{lab_t}：" in body and "資料檔：" in body, body[:400]

    # ---- 整批：同一組參數跑資料夾裡每個檔案 → 摘要表、方法.txt、每個檔案的圖
    dlg = pp.open_batch()
    assert dlg is not None, "「▥ 整批…」沒有打開"
    try:
        _audit_window(dlg, "整批跑", root)
        dlg.scope.set("all")
        dlg.figs.set(True)
        assert len(dlg.all_paths) >= 2, dlg.all_paths
        assert dlg.start()
        assert pump(lambda: dlg.result is not None, 120), f"整批沒有跑完（{dlg.msg.cget('text')}）"
        r = dlg.result
        assert not r.get("error"), r.get("error")
        assert r["n_ok"] >= 1 and len(dlg.tree.get_children()) >= 1, dlg.msg.cget("text")
        for f in ("summary.csv", "方法.txt", "batch.json"):
            assert os.path.isfile(os.path.join(str(r["out"]), f)), f"整批的資料夾裡沒有 {f}"
        assert glob.glob(os.path.join(str(r["out"]), "figures", "*")), "整批要存每個檔案的圖"
        assert str(dlg.open_btn.cget("state")) == "normal"
        _audit_window(dlg, "整批跑（跑完）", root)
    finally:
        dlg.close()
        _upd(root)

    # ---- 即時更新：選的檔案變大（量測中）→ 自動重畫
    tmp = TMP.mkdtemp(prefix="magic_live_")
    def _has_r(path):                                        # 要選有電阻欄的檔（資料夾排序在慢電腦上不一定一樣）
        with open(path, encoding="utf-8", errors="ignore") as f_:
            return "Bridge 1 Resistance" in f_.read(20000)
    dats = [f["path"] for f in pp.data.files if f["path"].lower().endswith(".dat")]
    src = next((p_ for p_ in dats if _has_r(p_)), dats[0])
    dst = os.path.join(tmp, os.path.basename(src))
    shutil.copyfile(src, dst)
    old_folder = pp.data.folder
    saved_recent = list(recent.items(app, "PPMS"))
    try:
        pp.data.set_folder(tmp, select=[os.path.normpath(dst)])
        assert pump(lambda: pp.data.selected_paths() == [os.path.normpath(dst)], 10), "即時更新：檔案沒有選到"
        plot_now("即時更新（開始）")
        pp.live_var.set(True)
        pp.toggle_live()
        assert pump(lambda: pp._live_sig is not None, 10), "即時更新：沒有開始看檔案大小"
        with open(dst, "rb") as f:
            lines = f.read().rstrip(b"\r\n").splitlines()
        with open(dst, "ab") as f:
            f.write(b"\n" + lines[-1] + b"\n")              # 量測中：多一筆資料
        g0, size = pp.gen, os.path.getsize(dst)
        ok = False
        for _ in range(3):                                   # 剛好在畫圖時：下一次再看（不會漏掉）
            pump(lambda: pp.busy is None and not pp._live_busy, 10)
            if pp._live_job is not None:
                root.after_cancel(pp._live_job)
                pp._live_job = None
            pp._live_tick()
            if pump(lambda: pp.gen > g0 and pp.busy is None and pp._live_sig[0][1] == size, 8):
                ok = True
                break
        assert ok, "即時更新：檔案變大了，沒有自動重畫"
        assert pp._live_result(pp._live_sig) == [], "檔案沒有變：不要重畫"
    finally:
        pp.live_var.set(False)
        pp.toggle_live()
        if pp._live_job is not None:
            root.after_cancel(pp._live_job)
            pp._live_job = None
        app.state.setdefault("recent", {})["PPMS"] = saved_recent
        if old_folder and os.path.isdir(old_folder):
            pp.data.set_folder(old_folder, select=None)
            pump(lambda: len(pp.data.files) > 1, 10)
        pump(lambda: pp.busy is None, 15)

    # ---- AFM：結果固定在上面（不會被捲走）、校正收起來只留摘要、粗糙度 / 顆粒、線的復原
    app.segment.select("AFM")
    _upd(root)
    pg = app.pages["AFM"]
    assert pg.img is not None and pg.z is not None
    assert pg.pin.winfo_ismapped() and pg.res_box.winfo_ismapped() and not _in_scroll(pg.res_big), \
        "AFM 的結果要固定在上面（不在捲動區裡）"
    m_old, calib_old = pg.meas_var.get(), bool(pg.calib_body.winfo_ismapped())
    try:
        pg.toggle_calib(False)
        _upd(root)
        assert not pg.calib_body.winfo_ismapped() and pg.log_lab.winfo_ismapped() and pg.log_lab.cget("text").strip(), \
            "校正收起來時要留一行摘要"
        assert pg.calib_btn.cget("text").startswith("▸") and pg.st.get("calib_open") is False
        pg.toggle_calib(True)
        _upd(root)
        assert pg.calib_body.winfo_ismapped() and pg.st.get("calib_open") is True
        from .gui import afm_page as AP
        reg_old = pg.rough_region.get()
        pg.rough_region.set(AP.ROUGH_REGIONS[3])             # 整張（預設是基板：乾淨的基板本來就沒有顆粒）
        pg.meas_var.set("rough")
        pg._meas_changed()
        _upd(root)
        res = pg.result
        assert "rough" in res and "grains" in res, list(res)
        sq = res["rough"]["Sq"]
        assert np.isfinite(sq) and sq > 0, sq
        assert res["grains"]["ok"] and res["grains"]["n"] >= 1, res["grains"].get("reason")
        big = pg.res_big.cget("text")
        assert "Sq" in big and "顆粒" in pg.res_brief.cget("text"), (big, pg.res_brief.cget("text"))
        if pg.res_more.winfo_ismapped():
            pg.toggle_result()
            _upd(root)
            assert pg.res_small.winfo_ismapped() and not pg.res_brief.winfo_ismapped(), "按「全部」要看到全部的結果"
            pg.toggle_result()
            _upd(root)
            assert pg.res_brief.winfo_ismapped() and not pg.res_small.winfo_ismapped()
        csvp = pg.export_csv(os.path.join(tmp, "rough.csv"))
        ctext = open(csvp, encoding="utf-8-sig").read()
        assert "Sq" in ctext and "等效直徑" in ctext, ctext[:200]
        pg.meas_var.set("line")
        pg._meas_changed()
        _upd(root)
        (c0, r0), (c1, r1) = l0 = pg.line
        pg.set_line(((c0 + 5, r0 + 3), (c1 - 4, r1)))
        l1 = pg.line
        assert l1 != l0
        assert pg.undo() and pg.line == l0, "AFM：復原要退回上一條線"
        assert pg.redo() and pg.line == l1, "AFM：重做"
        root.focus_set()
        _upd(root)
        assert app.undo_key() == "break" and pg.line == l0, "AFM：Ctrl+Z 要退回上一條線"
    finally:
        pg.toggle_calib(calib_old)
        try:
            pg.rough_region.set(reg_old)
        except NameError:
            pass
        if pg.meas_var.get() != m_old:
            pg.meas_var.set(m_old)
            pg._meas_changed()
        _upd(root)


def _gui_recent(app, root, pump):
    """v0.12.7：每一頁的「◷ 最近」：最近開過的資料夾（Flake：設計檔），點一下就開。"""
    import tempfile
    from .gui import recent
    app.segment.select("PPMS")
    pp = app.pages["PPMS"]
    old = pp.data.folder
    saved = list(recent.items(app, "PPMS"))
    a, b = TMP.mkdtemp(prefix="magic_recent_a_"), TMP.mkdtemp(prefix="magic_recent_b_")
    try:
        pp.data.set_folder(a)
        pp.data.set_folder(b)
        pump(lambda: False, 0.3)
        lst = recent.items(app, "PPMS")
        assert lst[:2] == [os.path.normpath(b), os.path.normpath(a)], f"最近的資料夾順序不對：{lst[:2]}"
        btn = pp.data.recent_btn
        assert btn.winfo_ismapped(), "PPMS 的「◷ 最近」要看得到"
        btn._fill_recent()
        m = btn._menu
        assert m.entrycget(0, "label").startswith(os.path.basename(b)), m.entrycget(0, "label")
        m.invoke(1)                                            # 第二個 = a
        pump(lambda: False, 0.3)
        assert pp.data.folder == os.path.normpath(a) and recent.items(app, "PPMS")[0] == os.path.normpath(a)
        gone = TMP.mkdtemp(prefix="magic_recent_gone_")
        os.rmdir(gone)
        recent.add(app, "PPMS", gone)
        assert btn._pick_recent(gone) is False and os.path.normpath(gone) not in recent.items(app, "PPMS"), \
            "找不到的資料夾要說一聲、從清單拿掉"
        for k in range(recent.MAX + 4):
            recent.add(app, "PPMS", os.path.join(a, f"x{k}"))
        assert len(recent.items(app, "PPMS")) == recent.MAX
        for key in ("AFM", "Samples", "Flake"):
            assert getattr(app.pages[key], "recent_btn", None) is not None, f"{key} 沒有「◷ 最近」"
        fp = app.pages["Flake"]
        assert fp.recent_btn._recent_kind == "Flake"
    finally:
        app.state.setdefault("recent", {})["PPMS"] = saved
        if old and os.path.isdir(old):
            pp.data.set_folder(old)
        _upd(root)


def _gui_file_hints(app, root, pump):
    """v0.12.4：開檔、選資料夾的地方都說得出可以讀什麼（按鈕說明、開檔視窗標題、還沒有檔案時的提示、功能搜尋）。"""
    import tkinter.filedialog as fd
    from .gui import filehints as FH
    from .gui import guide, tips
    from .gui.app import min_window
    # ---- 1. 滑鼠停在開檔按鈕上：寫出可以讀什麼
    for key in ("PPMS", "SQUID", "Raman", "AFM", "Flake", "Samples"):
        app.segment.select(key)
        _upd(root)
    found = {}
    for w in tips.walk(root):
        v = getattr(w, "_file_hint", None)
        if v:
            found.setdefault(v[0], w)
    want = {"PPMS", "SQUID", "Raman", "afm", "flake_design", "flake_template", "om_photo", "engauge_csv",
            "export_dest", "samples_root", "samples_sheet"}
    assert want <= set(found), f"這些開檔的地方沒有「可以讀什麼」的說明：{sorted(want - set(found))}"
    for k, w in found.items():
        t = tips.tip_of(w)
        assert "⇱ 可以讀：" in t and FH.get(k).what in t, f"{k}：滑鼠停上去沒有寫可以讀什麼（{t[:60]}）"
    # ---- 2. 開檔視窗的標題、檔案類型
    calls = []
    saved = (fd.askopenfilename, fd.askopenfilenames, fd.askdirectory)

    def rec(kind):
        def f(**kw):
            calls.append((kind, kw))
            return () if kind == "many" else ""
        return f
    fd.askopenfilename, fd.askopenfilenames, fd.askdirectory = rec("one"), rec("many"), rec("dir")
    try:
        pp = app.pages["PPMS"]
        pp.data.pick_files()
        kind, kw = calls[-1]
        assert kind == "many" and "可以讀" in kw["title"] and kw["filetypes"][0][1] == "*.dat", calls[-1]
        assert kw["filetypes"][-1] == ("所有檔案", "*.*")
        pp.data.pick_folder()
        assert calls[-1][0] == "dir" and ".dat" in calls[-1][1]["title"], calls[-1]
        app.pages["AFM"].pick_files()
        assert calls[-1][1]["filetypes"][0][1] == "*.tif *.tiff *.spm *.gwy" and "可以讀" in calls[-1][1]["title"], calls[-1]
        app.pages["Flake"].pick_template()
        assert calls[-1][0] == "one" and "DXF" in calls[-1][1]["title"], calls[-1]
        app.pages["Samples"].pick_root()
        assert calls[-1][0] == "dir" and "樣品根目錄" in calls[-1][1]["title"], calls[-1]
    finally:
        fd.askopenfilename, fd.askopenfilenames, fd.askdirectory = saved
    # ---- 3. 還沒有檔案時的提示：最小視窗也不會被切一半（放不下就省略例子、按鈕）
    app.segment.select("PPMS")
    fp = app.pages["PPMS"].data
    had = bool(fp.files)
    geo, old_min = root.geometry(), root.minsize()
    sw_, sh_ = root.winfo_screenwidth(), root.winfo_screenheight()
    mw_, mh_ = min_window(sw_, sh_)
    try:
        _minsize(root, mw_, mh_ - 16)
        for size in ("%dx%d" % (mw_, mh_ - 16), geo):
            _geo(root, size)
            fp.empty.grid()
            fp.empty.tkraise()
            pump(lambda: False, 0.3)
            fp._fit_empty()
            _upd(root)
            eh = fp.empty.winfo_height()
            for c in (fp.empty_title, fp.empty_hint, fp.empty_btns):
                if c.winfo_ismapped():
                    assert c.winfo_y() + c.winfo_height() <= eh + 1, \
                        f"{size} PPMS 還沒有檔案時的提示被切掉（level {fp._empty_level}，高 {eh}）"
            assert "可以讀" in fp.empty_hint.cget("text") or fp._empty_level == 4
    finally:
        _minsize(root, *old_min)
        _geo(root, geo)
        if had:
            fp.empty.grid_remove()
        _upd(root)
    # ---- 4. 功能搜尋：打副檔名找得到可以開它的地方
    idx = guide.build_index(app)
    for q, page in (("gwy", "AFM"), ("dxf", "Flake 定位"), ("dat", "PPMS"), ("xlsx", "樣品")):
        hits = guide.search(idx, q)
        assert any(h[1] == page and h[0].startswith(("開", "選")) for h in hits), f"功能搜尋「{q}」找不到 {page} 的開檔"


def _gui_flake_align_tour(app, root, pump):
    """v0.12.3：Flake 對位一點一點帶（開照片 → 點 1 點選 → 點 1 座標 → 點 2 → 點 3 → 計算對位 → 檢查）。"""
    import tempfile
    from .gui import guide, tips
    from .testdata import flake_scene
    app.segment.select("Flake")
    pump(lambda: False, 0.3)
    pg = app.pages["Flake"]
    sc = flake_scene(TMP.mkdtemp(prefix="magic_align_"))
    n0, i0 = len(pg.d["photos"]), pg.photo_i
    pg.show_step(3)
    ph = pg.add_photo(sc["photo"])
    assert ph is not None and pg.photo() is ph and not ph.get("affine")
    tour = app.start_align_tour()
    _upd(root)
    _audit_window(tour, "Flake 對位導覽", root)
    assert tour.steps is guide.FLAKE_ALIGN_STEPS and pg.step == 1, "對位導覽要切到第 2 步（對位）的面板"
    assert tour.i == 0 and tour._was_done, "照片已經開了：第一步顯示已經做過"
    tour.next()
    assert len(tips._FLASHING) <= 1, f"換步驟時上一步閃的框要先收掉（現在有 {len(tips._FLASHING)} 圈）"
    (px0, um0), (px1, um1), (px2, um2), (px3, um3) = sc["markers"][:4]
    ph["points"][0]["px"] = [float(px0[0]), float(px0[1])]
    pg._fill_points()
    assert pump(lambda: tour.i == 2, 3), f"點 1 點好了要自動到下一步（{tour.head.cget('text')}）"
    _, vx, vy = pg.pt_rows[0]
    vx.set(str(um0[0]))
    assert not pump(lambda: tour.i == 3, 0.8), "只填了 x 不能算填好"
    vy.set(str(um0[1]))
    assert pump(lambda: tour.i == 3, 3), "點 1 的座標填好了要自動到下一步"
    d1 = pg.photo_to_um(px1)                           # 直接到照片上點下一個 marker（座標欄位沒有離開過）
    assert d1 is not None
    pg.mode, pg.mode_arg = "pt", 1
    pg._click(None, float(d1[0]), float(d1[1]))
    pg.cancel_mode()
    assert pg.photo()["points"][0]["um"] == [round(float(um0[0]), 3), round(float(um0[1]), 3)], \
        "點 1 打好的座標（還沒離開欄位）去照片上點下一個 marker 後不能被清掉"
    pg.set_point(1, px1, um1)
    assert pump(lambda: tour.i == 4, 3)
    pg.set_point(2, px2, um2)
    assert pump(lambda: tour.i == 5, 3)
    pg.set_point(3, px3, um3)
    assert pg.solve_alignment() is not None
    assert pump(lambda: tour.i == 6, 3), "計算對位之後要到「檢查」"
    assert "檢查" in tour.head.cget("text")
    tour.next()
    assert "完成" in tour.head.cget("text")
    tour.finish()
    assert app._dlg_tour is None
    pg.d["photos"] = pg.d["photos"][:n0]
    pg.photo_i = i0
    pg._fill_photos()
    pg._sync_photos()
    pg.save_design(quiet=True)


def _selftest_slow():
    time.sleep(1.6)


def _threads_now():
    """其他執行緒現在在做什麼（卡頓紀錄沒記到時看是誰佔著 CPU）。"""
    import threading
    names = {t.ident: t.name for t in threading.enumerate()}
    out = []
    for tid, fr in sys._current_frames().items():
        if tid == threading.main_thread().ident:
            continue
        st = traceback.format_stack(fr)[-3:]
        out.append(f"  執行緒 {names.get(tid, tid)}：" + " ← ".join(ln.strip().splitlines()[0][-90:] for ln in st[::-1]))
    return "\n".join(out)


def _gui_stall(app, root, pump):
    """v0.12 卡頓紀錄：主執行緒停住超過 1 秒 → 記下當時在做什麼（寫進 logs/stall.log）。"""
    sw = app.stallwatch
    sw.count = 0
    n0 = len(sw.entries)
    pump(lambda: False, 0.3)
    t0_, sw.max_gap, sk0 = getattr(sw, "ticks", 0), 0.0, getattr(sw, "skipped", 0)
    ts0 = time.monotonic()
    _selftest_slow()
    ts1 = time.monotonic()
    assert pump(lambda: len(sw.entries) > n0, 5), (
        f"停住 1.6 秒沒有記到（stopped={sw.stopped}、背景執行緒 {'在' if sw.thread.is_alive() else '停了'}、"
        f"上次打卡 {time.monotonic() - sw.last:.1f} 秒前、captured={sw.captured is not None}、"
        f"first={getattr(sw, 'first', None)}、job={sw._job}、背景看了 {getattr(sw, 'ticks', 0) - t0_} 次、"
        f"最久 {getattr(sw, 'max_gap', 0):.1f} 秒、略過 {getattr(sw, 'skipped', 0) - sk0} 次：{getattr(sw, 'last_skip', '')!r}）\n"
        + _threads_now() + f"\n  慢的那一段 {ts0:.2f} → {ts1:.2f}")
    gap, page, stack = sw.entries[-1]
    assert gap >= 1.0 and "_selftest_slow" in stack, (gap, stack[-400:])
    assert pump(lambda: os.path.isfile(sw.log_path) and "_selftest_slow" in open(sw.log_path, encoding="utf-8").read(), 5), \
        "stall.log 沒有寫進去"


def _gui_flake(app, root, pump):
    """v0.10 Flake 定位：範本 → 樣品位置 → OM 三點對位 → 魔術棒 / 自動找外面的 flake → contact → 建議路線 → 匯出。"""
    import numpy as np
    from .fab import visual
    from .gui import flake_dialogs as FD
    from .gui.help_cards import HELP, open_help
    from .layout import electrodes as E
    from .layout import geom
    from .layout import project as P
    from .testdata import flake_scene
    tmp = TMP.mkdtemp(prefix="magic_flake_")
    sc = flake_scene(os.path.join(tmp, "scene"))
    app.segment.select("Flake")
    _upd(root)
    pg = app.pages["Flake"]
    assert app.current is pg and pg.frame.winfo_ismapped(), "切不到 Flake 定位頁"
    assert app.flake_shown() and app.full_host.winfo_ismapped() and _shown_at(root, pg.frame) is not None, \
        "Flake 定位要在自己的視窗打開、看得到"
    # v0.46：從空白的新設計開始（前面的測試、範例資料留下的設計不影響這裡；例如範本圖層有 0/0 時以前
    # 「自動找外面的 flake」會被整片晶片外框擋掉、找到 0 個）。設定在暫存資料夾，只用合成資料。
    pg.new_design(ask=False)
    # v0.48：新的 contact 預設有末端圓角；以前的測試比的是直角的 contact → 這裡先關掉（v0.48 的測試自己打開）
    pg.st.setdefault("new_array", {})["r"] = 0.0
    if getattr(pg, "na_vars", None) and "r" in pg.na_vars:
        pg.na_vars["r"].set("0")
    _upd(root)
    # 描多邊形 / 自己畫電極：mode_arg 是字（v0.33 一按就出錯：TypeError）
    for kind, word in (("flake", "描多邊形"), ("free", "描多邊形")):
        pg.start_mode("poly", kind)
        assert pg.mode == "poly" and word in pg.mode_lab.cget("text"), pg.mode_lab.cget("text")
        pg.cancel_mode()
    # 1 版圖
    pg.load_template(sc["template"])
    assert len(pg.tips) == 4, f"外圍引線尖端 {len(pg.tips)}"
    dlg = FD.StageDialog(pg)
    dlg.text.delete("1.0", "end")
    dlg.text.insert("1.0", "chip corner\t1000.000\t2000.000\nsample\t7000.000\t6000.000\n")
    dlg.parse()
    _upd(root)
    assert dlg.pos == (6000.0, 4000.0), dlg.pos
    _audit_window(dlg, "Flake：平台座標", root)
    dlg.apply()
    assert pg.d["template"]["pos"] == [6000.0, 4000.0]
    off = P.template_offset(pg.d, pg.tpl)
    assert np.allclose(off, (1000, -1000)), off
    # 2 對位
    pg.show_step(1)
    ph = pg.add_photo(sc["photo"])
    assert ph is not None
    for i, (px, um) in enumerate(sc["markers"][:4]):
        pg.set_point(i, px, um)
    aff = pg.solve_alignment()
    assert aff is not None
    ch = P.photo_checks(pg.photo())
    assert all(l == "ok" for l, _ in ch), ch
    truth = np.array(sc["affine"])
    assert np.allclose(aff.M, truth, atol=1e-6), aff.M
    _upd(root)
    # ---- v0.55：三點對位平常收起來；「從對好的照片」：在已經對好的照片上點同一個特徵
    import math
    from .gui import flake_edit as FE
    pg.open_points(False)
    _upd(root)
    assert not pg.pts_body.winfo_ismapped() and pg.st.get("pts_open") is False and "▸" in pg.pts_head.cget("text")
    assert pg.reveal_for(pg.pt_btns[0][0]) and pg.points_open(), "導覽要指三點裡的按鈕：先打開"
    _upd(root)
    # v0.64：三點的表是一個 Canvas：按鈕、輸入框不排出來；點「從設計圖」那一格 = 按那個按鈕；點 x 那一格放輸入框
    ptab = pg.pt_table
    assert all(not w_.winfo_ismapped() for row_ in pg.pt_btns for w_ in row_), "三點的按鈕、輸入框平常不排出來"
    assert ptab.winfo_ismapped() and ptab.winfo_height() > 40
    bx_ = ptab.box_of("btn", 1, 1)
    reg_ = ptab.flash_region(pg.pt_btns[1][1])
    assert bx_ is not None and reg_ == (bx_[0], bx_[1], bx_[2] - bx_[0], bx_[3] - bx_[1])
    ptab._click(_MouseEv((bx_[0] + bx_[2]) / 2, (bx_[1] + bx_[3]) / 2))
    _upd(root)
    assert pg.mode == "pick_um", pg.mode
    pg.start_mode("select")
    fx_ = ptab.box_of("field", 0, 0)
    ptab._click(_MouseEv(fx_[0] + 5, (fx_[1] + fx_[3]) / 2))
    _upd(root)
    assert ptab.editing is not None and ptab.editing[:2] == (0, 0) and pg.pt_btns[0][2].winfo_ismapped()
    ptab.end_edit()
    _upd(root)
    assert ptab.editing is None and not pg.pt_btns[0][2].winfo_ismapped()
    ph2 = pg.add_photo(sc["photo"])                   # 同一張照片再開一次（還沒對位）
    pg.pick_photo(pg.d["photos"].index(ph2))
    _upd(root)
    assert pg.photo() is ph2 and not ph2.get("affine")
    pg._fill_points()
    assert pg.ref_photo() is ph and list(pg.ref_cb.cget("values")) == [ph["name"]], pg.ref_cb.cget("values")
    for i, (px, um) in enumerate(sc["markers"][:3]):
        ph2["points"][i]["px"] = [float(px[0]), float(px[1])]
        pg.start_mode("pick_ref", i)
        _upd(root)
        assert pg.mode == "pick_ref" and "從對好的照片" in pg._mode_full, pg._mode_full
        vb_ = pg.canvas.view_box()
        assert vb_[0] <= um[0] <= vb_[2] and vb_[1] <= um[1] <= vb_[3], "要拉到對照的照片"
        if i == 0:                                    # 點在 marker 旁邊幾個 pixel：吸到 marker 中心（不會差太多）
            u_, v_ = pg.canvas.w2s(float(um[0]), float(um[1]))
            x_, y_ = pg.canvas.s2w(u_ + 4, v_ + 3)
            pg._click(_MouseEv(u_ + 4, v_ + 3), x_, y_)
            _upd(root)
            got_ = ph2["points"][0]["um"]
            assert pg.mode != "pick_ref" and math.hypot(got_[0] - um[0], got_[1] - um[1]) < math.hypot(x_ - um[0], y_ - um[1]), \
                ("吸附到 marker 中心要比點的位置更接近", got_, um, (x_, y_))
            pg.start_mode("pick_ref", i)
            _upd(root)
        alt_ = FE.ALT_MASK                            # 按住 Alt：不吸附，點哪裡就是哪裡
        u_, v_ = pg.canvas.w2s(float(um[0]), float(um[1]))
        pg._click(_MouseEv(u_, v_, alt_), float(um[0]), float(um[1]))
        _upd(root)
        assert pg.mode != "pick_ref" and np.allclose(ph2["points"][i]["um"], um, atol=2e-3), ph2["points"][i]
    pg.start_mode("pick_ref", 0)
    pg._click(_MouseEv(0, 0, FE.ALT_MASK), -1e6, -1e6)   # 點在照片外面：不收
    assert pg.mode == "pick_ref" and np.allclose(ph2["points"][0]["um"], sc["markers"][0][1], atol=2e-3)
    pg.cancel_mode()
    aff2 = pg.solve_alignment()
    assert aff2 is not None and np.allclose(aff2.M, truth, atol=1e-2), (aff2.M if aff2 is not None else None)
    pg.remove_photo()
    pg.pick_photo(pg.d["photos"].index(ph))
    pg.open_points(False)
    _upd(root)
    # 每個工具按鈕的模式都要能進去（以前「✏ 描多邊形」「✏ 自己畫電極」一按就出錯：mode_arg 是文字還拿來加 1）
    for mode, arg, want in (("poly", "flake", "描多邊形"), ("poly", "free", "描多邊形"), ("pt", 2, "點選對位點 3"),
                            ("pick_um", 1, "點 2 的座標"), ("measure", None, "量距離"), ("scalebar", None, "比例尺"),
                            ("wand", None, "魔術棒"), ("boxfind", None, "框選"), ("pan", None, "平移")):
        pg.start_mode(mode, arg) if arg is not None else pg.start_mode(mode)
        _upd(root)
        assert want in pg.mode_lab.cget("text"), (mode, arg, pg.mode_lab.cget("text"))
        pg.cancel_mode()
    # 畫布：點選對位點的模式（放大鏡）
    pg.start_mode("pt", 0)
    u, v = pg.canvas.w2s(*sc["markers"][0][1])
    pg.canvas._show_loupe(int(u), int(v))
    assert pg.canvas.cv.find_withtag("loupe"), "放大鏡沒有出現"
    pg.cancel_mode()
    # 3 描 flake：魔術棒 + 自動找外面的
    pg.show_step(2)
    pg.mat_var.set("graphene")
    pg.role_var.set(pg_roles()["target"])
    f = pg.wand_at(*sc["flake_center"])
    assert f is not None and f["role"] == "target", "魔術棒沒有長出 flake"
    A = abs(geom.area(f["pts"]))
    assert abs(A - sc["flake_area"]) / sc["flake_area"] < 0.12, (A, sc["flake_area"])
    assert f["layer"][:2] == [4, 0], f["layer"]
    pg.mat_var.set("WTe2")
    _upd(root)
    assert "5/0" in pg.layer_hint.cget("text"), pg.layer_hint.cget("text")
    pg.mat_var.set("graphene")
    others = pg.auto_others()
    assert len(others) == 1, f"外面的 flake 找到 {len(others)} 個：{getattr(pg, '_auto_dbg', None)}"
    c = geom.centroid(others[0]["pts"])
    assert np.hypot(c[0] - sc["other_center"][0], c[1] - sc["other_center"][1]) < 2, c
    n_undo = len(pg.undo_stack)
    pg.undo()
    assert not any(x["role"] == "other" for x in pg.d["flakes"]), "復原沒有拿掉自動找到的 flake"
    pg.redo()
    assert any(x["role"] == "other" for x in pg.d["flakes"]) and len(pg.undo_stack) == n_undo
    # v0.46：範本圖層連 0/0（晶片外框、視野框）一起選：大外框只擋線，外面的 flake 還是要找得到
    import copy as _copy
    pg.undo()                                              # 先拿掉剛剛找到的
    lay0 = _copy.deepcopy(pg.d["template"].get("layers"))
    pg.d["template"]["layers"] = [[0, 0], [1, 1]]
    pg._tpl_cache = None
    try:
        o2 = pg.auto_others()
        assert len(o2) == 1, f"範本圖層有 0/0 時外面的 flake 找到 {len(o2)} 個：{getattr(pg, '_auto_dbg', None)}"
        assert pg._auto_dbg["範本外框（只擋線）"] >= 1, pg._auto_dbg
        pg.undo()
    finally:                                               # 範本圖層放回去（復原紀錄裡記的是 0/0 那時的：不要再重做）
        pg.d["template"]["layers"] = lay0
        pg._tpl_cache = None
        pg.redo_stack.clear()
    o3 = pg.auto_others()
    assert len(o3) == 1 and any(x["role"] == "other" for x in pg.d["flakes"]), getattr(pg, "_auto_dbg", None)
    ld = FD.LayerDialog(pg)
    _audit_window(ld, "Flake：圖層表", root)
    ld.destroy()
    # 4 電極
    pg.show_step(3)
    a = pg.add_array(n=3, w=1.0, s=2.0, angle=0.0)
    assert pg.sel == ("array", a["id"])
    _upd(root)
    assert pg._arr_vars is not None, "右邊沒有出現 contact 的欄位"
    pg._arr_vars["n"].set("4")
    pg._apply_array_fields()
    assert a["n"] == 4 and len(E.lengths(a)) == 4
    fc = sc["flake_center"]
    pg._arr_vars["cx"].set(f"{fc[0]:.3f}")
    pg._arr_vars["cy"].set(f"{fc[1] + 1.0:.3f}")
    pg._apply_array_fields()
    pg.trim_selected()
    assert all(1.0 < L < 12 for L in E.lengths(a)), E.lengths(a)
    # 畫布拖曳：移動陣列、復原
    pg.canvas.center_on(fc[0], fc[1], 12.0)
    _upd(root)
    cx0 = a["cx"]
    s0, e0 = E.segment(a, 1)
    mid = (s0 + e0) / 2
    u, v = pg.canvas.w2s(*mid)
    pg._click(_MouseEv(u, v), *mid)
    assert pg.sel == ("array", a["id"]), pg.sel
    pg._drag(_MouseEv(u + 60, v), mid[0] + 5.0, mid[1])
    pg._release(_MouseEv(u + 60, v), mid[0] + 5.0, mid[1])
    assert abs(a["cx"] - (cx0 + 5.0)) < 1e-6, (a["cx"], cx0)
    pg.undo()
    a = pg.array(a["id"])
    assert abs(a["cx"] - cx0) < 1e-6, "拖曳後復原沒有回到原位"
    pg.sel = ("array", a["id"])
    pg.fill_props()
    # 旋轉把手
    h = E.handles(a)
    u, v = pg.canvas.w2s(*h["rotate"])
    pg._click(_MouseEv(u, v), *h["rotate"])
    c_ = np.array([a["cx"], a["cy"]])
    r_ = np.linalg.norm(h["rotate"] - c_)
    tgt = c_ + r_ * np.array([np.cos(np.radians(-90 + 30)), np.sin(np.radians(-90 + 30))])
    pg._drag(_MouseEv(u + 30, v), *tgt)
    pg._release(_MouseEv(u + 30, v), *tgt)
    assert abs(a["angle"] - 30) < 0.2, a["angle"]
    pg.undo()
    a = pg.array(a["id"])
    assert abs(a["angle"]) < 1e-6
    # 樣板
    tdlg = FD.TemplateDialog(pg)
    _audit_window(tdlg, "Flake：contact 樣板", root)
    tdlg.kind.set("hall")
    tdlg.show()
    tdlg.place()
    from .gui import flake_shapes as FSH
    ask = next((w_ for w_ in root.winfo_children() if isinstance(w_, FSH.LayerAskDialog)), None)
    assert ask is not None, "工具列「新增到」沒選圖層：放好樣板要問放在哪一層"
    _audit_window(ask, "Flake：放在哪一層", root)
    assert ask.pick((11, 11)) and ask.ok()
    assert len(pg.d["arrays"]) == 5, len(pg.d["arrays"])
    for b in pg.d["arrays"][1:]:
        pass
    pg.d["arrays"] = pg.d["arrays"][:1]                 # 只留第一組（下面繞線比較快）
    pg.sel = ("array", a["id"])
    pg.fill_props()
    # 建議路線（同步算）→ 預覽 → 套用
    res = pg.suggest_routes(sync=True)
    assert res is not None and len(res["routes"]) >= 3, (res and res["failed"])
    for r in res["routes"].values():
        assert max(r["turns"] or [0]) <= 31, r["turns"]
        assert r["clear"][0] >= pg.route_params["flake_margin"] - 1.5, r["clear"]
    ctx = dict(pg.last_routes[1], contacts=pg.last_routes[1]["contact_polys"])
    prev = FD.RoutePreview(pg, res, ctx)
    pump(lambda: False, 0.3)
    _audit_window(prev, "Flake：建議路線預覽", root)
    prev.apply()
    assert len(pg.d["leads"]) == len(res["routes"])
    shapes = P.electrode_shapes(pg.d, pg.tips)
    assert len(shapes) == 4
    # 引線的轉折點可以拖
    key = next(iter(pg.d["leads"]))
    pg.sel = ("lead", key)
    pg.fill_props()
    hs = [hh for hh in pg._handles() if hh[0] == "lv"]
    if hs:
        hh = hs[0]
        u, v = pg.canvas.w2s(hh[2], hh[3])
        pg._click(_MouseEv(u, v), hh[2], hh[3])
        pg._drag(_MouseEv(u + 10, v), hh[2] + 1.0, hh[3])
        pg._release(_MouseEv(u + 10, v), hh[2] + 1.0, hh[3])
        assert abs(pg.d["leads"][key]["pts"][hh[1][1]][0] - (hh[2] + 1.0)) < 1e-6
    # 5 匯出
    pg.show_step(4)
    pg.base_var.set("901_selftest_design")
    out = os.path.join(tmp, "export")
    res2 = pg.export_design(out)
    assert res2 and os.path.getsize(res2["dxf"]) > 1000 and os.path.getsize(res2["gds"]) > 500
    names = {o["name"] for o in visual.find_outlines(out)}
    assert "graphene" in names, names
    from .layout import dxf as DX
    back, ly = DX.read(res2["dxf"])
    assert any(s_.layer == 11 for s_ in back) and any(s_.layer == 4 for s_ in back)
    from .layout import gds as GD                     # v0.58：GDS 有圖層表的每一層（空的層 = 文字標籤）、一起存 .lyp
    gc = GD.read_cells(res2["gds"])
    top_ = gc["cells"][gc["top"]]
    have_ = {(s_.layer, s_.datatype) for s_ in top_["shapes"]} | {(t_[0], t_[1]) for t_ in top_["texts"]}
    miss_ = [(int(e_["layer"]), int(e_["datatype"])) for e_ in pg.layers.entries
             if (int(e_["layer"]), int(e_["datatype"])) not in have_]
    assert not miss_, f"GDS 少了這些圖層：{miss_}"
    assert res2.get("lyp") and os.path.isfile(res2["lyp"])
    assert os.path.exists(os.path.join(out, "901_selftest_design" + P.EXT))
    d2 = P.load(os.path.join(out, "901_selftest_design" + P.EXT))
    assert len(d2["leads"]) == len(pg.d["leads"]) and d2["photos"][0]["affine"]
    _gui_flake_stability(app, root, pump, pg, tmp)
    _gui_v0360_flake(app, root, pump, pg, sc, tmp)
    _gui_v0370_flake(app, root, pump, pg)
    _gui_v0380_flake(app, root, pump, pg)
    _gui_v0390_flake(app, root, pump, pg)
    _gui_v0400(app, root, pump, pg)
    _gui_v0410(app, root, pump, pg, tmp)
    _gui_v0420(app, root, pump, pg)
    _gui_v0430(app, root, pump, pg, tmp)
    _gui_v0440(app, root, pump, pg)
    _gui_v0450(app, root, pump, pg)
    _gui_v0460(app, root, pump, pg)
    _gui_v0470(app, root, pump, pg)
    _gui_v0480(app, root, pump, pg)
    _gui_v0490(app, root, pump, pg, tmp)
    _gui_v0500(app, root, pump, pg)
    _gui_v0510(app, root, pump, pg)
    _gui_v0530(app, root, pump, pg)
    _gui_v0570(app, root, pump, pg)
    # 每一步的面板、右邊的屬性欄都不能被切掉（小視窗）
    from .gui.app import min_window
    geo = root.geometry()
    _geo(root, "%dx%d" % min_window(root.winfo_screenwidth(), root.winfo_screenheight()))
    pump(lambda: False, 1.2)                       # 會換行的字的保險絲（一秒內重排太多次先不排）過了再看
    from .gui import tips as _tips
    fold_states = pg.set_all_folds(True)              # v0.64：收起來的幾段也要檢查（打開來看）
    na_was = pg._na_open
    pg.toggle_na(True, save=False)
    for i in range(5):
        pg.show_step(i)
        pump(lambda: False, 0.2)
        # 前面的測試一秒內改了很多次字（真的使用不會這樣）：會換行的字的保險絲過一下才重排 → 先讓它們都重新量一次
        for w_ in _tips.walk(pg.frame):
            fc = getattr(w_, "_fit_check", None)
            if fc is not None and w_.winfo_ismapped():
                fc()
        pump(lambda: False, 0.2)
        _LAYOUT_EXTRA.extend(_layout_audit(pg.frame, f"Flake 第 {i + 1} 步"))
    pg.restore_folds(fold_states)
    pg.toggle_na(na_was, save=False)
    extra_sel = [("text", pg.d["texts"][0]["id"])] if pg.d.get("texts") else []          # v0.38：文字、區塊的屬性欄
    extra_sel += [("inst", pg.d["insts"][0]["id"])] if pg.d.get("insts") else []
    for sel in [("array", a["id"]), ("flake", f["id"]), ("lead", key)] + extra_sel:
        pg.sel = sel
        pg.fill_props()
        pump(lambda: False, 0.2)
        _LAYOUT_EXTRA.extend(_layout_audit(pg.frame, f"Flake 屬性 {sel[0]}"))
    pg.sel = None
    pg.fill_props()
    _geo(root, geo)
    pump(lambda: False, 0.3)
    _gui_flake_perf(app, root, pump, pg)                          # v0.44：大設計的流暢度（拖曳、平移、縮放、切換）
    _gui_flake_menu_sweep(app, root, pump, pg)                    # v0.44：右鍵選單每一項都按一次
    n_btn = len(_gui_flake_buttons(app, root, pump, pg, tmp))      # v0.36：每個按鈕都按一次
    print(f"（Flake 頁按了 {n_btn} 個按鈕，都沒有出錯）", flush=True)
    # 說明卡片（每一頁）
    for k in HELP:
        win = open_help(app, k)
        pump(lambda: False, 0.1)
        _audit_window(win, f"說明卡片 {k}", root)
        win.destroy()
    pg.show_step(0)
    app.segment.select("PPMS")
    _upd(root)
    # v0.64：Flake 定位在自己的視窗（一直留著）；切回機台頁 = 主視窗那一頁、主視窗拉到前面
    assert app.paned.winfo_ismapped() and app.main_page is app.pages["PPMS"] and app.current is app.pages["PPMS"], \
        "切回機台頁時三欄沒有回來"
    assert str(_shown_at(root, app.pages["PPMS"].frames()[1])).startswith(str(app.pages["PPMS"].frames()[1])), \
        "切回機台頁時還被 Flake 定位頁蓋住"
    return f"{len(res['routes'])} 條路線"


def _gui_v0440(app, root, pump, pg):
    """v0.44：拖曳只重畫會動的（不會動的不重畫）、放開整個重畫；框選的框只重畫上面那層；
    設計規則檢查的清單點一下跳到那裡。"""
    import numpy as np
    from .layout import geom
    cv = pg.canvas
    pg.cancel_mode()
    pg.show_step(3)
    pg.sel, pg.gs.items = None, []
    _upd(root)
    vb = cv.view_box()
    cx, cy = (vb[0] + vb[2]) / 2, (vb[1] + vb[3]) / 2
    w = (vb[2] - vb[0]) * 0.03
    n_undo0 = len(pg.undo_stack)
    LC = [11, 11, "LC"]
    rs = [pg.add_shape(geom.rect(cx + k * 2 * w, cy, w, w), kind="rect", layer=LC, ask=False) for k in range(3)]
    other = pg.add_shape(geom.rect(cx, cy - 4 * w, w, w), kind="rect", layer=LC, ask=False)
    co0 = geom.centroid(np.asarray(other["pts"], float))
    cv.redraw()
    # 整組拖曳：第一格整個重畫，之後只重畫會動的（serial 不變）；位置照拖的走
    pg.gs.items = [("free", r["id"]) for r in rs]
    c0 = geom.centroid(np.asarray(rs[0]["pts"], float))
    pg.gs._start_drag(*c0)
    st0 = None
    for k in range(1, 7):
        x, y = c0[0] + w * 0.3 * k, c0[1]
        pg.gs.drag_to(_MouseEv(*cv.w2s(x, y)), x, y)
        cv.flush()
        if k == 1:
            assert pg._dragset is not None and {r["id"] for r in rs} == pg._dragset["free"], pg._dragset
            st0 = cv.serial
    assert cv.serial == st0, "拖曳中不會動的要留著（只重畫會動的）"
    n_items = len(cv.cv.find_all())
    assert n_items > 10, n_items
    pg.gs.release(_MouseEv(*cv.w2s(x, y)), x, y)
    assert pg._dragset is None, "放開要回到整個重畫"
    cv.flush()
    assert cv.serial > st0
    c1 = geom.centroid(np.asarray(next(g for g in pg.d["free"] if g["id"] == rs[0]["id"])["pts"], float))
    assert abs(c1[0] - c0[0] - w * 1.8) < w * 0.35, (c1, c0)        # 可能吸到參考線：差一點點沒關係
    co = geom.centroid(np.asarray(next(g for g in pg.d["free"] if g["id"] == other["id"])["pts"], float))
    assert abs(co[0] - co0[0]) < 1e-9 and abs(co[1] - co0[1]) < 1e-9, ("沒選的不能動", co, co0)
    # 單獨拖一個（不是整組）：一樣只重畫會動的（放在旁邊沒有別的東西的地方）
    pg.gs.items, pg.sel = [], None
    pg.fill_props()
    lone = None
    for fx_, fy_ in ((0.12, 0.85), (0.88, 0.85), (0.12, 0.15), (0.88, 0.15), (0.5, 0.92)):
        g_ = pg.add_shape(geom.rect(vb[0] + (vb[2] - vb[0]) * fx_, vb[1] + (vb[3] - vb[1]) * fy_, 3 * w, 3 * w),
                          kind="rect", layer=LC, ask=False)
        pg.sel = None
        if pg._hit_object(*geom.centroid(np.asarray(g_["pts"], float))) == ("free", g_["id"]):
            lone = g_
            break
    assert lone is not None, "找不到空的地方放測試用的形狀"
    pg.fill_props()
    cv.redraw()
    co_ = geom.centroid(np.asarray(lone["pts"], float))
    u, v = cv.w2s(*co_)
    pg._click(_MouseEv(u, v), *co_)
    pg._drag(_MouseEv(u + 20, v), co_[0] + w, co_[1])
    cv.flush()
    st1 = cv.serial
    pg._drag(_MouseEv(u + 30, v), co_[0] + 1.5 * w, co_[1])
    cv.flush()
    assert cv.serial == st1 and pg._dragset is not None, ("單獨拖一個也只重畫會動的", pg.drag, pg.gs.drag)
    pg._release(_MouseEv(u + 30, v), co_[0] + 1.5 * w, co_[1])
    assert pg._dragset is None
    # 框選的框：只重畫上面那層
    pg.sel, pg.gs.items = None, []
    pg.cancel_mode()
    cv.redraw()
    pg.gs.box = [(vb[0] + 1, vb[1] + 1), (vb[0] + 2, vb[1] + 2)]
    st2 = cv.serial
    pg.gs.drag_to(_MouseEv(10, 10), vb[0] + w, vb[1] + w)
    cv.flush()
    assert cv.serial == st2, "拖框選的框不用整個重畫"
    pg.gs.box = None
    # 平移、縮放：馬上搬畫面，之後整個重畫
    cv._pan_start(_MouseEv(300, 300))
    cv._pan_move(_MouseEv(340, 310))
    assert cv._job is not None
    cv._pan_end(_MouseEv(340, 310))
    assert cv._job is None, "放開平移要馬上補齊"
    # 設計規則檢查：清單點一下跳過去；關掉拿掉 ✕
    thin = pg.add_shape(geom.rect(cx + 50 * w, cy, 0.05, 30), kind="rect", layer=LC, ask=False)
    issues, dlg = pg.run_drc()
    assert dlg is not None and dlg.tree.get_children(), "有問題要列在清單"
    _audit_window(dlg, "Flake：設計規則檢查（可點的清單）", root)
    k0 = next(k for k in dlg.tree.get_children() if "線寬" in str(dlg.tree.set(k, "kind")))
    dlg.tree.selection_set(k0)
    _upd(root)
    at_ = dlg.issues[int(k0)]["at"]
    vb2 = cv.view_box()
    assert vb2[0] <= at_[0] <= vb2[2] and vb2[1] <= at_[1] <= vb2[3] and pg._issue_mark is not None, "點一下跳到那裡"
    dlg.answer(None)
    assert pg._issue_mark is None
    del thin
    while len(pg.undo_stack) > n_undo0:
        pg.undo()
    pg.sel, pg.gs.items = None, []
    pg.refresh_all(keep_view=True)
    _upd(root)
    # 右欄太矮（你電腦上 1101x664「照片」標題被切一半）：清單少顯示幾列，標題、按鈕不會被切
    geo, old_min = root.geometry(), root.minsize()
    try:
        _minsize(root, 400, 300)
        W_ = root.winfo_width()
        # v0.64：Flake 在自己的視窗（上面沒有主視窗的切換列、狀態列），一樣的高度右欄多約 80 px → 多量一個 400
        for hh in (560, 480, 400):
            _geo(root, f"{W_}x{hh}")
            pump(lambda: False, 0.3)
            _upd(root)
            pump(lambda: False, 0.2)
            bad = _layout_audit(pg._right_col, f"{W_}x{hh} Flake 右欄")
            assert not bad, bad
        fw_ = _flake_win(root)
        assert int(_tknum(pg.layer_tree.cget("height"))) < 6 or int(_tknum(pg.photo_tree.cget("height"))) < 4, \
            ("矮的時候清單要少幾列", fw_ and (fw_.state(), fw_.geometry(), fw_.winfo_height(), str(fw_.minsize())),
             pg._right_col.winfo_ismapped(), pg._right_col.winfo_height(), pg.layer_tree.cget("height"),
             pg.photo_tree.cget("height"), pg.live_tree.cget("height"))
    finally:
        _minsize(root, *old_min)
        _geo(root, geo)
        pump(lambda: False, 0.3)
        _upd(root)
    pump(lambda: False, 0.2)
    assert int(_tknum(pg.layer_tree.cget("height"))) == 6, "視窗變回來，清單也要變回來"
    return "v0.44：拖曳只重畫會動的、設計規則清單、右欄太矮時清單變短"


def _gui_v0450(app, root, pump, pg):
    """v0.45：工具列固定高度（切分頁畫布不變大小）、選形狀不重填圖層表、長大 / 縮小背景算預覽、
    大範本合成一張圖。"""
    import numpy as np
    from .gui import flake_layer_panel as FLP
    from .layout import geom
    cv = pg.canvas
    rb = pg.ribbon
    pg.cancel_mode()
    pg.show_step(3)
    _upd(root)
    pump(lambda: False, 0.2)
    # 切分頁：畫布大小不變（不會整個重畫）
    sizes = set()
    for key in list(rb.pages) * 2:
        rb.select(key)
        _upd(root)
        sizes.add(cv.size())
    assert len(sizes) == 1, f"切工具列分頁時畫布大小變了：{sizes}"
    rb.select("view")
    _upd(root)
    # 選形狀：圖層表沒變就不重填
    n_fill = [0]
    real_fill = FLP.fill

    def counting(*a, **k):
        n_fill[0] += 1
        return real_fill(*a, **k)
    FLP.fill = counting
    try:
        frees = [g["id"] for g in pg.d["free"]][:3]
        for i in frees:
            pg.sel = ("free", i)
            pg.fill_props()
        assert n_fill[0] <= 1, f"選了 {len(frees)} 個形狀，圖層表重填了 {n_fill[0]} 次"
        pg.changed()
        pg.fill_props()
        assert n_fill[0] >= 1 or not frees
        pg.toggle_layer("11/11")
        k0 = n_fill[0]
        pg.toggle_layer("11/11")
        assert n_fill[0] > k0, "藏 / 顯示圖層後圖層表要重填"
    finally:
        FLP.fill = real_fill
        pg.sel = None
        pg.fill_props()
    # 大範本：合成一張圖；視角沒變再畫一次用同一張
    vb = cv.view_box()
    rnd = np.random.default_rng(1)
    batch = []
    sty = ("#f6d3df", "#d6819f", 1, None)
    for _ in range(600):
        x, y = rnd.uniform(vb[0], vb[2]), rnd.uniform(vb[1], vb[3])
        batch.append((geom.rect(x, y, 3, 3), sty))
    t0 = time.perf_counter()
    assert pg._draw_tpl_batch(cv, batch, False, set()) is True
    t_first = (time.perf_counter() - t0) * 1000
    img1 = pg._tpl_img[1]
    t0 = time.perf_counter()
    pg._draw_tpl_batch(cv, batch, False, set())
    t_again = (time.perf_counter() - t0) * 1000
    assert pg._tpl_img[1] is img1, "視角沒變要用上一張"
    assert cv.cv.find_withtag("tplimg")
    assert pg._draw_tpl_batch(cv, batch[:10], False, set()) is False, "少的時候照舊一個一個畫"
    cv.redraw()
    print(f"  ⏱ 大範本 600 個形狀：合成 {t_first:.0f} ms、再畫一次 {t_again:.1f} ms", flush=True)
    return "v0.45：工具列固定高度、圖層表不重填、大範本合成"


def _gui_v0460(app, root, pump, pg):
    """v0.46：換選同樣子的形狀時右欄只換數字（欄位留著）；改數字改到現在選的那個；樣子不同就重建。
    切到同一步不重排；點一下（沒拖）不記復原。"""
    import numpy as np
    from .layout import geom
    pg.cancel_mode()
    pg.show_step(3)
    pg.sel, pg.gs.items = None, []
    pg.fill_props()
    _upd(root)
    vb = pg.canvas.view_box()
    cx, cy = (vb[0] + vb[2]) / 2, (vb[1] + vb[3]) / 2
    w = (vb[2] - vb[0]) * 0.02
    LC = [11, 11, "LC"]
    n_undo0 = len(pg.undo_stack)
    a = pg.add_shape(geom.rect(cx - 3 * w, cy, w, w), kind="rect", layer=LC, ask=False)
    b = pg.add_shape(geom.rect(cx + 3 * w, cy + w, 2 * w, w), kind="rect", layer=LC, ask=False)
    poly = pg.add_shape([(cx, cy - 4 * w), (cx + w, cy - 4 * w), (cx + w, cy - 3 * w), (cx + 0.3 * w, cy - 3.2 * w),
                         (cx, cy - 3 * w)], kind="poly", layer=LC, ask=False)
    pg.sel = ("free", a["id"])
    pg.fill_props()
    _upd(root)
    v_cx = pg._rect_ed["vars"]["cx"]
    kids0 = len(pg.prop_host.body.winfo_children())
    t0 = time.perf_counter()
    pg.sel = ("free", b["id"])
    pg.fill_props()
    _upd(root)
    t_re = (time.perf_counter() - t0) * 1000
    assert pg._rect_ed["vars"]["cx"] is v_cx, "同樣是矩形：欄位要留著（只換數字）"
    cb_ = geom.centroid(np.asarray(b["pts"], float))
    assert abs(float(v_cx.get()) - cb_[0]) < 1e-3, (v_cx.get(), cb_)
    assert abs(float(pg._rect_ed["vars"]["w"].get()) - 2 * w) < 1e-3
    assert len(pg.prop_host.body.winfo_children()) == kids0
    ca0 = geom.centroid(np.asarray(a["pts"], float))
    pg._rect_ed["vars"]["cx"].set(f"{cb_[0] + w:.3f}")
    pg._rect_ed["apply"]()
    _upd(root)
    bb = next(g for g in pg.d["free"] if g["id"] == b["id"])
    aa = next(g for g in pg.d["free"] if g["id"] == a["id"])
    assert abs(geom.centroid(np.asarray(bb["pts"], float))[0] - (cb_[0] + w)) < 1e-3, "改到選的那個"
    assert np.allclose(geom.centroid(np.asarray(aa["pts"], float)), ca0), "沒選的不能動"
    vx = pg._vx_ed
    assert abs(float(vx["rows"][0][0].get()) - float(bb["pts"][0][0])) < 1e-3
    pg.sel = ("free", poly["id"])
    pg.fill_props()
    _upd(root)
    assert getattr(pg, "_rect_ed", None) is None or pg._rect_ed["vars"]["cx"] is not v_cx
    assert len(pg._vx_ed["rows"]) == 5
    _LAYOUT_EXTRA.extend(_layout_audit(pg.prop_host, "Flake 屬性欄（換選同樣子的形狀）"))
    pg.sel = None
    pg.fill_props()
    lab0 = pg.prop_host.body.winfo_children()
    pg.fill_props()
    assert pg.prop_host.body.winfo_children() == lab0, "沒選東西的摘要只換數字"
    n0 = len(pg.undo_stack)
    c_ = geom.centroid(np.asarray(aa["pts"], float))
    u, v = pg.canvas.w2s(*c_)
    if pg._hit_object(*c_) == ("free", a["id"]):
        pg._click(_MouseEv(u, v), *c_)
        pg._release(_MouseEv(u, v), *c_)
        assert len(pg.undo_stack) == n0, "點一下不用記復原"
    pg.show_step(3)
    pg.show_step(3)
    assert pg.panels[3].winfo_manager() == "pack"
    while len(pg.undo_stack) > n_undo0:
        pg.undo()
    pg.sel, pg.gs.items = None, []
    pg.fill_props()
    _upd(root)
    print(f"  ⏱ 換選同樣子的矩形：右欄 {t_re:.0f} ms（只換數字）", flush=True)
    return "v0.46：右欄只換數字、切步驟不重排"


def _gui_v0470(app, root, pump, pg):
    """v0.47：縮放不疊影（不能縮放的圖先藏起來、外框暫時填色、照片馬上重畫在對的位置）；停下來才整個重畫。
    自訂快捷鍵：設定、撞到本來的鍵會擋、按下去真的按到按鈕、打字時不觸發、小視窗開著不觸發。"""
    import tkinter as tk
    from tkinter import ttk
    import numpy as np
    from .gui import hotkeys as HK
    from .gui import tips as _tips
    cv = pg.canvas
    pg.cancel_mode()
    pg.show_step(3)
    _upd(root)
    cv.redraw()
    _upd(root)
    n_fill = len(cv.cv.find_withtag("fills"))
    n_ezf = len(cv.zoom_fills)
    w_, h_ = cv.size()
    cv.zoom_at(w_ * 0.4, h_ * 0.45, 1.2)
    vis = lambda t: [i for i in cv.cv.find_withtag(t) if cv.cv.itemcget(i, "state") != "hidden"]
    assert not vis("fills") and not vis("tplimg") and not vis("scalebar"), "縮放中：不能縮放的圖要先藏起來（不然會疊影）"
    if n_ezf:
        filled = [i for t in cv.zoom_fills for i in cv.cv.find_withtag(t) if cv.cv.itemcget(i, "fill")]
        assert filled, "縮放中：外框要暫時填色（不然一下子變空心）"
    cv.cv.update_idletasks()
    for ph in cv.photos:
        if not ph.get("visible", True) or ph.get("img") is None or ph.get("aff") is None:
            continue
        img = ph["img"]
        sc = cv.pts2s(ph["aff"](np.array([(0, 0), (img.width, 0), (0, img.height), (img.width, img.height)], float)))
        u0 = max(0, int(sc[:, 0].min()))
        v0 = max(0, int(sc[:, 1].min()))
        if u0 >= w_ or v0 >= h_ or sc[:, 0].max() < 2 or sc[:, 1].max() < 2:
            continue
        items = cv.cv.find_withtag("photo")
        assert items, "縮放中：照片要馬上重畫（不能消失）"
        got = [tuple(int(round(c)) for c in cv.cv.coords(i)) for i in items]
        assert any(abs(g[0] - u0) <= 2 and abs(g[1] - v0) <= 2 for g in got), f"照片位置不對（疊影）：{got} vs {(u0, v0)}"
        break
    t0 = time.perf_counter()
    cv.flush()
    t_full = (time.perf_counter() - t0) * 1000
    _upd(root)
    n_now = len(cv.cv.find_withtag("fills"))
    cv.redraw()                                           # 同一個畫面整個重畫一次當標準（拉近後畫面外的形狀本來就不畫，數量會變）
    _upd(root)
    n_ref = len(cv.cv.find_withtag("fills"))
    assert not cv._zooming and n_now == n_ref and (n_ref == 0 or vis("fills")), \
        ("停下來要整個重畫回原本的樣子", n_fill, n_now, n_ref)
    assert vis("scalebar"), "整個重畫後比例尺要回來"
    # 連續滾：中間不整個重畫（停 90 ms 才畫）
    s0 = cv.serial
    for k in range(6):
        cv.zoom_at(w_ * 0.5, h_ * 0.5, 1.1 if k % 2 else 1 / 1.1)
    assert cv.serial == s0, "連續滾輪中間不要整個重畫（大視窗會卡）"
    pump(lambda: cv.serial > s0, 2.0)
    assert cv.serial > s0 and not cv._zooming, "滾輪停下來要整個重畫"
    # ---- 自訂快捷鍵
    HK.clear_page(app, "Flake")
    dlg = HK.open_dialog(app, "Flake")
    _upd(root)
    _audit_window(dlg, "快捷鍵設定", root)
    labs = list(dlg.rows.values())
    assert len(labs) >= 20, f"Flake 頁的按鈕要列出來：{len(labs)}"
    target = next((lab for lab in labs if HK.guide.norm(lab) == "步驟欄"), None)
    assert target, "找不到「◧ 步驟欄」"
    assert HK.set_hotkey(app, "Flake", target, "Ctrl+Z"), "撞到復原要擋"
    err = HK.set_hotkey(app, "Flake", target, "B")
    assert err and "畫矩形" in err, f"撞到畫布的單一字母要擋：{err}"
    assert HK.set_hotkey(app, "Flake", target, "Shift+Q"), "Shift + 字母 不行（打字會用到）"
    assert HK.set_hotkey(app, "Flake", target, "Ctrl+Shift+J") == ""
    other = next(lab for lab in labs if HK.guide.norm(lab) == "全部顯示")
    assert "已經是" in HK.set_hotkey(app, "Flake", other, "Ctrl+Shift+J"), "同一頁重複的要擋"
    assert HK.set_hotkey(app, "Flake", other, "J") == ""
    dlg.fill()
    assert any(dlg.tree.set(i, "key") == "Ctrl+Shift+J" for i in dlg.tree.get_children()), "表上要顯示設好的鍵"
    # 選一列 → 「設定快捷鍵…」→ 按鍵
    iid = next(i for i, lab in dlg.rows.items() if lab == other)
    dlg.tree.selection_set(iid)
    assert dlg.start_capture()
    dlg._key(_KeyEv("K", 0x4 | 0x1, dlg))
    assert HK.seq_for(app, "Flake", other) == "Ctrl+Shift+K", "按鍵設定沒有存"
    dlg.tree.selection_set(next(i for i, lab in dlg.rows.items() if lab == other))
    dlg.start_capture()
    dlg._key(_KeyEv("J", 0, dlg))
    assert HK.seq_for(app, "Flake", other) == "J"
    dlg.destroy()
    _upd(root)
    # 按下去 = 按到按鈕
    calls = []
    b_ = HK.find_button(pg, target)
    real = b_.invoke
    b_.invoke = lambda: calls.append(1)
    try:
        r_ = HK.dispatch(app, _KeyEv("J", 0x4 | 0x1, cv.cv))
        assert r_ == "break" and calls == [1], "按快捷鍵要按到「◧ 步驟欄」"
        ent = ttk.Entry(pg.frame)
        b2 = HK.find_button(pg, other)
        real2 = b2.invoke
        b2.invoke = lambda: calls.append(2)
        try:
            assert HK.dispatch(app, _KeyEv("j", 0, ent)) is None and 2 not in calls, "在打字的欄位：單一字母不能觸發"
            HK.dispatch(app, _KeyEv("j", 0, cv.cv))
            assert 2 in calls, "畫布上按單一字母要觸發"
            top = tk.Toplevel(root)
            try:
                assert HK.dispatch(app, _KeyEv("J", 0x5, top)) is None, "小視窗開著：不搶它的鍵"
            finally:
                top.destroy()
        finally:
            b2.invoke = real2
            ent.destroy()
    finally:
        b_.invoke = real
    tip = _tips.tip_of(b_)
    assert "Ctrl+Shift+J" in tip, f"按鈕說明要寫快捷鍵：{tip}"
    HK.clear_page(app, "Flake")
    assert not HK.page_map(app, "Flake")
    print(f"  ⏱ 縮放停下來整個重畫：{t_full:.0f} ms（縮放中不疊影）", flush=True)
    return "v0.47：縮放不疊影、自訂快捷鍵"


def _gui_v0480(app, root, pump, pg):
    """v0.48：選單列（每一項都找得到按鈕）、髒東西（自動找、點一下標、點掉、隱藏後還是避開）、沿長邊排 contact、
    末端圓角、曝光與製程規則。做完把設計放回去。"""
    import copy
    import tkinter as tk
    import numpy as np
    from .gui import flake_fab as FF
    from .gui import flake_menu as FMN
    from .gui import hotkeys as HK
    from .layout import electrodes as E
    from .layout import geom
    saved = copy.deepcopy({k: pg.d.get(k) for k in ("flakes", "arrays", "leads", "free", "dirt", "dirt_level", "fab")})
    n_undo = len(pg.undo_stack)
    pg.cancel_mode()
    # ---- 選單列：每一項都要對到一個按鈕；打開不出錯；按一項 = 按那個按鈕
    missing = [lab for lab in FMN.all_labels() if HK.find_button(pg, lab) is None]
    assert not missing, f"選單裡找不到按鈕：{missing}"
    for name, (mb, m) in pg.menus.items():
        FMN._fill(pg, m, next(it for n, _t, it in FMN.MENUS if n == name))
        assert m.index("end") is not None, f"選單「{name}」是空的"
    # v0.64：選單列畫在一個 Canvas 上（原本 8 個 Menubutton）：點「檔案」= 從那個字下面打開檔案選單
    strip = pg.menu_row
    assert all(c_.winfo_class() == "Menu" for c_ in strip.winfo_children()) and set(strip.menus) == set(pg.menus), \
        "選單列要是一個畫布（裡面只有選單）"
    posted_ = []
    real_pop = tk.Menu.tk_popup
    tk.Menu.tk_popup = lambda self, *a, **k: posted_.append((self, a))
    try:
        bx_ = strip.box_of("檔案")
        assert bx_ is not None
        strip._click(_MouseEv((bx_[0] + bx_[2]) / 2, (bx_[1] + bx_[3]) / 2))
        assert posted_ and posted_[0][0] is pg.menus["檔案"][1], posted_
        strip._motion(_MouseEv((bx_[0] + bx_[2]) / 2, (bx_[1] + bx_[3]) / 2))
        assert str(strip._tip_text).startswith("檔案："), strip._tip_text
        strip._set_hover(None)
    finally:
        tk.Menu.tk_popup = real_pop
    pg.show_step(0)
    t0 = time.perf_counter()
    FMN._fill(pg, pg.menus["樣品"][1], next(it for n, _t, it in FMN.MENUS if n == "樣品"))
    t_menu = (time.perf_counter() - t0) * 1000
    assert t_menu < 600, f"打開選單太慢：{t_menu:.0f} ms"
    assert FMN.press(pg, "⬚ 框選找 flake") in (True, False)
    assert pg.step == 2, "選單按到別的步驟的按鈕：要切到那一步"
    pg.cancel_mode()
    # ---- 目標 flake（沒有就加一片長條的）
    tgt = pg.target_flake()
    if tgt is None:
        vb = pg.canvas.view_box()
        cx, cy = (vb[0] + vb[2]) / 2, (vb[1] + vb[3]) / 2
        tgt = pg.add_flake(geom.rect(cx, cy, 40, 4, 30), name="graphene", role="target")
    fp = np.asarray(tgt["pts"], float)
    c = geom.centroid(fp)
    # ---- 髒東西：手動加、隱藏還是避開、點掉、點一下標
    n0 = len(FF.dirt_items(pg))
    vb = pg.canvas.view_box()
    dx_, dy_ = (vb[0] + vb[2]) / 2 + 0.2 * (vb[2] - vb[0]), (vb[1] + vb[3]) / 2 + 0.2 * (vb[3] - vb[1])   # 畫面裡
    dsz = max(2.0, 0.02 * (vb[2] - vb[0]))
    pg.snapshot()
    it = FF.add_dirt(pg, geom.rect(dx_, dy_, dsz, dsz))
    pg.changed()
    _upd(root)
    pg.canvas.redraw()
    assert pg.canvas.cv.find_withtag("dirt"), "髒東西要畫出來"
    FF.set_show(pg, False)
    pg.canvas.redraw()
    assert not pg.canvas.cv.find_withtag("dirt"), "隱藏：不畫"
    assert pg.vis_vars["dirt"].get() is False and pg.dirt_show_var.get() is False, "兩個勾選要同步"
    ctx = pg.route_context()
    assert any(np.allclose(q, it["pts"]) for q in ctx["dirt_soft"]), "藏起來還是要避開"
    assert "markers" in ctx and ctx["markers"], "marker 要分開給建議路線"
    FF.set_level(pg, "must")
    assert any(np.allclose(q, it["pts"]) for q in pg.route_context()["dirt_must"])
    FF.set_level(pg, "soft")
    pg.start_mode("dirt_del")
    assert pg.show["dirt"], "要點掉髒東西：自動顯示出來"
    u, v = pg.canvas.w2s(dx_, dy_)
    pg._click(_MouseEv(u, v), dx_, dy_)
    assert len(FF.dirt_items(pg)) == n0, "點掉"
    pg.start_mode("dirt_mark")
    pg._click(_MouseEv(u, v), dx_, dy_)
    assert len(FF.dirt_items(pg)) == n0 + 1, "點一下標"
    pg.cancel_mode()
    # 自動找（背景）：不出錯、回得來
    got = {}
    if any(p_.get("affine") for p_ in pg.d.get("photos", [])):
        assert FF.find_dirt(pg, True, on_done=lambda added: got.setdefault("n", len(added)))
        pump(lambda: "n" in got, 60)
        assert "n" in got, "找髒東西（背景）沒有回來"
    # ---- 沿長邊排 contact（末端圓角）、換邊、復原
    pg.sel = ("flake", tgt["id"])
    for k_, v_ in (("n", "4"), ("w", "1"), ("s", "2"), ("r", "0.3")):
        pg.na_vars[k_].set(v_)
    pg.comb_side_var.set(FF.SIDES["one"])
    nl0 = pg.st.get("new_layer")
    pg.set_new_layer(pg._electrode_layer())              # 先選好「新增到」：不跳出「放哪一層」
    na0 = len(pg.d["arrays"])
    arrs = FF.place_comb(pg)
    _upd(root)
    assert len(arrs) == 1 and len(pg.d["arrays"]) == na0 + 1
    a0 = arrs[0]
    assert a0["n"] == 4 and abs(a0["tip_r"] - 0.3) < 1e-9
    _c, ang, _L, _W = E.long_axis(fp)
    s0, e0 = E.segment(a0, 0)
    dvec = (e0 - s0) / np.linalg.norm(e0 - s0)
    assert abs(dvec @ np.array([np.cos(np.radians(ang)), np.sin(np.radians(ang))])) < 1e-6, "contact 要垂直長邊"
    ang0 = a0["angle"]
    nu = len(pg.undo_stack)
    pg.multi = [a0["id"]]
    pg.sel = ("array", a0["id"])
    arrs2 = FF.flip_comb(pg)
    assert arrs2 and abs(((arrs2[0]["angle"] - ang0) % 360) - 180) < 1e-6, "換邊 = 轉 180°"
    assert len(pg.undo_stack) == nu + 1, "換邊只記一步復原"
    assert len(pg.d["arrays"]) == na0 + 1
    # 末端圓角：右邊欄位
    pg.sel = ("array", arrs2[0]["id"])
    pg.multi = []
    pg.fill_props()
    _upd(root)
    pg._arr_vars["tip_r"].set("9")
    pg._apply_array_fields()
    assert abs(arrs2[0]["tip_r"] - arrs2[0]["w"] / 2) < 1e-9, "圓角最大 = 半寬"
    # ---- 曝光與製程規則
    FF.fill_fab(pg)
    _upd(root)
    key = f"{int(arrs2[0]['layer'][0])}/{int(arrs2[0]['layer'][1])}"
    assert key in pg.exp_vars, "用到的層要列出來設定第幾次曝光"
    cp = E.contact_poly(arrs2[0], 0)
    other_ly = [12, 12, "LC"] if list(arrs2[0]["layer"][:2]) != [12, 12] else [10, 10, "lc"]
    pg.d["free"].append({"id": "selftest_x", "layer": other_ly, "pts": geom.rect(*geom.centroid(cp), 0.5, 0.5).tolist(),
                         "kind": "rect"})
    pg.changed()
    FF.fill_fab(pg)
    issues = FF.check(pg)
    assert any(i["kind"] == "不同次曝光碰在一起" for i in issues), "不同次曝光碰在一起要抓到"
    FF.set_exposure(pg, f"{other_ly[0]}/{other_ly[1]}", pg.d["fab"]["exposures"][key])
    assert not any(i["kind"] == "不同次曝光碰在一起" for i in FF.check(pg)), "設成同一次曝光就不算"
    res = FF.show_check(pg)
    assert isinstance(res, list) and pg.fab_lab.cget("text").startswith("製程規則")
    # ---- 排版：第 3、4 步的面板（髒東西、沿長邊、曝光）不能被切掉
    for i in (2, 3):
        pg.show_step(i)
        _upd(root)
        _LAYOUT_EXTRA.extend(_layout_audit(pg.frame, f"Flake 第 {i + 1} 步（v0.48）"))
    _LAYOUT_EXTRA.extend(_layout_audit(pg.menu_row, "Flake 選單列"))
    # ---- 放回去
    for k_, v_ in saved.items():
        if v_ is None:
            pg.d.pop(k_, None)
        else:
            pg.d[k_] = v_
    del pg.undo_stack[n_undo:]
    pg.redo_stack.clear()
    pg.sel, pg.multi = None, []
    FF.set_show(pg, True)
    pg.set_new_layer(nl0)
    pg.refresh_all(keep_view=True)
    _upd(root)
    return "v0.48：選單列、髒東西、沿長邊排、圓角、製程規則"


def _gui_v0490(app, root, pump, pg, tmp):
    """v0.49：選取看得清楚、髒東西右鍵改分級、兩片一起排、離另一片多近、直接疊上去 / 轉角圓弧、參考圖、匯出選存到哪裡。"""
    import copy
    import tkinter as tk
    import numpy as np
    from PIL import Image
    from .gui import filehints as FH
    from .gui import flake_fab as FF
    from .layout import geom
    keys = ("flakes", "arrays", "leads", "free", "dirt", "dirt_level", "fab", "landing", "route")
    saved = copy.deepcopy({k: pg.d.get(k) for k in keys})
    path0, last0 = pg.path, pg.st.get("last_design")
    n_undo = len(pg.undo_stack)
    pg.cancel_mode()
    pg.show_step(3)
    _upd(root)
    vb = pg.canvas.view_box()
    cx, cy = (vb[0] + vb[2]) / 2, (vb[1] + vb[3]) / 2
    W = vb[2] - vb[0]
    # ---- 兩片：graphene、TaS2（部分重疊），都標成目標
    if pg.layers.find(10, 10) is None:
        pg.layers.set(10, 10, name="lc", role="electrode")
    if pg.layers.find(11, 11) is None:
        pg.layers.set(11, 11, name="LC", role="electrode")
    g = pg.add_flake(geom.rect(cx, cy, W * 0.10, W * 0.012, 20), name="graphene", role="target")
    t = pg.add_flake(geom.rect(cx + W * 0.04, cy, W * 0.012, W * 0.08, 20), name="TaS2", role="target")
    pg._fill_flakes()
    pg.changed()
    for k_, v_ in (("n", "3"), ("w", f"{W * 0.002:.3f}"), ("s", f"{W * 0.004:.3f}"), ("r", "0")):
        pg.na_vars[k_].set(v_)
    na0 = len(pg.d["arrays"])
    pg.sel = ("flake", g["id"])                          # 選著 graphene：另一片 = 不同材料的目標（TaS2）
    assert [f["id"] for f in FF.pair_flakes(pg)] == [g["id"], t["id"]]
    made = FF.place_pair(pg)
    _upd(root)
    assert made and len(pg.d["arrays"]) > na0, "兩片一起排：要排出 contact"
    by = {}
    for a in made:
        by.setdefault(a["flake"], []).append(a)
    assert set(by) == {g["id"], t["id"]}, "兩片都要有 contact"
    ly_g = {tuple(a["layer"][:2]) for a in by[g["id"]]}
    ly_t = {tuple(a["layer"][:2]) for a in by[t["id"]]}
    assert ly_g.isdisjoint(ly_t), "兩片放在不同層（不同次曝光）"
    ex = pg.d["fab"]["exposures"]
    assert {ex[f"{a}/{b}"] for a, b in ly_g} != {ex[f"{a}/{b}"] for a, b in ly_t}
    assert pg.flake_of_array(by[t["id"]][0])["id"] == t["id"]
    gt = FF.gap_text(pg, by[g["id"]][0])
    assert gt and ("離" in gt or "碰到" in gt), f"要寫離另一片材料多近：{gt}"
    ctx = pg.route_context()
    cg = next(c for c in ctx["contacts"] if c["key"].startswith(by[g["id"]][0]["id"]))
    assert cg["target"] is not None and len(cg["avoid_soft"]) >= 1, "每條 contact：自己的那片、另一片盡量避開"
    # ---- 選取看得清楚（好幾個：號碼、已選 N 個）
    pg.gs.items = [("array", a["id"]) for a in made[:2]]
    pg.canvas.redraw()
    texts = [pg.canvas.cv.itemcget(i, "text") for i in pg.canvas.cv.find_all() if pg.canvas.cv.type(i) == "text"]
    assert any(str(x).startswith("已選 ") for x in texts), "選了好幾個要寫「已選 N 個」"
    pg.gs.items = []
    # ---- 髒東西右鍵改分級
    dx_, dy_ = cx - W * 0.2, cy - W * 0.1
    pg.snapshot()
    it = FF.add_dirt(pg, geom.rect(dx_, dy_, W * 0.02, W * 0.02))
    FF.set_show(pg, True)
    pg.changed()
    menus = []
    real = tk.Menu.tk_popup
    tk.Menu.tk_popup = lambda self, *a, **k: menus.append(self)
    try:
        pg.start_mode("select")
        u, v = pg.canvas.w2s(dx_, dy_)
        pg._right_click(_MouseEv(u, v), dx_, dy_)
    finally:
        tk.Menu.tk_popup = real
    assert menus, "在髒東西上按右鍵要有選單"
    assert FF.set_item_level(pg, it, "must") and it["level"] == "must"
    assert any(np.allclose(q, it["pts"]) for q in FF.obstacles(pg)[0]), "這一顆改成必須避開"
    FF.set_item_level(pg, it, "ignore")
    assert not any(np.allclose(q, it["pts"]) for q in FF.obstacles(pg)[0] + FF.obstacles(pg)[1])
    # ---- 直接疊上去、轉角圓弧
    pg.land_mode_var.set("直接疊上去")
    pg._land_mode_picked()
    assert pg.d["landing"]["mode"] == "overlap"
    pg.round_var.set("5")
    pg._route_round_changed()
    assert abs(float(pg.d["route"]["round"]) - 5) < 1e-9
    # ---- 參考圖
    rp = os.path.join(tmp, "ref_sample.png")
    Image.fromarray((np.random.default_rng(1).random((120, 160, 3)) * 255).astype("uint8")).save(rp)
    dlg = FF.open_reference(pg)
    assert dlg.load(rp, sync=True) and dlg.view.img is not None
    _upd(root)
    _audit_window(dlg, "參考圖", root)
    dlg.destroy()
    # ---- 匯出選存到哪裡
    out = os.path.join(tmp, "export_here")
    os.makedirs(out, exist_ok=True)
    ra, rs = FH.ask_dir, FH.ask_save
    app.state["export_ask"] = True
    try:
        FH.ask_dir = lambda *a, **k: out
        p1 = pg.export_layout_only()
        assert p1 and os.path.dirname(p1) == out and os.path.exists(p1), "匯出到選的資料夾"
        FH.ask_dir = lambda *a, **k: ""
        assert pg.export_layout_only() is None, "取消 = 不存"
        sp = os.path.join(out, "另存測試.flake.json")
        FH.ask_save = lambda *a, **k: sp
        assert pg.save_design_as() == sp and os.path.exists(sp)
    finally:
        FH.ask_dir, FH.ask_save = ra, rs
        app.state["export_ask"] = False
    # ---- 排版
    pg.show_step(3)
    _upd(root)
    _LAYOUT_EXTRA.extend(_layout_audit(pg.frame, "Flake 第 4 步（v0.49）"))
    # ---- 放回去
    for k_, v_ in saved.items():
        if v_ is None:
            pg.d.pop(k_, None)
        else:
            pg.d[k_] = v_
    pg.path = path0
    pg.st["last_design"] = last0
    del pg.undo_stack[n_undo:]
    pg.redo_stack.clear()
    pg.sel, pg.multi = None, []
    pg.land_mode_var.set("U 形包住尖端")
    pg.round_var.set("0")
    pg.refresh_all(keep_view=True)
    _upd(root)
    return "v0.49：兩片一起排、髒東西右鍵、選取、參考圖、匯出選地方"


def _gui_v0500(app, root, pump, pg):
    """v0.50：工具列（像 KLayout）、移動模式、局部模式點邊加頂點 + 吸附、貼上座標、圖層改名 / 改編號 / 移到這一層、
    換圖層碰到另一次曝光的提醒（故意連在一起）。"""
    import copy
    import tkinter as tk
    import numpy as np
    from .gui import flake_fab as FF
    from .gui import flake_layer_panel as LP
    from .gui import flake_modes as FMo
    from .gui import tips
    from .layout import geom
    keys = ("free", "fab", "arrays", "texts")
    saved = copy.deepcopy({k: pg.d.get(k) for k in keys})
    n_undo = len(pg.undo_stack)
    pg.cancel_mode()
    pg.show_step(3)
    _upd(root)
    # ---- 工具列：每一個都有，按下去切模式、有色框
    tb = pg.toolbar
    for t in FMo.TOOLS:
        if t:
            assert t[0] in tb.btns, f"工具列少了「{t[1]}」"
    tb.btns["move"].invoke()
    _upd(root)
    assert pg.mode == "move", "按工具列的「移動」要切到移動模式"
    assert str(tb.btns["move"].cget("style")).endswith("ToolOn.TButton"), "選著的模式要有色框"
    tb.btns["partial"].invoke()
    assert pg.mode == "partial"
    tb.btns["select"].invoke()
    assert pg.mode == "select"
    assert str(tb.btns["select"].cget("style")).endswith("ToolOn.TButton")
    assert str(tb.btns["move"].cget("style")).endswith(".Tool.TButton")
    # v0.64：工具列畫在一個 Canvas 上（顯示中的元件只有外框 + 畫布）；點畫布上的那一格 = 按那個按鈕；按鈕本身不排出來
    _upd(root)
    if tb.winfo_ismapped():
        shown = [w_ for w_ in tips.walk(tb) if w_ is not tb and w_.winfo_ismapped()]
        assert shown == [tb.cv], f"工具列只要一個畫布：{shown}"
        assert not tb.btns["move"].winfo_ismapped()
        bx = tb.box_of("move")
        assert bx is not None and bx[2] > 4 and bx[3] > 4, bx
        x_, y_ = bx[0] - tb.cv.winfo_rootx() + bx[2] // 2, bx[1] - tb.cv.winfo_rooty() + bx[3] // 2
        tb._press(_MouseEv(x_, y_))
        tb._release(_MouseEv(x_, y_))
        assert pg.mode == "move", "點畫布上的「移動」要切到移動模式"
        tb._motion(_MouseEv(x_, y_))
        assert "移動" in str(tb.cv._tip_text), tb.cv._tip_text
        tb._set_hover(None)
        assert tb.cv.winfo_height() >= tb.box_of("move")[3], "工具列的高度要放得下按鈕（不會被切掉）"
    assert tb.click("select") and pg.mode == "select"
    assert tips.find_button(pg.frame, "✣ 移動") is not None, "功能搜尋、導覽照樣找得到工具列的按鈕"
    # ---- 三個測試形狀（合成）：A（10/10）、B（12/12，碰到 A 右邊）、C（遠一點）
    for ly, nm in ((10, "lc"), (11, "LC"), (12, "lc2")):
        if pg.layers.find(ly, ly) is None:
            pg.layers.set(ly, ly, name=nm, role="electrode")
    vb = pg.canvas.view_box()
    cx, cy = (vb[0] + vb[2]) / 2, (vb[1] + vb[3]) / 2
    W = vb[2] - vb[0]
    a_ = W * 0.06
    A = {"id": "st50_A", "layer": [10, 10, "lc"], "kind": "poly",
         "pts": geom.rect(cx - W * 0.2, cy, a_, a_).tolist()}
    B = {"id": "st50_B", "layer": [12, 12, "lc2"], "kind": "poly",
         "pts": geom.rect(cx - W * 0.2 + a_ * 0.9, cy, a_, a_).tolist()}      # 和 A 疊一點（不要剛好貼邊：差 1 nm 就不算碰到）
    C = {"id": "st50_C", "layer": [10, 10, "lc"], "kind": "poly",
         "pts": geom.rect(cx + W * 0.15, cy + W * 0.12, a_, a_).tolist()}
    pg.d["free"] += [A, B, C]
    FF.fab(pg)["exposures"].update({"10/10": 1, "11/11": 2, "12/12": 1})
    pg.changed()
    pg.refresh_all(keep_view=True)
    _upd(root)
    # ---- 局部：點一下邊（沒拖）= 加一個頂點（吸到這條邊的中點）
    pg.start_mode("partial")
    p0 = np.asarray(A["pts"], float)
    bc = np.asarray(B["pts"], float).mean(axis=0)            # 選離 B 最遠的那條邊（不要點到 B 的邊）
    i0 = int(np.argmax([np.hypot(*((p0[i] + p0[(i + 1) % len(p0)]) / 2 - bc)) for i in range(len(p0))]))
    a0, b0 = p0[i0], p0[(i0 + 1) % len(p0)]
    mid = (a0 + b0) / 2
    q = mid + (b0 - a0) * 0.04                            # 靠近中點一點點：要吸到中點
    u, v = pg.canvas.w2s(*q)
    n0 = len(A["pts"])
    pg._motion(_MouseEv(u, v), *q)
    pg._click(_MouseEv(u, v), *q)
    pg._release(_MouseEv(u, v), *q)
    _upd(root)
    A = next(g for g in pg.d["free"] if g["id"] == "st50_A")
    assert len(A["pts"]) == n0 + 1, "局部模式點一下邊要加一個頂點"
    nv = np.asarray(A["pts"][i0 + 1], float)
    assert np.allclose(nv, mid, atol=1e-3), f"加的頂點要吸到邊的中點：{nv} vs {mid}"
    # ---- 拖這個頂點到 C 的頂點附近 → 吸過去
    tgt = np.asarray(C["pts"][0], float)
    near = tgt + np.array([3.0, -2.0]) / pg.canvas.s
    u0, v0 = pg.canvas.w2s(*nv)
    u1, v1 = pg.canvas.w2s(*near)
    pg._motion(_MouseEv(u0, v0), *nv)
    pg._click(_MouseEv(u0, v0), *nv)
    pg._drag(_MouseEv((u0 + u1) / 2, (v0 + v1) / 2), *((nv + near) / 2))
    pg._drag(_MouseEv(u1, v1), *near)
    pg._release(_MouseEv(u1, v1), *near)
    A = next(g for g in pg.d["free"] if g["id"] == "st50_A")
    assert np.allclose(A["pts"][i0 + 1], tgt, atol=1e-3), f"拖頂點要吸到別的形狀的頂點：{A['pts'][i0 + 1]} vs {tgt}"
    pg.undo()                                             # 拖頂點復原
    pg.undo()                                             # 加頂點復原
    A = next(g for g in pg.d["free"] if g["id"] == "st50_A")
    assert len(A["pts"]) == n0, "Ctrl+Z 要回到加頂點之前"
    # ---- 移動模式：選著 C，按在空白處拖 = 移動 C
    pg.start_mode("move")
    pg.gs.items = [("free", "st50_C")]
    c0 = np.asarray(C["pts"], float).mean(axis=0)
    e0 = np.array([cx + W * 0.30, cy - W * 0.25])          # 空白的地方
    d_ = np.array([W * 0.05, 0.0])
    s0 = pg.canvas.w2s(*e0)
    s1 = pg.canvas.w2s(*(e0 + d_))
    pg._click(_MouseEv(*s0), *e0)
    pg._drag(_MouseEv((s0[0] + s1[0]) / 2, s0[1]), *(e0 + d_ / 2))
    pg._drag(_MouseEv(*s1), *(e0 + d_))
    pg._release(_MouseEv(*s1), *(e0 + d_))
    C = next(g for g in pg.d["free"] if g["id"] == "st50_C")
    moved = np.asarray(C["pts"], float).mean(axis=0) - c0
    assert moved[0] > d_[0] * 0.5, f"移動模式在空白處拖也要移動選著的：{moved}"
    pg.start_mode("select")
    # ---- 點座標：複製 / 貼上 Excel 的兩欄
    pg.gs.items = []
    pg.sel = ("free", "st50_C")
    pg.fill_props()
    _upd(root)
    ed = getattr(pg, "_vx_ed", None)
    assert ed and "paste" in ed and "copy" in ed, "選了形狀要有點座标的複製 / 貼上"
    txt = ed["copy"]()
    assert txt and txt.count("\n") == len(C["pts"]) - 1
    bx, by = cx + W * 0.15, cy + W * 0.12
    tri = f"x\ty\n{bx:.3f}\t{by:.3f}\n{bx + a_:.3f}\t{by:.3f}\n{bx:.3f}\t{by + a_:.3f}\n"
    assert ed["paste"](tri)
    C = next(g for g in pg.d["free"] if g["id"] == "st50_C")
    assert len(C["pts"]) == 3, "貼上三個點 = 換成三角形"
    assert ed["paste"]("沒有數字") is None, "看不懂的文字不要貼"
    # ---- 圖層右鍵：改名稱、改編號、把選的移到這一層
    menus = []
    real = tk.Menu.tk_popup
    tk.Menu.tk_popup = lambda self, *a, **k: menus.append(self)
    try:
        pg._fill_layer_tree(force=True)
        _upd(root)
        t = pg.layer_tree
        t.see("12/12")
        _upd(root)
        bb = t.bbox("12/12")
        assert bb, "圖層列表要看得到 12/12"
        ev_ = _MouseEv(bb[0] + 5, bb[1] + bb[3] // 2)
        ev_.x_root, ev_.y_root = t.winfo_rootx() + ev_.x, t.winfo_rooty() + ev_.y
        LP.context_menu(pg, ev_)
    finally:
        tk.Menu.tk_popup = real
    assert menus, "圖層按右鍵要有選單"
    labs = [menus[-1].entrycget(i, "label") for i in range(menus[-1].index("end") + 1)
            if menus[-1].type(i) == "command"]
    for need in ("✎ 改名稱", "# 改編號", "選這一層的全部"):
        assert need in labs, f"圖層右鍵要有「{need}」：{labs}"
    ent = FMo.edit_cell(pg, "12/12", "name")
    assert ent is not None, "改名稱要在列表上出現輸入框"
    ent.destroy()
    pg._lt_edit = None
    assert FMo.rename_layer(pg, 12, 12, "第二次曝光") is None
    assert pg.layers.find(12, 12)["name"] == "第二次曝光"
    assert FMo.renumber_layer(pg, 12, 12, "13/13") is None
    assert pg.layers.find(13, 13) is not None and pg.layers.find(12, 12) is None
    B = next(g for g in pg.d["free"] if g["id"] == "st50_B")
    assert [int(x) for x in B["layer"][:2]] == [13, 13], "改編號：上面的東西要跟著換"
    assert FF.fab(pg)["exposures"].get("13/13") == 1, "改編號：曝光設定要跟著換"
    assert FMo.renumber_layer(pg, 13, 13, "10/10"), "換成已經有的編號要擋下來"
    its = FMo.select_layer(pg, 13, 13)
    assert ("free", "st50_B") in its
    # ---- 換圖層：B 換到第 2 次曝光（11/11）→ 碰到 A → 馬上提醒
    pg.gs.items = [("free", "st50_B")]
    n = FMo.move_selection_to(pg, [11, 11, "LC"])
    _upd(root)
    assert n == 1
    dlg = getattr(pg, "_touch_dlg", None)
    assert dlg is not None and dlg.winfo_exists(), "換圖層後碰到另一次曝光要馬上提醒"
    assert any({h["ka"], h["kb"]} == {"free:st50_A", "free:st50_B"} for h in dlg.hits)
    _audit_window(dlg, "碰到另一次曝光", root)
    dlg.allow()
    _upd(root)
    assert ["free:st50_A", "free:st50_B"] in FF.fab(pg)["allow_touch"], "故意連在一起要記下來"
    assert not FMo.touches_for(pg, [("free", "st50_B")]), "故意連在一起：之後不再提醒"
    assert FMo.clear_allowed(pg) == 1 and FMo.touches_for(pg, [("free", "st50_B")])
    # 復原按鈕
    pg.gs.items = [("free", "st50_B")]
    FMo.move_selection_to(pg, [10, 10, "lc"])
    pg.gs.items = [("free", "st50_B")]
    FMo.move_selection_to(pg, [11, 11, "LC"])
    _upd(root)
    dlg = pg._touch_dlg
    dlg.undo()
    B = next(g for g in pg.d["free"] if g["id"] == "st50_B")
    assert [int(x) for x in B["layer"][:2]] == [10, 10], "提醒視窗的「復原」要回到換之前"
    # ---- Ctrl+L：跳出換到哪一層的選單
    menus.clear()
    tk.Menu.tk_popup = lambda self, *a, **k: menus.append(self)
    try:
        pg.gs.items = [("free", "st50_B")]
        assert FMo.change_layer_menu(pg, 10, 10) is not None and menus
    finally:
        tk.Menu.tk_popup = real
    # ---- 工具列窄的時候只留圖示（字不會被切掉）
    tb._icon_only = False
    tb._full = None
    tb.update_idletasks()
    real_w, real_top = tb.winfo_width, tb.winfo_toplevel

    class _Top:
        def __init__(self, h):
            self.h = h

        def winfo_height(self):
            return self.h
    tb.winfo_width = lambda: 200
    tb.winfo_toplevel = lambda: _Top(3000)
    try:
        tb._fit()
        assert tb._icon_only and str(tb.btns["select"].cget("compound")) == "image", "窄的時候只留圖示"
        tb.winfo_width = lambda: 5000
        tb._fit()
        assert not tb._icon_only and str(tb.btns["select"].cget("compound")) == "top", "夠寬就把字放回來"
        tb.winfo_toplevel = lambda: _Top(300)
        tb._fit()
        assert tb._short and not tb.winfo_manager(), "視窗很矮時工具列收起來（畫布留高度），模式按鈕放回上面那一排"
        assert all(not pg.ribbon.top._hidden.__contains__(b) for b in pg.mini_btns.values())
        tb.winfo_toplevel = lambda: _Top(3000)
        tb._fit()
        assert not tb._short and tb.winfo_manager(), "視窗夠高時工具列要出來"
        assert all(b in pg.ribbon.top._hidden for b in pg.mini_btns.values()), "工具列出來時上面那排的小按鈕藏起來"
        tb.winfo_width = real_w                               # 真的寬度、工具列出來：字和按鈕都不能被切掉
        tb._full = None
        tb._fit()
        _upd(root)
        _LAYOUT_EXTRA.extend(_layout_audit(pg.frame, "Flake 工具列出來時（v0.50）"))
    finally:
        tb.winfo_width, tb.winfo_toplevel = real_w, real_top
        tb._fit()
        _upd(root)
    _LAYOUT_EXTRA.extend(_layout_audit(pg.frame, "Flake 工具列收起來時（v0.50）"))
    # ---- 放回去
    if pg.layers.find(13, 13) is not None:
        pg.layers.remove(13, 13)
    for k_, v_ in saved.items():
        if v_ is None:
            pg.d.pop(k_, None)
        else:
            pg.d[k_] = v_
    del pg.undo_stack[n_undo:]
    pg.redo_stack.clear()
    pg.sel, pg.multi = None, []
    pg.gs.items = []
    pg.layers_changed()
    pg.refresh_all(keep_view=True)
    _upd(root)
    return "v0.50：工具列、移動、局部加頂點 + 吸附、貼座標、圖層改名 / 改編號、換層提醒"



def _gui_v0530(app, root, pump, pg):
    """v0.53（照 KLayout）：局部改範本形狀、點在形狀裡面整個拖、組合方式（合併 / 擦掉 / 遮罩…）、圖層表點一層 = 畫在那層、
    布林運算含範本形狀、九種尺、移動距離、游標 / 頂點座標、雙擊形狀 = 形狀屬性。全部用合成的形狀。"""
    import copy
    import tkinter as tk
    import numpy as np
    from .gui import flake_edit as FE
    from .gui import flake_extra as FX
    from .gui import flake_select as FS_
    from .gui import shape_props as SP
    from .layout import geom
    from .layout import project as P
    keys = ("free", "rulers", "template")
    saved = {k: copy.deepcopy(pg.d.get(k)) for k in keys}
    st0 = {k: copy.deepcopy(pg.st.get(k)) for k in ("ruler_kind", "new_layer", "move_by", "combine_mode")}
    n_undo = len(pg.undo_stack)
    pg.cancel_mode()
    pg.show_step(3)
    _upd(root)
    cv = pg.canvas
    gs = pg.gs
    if pg.layers.find(10, 10) is None:
        pg.layers.set(10, 10, name="lc", role="electrode")
    vb_old = tuple(cv.view_box())
    W = vb_old[2] - vb_old[0]
    H = vb_old[3] - vb_old[1]
    # 在所有形狀右邊找一塊空地來測：不會剛好點到範本的邊（Mac 視窗大小每次不一樣，以前偶爾會點到別的形狀）
    xs_ = [vb_old[2]]
    for s_ in P.all_shapes(pg.d, pg.tpl, pg.tips):
        if len(s_.pts):
            xs_.append(float(np.max(np.asarray(s_.pts, float)[:, 0])))
    sx0 = max(xs_) + W * 0.5
    vb = (sx0, vb_old[1], sx0 + W, vb_old[3])
    cv.fit(vb, 0.0)
    _upd(root)
    vb = tuple(cv.view_box())
    cx, cy = (vb[0] + vb[2]) / 2, (vb[1] + vb[3]) / 2
    W = vb[2] - vb[0]
    a_ = W * 0.06
    ALT = FE.ALT_MASK

    def ev(x, y, state=ALT):                              # 預設按著 Alt：不吸附，位置才算得準
        return _FlakeEv(*cv.w2s(x, y), state=state)

    def fr(oid):
        return next((g for g in pg.d["free"] if g["id"] == oid), None)

    def n_tpl():
        return sum(1 for s_ in P.all_shapes(pg.d, pg.tpl, pg.tips) if s_.tag == "template")

    def drag_(p0, p1):
        p0, p1 = np.asarray(p0, float), np.asarray(p1, float)
        pg._click(ev(*p0), *p0)
        pg._drag(ev(*((p0 + p1) / 2)), *((p0 + p1) / 2))
        pg._drag(ev(*p1), *p1)
        pg._release(ev(*p1), *p1)

    A = {"id": "st53_A", "layer": [10, 10, "lc"], "kind": "rect", "pts": geom.rect(cx - W * 0.3, cy - W * 0.15, a_, a_).tolist()}
    pg.d["free"].append(A)
    pg.changed()
    pg.refresh_all(keep_view=True)
    _upd(root)
    # ---- 局部：點在形狀裡面 = 整個形狀一起拖（像 KLayout）
    pg.start_mode("partial")
    c0 = np.asarray(A["pts"], float).mean(axis=0)
    assert pg.pe.hit(*cv.w2s(*c0)) is None and pg.pe.shape_at(*c0) is not None
    drag_(c0, c0 + (a_ * 0.5, 0.0))
    p1 = np.asarray(fr("st53_A")["pts"], float)
    moved = p1.mean(axis=0) - c0
    assert moved[0] > a_ * 0.3 and abs(np.ptp(p1[:, 0]) - a_) < 1e-3, f"局部：點在形狀裡面拖要整個移動：{moved}"
    pg.undo()
    assert np.allclose(np.asarray(fr("st53_A")["pts"], float).mean(axis=0), c0, atol=1e-6)
    # ---- 局部：範本形狀也能改（以前點了沒反應）→ 自動轉成自己畫的
    tm = gs.tpl_items()
    ti = next((i for i, (s_, b_) in tm.items() if s_.closed and len(s_.pts) >= 3 and not s_.meta.get("deleted")), None)
    if ti is not None:
        sh = tm[ti][0]
        nt, nf = n_tpl(), len(pg.d["free"])
        bb_ = geom.bbox(np.asarray(sh.pts, float))
        pad_ = max(bb_[2] - bb_[0], bb_[3] - bb_[1]) * 0.6
        cv.fit((bb_[0] - pad_, bb_[1] - pad_, bb_[2] + pad_, bb_[3] + pad_), 0.0)   # 拉近：邊要夠長才點得到邊（不是頂點）
        _upd(root)
        q = (np.asarray(sh.pts[0], float) * 0.6 + np.asarray(sh.pts[1], float) * 0.4)
        pg._motion(ev(*q), *q)
        assert pg.pe.hover is not None, "局部：滑到範本形狀的邊要變粗"
        pg._click(ev(*q), *q)
        pg._release(ev(*q), *q)
        _upd(root)
        assert len(pg.d["free"]) == nf + 1 and n_tpl() == nt - 1, "局部改範本形狀：要轉成自己畫的形狀"
        assert len(pg.d["free"][-1]["pts"]) >= len(sh.pts) + 1, \
            ("點一下邊要加一個頂點", pg.mode, pg.pe.hover, str(pg.app.status_var.get() if hasattr(pg.app, "status_var") else ""))
        pg.undo()
        pg.undo()
        assert n_tpl() == nt and len(pg.d["free"]) == nf, "Ctrl+Z 兩次退回範本形狀"
        cv.fit(tuple(vb), 0.0)
        _upd(root)
    pg.cancel_mode()
    # ---- 圖層表點一層 = 之後畫在那一層；畫的時候下面寫畫在哪一層
    t = pg.layer_tree
    pg._fill_layer_tree(force=True)
    _upd(root)
    assert t.exists("10/10"), "圖層表要有 10/10"
    t.selection_set("10/10")
    assert pg.layer_click_draw("10/10") and pg.new_layer()[:2] == [10, 10]
    pg.start_mode("rect")
    assert "畫在 10/10" in str(pg.mode_lab.cget("text")), pg.mode_lab.cget("text")
    pg.cancel_mode()
    t.selection_remove(*t.selection())
    pg._layer_filter_changed()
    # ---- 組合方式：合併 / 擦掉 / 遮罩（畫的時候就組合，Ctrl+Z 一起復原）
    tb = pg.toolbar
    assert "_combine" in tb.btns and "_union" not in tb.btns, "工具列：合併 / 相減整合成組合方式"
    m = tb.combine_menu(popup=False)
    assert m.index("end") >= 7
    m.invoke(1)                                           # 合併（Merge）
    assert FX.combine_mode(pg) == "merge" and "合併" in str(tb.btns["_combine"].cget("text"))
    assert pg.combine_var.get() == "合併", "畫圖頁的「組合」要跟著變"
    ap = np.asarray(fr("st53_A")["pts"], float)
    x0, y0, x1, y1 = ap[:, 0].min(), ap[:, 1].min(), ap[:, 0].max(), ap[:, 1].max()
    nf = len(pg.d["free"])
    pg.start_mode("rect")
    # v0.56：拆開量：按下、拖兩下、放開（合併在這裡）、畫面更新
    p0_, p1_ = np.array((x1 - a_ * 0.2, y0 + a_ * 0.2)), np.array((x1 + a_ * 0.5, y0 + a_ * 0.6))
    ph_ = []

    def tstep(name, fn):
        t_ = time.perf_counter()
        fn()
        ph_.append((name, (time.perf_counter() - t_) * 1000))
    t_merge = time.perf_counter()
    tstep("按下", lambda: (pg._click(ev(*p0_), *p0_), _upd(root)))
    tstep("拖 1", lambda: (pg._drag(ev(*((p0_ + p1_) / 2)), *((p0_ + p1_) / 2)), _upd(root)))
    tstep("拖 2", lambda: (pg._drag(ev(*p1_), *p1_), _upd(root)))
    tstep("放開（合併）", lambda: pg._release(ev(*p1_), *p1_))
    tstep("畫面更新", lambda: _upd(root))
    t_merge = (time.perf_counter() - t_merge) * 1000          # v0.55：畫一個矩形（合併）到畫面更新好要多久（看卡不卡）
    _SWEEP_TIMES.append(("Flake 畫圖", "合併畫一個矩形（拖曳 + 合併 + 重畫）", t_merge))
    print("  ⏱ 合併畫一個矩形：" + "、".join(f"{n_} {t_:.0f} ms" for n_, t_ in ph_), flush=True)
    assert fr("st53_A") is None and len(pg.d["free"]) == nf, "合併：畫的矩形和 A 合成一塊"
    merged = pg.d["free"][-1]
    assert abs(geom.area(np.asarray(merged["pts"], float))) > a_ * a_ * 1.1
    pg.undo()
    assert fr("st53_A") is not None and len(pg.d["free"]) == nf, "Ctrl+Z：畫的和合併一起退回"
    pg.start_mode("rect")                                  # v0.56：同一個動作再做一次，看時間花在哪
    _profile_print("合併畫一個矩形（自己畫的那一層）", lambda: drag_(p0_, p1_), root)
    pg.undo()
    assert fr("st53_A") is not None and len(pg.d["free"]) == nf
    for mode_, msg_ in (("erase", "擦掉：A 被挖掉左邊那一塊（剩一半），畫的不留"), ("mask", "遮罩：A 只留畫的範圍裡面（一半）")):
        FX.set_combine_mode(pg, mode_)
        before = {g["id"] for g in pg.d["free"]}
        pg.start_mode("rect")
        drag_((x0 - a_ * 0.1, y0 - a_ * 0.1), (x0 + a_ * 0.5, y1 + a_ * 0.1))
        _upd(root)
        got = [g for g in pg.d["free"] if g["id"] not in before]
        area_ = sum(abs(geom.area(np.asarray(g["pts"], float))) for g in got)
        assert fr("st53_A") is None and got and abs(area_ - a_ * a_ * 0.5) < a_ * a_ * 0.05, (msg_, area_ / (a_ * a_))
        pg.undo()
        assert fr("st53_A") is not None
    FX.set_combine_mode(pg, "add")
    pg.cancel_mode()
    pg.set_new_layer(st0["new_layer"])
    _upd(root)
    # ---- 合併選取的：同一層的範本形狀也算
    if ti is not None:
        sh = gs.tpl_items()[ti][0]
        bb_ = geom.bbox(np.asarray(sh.pts, float))
        Bq = {"id": "st53_B", "layer": [int(sh.layer), int(sh.datatype), sh.name or ""], "kind": "rect",
              "pts": geom.rect(bb_[2], (bb_[1] + bb_[3]) / 2, (bb_[2] - bb_[0]) * 0.8, (bb_[3] - bb_[1]) * 0.5).tolist()}
        pg.d["free"].append(Bq)
        pg.changed()
        nt = n_tpl()
        # v0.56：在範本那一層用「合併」畫矩形（使用者影片：1/1 marker 範本層，卡卡的）→ 看時間花在哪
        st_nl = pg.st.get("new_layer")
        pg.set_new_layer((int(sh.layer), int(sh.datatype)))
        FX.set_combine_mode(pg, "merge")
        pg.start_mode("rect")
        nu_ = len(pg.undo_stack)
        q0 = np.array((bb_[2] - (bb_[2] - bb_[0]) * 0.2, (bb_[1] + bb_[3]) / 2))
        q1 = np.array((bb_[2] + (bb_[2] - bb_[0]) * 0.5, bb_[3] + (bb_[3] - bb_[1]) * 0.3))
        _profile_print("合併畫一個矩形（範本 marker 那一層）", lambda: drag_(q0, q1), root)
        if len(pg.undo_stack) > nu_:
            pg.undo()
        assert n_tpl() == nt and fr("st53_B") is not None, "範本那一層合併後 Ctrl+Z 要回來"
        FX.set_combine_mode(pg, "add")
        pg.cancel_mode()
        pg.set_new_layer(st_nl)
        res = FX.boolean_op(pg, "union", [("free", "st53_B"), ("tpl", ti)])
        assert res and fr("st53_B") is None and n_tpl() == nt - 1, "合併選取的：範本形狀也要合進去"
        # v0.55：被合併吃掉的範本形狀：不畫灰色虛線、選不到（Delete 刪的才留虛線）
        gone_ = next((s_ for s_, _b in pg.placed() if s_.meta.get("tpl_i") == ti), None)
        assert gone_ is not None and gone_.meta.get("deleted") and gone_.meta.get("absorbed"), gone_ and gone_.meta
        assert ti not in gs.tpl_items(), "合併吃掉的範本形狀選不到"
        pg.undo()
        assert n_tpl() == nt and fr("st53_B") is not None
        pg.d["free"] = [g for g in pg.d["free"] if g["id"] != "st53_B"]
        pg.changed()
    # ---- 九種尺（照 KLayout）
    n_r = len(pg.d.get("rulers") or [])
    rm = tb.ruler_menu(popup=False)
    assert rm.index("end") == 8, "尺的種類要有九種"
    rm.invoke(8)
    assert FE.ruler_kind(pg) == "box" and pg.mode == "measure"
    for q in ((cx, cy + W * 0.25), (cx + W * 0.08, cy + W * 0.3)):
        pg._click(ev(*q), *q)
    pg.set_ruler_kind("cross")
    q = (cx - W * 0.1, cy + W * 0.25)
    pg._click(ev(*q), *q)
    pg.set_ruler_kind("ellipse")
    for q in ((cx + W * 0.1, cy + W * 0.2), (cx + W * 0.2, cy + W * 0.25)):
        pg._click(ev(*q), *q)
    pg.set_ruler_kind("radius")
    R_ = W * 0.05
    for k in range(3):
        q = (cx + W * 0.25 + R_ * np.cos(k * 1.2), cy + R_ * np.sin(k * 1.2))
        pg._click(ev(*q), *q)
    rs = pg.d["rulers"][n_r:]
    kinds = [r.get("kind") for r in rs if isinstance(r, dict)]
    assert kinds == ["box", "cross", "ellipse", "radius"], kinds
    from .layout import rulers as RU
    assert abs(RU.values("radius", rs[-1]["pts"])["r"] - R_) < R_ * 0.02, "半徑：三點在圓上，量到的半徑要對"
    pg.set_ruler_kind("edge")
    ap = np.asarray(fr("st53_A")["pts"], float)
    qe = (ap[0] + ap[1]) / 2
    pg._motion(ev(*qe), *qe)
    assert pg._edge_preview is not None, "量邊長：滑到邊要變粗"
    pg._click(ev(*qe), *qe)
    r_ = pg.d["rulers"][-1]
    assert not isinstance(r_, dict) and abs(np.hypot(*(np.subtract(r_[1], r_[0]))) - a_) < 1e-3, "量邊長：整條邊的長度"
    cv.redraw()
    cr = next(i for i, r in enumerate(pg.d["rulers"]) if isinstance(r, dict) and r.get("kind") == "cross")
    assert FX.ruler_near(pg, *cv.w2s(*pg.d["rulers"][cr]["pts"][0])) == cr, "十字尺：點得到"
    pg.cancel_mode()
    pg.st["ruler_kind"] = "line"
    # ---- 移動距離（像 KLayout 的 Move By）
    gs.items = [("free", "st53_A")]
    pg.sel = None
    dlg = gs.start_move_by()
    assert isinstance(dlg, FS_.MoveByDialog)
    _audit_window(dlg, "Flake：移動距離", root)
    dlg.vars["dx"].set("5")
    dlg.vars["dy"].set("-2")
    _upd(root)
    assert gs.ghost == (5.0, -2.0), gs.ghost
    c1 = np.asarray(fr("st53_A")["pts"], float).mean(axis=0)
    assert dlg.apply_again() and dlg.winfo_exists(), "「套用，繼續移」視窗不能關"
    assert dlg.apply() and not dlg.winfo_exists()
    c2 = np.asarray(fr("st53_A")["pts"], float).mean(axis=0)
    assert np.allclose(c2 - c1, (10.0, -4.0), atol=2e-3), c2 - c1          # 座標會對齊到 1 nm
    assert pg.st.get("move_by") == [5.0, -2.0], "記住上次的距離"
    pg.undo()
    pg.undo()
    # ---- 游標 / 頂點的絕對座標、複製
    pg.start_mode("select")
    v0 = np.asarray(fr("st53_A")["pts"][0], float)
    pg._motion(ev(*v0, state=0), *v0)
    pg._coord_hover_run()
    assert pg.vtx_var.get().startswith("頂點 #") and pg.canvas.coord_var.get().startswith("x "), pg.vtx_var.get()
    assert f"{v0[0]:,.3f}" in pg.canvas.coord_var.get(), "滑到頂點：座標要寫那個頂點的"
    txt = pg.copy_coord()
    xs = [float(v) for v in txt.split("\t")]
    assert np.allclose(xs, v0, atol=1e-3), (txt, v0)
    # ---- 選了形狀：下面寫它在哪一層（像 KLayout）
    pg.sel, gs.items = ("free", "st53_A"), []
    pg.fill_props()
    assert "圖層 10/10" in pg.sel_layer_var.get(), pg.sel_layer_var.get()
    pg.sel = None
    pg.fill_props()
    assert pg.sel_layer_var.get() == ""
    # ---- 雙擊形狀 = 形狀屬性（每個點的座標，可以改）
    c0 = np.asarray(fr("st53_A")["pts"], float).mean(axis=0)
    pg._double(ev(*c0, state=0), *c0)
    dlg = getattr(pg, "_shape_props", None)
    assert isinstance(dlg, SP.ShapePropsDialog) and dlg.kind == "free" and dlg.oid == "st53_A", "雙擊形狀要開形狀屬性"
    _audit_window(dlg, "Flake：形狀屬性", root)
    pts = dlg.points()
    assert len(pts) == 4
    new = [(x_ + 1.0, y_) for x_, y_ in pts]
    dlg.text.delete("1.0", "end")
    dlg.text.insert("1.0", "\n".join(f"{x_}\t{y_}" for x_, y_ in new))
    dlg._modified()
    assert dlg.changed() and dlg.copy().count("\n") == 3
    assert dlg.apply()
    assert np.allclose(np.asarray(fr("st53_A")["pts"], float), new, atol=1e-3)
    pg.undo()
    if ti is not None:
        d2 = SP.open_for(pg, "tpl", ti)
        assert d2 is not None and not d2.changed()
        d2.cancel()
    # ---- 放回去
    for k, v in saved.items():
        pg.d[k] = v
    for k, v in st0.items():
        if v is None:
            pg.st.pop(k, None)
        else:
            pg.st[k] = v
    pg.set_new_layer(st0["new_layer"])
    tb.sync_combine()
    del pg.undo_stack[n_undo:]
    pg.redo_stack.clear()
    pg.sel, pg.multi = None, []
    gs.items = []
    pg._tpl_cache = None
    gs._tm = (None, {})
    pg.cancel_mode()
    cv.fit(vb_old, 0.0)
    pg.refresh_all(keep_view=True)
    _upd(root)
    return f"v0.53：局部改範本、組合方式（合併畫一個矩形 {t_merge:.0f} ms）、圖層表選層、九種尺、移動距離、座標、形狀屬性"

def _gui_v0570(app, root, pump, pg):
    """v0.57：工具列的多邊形 / 矩形 / 路徑 / 文字都畫在圖層表選的那一層、多邊形是實心的電極（以前工具列的多邊形變成 flake）；
    加文字的小視窗跟著圖層表換層；矩形的座標可以換成「左下 / 右上」；平台座標表看得懂整張表（有 Lens Z、Stage Z）。合成資料。"""
    import copy
    import numpy as np
    from .gui import flake_dialogs as FD
    from .gui import flake_extra as FX
    from .gui import flake_modes as FMo
    from .gui.guide import TIPS
    from .layout import geom
    from .layout import project as P
    keys = ("free", "texts", "flakes", "template", "stage")
    saved = {k: copy.deepcopy(pg.d.get(k)) for k in keys}
    st0 = {k: copy.deepcopy(pg.st.get(k)) for k in ("new_layer", "rect_coord", "combine_mode")}
    n_undo = len(pg.undo_stack)
    pg.cancel_mode()
    pg.show_step(3)
    pg.st["combine_mode"] = None
    _upd(root)
    if pg.layers.find(10, 10) is None:
        pg.layers.set(10, 10, name="lc", role="electrode")
    if pg.layers.find(11, 0) is None:
        pg.layers.set(11, 0, name="st57", role="electrode")
    t = pg.layer_tree
    pg._fill_layer_tree(force=True)
    _upd(root)
    assert t.exists("10/10") and t.exists("11/0"), "圖層表要有 10/10、11/0"
    t.selection_set("10/10")
    assert pg.layer_click_draw("10/10") and pg.new_layer()[:2] == [10, 10]
    xs_ = [0.0]
    for s_ in P.all_shapes(pg.d, pg.tpl, pg.tips):
        if len(s_.pts):
            xs_.append(float(np.max(np.asarray(s_.pts, float)[:, 0])))
    x0 = max(xs_) + 500.0                                  # 在所有形狀右邊的空地（不會吸到別的形狀）
    nf = len(pg.d["flakes"])
    # ---- 工具列的「多邊形」= 電極（放 10/10、實心），不是 flake
    cmd = FMo._command(pg, "poly", {})
    cmd()
    assert pg.mode == "poly" and pg.mode_arg == "free", (pg.mode, pg.mode_arg)
    assert "畫在 10/10" in str(pg.mode_lab.cget("text")), pg.mode_lab.cget("text")
    tri = [(x0, 0.0), (x0 + 40.0, 0.0), (x0 + 20.0, 30.0)]
    pg.poly_pts = list(tri)
    pg.finish_poly()
    g = pg.d["free"][-1]
    assert len(pg.d["flakes"]) == nf, "工具列的多邊形不能變成 flake"
    assert g["layer"][:2] == [10, 10] and g.get("kind") == "poly" and abs(geom.area(g["pts"])) > 500, g
    shp = next((s_ for s_ in P.all_shapes(pg.d, pg.tpl, pg.tips) if (s_.meta or {}).get("id") == g["id"]), None)
    assert shp is not None and shp.closed and (shp.layer, shp.datatype) == (10, 10), "多邊形要是封閉、實心（匯出、填色）"
    pg.cancel_mode()
    pg.start_mode("poly")                                  # 沒指定也是電極
    pg.poly_pts = [(x0, 60.0), (x0 + 30.0, 60.0), (x0 + 30.0, 90.0)]
    pg.finish_poly()
    assert len(pg.d["flakes"]) == nf and pg.d["free"][-1]["layer"][:2] == [10, 10]
    pg.cancel_mode()
    # ---- 矩形、路徑：一樣在選的那一層
    r = pg.add_shape(geom.rect(x0 + 100.0, 0.0, 40.0, 20.0), kind="rect")
    assert r["layer"][:2] == [10, 10]
    pg.start_mode("path")
    pg.path_pts = [(x0, 150.0), (x0 + 80.0, 150.0)]
    pth = pg.finish_path()
    assert pth is not None and pth["layer"][:2] == [10, 10] and pth.get("path"), "路徑要在選的那一層"
    pg.cancel_mode()
    # ---- 文字：放選的那一層；小視窗開著時圖層表換層 → 新文字跟著換
    tx = FX.add_text(pg, "AB12", x0, 200.0, h=20.0, select=False)
    assert tx["layer"][:2] == [10, 10]
    polys = P.text_polys_of(tx)
    assert polys and all(abs(geom.area(q)) > 1e-3 for q in polys), "文字要是實心的封閉多邊形"
    dlg = FX.open_text_dialog(pg)
    _upd(root)
    t.selection_set("11/0")
    assert pg.layer_click_draw("11/0") and pg.new_layer()[:2] == [11, 0]
    assert dlg.layer_var.get().startswith("11/0") or "11/0" in dlg.layer_var.get(), dlg.layer_var.get()
    dlg.close()
    t.selection_set("10/10")
    pg.layer_click_draw("10/10")
    # ---- 矩形：每個點 ⇄ 左下 / 右上（像 KLayout 的 Box）
    pg.st["rect_coord"] = "pts"
    pg.sel, pg.multi = ("free", r["id"]), []
    pg.gs.items = []
    pg.fill_props()
    _upd(root)
    vx = pg._vx_ed
    assert vx is not None and vx.get("toggle") is not None, "矩形要有「⇄ 左下 / 右上」"
    tog = vx["toggle"]
    assert str(tog.cget("text")) in TIPS["Flake"] and "⇄ 每個點" in TIPS["Flake"]
    tog.invoke()
    _upd(root)
    assert pg.st["rect_coord"] == "box" and vx["box"]["frame"].winfo_ismapped(), "按了要看到左下 / 右上"
    bv = vx["box"]["vars"]
    assert abs(float(bv["lx"].get()) - (x0 + 80.0)) < 1e-3 and abs(float(bv["uy"].get()) - 10.0) < 1e-3, \
        [v.get() for v in bv.values()]
    bv["lx"].set(f"{x0 + 70.0:.3f}")
    bv["uy"].set("25")
    assert vx["apply_box"]()
    rr = next(x for x in pg.d["free"] if x["id"] == r["id"])
    b_ = geom.bbox(rr["pts"])
    assert np.allclose(b_, (x0 + 70.0, -10.0, x0 + 120.0, 25.0), atol=1e-3) and len(rr["pts"]) == 4, b_
    pg.app.root.update()
    _upd(root)
    vx2 = pg._vx_ed                                        # 改完右邊重建：還是左下 / 右上的看法
    assert vx2 is not None and vx2["box"] is not None and vx2["box"]["frame"].winfo_ismapped()
    vx2["toggle"].invoke()
    _upd(root)
    assert pg.st["rect_coord"] == "pts" and not vx2["box"]["frame"].winfo_ismapped()
    # ---- 左下 / 右上、每個點的欄位上面寫 x、y（v0.57 第二批）
    import tkinter as tk
    vx2["toggle"].invoke()
    _upd(root)
    heads = [str(w.cget("text")) for w in vx2["box"]["frame"].winfo_children() if isinstance(w, tk.Label)]
    assert "x" in heads and "y" in heads, heads
    vx2["toggle"].invoke()
    _upd(root)
    # ---- 格點「自動」：跟著縮放變細；按住 Alt 拖 = 不對齊格點
    g_old = pg.st.get("grid")
    pg.set_grid("auto")
    assert pg.grid_var.get().startswith("自動") and pg.grid_is_auto()
    cv = pg.canvas
    vb0 = tuple(cv.view_box())
    g1 = pg.grid()
    w0 = vb0[2] - vb0[0]
    cv.fit((vb0[0], vb0[1], vb0[0] + w0 / 20, vb0[1] + (vb0[3] - vb0[1]) / 20), 0.0)
    _upd(root)
    g2 = pg.grid()
    assert 0 < g2 < g1 and g2 * cv.s >= pg.auto_grid_px() - 1e-6, (g1, g2, cv.s)
    # v0.59：自動格點的粗細自己選（下拉「自動 12px」或自己打）
    pg.grid_var.set("自動 12px")
    pg._grid_picked()
    assert pg.auto_grid_px() == 12 and pg.grid_var.get() == "自動 12px" and pg.grid_is_auto()
    g3 = pg.grid()
    assert g3 >= g2 and g3 * cv.s >= 12 - 1e-6, (g2, g3)
    assert "自動 3px" in tuple(pg.grid_cb.cget("values"))
    pg.grid_var.set("自動")
    pg._grid_picked()
    assert pg.auto_grid_px() == pg.AUTO_GRID_PX
    assert pg.grid_xy(1.2345, 0.0)[0] != 1.2345 or g2 <= 0.001
    cv.fit(vb0, 0.0)
    _upd(root)
    pg.set_grid(5)
    pg._no_snap = True
    assert pg.grid() == 5 and pg.grid(snap=True) == 0, "按住 Alt：拖曳不對齊格點"
    pg._no_snap = False
    assert pg.grid(snap=True) == 5
    from .gui import flake_edit as FE_
    pg.set_grid("auto")
    assert FE_.toggle_grid(pg) == 0 and FE_.toggle_grid(pg) > 0 and pg.grid_is_auto(), "G 關掉再打開要回到自動"
    pg.st["grid"] = g_old
    pg.set_grid(g_old if g_old == "auto" else float(g_old or 0.0))
    # ---- v0.59：在範本上框 / 點 → 範本中心（框住的 marker 合起來的中心放到樣品的位置）
    if pg.tpl is not None:
        if not pg.d["template"].get("pos"):
            pg.set_sample_pos(5000.0, 5000.0)
        pos = [float(v) for v in pg.d["template"]["pos"]]
        sh = [s_ for s_, b_ in pg.placed() if not (s_.meta or {}).get("deleted") and len(s_.pts) >= 3]
        assert sh, "範本要有形狀"
        bb = geom.bbox(sh[0].pts)
        pad = max(bb[2] - bb[0], bb[3] - bb[1]) * 0.2 + 1.0
        box = (bb[0] - pad, bb[1] - pad, bb[2] + pad, bb[3] + pad)
        want = P.center_in_box(sh, box)
        assert want is not None
        n_u = len(pg.undo_stack)
        c = pg.pick_template_center(box=box)
        assert c is not None and len(pg.undo_stack) == n_u + 1
        sh2 = [s_ for s_, b_ in pg.placed() if not (s_.meta or {}).get("deleted") and len(s_.pts) >= 3]
        got = P.center_in_box(sh2, (box[0] - want[0] + pos[0], box[1] - want[1] + pos[1],
                                    box[2] - want[0] + pos[0], box[3] - want[1] + pos[1]))
        assert got is not None and abs(got[0] - pos[0]) < 1e-3 and abs(got[1] - pos[1]) < 1e-3, (got, pos)
        assert abs(float(pg.tc_x.get().replace(",", "")) - c[0]) < 1e-3, "第 1 步的範本中心欄位要跟著換"
        pg.undo()
        # 用滑鼠：模式 → 框一塊 → 放開
        pg.start_mode("pick_tc")
        assert pg.mode == "pick_tc" and "範本中心" in str(pg.mode_lab.cget("text"))
        cvs = pg.canvas
        bb = geom.bbox(sh[0].pts)

        def evp(x_, y_):
            return _FlakeEv(*cvs.w2s(x_, y_), state=0)
        p0, p1 = (bb[0] - pad, bb[1] - pad), (bb[2] + pad, bb[3] + pad)
        if (p1[0] - p0[0]) * cvs.s < 12:
            cvs.fit((p0[0] - pad, p0[1] - pad, p1[0] + pad, p1[1] + pad), 0.0)
            _upd(root)
        pg._click(evp(*p0), *p0)
        pg._drag(evp(*p1), *p1)
        pg._tc_preview = None
        pg.canvas.redraw()                                # v0.59：放開前就畫出算出來的中心（預覽十字）
        _upd(root)
        want2 = P.center_in_box([s_ for s_, b_ in pg.placed() if not (s_.meta or {}).get("deleted")], (*p0, *p1))
        assert pg._tc_preview is not None and want2 is not None and \
            abs(pg._tc_preview[0] - want2[0]) < 1e-6 and abs(pg._tc_preview[1] - want2[1]) < 1e-6, (pg._tc_preview, want2)
        pg._release(evp(*p1), *p1)
        assert pg.mode != "pick_tc" and pg.d["template"].get("center") is not None, "框完要設好範本中心"
        pg.undo()
        from .gui.guide import TIPS as TIPS_
        assert "◎ 在範本上點中心…" in TIPS_["Flake"]
    # ---- v0.60：工具列的分頁名稱（檢視、畫圖…）拿到的高度夠（雲端 125% 偶爾被切掉一半）
    _upd(root)
    assert pg.ribbon.check_height() is False, "Flake 工具列的分頁名稱被切掉"
    # ---- v0.59：填色、範本的半透明圖只留有東西的範圍（Tk 顯示時要混色的 pixel 少，切回 Flake 比較快）
    from .gui.flake_page import crop_box
    from PIL import Image as _Im
    im_ = _Im.new("RGBA", (400, 300), (0, 0, 0, 0))
    assert crop_box(im_) == ()
    im_.paste((255, 0, 0, 90), (50, 60, 120, 100))
    assert crop_box(im_) == (50, 60, 120, 100)
    assert crop_box(_Im.new("RGBA", (40, 30), (1, 2, 3, 50))) is None
    pg.show["fill"] = True
    pg.canvas.redraw()
    _upd(root)
    ft = getattr(pg, "_fill_tk", None)
    if ft is not None and ft[1] is not None:
        w_, h_ = pg.canvas.size()
        assert ft[1].width() * ft[1].height() <= w_ * h_, "填色的圖不能比畫布大"
        it_ = pg.canvas.cv.find_withtag("fills")
        assert it_ and tuple(round(v) for v in pg.canvas.cv.coords(it_[0])) == (ft[2], ft[3])
    # ---- 平台座標表：顯微鏡整張表（No. / Objective / X / Y / Lens Z / Stage Z）
    if pg.tpl is not None:
        dlg = FD.StageDialog(pg)
        dlg.text.delete("1.0", "end")
        dlg.text.insert("1.0", "No.\tObjective\tX\tY\tLens Z\tStage Z\n"
                               "1\tX2000\t-4239µm\t-8883µm\t1945\t42308\n"
                               "2\tX2000\t2948µm\t-3171µm\t1945\t42308\n")
        dlg.parse()
        _upd(root)
        assert dlg.pos == (7187.0, 5712.0), dlg.pos
        assert "7,187" in dlg.formula and "5,712" in dlg.formula, dlg.formula
        _audit_window(dlg, "Flake：平台座標（整張表）", root)
        from .gui.guide import TIPS as TIPS2_
        assert str(dlg.tc_btn.cget("text")) in TIPS2_["StageDialog"]
        assert dlg.apply_and_pick(), "平台座標視窗的「◎ 在範本上點中心…」：套用後直接進入選範本中心"
        assert pg.d["template"]["pos"] == [7187.0, 5712.0] and not dlg.winfo_exists()
        pg.cancel_mode()
    # ---- 放回去
    for k, v in saved.items():
        if v is None:
            pg.d.pop(k, None)
        else:
            pg.d[k] = v
    for k, v in st0.items():
        if v is None:
            pg.st.pop(k, None)
        else:
            pg.st[k] = v
    pg.set_new_layer(st0["new_layer"])
    t.selection_remove(*t.selection())
    del pg.undo_stack[n_undo:]
    pg.redo_stack.clear()
    pg.sel, pg.multi = None, []
    pg.gs.items = []
    pg._tpl_cache = None
    pg.cancel_mode()
    pg.refresh_all(keep_view=True)
    _upd(root)
    return "v0.57：工具列畫的形狀都在選的圖層、實心；文字跟著換層；矩形左下 / 右上；平台座標整張表"


def _gui_v0510(app, root, pump, pg):
    """v0.51：自訂工具列、contact 點座標（唯讀、複製）、量距離 / 移到座標滑過去就看到會吸到哪裡。"""
    import copy
    import tkinter as tk
    import numpy as np
    from .gui import flake_modes as FMo
    from .layout import geom
    saved_free = copy.deepcopy(pg.d.get("free"))
    st0 = copy.deepcopy(pg.st.get("toolbar_tools"))
    rk0 = pg.st.get("ruler_kind")
    n_undo = len(pg.undo_stack)
    pg.cancel_mode()
    pg.show_step(3)
    _upd(root)
    tb = pg.toolbar
    # ---- 自訂工具列
    keys = FMo.set_tools(pg, ["select", "partial", "|", "_fit", "_undo", "_save"])
    _upd(root)
    assert list(tb.btns) == ["select", "partial", "_fit", "_undo", "_save"], f"工具列要照設定排：{list(tb.btns)}"
    assert pg.st.get("toolbar_tools") == keys, "工具列設定要記下來"
    assert set(pg.mode_btns) == {"select", "partial"}
    tb.btns["partial"].invoke()
    assert pg.mode == "partial" and str(tb.btns["partial"].cget("style")).endswith("ToolOn.TButton")
    pg.start_mode("select")
    tb.btns["_fit"].invoke()
    _upd(root)
    menus = []
    real = tk.Menu.tk_popup
    tk.Menu.tk_popup = lambda self, *a, **k: menus.append(self)
    try:
        ev = _MouseEv(5, 5)
        ev.x_root, ev.y_root = tb.winfo_rootx() + 5, tb.winfo_rooty() + 5
        assert tb._menu(ev) == "break" and menus, "工具列按右鍵要有「自訂工具列」"
    finally:
        tk.Menu.tk_popup = real
    dlg = FMo.open_toolbar_dialog(pg)
    _upd(root)
    assert dlg.keys == keys
    i = dlg.rest.index("_rotate")
    dlg.off.selection_clear(0, "end")
    dlg.off.selection_set(i)
    dlg.on.selection_clear(0, "end")
    dlg.on.selection_set(0)
    assert dlg.add() and dlg.keys[1] == "_rotate", "加進去：放在左邊選的後面"
    dlg.on.selection_clear(0, "end")
    dlg.on.selection_set(1)
    assert dlg.move(1) and dlg.keys[2] == "_rotate"
    dlg.add_sep()
    dlg.on.selection_clear(0, "end")
    dlg.on.selection_set(len(dlg.keys) - 1)
    assert dlg.remove()
    dlg.apply()
    _upd(root)
    assert "_rotate" in tb.btns and list(tb.btns).index("_rotate") == 2
    _audit_window(dlg, "自訂工具列", root)
    dlg.reset()
    _upd(root)
    assert [k for k in FMo.DEFAULT if k != "|"] == list(tb.btns), "回到預設"
    assert "toolbar_tools" not in pg.st
    dlg.destroy()
    # ---- contact 點座標（唯讀、複製）
    if pg.d.get("arrays"):
        a = pg.d["arrays"][0]
        pg.gs.items = []
        pg.sel = ("array", a["id"])
        pg.fill_props()
        _upd(root)
        ed = getattr(pg, "_arr_coords", None)
        assert ed and len(ed["parts"]) >= a["n"], "選 contact 要列出每一條的點座標"
        body = ed["text"].get("1.0", "end")
        assert "x" in body and any(ch.isdigit() for ch in body)
        assert str(ed["text"].cget("state")) == "disabled", "contact 的座標只能看（唯讀）"
        t1 = ed["copy"]()
        assert t1.count("\t") == len(ed["parts"][0][1])
        ta = ed["copy_all"]()
        assert ta.count("#") >= a["n"]
        _LAYOUT_EXTRA.extend(_layout_audit(pg.prop_host, "contact 的屬性欄（點座標）"))
        pg.sel = None
        pg.fill_props()
    # ---- 量距離：還沒點第一點，滑過去就看到會吸到哪個頂點
    # v0.56：在所有形狀右邊的空地測（以前在目前畫面的固定比例位置，Mac 視窗小時旁邊範本形狀的中點偶爾比較近）
    from .layout import project as P
    vb_old51 = tuple(pg.canvas.view_box())
    W = vb_old51[2] - vb_old51[0]
    xs51 = [vb_old51[2]]
    for s_ in P.all_shapes(pg.d, pg.tpl, pg.tips):
        if len(s_.pts):
            xs51.append(float(np.max(np.asarray(s_.pts, float)[:, 0])))
    sx51 = max(xs51) + W * 0.5
    pg.canvas.fit((sx51, vb_old51[1], sx51 + W, vb_old51[3]), 0.0)
    _upd(root)
    vb = pg.canvas.view_box()
    cx, cy = (vb[0] + vb[2]) / 2, (vb[1] + vb[3]) / 2
    W = vb[2] - vb[0]
    sq = {"id": "st51_S", "layer": [10, 10, "lc"], "kind": "poly",
          "pts": geom.rect(cx - W * 0.25, cy - W * 0.1, W * 0.05, W * 0.05).tolist()}
    ot = {"id": "st51_O", "layer": [10, 10, "lc"], "kind": "poly",
          "pts": geom.rect(cx + W * 0.2, cy + W * 0.1, W * 0.05, W * 0.05).tolist()}
    pg.d["free"] += [sq, ot]
    pg.changed()
    pg.refresh_all(keep_view=True)
    _upd(root)
    pg.st["ruler_kind"] = "line"
    pg.start_mode("measure")
    v0 = np.asarray(sq["pts"][0], float)
    q = v0 + np.array([3.0, 2.0]) / pg.canvas.s
    pg._motion(_MouseEv(*pg.canvas.w2s(*q)), *q)
    mk = pg.gs.mark
    assert mk is not None and mk[2] == "vertex" and np.allclose(mk[:2], v0, atol=1e-4), f"量距離滑過頂點要吸到：{mk}"
    pg.cancel_mode()
    # ---- 移到座標：目標只吸別的形狀（不吸自己）
    pg.gs.items = [("free", "st51_S")]
    assert pg.gs.start_move_to()
    pg.gs.pick_base(*v0)
    _upd(root)
    assert pg.mode == "movetarget"
    v1 = np.asarray(sq["pts"][2], float)                  # 自己的另一個頂點：不能吸
    q1 = v1 + np.array([2.0, 2.0]) / pg.canvas.s
    x1, y1 = pg.gs.pick_target(*q1)
    assert not np.allclose((x1, y1), v1, atol=1e-4), "移到座標的目標不能吸到自己要移動的形狀"
    w0 = np.asarray(ot["pts"][1], float)                  # 別的形狀的頂點：要吸
    q2 = w0 + np.array([2.0, -2.0]) / pg.canvas.s
    pg._motion(_MouseEv(*pg.canvas.w2s(*q2)), *q2)
    assert pg.gs.mark is not None and np.allclose(pg.gs.mark[:2], w0, atol=1e-4), "滑過別的形狀的頂點要看到會吸到"
    x2, y2 = pg.gs.pick_target(*q2)
    assert np.allclose((x2, y2), w0, atol=1e-4)
    pg.gs.close_dialog()
    # ---- 排版：工具列加了很多按鈕也不能被切掉（照現在的視窗大小：很矮時工具列本來就收起來）
    FMo.set_tools(pg, [t[0] for t in FMo.CATALOG])
    assert len(tb.btns) == len(FMo.CATALOG)
    _upd(root)
    _LAYOUT_EXTRA.extend(_layout_audit(pg.frame, "Flake 自訂工具列（全部按鈕，v0.51）"))
    # ---- 放回去
    FMo.set_tools(pg, st0)
    tb._short = None
    tb._fit()
    pg.d["free"] = saved_free
    if rk0 is None:
        pg.st.pop("ruler_kind", None)
    else:
        pg.st["ruler_kind"] = rk0
    del pg.undo_stack[n_undo:]
    pg.redo_stack.clear()
    pg.sel, pg.multi = None, []
    pg.gs.items = []
    pg.cancel_mode()
    pg.canvas.fit(vb_old51, 0.0)
    pg.refresh_all(keep_view=True)
    _upd(root)
    return "v0.51：自訂工具列、contact 點座標、量距離 / 移到座標吸附預覽"


def _gui_flake_menu_sweep(app, root, pump, pg):
    """v0.44：畫布右鍵選單（選了兩個形狀 / 一片 flake / 一組 contact）的每一項都實際按一次，按完把設計放回去。
    出錯（Tk callback 的例外）、停太久都記下來。"""
    import copy
    import tkinter as tk
    from tkinter import messagebox, simpledialog
    from .gui import filehints as FH
    cv = pg.canvas
    frees = [g["id"] for g in pg.d["free"] if list(g["layer"])[:2] == [11, 11] and not g.get("locked")][:2]
    fl = next((f["id"] for f in pg.d["flakes"] if f.get("role") == "target"), None)
    arr = pg.d["arrays"][0]["id"] if pg.d["arrays"] else None
    cases = [("兩個形狀", [("free", i) for i in frees])] if len(frees) == 2 else []
    cases += [("flake", [("flake", fl)])] if fl else []
    cases += [("contact", [("array", arr)])] if arr else []
    saved_d, saved_dirty = copy.deepcopy(pg.d), pg.dirty
    menus, errs, n = [], [], 0
    real_popup = tk.Menu.tk_popup
    patches = [(tk.Menu, "tk_popup", lambda self, *a, **k: menus.append(self)),
               (messagebox, "askyesno", lambda *a, **k: False), (messagebox, "askokcancel", lambda *a, **k: False),
               (messagebox, "showinfo", lambda *a, **k: "ok"), (messagebox, "showwarning", lambda *a, **k: "ok"),
               (simpledialog, "askstring", lambda *a, **k: None), (simpledialog, "askfloat", lambda *a, **k: None),
               (FH, "ask_open", lambda *a, **k: ""), (FH, "ask_save", lambda *a, **k: ""),
               (tk.Misc, "wait_window", lambda self, w=None: None)]
    saved = [(o, k, getattr(o, k)) for o, k, _ in patches]
    old_cb = root.report_callback_exception
    cur = [""]
    root.report_callback_exception = lambda e, v, tb: errs.append((cur[0], "".join(traceback.format_exception(e, v, tb))))

    def restore():
        pg.cancel_mode()
        pg.gs.close_dialog() if hasattr(pg.gs, "close_dialog") else None
        pg.d = copy.deepcopy(saved_d)
        pg.undo_stack.clear()
        pg.redo_stack.clear()
        pg.refresh_all(keep_view=True)
        pg.dirty = saved_dirty

    def open_menu(items):
        pg.sel, pg.gs.items = None, list(items)
        pg.fill_props()
        b = pg.gs.bbox(items)
        x, y = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
        menus.clear()
        u, v = cv.w2s(x, y)
        pg.gs.context_menu(_MouseEv(u, v), x, y)
        return menus[-1] if menus else None

    def entries(m, path=()):
        out = []
        last = m.index("end")
        for i in range(0 if last is None else last + 1):
            t = m.type(i)
            if t == "command":
                out.append(path + (i,))
            elif t == "cascade":
                sub = root.nametowidget(m.entrycget(i, "menu"))
                out += [q for q in entries(sub, path + (i,))][:3]          # 子選單（換到哪一層）：前三個就好
        return out

    def label(m, path):
        labs = []
        for i in path:
            labs.append(m.entrycget(i, "label"))
            if m.type(i) == "cascade":
                m = root.nametowidget(m.entrycget(i, "menu"))
        return " › ".join(labs)
    try:
        for o, k, f in patches:
            setattr(o, k, f)
        for case, items in cases:
            m = open_menu(items)
            assert m is not None, f"右鍵選單（{case}）沒有出來"
            paths = entries(m)
            assert len(paths) >= 5, (case, len(paths))
            for path in paths:
                m = open_menu(items)
                lab = label(m, path)
                cur[0] = f"右鍵（{case}）› {lab}"
                tops0 = {str(t) for t in root.winfo_children() if isinstance(t, tk.Toplevel)}
                mm = m
                for i in path[:-1]:
                    mm = root.nametowidget(mm.entrycget(i, "menu"))
                t0 = time.perf_counter()
                try:
                    mm.invoke(path[-1])
                except Exception:                                    # noqa: BLE001
                    errs.append((cur[0], traceback.format_exc()))
                _SWEEP_TIMES.append((f"右鍵（{case}）", lab, (time.perf_counter() - t0) * 1000))
                n += 1
                pump(lambda: False, 0.05)
                for t in root.winfo_children():
                    if isinstance(t, tk.Toplevel) and str(t) not in tops0:
                        try:
                            t.destroy()
                        except tk.TclError:
                            pass
                restore()
    finally:
        for o, k, f in saved:
            setattr(o, k, f)
        root.report_callback_exception = old_cb
        restore()
        pg.sel, pg.gs.items = None, []
        pg.fill_props()
    assert tk.Menu.tk_popup is real_popup
    if errs:
        raise AssertionError(f"右鍵選單：{len(errs)} 項一按就出錯（共 {n} 項）\n" +
                             "\n".join(f"{lab}：{tb.strip().splitlines()[-1]}\n{tb}" for lab, tb in errs[:5]))
    print(f"  （右鍵選單按了 {n} 項，都沒有出錯）", flush=True)
    return n


FLAKE_PERF = {}      # v0.44：上一次 _gui_flake_perf 量到的（給測試、報告看）


def _gui_flake_perf(app, root, pump, pg, n_free=400, n_text=40):
    """v0.44 Flake 設計的流暢度：一個大設計（幾百個形狀、文字、照片）拖曳、平移、縮放、選取、切分頁，
    每一下主執行緒停多久（含重畫）。印出每一項 + 拖曳時最花時間的函式（cProfile）。"""
    import cProfile
    import io
    import pstats
    import random
    import numpy as np
    from .layout import electrodes as E
    from .layout import geom
    cv = pg.canvas
    rnd = random.Random(7)
    pg.cancel_mode()
    pg.sel, pg.gs.items = None, []
    pg.show_step(3)
    _upd(root)
    vb = cv.view_box()
    W_, H_ = vb[2] - vb[0], vb[3] - vb[1]
    pg.snapshot("流暢度測試")
    n_undo = len(pg.undo_stack)
    ids = []
    for k in range(n_free):
        x, y = vb[0] + rnd.uniform(0.05, 0.95) * W_, vb[1] + rnd.uniform(0.05, 0.95) * H_
        g = {"id": E.new_id("e"), "layer": [11, 11, "LC"], "kind": "rect",
             "pts": geom.rect(x, y, W_ * 0.01, H_ * 0.006).tolist()}
        pg.d["free"].append(g)
        ids.append(g["id"])
    for k in range(n_text):
        pg.d.setdefault("texts", []).append({"id": E.new_id("t"), "text": f"S{k}", "x": vb[0] + W_ * (k % 10) / 10,
                                             "y": vb[1] + H_ * (0.1 + 0.08 * (k // 10)), "h": H_ * 0.01,
                                             "layer": [11, 11, "LC"]})
    pg.changed()
    _upd(root)
    res = {}

    def frame(fn):
        t0 = time.perf_counter()
        fn()
        cv.flush()                                  # 排好的重畫也算進這一下（真的使用時就是下一格）
        root.update_idletasks()                     # v0.46：閒下來才排的（按鈕排版、欄位）也算進去
        return (time.perf_counter() - t0) * 1000

    def stat(key, xs):
        xs = sorted(xs)
        res[key] = (xs[len(xs) // 2], xs[-1])

    # 整個重畫、各部分
    stat("整個重畫", [frame(cv.redraw) for _ in range(6)])
    t0 = time.perf_counter()
    for _ in range(4):
        cv._draw_photos()
    res["照片"] = ((time.perf_counter() - t0) * 250, 0)
    t0 = time.perf_counter()
    for _ in range(4):
        pg.draw_layers(cv)
    res["設計圖"] = ((time.perf_counter() - t0) * 250, 0)
    cv.redraw()
    # 拖曳 12 個形狀（含智慧參考線）
    sel = ids[:12]
    pg.gs.items = [("free", i) for i in sel]
    g0 = next(g for g in pg.d["free"] if g["id"] == sel[0])
    c0 = geom.centroid(np.asarray(g0["pts"], float))
    pg.gs._start_drag(*c0)
    xs = []
    prof = cProfile.Profile()
    for k in range(1, 25):
        x, y = c0[0] + W_ * 0.004 * k, c0[1] + H_ * 0.002 * k
        ev = _MouseEv(*cv.w2s(x, y))
        if k == 5:
            prof.enable()
        xs.append(frame(lambda: pg.gs.drag_to(ev, x, y)))
    prof.disable()
    pg.gs.release(_MouseEv(*cv.w2s(x, y)), x, y)
    stat("拖曳一格", xs[2:])
    pg.gs.items = []
    # 平移、縮放（滑鼠滾輪）
    cv._pan_start(_MouseEv(400, 300))
    stat("平移一格", [frame(lambda k=k: cv._pan_move(_MouseEv(400 + 7 * k, 300 + 3 * k))) for k in range(1, 20)])
    cv._pan_end(_MouseEv(533, 357))
    stat("縮放一格", [frame(lambda k=k: cv.zoom_at(500, 300, 1.2 if k % 2 else 1 / 1.2)) for k in range(12)])
    # v0.44：平移 / 縮放先直接搬畫面（跟手），停一下才整個重畫
    cv.redraw()
    cv._pan_start(_MouseEv(400, 300))
    xs = []
    for k in range(1, 20):
        t0 = time.perf_counter()
        cv._pan_move(_MouseEv(400 + 7 * k, 300 + 3 * k))
        xs.append((time.perf_counter() - t0) * 1000)
    stat("平移跟手", xs)
    cv._pan_end(_MouseEv(533, 357))
    xs = []
    for k in range(12):
        t0 = time.perf_counter()
        cv.zoom_at(500, 300, 1.2 if k % 2 else 1 / 1.2)
        xs.append((time.perf_counter() - t0) * 1000)
    stat("縮放跟手", xs)
    stat("視角重畫", [frame(lambda: cv.redraw(content=False)) for _ in range(6)])
    # 游標移動（座標、吸附預覽）
    stat("游標移動", [frame(lambda k=k: cv._motion(_MouseEv(300 + 5 * k, 300))) for k in range(20)])
    # 選一個形狀（右邊欄位重建）、改了一下（changed）
    xs = []
    prof_pick = cProfile.Profile()
    for i in ids[20:26]:
        def pick(i=i):
            pg.sel = ("free", i)
            pg.fill_props()
        prof_pick.enable()
        xs.append(frame(pick))
        prof_pick.disable()
    stat("選一個形狀", xs)
    # v0.45：長大 / 縮小、複製成陣列、簡化頂點（按「套用」主執行緒停多久、花在哪）
    from .gui import flake_edit as FE_
    profs = {}
    pg.sel = None
    pg.gs.items = [("free", i) for i in ids[30:42]]
    pg.fill_props()
    dlg = FE_.open_dialog(pg, FE_.SizeDialog)
    pump(lambda: False, 0.6)                          # 預覽（背景算）好了
    pr = profs["長大 / 縮小 套用"] = cProfile.Profile()
    t0 = time.perf_counter()
    pr.enable()
    dlg.apply()
    cv.flush()
    pr.disable()
    res["長大 / 縮小 套用"] = ((time.perf_counter() - t0) * 1000, 0)
    try:
        dlg.close()
    except Exception:                                 # noqa: BLE001
        pass
    pg.sel = None
    pg.gs.items = [("free", i) for i in ids[50:54]]
    pg.fill_props()
    adlg = pg.gs.start_array()
    pump(lambda: False, 0.6)
    if adlg is not None:
        pr = profs["複製成陣列 套用"] = cProfile.Profile()
        t0 = time.perf_counter()
        pr.enable()
        adlg.apply()
        cv.flush()
        pr.disable()
        res["複製成陣列 套用"] = ((time.perf_counter() - t0) * 1000, 0)
        try:
            adlg.destroy()
        except Exception:                             # noqa: BLE001
            pass
    fl_ = next((f for f in pg.d["flakes"] if f.get("role") == "target"), None)
    if fl_ is not None:
        pg.gs.items, pg.sel = [], ("flake", fl_["id"])
        pg.fill_props()
        pr = profs["簡化頂點"] = cProfile.Profile()
        t0 = time.perf_counter()
        pr.enable()
        pg.simplify_flake(fl_)
        cv.flush()
        pr.disable()
        res["簡化頂點"] = ((time.perf_counter() - t0) * 1000, 0)
    profs["選一個形狀"] = prof_pick
    pg.sel, pg.gs.items = None, []
    stat("改了一下（changed）", [frame(lambda: pg.changed(redraw=False)) for _ in range(6)])
    # 切分頁、切步驟
    rb = pg.ribbon
    xs = []
    prof_rb = cProfile.Profile()
    prof_rb.enable()
    for key in list(rb.pages) * 2:
        xs.append(frame(lambda key=key: (rb.select(key), _upd(root))))
    prof_rb.disable()
    stat("切工具列分頁", xs)
    xs = []
    prof_step = cProfile.Profile()
    prof_step.enable()
    for k in (0, 3, 4, 2, 3, 1, 3, 0, 3):
        xs.append(frame(lambda k=k: (pg.show_step(k), _upd(root))))
    prof_step.disable()
    stat("切步驟", xs)
    profs["切步驟"] = prof_step
    pg.sel = None
    pg.fill_props()
    # 收尾：拿掉測試用的形狀
    while len(pg.undo_stack) >= n_undo:
        pg.undo()
    pg.gs.items, pg.sel = [], None
    pg.refresh_all(keep_view=True)
    _upd(root)
    FLAKE_PERF.clear()
    FLAKE_PERF.update(res)
    print(f"  ⏱ Flake 流暢度（{n_free} 個形狀、{n_text} 段文字、{len(cv.photos)} 張照片；中位數 / 最久 ms）：" +
          "；".join(f"{k} {a:.0f}/{b:.0f}" for k, (a, b) in res.items()), flush=True)
    def top(pr, how, n):
        buf = io.StringIO()
        pstats.Stats(pr, stream=buf).sort_stats(how).print_stats(n)
        txt = buf.getvalue().splitlines()
        i0 = next((i for i, ln in enumerate(txt) if "ncalls" in ln), 0)
        return [ln.strip()[:170] for ln in txt[i0 + 1:] if ln.strip()][:n]
    print("  ⏱ 拖曳最花時間的（tottime）：\n    " + "\n    ".join(top(prof, "tottime", 18)), flush=True)
    print("  ⏱ 拖曳最花時間的（cumulative）：\n    " + "\n    ".join(top(prof, "cumulative", 22)), flush=True)
    print("  ⏱ 切工具列分頁（cumulative）：\n    " + "\n    ".join(top(prof_rb, "cumulative", 16)), flush=True)
    for name_, pr_ in profs.items():
        lines_ = [ln for ln in top(pr_, "cumulative", 40) if "magic" in ln][:14]
        print(f"  ⏱ {name_}（cumulative）：\n    " + "\n    ".join(lines_), flush=True)
        if name_ in ("選一個形狀", "切步驟"):
            print(f"  ⏱ {name_}（tottime）：\n    " + "\n    ".join(top(pr_, "tottime", 14)), flush=True)
    return res


class _FlakeEv:
    """假的滑鼠事件（畫布座標 u, v；state 1 = 按著 Shift）。"""

    def __init__(self, u=0, v=0, state=0, num=1):
        self.x, self.y, self.state, self.num = int(u), int(v), state, num
        self.x_root, self.y_root = 0, 0


def _gui_v0360_flake(app, root, pump, pg, sc, tmp):
    """v0.36 Flake：框選範本形狀（照圖層）、整組拖曳、移到座標、照片依倍率排 / 微調 / 旋轉、單條 contact 轉角度、
    繞線前自動找外面的 flake。"""
    import math
    import numpy as np
    from .gui import flake_select as FS
    from .layout import electrodes as E
    from .layout import project as P
    gs = pg.gs
    cv = pg.canvas

    def drag(p0, p1, state=0, steps=4):
        dist = math.hypot(p1[0] - p0[0], p1[1] - p0[1])
        if 0 < dist and dist * cv.s < 16:                # 小視窗：拖的距離不到幾 pixel 會被當成「點一下」→ 先拉近（留足夠的餘裕）
            cv.center_on((p0[0] + p1[0]) / 2, (p0[1] + p1[1]) / 2, 16 / dist)
            _upd(root)
        u0, v0 = cv.w2s(*p0)
        pg._click(_FlakeEv(u0, v0, state), *p0)
        for k in range(1, steps + 1):
            q = (p0[0] + (p1[0] - p0[0]) * k / steps, p0[1] + (p1[1] - p0[1]) * k / steps)
            pg._drag(_FlakeEv(*cv.w2s(*q), state), *q)
        pg._release(_FlakeEv(*cv.w2s(*p1), state), *p1)

    pg.show_step(0)
    pg.cancel_mode()
    pg.sel = None
    tm = gs.tpl_items()
    marks = {i: b for i, (s_, b) in tm.items() if (b[2] - b[0]) < 20}
    assert len(marks) == 25, f"範本的 marker 應該 25 個：{len(marks)}"
    cx = sorted({round((b[0] + b[2]) / 2, 3) for b in marks.values()})
    cy = sorted({round((b[1] + b[3]) / 2, 3) for b in marks.values()})
    cv.fit((cx[0] - 60, cy[0] - 60, cx[-1] + 60, cy[-1] + 60), 0.02)
    _upd(root)
    # ---- 框選（由左往右 = 整個在框裡）：左下角 2 × 2 個 marker
    box = (cx[0] - 30, cy[0] - 30, cx[1] + 30, cy[1] + 30)      # 框的角離 marker 遠一點（不要按到 marker 本身）
    drag((box[0], box[1]), (box[2], box[3]))
    four = sorted(oid for k, oid in gs.items if k == "tpl")
    assert len(four) == 4 and len(gs.items) == 4, f"框選 2 × 2 個 marker：{gs.items}"
    assert "選了 4 個" in gs.props_lab.cget("text"), gs.props_lab.cget("text")
    _LAYOUT_EXTRA.extend(_layout_audit(pg.prop_host, "Flake 框選的屬性欄"))
    # ---- 由右往左 = 碰到就選：框只蓋到 marker 的一半
    # 右下那顆（引線不會經過）只蓋到上半邊；框的角都在 marker 外面（按在 marker 上 = 選它、拖它，不是框選）
    half = (cx[3] - 20, cy[1] + 1, cx[3] + 20, cy[1] + 20)
    drag((half[2], half[3]), (half[0], half[1]))
    assert len(gs.items) == 1 and gs.items[0][0] == "tpl", f"碰到就選：{gs.items}"
    drag((half[0], half[1]), (half[2], half[3]))
    assert not gs.items, "由左往右只蓋到一半的不能選"
    # ---- 圖層：只選 1/1 → 框得到；只選別的圖層 → 框不到 marker；改回全部
    pg._fill_layer_tree()
    assert pg.set_layer_filter([(1, 1)]) == ["1/1"], "圖層表要可以選"
    assert gs.layer_filter() == {(1, 1)} and "1/1" in pg.layer_filter_lab.cget("text")
    assert pg.layer_filter_row.winfo_manager(), "有選圖層時要出現「框選只選…／全部圖層」那一列"
    drag((box[0], box[1]), (box[2], box[3]))
    assert len(gs.items) == 4
    other = next((i for i in pg.layer_tree.get_children() if i != "1/1"), None)
    if other is not None:
        pg.set_layer_filter([tuple(int(v) for v in other.split("/"))])
        drag((box[0], box[1]), (box[2], box[3]))
        assert not gs.items, f"只選 {other} 時不能框到 1/1 的 marker：{gs.items}"
    pg.clear_layer_filter()
    assert gs.layer_filter() is None and "全部圖層" in pg.layer_filter_lab.cget("text")
    assert not pg.layer_filter_row.winfo_manager(), "沒有選圖層時那一列要收起來（小視窗的高度留給照片清單）"
    drag((box[0], box[1]), (box[2], box[3]))
    assert len(gs.items) == 4
    # ---- 整組拖曳 +5 µm：範本形狀移過的記在 moves；復原
    n_undo = len(pg.undo_stack)
    m0 = marks[four[0]]
    c0 = ((m0[0] + m0[2]) / 2, (m0[1] + m0[3]) / 2)
    dbg_ = dict(mode=pg.mode, items=list(gs.items), obj=pg._hit_object(*c0), tpl=gs.hit_tpl(*c0),
                handle=pg._hit_handle(*cv.w2s(*c0)), uv=cv.w2s(*c0), size=cv.size())
    drag(c0, (c0[0] + 5.0, c0[1]))
    mv = pg.d["template"]["moves"]
    assert sorted(int(k) for k in mv) == four and all(abs(v[0] - 5.0) < 1e-6 and abs(v[1]) < 1e-6 for v in mv.values()), \
        (mv, dbg_, list(gs.items), pg.app.status_var.get() if hasattr(pg.app, "status_var") else "")
    moved = {s_.meta["tpl_i"]: geom_bbox(s_.pts) for s_, b in pg.placed() if s_.meta.get("tpl_i") in four}
    assert all(abs(moved[i][0] - marks[i][0] - 5.0) < 1e-6 for i in four), "移過的 marker 位置不對"
    assert len(pg.undo_stack) == n_undo + 1
    assert "↺ 範本回原位" in _btn_labels(pg.prop_host)
    pg.undo()
    assert not pg.d["template"].get("moves"), "復原後 moves 要清掉"
    gs.items = [("tpl", i) for i in four]
    # ---- 方向鍵微調
    pg.nudge(0, 1, 0.1)
    assert all(abs(v[1] - 0.1) < 1e-6 for v in pg.d["template"]["moves"].values())
    pg.undo()
    # ---- 移到座標：基準點（吸附到 marker 的頂點）→ 小視窗打目標 → 預覽 → 套用
    gs.items = [("tpl", i) for i in four]
    assert gs.start_move_to() and pg.mode == "movebase"
    vx, vy = float(m0[0]), float(m0[1])                  # 第一個 marker 的左下角頂點
    u, v = cv.w2s(vx + 0.4, vy - 0.3)
    pg._click(_FlakeEv(u, v), vx + 0.4, vy - 0.3)
    dlg = gs.dlg
    assert isinstance(dlg, FS.MoveToDialog) and pg.mode == "movetarget", (dlg, pg.mode)
    assert abs(gs.base[0] - vx) < 1e-6 and abs(gs.base[1] - vy) < 1e-6, f"基準點要吸附到頂點：{gs.base}"
    _audit_window(dlg, "Flake：移到座標", root)
    dlg.vars["tx"].set(f"{vx + 12.5:.3f}")
    dlg.vars["ty"].set(f"{vy - 3:.3f}")
    _upd(root)
    assert gs.ghost is not None and abs(gs.ghost[0] - 12.5) < 1e-6 and abs(gs.ghost[1] + 3) < 1e-6, gs.ghost
    assert "要把選的 4 個移過去嗎" in dlg.info.cget("text"), dlg.info.cget("text")
    dlg.rel.set(True)
    dlg._rel_changed()
    assert abs(float(dlg.vars["tx"].get()) - 12.5) < 1e-6, "勾相對位移時要換算成 dx"
    cv.redraw()
    assert dlg.apply()
    mv = pg.d["template"]["moves"]
    assert all(abs(v[0] - 12.5) < 1e-6 and abs(v[1] + 3) < 1e-6 for v in mv.values()), mv
    assert gs.dlg is None and pg.mode == "select"
    pg.undo()
    # 右鍵 = 用選取的中心當基準點；畫布點 = 目標
    gs.items = [("tpl", i) for i in four]
    gs.start_move_to()
    pg._right_click(_FlakeEv(5, 5, num=3), 0.0, 0.0)
    b = gs.bbox()
    assert gs.dlg is not None and abs(gs.base[0] - (b[0] + b[2]) / 2) < 1e-6, gs.base
    pg._click(_FlakeEv(*cv.w2s(cx[3], cy[3])), cx[3], cy[3])
    assert abs(float(gs.dlg.vars["tx"].get()) - cx[3]) < 0.01, "在畫布上點目標要填進小視窗（吸附到 marker 中心）"
    gs.dlg.cancel()
    assert gs.dlg is None and not pg.d["template"].get("moves")
    # 單選的 flake 也可以移到座標
    f = next(x for x in pg.d["flakes"] if x.get("role") == "target")
    pg.sel, gs.items = ("flake", f["id"]), []
    p0 = list(f["pts"][0])
    gs.start_move_to()
    gs.pick_base(*p0)
    gs.dlg.vars["tx"].set(f"{p0[0] + 1:.3f}")
    gs.dlg.vars["ty"].set(f"{p0[1]:.3f}")
    gs.dlg.apply()
    assert abs(pg.flake(f["id"])["pts"][0][0] - p0[0] - 1) < 1e-3
    pg.undo()
    # ---- 照片：照倍率排、選照片（點一下）、方向鍵 / 拖曳微調、旋轉（左下角當原點）、回原位
    pg.show_step(1)
    _upd(root)
    ph = pg.d["photos"][0]
    assert ph.get("affine")
    A0 = [list(r) for r in ph["affine"]]
    um0 = [list(q["um"]) for q in ph["points"] if q.get("um")]
    fr = gs.photo_frame(ph["id"])
    assert fr is not None
    cv.fit((fr[:, 0].min(), fr[:, 1].min(), fr[:, 0].max(), fr[:, 1].max()), 0.05)
    _upd(root)
    gs.items = []
    pg.sel = None
    q = fr[0] + 0.8 * (fr[1] - fr[0]) + 0.8 * (fr[3] - fr[0])        # 照片右下、沒有 flake / 引線的地方
    hit = (float(q[0]), float(q[1]))
    u, v = cv.w2s(*hit)
    pg._click(_FlakeEv(u, v), *hit)
    pg._release(_FlakeEv(u, v), *hit)
    assert gs.items == [("photo", ph["id"])], f"點一下照片要選它：{gs.items}"
    labs = _btn_labels(pg.prop_host)
    assert "⟲ 旋轉…" in labs and "⌖ 移到座標" in labs, labs
    pg.nudge(1, 0, 1.0)
    adj = P.photo_adjust(ph, gs.photo_size(ph["id"]))
    assert adj and abs(adj["dx"] - 1.0) < 1e-6 and abs(adj["dy"]) < 1e-6 and abs(adj["deg"]) < 1e-6, adj
    assert abs(ph["points"][0]["um"][0] - um0[0][0] - 1.0) < 1e-3, "對位點的設計圖座標要跟著動"
    assert "↺ 照片回原位" in _btn_labels(pg.prop_host)
    pg.undo()
    assert np.allclose(pg.d["photos"][0]["affine"], A0)
    ph = pg.d["photos"][0]
    gs.select_photo(ph["id"])
    drag(hit, (hit[0] - 2.0, hit[1] + 1.0))
    adj = P.photo_adjust(ph, gs.photo_size(ph["id"]))
    assert adj and abs(adj["dx"] + 2.0) < 0.05 and abs(adj["dy"] - 1.0) < 0.05, adj
    assert gs.reset_photos() and np.allclose(ph["affine"], A0) and ph["points"][0]["um"] == um0[0]
    # 旋轉：預設原點 = 照片的左下角；打 90° → 預覽 → 套用；左下角不動
    dlg = gs.start_rotate()
    assert isinstance(dlg, FS.RotateDialog) and pg.mode == "rotpivot" and dlg.kind.get() == "ll"
    _audit_window(dlg, "Flake：旋轉照片", root)
    ll = gs.photo_frame(ph["id"])[3]
    assert abs(float(dlg.vars["px"].get()) - ll[0]) < 1e-3 and abs(float(dlg.vars["py"].get()) - ll[1]) < 1e-3
    assert dlg.ok_btn.instate(["disabled"]), "0° 不能套用"
    dlg.add_deg(90)
    _upd(root)
    assert gs.rot_ghost is not None and abs(gs.rot_ghost[0] - 90) < 1e-9
    assert "逆時針轉 90° 嗎" in dlg.info.cget("text"), dlg.info.cget("text")
    cv.redraw()
    assert dlg.apply() and gs.dlg is None and pg.mode == "select"
    fr2 = gs.photo_frame(ph["id"])
    assert np.allclose(fr2[3], ll, atol=1e-6), "繞左下角轉：左下角不能動"
    adj = P.photo_adjust(ph, gs.photo_size(ph["id"]))
    assert adj and abs(adj["deg"] - 90) < 1e-6, adj
    # 在畫布上點 = 換原點（吸附到照片的角）
    dlg = gs.start_rotate()
    tr = gs.photo_frame(ph["id"])[1]
    pg._click(_FlakeEv(*cv.w2s(tr[0] + 0.2, tr[1])), tr[0] + 0.2, tr[1])
    assert dlg.kind.get() == "pick" and abs(float(dlg.vars["px"].get()) - tr[0]) < 1e-3, "點畫布要改原點（吸附到角）"
    dlg.cancel()
    pg.undo()
    assert np.allclose(pg.d["photos"][0]["affine"], A0), "旋轉後復原要回到原本的對位"
    # 照片清單 / 下拉照倍率排：再加一張比較低倍率的（同一張圖，當成 50× 檔名、還沒對位）
    import shutil as _sh
    low = os.path.join(tmp, "S1_5x.png")
    _sh.copy(sc["photo"], low)
    pg.add_photo(low)
    order = P.mag_order(pg.d["photos"])
    assert order[0] == 0, f"倍率最大的（已對位的那張）要在最上面：{order}"
    assert pg.photo_tree.get_children()[0] == "0" and pg.photo_cb.cget("values")[0].startswith("1."), \
        pg.photo_cb.cget("values")
    assert "檔名" in pg.photo_cb.cget("values")[1], "沒對位的照片：從檔名的倍率估 µm/pixel"
    pg.photo_cb.current(0)
    pg._photo_cb_picked()
    assert pg.photo_i == 0
    pg.photo_i = 1
    pg.remove_photo()
    assert len(pg.d["photos"]) == 1
    # ---- contact：單一條轉角度（拖外端旁的小圓點）、整組 ±5°、每條轉回 0°
    pg.show_step(3)
    a = pg.d["arrays"][0]
    pg.sel = ("array", a["id"])
    pg.fill_props()
    s0, e0 = E.segment(a, 0)
    cv.center_on(float(e0[0]), float(e0[1]), 12.0)
    _upd(root)
    hs = [h for h in pg._handles() if h[0] == "tilt"]
    assert len(hs) == a["n"], hs
    h = hs[0]
    base = np.array(s0, float)
    L = float(np.hypot(*(np.array(h[2:4]) - base)))
    tgt = base + L * np.array([np.cos(np.radians(90 + 30 + a["angle"])), np.sin(np.radians(90 + 30 + a["angle"]))])
    u, v = cv.w2s(h[2], h[3])
    pg._click(_FlakeEv(u, v), h[2], h[3])
    assert pg.drag is not None and pg.drag["kind"] == "handle" and pg.drag["hit"][0] == "tilt", pg.drag
    pg._drag(_FlakeEv(u + 20, v), *tgt)
    pg._release(_FlakeEv(u + 20, v), *tgt)
    a = pg.array(a["id"])
    assert abs(E.tilts(a)[0] - 30) < 0.2 and all(abs(t) < 1e-9 for t in E.tilts(a)[1:]), E.tilts(a)
    s1, e1 = E.segment(a, 0)
    ang = np.degrees(np.arctan2(e1[1] - s1[1], e1[0] - s1[0]))
    assert abs(((ang - 90 - a["angle"] - 30) + 180) % 360 - 180) < 0.2, ang
    pg.fill_props()
    assert pg._arr_vars["tilts"][0].get() in ("30", "30.0"), pg._arr_vars["tilts"][0].get()
    pg._arr_vars["tilts"][1].set("-12.5")
    pg._apply_array_fields()
    assert abs(E.tilts(pg.array(a["id"]))[1] + 12.5) < 1e-9
    ang0 = pg.array(a["id"])["angle"]
    assert pg.rotate_selected(5) and abs((pg.array(a["id"])["angle"] - ang0 - 5) % 360) < 1e-6
    assert pg.reset_tilts() and not pg.array(a["id"]).get("tilts")
    for _ in range(4):
        pg.undo()
    assert not pg.array(a["id"]).get("tilts") and abs(pg.array(a["id"])["angle"] - ang0) < 1e-6
    # ---- 旋轉任何東西（0.1°）：範本形狀繞選取的中心轉 12.3°，「套用，繼續轉」視窗不關
    pg.show_step(0)
    pg.sel = None
    gs.items = [("tpl", i) for i in four]
    dlg = gs.start_rotate()
    assert isinstance(dlg, FS.RotateDialog) and dlg.kind.get() == "center", "不是照片時預設繞選取的中心"
    _audit_window(dlg, "Flake：旋轉", root)
    c_before = gs.pivot_of("center")
    dlg.vars["deg"].set("12.3")
    _upd(root)
    assert gs.rot_ghost is not None and abs(gs.rot_ghost[0] - 12.3) < 1e-9
    assert dlg.apply_again() and dlg.winfo_exists() and gs.dlg is dlg, "「套用，繼續轉」視窗不能關"
    mv = pg.d["template"]["moves"]
    assert all(abs(mv[str(i)][2] - 12.3) < 1e-6 for i in four), mv
    c_after = gs.pivot_of("center")
    assert np.hypot(c_after[0] - c_before[0], c_after[1] - c_before[1]) < 1e-3, (c_before, c_after)
    sq = next(s_ for s_, b_ in pg.placed() if s_.meta.get("tpl_i") == four[0])
    e0 = sq.pts[1] - sq.pts[0]
    ang = np.degrees(np.arctan2(e0[1], e0[0])) % 90
    assert min(abs(ang - 12.3), abs(ang - 12.3 + 90), abs(ang - 12.3 - 90)) < 0.01, f"marker 要轉 12.3°：{ang}"
    dlg.add_deg(0.1)
    assert dlg.vars["deg"].get() == "12.4", dlg.vars["deg"].get()
    dlg.cancel()
    gs.items = [("tpl", i) for i in four]
    sq = next(s_ for s_, b_ in pg.placed() if s_.meta.get("tpl_i") == four[0])
    p_c = (float(sq.pts[:, 0].mean()) + 0.3, float(sq.pts[:, 1].mean()))     # 轉過之後那顆 marker 的中心
    drag(p_c, (p_c[0] + 2.0, p_c[1]))                   # 轉過的再拖：角度留著
    mv = pg.d["template"]["moves"]
    assert all(len(mv[str(i)]) == 3 and abs(mv[str(i)][2] - 12.3) < 1e-6 for i in four), mv
    pg.undo()
    pg.undo()
    assert not pg.d["template"].get("moves"), pg.d["template"].get("moves")
    # contact 陣列轉 0.1°
    pg.show_step(3)
    a = pg.d["arrays"][0]
    ang0 = float(a["angle"])
    pg.sel, gs.items = ("array", a["id"]), []
    pg.fill_props()
    assert "⟲ 旋轉…" in _btn_labels(pg.prop_host) and "⊞ 複製成陣列…" in _btn_labels(pg.prop_host)
    dlg = gs.start_rotate()
    assert gs.items == [("array", a["id"])], gs.items
    dlg.vars["deg"].set("0.1")
    assert dlg.apply()
    assert abs((pg.array(a["id"])["angle"] - ang0 - 0.1 + 180) % 360 - 180) < 1e-6, pg.array(a["id"])["angle"]
    pg.undo()
    # ---- 複製成陣列：3 個、邊到邊間隔 5 µm
    gs.items = [("array", a["id"])]
    dlg = gs.start_array()
    assert isinstance(dlg, FS.ArrayDialog)
    _audit_window(dlg, "Flake：複製成陣列", root)
    dlg.vars["n1"].set("3")
    dlg.vars["n2"].set("1")
    dlg.vars["s1"].set("5")
    dlg.vars["deg"].set("0.0")
    dlg.mode.set("gap")
    dlg.update_preview()
    w1, _w2 = gs.size_along(0.0)
    offs = dlg.offsets()
    assert len(offs) == 2 and abs(offs[0][0] - (5 + w1)) < 1e-6 and abs(offs[0][1]) < 1e-9, (offs, w1)
    assert gs.array_ghost and "要複製嗎" in dlg.info.cget("text"), dlg.info.cget("text")
    cv.redraw()
    n_arr = len(pg.d["arrays"])
    ok_arr = _profile_print("複製成陣列 ✓ 套用", dlg.apply, root)      # v0.56：雲端 Windows 238 ms，看時間花在哪
    assert ok_arr and len(pg.d["arrays"]) == n_arr + 2 and len(gs.items) == 3, (len(pg.d["arrays"]), gs.items)
    pg.undo()
    assert len(pg.d["arrays"]) == n_arr
    # ---- 拆成單條：每一條位置不變、引線跟著
    a = pg.d["arrays"][0]
    n_c = a["n"]
    polys0 = [E.contact_poly(a, i) for i in range(n_c)]
    n_ld = sum(1 for k_ in pg.d["leads"] if k_.rsplit(":", 1)[0] == a["id"])
    pg.sel, gs.items = ("array", a["id"]), []
    pg.fill_props()
    if n_c > 1:
        assert "拆成單條" in _btn_labels(pg.prop_host)
        ids = pg.explode_selected()
        assert len(ids) == n_c and gs.items == [("array", i) for i in ids]
        for i, aid in enumerate(ids):
            assert np.allclose(E.contact_poly(pg.array(aid), 0), polys0[i], atol=2e-3), i
        assert sum(1 for i in ids if P.lead_key(i, 0) in pg.d["leads"]) == n_ld, "接好的引線要跟著拆開的那條"
        pg.undo()
        assert pg.array(a["id"]) is not None and pg.array(a["id"])["n"] == n_c
    # ---- 新的 contact 陣列：放之前先設定
    for k_, v_ in (("n", "6"), ("w", "0.5"), ("s", "1.5"), ("L", "7"), ("angle", "15")):
        pg.na_vars[k_].set(v_)
    pg.na_vars["trim"].set(False)
    a2 = pg.add_array()
    assert a2["n"] == 6 and a2["w"] == 0.5 and a2["s"] == 1.5 and a2["angle"] == 15 and E.lengths(a2) == [7.0] * 6, a2
    assert pg.st["new_array"]["n"] == 6 and pg.st["new_array"]["trim"] is False
    pg.undo()
    for k_, v_ in pg.NEW_ARRAY.items():
        pg.na_vars[k_].set(v_ if k_ == "trim" else f"{v_:g}")
    pg._save_new_array()
    gs.reset()
    pg.sel = None
    # ---- 建議路線：照片上看得到但還沒找過 → 先在背景找外面的 flake，再繞線
    pg.d.pop("obstacle_scan", None)
    assert pg.need_obstacle_scan(), "對好的照片還沒找過要避開的東西"
    pg.preview = None
    pg.suggest_routes()
    assert pump(lambda: getattr(pg, "preview", None) is not None and pg._route_job is None, 90), \
        f"繞線前自動找外面的 flake → 繞線預覽沒有出現：{pg.route_lab.cget('text')}"
    assert pg.d.get("obstacle_scan") == pg.scan_sig() and not pg.need_obstacle_scan()
    pg.preview.destroy()
    pg.preview = None
    gs.reset()
    pg.sel = None
    pg.fill_props()


def _gui_v0370_flake(app, root, pump, pg):
    """v0.37 Flake：畫矩形（拖 / 點兩個角）、新增前選圖層或新增完再問、取消 = 不要、每個點的座標、矩形的中心寬高角度、
    打座標加形狀（貼上座標的多邊形、中心寬高的矩形）。"""
    import numpy as np
    from .gui import flake_shapes as FSH
    from .layout import geom
    cv = pg.canvas
    pos = pg.d["template"]["pos"]
    p0, p1 = (pos[0] - 250.0, pos[1] + 200.0), (pos[0] - 230.0, pos[1] + 212.0)
    cv.fit((p0[0] - 60, p0[1] - 60, p1[0] + 60, p1[1] + 60), 0.05)
    _upd(root)
    pg.show_step(3)
    pg.set_new_layer(None)
    assert pg.new_layer() is None and pg.new_layer_var.get() == FSH.ASK

    def asks():
        return [w_ for w_ in root.winfo_children() if isinstance(w_, FSH.LayerAskDialog) and w_.winfo_exists()]

    def draw_rect(a, b, steps=3):
        pg._click(_FlakeEv(*cv.w2s(*a)), *a)
        for k in range(1, steps + 1):
            q = (a[0] + (b[0] - a[0]) * k / steps, a[1] + (b[1] - a[1]) * k / steps)
            pg._drag(_FlakeEv(*cv.w2s(*q)), *q)
        pg._release(_FlakeEv(*cv.w2s(*b)), *b)
    n_free = len(pg.d["free"])
    pg.start_mode("rect")
    assert pg.mode == "rect" and "矩形" in pg.mode_lab.cget("text")
    draw_rect(p0, p1)
    assert len(pg.d["free"]) == n_free + 1, "拖一個框要加一個矩形"
    g = pg.d["free"][-1]
    assert g["kind"] == "rect" and FSH.is_rect(g["pts"])
    b = geom.bbox(g["pts"])
    assert abs(b[2] - b[0] - 20) < 0.01 and abs(b[3] - b[1] - 12) < 0.01, b
    dl = asks()
    assert len(dl) == 1, "沒有先選圖層：加好要問放在哪一層"
    _audit_window(dl[0], "Flake：矩形放在哪一層", root)
    other = next((ly for _l, ly in FSH.layer_choices(pg) if ly[:2] != [11, 11]), None)
    assert other is not None and dl[0].pick(other) and dl[0].ok()
    assert g["layer"][:2] == other[:2] and pg.sel == ("free", g["id"]), (g["layer"], pg.sel)
    assert pg.mode == "rect", "畫完還在矩形模式（可以接著畫）"
    # 再畫一個 → 取消 = 不要
    q0, q1 = (p0[0], p0[1] - 30), (p1[0], p1[1] - 30)
    pg._click(_FlakeEv(*cv.w2s(*q0)), *q0)              # 點兩下：兩個角
    pg._release(_FlakeEv(*cv.w2s(*q0)), *q0)
    pg._motion(_FlakeEv(*cv.w2s(*q1)), *q1)
    pg._click(_FlakeEv(*cv.w2s(*q1)), *q1)
    assert len(pg.d["free"]) == n_free + 2, "點兩個角也要能畫矩形"
    dl = asks()
    assert len(dl) == 1
    dl[0].cancel()
    assert len(pg.d["free"]) == n_free + 1 and not asks(), "「取消（不要新增）」要把剛剛加的拿掉"
    # 先選「新增到」：不再問
    pg.set_new_layer((11, 11))
    assert pg.new_layer()[:2] == [11, 11] and pg.new_layer_var.get().startswith("11/11")
    draw_rect(q0, q1)
    assert len(pg.d["free"]) == n_free + 2 and not asks() and pg.d["free"][-1]["layer"][:2] == [11, 11]
    pg.cancel_mode()
    assert pg.mode == "select"
    # 右邊：矩形的中心、寬高、角度；每個點的座標
    pg.sel = ("free", g["id"])
    pg.fill_props()
    _upd(root)
    assert getattr(pg, "_rect_ed", None) and pg._vx_ed and len(pg._vx_ed["rows"]) == 4
    _LAYOUT_EXTRA.extend(_layout_audit(pg.prop_host, "Flake 矩形的屬性欄"))
    pg._rect_ed["vars"]["w"].set("30")
    pg._rect_ed["vars"]["ang"].set("15")
    assert pg._rect_ed["apply"]()
    pump(lambda: False, 0.1)
    g = next(x for x in pg.d["free"] if x["id"] == g["id"])
    cx_, cy_, w_, h_, a_ = FSH.rect_params(g["pts"])
    assert abs(w_ - 30) < 2e-3 and abs(h_ - 12) < 2e-3 and abs(a_ - 15) < 0.01, (w_, h_, a_)
    vx0 = float(pg._vx_ed["rows"][0][0].get())
    pg._vx_ed["rows"][0][0].set(f"{vx0 - 3:.3f}")
    assert pg._vx_ed["apply"]()
    pump(lambda: False, 0.1)
    g = next(x for x in pg.d["free"] if x["id"] == g["id"])
    assert abs(g["pts"][0][0] - (vx0 - 3)) < 1e-3 and g["kind"] == "poly", "改了一個點：變成多邊形"
    pg._vx_ed["focus"](1)
    pg._vx_ed["insert"]()
    pump(lambda: False, 0.1)
    g = next(x for x in pg.d["free"] if x["id"] == g["id"])
    assert len(g["pts"]) == 5
    pg._vx_ed["focus"](2)
    pg._vx_ed["remove"]()
    pump(lambda: False, 0.1)
    assert len(next(x for x in pg.d["free"] if x["id"] == g["id"])["pts"]) == 4
    # 打座標加形狀：貼上座標的多邊形、中心寬高的矩形
    dlg = pg.open_shape_dialog()
    _audit_window(dlg, "Flake：打座標加形狀", root)
    dlg.kind.set("poly")
    dlg._kind_changed()
    tri = [(p0[0], p0[1] + 40), (p0[0] + 10, p0[1] + 40), (p0[0] + 5, p0[1] + 48)]
    dlg.text.delete("1.0", "end")
    dlg.text.insert("1.0", "x\ty\n" + "\n".join(f"{x:.3f}\t{y:.3f}" for x, y in tri) + f"\n{tri[0][0]:.3f}, {tri[0][1]:.3f}\n")
    assert dlg.update_preview() is not None and pg._shape_ghost is not None
    cv.redraw()
    n0 = len(pg.d["free"])
    g2 = dlg.add()
    assert len(pg.d["free"]) == n0 + 1 and np.allclose(g2["pts"], tri, atol=1e-3) and g2["layer"][:2] == [11, 11]
    dlg.kind.set("center")
    dlg._kind_changed()
    for k_, v_ in (("cx", p0[0] + 30), ("cy", p0[1] + 30), ("w", 8), ("h", 4), ("ang", 30)):
        dlg.vars[k_].set(str(v_))
    g3 = dlg.add()
    assert g3["kind"] == "rect" and abs(FSH.rect_params(g3["pts"])[4] - 30) < 0.01
    dlg.close()
    assert pg._shape_ghost is None
    # ---- 像 KLayout：格點、路徑、圓、複製貼上、翻轉、每一層顯示 / 隱藏、雙擊 = 畫在這一層
    pg.set_grid(0.5)
    assert pg.grid() == 0.5 and pg.grid_var.get() == "0.5"
    cv.redraw()
    a0, a1 = (p0[0] + 0.23, p0[1] - 60.37), (p0[0] + 7.61, p0[1] - 55.12)
    pg.start_mode("rect")
    draw_rect(a0, a1)
    gr = pg.d["free"][-1]
    assert all(abs(v * 2 - round(v * 2)) < 1e-6 for q in gr["pts"] for v in q), f"格點 0.5：角要對齊格點 {gr['pts']}"
    pg.cancel_mode()
    # 路徑：三個轉折點（Shift 鎖 45°），寬 2 µm；之後改寬度、改轉折點
    pg.path_w_var.set("2")
    pg.start_mode("path")
    assert pg.mode == "path" and "路徑" in pg.mode_lab.cget("text")
    c0 = (p0[0], p0[1] - 80.0)
    for q, st_ in ((c0, 0), ((c0[0] + 20.2, c0[1] + 1.3), 1), ((c0[0] + 20.0, c0[1] + 15.0), 1)):
        pg._click(_FlakeEv(*cv.w2s(*q), state=st_), *q)
    pg.finish_path()
    gp = pg.d["free"][-1]
    assert gp["kind"] == "path" and gp["path"]["w"] == 2.0 and len(gp["path"]["pts"]) == 3, gp.get("path")
    cl = np.asarray(gp["path"]["pts"])
    assert abs(cl[1][1] - cl[0][1]) < 1e-6, f"Shift：第一段要是水平的 {cl.tolist()}"
    assert abs(cl[2][0] - cl[1][0]) < 1e-6, f"Shift：第二段要是垂直的 {cl.tolist()}"
    pg.cancel_mode()
    pg.sel, pg.gs.items = ("free", gp["id"]), []
    pg.fill_props()
    _upd(root)
    assert pg._path_w.get() == "2" and pg._vx_ed and len(pg._vx_ed["rows"]) == 3
    _LAYOUT_EXTRA.extend(_layout_audit(pg.prop_host, "Flake 路徑的屬性欄"))
    pg._path_w.set("3")
    pg._path_set_w()
    pump(lambda: False, 0.1)
    gp = next(x for x in pg.d["free"] if x["id"] == gp["id"])
    bb = geom.bbox(gp["pts"])
    assert gp["path"]["w"] == 3.0 and abs((bb[3] - bb[1]) - (15.0 + 1.5)) < 0.05, (gp["path"]["w"], bb)   # 頭尾是平的
    # 拖整條：中心線跟著動
    clx = gp["path"]["pts"][0][0]
    pg.nudge(1, 0, 1.0)
    gp = next(x for x in pg.d["free"] if x["id"] == gp["id"])
    assert abs(gp["path"]["pts"][0][0] - clx - 1.0) < 1e-6, "移動路徑時中心線要一起動"
    # 複製、貼上、原地複製一份
    pg.sel, pg.gs.items = None, [("free", gp["id"]), ("free", gr["id"])]
    n0 = len(pg.d["free"])
    assert pg.gs.copy() == 2
    assert pg.gs.paste(at=(p0[0] + 40.0, p0[1] - 70.0)) == 2 and len(pg.d["free"]) == n0 + 2
    assert len(pg.gs.items) == 2 and all(k_ == "free" for k_, _ in pg.gs.items)
    assert pg.gs.duplicate() == 2 and len(pg.d["free"]) == n0 + 4
    pg.undo()
    pg.undo()
    assert len(pg.d["free"]) == n0
    # 翻轉：contact 陣列左右翻、矩形上下翻
    a = pg.d["arrays"][0]
    import copy as _cp
    from .layout import electrodes as E
    polys = [E.contact_poly(a, i) for i in range(a["n"])]
    pg.sel, pg.gs.items = ("array", a["id"]), []
    pg.fill_props()
    assert pg.gs.mirror_items("x")
    b0 = geom.bbox(np.vstack(polys))
    c_ = (b0[0] + b0[2]) / 2
    a2 = pg.array(a["id"])
    got = np.vstack([E.contact_poly(a2, i) for i in range(a2["n"])])
    want = np.vstack(polys).copy()
    want[:, 0] = 2 * c_ - want[:, 0]
    assert np.allclose(np.sort(got, axis=0), np.sort(want, axis=0), atol=3e-3), "左右翻：contact 的位置不對"
    assert "⇋ 左右翻" in _btn_labels(pg.prop_host) and "⧉ 複製一份" in _btn_labels(pg.prop_host)
    pg.undo()
    pg.sel, pg.gs.items = None, [("free", gr["id"])]
    ys = [q[1] for q in next(x for x in pg.d["free"] if x["id"] == gr["id"])["pts"]]
    assert pg.gs.mirror_items("y")
    ys2 = [q[1] for q in next(x for x in pg.d["free"] if x["id"] == gr["id"])["pts"]]
    assert abs(min(ys2) - min(ys)) < 1e-6 and abs(max(ys2) - max(ys)) < 1e-6, "上下翻：繞自己的中心（範圍不變）"
    pg.undo()
    # 圓 / 橢圓
    dlg = pg.open_shape_dialog()
    dlg.kind.set("ellipse")
    dlg._kind_changed()
    for k_, v_ in (("ex", p0[0] + 60), ("ey", p0[1] - 60), ("rx", 5), ("ry", ""), ("en", 48), ("ea", 0)):
        dlg.vars[k_].set(str(v_))
    ge = dlg.add()
    assert len(ge["pts"]) == 48 and abs(abs(geom.area(ge["pts"])) - np.pi * 25) < 0.5, abs(geom.area(ge["pts"]))
    dlg.close()
    # 每一層顯示 / 隱藏：點「顯示」那一欄
    iid = f"{int(gr['layer'][0])}/{int(gr['layer'][1])}"
    t = pg.layer_tree
    assert t.set(iid, "vis") == "✓"
    assert pg.toggle_layer(iid) is False and pg.layer_hidden(*gr["layer"][:2]) and t.set(iid, "vis") == "—"
    pg.gs.items = []
    gb = geom.bbox(gr["pts"])
    mid = ((gb[0] + gb[2]) / 2, (gb[1] + gb[3]) / 2)
    assert pg._hit_object(*mid) is None, "藏起來的圖層點不到"
    cv.redraw()
    assert pg.toggle_layer(iid) is True and not pg.layer_hidden(*gr["layer"][:2])
    assert pg._hit_object(*mid) == ("free", gr["id"])
    # 雙擊一層 = 之後畫的都放這一層（✎）；框選的圖層不變
    pg.clear_layer_filter()
    pg.set_new_layer(None)
    t.see(iid)
    _upd(root)
    bb_ = t.bbox(iid, "#3")
    assert bb_, "圖層表要看得到那一層"

    class _TE:
        def __init__(s_, x, y):
            s_.x, s_.y = x, y
    pg._layer_tree_press(_TE(bb_[0] + 3, bb_[1] + 3))
    pg._layer_tree_double(_TE(bb_[0] + 3, bb_[1] + 3))
    assert pg.new_layer()[:2] == [int(v) for v in iid.split("/")] and t.set(iid, "name").startswith("✎")
    assert not t.selection() and pg.gs.layer_filter() is None, "雙擊只是選畫在哪一層，不要變成框選的圖層"
    pg.set_grid(0)
    # flake 的點也有表格（點太多的只寫說明）
    f = next(x for x in pg.d["flakes"] if x.get("role") == "target")
    pg.sel = ("flake", f["id"])
    pg.fill_props()
    assert (pg._vx_ed is None) == (len(f["pts"]) > FSH.MAX_ROWS)
    pg.set_new_layer(None)
    pg.sel = None
    pg.fill_props()


def _gui_v0380_flake(app, root, pump, pg):
    """v0.38 Flake：文字、布林運算、尺規留在畫面上、視角上一步 / 下一步與書籤、區塊（改一次全部跟著改）、
    圓環 / 圓角矩形 / 圓弧、圖層樣式（半透明、花紋）。最後留一段文字、一個區塊（放兩個）給後面的按鈕測試。"""
    import math
    import tkinter as tk
    import numpy as np
    from .gui import flake_extra as FX
    from .gui import flake_style as FST
    from .gui.flake_dialogs import LayerDialog
    from .layout import drc
    from .layout import geom
    from .layout import project as P
    cv = pg.canvas
    pos = pg.d["template"]["pos"]
    o = (pos[0] - 250.0, pos[1] + 330.0)
    cv.fit((o[0] - 80, o[1] - 120, o[0] + 120, o[1] + 60), 0.05)
    _upd(root)
    pg.show_step(3)
    pg.set_new_layer((11, 11))
    pg.set_grid(0)
    LC = [11, 11, "LC"]
    # ---- 文字：小視窗、在畫布上點 = 放在那裡、預覽、加上去
    dlg = FX.open_text_dialog(pg)
    assert pg.mode == "textpos" and "文字" in pg.mode_lab.cget("text")
    _audit_window(dlg, "Flake：加文字", root)
    from .layout import textfont as _TF
    dlg.font_var.set(_TF.font_label(_TF.STROKE))           # v0.41：預設是標楷體；這段測的是筆畫字
    dlg.vars["text"].set("S12-a")
    dlg.vars["h"].set("10")
    pg._click(_FlakeEv(*cv.w2s(*o)), *o)
    assert abs(float(dlg.vars["x"].get()) - o[0]) < 15 and abs(float(dlg.vars["y"].get()) - o[1]) < 15, "點畫布要填位置"
    dlg.vars["x"].set(f"{o[0]:.3f}")
    dlg.vars["y"].set(f"{o[1]:.3f}")
    dlg.update_preview()
    assert pg._text_ghost and dlg.ok_btn.instate(["!disabled"])
    cv.redraw()
    n_t = len(pg.d["texts"])
    t = dlg.ok()
    assert len(pg.d["texts"]) == n_t + 1 and t["layer"][:2] == [11, 11] and t["text"] == "S12-a"
    dlg.vars["text"].set("中")
    dlg.update_preview()
    assert "小框" in dlg.info.cget("text"), "沒有筆畫的字要提醒"
    dlg.close()
    assert pg.mode == "select" and pg._text_ghost is None
    ts = [s_ for s_ in P.electrode_shapes(pg.d, pg.tips) if s_.tag == "text" and s_.meta["id"] == t["id"]]
    assert len(ts) >= 5, "文字要變成封閉多邊形（匯出、檢查都算）"
    assert not any("文字 和 文字" in m["text"] for m in drc.check(pg.d, pg.tpl)), "同一段文字的筆畫不算短路"
    tb = geom.bbox_union([geom.bbox(s_.pts) for s_ in ts])
    tmid = ((tb[0] + tb[2]) / 2, (tb[1] + tb[3]) / 2)
    assert pg._hit_object(*tmid) == ("text", t["id"]), "點文字要選得到"
    pg._click(_FlakeEv(*cv.w2s(*tmid)), *tmid)
    pg._release(_FlakeEv(*cv.w2s(*tmid)), *tmid)
    assert pg.sel == ("text", t["id"]) and "✎ 更多設定…" in _btn_labels(pg.prop_host)
    _LAYOUT_EXTRA.extend(_layout_audit(pg.prop_host, "Flake 文字的屬性欄"))
    pg.nudge(1, 0, 1.0)
    assert abs(FX.text_by_id(pg, t["id"])["x"] - (o[0] + 1)) < 1e-6
    assert pg.gs.rotate_items(90, (o[0], o[1]), [("text", t["id"])])
    assert abs(FX.text_by_id(pg, t["id"])["angle"] - 90) < 1e-6
    pg.undo()
    pg.undo()
    assert abs(FX.text_by_id(pg, t["id"])["x"] - o[0]) < 1e-6 and FX.text_by_id(pg, t["id"])["angle"] == 0
    d2 = FX.open_text_dialog(pg, t["id"])                 # 改已經有的
    assert d2.vars["text"].get() == "S12-a"
    d2.vars["h"].set("12")
    d2.ok()
    assert FX.text_by_id(pg, t["id"])["h"] == 12.0 and not d2.winfo_exists()
    # ---- 布林運算（同一層）
    c0 = (o[0], o[1] - 50.0)
    A = pg.add_shape(geom.rect(c0[0], c0[1], 10, 10), kind="rect", layer=LC, ask=False)
    Bs = pg.add_shape(geom.rect(c0[0] + 5, c0[1] + 5, 10, 10), kind="rect", layer=LC, ask=False)
    pg.sel, pg.gs.items = None, [("free", A["id"]), ("free", Bs["id"])]
    pg.fill_props()
    _upd(root)
    labs = _btn_labels(pg.prop_host)
    assert "⊕ 合併" in labs and "⊖ 相減" in labs and "⊗ 取交集" in labs and "▣ 存成區塊" in labs, labs
    n_f = len(pg.d["free"])
    for mode, area in (("union", 175.0), ("subtract", 75.0), ("intersect", 25.0)):
        pg.sel, pg.gs.items = None, [("free", A["id"]), ("free", Bs["id"])]
        new = FX.boolean_op(pg, mode)
        assert new and abs(sum(abs(geom.area(g["pts"])) for g in new) - area) < 0.01, (mode, new)
        assert len(pg.d["free"]) == n_f - 2 + len(new)
        pg.undo()
        assert len(pg.d["free"]) == n_f
    other = next(e for e in pg.layers.entries if (int(e["layer"]), int(e["datatype"])) != (11, 11))
    Bs2 = next(g for g in pg.d["free"] if g["id"] == Bs["id"])
    Bs2["layer"] = [int(other["layer"]), int(other["datatype"]), other.get("name", "")]
    assert FX.boolean_op(pg, "union", [("free", A["id"]), ("free", Bs["id"])]) is None, "不同層不能做布林運算"
    Bs2["layer"] = list(LC)
    # ---- 尺規：量過的留在畫面上、可以一直量、右鍵刪一條、全部清掉
    n_r = len(pg.d["rulers"])
    pg.start_mode("measure")
    m0, m1, m2 = (o[0] + 60, o[1] - 90), (o[0] + 100, o[1] - 90), (o[0] + 60, o[1] - 60)
    want = [pg.gs.snap(*q, tol_px=10)[:2] for q in (m0, m1)]       # 量距離會吸附（附近有頂點的話）
    for q in (m0, m1, m0, m2):
        pg._click(_FlakeEv(*cv.w2s(*q)), *q)
    assert len(pg.d["rulers"]) == n_r + 2 and pg.mode == "measure", "量兩段都要留在畫面上"
    r0 = pg.d["rulers"][n_r]
    assert np.allclose(r0, want, atol=1e-3), (r0, want)
    cv.redraw()
    mid = ((r0[0][0] + r0[1][0]) / 2, (r0[0][1] + r0[1][1]) / 2)
    pg._right_click(_FlakeEv(*cv.w2s(*mid)), *mid)
    assert len(pg.d["rulers"]) == n_r + 1, "量距離時右鍵點一條 = 刪掉"
    pg.cancel_mode()
    assert FX.clear_rulers(pg) == n_r + 1 and not pg.d["rulers"]
    pg.undo()
    assert len(pg.d["rulers"]) == n_r + 1
    # ---- 視角：上一步 / 下一步、書籤
    b1 = (o[0] - 50, o[1] - 50, o[0] + 50, o[1] + 50)
    b2 = (o[0] - 400, o[1] - 400, o[0] + 400, o[1] + 400)
    cv.fit(b1, 0.0)
    pump(lambda: False, 0.7)
    s1 = cv.view_state()
    cv.fit(b2, 0.0)
    pump(lambda: False, 0.7)
    s2 = cv.view_state()
    assert pg.view_back() and cv._same_view(cv.view_state(), s1), (cv.view_state(), s1)
    assert pg.view_forward() and cv._same_view(cv.view_state(), s2), (cv.view_state(), s2)
    v = FX.add_view(pg, "flake 附近")
    cv.fit(b1, 0.0)
    _upd(root)
    i = next(k for k, vv in enumerate(pg.d["views"]) if vv["name"] == "flake 附近")
    assert FX.go_view(pg, i)
    vb = cv.view_box()
    assert abs((vb[0] + vb[2]) / 2 - (v["box"][0] + v["box"][2]) / 2) < 1 and abs((vb[1] + vb[3]) / 2 - (v["box"][1] + v["box"][3]) / 2) < 1
    real_popup = tk.Menu.tk_popup
    tk.Menu.tk_popup = lambda self_, *a, **k: None            # 選單不要真的彈出來（Windows 會停住等人按）
    try:
        m = FX.view_menu(pg, pg.view_btn)
        labels = [m.entrycget(k, "label") for k in range(m.index("end") + 1) if m.type(k) == "command"]
        assert any("flake 附近" in lb for lb in labels), labels
        m.destroy()
    finally:
        tk.Menu.tk_popup = real_popup
    assert FX.delete_view(pg, i) and not any(vv["name"] == "flake 附近" for vv in pg.d["views"])
    cv.fit((o[0] - 80, o[1] - 120, o[0] + 120, o[1] + 60), 0.05)
    _upd(root)
    # ---- 區塊：存成區塊、放更多個、編輯一次全部跟著改、拆開、複製
    h0 = (o[0] - 40, o[1] - 100)
    g1 = pg.add_shape(geom.rect(h0[0], h0[1], 20, 4), kind="rect", layer=LC, ask=False)
    g2 = pg.add_shape(geom.rect(h0[0] + 12, h0[1], 4, 12), kind="rect", layer=LC, ask=False)
    tt = FX.add_text(pg, "H1", h0[0] - 10, h0[1] + 8, 5, LC, select=False)
    pg.sel, pg.gs.items = None, [("free", g1["id"]), ("free", g2["id"]), ("text", tt["id"])]
    n_f, n_t, n_i = len(pg.d["free"]), len(pg.d["texts"]), len(pg.d["insts"])
    before = geom.bbox_union([geom.bbox(p_) for it in pg.gs.items for p_, _ in pg.gs.polys(it)])
    c = FX.make_cell(pg, "Hall bar")
    assert c and len(c["shapes"]) == 2 and len(c["texts"]) == 1 and c["name"] == "Hall bar"
    assert len(pg.d["free"]) == n_f - 2 and len(pg.d["texts"]) == n_t - 1 and len(pg.d["insts"]) == n_i + 1
    i1 = pg.d["insts"][-1]
    assert pg.sel == ("inst", i1["id"])
    after = pg.gs.bbox([("inst", i1["id"])])
    assert np.allclose(before, after, atol=2e-3), ("存成區塊看起來不能動", before, after)
    _LAYOUT_EXTRA.extend(_layout_audit(pg.prop_host, "Flake 區塊的屬性欄"))
    assert "✎ 編輯區塊" in _btn_labels(pg.prop_host)
    i2 = FX.place_inst(pg, c["id"], h0[0] + 80, h0[1], 90, True)
    cd = FX.open_cell_dialog(pg)
    _audit_window(cd, "Flake：區塊表", root)
    assert cd.tree.exists(c["id"]) and str(cd.tree.set(c["id"], "used")) == "2"
    assert cd.start_place() and pg.mode == "placeinst"
    q = (h0[0] + 40, h0[1] - 40)
    pg._motion(_FlakeEv(*cv.w2s(*q)), *q)
    assert pg._inst_ghost, "放區塊要有預覽"
    cv.redraw()
    pg._click(_FlakeEv(*cv.w2s(*q)), *q)
    assert len(FX.cell_uses(pg, c["id"])) == 3 and pg.mode == "placeinst"
    pg.cancel_mode()
    pg.undo()                                             # 點著放的那一個不要
    assert len(FX.cell_uses(pg, c["id"])) == 2

    def dims(iid):
        return sorted((round(b[2] - b[0], 2), round(b[3] - b[1], 2))
                      for b in (geom.bbox(p_) for _, p_ in P.inst_parts(pg.d, FX.inst_by_id(pg, iid))))
    assert (4.0, 20.0) in dims(i2["id"]), dims(i2["id"])              # 轉 90°：橫的 20 µm 那一條變直的
    mid1 = geom.centroid(np.asarray(P.inst_parts(pg.d, i1)[0][1], float))
    assert pg._hit_object(*mid1) == ("inst", i1["id"]), "點區塊要選得到"
    new = FX.edit_inst(pg, i1["id"])
    assert len(new) == 3 and len(FX.cell_uses(pg, c["id"])) == 1 and FX.linked_cell_of(pg, pg.gs.items)
    pg.fill_props()
    assert "✓ 存回區塊" in _btn_labels(pg.prop_host)
    gfr = next(pg.gs._free(oid) for k, oid in new if k == "free" and pg.gs._free(oid)["kind"] == "rect"
               and abs(geom.bbox(pg.gs._free(oid)["pts"])[2] - geom.bbox(pg.gs._free(oid)["pts"])[0] - 20) < 0.01)
    gfr["pts"] = geom.rect(h0[0], h0[1], 30, 4).tolist()      # 改區塊：橫的那一條從 20 變 30 µm
    assert FX.save_back(pg)
    assert len(FX.cell_uses(pg, c["id"])) == 2 and not FX.linked_objs(pg)
    assert (4.0, 30.0) in dims(i2["id"]) and (4.0, 20.0) not in dims(i2["id"]), \
        ("改區塊一次，另一個（轉 90°、翻過）也要跟著變長", dims(i2["id"]))
    # 複製 / 翻轉 / 拆開
    pg.sel, pg.gs.items = None, [("inst", i2["id"])]
    assert pg.gs.copy() == 1 and pg.gs.paste(offset=(0, -40)) == 1 and len(FX.cell_uses(pg, c["id"])) == 3
    pg.undo()
    m0_ = bool(FX.inst_by_id(pg, i2["id"])["mirror"])
    pg.sel, pg.gs.items = None, [("inst", i2["id"])]          # 貼上的那一個已經復原掉了：重新選
    assert pg.gs.mirror_items("x") and bool(FX.inst_by_id(pg, i2["id"])["mirror"]) != m0_
    pg.undo()
    nf = len(pg.d["free"])
    assert len(FX.explode_inst(pg, i2["id"])) == 3 and len(pg.d["free"]) == nf + 2
    pg.undo()
    assert FX.inst_by_id(pg, i2["id"]) is not None
    assert FX.delete_cell(pg, c["id"], confirm=False) and not FX.cell_uses(pg, c["id"])
    pg.undo()
    assert len(FX.cell_uses(pg, c["id"])) == 2
    cd.close()
    # ---- 圓環、圓角矩形、圓弧
    sd = pg.open_shape_dialog()
    for kind, vals, area in (("donut", {"dcx": o[0] + 90, "dcy": o[1], "dro": 8, "dri": 4, "dn": 128}, math.pi * 48),
                             ("rrect", {"rcx": o[0] + 90, "rcy": o[1] - 30, "rw": 20, "rh": 10, "rr": 3, "ra": 0},
                              200 - (4 - math.pi) * 9),
                             ("arc", {"acx": o[0] + 90, "acy": o[1] - 60, "aro": 10, "ari": 5, "aa0": 0, "aa1": 90,
                                      "an": 256}, math.pi * 75 / 4)):
        sd.kind.set(kind)
        sd._kind_changed()
        for k_, v_ in vals.items():
            sd.vars[k_].set(str(v_))
        if kind == "arc":
            _audit_window(sd, "Flake：打座標加形狀（圓弧）", root)
        g = sd.add()
        assert g is not None and abs(abs(geom.area(g["pts"])) - area) < 0.6, (kind, abs(geom.area(g["pts"])), area)
    sd.vars["ari"].set("20")                                    # 內半徑比外半徑大：不能加
    assert sd.update_preview() is None and sd.ok_btn.instate(["disabled"])
    sd.close()
    # ---- 圖層樣式：半透明（PIL 疊圖）、花紋、圖層表可以改
    cv.redraw()
    assert cv.cv.find_withtag("fills"), "填色要用半透明的圖疊上去"
    pg.vis_vars["fill"].set(False)
    pg._vis_changed()
    cv.redraw()
    assert not cv.cv.find_withtag("fills")
    pg.vis_vars["fill"].set(True)
    pg._vis_changed()
    ld = LayerDialog(pg)
    _audit_window(ld, "Flake：圖層表（不透明度、花紋）", root)
    ld.tree.selection_set("11/11")
    ld._pick()
    assert ld.v_alpha.get() == f"{FST.DEFAULT_ALPHA * 100:g}"
    ld.v_alpha.set("60")
    ld.v_pat.set(FST.pattern_label("cross"))
    ld.save_row()
    e = pg.layers.find(11, 11)
    assert abs(e["alpha"] - 0.6) < 1e-9 and e["pattern"] == "cross", e
    cv.redraw()
    assert cv.cv.find_withtag("fills")
    e["alpha"], e["pattern"] = FST.DEFAULT_ALPHA, "solid"
    ld.done()
    pg.set_new_layer(None)
    pg.sel, pg.gs.items = None, []
    pg.fill_props()
    cv.redraw()


def _gui_v0390_flake(app, root, pump, pg):
    """v0.39 Flake：長大 / 縮小、圓角、放大縮小、對齊 / 等距、一次換層、吸附（記號、Alt）、拖邊 / 點、切開、拆開、轉成路徑、
    整層 Boolean（背景算、常用）、範本形狀刪掉 / 換層 / 轉成自己畫的、量間距 / 角度 / 折線、總面積、步驟選單、快捷鍵。
    做完全部復原，不留東西給後面的測試。"""
    import math
    import tkinter as tk
    import numpy as np
    from .gui import flake_edit as FE
    from .layout import boolean as BL
    from .layout import geom
    from .layout import project as P
    cv = pg.canvas
    pos = pg.d["template"]["pos"]
    o = (pos[0] - 250.0, pos[1] + 520.0)
    cv.fit((o[0] - 60, o[1] - 60, o[0] + 140, o[1] + 80), 0.05)
    _upd(root)
    pg.show_step(3)
    pg.set_grid(0)
    pg.set_new_layer((11, 11))
    LC = [11, 11, "LC"]
    other = next(e for e in pg.layers.entries if (int(e["layer"]), int(e["datatype"])) != (11, 11))
    OL = [int(other["layer"]), int(other["datatype"]), other.get("name", "")]
    import copy as _copy
    saved_d, saved_stack, saved_dirty = _copy.deepcopy(pg.d), list(pg.undo_stack), pg.dirty
    n_free0 = len(pg.d["free"])

    def fr(oid):
        return FE.free_of(pg, oid)

    def area_of(oid):
        return abs(geom.area(fr(oid)["pts"]))

    def bb(oid):
        return geom.bbox(fr(oid)["pts"])

    def sel(items):
        pg.sel, pg.gs.items = None, list(items)
        pg.fill_props()
        _upd(root)

    def ev(x, y, state=0):
        return _FlakeEv(*cv.w2s(x, y), state=state)

    A = pg.add_shape(geom.rect(o[0], o[1], 10, 10), kind="rect", layer=LC, ask=False)
    D = pg.add_shape(geom.rect(o[0] + 20, o[1], 10, 10), kind="rect", layer=LC, ask=False)
    a_id, d_id = A["id"], D["id"]
    # ---- 右邊的按鈕
    sel([("free", a_id)])
    labs = _btn_labels(pg.prop_host)
    for lb in ("◫ 長大 / 縮小…", "◠ 圓角…", "⇲ 放大縮小…", "✂ 切開", "拆開", "轉成路徑"):
        assert lb in labs, (lb, labs)
    _LAYOUT_EXTRA.extend(_layout_audit(pg.prop_host, "Flake 屬性欄（v0.39 編輯按鈕）"))
    # ---- 長大 / 縮小：另外加一份放到別層；原地縮小
    dlg = FE.open_dialog(pg, FE.SizeDialog)
    _audit_window(dlg, "Flake：長大 / 縮小", root)
    dlg.vars["d"].set("0.5")
    dlg.join.set("miter")
    dlg.copy_var.set(True)
    dlg.layer_var.set(next(c[0] for c in dlg.choices if c[1][:2] == OL[:2]))
    dlg.update_preview()                                   # v0.45：預覽在背景算
    assert pump(lambda: pg._edit_ghost is not None, 10), "長大要有紫色預覽（背景算完畫出來）"
    assert "計算中" not in dlg.info.cget("text")
    cv.redraw()
    n = len(pg.d["free"])
    new = _profile_print("長大 / 縮小 ✓ 套用", dlg.apply, root)       # v0.56：雲端 Windows 350 ms，看時間花在哪
    assert new and len(pg.d["free"]) == n + 1 and not dlg.winfo_exists() and pg._edit_ghost is None
    g = fr(new[0][1])
    assert abs(abs(geom.area(g["pts"])) - 121.0) < 1e-3 and g["layer"][:2] == OL[:2], g
    assert area_of(a_id) == 100.0, "另外加一份：原本的不能動"
    assert "長大" in pg.undo_stack[-1].get("__label__", ""), pg.undo_stack[-1].get("__label__")
    pg.undo()
    assert len(pg.d["free"]) == n
    sel([("free", a_id)])
    dlg = FE.open_dialog(pg, FE.SizeDialog)
    dlg.vars["d"].set("-1")
    dlg.copy_var.set(False)
    dlg.layer_var.set(FE.SAME)
    new = dlg.apply()
    assert new == [("free", a_id)] and abs(area_of(a_id) - 64.0) < 1e-3, (new, area_of(a_id))
    pg.undo()
    sel([("free", a_id)])
    dlg = FE.open_dialog(pg, FE.SizeDialog)
    dlg.vars["d"].set("2")
    dlg.update_preview()
    dlg.destroy()                                          # 不是按「關閉」直接關掉：預覽也要拿掉
    _upd(root)
    pump(lambda: False, 0.5)                               # 背景算完才回來的預覽也不能畫上去
    assert pg._edit_ghost is None, "小視窗關掉後畫布上不能留預覽"
    # ---- 圓角
    rd = FE.open_dialog(pg, FE.RoundDialog)
    _audit_window(rd, "Flake：圓角", root)
    rd.vars["ro"].set("2")
    rd.vars["ri"].set("2")
    rd.update_preview()
    assert pg._edit_ghost
    rd.apply()
    assert abs(area_of(a_id) - (100 - (4 - math.pi) * 4)) < 0.05, area_of(a_id)
    pg.undo()
    assert area_of(a_id) == 100.0
    # ---- 放大縮小
    sel([("free", a_id)])
    sd = FE.open_dialog(pg, FE.ScaleDialog)
    _audit_window(sd, "Flake：放大縮小", root)
    sd.vars["f"].set("2")
    sd.pivot.set("center")
    assert sd.apply() and abs(area_of(a_id) - 400.0) < 1e-3
    c = geom.centroid(np.asarray(fr(a_id)["pts"], float))
    assert abs(c[0] - o[0]) < 1e-3 and abs(c[1] - o[1]) < 1e-3, "繞中心放大：中心不動"
    pg.undo()
    # ---- 對齊 / 等距、一次換層
    E3 = pg.add_shape(geom.rect(o[0] + 70, o[1] + 7, 6, 6), kind="rect", layer=LC, ask=False)
    e_id = E3["id"]
    trio = [("free", a_id), ("free", d_id), ("free", e_id)]
    sel(trio)
    labs = _btn_labels(pg.prop_host)
    for lb in ("靠左", "水平置中", "靠右", "靠上", "垂直置中", "靠下", "水平等距", "垂直等距"):
        assert lb in labs, (lb, labs)
    assert getattr(pg, "_layer_to_cb", None) is not None and pg._layer_to_cb.winfo_exists()
    _LAYOUT_EXTRA.extend(_layout_audit(pg.prop_host, "Flake 屬性欄（對齊 / 換層）"))
    b_a0 = bb(a_id)[0]
    FE.align(pg, "top", "bbox", trio)
    tops = [bb(i)[3] for i in (a_id, d_id, e_id)]
    assert max(tops) - min(tops) < 1e-6, tops
    pg.undo()
    FE.align(pg, "left", "last", trio)                     # 對齊到最後選的那一個（E3）
    assert abs(bb(a_id)[0] - bb(e_id)[0]) < 1e-6 and abs(bb(d_id)[0] - bb(e_id)[0]) < 1e-6
    pg.undo()
    # v0.40：整組拖曳時右邊屬性欄不能每動一下就重建（v0.39 會卡）；放開才更新
    sel(trio)
    c0 = geom.centroid(np.asarray(fr(a_id)["pts"], float))
    g_old = pg.st.get("guides", True)
    pg.st["guides"] = False                               # 這裡量的是照滑鼠移動（v0.43 的參考線另外測）
    pg._click(ev(*c0), *c0)
    assert pg.gs.drag is not None and pg._dragging_now(), "點選著的一組要可以拖"
    from .gui import tips as _tp
    before_w = {str(w) for w in _tp.walk(pg.prop_host)}
    t0 = time.perf_counter()
    for k in range(1, 9):
        q = (c0[0] + k * 0.5, c0[1])
        pg._drag(ev(*q), *q)
    dt = time.perf_counter() - t0
    pump(lambda: False, 0.35)                             # 排好的更新時間到了也不能在拖曳中重建
    assert {str(w) for w in _tp.walk(pg.prop_host)} == before_w, "拖曳中右邊屬性欄不能重建（會卡）"
    pg._release(ev(*q), *q)
    assert pg.gs.drag is None and abs(bb(a_id)[0] - b_a0 - 4.0) < 1e-3, (bb(a_id), b_a0)
    assert dt < 2.0, f"拖 8 下花了 {dt:.2f} 秒"
    pg.st["guides"] = g_old
    pg.undo()
    sel(trio)
    FE.distribute(pg, "x", trio)
    g1 = bb(d_id)[0] - bb(a_id)[2]
    g2 = bb(e_id)[0] - bb(d_id)[2]
    assert abs(g1 - g2) < 1e-3, (g1, g2)
    pg.undo()
    FE.set_layer_items(pg, trio, OL)
    assert all(fr(i)["layer"][:2] == OL[:2] for i in (a_id, d_id, e_id))
    pg.undo()
    assert all(fr(i)["layer"][:2] == [11, 11] for i in (a_id, d_id, e_id))
    # ---- 總面積、周長
    r_ = FE.area_summary(pg, [("free", a_id), ("free", d_id)])
    assert r_ and abs(r_[0] - 200.0) < 1e-3 and abs(r_[1] - 80.0) < 1e-3, r_
    # ---- 吸附：頂點、中點、按住 Alt 不吸附、畫布上的記號（拉近一點，像素距離才準）
    sel([])
    cv.fit((o[0] - 20, o[1] - 20, o[0] + 40, o[1] + 20), 0.0)
    _upd(root)
    b0 = bb(a_id)
    tol = 4.0 / cv.s
    hit = pg.gs.snap(b0[0] + tol, b0[1] + tol)
    assert hit[2] and pg.gs.mark and pg.gs.mark[2] == "vertex" and abs(hit[0] - b0[0]) < 1e-6, (hit, pg.gs.mark)
    cv.redraw()
    hit = pg.gs.snap((b0[0] + b0[2]) / 2 + tol * 0.5, b0[1] - tol * 0.5)
    assert pg.gs.mark and pg.gs.mark[2] == "mid", pg.gs.mark
    pg._mods(_FlakeEv(state=FE.ALT_MASK))
    assert pg._no_snap
    hit = pg.gs.snap(b0[0] + tol, b0[1] + tol)
    assert not hit[2] and pg.gs.mark is None, "按住 Alt 不能吸附"
    pg._mods(_FlakeEv())
    assert not pg._no_snap
    # ---- 拖邊 / 點
    pg.start_mode("partial")
    assert pg.mode == "partial" and "拖邊" in pg.mode_lab.cget("text")
    b0 = bb(a_id)
    q = (b0[2], (b0[1] + b0[3]) / 2)                       # 右邊那條邊的中間
    pg._motion(ev(*q), *q)
    assert pg.pe.hover and pg.pe.hover[0] == "e", pg.pe.hover
    cv.redraw()
    pg._click(ev(*q), *q)
    q2 = (q[0] + 3.0, q[1] + 1.0)
    pg._drag(ev(*q2), *q2)
    pg._release(ev(*q2), *q2)
    b1 = bb(a_id)
    assert abs((b1[2] - b1[0]) - 13.0) < 1e-3 and abs((b1[3] - b1[1]) - 10.0) < 1e-3, ("拖邊：只有寬度變", b1)
    assert fr(a_id)["kind"] == "rect", "拖一條邊：矩形還是矩形"
    pg.undo()
    b0 = bb(a_id)
    px = 15.0 / cv.s
    p0 = (b0[0] - px, b0[3] - 3.0)                         # 空白處框住上面兩個頂點
    p1 = (b0[2] + px, b0[3] + 3.0)
    assert pg.pe.hit(*cv.w2s(*p0)) is None
    pg._click(ev(*p0), *p0)
    pg._drag(ev(*p1), *p1)
    cv.redraw()
    pg._release(ev(*p1), *p1)
    assert len(pg.pe.verts) == 2, pg.pe.verts
    vq = (b0[2], b0[3])
    pg._click(ev(*vq), *vq)
    vq2 = (vq[0], vq[1] + 4.0)
    pg._drag(ev(*vq2), *vq2)
    pg._release(ev(*vq2), *vq2)
    b1 = bb(a_id)
    assert abs((b1[3] - b1[1]) - 14.0) < 1e-3 and abs((b1[2] - b1[0]) - 10.0) < 1e-3, ("框住兩個頂點一起拖", b1)
    pg.undo()
    pg.cancel_mode()
    assert pg.mode == "select"
    # ---- 切開
    sel([("free", a_id)])
    assert FE.start_cut(pg) and pg.mode == "cut"
    b0 = bb(a_id)
    xm = (b0[0] + b0[2]) / 2
    for q in ((xm, b0[1] - 15.0), (xm, b0[3] + 15.0)):
        pg._click(ev(*q, state=FE.ALT_MASK), *q)                # 按住 Alt：不吸附，點哪就是哪
    cv.redraw()
    assert pg.mode == "select" and len(pg.gs.items) == 2, pg.gs.items
    ar = sorted(area_of(oid) for _, oid in pg.gs.items)
    assert abs(sum(ar) - 100) < 1e-3 and abs(ar[0] - 50) < 0.5, ar
    pg.undo()
    # ---- 拆開、轉成路徑
    eight = [(0, 0), (1, 0), (1, 1), (2, 1), (2, 2), (1, 2), (1, 1), (0, 1)]
    G8 = pg.add_shape(np.asarray(eight, float) * 5 + (o[0], o[1] + 30), kind="poly", layer=LC, ask=False)
    new = FE.separate_selected(pg, [("free", G8["id"])])
    assert len(new) == 2 and all(abs(area_of(oid) - 25) < 1e-3 for _, oid in new), new
    pg.undo()
    PT = pg.add_shape(geom.rect(o[0] + 40, o[1] + 30, 20, 2), kind="rect", layer=LC, ask=False)
    assert FE.to_path_selected(pg, [("free", PT["id"])]) == 1
    assert fr(PT["id"])["kind"] == "path" and abs(fr(PT["id"])["path"]["w"] - 2) < 1e-6
    pg.undo()
    pg.undo()
    pg.undo()
    # ---- 整層 Boolean：背景算、套用、常用
    sel([("free", a_id), ("free", d_id)])
    bd = FE.open_boolean(pg)
    _audit_window(bd, "Flake：整層 Boolean", root)
    sel_lab = next(v for v in bd.src_vals if v.startswith(FE.SEL))
    bd.a_var.set(sel_lab)
    bd.b_var.set(sel_lab)
    bd.op_var.set("not")
    bd.size_var.set("1")
    bd.out_var.set(next(c[0] for c in bd.choices if c[1][:2] == OL[:2]))
    bd._changed()
    assert bd.preview()                                    # 背景算 → 回到主執行緒畫預覽
    pump(lambda: bd.result is not None, 20)
    assert bd.result is not None and pg._edit_ghost, "Boolean 預覽要在背景算完畫出來"
    assert abs(BL.area(bd.result) - 88.0) < 0.01, BL.area(bd.result)
    cv.redraw()
    n = len(pg.d["free"])
    new = bd.apply()
    assert new and len(pg.d["free"]) == n + len(new) and all(fr(oid)["layer"][:2] == OL[:2] for _, oid in new)
    assert not bd.winfo_exists() and pg._edit_ghost is None
    pg.undo()
    assert len(pg.d["free"]) == n
    sel([("free", a_id), ("free", d_id)])
    bd = FE.open_boolean(pg)
    bd.a_var.set(next(v for v in bd.src_vals if v.startswith(FE.SEL)))
    bd.b_var.set(next(c[0] for c in bd.choices if c[1][:2] == [11, 11]))
    bd.op_var.set("and")
    bd.size_var.set("0")
    ask = bd.save_preset()
    _upd(root)
    ask.var.set("v039 自我測試")
    ask.ok()
    names = [p_.get("name") for p_ in FE.presets(pg)]
    assert "v039 自我測試" in names, names
    bd.op_var.set("xor")
    bd.preset_var.set("v039 自我測試")
    assert bd.load_preset() and bd.op_var.get() == "and" and bd.a_var.get().startswith(FE.SEL)
    assert bd.preview(sync=True) and abs(BL.area(bd.result) - 200.0) < 0.01, bd.result and BL.area(bd.result)
    assert bd.delete_preset() and "v039 自我測試" not in [p_.get("name") for p_ in FE.presets(pg)]
    bd.close()
    # ---- 範本形狀：刪掉（匯出拿掉）、回原位、換層、轉成自己畫的
    tm = pg.gs.tpl_items()
    ti = next(i for i, (s_, b_) in tm.items() if s_.closed and len(s_.pts) >= 3
              and (int(s_.layer), int(s_.datatype)) != tuple(OL[:2]) and not s_.meta.get("deleted"))

    def n_tpl(ly=None):
        return sum(1 for s_ in P.all_shapes(pg.d, pg.tpl, pg.tips) if s_.tag == "template"
                   and (ly is None or (int(s_.layer), int(s_.datatype)) == tuple(ly[:2])))
    nt = n_tpl()
    sel([("tpl", ti)])
    assert "✎ 轉成自己畫的形狀" in _btn_labels(pg.prop_host)
    assert pg.gs.delete() and n_tpl() == nt - 1, "刪掉的範本形狀匯出要拿掉"
    assert any(s_.meta.get("deleted") for s_, _ in pg.placed()), "刪掉的還留在畫面上（灰色虛線）"
    cv.redraw()
    sel([("tpl", ti)])
    assert pg.gs.reset_tpl() and n_tpl() == nt, "範本回原位：刪掉的加回來"
    n_ol = n_tpl(OL)
    FE.set_layer_items(pg, [("tpl", ti)], OL)
    assert n_tpl(OL) == n_ol + 1 and n_tpl() == nt
    pg.undo()
    assert n_tpl(OL) == n_ol
    nf = len(pg.d["free"])
    new = FE.tpl_to_free(pg, [("tpl", ti)])
    assert len(new) == 1 and len(pg.d["free"]) == nf + 1 and n_tpl() == nt - 1
    pg.undo()
    assert n_tpl() == nt and len(pg.d["free"]) == nf
    # ---- 量測：量間距 / 寬度、角度、折線
    cv.fit((o[0] - 60, o[1] - 60, o[0] + 140, o[1] + 80), 0.05)
    _upd(root)
    n_r = len(pg.d["rulers"])
    b0, b1 = bb(a_id), bb(d_id)
    gp = FE.gap_at(pg, (b0[2] + b1[0]) / 2, (b0[1] + b0[3]) / 2)
    assert gp and gp[2] == "gap" and abs(math.dist(gp[0], gp[1]) - (b1[0] - b0[2])) < 1e-3, gp
    gw = FE.gap_at(pg, b0[0] + 1.0, (b0[1] + b0[3]) / 2)
    assert gw and gw[2] == "width" and abs(math.dist(gw[0], gw[1]) - 10.0) < 1e-3, gw
    pg.st["ruler_kind"] = "gap"
    pg.start_mode("measure")
    q = ((b0[2] + b1[0]) / 2, (b0[1] + b0[3]) / 2)
    pg._motion(ev(*q), *q)
    assert pg._gap_preview is not None
    cv.redraw()
    pg._click(ev(*q), *q)
    assert len(pg.d["rulers"]) == n_r + 1
    pg.cancel_mode()
    pg.st["ruler_kind"] = "angle"
    pg.start_mode("measure")
    a3 = [(o[0] + 60, o[1] + 45), (o[0] + 90, o[1] + 45), (o[0] + 90, o[1] + 75)]
    for q in a3:
        pg._click(ev(*q, state=FE.ALT_MASK), *q)
    r_ = pg.d["rulers"][-1]
    assert len(pg.d["rulers"]) == n_r + 2 and isinstance(r_, dict) and r_["kind"] == "angle"
    assert abs(FE.angle_of(*r_["pts"]) - 90) < 2, FE.angle_of(*r_["pts"])
    pg.cancel_mode()
    pg.st["ruler_kind"] = "poly"
    pg.start_mode("measure")
    for q in a3:
        pg._click(ev(*q, state=FE.ALT_MASK), *q)
    pg._enter()
    r_ = pg.d["rulers"][-1]
    assert len(pg.d["rulers"]) == n_r + 3 and r_["kind"] == "poly" and len(r_["pts"]) == 3
    cv.redraw()
    pg.cancel_mode()
    pg.st["ruler_kind"] = "line"
    for _ in range(3):
        pg.undo()
    assert len(pg.d["rulers"]) == n_r
    # ---- 步驟選單（一次往回好幾步）
    pg.sel, pg.gs.items = ("free", a_id), []
    pg.fill_props()
    x0 = bb(a_id)[0]
    pg.nudge(1, 0, 1.0)
    pg.nudge(1, 0, 1.0)
    assert abs(bb(a_id)[0] - x0 - 2) < 1e-6
    real_popup = tk.Menu.tk_popup
    tk.Menu.tk_popup = lambda self_, *a, **k: None
    try:
        m = FE.history_menu(pg, pg.hist_btn)
        labels = [m.entrycget(k, "label") for k in range(m.index("end") + 1) if m.type(k) == "command"]
        assert labels and "復原「" in labels[0], labels
        m.destroy()
    finally:
        tk.Menu.tk_popup = real_popup
    assert FE.undo_n(pg, 2) == 2 and abs(bb(a_id)[0] - x0) < 1e-6
    # ---- 快捷鍵表、按鍵
    kd = FE.open_shortcuts(pg)
    _audit_window(kd, "Flake：快捷鍵表", root)
    n_all = kd.fill()
    kd.q.set("路徑")
    assert 0 < kd.fill() < n_all
    kd.destroy()
    for k in "bpartlmogBPARTLMOG":
        assert cv.cv.bind(f"<KeyPress-{k}>"), f"快捷鍵 {k} 沒有接上"
    hit_ = []
    assert pg._key_cmd(_FlakeEv(), lambda: hit_.append(1)) == "break" and hit_
    assert pg._key_cmd(_FlakeEv(state=0x0004), lambda: hit_.append(2)) is None and hit_ == [1], "Ctrl + 字母不是單一字母快捷鍵"
    if sys.platform == "win32":
        assert pg._key_cmd(_FlakeEv(state=0x0008), lambda: hit_.append(3)) == "break", "開著 NumLock 快捷鍵也要有用"
    pg.cancel_mode()
    FE.toggle_grid(pg)
    assert pg.grid() > 0
    FE.toggle_grid(pg)
    assert pg.grid() == 0
    sel([("free", a_id)])
    FE.zoom_selection(pg)
    vb = cv.view_box()
    ab = bb(a_id)
    assert vb[0] <= ab[0] and vb[2] >= ab[2] and (vb[2] - vb[0]) < 200, (vb, ab)
    # ---- 收拾：設計放回測試前的樣子（加的形狀都拿掉）
    pg.cancel_mode()
    pg.d = saved_d
    pg.undo_stack[:] = saved_stack
    pg.redo_stack.clear()
    pg._tpl_cache = None
    pg.gs._tm = (None, {})
    pg.refresh_all(keep_view=True)
    pg.dirty = saved_dirty
    assert len(pg.d["free"]) == n_free0, (len(pg.d["free"]), n_free0)
    pg.set_new_layer(None)
    pg.sel, pg.gs.items = None, []
    pg.fill_props()
    cv.fit((o[0] - 80, o[1] - 120, o[0] + 120, o[1] + 60), 0.05)
    cv.redraw()


def _gui_v0400(app, root, pump, pg):
    """v0.40：外觀（設定裡選 A / B / C）、按鈕滑過淡入、轉圈圈、狀態列 ✓、Flake 步驟欄收起來、空白狀態的引導、
    右鍵選單（刪除在最下面、紅字）、右邊屬性欄分成小卡片、記住分隔位置。"""
    import tkinter as tk
    from tkinter import ttk
    from .gui import motion
    from .gui import theme as T
    from .gui import tips as _tp
    from .gui import widgets as W
    from .layout import geom
    assert T.THEME in T.THEMES
    # ---- 按鈕滑過：顏色分兩格淡入，最後回到原本的樣式（active 的顏色）
    b = next(w for w in _tp.walk(pg.frame) if w.winfo_class() == "TButton" and _tp.label_of(w).strip() == "⤢ 全部")
    base = str(b.cget("style"))

    class _Ev:
        def __init__(self, w):
            self.widget = w
    fader = motion.install(root)
    old = motion.ENABLED
    motion.set_enabled(True)
    try:
        fader._enter(_Ev(b))
        assert str(b.cget("style")).startswith("Fa1."), b.cget("style")
        pump(lambda: str(b.cget("style")) == base, 1.0)
        assert str(b.cget("style")) == base, "淡入完要回到原本的樣式"
        fader._leave(_Ev(b))
        pump(lambda: str(b.cget("style")) == base, 1.0)
        assert str(b.cget("style")) == base
        fader._enter(_Ev(b))
        b.configure(style=f"{base}")                      # 程式自己換樣式：淡入不能蓋掉
        pump(lambda: False, 0.15)
        assert str(b.cget("style")) == base
        # ---- 轉圈圈：字不變
        sp = motion.Spinner(b).start()
        pump(lambda: False, 0.25)
        assert _tp.label_of(b).strip() == "⤢ 全部" and str(b.cget("image")), "轉圈圈時按鈕的字不變、有圖"
        sp.stop()
        assert not str(b.cget("image"))
    finally:
        motion.set_enabled(old)
    # ---- 狀態列：完成的動作亮一下 ✓
    app.status("自我測試：完成", "ok")
    assert app.status_dot.cget("text") == "✓"
    app.status("自我測試：一般訊息", "info")
    assert app.status_dot.cget("text") == "●"
    # ---- 上方分頁：滑過淡入、（外觀 A / C）底線
    nav = app.segment
    nav._hover(1 if nav.active != 1 else 0, True)
    pump(lambda: False, 0.15)
    nav.paint()
    if getattr(nav, "_under", False):
        assert nav._bar.winfo_manager() == "place", "底線要放上去"
    # ---- Flake：步驟欄收起來 / 打開
    w0 = pg.canvas.winfo_width()
    assert pg.left_shown()
    assert pg.toggle_left(False) is False and not pg.left_shown()
    pump(lambda: pg.canvas.winfo_width() > w0, 1.0)
    assert pg.canvas.winfo_width() > w0, "步驟欄收起來，畫布要變大"
    assert pg.toggle_left(True) is True and pg.left_shown() and not pg.st.get("left_hidden")
    _upd(root)
    # ---- 空白狀態的引導
    top = tk.Toplevel(root)
    try:
        tv = ttk.Treeview(top, columns=("a",), show="headings", height=4)
        tv.pack(fill="both", expand=True)
        hint = W.EmptyHint(tv, "還沒有東西", "＋ 加一個", lambda: None)
        _upd(top)
        hint.refresh()
        _upd(top)
        assert hint.box.winfo_manager() == "place", "空的時候要有引導"
        hint.set_text("沒有符合的", button=False)
        assert hint.lab.cget("text") == "沒有符合的" and not hint.btn.winfo_manager()
        tv.insert("", "end", iid="r1", values=("x",))
        hint.refresh()
        assert not hint.box.winfo_manager(), "有東西就藏起來"
        # 表格列滑過：那一列加上 _hov（淡入），移開拿掉
        hov = motion._HOVER
        assert hov is not None
        hov._set(tv, "r1")
        assert motion.TreeHover.TAG in tv.item("r1", "tags")
        pump(lambda: False, 0.15)
        hov._set(tv, None)
        assert motion.TreeHover.TAG not in tv.item("r1", "tags")
        # 深色底（外觀 C）：Flake 設計圖的暗色線、字調亮，淡色填色調暗
        from .gui.flake_canvas import LayoutCanvas
        from .gui.colors import to_rgb
        lc = LayoutCanvas(top, bg="#0c0e12")
        assert lc._dark and not LayoutCanvas(top, bg="#f8fafc")._dark

        def lum(c):
            r, g, b = to_rgb(c)
            return 0.299 * r + 0.587 * g + 0.114 * b
        assert lum(lc._ink("#111827")) > 110 and lum(lc._paper("#f6d3df")) < 120, (lc._ink("#111827"), lc._paper("#f6d3df"))
        assert lc._ink("#f97316") == "#f97316", "本來就亮的顏色不用改"
    finally:
        top.destroy()
    assert getattr(pg, "_photo_hint", None) is not None and getattr(pg, "_flake_hint", None) is not None
    # ---- 右邊屬性欄：小卡片；右鍵選單：刪除在最下面
    pos = pg.d["template"]["pos"]
    o = (pos[0] - 250.0, pos[1] + 520.0)
    A = pg.add_shape(geom.rect(o[0], o[1], 10, 10), kind="rect", layer=[11, 11, "LC"], ask=False)
    Bq = pg.add_shape(geom.rect(o[0] + 20, o[1], 10, 10), kind="rect", layer=[11, 11, "LC"], ask=False)
    pg.sel, pg.gs.items = None, [("free", A["id"]), ("free", Bq["id"])]
    pg.fill_props()
    _upd(root)
    labs = [str(w.cget("text")).strip() for w in _tp.walk(pg.prop_host) if w.winfo_class() == "Label"]
    for t in ("摘要", "編輯", "對齊與圖層"):
        assert t in labs, (t, labs)
    pg.sel, pg.gs.items = ("free", A["id"]), []                 # 單選一個形狀：分成「矩形 / 座標 / 編輯」三張
    pg.fill_props()
    _upd(root)
    labs1 = [str(w.cget("text")).strip() for w in _tp.walk(pg.prop_host) if w.winfo_class() == "Label"]
    assert "座標" in labs1 and "編輯" in labs1 and any(t.startswith("矩形") for t in labs1), labs1
    _LAYOUT_EXTRA.extend(_layout_audit(pg.prop_host, "Flake 屬性欄（單選，v0.40 小卡片）"))
    pg.sel, pg.gs.items = None, [("free", A["id"]), ("free", Bq["id"])]
    pg.fill_props()
    _upd(root)
    _LAYOUT_EXTRA.extend(_layout_audit(pg.prop_host, "Flake 屬性欄（v0.40 小卡片）"))
    real_popup = tk.Menu.tk_popup
    tk.Menu.tk_popup = lambda self_, *a, **k: None
    try:
        m = pg.gs.context_menu(_FlakeEv(10, 10), o[0], o[1])
        ents = [m.entrycget(k, "label") for k in range(m.index("end") + 1) if m.type(k) == "command"]
        assert "刪除" in ents[-1] and "複製一份" in ents[0], ents
        assert str(m.entrycget(m.index("end"), "foreground")) == T.ERROR, "刪除用紅字"
        m.destroy()
    finally:
        tk.Menu.tk_popup = real_popup
    pg.undo()
    pg.undo()
    pg.sel, pg.gs.items = None, []
    pg.fill_props()
    # ---- 記住分隔位置
    store = W.SASH_STORE
    assert store is not None and isinstance(store, dict)
    pg.paned._remember()
    assert "Flake" in store and len(store["Flake"]) == len(pg.paned.panes()) - 1, store.get("Flake")


def geom_bbox(pts):
    import numpy as np
    p = np.asarray(pts, float)
    return (float(p[:, 0].min()), float(p[:, 1].min()), float(p[:, 0].max()), float(p[:, 1].max()))


def _gui_v0410(app, root, pump, pg, tmp):
    """v0.41：圖層面板（色塊、群組、只顯示這一層、拖曳排順序、樣式、.lyp）、文字字型、參數化形狀、路徑端點。"""
    from .gui import flake_edit as FE
    from .gui import flake_extra as FX
    from .gui import flake_layer_panel as FLP
    from .gui import flake_shapes as FS
    from .layout import geom
    from .layout import textfont as TF
    from .gui import tips as _tp
    from .gui.app import min_window
    # ---- 分頁式工具列：每一頁都放得下（縮到最小）、按快捷鍵 / 開始畫會切過去、導覽要指別頁的按鈕會切過去
    rb = pg.ribbon
    assert set(rb.pages) == {"view", "draw", "edit", "measure", "export"}
    geo = root.geometry()
    _geo(root, "%dx%d" % min_window(root.winfo_screenwidth(), root.winfo_screenheight()))
    pump(lambda: False, 0.6)
    for key in rb.pages:
        rb.select(key)
        _upd(root)
        pump(lambda: False, 0.15)
        assert rb.pages[key].winfo_ismapped()
        _LAYOUT_EXTRA.extend(_layout_audit(rb, f"Flake 工具列（{key}，最小視窗）"))
    _geo(root, geo)
    pump(lambda: False, 0.3)
    rb.select("view")
    pg.start_mode("rect")
    assert rb.active == "draw", "開始畫矩形 → 切到畫圖"
    pg.cancel_mode()
    bb = _tp.find_button(pg.frame, "⟲ 旋轉…")
    assert bb is not None
    rb.select("view")
    _tp.reveal(bb)
    _upd(root)
    assert rb.active == "edit" and bb.winfo_ismapped(), "要指的按鈕在別頁：自動切過去"
    assert pg.st.get("ribbon_tab") == "edit"
    # v0.55：收在「⋯ 更多 ▾」裡的：一樣找得到、按得到；要指它時閃「更多」；選單列出它、寫場是子選單
    from tkinter import ttk
    bo = _tp.find_button(pg.frame, "⊕ Boolean…")
    assert bo is not None and not bo.winfo_ismapped() and getattr(bo, "_flash_proxy", None) is not None
    rb.select("view")
    assert _tp.flash(bo), "收起來的按鈕：閃「⋯ 更多 ▾」"
    _upd(root)
    assert rb.active == "edit" and bo._flash_proxy.winfo_ismapped()
    more_ = [w_ for w_ in rb.pages["view"].winfo_children() if getattr(w_, "_more_holder", False)]
    assert more_ and _tp.find_button(more_[0], "◈ 3D") is not None
    for k_ in ("view", "draw", "edit"):
        assert any(getattr(w_, "_more_menu", None) is not None for w_ in rb.pages[k_].winfo_children()), k_
    rb.select("view")
    _upd(root)
    menu_ = pg._more_menus["view"].menu()
    labels_ = [menu_.entrycget(i_, "label") for i_ in range(menu_.index("end") + 1) if menu_.type(i_) != "separator"]
    assert "⊟ 剖面" in labels_ and any(l_.startswith("寫場：") for l_ in labels_), labels_
    assert "☆ 放到最前面" in labels_, labels_
    menu_.destroy()
    # v0.56：「⋯ 更多 ▾」→「☆ 放到最前面」子選單：放上去、再按一次拿掉
    mv_ = pg._more_menus["view"]
    for lab_ in list(pg.pins.labels()):
        pg.pins.unpin(lab_)
    assert mv_.toggle_pin("◈ 3D") and "◈ 3D" in pg.pins.labels()
    _upd(root)
    assert pg.pins.clones["◈ 3D"].winfo_ismapped(), "放到最前面的要看得到"
    menu_ = mv_.menu()
    sub_ = menu_.nametowidget(menu_.entrycget(menu_.index("end"), "menu"))
    sl_ = [sub_.entrycget(i_, "label") for i_ in range(sub_.index("end") + 1)]
    assert any(l_.startswith("✓ ◈ 3D") for l_ in sl_), sl_
    menu_.destroy()
    assert mv_.toggle_pin("◈ 3D") is False and "◈ 3D" not in pg.pins.labels()
    # v0.66「★ 照我常用的補滿」：用過的照次數放到最前面（沒用過的不放）
    from .gui import guide as G_
    all_ = pg.pins.all_labels()
    assert "◈ 3D" in all_ and len(all_) > 10, all_[:12]
    cnt_ = {G_.used_key("Flake", "◈ 3D"): 5, G_.used_key("Flake", all_[0]): 2}
    assert pg.pins.most_used(cnt_) == ["◈ 3D", all_[0]], pg.pins.most_used(cnt_)
    assert pg.pins.pin_most_used(cnt_) == 2 and set(pg.pins.labels()) == {"◈ 3D", all_[0]}, pg.pins.labels()
    assert pg.pins.pin_most_used(cnt_) == 0, "已經放上去的不會再放一次"
    for lab_ in list(pg.pins.labels()):
        pg.pins.unpin(lab_)
    pg._goto_export()
    _upd(root)
    assert pg.left_shown()
    rb.select("view")
    # ---- 自己的常用：分頁裡的按鈕放到最前面（同一個功能）、記住、拿掉
    pins = pg.pins
    for lab_ in list(pins.labels()):
        pins.unpin(lab_)
    cb_ = pins.pin("⊕ Boolean…")
    _upd(root)
    assert cb_ is not None and cb_.winfo_ismapped() and pg.st.get("ribbon_pins") == ["⊕ Boolean…"]
    assert cb_.master is rb.top and pins.pin("⊕ Boolean…") is None, "同一個不要放兩次"
    _LAYOUT_EXTRA.extend(_layout_audit(rb, "Flake 工具列（放了常用）"))
    real_ob = FE.open_boolean
    hit_ = []
    try:
        FE.open_boolean = lambda pg_: hit_.append(1)
        cb_.invoke()
    finally:
        FE.open_boolean = real_ob
    assert hit_, "放到最前面的按鈕要和原本的一樣（同一個功能）"
    assert pins.pin("⟲ 旋轉…") is not None and pins.labels() == ["⊕ Boolean…", "⟲ 旋轉…"]
    assert pins.move("⟲ 旋轉…", "⊕ Boolean…") == ["⟲ 旋轉…", "⊕ Boolean…"], "拖曳排順序"
    assert pg.st.get("ribbon_pins") == ["⟲ 旋轉…", "⊕ Boolean…"]
    assert pins.unpin("⟲ 旋轉…")
    assert pins.unpin("⊕ Boolean…") and not pg.st.get("ribbon_pins")
    # 樣式預設：新設計自動套用（刪掉預設時一起取消）
    FLP.save_preset(pg, "selftest 新設計")
    FLP.set_new_design_preset(pg, "selftest 新設計")
    assert FLP.new_design_preset(app) == "selftest 新設計"
    FLP.delete_preset(pg, "selftest 新設計")
    assert FLP.new_design_preset(app) is None
    # ---- 新畫的路徑：工具列先選端點
    from .gui.flake_page import PATH_ENDS_SHORT
    pg.path_ends_cb.set(PATH_ENDS_SHORT["round"])
    pg._path_ends_picked()
    assert pg.path_ends() == "round" and pg.st.get("path_ends") == "round"
    pg.set_new_layer((11, 11))
    pg.start_mode("path")
    w_ = float(pg.d["wafer"]["w"]) * 0.5
    pg.path_pts = [(w_ - 30, 40.0), (w_ + 30, 40.0)]
    gpath = pg.finish_path()
    assert gpath and gpath["path"].get("ends") == "round"
    pg.undo()
    pg.cancel_mode()
    pg.path_ends_cb.set(PATH_ENDS_SHORT["flat"])
    pg._path_ends_picked()
    # 轉圈圈不能讓按鈕變高（放在剛好的地方會被切掉）
    from .gui import motion as _mo
    zb = _tp.find_button(pg.frame, "⤢ 全部")
    _upd(root)
    h0 = zb.winfo_reqheight()
    sp_ = _mo.Spinner(zb).start()
    _upd(root)
    h1 = zb.winfo_reqheight()
    sp_.stop()
    _upd(root)
    assert h1 <= h0 + 1, f"轉圈圈讓按鈕變高 {h0} → {h1}"
    t = pg.layer_tree
    cv = pg.canvas
    pg.st["hidden_layers"] = []
    pg._fill_layer_tree()
    assert t.exists("11/11") and str(t.item("11/11", "image")), "每一層前面要有色塊"
    # ---- 群組：收在一起、點群組的「顯示」= 整組
    assert FLP.set_style(pg, ["10/10", "11/11"], group="電極") == 2
    assert t.exists("g:電極") and set(t.get_children("g:電極")) >= {"10/10", "11/11"}
    # v0.64：群組點一下（整列的名稱那裡）就展開 / 收起，不用雙擊；雙擊的第二下不會又切回去
    t.see("g:電極")
    _upd(root)
    _bb = t.bbox("g:電極", "name")
    assert _bb, "群組那一列要看得到"

    class _Ev:
        x, y, state = _bb[0] + _bb[2] // 2, _bb[1] + _bb[3] // 2, 0
    _open0 = bool(t.item("g:電極", "open"))
    pg._layer_tree_press(_Ev)
    assert bool(t.item("g:電極", "open")) is not _open0, "點一下群組要展開 / 收起"
    pg._layer_tree_double(_Ev)
    assert bool(t.item("g:電極", "open")) is not _open0, "雙擊的第二下不能又切回去"
    pg._layer_tree_press(_Ev)
    assert bool(t.item("g:電極", "open")) is _open0, "再點一下要切回來"
    assert FLP.toggle_group(pg, "g:電極") is False
    assert {(10, 10), (11, 11)} <= pg.hidden_layers() and t.set("g:電極", "vis") == "—"
    assert FLP.toggle_group(pg, "g:電極") is True and not pg.hidden_layers()
    assert pg.gs.layer_filter() is None, "群組不會變成框選的圖層"
    # ---- 只顯示這一層 / 全部顯示
    FLP.only_this(pg, ["11/11"])
    hid = pg.hidden_layers()
    assert (11, 11) not in hid and (3, 0) in hid and (0, 0) in hid
    cv.redraw()
    FLP.show_all(pg)
    assert not pg.hidden_layers()
    # ---- 順序：上移 / 拖曳（也會加入那一組）/ 照編號排
    FLP.set_style(pg, ["10/10", "11/11"], group="")
    assert not t.exists("g:電極")
    assert FLP.move(pg, "11/11", to=0) == 0 and pg.layers.index(11, 11) == 0 and pg.layers.custom
    assert t.get_children("")[0] == "11/11", "列表照新的順序"
    assert pg.layers.draw_order()[-1] == (11, 11), "最上面的最後畫（畫在上面）"
    FLP.drop_on(pg, "3/0", "11/11")
    assert pg.layers.index(3, 0) == 0
    FLP.reset_order(pg)
    assert not pg.layers.custom and pg.layers.index(0, 0) == 0
    # ---- 樣式：顏色、花紋、線寬、線型 → 畫布照著畫（flake 也是）
    FLP.set_style(pg, ["11/11"], color="#ff00aa", pattern="grid", width=3, line="dash", alpha=0.7)
    e = pg.layers.find(11, 11)
    assert e["color"] == "#ff00aa" and e["color_custom"] and e["pattern"] == "grid" and e["width"] == 3
    f0 = next((f for f in pg.d["flakes"] if f.get("role") != "other"), None)
    if f0 is not None:
        FLP.set_style(pg, [f"{int(f0['layer'][0])}/{int(f0['layer'][1])}"], pattern="hatch", line="dot")
    t0_ = time.perf_counter()
    cv.redraw()
    assert time.perf_counter() - t0_ < 1.5, "有花紋的畫布重畫要快"
    # ---- 圖層表小視窗：新按鈕、.lyp 匯出再匯入
    ld = pg.open_layers()
    _upd(root)
    labs = _btn_labels(ld)
    for b_ in ("⇱ 匯入 .lyp", "⇩ 匯出 .lyp", "↑", "↓"):
        assert b_ in labs, (b_, labs)
    _LAYOUT_EXTRA.extend(_layout_audit(ld, "Flake 圖層表（v0.41）"))
    ld.tree.selection_set("11/11")
    ld._pick()
    assert ld.v_width.get() == "3" and ld.v_line.get() == "虛線" and ld.v_color.get() == "#ff00aa"
    path = os.path.join(tmp, "selftest_layers.lyp")
    FLP.set_style(pg, ["10/10", "11/11"], group="電極")
    FLP.export_lyp(pg, path)
    FLP.set_style(pg, ["11/11"], color="#000000", pattern="solid", group="")
    n_new, n_upd = FLP.import_lyp(pg, path)
    e = pg.layers.find(11, 11)
    assert n_upd >= 2 and e["color"] == "#ff00aa" and e["pattern"] == "grid" and e.get("group") == "電極"
    # ---- 整組換顏色（同色系 / 同一個）、樣式預設（存、改掉、套用回來、刪掉）
    assert FLP.group_color(pg, "g:電極", "#2255cc") == 2
    c10, c11 = pg.layers.find(10, 10)["color"], pg.layers.find(11, 11)["color"]
    assert c10 != c11, "同色系：分得出來"
    FLP.group_color(pg, "g:電極", "#22aa55", same=True)
    assert pg.layers.find(10, 10)["color"] == pg.layers.find(11, 11)["color"] == "#22aa55"
    assert FLP.save_preset(pg, "selftest 預設") == "selftest 預設"
    FLP.set_style(pg, ["10/10"], color="#000000", pattern="none")
    assert FLP.apply_preset(pg, "selftest 預設") >= 2
    assert pg.layers.find(10, 10)["color"] == "#22aa55" and pg.layers.find(10, 10).get("pattern") != "none"
    assert FLP.delete_preset(pg, "selftest 預設") and "selftest 預設" not in FLP.presets(app)
    assert "◫ 樣式預設 ▾" in _btn_labels(ld)
    ld.done()
    # 樣式恢復（後面的檢查、截圖照預設的樣子）
    for k_ in ("color_custom", "pattern", "width", "line", "alpha", "group", "fill_color"):
        for e_ in pg.layers.entries:
            e_.pop(k_, None)
    from .layout.layers import color_of
    for e_ in pg.layers.entries:
        e_["color"] = color_of(e_)
    pg.layers.reset_order()
    pg.layers_changed()
    # ---- 文字字型：方塊字（都是長方形）、標楷體（中文不是小框）
    o = (float(pg.d["wafer"]["w"]) * 0.5, float(pg.d["wafer"]["h"]) * 0.5)
    dlg = FX.open_text_dialog(pg)
    assert dlg.font_var.get() == TF.DEFAULT_FONT or dlg.font_var.get(), "字型預設標楷體"
    dlg.vars["text"].set("Ab1")
    dlg.vars["h"].set("7")
    dlg.vars["x"].set(f"{o[0]:.3f}")
    dlg.vars["y"].set(f"{o[1]:.3f}")
    dlg.font_var.set(TF.font_label(TF.BLOCK))
    dlg.update_preview()
    assert pg._text_ghost and all(len(q) == 4 for q in pg._text_ghost), "方塊字都是長方形"
    dlg.font_var.set(TF.DEFAULT_FONT)
    dlg.vars["text"].set("樣品")
    t0_ = time.perf_counter()
    dlg.update_preview()
    if any(TF.font_found(k_) for k_ in TF.KAI + TF.CJK):
        assert "小框" not in dlg.info.cget("text") and pg._text_ghost, "標楷體：中文畫得出來"
    else:
        assert pg._text_ghost, "這台電腦沒有中文字型：畫成小框，不會不見"
    assert time.perf_counter() - t0_ < 3.0
    _audit_window(dlg, "Flake：加文字（字型）", root)
    n_t = len(pg.d["texts"])
    tt = dlg.ok()
    assert len(pg.d["texts"]) == n_t + 1 and tt.get("font") == TF.DEFAULT_FONT
    dlg.close()
    cv.redraw()
    pg.undo()
    assert len(pg.d["texts"]) == n_t
    # ---- 參數化形狀：圓環記住參數、右邊改外半徑就重新產生、存成樣板
    sd = pg.open_shape_dialog()
    sd.kind.set("donut")
    sd._kind_changed()
    for k_, v_ in (("dcx", o[0]), ("dcy", o[1] + 60), ("dro", 8), ("dri", 3), ("dn", 48)):
        sd.vars[k_].set(str(v_))
    g = sd.add()
    assert g and g.get("param", {}).get("kind") == "donut"
    sd.close()
    pg.sel, pg.gs.items = ("free", g["id"]), []
    pg.fill_props()
    _upd(root)
    assert pg._param_vars and "✓ 套用參數" in _btn_labels(pg.prop_host)
    _LAYOUT_EXTRA.extend(_layout_audit(pg.prop_host, "Flake 參數化形狀的屬性欄"))
    a0 = abs(geom.area(g["pts"]))
    pg._param_vars["dro"].set("10")
    assert pg._param_apply() is True
    g2 = next(x for x in pg.d["free"] if x["id"] == g["id"])
    assert abs(geom.area(g2["pts"])) > a0 * 1.3 and g2["param"]["v"]["dro"] == "10"
    tpl = FS.save_template(app, "selftest 圓環", FS.param_sync(g2))
    assert tpl["v"]["dcx"] == "" and any(x["name"] == "selftest 圓環" for x in FS.shape_templates(app))
    pump(lambda: False, 0.1)
    sd = pg.open_shape_dialog()
    assert sd.use_template("selftest 圓環") and sd.kind.get() == "donut" and sd.vars["dro"].get() == "10"
    sd.close()
    pg.undo()
    pg.undo()
    FS.shape_templates(app)[:] = [x for x in FS.shape_templates(app) if x["name"] != "selftest 圓環"]
    # ---- 路徑端點
    cl = [[o[0] - 20, o[1] - 80], [o[0] + 20, o[1] - 80]]
    gp = pg.add_shape(FS.path_polygon(cl, 2.0), kind="path", layer=[11, 11, "LC"], ask=False,
                      extra={"path": {"pts": cl, "w": 2.0}})
    pg.sel, pg.gs.items = ("free", gp["id"]), []
    pg.fill_props()
    _upd(root)
    a_flat = abs(geom.area(gp["pts"]))
    pg._path_ends_cb.set("圓頭")
    pg._path_set_ends()
    gp2 = next(x for x in pg.d["free"] if x["id"] == gp["id"])
    assert gp2["path"].get("ends") == "round" and abs(geom.area(gp2["pts"])) > a_flat + 2.5
    pg.undo()
    pg.undo()
    pg.sel, pg.gs.items = None, []
    pg.fill_props()
    # ---- 其他頁的按鈕列也照功能分組（小標題）
    heads = set()
    for k_ in ("PPMS", "Samples", "AFM"):
        if k_ not in app.pages:
            continue
        for fr_ in app.pages[k_].frames():
            heads |= {w._head_text for w in _tp.walk(fr_) if getattr(w, "_wrap_head", False)}
            heads |= {h for w in _tp.walk(fr_) for h in (getattr(w, "_heads", None) or {}).values()}      # v0.112：畫在畫布上的（GroupFlow）
    for h_ in ("送到", "匯出"):                    # v0.70：樣品頁的小標題拿掉了（少畫幾個元件、按鈕排成一排工具列）
        assert h_ in heads, (h_, heads)
    # v0.64：量測頁的「結果」「重做」改成兩個選單按鈕（存圖 / 匯出結果 / 寫到樣品；重現 / 整批），按鈕本身不排出來但找得到
    mp = app.pages.get("PPMS")
    if mp is not None:
        app.segment.select("PPMS")
        _upd(root)
        m_ = mp.group_menu("res", popup=False)
        assert [m_.entrycget(i, "label") for i in range(m_.index("end") + 1)] == ["存圖", "匯出結果", "▣ 圖卡…", "⊤ 寫到樣品"]
        m2_ = mp.group_menu("redo", popup=False)
        assert m2_.entrycget(0, "label") == "↻ 重現…" and m2_.index("end") == 1
        assert mp._p_bf.box_of(mp.res_menu_btn) and not mp.save_btn.winfo_ismapped()
        assert _tp.find_button(mp.mid, "匯出結果") is not None and mp.save_btn._flash_proxy is mp.res_menu_btn
        m_.destroy()
        m2_.destroy()
    # AFM 結果下面的「送到」「匯出」：小標題和後面那顆按鈕在同一行（v0.112 起畫在一張畫布上，本來就沒有收起整組的功能）
    ap_ = app.pages.get("AFM")
    if ap_ is not None:
        app.segment.select("AFM")
        _upd(root)
        row_ = ap_._out_row
        heads_ = {h: b for b, h in row_._heads.items()}
        assert list(heads_) == ["送到", "匯出"] and len(row_.items) == 7, (list(heads_), len(row_.items))
        for h, b in heads_.items():
            bx = row_.box_of(b)
            tx = [row_.bbox(i_) for i_ in row_.find_all() if row_.type(i_) == "text" and row_.itemcget(i_, "text") == h]
            assert tx and bx[1] <= (tx[0][1] + tx[0][3]) / 2 <= bx[3] and tx[0][2] <= bx[0] + 1, (h, tx, bx)
        app.segment.select("Flake")
        _upd(root)
    return "v0.41：工具列分頁、常用、圖層面板、字型、參數化形狀、路徑端點"


def _gui_v0420(app, root, pump, pg):
    """v0.42：變數與公式、參數化元件、更多形狀、打相對座標、對稱畫、偏移、漸變陣列。"""
    import numpy as np
    from .gui import flake_draw as FD
    from .gui import flake_vars as FV
    from .layout import geom
    pg.set_new_layer((11, 11))
    pg.set_grid(0)
    cx, cy = (float(pg.d["wafer"]["w"]) * 0.5, float(pg.d["wafer"]["h"]) * 0.5 + 300)
    n_free0 = len(pg.d["free"])
    vars0 = dict(pg.d.get("vars") or {})
    # ---- 變數
    pg.set_vars({"W": "2", "gap": "W/2"})
    assert pg.var_values() == {"W": 2.0, "gap": 1.0} and pg.num("W*3") == 6.0
    # ---- 參數化元件：Hall bar（一塊）、TLM（好幾塊、一組）；欄位用公式
    sd = pg.open_shape_dialog()
    sd.kind.set("pc_hallbar")
    sd._kind_changed()
    for f_, v_ in (("L", "10*W"), ("W", "W*2"), ("x", f"{cx}"), ("y", f"{cy}")):
        sd.vars[f"pc_hallbar.{f_}"].set(v_)
    ps = sd.polys()
    assert ps and len(ps) == 1, "Hall bar 一塊"
    _audit_window(sd, "Flake：打座標加形狀（參數化元件）", root)
    hb = sd.add()
    assert hb["param"]["kind"] == "pc_hallbar" and hb["param"]["v"]["L"] == "10*W"
    a_hb = abs(geom.area(hb["pts"]))
    sd.kind.set("pc_tlm")
    sd._kind_changed()
    for f_, v_ in (("n", "5"), ("x", f"{cx + 80}"), ("y", f"{cy}")):
        sd.vars[f"pc_tlm.{f_}"].set(v_)
    grp = sd.add()
    assert isinstance(grp, list) and len(grp) == 5 and len({g["param"]["pid"] for g in grp}) == 1
    sd.kind.set("regpoly")
    sd._kind_changed()
    sd.vars["regpoly.pcx"].set(f"{cx - 80}")
    sd.vars["regpoly.pcy"].set(f"{cy}")
    sd.vars["regpoly.pr"].set("gap*5")
    rp = sd.add()
    assert len(rp["pts"]) == 6
    sd.close()
    # 點 TLM 其中一塊：右邊改「幾個 contact」→ 整組重新產生
    pg.sel, pg.gs.items = ("free", grp[2]["id"]), []
    pg.fill_props()
    _upd(root)
    assert pg._param_vars and "n" in pg._param_vars
    _LAYOUT_EXTRA.extend(_layout_audit(pg.prop_host, "Flake 參數化元件的屬性欄"))
    pg._param_vars["n"].set("7")
    assert pg._param_apply() is True
    pid = grp[0]["param"]["pid"]
    assert sum(1 for g in pg.d["free"] if (g.get("param") or {}).get("pid") == pid) == 7, "改成 7 個 contact"
    # 改變數 → 用到 W 的 Hall bar 跟著變
    pg.set_vars({"W": "3", "gap": "W/2"})
    hb2 = next(g for g in pg.d["free"] if g["id"] == hb["id"])
    assert abs(geom.area(hb2["pts"])) > a_hb * 1.2, "W 變大，Hall bar 跟著變大"
    rp2 = next(g for g in pg.d["free"] if g["id"] == rp["id"])
    assert abs(max(np.hypot(*(np.asarray(rp2["pts"]) - [cx - 80, cy]).T)) - 7.5) < 1e-2, "gap*5 = 7.5"
    # ---- 變數小視窗
    vd = FV.open_vars(pg)
    _upd(root)
    _audit_window(vd, "Flake：變數", root)
    assert vd.save_var("L0", "W*10") and vd.tree.exists("L0")
    assert not vd.save_var("1bad", "2")
    assert vd.apply() is not None and pg.var_values()["L0"] == 30.0
    vd.destroy()
    # ---- 打下一點：路徑
    pg.start_mode("path")
    assert FD.type_point(pg, f"{cx}, {cy - 100}") is not None
    FD.type_point(pg, "@20, 0")
    FD.type_point(pg, "@10<90")
    assert len(pg.path_pts) == 3 and abs(pg.path_pts[2][1] - (cy - 90)) < 1e-6
    assert FD.type_point(pg, "亂打") is None and len(pg.path_pts) == 3
    gp = FD.finish_typed(pg)
    assert gp and len(gp["path"]["pts"]) == 3
    pg.cancel_mode()
    # ---- 偏移：路徑兩邊各一條
    pg.sel, pg.gs.items = ("free", gp["id"]), []
    od = FD.open_offset(pg)
    _upd(root)
    _audit_window(od.win, "Flake：偏移", root)
    od.v_d.set("3")
    od.v_n.set("1")
    made = od.apply()
    assert len(made) == 2 and all(g.get("path") for g in made)
    od.close()
    pg.undo()
    # ---- 對稱畫：矩形左右對稱
    pg.st["sym"], pg.st["sym_c"] = "x", [cx, cy]
    pg.start_mode("rect")
    n1 = len(pg.d["free"])
    pg.rect.p0, pg.rect.p1 = (cx + 10, cy - 200), (cx + 20, cy - 190)
    pg.rect.finish()
    assert len(pg.d["free"]) == n1 + 2, "對稱：多一份"
    mir = pg.d["free"][-1]
    assert abs(min(q[0] for q in mir["pts"]) - (cx - 20)) < 1e-6
    pg.cancel_mode()
    pg.undo()
    pg.st["sym"] = "off"
    pg.st.pop("sym_c", None)
    # ---- 漸變陣列：每個加寬 1 µm
    r0 = pg.add_shape(geom.rect(cx, cy - 300, 2, 10), kind="rect", layer=[11, 11, "LC"], ask=False)
    pg.sel, pg.gs.items = None, [("free", r0["id"])]
    dlg = pg.gs.start_array()
    dlg.vars["n1"].set("3")
    dlg.vars["n2"].set("1")
    dlg.vars["s1"].set("5")
    dlg.vars["dw"].set("1")
    dlg.update_preview()
    assert dlg.apply()
    ws = sorted(round(float(np.ptp(np.asarray(g["pts"])[:, 0])), 3) for g in pg.d["free"][-2:])
    assert ws == [3.0, 4.0], ws
    pg.undo()
    pg.undo()
    # ---- 收尾：拿掉這裡加的、變數放回去
    while len(pg.d["free"]) > n_free0 and pg.undo_stack:
        pg.undo()
    pg.d["vars"] = vars0
    pg._vv_cache = None
    pg.sel, pg.gs.items = None, []
    pg.fill_props()
    return "v0.42：變數、參數化元件、打座標、對稱、偏移、漸變陣列"


def _gui_v0430(app, root, pump, pg, tmp):
    """v0.43：編輯與曲線、二維材料、規則、檢視與互通、區塊與匯出。"""
    import copy as _cp

    import numpy as np
    from .gui import flake_draw as FD
    from .gui import flake_extra as FX
    from .gui import flake_more as FM
    from .gui import tips as _tp
    from .layout import geom
    from .layout import project as P
    for b_ in ("⊟ 剖面", "◈ 3D", "◫ 第二個視窗", "∿ 曲線", "⇱ 匯入 SVG / PNG…", "⊙ 全部顯示", "⌘ 改快捷鍵…", "⌕ 規則…",
               "⇩ 匯出圖（PDF / SVG）…", "⇄ 比較…", "⌨ 腳本…", "⇱ 從別的設計匯入…"):
        assert _tp.find_button(pg.frame, b_) is not None, b_
    pg.set_new_layer((11, 11))
    pg.set_grid(0)
    LC = [11, 11, "LC"]
    W_, H_ = float(pg.d["wafer"]["w"]), float(pg.d["wafer"]["h"])
    cx, cy = W_ * 0.5 + 400, H_ * 0.5 - 400
    n_undo0 = len(pg.undo_stack)
    # ---- 鎖定 / 隱藏 / 群組 / 選取過濾 / 倒角
    r1 = pg.add_shape(geom.rect(cx, cy, 10, 10), kind="rect", layer=LC, ask=False)
    r2 = pg.add_shape(geom.rect(cx + 30, cy, 10, 10), kind="rect", layer=LC, ask=False)
    assert pg._hit_object(cx, cy) == ("free", r1["id"])
    FM.set_flag(pg, {r1["id"]}, "locked", True)
    assert pg._hit_object(cx, cy) is None, "鎖住點不到"
    assert FM.show_all_hidden(pg) == 1 and pg._hit_object(cx, cy) == ("free", r1["id"])
    FM.set_flag(pg, {r1["id"]}, "hidden", True)
    pg.canvas.redraw()
    FM.show_all_hidden(pg)
    assert FM.group(pg, {r1["id"], r2["id"]})
    assert set(FM.group_members(pg, r1["id"])) == {r1["id"], r2["id"]}
    pg.sel, pg.gs.items = None, [("free", r1["id"]), ("free", r2["id"])]
    pg.fill_props()
    _upd(root)
    labs = _btn_labels(pg.prop_host)
    assert "解散群組" in labs and "◣ 倒角…" in labs
    _LAYOUT_EXTRA.extend(_layout_audit(pg.prop_host, "Flake 框選（v0.43 鎖定 / 群組）"))
    assert FM.ungroup(pg, {r1["id"]}) == 2
    dx_, dy_, gd_ = FM.smart_snap(pg, geom.bbox(r2["pts"]), -30 + 0.05, 0.0)       # 靠近 r1 的位置 → 吸過去
    assert gd_ and abs(dx_ + 30) < 1e-6, (dx_, gd_)
    pg._sel_filter_picked("text")
    assert pg._hit_object(cx, cy) is None, "只選文字：點不到矩形"
    pg._sel_filter_picked("all")
    assert pg.chamfer_selected([r1["id"]], 1.0) == 1
    assert len(next(g for g in pg.d["free"] if g["id"] == r1["id"])["pts"]) == 8
    # ---- 路徑：延伸到邊、等電阻、曲線、角度限制
    cl = [[cx - 30, cy + 2], [cx - 10, cy + 2]]
    p1 = pg.add_shape(FS_path(cl, 1.0), kind="path", layer=LC, ask=False, extra={"path": {"pts": cl, "w": 1.0}})
    assert FM.extend_path(pg, p1["id"], "end") == 1
    end = next(g for g in pg.d["free"] if g["id"] == p1["id"])["path"]["pts"][-1]
    assert abs(end[0] - (cx - 5)) < 1e-3, end
    cl2 = [[cx - 30, cy + 20], [cx + 30, cy + 20]]
    p2 = pg.add_shape(FS_path(cl2, 1.0), kind="path", layer=LC, ask=False, extra={"path": {"pts": cl2, "w": 1.0}})
    out = FM.equal_resistance(pg, {p1["id"], p2["id"]})
    assert len(out) == 2
    pg.st["curve_kind"] = "arc"
    pg.start_mode("path", "curve")
    assert pg.ribbon.active == "draw"
    for t_ in (f"{cx}, {cy + 50}", "@10, 10", "@10, -10"):
        FD.type_point(pg, t_)
    gc = FD.finish_typed(pg)
    assert gc and gc["path"].get("curve", {}).get("kind") == "arc" and len(gc["path"]["pts"]) > 5
    pg.cancel_mode()
    pg.st["curve_kind"] = "spline"
    pg.st["angle_lock"] = "45"
    q = FM.lock_angle(pg, [(0.0, 0.0)], 10.0, 3.0)
    assert abs(q[1]) < 1e-9 or abs(abs(q[0]) - abs(q[1])) < 1e-9
    pg.st["angle_lock"] = "any"
    # ---- 二維材料：Hall bar、沿外框
    f = next((x for x in pg.d["flakes"] if x.get("role") == "target"), None)
    if f is not None:
        hb = FM.add_hallbar_for(pg, f["id"], layer=LC)
        assert hb and hb[0]["param"]["kind"] == "pc_hallbar"
        ol = FM.outline_of(pg, f["id"], 1.0, layer=LC)
        assert ol and abs(geom.area(ol["pts"])) > abs(geom.area(f["pts"]))
        pg.sel, pg.gs.items = ("flake", f["id"]), []
        pg.fill_props()
        _upd(root)
        assert "▦ 建議 Hall bar" in _btn_labels(pg.prop_host)
    # ---- 規則、即時檢查、寫場、極座標
    rd = FM.RulesDialog(pg)
    _upd(root)
    _audit_window(rd, "Flake：設計規則", root)
    assert rd.save_rule("11/11", "0.5", "0.5") and "11/11" in FM.rules(pg)
    assert rd.save_set("selftest 規則") and rd.load_set("selftest 規則")
    rd.live_var.set(True)
    rd.toggle_live()
    pg._live_issues = None
    FM._live_run(pg)
    pump(lambda: pg._live_issues is not None, 20)
    assert pg._live_issues is not None, "即時檢查有跑完"
    pg.canvas.redraw()
    rd.live_var.set(False)
    rd.toggle_live()
    FM.rules(pg).pop("11/11", None)
    rd.destroy()
    pg._field_picked("500")
    pg.canvas.redraw()
    assert isinstance(FM.field_crossings(pg), list)
    pg._field_picked("0")
    pg.set_grid(5)
    pg._grid_kind_picked("polar")
    pg.canvas.redraw()
    gx, gy = pg.grid_xy(cx + 7, cy + 2)
    pg._grid_kind_picked("square")
    pg.set_grid(0)
    # ---- 剖面、3D、第二個視窗、照片亮度
    w_, data = FM.show_section(pg, (cx - 40, cy), (cx + 40, cy))
    _upd(root)
    assert data, "剖面有碰到形狀"
    w_.destroy()
    w3, n3 = FM.show_3d(pg)
    _upd(root)
    w3.destroy()
    v2 = FM.open_second_view(pg)
    pump(lambda: v2.winfo_ismapped(), 2.0)                  # v0.62：畫面好了就往下（原本固定等 0.4 秒）
    _upd(root)
    v2.destroy()
    if pg.photo() is not None:
        pg._set_bc(1.4, 1.3)
        pg.canvas.redraw()
        pg._set_bc(1.0, 1.0)
    # ---- 匯入 SVG、匯出圖、比較、從別的設計匯入
    svg = '<svg xmlns="http://www.w3.org/2000/svg"><rect x="0" y="0" width="10" height="4"/><circle cx="20" cy="2" r="2"/></svg>'
    made = FM.place_imported(pg, FM.svg_paths(svg), 30, center=(cx, cy - 60), layer=LC)
    assert len(made) == 2
    pdf = os.path.join(tmp, "selftest_design.pdf")
    FM.export_figure(pg, pdf)
    assert os.path.getsize(pdf) > 500
    other = _cp.deepcopy(pg.d)
    other["free"] = [g for g in other["free"] if g["id"] != made[0]["id"]]
    res = FM.compare_design(pg, other)
    assert res["added"], "這份多的要找得到"
    pg.canvas.redraw()
    pg._compare = None
    # ---- 腳本、巨集、快捷鍵
    n, msg = FM.run_script(pg, f"rect({cx}, {cy - 90}, 2, 2, layer=(11, 11))\nprint('ok')")
    assert n == 1 and "ok" in msg, msg
    n2, msg2 = FM.run_script(pg, "import os")
    assert n2 == 0 and msg2.startswith("✗"), "腳本不能 import"
    sdlg = FM.open_script(pg)
    _upd(root)
    _audit_window(sdlg, "Flake：腳本與巨集", root)
    sdlg.toggle_rec()
    pg.add_shape(geom.rect(cx, cy - 120, 3, 3), kind="rect", layer=LC, ask=False)
    sdlg.toggle_rec()
    assert "poly(" in sdlg.code()
    sdlg.destroy()
    assert FM.set_key(pg, "rect", "k") is None and FM.key_map(pg)["rect"] == "k"
    assert FM.set_key(pg, "path", "k"), "重複的快捷鍵要提醒"
    kd = FM.KeysEditDialog(pg)
    _upd(root)
    _audit_window(kd, "Flake：改快捷鍵", root)
    kd.reset()
    kd.destroy()
    assert FM.key_map(pg)["rect"] == "b"
    # ---- 區塊：巢狀、陣列、文字標籤、匯出保留區塊
    a1 = pg.add_shape(geom.rect(cx, cy + 100, 4, 4), kind="rect", layer=LC, ask=False)
    c1 = FX.make_cell(pg, "ST_PAD", [("free", a1["id"])])
    i1 = pg.d["insts"][-1]
    c2 = FX.make_cell(pg, "ST_PAIR", [("inst", i1["id"])])
    assert c2 and c2["insts"] and any(k > 0 for c_, k in P.cell_tree(pg.d) if c_["id"] == c1["id"])
    top = pg.d["insts"][-1]
    top.update(cols=3, rows=2, dx=10, dy=10)
    assert len(P.inst_parts(pg.d, top)) == 6
    cd = FX.open_cell_dialog(pg)
    _upd(root)
    _audit_window(cd, "Flake：區塊表（v0.43）", root)
    assert "✺ 全部拆開" in _btn_labels(cd)
    FX.add_text(pg, "PAD-A", cx, cy + 140, h=5, layer=[63, 0, ""], label=True)
    assert not [s_ for s_ in P.text_shapes(pg.d) if s_.meta.get("id") == pg.d["texts"][-1]["id"]]
    pg.canvas.redraw()
    res = P.export(pg.d, tmp, "selftest_v0430", pg.tpl, csv_out=False,
                   opts={"keep_cells": True, "layer_map": {"11/11": "5/0"}, "dbu": 0.001})
    from .layout import gds as _G
    info = _G.read_cells(res["gds"])
    assert "ST_PAD" in info["cells"] and "ST_PAIR" in info["cells"]
    cd.flatten_all()
    assert not pg.d.get("insts")
    cd.destroy()
    dpath = os.path.join(tmp, "selftest_other" + P.EXT)
    P.save(other, dpath)
    assert FM.import_design(pg, dpath) > 0
    # ---- 厚度：自己填的 > AFM（照材料）> 圖層表
    f = next((x for x in pg.d["flakes"] if x.get("role") == "target"), None)   # 復原過：拿現在的那一份
    if f is not None:
        real_afm = FM.afm_thickness
        try:
            FM.afm_thickness = lambda pg_: {FM.flake_material(pg_, f).lower() or "graphene": 3.5}
            t_, src_ = FM.flake_thick(pg, {k: v for k, v in f.items() if k != "thick_nm"})
            assert src_ == "AFM" and abs(t_ - 3.5) < 1e-9, (t_, src_)
        finally:
            FM.afm_thickness = real_afm
        f["thick_nm"] = 12.0
        assert FM.flake_thick(pg, f) == (12.0, "自己填的")
        assert any(abs(it[2] - 12.0) < 1e-9 for it in FM.stack_items(pg))
        pg.sel, pg.gs.items = ("flake", f["id"]), []
        pg.fill_props()
        _upd(root)
        assert pg._flake_thick_var.get() == "12"
        _LAYOUT_EXTRA.extend(_layout_audit(pg.prop_host, "Flake flake 屬性（厚度）"))
        f.pop("thick_nm", None)
    # ---- 即時檢查：右邊列出問題，點一下跳過去
    thin = pg.add_shape(geom.rect(cx - 200, cy, 0.4, 20), kind="rect", layer=LC, ask=False)
    FM.rules(pg)["11/11"] = {"w": 1.0, "s": 1.0}
    pg.st["live_drc"] = True
    pg._live_issues = None
    FM._live_run(pg)
    pump(lambda: pg._live_issues is not None, 20)
    _upd(root)
    assert pg.live_box.winfo_ismapped() and pg.live_tree.get_children(), "有問題就列在右邊"
    _LAYOUT_EXTRA.extend(_layout_audit(pg.live_box, "Flake 即時檢查的問題清單"))
    k0 = next(k for k in pg.live_tree.get_children() if "線寬" in str(pg.live_tree.set(k, "msg")))
    at_ = pg._live_issues[int(k0)]["at"]

    def jumped():
        vb_ = pg.canvas.view_box()
        # 放大到 ±15 µm：短的那一邊 ≈ 30 µm（畫布很扁時長的那一邊會超過 100，雲端 340×97 遇過）
        return vb_[0] <= at_[0] <= vb_[2] and vb_[1] <= at_[1] <= vb_[3] and min(vb_[2] - vb_[0], vb_[3] - vb_[1]) < 100
    pg.live_tree.selection_set(k0)
    _upd(root)
    if not jumped():                     # 雲端偶爾：選取的事件晚一點才到、或畫布還沒有大小（fit 排到之後）→ 等一下
        pump(jumped, 2.0)
    if not jumped():                     # 再送一次「選了」的事件（測的還是同一個處理函式）
        pg.live_tree.event_generate("<<TreeviewSelect>>")
        _upd(root)
        pump(jumped, 2.0)
    assert jumped(), ("點一下跳到那裡", pg.canvas.view_box(), at_, pg.canvas.size(), pg.canvas._pending_fit,
                      pg.live_tree.selection())
    pg.st["live_drc"] = False
    FM.rules(pg).pop("11/11", None)
    FM.fill_issue_list(pg)
    _upd(root)
    assert not pg.live_box.winfo_ismapped()
    pg._issue_mark = None
    # ---- 腳本：對選的每一個（contact 一個一個）；巨集綁數字鍵、在游標位置跑
    arr = next((a for a in pg.d.get("arrays", []) if E_contacts(a)), None)
    if arr is not None:
        nc = len(E_contacts(arr))
        pg.sel, pg.gs.items = None, [("array", arr["id"])]
        n_, msg_ = FM.run_script(pg, FM.EXAMPLES["每個 contact 加一個 pad"], each=True)
        assert n_ == 2 * nc, (n_, nc, msg_)
        pg.undo()
    pg.sel, pg.gs.items = None, []
    n_, msg_ = FM.run_script(pg, "rect(0, 0, 1, 1)", each=True)
    assert n_ == 0 and msg_.startswith("✗"), "沒選東西要說"
    app.state.setdefault("scripts", {})["selftest 巨集"] = "rect(CURSOR[0], CURSOR[1], 2, 2, layer=(11, 11))"
    assert FM.set_macro_key(pg, "7", "selftest 巨集") is None and FM.macro_keys(app)["7"] == "selftest 巨集"
    assert "<KeyPress-7>" in pg._bound_keys
    assert FM.run_macro(pg, "selftest 巨集", at=(cx + 300, cy + 300)) == 1
    cm = geom.centroid(np.asarray(pg.d["free"][-1]["pts"], float))
    assert abs(cm[0] - (cx + 300)) < 1e-6 and abs(cm[1] - (cy + 300)) < 1e-6, "在游標的位置"
    assert FM.set_macro_key(pg, "x", "selftest 巨集"), "只能 1–9"
    FM.set_macro_key(pg, "", "selftest 巨集")
    assert "7" not in FM.macro_keys(app)
    app.state["scripts"].pop("selftest 巨集", None)
    code_ = FM.record_stop(pg) if getattr(pg, "_rec", None) else ""
    # ---- 收尾：全部復原
    while len(pg.undo_stack) > n_undo0:
        pg.undo()
    pg.sel, pg.gs.items = None, []
    pg.fill_props()
    return "v0.43：編輯、曲線、二維材料、規則、檢視、互通、區塊、AFM 厚度、問題清單、對選的執行、巨集快捷鍵"


def E_contacts(a):
    from .layout import electrodes as _E
    return _E.contact_polys(a)


def FS_path(cl, w):
    from .gui import flake_shapes as FS
    return FS.path_polygon(cl, w)


def _btn_labels(container):
    from .gui import tips
    return [tips.label_of(w).strip() for w in tips.walk(container) if w.winfo_class() in ("TButton", "Button")]


def _gui_flake_buttons(app, root, pump, pg, tmp):
    """v0.36：Flake 頁每個按鈕都實際按一次（每一步的面板、工具列、右邊屬性欄：選 contact / flake / 引線 / 框選時）。
    按完把設計檔放回去，下一個按鈕從一樣的狀態開始。v0.33「✏ 描多邊形」一按就出錯這種問題，發佈前就會被抓到。"""
    import copy
    from .gui import tips
    saved_d, saved_path, saved_dirty = copy.deepcopy(pg.d), pg.path, pg.dirty
    tpl_path = pg.d["template"].get("path")

    def restore():
        if app.current is not pg:
            app.segment.select("Flake")
            _upd(root)
        pg.cancel_mode()
        pg.gs.reset()
        if not pg.left_shown():                              # v0.40：「◧ 步驟欄」按過：打開回來
            pg.toggle_left(True)
        pg._edit_ghost = None
        for nm in ("preview", "_find_dlg", "_map_dlg", "_edit_dlg", "_bool_dlg", "_keys_dlg"):
            w = getattr(pg, nm, None)
            try:
                if w is not None and w.winfo_exists():
                    w.destroy()
            except Exception:                            # noqa: BLE001
                pass
        try:
            same = pg.d == saved_d and pg.path == saved_path
        except Exception:                                # noqa: BLE001  numpy 陣列比不了：當成改過
            same = False
        if not same:
            pg.d = copy.deepcopy(saved_d)
            pg.path = saved_path
            if tpl_path and (pg.tpl is None or pg.tpl.path != tpl_path):
                pg.load_template(tpl_path, quiet=True, keep=True)
            pg.undo_stack.clear()
            pg.redo_stack.clear()
            pg.refresh_all(keep_view=True)
        pg.dirty = saved_dirty

    def wait():
        return getattr(pg, "_route_job", None) is None and not getattr(pg, "_loading", None)

    skip = ("帶我", "收更新", "KLayout")           # 導覽（帶我走一次、帶我對位）另外測；KLayout 會真的開外部程式
    common = []
    in_panels = set()
    for f in pg.panels:
        in_panels |= {str(w) for w in tips.walk(f)}
    host = str(pg.prop_host)

    def outside(w):
        return str(w) not in in_panels and not str(w).startswith(host)
    pressed = []
    # 工具列、左邊共用的按鈕
    pg.show_step(0)
    _upd(root)
    common = [w for w in tips.walk(pg.frame) if w.winfo_class() in ("TButton", "Button") and outside(w)]
    BTN = ("TButton", "Button", "TCheckbutton", "Checkbutton")        # v0.44：勾選框也按（按兩次 = 放回去）
    pressed += _sweep_buttons(app, root, pump, "Flake 工具列", lambda: [w for w in tips.walk(pg.frame)
                              if w.winfo_class() in BTN and outside(w)],
                              after=restore, skip=skip, wait=wait, dialogs=True)
    # 每一步的面板
    for k, f in enumerate(pg.panels):
        def find(f=f):
            return [w for w in tips.walk(f) if w.winfo_class() in BTN]

        def after(k=k):
            restore()
            if pg.step != k:
                pg.show_step(k)
        pg.show_step(k)
        _upd(root)
        pressed += _sweep_buttons(app, root, pump, f"Flake 第 {k + 1} 步", find, after=after, skip=skip, wait=wait,
                                  dialogs=True)
    # 右邊的屬性欄：選不同東西時的按鈕
    a = pg.d["arrays"][0] if pg.d["arrays"] else None
    fl = next((x for x in pg.d["flakes"] if x.get("role") == "target"), None)
    key = next(iter(pg.d["leads"]), None)
    sels = [("array", a["id"]) if a else None, ("flake", fl["id"]) if fl else None, ("lead", key) if key else None]
    sels += [("text", pg.d["texts"][0]["id"]) if pg.d.get("texts") else None,              # v0.38
             ("inst", pg.d["insts"][0]["id"]) if pg.d.get("insts") else None]
    frees = [("free", g["id"]) for g in pg.d["free"] if g["layer"][:2] == [11, 11]][:2]
    tm = pg.gs.tpl_items()
    group = [("tpl", i) for i in list(tm)[:3]]
    if pg.d["photos"]:
        group.append(("photo", pg.d["photos"][0]["id"]))
    for sel in sels + ["group"] + (["frees"] if len(frees) == 2 else []):
        if sel is None:
            continue

        def select(sel=sel):
            if sel in ("group", "frees"):              # frees：同一層兩個形狀（布林運算、存成區塊的按鈕）
                pg.sel = None
                pg.gs.items = list(group if sel == "group" else frees)
            else:
                pg.sel = sel
                pg.gs.items = []
            pg.fill_props()

        def after(select=select):
            restore()
            select()
        pg.show_step(0 if sel == "group" else 3)
        select()
        _upd(root)
        pressed += _sweep_buttons(app, root, pump, f"Flake 屬性欄（{sel if isinstance(sel, str) else sel[0]}）",
                                  lambda: [w for w in tips.walk(pg.prop_host) if w.winfo_class() in BTN],
                                  after=after, skip=skip, wait=wait, dialogs=True)
    restore()
    pg.sel = None
    pg.gs.items = []
    pg.fill_props()
    assert len(pressed) >= 40, f"Flake 頁只按到 {len(pressed)} 個按鈕：{pressed}"
    # v0.44：按下去最久的（主執行緒停住 = 卡）
    fl = [x for x in _SWEEP_TIMES if x[0].startswith("Flake") or "Dialog" in x[0] or "｜" in x[0]]
    slow = sorted(fl, key=lambda x: -x[2])[:15]
    print(f"  ⏱ Flake 按了 {len(fl)} 下；最久的：" + "；".join(f"{lab}（{where}）{ms:.0f} ms" for where, lab, ms in slow),
          flush=True)
    return pressed


def _gui_flake_stability(app, root, pump, pg, tmp):
    """v0.12：沒存檔的設計自動暫存 → 下次開啟問要不要復原；照片記憶體上限；背景讀照片。"""
    import numpy as np
    from PIL import Image
    from .core import autosave
    from .gui import flake_page as FP
    from .layout import project as P
    assert not pg.dirty and autosave.read("flake") is None, "存檔之後暫存要刪掉"
    n_fl = len(pg.d["flakes"])
    pg.changed(redraw=False)
    assert pg._as_job is not None, "改了設計要排好自動暫存"
    assert pg._autosave(sync=True)
    rec = autosave.read("flake")
    assert rec and rec["meta"]["flakes"] == n_fl and len(rec["payload"]["flakes"]) == n_fl, rec and rec["meta"]
    # 「稍後再說」：暫存留著
    dlg = app.show_recover(autosave.pending())
    _audit_window(dlg, "復原沒存檔的工作", root)
    dlg.done("later")
    assert autosave.read("flake") is not None
    # 「復原」：設計回到暫存的內容、標成還沒存檔
    pg.d["flakes"] = pg.d["flakes"][:1]
    app.segment.select("PPMS")
    _upd(root)
    dlg = app.show_recover(autosave.pending())
    dlg.buttons[0].invoke()
    pump(lambda: False, 0.3)
    assert app.current is pg and len(pg.d["flakes"]) == n_fl and pg.dirty, (len(pg.d["flakes"]), pg.dirty)
    assert "●" in pg.name_lab.cget("text"), "復原的設計要標成還沒存檔"
    pg.save_design(quiet=True)
    assert autosave.read("flake") is None and not pg.dirty
    # 關程式時還沒存檔：直接寫一份暫存（不會擋著不讓關）
    pg.changed(redraw=False)
    pg.flush()
    assert autosave.read("flake") is not None and pg._as_job is None
    autosave.write("flake", rec["payload"], rec["meta"])
    dlg = app.show_recover(autosave.pending())
    dlg.done("no")
    assert autosave.read("flake") is None, "「刪除暫存」要刪掉"
    # 照片：一次加 5 張大照片（背景讀），原尺寸最多留 FULL_KEEP 張；其他已對位的畫縮小版
    big = []
    for k in range(5):
        fp = os.path.join(tmp, f"big{k}.png")
        Image.new("RGB", (3600, 2400), (40 + k * 30, 90, 160)).save(fp)
        big.append(fp)
    n0 = len(pg.d["photos"])
    i0 = pg.photo_i
    pg.add_photos(big)
    assert pump(lambda: len(pg.d["photos"]) == n0 + 5, 40), "背景讀的照片沒有加上來"
    assert len(pg._imgs) <= FP.FULL_KEEP, len(pg._imgs)
    ph_big = pg.d["photos"][n0]
    ph_big["affine"] = pg.d["photos"][0]["affine"]
    pg.photo_i = i0
    pg._sync_photos()
    r = next(r for r in pg.canvas.photos if r["id"] == ph_big["id"])
    assert max(r["img"].size) <= FP.DISPLAY_MAX and abs(r["scale"] - 1.2) < 0.01, (r["img"].size, r["scale"])
    want = P.photo_affine(ph_big)(np.array([[3600.0, 2400.0]]))
    got = r["aff"](np.array([[float(r["img"].width), float(r["img"].height)]]))
    assert np.allclose(want, got, atol=1e-6), (want, got)
    pg.canvas.redraw()
    _upd(root)
    pg.d["photos"] = pg.d["photos"][:n0]
    pg.photo_i = i0
    pg._fill_photos()
    pg._sync_photos()
    pg.save_design(quiet=True)


def pg_roles():
    from .gui.flake_page import FLAKE_ROLES
    return FLAKE_ROLES


def _gui_afm(app, root, pump):
    """v0.10 AFM：讀 Park TIFF → 校正 → profile / 台階、直方圖厚度 → 寫入樣品、送到蝕刻精靈、匯出。"""
    import numpy as np
    from .afm import io as AIO
    from .gui import afm_page as AP
    from .testdata import TRUTH, afm_flake
    tmp = TMP.mkdtemp(prefix="magic_afm_")
    p = afm_flake(os.path.join(tmp, "afm"))
    app.segment.select("AFM")
    _upd(root)
    pg = app.pages["AFM"]
    pg.set_folder(os.path.dirname(p), select=p)
    assert len(pg.tree.get_children()) == 2, "「只顯示高度」應該只列出 Z Height（Forward、Backward）"
    pg.only_h.set(False)
    pg.refresh_list(p)
    assert len(pg.tree.get_children()) == 3
    _upd(root)
    assert pg.img is not None and pg.img.channel == "Z Height", "沒有打開 AFM 檔"
    t, how = pg.thickness()
    assert t is not None and abs(t - TRUTH["afm_h"]) < 1.0, (t, how)
    assert "正反方向平均" in how and "pair" in pg.result, how
    st = pg.result["step"]
    assert st["ok"] and st["two_sided"] and st["method_used"] == "baseline", st.get("reason")
    # Ctrl + 滾輪：以滑鼠為中心放大 AFM 影像；重畫後還是放大的；縮回去就回到整張
    from matplotlib.backend_bases import MouseEvent
    ax = pg.ax_img
    cx, cy = pg.img.xreal * 0.3, pg.img.yreal * 0.6
    sx, sy = ax.transData.transform((cx, cy))
    def scroll(step, mods=("ctrl",)):
        ev = MouseEvent("scroll_event", pg.canvas, sx, sy, step=step, modifiers=set(mods))
        pg.canvas.callbacks.process("scroll_event", ev)
    w0 = abs(np.diff(ax.get_xlim())[0])
    scroll(1, ())                                            # 沒按 Ctrl：不縮放
    assert abs(abs(np.diff(ax.get_xlim())[0]) - w0) < 1e-9
    scroll(1)
    scroll(1)
    w1 = abs(np.diff(ax.get_xlim())[0])
    assert w1 < w0 * 0.7, (w0, w1)
    pg.draw_image()
    assert abs(abs(np.diff(pg.ax_img.get_xlim())[0]) - w1) < 1e-6, "重畫後放大不見了"
    for _ in range(4):
        scroll(-1)
    assert abs(abs(np.diff(pg.ax_img.get_xlim())[0]) - pg.img.xreal) < 1e-6 and pg._img_view is None
    assert "左右基板" in pg.res_small.cget("text") and "沿著線的傾斜" in pg.res_small.cget("text")
    # 拉線：拖端點、拖中間平移、方向鍵、打數字、水平 / 延長
    (c0, r0), (c1, r1) = pg.line
    def mev(c, r, ax=None):
        ax = ax or pg.ax_img
        x, y = c * pg.img.dx, r * pg.img.dy
        sx, sy = ax.transData.transform((x, y))
        return _MplEv(ax, x, y, sx, sy)
    pg._press_ev(mev(c1, r1))
    assert pg._grab == ("end", 1), pg._grab
    pg._move_ev(mev(c1 - 10, r1 + 4))
    pg._release_ev(mev(c1 - 10, r1 + 4))
    assert abs(pg.line[1][0] - (c1 - 10)) < 1e-6 and abs(pg.line[1][1] - (r1 + 4)) < 1e-6 and pg.line[0] == (c0, r0)
    (c0, r0), (c1, r1) = pg.line
    mc, mr = (c0 + c1) / 2, (r0 + r1) / 2
    pg._press_ev(mev(mc, mr))
    assert pg._grab and pg._grab[0] == "move", pg._grab
    pg._move_ev(mev(mc + 3, mr - 2))
    pg._release_ev(mev(mc + 3, mr - 2))
    assert abs(pg.line[0][0] - (c0 + 3)) < 1e-6 and abs(pg.line[1][1] - (r1 - 2)) < 1e-6, pg.line
    pg.nudge(1, 0)
    assert abs(pg.line[0][0] - (c0 + 4)) < 1e-6
    # v0.64：量測方法畫在一個 Canvas 上：點「區域直方圖」那一格 = 選它；Radiobutton 本身不排出來但找得到
    from .gui import tips as _tips_m
    fl_ = pg.meas_flow
    bx_ = fl_.box_of("rect")
    assert bx_ is not None and not pg.meas_radios["rect"].winfo_ismapped()
    fl_._click(_MouseEv((bx_[0] + bx_[2]) / 2, (bx_[1] + bx_[3]) / 2))
    _upd(root)
    assert pg.meas_var.get() == "rect", pg.meas_var.get()
    assert _tips_m.find_button(pg.mid, "平台框選（高度差）") is not None, "導覽、功能搜尋要找得到量測方法"
    pg.meas_var.set("line")
    pg._meas_changed()
    _upd(root)
    assert fl_.box_of("line") is not None
    # v0.64：「顯示與其他工具」「量測紀錄」平常收起來（標題旁寫摘要），點標題那一列展開；功能搜尋要指裡面的按鈕會先展開
    for k_ in ("tools", "hist"):
        pg.toggle_fold(k_, False, save=False)
    _upd(root)
    assert not pg.htree.winfo_ismapped() and not pg.cmap_cb.winfo_ismapped()
    assert "色盤" in pg._fold_parts["tools"]["row"].note
    pg._fold_parts["hist"]["row"].event_generate("<Button-1>", x=5, y=3)
    _upd(root)
    assert pg._fold_parts["hist"]["open"] and pg.htree.winfo_ismapped()
    assert pg.reveal_for(pg.cmap_cb) and pg._fold_parts["tools"]["open"]
    for k_ in ("tools", "hist"):
        pg.toggle_fold(k_, False, save=False)
    # v0.64：座標、台階判斷平常收起來（切到 AFM 少畫約 20 個元件），收起來時摘要寫台階判斷；點整列也能展開
    was_open = pg._lineadv_open
    pg.toggle_lineadv(False, save=False)
    _upd(root)
    assert not pg.lineadv.winfo_manager() and "台階" in pg.lineadv_lab.cget("text"), pg.lineadv_lab.cget("text")
    # v0.77：線寬、平行線也收在裡面（切到 AFM 少畫 11 個元件）；摘要寫線寬，導覽 / 功能搜尋要指線寬時會先打開
    assert not pg.width_spin.winfo_ismapped() and "線寬" in pg.lineadv_lab.cget("text"), pg.lineadv_lab.cget("text")
    assert pg.reveal_for(pg.nlines_spin) and pg._lineadv_open
    pg.toggle_lineadv(False, save=False)
    _upd(root)
    pg.lineadv_row.event_generate("<Button-1>", x=5, y=3)
    _upd(root)
    assert pg._lineadv_open and pg.lineadv.winfo_manager() == "pack" and pg.lineadv_lab.cget("text") == ""
    assert str(pg.lineadv_btn.cget("text")).startswith("▾")
    pg.end_vars[1].set(f"{6.0:.3f}")
    pg.end_vars[3].set(f"{6.0:.3f}")
    pg._read_ends()
    assert abs(pg.line[0][1] * pg.img.dy - 6.0) < 1e-6 and abs(pg.line[1][1] * pg.img.dy - 6.0) < 1e-6
    pg._snap_line("extend")
    assert pg.line[0][0] < 1 and pg.line[1][0] > pg.img.shape[1] - 2, pg.line
    assert abs(pg.thickness()[0] - TRUTH["afm_h"]) < 1.0
    # 判斷方法：共同斜率、自己選範圍
    from .gui.afm_page import STEP_METHODS
    pg.step_method.set(dict(STEP_METHODS)["common"])
    pg._method_changed()
    assert pg.result["step"]["method_used"] == "common" and abs(pg.thickness()[0] - TRUTH["afm_h"]) < 1.0
    pg.step_method.set(dict(STEP_METHODS)["manual"])
    pg._method_changed()
    assert pg.manual_frame.winfo_manager() == "pack"
    L = pg.img.xreal
    pg.spans = [(0.3, 2.5, "sub"), (5.0, 8.0, "top"), (10.5, 11.7, "sub")]
    pg.measure()
    stm = pg.result["step"]
    assert stm["ok"] and stm["manual"] and abs(abs(stm["h"]) - TRUTH["afm_h"]) < 1.0, stm.get("reason")
    pg.step_method.set(dict(STEP_METHODS)["baseline"])
    pg._method_changed()
    pg.toggle_lineadv(was_open, save=False)
    # 平台框選（拖拉畫框）；還沒有框時先自動判讀、問要不要套用
    pg.boxes = []
    pg.meas_var.set("boxes")
    pg._meas_changed()
    _upd(root)
    sg = pg._suggest
    assert sg is not None and sg["ok"] and pg.sug_frame.winfo_manager() == "pack", sg and sg.get("reason")
    assert "要套用嗎" in pg.sug_lab.cget("text"), pg.sug_lab.cget("text")
    ny, nx = pg.z.shape
    for (a0, b0, a1, b1), kind in (((2, 2, 25, 25), "sub"), ((nx - 25, ny - 25, nx - 3, ny - 3), "sub"),
                                   ((nx * 0.42, ny * 0.35, nx * 0.66, ny * 0.6), "top")):
        pg.box_kind.set(kind)
        pg._press_ev(mev(a0, b0))
        pg._move_ev(mev(a1, b1))
        pg._release_ev(mev(a1, b1))
    bx = pg.result["boxes"]
    assert pg._suggest is None and pg.sug_frame.winfo_manager() == "", "自己畫框之後，自動框的建議應該收起來"
    assert len(pg.boxes) == 3 and bx["ok"] and bx["planar"], (pg.boxes, bx.get("reason"))
    assert abs(abs(bx["h"]) - TRUTH["afm_h"]) < 0.8, bx["h"]
    assert "平台框選" in pg.thickness()[1]
    # 量測紀錄：存一筆（等一下比較、還原）
    pg.note_var.set("三個框")
    rec1 = pg.save_record()
    assert rec1 and rec1["mode"] == "boxes" and len(rec1["boxes"]) == 3 and abs(rec1["value"] - pg.thickness()[0]) < 1e-9
    assert len(pg.htree.get_children()) == 1 and pg.htree.set(rec1["id"], "note") == "三個框"
    v1 = pg.thickness()[0]
    pg.undo_box()
    assert len(pg.boxes) == 2 and not pg.result["boxes"]["ok"]
    # 框可以拖：中間 = 移動、邊 = 改大小；點一下選取 → 換種類、刪掉；右鍵刪掉
    k0, a0, b0, a1, b1 = pg.boxes[0]
    mc, mr = (a0 + a1) / 2, (b0 + b1) / 2
    pg._press_ev(mev(mc, mr))
    assert pg._grab and pg._grab[0] == "bmove", pg._grab
    pg._move_ev(mev(mc + 3, mr + 2))
    pg._release_ev(mev(mc + 3, mr + 2))
    assert np.allclose(pg.boxes[0][1:], (a0 + 3, b0 + 2, a1 + 3, b1 + 2)), pg.boxes[0]
    _, a0, b0, a1, b1 = pg.boxes[0]
    pg._press_ev(mev(a1, (b0 + b1) / 2))
    assert pg._grab and pg._grab[0] == "bedge" and pg._grab[2] == {"r"}, pg._grab
    pg._move_ev(mev(a1 + 5, (b0 + b1) / 2))
    pg._release_ev(mev(a1 + 5, (b0 + b1) / 2))
    assert abs(pg.boxes[0][3] - (a1 + 5)) < 1e-6 and abs(pg.boxes[0][1] - a0) < 1e-6, pg.boxes[0]
    _, a0, b0, a1, b1 = pg.boxes[1]
    pg._press_ev(mev((a0 + a1) / 2, (b0 + b1) / 2))
    pg._release_ev(mev((a0 + a1) / 2, (b0 + b1) / 2))
    assert pg._sel_box == 1
    pg.toggle_box()
    assert pg.boxes[1][0] == "top"
    pg.delete_box()
    assert len(pg.boxes) == 1 and pg._sel_box is None
    _, a0, b0, a1, b1 = pg.boxes[0]
    ev = mev((a0 + a1) / 2, (b0 + b1) / 2)
    ev.button = 3
    pg._press_ev(ev)
    assert pg.boxes == []
    # 自動框：基板框不碰到遮罩、flake 框整個在遮罩裡；套用後就是正確的高度
    r = pg.suggest_boxes()
    subs = [b for b in r["boxes"] if b[0] == "sub"]
    tops = [b for b in r["boxes"] if b[0] == "top"]
    assert r["ok"] and len(subs) >= 3 and len(tops) == 1, (r["boxes"], r["skipped"])
    from .afm import measure as AM
    for b in r["boxes"]:
        m = AM.rect_mask(pg.z.shape, *pg._idx_box(b)[1:])
        assert (m & pg.mask).any() == (b[0] == "top") and (b[0] == "sub" or (m <= pg.mask).all()), b
    assert abs(abs(r["preview"]["h"]) - TRUTH["afm_h"]) < 0.5, r["preview"]
    pg.auto_inset.set(6)
    pg.suggest_boxes()
    t6 = [b for b in pg._suggest["boxes"] if b[0] == "top"][0]
    assert (t6[3] - t6[1]) < (tops[0][3] - tops[0][1]), "內縮加大，flake 框要變小"
    pg.auto_inset.set(3)
    pg.suggest_boxes()
    pg.apply_suggest()
    assert pg._suggest is None and pg.sug_frame.winfo_manager() == "" and len(pg.boxes) == len(r["boxes"])
    bx = pg.result["boxes"]
    assert bx["ok"] and bx["planar"] and abs(abs(bx["h"]) - TRUTH["afm_h"]) < 0.5, bx
    pg.save_record(note="自動框")
    assert len(pg.htree.get_children()) == 2 and "平均" in pg.hist_sum.cget("text"), pg.hist_sum.cget("text")
    pg.meas_var.set("line")
    pg._meas_changed()
    # 平行線：5 條，每條一個值 → 平均 ± 標準差
    pg.nlines.set(5)
    pg.measure()
    res = pg.result
    assert len(res.get("multi") or []) == 5 and len(res["multi_h"]) == 5, res.get("multi_h")
    assert abs(np.mean(res["multi_h"]) - TRUTH["afm_h"]) < 1.0 and np.std(res["multi_h"]) < 0.6, res["multi_h"]
    assert "平行線" in pg.thickness()[1] and "5 條平行線" in pg.res_small.cget("text")
    pg.nlines.set(1)
    pg.measure()
    assert "multi" not in pg.result
    # 三點校正：預設三點、表格、拖十字
    pg.vars["rows"][0].set(dict(AP.ROWS)["none"])
    pg.vars["level"][0].set(dict(AP.LEVELS)["three"])
    pg._combo_changed("level")
    _upd(root)
    assert len(pg.three) == 3 and pg.three_frame.winfo_manager() == "pack", pg.three
    assert "三點校正" in pg.log_lab.cget("text")
    after = [float(r[3].cget("text")) for r in pg.three_rows]
    assert np.ptp(after) < 0.02, after                   # 校正後三點一樣高
    c, r = pg.three[0]
    sx, sy = pg._screen(c, r)
    pg._press_ev(_MplEv(pg.ax_img, c * pg.img.dx, r * pg.img.dy, sx, sy))
    assert pg._grab == ("three", 0), pg._grab
    c2, r2 = c + 3, r + 2
    sx2, sy2 = pg._screen(c2, r2)
    pg._move_ev(_MplEv(pg.ax_img, c2 * pg.img.dx, r2 * pg.img.dy, sx2, sy2))
    pg._release_ev(_MplEv(pg.ax_img, c2 * pg.img.dx, r2 * pg.img.dy, sx2, sy2))
    assert abs(pg.three[0][0] - c2) < 1e-6 and abs(float(pg.three_rows[0][0].get()) - c2 * pg.img.dx) < 2e-3
    after = [float(r_[3].cget("text")) for r_ in pg.three_rows]
    assert np.ptp(after) < 0.02, after
    pg.three_r.set(3)
    pg.reprocess()
    assert np.ptp([float(r_[3].cget("text")) for r_ in pg.three_rows]) < 0.02
    assert abs(pg.thickness()[0] - TRUTH["afm_h"]) < 1.0
    pg.vars["level"][0].set(dict(AP.LEVELS)["plane"])
    pg.vars["rows"][0].set(dict(AP.ROWS)["median"])
    pg._combo_changed("level")
    assert pg.three_frame.winfo_manager() == ""
    # 厚度分布圖
    pg.meas_var.set("map")
    pg._meas_changed()
    mp = pg.result["map"]
    assert mp["ok"] and abs(mp["mean"] - TRUTH["afm_h"]) < 0.8, mp.get("reason") or mp["mean"]
    for key in ("max", "min", "avg"):
        cc, rr = mp["pos"][key]
        assert pg.mask[int(rr), int(cc)], key
    assert "最厚" in pg.res_small.cget("text") and "厚度分布" in pg.thickness()[1]
    # 預設的內縮（從 flake 真正的邊算，遮罩外擴的 pixel 會扣掉）→ 最薄不會落在斜坡上
    assert not mp["at_edge"] and mp["tmin"] > TRUTH["afm_h"] - 1.5, (mp["at_edge"], mp["tmin"])
    assert mp["cut"] == pg._map_erode() + int(pg.current_params()["mask_grow"])
    pg.map_region.set(AP.MAP_REGIONS[2])
    pg.measure()                                           # 自動框的紅框當範圍
    assert any(b[0] == "top" for b in pg.boxes) and pg.result["map"]["ok"], pg.result["map"].get("reason")
    assert abs(pg.result["map"]["mean"] - TRUTH["afm_h"]) < 0.8
    keep = list(pg.boxes)
    pg.boxes = [b for b in keep if b[0] == "sub"]
    pg.measure()
    assert not pg.result["map"]["ok"] and "紅框" in pg.res_warn.cget("text")
    pg.boxes = keep
    pg.map_region.set(AP.MAP_REGIONS[0])
    pg.meas_var.set("line")
    pg._meas_changed()
    # 手動改校正方法
    pg.vars["rows"][0].set(dict(AP.ROWS)["mean"])
    pg.vars["level"][0].set(dict(AP.LEVELS)["poly2"])
    pg.reprocess()
    assert "二次曲面校正" in pg.log_lab.cget("text"), pg.log_lab.cget("text")
    pg.vars["level"][0].set(dict(AP.LEVELS)["plane"])
    pg.vars["rows"][0].set(dict(AP.ROWS)["median"])
    pg.reprocess()
    # 框選區域
    pg.meas_var.set("rect")
    pg._meas_changed()
    assert "直方圖厚度" in pg.res_small.cget("text")
    pg.meas_var.set("line")
    pg._meas_changed()
    # 重開同一個檔案：還原上次的線和框
    pg._snap_line("h")
    line_before, boxes_before = pg.line, list(pg.boxes)
    pg.flush()
    pg.open_file(pg.img.path)
    assert pg.meas_var.get() == "line" and np.allclose(pg.line, line_before), (pg.line, line_before)
    assert [tuple(b) for b in pg.boxes] == [tuple(b) for b in boxes_before]
    assert len(pg.htree.get_children()) == 2
    # 還原第一筆紀錄（三個框）→ 同樣的框、同樣的結果
    pg.htree.selection_set(rec1["id"])
    pg.restore_record()
    assert pg.meas_var.get() == "boxes" and len(pg.boxes) == 3, (pg.meas_var.get(), pg.boxes)
    assert abs(pg.thickness()[0] - v1) < 1e-6, (pg.thickness()[0], v1)
    assert pg.box_frame.winfo_manager() == "pack"
    from .afm.history import History
    assert len(History().records(pg.img.path, pg.img.shape)) == 2, "量測紀錄沒有寫進檔案"
    pg.hist_all.set(True)
    pg._refresh_hist()
    assert "file" in pg.htree.cget("displaycolumns")
    pg.hist_all.set(False)
    pg._refresh_hist()
    pg.htree.selection_set(rec1["id"])
    pg.delete_record()
    assert len(pg.htree.get_children()) == 1
    pg.meas_var.set("line")
    pg._meas_changed()
    png = pg.export_png(os.path.join(tmp, "a.png"))
    csvp = pg.export_csv(os.path.join(tmp, "a.csv"))
    assert os.path.getsize(png) > 1000 and os.path.getsize(csvp) > 100
    gw = os.path.join(tmp, "x.gwy")
    AIO.write_gwy(gw, AIO.Image(pg.z, pg.img.xreal, pg.img.yreal, "nm", "Height"))
    assert AIO.read(gw).shape == pg.z.shape
    # 送到蝕刻精靈
    dlg = AP.SendEtchDialog(pg)
    _audit_window(dlg, "AFM：送到蝕刻精靈", root)
    dlg.lb.selection_clear(0, "end")
    dlg.lb.selection_set(dlg.keys.index("mat_before"))
    dlg.ok()
    _upd(root)
    wiz = AP._find(root, __import__("magic.gui.etch_wizard", fromlist=["EtchWizard"]).EtchWizard)
    assert wiz is not None and wiz.vars["mat_before"].get().strip(), "蝕刻精靈沒有填到值"
    wiz.destroy()
    # 寫入樣品（樣品頁的範例樣品 901）
    sp = app.page("Samples")
    if sp.lib is not None and sp.find("901") is not None:
        app.segment.select("AFM")
        _upd(root)
        t = pg.thickness()[0]
        w = AP.WriteSampleDialog(pg)
        _audit_window(w, "AFM：寫入樣品", root)
        w.s_var.set("901")
        w.d_var.set("2026-10-14")
        w.m_var.set("hBN")
        w.ok()
        rec = sp.lib.preview(sp.find("901"))
        st = [x for x in rec["steps"] if x["kind"] == "afm" and x.get("date") == "2026-10-14"]
        assert st and abs(st[-1]["params"]["hbn_nm"] - round(t, 2)) < 0.02, st and st[-1]["params"]
        assert any("寫入樣品 901" in (r.get("note") or "") for r in pg.hist().records(pg.img.path)), "寫入樣品時沒有存紀錄"
    return f"厚度 {t:.2f} nm（{how}）"


def _gui_sheet(app, root, pump):
    """v0.7 蝕刻紀錄 ↔ 團隊 Google Sheet（不連網路：用合成的舊試算表代替公開連結）。"""
    from tkinter import messagebox
    from .etching import gsync, store
    from .testdata import team_sheet_values
    saved = gsync._public_csv, messagebox.askyesno, messagebox.showinfo, messagebox.showerror
    et = app.settings.setdefault("etching", {})
    old_et = dict(et)
    import gc
    gc.collect()        # 先在主執行緒清掉關掉的視窗留下的 Tk 變數（不然會在背景執行緒回收、卡住背景工作；只有測試沒跑 mainloop 時會這樣）
    try:
        gsync._public_csv = lambda et_, timeout=20: team_sheet_values()
        messagebox.askyesno = messagebox.showinfo = messagebox.showerror = lambda *a, **k: True
        et.update(gsheet_key="https://docs.google.com/spreadsheets/d/TEST/edit#gid=0", gsheet_script_url="",
                  gsheet_token="", service_account=os.path.join(tempfile.gettempdir(), "沒有這個金鑰.json"))
        ep = app.pages["Etching"]
        app.segment.select("Etching")
        rp = ep.data
        rp.source_var.set("Google Sheet")
        rp.reload()
        _okr = pump(lambda: rp.df is not None and len(rp.df) == 5 and rp.source_var.get() == "Google Sheet", 10)
        assert _okr, \
            f"讀不到 Google Sheet（公開連結）的舊紀錄：{app.status_var.get()}（{None if rp.df is None else len(rp.df)} 筆）"
        pump(lambda: "公開連結" in rp.path_lab.cget("text"), 3)
        assert "公開連結，唯讀" in rp.path_lab.cget("text"), rp.path_lab.cget("text")
        # v0.52：路徑只顯示一行（太長中間縮成「…」，完整的在滑鼠提示）：不會換行把搜尋列擠掉
        _upd(root)
        long_ = "C:\\" + "很長的資料夾名稱\\" * 30 + "etch_rate_log.csv"
        rp.set_path("CSV：", long_)
        _upd(root)
        t_ = rp.path_lab.cget("text")
        if rp.path_lab.winfo_width() > 40:
            assert "…" in t_ and t_.endswith(".csv") and t_.startswith("CSV："), t_
        assert rp.path_lab._tip_text == "CSV：" + long_
        assert "\n" not in t_ and rp.path_lab.winfo_reqheight() <= rp.path_lab.winfo_height() + 3, "路徑要一行就好"
        rp.set_path("Google Sheet（公開連結，唯讀）：", "TEST")
        assert len(rp.tree.get_children()) == 5
        # 用 Google Sheet 的舊紀錄畫圖（不選 = 全部）
        rp.tree.selection_set(())
        a = next(x for x in ep.analyses if "比較" in x.name or "趨勢" in x.name)
        ep.features.select(a.name)
        gen0 = ep.gen
        ep.plot()
        ok = pump(lambda: ep.gen > gen0 and ep.busy is None and ep.last is not None and ep.last["analysis"] is a, 20)
        assert ok, f"用 Google Sheet 的紀錄畫「{a.name}」沒有完成：{ep.right.text.get('1.0', 'end').strip()[:200]}"
        # ☁ 同步：比對 → 加到本機 CSV（不重複）
        n_local = len(store.read_log(rp.csv_path()))
        win = rp.sync_dialog()
        assert pump(lambda: win.result is not None, 10) and not win.result.get("error"), win.result
        assert len(win.result["only_sheet"]) == 5, len(win.result["only_sheet"])
        win.do_import()
        assert pump(lambda: win.result is not None and "已把 5 筆" in (win.result.get("done") or ""), 10), win.result
        assert len(store.read_log(rp.csv_path())) == n_local + 5 and win.result["only_sheet"] == []
        win.destroy()
        gc.collect()
        # ⚙ 設定：貼上團隊設定碼
        from .gui.settings_dialog import SettingsDialog
        code = gsync.make_code({"etching": {"gsheet_key": et["gsheet_key"], "gsheet_worksheet": "",
                                            "gsheet_script_url": "https://script.google.com/macros/s/TEST/exec",
                                            "gsheet_token": "selftest"}})
        dlg = SettingsDialog(app, "蝕刻紀錄")
        dlg.test_sheet = lambda: None                     # 不連網路
        assert dlg.paste_code(code)
        cfg = dlg.collect()["etching"]
        assert cfg["gsheet_token"] == "selftest" and cfg["gsheet_enabled"] and cfg["gsheet_script_url"].endswith("/exec")
        assert dlg.copy_code().startswith(gsync.CODE_PREFIX)
        _gui_sheet_setup(app, root, pump, dlg, code)
        dlg.destroy()
        gc.collect()
        rp.source_var.set("本機 CSV")
        rp.reload()
        pump(lambda: rp.df is not None and rp.source_var.get() == "本機 CSV", 5)
    finally:
        gsync._public_csv, messagebox.askyesno, messagebox.showinfo, messagebox.showerror = saved
        et.clear()
        et.update(old_et)


def _gui_sheet_setup(app, root, pump, dlg, code):
    """v0.9.3：測試連線列出欄位對照、第一次開 Etching 貼團隊設定碼、一步一步接 Apps Script（都不連網路）。"""
    from .etching import gsync
    from .gui import sheet_setup as SS
    from .testdata import team_sheet_values
    # 真的測試連線（公開連結那條路，資料是合成的舊試算表）：要列出欄位對照
    msg, ok, cols = SS.sheet_check({"etching": {"gsheet_key": "https://docs.google.com/spreadsheets/d/TEST/edit#gid=0",
                                                "service_account": os.path.join(tempfile.gettempdir(), "沒有.json")}})
    assert ok and "讀得到" in msg and cols, (msg, cols)
    head = team_sheet_values()[0]
    rep = gsync.columns_report(head)
    assert "第一次寫入時加在最後面" in cols and "Record ID" in cols and rep["added"][0][0] == gsync.col_letter(rep["width"]), cols
    # 設定視窗：測試連線後下面出現欄位對照
    dlg._check = lambda cfg: ("✓ 讀得到（測試）：5 列資料\n✓ 可以寫入（測試）", True, cols)
    del dlg.test_sheet                                     # 換回真的 test_sheet（剛剛為了不連網路蓋掉）
    dlg.test_sheet()
    assert pump(lambda: dlg.cols_view.winfo_manager() == "grid" and "Record ID" in dlg.cols_view.value, 5), \
        "測試連線後沒有列出欄位對照"
    assert dlg.cols_view.copy() == cols
    # 一步一步接 Apps Script：填好就自動測試、每一步打勾、套用寫回設定視窗
    applied = []
    real_apply = app.apply_settings
    app.apply_settings = lambda cfg: applied.append(cfg)
    try:
        g = dlg.open_script_guide()
        _upd(root)
        _LAYOUT_EXTRA.extend(_layout_audit(g, "一步一步接 Apps Script"))
        for k, v in (("gsheet_key", "https://docs.google.com/spreadsheets/d/TEST/edit#gid=0"),
                     ("gsheet_worksheet", "etching rate"), ("gsheet_token", "Magic Tool 通行碼：abc123def456ghi789"),
                     ("gsheet_script_url", "https://script.google.com/macros/s/TEST/exec")):
            g.v[k].set(v)
        g.copy_script()
        assert g.values()["gsheet_token"] == "abc123def456ghi789", "整行「Magic Tool 通行碼：…」貼進來要只取通行碼"
        assert pump(lambda: g.done_steps()[:5] == [True] * 5, 5), f"填好後沒有自動測試連線：{g.done_steps()}"
        assert g.cols.winfo_manager() and "Record ID" in g.cols.value
        assert [m.cget("text") for m in g.marks[:5]] == ["✓"] * 5
        g.v["gsheet_token"].set("changed000000000")      # 改了通行碼 → 要重新測試（自動）
        assert not g.done_steps()[4], "改了通行碼，「測試連線」的勾要先拿掉"
        assert pump(lambda: g.done_steps()[4], 5), "改了通行碼後沒有自動重新測試"
        g.apply()
        assert applied and applied[-1]["etching"]["gsheet_token"] == "changed000000000"
        assert dlg.vars["etching.gsheet_script_url"].get().endswith("/exec") and g.done_steps() == [True] * 6
        assert g.copy_code().startswith(gsync.CODE_PREFIX)
        g.destroy()
        # 第一次開 Etching：貼團隊設定碼 → 測試 → 儲存
        st = app.state.get("etch_sheet_prompt")
        p = SS.TeamCodePrompt(app, check=lambda cfg: ("✓ 可以寫入（測試）", True, None))
        _upd(root)
        _LAYOUT_EXTRA.extend(_layout_audit(p, "貼上團隊設定碼"))
        assert not p.use_text("亂打的") and p.save_btn.instate(["disabled"])
        assert p.use_text(code) and p.save_btn.instate(["!disabled"])
        assert pump(lambda: "可以寫入" in p.msg.cget("text"), 5), p.msg.cget("text")
        assert p.save()
        assert applied[-1]["etching"]["gsheet_token"] == "selftest" and applied[-1]["etching"]["gsheet_enabled"]
        assert app.state["etch_sheet_prompt"] == "done" and not SS.should_prompt(app)
        app.state["etch_sheet_prompt"] = "later"
        old_set = app.settings
        app.settings = {"etching": {}}
        assert SS.should_prompt(app), "還沒接上表單、選「以後再說」→ 下次要再問"
        app.state["etch_sheet_prompt"] = "never"
        assert not SS.should_prompt(app), "選「不要再問」就不要再跳出來"
        app.settings = old_set
        if st is None:
            app.state.pop("etch_sheet_prompt", None)
        else:
            app.state["etch_sheet_prompt"] = st
        assert app.prompts is False and app._maybe_sheet_prompt() is None, "自我測試時不應該跳出提示"
        # 團隊設定檔（team_sheet_secret.txt）：工具資料夾裡有這個檔 → 還沒設定寫入的電腦打開就自動接上
        troot = TMP.mkdtemp(prefix="magic_team_")
        assert gsync.read_team_file(troot) is None
        tp = gsync.write_team_file({"etching": {"gsheet_key": "https://docs.google.com/spreadsheets/d/TEST/edit#gid=0",
                                                "gsheet_worksheet": "etching rate", "gsheet_token": "teamfile",
                                                "gsheet_script_url": "https://script.google.com/macros/s/TEST/exec"}},
                                   troot)
        assert os.path.basename(tp) == gsync.TEAM_FILE and "secret" in gsync.TEAM_FILE
        new = gsync.team_defaults({"etching": {}}, {}, troot)
        assert new and new["etching"]["gsheet_token"] == "teamfile" and new["etching"]["gsheet_enabled"]
        assert gsync.team_defaults({"etching": {}}, {"etch_team_file": "applied"}, troot) is None, "套用過就不再套用"
        assert gsync.team_defaults(new, {}, troot) is None, "已經可以寫入就不覆蓋"
        assert gsync.team_defaults({"etching": {"gsheet_script_url": "https://x/exec"}}, {}, troot) is None, \
            "自己填過 Apps Script 網址就不覆蓋"
        old_set, old_state = app.settings, dict(app.state)
        app.settings = {"etching": {}}
        app.state.pop("etch_team_file", None)
        try:
            assert app._apply_team_file(troot) and app.settings["etching"]["gsheet_token"] == "teamfile"
            assert app.state["etch_team_file"] == "applied" and not SS.should_prompt(app)
            assert not app._apply_team_file(troot), "同一台只套用一次"
        finally:
            app.settings = old_set
            app.state.clear()
            app.state.update(old_state)
            from .core import settings as _S
            _S.save_settings(old_set)
        shutil.rmtree(troot, ignore_errors=True)
    finally:
        app.apply_settings = real_apply


def _gui_samples(app, root, pump):
    """v0.6 製程 → 樣品頁：找樣品資料夾、從試算表匯入、時間軸、步驟細節、照片縮圖、待確認、篩選。"""
    from .fab import records as FR
    from .gui import samples_page as SP
    from .testdata import write_samples
    p = write_samples(TMP.mkdtemp(prefix="magic_fab_"))
    pg = app.page("Samples")
    app.segment.select("Samples")
    _upd(root)
    assert app.current is pg and app.segment.buttons[app.segment.active][0] == "Samples", "切不到樣品頁"
    pg.save_cfg(root=p["root"], sheet="", user="tester")
    assert pump(lambda: not pg.scanning and pg.lib is not None and pg.lib.root == p["root"], 20), "掃描樣品資料夾沒有完成"
    assert {s["label"] for s in pg.lib.samples} == {"901", "902", "904", "al 906", "907", "909"}, \
        [s["label"] for s in pg.lib.samples]
    # 讀試算表（和匯入對話框同一條路）
    dlg = SP.ImportDialog(pg)
    dlg.src.set(p["sheet"])
    dlg.read()
    assert pump(lambda: dlg.go.instate(["!disabled"]), 20), f"讀試算表失敗：{dlg.info.cget('text')}"
    assert "試算表 8 個樣品" in dlg.info.cget("text") and "會建立：資料夾裡 6 個紀錄檔、這台電腦 3 個" in dlg.info.cget("text"), \
        dlg.info.cget("text")
    assert len(pg.tree.get_children()) == 9
    assert "abandoned" in pg.tree.item(pg.find("903")["key"], "tags"), "放棄的樣品要變灰"
    # 選 901 → 時間軸（還沒建立紀錄檔：初版預覽）
    pg.tree.selection_set(pg.find("901")["key"])
    _upd(root)
    assert pg.sample["label"] == "901" and len(pg.tl.get_children()) == 15, len(pg.tl.get_children())
    assert "還沒有紀錄檔" in pg.prev_lab.cget("text")
    assert "低溫電阻 1500 Ω" in pg.s_res.cget("text") and "超導 contact" in pg.s_res.cget("text")
    rec = pg.record()
    sid = next(s["id"] for s in rec["steps"] if s["folders"] == ["05 Lithography", "06 Lift Off"])
    pg.select_step(sid)
    _upd(root)
    txt = "\n".join(_texts(pg.body))
    for want in ("Contact #1", "子步驟", "微影（顯影後）", "RIE", "OE（多蝕刻）", "Cr 10 nm / Au 70 nm", "05 Lithography",
                 "照片（3）"):
        assert want in txt, f"步驟細節少了「{want}」"
    assert pump(lambda: len(pg._imgs) >= 3, 10), "照片縮圖沒有出現"
    # 建立紀錄檔
    dlg.create()
    assert pump(lambda: os.path.isfile(FR.record_path(p["901"])), 15), "沒有建立紀錄檔"
    assert pump(lambda: pg.find("901").get("rec") is not None, 5)
    pg._show_sample(pg.find("901"))
    assert pg.prev_lab.cget("text") == ""
    dlg.destroy()
    # 待確認：已確認寫回紀錄檔
    rd = SP.ReviewDialog(pg)
    n0 = len(rd.items)
    assert n0 >= 5, n0
    first = next(iter(rd.items))
    s0, r0 = rd.items[first]
    rd.tree.selection_set(first)
    rd.jump()
    _upd(root)
    assert pg.sample["key"] == s0["key"]
    rd.resolve()
    assert len(rd.items) == n0 - 1
    saved = FR.load(s0["path"])
    assert any(r["id"] == r0["id"] and r["resolved"] for r in saved["review"]), "已確認沒有寫進紀錄檔"
    rd.destroy()
    # 篩選：狀態、文字
    pg.state_var.set("放棄")
    pg.refresh_list()
    assert {pg.tree.set(i, "label").rstrip(" ·") for i in pg.tree.get_children()} == {"903", "905"}
    pg.state_var.set("全部")
    pg.filter_var.set("al")
    pg.refresh_list()
    assert [pg.tree.set(i, "label") for i in pg.tree.get_children()] == ["al 906"]
    pg.filter_var.set("")
    # 只有資料夾的樣品、設定視窗
    pg.tree.selection_set(pg.find("909")["key"])
    _upd(root)
    assert any("推測" in m for m in pg.rv_list.get(0, "end")), "只有資料夾的微影組要列成待確認"
    sd = SP.SampleSettings(pg)
    _upd(root)
    sd.destroy()
    _gui_samples_edit(app, root, pump, pg, p)
    _gui_samples_visual(app, root, pump, pg, p)
    _gui_samples_ppt(app, root, pump, pg, p)
    _gui_samples_091(app, root, pump, pg, p)
    pg.save_cfg(root="", sheet="", user="", sheet_sync=False)


def _gui_samples_091(app, root, pump, pg, p):
    """v0.9.1：待確認「種類是推測的」→ 直接修改那一步（改完自動算已確認）；DXF 用 KLayout / AutoCAD 開。"""
    from .fab import cad as FC
    from .fab import edit as FE
    from .fab import records as FR
    from .fab import steps as K
    from .gui import samples_page as SPM
    s = pg.find("909")                                   # 只有資料夾：微影組的種類是推測的
    pg.refresh_list(select=s["key"])
    _upd(root)
    guess = [r for r in pg._rv_items if r.get("step") and "推測" in r["msg"]]
    assert guess, [r["msg"] for r in pg._rv_items]
    pg.rv_list.selection_clear(0, "end")
    pg.rv_list.selection_set(pg._rv_items.index(guess[0]))
    pg._show_review_text()
    assert pg.rv_edit.instate(["!disabled"])
    ed = pg.edit_review_step()
    _upd(root)
    assert ed is not None and pg.step_id == guess[0]["step"], "待確認要能直接打開那一步"
    old_kind = ed.step["kind"]
    new_kind = "contact" if old_kind == "marker" else "marker"
    names = [f"{K.icon(k)} {K.label(k)}" for k in ed.kinds]
    ed.kind_var.set(names[ed.kinds.index(new_kind)])
    ed._build_body()
    assert ed.folder_names and ed.folder_list.curselection(), "換種類時資料夾（照片）要留著"
    assert any(r["orig"] for r in ed.subrows), "換種類時子步驟（顯影後 / 鍍完的照片）要留著"
    ed.save()
    _upd(root)
    st = FE.find(FR.load(s["path"]), guess[0]["step"])
    assert st["kind"] == new_kind and st["folders"], st
    saved = FR.load(s["path"])
    assert all(r["resolved"] for r in saved["review"] if r.get("step") == guess[0]["step"]), "改過的步驟要自動算已確認"
    # 待確認視窗也有「✎ 修改這一步」
    rd = SPM.ReviewDialog(pg)
    _upd(root)
    rd.destroy()
    # DXF：預設 KLayout，另一顆是 AutoCAD；找不到程式 → 問要不要指定
    from tkinter import messagebox
    d = os.path.join(s["dir"], "00 Design")
    os.makedirs(d, exist_ok=True)
    dxf = os.path.join(d, "mask.dxf")
    with open(dxf, "w") as f:
        f.write("0\nEOF\n")
    calls = []
    real = (FC.find_app, FC.open_with, messagebox.askyesno)
    FC.find_app = lambda app, custom="": f"/fake/{app}"
    FC.open_with = lambda exe, path: calls.append((exe, path)) or True
    try:
        pg._clear()
        pg._file_rows([dxf])
        texts = _texts(pg.body)
        assert "KLayout 開啟" in texts and "AutoCAD" in texts, texts
        assert pg.open_cad(dxf, "klayout") == "/fake/klayout" and calls[-1] == ("/fake/klayout", dxf)
        assert pg.open_cad(dxf, "autocad") == "/fake/autocad"
        FC.find_app = lambda app, custom="": ""
        messagebox.askyesno = lambda *a, **k: False
        assert pg.open_cad(dxf, "autocad") is None and len(calls) == 2
        pg.save_cfg(rescan=False, cad_default="autocad")
        pg._clear()
        pg._file_rows([dxf])
        assert "AutoCAD 開啟" in _texts(pg.body)
    finally:
        FC.find_app, FC.open_with, messagebox.askyesno = real
        pg.save_cfg(rescan=False, cad_default="klayout")
        os.remove(dxf)
    assert SPM.CAD is FC


def _gui_samples_ppt(app, root, pump, pg, p):
    """v0.9：匯出 PPT（單一樣品、多樣品比較）、模板（標題、關掉一步、給教授的說明）存進紀錄檔。"""
    import re
    import zipfile
    from .fab import records as FR
    s = pg.find("901")
    pg.refresh_list(select=s["key"])
    _upd(root)
    dlg = pg.open_export()
    _upd(root)
    assert dlg.selected() == [s] and len(dlg.steps.get_children()) == len(pg.record()["steps"])
    first = dlg.steps.get_children()[0]
    if dlg.steps.set(first, "on") == "—":
        dlg.toggle(first)
    dlg.toggle(first)
    assert dlg.steps.set(first, "on") == "—"
    sid = dlg.steps.get_children()[5]
    dlg.steps.selection_set(sid)
    _upd(root)
    dlg.note.insert("1.0", "給教授：這一步重做過一次")
    dlg._note_changed()
    # 大照片（投影用）：點「大照片」那一欄切換；「全部用大照片 / 全部用一般版面」
    big_sid = next(x["id"] for x in pg.record()["steps"] if x["kind"] == "transfer")
    if dlg.steps.set(big_sid, "big"):
        dlg.toggle_big(big_sid)
    dlg.steps.see(big_sid)
    _upd(root)
    bx = dlg.steps.bbox(big_sid, "big")
    if bx:
        class _E:
            x, y = bx[0] + bx[2] // 2, bx[1] + bx[3] // 2
        dlg._click(_E)
    else:
        dlg.toggle_big(big_sid)
    assert dlg.steps.set(big_sid, "big") == "▨" and dlg.steps.set(big_sid, "on") == "✓", dlg.steps.item(big_sid)
    dlg.set_big_all(True)
    assert all(dlg.steps.set(i, "big") == "▨" for i in dlg.steps.get_children())
    dlg.set_big_all(False)
    assert not any(dlg.steps.set(i, "big") for i in dlg.steps.get_children())
    dlg.toggle_big(big_sid)
    dlg.t_title.set("901 製程報告（selftest）")
    dlg.t_rep.set("Yeep")
    dlg.nb.select(1)
    _upd(root)
    dlg.lists["problems"].insert("1.0", "08 Lift-off 有殘膠\n")
    dlg.lists["next"].insert("1.0", "改 RIE 時間 18 s")
    out = os.path.join(TMP.mkdtemp(prefix="magic_t_"), "901.pptx")
    dlg.export(out)
    assert pump(lambda: "已匯出" in dlg.info.cget("text") or "失敗" in dlg.info.cget("text"), 60), dlg.info.cget("text")
    assert "已匯出" in dlg.info.cget("text"), dlg.info.cget("text")
    with zipfile.ZipFile(out) as z:
        xml = " ".join(z.read(n).decode("utf-8") for n in z.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", n))
    assert "901 製程報告（selftest）" in xml and "給教授：這一步重做過一次" in xml
    for want in ("報告人　Yeep", "08 Lift-off 有殘膠", "改 RIE 時間 18 s", "旋塗光阻", "開窗（微影）", "製程流程"):
        assert want in xml, want
    tpl = FR.load(s["path"])["ppt"]
    assert tpl["reporter"] == "Yeep" and tpl["problems"] == ["08 Lift-off 有殘膠"] and tpl["next"] == ["改 RIE 時間 18 s"]
    assert first in tpl["skip_steps"] and tpl["step_notes"][sid].startswith("給教授") and tpl["title"].endswith("（selftest）")
    assert tpl["big_photo"] == [big_sid], tpl.get("big_photo")
    n_ppt = int(re.search(r"已匯出 (\d+) 頁", dlg.info.cget("text")).group(1))
    # 網頁簡報：① 3 種風格的預覽（+ 目前的 PPT 樣式）② 選一種 ③ 做整份（方向鍵翻頁、動畫、全螢幕）
    from .fab import html_deck as HD
    app._no_browser = True
    dlg.nb.select(dlg.html_tab)
    _upd(root)
    assert "大約" in dlg.pages_lab.cget("text"), dlg.pages_lab.cget("text")
    dlg.mood.set(next(m[1] for m in HD.MOODS if m[0] == "bold"))
    dlg._mood_changed()
    keys = [str(rb.cget("value")) for _, rb, _ in dlg.style_rows]
    assert keys == HD.trio("bold") + ["ppt"], keys
    dlg.make_preview()
    assert pump(lambda: "已用瀏覽器打開" in dlg.pv_lab.cget("text") or "做不出來" in dlg.pv_lab.cget("text"), 60), \
        dlg.pv_lab.cget("text")
    assert "已用瀏覽器打開" in dlg.pv_lab.cget("text"), dlg.pv_lab.cget("text")
    pv = open(dlg.preview_path, encoding="utf-8").read()
    assert pv.count('class="card"') == 4 and all(f"th-{k}" in pv for k in keys) and "901 製程報告（selftest）" in pv
    dlg._pick_row(0)
    assert dlg.style.get() == keys[0] and "A · " in dlg.go_html2.cget("text")
    _audit_window(dlg, "匯出 PPT（◐ 網頁簡報）", root)
    out_html = os.path.join(TMP.mkdtemp(prefix="magic_t_"), "901.html")
    dlg.info.configure(text="")
    dlg.export_html(out_html)
    assert pump(lambda: "網頁簡報" in dlg.info.cget("text") and "中…" not in dlg.info.cget("text")
                or "失敗" in dlg.info.cget("text"), 60), dlg.info.cget("text")
    assert "已做好" in dlg.info.cget("text"), dlg.info.cget("text")
    assert app.state.get("last_web_deck") == out_html, "v0.34：記住樣品頁最近做的網頁簡報（整批的簡報可以加進來）"
    _gui_v0350_attach(app, root, pump, dlg, n_ppt)
    doc = open(out_html, encoding="utf-8").read()
    assert doc.count('<section class="slide') == n_ppt, (doc.count('<section class="slide'), n_ppt)
    for want in ("901 製程報告（selftest）", "給教授：這一步重做過一次", "08 Lift-off 有殘膠", "ArrowRight",
                 "requestFullscreen", "@keyframes", "FIXED 16:9 STAGE", "MIT License",
                 'id="edBar"', 'data-act="newSlide"', "showSaveFilePicker", "deckEditor"):   # v0.25：瀏覽器裡可以自由編輯
        assert want in doc, want
    assert str(dlg.go_html.cget("style")).endswith("Accent.TButton"), "v0.25：網頁簡報是主要的按鈕"
    assert dlg.title() == "做簡報" and pg.ppt_btn.cget("text") in ("⇑ 做簡報", "⇑ 簡報")
    assert doc.count('class="slide content compact"') == 1, "選了大照片的那一步要是大照片頁"
    assert not os.path.exists(pg.previews_dir()), "整份做好後，風格預覽要清掉"
    # 多樣品比較、中英並列
    dlg.slist.selection_clear(0, "end")
    for lab in ("901", "904"):
        dlg.slist.selection_set(dlg.samples.index(pg.find(lab)))
    dlg._load_tpl()
    dlg.lang.set("both")
    out2 = os.path.join(TMP.mkdtemp(prefix="magic_t_"), "cmp.pptx")
    dlg.info.configure(text="")
    dlg.export(out2)
    assert pump(lambda: "已匯出" in dlg.info.cget("text") or "失敗" in dlg.info.cget("text"), 60), dlg.info.cget("text")
    assert "已匯出" in dlg.info.cget("text") and os.path.getsize(out2) > 20000, dlg.info.cget("text")
    with zipfile.ZipFile(out2) as z:
        xml = z.read("ppt/slides/slide2.xml").decode("utf-8")
    assert "樣品比較" in xml and "Sample comparison" in xml
    dlg.destroy()
    pg.st["ppt_lang"] = "zh"


def _gui_samples_visual(app, root, pump, pg, p):
    """v0.8：示意圖（剖面 + 俯視）、逐步切換、播放動畫、存圖。"""
    s = pg.find("901")
    pg.refresh_list(select=s["key"])
    _upd(root)
    pg.set_view("visual")
    _upd(root)
    n = len(pg.record()["steps"])
    assert pg.vis and pg.vis_step == n - 1, (pg.vis_step, n)
    assert pump(lambda: len(pg._outlines.get(s["key"], [])) == 5, 10), "digitalize 的輪廓沒有讀到"
    fig = pg.vis["fig"]
    assert len(fig.axes) == 2 and len(fig.axes[1].patches) == 5, (len(fig.axes), len(fig.axes[1].patches))
    pg.vis_goto(0)
    assert pg.vis_step == 0 and "第 1 /" in pg.vis["cap"].cget("text")
    pg.select_step(pg.record()["steps"][3]["id"])          # 時間軸點一步 → 示意圖跟著跳
    _upd(root)
    assert pg.vis_step == 3, pg.vis_step
    t0 = time.perf_counter()
    for _ in range(4):
        pg.vis_step_by(1)
        _upd(root)
    per = (time.perf_counter() - t0) / 4
    assert per < 1.5, f"示意圖一步要畫 {per:.2f} 秒"
    # 放大剖面 / 放大俯視 / 兩張
    pg.set_vis_zoom("section")
    _upd(root)
    assert len(fig.axes) == 1 and pg.vis["top_ax"] is None, "放大剖面：只畫剖面"
    pg.set_vis_zoom("top")
    _upd(root)
    assert len(fig.axes) == 1 and pg.vis["top_ax"] is fig.axes[0], "放大俯視：只畫俯視"
    pg.set_vis_zoom("section")
    pg.start_cut()
    assert pg.vis_zoom() == "both", "放大剖面時按切線 → 自動切回兩張（才點得到俯視圖）"
    pg._cut_pts = None
    _upd(root)
    assert len(fig.axes) == 2
    pg.vis_goto(0)
    pg.toggle_play()
    assert pump(lambda: pg.vis_step >= 2, 6), "播放動畫沒有前進"
    pg.stop_play()
    out = pg.save_visual(os.path.join(TMP.mkdtemp(prefix="magic_t_"), "vis.png"))
    assert os.path.getsize(out) > 5000
    _gui_v0290_samples(app, root, pump, pg)
    # v0.9.1：剖面照切線畫（digitalize 輪廓）；在俯視圖上點兩下設定切線、↺ 恢復自動
    from .fab import records as FR
    from .fab import visual as FV
    sec = FV.build_section(pg.record(), None, outlines=pg._outlines[s["key"]])
    assert sec.cut is not None, "有輪廓檔時剖面要照切線畫"
    pg.vis_goto(None)
    _upd(root)
    assert "A–A'" in fig.axes[0].get_title(loc="left"), fig.axes[0].get_title(loc="left")
    pg.start_cut()
    assert "點兩下" in pg.vis["cap"].cget("text")
    top = pg.vis["top_ax"]

    class _Click:
        def __init__(self, x, y):
            self.inaxes, self.xdata, self.ydata = top, x, y
    pg._on_vis_click(_Click(4040.0, 4944.0))
    pg._on_vis_click(_Click(4052.0, 4952.0))
    _upd(root)
    assert FR.load(s["path"])["visual"]["cut"] == [[4040.0, 4944.0], [4052.0, 4952.0]], "切線沒有存進紀錄檔"
    assert FV.cut_line(pg.record(), pg._outlines[s["key"]]) == ((4040.0, 4944.0), (4052.0, 4952.0))
    pg.set_cut(None)
    assert "cut" not in FR.load(s["path"]).get("visual", {})
    # v0.9.1：只在雲端的照片 → 打開資料夾；下載完自動顯示縮圖
    from .fab import folders as FF
    from .gui import samples_page as SPM
    pg.set_view("detail")
    sid = next(x["id"] for x in pg.record()["steps"] if x["folders"] == ["05 Lithography", "06 Lift Off"])
    cloud = {}
    real_cloud, real_reveal = FF.is_cloud_only, SPM.reveal
    opened = []
    FF.is_cloud_only = lambda path: path in cloud
    SPM.reveal = lambda path: opened.append(path) or True
    try:
        imgs = FF.scan_folder(os.path.join(s["dir"], "05 Lithography"))["images"]
        cloud[imgs[0]] = True
        pg._thumb_cache.clear()
        pg.select_step(sid)
        assert pump(lambda: pg._thumb_cache.get(imgs[0]) == "cloud", 10), "雲端照片要顯示「只在雲端」"
        assert "打開資料夾" in pg._thumb_labels[imgs[0]].cget("text")
        pg.show_photo(imgs[0])
        assert opened == [imgs[0]] and imgs[0] in pg._cloud_watch, "點雲端照片要打開資料夾"
        cloud.clear()                                          # 使用者在檔案總管點兩下 → 下載好了
        assert pump(lambda: pg._thumb_cache.get(imgs[0]) not in (None, "cloud"), 10), "下載完縮圖要自動更新"
        assert not pg._cloud_watch
    finally:
        FF.is_cloud_only, SPM.reveal = real_cloud, real_reveal
    pg.set_view("visual")
    pg.set_view("detail")
    _upd(root)
    assert pg.sf.winfo_ismapped() and not pg.vis["frame"].winfo_ismapped()


def _flake_breakdown(app, root, reps=3):
    """Flake 整頁重新顯示的時間拆開：左 / 中 / 右三欄各自、照片藏起來時整頁、元件數。
    v0.55：每一欄是把欄裡面的東西收起來再放回去（欄本身的大小不變 → 畫布不會跟著變大小重畫；
    以前用 PanedWindow 的 hide，別的欄會變寬，畫布整個重畫，數字偏大）。"""
    pg = app.pages.get("Flake")
    if pg is None:
        return []
    app.segment.select("Flake")
    _upd(root)

    def count(w):
        return 1 + sum(count(c) for c in w.winfo_children() if c.winfo_manager())

    def med(fn_hide, fn_show):
        ts = []
        for _ in range(reps):
            fn_hide()
            _upd(root)
            t = time.perf_counter()
            fn_show()
            _upd(root)
            ts.append((time.perf_counter() - t) * 1000)
        return sorted(ts)[len(ts) // 2]

    def unmap_kids(w):
        """w 裡面直接排著的元件收起來 → 放回去的函式（照原本的順序）。"""
        kids = [c for c in w.winfo_children() if c.winfo_manager() in ("pack", "grid", "place")]
        packed = [(c, c.pack_info()) for c in w.pack_slaves()]
        gridded = [c for c in kids if c.winfo_manager() == "grid"]
        placed = [(c, c.place_info()) for c in kids if c.winfo_manager() == "place"]
        for c, _ in packed:
            c.pack_forget()
        for c in gridded:
            c.grid_remove()
        for c, _ in placed:
            c.place_forget()

        def back():
            for c, info in packed:
                info = {k: v for k, v in info.items() if k != "in"}
                c.pack(in_=w, **info)
            for c in gridded:
                c.grid()
            for c, info in placed:
                info = {k: v for k, v in info.items() if k != "in"}
                c.place(in_=w, **info)
        return back
    out = []
    f = pg.frame
    whole = med(f.grid_remove, f.grid)
    out.append(f"整頁 {whole:.0f} ms / {count(f)} 個")
    pw = pg.paned
    for name, w in (("左欄", pg._left_outer), ("中間（工具列＋畫布）", pg._center_outer), ("右欄", pg._right_col)):
        pane = w
        while pane is not None and pane.master is not pw:
            pane = pane.master
        if pane is None:
            continue
        holder = {}

        def hide(p_=pane, h_=holder):
            h_["back"] = unmap_kids(p_)

        def show(h_=holder):
            h_.pop("back")()
        t = med(hide, show)
        out.append(f"{name} {t:.0f} ms / {count(pane)} 個")
    out.append(f"（上面是第 {getattr(pg, 'step', 0) + 1} 步的面板）")
    # v0.55：左欄每一步各量一次（對位那一步：三點收起來 / 打開各一次）
    lpane = pg._left_outer
    while lpane is not None and lpane.master is not pw:
        lpane = lpane.master
    if lpane is not None and getattr(pg, "panels", None):
        from .gui.flake_page import STEPS as _FST
        step0, open0 = getattr(pg, "step", 0), pg.points_open() if hasattr(pg, "points_open") else None
        bits = []
        try:
            for k in range(len(pg.panels)):
                variants = [None]
                if _FST[k][0] == "align" and open0 is not None:
                    variants = [False, True]
                for v in variants:
                    pg.show_step(k)
                    if v is not None:
                        pg.open_points(v, save=False)
                    _upd(root)
                    holder = {}

                    def hide(h_=holder):
                        h_["back"] = unmap_kids(lpane)

                    def show(h_=holder):
                        h_.pop("back")()
                    t = med(hide, show)
                    tag = "" if v is None else ("（三點收起來）" if not v else "（三點打開）")
                    bits.append(f"{k + 1} {_FST[k][1]}{tag} {t:.0f} ms / {count(lpane)} 個")
        finally:
            if open0 is not None:
                pg.open_points(open0, save=False)
            pg.show_step(step0)
            _upd(root)
        out.append("左欄每一步：" + "、".join(bits))
    cv = pg.canvas.cv
    ids = cv.find_withtag("photo")
    if ids:
        for i in ids:
            cv.itemconfigure(i, state="hidden")
        try:
            t = med(f.grid_remove, f.grid)
        finally:
            for i in ids:
                cv.itemconfigure(i, state="normal")
        out.append(f"照片藏起來時整頁 {t:.0f} ms（{len(ids)} 張圖；差很多 = 照片重貼最花時間）")
    return out


def _profile_print(title, fn, root, top=12):
    """v0.56：做一次 fn（含畫面更新到閒下來），印出總時間和最花時間的函式（magic 裡的、Tk 的回呼）。→ fn 的結果。"""
    import cProfile
    import pstats
    pr = cProfile.Profile()
    t0 = time.perf_counter()
    pr.enable()
    try:
        out = fn()
        _upd(root)
    finally:
        pr.disable()
    total = (time.perf_counter() - t0) * 1000
    st = pstats.Stats(pr)
    rows = []
    for (f, line, name), (cc, nc, tt, ct, callers) in st.stats.items():
        short = f.replace("\\", "/")
        if "/magic/" in short:
            short = "magic/" + short.split("/magic/", 1)[1]
        elif "tkinter" in short or "PIL" in short or "numpy" in short:
            short = os.path.basename(os.path.dirname(short)) + "/" + os.path.basename(short)
        else:
            continue
        if "selftest.py" in short:
            continue
        rows.append((ct, tt, nc, f"{short}:{line} {name}"))
    rows.sort(reverse=True)
    print(f"  ⏱ 剖析「{title}」共 {total:.0f} ms；最花時間（含裡面呼叫的 / 自己）：", flush=True)
    for ct, tt, nc, where in rows[:top]:
        print(f"      {ct * 1000:6.0f} ms / {tt * 1000:5.0f} ms（{nc} 次）{where}", flush=True)
    selfs = sorted(rows, key=lambda r: -r[1])[:6]
    print("      自己最花時間：" + "；".join(f"{w.split(' ', 1)[-1]} {tt * 1000:.0f} ms" for ct, tt, nc, w in selfs),
          flush=True)
    return out


PANE_NAMES = ("左", "中", "右")


WIDGET_WARN = 150          # 一頁顯示中的元件超過這個數 → 報告標「偏多」（只提醒；每個元件切頁時約 0.6–0.9 ms）


USER_PC_RATIO = 2.2      # v0.64：你的電腦切換機台約是雲端 Windows 的幾倍（v0.64.0 收更新和雲端逐欄比：1.7–2.5 倍）
USER_PC_LIMIT = 150


def speed_bench(parent, root, n=100, reps=5):
    """v0.64：這台電腦的速度基準：一個框裡 n 個 Label 顯示一次（grid → 畫好）要幾 ms（reps 次的中位數）。
    雲端和你的電腦都量，比一比就知道你的電腦慢幾倍（雲端每台測試機快慢不一樣，固定倍數會不準）。
    v0.122：視窗縮小 / 藏起來的時候什麼都不會畫（量到 0 ms）→ 回傳 None = 量不到。"""
    import tkinter as tk
    if not is_shown(root):
        return None
    f = tk.Frame(parent)
    try:
        for i in range(n):
            tk.Label(f, text=f"基準 {i}", anchor="w").grid(row=i // 10, column=i % 10, sticky="w")
        ts = []
        for _ in range(reps):
            f.place(x=0, y=0)
            f.lower()                                        # 藏在現在這一頁下面（看不到）
            _upd(root)
            f.place_forget()
            _upd(root)
            t = time.perf_counter()
            f.place(x=0, y=0)
            f.lower()
            _upd(root)
            ts.append((time.perf_counter() - t) * 1000)
            f.place_forget()
        return sorted(ts)[len(ts) // 2] if is_shown(root) else None
    finally:
        f.destroy()
        _upd(root)


def user_pc_ratio(cloud_bench, baseline=None, scale=None):
    """雲端換算成你電腦的倍數 = scale × 你電腦的速度基準 ÷ 雲端這台的速度基準（magic/perf_baseline.json）。
    速度基準只看「100 個元件顯示一次」，比真的切換頁面更吃電腦的差別，所以乘上 scale（用實際量到的校正過）。
    沒有記錄或量不到 → 固定的 USER_PC_RATIO。倍數限制在 1.2–8。→ (倍數, 說明)"""
    if baseline is None or scale is None:
        try:
            import json as _json
            p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "perf_baseline.json")
            with open(p, encoding="utf-8") as fh_:
                d_ = _json.load(fh_)
        except Exception:
            d_ = {}
        if baseline is None:
            baseline = float(d_.get("user_bench_ms") or 0)
        if scale is None:
            scale = float(d_.get("scale") or 1.0)
    if baseline and cloud_bench and cloud_bench > 0:
        r = min(8.0, max(1.2, scale * baseline / cloud_bench))
        return r, f"{scale:g} × 你電腦的速度基準 {baseline:.1f} ms ÷ 這台雲端 {cloud_bench:.1f} ms"
    return USER_PC_RATIO, "固定倍數；兩邊逐欄比過約 1.7–2.5 倍"


def page_medians(moves_ms, outlier=3.0):
    """每一頁「切到這頁的幾次」的中位數（ms），慢的在前。比全部切換中位數慢 outlier 倍以上的那幾次
    （測試機偶發卡住、防毒、記憶體回收）不算；那一頁全部都很慢就照算。→ [(頁, ms)]"""
    allv = sorted(float(v) for (a, b), v in (moves_ms or []) if a is not None and b is not None)
    if not allv:
        return []
    mid = allv[len(allv) // 2]
    to = {}
    for (a, b), v in (moves_ms or []):
        if a is not None and b is not None:
            to.setdefault(b, []).append(float(v))
    out = []
    for b, vals in to.items():
        keep = sorted(v for v in vals if not mid or v <= outlier * mid) or sorted(vals)
        n = len(keep)
        med = keep[n // 2] if n % 2 else (keep[n // 2 - 1] + keep[n // 2]) / 2
        out.append((b, med))
    out.sort(key=lambda r: (-r[1], r[0]))
    return out


NEAR_LIMIT = 0.85            # v0.123：估計超過門檻的這麼多倍就先提醒


def cloud_warning(lines):
    """雲端（GitHub Actions）：有 ⚠ 的速度估計也寫成 run 頁面最上面的提醒（::warning::），不用翻 log 才看得到。只提醒，不會讓測試失敗。"""
    hit = next((ln.strip() for ln in lines if "⚠" in ln and "用你電腦的速度估" in ln), "")
    if hit and os.environ.get("GITHUB_ACTIONS"):
        print(f"::warning title=切換速度::{hit}", flush=True)
    return hit


def user_pc_estimate(moves_ms, panes=None, ratio=USER_PC_RATIO, limit=USER_PC_LIMIT, why=None):
    """v0.64：雲端 Windows 量到的切換時間 × ratio = 估計在你電腦上要多久；超過 limit 標「⚠」，
    不用等收更新才發現哪一頁會超過。只提醒，不會讓雲端測試失敗（雲端照樣用放寬的門檻）。
    每一頁用「切到這頁的幾次」的中位數估（雲端測試機偶爾一次卡 100 ms 以上，用最慢的一次會每次都喊）。
    moves_ms：[((從哪頁, 切到哪頁), ms)]；panes：每頁每欄（ms, 元件數），用來寫那頁的元件數。"""
    counts = {}
    for (a, b), _v in (moves_ms or []):
        if a is not None and b is not None:
            counts[b] = counts.get(b, 0) + 1
    meds = page_medians(moves_ms)                    # 偶發卡住（比全部的中位數慢 3 倍以上）的那幾次不算
    if not meds:
        return []
    rows = [(med * ratio, b, counts.get(b, 0)) for b, med in meds]
    rows.sort(key=lambda r: (-r[0], r[1]))
    e0, b0, _n = rows[0]
    over = [r for r in rows if r[0] > limit]
    why = why or "兩邊逐欄比過約 1.7–2.5 倍"
    out = [f"    用你電腦的速度估（雲端每頁切換的中位數 × {ratio:.2g}；{why}）：最慢 切到 {b0} 約 {e0:.0f} ms"
           + (f"　⚠ 超過 {limit} ms，收更新可能會沒過" if over else
              f"　⚠ 快到 {limit} ms 了：你電腦忙的時候可能過不了，先讓這頁瘦一點（v0.121.0 估 147 ms，收的時候就壓線）" if e0 > NEAR_LIMIT * limit
              else f"　✓ 在 {limit} ms 內")]
    for e, b, n in over[:5]:
        cells = (panes or {}).get(b) or []
        tot = sum(int(c) for _t, c in cells)
        out.append(f"      ⚠ 切到 {b} 約 {e:.0f} ms（{n} 次的中位數）" + (f"；這頁 {tot} 個元件" if tot else ""))
    return out


def widget_rank(panes, top=5):
    """v0.63：元件最多的幾頁（切過去要畫的元件數 = 左 + 中 + 右），超過 WIDGET_WARN 標「⚠ 偏多」。
    每次收更新超標的頁都不一樣 → 先把元件最多的頁瘦下來，不用等超標才一頁一頁抓。只提醒，不會讓測試失敗。"""
    rows = []
    for key, cells in (panes or {}).items():
        tot = sum(int(c) for _t, c in cells)
        rows.append((tot, key, cells))
    if not rows:
        return []
    rows.sort(key=lambda r: (-r[0], r[1]))
    out = [f"    元件最多的 {min(top, len(rows))} 頁（切過去要畫的元件；超過 {WIDGET_WARN} 個先瘦下來，比較不會超過切換門檻）："]
    for tot, key, cells in rows[:top]:
        parts = "、".join(f"{n} {c}" for n, (_t, c) in zip(("左", "中", "右") if len(cells) > 1 else ("整頁",), cells))
        out.append(f"      {key:8s} {tot} 個（{parts}）" + ("　⚠ 偏多" if tot > WIDGET_WARN else ""))
    return out


def _perf_hint(stats, moves_ms, lim_sw, bg_ms, lim_bg, lim_anim):
    """v0.59：流暢度沒過時摘要寫的幾行：最慢的是切到哪一頁（從哪一頁）、那一頁哪一欄最花時間（Flake 再細分）、
    背景計算 / 蝕刻動畫超過多少。給收更新的最後幾行用（不用往上捲找）。"""
    out = []
    mv = [(a, b, v) for (a, b), v in moves_ms if a is not None]
    if mv:
        a, b, v = max(mv, key=lambda t: t[2])
        if v > lim_sw:
            line = f"最慢的是切到 {b}（從 {a} 切過去）{v:.0f} ms（門檻 {lim_sw:.0f}）"
            cells = (stats.get("panes") or {}).get(b) or []
            if cells:
                i = max(range(len(cells)), key=lambda j: cells[j][0])
                nm = PANE_NAMES[i] if len(cells) > 1 else "整頁"
                line += f"；那一頁最花時間的一欄：{nm} {cells[i][0]:.0f} ms / {cells[i][1]} 個元件"
            out.append(line)
            if b == "Flake":
                parts = [ln for ln in stats.get("flake_parts") or []
                         if ln.startswith(("左欄", "中間", "右欄"))]
                if parts:
                    out.append("Flake 細分：" + "、".join(parts))
    if bg_ms > lim_bg:
        out.append(f"背景計算時畫面最多卡住 {bg_ms:.0f} ms（門檻 {lim_bg:.0f}）")
    ag = stats.get("anim_gap", 0) * 1000
    if ag > lim_anim:
        out.append(f"蝕刻動畫最多卡住 {ag:.0f} ms（門檻 {lim_anim:.0f}）：{stats.get('anim_why', '')}")
    r_ = stats.get("pc_ratio")
    if out and r_ and r_ >= PC_SLOW:                     # v0.90：沒過、而且電腦這次本身慢很多 → 放在最前面講（不用翻報告）
        out.insert(0, f"先看這個：電腦這次比平常慢 {r_:.1f} 倍（速度基準 {stats.get('bench') or 0:.0f} ms，不忙的時候 "
                      f"{stats.get('pc_usual') or 0:.0f} ms）。下面超過門檻多半是電腦的關係、不是程式變慢：重新開機後再收一次")
    return out


def _switch_profile(app, root, moves, switch_ms, n_pages=3, top=8):
    """切換最慢的幾頁：每頁從上一頁切進去三次，用 cProfile 找出最花時間的函式（magic 裡的、Tk 的 update）。
    回傳 [(頁, [一行說明…])]。給收更新沒過時看是哪裡慢。"""
    import cProfile
    import pstats
    worst = {}
    for (a, b), v in zip(moves, switch_ms):
        if a is not None:
            worst.setdefault(b, []).append((v, a))
    order = sorted(worst, key=lambda k_: -sorted(x[0] for x in worst[k_])[len(worst[k_]) // 2])[:n_pages]
    out = []
    for key in order:
        frm = max(worst[key])[1]
        pr = cProfile.Profile()
        for _ in range(3):
            app.segment.select(frm)
            _upd(root)
            pr.enable()
            app.segment.select(key)
            _upd(root)
            pr.disable()
        st = pstats.Stats(pr)
        rows = []
        for (fn, line, name), (cc, nc, tt, ct, callers) in st.stats.items():
            short = fn.replace("\\", "/")
            if "/magic/" in short:
                short = "magic/" + short.split("/magic/", 1)[1]
            elif "tkinter" in short:
                short = "tkinter/" + os.path.basename(short)
            else:
                continue
            rows.append((ct, tt, nc, f"{short}:{line} {name}"))
        rows.sort(reverse=True)
        lines = [f"{ct * 1000:6.0f} ms（自己 {tt * 1000:4.0f} ms，{nc} 次）{where}"
                 for ct, tt, nc, where in rows if "selftest.py" not in where][:top]
        out.append((key, lines))
    return out


def _gui_v0640_flakewin(app, root, pump):
    """v0.64：Flake 定位在自己的視窗：按「Flake 定位」打開 / 拉到前面；✕ 只是藏起來（設計還在）；記住位置大小；
    主視窗的頁面不受影響；快捷鍵、復原在 Flake 視窗也能用、給 Flake；導覽要指 Flake 裡的東西會先把視窗打開。
    Mac 還是蓋在主視窗上面（app.flake_win = None）：只測切過去、切回來。"""
    import tkinter as tk
    if app.flake_win is None:
        app.segment.select("Flake")
        _upd(root)
        assert app.flake_shown() and app.current is app.pages["Flake"]
        app.segment.select("PPMS")
        _upd(root)
        assert not app.flake_shown() and app.current is app.pages["PPMS"] and app.main_page is app.pages["PPMS"]
        return "Mac：Flake 蓋在主視窗上面"
    from .gui import tips as _tips
    app.segment.select("PPMS")
    _upd(root)
    pp = app.pages["PPMS"]
    assert app.main_page is pp and app.current is pp
    app.segment.select("Flake")
    _upd(root)
    pg = app.pages["Flake"]
    fw = app.flake_win
    assert app.flake_shown() and app.current is pg and app.main_page is pp, "Flake 視窗打開時主視窗還是原來那一頁"
    assert all(f.winfo_ismapped() for f in pp.frames()), "打開 Flake 視窗不能把主視窗的頁面收起來"
    assert fw.winfo_toplevel() is fw and fw is not root and app.is_main_top(fw) and app.is_main_top(root)
    assert getattr(app, "last_raise_ms", None) is not None
    # ⇆ 並排：Flake 放右邊（只有一個螢幕）或另一個螢幕；之後把兩個視窗放回原本的位置大小
    from .gui.app import monitors as _mons
    geo_r_, geo_f_ = root.geometry(), fw.geometry()
    try:
        msg_ = app.place_side_by_side()
        _upd(root)
        assert isinstance(msg_, str) and msg_, msg_
        if len(_mons(root)) == 1:
            assert fw.winfo_rootx() + fw.winfo_width() >= root.winfo_rootx() + root.winfo_width() - 2, \
                ("並排：Flake 要在主視窗右邊", root.geometry(), fw.geometry())
            assert fw.winfo_rootx() > root.winfo_rootx(), (root.geometry(), fw.geometry())
    finally:
        root.geometry(geo_r_)
        fw.geometry(geo_f_)
        _upd(root)
    # 在 Flake 視窗開的小視窗（開檔、訊息、設定小視窗）掛在 Flake 視窗上；在主視窗開的不變
    from .gui import dialog_owner as _do
    assert _do.owner(app, focus=pg.frame) is fw and _do.owner(app, focus=pp.frames()[0]) is None
    assert _do.owner(app, focus=None) is fw, "焦點不在軟體、現在操作 Flake → 掛 Flake 視窗"
    saved_owner_ = _do.owner
    t_ = tk.Toplevel(root)
    t_.withdraw()
    try:
        _do.owner = lambda app=None, focus="auto": fw
        t_.transient(root)
        assert str(t_.wm_transient()) == str(fw), ("transient(主視窗) 要換成 Flake 視窗", t_.wm_transient())
        t2_ = tk.Toplevel(root)
        t2_.withdraw()
        t2_.transient(t_)                                        # 給的不是主視窗：照原本的
        assert str(t2_.wm_transient()) == str(t_)
        t2_.destroy()
        _do.owner = lambda app=None, focus="auto": None
        t_.transient(root)
        assert str(t_.wm_transient()) == str(root), "在主視窗操作：照原本掛主視窗"
    finally:
        _do.owner = saved_owner_
        t_.destroy()
    # 快捷鍵：主視窗有的 Flake 視窗也要有；在哪個視窗按就給那個視窗的頁面
    for seq in ("<Control-z>", "<Control-y>", "<F5>", "<Control-Tab>"):
        if root.bind(seq):
            assert fw.bind(seq), f"Flake 視窗沒有 {seq}"

    class _E:
        def __init__(self, w):
            self.widget = w
    assert app.page_of_event(_E(pg.frame)) is pg and app.page_of_event(_E(pp.frames()[0])) is pp
    # 點主視窗的三欄 → 現在操作主視窗那一頁；點 Flake 視窗 → Flake
    app._click_window(_E(pp.frames()[0]))
    assert app.current is pp, "點主視窗：現在操作的頁面要換回主視窗那一頁"
    app._click_window(_E(pg.frame))
    assert app.current is pg, "點 Flake 視窗：現在操作的要是 Flake"
    # ✕：藏起來、主視窗那一頁接手；再打開還在、位置大小照上次
    mw_, mh_ = fw.minsize()
    fw.geometry("%dx%d+40+30" % (mw_ + 20, mh_ + 10))           # 比最小視窗大一點（小於最小視窗會被撐大）
    _upd(root)
    app._flake_geo_save()
    geo0 = app.state.get("flake_geo")
    size0 = "%dx%d" % (mw_ + 20, mh_ + 10)
    assert geo0 and geo0.startswith(size0), (geo0, size0)
    app.hide_flake()
    _upd(root)
    assert not app.flake_shown() and app.current is pp, "Flake 視窗按 ✕ 要藏起來、換回主視窗那一頁"
    _tips.reveal(pg.frame)                                     # 導覽 / 功能搜尋要指 Flake 裡的東西：先打開
    _upd(root)
    assert app.flake_shown() and app.current is pg, "要指 Flake 裡的東西時，Flake 視窗要自己打開"
    assert fw.geometry().startswith(size0), (fw.geometry(), size0)
    # 主視窗切別頁：Flake 視窗留著，主視窗拉到前面
    app.segment.select("Etching")
    _upd(root)
    assert app.flake_shown() and app.main_page is app.pages["Etching"] and app.current is app.pages["Etching"]
    assert not any(f.winfo_ismapped() for f in pp.frames()), "主視窗換頁：舊的那一頁要收起來"
    app.hide_flake()
    _upd(root)
    try:
        assert isinstance(fw, tk.Toplevel)
    finally:
        app.state.pop("flake_geo", None)
    return "Flake 獨立視窗"


def _gui_v0970(app, root, pump):
    """v0.97：慢的電腦上換字不會被誤折成兩行（切掉）；AFM 每一段的標題畫在一張畫布上，按鈕、點整列照樣能展開 / 收起。"""
    import tkinter as tk
    from .gui import theme as _T97
    from .gui.widgets import WrapRow as _WR, fit_label as _fl
    # 1. 換了比較長的字、主執行緒剛好在忙（計時器比重排先到）：放得下一行就不能折（v0.96.0 收更新 18:42 沒過的那個）
    top = tk.Toplevel(root)
    try:
        top.geometry("860x200+40+40")
        row = _WR(top, bg=_T97.CARD, padx=0)
        row.pack(fill="x")
        row.add(tk.Label(row, text="左邊的字", font=_T97.font(9)))
        lab = tk.Label(row, text="① 短", bg=_T97.CARD, font=_T97.font(9, "bold"))
        row.add(lab, side="right")
        _fl(lab)
        pump(lambda: False, 0.2)
        one = lab.winfo_reqheight()
        for busy in (0.0, 0.04):
            lab.configure(text="① 短")
            pump(lambda: False, 0.1)
            lab.configure(text="③ 代入你的數字　（第 10 / 10 步）")
            time.sleep(busy)
            pump(lambda: False, 0.2)
            assert lab.winfo_reqheight() == one and lab.winfo_height() >= one, \
                (busy, lab.winfo_reqheight(), lab.winfo_height(), one, lab.cget("wraplength"))
        # 以前折錯了的（或視窗從很窄變寬）：放得下就放回一行；真的放不下一整排時還是要折，而且那一排跟著變高
        top.geometry("120x200")
        pump(lambda: False, 0.4)
        assert lab.winfo_reqheight() > one and lab.winfo_height() + 1 >= lab.winfo_reqheight(), \
            ("窄的時候要折行、不能切掉", lab.winfo_height(), lab.winfo_reqheight())
        top.geometry("860x200")
        assert pump(lambda: lab.winfo_reqheight() == one, 3), "變寬後要放回一行"
    finally:
        top.destroy()
    # 2. AFM 的標題列：真的按鈕還在（說明、導覽找得到），點按鈕、點標題都是展開 / 收起；備註放不下就縮短、滑鼠說明看全文
    app.switch("AFM")
    _upd(root)
    pg = app.pages["AFM"]
    was = {k: pg._fold_parts[k]["open"] for k in pg._fold_parts}
    try:
        h = pg._fold_parts["tools"]["row"]
        btn = pg._fold_parts["tools"]["btn"]
        pg.toggle_fold("tools", False, save=False)
        _upd(root)
        h.redraw()
        x0, y0, x1, y1 = h.box_of(btn)
        assert h.winfo_height() >= y1 - 1 and btn.cget("text").startswith("▸"), (h.winfo_height(), y1)
        h.event_generate("<Button-1>", x=int((x0 + x1) / 2), y=int((y0 + y1) / 2))
        _upd(root)
        assert pg._fold_parts["tools"]["open"] and btn.cget("text").startswith("▾") and not h.note, "點按鈕只能切換一次"
        h.event_generate("<Button-1>", x=8, y=5)
        _upd(root)
        assert not pg._fold_parts["tools"]["open"] and "色盤" in h.note
        full = h.note
        h.set_note("很長的備註" * 40)
        h.redraw()
        drawn = [str(h.itemcget(i, "text")) for i in h.find_all() if h.type(i) == "text"]
        assert h.note not in drawn and h.note in h._tip_text, drawn   # 縮短（或完全放不下就不畫），全文在滑鼠說明
        assert h.title in drawn or h.title in h._tip_text, drawn
        h.set_note(full)
        ch = pg.calib_body.winfo_ismapped()
        pg.calib_head.event_generate("<Button-1>", x=8, y=5)
        _upd(root)
        assert pg.calib_body.winfo_ismapped() != ch
        pg.toggle_calib(ch, save=False)
        # 3. 沒有警告就不排那一行；有警告排在細節下面
        old = pg.res_warn.cget("text")
        pg.res_warn.configure(text="")
        pg._place_warn()
        assert not pg.res_warn.winfo_manager()
        pg._show_detail()
        pg.res_warn.configure(text="⚠ 測試")
        pg._place_warn()
        _upd(root)
        assert pg.res_box.pack_slaves()[-1] is pg.res_warn
        pg._show_detail()
        assert pg.res_box.pack_slaves()[-1] is pg.res_warn
        pg.res_warn.configure(text=old)
        pg._place_warn()
    finally:
        for k, v in was.items():
            pg.toggle_fold(k, bool(v), save=False)


def _walk_all(w):
    yield w
    for c in w.winfo_children():
        yield from _walk_all(c)


def _gui_v0990(app, root, pump):
    """v0.99：參數標題列、蝕刻紀錄的標題和按鈕列畫在畫布上（放不下換行、選單從按鈕下面跳出來）；很重的頁面分段建。"""
    import tkinter as tk
    from tkinter import ttk
    from .gui.canvas_bars import SectionHead as _SH
    from .gui.canvas_rows import menu_xy as _mxy
    from .gui import app as _ap
    # 1. 標題列：寬的時候一行；窄的時候按鈕換到第二行，標題、按鈕都看得到、不超出
    top = tk.Toplevel(root)
    try:
        top.geometry("1400x200+40+40")                       # 字很寬的電腦也一定放得下一行
        h = _SH(top, "弱局域化 / 反弱局域化（HLN）", "∿")
        h.pack(fill="x")
        hits = []
        bs = [h.add(ttk.Button(h, text=t, command=lambda t=t: hits.append(t))) for t in ("★ 範本", "↶", "恢復預設")]
        pump(lambda: False, 0.2)
        one = h.winfo_height()
        ys = {h.box_of(b)[1] for b in bs}
        assert max(h.box_of(b)[3] for b in bs) <= one and h.box_of(bs[0])[1] < 4, "夠寬的時候按鈕要和標題同一行"
        assert len(ys) == 1 and h.box_of(bs[0])[0] < h.box_of(bs[1])[0] < h.box_of(bs[2])[0], "一行、照加的順序"
        title_r = max(h.bbox(i)[2] for i in h.find_all() if h.type(i) == "text" and h.itemcget(i, "text") == h.title)
        need = title_r + h.winfo_width() - h.box_of(bs[0])[0]     # 一行要多寬（照這台的字型算：寫死 300 在 Mac、Linux 剛好放得下）
        top.geometry(f"{int(need) - 20}x200")
        assert pump(lambda: h.winfo_width() < need - 10, 3), (h.winfo_width(), need)
        pump(lambda: False, 0.3)
        w = h.winfo_width()
        assert h.winfo_height() > one, "放不下要換到第二行"
        for b in bs:
            x0, y0, x1, y1 = h.box_of(b)
            assert x0 >= 0 and x1 <= w and y1 <= h.winfo_height(), (b.cget("text"), h.box_of(b), w, h.winfo_height())
        for b in bs:
            x0, y0, x1, y1 = h.box_of(b)
            h.event_generate("<Button-1>", x=int((x0 + x1) / 2), y=int((y0 + y1) / 2))
        _upd(root)
        assert hits == ["★ 範本", "↶", "恢復預設"], hits
        x, y = _mxy(bs[0])                                    # 選單的位置 = 畫出來的那顆的左下角
        assert x == h.winfo_rootx() + int(h.box_of(bs[0])[0]) and y == h.winfo_rooty() + int(h.box_of(bs[0])[3])
        h.chip.set("3 筆")
        _upd(root)
        assert "3 筆" in [str(h.itemcget(i, "text")) for i in h.find_all() if h.type(i) == "text"]
    finally:
        top.destroy()
    # 2. 換分析：標題列跟著換；蝕刻紀錄的按鈕列畫出來、按得到
    app.switch("PPMS")
    _upd(root)
    pg = app.pages["PPMS"]
    assert pg.p_head.title in [a_.name for a_ in app.analyses["PPMS"]] and pg.p_head.icon, pg.p_head.title
    assert pg.p_head.box_of(pg.tpl_btn) and pg.p_head.box_of(pg.undo_btn)
    app.switch("Etching")
    _upd(root)
    rp = app.pages["Etching"].data
    assert rp.head.box_of(next(b for b, _s in rp.head.items)) and rp.bar2.box_of(rp.more_btn)
    assert rp.bar2.winfo_height() >= max(bx[3] for bx, _b in rp.bar2.boxes) - 1, "按鈕列不能被切掉"
    # 提示列：同一頁、同一個寬度再切回來，不能再量一次字（以前每次切頁都量十幾次）
    gb = next((w_ for w_ in _walk_all(root) if type(w_).__name__ == "GuideBar"), None)
    if gb is not None and gb.winfo_ismapped() and gb._font is not None:
        for k_ in ("PPMS", "Etching", "PPMS", "Etching"):
            app.switch(k_)
            _upd(root)
            pump(lambda: False, 0.05)
        real_f, n_ = gb._font, []

        class _F:
            def measure(self, t):
                n_.append(t)
                return real_f.measure(t)
        gb._font = _F()
        try:
            for k_ in ("PPMS", "Etching"):
                app.switch(k_)
                _upd(root)
        finally:
            gb._font = real_f
        assert not n_, ("切回同一頁又量了一次字", len(n_))
    # 3. 分段建：背景只建了幾段就點過去 → 剩下的當場建完；建到一半的不會出現在 app.pages
    from .gui.afm_page import AfmPage as _Afm
    from .gui.flake_page import FlakePage as _Fl
    for key, cls, few in (("AFM", _Afm, 3), ("Flake", _Fl, 4), ("Raman", None, 3), ("Etching", None, 2)):
        keep, old = app.pages, app._partial
        app.pages, app._partial = {k: v for k, v in keep.items() if k != key}, {}
        st0 = app.state.get("pages", {}).get(key)
        p = None
        try:
            n = 0
            while app._prebuild_part(key):
                n += 1
                assert key not in app.pages and key in app._partial
                if n >= few:
                    break
            assert n == few and app._partial[key]._building is not None, (key, n, "要分成好幾段")
            p = app._partial[key]
            p.finish_build()
            assert p._building is None and not p.build_more() and len(p.frames()) >= 1
        finally:
            app.pages, app._partial = keep, old
            if p is not None:
                for f in p.frames():
                    f.destroy()
            if st0 is not None:
                app.state["pages"][key] = st0
    assert _ap.PREBUILD_PART_MS < _ap.PREBUILD_STEP_MS


def _gui_v0640_filehead(app, root, pump):
    """v0.64：量測頁中欄、AFM 左欄上面兩行畫在一張畫布上（FileHead）：按鈕畫出來、點了 = 真的按鈕；路徑從前面省略。"""
    from .gui.canvas_bars import FileHead
    app.segment.select("PPMS")
    _upd(root)
    pp = app.pages["PPMS"]
    head = pp.data.head
    assert isinstance(head, FileHead) and pump(lambda: head.winfo_width() > 1, 3)
    head.redraw()
    labs_ = [str(b.cget("text")) for b, _l in head.items]
    for want_ in ("選資料夾", "選檔案", "↻", "?"):
        assert want_ in labs_, (want_, labs_)
    btn_ = next(b for b, _l in head.items if str(b.cget("text")) == "選檔案")
    assert head.box_of(btn_) is not None and not btn_.winfo_ismapped(), "按鈕畫在畫布上（真的不排出來）"
    called_ = []
    saved_ = pp.data.pick_files
    pp.data.pick_files = lambda: called_.append(1)
    try:
        btn_.configure(command=lambda: pp.data.pick_files())
        b_ = head.box_of(btn_)
        head._click(_MouseEv((b_[0] + b_[2]) / 2, (b_[1] + b_[3]) / 2))
        assert called_ == [1], "點畫出來的「選檔案」= 按真的按鈕"
    finally:
        pp.data.pick_files = saved_
        btn_.configure(command=pp.data.pick_files)
    long_ = "C:\\" + "\\".join(f"很長的資料夾名稱{i}" for i in range(12))
    head.set_path(long_)
    head.redraw()
    t_ = head.path_text()
    assert t_.startswith("…") and long_.endswith(t_[1:]), ("路徑太長要從前面省略", t_)
    head.set_path(pp.data.folder or "（還沒有選資料夾）")
    pp.data.count.set("3 個檔案")
    assert pp.data.count.cget("text") == "3 個檔案"
    af = app.pages["AFM"]
    assert isinstance(af.head, FileHead) and any(b is af.recent_btn for b, _l in af.head.items)
    return "檔案列畫布"


def _gui_v0670_aux(app, root, pump):
    """v0.67.0（使用者 2026-12-17「輔助分析功能都改成有按鈕讓我手動外加，有時候只想看原始圖」）：
    圖上方「輔助：」：資料庫的峰位、其他背景方法、找 Tc、紀錄編號預設關，按一下加上（和參數的勾選框同一個、Ctrl+Z）；記住常開的。"""
    page = app.pages["Raman"]
    app.segment.select("Raman")
    page.features.select("背景扣除")
    page.data.select_all()
    gen0 = page.gen
    page.plot()
    pump(lambda: page.gen > gen0 and page.busy is None, 30)
    items = page.aux_items()
    keys = {k: on for k, _l, on, _t in items}
    fav = app.settings.get("aux_on") or {}
    assert "aux_compare" in keys and keys["aux_compare"] is bool(fav.get("aux_compare", False)), items
    assert page.right.aux_row.winfo_manager() and page.right.aux_row.items, "圖上方要有「輔助：」那一列"
    assert all(getattr(b, "_tip_text", "") for b, _s in page.right.aux_row.items), "輔助按鈕要有說明"
    was = keys["aux_compare"]
    try:
        assert page.toggle_aux("aux_compare") is (not was)
        pump(lambda: False, 0.3)
        assert dict((k, on) for k, _l, on, _t in page.aux_items())["aux_compare"] is (not was)
        assert app.settings["aux_on"]["aux_compare"] is (not was), "記住常開的"
        b0 = page.right.aux_row.items[0][0]
        assert b0.cget("text").startswith("✓ " if not was else "＋ "), b0.cget("text")
    finally:
        page.toggle_aux("aux_compare", was)
        pump(lambda: False, 0.3)


def _gui_v0680(app, root, pump):
    """v0.68.0（使用者 2026-12-18）：☆ 簡單 / ☰ 完整；樣品標籤和 LowTempAnalysis 共用（YEEP_DATA 指到暫存，不碰真的檔）。"""
    from .yeep_core import sampletags as STG, tmpfiles as TMPF
    # ---- 簡單模式：沒有「輔助：」、↺ 回到初始藏起來；切回完整都回來
    page = app.pages["Raman"]
    app.segment.select("Raman")
    page.features.select("背景扣除")
    page.data.select_all()
    gen0 = page.gen
    page.plot()
    pump(lambda: page.gen > gen0 and page.busy is None, 30)
    assert app.state.get("ui_mode") == "完整", "自我測試是完整模式"
    assert page.right.aux_row.winfo_manager(), "完整模式有「輔助：」"
    try:
        app.set_ui_mode("簡單")
        pump(lambda: False, 0.3)
        assert app.ui_simple() and app.mode_btn.cget("text").startswith("☆")
        assert not page.right.aux_row.winfo_manager(), "簡單模式不顯示「輔助：」"
        assert page.right.reset_btn in page.right.style_head.hidden, "簡單模式藏 ↺ 回到初始"
    finally:
        app.set_ui_mode("完整")
        pump(lambda: False, 0.3)
    assert page.right.aux_row.winfo_manager() and page.right.reset_btn not in page.right.style_head.hidden
    assert app.mode_btn.cget("text") in ("☰ 完整", "☰")
    # ---- 樣品標籤
    d = TMPF.mkdtemp("magic_stags_")
    old = os.environ.get("YEEP_DATA")
    os.environ["YEEP_DATA"] = d
    try:
        app.segment.select("Samples")
        pump(lambda: False, 0.3)
        pg = app.pages["Samples"]
        s = _sample_with_steps(pg, pump)
        pg.refresh_list(select=s["key"])
        assert pump(lambda: pg.sample is s, 5)
        assert pg.tags_of(s) == []
        assert pg.set_tags(s, "論文、降溫 2") == []
        assert STG.get(s["label"]) == ["論文", "降溫 2"], "LowTempAnalysis 讀得到一樣的"
        _upd(root)
        assert "＃" in str(pg.tree.item(s["key"], "values")[0]), pg.tree.item(s["key"], "values")
        assert getattr(pg, "_tags_btn", None) is not None and pg._tags_btn._tip_text
        pg.filter_var.set("#降溫")
        pg.refresh_list()
        assert list(pg.tree.get_children()) == [s["key"]], pg.tree.get_children()
        pg.filter_var.set("-#降溫")
        pg.refresh_list()
        assert s["key"] not in pg.tree.get_children()
        pg.filter_var.set("")
        STG.set_tags(s["label"], ["別的軟體加的"], by="LowTempAnalysis")       # 另一個軟體改了 → 這邊看到
        assert pg.tags_of(s) == ["別的軟體加的"]
        pg.set_tags(s, [])
        pg.refresh_list(select=s["key"])
    finally:
        if old is None:
            os.environ.pop("YEEP_DATA", None)
        else:
            os.environ["YEEP_DATA"] = old
        TMPF.remove(d)


def _gui_v0720(app, root, pump):
    """v0.72.0：樣品概況「閘極與幾何」（電容、n 每伏特、W×L、樣品座）；小視窗存回紀錄檔；PPMS 參數空白時用卡上的 W、L。"""
    import copy as _copy
    from .fab import gate as G
    app.segment.select("Samples")
    pump(lambda: False, 0.3)
    pg = app.pages["Samples"]
    s = _sample_with_steps(pg, pump)
    pg.refresh_list(select=s["key"])
    assert pump(lambda: pg.sample is s, 5)
    before = _copy.deepcopy((pg.record(s) or {}).get("gate"))
    try:
        assert getattr(pg, "_gate_btn", None) is not None and pg._gate_btn._tip_text, "概況有「✎ 閘極與幾何」"
        texts = [str(w.cget("text")) for w in pg.body.winfo_children() if w.winfo_class() == "Label"]
        assert any(t.startswith("底閘") and "nF/cm²" in t for t in texts), texts
        dlg = pg.edit_gate(s)
        _upd(root)
        try:
            dlg.v["bg"]["t_nm"].set("285")
            dlg.v["tg"]["on"].set(True)
            dlg.v["tg"]["material"].set("Al2O3")
            dlg._mat_picked("tg")
            assert dlg.v["tg"]["eps"].get() == "9", "選 Al2O3 → ε 帶 9"
            dlg.v["tg"]["t_nm"].set("30")
            dlg.w.set("abc")
            _upd(root)
            assert "不是數字" in dlg.err.cget("text"), "W 打錯字有說哪一格"
            dlg.w.set("2")
            dlg.l.set("6")
            dlg.holder.set("parallel")
            dlg.update_calc()
            assert dlg.err.cget("text") == "" and "L/W = 3" in dlg.geo_out.cget("text"), dlg.geo_out.cget("text")
            assert "y 垂直樣品" in dlg.geo_out.cget("text")
            _audit_window(dlg, "閘極與幾何小視窗", root)
            dlg.save()
        finally:
            if dlg.winfo_exists():
                dlg.destroy()
        _upd(root)
        g = G.settings(pg.record(s))
        assert g["bg"]["t_nm"] == 285 and g["tg"]["eps"] == 9 and g["w_um"] == 2 and g["holder"] == "parallel", g
        assert R_load(s["path"]).get("gate", {}).get("w_um") == 2, "存進紀錄檔"
        # ---- PPMS：W、L 空白 + 檔名有樣品編號 → 用卡上的；有填 → 照填的
        ppms = app.page("PPMS")
        p = ppms._sample_geometry({"w_um": None, "l_um": None}, [f"/x/{s['label']}_By_2K.dat"])
        assert (p["w_um"], p["l_um"]) == (2, 6), p
        assert "垂直樣品" in app.status_var.get(), app.status_var.get()
        p = ppms._sample_geometry({"w_um": 5.0, "l_um": 1.0}, [f"/x/{s['label']}_By_2K.dat"])
        assert (p["w_um"], p["l_um"]) == (5.0, 1.0), "有填就照填的"
        p = ppms._sample_geometry({"w_um": None, "l_um": None}, ["/x/zzz_nothing.dat"])
        assert p["w_um"] is None, "對不到樣品就不動"
    finally:
        rec = pg.lib.preview(s)
        if before is None:
            rec.pop("gate", None)
        else:
            rec["gate"] = before
        from .fab import records as _R
        _R.save(rec, s["path"])
        s["rec"] = rec
        s.pop("rec_preview", None)
        pg.refresh_list(select=s["key"])
        pump(lambda: False, 0.2)


def _gui_v0730(app, root, pump):
    """v0.73.0：樣品頁「⇢ Raman 依步驟比較」找得到同一片的光譜、按下去切到 Raman 選好分析和檔案；
    Hc2 的「磁場方向」和檔名磁場軸 + 樣品座不合時，狀態列提醒（不自動改參數）。"""
    import copy as _copy
    import numpy as np
    folder = TMP.mkdtemp(prefix="magic_ramansteps_")
    sp = app.pages["Samples"]
    rpg = app.page("Raman")
    prev = getattr(rpg.data, "folder", None)
    s = _sample_with_steps(sp, pump)
    before = _copy.deepcopy((sp.record(s) or {}).get("gate"))
    try:
        xr = np.arange(1100.0, 3000.0, 2.0)
        paths = []
        for name, g in (("transfer", 1582), ("anneal", 1586), ("etch", 1590)):
            y = 1800 + 300 * 49 / ((xr - g) ** 2 + 49) + 900 * 225 / ((xr - (g + 1096)) ** 2 + 225)
            fp = os.path.join(folder, f"{s['label']}_{name}.txt")
            with open(fp, "w", encoding="utf-8") as f:
                f.write("Raman shift (cm-1) Intensity\n" + "\n".join(f"{a:.2f} {b:.3f}" for a, b in zip(xr, y)) + "\n")
            paths.append(fp)
        rpg.data.set_folder(folder)
        pump(lambda: False, 0.2)
        rel = [(folder, p) for p in paths] + [("/elsewhere", "/elsewhere/x.dat")]
        rm = sp.raman_files(rel)
        assert sorted(rm) == sorted(paths), rm
        app.segment.select("Samples")
        pump(lambda: False, 0.2)
        pg = sp.open_raman_steps(rm)
        assert pump(lambda: sorted(pg.data.selected_paths()) == sorted(paths), 5), pg.data.selected_paths()
        assert pg.current is not None and pg.current.name == "依製程步驟比較（同一片）", pg.current
        assert app.current is pg, "切到 Raman 頁"
        # ---- Hc2 磁場方向：平行板 + 檔名 By → ⊥；選 ∥ 就提醒
        app.segment.select("Samples")
        pump(lambda: False, 0.2)
        rec = sp.lib.preview(s)
        rec.setdefault("gate", {})["holder"] = "parallel"
        from .fab import records as _R
        _R.save(rec, s["path"])
        s["rec"] = rec
        ppms = app.page("PPMS")
        from .ppms import hc2 as _hc2
        app.status("—")
        rel = ppms._check_orient({"orient": _hc2.ORIENT[1]}, [f"/x/{s['label']}_By_Hc2.dat"])
        assert rel == "⊥", rel
        assert "確認一下" in app.status_var.get(), app.status_var.get()
        app.status("—")
        assert ppms._check_orient({"orient": _hc2.ORIENT[0]}, [f"/x/{s['label']}_By_Hc2.dat"]) == "⊥"
        assert "確認一下" not in app.status_var.get(), "選對了不吵"
    finally:
        rec = sp.lib.preview(s)
        if before is None:
            rec.pop("gate", None)
        else:
            rec["gate"] = before
        from .fab import records as _R
        _R.save(rec, s["path"])
        s["rec"] = rec
        s.pop("rec_preview", None)
        if prev:
            rpg.data.set_folder(prev)
        shutil.rmtree(folder, ignore_errors=True)
        app.segment.select("Samples")
        pump(lambda: False, 0.2)


def _gui_v0740(app, root, pump):
    """v0.74.0：樣品概況「量測結果」：匯出記下的 result.json、LowTempAnalysis 的 .mtres.json → 重要數字一行 + 最近幾筆。"""
    import json as _json
    folder = TMP.mkdtemp(prefix="magic_results_")
    sp = app.pages["Samples"]
    old_log = list(app.state.get("results_log") or [])
    try:
        s = _sample_with_steps(sp, pump)
        lab = s["label"]
        mt = os.path.join(folder, "PPMS", "20261218_R-T", "result.json")
        os.makedirs(os.path.dirname(mt))
        with open(mt, "w", encoding="utf-8") as f:
            _json.dump({"software": "Magic Tool", "version": "0.74.0", "time": "2026-12-18 10:00:00", "instrument": "PPMS",
                        "analysis": "R–T 與 Tc", "params": {}, "sources": [{"path": f"/x/{lab}_RT.dat"}],
                        "summary": {}, "card": [["Tc（50%）", "7.20 K"], ["RRR", "12.3"]], "format": "magic-sample-result",
                        "schema": 2, "provenance": {"app": "Magic Tool"}}, f, ensure_ascii=False)
        with open(os.path.join(folder, f"{lab}_run3_Ic.mtres.json"), "w", encoding="utf-8") as f:
            _json.dump({"format": "magic-sample-result", "schema": 2, "created": "2026-12-18T11:00:00+08:00",
                        "provenance": {"app": "LowTempAnalysis", "db_path": "/db/x.db"},
                        "analysis": {"name": "切換電流", "category": "2D"},
                        "results": {"cards": [{"label": "Ic+ 最大", "value": "1.28 mA"}]}}, f, ensure_ascii=False)
        app.state["results_log"] = [mt]
        app.state.setdefault("export_dirs", {})["result_LTA_test"] = folder
        sp.refresh_list(select=s["key"])
        assert pump(lambda: sp.sample is s, 5)
        assert pump(lambda: getattr(sp, "results", None) is not None, 10), "背景找結果要回來"
        assert len(sp.results) == 2, [e["analysis"] for e in sp.results]
        hi = sp._res_hi.cget("text")
        assert "Tc 7.20 K" in hi and "RRR 12.3" in hi and "Ic 1.28 mA" in hi, hi
        texts = [str(w.cget("text")) for r in sp._res_box.winfo_children() if r.winfo_class() == "Frame"
                 for w in r.winfo_children()]
        assert "↻ 重現" in texts and texts.count("資料夾") == 2, texts
        _upd(root)
        sp.refresh_list(select=s["key"])
        pump(lambda: False, 0.3)
    finally:
        app.state["results_log"] = old_log
        (app.state.get("export_dirs") or {}).pop("result_LTA_test", None)
        shutil.rmtree(folder, ignore_errors=True)


def R_load(path):
    import json as _json
    with open(path, encoding="utf-8") as f:
        return _json.load(f)


def _gui_v0640(app, root, pump):
    """v0.64：輸入框點進去游標放最後（全部的輸入框）、展開 / 收起點整列、狀態列長訊息看全文 + 最近 30 則。"""
    import tkinter as tk
    from tkinter import ttk
    from .gui import caret
    assert caret.installed(root), "App.__init__ 要套用 caret.install（全部的輸入框）"
    # ---- 1. 游標放最後：滑鼠點進來（這一下拿到焦點）→ 最後；已經在打字的框再點 → 照點的位置；程式自己全選的不動
    win = tk.Toplevel(root)
    try:
        win.geometry("+40+40")
        other = ttk.Entry(win, width=20)
        other.pack()
        ent = ttk.Entry(win, width=30)
        ent.pack()
        cb = ttk.Combobox(win, values=["a", "b"], width=20)
        cb.pack()
        txt = tk.Text(win, width=30, height=4)
        txt.pack()
        ent.insert(0, "abcdefghij")
        cb.set("combobox 文字")
        txt.insert("1.0", "第一行\n第二行")
        win.update()
        win.focus_force()
        def has_focus(w):
            return str(root.tk.call("focus")) == str(w)
        for w, n in ((ent, len("abcdefghij")), (cb, len("combobox 文字"))):
            other.focus_force()
            win.update()
            cx, cy = max(4, w.winfo_width() // 4), w.winfo_height() // 2     # 文字那一塊（不是下拉的箭頭）
            w.event_generate("<ButtonPress-1>", x=cx, y=cy)
            w.event_generate("<ButtonRelease-1>", x=cx, y=cy)
            pump(lambda: False, 0.15)                          # 不等 FocusIn（視窗管理員慢的時候會晚到或不來）
            if w.index("insert") != n:                         # 沒過：把為什麼印出來（雲端才會發生的時候看得到）
                raise AssertionError(
                    f"點進輸入框游標要在最後（{w.winfo_class()}：{w.index('insert')} / {n}）；"
                    f"點進來={getattr(w, '_caret_click_in', None)}、按下時間差="
                    f"{__import__('time').monotonic() - getattr(w, '_caret_press_t', 0.0):.2f}s、焦點={root.tk.call('focus')}、"
                    f"已套用={caret.installed(root)}、綁定={root.bind_class(w.winfo_class(), '<ButtonPress-1>')!r}、"
                    f"bindtags={w.bindtags()}")
            assert not w.selection_present(), "點進去不要全選"
        ent.focus_force()                                     # 已經在打字：再點一下照點的位置（不會又跳到最後）
        win.update()
        ent.icursor(2)
        if has_focus(ent):                                    # 這台有給焦點才測得到「已經在打字」
            tq = 9_000_000                                    # 事件時間隔很久：不要被當成雙擊（雙擊會選整個字、游標在字尾）
            ent.event_generate("<ButtonPress-1>", x=3, y=ent.winfo_height() // 2, time=tq)
            ent.event_generate("<ButtonRelease-1>", x=3, y=ent.winfo_height() // 2, time=tq + 10)
            pump(lambda: False, 0.15)
            assert ent.index("insert") != len("abcdefghij"), "已經在打字的框再點一下不能跳到最後"
        other.focus_force()                                   # 程式自己 focus + 全選（改名小視窗那種）：不改
        win.update()
        ent.focus_set()
        ent.select_range(0, "end")
        pump(lambda: False, 0.2)
        assert ent.selection_present(), "程式自己全選的（例如改名）不能被清掉"
        other.focus_force()                                   # 多行的框（看得到最後一行）點進來也放最後
        win.update()
        txt.event_generate("<ButtonPress-1>", x=3, y=3)
        txt.event_generate("<ButtonRelease-1>", x=3, y=3)
        pump(lambda: False, 0.15)
        assert txt.compare("insert", "==", "end-1c"), f"多行的框（看得到最後一行）也放最後：{txt.index('insert')}"
        ro = ttk.Combobox(win, values=["x"], state="readonly")
        assert caret.to_end(ro) is False, "唯讀的下拉選單不動"
    finally:
        win.destroy()
    # ---- 2. 展開 / 收起點整列：參數的「進階設定」那一列空白處、圖上面那一列空白處
    app.segment.select("PPMS")
    pump(lambda: False, 0.3)
    pp = app.pages["PPMS"]
    pan = pp.panel()
    if pan is None or pan.adv_btn is None:                   # 有「進階設定」的分析（R–T 與 Tc）
        pp.features.select("R–T 與 Tc")
        pump(lambda: False, 0.3)
        pan = pp.panel()
    assert pan is not None and pan.adv_btn is not None, "找不到有「進階設定」的參數面板"
    was = pan.adv_open
    _upd(root)
    ab_ = pan.box_of("_adv")                                  # v0.64：參數表是一個 Canvas，「▸ 進階設定」那一列整列都能點
    assert ab_ is not None and ab_[2] - ab_[0] > 100, ab_
    pan.event_generate("<Button-1>", x=int(ab_[2]) - 3, y=int((ab_[1] + ab_[3]) / 2))
    _upd(root)
    assert pan.adv_open is not was, "點「進階設定」那一列的空白處要展開 / 收起"
    ab_ = pan.box_of("_adv")
    pan.event_generate("<Button-1>", x=int(ab_[2]) - 3, y=int((ab_[1] + ab_[3]) / 2))
    _upd(root)
    assert pan.adv_open is was, "再點一下要回去"
    fp = pp.right
    assert fp.style_head.winfo_ismapped(), "圖上面那一列（圖標題與樣式）要看得到"
    was = bool(app.view.get("style_open", False))
    fp.style_head.event_generate("<Button-1>", x=fp.style_head.winfo_width() - 3, y=3)
    _upd(root)
    assert bool(app.view.get("style_open", False)) is not was and bool(fp.style_bar.winfo_ismapped()) is not was, \
        "點圖上面那一列的空白處要打開 / 收起圖標題與樣式"
    fp.toggle_style()
    _upd(root)
    assert bool(app.view.get("style_open", False)) is was
    # ---- 3. 狀態列：長訊息滑鼠停上去看全文；點一下列出最近 30 則
    long_msg = "自我測試：這是一則很長很長的狀態列訊息，" * 8 + "最後面的字"
    for i in range(35):
        app.status(f"自我測試訊息 {i}")
    app.status(long_msg, "warn")
    assert long_msg in app.status_lab._tip_text and "最近 30 則" in app.status_lab._tip_text
    assert len(app.status_log) == 30, len(app.status_log)
    app.status_lab.event_generate("<Button-1>")
    _upd(root)
    dlg = app._status_dlg
    try:
        assert dlg is not None and dlg.winfo_exists(), "點狀態列要打開最近的訊息"
        body = dlg.text.get("1.0", "end")
        assert "最後面的字" in body and body.index("最後面的字") < body.index("自我測試訊息 34"), "新的在上面、全文"
        assert "自我測試訊息 4\n" not in body, "只留最近 30 則"
        assert app.open_status_log() is dlg, "已經開著：拿到前面，不要再開一個"
        _audit_window(dlg, "最近的訊息（狀態列）", root)
        assert dlg.copy() and "最後面的字" in root.clipboard_get()
    finally:
        dlg.destroy()
        app.status("")
    # ---- v0.79：狀態列右鍵的「複製診斷」「匯出設定」；表格點欄位排序、Ctrl+C 複製
    from . import __version__ as _ver
    from .gui import status_history as SH
    from .gui.widgets import tree_copy_text, tree_resort, tree_sort, tree_tools
    assert "右鍵" in SH.tip_text("")
    assert f"v{_ver}" in SH.copy_diag(app) and f"v{_ver}" in root.clipboard_get()
    d = TMP.mkdtemp(prefix="magic_v079_")
    try:
        z = SH.export_settings(app, os.path.join(d, "pack.zip"))
        assert z and os.path.getsize(z) > 0
        from .core import portable
        got = portable.read(z)
        assert portable.SETTINGS in got and portable.STATE in got
        assert got[portable.SETTINGS] == portable.scrub(got[portable.SETTINGS]), "匯出的設定不能帶金鑰、網址"
    finally:
        TMP.remove(d)
        app.status("")
    from tkinter import ttk as _ttk
    tv = _ttk.Treeview(root, columns=("a", "b"), show="headings")
    try:
        tv.heading("a", text="名稱")
        tv.heading("b", text="數字")
        tree_tools(tv)
        for name, num in (("x", "10"), ("y", "9"), ("z", "2.5")):
            tv.insert("", "end", iid=name, values=(name, num))
        tree_sort(tv, "b")
        assert list(tv.get_children()) == ["z", "y", "x"], "數字要照大小排（不是照字）"
        assert str(tv.heading("b", "text")).endswith("▴") and str(tv.heading("a", "text")) == "名稱"
        tree_sort(tv, "b", True)
        assert list(tv.get_children()) == ["x", "y", "z"]
        tv.insert("", "end", iid="w", values=("w", "100"))
        tree_resort(tv)
        assert tv.get_children()[0] == "w", "清單重填後照上次的欄位再排"
        tv.selection_set("y")
        assert tree_copy_text(tv) == "名稱\t數字\ny\t9", "複製的欄位名稱不帶排序箭頭"
    finally:
        tv.destroy()
    # ---- v0.83：背景正在建的頁面說的話記在它自己那一頁（不會出現在現在這一頁的狀態列）；它的圖等顯示才畫
    cur_key = getattr(app.current, "key", None)
    other = next(k for k in ("SQUID", "PPMS", "Raman") if k != cur_key)
    op = app.page(other)
    shown0 = app.status_var.get()
    app._prebuilding = other
    try:
        app.status("背景頁面的訊息（測試）", "ok")
        assert app.status_var.get() == shown0, "背景在建的頁面不能改現在這一頁的狀態列"
        assert app._page_status[other][0] == "背景頁面的訊息（測試）"
        app.status("背景頁面出錯（測試）", "error")
        assert app.status_var.get() == "背景頁面出錯（測試）", "錯誤還是要馬上看得到"
        op._plot_pending = False
        job0 = op._plot_job
        op.schedule_plot(0)
        assert op._plot_pending and op._plot_job is job0, "背景在建的頁面先不畫圖"
    finally:
        app._prebuilding = None
        op._plot_pending = False
        app.status("")
    from .gui import app as _appmod
    app._input_seen, app._last_input = True, time.monotonic()
    try:
        assert app._prebuild() is None                      # 使用者正在操作：不會卡住、也不會出錯（頁面都建好了就直接結束）
        assert app.prompts is False, "自我測試裡預建不能等使用者停下來（會延到測試等畫面的時候才建，變成 TkStuck）"
        import inspect
        assert "self.prompts and getattr(self, \"_input_seen\"" in inspect.getsource(type(app)._prebuild)
    finally:
        app._input_seen = False
    assert _appmod.PREBUILD_IDLE_HEAVY_S > _appmod.PREBUILD_IDLE_S > 0 and "Flake" in _appmod.PREBUILD_HEAVY
    # v0.91：建完一頁要先讓排版做完（after_idle）再空 PREBUILD_STEP_MS，才建下一頁（慢的電腦上才不會六頁連著建、中間沒空檔）
    seen91, real_pre = [], app._prebuild
    at91 = {}

    def mark91(k):
        seen91.append(k)
        at91[k] = time.perf_counter()
    app._prebuild = lambda: mark91("prebuild")
    try:
        root.after_idle(lambda: mark91("idle"))
        app._prebuild_next()
        _upd(root)
        t91 = time.perf_counter()
        while "prebuild" not in seen91 and time.perf_counter() - t91 < 3:
            _upd(root)
            time.sleep(0.01)
        assert seen91 == ["idle", "prebuild"], seen91
        # v0.104：直接量中間空了多久（以前看「更新一次畫面後還沒建」，電腦慢、更新一次超過 200 ms 時會誤判）
        assert at91["prebuild"] - at91["idle"] >= _appmod.PREBUILD_STEP_MS / 1000 * 0.9, f"還沒空 {_appmod.PREBUILD_STEP_MS} ms 就建下一頁了：{at91}"
    finally:
        app._prebuild = real_pre
    # v0.94：很高的視窗（4K、100%）第一次排出來，文字結果照比例給高一點；1500×900 這種一般大小不動
    from .core.panes import tall_pane as _tall
    from .gui import theme as _T94
    fp94 = app.pages["PPMS"].right
    saved94 = (fp94._txt_auto, getattr(fp94, "_txt_h", None), fp94.vpaned.winfo_height, fp94.vpaned.set_sash)
    moved94 = []
    empty94, mgr94 = fp94._empty, fp94._txtf.winfo_manager
    try:
        fp94._empty = False                                  # 這一頁現在有沒有圖都測得到
        fp94._txtf.winfo_manager = lambda: "panedwindow"
        fp94.vpaned.set_sash = lambda i, pos: moved94.append((i, pos))
        fp94._txt_auto = False
        fp94.vpaned.winfo_height = lambda: _T94.px(1600)
        fp94._auto_txt_h()
        want94 = _tall(_T94.px(1600), _T94.px(120))
        assert fp94._txt_auto and moved94 == [(0, _T94.px(1600) - want94)] and fp94._txt_h == want94, (moved94, want94)
        fp94._auto_txt_h()
        assert len(moved94) == 1, "只做一次：之後使用者自己拖的高度照他的"
        fp94._txt_auto, moved94[:] = False, []
        fp94.vpaned.winfo_height = lambda: _T94.px(640)
        fp94._auto_txt_h()
        assert fp94._txt_auto and not moved94, "一般大小的視窗不能動分隔線"
    finally:
        fp94._txt_auto, fp94.vpaned.winfo_height, fp94.vpaned.set_sash = saved94[0], saved94[2], saved94[3]
        fp94._empty, fp94._txtf.winfo_manager = empty94, mgr94
        if saved94[1] is None:
            fp94.__dict__.pop("_txt_h", None)
        else:
            fp94._txt_h = saved94[1]
    from .gui.page import blank_reason
    assert blank_reason("⚠ 沒有填線寬的 1 筆不列入（編號 1）\n\n選到的紀錄都沒有線寬。新增紀錄時填線寬。") == "選到的紀錄都沒有線寬。新增紀錄時填線寬。"
    assert blank_reason("", ["資料太少"]) == "資料太少" and blank_reason("") == "" and len(blank_reason("字" * 500)) == 120
    from .gui import help_cards as _HC
    assert _HC.TOC_FLIPS >= 2
    # ---- v0.85：畫不出來的功能在清單上變淡、寫原因；換資料就清掉。寬螢幕預設欄寬。
    from .gui import theme as _T
    fl = op.features
    name0 = fl.items[0].name
    try:
        fl.set_blocked({name0: "選到的紀錄都沒有線寬"})
        _upd(root)
        assert fl.blocked == {name0: "選到的紀錄都沒有線寬"} and fl.cards[name0], "清單要重畫"
        texts = [fl.itemcget(i, "text") for i in fl.find_all() if fl.type(i) == "text"]
        assert any(t.startswith("⚠ 選到的紀錄") for t in texts), texts[:6]
        assert fl.selected in fl.cards
    finally:
        fl.set_blocked({})
    assert not any(str(fl.itemcget(i, "text")).startswith("⚠ ") for i in fl.find_all() if fl.type(i) == "text")

    class _A:
        name = name0
    old_b = (getattr(op, "_blocked_sig", None), dict(getattr(op, "_blocked", {})))
    try:
        op._mark_blocked(_A, "原因一", [])
        assert op._blocked == {name0: "原因一"} and fl.blocked == {name0: "原因一"}
        op._mark_blocked(_A, "", [])
        assert op._blocked == {} and fl.blocked == {}, "後來畫得出來就拿掉"
        op._mark_blocked(_A, "原因二", [])

        class _It:
            path, data = "別的檔案", None
        op._mark_blocked(type("B", (), {"name": "不存在的功能"}), "", [_It()])
        assert op._blocked == {}, "換了資料，之前的記號全部清掉"
    finally:
        op._blocked_sig, op._blocked = old_b
        fl.set_blocked(op._blocked)
    assert _appmod.wide_sashes(1500, 290, 470) is None and _appmod.wide_sashes(_T.px(3800), 290, 470) == [464, 1216]
    assert _appmod.sash_untouched([300, 780], 290, 470) and not _appmod.sash_untouched([420, 1100], 290, 470)
    assert isinstance(power_info(lambda: b"GUID: 381b  (Balanced)"), str)
    # ---- v0.87：「Flake 定位」開自己的視窗，不算選取：主視窗亮的分頁還是底下那一頁
    if getattr(app, "flake_win", None) is not None and getattr(app, "main_page", None) is not None:
        mk_, shown_ = app.main_page.key, app.flake_shown()
        app.switch("Flake")
        _upd(root)
        assert app.current.key == "Flake" and app.segment.buttons[app.segment.active][0] == mk_, "主視窗的分頁要亮底下那一頁"
        assert app.guide_page() in (app.current, app.main_page)
        app.switch("Flake")                                  # 再按一次（拉回前面）也不能把分頁亮成 Flake
        assert app.segment.buttons[app.segment.active][0] == mk_
        app.segment.select(mk_)                              # 亮著的那一頁再被選：要真的切回主視窗那一頁（程式裡很多地方這樣跳頁）
        _upd(root)
        assert app.current is app.main_page, "亮著的分頁再按一次要切回主視窗那一頁"
        app.switch("Flake")
        app.switch(mk_)
        _upd(root)
        assert app.current is app.main_page and app.segment.buttons[app.segment.active][0] == mk_
        if not shown_:
            try:
                app.flake_win.withdraw()
            except Exception:
                pass
        _upd(root)
    from .gui import app as _appmod2
    assert set(_appmod2.DEMO_FIRST) == {"PPMS", "SQUID", "Raman"}
    op._clear_old_result()
    assert op.last is None
    # ---- v0.86：背景頁面畫完圖的訊息不出現在現在這一頁
    shown1 = app.status_var.get()
    op._say_done("背景頁面：完成（測試）")
    assert app.status_var.get() == shown1 and app._page_status[other][0] == "背景頁面：完成（測試）"
    app.current._say_done("這一頁：完成（測試）") if hasattr(app.current, "_say_done") else None
    app.status("")
    # ---- v0.85：樣品示意圖的寬度在兩個值之間來回（捲軸出現 / 消失）不能一直重畫
    from .gui import samples_page as _SP
    sp_ = app.page("Samples")
    if getattr(sp_, "vis", None):
        v_ = sp_.vis
        keep_ = {k: v_.get(k) for k in ("w", "w_last", "w_t", "w_flips", "w_lock")}
        calls_ = []
        real_ = (sp_._vis_apply_size, sp_._vis_draw)
        sp_._vis_apply_size, sp_._vis_draw = (lambda: None), (lambda: calls_.append(v_["w"]))
        try:
            v_.update(w=600, w_last=-99, w_t=0.0, w_flips=0, w_lock=None)
            for _ in range(12):
                sp_._vis_resize(585)
                sp_._vis_resize(600)
            assert len(calls_) <= _SP.VIS_FLIPS + 2 and v_["w"] == 585, (calls_, v_["w"])
            n_ = len(calls_)
            sp_._vis_resize(600)
            assert len(calls_) == n_, "鎖住之後同樣的寬度不再重畫"
            sp_._vis_resize(720)
            assert calls_[-1] == 720 and v_["w_lock"] is None, "視窗真的改大小要照樣重畫"
        finally:
            sp_._vis_apply_size, sp_._vis_draw = real_
            v_.update(keep_)


def _gui_v0630(app, root, pump):
    """v0.63：離線優先（待送清單、右上角 ☁、離線模式、連上網路自動補送、送不出去的可以移除）。
    不連網：網路檢查、送出都換成假的；待送清單放暫存資料夾。"""
    from .core import offline as OF
    off = app.offline
    old = (off.probe, off.handlers, off.outbox, bool(off.mode()))
    off.outbox = OF.Outbox(os.path.join(TMP.mkdtemp(prefix="magic_v063_"), "ob.json"))
    sent, net = [], {"ok": False}
    off.handlers = {"etch_append": lambda p: sent.append(p["rec"]["Record ID"]),
                    "etch_update": lambda p: sent.append("u:" + p["rid"]),
                    "etch_delete": lambda p: sent.append("d:" + p["rid"])}
    off.probe = lambda: net["ok"]

    def quiet():
        return pump(lambda: not off._busy, 8)
    dlg = None
    try:
        off.set_mode(False)
        quiet()
        _upd(root)
        assert bool(off.badge.winfo_manager()) == bool(off.badge_text()), "☁ 有沒有顯示要和待送的數量一致"
        off.queue_etch("etch_append", rec={"Record ID": "syn1", "Sample": "SynthA", "Date": "2026-01-01"})
        off.queue_etch("etch_append", rec={"Record ID": "syn2", "Sample": "SynthB"})
        off.queue_etch("etch_update", rec={"Record ID": "syn2", "Sample": "SynthB2"}, rid="syn2")     # 還沒送的：直接改
        off.queue_etch("etch_delete", rid="syn1", old={"Record ID": "syn1"})                        # 還沒送的：直接拿掉
        assert [j["payload"]["rec"]["Sample"] for j in off.outbox.pending()] == ["SynthB2"], off.outbox.all()
        _upd(root)

        def shows(word):
            """右上角 ☁ 寫著 word；窄視窗 / 125%、150% 上方工具列縮起來時放不下 → 不顯示，改看狀態列右下角常駐的 ☁。"""
            full = off.badge_text(compact=False)
            if word not in full:
                return False
            if app._head_compact:
                lab = getattr(app, "net_lab", None)
                return not off.badge.winfo_ismapped() and (lab is None or lab.cget("text") == off.status_text()
                                                           or off._flash is not None)
            return off.badge.winfo_ismapped() and off.badge.cget("text") == full
        assert shows("待送"), (off.badge.cget("text"), off.badge_text(compact=False))
        # 沒網路：留著，標「離線」
        off.tick()
        assert quiet()
        assert off.net is False and len(off.outbox) == 1 and shows("離線："), off.badge_text(compact=False)
        dlg = off.open_dialog()
        _upd(root)
        assert "SynthB2" in dlg.text.get("1.0", "end") and "連不上" in dlg.head.cget("text")
        _audit_window(dlg, "待送清單", root)
        # 離線模式：不檢查網路、不送
        dlg.mode_var.set(True)
        off.set_mode(True)
        net["ok"] = True
        off.tick()
        _upd(root)
        assert OF.forced() and not off._busy and len(off.outbox) == 1 and shows("離線模式"), off.badge_text(compact=False)
        from .yeep_core import netstate as _NS                 # 同一台電腦共用的開關（LowTempAnalysis 也一起），狀態列右下角常駐
        assert _NS.offline_mode() and "離線模式" in app.net_lab.cget("text") and "1 筆待同步" in app.net_lab.cget("text"), \
            app.net_lab.cget("text")
        # 待同步摘要（和 LowTempAnalysis 共用）：自己的寫進 queues/magic.json；排超過 7 天的提醒一次；看得到 LowTempAnalysis 排隊的
        import time as _time
        from .yeep_core import sharedqueue as _SQ
        _mine = _SQ.read("magic") or {"items": []}
        assert any("SynthB2" in x["label"] for x in _mine["items"]), _mine
        with off.outbox._lock:
            off.outbox.jobs[0]["time"] = _time.strftime("%Y-%m-%d %H:%M", _time.localtime(_time.time() - 10 * 86400))
        off._sq_sig = None
        off.refresh()
        assert "超過 7 天" in off.stale_note and "超過 7 天" in app.status_var.get(), (off.stale_note, app.status_var.get())
        app.status("")
        off.refresh()
        assert app.status_var.get() == "", "同一批只提醒一次：" + app.status_var.get()
        _SQ.write("lta", [{"kind": "Telegram 通知", "t": _time.time(), "label": "SynthRun 7 量完了"}])
        dlg.fill()
        body = dlg.text.get("1.0", "end")
        assert "LowTempAnalysis" in body and "SynthRun 7" in body and "超過 7 天" in dlg.head.cget("text"), body
        _audit_window(dlg, "待送清單（有 LowTempAnalysis 的）", root)
        _SQ.write("lta", [])
        # 離線模式開著、你按「⇪ 現在送出」：這次照常連網送出（和 LowTempAnalysis 的「立刻同步」一樣），送完還是離線模式
        assert off.send_now()
        assert pump(lambda: len(off.outbox) == 0 and not off._busy, 8), off.outbox.all()
        assert sent == ["syn2"] and off.mode() and _NS.offline_mode(), sent
        assert "已連線，補送" in app.net_lab.cget("text"), app.net_lab.cget("text")    # 從離線恢復：短暫提示
        OF.allow_for(0)
        assert OF.forced(), "按的那次送完要回到不連網"
        off._flash = None
        off.refresh()
        assert not any("蝕刻" in x["kind"] for x in (_SQ.read("magic") or {"items": []})["items"]), "送完了：摘要裡不能還有"
        # 關掉離線模式 → 馬上送
        off.set_mode(False)
        assert pump(lambda: len(off.outbox) == 0 and not off._busy, 8), off.outbox.all()
        assert sent == ["syn2"] and off.net is True, sent        # 剛剛按的那次已經送了：不會重送
        _upd(root)
        assert bool(off.badge.winfo_manager()) == bool(off.badge_text()), off.badge_text(compact=False)
        # 不是網路的錯：標成送不出去（不自動再送），可以從清單移除
        def bad(p):
            raise ValueError("Google Sheet 裡找不到對應的那一列")
        off.handlers["etch_append"] = bad
        off.queue_etch("etch_append", rec={"Record ID": "syn3", "Sample": "SynthC"})
        assert off.send_now()
        assert pump(lambda: not off._busy and bool(off.outbox.failed()), 8)
        _upd(root)
        assert shows("送不出去"), off.badge_text(compact=False)
        dlg.fill()
        assert "送不出去" in dlg.text.get("1.0", "end") and dlg.rm_btn.instate(["!disabled"])
        _audit_window(dlg, "待送清單（有送不出去的）", root)
        dlg.remove_failed()
        assert len(off.outbox) == 0
        dlg.destroy()
        dlg = None
        # ⚙ 設定 → 連線與更新的「離線模式」
        from .gui.settings_dialog import SettingsDialog
        sd = SettingsDialog(app)
        _upd(root)
        assert sd.vars["_offline"].get() is False
        sd.vars["_offline"].set(True)
        sd.save()
        assert OF.mode(fresh=True) is True and OF.forced() and "offline_mode" not in app.state, \
            "v0.64：離線模式只存在共用的 network.json（gui_state.json 不再存一份）"
        off.set_mode(False)
        assert not OF.forced()
    finally:
        if dlg is not None:
            try:
                dlg.destroy()
            except Exception:
                pass
        quiet()
        off.probe, off.handlers, off.outbox = old[:3]
        off.set_mode(old[3])
        off.refresh()


def widget_texts(w):
    """這個元件和它裡面所有元件上的字（Label、按鈕、勾選框…）。"""
    out = []
    try:
        t = w.cget("text")
        if t:
            out.append(str(t))
    except Exception:
        pass
    try:
        kids = w.winfo_children()
    except Exception:
        kids = []
    for k in kids:
        out += widget_texts(k)
    return out


def _gui_help_refs(app, root, pump):
    """說明對照實際介面（v0.63，使用者要求）：說明卡片、導覽、搜尋、訊息裡寫的「⚙ 設定 →「分頁」勾「選項」」
    要真的有那個分頁、那個選項。避免介面改了說明沒跟著改（yeep_core/helprefs.py，和 LowTempAnalysis 共用）。"""
    from .gui.settings_dialog import SettingsDialog
    from .yeep_core import helprefs as H
    sd = SettingsDialog(app)
    try:
        _upd(root)
        texts = {name: widget_texts(fr) for name, fr in sd._tabs.items()}
    finally:
        sd.destroy()
    src = H.scan_sources(os.path.dirname(os.path.abspath(__file__)))
    refs = sum(len(H.find_refs(t, list(texts))) for _, t in src)
    bad = H.check(src, texts)
    assert not bad, "說明和介面對不上（改介面時說明也要改）：\n" + "\n".join(f"{w}：{m}" for w, m in bad[:20])
    assert refs >= 10, f"只找到 {refs} 個「⚙ 設定 →」：掃描的範圍不對？"


def _gui_v0540(app, root, pump):
    """v0.54：研究日誌（匯入舊資料、記一筆 → 自動寫進「日誌」分頁、時間軸、雙擊跳到那一步）、contact 之前一定要有 marker、
    常用頁（右鍵 ★）、Ctrl+Tab 回到上一頁。全部用假的試算表（不連網路）。"""
    import tempfile
    from .etching.gsync import GspreadSheet
    from .fab import steps as K
    from .gui import samples_edit as SE
    from .testdata import FakeWorksheet
    from .yeep_core import journal as J
    sp = app.page("Samples")
    app.segment.select("Samples")
    _upd(root)
    if sp.lib is None or not sp.lib.samples:
        from .testdata import write_samples
        ps = write_samples(TMP.mkdtemp(prefix="magic_v054_"))
        sp.save_cfg(root=ps["root"], sheet="", user="tester")
        assert pump(lambda: not sp.scanning and sp.lib is not None, 20)
    ws = FakeWorksheet([], title=J.SHEET_NAME)
    sp.journal_writer = lambda: GspreadSheet(ws)
    sp.can_sync = lambda: True
    s960 = None
    try:
        # ---- 日誌視窗：排版、匯入舊資料（每顆一筆，寫進「日誌」分頁）
        jw = sp.open_journal()
        _upd(root)
        _audit_window(jw, "研究日誌", root)
        n = jw.import_old(answer=True)
        assert n >= 3, f"舊資料應該每顆樣品一筆：{n}"
        assert pump(lambda: not sp.journal.pending(), 20), f"日誌沒有送出：{sp.journal.last_error}"
        vals = ws.get_all_values()
        assert vals[0][:len(J.COLUMNS)] == J.COLUMNS and len(vals) - 1 >= n, vals[:2]
        assert jw.import_old(answer=True) == 0, "舊資料匯入第二次不能重複"
        # ---- v0.63 ⇣ 貼上蝕刻結果：從蝕刻紀錄表選一筆 → 結果卡 ＋ 計算過程附到那顆樣品的日誌（合成的紀錄）
        import json as _json
        import pandas as _pd
        from .gui.journal_window import EtchResultView, PickEtchDialog

        def raw_(step):
            return _json.dumps({"material": "hBN", "steps": "30", "sio2_method": "afm_step", "sio2_step": "20",
                                "mat_method": "inside", "mat_before": "30", "mat_step": step, "sample_kind": "test"})
        base_ = {"Material": "hBN", "Method": "ICP-RIE", "Gas": "SF6", "Power": "30W", "Pressure": "10 mTorr"}
        edf = _pd.DataFrame([dict(base_, **{"#": 1, "DateTime": "2026-12-01 10:00", "R_hBN(nm/sec)": 1.0,
                                            "Etched through": True, "Raw inputs": raw_("35"), "Record ID": "syn-e1"}),
                             dict(base_, **{"#": 2, "DateTime": "2026-12-02 10:00", "R_hBN(nm/sec)": 0.4,
                                            "Etched through": False, "Raw inputs": raw_("12"), "Record ID": "syn-e2"})])
        lab0 = sp.lib.samples[0]["label"]
        pk = PickEtchDialog(jw, edf)
        _upd(root)
        _audit_window(pk, "貼上蝕刻結果", root)
        assert pk.tree.get_children()[0] == "2", "最新的蝕刻紀錄要在最上面"
        assert pk.tree.set("1", "st") == "⚠" and pk.tree.set("1", "r").startswith("≥") and pk.tree.set("2", "st") == "✓"
        pk.sample_var.set(lab0)
        e_ = pk.ok("1")
        assert e_ and e_["kind"] == "etch_result" and "已蝕穿" in e_["raw"] and e_["samples"] == [lab0], e_
        assert any(x.get("id") == e_["id"] for x in sp.journal.all())
        jw.fill()
        _upd(root)
        iid_ = next(i for i, x in jw.items.items() if x.get("id") == e_["id"])
        jw.tree.selection_set(iid_)
        v_ = jw.jump()
        assert isinstance(v_, EtchResultView) and "計算方法與過程" in v_.text.get("1.0", "end")
        _audit_window(v_, "日誌裡的蝕刻結果", root)
        assert v_.copy() == root.clipboard_get()
        v_.destroy()
        e2_, err_ = jw.add_etch(lab0, {"#": 3, "Raw inputs": ""})      # 舊格式：說原因，不會當掉
        assert e2_ is None and "算不出來" in err_, err_
        assert pump(lambda: not sp.journal.pending(), 20), f"日誌沒有送出：{sp.journal.last_error}"
        # ---- 新樣品（沒有任何步驟）：先記 contact 要擋下來；marker 之後才可以
        s960 = sp.create_sample("960", "Tri-TaS2", "2026-12-07", None)
        _upd(root)
        rec = sp.record(s960)
        ed = SE.StepEditor(sp, s960, rec, None, None)
        names = [f"{K.icon(k)} {K.label(k)}" for k in ed.kinds]
        ed.kind_var.set(names[ed.kinds.index("contact")])
        ed._build_body()
        ed.save()
        assert ed.winfo_exists() and "marker" in ed.err.cget("text"), "還沒有 marker 就記 contact 要擋下來"
        ed.kind_var.set(names[ed.kinds.index("marker")])
        ed._build_body()
        ed.save()
        _upd(root)
        assert not ed.winfo_exists() and [x["kind"] for x in sp.record(s960)["steps"]] == ["marker"]
        rec = sp.record(s960)
        ed = SE.StepEditor(sp, s960, rec, None, rec["steps"][-1]["id"])
        ed.kind_var.set(names[ed.kinds.index("contact")])
        ed._build_body()
        ed.save()
        _upd(root)
        assert [x["kind"] for x in sp.record(s960)["steps"]] == ["marker", "contact"], "marker 之後的 contact 要存得進去"
        mine = J.for_sample(sp.journal.all(), sp.owner(sp.record(s960)), "960")
        kinds = [e["kind"] for e in mine]
        assert "new_sample" in kinds and "marker" in kinds and "contact" in kinds, kinds
        ce = next(e for e in mine if e["kind"] == "contact")
        assert ce["aligns"] == 1 and ce["author"], ce
        assert pump(lambda: not sp.journal.pending(), 20), sp.journal.last_error
        assert any(r[J.FIELDS.index("id")] == ce["id"] for r in ws.get_all_values()), "contact 那一筆沒有寫進「日誌」分頁"
        # ---- 改這一步 = 新增一筆取代舊的；刪掉 = 時間軸上不見
        sp.tl.selection_set(sp.record(s960)["steps"][-1]["id"])
        ed = sp.edit_selected_step()
        ed.notes.insert("1.0", "v054 備註")
        ed.save()
        _upd(root)
        mine = J.for_sample(sp.journal.all(), sp.owner(sp.record(s960)), "960")
        ce2 = next(e for e in mine if e["kind"] == "contact")
        assert ce2["supersedes"] == ce["id"] and ce2["note"].startswith("v054"), ce2
        # ---- 時間軸：搜尋 960、雙擊跳到那一步
        jw.find_var.set("960")
        _upd(root)
        iid = next(i for i, e in jw.items.items() if e["id"] == ce2["id"])
        sp.sample = None
        jw.tree.selection_set(iid)
        got = jw.jump()
        _upd(root)
        assert got is not None and sp.sample["label"] == "960" and sp.tl.selection() == (ce2["params"]["step_id"],)
        jw.find_var.set("")
        sp.tl.selection_set(sp.record(s960)["steps"][-1]["id"])
        sp.delete_selected_step(confirm=False)
        _upd(root)
        assert not any(e["kind"] == "contact" for e in J.for_sample(sp.journal.all(), sp.owner(sp.record(s960)), "960"))
        # ---- 自由筆記（想法、組會、文獻）：寫、時間軸看得到、雙擊修改、刪除；格式錯擋下來
        from .gui import journal_window as JW
        from .fab import journal_link as JL_
        nd = jw.new_note("meeting")
        _upd(root)
        assert isinstance(nd, JW.NoteDialog) and nd.kind() == "meeting"
        _audit_window(nd, "研究日誌：寫筆記", root)
        nd.time_var.set("12/7")
        nd.title_var.set("v054 組會")
        assert nd.save() is None and nd.winfo_exists() and "格式" in nd.err.cget("text"), "時間格式錯要擋下來"
        nd.time_var.set("2026-12-07 15:30")
        nd.samples_var.set("960、961")
        nd.links_var.set("https://doi.org/10.1000/xyz  10.1000/abc")
        nd.text.insert("1.0", "討論 960 的 contact\n下週再量")
        assert nd.draft_dirty() and nd.draft_payload()["title"] == "v054 組會"
        e1 = nd.save()
        _upd(root)
        assert e1 is not None and not nd.winfo_exists(), "筆記要存得進去"
        assert e1["kind"] == "meeting" and e1["samples"] == ["960", "961"] and len(e1["links"]) == 2 and e1["raw"] == "v054 組會", e1
        assert pump(lambda: not sp.journal.pending(), 20), sp.journal.last_error
        assert any(r[J.FIELDS.index("id")] == e1["id"] for r in ws.get_all_values()), "筆記沒有寫進「日誌」分頁"
        jw.kind_var.set("自由筆記")
        jw.fill()
        assert [e["id"] for e in jw.items.values()] == [e1["id"]], "篩選「自由筆記」只看到筆記"
        iid = next(iter(jw.items))
        assert "v054 組會" in jw.tree.item(iid, "values")[2] and "討論" in jw.tree.item(iid, "values")[2]
        jw.tree.selection_set(iid)
        ed2 = jw.jump()
        _upd(root)
        assert isinstance(ed2, JW.NoteDialog) and ed2.old["id"] == e1["id"], "雙擊筆記要打開來改"
        _audit_window(ed2, "研究日誌：修改筆記", root)
        ed2.kind_var.set("文獻")
        e2 = ed2.save()
        _upd(root)
        assert e2["supersedes"] == e1["id"] and e2["kind"] == "literature" and e2["note"].startswith("討論")
        assert [e["id"] for e in jw.items.values()] == [e2["id"]], "修改後時間軸只留新的那一筆"
        jw.tree.selection_set(next(iter(jw.items)))
        ed3 = jw.jump()
        assert ed3.delete(confirm=False) is not None and not ed3.winfo_exists()
        _upd(root)
        assert not jw.items, "刪除後時間軸上不見"
        nd = jw.new_note()
        assert nd.save() is None and "至少" in nd.err.cget("text"), "空白的筆記要擋下來"
        assert nd.cancel(confirm=False)
        # ---- 筆記附檔案：只收同步資料夾（樣品根目錄）裡的，存相對路徑
        root_ = sp.cfg.get("root") or ""
        inside = os.path.join(root_, "v054_note_fig.png")
        with open(inside, "wb") as f_:
            f_.write(b"\x89PNG\r\n\x1a\n")
        outside = os.path.join(TMP.mkdtemp(prefix="magic_v054_out_"), "elsewhere.pdf")
        with open(outside, "wb") as f_:
            f_.write(b"%PDF-1.4")
        try:
            nd = jw.new_note("literature")
            _upd(root)
            nd.title_var.set("v054 附檔案")
            assert nd.add_files([inside, outside]) == 1 and "不在同步資料夾" in nd.err.cget("text"), nd.err.cget("text")
            rel_ = JL_.to_rel(inside, JL_.sync_base(root_))
            assert nd.files == [rel_] and not os.path.isabs(rel_) and nd.file_list.size() == 1
            assert os.path.samefile(nd.open_file(0, run=False), inside), "附件要打得開（相對路徑接回同步資料夾）"
            _audit_window(nd, "研究日誌：寫筆記（有附件）", root)
            e3 = nd.save()
            _upd(root)
            assert e3["files"] == [rel_] and "檔案 1" in JL_.line(e3)[2], e3
            # ---- 篩選：樣品、期間
            jw.kind_var.set(JW.KINDS[0][0])
            jw.sample_var.set("960")
            _upd(root)
            assert jw.items and all("960" in e["samples"] for e in jw.items.values()), "樣品篩選只留 960 的"
            jw.sample_var.set("")
            jw.set_period("最近 7 天")
            assert jw.from_var.get() and jw.to_var.get() and any(e["id"] == e3["id"] for e in jw.items.values())
            jw.from_var.set("2000-01-01")
            jw.to_var.set("2000-01-02")
            _upd(root)
            assert not jw.items and jw.period_var.get() == "自訂", "自訂日期：範圍外的不顯示"
            jw.to_var.set("看不懂")
            _upd(root)
            assert "看不懂" in jw.info.cget("text")
            jw.clear_filters()
            _upd(root)
            assert jw.items and not jw.from_var.get() and jw.period_var.get() == JL_.PERIODS[0]
            jw.tree.selection_set(next(i for i, e in jw.items.items() if e["id"] == e3["id"]))
            ed4 = jw.jump()
            assert ed4.files == [rel_] and ed4.remove_file() is False      # 沒選：不會亂刪
            ed4.file_list.selection_set(0)
            assert ed4.remove_file() and ed4.files == []
            assert ed4.delete(confirm=False) is not None
        finally:
            for f_ in (inside, outside):
                try:
                    os.remove(f_)
                except OSError:
                    pass
        jw.kind_var.set(JW.KINDS[0][0])
        jw.fill()
        # ---- v0.55：篩選關掉再開還在（「最近 30 天」重新算日期；自訂的記日期）
        jw.sample_var.set("960")
        jw.set_period("最近 30 天")
        _upd(root)
        jw.destroy()
        _upd(root)
        jw = sp.open_journal()
        _upd(root)
        assert jw.sample_var.get() == "960" and jw.period_var.get() == "最近 30 天", app.state.get("journal_filters")
        assert (jw.from_var.get(), jw.to_var.get()) == JL_.period_range("最近 30 天")
        assert jw.items and all("960" in e["samples"] for e in jw.items.values())
        jw.from_var.set("2026-01-01")
        jw.to_var.set("2026-02-01")
        _upd(root)
        jw.destroy()
        jw = sp.open_journal()
        _upd(root)
        assert jw.period_var.get() == "自訂" and jw.from_var.get() == "2026-01-01" and jw.to_var.get() == "2026-02-01"
        jw.clear_filters()
        assert app.state["journal_filters"]["sample"] == "" and app.state["journal_filters"]["period"] == JL_.PERIODS[0]
        jw.destroy()
        # ---- 常用頁（右鍵 ★）：排到那一組最前面；再按一次取消
        app.toggle_fav("Flake")
        _upd(root)
        keys = [b[0] for b in app.segment.buttons]
        assert keys.index("Flake") < keys.index("Samples"), keys
        assert "★" in app.segment.buttons[keys.index("Flake")][2].cget("text")
        m = app.nav_menu("Flake")
        assert "取消常用頁" in m.entrycget(0, "label")
        m.destroy()
        app.toggle_fav("Flake")
        _upd(root)
        assert [b[0] for b in app.segment.buttons].index("Samples") == 0
        # ---- Ctrl+Tab：回到上一頁
        other = next(k for k in app.keys() if k not in ("Samples", "Flake", "AFM"))
        app.segment.select(other)
        _upd(root)
        app.segment.select("Samples")
        _upd(root)
        app.switch_back()
        _upd(root)
        assert app.state["instrument"] == other, app.state.get("recent_pages")
        # ---- 切回 Flake（大小、視角沒變）：畫布不用整個重畫（切換頁面比較快；收更新時 Flake 最接近 150 ms）
        fp = app.page("Flake")
        app.segment.select("Flake")
        _upd(root)
        pump(lambda: fp.canvas._job is None, 3)
        pump(lambda: False, 0.2)
        s0 = fp.canvas.serial
        app.segment.select("Samples")
        _upd(root)
        app.segment.select("Flake")
        _upd(root)
        pump(lambda: False, 0.1)
        assert fp.canvas.serial == s0, ("切回 Flake 不用整個重畫畫布", s0, fp.canvas.serial, fp.canvas._full_view, fp.canvas.size())
        app.segment.select("Samples")
        _upd(root)
    finally:
        for k in ("journal_writer", "can_sync"):
            sp.__dict__.pop(k, None)
        if s960 is not None and sp.lib is not None:
            try:
                sp.lib.samples.remove(s960)
                os.remove(s960["path"])
            except (ValueError, OSError):
                pass
            sp.sample = None
            sp.refresh_list()


def _gui_samples_edit(app, root, pump, pg, p):
    """v0.7：新增 / 編輯 / 搬移 / 刪除步驟、RIE 時間建議、擱置 / 放棄、結果（含從量測頁帶入）、新樣品、寫回試算表。"""
    from tkinter import messagebox
    from .etching.gsync import GspreadSheet
    from .fab import records as FR
    from .fab import sheet as FSH
    from .fab import steps as K
    from .gui import samples_edit as SE
    from .testdata import SAMPLE_SHEET, FakeWorksheet
    ws = FakeWorksheet([list(r) for r in SAMPLE_SHEET])
    pg.sheet_writer = lambda: GspreadSheet(ws)                     # 假的試算表（不連網路）
    pg.can_sync = lambda: True
    pg.save_cfg(rescan=False, sheet_sync=True)
    saved = messagebox.askyesno
    messagebox.askyesno = lambda *a, **k: True
    try:
        s = pg.find("901")
        pg.refresh_list(select=s["key"])
        _upd(root)
        rec0 = pg.record()
        n0 = len(rec0["steps"])
        # ---- 新增 contact：勾 RIE（hBN 自動帶入前面 AFM 的厚度）→ 建議時間 → 套用 → 鍍膜
        last = rec0["steps"][-1]["id"]
        pg.tl.selection_set(last)
        _upd(root)
        ed = pg.new_step()
        _upd(root)
        assert ed.kind == "contact" and ed.subrows, "新增步驟預設要是 contact、有子步驟"
        rie = next(r for r in ed.subrows if r["kind"] == "rie")
        rie["on"].set(True)
        assert rie["fs"].vars["hbn_nm"].get() == "48.5", f"RIE 的 hBN 厚度要帶入前面 AFM：{rie['fs'].vars['hbn_nm'].get()}"
        rie["fs"].vars["oe_nm"].set("3")
        ed.suggest(rie["fs"])
        _upd(root)
        assert rie["fs"].sug and "建議" in rie["fs"].sug_lab.cget("text"), rie["fs"].sug_lab.cget("text")
        rie["fs"].sug_btn.invoke()
        assert rie["fs"].vars["time_s"].get() == str(rie["fs"].sug["time_s"])
        dep = next(r for r in ed.subrows if r["kind"] == "deposit")
        dep["on"].set(True)
        dep["fs"].vars["layers"].set("Cr/Au 5/60")
        dep["fs"].vars["method"].set("E 蒸鍍")
        ed.d1.set("2026/11/20")
        ed.notes.insert("1.0", "selftest")
        ed.save()
        _upd(root)
        rec = pg.record()
        assert len(rec["steps"]) == n0 + 1 and s.get("rec") is not None, "新增的步驟沒有存進紀錄檔"
        new = rec["steps"][-1]
        assert new["kind"] == "contact" and new["date"] == "2026-11-20" and new["notes"] == "selftest"
        assert [x["kind"] for x in new["substeps"]] == ["rie", "deposit"], new["substeps"]
        assert new["substeps"][1]["params"] == {"layers": [["Cr", 5], ["Au", 60]], "method": "E"}
        assert pg.tl.selection() == (new["id"],), "新增後要選到新的那一步"
        # 寫回試算表（背景）→ 901 那一列的 Process 最後是新的 contact
        assert pump(lambda: (pg.record().get("sync") or {}).get("state") == "ok", 15), pg.record().get("sync")
        row = next(r for r in ws.get_all_values() if len(r) > 1 and r[1] == "901")
        assert [c for c in row if c][-2:] == ["Cr/Au_5/60 (E)", "範例"], row
        # ---- 編輯：看不懂的格式要擋下來；改好再存
        ed = pg.edit_selected_step()
        _upd(root)
        dep = next(r for r in ed.subrows if r["kind"] == "deposit")
        dep["fs"].vars["layers"].set("Cr/Au ten/70")
        ed.save()
        assert ed.winfo_exists() and "看不懂" in ed.err.cget("text"), "格式錯誤要顯示在對話框裡"
        dep["fs"].vars["layers"].set("Cr/Au 10/70")
        ed.save()
        _upd(root)
        assert pg.record()["steps"][-1]["substeps"][1]["params"]["layers"] == [["Cr", 10], ["Au", 70]]
        # ---- 搬移、刪除
        pg.move_selected(-1)
        assert pg.record()["steps"][-2]["id"] == new["id"]
        pg.move_selected(1)
        pg.tl.selection_set(new["id"])
        pg.delete_selected_step(confirm=False)
        assert len(pg.record()["steps"]) == n0
        # ---- 單獨一步 RIE：建議時間；transfer 預設堆疊
        ed = SE.StepEditor(pg, s, pg.record(), None, None)
        names = [f"{K.icon(k)} {K.label(k)}" for k in ed.kinds]
        ed.kind_var.set(names[ed.kinds.index("transfer")])
        ed._build_body()
        assert "TaS2" in ed.main.vars["layers"].get(), ed.main.vars["layers"].get()
        ed.destroy()
        # ---- 擱置 → 繼續、放棄 → 取消放棄
        sd = pg.toggle_state("hold")
        sd.reason.set("等 Raith")
        sd.date.set("2026-12-03")
        sd.ok()
        _upd(root)
        from .gui.tips import label_of as _lab_of                        # v0.70：窄的時候只顯示「▶」，比完整的字
        assert pg.record()["status"]["state"] == "hold" and _lab_of(pg.hold_btn) == "▶ 繼續製作"
        assert "擱置" in pg.tree.set(s["key"], "state")
        pg.toggle_state("hold")
        assert pg.record()["status"]["state"] == "active"
        ad = pg.toggle_state("abandoned")
        ad.reason.set("破掉")
        ad.ok()
        _upd(root)
        assert pg.record()["status"]["state"] == "abandoned" and "abandoned" in pg.tree.item(s["key"], "tags")
        assert pg.record()["status"]["stopped_at"] == pg.record()["steps"][-1]["id"]
        pg.toggle_state("abandoned")
        assert pg.record()["status"]["state"] == "active" and pg.record()["status"]["stopped_at"] is None
        # ---- 結果：手動填、從量測頁帶入
        rd = pg.open_results()
        rd.v["r_ohm"].set("1700")
        rd.sc.set(True)
        rd.v["sc_on"].set("TaS2")
        rd.v["tc_k"].set("4.2")
        rd.ok()
        _upd(root)
        res = pg.record()["results"]
        assert (res["r_ohm"], res["sc_contact"], res["sc_on"], res["tc_k"]) == (1700, True, "TaS2", 4.2), res
        assert "Tc 4.2 K" in pg.s_res.cget("text") and pg.record()["status"]["state"] == "measured"
        assert pump(lambda: (pg.record().get("sync") or {}).get("state") == "ok", 15)
        row = next(r for r in ws.get_all_values() if len(r) > 1 and r[1] == "901")
        assert row[0] == "measured R_1700 (SC) sc on TaS2 Tc_4.2K", row[0]
        assert FSH.parse_table(ws.get_all_values())[0]["results"]["tc_k"] == 4.2

        class _It:
            label, path = "demo.dat", os.path.join(p["901"], "19 Measurement", "demo.dat")

        class _Fake:
            key = "PPMS"
            current = type("A", (), {"name": "R–T 與 Tc"})()
            last = {"data": [{"item": _It(), "name": "降溫", "tc": 3.91, "res": {"y_s": 12.5}}]}

        pg.sample = None
        rd = SE.ResultDialog(pg, None, _Fake())
        assert rd.current() is s, "量測檔案在樣品資料夾裡 → 要預設選那個樣品"
        assert rd.v["tc_k"].get() == "3.91" and rd.v["r_ohm"].get() == "12.5", (rd.v["tc_k"].get(), rd.v["r_ohm"].get())
        rd.ok()
        assert pg.record(s)["results"]["source"] == "PPMS｜R–T 與 Tc"
        pg.sample = s
        wd = app.pages["PPMS"].write_to_sample()
        _upd(root)
        assert wd is not None and wd.winfo_exists(), "量測頁的「寫到樣品」要打開樣品結果"
        wd.destroy()
        # ---- 新樣品（建立資料夾 + 紀錄檔）→ 試算表多一列
        nd = pg.open_new_sample()
        nd.v["label"].set("950")
        nd.v["type"].set("Quad-NbSe2")
        nd.v["place"].set(nd.places[1])
        nd.ok()
        _upd(root)
        s950 = pg.find("950")
        assert s950 and s950["has_folder"] and os.path.isfile(s950["path"]), "新樣品沒有建立資料夾和紀錄檔"
        assert FR.load(s950["path"])["type"] == "Quad-NbSe2" and pg.sample["label"] == "950"
        assert pump(lambda: any(len(r) > 1 and r[1] == "950" for r in ws.get_all_values()), 15), "新樣品沒有寫進試算表"
        nd = pg.open_new_sample()
        nd.v["label"].set("950")
        nd.ok()
        assert nd.winfo_exists() and "已經有" in nd.err.cget("text")
        nd.destroy()
        # ---- ☁ 試算表對話框
        assert pump(lambda: not pg.pending_sync(), 15), [x["label"] for x in pg.pending_sync()]
        sy = pg.open_sync()
        _upd(root)
        assert "待更新：0 個樣品" in sy.info.cget("text"), sy.info.cget("text")
        sy.test()
        assert pump(lambda: "連得上" in sy.info.cget("text"), 10), sy.info.cget("text")
        sy.destroy()
    finally:
        messagebox.askyesno = saved
        for k in ("sheet_writer", "can_sync"):
            pg.__dict__.pop(k, None)


def _gui_03(app, root, pump, ep):
    """v0.3 的介面功能：圖表樣式、圖例點選 / 拖曳、Raman 編修與峰標註、蝕刻紀錄修改 / 刪除 / 歷史、AFM 匯入。"""
    import tempfile
    from tkinter import messagebox
    from .testdata import afm_profile
    saved = (messagebox.askyesno, messagebox.showinfo, messagebox.showwarning)
    messagebox.askyesno = lambda *a, **k: True                    # 測試時自動按「是」
    messagebox.showinfo = messagebox.showwarning = lambda *a, **k: None
    try:
        # ---- 圖表樣式與圖例（Raman 光譜檢視，三條光譜）
        pg = app.pages["Raman"]
        app.segment.select("Raman")
        pg.features.select("光譜檢視")
        three = [i for i in pg.data.tree.get_children()
                 if any(k in pg.data.tree.set(i, "name").lower() for k in ("monolayer", "multilayer", "hbn_graphene"))]
        assert len(three) == 3, three
        pg.data.tree.selection_set(three)
        g0 = pg.gen
        pg.plot()
        assert pump(lambda: pg.gen > g0 and pg.busy is None and pg.last and pg.last["analysis"].name == "光譜檢視", 20)
        rp = pg.right
        rp.size_vars["xlabel"].set("19")
        rp._style_changed()
        pump(lambda: False, 0.3)
        assert rp.fig.axes[0].xaxis.label.get_size() == 19, "X 標籤字體大小沒有套用"
        rp.size_vars["xlabel"].set("12")
        rp._style_changed()
        ax = rp.fig.axes[0]
        # Ctrl + 滾輪：以滑鼠為中心放大 Raman 光譜；縮回去回到原本的範圍；捲動區塊不會跟著捲
        import numpy as np
        from matplotlib.backend_bases import MouseEvent
        pump(lambda: False, 0.2)
        x0l, y0l = ax.get_xlim(), ax.get_ylim()
        px, py = ax.transAxes.transform((0.4, 0.5))
        for st_ in (1, 1):
            rp.canvas.callbacks.process("scroll_event", MouseEvent("scroll_event", rp.canvas, px, py, step=st_,
                                                                   modifiers={"ctrl"}))
        assert abs(np.diff(ax.get_xlim())[0]) < abs(np.diff(x0l)[0]) * 0.7, "Ctrl + 滾輪沒有放大 Raman 圖"
        for st_ in (-1, -1, -1):
            rp.canvas.callbacks.process("scroll_event", MouseEvent("scroll_event", rp.canvas, px, py, step=st_,
                                                                   modifiers={"ctrl"}))
        assert np.allclose(ax.get_xlim(), x0l) and np.allclose(ax.get_ylim(), y0l), "縮回去沒有回到原本的範圍"
        class _CtrlWheel:
            delta, num, state = -120, None, 4
        from .gui.widgets import ScrollFrame as _SF
        sfs = [w for w in _walk(rp) if isinstance(w, _SF)] or [w for w in _walk(app.root) if isinstance(w, _SF)]
        if sfs:
            y_before = sfs[0].canvas.yview()
            sfs[0]._on_wheel(_CtrlWheel())
            assert sfs[0].canvas.yview() == y_before, "Ctrl + 滾輪時捲動區塊不應該捲"
        leg = ax.get_legend()
        t = leg.get_texts()[1]
        bb = t.get_window_extent()
        cx, cy = (bb.x0 + bb.x1) / 2, (bb.y0 + bb.y1) / 2
        rp.tools.on_press(_Ev(cx, cy))
        rp.tools.on_release(_Ev(cx, cy))
        label = t.get_text()
        assert [ln.get_visible() for ln in ax.lines if ln.get_label() == label] == [False], "點圖例沒有隱藏"
        pg.redraw()
        ax = rp.fig.axes[0]
        assert not [ln for ln in ax.lines if ln.get_label() == label][0].get_visible(), "重畫後隱藏的要記住"
        bb = ax.get_legend().get_window_extent()
        rp.tools.on_press(_Ev(bb.x0 + 4, bb.y0 + 4))
        for k in range(1, 4):
            rp.tools.on_motion(_Ev(bb.x0 + 4 - 40 * k, bb.y0 + 4 - 30 * k))
        rp.tools.on_release(_Ev(bb.x0 - 116, bb.y0 - 86))
        assert pg.st["fig"]["光譜檢視"].get("legend"), "圖例拖曳後要記住位置"
        # ---- ↺ 回到初始：圖例 / 標註位置、隱藏的資料、縮放 → 原狀；10 秒內可以復原
        ovr = pg.st["fig"]["光譜檢視"]
        ovr.setdefault("annot", {})["peak:G"] = [30.0, 40.0]              # 假裝拖曳過一個峰標註
        ax = rp.fig.axes[0]
        x0, x1 = ax.get_xlim()
        ax.set_xlim(x0 + (x1 - x0) * 0.3, x1 - (x1 - x0) * 0.3)          # 假裝放大過
        assert rp.reset_all() >= 2
        pump(lambda: False, 0.3)
        assert not ovr.get("legend") and not ovr.get("annot") and not ovr.get("hidden"), "回到初始沒有清掉位置"
        assert str(rp.reset_btn.cget("text")).startswith("↶"), "回到初始後要能復原"
        rp.reset_all()                                                    # 再按一次 = 復原
        pump(lambda: False, 0.3)
        assert ovr.get("legend") and ovr.get("annot", {}).get("peak:G") == [30.0, 40.0], "↶ 復原沒有還原位置"
        assert str(rp.reset_btn.cget("text")) == "↺ 回到初始"
        rp.reset_all()
        rp._end_reset_undo()
        pump(lambda: False, 0.3)
        assert not ovr.get("legend") and not ovr.get("annot")
        ax = rp.fig.axes[0]
        hx = rp._home.get(ax, (None,))[0]
        assert hx is None or tuple(ax.get_xlim()) == tuple(hx), "回到初始要把縮放回到全部範圍"
        # ---- 圖標題：新增（含 {日期}{機台}）、字體大小、範圍、移除
        rp.title_scope.set("只有這張圖")
        rp.title_var.set("{日期}的{機台}分析圖")
        rp._commit_title()
        want = time.strftime("%Y%m%d") + "的Raman分析圖"
        sup = rp.fig._suptitle
        assert sup is not None and sup.get_text() == want, "圖標題沒有出現"
        rp._title_size_var.set("23")
        rp._style_changed()
        assert rp.fig._suptitle.get_fontsize() == 23, "圖標題的字體大小沒有套用"
        assert pg.figure_title() == want, "存圖的預設檔名要用標題"
        rp.title_scope.set("所有圖")
        rp.title_var.set("全部 {功能}")
        rp._commit_title()
        pp = app.pages["PPMS"]
        assert pp.title_effective() == ("全部 {功能}", "所有圖"), pp.title_effective()
        rp.remove_title()
        assert rp.fig._suptitle is None and not app.view.get("fig_title"), "移除標題沒有作用"
        rp._title_size_var.set("15")
        rp._style_changed()
        assert all(ln.get_visible() for ln in rp.fig.axes[0].lines), "↺ 圖例要讓隱藏的資料重新顯示"
        # ---- Raman 編修
        ed = pg.open_raman_editor()
        pump(lambda: ed.x is not None, 5)
        _audit_window(ed, "Raman 編修", root)
        import numpy as np
        i = int(np.argmax(ed.y))
        n = ed.erase_box(ed.x[i] - 3, ed.x[i] + 3, ed.y[i] * 0.98, ed.y[i] * 1.02, ed.y)
        assert n >= 1 and app.raman_edits.count(ed.path)[0] == n
        ed.undo()
        assert app.raman_edits.count(ed.path)[0] == 0, "復原沒有作用"
        ed.redo()
        ed.auto_anchors()
        assert app.raman_edits.count(ed.path) == (n, 8)
        ed.clear("anchors")
        ed.clear("erase")
        assert app.raman_edits.count(ed.path) == (0, 0)
        # ---- 橡皮擦（點 / 塗抹）：左鍵點一下、按住拖曳一筆、右鍵恢復；框選模式只點一下
        from .raman import edits as _E
        ed.set_mode("brush")
        assert ed.mode_var.get() == "brush"
        _upd(root)
        ed.canvas.draw()

        def mev(j, button=1):
            e = _Ev(*ed.ax1.transData.transform((ed.x[j], ed.y[j])), button)
            e.inaxes, e.xdata, e.ydata = ed.ax1, ed.x[j], ed.y[j]
            return e

        def erased(j):
            return bool(_E.erased_mask(ed.x, ed.ed.get("erase"))[j])

        nx = len(ed.x)
        j = nx // 3
        u0 = len(ed.undo_stack)
        ed._press(mev(j))
        ed._release(mev(j))
        n1 = app.raman_edits.count(ed.path)[0]
        assert erased(j) and n1 >= 1 and len(ed.undo_stack) == u0 + 1, "筆刷：左鍵點一下沒有擦掉滑鼠附近的點"
        a0, a1 = j + nx // 10, j + nx // 10 + 40
        ed._press(mev(a0))
        for k in range(a0, a1, 5):
            ed._motion(mev(k))
        ed._release(mev(a1))
        n2 = app.raman_edits.count(ed.path)[0]
        assert n2 >= n1 + 20 and erased(a0) and erased(a1), f"筆刷：拖曳一筆應該沿路擦掉（{n1} → {n2}）"
        assert len(ed.undo_stack) == u0 + 2, "拖曳一整筆要記成一步"
        ed.undo()
        assert app.raman_edits.count(ed.path)[0] == n1 and not erased(a0), "復原應該一次復原整筆"
        ed._press(mev(j, 3))
        ed._release(mev(j, 3))
        assert not erased(j) and app.raman_edits.count(ed.path)[0] < n1, "筆刷：右鍵應該恢復滑鼠附近的點"
        ed.set_mode("erase")
        jj = 2 * nx // 3
        ed._press(mev(jj))
        ed._release(mev(jj))
        assert erased(jj), "框選模式：只點一下也要擦掉滑鼠附近的點"
        ed.clear("erase")
        # ---- 筆刷範圍圓圈：跟著滑鼠、大小 = 筆刷大小
        ed.set_mode("brush")
        ed.brush_var.set("14")
        ed._motion(mev(j))
        c = ed.brush_circle
        assert c.get_visible() and abs(c.get_radius() - ed.brush_r()) < 1e-9, "筆刷圓圈沒有出現或大小不對"
        cx, cy = c.center
        px, py = ed.ax1.transData.transform((ed.x[j], ed.y[j]))
        assert abs(cx - px) < 1 and abs(cy - py) < 1, "筆刷圓圈沒有跟著滑鼠"
        ed.set_mode("view")
        assert not c.get_visible(), "換成縮放 / 平移時圓圈要消失"
        ed.brush_var.set("10")
        # ---- ⌕ 找尖峰：在記憶體裡的光譜加 3 個尖峰（1、2、3 點寬）→ 找到 → 擦掉（一步）→ 復原
        y0 = ed.y
        ed.y = ed.y.copy()                                   # 讀進來的資料是唯讀的：測試用一份可以改的
        sp = {nx // 5: [400], nx // 2: [300, 350], 4 * nx // 5: [250, 500, 260]}
        for i0, hs in sp.items():
            ed.y[i0:i0 + len(hs)] += hs
        n_found = ed.find_spikes()
        want = sorted(i0 + d for i0, hs in sp.items() for d in range(len(hs)))
        assert n_found == 3 and sorted(np.flatnonzero(ed.spikes).tolist()) == want, \
            f"找尖峰：應該找到 3 個（{want}），結果 {np.flatnonzero(ed.spikes) if ed.spikes is not None else None}"
        assert ed.spike_erase.winfo_manager(), "找到尖峰時要出現「擦掉」按鈕"
        u1 = len(ed.undo_stack)
        assert ed.erase_spikes() == len(want) and all(erased(i) for i in want), "擦掉尖峰沒有作用"
        assert len(ed.undo_stack) == u1 + 1 and ed.spikes is None and not ed.spike_erase.winfo_manager()
        ed.undo()
        assert not any(erased(i) for i in want), "擦掉尖峰要能一次復原"
        ed.find_spikes()
        ed.cancel_spikes()
        assert ed.spikes is None and app.raman_edits.count(ed.path)[0] == 0
        ed.y = y0
        assert ed.find_spikes() == 0 and ed.spikes is None, "原本的合成光譜（只有真的峰）不應該找到尖峰"
        # ---- 螢幕縮放（例如 150%）時圖不能比畫布大（以前會跑版、下面被切掉）
        cv = ed.canvas
        if hasattr(cv, "_set_device_pixel_ratio"):
            cv._set_device_pixel_ratio(1.5)
            ed._fit()
            _upd(root)
            ww, wh = cv.get_tk_widget().winfo_width(), cv.get_tk_widget().winfo_height()
            fw, fh = cv.get_width_height(physical=True)
            assert abs(fw - ww) <= 1 and abs(fh - wh) <= 1, f"縮放 150% 時圖 {fw}×{fh} 和畫布 {ww}×{wh} 不一樣大（跑版）"
            cv._set_device_pixel_ratio(1.0)
            ed._fit()
            _upd(root)
        assert app.raman_edits.count(ed.path) == (0, 0)
        ed.close()
        # ---- 峰標註
        pg.features.select("石墨烯 G / 2D 峰")
        mono = [i for i in pg.data.tree.get_children() if "monolayer" in pg.data.tree.set(i, "name")]
        pg.data.tree.selection_set(mono)
        assert pump(lambda: pg.busy is None and pg.last and pg.last["analysis"].name == "石墨烯 G / 2D 峰"
                    and len(pg.last["items"]) == 1, 20)
        dlg = pg.open_peak_labels()
        _audit_window(dlg, "峰標註", root)
        dlg.add("D'", 1620.0)
        dlg.tree.selection_set("G")
        _upd(root)
        dlg.v["size"].set("17")
        dlg.v["text"].set("G peak")
        dlg.apply()
        anns = {a.get_text().split("\n")[0]: a for ax in rp.fig.axes for a in ax.texts if getattr(a, "magic_key", None)}
        assert "G peak" in anns and anns["G peak"].get_fontsize() == 17 and "D'" in anns, list(anns)
        dlg.reset()
        dlg.close()
        # ---- 蝕刻紀錄：修改 → 歷史 → 刪除 → 還原
        app.segment.select("Etching")
        _upd(root)
        ep.data.source_var.set("本機 CSV")
        ep.data.reload()
        assert pump(lambda: ep.data.df is not None and len(ep.data.df) >= 1, 10)
        n0 = len(ep.data.df)
        ep.data.tree.selection_set([str(n0)])
        _upd(root)
        wz = ep.data.edit_selected()
        assert pump(lambda: wz.result is not None, 5), "修改視窗沒有算出結果"
        wz.vars["cross_check"].set(True)
        wz._method_changed()
        d = TMP.mkdtemp(prefix="magic_t_")
        afm = wz.import_afm("sio2_step")
        afm._no_ask = True
        afm.add_files([afm_profile(os.path.join(d, "afm.txt"), h=2.9, n_profiles=3, noise=0.05)])
        afm.fill()
        assert len(wz.vars["sio2_step"].get().split(",")) == 3, wz.vars["sio2_step"].get()
        wz.vars["resist_thickness"].set("300")
        wz.vars["resist_after"].set("250")
        pump(lambda: False, 0.4)
        assert wz.result is not None and wz.result.sio2_cross and wz.result.r_resist, "交叉檢查 / 光阻沒有算"
        wz.save()
        assert pump(lambda: ep.data.df is not None and str(ep.data.df["Revision"].iloc[-1]) == "2", 10), "修改沒有存"
        assert len(ep.data.df) == n0
        ep.data.tree.selection_set([str(n0)])
        _upd(root)
        assert ep.data.delete_selected(confirm=False) == 1
        assert pump(lambda: ep.data.df is not None and len(ep.data.df) == n0 - 1, 10)
        win = ep.data.show_history()
        assert [e["Action"] for e in win.entries] == ["刪除", "修改"], [e["Action"] for e in win.entries]
        win.tree.selection_set("0")
        win.restore()
        assert pump(lambda: ep.data.df is not None and len(ep.data.df) == n0, 10), "還原刪除沒有作用"
        # ---- OM 照片：精靈選圖 → 存檔 → 表格 ◙ → 並排看
        import numpy as np
        from PIL import Image
        pic = os.path.join(d, "om.png")
        Image.fromarray((np.random.default_rng(3).random((300, 400, 3)) * 255).astype("uint8")).save(pic)
        wz = ep.data.new_record()
        for k, v in dict(material="hBN", steps="30", sio2_method="afm_step", sio2_step="3", mat_method="inside",
                         mat_before="50", mat_step="20", name="om").items():
            wz.vars[k].set(v)
        wz.om_slots["before"].set(pic)
        wz.om_slots["after"].set(pic)
        assert wz.om_slots["before"]._img is not None, "OM 縮圖沒有出來"
        assert pump(lambda: wz.result is not None, 5)
        wz.save()
        assert pump(lambda: ep.data.df is not None and len(ep.data.df) == n0 + 1, 10)
        last = ep.data.df.iloc[-1]
        assert str(last["OM before"]).endswith("_before.png") and str(last["OM after"]).endswith("_after.png"), last
        ep.data.tree.selection_set([str(n0 + 1)])
        _upd(root)
        assert ep.data.tree.set(str(n0 + 1), "OM after") == "◙"
        v = ep.data.show_om()
        pump(lambda: False, 0.4)
        views = [x for x in (v.views if v is not None else []) if x is not None]
        assert len(views) == 2, "OM 照片沒有顯示"
        _audit_window(v, "OM 照片（放大縮小）", root)
        z = views[0]
        s0 = z.s
        z.zoom_at(z.winfo_width() * 0.3, z.winfo_height() * 0.3, 1.25 ** 3)        # Ctrl + 滾輪往上三格
        _upd(root)
        assert z.s > s0 * 1.9 and z.find_withtag("img"), (z.s, s0)
        class _W:                                                               # 假的滾輪事件（往下）
            delta, num, state = -120, None, 4
            def __init__(self, w):
                self.x_root, self.y_root = w.winfo_rootx() + 20, w.winfo_rooty() + 20
        s1 = z.s
        z._wheel(__import__("magic.gui.zoom", fromlist=["_Ev"])._Ev(_W(z), z))
        assert z.s < s1, (z.s, s1)
        z.fit()
        assert abs(z.s - z.fit_scale()) < 1e-9
        v.destroy()
        # ---- 示意圖：光阻是貼著樣品的膜（多邊形，材料上方鼓起來）
        wz = ep.data.new_record()
        wz.select_stage(1)
        _upd(root)
        polys = [i for i in wz.canvas.find_all() if wz.canvas.type(i) == "polygon"]
        assert polys, "光阻應該畫成貼著樣品的膜"
        g = __import__("magic.gui.etch_schematic", fromlist=["Geometry"]).Geometry(
            wz.canvas.winfo_width(), wz.canvas.winfo_height(), wz.canvas.vals)
        xs, bottom, top = wz.canvas.resist_profile(g, wz.canvas.vals.get("T", 60.0), wz.canvas.vals.get("T_m", 50.0))
        mid = (g.flake[0] + g.flake[1]) / 2
        assert np.interp(mid, xs, top) < np.interp(g.sub[0] + 3, xs, top) - 5, "材料上方的光阻應該鼓起來"
        assert np.all(bottom - top >= 0.79 * g.resist_px), "光阻任何地方都要有厚度"
        wz.close()
        # ---- ⚙ 設定 → 連線與更新：▢ 打包錯誤紀錄
        from .gui.settings_dialog import SettingsDialog
        messagebox.askyesno = lambda *a, **k: False
        dlg = SettingsDialog(app)
        fp = dlg.make_report()
        assert fp is not None and os.path.exists(fp), "沒有產生錯誤回報 zip"
        os.remove(fp)
        dlg.destroy()
        # ---- 「有新版本待發佈」提示列（開發者）：通過 / 還在跑 / 沒通過、稍後
        info = {"ahead": 2, "sha": "abc", "version": "9.9.9", "notes": ["加快切換機台", "待發佈提示", "第三項", "第四項"]}
        app._on_pending_info({**info, "ci": ("success", "全部通過")})
        pump(lambda: app.pend_bar is not None and app.pend_bar.winfo_ismapped(), 3)
        assert app.pend_bar.winfo_ismapped(), "待發佈提示列沒有出現"
        assert "v9.9.9" in app.pend_title.cget("text") and "全部通過" in app.pend_title.cget("text")
        assert "共 4 項" in app.pend_sub.cget("text") and str(app.pend_btn.cget("state")) == "normal"
        app._no_browser = True
        assert app.open_pending_review().endswith("/actions"), "沒有 PR 時應該開測試進度頁"
        app._on_pending_info({**info, "ci": ("success", "全部通過"), "pr": {"url": "https://github.com/o/r/pull/3"}})
        _upd(root)
        assert app.open_pending_review() == "https://github.com/o/r/pull/3"
        _LAYOUT_EXTRA.extend(_layout_audit(app.pend_bar, "待發佈提示列"))
        app._on_pending_info({**info, "ci": ("failure", "沒有通過：Mac")})
        _upd(root)
        assert str(app.pend_btn.cget("state")) == "disabled", "雲端測試沒過時不能按收更新"
        app._on_pending_info({**info, "ci": ("running", "還剩 Windows（約 2 分鐘）")})
        _upd(root)
        assert "還剩 Windows（約 2 分鐘）" in app.pend_title.cget("text") and "會等它跑完" in app.pend_title.cget("text")
        assert str(app.pend_btn.cget("state")) == "normal", "雲端測試還在跑時也可以按收更新（收更新會等它跑完）"
        _LAYOUT_EXTRA.extend(_layout_audit(app.pend_bar, "待發佈提示列（還在跑）"))
        app._on_pending_info({**info, "ci": ("none", "")})
        _upd(root)
        assert "還沒開始" in app.pend_title.cget("text") and str(app.pend_btn.cget("state")) == "normal"
        app._on_pending_info({**info, "ci": ("error", "讀不到")})
        _upd(root)
        assert str(app.pend_btn.cget("state")) == "disabled", "讀不到雲端測試結果時不能按收更新"
        app._dismiss_pending()
        _upd(root)
        assert not app.pend_bar.winfo_ismapped(), "按「稍後」後應該隱藏"
        app._on_pending_info({**info, "ci": ("success", "")})              # 同一版：稍後就不再跳出
        _upd(root)
        assert not app.pend_bar.winfo_ismapped()
        app._on_pending_info({**info, "sha": "def", "ci": ("success", "")})  # 有更新的待發佈版本：再出現
        _upd(root)
        assert app.pend_bar.winfo_ismapped()
        app._on_pending_info(None)                                         # 已經發佈：隱藏
        _upd(root)
        assert not app.pend_bar.winfo_ismapped()
        app.state.pop("pending_dismissed", None)
        # ---- 一次跳過好幾版：「有新版本」視窗每一版都列出來、可以用滾輪捲、按鈕不會被擠掉
        many = [(f"9.{k}.0", "2026-12-01", [f"第 {k} 版的說明 {j}：" + "很長的一句話，" * 12 for j in range(6)])
                for k in range(8, 0, -1)]
        app._no_update_apply = True
        dlg = app.show_update_prompt({"current": "9.0.0", "latest": "9.8.0", "since": many})
        _upd(root)
        body = dlg.text.get("1.0", "end")
        assert all(f"v9.{k}.0" in body for k in range(1, 9)) and "中間共 8 個版本" in str(
            [w.cget("text") for w in dlg.winfo_children() if isinstance(w, __import__("tkinter").Label)]), body[:80]
        _audit_window(dlg, "有新版本（一次 8 版）", root)
        y0 = dlg.text.yview()[0]
        class _Wh:
            delta, num, state = -120, None, 0
        dlg._wheel(_Wh())
        _upd(root)
        assert dlg.text.yview()[0] > y0, "更新說明用滾輪捲不動"
        mw, mh = dlg.minsize()
        dlg.geometry(f"{mw}x{mh}")
        _upd(root)
        assert all(b.winfo_ismapped() and b.winfo_rooty() + b.winfo_height() <= dlg.winfo_rooty() + dlg.winfo_height() + 2
                   for b in dlg.buttons), "視窗縮到最小時按鈕被擠掉"
        dlg.buttons[1].invoke()                                              # 稍後
        _upd(root)
        assert app.state.get("skip_version") == "9.8.0"
        app.state.pop("skip_version", None)
        wn = app.show_whats_new(many, "9.0.0")
        _upd(root)
        _audit_window(wn, "這版新增了什麼（一次 8 版）", root)
        wn.done("ok")
        # ---- 圖標題與樣式列：預設收起；打開後切到別台也是打開的；再收起
        cur = app.current.right
        assert not cur.style_bar.winfo_ismapped(), "樣式列預設應該收起來"
        cur.toggle_style()
        _upd(root)
        assert cur.style_bar.winfo_ismapped() and app.view["style_open"]
        # v0.64：三列畫在一張畫布上（FormFlow）：平常真的元件都不排出來；滑鼠移到哪一組才放上那一組
        bar_ = cur.style_bar
        bar_.redraw()
        assert len(bar_.boxes) >= 8, ("樣式列每一組都要畫出來", len(bar_.boxes))
        mapped_ = [w_ for r_ in bar_.rows for g_ in r_.groups for w_ in g_.winfo_children() if w_.winfo_ismapped()]
        assert not mapped_, ("樣式列平常不排真的元件", mapped_[:3])
        g_ = bar_.group_of(cur.size_cb)
        b_ = bar_.box_of_group(g_)
        bar_._motion(_MouseEv((b_[0] + b_[2]) / 2, (b_[1] + b_[3]) / 2))
        _upd(root)
        assert bar_.active is not None and bar_.active[0] is g_ and pump(lambda: cur.size_cb.winfo_ismapped(), 3), \
            "滑鼠移到「圖的大小」那一組，要放上真的下拉選單"
        n_ = sum(1 for r_ in bar_.rows for gg_ in r_.groups for w_ in gg_.winfo_children() if w_.winfo_ismapped())
        assert n_ <= 8, ("一次只放一組", n_)
        bar_._deactivate()
        _upd(root)
        assert bar_.active is None and not cur.size_cb.winfo_ismapped()
        reg_ = bar_.flash_region(cur.size_cb)                   # 導覽要指某個元件：放上那一組、閃那一組
        assert reg_ is not None and bar_.active is not None and bar_.active[0] is g_
        bar_._deactivate()
        _upd(root)
        other = next(k for k in app.pages if hasattr(app.pages[k], "inst") and app.pages[k] is not app.current)
        app.segment.select(other)
        _upd(root)
        assert app.pages[other].right.style_bar.winfo_ismapped(), "切到別台時樣式列沒有跟著打開"
        app.pages[other].right.toggle_style()
        _upd(root)
        assert not app.pages[other].right.style_bar.winfo_ismapped() and not app.view["style_open"]
    finally:
        messagebox.askyesno, messagebox.showinfo, messagebox.showwarning = saved


def _gui_values(key, name, res):
    """介面上用「預設參數」算出的結果要和正確答案一致（避免預設值沒有正確帶進參數面板）。"""
    from .testdata import TRUTH
    import numpy as np
    if (key, name) == ("PPMS", "R–T 與 Tc"):
        vals = [v for k, v in res.summary.items() if "300K" in k and np.isfinite(v)]
        assert vals, "沒有算出 Tc"
        for v in vals:
            assert abs(v - TRUTH["ppms_Tc_cool"]) < 0.1, f"介面算出的 PPMS Tc = {v:.3f}"
        other = [v for k, v in res.summary.items() if "sampleB" in k]
        for v in other:
            _near(v, 6.6, 0.05, "介面算出的 sampleB Tc")
    elif (key, name) == ("SQUID", "M–T 與 Tc"):
        for v in res.summary.values():
            _near(v, TRUTH["squid_Tc"], TOL["Tc"], "介面算出的 SQUID Tc")
    elif (key, name) == ("SQUID", "M–H 迴線"):
        hc = [abs(r["H_c,10% (Oe)"]) for r in res.summary["rows"] if np.isfinite(r["H_c,10% (Oe)"])]
        assert hc, "沒有算出 Hc"
        for v in hc:
            _near(v, TRUTH["squid_Hc"], TOL["Hc"], "介面算出的 Hc")
    elif (key, name) == ("Raman", "石墨烯 G / 2D 峰"):
        for label, d in res.summary.items():
            _near(d["G_pos"], TRUTH["raman_G"], TOL["peak"], f"介面算出的 G 位置（{label}）")
            _near(d["2D_pos"], TRUTH["raman_2D"], TOL["peak"], f"介面算出的 2D 位置（{label}）")


def _wanted(key, a, name):
    n = name.lower()
    if key == "SQUID":
        if a.name == "扣基板背景":
            return "flake_on_si" in n or "substrate_bg" in n
        if a.name == "Curie–Weiss 擬合":
            return "substrate_bg" in n
        return "mh" in n if "M–H" in a.name else "mt" in n
    if key == "PPMS":
        if a.name.startswith("R–H"):
            return "hall" in n
        if a.name.startswith("Hc2"):
            return "hc2" in n
        if a.name.startswith("BKT"):
            return "bkt_rt" in n
        return not any(k in n for k in ("xhall", "xhc2", "xbkt"))
    if key == "Raman":
        if a.name.startswith("材料峰分析"):
            return "tmd_mos2_1l" in n
        if a.name.startswith("Raman mapping"):
            return "map_graphene" in n
        if a.name.startswith("偏振"):
            return "pol_bp" in n
        if a.name.startswith("線掃描"):
            return "line_scan" in n
        return "hbn" in n or "mono" in n if a.group == "參數萃取" else True
    return True


def check_flake_afm(tmp):
    """v0.10：合成的範本 + OM 照片 → 三點對位 → 魔術棒 → 自動找外面的 flake → contact → 建議路線 → DXF / GDS；
    合成的 Park TIFF → 校正 → 厚度。"""
    import numpy as np
    from PIL import Image
    from scipy import ndimage
    from .afm import io as AIO, measure as AM, process as AP
    from .layout import dxf, electrodes as E, flakes as FL, gds, geom, project as P
    from .testdata import TRUTH, afm_flake, flake_scene
    sc = flake_scene(os.path.join(tmp, "flake"))
    tpl = P.Template(sc["template"])
    d = P.new_design()
    d["template"].update(path=sc["template"], auto_center=tpl.auto_center, pos=sc["pos"])
    ph = P.new_photo(sc["photo"])
    for i, (px, um) in enumerate(sc["markers"][:4]):
        ph["points"][i] = {"px": px, "um": um}
    aff = P.solve_photo(ph)
    assert all(l == "ok" for l, _ in P.photo_checks(ph)), P.photo_checks(ph)
    img = np.asarray(Image.open(sc["photo"]).convert("RGB"))
    poly = FL.magic_wand(img, aff.inverse()(np.array(sc["flake_center"])), tol=12)
    flake = aff(poly)
    A = abs(geom.area(flake))
    assert abs(A - sc["flake_area"]) / sc["flake_area"] < 0.12, A
    excl = [poly] + [aff.inverse()(s.pts) for s in P.placed_template(d, tpl) if s.tag == "template"]
    found = FL.auto_flakes(img, min_area_px=64, exclude=ndimage.binary_dilation(FL.rasterize(excl, img.shape), iterations=4))
    assert len(found) == 1, len(found)
    d["photos"].append(ph)
    d["flakes"] = [{"id": "f1", "name": "graphene", "layer": [4, 0, "graphene"], "role": "target", "pts": flake.tolist()},
                   {"id": "f2", "name": "x", "layer": [20, 0, "other flakes"], "role": "other", "pts": aff(found[0]).tolist()}]
    c = geom.centroid(flake)
    a = E.make_array(3, 1.0, 2.0, 3.0, 0, c[0], c[1] + 1.0)
    E.trim_to_flake(a, flake)
    d["arrays"].append(a)
    tips = P.placed_tips(d, tpl)
    placed = P.placed_template(d, tpl)
    tm = [(k, s.pts) for k, s in enumerate(placed) if s.tag == "template" and max(np.ptp(s.pts, axis=0)) > 100]
    from .layout import router as R
    contacts = [{"key": P.lead_key(a["id"], i), "seg": E.segment(a, i), "w": 1.0, "gap_near": 2.0} for i in range(3)]
    res = R.suggest(contacts, tips, [np.asarray(d["flakes"][1]["pts"])], target=flake, template_metal=tm)
    assert len(res["routes"]) >= 2, res["failed"]
    for k, r in res["routes"].items():
        d["leads"][k] = {"pts": [list(q) for q in r["pts"]], "tip": r["tip"]}
    out = P.export(d, os.path.join(tmp, "flake_out"), "901 design", tpl)
    back, _ = dxf.read(out["dxf"])
    gb, _, info = gds.read(out["gds"])
    assert len(back) == len(gb) and abs(info["dbu"] - 0.001) < 1e-12
    p = afm_flake(os.path.join(tmp, "afm"))
    im = AIO.read(p)
    z, m, _ = AP.process(im.data)
    t = AM.histogram_thickness(z)["thickness"]
    assert abs(t - TRUTH["afm_h"]) < 0.8, t
    return (f"對位誤差 0、flake {A:.0f} µm²、外面的 flake 1 個、引線 {len(res['routes'])} 條、DXF / GDS {len(back)} 個形狀；"
            f"AFM 厚度 {t:.2f} nm（正確 {TRUTH['afm_h']:g}）")


def _nongui_checks(paths, tmp):
    """不開視窗的檢查（名稱, 函式）：完整測試照這個順序跑；上次沒過的也從這裡找來先重跑。"""
    out = []
    if paths:
        out += [("讀檔", lambda: check_readers(paths)),
                ("分析功能（數值和正確答案比對）", lambda: check_analyses(paths)),
                ("蝕刻速率", lambda: check_etching(paths)),
                ("Raman 編修與峰標註", lambda: check_raman_tools(paths))]
    out += [("Flake 定位與 AFM（不開視窗）", lambda: check_flake_afm(tmp)),
            ("設定與工具", lambda: check_settings_and_tools(tmp)),
            ("錯誤回報打包", lambda: check_report(tmp)),
            ("macOS 支援（啟動檔、App）", lambda: check_mac_support(tmp)),
            ("自動更新（本機模擬）", lambda: check_update(tmp))]
    return out


def list_items(log=print):
    """python -m magic selftest --list：列出所有可以用 --only 挑的項目名稱（上次整套跑過的話附上花多久），方便挑關鍵字。"""
    try:
        from .core.settings import data_dir
        hist = load_times(str(data_dir()))
    except Exception:
        hist = {}
    ng = [n for n, _f in _nongui_checks({"_": "_"}, "")]
    gf = sorted(_rerunnable())
    took = lambda k: f"　上次 {TT.fmt_dur(hist[k])}" if k in hist else ""    # noqa: E731
    log("不開視窗的檢查（--only 用名稱裡的字）：")
    for n in ng:
        log(f"  · {n}{took('check:' + n)}")
    log(f"\n開視窗的測試（{len(gf)} 個；--only 用函式名或說明裡的字，例如 v0600、settings、flake）：")
    for n in gf:
        log(f"  · {n}　{_gui_title(n)}{took('gui:' + n)}")
    log("\n例：python -m magic selftest --only 蝕刻,v0600（程式載入、合成資料一定會跑；發佈前一定整套跑）")
    return ng, gf


def run_only(keywords, log=print):
    """開發途中只跑名字含這些字的項目（不開視窗的檢查 + 單獨跑得起來的 _gui_ 測試）；程式載入、合成資料一定會跑。
    發佈前一定要整套跑（python -m magic selftest --release / 收更新）。回傳 True/False。"""
    from .testdata import write_all
    keys = [k.strip().lower() for k in (keywords or []) if k.strip()]
    tmp = TMP.mkdtemp(prefix="magic_only_")
    old = os.environ.get("MAGIC_DATA")
    os.environ["MAGIC_DATA"] = os.path.join(tmp, "appdata")
    old_net = os.environ.get("YEEP_NETWORK")
    os.environ["YEEP_NETWORK"] = os.path.join(tmp, "network.json")
    os.environ.setdefault("MPLBACKEND", "Agg")
    t0 = time.perf_counter()
    rep = Report(log)
    try:
        log(f"只跑名字含「{'、'.join(keys)}」的項目（開發途中用；發佈前一定整套跑）")
        rep.check("程式載入", check_imports)
        paths = {}
        rep.check("產生合成資料", lambda: paths.update(write_all(os.path.join(tmp, "data"))) or f"{len(paths)} 個檔案")
        hit = lambda s: bool(keys) and any(k in s.lower() for k in keys)   # noqa: E731
        ng = [(n, f) for n, f in _nongui_checks(paths, tmp) if hit(n)]
        for n, f in ng:
            rep.check(n, f)
        gf = sorted(n for n in _rerunnable() if hit(n) or hit(_gui_title(n)))
        if gf and _quick_gui(gf, rep) is None:
            log("  （這台電腦開不了視窗，介面的部分沒跑）")
        if not ng and not gf:
            log("  （沒有名字含這些字的項目：可以用 _gui_ 函式名，例如 v0600、settings）")
    finally:
        if old is None:
            os.environ.pop("MAGIC_DATA", None)
        else:
            os.environ["MAGIC_DATA"] = old
        if old_net is None:
            os.environ.pop("YEEP_NETWORK", None)
        else:
            os.environ["YEEP_NETWORK"] = old_net
        TMP.remove(tmp)
    log(f"（只跑了 {rep.n} 項、{time.perf_counter() - t0:.0f} 秒；發佈前一定要整套跑）")
    if rep.failed:
        log(f"\n✗ {len(rep.failed)} / {rep.n} 項沒有通過：{'、'.join(rep.failed)}")
        return False
    log(f"\n✓ 這 {rep.n} 項都通過")
    return True


def _gui_title(name):
    f = globals().get(name)
    doc = (getattr(f, "__doc__", "") or name).strip().splitlines()[0]
    doc = doc.split("：", 1)[-1] if doc[:2] == "v0" else doc
    return doc[:40]


def _quick_gui(funcs, qrep):
    """開一次軟體（範例資料），只跑指定的 GUI 測試。沒辦法開視窗 → None。"""
    try:
        import tkinter as tk
        root = tk.Tk()
    except Exception:
        return None
    root.withdraw()
    import matplotlib
    matplotlib.use("TkAgg")
    from .gui.app import App, all_keys, prepare
    keys = [k for grp in all_keys() for k in grp]
    app = None
    try:
        prepare(root)
        app = App(root, check_updates=False)
        app.offline.probe = lambda: False          # v0.63：自我測試不真的連網（待送清單的自動補送只會看到「連不上」）
        app.check_pending = lambda *a, **k: None   # v0.76.0：不真的去 GitHub 看 pending
        _CUR["app"] = app
        app.state["export_ask"] = False                  # v0.49：匯出不問存到哪裡（測試會開檔案視窗卡住）；v0.49 的測試自己打開
        root.deiconify()
        _CUR["keep"] = KeepShown(root, qrep.log)
        _CUR["keep"].watch(root, withdrawn=True)
        _geo(root, "1500x900+0+0")

        def pump(cond, limit=30.0):
            t0 = time.perf_counter()
            while time.perf_counter() - t0 < limit:
                _upd(root)
                if cond():
                    return True
                time.sleep(0.005)
            return False
        pump(lambda: all(k in app.pages for k in keys), 15)
        app.open_demo()
        pump(lambda: all(p.data.files for k, p in app.pages.items()
                         if getattr(p, "inst", None) and p.inst.source == "files"), 15)
        pump(lambda: app.pages["Etching"].data.df is not None, 10)
        for k in keys:                                              # 每一頁先建好、顯示過一次（和完整測試一樣）
            app.segment.select(k)
            _upd(root)
        qrep.on_fail = lambda name, e: _shot_windows(root, f"{name}：{why_failed(e)}")
        qrep.root_for_state = root
        for fn_name in funcs:
            fn = globals()[fn_name]

            def one(fn=fn, fn_name=fn_name):
                del _LAYOUT_EXTRA[:], _TIP_MISSING[:]
                res = fn(app, root, pump)
                bad = (list(res) if fn_name == "_gui_layout" and isinstance(res, list) else []) + list(_LAYOUT_EXTRA)
                if bad:
                    raise AssertionError(f"{len(bad)} 個地方被切掉或超出視窗：\n      " + "\n      ".join(bad[:20]))
                if _TIP_MISSING:
                    raise AssertionError(f"{len(_TIP_MISSING)} 個按鈕沒有說明：\n      " + "\n      ".join(_TIP_MISSING[:20]))
            qrep.check(f"{_gui_title(fn_name)}（{fn_name}）", one)
        return True
    finally:
        qrep.on_fail = None
        try:
            if app is not None:
                app.close()
        except Exception:
            pass
        try:
            root.destroy()
        except Exception:
            pass
        del _LAYOUT_EXTRA[:], _TIP_MISSING[:]
        _FAIL_SRC.clear()


def quick_rerun(rec, log, tmp):
    """先重跑上次沒過的項目。回傳 (結果, 還是沒過的 fail_info)：
    結果 True = 上次沒過的都過了（接著跑完整的）；False = 還是沒過（這次先停）；None = 沒辦法單獨重跑（直接跑完整的）。"""
    # v0.46：先重跑的用自己的設定資料夾（以前和後面的完整測試共用：重跑時留下的設計、暫存、「之後新增都用這一層」
    # 會帶到完整測試，開出「復原沒存檔的工作」、外面的 flake 找到 0 個、不問放哪一層…）
    old = os.environ.get("MAGIC_DATA")
    qdir = os.path.join(tmp, "quick_appdata")
    os.environ["MAGIC_DATA"] = qdir
    try:
        return _quick_rerun(rec, log, tmp, qdir)
    finally:
        if old is None:
            os.environ.pop("MAGIC_DATA", None)
        else:
            os.environ["MAGIC_DATA"] = old


def _quick_rerun(rec, log, tmp, qdir):
    from .testdata import write_all
    failed = rec.get("failed") or []
    names = [f.get("check", "") for f in failed]
    log(f"\n--- 先重跑上次沒過的（{rec.get('time', '')}，v{rec.get('version', '?')}）：{'、'.join(names)} ---")
    log(f"  （先重跑用自己的設定資料夾：{os.path.basename(qdir)}）")
    paths = {}
    try:
        paths.update(write_all(os.path.join(tmp, "quick_data")))
    except Exception:
        pass
    ng = dict(_nongui_checks(paths, tmp))
    ng["程式載入"] = check_imports
    qrep = Report(lambda m: log(m))
    ok_names = _rerunnable()
    gui_funcs, skipped = [], []
    todo = []
    for f in failed:
        c = f.get("check", "")
        if c in ng:
            todo.append(c)
            continue
        g = [n for n in f.get("gui") or [] if n in ok_names]
        if g:
            gui_funcs += [n for n in g if n not in gui_funcs]
        else:
            skipped.append(c)                                       # 例如流暢度：要整個跑完才量得出來
    if not todo and not gui_funcs:
        log("  （上次沒過的沒辦法單獨重跑，直接跑完整的測試）")
        return None, failed
    t0 = time.perf_counter()
    for c in todo:
        qrep.check(c, ng[c])
    if gui_funcs and _quick_gui(gui_funcs, qrep) is None:
        log("  （這台電腦開不了視窗，介面的部分直接跑完整的測試）")
    if qrep.failed:
        still = [{"check": i["check"], "gui": i["gui"] or gui_funcs} for i in qrep.fail_info]
        return False, still
    log(f"  ✓ 上次沒過的都過了（{time.perf_counter() - t0:.0f} 秒）" +
        (f"；{'、'.join(skipped)} 要跑完整的測試才看得出來" if skipped else "") + "，接著跑完整的測試")
    return True, failed


def main(gui=True, log=print, require_gui=False, light=False):
    """require_gui：發佈前用。一定要實際開視窗、量流暢度（切換、背景計算、動畫）才算通過。
    發佈前檢查（不是雲端）：上次沒過的項目先重跑，還是沒過就先停（不用等完整測試）；沒過時把當時的畫面截圖存在 logs。
    light（v0.95，只有收更新確認雲端全部通過之後才會帶）：只跑程式載入、合成資料、每個功能畫一次＋流暢度、排版檢查。
    雲端一律整套（light 在 GitHub Actions 上無效）。"""
    global _SHOT_DIR
    # 雲端平常一律整套；只有另外那一步「收更新的輕量測試」（MAGIC_LIGHT_ON_CI=1）才真的跑輕量，確認這條路走得通
    light = bool(light and gui and require_gui
                 and (not os.environ.get("GITHUB_ACTIONS") or os.environ.get("MAGIC_LIGHT_ON_CI") == "1"))
    _LIGHT["on"] = light
    from .core.settings import TOOL_ROOT
    from .testdata import write_all
    tmp = TMP.mkdtemp(prefix="magic_selftest_")
    old_net = os.environ.get("YEEP_NETWORK")
    os.environ["YEEP_NETWORK"] = os.path.join(tmp, "network.json")   # 共用的離線模式開關也用假的（不動你電腦上的）
    from .core.settings import data_dir, log_dir
    real_data = data_dir()                                          # 流暢度紀錄存在真正的設定資料夾
    _PERF_BASE["dir"] = real_data
    cloud = bool(os.environ.get("GITHUB_ACTIONS"))
    _SHOTS.clear()
    _FAIL_SRC.clear()
    _SHOT_DIR = None
    if require_gui:                                                 # 沒過時的截圖：放在 receive.log 旁邊（logs 資料夾）
        try:
            _SHOT_DIR = str(log_dir())
            _clear_shots(_SHOT_DIR)
        except Exception:
            _SHOT_DIR = None
    old_env = os.environ.get("MAGIC_DATA")
    os.environ["MAGIC_DATA"] = os.path.join(tmp, "appdata")        # 設定與紀錄寫到暫存資料夾
    os.environ.setdefault("MPLBACKEND", "Agg")
    rep = Report(log)
    rep.require_gui = require_gui
    if os.environ.get("GITHUB_ACTIONS"):                           # 雲端：卡住 20 分鐘就印出卡在哪裡
        import faulthandler
        faulthandler.dump_traceback_later(1200, exit=True)
        try:
            sys.stdout.reconfigure(line_buffering=True)             # 被取消時也看得到跑到哪裡（不然全部留在緩衝區）
        except Exception:
            pass
        if gui:
            _start_supervisor(log)                                  # 卡在一個 Tk 呼叫裡面：2 分半就印出卡在哪裡
    rep.perf = None
    log(f"Magic Tool 自我測試（{TOOL_ROOT}）" + ("　［發佈前檢查：含實際開視窗與流暢度］" if require_gui else ""))
    if light:
        log(LIGHT_NOTE)
    quick_fail = None
    try:
        from . import __version__
        log(f"版本 v{__version__}，Python {sys.version.split()[0]}")
        last = load_last(real_data) if require_gui and gui and not cloud and not light else None
        if last:                                                    # 上次沒過的先重跑：還是沒過就先停，不用等完整測試
            res, still = quick_rerun(last, log, tmp)
            if res is False:
                quick_fail = still
                return False
        paths = {}
        hist = load_times(real_data) if gui and not cloud and not light else {}
        eta_reset(log, hist)                                        # v0.62：每一項花多久、預計還要幾分鐘
        rep.timed = True
        if hist:
            log(f"（上次完整測試大約 {sum(hist.values()) / 60:.0f} 分鐘；跑的時候會寫預計還要多久）")
        rep.check("程式載入", check_imports)
        rep.check("產生合成資料", lambda: paths.update(write_all(os.path.join(tmp, "data"))) or f"{len(paths)} 個檔案")
        for name, fn in ([] if light else _nongui_checks(paths, tmp)):
            rep.check(name, fn)
        if gui and require_gui and cloud and not light:            # 雲端：「先重跑上次沒過的」實際跑一次（你電腦上沒過時才會用到）
            rep.check("先重跑上次沒過的（模擬一次）", lambda: _check_quick(tmp, log))
        if gui:
            run_gui(rep)
    finally:
        _stop_supervisor()
        if old_env is None:
            os.environ.pop("MAGIC_DATA", None)
        else:
            os.environ["MAGIC_DATA"] = old_env
        if old_net is None:
            os.environ.pop("YEEP_NETWORK", None)
        else:
            os.environ["YEEP_NETWORK"] = old_net
        shutil.rmtree(tmp, ignore_errors=True)
        if quick_fail is not None:
            _report_shots(log)
            rep.failed, rep.fail_info = [i["check"] for i in quick_fail], quick_fail
            if require_gui and not cloud:
                save_last(real_data, rep)
            log(f"\n✗ 上次沒過的還是沒過：{'、'.join(rep.failed)}。這次先停在這裡（不用等完整測試）。")
    if quick_fail is not None:
        TMP.cleanup()
        return False
    if require_gui and rep.perf and perf_factor() == 1:
        _record_perf(rep.perf, real_data, log, getattr(rep, "perf_why", None))   # 沒通過也記下來（才知道差多少）
    if require_gui and not cloud:                                   # 平常開軟體花多久、卡在哪（logs/startup.log）
        try:
            from .gui.startup_trace import last_summary
            st_lines = last_summary(os.path.join(str(real_data), "logs", "startup.log"))
        except Exception:
            st_lines = []
        if st_lines:
            log("")
            for ln in st_lines:
                log("  " + ln)
    if require_gui and gui and not cloud and not light:
        save_last(real_data, rep)                                   # 沒過的記下來：下次收更新先重跑（輕量不動完整測試的紀錄）

    def temp_gone():                                               # 暫存資料用完就刪（yeep_core/tmpfiles）
        late = len(TMP.tracked())
        left, tried = still_there(TMP.cleanup)
        assert not left, f"測試的暫存資料刪不掉（試了 {tried:.0f} 秒，檔案還開著）：{left}；卡住的是：{'、'.join(_leftovers(left)) or '（空資料夾）'}"
        old_n = TMP.sweep_old("magic_", empty_tmp=True)                            # 以前的測試 / 當掉留下、超過兩天的也一起清
        return ("這次測試建的暫存資料夾都刪掉了，沒有留在電腦上" + (f"（{late} 個由最後的清理刪掉）" if late else "")
                + (f"；另外清掉 {old_n} 個以前留下的殘留" if old_n else ""))
    rep.check("測試的暫存資料用完都刪掉", temp_gone)
    lines_ = TT.summary_lines(_ETA["rec"], 5) if _ETA["on"] else []
    if lines_:                                                     # v0.62：看哪幾項最值得加快（收更新報告也抄這段）
        log("")
        for ln in lines_:
            log(ln)
    if _ETA["on"] and gui and not cloud and not light and not rep.failed and _ETA["rec"]:
        save_times(real_data, _ETA["rec"])                        # 下次收更新算「預計還要幾分鐘」
    _ETA["on"] = False
    if rep.failed:
        _report_shots(log)
        log(f"\n✗ {len(rep.failed)} / {rep.n} 項沒有通過：{'、'.join(rep.failed)}")
        if "介面流暢度" in rep.failed:                           # v0.59：不用往上捲：最慢的是哪一頁、哪一欄
            for ln in getattr(rep, "perf_hint", None) or []:
                log("  → " + ln)
        return False
    log(f"\n✓ 全部 {rep.n} 項通過")
    return True


def _check_quick(tmp, log):
    """假裝上次「說明卡片的滾輪」和「設定與工具」沒過：先重跑這兩項要能過；用自己的設定資料夾，不影響後面的完整測試。"""
    rec = {"time": "模擬", "version": "test", "failed": [
        {"check": "軟體視窗：每台機台、每個功能實際畫一次", "gui": ["_gui_wheel"]},
        {"check": "設定與工具", "gui": []},
        {"check": "介面流暢度", "gui": []}]}
    lines = []
    old = os.environ.get("MAGIC_DATA")
    res, still = quick_rerun(rec, lines.append, tmp)          # v0.46：quick_rerun 自己換設定資料夾、做完換回來
    assert os.environ.get("MAGIC_DATA") == old, "先重跑完設定資料夾要換回來（後面的完整測試才不會被影響）"
    text = "\n".join(lines)
    assert "quick_appdata" in text, text
    if res is not True:
        raise AssertionError("先重跑上次沒過的沒有過：\n      " + text.replace("\n", "\n      "))
    assert "_gui_wheel" in text and "設定與工具" in text and "流暢度 要跑完整的測試" in text, text
    return "說明卡片的滾輪、設定與工具 先重跑過了；流暢度留給完整測試"


def _report_shots(log):
    if not _SHOTS:
        return
    log("\n◙ 沒過時的畫面（紅框 = 被切掉的地方；連同上面的訊息一起貼給 Claude，一眼就知道是哪一塊）：")
    for fp, title in _SHOTS:
        log(f"  {fp}　{title[:80]}")
    if os.environ.get("CI"):                      # 雲端：把畫面印進紀錄（下載不了 artifact 的地方也看得到）
        import base64
        import io
        for fp, _title in _SHOTS:
            try:
                from PIL import Image
                im = Image.open(fp).convert("RGB")
                if im.width > 1400:
                    im = im.resize((1400, int(im.height * 1400 / im.width)))
                buf = io.BytesIO()
                im.save(buf, "JPEG", quality=82)
                b = base64.b64encode(buf.getvalue()).decode()
            except Exception:
                continue
            print(f"==SHOT {os.path.basename(fp)}==")
            for k in range(0, len(b), 2000):
                print(b[k:k + 2000])
            print("==END==", flush=True)


def _wrap_gui_tests():
    """所有 _gui_xxx(app, …) 測試包上計時（巢狀的也算：外層扣掉裡面的時間）。"""
    import inspect
    g = globals()
    for k, v in list(g.items()):
        if not (k.startswith("_gui_") and inspect.isfunction(v)) or getattr(v, "__wrapped__", None):
            continue
        try:
            ps = list(inspect.signature(v).parameters)
        except (TypeError, ValueError):
            continue
        if ps and ps[0] == "app":
            g[k] = _timed_gui(v)


_wrap_gui_tests()


if __name__ == "__main__":
    sys.exit(0 if main(gui="--no-gui" not in sys.argv, require_gui="--release" in sys.argv) else 1)
