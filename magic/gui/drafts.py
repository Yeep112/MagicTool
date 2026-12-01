"""編輯視窗的自動暫存（樣品步驟、樣品結果）：打很長的備註時閃退、停電、直接關掉，下次開啟問要不要復原。

用法：視窗類別繼承 DraftMixin，實作 draft_key()、draft_meta()、draft_payload()、apply_draft(payload)；
建好畫面後呼叫 self.start_draft(app)；儲存成功、取消（確認放棄）時呼叫 self.clear_draft()。

‧ 每 8 秒比對一次畫面上的文字（只有字串，很快），有改過才在背景寫一份，不會卡畫面。
‧ 關程式時 App 會叫每個還開著的視窗 flush_draft()，把最後幾秒的修改也寫進去。
‧ 暫存檔放在 magic/core/autosave.py 的資料夾，檔名用樣品 + 步驟算出來（同一步只有一份）。
"""
from __future__ import annotations

import hashlib
import json
import tkinter as tk
import weakref

from ..core import autosave

DRAFT_MS = 8000


def key_for(prefix, *parts):
    """暫存的名稱（檔名安全）：例如 step-3f2a9c01d4e5。"""
    h = hashlib.sha1("|".join(str(p) for p in parts).encode("utf-8")).hexdigest()[:12]
    return f"{prefix}-{h}"


def registry(app):
    reg = getattr(app, "_drafts", None)
    if reg is None:
        reg = app._drafts = weakref.WeakSet()
    return reg


def flush_all(app):
    """關程式時：每個還開著、改過的編輯視窗都寫最後一份暫存。回傳寫了幾份。"""
    n = 0
    for d in list(registry(app)):
        try:
            if d.winfo_exists() and d.flush_draft():
                n += 1
        except tk.TclError:
            pass
    return n


class DraftMixin:
    def start_draft(self, app, kind=None):
        """畫面建好之後呼叫：現在的內容當作「沒改過」的基準。kind：指定暫存名稱（復原時沿用原本那一份）。"""
        self._d_app = app
        self._d_kind = kind
        self._d_gen = 0
        self._d_written = None
        self._d_job = None
        self._d_base = self._d_sig()
        registry(app).add(self)
        self._d_schedule()

    def _draft_name(self):
        return self._d_kind or self.draft_key()

    def _d_sig(self):
        try:
            return json.dumps(self.draft_payload(), ensure_ascii=False, sort_keys=True)
        except Exception:
            return None

    def draft_dirty(self):
        s = self._d_sig()
        return s is not None and s != self._d_base

    def _d_schedule(self):
        try:                                              # tk.Misc.after：編輯視窗自己有一個叫 after 的屬性（插在哪一步後面）
            self._d_job = tk.Misc.after(self, DRAFT_MS, self._d_tick)
        except tk.TclError:
            self._d_job = None

    def _d_tick(self):
        self._d_job = None
        try:
            if not self.winfo_exists():
                return
        except tk.TclError:
            return
        self.write_draft()
        self._d_schedule()

    def write_draft(self, sync=False):
        """改過、而且和上次寫的不一樣才寫。sync=False：在背景寫。"""
        sig = self._d_sig()
        if sig is None or sig == self._d_base or sig == self._d_written:
            return False
        payload = json.loads(sig)
        meta = dict(self.draft_meta())
        name = self._draft_name()
        self._d_written = sig
        if sync:
            autosave.write(name, payload, meta)
            return True
        gen = self._d_gen

        def work():
            if gen == self._d_gen:                     # 這中間已經儲存 / 放棄了：不要再寫回去
                autosave.write(name, payload, meta)
        self._d_app.submit(work)
        return True

    def flush_draft(self):
        try:
            return self.write_draft(sync=True)
        except OSError:
            return False

    def clear_draft(self):
        """儲存成功或確定放棄：刪掉暫存、停止自動暫存。"""
        self._d_gen += 1
        if self._d_job is not None:
            try:
                tk.Misc.after_cancel(self, self._d_job)
            except tk.TclError:
                pass
            self._d_job = None
        autosave.clear(self._draft_name())
        registry(self._d_app).discard(self)
