"""✱ AI 連線（介面這一端）：開關、權限、同意視窗、狀態列的「■ 停止 AI」、每個工具實際做的事、接上 Claude Desktop。

權限（定案）：
‧ 擁有者的電腦（發佈私鑰對得上；發佈也只有這台能做）：可以看、可以操作，也能讀雲端測試結果、收到的審查建議、診斷紀錄。
‧ 其他人的電腦：只能看（畫面、自己的參數、結果和資料），用來回答問題、給建議；不能改任何東西。

連線的執行緒不碰 Tk：要看畫面、改參數的部分用 app.post(("call", …)) 送回主執行緒做，做完再回覆 AI。
"""
from __future__ import annotations

import base64
import io
import json
import os
import sys
import threading
import time

import tkinter as tk
from tkinter import messagebox, ttk

from ..ai import link, spec
from ..ai.clients import add_to_desktop, claude_code_command, desktop_config_paths, desktop_snippet
from ..core import settings as S
from . import theme as T
from .widgets import ScrollFrame, WrapRow, fit_label, fit_window

MAX_SHOT_W = 1600            # 截圖最寬 1600 px（太大 AI 也看不清楚，傳得又慢）
MAX_TEXT = 8000


def _cut(t, n=MAX_TEXT):
    t = str(t or "")
    return t if len(t) <= n else t[:n] + f"\n…（後面還有 {len(t) - n} 字）"


def _png_b64(img):
    """PIL 影像 → base64 PNG（太寬先縮小）。在連線的執行緒裡做，不佔畫面。"""
    if img.width > MAX_SHOT_W:
        img = img.resize((MAX_SHOT_W, max(1, round(img.height * MAX_SHOT_W / img.width))))
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii")


class Stopped(Exception):
    pass


