"""python stall.py <repo> [次數] [選項：nothumbs classic prof]：重現自我測試的「背景計算時畫面最長停頓」，每次印最長的三個間隔。"""
import os, sys, time, cProfile, pstats, io
repo, n = sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 6
opts = set(sys.argv[3:])
sys.path.insert(0, repo); os.chdir(repo)
from magic.yeep_core import tmpfiles as TMP
D = TMP.mkdtemp("magic_ab_"); os.environ["MAGIC_DATA"] = D; os.environ["YEEP_DATA"] = D
import tkinter as tk, matplotlib; matplotlib.use("TkAgg")
from magic.gui.app import App, prepare
root = tk.Tk(); root.withdraw(); prepare(root); app = App(root, check_updates=False)
app.offline.probe = lambda: False; app.check_pending = lambda *a, **k: None
if "nothumbs" in opts: app.state["list_thumbs"] = False
if "classic" in opts: app.view["look"] = "經典"
root.deiconify(); root.geometry("1500x900+0+0")
gaps, last = [], [time.perf_counter()]
def beat():
    now = time.perf_counter(); gaps.append(now - last[0]); last[0] = now; root.after(10, beat)
root.after(10, beat)
def pump(cond, limit=30.0):
    t = time.perf_counter()
    while time.perf_counter() - t < limit:
        root.update()
        if cond(): return True
        time.sleep(0.005)
    return False
pump(lambda: all(k in app.pages for k in ("PPMS", "SQUID", "Raman", "AFM", "Samples", "Flake")), 25)
app.open_demo(); pump(lambda: all(p.data.files for p in app.pages.values() if getattr(p, "inst", None) and p.inst.source == "files"), 15)
pump(lambda: False, 2.0)
p = app.pages["Raman"]; app.segment.select("Raman"); pump(lambda: False, 1.5)
p.features.select("光譜檢視"); pump(lambda: p.busy is None, 10); pump(lambda: False, 0.6)
if "look" in opts and hasattr(p.right, "set_look"): p.right.set_look("經典"); pump(lambda: False, .5)
tops = []
for k in range(n):
    p.features.select("光譜檢視"); p.data.tree.selection_set(p.data.tree.get_children()[:1]); p.plot(); pump(lambda: p.busy is None, 10); pump(lambda: False, 0.5)
    p.features.select("多檔峰值總表"); p.data.select_all()
    pr = cProfile.Profile() if "prof" in opts else None
    gaps.clear(); last[0] = time.perf_counter(); g0 = p.gen
    if pr: pr.enable()
    p.plot(); pump(lambda: p.gen > g0 and p.busy is None, 30)
    if pr: pr.disable()
    g = sorted(gaps)[::-1][:3]; tops.append(g[0] * 1000)
    if pr and k == n - 1:
        s = io.StringIO(); pstats.Stats(pr, stream=s).sort_stats("cumulative").print_stats(55); print(s.getvalue()[:9000])
import statistics as S
print(f"@@AB {os.path.basename(repo):10s} {' '.join(sorted(opts)):10s} 最長 " + " ".join(f"{v:4.0f}" for v in tops) + f"   中位數 {S.median(tops):.0f}  第一次 {tops[0]:.0f}", flush=True)
root.destroy(); TMP.remove(D)
