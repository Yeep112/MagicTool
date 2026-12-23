"""「▶ 一顆樣品從頭到尾」（v0.101）：同一顆合成樣品 901，從轉移、Raman、AFM、電極、蝕刻一路看到 Tc。

給第一次來的人看「資料是接在一起的」，也可以拿來示範給別人看。
在**另一個 Magic Tool 視窗**跑（`python -m magic story`），設定、紀錄、共用資料全部指到暫存資料夾（MAGIC_DATA）：
不會動到自己的樣品、資料夾、紀錄，看到一半關掉也沒關係；關掉就刪。不連網路。
每一步都是真的打開檔案、真的算，不是事先錄好的；後一步用前一步算出來的數字（AFM 的厚度 → 要蝕刻幾秒）。
"""
from __future__ import annotations

import os
import subprocess
import sys

SAMPLE = "901"
THICK = 48.5                                       # 合成樣品的 hBN 厚度（nm）：時間軸、AFM 影像、蝕刻深度是同一個數字
LOOK_KEYS = ("theme", "ui_scale", "ui_mode")       # 範例視窗的外觀照你自己的


# ---------------------------------------------------------------- 啟動（不碰 Tk）
def launch(spawn=None):
    """開範例視窗（另一個程式）。→ True / False（開不了）。"""
    from ..core.settings import TOOL_ROOT
    from ..install import pythonw_path
    try:
        (spawn or subprocess.Popen)([pythonw_path(), "-m", "magic", "story"], cwd=str(TOOL_ROOT))
        return True
    except OSError:
        return False


def main():
    """python -m magic story：先把所有會寫檔的位置指到暫存資料夾，再開軟體。"""
    import json
    from ..yeep_core import tmpfiles as TMP
    from .launcher import data_dir
    look = {}
    try:
        with open(os.path.join(data_dir(), "gui_state.json"), encoding="utf-8") as f:
            st = json.load(f)
        look = {k: st[k] for k in LOOK_KEYS if k in st}
    except (OSError, ValueError):
        pass
    d = TMP.mkdtemp("magic_story_")
    isolate(d)
    with open(os.path.join(d, "gui_state.json"), "w", encoding="utf-8") as f:
        json.dump(look, f, ensure_ascii=False)
    from ..yeep_core import netstate
    netstate.set_offline_mode(True)                # 只記在上面那個 network.json：範例不連網路
    from .launcher import main as run
    try:
        return run(None, check_updates=False, start="story")
    finally:
        TMP.remove(d)


def isolate(d):
    """這個程式之後讀寫的設定、共用資料、訊息、連線狀態都在 d 裡面。"""
    for k in ("YEEPHUB_STATUS_DIR", "YEEP_MSG_DIR"):
        os.environ.pop(k, None)                    # 沒設的話會跟著 MAGIC_DATA
    os.environ["MAGIC_DATA"] = d
    os.environ["YEEP_DATA"] = os.path.join(d, "Yeep")
    os.environ["YEEP_NETWORK"] = os.path.join(d, "network.json")
    os.environ["YEEP_QUEUES"] = os.path.join(d, "queues")
    os.environ["YEEP_TELEGRAM"] = os.path.join(d, "telegram.json")
    os.environ["MAGIC_NO_NOTIFY"] = "1"
    os.environ["MAGIC_STORY"] = "1"


# ---------------------------------------------------------------- 資料
def write_data(folder, etch_csv=None):
    """同一顆樣品的全部檔案。→ {root, sheet, dir, afm, raman, ppms, flake…}"""
    from ..testdata import afm_flake, etching_csv_v2, flake_scene, ppms_rt, raman, write_samples
    p = write_samples(folder)
    s = p["901"]
    j = os.path.join
    p["afm"] = afm_flake(j(s, "04 AFM"), h=THICK, sample=SAMPLE, date="250411")
    p["raman"] = raman(j(s, "02 After Cleaning", f"{SAMPLE}_graphene_532nm.txt"), "monolayer")
    p["ppms"] = ppms_rt(j(s, "19 Measurement", f"{SAMPLE}_RT_300K_2K.dat"))
    p["scene"] = flake_scene(j(s, "00 Design", "OM"))
    p["etch"] = etching_csv_v2(etch_csv or j(folder, "etch_rate_log.csv"), sample=SAMPLE)
    return p