# ============================================================================================== 開關、權限
class AILink:
    def __init__(self, app):
        self.app = app
        self.owner = spec.is_owner()
        self.level = spec.OFF
        self.server = None
        self.active = None                    # 正在做的工具（狀態列顯示）
        self.n_calls = 0
        self.history = []                     # 這次開軟體以來 AI 做過的動作（設定裡列出來）
        self._log_lock = threading.Lock()
        self._ask = None                      # 「每次先問我」正在問的視窗
        self.lab = self.stop_btn = None

    # ---------------------------------------------------------------- 開、關
    def restore(self):
        """開軟體時：之前勾了「下次自動打開」（而且同意過）才自動打開。
        「可以修改（不用問）」不會延續到下一次：重開後變成「每次先問我」。"""
        st = self.app.state
        lv = st.get("ai_level")
        if st.get("ai_autostart") and st.get("ai_consent") and lv in (spec.READ, spec.ASK, spec.OPERATE):
            self.set_level(spec.ASK if lv == spec.OPERATE else lv, ask=False, quiet=True)

    def set_level(self, level, ask=True, parent=None, quiet=False):
        """改權限。從關閉打開、還沒同意過 → 先問（同意視窗）。回傳有沒有改成功。"""
        level = spec.cap(level, self.owner)
        if level == self.level:
            self._sync_ui()
            return True
        if level != spec.OFF and ask and not self.app.state.get("ai_consent"):
            dlg = AIConsentDialog(self.app, level, parent)
            dlg.grab_set()
            dlg.wait_window()
            if not dlg.result:
                return False
            level = spec.cap(dlg.result, self.owner)
        old, self.level = self.level, level
        try:
            if level == spec.OFF:
                if self.server is not None:
                    self.server.stop()
                    self.server = None
            elif self.server is None:
                self.server = link.Server(self.handle, level, list_tools=self.list_tools).start()
            else:
                self.server.set_level(level)
        except OSError as e:
            self.level = spec.OFF
            self.server = None
            self.app.status(f"AI 連線打不開：{e}", "error")
            self._sync_ui()
            return False
        self.app.state["ai_level"] = level             # 下次開軟體（有勾自動打開時）用這個；關掉了就不會自動打開
        self.app.save_state_soon()
        self._log_line(f"權限：{spec.LEVEL_TEXT[old]} → {spec.LEVEL_TEXT[level]}")
        self._sync_ui()
        if not quiet:
            self.app.status("✱ AI 連線已關閉" if level == spec.OFF else
                            f"✱ AI 連線已打開：{spec.LEVEL_TEXT[level]}（狀態列按「■ 停止 AI」馬上關掉）", "ok")
        return True

    def stop(self):
        """狀態列的「■ 停止 AI」：馬上關掉（下次開軟體也不會自動打開）。"""
        self.set_level(spec.OFF)

    def close(self):
        if self.server is not None:
            self.server.stop()
            self.server = None

    # ---------------------------------------------------------------- 狀態列
    def _sync_ui(self):
        sb = getattr(self.app, "status_bar", None)
        if sb is None:
            return
        if self.lab is None:
            self.lab = tk.Label(sb, text="", bg=T.BG, fg=T.MUTED, font=T.font(9), cursor="hand2")
            self.lab.bind("<Button-1>", lambda e: self.app.open_settings("AI 連線"))
            self.lab._tip_text = "AI 連線：按一下打開設定（權限、操作紀錄、接上 Claude Desktop）"
            self.stop_btn = ttk.Button(sb, text="■ 停止 AI", style="Neutral.Small.TButton", command=self.stop)
        if self.level == spec.OFF:
            self.lab.pack_forget()
            self.stop_btn.pack_forget()
            return
        if self.active:
            verb = "操作" if self.active["level"] == spec.OPERATE else "看"
            self.lab.configure(text=f"✱ AI 正在{verb}：{self.active['title']}", fg=T.accent("AFM")["text"])
        else:
            self.lab.configure(text=f"✱ AI：{spec.LEVEL_SHORT[self.level]}", fg=T.MUTED)
        if not self.stop_btn.winfo_ismapped():
            self.stop_btn.pack(side="right", padx=(6, 0))
            self.lab.pack(side="right", padx=(6, 0))

    def _busy(self, t):
        self.active = t
        self._sync_ui()

    # ---------------------------------------------------------------- 紀錄
    def _log_line(self, text):
        with self._log_lock:
            try:
                with open(S.log_dir() / "ai.log", "a", encoding="utf-8") as f:
                    f.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {text}\n")
            except OSError:
                pass

    def _log(self, tool, args, outcome, t0):
        a = json.dumps(args, ensure_ascii=False)
        if len(a) > 300:
            a = a[:300] + "…"
        self._log_line(f"{spec.LEVEL_TEXT.get(self.level, '')}　{tool} {a} → {outcome}（{(time.time() - t0) * 1000:.0f} ms）")
        t = spec.BY_NAME.get(tool)
        self.history.append((time.strftime("%H:%M:%S"), t["title"] if t else tool, outcome))
        del self.history[:-60]

    # ---------------------------------------------------------------- 收到 AI 的要求（連線的執行緒）
    def deny_text(self, t):
        if spec.owner_only(t) and not self.owner:
            return "這台不是擁有者的電腦：AI 只能看、給建議，不能操作或修改 Magic Tool。"
        if self.level == spec.OFF:
            return "AI 連線已經關閉（使用者可以在 Magic Tool 的 ⚙ 設定 → AI 連線 打開）。"
        return (f"這個動作需要「可以修改」，目前是「{spec.LEVEL_TEXT[self.level]}」。"
                "請使用者在 Magic Tool 的 ⚙ 設定 → AI 連線 改成「可以修改（每次先問我）」或「可以修改（不用問）」。")

    def list_tools(self):
        """Yeep Hub 問的工具清單（v0.75.0）：現在的權限能用的（Yeep Hub 那邊再只留只能看的）。"""
        return [t for t in spec.mcp_tools(self.owner) if spec.allowed(t["name"], self.level, self.owner)]

    def handle(self, tool, args):
        t = spec.BY_NAME.get(tool)
        if t is None:
            raise ValueError(f"沒有這個工具：{tool}")
        if not spec.allowed(tool, self.level, self.owner):
            self._log(tool, args, "拒絕（權限不夠）", time.time())
            raise PermissionError(self.deny_text(t))
        args = args if isinstance(args, dict) else {}
        t0 = time.time()
        if t["level"] == spec.OPERATE and self.level == spec.ASK and not self.confirm(t, args):
            self._log(tool, args, "使用者拒絕", t0)
            raise PermissionError("使用者在 Magic Tool 按了「拒絕」（或太久沒有回答）：這個修改沒有做。"
                                  "請不要重試同一個修改，先問使用者想怎麼做。")
        self.n_calls += 1
        self.app.post(("call", lambda: self._busy(t)))
        try:
            res = getattr(self, "t_" + tool)(args)
            self._log(tool, args, "完成", t0)
            return res
        except Exception as e:
            self._log(tool, args, f"錯誤：{e}", t0)
            raise
        finally:
            self.app.post(("call", lambda: self._busy(None)))

    # ---------------------------------------------------------------- 每次先問我
    ASK_TIMEOUT = 120.0

    def describe(self, t, args):
        """要問使用者的那一句：AI 想做什麼（改參數會寫從多少改成多少）。在主執行緒呼叫。"""
        name = t["name"]
        if name == "set_params":
            key, p = self._page()
            pan = p.panel() if p is not None and hasattr(p, "panel") and getattr(p, "current", None) else None
            lines = []
            for k, v in (args.get("params") or {}).items():
                q = pan.defs.get(k) if pan is not None else None
                if q is None and pan is not None:
                    q = next((pan.defs[x] for x in pan.defs if pan.defs[x].label == k), None)
                old = pan.vars[q.key].get() if q is not None else "?"
                lines.append(f"‧ {q.label if q is not None else k}：{old or '（空白）'} → {v if v != '' else '（空白）'}")
            return f"改「{key}」的參數：\n" + "\n".join(lines[:12])
        if name == "switch_page":
            return f"切換到「{args.get('page')}」頁"
        if name == "select_analysis":
            return f"換成分析「{args.get('name')}」"
        if name == "select_files":
            names = "全部" if args.get("all") else "、".join(str(x) for x in (args.get("names") or [])[:8])
            return f"選資料檔：{names}"
        if name == "afm_measure":
            parts = [f"量法改成 {args['mode']}" if args.get("mode") else "", f"線改成 {args['line_um']} µm" if args.get("line_um") else ""]
            return "AFM：" + "，".join(x for x in parts if x)
        if name == "export_result":
            return "匯出目前的結果到輸出資料夾（圖、表格、方法.txt）"
        if name == "flake_photo_action":
            act = {"select": "選這張照片", "auto_align": "⊛ 自動對位這張", "next_candidate": "切到下一個可能",
                   "refine": "◎ 用所有 marker 精修", "zoom_photo": "畫面縮放到這張", "zoom_all": "看全部"}
            ph = args.get("photo")
            return f"Flake：{act.get(args.get('action'), args.get('action'))}" + (f"（照片 {ph}）" if ph not in (None, "") else "")
        if name == "add_note":
            from . import analysis_notes as AN
            ctx = AN.context(self.app)
            text = str(args.get("text") or "").strip()
            if len(text) > 600:
                text = text[:600] + "…"
            fig = "，附上目前的圖" if args.get("attach_figure") else ""
            return f"寫一筆「✱ AI」筆記到「{AN.book_title(ctx)}」的分析筆記{fig}：\n\n{text}"
        return t["title"]

    def confirm(self, t, args):
        """「每次先問我」：跳視窗問使用者，等他按（最多 2 分鐘，沒回答 = 拒絕）。在連線的執行緒呼叫。"""
        ev, box = threading.Event(), {"ok": False}

        def done(ok):
            box["ok"] = bool(ok)
            ev.set()

        def show():
            try:
                desc = self.describe(t, args)
            except Exception:
                desc = t["title"]
            self._ask = AIAskDialog(self.app, t["title"], desc, done)
        self.app.post(("call", show))
        if not ev.wait(self.ASK_TIMEOUT):
            self.app.post(("call", self._close_ask))
            return False
        return box["ok"] and self.level in (spec.ASK, spec.OPERATE)

    def _close_ask(self):
        d, self._ask = self._ask, None
        if d is not None:
            try:
                d.answer(False)
            except tk.TclError:
                pass

    def main(self, fn, timeout=30.0, need=spec.READ):
        """在主執行緒做 fn（碰 Tk 的都要這樣），等它做完回傳結果。中途按了停止 → Stopped。"""
        if self.app.dead:
            raise RuntimeError("Magic Tool 已經關掉了")
        ev, box = threading.Event(), {}

        def call():
            try:
                if spec.RANK.get(self.level, 0) < spec.RANK[need]:
                    raise Stopped("使用者按了「■ 停止 AI」或改了權限")
                box["v"] = fn()
            except BaseException as e:            # noqa: B036（送回連線的執行緒再丟出）
                box["e"] = e
            finally:
                ev.set()
        self.app.post(("call", call))
        if not ev.wait(timeout):
            raise TimeoutError("Magic Tool 太久沒有回應（可能有對話框開著、或正在忙）")
        if "e" in box:
            raise box["e"]
        return box.get("v")

    def wait(self, pred, timeout=120.0, step=0.15):
        end = time.time() + timeout
        while time.time() < end:
            if self.main(pred):
                return True
            time.sleep(step)
        return False

    # ============================================================================================ 工具：看
    def _page(self):
        key = self.app.state.get("instrument")
        return key, self.app.pages.get(key)

    def _inst_page(self, need_files=False):
        key, p = self._page()
        if p is None or not hasattr(p, "analyses") or not hasattr(p, "inst"):
            raise ValueError(f"現在在「{key}」頁，不是量測分析頁（PPMS、SQUID、Raman、Etching）；先用 switch_page")
        if need_files and p.inst.source != "files":
            raise ValueError("這一頁沒有資料檔（蝕刻紀錄是表格）")
        return p

    def _params(self, p):
        pan = p.panel()
        out = {}
        for k, q in pan.defs.items():
            v = pan.vars[k].get()
            e = {"label": q.label, "value": bool(v) if q.kind == "bool" else v, "kind": q.kind,
                 "default": q.to_text(q.default)}
            if q.kind == "choice":
                e["choices"] = list(q.choices)
            elif q.kind == "column":
                w = pan.widgets[k]
                e["choices"] = list(w.tk.splitlist(w.cget("values")))
            if k in pan.adv_keys:
                e["advanced"] = True
            if q.tip:
                e["help"] = q.tip
            out[k] = e
        return out

    def _inst_state(self, p):
        a = p.current
        d = {"instrument": p.key, "analysis": a.name if a else None, "analyses": [x.name for x in p.analyses],
             "busy": p.busy is not None}
        if a is not None:
            d["analysis_help"] = a.help
            d["params"] = self._params(p)
        if p.inst.source == "files":
            sel = set(p.data.selected_paths())
            d["folder"] = p.data.folder
            d["n_files"] = len(p.data.files)
            d["files"] = [{"name": f["name"], "kind": f.get("kind", ""), "selected": f["path"] in sel}
                          for f in p.data.files[:300]]
        else:
            df = getattr(p.data, "df", None)
            d["records"] = 0 if df is None else int(len(df))
            d["records_source"] = p.data.source_var.get()
        d["result_text"] = _cut(p.right.text.get("1.0", "end").strip())
        d["templates"] = [t["name"] for t in p.templates()]
        return d

    def _afm_state(self, pg):
        from .afm_page import MODE_TEXT
        d = {"instrument": "AFM", "folder": pg.folder, "files": [f["name"] for f in pg.files[:300]]}
        if pg.img is not None:
            d.update(file=os.path.basename(str(pg.img.path)), channel=pg.img.channel,
                     size_um=[round(pg.img.xreal, 4), round(pg.img.yreal, 4)], unit=pg.img.unit,
                     pixels=list(pg.z.shape[::-1]) if pg.z is not None else None)
        d["mode"] = MODE_TEXT.get(pg.meas_var.get(), pg.meas_var.get())
        d["calibration"] = pg.log_lab.cget("text")
        d["result"] = "\n".join(x for x in (pg.res_big.cget("text"), pg.res_small.cget("text"),
                                             pg.res_warn.cget("text")) if x)
        if pg.line is not None and pg.img is not None:
            (c0, r0), (c1, r1) = pg.line
            d["line_um"] = [[round(c0 * pg.img.dx, 4), round(r0 * pg.img.dy, 4)],
                            [round(c1 * pg.img.dx, 4), round(r1 * pg.img.dy, 4)]]
        return d

    def _state(self):
        from .. import __version__
        key, p = self._page()
        d = {"magic_tool": __version__, "access": spec.LEVEL_TEXT[self.level], "owner_computer": self.owner,
             "page": key, "pages": list(self.app.keys()), "status_bar": self.app.status_var.get()}
        if p is not None and hasattr(p, "analyses") and hasattr(p, "inst"):
            d.update(self._inst_state(p))
        elif key == "AFM" and p is not None:
            d.update(self._afm_state(p))
        else:
            d["note"] = "這一頁（樣品、Flake 定位）目前只提供截圖：用 screenshot 看畫面"
        return d

    def t_get_state(self, args):
        return self.main(self._state)

    def _figure(self):
        key, p = self._page()
        fig = getattr(getattr(p, "right", None), "fig", None) or getattr(p, "fig", None)
        return fig

    def _fig_png(self):
        fig = self._figure()
        if fig is None:
            raise ValueError("這一頁沒有圖（用 target=\"window\" 截整個視窗）")
        w_in = max(float(fig.get_figwidth()), 1.0)
        buf = io.BytesIO()
        fig.savefig(buf, format="png", dpi=min(110.0, MAX_SHOT_W / w_in), facecolor=fig.get_facecolor())
        return base64.b64encode(buf.getvalue()).decode("ascii")

    def _grab(self):
        """拍主視窗。清單前面的小圖（沒打開的檔案的內容）一律塗掉才交出去；塗不掉就不給（v0.114）。"""
        from .list_thumbs import cover
        im, origin, scale = self._grab_raw()
        return cover(self.app, im, origin, scale)

    def _grab_raw(self):
        """→ (圖, 圖的左上角在螢幕上的位置, 圖的 pixel ÷ 螢幕的 pixel)"""
        root = self.app.root
        if str(root.state()) == "iconic":
            raise RuntimeError("Magic Tool 縮到工作列了，看不到畫面")
        root.update_idletasks()
        if sys.platform.startswith("win"):
            try:
                im = grab_windows(root)                   # 視窗被別的程式擋住也拍得到（不用跳到最上面）
                return im, im.info["origin"], 1.0
            except Exception:
                pass
        from PIL import ImageGrab
        x, y, w, h = root.winfo_rootx(), root.winfo_rooty(), root.winfo_width(), root.winfo_height()
        try:
            root.attributes("-topmost", True)            # 被擋住會拍到別的視窗：拍的那一下放到最上面
            from .tkpump import pump_events
            pump_events(root, 0.3)
            im = ImageGrab.grab(bbox=(x, y, x + w, y + h)).convert("RGB")
            return im, (x, y), im.width / max(w, 1)
        finally:
            try:
                root.attributes("-topmost", False)
            except tk.TclError:
                pass

    def t_screenshot(self, args):
        target = str(args.get("target") or "window")
        key, _ = self._page()
        if target == "figure":
            return {"text": f"「{key}」頁的圖", "images": [{"data": self.main(self._fig_png), "mimeType": "image/png"}]}
        try:
            img = self.main(self._grab)
            return {"text": f"Magic Tool 的視窗（{key} 頁，{img.width}×{img.height}）",
                    "images": [{"data": _png_b64(img), "mimeType": "image/png"}]}
        except Stopped:
            raise
        except Exception as e:
            try:
                data = self.main(self._fig_png)
            except Exception:
                raise RuntimeError(f"截不到視窗：{e}") from None
            return {"text": f"截不到整個視窗（{e}），先給「{key}」頁的圖", "images": [{"data": data, "mimeType": "image/png"}]}

    def t_list_analyses(self, args):
        from ..core.registry import ANALYSES
        want = str(args.get("page") or "").strip().lower()
        out = {}
        for inst, lst in ANALYSES.items():
            if want and inst.lower() != want:
                continue
            out[inst] = [{"name": a.name, "group": a.group, "help": a.help,
                          "params": [{"key": q.key, "label": q.label, "kind": q.kind, "default": q.to_text(q.default),
                                      **({"choices": list(q.choices)} if q.kind == "choice" else {}),
                                      **({"help": q.tip} if q.tip else {}),
                                      **({"advanced": True} if getattr(q, "adv", False) else {})}
                                     for q in a.params]} for a in lst]
        return out

    def t_get_data(self, args):
        n = max(5, min(300, int(args.get("max_rows") or 40)))

        def pick():
            p = self._inst_page()
            if p.inst.source == "files":
                paths = p.data.selected_paths()
                if not paths:
                    raise ValueError("還沒有選資料檔（請使用者在中間的清單選，或有權限時用 select_files）")
                return p.key, paths[:5], None
            df = getattr(p.data, "df", None)
            if df is None:
                raise ValueError("還沒有蝕刻紀錄")
            return p.key, [], df.copy()
        key, paths, df = self.main(pick)
        out = []
        if df is not None:
            out.append(_summarize("蝕刻紀錄", df, n))
        from ..readers import load
        for path in paths:                                  # 讀檔在連線的執行緒（大檔不會卡住畫面）
            try:
                ds = load(path)
                out.append(_summarize(os.path.basename(path), ds.df, n, getattr(ds, "notes", None)))
            except Exception as e:
                out.append({"file": os.path.basename(path), "error": f"讀不了：{e}"})
        return {"page": key, "data": out}

    # ============================================================================================ 工具：操作（擁有者）
    def t_switch_page(self, args):
        want = str(args.get("page") or "").strip()

        def go():
            key = next((k for k in self.app.keys() if k.lower() == want.lower()), None)
            if key is None:
                raise ValueError(f"沒有「{want}」頁；可以用：{', '.join(self.app.keys())}")
            self.app.segment.select(key)
            return self._state()
        return self.main(go, need=spec.OPERATE)

    def t_select_analysis(self, args):
        want = str(args.get("name") or "").strip()

        def go():
            p = self._inst_page()
            names = [a.name for a in p.analyses]
            name = next((x for x in names if x == want), None) or \
                next((x for x in names if x.lower() == want.lower()), None)
            if name is None:
                hits = [x for x in names if want and want.lower() in x.lower()]
                if len(hits) != 1:
                    raise ValueError(f"找不到分析「{want}」；這一頁有：{'、'.join(names)}")
                name = hits[0]
            p.features.select(name)
            return {"analysis": name, "params": self._params(p)}
        return self.main(go, need=spec.OPERATE)

    def t_set_params(self, args):
        params = args.get("params")
        if not isinstance(params, dict) or not params:
            raise ValueError("params 要是 {參數 key: 文字}，例如 {\"T_range\": \"2, 12\"}")

        def go():
            p = self._inst_page()
            pan = p.panel()
            texts, unknown, bad = {}, [], {}
            for k, v in params.items():
                q = pan.defs.get(k) or next((pan.defs[x] for x in pan.defs if pan.defs[x].label == k), None)
                if q is None:
                    unknown.append(k)
                    continue
                if q.kind == "bool":
                    v = v if isinstance(v, bool) else str(v).strip().lower() in ("1", "true", "yes", "是", "on")
                elif q.kind == "choice":
                    v = str(v)
                    if v not in q.choices:
                        bad[q.key] = f"要是其中一個：{'、'.join(q.choices)}"
                        continue
                else:
                    v = "" if v is None else (", ".join(str(x) for x in v) if isinstance(v, (list, tuple)) else str(v))
                texts[q.key] = v
            before = pan.texts()
            if texts:
                pan.set_texts(texts)
            after = pan.texts()
            for k in texts:
                q = pan.defs[k]
                try:
                    q.parse(pan.vars[k].get())
                except ValueError as e:
                    bad[k] = str(e) or "格式不對"
            changed = {pan.defs[k].label: {"from": before[k], "to": after[k]} for k in after if before[k] != after[k]}
            if not changed and not unknown and not bad:
                note = "參數本來就是這樣"
            else:
                note = "使用者可以按 Ctrl+Z 退回" + ("；自動重畫開著，圖會自己更新" if p.auto_var.get() else
                                                   "；用 run_analysis 看新的結果")
            return {"changed": changed, "invalid": bad, "unknown": unknown, "note": note}
        return self.main(go, need=spec.OPERATE)

    def t_select_files(self, args):
        names = args.get("names") or []
        every = bool(args.get("all"))

        def go():
            p = self._inst_page(need_files=True)
            tree = p.data.tree
            kids = list(tree.get_children())
            by = {tree.set(i, "name"): i for i in kids}
            if every:
                ids, missing = kids, []
            else:
                ids = [by[n] for n in names if n in by]
                missing = [n for n in names if n not in by]
            if not ids:
                raise ValueError("沒有選到檔案" + (f"（找不到：{'、'.join(missing[:10])}）" if missing else ""))
            tree.selection_set(ids)
            tree.see(ids[0])
            return {"selected": [tree.set(i, "name") for i in ids][:300], "not_found": missing}
        return self.main(go, need=spec.OPERATE)

    def t_run_analysis(self, args):
        fig = args.get("include_figure", True) is not False

        def start():
            p = self._inst_page()
            if p.inst.source == "files" and not p.data.selected_paths():
                raise ValueError("還沒有選資料檔（先用 select_files）")
            p.plot()
            return p
        p = self.main(start, need=spec.OPERATE)
        if not self.wait(lambda: p.busy is None, 300):
            raise TimeoutError("算太久了（超過 5 分鐘）；可以用 get_state 晚一點再看")

        def done():
            out = {"analysis": p.current.name if p.current else None,
                   "text": _cut(p.right.text.get("1.0", "end").strip()) or "（沒有文字結果）",
                   "status_bar": self.app.status_var.get()}
            if fig:
                out["images"] = [{"data": self._fig_png(), "mimeType": "image/png"}]
            return out
        return self.main(done)

    def t_export_result(self, args):
        def go():
            p = self._inst_page()
            if p.last is None:
                raise ValueError("還沒有結果可以匯出（先 run_analysis）")
            out = p.export()
            if not out:
                raise RuntimeError(self.app.status_var.get() or "匯出失敗")
            return {"folder": str(out), "note": "存在輸出資料夾（不會寫進原始資料夾）：圖、表格、result.json、方法.txt"}
        return self.main(go, need=spec.OPERATE)

    def t_open_demo_data(self, args):
        def go():
            self.app.open_demo()
            afm = self.app.pages.get("AFM")
            if afm is not None and hasattr(afm, "open_demo"):
                afm.open_demo()
            return {"text": "已產生範例資料（程式合成的，不是真的量測），PPMS、SQUID、Raman、Etching、AFM 都打開了"}
        return self.main(go, timeout=60, need=spec.OPERATE)

    def t_afm_measure(self, args):
        mode, line = args.get("mode"), args.get("line_um")

        def go():
            pg = self.app.pages.get("AFM")
            if pg is None or getattr(pg, "z", None) is None:
                raise ValueError("AFM 還沒有打開影像（請使用者選檔案，或用 open_demo_data）")
            if self.app.state.get("instrument") != "AFM":
                self.app.segment.select("AFM")
            if mode:
                from .afm_page import MODE_TEXT
                if mode not in MODE_TEXT:
                    raise ValueError(f"mode 要是：{'、'.join(MODE_TEXT)}")
                if pg.meas_var.get() != mode:
                    pg.meas_var.set(mode)
                    pg._meas_changed()
            if line:
                if pg.meas_var.get() != "line":
                    pg.meas_var.set("line")
                    pg._meas_changed()
                try:
                    (x0, y0), (x1, y1) = line
                except (TypeError, ValueError):
                    raise ValueError("line_um 要是 [[x0, y0], [x1, y1]]（µm）") from None
                pg.set_line(((x0 / pg.img.dx, y0 / pg.img.dy), (x1 / pg.img.dx, y1 / pg.img.dy)))
            return self._afm_state(pg)
        return self.main(go, need=spec.OPERATE)

    # ============================================================================================ 工具：Flake 照片（v0.53，背景操作）
    def _flake(self):
        pg = self.app.pages.get("Flake")
        if pg is None or not getattr(pg, "d", None):
            raise ValueError("Flake 頁還沒有打開（請使用者先切到 Flake 定位）")
        return pg

    def _flake_photos(self, pg):
        from ..layout import project as P
        from .flake_autoalign import weak_align
        photos = pg.d.get("photos", [])
        sel = {oid for k, oid in pg.gs.items if k == "photo"}
        out = []
        for i in P.mag_order(photos):
            ph = photos[i]
            res, how = P.photo_um_px(ph, photos)
            a = ph.get("auto") or {}
            out.append({"index": i, "name": ph.get("name", ""), "current": i == pg.photo_i,
                        "selected": ph.get("id") in sel, "visible": ph.get("visible", True),
                        "aligned": bool(ph.get("affine")), "um_per_px": None if res is None else round(float(res), 5),
                        "um_per_px_from": how, "method": a.get("method"), "markers": a.get("n"), "rms_um": a.get("rms"),
                        "score": a.get("score"), "ref": a.get("ref"), "unreliable": weak_align(ph)})
        try:
            status = str(pg.auto_lab.cget("text"))
        except tk.TclError:
            status = ""
        return {"photos": out, "auto_status": status, "busy": bool(pg.auto.busy)}

    def t_flake_photos(self, args):
        return self.main(lambda: self._flake_photos(self._flake()))

    def _photo_index(self, pg, ph):
        photos = pg.d.get("photos", [])
        if ph is None or ph == "":
            return pg.photo_i
        if isinstance(ph, int) or str(ph).strip().isdigit():
            i = int(ph)
            if 0 <= i < len(photos):
                return i
        i = next((k for k, p in enumerate(photos) if p.get("name") == str(ph)), None)
        if i is None:
            i = next((k for k, p in enumerate(photos) if str(ph) in p.get("name", "")), None)
        if i is None:
            raise ValueError(f"找不到照片「{ph}」（用 flake_photos 看 index / name）")
        return i

    def t_flake_photo_action(self, args):
        act = args.get("action")

        def go():
            pg = self._flake()
            if self.app.state.get("instrument") != "Flake":
                self.app.segment.select("Flake")
            i = self._photo_index(pg, args.get("photo"))
            if act == "zoom_all":
                pg.zoom_all()
                return "ok"
            if i != pg.photo_i:
                pg.pick_photo(i)
            ph = pg.photo()
            if act == "select":
                if pg.mode != "select":
                    pg.cancel_mode()
                if ph.get("visible", True) and pg.gs.photo_rec(ph["id"]):
                    pg.gs.select_photo(ph["id"])
                return "ok"
            if act == "zoom_photo":
                pg.zoom_photo()
                return "ok"
            if act == "next_candidate":
                if pg.auto.next_candidate() is None:
                    raise ValueError("沒有其他可能了（先 auto_align）")
                return "ok"
            if act == "auto_align":
                if not pg.auto_align_one():
                    raise RuntimeError(self.app.status_var.get() or "自動對位沒有開始")
                return "wait"
            if act == "refine":
                if not pg.auto_refine():
                    raise RuntimeError(self.app.status_var.get() or "精修沒有開始")
                return "wait"
            raise ValueError(f"action 要是 select / auto_align / next_candidate / refine / zoom_photo / zoom_all")
        r = self.main(go, need=spec.OPERATE)
        if r == "wait":
            self.wait(lambda: not self._flake().auto.busy, timeout=180)
        return self.main(lambda: self._flake_photos(self._flake()))

    # ============================================================================================ 工具：分析筆記
    def _note_ctx(self):
        from . import analysis_notes as AN
        ctx = AN.context(self.app)
        return ctx, AN.where(ctx)

    def t_get_notes(self, args):
        from ..core import notebook as NB
        ctx, path = self.main(self._note_ctx)
        try:
            limit = max(1, min(200, int(args.get("limit") or 30)))
        except (TypeError, ValueError):
            limit = 30
        ents = sorted(NB.load(path), key=lambda e: e.time, reverse=True)
        out = [{"time": e.time, "author": e.author, "by_ai": e.by_ai, "page": e.page, "analysis": e.analysis,
                "files": e.files[:30], "params": e.params, "figure": bool(e.figure), "text": _cut(e.text, 3000)}
               for e in ents[:limit]]
        return {"page": ctx["key"], "folder": ctx["folder"] or "（沒有資料夾：存在使用者資料夾）",
                "notes_file": os.path.basename(str(path)), "total": len(ents), "notes": out}

    def t_add_note(self, args):
        from . import analysis_notes as AN
        from ..core import notebook as NB
        text = str(args.get("text") or "").strip()
        if not text:
            raise ValueError("text 不能是空的")
        if len(text) > 4000:
            raise ValueError("text 太長（最多 4000 字）：請寫重點")

        def grab():
            ctx, path = self._note_ctx()
            rgba = AN.snapshot(ctx.get("fig")) if args.get("attach_figure") else None
            return ctx, path, rgba
        ctx, path, rgba = self.main(grab, need=spec.OPERATE)
        entry = AN.write_entry(path, AN.make_entry(ctx, text, NB.AI), AN.book_title(ctx), rgba)
        self.app.post(("call", lambda: AN.refresh_open(self.app, path)))
        return {"saved": True, "time": entry.time, "notes_file": os.path.basename(str(path)),
                "folder": ctx["folder"] or "（沒有資料夾：存在使用者資料夾）", "author": entry.author,
                "figure": entry.figure or None,
                "note": "已標成 AI 寫的；使用者可以在 Magic Tool 的「✎ 筆記」看到、刪掉"}

    # ============================================================================================ 工具：擁有者的開發資訊
    def t_get_ci_results(self, args):
        from ..ai import devinfo
        return devinfo.ci_results()

    def t_get_diagnostics(self, args):
        from ..ai import devinfo
        return devinfo.diagnostics()


