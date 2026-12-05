"""卡頓紀錄：畫面停住超過 1 秒時，把當時主執行緒在做什麼寫進 logs/stall.log。

做法：主執行緒每 200 ms 用 root.after「打一次卡」；背景執行緒每 0.1 秒看一次，太久沒打卡 = 畫面停住了，
就把主執行緒當下的呼叫堆疊記下來；等主執行緒恢復打卡，再把「停了幾秒」和堆疊一起寫進檔案（寫檔在背景，
不會讓畫面更卡）。同事的舊電腦卡在哪裡，打包錯誤紀錄時一起帶回來，就不用猜。

不記錄的情況：開檔 / 存檔視窗、訊息框（等使用者回答不算卡）、電腦睡眠（停超過 2 分鐘）。
"""
from __future__ import annotations

import os
import re
import sys
import threading
import time
import traceback

THRESHOLD = 1.0          # 停住超過幾秒才記
BEAT_MS = 200
MAX_PER_SESSION = 60
MAX_BYTES = 512 * 1024
SLEEP_GAP = 120.0
# 堆疊裡有這些 = 在等使用者（對話框），不算卡
WAITING = re.compile(r"[\\/]tkinter[\\/](filedialog|messagebox|simpledialog|colorchooser|commondialog|dialog)\.py|"
                     r"in (wait_window|askopenfilename|asksaveasfilename|askdirectory|askyesno|showinfo|showerror)\b")


def stack_text(frame, depth=14):
    # v0.44：只取最裡面 depth 層再排版（以前整個堆疊都排版完才取最後幾層：堆疊很深、電腦慢時要一秒多，
    # 畫面已經恢復了才抓好 → 這次停住沒記到）
    lines = traceback.format_list(traceback.extract_stack(frame, limit=depth))
    return "".join(lines).rstrip()


def waiting_for_user(text):
    return bool(WAITING.search(text))


def in_tk(text):
    """最裡面一層是 mainloop / update：在 Tk 內部（重畫、排版）停住，不是 Python 程式。"""
    last = [ln for ln in text.splitlines() if ln.strip().startswith("File ")][-1:] or [""]
    return ", in mainloop" in last[0] or ", in update" in last[0]


class StallWatch:
    def __init__(self, root, log_path, page=lambda: "", version="", threshold=THRESHOLD):
        self.root = root
        self.log_path = str(log_path)
        self.page = page
        self.version = version
        self.threshold = threshold
        self.main_id = threading.main_thread().ident
        self.last = time.monotonic()
        self.captured = None          # (堆疊, 當時的頁面)
        self.queue = []
        self.count = 0
        self.entries = []             # 這次開啟後記到的（自我測試、設定視窗看得到）
        self.stopped = False
        self._lock = threading.Lock()
        self._job = root.after(BEAT_MS, self._beat)
        self.thread = threading.Thread(target=self._watch, name="magic-stallwatch", daemon=True)
        self.thread.start()

    # ---------------------------------------------------------------- 主執行緒：打卡
    def _beat(self):
        if self.stopped:
            return
        now = time.monotonic()
        gap = now - self.last
        self.last = now
        with self._lock:
            cap, self.captured = self.captured, None
        first, self.first = getattr(self, "first", True), False
        if first:                       # 第一次打卡之前是開軟體（建立視窗、第一次畫）：不算卡（記在 startup.log）
            cap = None
        if self.threshold <= gap < SLEEP_GAP:
            if cap is not None:
                self._record(gap, *cap)
            else:
                with self._lock:                # 背景還在抓堆疊（電腦慢）：抓好時再一起記（v0.44：以前這次就漏掉了）
                    self._orphan = (gap, now)
        try:
            self._job = self.root.after(BEAT_MS, self._beat)
        except Exception:
            self.stopped = True

    def _record(self, gap, stack, page):
        if waiting_for_user(stack) or self.count >= MAX_PER_SESSION:
            self.skipped = getattr(self, "skipped", 0) + 1          # 自我測試看得到（沒記的原因）
            self.last_skip = stack[-600:]
            return
        self.count += 1
        where = "（在 Tk 內部：重畫或排版）" if in_tk(stack) else ""
        head = f"{time.strftime('%Y-%m-%d %H:%M:%S')}  停住 {gap:.1f} 秒　頁面：{page or '—'}　v{self.version}{where}"
        entry = head + "\n" + "\n".join("  " + ln for ln in stack.splitlines()) + "\n\n"
        self.entries.append((gap, page, stack))
        with self._lock:
            self.queue.append(entry)

    # ---------------------------------------------------------------- 背景執行緒：看有沒有停住、寫檔
    def _watch(self):
        while not self.stopped:
            time.sleep(0.1)
            self.ticks = getattr(self, "ticks", 0) + 1
            gap = time.monotonic() - self.last
            self.max_gap = max(getattr(self, "max_gap", 0.0), gap)
            if gap >= self.threshold and self.captured is None and gap < SLEEP_GAP:
                frame = sys._current_frames().get(self.main_id)
                if frame is not None:
                    try:
                        page = self.page()
                    except Exception:
                        page = ""
                    text = stack_text(frame)
                    rec = None
                    with self._lock:
                        og = getattr(self, "_orphan", None)
                        if og is not None:
                            self._orphan = None
                            if time.monotonic() - og[1] < 5.0:
                                rec = (og[0], text, page)       # 主執行緒已經恢復、打過卡了：直接記
                        elif self.captured is None:
                            self.captured = (text, page)
                    if rec is not None:
                        self._record(*rec)
            self._write()

    def _write(self):
        with self._lock:
            q, self.queue = self.queue, []
        if not q:
            return
        try:
            if os.path.isfile(self.log_path) and os.path.getsize(self.log_path) > MAX_BYTES:
                os.replace(self.log_path, self.log_path + ".1")
            with open(self.log_path, "a", encoding="utf-8") as f:
                f.write("".join(q))
        except OSError:
            pass

    def stop(self):
        self.stopped = True
        try:
            self.root.after_cancel(self._job)
        except Exception:
            pass
        self._write()


def summary(log_path, days=30):
    """stall.log 最近幾天：次數、最久幾秒、最常卡的頁面（設定視窗顯示用）。"""
    if not os.path.isfile(log_path):
        return 0, 0.0, ""
    cut = time.strftime("%Y-%m-%d", time.localtime(time.time() - days * 86400))
    n, worst, pages = 0, 0.0, {}
    try:
        with open(log_path, encoding="utf-8", errors="replace") as f:
            for line in f:
                if "  停住 " not in line or line[:10] < cut:
                    continue
                n += 1
                try:
                    sec = float(line.split("停住 ")[1].split(" 秒")[0])
                except (IndexError, ValueError):
                    sec = 0.0
                worst = max(worst, sec)
                pg = line.split("頁面：")[1].split("　")[0].strip() if "頁面：" in line else ""
                pages[pg] = pages.get(pg, 0) + 1
    except OSError:
        return 0, 0.0, ""
    top = max(pages, key=pages.get) if pages else ""
    return n, worst, top
