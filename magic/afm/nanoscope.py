"""讀 Bruker / Veeco NanoScope 的影像檔（.spm、.000 ~ .999；NanoScope 5 以後）。

檔案 = 文字檔頭（每行 `\\名稱: 值`，用 `\\*Ciao image list` 分段）＋ 二進位影像。
高度 = 原始整數 × 硬體範圍（V）/ 2^(8 × 檔頭寫的位元組數) × 靈敏度（nm/V）。
9.2 版以後不管檔頭寫幾個位元組，實際都存 4 個位元組，但換算還是照檔頭寫的位元組數（弄錯會差 65536 倍）。
影像從最下面一列開始存，這裡翻成第 0 列在上面（和 Gwyddion 一樣）。
用公開的真實檔案和 Gwyddion 逐點比對過（tools/compare_formats.py；docs/validation.md）。
"""
from __future__ import annotations

import os
import re

import numpy as np

NUM_EXT = re.compile(r"\.\d{3}$")
MAGIC = re.compile(rb"\\\*(EC )?File list", re.I)          # 力曲線（Force file list）不是影像
HEAD_MAX = 1024 * 1024
_SECTION = "ciao image list"


def sniff(path):
    """是不是 NanoScope 檔（只讀開頭幾個位元組）。.001 這種副檔名別的程式也會用，要看內容。"""
    try:
        with open(path, "rb") as f:
            return MAGIC.match(f.read(32)) is not None
    except OSError:
        return False


def parse_header(raw):
    """→ [(段落名稱（小寫）, {名稱（小寫）: 值})]。同名的段落（每個通道一段）照順序留著。"""
    end = raw.find(b"\x1a")
    text = raw[:end if end >= 0 else len(raw)].decode("latin-1")
    out = []
    for line in text.splitlines():
        if line.startswith("\\*"):
            out.append((line[2:].strip().lower(), {}))
        elif line.startswith("\\") and out:
            k, _, v = line[1:].partition(": ") if not line.startswith("\\@") else _at(line)
            out[-1][1].setdefault(k.strip().lower().rstrip(":"), v.strip())
    return out


def _at(line):
    """`\\@2:Z scale: V [Sens. Zsens] (…) 12 V` → 名稱是「2:z scale」（數字後面的冒號不是分隔）。"""
    m = re.match(r"\\@((?:\d+:)?[^:]+):\s*(.*)", line)
    return (m.group(1), ":", m.group(2)) if m else (line[2:], "", "")


def _floats(s):
    return [float(x) for x in re.findall(r"[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?", s or "")]


_UM = ("~m", "µm", "um", "\xb5m")


def _size_nm(text):
    """「505.859 505.859 nm」「93 93 ~m」→ (x, y) µm。"""
    v = _floats(text)
    if not v:
        return None
    k = 1.0 if any(u in text for u in _UM) else 1e-3
    return v[0] * k, (v[1] if len(v) > 1 else v[0]) * k


def _to_nm(unit):
    u = unit.replace("\xb5", "µ").replace("~", "µ").replace("um", "µm")
    return {"nm": 1.0, "µm": 1000.0, "pm": 1e-3, "Å": 0.1, "A": 0.1}.get(u)