def _num(v):
    """表格的一格 → JSON 放得下的值（NaN、無限大 → None；numpy 的數字 → Python 的數字）。"""
    import math
    try:
        import numpy as np
        if isinstance(v, np.generic):
            v = v.item()
    except ImportError:
        pass
    if isinstance(v, bool) or v is None:
        return v
    if isinstance(v, float):
        return float(f"{v:.6g}") if math.isfinite(v) else None
    if isinstance(v, int):
        return v
    s = str(v)
    return None if s in ("nan", "NaN", "<NA>", "NaT") else s


def _summarize(name, df, n, notes=None):
    """資料表 → 欄位、筆數、每個數字欄的最小 / 最大、平均取樣的幾列（給 AI 看資料長什麼樣子）。"""
    import numpy as np
    import pandas as pd
    d = {"file": name, "rows": int(len(df)), "columns": [str(c) for c in df.columns][:80]}
    rng = {}
    for c in list(df.columns)[:80]:
        s = df[c]
        if not pd.api.types.is_numeric_dtype(s) or pd.api.types.is_bool_dtype(s):
            continue
        v = pd.to_numeric(s, errors="coerce").to_numpy(dtype=float, na_value=np.nan)
        v = v[np.isfinite(v)]
        if v.size:
            rng[str(c)] = [_num(float(v.min())), _num(float(v.max()))]
    d["numeric_range"] = rng
    if len(df):
        idx = np.unique(np.linspace(0, len(df) - 1, min(n, len(df))).round().astype(int))
        sub = df.iloc[idx, :40]
        d["sample_rows"] = [{str(k): _num(v) for k, v in row.items()} for _, row in sub.iterrows()]
    if notes:
        d["notes"] = [str(x) for x in list(notes)[:10]]
    return d


