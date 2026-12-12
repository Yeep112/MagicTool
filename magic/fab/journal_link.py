"""樣品紀錄 ↔ 研究日誌（magic/yeep_core/journal.py）。

樣品頁每次新增 / 修改 / 刪除一步、改狀態、填結果、建立新樣品，都同時記一筆到日誌（「日誌」分頁）。
這裡只做轉換（不碰 Tk）；送出、快取在 yeep_core.journal.Journal。

  step_entry(rec, step, …)          一步 → 一筆日誌（參數原文用試算表的寫法，例如「RIE_18s OE_3nm」）
  find_step_entry(全部, user, 編號, 步驟 id)   這一步之前記過的那一筆（修改 / 刪除時要指向它）
  state_entry / result_entry / new_sample_entry
  markers_before(rec, after)        某個位置之前有幾次 marker（新增 contact 要先有 marker）
  import_entries(樣品們, 已有的)     舊資料：每顆樣品一筆（日期 = 開始日期；每一步沒有日期）
  writer(cfg, 服務帳號)             寫「日誌」分頁的 writer（和樣品試算表同一份、同一組 Apps Script）
  line(紀錄)                        一行摘要（時間軸用）
  filter_entries(紀錄們, 樣品, 從, 到)   依樣品（完全相同，不分大小寫）、日期範圍篩選（時間軸用）
  period_range(期間, 今天)          「最近 7 天」「最近 30 天」「今年」→ (從, 到)
  sync_base(樣品根目錄) / to_rel / to_abs   筆記附的檔案：只存同步資料夾（SynologyDrive）裡的相對路徑
  note_entry / note_changes / check_note   自由筆記（想法、組會、文獻）：標題放「參數原文」、內容放「備註」、
                                    DOI / 網址放「連結」；可以不屬於任何樣品，也可以掛好幾顆
"""
from __future__ import annotations

from ..yeep_core import journal as J
from . import sheet_sync as SS
from . import steps as K

SOURCE = "MagicTool"
KIND_EXTRA = {"status": "狀態", "result": "結果", "new_sample": "新樣品", "import": "舊資料匯入",
              "etch_result": "蝕刻結果", **J.FREE_KINDS}


NOTE_KINDS = list(J.FREE_KINDS)                   # idea / meeting / literature（介面的順序）
_TIME_RE = r"\d{4}-\d{2}-\d{2}( \d{2}:\d{2})?"


def split_list(text, links=False):
    """「150、151」「150, 151」→ ['150', '151']；連結用空白或換行也可以分開。"""
    import re
    pat = r"[、,，;；\s]+" if links else r"[、,，;；]+"
    return [x.strip() for x in re.split(pat, str(text or "")) if x.strip()]


def check_note(kind, title, body, time):
    """自由筆記存之前的檢查 → 錯誤訊息（沒問題 → ""）。"""
    import re
    if kind not in J.FREE_KINDS:
        return "請選筆記的種類（想法、組會、文獻）"
    if not str(title or "").strip() and not str(body or "").strip():
        return "標題和內容至少要寫一個"
    if not re.fullmatch(_TIME_RE, str(time or "").strip()):
        return f"時間的格式是 2026-12-07 或 2026-12-07 18:05（現在是「{time}」）"
    return ""


def sync_base(root):
    """附件的相對路徑從哪一層算：樣品根目錄往上找名字是 SynologyDrive… 的那一層（每台電腦位置不同，相對路徑一樣）；
    找不到就用樣品根目錄本身。root 空白 → ""。"""
    import os
    if not root:
        return ""
    p = os.path.abspath(str(root))
    cur = p
    while True:
        if os.path.basename(cur).lower().startswith("synologydrive"):
            return cur
        up = os.path.dirname(cur)
        if up == cur:
            return p
        cur = up


