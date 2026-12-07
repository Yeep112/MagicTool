"""Google Sheet 同步的通用部分：兩種寫入方式（Apps Script / 服務帳號）、公開連結讀取、A1 位置。

做什麼
  SheetError                     所有 Google Sheet 的錯誤（訊息是給人看的中文）
  parse_sheet_key(網址或 key)     網址 → 試算表 key
  a1(列, 欄) / runs(cells)        A1 位置；[(欄, 值)] → 連續的幾段（中間沒寫的格子不會被蓋掉）
  blank(值) / last_content_row     空白判斷；最後一筆有資料的列（只看 key_cols 那幾欄）
  GspreadSheet(ws)                用服務帳號（gspread）寫：values / append / update / delete / insert_cols
  ScriptSheet(url, token, …)      用 Apps Script 網頁應用程式寫（介面和 GspreadSheet 一樣；試算表可以不公開）
  public_csv(key, gid, 工作表)    「知道連結的人可以檢視」的試算表：直接讀 CSV（不需要任何設定）

怎麼用
  各軟體自己決定欄位怎麼對應（例如 Magic Tool 的蝕刻紀錄：magic/etching/gsync.py），寫入一律透過這兩個類別：
  修改 / 刪除前會先確認那一列還是同一筆（expect），對不上就停下來（SheetError），不會改錯列。
  表格裡不放任何 token；通行碼只存在使用者電腦的設定裡。

依賴：標準函式庫；服務帳號那一種要 gspread、google-auth（沒裝會給 SheetError 說明怎麼裝）。
"""
from __future__ import annotations

import csv
import io
import json
import re
import urllib.request

SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]        # 只需要試算表權限，不需要整個雲端硬碟


class SheetError(RuntimeError):
    pass


def parse_sheet_key(text):
    s = (text or "").strip()
    m = re.search(r"/spreadsheets/d/([A-Za-z0-9_-]+)", s)
    return m.group(1) if m else s


def blank(v):
    return not str(v if v is not None else "").strip()


def a1(row, col0):
    n, s = col0 + 1, ""
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return f"{s}{row}"


def runs(cells):
    """[(欄, 值)] → 連續的幾段 [(起始欄, [值…])]，中間沒寫的格子不會被蓋掉。"""
    out = []
    for j, v in sorted(cells):
        if out and out[-1][0] + len(out[-1][1]) == j:
            out[-1][1].append(v)
        else:
            out.append((j, [v]))
    return out


def last_content_row(values, key_cols):
    """最後一筆有資料的列（1 起算；只有標題列 → 1）。"""
    for i in range(len(values) - 1, 0, -1):
        r = values[i]
        if any(j < len(r) and not blank(r[j]) for j in key_cols):
            return i + 1
    return 1


class GspreadSheet:
    """用服務帳號（gspread）寫。"""
    kind = "服務帳號"

    def __init__(self, ws):
        self.ws = ws
        self.title = getattr(ws, "title", "")

    def values(self):
        return self.ws.get_all_values()

    def _grow(self, rows=0, cols=0):
        rc, cc = getattr(self.ws, "row_count", None), getattr(self.ws, "col_count", None)
        if rc is not None and rows > rc:
            self.ws.add_rows(rows - rc)
        if cc is not None and cols > cc:
            self.ws.add_cols(cols - cc)

    def _write(self, row, cells):
        if not cells:
            return
        self._grow(rows=row, cols=max(j for j, _ in cells) + 1)
        for j, vals in runs(cells):
            self.ws.update(range_name=a1(row, j), values=[vals], value_input_option="USER_ENTERED")

    def header(self, start, names, values=None):
        head = (values or self.values() or [[]])[0]
        for i, n in enumerate(names):
            j = start + i
            if j < len(head) and not blank(head[j]) and head[j].strip() != n:
                raise SheetError(f"標題列第 {j + 1} 欄已經有別的名稱（{head[j]}），為了不寫錯位置，沒有寫入")
        self._grow(cols=start + len(names))
        self.ws.update(range_name=a1(1, start), values=[list(names)], value_input_option="USER_ENTERED")

    def append(self, rows, key_cols, header=None, values=None):
        values = values if values is not None else self.values()
        if header and header[1]:
            self.header(header[0], header[1], values)
        start = last_content_row(values, key_cols) + 1
        for k, cells in enumerate(rows):
            self._write(start + k, cells)
        return list(range(start, start + len(rows)))

    def _check(self, row, expect):
        r = self.values()
        cur = r[row - 1] if row - 1 < len(r) else []
        for j, v in expect:
            if (cur[j] if j < len(cur) else "").strip() != str(v).strip():
                raise SheetError(f"Google Sheet 第 {row} 列剛剛被別人改過，為了不改錯列，沒有寫入。請按 ↻ 再試一次")

    def update(self, row, cells, expect, header=None, values=None):
        if header and header[1]:
            self.header(header[0], header[1], values)
        self._check(row, expect)
        self._write(row, cells)
        return row

    def delete(self, row, expect):
        self._check(row, expect)
        self.ws.delete_rows(row)
        return row

    def insert_cols(self, before, count, expect_header=""):
        """在第 before 欄（0 起算）前面插入 count 個空白欄（整欄插入）。"""
        head = (self.values() or [[]])[0]
        if (head[before] if before < len(head) else "").strip() != expect_header:
            raise SheetError("標題列和預期的不一樣，為了不插錯位置，沒有插入")
        self.ws.insert_cols([[""]] * count, col=before + 1)
        if getattr(self.ws, "col_count", None) is not None and not hasattr(self.ws, "grid"):
            self.ws.col_count += count


