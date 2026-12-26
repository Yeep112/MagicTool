"""背景載入 scipy 的時候，主執行緒（每 10 ms 一次心跳＋每次做一點 Tk 的事）最長停多久。python ab_lib.py [one|steps]"""
import sys, time, threading, importlib, tkinter as tk
import numpy
mode = sys.argv[1]; iv = float(sys.argv[2]) if len(sys.argv) > 2 else 0.001
root = tk.Tk(); lab = tk.Label(root, text="x"); lab.pack(); root.update()
STEPS = ("scipy.special", "scipy.linalg", "scipy.sparse", "scipy.optimize", "scipy.spatial", "scipy.interpolate", "scipy.ndimage", "scipy.fft", "scipy.stats", "scipy.signal")
gaps, last, done, parts = [], [time.perf_counter()], [None], []
def load():
    sys.setswitchinterval(iv); t = time.perf_counter()
    for m in (("scipy.signal", "scipy.optimize", "scipy.ndimage") if mode == "one" else STEPS):
        t1 = time.perf_counter(); importlib.import_module(m); parts.append((m, round((time.perf_counter() - t1) * 1e3)))
        if mode == "steps": time.sleep(0.02)
    done[0] = time.perf_counter() - t; sys.setswitchinterval(0.005)
def beat():
    t = time.perf_counter(); gaps.append(t - last[0]); last[0] = t
    for i in range(20): lab.configure(text=str(i))
    if done[0] is None: root.after(10, beat)
    else: root.quit()
root.after(200, lambda: (gaps.clear(), last.__setitem__(0, time.perf_counter()), threading.Thread(target=load, daemon=True).start(), beat()))
root.mainloop(); g = sorted(gaps)[::-1]
print(f"@@ {mode} 切換間隔 {iv * 1000:g} ms：載入 {done[0] * 1000:.0f} ms，最長停頓", [round(x * 1000) for x in g[:8]], "超過 50 ms 的", sum(x > .05 for x in g), parts if mode == "steps" else "", flush=True)
