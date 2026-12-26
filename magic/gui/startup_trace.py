"""開軟體的時候在做什麼：每一段花了多久（載入套件、建立視窗、第一次畫出來、建好其他頁、暖身），
還有前 20 秒裡每一個花超過 60 ms 的 Python 回呼（after、事件）和「Tk 自己忙」（排版、重畫）的空檔。

寫到 logs/startup.log（每次開軟體一段，檔案超過 256 KB 從頭開始），錯誤回報、收更新時的流暢度報告都會用到。
只在開軟體的前 20 秒記錄；之後把 tkinter 的回呼包裝拿掉，不影響平常的速度。
"""
from __future__ import annotations

import os
import threading
import time
import tkinter

SECONDS = 20.0            # 記錄多久
SLOW_S = 0.06             # Python 回呼超過這麼久才記
BEAT_MS = 50              # 心跳：晚到太多 = 主執行緒被佔住
TK_GAP_S = 0.25           # 晚到超過這麼久、又不是 Python 回呼造成的 → Tk 自己忙
SMALL_MAX = 20000         # v0.70：小回呼（2–60 ms）最多記幾個
MAX_BYTES = 256 * 1024
HEAD = "===== 開軟體 "

_CUR = None


def current():
    return _CUR


def _describe(func):
    """回呼的名字：after(...) 包起來的會拆開，lambda 寫檔名和行號。"""
    f = func
    for _ in range(3):
        name = getattr(f, "__qualname__", "") or ""
        if name.endswith("callit") and getattr(f, "__closure__", None):
            inner = [c.cell_contents for c in f.__closure__
                     if callable(getattr(c, "cell_contents", None)) and not isinstance(c.cell_contents, type)
                     and not isinstance(c.cell_contents, tkinter.Misc)]
            if inner:
                f = inner[0]
                continue
        break
    code = getattr(f, "__code__", None) or getattr(getattr(f, "__func__", None), "__code__", None)
    name = getattr(f, "__qualname__", None) or getattr(getattr(f, "__func__", None), "__qualname__", None) or repr(f)
    if "<lambda>" in name and code is not None:
        return f"{name.replace('.<locals>.<lambda>', '')} 的 lambda（{os.path.basename(code.co_filename)}:{code.co_firstlineno}）"
    return name


def _top_small(small, n=3):
    """很多個小回呼：哪幾個最花時間（「X × 次數 共 ms」）。"""
    tot = {}
    for _s, d, f in small:
        try:
            name = _describe(f)
        except Exception:
            name = "?"
        c, t = tot.get(name, (0, 0.0))
        tot[name] = (c + 1, t + d)
    top = sorted(tot.items(), key=lambda kv: -kv[1][1])[:n]
    return f"{len(small)} 個；" + "、".join(f"{k} ×{c} 共 {t * 1000:.0f} ms" for k, (c, t) in top)