def to_rel(path, base):
    """base 裡面的檔案 → "子資料夾/檔名"（用 / 分開）；不在 base 裡 → None（不存電腦的絕對路徑）。"""
    import os
    if not base or not path:
        return None
    try:
        rel = os.path.relpath(os.path.abspath(str(path)), os.path.abspath(str(base)))
    except ValueError:                                # Windows：不同磁碟
        return None
    if rel == "." or rel.startswith("..") or os.path.isabs(rel):
        return None
    return rel.replace(os.sep, "/")


def to_abs(rel, base):
    import os
    if not base or not rel:
        return ""
    return os.path.normpath(os.path.join(str(base), *str(rel).split("/")))


PERIODS = ["全部期間", "最近 7 天", "最近 30 天", "最近 90 天", "今年", "自訂"]


def period_range(period, today=None):
    """期間 → (從, 到)（"YYYY-MM-DD"，空字串 = 不限）。「自訂」、「全部期間」→ ("", "")。"""
    from datetime import date, timedelta
    d = today or date.today()
    days = {"最近 7 天": 7, "最近 30 天": 30, "最近 90 天": 90}.get(period)
    if days:
        return (d - timedelta(days=days - 1)).isoformat(), d.isoformat()
    if period == "今年":
        return f"{d.year}-01-01", f"{d.year}-12-31"
    return "", ""


def norm_date(text):
    """「2026-12-7」「2026/12/07」「20261207」→ "2026-12-07"；看不懂 → None；空白 → ""。"""
    import re
    t = str(text or "").strip()
    if not t:
        return ""
    m = re.fullmatch(r"(\d{4})[-/.]?(\d{1,2})[-/.]?(\d{1,2})", t)
    if not m:
        return None
    y, mo, da = (int(x) for x in m.groups())
    if not (1 <= mo <= 12 and 1 <= da <= 31):
        return None
    return f"{y:04d}-{mo:02d}-{da:02d}"


def filter_entries(entries, sample="", date_from="", date_to=""):
    """樣品：每一筆的樣品裡有一個完全相同（不分大小寫；好幾個用 、, 分開 = 任一個）。
    日期：from / to 含當天；有設日期範圍時，沒有日期的舊資料不顯示。"""
    want = {x.lower() for x in split_list(sample)}
    out = []
    for e in entries:
        if want and not any(str(s).strip().lower() in want for s in e.get("samples") or []):
            continue
        d = str(e.get("time") or "")[:10]
        if date_from or date_to:
            if len(d) < 10:
                continue
            if date_from and d < date_from:
                continue
            if date_to and d > date_to:
                continue
        out.append(e)
    return out


def note_entry(kind, title="", body="", samples=(), links=(), time=None, user="", author="", files=()):
    """新的一筆自由筆記。files：同步資料夾裡的相對路徑。"""
    return J.new(kind, list(samples), user=user, author=author, source=SOURCE, time=(time or "").strip() or None,
                 raw=str(title or "").strip(), note=str(body or "").rstrip(), links=list(links), files=list(files))


def note_changes(kind, title="", body="", samples=(), links=(), time=None, files=()):
    """改一筆自由筆記：J.edit(舊的, **note_changes(...))。"""
    return {"kind": kind, "raw": str(title or "").strip(), "note": str(body or "").rstrip(),
            "samples": [str(x) for x in samples], "links": list(links), "time": (time or "").strip() or J.now_text(),
            "files": list(files)}


def kind_label(kind):
    if kind in KIND_EXTRA:
        return KIND_EXTRA[kind]
    return K.label(kind) if kind in K.KINDS else str(kind or "")


def _when(step):
    d = (step.get("date") or "").strip()
    return d if d else J.now_text()


def step_entry(rec, step, user="", author=""):
    raw = " | ".join(SS.step_cells(step))
    params = {"step_id": step.get("id"), "main": step.get("params") or {},
              "substeps": [{"kind": x.get("kind"), "params": x.get("params") or {}} for x in step.get("substeps") or []]}
    n = step.get("n") if step.get("kind") in J.ROUND_KINDS else None
    aligns = None
    if step.get("kind") in J.NEEDS_MARKER:
        aligns = markers_before(rec, step.get("id"), include=False) or None
    return J.new(step.get("kind") or "other", [rec.get("label", "")], user=user or rec.get("user", ""), author=author,
                 source=SOURCE, time=_when(step), n=n, aligns=aligns, raw=raw, params=params,
                 note=step.get("notes") or "", files=list(step.get("folders") or []))


