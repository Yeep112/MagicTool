"""換手間隔縮短，背景計算會慢多少？每條執行緒做一樣多的事，量全部做完要多久（主執行緒在 mainloop 裡等）。"""
import sys, time, threading, io, statistics as S, tkinter as tk
import numpy as np, pandas as pd
root = tk.Tk(); root.update()
text = "\n".join("%d,%.4f,%.4f" % (i, i * .1, i * .2) for i in range(60000)); arr = np.random.default_rng(0).normal(size=(400, 400))
def py():
    x = 0
    for i in range(6_000_00): x = (x * 31 + i) % 1000003
def csv():
    for _ in range(12): pd.read_csv(io.StringIO(text))
def fit():
    from scipy.optimize import curve_fit
    x = np.linspace(0, 1, 200); y = np.exp(-3 * x) + .1
    for _ in range(60): curve_fit(lambda t, a, b, c: a * np.exp(-b * t) + c, x, y, p0=(1, 1, 0))
def lin():
    for _ in range(25): np.linalg.svd(arr[:160, :160])
fit(); csv()
def run(job, n):
    left = [n]; t = time.perf_counter()
    def w(): job(); left[0] -= 1
    for _ in range(n): threading.Thread(target=w, daemon=True).start()
    def chk(): root.quit() if left[0] == 0 else root.after(5, chk)
    root.after(5, chk); root.mainloop(); return (time.perf_counter() - t) * 1e3
for name, job in (("純 Python", py), ("讀 CSV", csv), ("擬合", fit), ("矩陣", lin)):
    for n in (1, 2, 3):
        row = []
        for iv in (0.005, 0.001, 0.0005, 0.0002, 0.0001):
            sys.setswitchinterval(iv); row.append(f"{iv * 1000:g} ms→{S.median(run(job, n) for _ in range(3)):.0f}")
        print(f"@@ {name} × {n} 條：" + "　".join(row), flush=True)