class StartupTrace:
    def __init__(self, root, path=None, seconds=SECONDS, t_process=None):
        global _CUR
        self.root = root
        self.path = str(path) if path else ""
        self.t0 = time.perf_counter()
        self.t_process = t_process                    # 程式開始執行的時間（perf_counter），沒有就用現在
        self.phases = []                              # (名稱, 開始 s, 花了 s)
        self.events = []                              # (開始 s, 花了 s, 深度, 名字)
        self.gaps = []                                # (開始 s, 花了 s, 前面在做什麼)
        self.notes = []
        self.small = []                               # v0.70：沒到 60 ms 的最外層回呼 (開始 s, 花了 s, 函式)；空檔時看是不是很多小回呼
        self.depth = 0
        self.on = True
        self.finished = False
        self.first_idle = None
        self._expect = None
        self._lock = threading.Lock()
        self._orig = tkinter.CallWrapper.__call__
        tr = self

        def call(cw, *args):
            if not tr.on:
                return tr._orig(cw, *args)
            t = time.perf_counter()
            tr.depth += 1
            try:
                return tr._orig(cw, *args)
            finally:
                tr.depth -= 1
                dt = time.perf_counter() - t
                if dt >= SLOW_S:
                    try:
                        name = _describe(cw.func)
                    except Exception:
                        name = "?"
                    tr.events.append((t - tr.t0, dt, tr.depth, name))
                elif tr.depth == 0 and dt >= 0.002 and len(tr.small) < SMALL_MAX:
                    tr.small.append((t - tr.t0, dt, cw.func))     # 名字等真的有空檔才拆（平常不多花時間）
        call._startup_trace = True
        tkinter.CallWrapper.__call__ = call
        _CUR = self
        try:
            root.after(int(seconds * 1000), self.finish)
        except tkinter.TclError:
            pass

    # ------------------------------------------------------------------ 記
    def now(self):
        return time.perf_counter() - self.t0

    def phase(self, name, start, end=None):
        """記一段（start、end = time.perf_counter()）。"""
        end = time.perf_counter() if end is None else end
        self.phases.append((name, start - self.t0, end - start))

    def note(self, text, dt=None):
        """記一件事（例如「建好 Flake 頁 320 ms」）。"""
        self.notes.append((self.now(), text, dt))

    def mainloop_started(self):
        """mainloop 開始之前呼叫：記下第一次空檔（視窗第一次排版、畫完）是什麼時候，開始心跳。"""
        self._t_loop = time.perf_counter()
        try:
            self.root.after_idle(self._first_idle)
        except tkinter.TclError:
            pass

    def _first_idle(self):
        if self.first_idle is None:
            self.first_idle = time.perf_counter()
            self.phase("第一次排版、畫出視窗", self._t_loop, self.first_idle)
            self._expect = time.perf_counter() + BEAT_MS / 1000
            self.root.after(BEAT_MS, self._beat)

    def _beat(self):
        if not self.on:
            return
        t = time.perf_counter()
        late = t - self._expect if self._expect else 0.0
        if late > TK_GAP_S:
            a, b = self._expect - self.t0, t - self.t0
            covered = 0.0                           # 這段時間裡 Python 回呼佔掉的（最外層）
            for s, d, depth, _ in self.events:
                if depth == 0 and s < b and s + d > a:
                    covered += min(b, s + d) - max(a, s)
            small = [(s, d, f) for s, d, f in self.small if s < b and s + d > a]
            small_t = sum(min(b, s + d) - max(a, s) for s, d, _f in small)
            free = late - covered - small_t
            if small_t > TK_GAP_S:                  # v0.70：很多個小回呼加起來卡住（以前被算成「Tk 自己忙」）
                self.gaps.append((a, small_t, "很多個小回呼（" + _top_small(small) + "）"))
            if free > TK_GAP_S:
                before = [n for s, d, depth, n in self.events if s + d <= a + 0.05][-2:]
                self.gaps.append((a, free, "Tk 自己忙（排版、重畫），前面是：" + ("、".join(before) or "—")))
        self._expect = t + BEAT_MS / 1000
        try:
            self.root.after(BEAT_MS, self._beat)
        except tkinter.TclError:
            self.on = False

    # ------------------------------------------------------------------ 結束、寫檔
    def finish(self):
        global _CUR
        if self.finished:
            return
        self.finished = True
        self.on = False
        if getattr(tkinter.CallWrapper.__call__, "_startup_trace", False):
            tkinter.CallWrapper.__call__ = self._orig
        if _CUR is self:
            _CUR = None
        if self.path:
            text = self.text()
            threading.Thread(target=self._write, args=(text,), daemon=True).start()

    def flush(self):
        """v0.81：軟體關掉時還沒記滿（開不到 20 秒就關）→ 馬上寫檔（不開執行緒，程式要結束了）。"""
        global _CUR
        if self.finished:
            return False
        self.finished = True
        self.on = False
        if getattr(tkinter.CallWrapper.__call__, "_startup_trace", False):
            tkinter.CallWrapper.__call__ = self._orig
        if _CUR is self:
            _CUR = None
        if self.path:
            self._write(self.text())
        return True

    def worst(self):
        """前 20 秒最長卡住的一段：(秒, 說明)；沒有 → (0, "")。"""
        cands = [(d, n) for s, d, depth, n in self.events if depth == 0]
        cands += [(d, why) for s, d, why in self.gaps]
        return max(cands, default=(0.0, ""))

    def text(self):
        from .. import __version__
        lines = [f"{HEAD}{time.strftime('%Y-%m-%d %H:%M:%S')}　v{__version__}"]
        if self.t_process is not None:
            lines.append(f"  程式開始 → 開始記錄：{(self.t0 - self.t_process) * 1000:.0f} ms")
        for name, s, d in self.phases:
            lines.append(f"  [{s * 1000:7.0f} ms] {name}：{d * 1000:.0f} ms")
        w, why = self.worst()
        lines.append(f"  前 {SECONDS:.0f} 秒最長卡住：{w * 1000:.0f} ms" + (f"（{why}）" if why else ""))
        rows = [(s, f"{d * 1000:6.0f} ms  {'  ' * depth}{n}") for s, d, depth, n in self.events]
        rows += [(s, f"{d * 1000:6.0f} ms  {why}") for s, d, why in self.gaps]
        rows += [(s, (f"{dt * 1000:6.0f} ms  " if dt is not None else "          ") + t) for s, t, dt in self.notes]
        if rows:
            lines.append("  經過時間　花了多久　在做什麼（超過 60 ms 的）")
            lines += [f"  {s:6.2f} s {t}" for s, t in sorted(rows)]
        return "\n".join(lines) + "\n\n"

    def _write(self, text):
        try:
            if os.path.isfile(self.path) and os.path.getsize(self.path) > MAX_BYTES:
                os.replace(self.path, self.path + ".1")
            with open(self.path, "a", encoding="utf-8") as f:
                f.write(text)
        except OSError:
            pass