# ============================================================================================== Windows 截圖
def grab_windows(root):
    """Windows：PrintWindow 拍 Magic Tool 的視窗（被別的視窗擋住也拍得到）。回傳 PIL 影像。"""
    import ctypes
    from ctypes import wintypes
    from PIL import Image
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
    user32.GetParent.restype = wintypes.HWND
    user32.GetParent.argtypes = [wintypes.HWND]
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.GetWindowDC.restype = wintypes.HDC
    user32.GetWindowDC.argtypes = [wintypes.HWND]
    user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
    user32.PrintWindow.restype = wintypes.BOOL
    user32.PrintWindow.argtypes = [wintypes.HWND, wintypes.HDC, wintypes.UINT]
    gdi32.CreateCompatibleDC.restype = wintypes.HDC
    gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
    gdi32.CreateCompatibleBitmap.restype = wintypes.HBITMAP
    gdi32.CreateCompatibleBitmap.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int]
    gdi32.SelectObject.restype = wintypes.HGDIOBJ
    gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
    gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
    gdi32.DeleteDC.argtypes = [wintypes.HDC]

    class BMIH(ctypes.Structure):
        _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG),
                    ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                    ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
                    ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD), ("biClrImportant", wintypes.DWORD)]
    gdi32.GetDIBits.restype = ctypes.c_int
    gdi32.GetDIBits.argtypes = [wintypes.HDC, wintypes.HBITMAP, wintypes.UINT, wintypes.UINT, ctypes.c_void_p,
                                ctypes.POINTER(BMIH), wintypes.UINT]
    hwnd = user32.GetParent(root.winfo_id()) or root.winfo_id()
    rect = wintypes.RECT()
    if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        raise OSError("GetWindowRect")
    w, h = rect.right - rect.left, rect.bottom - rect.top
    if w < 10 or h < 10:
        raise OSError("視窗太小")
    hdc = user32.GetWindowDC(hwnd)
    mdc = gdi32.CreateCompatibleDC(hdc)
    bmp = gdi32.CreateCompatibleBitmap(hdc, w, h)
    old = gdi32.SelectObject(mdc, bmp)
    try:
        if not user32.PrintWindow(hwnd, mdc, 2):            # 2 = PW_RENDERFULLCONTENT
            raise OSError("PrintWindow")
        bmi = BMIH(biSize=ctypes.sizeof(BMIH), biWidth=w, biHeight=-h, biPlanes=1, biBitCount=32, biCompression=0)
        buf = ctypes.create_string_buffer(w * h * 4)
        if gdi32.GetDIBits(mdc, bmp, 0, h, buf, ctypes.byref(bmi), 0) != h:
            raise OSError("GetDIBits")
    finally:
        gdi32.SelectObject(mdc, old)
        gdi32.DeleteObject(bmp)
        gdi32.DeleteDC(mdc)
        user32.ReleaseDC(hwnd, hdc)
    img = Image.frombuffer("RGB", (w, h), buf, "raw", "BGRX", 0, 1)
    if img.getextrema() == ((0, 0), (0, 0), (0, 0)):
        raise OSError("拍到全黑")
    img = img.copy()
    img.info["origin"] = (rect.left, rect.top)               # 這張圖的左上角在螢幕上的位置（含視窗邊框）
    return img