def channels(path):
    """→ (版本, [每個通道一個 dict：name、dir、nx、ny、offset、bytes、scale、unit、xum、yum])。"""
    size = os.path.getsize(path)
    with open(path, "rb") as f:
        raw = f.read(min(size, HEAD_MAX))
    if not MAGIC.match(raw):
        raise ValueError("不是 NanoScope 的影像檔")
    secs = parse_header(raw)
    ver = 0
    sens = {}                                            # 「sens. zsens」→ (數值, 單位)
    glob = {}
    for name, kv in secs:
        if name == _SECTION:
            continue
        if "version" in kv and not ver:
            try:
                ver = int(kv["version"], 16)
            except ValueError:
                pass
        for k, v in kv.items():
            if k.startswith("sens"):
                m = re.search(r"([-+\d.eE]+)\s*(\S*)\s*$", v)
                if m and m.group(1).strip("+-.eE"):
                    sens.setdefault(k, (float(m.group(1)), m.group(2)))
            glob.setdefault(k, v)
    out = []
    for name, kv in secs:
        if name != _SECTION:
            continue
        m = re.search(r'\[(.*?)\]\s*"(.*?)"', kv.get("2:image data", ""))
        title = (m.group(2) or m.group(1)) if m else "?"
        nx = int(_floats(kv.get("samps/line"))[0])
        ny = int(_floats(kv.get("number of lines"))[0])
        length, off = int(_floats(kv.get("data length"))[0]), int(_floats(kv.get("data offset"))[0])
        said = int((_floats(kv.get("bytes/pixel")) or [2])[0])
        bpp = 4 if ver >= 0x09200000 else said
        rows = min(ny, length // (nx * bpp))             # 掃到一半停下來、長寬比不是 1:1 時，實際存的列數比較少
        zs = kv.get("2:z scale", "")
        mz = re.search(r"\[(.*?)\]\s*\((.*?)\)\s*([-+\d.eE]+)\s*(\S*)", zs) or \
            re.search(r"()\((.*?)\)\s*([-+\d.eE]+)\s*(\S*)", zs)
        scale, unit = 1.0, ""
        if mz:
            hard, unit = float(mz.group(3)), mz.group(4)
            s = sens.get(mz.group(1).strip().lower())
            if s is not None:
                hard, unit = hard * s[0], s[1].split("/")[0] if "/" in s[1] else (s[1] or unit)
            scale = hard / 2.0 ** (8 * said)
        xy = _size_nm(kv.get("scan size") or glob.get("scan size") or "")
        x_um, y_um = xy if xy else (float(nx), float(ny))
        aspect = kv.get("aspect ratio", "1:1")
        if xy and ":" not in aspect and nx != ny:        # 長寬比寫成一個小數的（9.7 版看過）：像素是正方形
            y_um = x_um * ny / nx
        out.append(dict(name=title, dir="Backward" if kv.get("line direction", "").lower() == "retrace" else "Forward",
                        nx=nx, ny=rows, lines=ny, offset=off, bytes=bpp, scale=scale, unit=unit,
                        xum=x_um, yum=y_um * rows / max(ny, 1)))
    if not out:
        raise ValueError("NanoScope 檔裡沒有影像（力曲線、或 NanoScope 4 以前的檔）：請用 Gwyddion 存成 .gwy")
    return ver, out


def pick(chs, channel=None):
    """要用哪個通道：指定的 → Height Sensor（閉迴路感測器，台階比較準）→ Height → 第一個；同名的先用 Forward。"""
    if channel is not None:
        for i, c in enumerate(chs):
            if channel in (i, c["name"]):
                return i
    order = {"height sensor": 0, "zsensor": 1, "height": 2}
    best = [(order[c["name"].lower()], c["dir"] != "Forward", i) for i, c in enumerate(chs) if c["name"].lower() in order]
    if best:
        return min(best)[2]
    return next((i for i, c in enumerate(chs) if re.search(r"height|topo", c["name"], re.I)), 0)


def read(path, channel=None):
    from .io import Image
    ver, chs = channels(path)
    c = chs[pick(chs, channel)]
    n = c["nx"] * c["ny"]
    with open(path, "rb") as f:
        f.seek(c["offset"])
        b = f.read(n * c["bytes"])
    if n == 0 or len(b) < n * c["bytes"]:
        raise ValueError("NanoScope 檔不完整（影像資料比檔頭寫的短）")
    z = np.frombuffer(b, "<i4" if c["bytes"] == 4 else "<i2").reshape(c["ny"], c["nx"])[::-1] * c["scale"]
    unit, k = c["unit"], _to_nm(c["unit"])
    if k is not None:
        z, unit = z * k, "nm"
    meta = {"channels": [x["name"] for x in chs], "direction": c["dir"], "version": f"{ver >> 24:x}.{(ver >> 20) & 15:x}"}
    return Image(np.ascontiguousarray(z), c["xum"], c["yum"], unit, c["name"], path, meta)