def find_step_entry(entries, user, label, step_id):
    for e in reversed(J.for_sample(entries, user, label)):
        if (e.get("params") or {}).get("step_id") == step_id and e.get("kind") not in KIND_EXTRA:
            return e
    return None


def state_entry(rec, user="", author=""):
    st = rec.get("status") or {}
    note = " ".join(x for x in (K.state_label(st.get("state", "active")), st.get("reason") or "",
                                f"預定 {st['next_date']}" if st.get("next_date") else "") if x)
    return J.new("status", [rec.get("label", "")], user=user or rec.get("user", ""), author=author, source=SOURCE,
                 raw=SS.status_text(rec), params={"state": st.get("state"), "next_date": st.get("next_date") or ""},
                 note=note)


def result_entry(rec, user="", author=""):
    res = {k: v for k, v in (rec.get("results") or {}).items() if v not in (None, "")}
    return J.new("result", [rec.get("label", "")], user=user or rec.get("user", ""), author=author, source=SOURCE,
                 raw=SS.status_text(rec), result=res, note=str(res.get("source") or ""))


def etch_entry(sample, row, res, material="", user="", author=""):
    """v0.63「貼上蝕刻結果」：蝕刻紀錄表的一筆 → 研究日誌的一筆（kind = etch_result）。
    raw = 一行摘要（蝕刻率、有沒有蝕穿）；note = 結果卡 ＋ 計算方法與過程（整段）；result = 主要數字；
    params = 紀錄編號、Record ID、日期、配方（之後找得回那一筆）。"""
    from ..etching.model import result_text, summary_tiles
    mat = material or str(row.get("Material", "") or "") or "材料"
    tiles = {k: (v, sub) for k, _n, v, sub, _t in summary_tiles(res, mat)}
    short = tiles["rate"][0] + "；" + tiles["through"][0]
    first_sub = str(tiles["through"][1] or "").splitlines()
    if first_sub:
        short += f"（{first_sub[0]}）"
    num = row.get("#", "")
    try:
        num = int(num)
    except (TypeError, ValueError):
        num = str(num or "")
    rec = {"record_no": num, "record_id": str(row.get("Record ID", "") or ""), "date": str(row.get("DateTime", "") or ""),
           "recipe": " ".join(str(row.get(k, "") or "") for k in ("Method", "Gas", "Power", "Pressure")).strip()}
    result = {"material": mat, "r_mat": res.r_mat, "sr_mat": res.sr_mat, "lower_bound": bool(res.lower_bound),
              "through": bool(res.through), "r_sio2": res.r_sio2, "selectivity": res.selectivity,
              "overetch_nm": res.overetch, "r_mat_est": res.r_mat_est}
    return J.new("etch_result", [str(sample)], user=user, author=author, source=SOURCE, raw=short,
                 note=result_text(res, mat, f"蝕刻紀錄 #{num}" if num != "" else ""),
                 params=rec, result={k: v for k, v in result.items() if v is not None})


def new_sample_entry(rec, user="", author=""):
    return J.new("new_sample", [rec.get("label", "")], user=user or rec.get("user", ""), author=author, source=SOURCE,
                 params={"type": rec.get("type", ""), "start": rec.get("start", ""), "project": rec.get("project", "")},
                 note=" ".join(x for x in (rec.get("type", ""), rec.get("project", "")) if x))


def markers_before(rec, sid, include=True):
    """sid 這一步（include=True：含）之前有幾次 marker。sid = None → 0（放在最前面）。"""
    n = 0
    for s in rec.get("steps") or []:
        if s.get("id") == sid and not include:
            break
        if s.get("kind") == "marker":
            n += 1
        if s.get("id") == sid:
            break
    return n


