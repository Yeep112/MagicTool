"""Windows 計時器調成 1 ms 之後，1 ms 間隔的效果：切頁多快、背景多慢。python ab_mix.py <repo>"""
import os, sys, time, threading, tempfile, shutil, statistics as S
repo = sys.argv[1] if len(sys.argv) > 1 else os.getcwd(); os.chdir(repo); sys.path.insert(0, repo)
D = tempfile.mkdtemp(prefix="magic_ab_"); os.environ["MAGIC_DATA"] = D; os.environ["YEEP_DATA"] = D
import tkinter as tk, matplotlib; matplotlib.use("TkAgg")
import numpy as np
from scipy.optimize import curve_fit
from magic.gui.app import App, prepare
root = tk.Tk(); root.withdraw(); prepare(root); app = App(root, check_updates=False)
app.offline.probe = lambda: False; app.check_pending = lambda *a, **k: None
root.deiconify(); root.geometry("1500x900+0+0")
def pump(cond, limit=30.0):
    t = time.perf_counter()
    while time.perf_counter() - t < limit:
        root.update()
        if cond(): return True
        time.sleep(0.005)
    return False
pump(lambda: all(k in app.pages for k in ("PPMS", "SQUID", "Raman", "AFM", "Samples", "Flake")), 25)
app.open_demo(); pump(lambda: False, 4)
stop = [True]
def burn():
    x = 0
    while not stop[0]:
        for i in range(2000): x = (x * 31 + i) % 1000003
def ui(iv, load):
    sys.setswitchinterval(iv); stop[0] = not load; th = [threading.Thread(target=burn, daemon=True) for _ in range(load)]
    for t in th: t.start()
    time.sleep(0.05); sw = []
    for r in range(2):
        for k in ("PPMS", "SQUID", "Raman", "Etching", "AFM", "Samples"):
            t = time.perf_counter(); app.switch(k); root.update(); sw.append((time.perf_counter() - t) * 1e3)
    stop[0] = True
    for t in th: t.join()
    return f"{S.median(sw):.0f}（最慢 {max(sw):.0f}）"
def py():
    x = 0
    for i in range(600000): x = (x * 31 + i) % 1000003
X = np.linspace(0, 1, 200); Y = np.exp(-3 * X) + .1
def fit():
    for _ in range(60): curve_fit(lambda t, a, b, c: a * np.exp(-b * t) + c, X, Y, p0=(1, 1, 0))
def tp(job, n, iv):
    sys.setswitchinterval(iv); out = []
    for _ in range(3):
        left = [n]; t = time.perf_counter()
        def w(): job(); left[0] -= 1
        for _ in range(n): threading.Thread(target=w, daemon=True).start()
        while left[0]: root.update(); time.sleep(0.005)
        out.append((time.perf_counter() - t) * 1e3)
    return f"{S.median(out):.0f}"
for timer in (False, True):
    if timer:
        if os.name != "nt": break
        import ctypes; ctypes.windll.winmm.timeBeginPeriod(1)
    print(f"@@ ---- 計時器 {'1 ms' if timer else '預設'}", flush=True)
    for iv in (0.005, 0.002, 0.001, 0.0005):
        print(f"@@ 間隔 {iv * 1000:g} ms｜切頁：背景 0 條 {ui(iv, 0)}、1 條 {ui(iv, 1)}、2 條 {ui(iv, 2)} ms｜背景做完：純 Python ×1 {tp(py, 1, iv)} ×2 {tp(py, 2, iv)} ×3 {tp(py, 3, iv)}、擬合 ×1 {tp(fit, 1, iv)} ×2 {tp(fit, 2, iv)} ×3 {tp(fit, 3, iv)} ms", flush=True)
root.destroy(); shutil.rmtree(D, ignore_errors=True)