LEVEL_HELP = {
    spec.OFF: "AI 連不上 Magic Tool",
    spec.READ: "看畫面、參數、結果、選的資料和分析筆記，回答問題、給建議；不能改任何東西",
    spec.ASK: "AI 要修改時（改參數、繪圖、匯出、寫筆記…）先跳視窗問你，按「允許」才做",
    spec.OPERATE: "AI 直接操作，狀態列會顯示它在做什麼，改參數可以 Ctrl+Z 退回；重開軟體後會變回「每次先問我」",
}


# ============================================================================================== 每次先問我
class AIAskDialog(tk.Toplevel):
    """「可以修改（每次先問我）」：AI 要修改時跳出來問。預設按鈕是「拒絕」；關掉、按 Esc、2 分鐘沒回答 = 拒絕。"""

    def __init__(self, app, title, desc, on_answer):
        super().__init__(app.root)
        self.app, self.on_answer = app, on_answer
        self._done = False
        self.title("AI 想要修改 Magic Tool")
        self.configure(bg=T.CARD)
        self.transient(app.root)
        fit_window(self, T.px(460), T.px(260), T.px_min(360), T.px_min(200))
        bf = tk.Frame(self, bg=T.CARD, padx=14, pady=10)
        bf.pack(side="bottom", fill="x")
        self.no_btn = ttk.Button(bf, text="拒絕", style="Neutral.Ghost.TButton", command=lambda: self.answer(False))
        self.no_btn.pack(side="right")
        self.yes_btn = ttk.Button(bf, text="允許", style="Neutral.Accent.TButton", command=lambda: self.answer(True))
        self.yes_btn.pack(side="right", padx=6)
        sf = ScrollFrame(self)
        sf.pack(fill="both", expand=True, padx=14, pady=(12, 0))
        tk.Label(sf.body, text=f"✱ AI 想要：{title}", bg=T.CARD, fg=T.TEXT, font=T.font(11, "bold"),
                 anchor="w").pack(fill="x")
        self.desc = fit_label(tk.Label(sf.body, text=desc, bg=T.CARD, fg=T.TEXT, font=T.font(9), anchor="w",
                                       justify="left"), 28)
        self.desc.pack(fill="x", pady=(6, 0))
        fit_label(tk.Label(sf.body, text="按「允許」才會做；之後可以 Ctrl+Z 退回。不想每次都問：⚙ 設定 → AI 連線。",
                           bg=T.CARD, fg=T.MUTED, font=T.font(8), anchor="w", justify="left"), 28).pack(fill="x", pady=(8, 0))
        self.protocol("WM_DELETE_WINDOW", lambda: self.answer(False))
        self.bind("<Escape>", lambda e: self.answer(False))
        try:
            self.attributes("-topmost", True)              # AI 程式的視窗通常在前面：問的視窗要看得到
            self.lift()
            self.no_btn.focus_set()
            self.bell()
        except tk.TclError:
            pass

    def answer(self, ok):
        if self._done:
            return
        self._done = True
        ai = getattr(self.app, "ai", None)
        if ai is not None and ai._ask is self:
            ai._ask = None
        try:
            self.destroy()
        finally:
            self.on_answer(bool(ok))


