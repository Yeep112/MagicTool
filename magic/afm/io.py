"""讀 AFM 檔：Park Systems（XEI / SmartScan）TIFF、Bruker NanoScope（nanoscope.py）、Gwyddion .gwy（也可以寫 .gwy，給 Gwyddion 開處理後的結果）。

檔名慣例（Park）：202_261014_Z_Height_Forward_009.tiff → 樣品 202、日期 261014（YYMMDD）、通道、方向、編號。
"""
from __future__ import annotations

import os
import re
import struct
from dataclasses import dataclass, field

import numpy as np

from . import nanoscope as NS

PARK_DATA, PARK_HEADER = 50434, 50435
EXTS = (".tif", ".tiff", ".gwy", ".spm")
MULTI = (".gwy", ".spm")                      # 一個檔裡有好幾個通道：讀的時候自動挑高度


@dataclass
class Image:
    data: np.ndarray                  # (列, 欄)，第 0 列在上面（和預覽圖一樣）
    xreal: float                      # µm
    yreal: float                      # µm
    unit: str = "nm"                  # data 的單位
    channel: str = ""
    path: str = ""
    meta: dict = field(default_factory=dict)

    @property
    def shape(self):
        return self.data.shape

    @property
    def dx(self):
        return self.xreal / self.data.shape[1]

    @property
    def dy(self):
        return self.yreal / self.data.shape[0]

    @property
    def is_height(self):
        c = self.channel.lower()
        return self.unit in ("nm", "µm", "m") and ("height" in c or "topo" in c or c in ("z", "height", ""))


def _wstr(b):
    return b.decode("utf-16-le", "replace").split("\x00")[0].strip()


def parse_park_header(h):
    f = {"type": struct.unpack_from("<i", h, 0)[0], "source": _wstr(h[4:68]), "mode": _wstr(h[68:84])}
    f["lpf"], = struct.unpack_from("<d", h, 84)
    f["autoflat"], f["actrack"], f["xres"], f["yres"] = struct.unpack_from("<4i", h, 92)
    f["angle"], = struct.unpack_from("<d", h, 108)
    f["sine"], = struct.unpack_from("<i", h, 116)
    f["overscan"], = struct.unpack_from("<d", h, 120)
    f["forward"], f["scanup"], f["swapxy"] = struct.unpack_from("<3i", h, 128)
    f["xreal"], f["yreal"], f["xoff"], f["yoff"], f["rate"], f["setpoint"] = struct.unpack_from("<6d", h, 140)
    f["sp_unit"] = _wstr(h[188:204])
    f["tipbias"], f["samplebias"], f["gain"], f["zscale"], f["zoff"] = struct.unpack_from("<5d", h, 204)
    f["z_unit"] = _wstr(h[244:260])
    if len(h) >= 352:
        f["dtype"], = struct.unpack_from("<i", h, 348)
    else:
        f["dtype"] = 2
    return f


def read_park(path):
    from PIL import Image as PI
    with PI.open(path) as im:
        tags = im.tag_v2
        if PARK_HEADER not in tags or PARK_DATA not in tags:
            raise ValueError("不是 Park Systems 的 AFM TIFF（找不到 Park 的資料標籤）")
        h = bytes(tags[PARK_HEADER])
        d = bytes(tags[PARK_DATA])
    f = parse_park_header(h)
    nx, ny = int(f["xres"]), int(f["yres"])
    n = nx * ny
    if len(d) >= 4 * n:
        a = np.frombuffer(d[:4 * n], "<f4" if f["dtype"] == 2 else "<i4")
    elif len(d) >= 2 * n:
        a = np.frombuffer(d[:2 * n], "<i2")
    else:
        raise ValueError("Park TIFF 的資料長度不對")
    z = a.reshape(ny, nx).astype(float) * float(f["gain"])
    unit = (f["z_unit"] or "").replace("um", "µm").replace("u", "µ") or "?"
    if unit == "µm":
        z = z * 1000.0
        unit = "nm"
    elif unit == "m":
        z = z * 1e9
        unit = "nm"
    if f["scanup"]:
        z = z[::-1]
    meta = {k: f[k] for k in ("mode", "rate", "setpoint", "sp_unit", "samplebias", "forward", "scanup", "angle",
                              "xoff", "yoff")}
    meta["direction"] = "Forward" if f["forward"] else "Backward"
    return Image(np.ascontiguousarray(z), float(f["xreal"]), float(f["yreal"]), unit, f["source"], path, meta)


