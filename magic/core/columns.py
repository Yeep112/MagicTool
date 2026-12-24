"""欄位名稱搜尋：忽略大小寫、空白與符號；完全相同優先，其次是「包含」。

和 yeep_lab.io_qd.find_col 不同：好幾個欄位都符合時不會默默拿第一個，
會回傳所有候選，讓呼叫的地方提醒使用者（例如 Bridge 1 / 2 / 3 Resistance）。
"""
from __future__ import annotations


def norm(s) -> str:
    return "".join(ch.lower() for ch in str(s) if ch.isalnum())


_SAME = {"magneticfieldoe": ("fieldoe", "fieldoersted"), "fieldoe": ("magneticfieldoe",)}


def candidates(columns, name):
    """回傳 (完全相同的欄位, 包含關係的欄位)。"""
    target = norm(name)
    cols = list(columns)
    exact = [c for c in cols if norm(c) == target]
    partial = [c for c in cols if target and target in norm(c) and c not in exact]
    return exact, partial


class ColumnNotFound(KeyError):
    def __init__(self, name, columns):
        self.name = name
        self.columns = list(columns)
        super().__init__(f"找不到欄位「{name}」；可用的欄位：{', '.join(map(str, self.columns))}")

    def __str__(self):
        return self.args[0]


def find_col(columns, name, warn=None, required=False):
    """模糊尋找欄位。找不到回傳 None（required=True 時丟出 ColumnNotFound）。

    有好幾個欄位都包含 name 時，用第一個並呼叫 warn("…")。"""
    if hasattr(columns, "columns"):
        columns = columns.columns
    if name is None or str(name).strip() == "":
        if required:
            raise ColumnNotFound(name, columns)
        return None
    if name in list(columns):
        return name
    exact, partial = candidates(columns, name)
    if exact:
        return exact[0]
    if partial:
        if len(partial) > 1 and warn:
            warn(f"「{name}」符合好幾個欄位，使用「{partial[0]}」；其他：{'、'.join(map(str, partial[1:]))}")
        return partial[0]
    for a in _SAME.get(norm(name), ()):                       # v0.105.0：舊的 MPMS 寫「Field (Oe)」，和「Magnetic Field (Oe)」是同一個東西
        same = next((c for c in columns if norm(c) == a), None)
        if same is not None:
            return same
    if required:
        raise ColumnNotFound(name, columns)
    return None


def resolve(columns, choice, warn=None, required=True):
    """欄位可以用名稱（可模糊）、或欄位編號（整數 / 數字字串）指定。"""
    if hasattr(columns, "columns"):
        columns = columns.columns
    cols = list(columns)
    if isinstance(choice, int) and not isinstance(choice, bool):
        if 0 <= choice < len(cols):
            return cols[choice]
        raise ColumnNotFound(choice, cols)
    s = str(choice).strip() if choice is not None else ""
    if s.isdigit() and s not in cols:
        i = int(s)
        if 0 <= i < len(cols):
            return cols[i]
    return find_col(cols, s, warn=warn, required=required)


def first_present(columns, names, warn=None):
    """依序試 names，回傳第一個找得到的欄位（都沒有回傳 None）。"""
    for n in names:
        c = find_col(columns, n, warn=warn)
        if c is not None:
            return c
    return None


# ---------------------------------------------------------------- 檔案裡沒有預設的欄位（v0.105.0）
_FAMILY = (                                   # 同一種量：左邊找不到（或整欄空的）時，右邊照順序找
    ("resistance", "Bridge {} Resistance (Ohms)", 4),
    ("resistivity", "Bridge {} Resistivity", 4),
)
_MOMENT = ("Moment (emu)", "DC Moment Fixed Ctr (emu)", "Long Moment (emu)", "M-DC (emu)", "DC Moment Free Ctr (emu)")
_KIND = {"r": "電阻", "m": "磁矩"}


def _points(df, col):
    try:
        import numpy as np
        return int(np.isfinite(df[col].to_numpy(dtype=float, na_value=np.nan)).sum())
    except (TypeError, ValueError):
        return 0


def family(name):
    """欄位名稱 → (種類, 同一種量的欄位名稱)；不是電阻、直流磁矩 → (None, ())。"""
    n = norm(name)
    for key, fmt, k in _FAMILY:
        if n.startswith("bridge") and key in n:
            return "r", tuple(fmt.format(i + 1) for i in range(k))
    if n in {norm(m) for m in _MOMENT}:
        return "m", _MOMENT
    return None, ()