# ============================================================================================== 同意視窗
CONSENT_TEXT = [
    ("打開以後，你在這台電腦上連接的 AI 程式（例如 Claude Desktop、Claude Code）可以：", None),
    ("‧ 看 Magic Tool 的畫面（截圖）、現在在哪一頁、分析的參數和文字結果", None),
    ("‧ 看你選的資料檔內容（欄位、數值）和資料夾裡的檔名", None),
    ("‧ 可以修改（只有擁有者的電腦）：切換頁面、改參數、選檔案、繪圖、匯出結果到輸出資料夾；"
     "選「每次先問我」時，每個修改都會先跳視窗問你。不會刪檔、不會改原始資料、不會寫進樣品紀錄或試算表，也不能發佈更新", "owner"),
    ("‧ 擁有者的電腦另外可以讀：雲端測試結果、收到的審查建議、診斷紀錄（試算表網址和金鑰會遮掉）", "owner"),
    ("‧ 這台不是擁有者的電腦：AI 只能看、回答問題、給建議，不能操作或修改任何東西", "other"),
    ("這些內容會傳給那個 AI 服務（例如 Claude 會傳到 Anthropic）。只在這台電腦上連線，每次打開都換一組新的密碼；"
     "AI 做的每件事都記在 logs\\ai.log，狀態列按「■ 停止 AI」馬上關掉；改參數可以 Ctrl+Z 退回。", None),
]


