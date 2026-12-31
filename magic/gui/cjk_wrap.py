"""中英混排的換行：中文字之間都可以斷行，英文單字不拆開，「，。）」這類標點不放在行首。

Tk 的 Label 只會在空白處換行：「左右邊緣差 3.54 nm：頂面不平（…）」這種一個空白後面接一長串中文的文字，
會在那個空白斷開，第一行只剩幾個字（看起來像跑版）。這裡先算好每一行，再交給 Tk 顯示。
不用 tkinter，measure 由呼叫的地方提供（pytest 可以直接測）。"""
from __future__ import annotations

CLOSE = set("，。、；：！？）」』】〉》〕］｝％…‧·”’,.;:!?)]}%")    # 不能放在行首
OPEN = set("（「『【〈《〔［｛“‘([{")                             # 不能放在行尾


def is_cjk(ch):
    o = ord(ch)
    return (0x2E80 <= o <= 0x9FFF or 0xF900 <= o <= 0xFAFF or 0xFE30 <= o <= 0xFE4F
            or 0xFF00 <= o <= 0xFFEF or 0x3000 <= o <= 0x303F or 0x20000 <= o <= 0x3FFFF
            or ch in "…‧“”‘’")


def tokens(s):
    """切成可以斷行的單位：每個中文字（含全形標點）一個、英文 / 數字一串一個、空白一個。"""
    out, buf = [], ""
    for ch in s:
        if ch == " ":
            if buf:
                out.append(buf)
                buf = ""
            out.append(" ")
        elif is_cjk(ch):
            if buf:
                out.append(buf)
                buf = ""
            out.append(ch)
        else:
            buf += ch
    if buf:
        out.append(buf)
    return out


def _split_long(tok, width, measure):
    """一個單位就比一行寬（很長的路徑、網址）：一個字一個字切。"""
    parts, cur = [], ""
    for ch in tok:
        if cur and measure(cur + ch) > width:
            parts.append(cur)
            cur = ch
        else:
            cur += ch
    if cur:
        parts.append(cur)
    return parts


def wrap(text, width, measure):
    """把 text 排成每行不超過 width。measure(字串) → 寬度（每一段分別量、加起來；呼叫的地方可以快取）。
    width <= 0：不換行。"""
    if width is None or width <= 0 or not text:
        return text
    out = []
    for para in str(text).split("\n"):
        lines, cur, cw = [], [], 0
        for tok in tokens(para):
            if tok == " " and lines and not cur:           # 換行後的行首不放空白
                continue
            tw = measure(tok)
            if not cur or cw + tw <= width:
                if not cur and tok != " " and tw > width:
                    *full, last = _split_long(tok, width, measure)
                    lines.extend(full)
                    cur, cw = [last], measure(last)
                else:
                    cur.append(tok)
                    cw += tw
                continue
            if tok == " ":                                  # 剛好在空白處斷開
                lines.append("".join(cur).rstrip())
                cur, cw = [], 0
                continue
            k = len(cur)
            if tok[0] in CLOSE:                             # 標點不放行首：前一個字（或英文單字）跟著換到下一行
                k -= 1
                while k > 0 and cur[k] in CLOSE:
                    k -= 1
                if k <= 0 or cur[k] == " ":
                    k = len(cur)
            while k > 1 and cur[k - 1] in OPEN:            # 「（」不放行尾
                k -= 1
            carry, cur = cur[k:], cur[:k]
            lines.append("".join(cur).rstrip())
            cur = carry + [tok]
            cw = sum(measure(t) for t in cur)
            if cw > width and len("".join(cur)) > 1:
                *full, last = _split_long("".join(cur), width, measure)
                lines.extend(full)
                cur, cw = [last], measure(last)
        lines.append("".join(cur).rstrip() if lines else "".join(cur))
        out.extend(lines)
    return "\n".join(out)


