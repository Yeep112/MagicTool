"""跑真的自我測試（輕量），記下「背景計算時畫面最長停頓」那幾秒每個執行緒在做什麼、有沒有記憶體回收。python ab_trace.py <repo>"""
import os, sys, time, threading, gc, collections
repo = sys.argv[1]; os.chdir(repo); sys.path.insert(0, repo); sys.argv = ["selftest"]
os.environ["MAGIC_PERF_FACTOR"] = "4"; os.environ["MAGIC_LIGHT_ON_CI"] = "1"
import magic.selftest as ST
from magic.gui import page as PG
main = threading.main_thread().ident
marks, samples, gcs = [], collections.deque(maxlen=60000), []
def gccb(phase, info):
    if phase == "start": gccb.t = time.perf_counter()
    else:
        d = time.perf_counter() - gccb.t
        if d > 0.03: gcs.append((gccb.t, d, info.get("generation"), info.get("collected"), threading.current_thread().name))
gc.callbacks.append(gccb)
def leaf(f, n=4):
    out = []
    while f is not None and len(out) < n:
        fn = f.f_code.co_filename.replace("\\", "/"); out.append(f"{fn.rsplit('/', 1)[-1]}:{f.f_lineno} {f.f_code.co_name}"); f = f.f_back
    return " < ".join(out)
def sampler():
    while True:
        t = time.perf_counter(); fr = sys._current_frames(); me = threading.get_ident()
        samples.append((t, {k: leaf(v, 9 if k == main else 5) for k, v in fr.items() if k != me})); time.sleep(0.01)
threading.Thread(target=sampler, daemon=True, name="sampler").start()
o = PG.Page.plot
def plot(self, *a, **k):
    if self.key == "Raman" and self.current is not None and self.current.name == "多檔峰值總表": marks.append(time.perf_counter())
    return o(self, *a, **k)
PG.Page.plot = plot
import magic.core.gilshare as G
try:
    ST.main(gui=True, require_gui=True, light=True)
except SystemExit: pass
names = {t.ident: t.name for t in threading.enumerate()}
print("@@ repo", os.path.basename(repo), sys.version.split()[0], "marks", len(marks), "gc>30ms", [(round((t - marks[-1]) * 1e3) if marks else 0, round(d * 1e3), g, c, n) for t, d, g, c, n in gcs][-12:], flush=True)
if marks:
    for m in marks[-1:]:
        s = [x for x in samples if m - 0.05 <= x[0] <= m + 4]
        prev = None; 
        for a, b in zip(s, s[1:]):
            if b[0] - a[0] > 0.15: print(f"@@   取樣間隔 {(a[0] - m) * 1e3:.0f} → {(b[0] - m) * 1e3:.0f} ms（鎖被拿著 {(b[0] - a[0]) * 1e3:.0f} ms）｜前 主：{a[1].get(main, '')[:260]}｜別的 {[v[:160] for k, v in a[1].items() if k != main and 'wait' not in v.split(' < ')[0]]}", flush=True)
        last = None
        for t, fr in s:
            q = " < ".join(x.split(" ", 1)[-1] for x in fr.get(main, "").split(" < ")[:9]); w = [v.split(" < ")[0] + " < " + " < ".join(v.split(" < ")[1:3]) for k, v in fr.items() if k != main and "wait" not in v.split(" < ")[0]]
            key = (fr.get(main, "").split(" < ")[2:5], tuple(x.split(" < ")[-1] for x in w))
            if last is None or t - last > 0.08: print(f"@@ {(t - m) * 1e3:6.0f} ms 主：{fr.get(main, '')[:230]}｜背景：{' ‖ '.join(x[:120] for x in w)[:260]}", flush=True); last = t