class AIConsentDialog(tk.Toplevel):
    """第一次開啟 AI 連線：說明會分享什麼、選權限、勾「我了解」才能打開。result = 選的權限（取消 → None）。"""

    def __init__(self, app, level=spec.READ, parent=None):
        super().__init__(parent or app.root)
        self.app = app
        ai = getattr(app, "ai", None)
        owner = ai.owner if ai is not None else spec.is_owner()
        self.result = None
        self.title("讓 AI 連進 Magic Tool？")
        self.configure(bg=T.CARD)
        self.transient(parent or app.root)
        fit_window(self, T.px(620), T.px(560), T.px_min(460), T.px_min(380))
        bf = tk.Frame(self, bg=T.CARD, padx=14, pady=10)
        bf.pack(side="bottom", fill="x")                    # 按鈕先排：視窗再矮也不會被擠掉
        self.ok_btn = ttk.Button(bf, text="開啟 AI 連線", style="Neutral.Accent.TButton", command=self.ok,
                                 state="disabled")
        self.ok_btn.pack(side="right")
        ttk.Button(bf, text="取消", style="Neutral.Ghost.TButton", command=self.cancel).pack(side="right", padx=6)
        sf = ScrollFrame(self)
        sf.pack(fill="both", expand=True, padx=14, pady=(12, 0))
        body = sf.body
        tk.Label(body, text="✱ 讓 AI 連進 Magic Tool？", bg=T.CARD, fg=T.TEXT, font=T.font(13, "bold"),
                 anchor="w").pack(fill="x")
        for text, who in CONSENT_TEXT:
            if (who == "owner" and not owner) or (who == "other" and owner):
                continue
            fit_label(tk.Label(body, text=text, bg=T.CARD, fg=T.TEXT, font=T.font(9), anchor="w", justify="left"),
                      28).pack(fill="x", pady=(6, 0))
        tk.Label(body, text="權限", bg=T.CARD, fg=T.FAINT, font=T.font(9, "bold"), anchor="w").pack(fill="x", pady=(12, 2))
        self.level = tk.StringVar(value=spec.cap(level, owner) if level != spec.OFF else spec.READ)
        row = WrapRow(body, bg=T.CARD, padx=10)
        row.pack(fill="x")
        row.add(ttk.Radiobutton(row, text="只能看（截圖、參數、結果、資料）", value=spec.READ, variable=self.level,
                                style="Neutral.TRadiobutton"))
        if owner:
            row.add(ttk.Radiobutton(row, text="可以修改（每次先問我）", value=spec.ASK, variable=self.level,
                                    style="Neutral.TRadiobutton"))
            row.add(ttk.Radiobutton(row, text="可以修改（不用問）", value=spec.OPERATE, variable=self.level,
                                    style="Neutral.TRadiobutton"))
        self.agree = tk.BooleanVar(value=False)
        self.auto = tk.BooleanVar(value=bool(app.state.get("ai_autostart", False)))
        ttk.Checkbutton(body, text="我了解：畫面、資料和結果會傳給我連接的 AI 服務", variable=self.agree,
                        style="Neutral.TCheckbutton", command=self._sync).pack(anchor="w", pady=(12, 0))
        ttk.Checkbutton(body, text="下次開軟體時自動打開（不勾：只有這次開著的時候）", variable=self.auto,
                        style="Neutral.TCheckbutton").pack(anchor="w", pady=(6, 0))
        self.protocol("WM_DELETE_WINDOW", self.cancel)
        self.bind("<Escape>", lambda e: self.cancel())

    def _sync(self):
        self.ok_btn.configure(state="normal" if self.agree.get() else "disabled")

    def ok(self):
        if not self.agree.get():
            return
        st = self.app.state
        st["ai_consent"] = True
        st["ai_autostart"] = bool(self.auto.get())
        self.result = self.level.get()
        self.app.save_state_soon()
        self.destroy()

    def cancel(self):
        self.result = None
        self.destroy()


