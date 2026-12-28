"""圖層表：材料 → GDS 圖層編號（自動用下一個空的編號、以材料命名，會記住，也可以自己改）。

預設照 marker_A / 202b：
    0/0  晶片外框、500 µm 視野框        1/1  marker 範本（marker、pad、外圍引線）
    2/0  Bi    3/0  hBN    4/0  graphene                （flake：新材料從 5 開始找空的）
    10/10 lc   11/11 LC   12/12 LC                      （電極：不同金屬分開鍍，所以分層）
"""
from __future__ import annotations

ROLES = {"wafer": "外框", "marker": "marker 範本", "flake": "flake", "electrode": "電極", "other": "其他"}

DEFAULT = [
    {"layer": 0, "datatype": 0, "name": "0", "role": "wafer"},
    {"layer": 1, "datatype": 1, "name": "", "role": "marker"},
    {"layer": 2, "datatype": 0, "name": "Bi", "role": "flake"},
    {"layer": 3, "datatype": 0, "name": "hBN", "role": "flake"},
    {"layer": 4, "datatype": 0, "name": "graphene", "role": "flake"},
    {"layer": 10, "datatype": 10, "name": "lc", "role": "electrode"},
    {"layer": 11, "datatype": 11, "name": "LC", "role": "electrode"},
    {"layer": 12, "datatype": 12, "name": "LC", "role": "electrode"},
]

COLORS = {"hbn": "#7F77DD", "graphene": "#1D9E75", "graphite": "#3f6f5a", "bi": "#D85A30", "tas2": "#c2410c",
          "nbse2": "#0e7490", "wte2": "#a21caf", "mos2": "#0369a1", "wse2": "#4d7c0f", "fe3gete2": "#9f1239"}
PALETTE = ["#0ea5e9", "#f59e0b", "#10b981", "#ef4444", "#8b5cf6", "#ec4899", "#14b8a6", "#84cc16", "#f97316"]
ROLE_COLORS = {"wafer": "#3B6D11", "marker": "#e8a6bd"}
ELECTRODE_COLORS = {10: "#185FA5", 11: "#5b9bd5", 12: "#BA7517"}


def color_of(entry, i=0):
    role = entry.get("role")
    if role in ROLE_COLORS:
        return ROLE_COLORS[role]
    if role == "electrode":
        return ELECTRODE_COLORS.get(int(entry["layer"]), PALETTE[int(entry["layer"]) % len(PALETTE)])
    k = str(entry.get("name", "")).lower().replace(" ", "")
    if k in COLORS:
        return COLORS[k]
    for name, c in COLORS.items():
        if name in k:
            return c
    return PALETTE[(int(entry.get("layer", i)) * 3) % len(PALETTE)]


