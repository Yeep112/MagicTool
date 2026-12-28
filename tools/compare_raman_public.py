"""開發用：公開的真實石墨烯光譜（GitHub graphenestandards/raman，MIT）用這裡的分析算一次，和作者 notebook 裡的平均值比。

    git clone https://github.com/graphenestandards/raman 某個資料夾
    python tools/compare_raman_public.py 某個資料夾/examples/CVD_graphene_example.txt

檔案不放進 repo。作者的 height = 面積 ÷ 半高寬（lmfit 的 amplitude 是面積），不是峰高；結果寫在 docs/validation.md。
"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
AUTHORS = {"G 位置": 1583.340, "2D 位置": 2673.818, "G 半高寬": 21.506, "2D 半高寬": 41.701, "2D/G 面積比": 3.196}


def main(path):
    import pandas as pd

    from magic import runner
    from magic.core.registry import find
    from magic.raman import _common as C
    from magic.readers import Dataset
    from magic.readers.raman_txt import INTENSITY, SHIFT
    runner.list_analyses("Raman")
    a = find("Raman", "石墨烯 G / 2D 峰")
    p = runner.parse_params(a, {"profile": "Voigt（pseudo-Voigt）"})
    A = np.loadtxt(path)
    key = A[:, 0] * 1e4 + A[:, 1]
    cut = np.r_[np.flatnonzero(np.r_[True, np.diff(key) != 0]), len(A)]
    rows = []
    for i, j in zip(cut[:-1], cut[1:]):
        s = A[i:j][np.argsort(A[i:j, 2])]
        r = C.analyze(Dataset("x", "Raman", pd.DataFrame({SHIFT: s[:, 2], INTENSITY: s[:, 3]}), {}, []), p)
        g, d = r["fits"]["G"], r["fits"]["2D"]
        rows.append((g["pos"], d["pos"], g["fwhm"], d["fwhm"], r["area_ratio"], r["ratio"]))
    m = np.nanmean(np.array(rows, float), axis=0)
    print(f"{len(rows)} 條光譜")
    for (k, v), ours in zip(AUTHORS.items(), m):
        print(f"{k}：作者 {v:.2f}，這裡 {ours:.2f}")
    print(f"2D/G 高度比：這裡 {m[5]:.3f}")


if __name__ == "__main__":
    main(sys.argv[1])