# ============================================================================================== 設定的「AI 連線」分頁
def build_settings_tab(dlg, body):
    """⚙ 設定 → AI 連線。改權限馬上生效（第一次會先問）。"""
    app = dlg.app
    ai = app.ai
    owner = ai.owner
    box = tk.Frame(body, bg=T.CARD)
    box.grid(row=0, column=0, columnspan=3, sticky="ew")
    body.columnconfigure(0, weight=1)

    def para(text, fg=T.TEXT, size=9, pady=(6, 0), bold=False):
        lab = fit_label(tk.Label(box, text=text, bg=T.CARD, fg=fg, font=T.font(size, "bold" if bold else "normal"),
                                 anchor="w", justify="left"), 20)
        lab.pack(fill="x", pady=pady)
        return lab
    para("讓 Claude 等支援 MCP 的 AI 程式（Claude Desktop、Claude Code…）連進 Magic Tool：看畫面、參數和結果，"
         "回答問題、給建議。預設關閉；AI 做的每件事都記在操作紀錄裡。", pady=(0, 0))
    para("這台是擁有者的電腦：可以讓 AI 修改，AI 也能讀雲端測試結果、收到的審查建議和診斷紀錄。"
         "發佈更新還是只有你按「收更新」才會發生。" if owner else
         "這台的 AI 只能看、回答問題、給建議，不能操作或修改任何東西（只有擁有者的電腦可以）。",
         fg=T.MUTED)
    para("權限", fg=T.FAINT, bold=True, pady=(12, 2))
    var = tk.StringVar(value=ai.level)
    dlg.ai_level_var = var
    choices = spec.levels_for(owner)

    def pick():
        if not ai.set_level(var.get(), parent=dlg):
            var.set(ai.level)
        show()
    for lv in choices:
        ttk.Radiobutton(box, text=spec.LEVEL_TEXT[lv], value=lv, variable=var, style="Neutral.TRadiobutton",
                        command=pick).pack(anchor="w", pady=(4, 0))
        lab = fit_label(tk.Label(box, text=LEVEL_HELP[lv], bg=T.CARD, fg=T.MUTED, font=T.font(8), anchor="w",
                                 justify="left"), 40)
        lab.pack(fill="x", padx=(T.px(24), 0))
    status = para("", fg=T.TEXT, pady=(10, 0))

    def show():
        var.set(ai.level)
        if ai.level == spec.OFF:
            status.configure(text="狀態：關閉")
        else:
            status.configure(text=f"狀態：已打開（{spec.LEVEL_TEXT[ai.level]}），這次開軟體後 AI 做了 {ai.n_calls} 件事")
        hist.configure(text="\n".join(f"{t}　{what}：{res}" for t, what, res in ai.history[-8:][::-1]) or "（還沒有）")
    auto = tk.BooleanVar(value=bool(app.state.get("ai_autostart", False)))
    dlg.ai_auto_var = auto

    def set_auto():
        app.state["ai_autostart"] = bool(auto.get())
        if auto.get() and ai.level != spec.OFF:
            app.state["ai_level"] = ai.level
        app.save_state_soon()
    ttk.Checkbutton(box, text="下次開軟體時自動打開（不勾：只有這次開著的時候）", variable=auto,
                    style="Neutral.TCheckbutton", command=set_auto).pack(anchor="w", pady=(6, 0))
    para("AI 做過的動作（這次開軟體以來，最新的在上面）", fg=T.FAINT, bold=True, pady=(12, 2))
    hist = fit_label(tk.Label(box, text="", bg=T.SUBTLE, fg=T.TEXT, font=T.font(8), anchor="w", justify="left",
                              padx=8, pady=6), 20)
    hist.pack(fill="x")
    dlg.ai_hist = hist
    show()
    ops = WrapRow(box, bg=T.CARD, padx=6)
    ops.pack(fill="x", pady=(8, 0))
    b = ops.add(ttk.Button(ops, text="≋ AI 操作紀錄", style="Neutral.Small.TButton",
                           command=lambda: _open_log(app)), padx=0)
    b._tip_text = "打開 logs\\ai.log：AI 什麼時候做了什麼（看了哪一頁、改了哪個參數）"

    para("接上 Claude Desktop", fg=T.FAINT, bold=True, pady=(14, 2))
    para("按「＋ 加到 Claude Desktop」，再把 Claude Desktop 完全關掉重開；對話框的工具（＋ 或 ⌁）裡會出現 magic-tool。"
         "Magic Tool 要開著、這裡的權限要打開，AI 才連得上。")
    r2 = WrapRow(box, bg=T.CARD, padx=6)
    r2.pack(fill="x", pady=(6, 0))
    b1 = r2.add(ttk.Button(r2, text="＋ 加到 Claude Desktop", style="Neutral.Small.TButton",
                           command=lambda: _add_desktop(dlg)), padx=0)
    b1._tip_text = "把 magic-tool 寫進 Claude Desktop 的設定檔（原本的設定都留著，會先備份）"
    b2 = r2.add(ttk.Button(r2, text="☰ 複製設定（JSON）", style="Neutral.Small.TButton",
                           command=lambda: _copy(dlg, desktop_snippet(), "已複製 Claude Desktop 的設定")))
    b2._tip_text = "複製設定，自己貼進 claude_desktop_config.json 的 mcpServers"
    para("Claude Code 或其他 AI 程式", fg=T.FAINT, bold=True, pady=(14, 2))
    para("Claude Code：在命令列貼上「☰ 複製指令」的內容。其他支援 MCP 的程式：指令是 python -m magic mcp，"
         f"環境變數 PYTHONPATH = {S.TOOL_ROOT}。")
    r3 = WrapRow(box, bg=T.CARD, padx=6)
    r3.pack(fill="x", pady=(6, 0))
    b3 = r3.add(ttk.Button(r3, text="☰ 複製 Claude Code 指令", style="Neutral.Small.TButton",
                           command=lambda: _copy(dlg, claude_code_command(), "已複製 Claude Code 的指令")), padx=0)
    b3._tip_text = "複製 claude mcp add …，貼到命令列執行一次就接上"
    dlg.ai_refresh = show
    return box


def _copy(dlg, text, msg):
    dlg.clipboard_clear()
    dlg.clipboard_append(text)
    dlg.app.status(msg, "ok")


def _open_log(app):
    p = S.log_dir() / "ai.log"
    if not p.exists():
        p.write_text("", encoding="utf-8")
    app.open_path(str(p))


def _add_desktop(dlg, ask=True, running=None):
    paths = desktop_config_paths()
    if ask:
        # Claude Desktop 開著的時候會把整份設定存回去、蓋掉剛加的（2026-12-14 Yeep Hub 就是這樣）→ 先請你結束它
        from ..yeep_core import mcpconfig as MC
        running = MC.claude_running() if running is None else running
        if running and not messagebox.askokcancel(
                "加到 Claude Desktop",
                "Claude Desktop 現在開著。它開著的時候會把設定存回去，剛加進去的會被蓋掉。\n\n請先完全結束 Claude Desktop：\n"
                + MC.quit_hint() + "\n\n結束之後按「確定」；開著的其實是 Claude Code（終端機）的話，也可以直接按「確定」。",
                parent=dlg):
            return None
    if ask and not running and not messagebox.askyesno(
            "加到 Claude Desktop",
            "會把 magic-tool 加進 Claude Desktop 的設定檔（原本的設定都留著，會先備份成 .magictool.bak）：\n\n" +
            "\n".join(str(p) for p in paths) + "\n\n要加嗎？", parent=dlg):
        return None
    ok, res = add_to_desktop(paths)
    msg = "\n".join(("✓ " if a else "✗ ") + b for a, b in res)
    if ok:
        messagebox.showinfo("加到 Claude Desktop", f"{msg}\n\n寫完也再讀了一次確認在裡面。打開 Claude Desktop 就會出現"
                            "（還開著的話先完全結束：工作列的圖示也結束）。",
                            parent=dlg)
    else:
        messagebox.showwarning("加到 Claude Desktop", msg, parent=dlg)
    return ok
