"""離線優先（v0.63）：要上傳的東西（蝕刻紀錄、樣品紀錄、研究日誌）先存本機，連得上網路就自動補送。

- 右上角「☁ 3 筆待送」（沒有待送、沒開離線模式時不顯示）；按一下打開 OutboxDialog 看清單、現在送出、開關離線模式。
- 每隔一陣子（有待送的才做）在背景檢查連不連得上網路 → 依序送出蝕刻紀錄的待送清單 → 樣品頁補寫試算表、送日誌。
  沒送成功就照 core.offline.Backoff 慢慢拉長間隔（1 → 10 分鐘），不會一直連。
- 離線模式（⚙ 設定 → 連線與更新，或在 OutboxDialog 勾）：什麼都不連網（也不自動檢查更新），要上傳的都先排隊；關掉時馬上送一次。
  開著時按「⇪ 現在送出」：這次是你按的，照常連網送一次（offline.allow_for），送完還是離線模式（和 LowTempAnalysis 的「立刻同步」一樣）。
- 待同步摘要（yeep_core/sharedqueue.py，和 LowTempAnalysis 共用）：自己的待送寫一份小摘要，清單裡也看得到 LowTempAnalysis 排隊的；
  從離線恢復、補送成功時狀態列提示「已連線，補送 N 筆」（約 8 秒）；排超過 7 天還沒送出提醒一次。

網路的事都在背景執行緒做，結果用 app.post(("call", …)) 回主執行緒才碰畫面。
"""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

import time

from . import theme as T
from ..core import offline as OF
from ..core import settings as S
from ..yeep_core import sharedqueue as SQ

KIND_TEXT = {"etch_append": "新增", "etch_update": "修改", "etch_delete": "刪除"}


def etch_label(rec):
    rec = rec or {}
    bits = [str(rec.get(k, "") or "").strip() for k in ("Date", "Sample", "Sample ID", "Recipe")]
    return "　".join(b for b in bits if b)[:60] or str(rec.get("Record ID", ""))[:20] or "（一筆紀錄）"


