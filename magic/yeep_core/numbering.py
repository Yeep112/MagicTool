"""樣品編號：每個使用者自己的編號邏輯（規則）、簡寫展開、從檔名 / 路徑找出是哪一顆樣品。

為什麼
  實驗室每個人取名的方式不一樣：有人用 150、151…，有人用 P038、P039…，也有「al 005」這種另外一系列。
  所以樣品的身分 = 「使用者 + 編號」（你的 150 和別人的 150 是兩顆），而每個人可以有好幾個「系列」。

做什麼
  learn(範例們)                  從幾個範例猜出系列：[("P038", "P039")] → {"prefix": "P", "width": 3}
  expand("P038,39,35,36")        簡寫展開 → ["P038", "P039", "P035", "P036"]（後面的數字沿用前面的字首和位數）；
                                 也看得懂範圍 P038~41、P038-41
  canonical(文字, 系列們)          統一寫法："p38"、"P 038" → "P038"；"al005" → "al 005"；比對不到 → None
  find_in_name(檔名, 系列們)       從 db / 照片的檔名找編號："150_cooldown2.db" → "150"；"P038_4K.db" → "P038"
  user_from_path(路徑, 根目錄)     D:\\data\\<使用者>\\… → 使用者（找不到 → ""）
  sample_key(使用者, 編號)         "使用者/編號"（和 magic.fab.records.sample_key 相同的寫法）

系列（dict）
  prefix  字首（可以是空字串、"P"、"al "…；比對時不分大小寫、字首和數字中間的空白可有可無）
  width   數字補零到幾位（0 = 不補零）
  suffix  字尾（少用；例如 "a"）

依賴：只有標準函式庫；能在 Python 3.9 跑。
"""
from __future__ import annotations

import os
import re

_TOKEN = re.compile(r"^\s*(?P<prefix>[^\d]*)(?P<num>\d+)\s*(?P<suffix>[A-Za-z]?)\s*$")


def _split(text):
    m = _TOKEN.match(str(text or ""))
    if not m:
        return None
    return m.group("prefix"), m.group("num"), m.group("suffix")


def _clean_prefix(p):
    return re.sub(r"\s+", " ", p or "").lstrip()


def learn(examples):
    """範例（同一個系列的幾個編號）→ 系列。看不懂 → ValueError（訊息是中文）。"""
    parts = [_split(e) for e in examples if str(e or "").strip()]
    if not parts or any(p is None for p in parts):
        bad = [e for e in examples if _split(e) is None]
        raise ValueError(f"看不懂這個編號：{'、'.join(map(str, bad)) or '（沒有範例）'}（要有數字）")
    prefixes = {_clean_prefix(p[0]).lower() for p in parts}
    if len(prefixes) > 1:
        raise ValueError("這幾個範例的字首不一樣，請分成不同的系列：" + "、".join(sorted(prefixes)))
    prefix = _clean_prefix(parts[0][0])
    nums = [p[1] for p in parts]
    padded = [n for n in nums if len(n) > 1 and n.startswith("0")]
    width = max(len(n) for n in padded) if padded else 0
    if not padded and len({len(n) for n in nums}) == 1 and prefix:
        width = len(nums[0])                      # P123、P456：字首 + 固定位數也當成補零
    suffixes = {p[2] for p in parts}
    suffix = suffixes.pop() if len(suffixes) == 1 else ""
    return {"prefix": prefix, "width": width, "suffix": suffix}


def format_label(series, number):
    n = int(number)
    num = str(n).zfill(int(series.get("width") or 0))
    return f"{series.get('prefix', '')}{num}{series.get('suffix', '')}"


def _prefix_re(prefix):
    p = _clean_prefix(prefix).strip()
    if not p:
        return ""
    return r"\s*".join(re.escape(ch) for ch in p.replace(" ", "")) + r"\s*"