def balanced(text, width, measure):
    """和 wrap 一樣，但剛好兩行、第二行只剩一小截時，換一個斷的地方（v0.126；以前常常第二行只有幾個字）：
    兩行差不多長，而且盡量斷在標點、空白、「之前，不把「初版」這種詞拆開。行數不變。"""
    out = wrap(text, width, measure)
    lines = out.split("\n")
    if len(lines) != 2 or "\n" in str(text):
        return out
    toks = tokens(text)
    size = [measure(t) for t in toks]
    total = sum(size)
    if sum(measure(t) for t in tokens(lines[1])) >= 0.45 * sum(measure(t) for t in tokens(lines[0])):
        return out
    best, a = None, 0
    for k in range(1, len(toks)):
        a += size[k - 1]
        prev, nxt = toks[k - 1], toks[k]
        if a > width or total - a > width or nxt[0] in CLOSE or prev[-1] in OPEN:
            continue
        good = prev == " " or nxt == " " or prev[-1] in CLOSE or nxt[0] in OPEN
        cost = abs(2 * a - total) / total + (0 if good else 0.5)
        if best is None or cost < best[0]:
            best = (cost, k)
    if best is None:
        return out
    k = best[1]
    return "".join(toks[:k]).rstrip() + "\n" + "".join(toks[k:]).lstrip()


# ---------------------------------------------------------------- 套到所有 Tk 的 Label
_MEASURE = {}                 # (字型, 文字) → 寬度（一段一段量；有上限）
_installed = False


def has_cjk(s):
    return any(is_cjk(c) for c in s)


def install_tk():
    """所有 tk.Label：有設換行寬度（wraplength）、文字有中文時，用上面的規則排好每一行再顯示。
    cget("text") 還是拿到原本的文字（程式其他地方讀文字、比對都不受影響）。"""
    global _installed
    if _installed:
        return
    import tkinter as tk
    L = tk.Label
    o_init, o_conf, o_cget = L.__init__, L.configure, L.cget

    def pixels(w, v):
        try:
            return int(float(str(v)))
        except (TypeError, ValueError):
            try:
                return int(w.winfo_pixels(v))
            except Exception:
                return 0

    def measure(w, spec, text):
        key = (str(spec), text)
        v = _MEASURE.get(key)
        if v is None:
            if len(_MEASURE) > 20000:
                _MEASURE.clear()
            v = _MEASURE[key] = int(w.tk.call("font", "measure", spec, "-displayof", w, text))
        return v

    def sync(w):
        d = w.__dict__
        wl = d.get("_cjk_wl", 0)
        src = d.get("_cjk_src")
        if wl <= 0 and src is None:
            return
        try:
            if str(o_cget(w, "textvariable") or ""):
                return
            if src is None:
                src = str(o_cget(w, "text") or "")
            disp = src
            if wl > 0 and src and has_cjk(src):
                spec = o_cget(w, "font")
                disp = balanced(src, wl - 3, lambda t: measure(w, spec, t))   # 留 3 px：分段量加起來可能差一點
            if disp != src or d.get("_cjk_src") is not None:
                d["_cjk_src"] = src
                if str(o_cget(w, "text")) != disp:
                    o_conf(w, text=disp)
        except Exception:
            pass

    def note(w, opts):
        if "text" in opts:
            v = opts["text"]
            if w.__dict__.get("_cjk_src") is not None:
                w.__dict__["_cjk_src"] = "" if v is None else str(v)
        if "wraplength" in opts:
            w.__dict__["_cjk_wl"] = pixels(w, opts["wraplength"])
        return "text" in opts or "wraplength" in opts or "font" in opts     # 換字型：寬度不一樣，重排

    def __init__(self, master=None, cnf={}, **kw):
        o_init(self, master, cnf, **kw)
        opts = dict(cnf or {}, **kw) if cnf else kw
        if note(self, opts):
            sync(self)

    def configure(self, cnf=None, **kw):
        if isinstance(cnf, dict):
            opts = dict(cnf, **kw)
        elif cnf is None:
            opts = kw
        else:                                       # configure("text") 這種查詢：照原本的
            return o_conf(self, cnf, **kw)
        r = o_conf(self, cnf, **kw)
        if opts and note(self, opts):
            sync(self)
        return r

    def cget(self, key):
        if key == "text":
            src = self.__dict__.get("_cjk_src")
            if src is not None:
                return src
        return o_cget(self, key)

    L.__init__ = __init__
    L.configure = L.config = configure
    L.cget = L.__getitem__ = cget
    _installed = True