class OfflineSync:
    FIRST_MS = 8000                      # 開軟體 8 秒後第一次看有沒有待送的（不擋開啟）
    IDLE_MS = 60000                      # 沒有待送的：每分鐘看一次就好（不連網，只數數）
    MANUAL_S = 120                       # 離線模式開著、你按「現在送出」：這幾秒照常連網
    FLASH_MS = 8000                      # 「已連線，補送 N 筆」在狀態列右下角顯示多久

    def __init__(self, app):
        self.app = app
        self.outbox = OF.Outbox(S.data_dir() / "outbox" / "etch_sheet.json")
        self.probe = OF.online                  # 自我測試會換掉（不真的連網）
        self.handlers = None                    # None = 用 etch_handlers()；自我測試會換掉
        self.backoff = OF.Backoff()
        self.net = None                         # None = 還沒檢查；True / False = 上次檢查的結果
        self.last = ""                          # 上一次送的結果（給 OutboxDialog 顯示）
        self._busy = False
        self._timer = None
        self.dialog = None
        self._want = False                      # 右上角「應該要有」☁（縮起來時不顯示，但寬度要算）
        self._flash = None                      # (字, 到什麼時候)：恢復連線、補送成功時狀態列右下角短暫顯示
        self._sq_sig = None                     # 上次寫的待同步摘要（沒變就不寫檔）
        self.stale_note = ""                    # 「有 N 筆排了超過 7 天還沒送出」（給清單、說明顯示）
        self._mode_seen = OF.mode(fresh=True)    # v0.64：開關只存在共用的 network.json（OF.mode）
        OF.set_forced(self._mode_seen)
        self.badge = ttk.Button(app.header, text="", style="Header.TButton", command=self.open_dialog)
        self.badge._tip_label = "☁ 待送"         # 字會變（幾筆）：說明、搜尋照這個名字找
        self._adopt_shared_mode()
        self.refresh()
        self.schedule(self.FIRST_MS)

    # ------------------------------------------------------------------ 狀態
    def _adopt_shared_mode(self):
        """離線模式是同一台電腦的 Yeep 軟體共用的開關（yeep_core/netstate.py，%LOCALAPPDATA%\\Yeep\\network.json）：
        在 LowTempAnalysis 打開 / 關掉，這邊也跟著（開軟體時、每次 tick 看一次，只讀一個小檔）。"""
        try:
            sh = OF.mode(fresh=True)
        except Exception:
            return
        if sh != self._mode_seen:
            self.set_mode(sh, share=False)

    def mode(self):
        """v0.64：只看共用的 network.json（OF.mode；1 秒內用上次讀的）。"""
        return OF.mode()

    def samples_page(self):
        try:
            from .samples_page import KEY
            pg = self.app.pages.get(KEY)
        except Exception:
            return None
        return pg if pg is not None and getattr(pg, "lib", None) is not None else None

    def counts(self):
        c = {"etch": len(self.outbox.pending()), "etch_failed": len(self.outbox.failed()), "samples": 0, "journal": 0}
        pg = self.samples_page()
        if pg is not None:
            try:
                c["samples"] = sum(1 for x in pg.pending_sync()
                                   if (x.get("rec") or {}).get("sync", {}).get("state") != "conflict")
                if getattr(pg, "_journal", None) is not None:
                    c["journal"] = len(pg.journal.pending())
            except Exception:
                pass
        return c

    def waiting(self, c=None):
        """自動補送會送的（不含「送不出去」的那幾筆）。"""
        c = c or self.counts()
        return c["etch"] + c["samples"] + c["journal"]

    def badge_text(self, c=None, compact=None):
        """右上角的字（空字串 = 不顯示）。compact：視窗窄 / 介面縮放、上方工具列縮起來時（None = 照目前的狀態）
        右上角放不下（硬塞會被擠掉）→ 不顯示，改看狀態列右下角常駐的 ☁（一樣可以按）。"""
        c = c or self.counts()
        n, bad = self.waiting(c), c["etch_failed"]
        if compact is None:
            compact = getattr(self.app, "_head_compact", False)
        if compact:
            return ""
        parts = []
        if n:
            parts.append(f"{n} 筆待送")
        if bad:
            parts.append(f"{bad} 筆送不出去")
        if self.mode():
            return "☁ 離線模式" + (f"：{'、'.join(parts)}" if parts else "")
        if not parts:
            return ""
        return ("☁ 離線：" if self.net is False and n else "☁ ") + "、".join(parts)

    def refresh(self):
        c = self.counts()
        self._share(c)
        lab = getattr(self.app, "net_lab", None)          # 狀態列右下角（常駐）
        if lab is not None:
            try:
                fl = self._flash
                if fl is not None and time.time() < fl[1]:
                    lab.configure(text="☁ " + fl[0], fg=T.SUCCESS)
                else:
                    self._flash = None
                    lab.configure(text=self.status_text(c), fg=T.WARNING if (self.mode() or self.net is False or
                                                                             self.waiting(c) or self.stale_note) else T.MUTED)
            except tk.TclError:
                pass
        try:
            text = self.badge_text()
            want = bool(self.badge_text(compact=False))      # 不管放不放得下，「應該要有」☁ 嗎
            shown = bool(self.badge.winfo_manager())
            changed = text != (str(self.badge.cget("text")) if shown else "")
            if text:
                self.badge.configure(text=text)
                if not shown:
                    self.badge.pack(side="right", padx=(0, 6), after=self.app.note_btn)
            elif shown:
                self.badge.pack_forget()
            delta = int(want) - int(self._want)
            self._want = want
            if changed or delta:
                self._relayout(delta)
        except tk.TclError:
            return
        if self.dialog is not None:
            try:
                if self.dialog.winfo_exists():
                    self.dialog.fill()
            except tk.TclError:
                pass

    # ------------------------------------------------------------------ 待同步摘要（和 LowTempAnalysis 共用）
    def summary_items(self, c=None):
        """自己還沒送出去的（給共用摘要、排太久提醒用）：蝕刻紀錄有時間；樣品紀錄、日誌只算筆數。"""
        c = c or self.counts()
        items = [{"kind": "蝕刻紀錄", "t": SQ.parse_time(j.get("time", "")) or 0,
                  "label": f"{KIND_TEXT.get(j['kind'], j['kind'])}　{j.get('note', '')}"
                  + ("（送不出去）" if j.get("error") else "")} for j in self.outbox.all()]
        items += [{"kind": "樣品紀錄", "t": 0, "label": "待寫入試算表"}] * c["samples"]
        items += [{"kind": "研究日誌", "t": 0, "label": "待送"}] * c["journal"]
        return items

    def _share(self, c=None):
        """寫共用的待同步摘要（內容變了才寫）；排超過 7 天的提醒一次。"""
        try:
            items = self.summary_items(c)
        except Exception:                                # noqa: BLE001
            return
        sig = tuple((x["kind"], x["t"], x["label"]) for x in items)
        if sig != self._sq_sig:
            self._sq_sig = sig
            try:
                SQ.write("magic", items)
            except Exception:                            # noqa: BLE001
                pass
        n = SQ.stale(items)
        self.stale_note = SQ.stale_text(n) if n else ""
        if n:
            try:
                due = SQ.remind_due("magic", items)
            except Exception:                            # noqa: BLE001
                due = False
            if due:
                self.app.status(f"☁ {self.stale_note}：點狀態列右下角 ☁ 看清單、現在送出", "warn")

    def flash(self, text):
        """狀態列右下角短暫顯示（約 8 秒），之後回到常駐的「已連線 / 離線 / N 筆待同步」。"""
        self._flash = (text, time.time() + self.FLASH_MS / 1000.0)
        try:
            self.app.root.after(self.FLASH_MS + 50, self.refresh)
        except tk.TclError:
            pass

    def _relayout(self, delta):
        """☁ 出現 / 消失 / 字變長：上方工具列重新看一次放不放得下（窄視窗時切換列只留標題、按鈕只留圖示）。"""
        app = self.app
        if delta and getattr(app, "_head_compact", False) and hasattr(app, "_full_need"):
            app._full_need += delta * T.px(160)            # 縮起來時才多 / 少了 ☁：記的「完整寬度」跟著改（不然會一直縮放切換）
        if hasattr(app, "_fit_header"):
            app.root.after_idle(app._fit_header)

    # ------------------------------------------------------------------ 排隊
    def queue_etch(self, kind, rec=None, rid="", old=None, error=""):
        """蝕刻紀錄寫 Google Sheet 沒成功（或開著離線模式）→ 排進待送清單。
        還沒送出去的新增、之後又修改 / 刪除：直接改那一筆 / 拿掉，不會送出去之後才找不到那一列。"""
        rid = str(rid or (rec or {}).get("Record ID", "") or "")
        if rid and kind in ("etch_update", "etch_delete"):
            for j in self.outbox.pending():
                if j["kind"] == "etch_append" and str(j["payload"].get("rec", {}).get("Record ID", "")) == rid:
                    if kind == "etch_delete":
                        self.outbox.remove([j["id"]])
                    else:
                        self.outbox.replace(j["id"], {"rec": rec}, note=etch_label(rec))
                    self.refresh()
                    return j["id"]
        payload = {"rec": rec} if kind == "etch_append" else {"rid": rid, "new": rec, "old": old}
        jid = self.outbox.add(kind, payload, note=etch_label(rec or old))
        if error:
            self.app.log(f"Google Sheet 沒送出去，排進待送清單（{KIND_TEXT.get(kind, kind)}）：{error}")
        self.refresh()
        self.schedule(OF.Backoff.STEPS[0] * 1000)
        return jid

    def etch_handlers(self, settings):
        from ..etching import gsync

        def app_(p):
            gsync.append_if_missing(p["rec"], settings)

        def upd(p):
            gsync.update(p.get("rid", ""), p.get("new") or {}, p.get("old"), settings)

        def dele(p):
            gsync.delete(p.get("rid", ""), p.get("old") or {}, settings)
        return {"etch_append": app_, "etch_update": upd, "etch_delete": dele}

    # ------------------------------------------------------------------ 自動補送
    def schedule(self, ms):
        try:
            if self._timer is not None:
                self.app.root.after_cancel(self._timer)
            self._timer = self.app.root.after(int(ms), self.tick)
        except tk.TclError:
            self._timer = None

    def tick(self, manual=False):
        self._timer = None
        if getattr(self.app, "dead", False):
            return
        self._adopt_shared_mode()
        self.refresh()
        c = self.counts()
        todo = self.waiting(c) + (c["etch_failed"] if manual else 0)
        if self._busy:
            return
        if (self.mode() and not manual) or not todo:
            if self.net is None and not self.mode() and not getattr(self, "_probed_once", False):
                self._probe_once()                        # 狀態列常駐的「已連線 / 離線」：開軟體後看一次就好
            self.schedule(self.IDLE_MS)
            return
        self._busy = True
        settings = dict(self.app.settings)
        handlers = self.handlers if self.handlers is not None else self.etch_handlers(settings)
        probe, outbox = self.probe, self.outbox

        def work():
            try:
                ok = bool(probe())
                res = OF.flush(outbox, handlers, include_failed=manual) if ok else \
                    {"sent": 0, "failed": 0, "offline": True, "error": "連不上網路"}
            except Exception as e:                       # noqa: BLE001
                ok, res = False, {"sent": 0, "failed": 0, "offline": True, "error": str(e)}
            self.app.post(("call", lambda: self._done(ok, res, manual)))
        self.app.submit(work)

    def _probe_once(self):
        self._probed_once = True
        probe = self.probe

        def work():
            try:
                ok = bool(probe())
            except Exception:                            # noqa: BLE001
                ok = False
            self.app.post(("call", lambda: self._set_net(ok)))
        self.app.submit(work)

    def _set_net(self, ok):
        self.net = bool(ok)
        self.refresh()

    def status_text(self, c=None):
        """狀態列右下角常駐的那一句：「☁ 已連線」「☁ 離線・2 筆待同步」「☁ 離線模式」（yeep_core/netstate.state_text）。"""
        from ..yeep_core import netstate as NS
        c = c or self.counts()
        return "☁ " + NS.state_text(None if self.mode() else self.net, self.mode(), self.waiting(c))

    def _done(self, ok, res, manual):
        self._busy = False
        if getattr(self.app, "dead", False):
            return
        was = self.net
        self.net = bool(ok) and not res.get("offline")
        others = self._send_others() if ok else 0
        if self.net and (res.get("sent") or others) and (was is False or manual):
            self.flash(SQ.recovered_text(res.get("sent", 0) + others, res.get("failed", 0)))   # 恢復連線：補送了幾筆
        sent = res.get("sent", 0)
        if not ok:
            self.last = "連不上網路，等一下會再試"
        elif res.get("offline"):
            self.last = f"送了 {sent} 筆，網路又斷了：{res.get('error', '')[:80]}"
        else:
            self.last = f"蝕刻紀錄送出 {sent} 筆" + (f"、{res['failed']} 筆送不出去" if res.get("failed") else "") + \
                        ("；樣品紀錄、日誌也在補送" if others else "")
        if sent or res.get("failed"):
            self.app.status(f"☁ 待送清單：{self.last}", "ok" if not res.get("failed") else "warn")
        elif manual:
            self.app.status(f"☁ {self.last}", "warn" if not self.net else "ok")
        if self.net and not res.get("offline"):
            self.backoff.reset()
        wait = self.IDLE_MS if not self.waiting() else (self.backoff.next() * 1000 if not self.net else self.IDLE_MS)
        self.refresh()
        self.schedule(wait)

    def _send_others(self):
        """連得上網路：樣品頁還沒寫進試算表的、還沒送的日誌，也一起補送（樣品頁沒開過就等它開）。"""
        pg = self.samples_page()
        if pg is None or OF.forced():
            return 0
        n = 0
        try:
            if pg.can_sync():
                todo = [x for x in pg.pending_sync() if (x.get("rec") or {}).get("sync", {}).get("state") != "conflict"]
                if todo:
                    pg.sync_many(todo, done=lambda *a: self.app.root.after(200, self.refresh))
                    n += len(todo)
                if getattr(pg, "_journal", None) is not None and pg.journal.pending():
                    pg.sync_journal(done=lambda *a: self.app.root.after(200, self.refresh))
                    n += 1
        except Exception as e:                           # noqa: BLE001
            self.app.log(f"補送樣品紀錄 / 日誌時出錯：{e}")
        return n

    def send_now(self):
        """⇪ 現在送出：不等計時器（「送不出去」的也再試一次）。
        離線模式開著也送：這次是你按的，照常連網送一次（OF.allow_for），送完還是離線模式（和 LowTempAnalysis 的「立刻同步」一樣）。"""
        self.backoff.reset()
        if self.mode():
            OF.allow_for(self.MANUAL_S)
            self.app.status("離線模式開著：這次是你按的，照常連網送一次（送完還是離線模式）", "ok")
        self.tick(manual=True)
        return True

    def set_mode(self, on, share=True):
        """share=False：共用的開關已經是這個值了（LowTempAnalysis 剛切換），只更新這邊的狀態。"""
        on = bool(on)
        was = self._mode_seen
        self._mode_seen = on
        if share:                                        # 存進共用的 network.json：LowTempAnalysis 也一起切換
            if not OF.set_mode(on):
                self.app.status("離線模式的設定存不起來（%LOCALAPPDATA%\\Yeep 寫不進去）", "warn")
        else:
            OF.set_forced(on)
        self.refresh()
        if was and not on:
            self.app.status("離線模式關了：待送的東西現在送出", "ok")
            self.backoff.reset()
            self.schedule(300)
        elif on and not was:
            self.app.status("離線模式：不自動連網，要上傳的先排隊（按 ☁ 現在送出或關掉時才送）", "ok")

    def remove_failed(self):
        return self.outbox.remove([j["id"] for j in self.outbox.failed()])

    # ------------------------------------------------------------------ 視窗
    def open_dialog(self):
        if self.dialog is not None:
            try:
                if self.dialog.winfo_exists():
                    self.dialog.lift()
                    self.dialog.fill()
                    return self.dialog
            except tk.TclError:
                pass
        self.dialog = OutboxDialog(self)
        return self.dialog