def _series_re(series, anchored=True):
    pre = _prefix_re(series.get("prefix", ""))
    suf = re.escape(series.get("suffix", "") or "")
    body = f"{pre}(?P<num>\\d+){suf}"
    return re.compile(f"^\\s*{body}\\s*$" if anchored else body, re.I)


def canonical(text, series_list):
    """統一寫法。series_list 依序比對，第一個對到的為準；比對不到 → None。"""
    s = str(text or "").strip()
    if not s:
        return None
    for ser in sorted(series_list or [], key=lambda x: -len(_clean_prefix(x.get("prefix", "")).strip())):
        m = _series_re(ser).match(s)
        if m:
            return format_label(ser, m.group("num"))
    return None


def expand(text, series_list=None):
    """簡寫展開。'P038,39,35,36' → ['P038','P039','P035','P036']；'150~152' → ['150','151','152']。
    後面只寫數字的，沿用前一個的字首、位數、字尾。"""
    out = []
    last = None                                   # (prefix, width, suffix)
    for tok in re.split(r"[,，、;；]+", str(text or "").strip()):
        tok = tok.strip()
        if not tok:
            continue
        rng = re.match(r"^(.*?\d+[A-Za-z]?)\s*[~\-–]\s*(\d+)$", tok)
        heads = [rng.group(1)] if rng else [tok]
        for h in heads:
            sp = _split(h)
            if sp is None:
                raise ValueError(f"看不懂「{h}」")
            prefix, num, suffix = sp
            if prefix.strip() or last is None:
                width = len(num) if (num.startswith("0") and len(num) > 1) or prefix.strip() else 0
                last = (_clean_prefix(prefix), width, suffix)
            else:
                width = max(last[1], len(num) if num.startswith("0") and len(num) > 1 else 0)
                last = (last[0], width, suffix or last[2])
            ser = {"prefix": last[0], "width": last[1], "suffix": last[2]}
            start = int(num)
            end = int(rng.group(2)) if rng else start
            if rng and end < start:
                raise ValueError(f"範圍倒過來了：{tok}")
            if end - start > 500:
                raise ValueError(f"範圍太大：{tok}")
            for n in range(start, end + 1):
                lab = format_label(ser, n)
                out.append(canonical(lab, series_list) or lab if series_list else lab)
    return out


def find_in_name(name, series_list):
    """從檔名找編號（不含副檔名）。有字首的系列優先；純數字系列只看檔名開頭的那串數字。"""
    base = os.path.splitext(re.split(r"[\\/]", str(name or ""))[-1])[0]
    if not base:
        return None
    ordered = sorted(series_list or [], key=lambda x: -len(_clean_prefix(x.get("prefix", "")).strip()))
    for ser in ordered:
        if _clean_prefix(ser.get("prefix", "")).strip():
            pre = _prefix_re(ser["prefix"])
            m = re.search(f"(?:^|[^A-Za-z]){pre}(?P<num>\\d+)(?!\\d)", base, re.I)
            if m:
                return format_label(ser, m.group("num"))
        else:
            m = re.match(r"^\s*(?P<num>\d+)(?!\d)", base)
            if m:
                return format_label(ser, m.group("num"))
    return None


def user_from_path(path, roots):
    """roots：例如 [r"D:\\data"]。路徑在 <root>\\<使用者>\\…（底下還有檔案）→ 使用者；否則 ""。不分大小寫、/ 和 \\ 都可以。"""
    parts = [x for x in re.split(r"[\\/]+", str(path or "").strip()) if x]
    for r in roots or []:
        rp = [x for x in re.split(r"[\\/]+", str(r or "").strip()) if x]
        if rp and len(parts) > len(rp) + 1 and [x.lower() for x in parts[:len(rp)]] == [x.lower() for x in rp]:
            return parts[len(rp)]
    return ""


def sample_key(user, label, project=""):
    return "/".join(x for x in (user or "me", project, str(label)) if x)