class ScriptSheet:
    """用 Apps Script 網頁應用程式寫。client_version：送給 Apps Script 的版本號；user_agent：哪一個軟體。"""
    kind = "Apps Script"
    client_version = 1
    user_agent = "YeepTool"

    def __init__(self, url, token, worksheet="", gid="", timeout=40):
        self.url, self.token, self.worksheet, self.gid, self.timeout = url.strip(), token.strip(), worksheet, gid, timeout
        self.title = ""
        if not re.match(r"https://script\.google(usercontent)?\.com/", self.url):
            raise SheetError("Apps Script 網址應該長得像 https://script.google.com/macros/s/…/exec")
        if not self.token:
            raise SheetError("還沒有填 Apps Script 的通行碼")

    def call(self, action, **kw):
        body = dict(kw, action=action, token=self.token, sheet=self.worksheet, gid=self.gid, client=self.client_version)
        req = urllib.request.Request(self.url, data=json.dumps(body).encode("utf-8"), method="POST",
                                     headers={"Content-Type": "text/plain;charset=utf-8", "User-Agent": self.user_agent})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:     # Google 會轉址一次（POST → GET），urllib 會自己跟過去
                ctype = r.headers.get("Content-Type", "")
                text = r.read().decode("utf-8", errors="replace")
        except OSError as e:
            raise SheetError(f"連不到 Apps Script：{e}")
        try:
            res = json.loads(text)
        except ValueError:
            hint = "（部署時「誰可以存取」要選「所有人」）" if "html" in ctype.lower() else ""
            raise SheetError(f"Apps Script 回應的不是資料{hint}。網址是不是 …/exec 結尾？")
        if not res.get("ok"):
            raise SheetError(f"Apps Script：{res.get('error', '不明的錯誤')}")
        self.title = res.get("title", self.title)
        return res

    def values(self):
        return self.call("read").get("values") or []

    def append(self, rows, key_cols, header=None, values=None):
        res = self.call("append", rows=[[list(c) for c in cells] for cells in rows], key_cols=key_cols,
                        header=list(header) if header and header[1] else None)
        return res.get("rows", [])

    def update(self, row, cells, expect, header=None, values=None):
        self.call("update", row=row, cells=[list(c) for c in cells], expect=[list(e) for e in expect],
                  header=list(header) if header and header[1] else None)
        return row

    def delete(self, row, expect):
        self.call("delete", row=row, expect=[list(e) for e in expect])
        return row

    def insert_cols(self, before, count, expect_header=""):
        self.call("insert_cols", before=before, count=count, expect_header=expect_header)


def public_csv(key, gid="", worksheet="", timeout=20, user_agent="YeepTool"):
    """公開（知道連結就能看）的試算表 → [[格子…]…]。沒公開 → SheetError。"""
    key = parse_sheet_key(key)
    if not key:
        raise SheetError("還沒有設定 Google Sheet 的網址")
    if gid or not worksheet:
        url = f"https://docs.google.com/spreadsheets/d/{key}/export?format=csv" + (f"&gid={gid}" if gid else "")
    else:
        from urllib.parse import quote
        url = f"https://docs.google.com/spreadsheets/d/{key}/gviz/tq?tqx=out:csv&sheet={quote(worksheet)}"
    req = urllib.request.Request(url, headers={"User-Agent": user_agent})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        ctype = r.headers.get("Content-Type", "")
        data = r.read()
    if "text/html" in ctype:
        raise SheetError("試算表沒有公開（需要登入）")
    return [row for row in csv.reader(io.StringIO(data.decode("utf-8-sig")))]
