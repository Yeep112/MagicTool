"""python textcost.py：有沒有 mpltext，第一次畫、重畫、改大小各要多久（22 個光譜的總表，Agg）。"""
import os, sys, time, statistics as S, glob, tempfile, shutil
sys.path.insert(0, os.getcwd())
import matplotlib; matplotlib.use("Agg")
from matplotlib.figure import Figure
from matplotlib.backends.backend_agg import FigureCanvasAgg
from magic.testdata import write_all
from magic.core import plotstyle as PS, figlook as FL
from magic.runner import make_items, parse_params
from magic.core.registry import find
from magic.core.columns import fix_params
PS.apply(); look = sys.argv[2] if len(sys.argv) > 2 else "清爽"; FL.set_default(look)
if sys.argv[1] == "on":
    from magic.core import mpltext as MT; print("@@", MT.install())

d = tempfile.mkdtemp(); write_all(d)
one = [f for f in sorted(glob.glob(os.path.join(d, "Raman", "*"))) if "monolayer" in f][0]; many = []
def batch(tag):
    out = []
    for i in range(22):
        q = os.path.join(d, f"{tag}_copy_{i:02d}.txt"); shutil.copy(one, q); out.append(q)
    return out
a = find("Raman", "多檔峰值總表")
T = {"第一次": [], "重畫": [], "改大小": []}
for r in range(7):
    items = make_items("Raman", batch(f"synthetic_{r}")); p, _ = fix_params(a.params, parse_params(a, {}), items); data = a.compute(items, dict(p), lambda *x, **k: None)
    fig = Figure(figsize=(6.9, 5.2), dpi=100, layout="constrained"); FigureCanvasAgg(fig); FL.mark(fig)
    a.func(fig, items, dict(p), data); PS.apply_style(fig, dict(look=look, grid=True))
    t0 = time.perf_counter(); fig.canvas.draw(); t1 = time.perf_counter(); fig.canvas.draw(); t2 = time.perf_counter()
    fig.set_size_inches(7.2 + r / 50, 5.4); t3 = time.perf_counter(); fig.canvas.draw(); t4 = time.perf_counter()
    if r: T["第一次"].append(t1 - t0); T["重畫"].append(t2 - t1); T["改大小"].append(t4 - t3)
print("@@", f"{sys.argv[1]:5s} {look}", "　".join(f"{k} {S.median(v) * 1e3:.0f}" for k, v in T.items()), "ms", flush=True)
shutil.rmtree(d)