# ---------------------------------------------------------------- 每一步
class Story:
    """每一步：(頁面, 標題, 進去時做什麼, 好了沒, 說明)。說明在算完之後才產生（要放真的算出來的數字）。"""

    def __init__(self, app, paths):
        self.app, self.p = app, paths
        self.thick = None
        self.flake_done = False
        self.deck_pages = None                        # 做好的簡報幾頁（還沒做：None）
        self.steps = [
            ("Samples", "一顆樣品，一條時間軸", self.samples, self.samples_ready, self.samples_text),
            ("Raman", "先確認是單層石墨烯", self.raman, self.raman_ready, self.raman_text),
            ("AFM", "量 hBN 的厚度", self.afm, lambda: self.thick is not None, self.afm_text),
            ("Flake", "畫電極", self.flake, lambda: self.flake_done, self.flake_text),
            ("Etching", "要蝕刻幾秒", self.etch, self.etch_ready, self.etch_text),
            ("PPMS", "量電阻，找 Tc", self.ppms, self.ppms_ready, self.ppms_text),
            ("Samples", "全部回到這顆樣品", self.back, self.back_ready, self.back_text),
        ]

    def page(self, key):
        return self.app.page(key)

    def analysis_ready(self, key, name):
        pg = self.page(key)
        return pg.busy is None and pg.last is not None and pg.last["analysis"].name == name

    # ---- 樣品
    def samples(self):
        from ..fab import sheet as SH
        pg = self.page("Samples")
        pg.save_cfg(rescan=False, root=self.p["root"], sheet=self.p["sheet"], user="demo")

        def work():
            rows = SH.parse_table(SH.fetch(self.p["sheet"], ""))
            lib = pg.apply_sheet(rows, self.p["sheet"])
            lib.import_all()

            def show():
                pg.use_lib(lib)
                s = pg.find(SAMPLE)
                if s is not None:
                    pg.refresh_list(select=s["key"])
                    pg.set_view("visual")
            self.app.post(("call", show))
        self.app.submit(work)

    def samples_ready(self):
        pg = self.page("Samples")
        return pg.sample is not None and pg.sample["label"] == SAMPLE and pg.record() is not None and pg.vis is not None

    def samples_text(self):
        n = len(self.page("Samples").record().get("steps", []))
        return (f"這是合成的樣品 {SAMPLE}，做過 {n} 步，都從資料夾名稱和試算表自動整理出來。\n"
                "右邊是每一步的剖面和俯視圖，按「▶ 播放」可以看它怎麼長出來的。\n"
                "接下來看同一顆樣品在其他頁的資料。")

    # ---- Raman
    def raman(self):
        pg = self.page("Raman")
        pg.data.set_folder(os.path.dirname(self.p["raman"]), select=[self.p["raman"]])
        pg.select_analysis("石墨烯 G / 2D 峰")

    def raman_ready(self):
        return self.analysis_ready("Raman", "石墨烯 G / 2D 峰")

    def raman_text(self):
        r = self.page("Raman").last["result"].tables["peaks"].iloc[0]
        return (f"選檔就自動擬合：2D 峰寬 {r['2D FWHM (cm⁻¹)']:.0f} cm⁻¹、I(2D)/I(G) = {r['I(2D)/I(G) 高度比']:.1f}，"
                "符合單層石墨烯常見的樣子。\n文字檔和 Renishaw 的 .wdf 都可以直接讀。")

    # ---- AFM
    def afm(self):
        pg = self.page("AFM")
        pg.set_folder(os.path.dirname(self.p["afm"]), select=self.p["afm"])
        self.app.root.after(700, self._afm_read)

    def _afm_read(self, tries=20):
        t, _how = self.page("AFM").thickness()
        if t is not None:
            from ..afm.io import date_text, parse_name
            from .afm_page import write_thickness
            sp = self.page("Samples")
            s = sp.find(SAMPLE)
            if s is not None:                          # 和按「寫入樣品」同一個函式
                write_thickness(sp, s, date_text(parse_name(self.p["afm"])["date"]), "hBN", abs(float(t)), self.p["afm"])
            self.thick = abs(float(t))
        elif tries > 0 and not self.app.dead:
            self.app.root.after(300, lambda: self._afm_read(tries - 1))

    def afm_text(self):
        return (f"影像自動校正、自動找台階：{self.thick:.1f} nm。\n"
                f"已經寫回 {SAMPLE} 時間軸的 AFM 那一步（平常按「寫入樣品」）；等一下算蝕刻時間也用這個數字。")

    # ---- Flake
    def flake(self):
        from . import flake_demo
        self.flake_done = False
        flake_demo.start(self.page("Flake"), scene=self.p["scene"], sample=SAMPLE,
                         on_done=lambda: setattr(self, "flake_done", True))

    def flake_text(self):
        n = len(self.page("Flake").d["leads"])
        return (f"照片對到設計圖、描出 flake、放 4 條 contact，{n} 條引線自動繞開旁邊的 flake 接到外圍。\n"
                "可以自己拖拖看。第 5 步匯出 GDS / DXF，直接拿去曝光。")

    # ---- 蝕刻
    def etch(self):
        pg = self.page("Etching")
        pg.data.source_var.set("本機 CSV")
        pg.data.reload()
        pg.select_analysis("反推蝕刻時間")
        pg.panel().set_texts({"depth": f"{self.thick or THICK:.1f}"})
        pg.schedule_plot(0)

    def _etch_row(self):
        res = self.page("Etching").last["result"]
        return next((r for r in (res.summary or {}).get("rows", []) if "ICP" in r["配方"] and r["配方"].endswith("2000 nm")), None)

    def etch_ready(self):
        return self.analysis_ready("Etching", "反推蝕刻時間") and self._etch_row() is not None

    def etch_text(self):
        r = self._etch_row()
        return (f"剛剛 AFM 量到 {self.thick or THICK:.1f} nm。照以前的蝕刻紀錄（2 µm 線寬，{r['r (nm/s)']:.2f} nm/s、"
                f"起始延遲 {r['t0 (s)']:.1f} 秒），要蝕刻 {r['建議時間 (s)']:.0f} 秒。\n"
                f"其中 3 筆就是在 {SAMPLE} 上做的。每做一次就多一筆，估得越來越準。")

    # ---- PPMS
    def ppms(self):
        pg = self.page("PPMS")
        pg.data.set_folder(os.path.dirname(self.p["ppms"]), select=[self.p["ppms"]])
        pg.select_analysis("R–T 與 Tc")

    def ppms_ready(self):
        return self.analysis_ready("PPMS", "R–T 與 Tc")

    def ppms_text(self):
        t = self.page("PPMS").last["result"].tables["Tc"]
        return (f"降溫、升溫自動分開，Tc = {t.iloc[0, 2]:.2f} K 和 {t.iloc[1, 2]:.2f} K。\n"
                "匯出時會附上全部參數、軟體版本和原始檔的指紋，半年後還能重算出一樣的數字。")

    # ---- 結尾
    def back(self):
        pg = self.page("Samples")
        pg._etch_lab = None
        pg.set_view("detail")
        s = pg.find(SAMPLE)
        if s is not None:
            pg._show_sample(s)

    def back_ready(self):
        lab = getattr(self.page("Samples"), "_etch_lab", None)
        return lab is not None and lab.winfo_exists()

    def deck(self, done=None):
        """把這顆樣品做成網頁簡報，用瀏覽器打開（和「⇑ 做簡報」同一個函式）。"""
        from ..core import settings as S
        pg = self.page("Samples")

        def made(_path, n, err):
            self.deck_pages = 0 if err else n
            if done is not None:
                done()
        pg.export_ppt([pg.find(SAMPLE)], os.path.join(str(S.data_dir()), f"{SAMPLE}_製程報告.html"), fmt="html", theme="ppt", done=made)

    def back_text(self):
        d = "" if self.deck_pages is None else (f"簡報做好了，{self.deck_pages} 頁，已經用瀏覽器打開（← → 翻頁）。\n\n" if self.deck_pages else "簡報沒有做成。\n\n")
        return (d + "中間的時間軸有剛剛寫回來的厚度；右邊往下捲，這顆樣品做過的蝕刻、量測檔都列在一起。"
                "按下面的「做成簡報」，整條時間軸會變成一份簡報（平常也可以輸出 PowerPoint）。\n\n"
                "這個視窗的資料全部是合成的，可以隨便按；關掉就刪除，不會影響你自己的資料。")


