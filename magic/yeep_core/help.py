"""說明系統的引擎：按鈕文字 → 說明（滑鼠提示、導覽、「我想要…」搜尋都用這個找）。內容（每個按鈕寫什麼）由各軟體自己給。

做什麼
  norm(文字)                比對用：去掉開頭的圖示、結尾的「…」「▾」「→」（「⇩ 存檔…」→「存檔」）
  TipBook(tips, parent)     tips = {範圍: {按鈕文字或 "re:正規表示式": 說明 或 (說明, 還不能按的原因)}}
                            parent = {範圍: 上一層範圍}（找不到時往上一層找，最後找 "*"）
     .lookup(文字, [範圍…]) → (說明, 還不能按的原因)；找不到 → ("", "")
     .chain([範圍…])        要找的範圍（由內而外）
  search(索引, 查詢, limit)  「我想要…」：每個字都要出現；標題裡有的排前面

怎麼用
  book = TipBook(TIPS, PARENT); book.lookup("⇩ 存檔…", ["Flake"])

依賴：只有標準函式庫。滑鼠提示的小視窗、說明卡片的畫面在各軟體的介面裡（要配合各自的主題顏色）。
"""
from __future__ import annotations

import re

_LEAD = re.compile(r"^[^\w（(]+")
_TAIL = re.compile(r"[\s…▾▸→←.]+$")


def norm(text):
    """比對用：去掉開頭的圖示、結尾的「…」「▾」「→」。只剩圖示時回傳原本的字（例如 "↻"）。"""
    t = str(text or "").strip()
    n = _TAIL.sub("", _LEAD.sub("", t)).strip()
    n = re.sub(r"\s+", " ", n)
    return n or t


class TipBook:
    def __init__(self, tips, parent=None):
        self.tips = tips
        self.parent = parent if parent is not None else {}
        self.plain, self.pats = self._build()

    def _build(self):
        plain, pats = {}, {}
        for scope, tbl in self.tips.items():
            p, r = plain.setdefault(scope, {}), pats.setdefault(scope, [])
            for k, v in tbl.items():
                if v is None or not isinstance(k, str):
                    continue
                if k.startswith("re:"):
                    r.append((re.compile(k[3:]), v))
                else:
                    p.setdefault(norm(k), v)
                    p.setdefault(k.strip(), v)
        return plain, pats

    def chain(self, scopes):
        """要找的範圍（由內而外），加上每一層的上一層和 "*"。"""
        out = []
        for s in scopes:
            while s and s not in out:
                out.append(s)
                s = self.parent.get(s)
        out.append("*")
        return out

    def lookup(self, label, scopes):
        """按鈕文字 → (說明, 還不能按的原因)；找不到回傳 ("", "")。"""
        raw = str(label or "").strip()
        if not raw:
            return "", ""
        n = norm(raw)
        for s in self.chain(scopes):
            tbl = self.plain.get(s, {})
            v = tbl.get(raw) or tbl.get(n)
            if v is None:
                for rx, vv in self.pats.get(s, []):
                    if rx.search(raw):
                        v = vv
                        break
            if v is not None:
                return (v, "") if isinstance(v, str) else (v[0], v[1])
        return "", ""


def search(index, query, limit=60):
    """index = [(標題, 在哪裡, 說明, …)]；每個字都要出現在標題 / 在哪裡 / 說明；分數：標題 3、在哪裡 2、說明 1。"""
    q = [t for t in query.lower().split() if t]
    if not q:
        return index[:limit]
    scored = []
    for e in index:
        title, where, desc = e[0].lower(), e[1].lower(), e[2].lower()
        hay = f"{title} {where} {desc}"
        if not all(t in hay for t in q):
            continue
        sc = sum(3 if t in title else (2 if t in where else 1) for t in q)
        if title.startswith(q[0]):
            sc += 2
        scored.append((-sc, len(title), e))
    scored.sort(key=lambda x: (x[0], x[1]))
    return [e for _, _, e in scored[:limit]]