def start(root, path=None, t_process=None):
    """開始記錄（已經在記錄就回傳原本那一個）。"""
    if _CUR is not None and not _CUR.finished:
        return _CUR
    return StartupTrace(root, path, t_process=t_process)


def last_summary(path):
    """startup.log 最後一次開軟體的摘要（給收更新的流暢度報告）：[行…]；沒有紀錄 → []。"""
    import re
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            text = f.read()
    except OSError:
        return []
    i = text.rfind(HEAD)
    if i < 0:
        return []
    block = text[i:].strip().splitlines()
    keep = [block[0].replace(HEAD, "最近一次開軟體 ")]
    m = re.search(r"(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})", block[0])       # v0.81：舊的紀錄說清楚（不是這一版的）
    if m:
        import time as _t
        try:
            days = (_t.time() - _t.mktime(_t.strptime(m.group(1), "%Y-%m-%d %H:%M:%S"))) / 86400
        except (ValueError, OverflowError):
            days = 0
        if days >= 2:
            keep[0] += f"　⚠ 這是 {days:.0f} 天前的紀錄（之後開軟體都沒有記到），不能代表現在的版本"
    # v0.112：每一行都看得出是哪一次開軟體（收更新視窗只貼最後幾行時，標題那一行常被切掉，會被當成收更新當下量的）
    v_ = re.search(r"v[\d.]+", block[0])
    tag = f"　〔{m.group(1)[5:16] if m else '?'} 你平常開軟體時記的，{v_.group(0) if v_ else 'v?'}；不是這次收更新量的〕"
    keep += [ln.strip() + (tag if "最長卡住" in ln else "") for ln in block[1:]
             if re.match(r"\s*\[\s*\d+ ms\]", ln) or "最長卡住" in ln]
    rows = []
    for ln in block:
        m = re.match(r"\s*([\d.]+) s\s+(\d+) ms  (.*)$", ln)
        if m:
            rows.append((int(m.group(2)), f"{m.group(1)} s　{m.group(2)} ms　{m.group(3).strip()}"))
    if rows:
        keep.append("最慢的幾件事（那一次開軟體）：")
        keep += ["  " + t for _, t in sorted(rows, key=lambda r: -r[0])[:5]]
    return keep
