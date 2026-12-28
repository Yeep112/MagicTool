"""版圖的資料：圖層名稱、形狀。DXF 和 GDS 讀寫都用這個格式。

圖層名稱照 marker_A 的寫法：L{layer}D{datatype}_{名稱}，例如 L3D0_hBN、L1D1（沒有名稱）、L10D10_lc。
KLayout 讀 DXF 時，就是靠這個名稱對應回 GDS 的 layer/datatype 編號。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

import numpy as np

LAYER_RE = re.compile(r"^L(\d+)D(\d+)(?:_(.*))?$")


def parse_layer_name(name):
    """'L3D0_hBN' → (3, 0, 'hBN')；'L1D1' → (1, 1, '')；其他 → (None, None, name)"""
    m = LAYER_RE.match(str(name).strip())
    if not m:
        return None, None, str(name).strip()
    return int(m.group(1)), int(m.group(2)), (m.group(3) or "")


def layer_name(layer, datatype=0, name=""):
    base = f"L{int(layer)}D{int(datatype)}"
    return f"{base}_{name}" if name not in (None, "") else base


@dataclass
class Shape:
    layer: int
    datatype: int = 0
    pts: np.ndarray = field(default_factory=lambda: np.zeros((0, 2)))
    name: str = ""                 # 圖層的名稱部分（hBN、lc…）
    closed: bool = True
    tag: str = ""                  # 程式內部用：template / wafer / flake / contact / lead / landing …
    meta: dict = field(default_factory=dict)

    def __post_init__(self):
        self.pts = np.asarray(self.pts, dtype=float).reshape(-1, 2)

    @property
    def lname(self):
        return layer_name(self.layer, self.datatype, self.name)

    def copy(self, **kw):
        d = dict(layer=self.layer, datatype=self.datatype, pts=self.pts.copy(), name=self.name,
                 closed=self.closed, tag=self.tag, meta=dict(self.meta))
        d.update(kw)
        return Shape(**d)


def layer_key(s):
    return (int(s.layer), int(s.datatype))


def layer_table(shapes, extra=()):
    """[(layer, datatype, name)] 依編號排序（同一個編號有名稱的優先）。"""
    seen = {}
    for s in list(shapes) + list(extra):
        if isinstance(s, Shape):
            k, nm = layer_key(s), s.name
        else:
            k, nm = (int(s[0]), int(s[1])), (s[2] if len(s) > 2 else "")
        if k not in seen or (not seen[k] and nm):
            seen[k] = nm
    return [(k[0], k[1], seen[k]) for k in sorted(seen)]
