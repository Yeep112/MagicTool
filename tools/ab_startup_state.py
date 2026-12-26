"""python startup_state.py <repo> <資料夾>：做一份「平常用過」的狀態：每一頁都有資料夾、選了檔、樣品、Flake 設計。"""
import os, sys, time
repo, data = sys.argv[1:3]; os.chdir(repo); sys.path.insert(0, repo)
os.environ["MAGIC_DATA"] = data; os.environ["YEEP_DATA"] = data; os.makedirs(data, exist_ok=True)
import tkinter as tk, matplotlib; matplotlib.use("TkAgg")
from magic.gui.app import App, prepare
root = tk.Tk(); root.withdraw(); prepare(root); app = App(root, check_updates=False)
app.offline.probe = lambda: False; app.check_pending = lambda *a, **k: None
root.deiconify(); root.geometry("1900x1000+0+0")
def pump(cond, limit=30.0):
    t = time.perf_counter()
    while time.perf_counter() - t < limit:
        root.update()
        if cond(): return True
        time.sleep(0.005)
    return False
pump(lambda: all(k in app.pages for k in ("PPMS", "SQUID", "Raman", "AFM", "Samples", "Flake")), 25)
app.open_demo(); pump(lambda: False, 3)
app.page("AFM").open_demo(); pump(lambda: app.page("AFM").img is not None, 10)
sp = app.page("Samples"); sp.open_demo(); pump(lambda: False, 1)
for k in ("SQUID", "Raman", "PPMS"):
    app.switch(k); p = app.page(k); g = p.gen; p.data.tree.selection_set(p.data.tree.get_children()[:2]); p.plot(); pump(lambda: p.gen > g and p.busy is None, 15); pump(lambda: False, .5)
app.save_state() if hasattr(app, "save_state") else app.save_state_soon(); pump(lambda: False, 1.5)
print(sorted(os.listdir(data)))
try: app.close()
except Exception as e: print(type(e).__name__, e); root.destroy()