class LayerTable:
    """圖層表。v0.41：可以自己排順序（拖曳；畫的時候照這個順序疊）、分群組（例如「電極」「flake」），
    每一層有顏色、不透明度、花紋、外框線寬 / 線型。存成 list 時順序就是畫的順序；第一筆有 "_order": "custom" 表示自己排過。"""

    def __init__(self, entries=None):
        src = [dict(e) for e in (entries if entries is not None else DEFAULT)]
        self.custom = any(e.pop("_order", None) == "custom" for e in src)
        self.entries = src
        for e in self.entries:
            e.setdefault("role", _guess_role(e))
            e.setdefault("color", color_of(e))
        self._sort()

    def _sort(self):
        if not self.custom:
            self.entries.sort(key=lambda x: (int(x["layer"]), int(x["datatype"])))

    # ---- v0.41：順序、群組
    def index(self, layer, datatype):
        return next((i for i, e in enumerate(self.entries)
                     if int(e["layer"]) == int(layer) and int(e["datatype"]) == int(datatype)), -1)

    def move(self, layer, datatype, to):
        """把一層移到第 to 個位置（0 = 最上面）。→ 新的位置。"""
        i = self.index(layer, datatype)
        if i < 0:
            return -1
        e = self.entries.pop(i)
        to = max(0, min(len(self.entries), int(to)))
        self.entries.insert(to, e)
        self.custom = True
        return to

    def reorder(self, keys):
        """照 [(layer, datatype), …] 的順序排（沒列到的接在後面）。"""
        want = [(int(a), int(b)) for a, b in keys]
        pos = {k: i for i, k in enumerate(want)}
        self.entries.sort(key=lambda e: pos.get((int(e["layer"]), int(e["datatype"])), len(want)))
        self.custom = True

    def reset_order(self):
        self.custom = False
        self._sort()

    def set_group(self, layer, datatype, group):
        e = self.find(layer, datatype)
        if e is not None:
            g = str(group or "").strip()
            if g:
                e["group"] = g
            else:
                e.pop("group", None)
        return e

    def groups(self):
        """出現過的群組（照第一次出現的順序）。"""
        out = []
        for e in self.entries:
            g = e.get("group")
            if g and g not in out:
                out.append(g)
        return out

    def draw_order(self):
        """畫的順序：列表最上面的畫在最上面 → 回傳從下到上 [(layer, datatype)]。"""
        return [(int(e["layer"]), int(e["datatype"])) for e in reversed(self.entries)]

    # ------------------------------------------------------------------
    def find(self, layer, datatype=None):
        for e in self.entries:
            if int(e["layer"]) == int(layer) and (datatype is None or int(e["datatype"]) == int(datatype)):
                return e
        return None

    def by_name(self, name, role=None):
        k = str(name).strip().lower()
        for e in self.entries:
            if str(e.get("name", "")).strip().lower() == k and (role is None or e.get("role") == role):
                return e
        return None

    def role(self, role):
        return [e for e in self.entries if e.get("role") == role]

    def used(self):
        return {int(e["layer"]) for e in self.entries}

    def next_free(self, lo=2, hi=9):
        used = self.used()
        for n in list(range(lo, hi + 1)) + list(range(20, 256)):
            if n not in used:
                return n
        raise ValueError("沒有空的圖層編號了")

    def for_material(self, name):
        """材料 → 圖層（沒有就新增：下一個空的編號、以材料命名）。回傳 entry。"""
        name = str(name).strip() or "flake"
        e = self.by_name(name, "flake") or self.by_name(name)
        if e is not None:
            return e
        n = self.next_free()
        e = {"layer": n, "datatype": 0, "name": name, "role": "flake"}
        e["color"] = color_of(e)
        self.entries.append(e)
        self._sort()
        return e

    def merge(self, layers):
        """把範本檔案裡的圖層加進來（已經有的不動）。layers：[(layer, datatype, name)]"""
        for ly, dt, nm in layers:
            if self.find(ly, dt) is None:
                e = {"layer": int(ly), "datatype": int(dt), "name": nm}
                e["role"] = _guess_role(e)
                e["color"] = color_of(e)
                self.entries.append(e)
        self._sort()
        return self

    def set(self, layer, datatype, **kw):
        e = self.find(layer, datatype)
        if e is None:
            e = {"layer": int(layer), "datatype": int(datatype), "name": "", "role": "flake"}
            self.entries.append(e)
        e.update(kw)
        if "color" not in kw and not e.get("color_custom"):
            e["color"] = color_of(e)
        self._sort()
        return e

    def remove(self, layer, datatype):
        self.entries = [e for e in self.entries if not (int(e["layer"]) == int(layer) and int(e["datatype"]) == int(datatype))]

    def electrode_layers(self):
        return self.role("electrode")

    def to_list(self):
        out = [dict(e) for e in self.entries]
        if self.custom and out:
            out[0]["_order"] = "custom"
        return out

    def label(self, e):
        nm = e.get("name") or ""
        return f"{e['layer']}/{e['datatype']} {nm}".strip()

    def triples(self):
        return [(int(e["layer"]), int(e["datatype"]), e.get("name", "")) for e in self.entries]


def _guess_role(e):
    ly = int(e["layer"])
    if ly == 0:
        return "wafer"
    if ly == 1:
        return "marker"
    if 10 <= ly <= 19:
        return "electrode"
    return "flake"