# ---------------------------------------------------------------------------
# Gwyddion .gwy
# ---------------------------------------------------------------------------
def _cstr(b, i):
    j = b.index(b"\x00", i)
    return b[i:j].decode("utf-8", "replace"), j + 1


_ATOM = {"b": ("<?", 1), "c": ("<c", 1), "i": ("<i", 4), "q": ("<q", 8), "d": ("<d", 8)}
_ARR = {"C": ("<u1", 1), "I": ("<i4", 4), "Q": ("<i8", 8), "D": ("<f8", 8)}


def _gwy_obj(b, i):
    name, i = _cstr(b, i)
    size, = struct.unpack_from("<I", b, i)
    i += 4
    end = i + size
    comps = {}
    while i < end:
        key, i = _cstr(b, i)
        t = chr(b[i])
        i += 1
        if t in _ATOM:
            fmt, n = _ATOM[t]
            comps[key] = struct.unpack_from(fmt, b, i)[0]
            i += n
        elif t == "s":
            comps[key], i = _cstr(b, i)
        elif t == "o":
            comps[key], i = _gwy_obj(b, i)
        elif t in _ARR:
            cnt, = struct.unpack_from("<I", b, i)
            i += 4
            dt, n = _ARR[t]
            comps[key] = np.frombuffer(b, dt, cnt, i).copy()
            i += cnt * n
        elif t == "S":
            cnt, = struct.unpack_from("<I", b, i)
            i += 4
            arr = []
            for _ in range(cnt):
                s, i = _cstr(b, i)
                arr.append(s)
            comps[key] = arr
        elif t == "O":
            cnt, = struct.unpack_from("<I", b, i)
            i += 4
            arr = []
            for _ in range(cnt):
                o, i = _gwy_obj(b, i)
                arr.append(o)
            comps[key] = arr
        else:
            raise ValueError(f".gwy 裡有不認得的資料型別 {t!r}")
    return {"__type__": name, **comps}, end


def gwy_channels(path):
    with open(path, "rb") as f:
        b = f.read()
    if b[:4] != b"GWYP":
        raise ValueError("不是 Gwyddion 的 .gwy 檔")
    root, _ = _gwy_obj(b, 4)
    out = []
    for k, v in root.items():
        m = re.fullmatch(r"/(\d+)/data", k)
        if m and isinstance(v, dict) and v.get("__type__") == "GwyDataField":
            idx = int(m.group(1))
            xres, yres = int(v.get("xres", 0)), int(v.get("yres", 0))
            data = np.asarray(v.get("data"), float).reshape(yres, xres)
            zu = (v.get("si_unit_z") or {}).get("unitstr", "m")
            title = root.get(f"/{idx}/data/title", f"通道 {idx}")
            out.append((idx, title, data, float(v.get("xreal", 1e-6)), float(v.get("yreal", 1e-6)), zu))
    out.sort()
    return out


def read_gwy(path, channel=None):
    ch = gwy_channels(path)
    if not ch:
        raise ValueError(".gwy 裡沒有影像")
    pick = None
    if channel is not None:
        pick = next((c for c in ch if c[0] == channel or c[1] == channel), None)
    if pick is None:
        pick = next((c for c in ch if re.search(r"height|topo|^z", c[1], re.I)), ch[0])
    idx, title, data, xr, yr, zu = pick
    unit = zu
    z = data
    if zu == "m":
        z, unit = data * 1e9, "nm"
    # Gwyddion 的第 0 列在上面
    return Image(np.ascontiguousarray(z), xr * 1e6, yr * 1e6, unit, title, path, {"channels": [c[1] for c in ch]})


def _w_cstr(s):
    return s.encode("utf-8") + b"\x00"


