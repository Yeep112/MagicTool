"""背景有一條執行緒一直在算（純 Python）時，切頁、改字、排版各要多久；sys.setswitchinterval 不同值比較。python ab_gil.py [repo]"""
import os, sys, time, threading, tempfile, shutil, statistics as S
repo = sys.argv[1] if len(sys.argv) > 1 else os.getcwd(); os.chdir(repo); sys.path.insert(0, repo)
D = tempfile.mkdtemp(prefix="magic_ab_"); os.environ["MAGIC_DATA"] = D; os.environ["YEEP_DATA"] = D
import tkinter as tk, matplotlib; matplotlib.use("TkAgg")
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
def measure(iv, load):
    sys.setswitchinterval(iv); stop[0] = not load; th = [threading.Thread(target=burn, daemon=True) for _ in range(load)]
    for t in th: t.start()
    time.sleep(0.05); sw, txt = [], []; keys = ["PPMS", "SQUID", "Raman", "Etching", "AFM", "Samples"]
    for r in range(3):
        for k in keys:
            t = time.perf_counter(); app.switch(k); root.update(); sw.append((time.perf_counter() - t) * 1e3)
    lab = tk.Label(root)
    for r in range(5):
        t = time.perf_counter()
        for i in range(200): lab.configure(text=str(i))
        txt.append((time.perf_counter() - t) * 1e3)
    stop[0] = True
    for t in th: t.join()
    return S.median(sw), max(sw), S.median(txt)
measure(0.005, 0)
for r in range(2):
    for iv, load in ((0.005, 0), (0.005, 1), (0.001, 1), (0.0005, 1), (0.0001, 1), (0.005, 2), (0.0005, 2)):
        a, b, c = measure(iv, load); print(f"@@ 背景 {load} 條、切換間隔 {iv * 1000:g} ms：切頁中位數 {a:.0f}、最慢 {b:.0f} ms；200 次小動作 {c:.0f} ms", flush=True)
root.destroy(); shutil.rmtree(D, ignore_errors=True)
