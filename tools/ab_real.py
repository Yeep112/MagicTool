"""真的背景工作在跑時切頁（App.submit 送進去的），照新的設定。"""
import os, sys, time, tempfile, shutil, statistics as S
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
stop = [False]
def burn():
    x = 0
    while not stop[0]:
        for i in range(2000): x = (x * 31 + i) % 1000003
for n in (0, 1, 2, 3):
    stop[0] = False; fs = [app.submit(burn) for _ in range(n)]; pump(lambda: False, 0.2); sw = []
    for r in range(2):
        for k in ("PPMS", "SQUID", "Raman", "Etching", "AFM", "Samples"):
            t = time.perf_counter(); app.switch(k); root.update(); sw.append((time.perf_counter() - t) * 1e3)
    stop[0] = True; [f.result(20) for f in fs]
    print(f"@@ {os.path.basename(repo)} 背景 {n} 件：切頁中位數 {S.median(sw):.0f}、最慢 {max(sw):.0f} ms，間隔 {sys.getswitchinterval() * 1000:g} ms", flush=True)
root.destroy(); shutil.rmtree(D, ignore_errors=True)
