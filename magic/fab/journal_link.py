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
  note_entry / note_changes / check_note   自由筆記（想法、組會、文獻）：標題放「參數原文」、內容放「備註」、
                                    DOI / 網址放「連結」；可以不屬於任何樣品，也可以掛好幾顆
"""
from __future__ import annotations

from ..yeep_core import journal as J
from . import sheet_sync as SS
from . import steps as K

SOURCE = "MagicTool"
KIND_EXTRA = {"status": "狀態", "result": "結果", "new_sample": "新樣品", "import": "舊資料匯入",
              **J.FREE_KINDS}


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


def note_entry(kind, title="", body="", samples=(), links=(), time=None, user="", author=""):
    """新的一筆自由筆記。"""
    return J.new(kind, list(samples), user=user, author=author, source=SOURCE, time=(time or "").strip() or None,
                 raw=str(title or "").strip(), note=str(body or "").rstrip(), links=list(links))


def note_changes(kind, title="", body="", samples=(), links=(), time=None):
    """改一筆自由筆記：J.edit(舊的, **note_changes(...))。"""
    return {"kind": kind, "raw": str(title or "").strip(), "note": str(body or "").rstrip(),
            "samples": [str(x) for x in samples], "links": list(links), "time": (time or "").strip() or J.now_text()}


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
        if e.get("links"):
            detail += f"（連結 {len(e['links'])}）"
    if e.get("kind") == "result" and e.get("result"):
        r = e["result"]
        bits = [f"R {r['r_ohm']} Ω" if r.get("r_ohm") not in (None, "") else "",
                "超導" if r.get("sc_contact") else "", f"Tc {r['tc_k']} K" if r.get("tc_k") not in (None, "") else ""]
        detail = " · ".join(b for b in bits if b) or detail
    if e.get("state") == "draft":
        what = "（草稿）" + what
    return t, "、".join(e.get("samples") or []) or "—", (what + ("：" + detail if detail else "")), e.get("author") or ""