# ---------------------------------------------------------------- 說明小視窗
WAIT_MS, WAIT_MAX = 120, 45000


def begin(app):
    """範例視窗打開之後：產生資料 → 開始。"""
    from ..core import settings as S
    app.status("產生範例樣品（合成資料）…")

    def work():
        try:
            p = write_data(os.path.join(str(S.data_dir()), "samples"), str(S.etching_csv(app.settings)))
        except Exception as e:                      # noqa: BLE001 - 例如磁碟滿了
            app.post(("call", lambda e=e: app.status(f"範例產生不了：{e}", "error")))
            return
        app.post(("call", lambda: setattr(app, "_story", Panel(app, Story(app, p)))))
    app.submit(work)


def _auto(app, panel):
    """自我測試用（MAGIC_STORY_AUTO=檔名）：每一步好了就自動往下，最後把每一步的說明寫進那個檔、關掉。"""
    out = os.environ.get("MAGIC_STORY_AUTO")
    if not out:
        return
    import json
    log = app.__dict__.setdefault("_story_log", [])
    log.append({"page": panel.story.steps[panel.i][0], "text": str(panel.body.cget("text")), "waited": panel._waited, "panel": bool(panel.winfo_ismapped()),
                "flake_on_top": bool(getattr(app, "flake_win", None) is not None and app.flake_shown()),
                "shown": bool(app.page(panel.story.steps[panel.i][0]).frames()[0].winfo_ismapped())})
    if panel.i < len(panel.story.steps) - 1:
        app.root.after(300, panel.next)
        return
    if panel.story.deck_pages is None:                  # 最後一步：也做一次簡報（不打開瀏覽器）
        app._no_browser = True
        log.pop()
        panel.make_deck()
        return
    with open(out, "w", encoding="utf-8") as f:
        json.dump(log, f, ensure_ascii=False)
    app.root.after(300, app.close)


