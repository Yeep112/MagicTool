"""開發用：拿真實的 SQUID / PPMS / Raman 檔，看自動認檔認成什麼，並用另一種算法核對 Curie–Weiss 的 θ。

    python tools/compare_public.py 檔案或資料夾…

核對的算法和軟體裡的不同：θ 一個一個試（−2000 K 到最低溫），每個 θ 用線性最小平方解 C、χ0，取殘差最小的。
真的檔案不要放進 repo。v0.105.0 用的公開檔案（GitHub repo 名稱）寫在 docs/worklog.md。
"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from magic.core.columns import find_col  # noqa: E402
from magic.core.magnet import curie_weiss  # noqa: E402
from magic.core.suggest import _signal, for_dataset  # noqa: E402
from magic.core.units import parse_range  # noqa: E402
from magic.readers import detect, load  # noqa: E402


def theta_by_scan(T, chi):
    from scipy.optimize import minimize_scalar
    y = chi / np.abs(chi).max()

    def cost(th):
        A = np.c_[1 / (T - th), np.ones_like(T)]
        return float(((A @ np.linalg.lstsq(A, y, rcond=None)[0] - y) ** 2).sum())
    g = np.linspace(-2000, T.min() - 1, 6000)
    i = int(np.argmin([cost(t) for t in g]))
    return minimize_scalar(cost, bounds=(g[max(i - 1, 0)], g[min(i + 1, g.size - 1)]), method="bounded", options=dict(xatol=1e-6)).x


def main(args):
    files = []
    for a in args:
        files += [os.path.join(d, f) for d, _s, fs in os.walk(a) for f in sorted(fs)] if os.path.isdir(a) else [a]
    bad = 0
    for f in files:
        kind = detect(f)
        if kind not in ("PPMS", "SQUID", "Raman"):
            print(f"{os.path.basename(f)}：認不出來")
            continue
        ds = load(f)
        s = for_dataset(ds, kind)
        line = f"{os.path.basename(f)}：{kind}，{s['analysis'] + '（' + s['why'] + '）' if s else '不建議（停在快速檢視）'}"
        if s and s["analysis"].startswith("Curie"):
            T, H = (np.asarray(ds.df[find_col(ds.df, c)], float) for c in ("Temperature (K)", "Magnetic Field (Oe)"))
            M = np.asarray(ds.df[_signal(ds, kind)], float)
            m = np.isfinite(T) & np.isfinite(M) & (T >= parse_range(s["params"]["T_fit"])[0])
            r, th = curie_weiss(T[m], (M / H)[m]), theta_by_scan(T[m], (M / H)[m])
            ok = abs(r["theta"] - th) < 0.01 + 1e-4 * abs(th)
            bad += not ok
            line += f"　θ = {r['theta']:.3f} ± {r['theta_err']:.2g} K，掃描 {th:.3f} K {'✓' if ok else '✗ 不一樣'}"
        print(line)
    return bad


if __name__ == "__main__":
    sys.exit(1 if main(sys.argv[1:]) else 0)