class OutboxDialog(tk.Toplevel):
    """☁ 待送清單：還沒送到 Google Sheet / 試算表的有哪些、現在送出、開關離線模式。"""

    def __init__(self, sync):
        app = sync.app
        super().__init__(app.root)
        from .widgets import WrapRow, fit_label, fit_window
        self.sync, self.app = sync, app
        self.title("待送清單")
        self.configure(bg=T.CARD, padx=12, pady=10)
        self.transient(app.root)
        fit_window(self, T.px(560), T.px(400), T.px_min(420), T.px_min(320))
        self.minsize(T.px_min(420), T.px_min(320))
        from .dialog_head import add_head
        add_head(self, "☁ 待送清單", sub="連上網路會自動補送")
        bot = tk.Frame(self, bg=T.CARD)                      # 按鈕先放最下面（視窗矮時不會被擠掉）
        bot.pack(side="bottom", fill="x", pady=(8, 0))
        self.mode_var = tk.BooleanVar(value=sync.mode())
        mf = tk.Frame(bot, bg=T.CARD)
        mf.pack(side="top", fill="x", pady=(0, 6))
        ttk.Checkbutton(mf, text="離線模式", variable=self.mode_var, style="Neutral.TCheckbutton",
                        command=lambda: self.sync.set_mode(self.mode_var.get())).pack(anchor="w")
        fit_label(tk.Label(mf, text="開著時不自動連網（也不自動檢查更新），要上傳的都先排隊；按「⇪ 現在送出」或關掉時才送。"
                                    "和 LowTempAnalysis 共用同一個開關。",
                           bg=T.CARD, fg=T.MUTED, font=T.font(8), justify="left", anchor="w"), 4).pack(
            fill="x", padx=(T.px(22), 0))
        br = WrapRow(bot, bg=T.CARD, padx=4)
        br.pack(side="right")
        br.add(ttk.Button(br, text="⇪ 現在送出", style="Neutral.Accent.TButton", command=self.send))
        self.rm_btn = br.add(ttk.Button(br, text="✕ 移除送不出去的", style="Neutral.Ghost.TButton",
                                        command=self.remove_failed))
        br.add(ttk.Button(br, text="關閉", style="Neutral.Ghost.TButton", command=self.destroy))
        self.head = fit_label(tk.Label(self, text="", bg=T.CARD, fg=T.TEXT, font=T.font(10), anchor="w",
                                       justify="left"), 6)
        self.head.pack(fill="x")
        tf = tk.Frame(self, bg=T.CARD)
        tf.pack(fill="both", expand=True, pady=(8, 0))
        sb = ttk.Scrollbar(tf, orient="vertical")
        sb.pack(side="right", fill="y")
        self.text = tk.Text(tf, height=8, wrap="char", bg=T.CARD, fg=T.TEXT, font=T.font(9), relief="flat",
                            highlightthickness=0, yscrollcommand=sb.set)
        self.text.pack(side="left", fill="both", expand=True)
        sb.configure(command=self.text.yview)
        self.bind("<Escape>", lambda e: self.destroy())
        self.fill()

    def fill(self):
        s = self.sync
        c = s.counts()
        net = {None: "還沒檢查", True: "連得上", False: "連不上"}[s.net]
        lines = [f"網路：{'離線模式（不連網）' if s.mode() else net}　待送 {s.waiting(c)} 筆"
                 + (f"、送不出去 {c['etch_failed']} 筆" if c["etch_failed"] else "")]
        if s.last:
            lines.append(f"上一次：{s.last}")
        if s.stale_note:
            lines.append(f"⏰ {s.stale_note}")
        self.head.configure(text="\n".join(lines))
        self.mode_var.set(s.mode())
        body = []
        jobs = s.outbox.all()
        body.append(f"蝕刻紀錄 → Google Sheet：{len(jobs)} 筆" + ("" if jobs else "（都送出去了）"))
        for j in jobs:
            line = f"　{j.get('time', '')}　{KIND_TEXT.get(j['kind'], j['kind'])}　{j.get('note', '')}"
            if j.get("error"):
                line += f"\n　　送不出去：{str(j['error'])[:160]}（本機 CSV 已存好；可以按 ☁ 同步 比對後手動處理）"
            body.append(line)
        pg = s.samples_page()
        if pg is None:
            body.append("\n樣品紀錄、研究日誌：樣品頁還沒打開（打開後會一起補送）")
        else:
            body.append(f"\n樣品紀錄 → 試算表：{c['samples']} 筆待寫入（樣品頁的 ☁ 試算表 可以看細節）")
            body.append(f"研究日誌：{c['journal']} 筆待送")
        others = SQ.read_all(exclude="magic")              # 同一台電腦別的軟體排隊的（只能看；要在那個軟體送）
        for d in others.values():
            body.append(f"\n{d['name']}：{d['count']} 筆待同步（要在 {d['name']} 送：點它狀態列右下角）")
            for x in d["items"][:20]:
                when = time.strftime("%m/%d %H:%M", time.localtime(x["t"])) if x.get("t") else ""
                body.append(f"　{when}　{x['kind']}　{x['label']}")
            if d["count"] > 20:
                body.append(f"　…還有 {d['count'] - 20} 筆")
        body.append("\n所有東西都先存在這台電腦（本機 CSV、樣品紀錄檔、日誌），沒送出去也不會不見。")
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        self.text.insert("1.0", "\n".join(body))
        self.text.configure(state="disabled")
        self.rm_btn.state(["!disabled"] if c["etch_failed"] else ["disabled"])

    def send(self):
        if self.sync.send_now():
            self.head.configure(text="送出中…")

    def remove_failed(self):
        n = self.sync.remove_failed()
        self.app.status(f"已從待送清單移除 {n} 筆送不出去的（本機 CSV 還在）", "ok")
        self.sync.refresh()