def Panel(app, story):
    """角落的小視窗：第幾步、在看什麼、上一步 / 下一步。（函式：這個模組匯入時不碰 Tk）"""
    import tkinter as tk
    from tkinter import ttk

    from . import theme as T

    class _Panel(tk.Toplevel):
        def __init__(self):
            super().__init__(app.root)
            self.story, self.i, self._job, self._waited = story, -1, None, 0
            self.ready = False
            self.title("一顆樣品從頭到尾（範例）")
            self.configure(bg=T.CARD, padx=14, pady=12, highlightthickness=2, highlightbackground=T.accent("Samples")["main"])
            self.resizable(False, False)
            self.head = tk.Label(self, bg=T.CARD, fg=T.TEXT, font=T.font(11, "bold"), anchor="w")
            self.head.pack(fill="x")
            self.body = tk.Label(self, bg=T.CARD, fg=T.TEXT, font=T.font(10), anchor="nw", justify="left",
                                 wraplength=T.px(380))
            self.body._no_wrap = True
            self.body.pack(fill="x", pady=(6, 10))
            f = tk.Frame(self, bg=T.CARD)
            f.pack(fill="x")
            self.next_btn = ttk.Button(f, text="下一步 ▶", style="Neutral.Accent.TButton", command=self.next)
            self.next_btn._tip_text = "看這顆樣品的下一步"
            self.next_btn.pack(side="right")
            self.prev_btn = ttk.Button(f, text="◀ 上一步", style="Neutral.Ghost.TButton", command=self.prev)
            self.prev_btn._tip_text = "回到前一步再看一次"
            self.prev_btn.pack(side="right", padx=(0, 6))
            self.end_btn = ttk.Button(f, text="自己逛逛", style="Neutral.Ghost.TButton", command=self.finish)
            self.end_btn._tip_text = "收起這個說明，範例樣品還開著，可以自己按按看"
            self.end_btn.pack(side="left")
            self.deck_btn = ttk.Button(f, text="做成簡報", style="Neutral.Ghost.TButton", command=self.make_deck)
            self.deck_btn._tip_text = "把這顆樣品的時間軸做成網頁簡報，用瀏覽器打開；關掉範例視窗後這份也會刪掉"
            self.protocol("WM_DELETE_WINDOW", self.finish)
            self.bind("<Escape>", lambda e: self.finish())
            self.show(0)

        def show(self, i):
            i = max(0, i)
            if i >= len(self.story.steps):
                self.finish()
                return
            self.i, self.ready, self._waited = i, False, 0
            key, title, enter, _ready, _text = self.story.steps[i]
            self.head.configure(text=f"第 {i + 1} / {len(self.story.steps)} 步：{title}", fg=T.accent(key)["text"])
            self.configure(highlightbackground=T.accent(key)["main"])
            self.body.configure(text="開檔、計算中…")
            self.prev_btn.state(["disabled"] if i == 0 else ["!disabled"])
            self.next_btn.configure(text="完成" if i == len(self.story.steps) - 1 else "下一步 ▶")
            self.next_btn.state(["disabled"])
            self.deck_btn.pack_forget()
            if i == len(self.story.steps) - 1:
                self.deck_btn.pack(side="left", padx=(6, 0))
                self.deck_btn.state(["disabled"])
            if self._job is not None:
                self.after_cancel(self._job)
            self._job = self.after(30, lambda: self._enter(key, enter))     # 先把「計算中」畫出來

        def _enter(self, key, enter):
            self._job = None
            if app.dead:
                return
            if key != "Flake" and getattr(app, "flake_win", None) is not None and app.flake_shown():
                self.transient(app.root)                  # 先換主人：不然 Flake 收起來時這個說明也會跟著不見
                app.hide_flake()                          # 另一個視窗：Windows 上會一直蓋住主視窗，看不到後面的步驟
            app.switch(key)
            enter()
            self.place_me()
            self._job = self.after(WAIT_MS, self._poll)

        def _poll(self):
            self._job = None
            if app.dead:
                return
            _key, _t, _enter, ready, text = self.story.steps[self.i]
            self._waited += WAIT_MS
            if ready():
                self.body.configure(text=text())
            elif self._waited < WAIT_MAX:
                self._job = self.after(WAIT_MS, self._poll)
                return
            else:
                self.body.configure(text="這一步沒有算完。可以按「下一步」繼續，或收起說明自己試。")
            self.ready = True
            self.next_btn.state(["!disabled"])
            self.deck_btn.state(["!disabled"])
            self.place_me()
            _auto(app, self)

        def make_deck(self):
            """最後一步的「做成簡報」。"""
            self.deck_btn.state(["disabled"])
            self.body.configure(text="做簡報中…")

            def done():
                if not self.winfo_exists():
                    return
                self.body.configure(text=self.story.back_text())
                self.deck_btn.state(["!disabled"])
                self.place_me()
                _auto(app, self)
            self.story.deck(done)

        def place_me(self):
            """主視窗放左下角（圖在右邊，不要蓋住）；Flake 視窗的步驟在左邊，放右下角。"""
            host = getattr(app, "flake_win", None) if self.story.steps[self.i][0] == "Flake" else None
            host = host or app.root
            try:
                self.transient(host)
                self.update_idletasks()
                w, h = self.winfo_reqwidth(), self.winfo_reqheight()
                if host is app.root:
                    x = host.winfo_rootx() + T.px(16)
                else:
                    x = min(host.winfo_rootx() + host.winfo_width(), self.winfo_screenwidth()) - w - T.px(24)
                y = min(host.winfo_rooty() + host.winfo_height(), self.winfo_screenheight() - T.px(48)) - h - T.px(48)
                self.geometry(f"+{max(0, x)}+{max(0, y)}")
                if str(self.state()) == "withdrawn":
                    self.deiconify()
                self.lift()
            except tk.TclError:
                pass

        def next(self):
            self.show(self.i + 1)

        def prev(self):
            self.show(self.i - 1)

        def finish(self):
            if self._job is not None:
                self.after_cancel(self._job)
                self._job = None
            app._story = None
            app.status("範例樣品還開著，可以自己按按看；關掉這個視窗就會刪除", "ok")
            self.destroy()
    return _Panel()
