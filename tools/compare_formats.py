"""開發用：拿真的儀器檔，和別人寫好的程式逐點比對（改 nanoscope.py / renishaw_wdf.py 之後跑）。

    python tools/compare_formats.py 檔案或資料夾…

  ‧ NanoScope（.spm、.000…）：和 Gwyddion 比（要裝 gwyddion，指令列能執行；Linux 沒有螢幕時前面加 xvfb-run -a）
  ‧ Renishaw .wdf：和 renishawWiRE 比（pip install renishawWiRE，或把 py-wdf-reader 放進 PYTHONPATH）
真的檔案不要放進 repo。v0.101.0 用的公開檔案寫在 docs/worklog.md。
"""
import os
import subprocess
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from magic.afm import io as AIO  # noqa: E402
from magic.afm import nanoscope as NS  # noqa: E402
from magic.readers.renishaw_wdf import read_wdf  # noqa: E402
from magic.yeep_core import tmpfiles as TMP  # noqa: E402


def spm(path, tmp):
    out = os.path.join(tmp, "ref.gwy")
    if os.path.exists(out):
        os.remove(out)
    subprocess.run(["gwyddion", "--convert-to-gwy=" + out, path], capture_output=True, timeout=300)
    if not os.path.exists(out):
        return ["Gwyddion 讀不了這個檔"]
    bad = []
    _ver, chs = NS.channels(path)
    for (_i, title, d, xr, yr, unit), (k, c) in zip(AIO.gwy_channels(out), enumerate(chs)):
        if unit != "m":
            continue                                       # 只比高度（其他通道的單位名稱不同）
        m = NS.read(path, k)
        if m.data.shape != d.shape:
            bad.append(f"{title}：大小 {m.data.shape}，Gwyddion {d.shape}")
        elif np.abs(m.data - d * 1e9).max() > 1e-6 * max(np.abs(m.data).max(), 1) or abs(m.xreal - xr * 1e6) > 1e-6 or \
                abs(m.yreal - yr * 1e6) > 1e-6:
            bad.append(f"{title}：高度或尺寸不一樣")
    return bad


def wdf(path, _tmp):
    from renishawWiRE import WDFReader
    r, ds, bad = WDFReader(path), read_wdf(path), []
    s = np.asarray(r.spectra).reshape(r.count, -1)
    o = np.argsort(r.xdata, kind="stable")
    if not np.allclose(ds.df.iloc[:, 0], r.xdata[o]) or not np.allclose(ds.df.iloc[:, 1], s.mean(axis=0, dtype=float)[o]):
        bad.append("波數或平均光譜不一樣")
    m = ds.header.get("map")
    if m:
        for k in range(r.count):
            i, j = int(np.argmin(abs(m["x"] - r.xpos[k]))), int(np.argmin(abs(m["y"] - r.ypos[k])))
            if not np.array_equal(m["cube"][j, i], s[k][o]):
                bad.append(f"mapping 第 {k} 點不一樣")
                break
    return bad


def main(args):
    files = []
    for a in args:
        files += [os.path.join(r, n) for r, _d, ns in os.walk(a) for n in ns] if os.path.isdir(a) else [a]
    tmp, n = TMP.mkdtemp("magic_cmp_"), 0
    try:
        for p in sorted(files):
            fn = wdf if p.lower().endswith(".wdf") else spm if NS.sniff(p) else None
            if fn is None:
                continue
            bad = fn(p, tmp)
            n += bool(bad)
            print(("✗ " if bad else "✓ ") + os.path.basename(p) + ("：" + "；".join(bad) if bad else ""))
    finally:
        TMP.remove(tmp)
    return 1 if n else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