def _w_obj(name, comps):
    body = b""
    for k, (t, v) in comps.items():
        body += _w_cstr(k) + t.encode()
        if t in _ATOM:
            body += struct.pack(_ATOM[t][0], v)
        elif t == "s":
            body += _w_cstr(v)
        elif t == "o":
            body += v
        elif t == "D":
            a = np.asarray(v, "<f8").ravel()
            body += struct.pack("<I", a.size) + a.tobytes()
    return _w_cstr(name) + struct.pack("<I", len(body)) + body


def write_gwy(path, img, title=None):
    """處理後的影像 → .gwy（高度存成公尺，和 Gwyddion 一樣）。"""
    z = np.asarray(img.data, float)
    zs = z * 1e-9 if img.unit == "nm" else z
    zu = "m" if img.unit == "nm" else img.unit
    unit_xy = _w_obj("GwySIUnit", {"unitstr": ("s", "m")})
    unit_z = _w_obj("GwySIUnit", {"unitstr": ("s", zu)})
    df = _w_obj("GwyDataField", {"xres": ("i", z.shape[1]), "yres": ("i", z.shape[0]),
                                 "xreal": ("d", img.xreal * 1e-6), "yreal": ("d", img.yreal * 1e-6),
                                 "si_unit_xy": ("o", unit_xy), "si_unit_z": ("o", unit_z), "data": ("D", zs)})
    root = _w_obj("GwyContainer", {"/0/data": ("o", df), "/0/data/title": ("s", title or img.channel or "Height")})
    with open(path, "wb") as f:
        f.write(b"GWYP" + root)
    return path


# ---------------------------------------------------------------------------
def read(path, channel=None):
    ext = os.path.splitext(path)[1].lower()
    if ext == ".gwy":
        return read_gwy(path, channel)
    if ext in (".tif", ".tiff"):
        return read_park(path)
    if ext == ".spm" or NS.NUM_EXT.search(path):
        return NS.read(path, channel)
    raise ValueError("支援 Park 的 TIFF、Bruker NanoScope（.spm、.000…）與 Gwyddion 的 .gwy")


def is_afm(path):
    """看檔名（.001 這種數字副檔名要看內容）是不是這裡讀得到的 AFM 檔。"""
    return path.lower().endswith(EXTS) or (NS.NUM_EXT.search(path) is not None and NS.sniff(path))


def is_multi(path):
    """一個檔裡有好幾個通道（.gwy、NanoScope）：檔名看不出通道，不能用「只顯示高度」濾掉。"""
    return path.lower().endswith(MULTI) or NS.NUM_EXT.search(path) is not None


NAME_RE = re.compile(r"^(?P<sample>[^_]+)_(?P<date>\d{6})_(?P<rest>.+?)(?:_(?P<num>\d{1,4}))?$")


def parse_name(path):
    """202_261014_Z_Height_Forward_009 → {sample: '202', date: '261014', channel: 'Z Height', dir: 'Forward', num: '009'}"""
    stem = os.path.splitext(os.path.basename(path))[0]
    m = NAME_RE.match(stem)
    if not m:
        return {"sample": "", "date": "", "channel": stem, "dir": "", "num": ""}
    rest = m.group("rest")
    d = ""
    for w in ("Forward", "Backward"):
        if rest.endswith("_" + w) or rest == w:
            d = w
            rest = rest[: -len(w)].rstrip("_")
    return {"sample": m.group("sample"), "date": m.group("date"), "channel": rest.replace("_", " "),
            "dir": d, "num": m.group("num") or ""}


def date_text(yymmdd):
    if not re.fullmatch(r"\d{6}", yymmdd or ""):
        return ""
    return f"20{yymmdd[:2]}-{yymmdd[2:4]}-{yymmdd[4:]}"


def partner_path(path):
    """同一次掃描的另一個方向（Forward ↔ Backward）；沒有 → None。"""
    folder, name = os.path.split(path)
    for a, b in (("Forward", "Backward"), ("Backward", "Forward"), ("forward", "backward"), ("backward", "forward")):
        if a in name:
            cand = os.path.join(folder, name.replace(a, b))
            if os.path.isfile(cand):
                return cand
    return None


def list_files(folder):
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        return []
    return [p for p in (os.path.join(folder, n) for n in names) if is_afm(p)]
