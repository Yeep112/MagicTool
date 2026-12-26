"""主執行緒畫圖（純 Python，很少放開鎖）時，背景有 0～2 條在算：不同的換手間隔各要多久；還有自我測試的「最長停頓」。python ab_draw.py <repo>"""
import os, sys, time, threading, tempfile, shutil, statistics as S
repo = sys.argv[1] if len(sys.argv) > 1 else os.getcwd(); os.chdir(repo); sys.path.insert(0, repo)
D = tempfile.mkdtemp(prefix="magic_ab_"); os.environ["MAGIC_DATA"] = D; os.environ["YEEP_DATA"] = D
import tkinter as tk, matplotlib; matplotlib.use("TkAgg")
from magic.gui.app import App, prepare
from magic.core import gilshare as G
root = tk.Tk(); root.withdraw(); prepare(root); app = App(root, check_updates=False)
app.offline.probe = lambda: False; app.check_pending = lambda *a, **k: None
root.deiconify(); root.geometry("1500x900+0+0")
gaps, last = [], [time.perf_counter()]
def beat():
    now = time.perf_counter(); gaps.append(now - last[0]); last[0] = now; root.after(10, beat)
root.after(10, beat)
def pump(cond=lambda: False, limit=30.0):
    t = time.perf_counter()
    while time.perf_counter() - t < limit:
        root.update()
        if cond(): return True
        time.sleep(0.005)
    return False
pump(lambda: all(k in app.pages for k in ("PPMS", "SQUID", "Raman", "AFM", "Samples", "Flake")), 25)
app.open_demo(); pump(limit=4)
p = app.pages["Raman"]; app.segment.select("Raman"); pump(limit=1.5)
real = sys.setswitchinterval
def force(iv):
    """這一段固定用 iv（None = 照程式自己的）"""
    if iv is None: G._apply_real() if hasattr(G, "_apply_real") else G._apply()
    G._on = iv is None
    if iv is not None: real(iv)
    else: G._apply()
def stall(n=5):
    tops = []
    for k in range(n):
        p.features.select("光譜檢視"); p.data.tree.selection_set(p.data.tree.get_children()[:1]); p.plot(); pump(lambda: p.busy is None, 10); pump(limit=0.4)
        p.features.select("多檔峰值總表"); p.data.select_all(); gaps.clear(); last[0] = time.perf_counter(); g0 = p.gen
        p.plot(); pump(lambda: p.gen > g0 and p.busy is None, 30); tops.append(max(gaps) * 1e3)
    return tops
stop = [True]
def burn():
    x = 0
    while not stop[0]:
        for i in range(2000): x = (x * 31 + i) % 1000003
def draw(load, n=4):
    stop[0] = not load; th = [threading.Thread(target=burn, daemon=True) for _ in range(load)]
    for t in th: t.start()
    time.sleep(0.05); out = []
    for _ in range(n):
        t = time.perf_counter(); p.right.fig.canvas.draw(); out.append((time.perf_counter() - t) * 1e3)
    stop[0] = True
    for t in th: t.join()
    return S.median(out)
def sw(load):
    stop[0] = not load; th = [threading.Thread(target=burn, daemon=True) for _ in range(load)]
    for t in th: t.start()
    time.sleep(0.05); out = []
    for r in range(2):
        for k in ("PPMS", "SQUID", "Raman", "Etching", "AFM", "Samples"):
            t = time.perf_counter(); app.switch(k); root.update(); out.append((time.perf_counter() - t) * 1e3)
    stop[0] = True
    for t in th: t.join()
    app.switch("Raman"); return S.median(out)
import platform; print("@@ Python", platform.python_version(), "核心", os.cpu_count(), "gil mode", G.SOLO, G.MANY, flush=True)
for r in range(2):
    for iv in (None, 0.0005, 0.001, 0.002, 0.005):
        force(iv); st = stall(4); d0, d1, d2 = draw(0), draw(1), draw(2); s1 = sw(1)
        print(f"@@ 間隔 {'程式自己的' if iv is None else f'{iv * 1000:g} ms'}｜最長停頓 {' '.join(f'{v:.0f}' for v in st)}（中位數 {S.median(st):.0f}）｜畫圖：背景 0 條 {d0:.0f}、1 條 {d1:.0f}、2 條 {d2:.0f} ms｜切頁：背景 1 條 {s1:.0f} ms", flush=True)
force(None); root.destroy(); shutil.rmtree(D, ignore_errors=True)