def is_ac(df, col):
    """這一欄磁矩是交流的振幅嗎（MPMS3 / VSM 的 AC Moment；ACMS 的 Moment = √(M′² + M″²)）。"""
    cols = {norm(c) for c in df.columns}
    return norm(col).startswith("acmoment") or (norm(col) == "momentemu" and "memu" in cols)


def pick_existing(df, name, taken=()):
    """df 裡真的有資料的欄位：先用 name；沒有這一欄（或整欄空的）→ 同一種量的另一欄。
    回傳 (欄位, 換成別欄了嗎)；都沒有 → (None, False)。taken = 別的參數已經在用的欄位（Rxx、Rxy 不能換到同一欄）。"""
    c = find_col(df, name)
    kind, names = family(name)
    # 交流磁化率的檔：「AC Moment」、ACMS 的「Moment」（有 M′）是交流振幅，不是直流磁矩；有直流的就用直流的
    ac = kind == "m" and c is not None and is_ac(df, c)
    if c is not None and (_points(df, c) or kind is None) and not ac:
        return c, False
    for other in names:
        o = next((x for x in df.columns if norm(x).startswith(norm(other))), None)
        if o is not None and o != c and o not in taken and _points(df, o):
            return o, True
    return None, False


def fix_params(params, p, items):
    """參數裡的欄位（電阻、磁矩）在選的檔案裡都沒有 → 換成同一種量、有資料的那一欄。
    只有「每一個檔都沒有」才換：有的有、有的沒有時照舊（換了就變成不同的東西疊在一起）。回傳 (參數, [說明])。"""
    notes, out = [], dict(p)
    cols = [q for q in params if q.kind == "column" and family(p.get(q.key))[0]]
    if not cols or not items or any(not hasattr(getattr(it, "data", None), "df") for it in items):
        return out, notes
    taken = set()
    for q in cols:
        c = [pick_existing(it.data.df, p[q.key]) for it in items]
        if any(x is not None and not sw for x, sw in c):
            taken |= {x for x, sw in c if x is not None and not sw}
    for q in cols:
        got = [pick_existing(it.data.df, p[q.key], taken) for it in items]
        if any(x is not None and not sw for x, sw in got):
            continue
        names = {x for x, _sw in got}
        if None in names or len(names) != 1:
            continue
        new = names.pop()
        taken.add(new)
        out[q.key] = new
        old = str(p[q.key]).rsplit(" (", 1)[0]
        why = "是交流的振幅" if any(is_ac(it.data.df, find_col(it.data.df, p[q.key]) or "") for it in items) else "在檔案裡沒有資料"
        notes.append(f"「{old}」{why}，改用「{new.rsplit(' (', 1)[0]}」（{q.label}；左邊可以換）")
    for q in cols:
        c = [find_col(it.data.df, out[q.key]) for it in items]
        if q.key in out and any(x is not None and family(p[q.key])[0] == "m" and is_ac(it.data.df, x) for x, it in zip(c, items)):
            notes.append("這是交流磁化率（AC）的檔，畫的是交流振幅，不是直流磁矩：Tc、Hc、θ 不能照直流的方式看")
            break
    return out, notes


def why_missing(ds, name):
    """要的欄位不在檔案裡：說這是什麼檔、有什麼（給畫面上的錯誤訊息用）。"""
    df = ds.df
    if not len(df):
        return "這個檔只有檔頭，沒有量測資料（量測可能一開始就停了）。"
    kind = _KIND.get(family(name)[0], "")
    cols = [norm(c) for c in df.columns]
    if any("samphc" in c or "pucktemp" in c for c in cols):
        return "這是比熱（Heat Capacity）的檔。Magic Tool 目前沒有比熱的分析。"
    if kind and not any(family(c)[0] or "moment" in norm(c) for c in df.columns):
        return f"這個檔沒有{kind}的欄位，只有溫度、磁場這類環境紀錄（檔名常常有 LOG）。請選量測本身的檔。"
    if kind == "磁矩" and any(c.startswith("acmoment") for c in cols):
        return "這是交流磁化率（AC）的檔，沒有直流磁矩。用「曲線檢視」選 AC Moment 或 M′、M″ 可以畫。"
    return ""