def import_entries(samples, existing=(), user="", author=""):
    """舊資料：每顆樣品一筆（kind = import，日期 = 開始日期，原文 = 試算表的整串步驟）。已經匯入過的不重複。
    samples = [(label, rec)]。回傳 [新的紀錄…]。"""
    done = {(e.get("user") or "", s.lower()) for e in existing if e.get("kind") == "import" for s in e.get("samples") or []}
    out = []
    for label, rec in samples:
        u = user or rec.get("user", "")
        if (u, str(label).lower()) in done:
            continue
        cells = SS.process_cells(rec)
        st = rec.get("status") or {}
        out.append(J.new("import", [str(label)], user=u, author=author, source="import",
                         time=rec.get("start") or "", raw=" | ".join(cells),
                         params={"type": rec.get("type", ""), "steps": len(rec.get("steps") or []),
                                 "state": st.get("state", "")},
                         note="舊資料：每一步沒有日期（只知道開始日期）"))
    return out


def writer(cfg, service_account=None):
    """「日誌」分頁的 writer：和樣品試算表同一份（Apps Script 優先，其次服務帳號）。"""
    from ..yeep_core import gsync
    from .sheet import SheetError, sheet_key
    url = (cfg.get("sheet_script_url") or "").strip()
    if url:
        return gsync.ScriptSheet(url, cfg.get("sheet_token", ""), J.SHEET_NAME)
    sa = cfg.get("service_account") or service_account
    key = sheet_key(cfg.get("sheet", ""))
    if sa and key and not str(cfg.get("sheet", "")).lower().endswith((".xlsx", ".csv", ".tsv")):
        import os
        if os.path.isfile(str(sa)):
            import gspread
            from google.oauth2.service_account import Credentials
            from ..etching.store import SCOPES
            sh = gspread.authorize(Credentials.from_service_account_file(str(sa), scopes=SCOPES)).open_by_key(key)
            try:
                ws = sh.worksheet(J.SHEET_NAME)
            except Exception:
                ws = sh.add_worksheet(J.SHEET_NAME, rows=1000, cols=len(J.COLUMNS))
            return gsync.GspreadSheet(ws)
    raise SheetError("還沒有設定試算表的寫入方式：⚙ 樣品設定 → 自動更新試算表（Apps Script 網址 + 通行碼，或服務帳號金鑰）")


def line(e):
    """時間軸的一行：(時間, 樣品, 內容, 記錄者)。"""
    t = str(e.get("time") or "")
    t = t[11:16] if len(t) > 10 else ("日期不明" if not t else "")
    what = kind_label(e.get("kind"))
    if e.get("n") and e.get("kind") in J.ROUND_KINDS:
        what += f" #{e['n']}"
    if e.get("aligns"):
        what += f"（對準 marker #{e['aligns']}）"
    detail = e.get("raw") or e.get("note") or ""
    if e.get("kind") in J.FREE_KINDS:
        body = next((x.strip() for x in str(e.get("note") or "").splitlines() if x.strip()), "")
        detail = " — ".join(x for x in (e.get("raw") or "", body if body != (e.get("raw") or "") else "") if x)
        extra = "、".join(x for x in (f"連結 {len(e['links'])}" if e.get("links") else "",
                                      f"檔案 {len(e['files'])}" if e.get("files") else "") if x)
        if extra:
            detail += f"（{extra}）"
    if e.get("kind") == "result" and e.get("result"):
        r = e["result"]
        bits = [f"R {r['r_ohm']} Ω" if r.get("r_ohm") not in (None, "") else "",
                "超導" if r.get("sc_contact") else "", f"Tc {r['tc_k']} K" if r.get("tc_k") not in (None, "") else ""]
        detail = " · ".join(b for b in bits if b) or detail
    if e.get("state") == "draft":
        what = "（草稿）" + what
    return t, "、".join(e.get("samples") or []) or "—", (what + ("：" + detail if detail else "")), e.get("author") or ""
