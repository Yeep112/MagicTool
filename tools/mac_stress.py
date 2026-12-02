"""Mac 壓力測試（不算發佈把關）：反覆切頁、開關視窗幾百次，量 Tk 卡住（update() 停不下來）的機率。

一次只改一個地方比較：
  --variant update      現在自我測試的做法：每一步之後 root.update()
  --variant idletasks   update_idletasks() ＋ 計時等待（after + wait_variable，時間到一定回來）
  --variant activate    和 update 一樣，但一開始先把軟體叫到最前面
用不同的 Python（setup-python 3.12 / 3.13，Tk 版本不同）各跑一次，就能比較新版 Tk。

做法：開好幾個子行程，每個子行程跑 --rounds 輪；子行程超過 --timeout 秒沒結束 = 卡住（先印出當時的堆疊）。
最後印出「卡住 N / M 批」。永遠以 0 結束（這是量測，不是測試）。

  python tools/mac_stress.py --variant update --batches 8 --rounds 40
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


# ---------------------------------------------------------------------------------------------- 子行程：真的開軟體操作
def child(variant, rounds, seed):
    import faulthandler
    import tkinter as tk
    os.environ["MAGIC_DATA"] = tempfile.mkdtemp(prefix="magic_stress_")
    os.environ.setdefault("MAGIC_NO_UPDATE", "1")
    faulthandler.enable()
    import matplotlib
    matplotlib.use("TkAgg")
    from magic.gui.app import App, prepare
    root = tk.Tk()
    prepare(root)
    app = App(root, check_updates=False)
    root.geometry("1400x860+0+0")
    info = {"tk": str(root.tk.call("info", "patchlevel")), "ws": str(root.tk.call("tk", "windowingsystem")),
            "python": sys.version.split()[0]}

    def settle(ms=30):
        if variant == "idletasks":
            root.update_idletasks()
            v = tk.IntVar(root, 0)
            root.after(ms, lambda: v.set(1))          # 計時等待：時間到一定回來（事件照樣處理）
            root.wait_variable(v)
        else:
            root.update()

    if variant == "activate":
        try:
            root.lift()
            root.attributes("-topmost", True)
            root.focus_force()
            if sys.platform == "darwin":
                subprocess.run(["osascript", "-e",
                                f'tell application "System Events" to set frontmost of (first process whose unix id is {os.getpid()}) to true'],
                               capture_output=True, timeout=10)
            root.after(500, lambda: root.attributes("-topmost", False))
        except Exception as e:
            info["activate_error"] = str(e)
    t0 = time.time()
    while time.time() - t0 < 30 and not all(k in app.pages for k in app.keys()):
        settle()
    app.open_demo()
    for _ in range(40):
        settle()
    info["focus_at_start"] = str(root.focus_get())
    keys = list(app.keys())
    ops = 0
    for r in range(rounds):
        for k in keys:
            app.segment.select(k)
            settle()
            ops += 1
        # 開關小視窗（和自我測試卡住過的地方一樣：蝕刻精靈、設定、整批）
        try:
            ep = app.pages["Etching"]
            app.segment.select("Etching")
            settle()
            wz = ep.data.new_record()
            settle()
            settle()
            wz.destroy()
            settle()
            from magic.gui.settings_dialog import SettingsDialog
            sd = SettingsDialog(app)
            settle()
            sd.destroy()
            settle()
            ops += 4
        except Exception as e:
            info.setdefault("errors", []).append(f"{type(e).__name__}: {e}")
        if r % 10 == 0:
            print(f"  第 {r + 1}/{rounds} 輪（{ops} 個動作，{time.time() - t0:.0f} 秒）", flush=True)
    info["ops"] = ops
    info["seconds"] = round(time.time() - t0, 1)
    print("RESULT " + json.dumps(info, ensure_ascii=False), flush=True)
    app.close()
    try:
        root.destroy()
    except Exception:
        pass


# ---------------------------------------------------------------------------------------------- 父行程：開子行程、計時
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--variant", default="update", choices=["update", "idletasks", "activate"])
    ap.add_argument("--batches", type=int, default=8)
    ap.add_argument("--rounds", type=int, default=40)
    ap.add_argument("--timeout", type=float, default=240)
    ap.add_argument("--child", action="store_true")
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args()
    if a.child:
        child(a.variant, a.rounds, a.seed)
        return 0
    print(f"== Mac 壓力測試：variant={a.variant}，{a.batches} 批 × {a.rounds} 輪，Python {sys.version.split()[0]}")
    hung, done, errs, infos = 0, 0, 0, []
    t_all = time.time()
    for b in range(a.batches):
        cmd = [sys.executable, os.path.abspath(__file__), "--child", "--variant", a.variant,
               "--rounds", str(a.rounds), "--seed", str(b)]
        env = dict(os.environ, PYTHONFAULTHANDLER="1")
        t0 = time.time()
        p = subprocess.Popen(cmd, cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                             encoding="utf-8", errors="replace")
        try:
            out, _ = p.communicate(timeout=a.timeout)
            res = [ln for ln in out.splitlines() if ln.startswith("RESULT ")]
            if res:
                done += 1
                infos.append(json.loads(res[-1][7:]))
                print(f"  第 {b + 1} 批：完成（{time.time() - t0:.0f} 秒）{res[-1][7:]}")
            else:
                errs += 1
                print(f"  第 {b + 1} 批：結束但沒有結果（{p.returncode}）\n" + "\n".join(out.splitlines()[-25:]))
        except subprocess.TimeoutExpired:
            hung += 1
            try:
                import signal
                p.send_signal(signal.SIGABRT)              # faulthandler 會印出卡住的地方
                out, _ = p.communicate(timeout=15)
            except Exception:
                p.kill()
                out, _ = p.communicate()
            print(f"  第 {b + 1} 批：卡住了（超過 {a.timeout:.0f} 秒）。最後的輸出：")
            print("\n".join("    " + ln for ln in (out or "").splitlines()[-40:]))
    tk_ver = infos[0]["tk"] if infos else "?"
    print(f"== 結果：variant={a.variant}　Python {sys.version.split()[0]}　Tk {tk_ver}　"
          f"卡住 {hung} / {a.batches} 批，完成 {done}，其他錯誤 {errs}（{time.time() - t_all:.0f} 秒）")
    if infos:
        print("   一開始的焦點：" + "、".join(sorted({str(i.get('focus_at_start')) for i in infos})))
    return 0


if __name__ == "__main__":
    sys.exit(main())
