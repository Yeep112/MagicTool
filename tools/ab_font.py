"""Windows 上 Arial 為什麼比 DejaVu Sans 慢（只用來量）。"""
import os, sys, time, statistics as S, glob, tempfile, shutil, cProfile, pstats, io
sys.path.insert(0, os.getcwd())
import matplotlib; matplotlib.use("Agg")
from matplotlib import ft2font, font_manager as FM
from matplotlib.figure import Figure
from matplotlib.backends.backend_agg import FigureCanvasAgg
print("@@", matplotlib.__version__, "freetype", ft2font.__freetype_version__, "raqm", getattr(ft2font, "__libraqm_version__", "-"), flush=True)
from magic.core import plotstyle as PS, figlook as FL
PS.apply(); print("@@ cjk", PS.cjk_fonts()[:4], "fonts", FL.fonts("清爽"), FL.fonts("經典"))
def path(n): return FM.findfont(FM.FontProperties(family=[n]), fallback_to_default=False)
names = {n: path(n) for n in dict.fromkeys(FL.fonts("清爽"))}
print("@@", names, {n: os.path.getsize(p) // 1024 for n, p in names.items()}, "KB")
words = [f"synthetic_monolayer_{i:02d}" for i in range(22)] + ["1582.050", "2700", "I(2D)/I(G)", "2D FWHM (cm⁻¹)", "樣品 A"]
def bench(paths, label, flags=None):
    f = FM.get_font(paths)
    t = time.perf_counter()
    for _ in range(10):
        for w in words: f.set_size(10, 100); f.set_text(w, 0.0)
    a = (time.perf_counter() - t) / 10 / len(words) * 1e6
    t = time.perf_counter()
    for _ in range(10):
        for w in words: f.set_size(10, 100); f.set_text(w, 35.0); f.draw_glyphs_to_bitmap(antialiased=True)
    b = (time.perf_counter() - t) / 10 / len(words) * 1e6
    print(f"@@ {label:34s} set_text {a:6.0f} µs　set_text+畫 {b:6.0f} µs", flush=True)
A, D = "Arial" if "Arial" in names else FL.fonts("清爽")[0], "DejaVu Sans"
cj = [n for n in names if n not in (A, D)]
for r in range(2):
    bench([names[A]], "只有 " + A); bench([names[D]], "只有 " + D)
    for n in cj: bench([names[n]], "只有 " + n)
    bench([names[n] for n in FL.fonts("清爽")], "清爽的清單"); bench([names[n] for n in FL.fonts("經典")], "經典的清單")
    bench([names[A]] + [names[n] for n in cj], "Arial + 中文（沒有 DejaVu）"); bench([names[A], names[D]], "Arial + DejaVu（沒有中文）")
# 真的那張圖
from magic.testdata import write_all
from magic.runner import make_items, parse_params
from magic.core.registry import find
from magic.core.columns import fix_params
d = tempfile.mkdtemp(); write_all(d); FL.install_font_cache()
fs = sorted(glob.glob(os.path.join(d, "Raman", "*")))
one = [f for f in fs if "monolayer" in f][0]
many = []
for i in range(22):
    q = os.path.join(d, f"synthetic_copy_{i:02d}.txt"); shutil.copy(one, q); many.append(q)
a = find("Raman", "多檔峰值總表"); items = make_items("Raman", many)
p, _ = fix_params(a.params, parse_params(a, {}), items); data = a.compute(items, dict(p), lambda *x, **k: None)
base = dict(FL._SPEC)
def once(look, fam=None):
    FL.set_default(look)
    if fam: matplotlib.rcParams["font.family"] = fam; matplotlib.rcParams["font.sans-serif"] = fam
    fig = Figure(figsize=(6.9, 5.2), dpi=100, layout="constrained"); FigureCanvasAgg(fig); FL.mark(fig)
    t0 = time.perf_counter(); a.func(fig, items, dict(p), data); t1 = time.perf_counter()
    if fam: FL._fonts_of.cache_clear(); keep = FL._fonts_of; FL._fonts_of = lambda new: tuple(fam)
    PS.apply_style(fig, dict(look=look, grid=True))
    if fam: FL._fonts_of = keep
    t2 = time.perf_counter(); fig.canvas.draw(); t3 = time.perf_counter()
    return [(t1 - t0) * 1e3, (t2 - t1) * 1e3, (t3 - t2) * 1e3, (t3 - t0) * 1e3]
sets = {"經典": ("經典", None), "清爽": ("清爽", None), "清爽＋經典的字型": ("清爽", FL.fonts("經典")), "清爽、Arial＋中文": ("清爽", [A] + cj)}
R = {k: [] for k in sets}
for r in range(12):
    for k, v in sets.items():
        x = once(*v)
        if r > 1: R[k].append(x)
for k, v in R.items(): print(f"@@ {k:18s} func {S.median(x[0] for x in v):.0f}　style {S.median(x[1] for x in v):.0f}　layout+draw {S.median(x[2] for x in v):.0f}　all {S.median(x[3] for x in v):.0f} ms", flush=True)
for k in ("經典", "清爽"):
    pr = cProfile.Profile(); pr.enable()
    for _ in range(3): once(*sets[k])
    pr.disable(); s = io.StringIO(); pstats.Stats(pr, stream=s).sort_stats("tottime").print_stats(16)
    print("@@ ====", k); print("\n".join("@@ " + ln for ln in s.getvalue().splitlines() if ln.strip())[:5200], flush=True)
shutil.rmtree(d)
