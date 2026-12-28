"""⊚ Flake 定位頁（v0.10）：版圖 → 對位 → 描 flake → 電極 → 匯出，取代 Engauge Digitizer + 手動畫 KLayout。

整頁寬的版面：左邊是步驟，中間是畫布（設計圖座標 µm），右邊是圖層與選取物件的屬性。
所有東西都可以打數字（到 1 nm）也可以在畫布上拖；Ctrl+Z 復原。
"""
from __future__ import annotations

import copy
import pickle
import math
import os
import re
import sys
import threading
import time
import tkinter as tk
from tkinter import messagebox, ttk

import numpy as np

from ..core import autosave
from ..core import plain_pages as PLP
from ..core import settings as S
from ..layout import electrodes as E
from ..layout import flakes as FL
from ..layout import geom
from ..layout import project as P
from ..layout import router as R
from ..layout.affine import Affine, worst
from ..layout.coords import nice_step
from ..layout import offset as O
from ..layout import params as PR
from ..layout.layers import ROLES, LayerTable
from . import filehints as FH
from . import theme as T
from .flake_canvas import LayoutCanvas, lighten
from .flake_select import GroupSelect, RotateDialog
from . import flake_shapes as FS
from . import flake_style as FST
from . import flake_draw as FD
from . import flake_vars as FV
from . import flake_extra as FX
from . import flake_more as FM
from . import flake_edit as FE
from . import hotkeys as HK
from . import flake_fab as FF
from . import flake_modes as FMo
from .help_cards import help_button
from .plain_band import PlainBand
from .stepbuild import StepBuild
from .widgets import Chip, Paned, ScrollFrame, WrapRow, card, fit_label, section_title, set_if_changed, tknum

AUTOSAVE_MS = 15000              # 改了以後 15 秒自動暫存一次（閃退、直接關掉都救得回來）
FULL_KEEP = 3                     # 原尺寸照片最多留幾張在記憶體（舊電腦開十幾張大照片會不夠）
DISPLAY_MAX = 3000                # 不是目前這張的照片：畫布上用縮小版（最長邊幾 pixel）
KEY = "Flake"
COLOR = "#0891b2"
GHOST_C = "#7c3aed"               # 預覽（紫色虛線）

STEPS = [("layout", "版圖", "晶片、marker 範本"), ("align", "對位", "OM 照片自動對位"),
         ("trace", "描 flake", "目標、外面的 flake"), ("electrode", "電極", "contact、建議路線"),
         ("export", "匯出", "DXF、GDS、CSV")]
PATH_ENDS_SHORT = {"flat": "平頭", "square": "方頭", "round": "圓頭"}       # v0.41：工具列「端點」
LAND_MODES = {"U": "U 形包住尖端", "overlap": "直接疊上去"}     # v0.49：引線怎麼接到外圍引線
FLAKE_ROLES = {"target": "目標 flake（要接電極）", "stack": "上下層（hBN 等）", "other": "外面的 flake（繞線要避開）"}
MATERIALS = ["graphene", "hBN", "Bi", "graphite", "TaS2", "NbSe2", "WTe2", "MoS2", "WSe2"]


FOLD_STEPS = ("trace", "electrode")                         # v0.64：這兩步的每一段可以收起來
FOLD_DEFAULT = {"框選找 flake", "Raman mapping", "外面的 flake", "髒東西（氣泡、殘膠）", "厚度（OM 顏色）",
                "往外的引線", "曝光與間距"}                      # 預設收起來的（打開過就記住）


class _NoFigure:
    def sync_view(self):
        pass

    def restyle(self):
        pass


def crop_box(img):
    """v0.59：RGBA 圖裡不透明（alpha > 0）的範圍 → (x0, y0, x1, y1)；整張都透明 → ()；
    幾乎整張都有東西（裁了也省不多）或算不出來 → None（用整張）。"""
    try:
        bb = img.getchannel("A").getbbox()
    except Exception:
        return None
    if not bb:
        return ()
    w, h = img.size
    if (bb[2] - bb[0]) * (bb[3] - bb[1]) > 0.9 * w * h:
        return None
    return bb


def _num(s, d=None):
    try:
        return float(str(s).replace(",", "").strip())
    except (TypeError, ValueError):
        return d


def _f3(v):
    return "" if v is None else f"{float(v):.3f}"


BG_PHOTO_BYTES = 6 * 1024 * 1024   # 開設計檔：照片加起來超過這麼大就在背景讀


def _shrink(im, limit):
    """長邊縮到 limit（畫布用；可以在背景執行緒呼叫）→ (照片, 倍率)。本來就不大 → (原本的, 1.0)。"""
    f = max(im.width, im.height) / limit
    if f <= 1.0:
        return im, 1.0
    from PIL import Image
    small = im.resize((max(1, round(im.width / f)), max(1, round(im.height / f))), Image.BILINEAR)
    return small, im.width / small.width


def _read_rgb(path):
    """讀照片 → RGB（可以在背景執行緒呼叫）。失敗回傳 Exception。"""
    try:
        from PIL import Image
        with Image.open(path) as im:
            im.load()
            return im.convert("RGB")
    except Exception as e:
        return e


class _MoreMenu:
    """工具列一頁的「⋯ 更多 ▾」（v0.55）。button() 的按鈕放在不排出來的框裡；combo() 變成子選單（單選）。"""

    def __init__(self, pg, row):
        self.pg, self.row = pg, row
        self.holder = tk.Frame(row, bg=T.SUBTLE)            # 不排出來（裡面的按鈕還找得到、按得到）
        self.holder._more_holder = True
        self.entries = []
        self.btn = ttk.Button(row, text="⋯ 更多 ▾", style=f"{KEY}.Small.TButton", command=self.post)
        self.btn._more_menu = self                          # 視窗窄時字會變成「⋯」：用這個認
        row.add(self.btn, compact="⋯")

    def button(self, text, command):
        b = ttk.Button(self.holder, text=text, style=f"{KEY}.Small.TButton", command=command)
        b._flash_proxy = self.btn                           # 要指它時：閃「⋯ 更多 ▾」
        b._ribbon_label = text                              # 一樣可以「☆ 放到最前面」（Pins.find 找得到）
        self.entries.append(("btn", b))
        return b

    def combo(self, label, choices, cur, cmd):
        var = tk.StringVar(value=choices.get(cur, list(choices.values())[0]))
        self.entries.append(("combo", label, var, choices, cmd))
        return var

    def sep(self):
        self.entries.append(("sep",))

    def menu(self):
        from .flake_menu import ACCEL
        m = tk.Menu(self.btn, tearoff=0)
        for e in self.entries:
            if e[0] == "btn":
                b = e[1]
                m.add_command(label=str(b.cget("text")), accelerator=ACCEL.get(str(b.cget("text")), ""), command=b.invoke)
            elif e[0] == "sep":
                m.add_separator()
            else:
                _, label, var, choices, cmd = e
                sub = tk.Menu(m, tearoff=0)
                for k, t in choices.items():
                    sub.add_radiobutton(label=t, value=t, variable=var, command=lambda k=k, c=cmd: c(k))
                m.add_cascade(label=f"{label}：{var.get()}", menu=sub)
        pins = getattr(self.pg, "pins", None)
        btns = [e[1] for e in self.entries if e[0] == "btn"]
        if pins is not None and btns:                       # v0.56：放到最前面（選單上按右鍵不可靠：改成子選單）
            m.add_separator()
            sub = tk.Menu(m, tearoff=0)
            have = set(pins.labels())
            for b in btns:
                lab = str(b._ribbon_label)
                on = lab in have
                sub.add_command(label=("✓ " if on else "　") + lab + ("（拿掉）" if on else ""),
                                command=lambda lab=lab, on=on: self.toggle_pin(lab, on))
            m.add_cascade(label="☆ 放到最前面", menu=sub)
        return m

    def toggle_pin(self, label, on=None):
        """「☆ 放到最前面」子選單：沒放的放上去、放了的拿掉。→ 現在有沒有放。"""
        pins = getattr(self.pg, "pins", None)
        if pins is None:
            return False
        if on is None:
            on = label in pins.labels()
        if on:
            pins.unpin(label)
            self.pg.app.status(f"「{label}」從最前面拿掉了", "info")
            return False
        if pins.pin(label) is None:
            self.pg.app.status("最前面最多放 8 個（先拿掉一個）", "warn")
            return False
        self.pg.app.status(f"「{label}」放到工具列最前面了（右鍵可以拿掉、拖曳排順序）", "ok")
        return True

    def post(self):
        m = self.menu()
        try:
            m.tk_popup(self.btn.winfo_rootx(), self.btn.winfo_rooty() + self.btn.winfo_height())
        finally:
            m.grab_release()
        return m


class FlakePage(PlainBand, StepBuild):
    key = KEY
    full = True                       # 整頁寬（不用三欄）

    def __init__(self, app, steps=False):
        self.app = app
        self.busy = None
        self._restyle_pending = False
        self.right = _NoFigure()
        self.st = app.state.setdefault("pages", {}).setdefault(KEY, {})
        self.layers = LayerTable(app.state.get("flake_layers") or None)
        self.demo_keep = None                               # v0.100：看範例之前的範本、圖層表（開新設計、開別的檔時放回來）
        self.d = P.new_design()
        self.path = None
        self.tpl = None
        self.tips = []
        self._tpl_cache = None
        self._imgs = {}               # 原尺寸照片（最多 FULL_KEEP 張，最近用過的留著）
        low = bool(getattr(app, "low_power", False))
        self.full_keep = 2 if low else FULL_KEEP           # 舊電腦模式：少留一張、畫布用更小的版本
        self.display_max = 2000 if low else DISPLAY_MAX
        self._disp = {}               # 畫布用的縮小版：path → (縮小的照片, 倍率)
        self._loading = set()         # 背景讀取中的照片
        self._photo_wait = set()      # v0.112：開設計檔時先不畫、等背景讀好再放上來的照片（大的照片在主執行緒讀會卡好幾秒）
        self._photo_bad = set()       # 這份設計裡讀不了的照片
        self._as_job = None
        self._save_gen = 0            # 存檔 / 放棄修改時加一：背景還沒寫完的暫存就不寫了
        self.photo_i = 0
        self.sel = None               # ("array", id) / ("flake", id) / ("lead", key) / ("free", id)
        self.sel_vertex = None        # (flake id, 第幾個頂點)：選了 flake 的一個頂點（Delete 只刪那一點）
        self.multi = []               # Shift 多選的陣列
        self.mode = "select"
        self.mode_arg = None
        self.poly_pts = []
        self.measure = []
        self.drag = None
        self.undo_stack, self.redo_stack = [], []
        self.route_params = dict(R.DEFAULTS, **(self.st.get("route") or {}))
        self.show = {"photo": True, "template": True, "flake": True, "electrode": True, "fill": True, "tips": True,
                     "dirt": bool(self.st.get("show_dirt", True))}      # v0.48：髒東西（藏起來還是會避開）
        self.gs = GroupSelect(self)   # v0.36：框選、整組移動、移到座標、照片微調 / 旋轉（flake_select.py）
        self.rect = FS.RectTool(self)  # v0.37：畫矩形（flake_shapes.py）
        self._vx_hl = None            # 右邊點的表格正在改的那一點：(種類, id, 第幾點)
        self._shape_ghost = None      # 打座標加形狀的預覽
        self._shape_dlg = None
        self._text_dlg = None         # v0.38 加文字的小視窗、預覽
        self._text_ghost = None
        self._cell_dlg = None         # v0.38 區塊表、放區塊的預覽
        self._inst_ghost = None
        self._edit_ghost = None       # v0.39 長大 / 縮小、圓角、放大縮小、Boolean 的預覽
        self._edit_dlg = None
        self._bool_dlg = None
        self._keys_dlg = None
        self._no_snap = False         # 按住 Alt = 不吸附
        self._gap_preview = None      # 量間距的預覽
        self._edge_preview = None     # v0.53 量邊長：滑到的那條邊
        self._rev = 0
        self.pe = FE.PartialTool(self)
        self.path_pts = []            # 畫到一半的路徑（中心線）
        self.clip = None              # Ctrl+C 複製的東西
        self._last_xy = None          # 滑鼠最後在畫布上的位置（Ctrl+V 貼在這裡）
        self.step = 0
        self.dirty = False
        self._route_job = None
        self.last_routes = None
        self.start_build(self._build(), steps)               # v0.99：開軟體後在空檔一段一段建（stepbuild.py）

    # ================================================================== 主視窗用的介面
    def frames(self):
        return (self.frame,)

    def restore(self):
        p = self.st.get("last_design")
        if p and os.path.isfile(p):
            try:
                self.open_design(p, quiet=True)
                return
            except Exception:
                pass
        t = self.st.get("template")
        if t and os.path.isfile(t):
            try:
                self.load_template(t, quiet=True)
            except Exception:
                pass

    def on_show(self):
        if not self.canvas._fitted:
            self.after(60, self.zoom_all)
        rb = getattr(self, "ribbon", None)
        if rb is not None:                                   # v0.60：分頁名稱沒被切掉（排好之後對一次，不擋切換）
            self.after(120, rb.check_height)

    def after(self, ms, fn):
        return self.app.root.after(ms, fn)

    def restyle(self):
        pass

    def plot(self):
        self.canvas.redraw()

    def save_figure(self):
        return self.save_design()

    def export(self):
        return self.export_design()

    # ================================================================== 版面
    def _build(self):
        """產生器：每建好一段就 yield（左欄的標題、5 個步驟各一段、中間、右邊）。"""
        app = self.app
        a = T.accent(KEY)
        self.a = a
        self.frame = tk.Frame(app.full_host, bg=T.BG)
        pw = Paned(self.frame, orient="horizontal", name="Flake")
        pw.pack(fill="both", expand=True)
        self.paned = pw
        lo, li = card(pw, pad=8)
        co, ci = card(pw, pad=0)
        ro, ri = card(pw, pad=8)
        pw.add_pane(lo, stretch=False, size=T.px(330), minsize=T.px(270))
        pw.add_pane(co, stretch=True, minsize=T.px(380))
        self._left_outer, self._center_outer = lo, co
        pw.add_pane(ro, stretch=False, size=T.px(300), minsize=T.px(240))
        yield from self._build_left(li)
        yield
        self._build_center(ci)
        yield
        self._build_right(ri)
        self.apply_ui_mode(getattr(app, "ui_simple", lambda: False)())
        self.show_step(int(self.st.get("step", 0)) if str(self.st.get("step", 0)).isdigit() else 0)
        if self.st.get("left_hidden"):
            self.frame.after(50, lambda: self.toggle_left(False))

    # ------------------------------------------------------------------ 簡單模式：做到哪裡、有沒有問題（v0.107.0）
    KEY = KEY
    _drc_seen = None                                       # (設計第幾版, 問題清單)：檢查之後又改過就不算

    def drc_known(self):
        """目前這個設計檢查過了嗎 → 問題清單；沒有檢查過、檢查後又改過 → None。"""
        for seen in (self._drc_seen, getattr(self, "_live_seen", None) if self.st.get("live_drc") else None):
            if seen is not None and seen[0] == getattr(self, "_rev", 0):
                return seen[1]
        return None

    def _band_place(self):
        return self._right_col, dict(fill="x", pady=(0, 8), before=self._right_top)

    def _band_text(self):
        d = self.d
        if not d:
            return None
        n = sum(a["n"] for a in d["arrays"])
        led = sum(1 for a in d["arrays"] for i in range(a["n"])
                  if len((d["leads"].get(P.lead_key(a["id"], i)) or {}).get("pts") or ()) >= 2)
        lvl = max([worst(P.photo_checks(ph)) for ph in d["photos"] if ph.get("affine")] or [0])
        issues = self.drc_known() if n else None
        ans, about = PLP.flake(self._done_steps(), n, led, photo=lvl, issues=issues)
        return dict(answer=ans, about=about, more="▸ 檢查設計" if n and issues is None else "▸ 看問題" if issues else "",
                    tip="點一下檢查：線有沒有太細、太近、碰到別的東西" if n else "")

    def _band_click(self):
        if sum(a["n"] for a in self.d["arrays"]) and (self.drc_known() is None or self.drc_known()):
            self.run_drc()

    def left_shown(self):
        try:
            return str(self._left_outer) in [str(p) for p in self.paned.panes()]
        except tk.TclError:
            return True

    def toggle_left(self, show=None):
        """v0.40：左邊的五個步驟收起來 / 打開（畫布變大）。→ 現在有沒有顯示。"""
        on = (not self.left_shown()) if show is None else bool(show)
        try:
            if on and not self.left_shown():
                self.paned.add(self._left_outer, before=self._center_outer, stretch="never", minsize=T.px(270),
                               width=T.px(330))
            elif not on and self.left_shown():
                self.paned.forget(self._left_outer)
        except tk.TclError:
            return self.left_shown()
        self.st["left_hidden"] = not on
        self.app.save_state_soon()
        self.app.status("步驟欄打開了" if on else "步驟欄收起來了（工具列最左邊的「◧ 步驟欄」再打開）", "info")
        return on

    # ---------------------------------------------------------------- 左：步驟
    def _build_left(self, p):
        a = self.a
        head = tk.Frame(p, bg=T.CARD)
        head.pack(fill="x")
        row, _ = section_title(head, "Flake 定位", "◎", a["main"])
        row.pack(side="left")
        help_button(head, self.app, KEY).pack(side="right")
        # v0.64：Flake 在自己的視窗：和主視窗並排（Mac 的 Flake 在主視窗裡，按了只說明）
        self.side_btn = ttk.Button(head, text="⇆ 並排", style=f"{KEY}.Small.TButton",
                                   command=lambda: self.app.place_side_by_side())
        self.side_btn.pack(side="right", padx=(0, 4))
        self.name_lab = fit_label(tk.Label(p, text="", bg=T.CHIP, fg=T.MUTED, font=T.font(9), anchor="w",
                                           justify="left", padx=8, pady=4), 18)
        self.name_lab.pack(fill="x", pady=(6, 4))
        fr = WrapRow(p, bg=T.CARD, padx=4)
        fr.pack(fill="x")
        fr.add(ttk.Button(fr, text="＋ 新設計", style=f"{KEY}.Small.TButton", command=self.new_design))
        fr.add(FH.attach(ttk.Button(fr, text="⇱ 開啟", style=f"{KEY}.Small.TButton", command=self.open_design_dialog),
                         "flake_design"))
        fr.add(ttk.Button(fr, text="⇩ 存檔", style=f"{KEY}.Small.TButton", command=self.save_design))
        fr.add(ttk.Button(fr, text="⇩ 另存…", style=f"{KEY}.Small.TButton", command=self.save_design_as))   # v0.49
        from .recent import RecentButton                      # 最近開過的設計檔：點一下就開（放最後：窄的時候換到下一行的是它）
        self.recent_btn = fr.add(RecentButton(fr, self.app, "Flake", self.open_recent, style=f"{KEY}.Small.TButton",
                                              what="設計檔", exists=os.path.isfile))
        # 步驟
        from .canvas_rows import StepList                     # v0.63：5 個步驟用一個 Canvas 畫（原本 25 個元件，切到 Flake 比較快）
        self.step_list = StepList(p, STEPS, self.show_step)
        self.step_list.pack(fill="x", pady=(8, 6))
        from .flake_markers import MarkerErrors
        self.mk = MarkerErrors(self)                          # v0.26：每個 marker 的誤差箭頭（可以編輯）
        from .flake_avoid import AvoidPanel
        self.av = AvoidPanel(self)                            # v0.26：要避開的東西分級（大小、離目標 flake 多遠）
        self.panel_host = ScrollFrame(p, bg=T.CARD)
        self.panel_host.pack(fill="both", expand=True)
        self.panels = []
        self.demos = []
        self._folds = []
        from .step_demo import StepDemo
        for k, *_ in STEPS:
            yield
            f = tk.Frame(self.panel_host.body, bg=T.CARD)
            getattr(self, f"_panel_{k}")(f)
            self._make_folds(f, k)                            # v0.64：描 flake、電極的每一段可以收起來（點小標題）
            demo = StepDemo(f, k, self)                       # v0.25：這一步在做什麼的小動畫（點一下重播）
            kids = f.pack_slaves()
            demo.pack(fill="x", pady=(0, 6), before=kids[0]) if kids else demo.pack(fill="x", pady=(0, 6))
            self.panels.append(f)
            self.demos.append(demo)

    def _sec(self, parent, text, top=10):
        from .widgets import iconize
        lab = iconize(tk.Label(parent, text=text, bg=T.CARD, fg=self.a["text"], font=T.font(10, "bold"), anchor="w"), 15)
        lab.pack(fill="x", pady=(top, 2))
        lab._fold_title = text                                # v0.64：可以收起來的一段的小標題（_make_folds）
        return lab

    # ---- v0.64：一段一段收起來（像 AFM 的「▸ 座標、台階判斷」）
    def _make_folds(self, f, step):
        """描 flake、電極這兩步：每個小標題（_sec）到下一個小標題之間是一段，點小標題收起 / 打開（點整列都可以，會記住）。
        不常用的幾段（FOLD_DEFAULT）預設收起來：在使用者的電腦上停在這兩步時切到 Flake 要畫 120–150 個元件，
        收起來的不用畫。功能搜尋、導覽要指收起來的按鈕時會先打開那一段（reveal_for）。"""
        if step not in FOLD_STEPS:
            return
        slaves = f.pack_slaves()
        folded = self.st.setdefault("flake_folds", {})
        for idx, head in enumerate(slaves):
            title = getattr(head, "_fold_title", None)
            if not title:
                continue
            members = []
            for m in slaves[idx + 1:]:
                if getattr(m, "_fold_title", None):
                    break
                info = {k: v for k, v in m.pack_info().items() if k != "in"}
                members.append((m, info))
            if not members:
                continue
            sec = {"title": title, "head": head, "members": members, "open": True, "step": step}
            self._folds.append(sec)
            head._fold = sec
            head.configure(cursor="hand2")
            head._tip_text = f"點一下收起 / 打開「{title}」這一段（會記住）"
            head.bind("<Button-1>", lambda e, s_=sec: self.toggle_fold(s_), add="+")
            self.toggle_fold(sec, not folded.get(title, title in FOLD_DEFAULT), save=False)

    def toggle_na(self, on=None, save=True):
        """電極：「▸ 新的 contact 陣列」的數字打開 / 收起（收起來時旁邊一行寫目前的數字）。→ 打開了嗎"""
        on = (not self._na_open) if on is None else bool(on)
        self._na_open = on
        try:
            if on and not self.na_box.winfo_manager():
                self.na_box.pack(fill="x", after=self.na_head)
            elif not on and self.na_box.winfo_manager():
                self.na_box.pack_forget()
            self.na_btn.configure(text=("▾ " if on else "▸ ") + "新的 contact 陣列")
        except tk.TclError:
            return on
        self.na_summary()
        if save:
            self.st["na_open"] = on
        return on

    def na_summary(self):
        """收起來時那一行：6 條、寬 1、間距 2、長 10 µm、0°、圓角 0.5（裁到 flake 邊緣）。"""
        lab = getattr(self, "na_sum", None)
        if lab is None:
            return ""
        text = ""
        if not self._na_open:
            v = {k: (self.na_vars[k].get() if k in self.na_vars else "") for k in ("n", "w", "s", "L", "angle", "r")}
            text = f"{v['n']} 條、寬 {v['w']}、間距 {v['s']}、長 {v['L']} µm、{v['angle']}°、圓角 {v['r']}"
            if "trim" in self.na_vars and self.na_vars["trim"].get():
                text += "（裁到 flake 邊緣）"
        try:
            if str(lab.cget("text")) != text:
                lab.configure(text=text)
        except tk.TclError:
            pass
        return text

    def fold(self, title):
        return next((s_ for s_ in getattr(self, "_folds", []) if s_["title"] == title), None)

    def toggle_fold(self, sec, on=None, save=True):
        """收起 / 打開一段（sec 或小標題）。→ 打開了嗎"""
        if isinstance(sec, str):
            sec = self.fold(sec)
        if sec is None:
            return None
        on = (not sec["open"]) if on is None else bool(on)
        try:
            if on:
                prev = sec["head"]
                for m, info in sec["members"]:
                    if not m.winfo_exists():
                        continue
                    skip = getattr(m, "_fold_skip", None)        # 自己另外收起來的（例如 contact 陣列的數字）
                    if skip is not None and skip():
                        continue
                    if not m.winfo_manager():
                        m.pack(after=prev, **info)
                    prev = m
            else:
                for m, _info in sec["members"]:
                    if m.winfo_exists() and m.winfo_manager() == "pack":
                        m.pack_forget()
            sec["head"].configure(text=("▾ " if on else "▸ ") + sec["title"])
        except tk.TclError:
            return sec["open"]
        sec["open"] = on
        if save:
            self.st.setdefault("flake_folds", {})[sec["title"]] = not on
        return on

    def open_fold(self, title, on=True):
        return self.toggle_fold(title, on, save=False)

    def set_all_folds(self, on):
        """全部打開 / 收起（測試的排版檢查用）。→ 原本的狀態 {標題: 開著嗎}"""
        old = {s_["title"]: s_["open"] for s_ in getattr(self, "_folds", [])}
        for s_ in getattr(self, "_folds", []):
            self.toggle_fold(s_, on, save=False)
        return old

    def restore_folds(self, states):
        for s_ in getattr(self, "_folds", []):
            if s_["title"] in states:
                self.toggle_fold(s_, states[s_["title"]], save=False)

    def _hint(self, parent, text):
        from .widgets import fold_hint
        lab = fit_label(tk.Label(parent, text=text, bg=T.CARD, fg=T.FAINT, font=T.font(8), anchor="w", justify="left"), 14)
        lab.pack(fill="x", pady=(1, 2))
        return fold_hint(lab, text)                           # v0.117：平常只留第一句，點一下看全部

    def _xy_row(self, parent, label, vx, vy, unit="µm", width=10):
        r = tk.Frame(parent, bg=T.CARD)
        r.pack(fill="x", pady=1)
        tk.Label(r, text=label, bg=T.CARD, fg=T.TEXT, font=T.font(9), anchor="w").pack(side="left", padx=(0, 4))
        tk.Label(r, text="x", bg=T.CARD, fg=T.MUTED, font=T.font(9)).pack(side="left")
        ex = ttk.Entry(r, textvariable=vx, width=width)
        ex.pack(side="left", padx=(2, 6))
        tk.Label(r, text="y", bg=T.CARD, fg=T.MUTED, font=T.font(9)).pack(side="left")
        ey = ttk.Entry(r, textvariable=vy, width=width)
        ey.pack(side="left", padx=2)
        return ex, ey

    # ---- 1 版圖
    def _panel_layout(self, f):
        self._sec(f, "marker 範本", 4)
        self.tpl_lab = fit_label(tk.Label(f, text="（還沒選範本：例如 marker_A.dxf；想先看看按「▶ 看範例」）", bg=T.CHIP, fg=T.MUTED, font=T.font(9),
                                          anchor="w", justify="left", padx=6, pady=3), 14)
        self.tpl_lab.pack(fill="x")
        r = WrapRow(f, bg=T.CARD, padx=4)
        r.pack(fill="x", pady=(4, 0))
        r.add(FH.attach(ttk.Button(r, text="選範本檔（DXF / GDS）", style=f"{KEY}.Ghost.TButton",
                                   command=self.pick_template), "flake_template"))
        r.add(ttk.Button(r, text="▶ 看範例", style=f"{KEY}.Small.TButton", command=self.open_demo))
        self.tpl_layers_var = tk.StringVar(value="1/1")
        self._hint(f, "範本用哪些圖層（逗號分開，預設 1/1 = marker、pad、外圍引線）：")
        e = ttk.Entry(f, textvariable=self.tpl_layers_var)
        e.pack(fill="x")
        e.bind("<FocusOut>", lambda ev: self.apply_layout())
        e.bind("<Return>", lambda ev: self.apply_layout())
        self.tc_x, self.tc_y = tk.StringVar(), tk.StringVar()
        self._hint(f, "範本中心（預設 = 500 µm 視野框的中心；可以自己改）：")
        for ent in self._xy_row(f, "範本中心", self.tc_x, self.tc_y):
            ent.bind("<Return>", lambda ev: self.apply_layout())
            ent.bind("<FocusOut>", lambda ev: self.apply_layout())
        rc = WrapRow(f, bg=T.CARD, padx=4)
        rc.pack(fill="x", pady=2)
        rc.add(ttk.Button(rc, text="用視野框中心", style=f"{KEY}.Small.TButton", command=self.reset_center))
        rc.add(ttk.Button(rc, text="◎ 在範本上點中心…", style=f"{KEY}.Small.TButton",          # v0.59
                          command=lambda: self.start_mode("pick_tc")))
        self._sec(f, "晶片（破片）尺寸")
        r2 = tk.Frame(f, bg=T.CARD)
        r2.pack(fill="x")
        self.wafer_w, self.wafer_h = tk.StringVar(value="10000"), tk.StringVar(value="10000")
        tk.Label(r2, text="寬", bg=T.CARD).pack(side="left")
        ew = ttk.Entry(r2, textvariable=self.wafer_w, width=9)
        ew.pack(side="left", padx=4)
        tk.Label(r2, text="高", bg=T.CARD).pack(side="left")
        eh = ttk.Entry(r2, textvariable=self.wafer_h, width=9)
        eh.pack(side="left", padx=4)
        tk.Label(r2, text="µm", bg=T.CARD, fg=T.MUTED).pack(side="left")
        for ent in (ew, eh):
            ent.bind("<Return>", lambda ev: self.apply_layout())
            ent.bind("<FocusOut>", lambda ev: self.apply_layout())
        self._sec(f, "樣品在晶片上的位置（相對左下角）")
        self.pos_x, self.pos_y = tk.StringVar(), tk.StringVar()
        for ent in self._xy_row(f, "樣品", self.pos_x, self.pos_y):
            ent.bind("<Return>", lambda ev: self.apply_layout())
            ent.bind("<FocusOut>", lambda ev: self.apply_layout())
        r3 = WrapRow(f, bg=T.CARD, padx=4)
        r3.pack(fill="x", pady=(4, 0))
        r3.add(ttk.Button(r3, text="⊙ 貼上平台座標表…", style=f"{KEY}.Ghost.TButton", command=self.open_stage))
        self._hint(f, "範本中心會放到樣品的位置。精度到 1 nm（小數第三位）。")
        r4 = WrapRow(f, bg=T.CARD, padx=4)
        r4.pack(fill="x", pady=(8, 0))
        r4.add(ttk.Button(r4, text="⇑ 只匯出版圖", style=f"{KEY}.Small.TButton", command=self.export_layout_only))
        r4.add(ttk.Button(r4, text="下一步：對位 →", style=f"{KEY}.Accent.TButton", command=lambda: self.show_step(1)))

    # ---- 2 對位
    def _panel_align(self, f):
        self._sec(f, "OM 照片", 4)
        r = WrapRow(f, bg=T.CARD, padx=4)
        r.pack(fill="x")
        r.add(FH.attach(ttk.Button(r, text="＋ 開啟照片", style=f"{KEY}.Ghost.TButton", command=self.add_photo_dialog),
                        "om_photo"))
        r.add(ttk.Button(r, text="移除", style=f"{KEY}.Small.TButton", command=self.remove_photo))
        r.add(FH.attach(ttk.Button(r, text="◇ 拼接照片…", style=f"{KEY}.Small.TButton", command=self.stitch_dialog),
                        "om_tiles"))
        self.photo_var = tk.StringVar()
        self.photo_cb = ttk.Combobox(f, textvariable=self.photo_var, state="readonly")
        self.photo_cb.pack(fill="x", pady=(4, 0))
        self.photo_cb.bind("<<ComboboxSelected>>", lambda e: self._photo_cb_picked())
        self._hint(f, "可以一次選好幾個倍率（低倍率看得到 pad、高倍率看得到 flake），自動對位會一張接一張接上。")
        # v0.25：自動對位（照片 ↔ 設計圖比對 marker 形狀；不同倍率之間照片配準）
        self._sec(f, "⊛ 自動對位")
        ar = WrapRow(f, bg=T.CARD, padx=4)
        ar.pack(fill="x")
        self.auto_btn = ar.add(ttk.Button(ar, text="⊛ 自動對位這張", style=f"{KEY}.Accent.TButton",
                                          command=self.auto_align_one))
        self.auto_all_btn = ar.add(ttk.Button(ar, text="⊛ 全部照片一鍵對位", style=f"{KEY}.Ghost.TButton",
                                              command=self.auto_align_all))
        ar2 = WrapRow(f, bg=T.CARD, padx=4)
        ar2.pack(fill="x", pady=(2, 0))
        self.refine_btn = ar2.add(ttk.Button(ar2, text="◎ 用所有 marker 精修", style=f"{KEY}.Small.TButton",
                                             command=self.auto_refine))
        self.next_btn = ar2.add(ttk.Button(ar2, text="下一個可能 ▸", style=f"{KEY}.Small.TButton",
                                           command=self.auto_next))
        self.auto_lab = fit_label(tk.Label(f, text="", bg=T.CARD, fg=T.MUTED, font=T.font(9), anchor="w",
                                           justify="left"), 14)
        self.auto_lab.pack(fill="x", pady=(2, 0))
        self._hint(f, "照片裡的金色 marker / pad 和範本比對形狀，三個點自動填好；同一種 marker 排成格子、"
                      "有好幾種可能時按「下一個可能 ▸」。對不上再用下面的三點手動對位。")
        self.mk.build(f)
        # v0.55：三點手動對位收起來（自動對位成功就用不到；收起來時切到 Flake 少排 60 個元件，切換比較快）
        outer = f
        self.pts_head = tk.Label(outer, text="", bg=T.CARD, fg=self.a["text"], font=T.font(10, "bold"), anchor="w",
                                 cursor="hand2")
        self.pts_head.pack(fill="x", pady=(10, 2))
        self.pts_head._tip_text = "點一下打開 / 收起：自動對位對不上時，用三個點手動對位（在照片上點、再到設計圖或對好的照片點同一個地方）"
        self.pts_head.bind("<Button-1>", lambda e: self.open_points(not self.points_open()))
        f = self.pts_body = tk.Frame(outer, bg=T.CARD)
        self._hint(f, "按「在照片上點選」→ 點 marker（左上角有放大鏡）→ 輸入它在設計圖上的座標（µm，到 1 nm），"
                      "或按「從設計圖」直接在範本上點那個 marker；設計圖上找不到的地方，按「從對好的照片」"
                      "在已經對好的照片上點同一個特徵（flake 的角、髒點都可以）。")
        tr = WrapRow(f, bg=T.CARD, padx=4)
        tr.pack(fill="x", pady=(2, 2))
        self.align_tour_btn = ttk.Button(tr, text="◎ 一步一步帶我對位", style=f"{KEY}.Small.TButton",
                                         command=lambda: self.app.start_align_tour())
        tr.add(self.align_tour_btn)
        rr = tk.Frame(f, bg=T.CARD)
        rr.pack(fill="x", pady=(0, 2))
        tk.Label(rr, text="對照的照片", bg=T.CARD, fg=T.TEXT, font=T.font(9)).pack(side="left", padx=(0, 4))
        self.ref_var = tk.StringVar()
        self.ref_cb = ttk.Combobox(rr, textvariable=self.ref_var, state="readonly", width=18)
        self.ref_cb.pack(side="left", fill="x", expand=True)
        self.pt_rows = []
        self.pt_btns = []                  # 每一點：(在照片上點選, 從設計圖, x 欄, y 欄)（導覽要一個一個指）
        self.pt_ref_btns = []              # v0.55：每一點的「從對好的照片」
        # v0.64：4 點的表畫在一個 Canvas 上（point_table.PointTable；原本 4 × 14 = 56 個元件）：點按鈕那一格 = 按那個按鈕，
        # 點 x / y 那一格才放輸入框。按鈕、pixel 標籤、輸入框都還在（pt_rows / pt_btns / pt_ref_btns 照舊，導覽一個一個指只閃那一格）
        from .point_table import PointTable
        self.pt_table = PointTable(f)
        self.pt_table.pack(fill="x", pady=2)

        def _binds(ent, i):
            ent.bind("<FocusOut>", lambda ev, i=i: self.read_point_um(i))
            ent.bind("<Return>", lambda ev, i=i: self.read_point_um(i))
        for i in range(4):
            vx, vy = tk.StringVar(), tk.StringVar()
            pxl, (b_pt, b_um, b_ref), ex, ey = self.pt_table.add_row(
                ("點 " + str(i + 1)) if i < 3 else "檢查點（選填）",
                (lambda i=i: self.start_mode("pt", i), lambda i=i: self.start_mode("pick_um", i),
                 lambda i=i: self.start_mode("pick_ref", i)),
                vx, vy, f"{KEY}.Small.TButton", lambda ent, i=i: _binds(ent, i))
            self.pt_ref_btns.append(b_ref)
            self.pt_rows.append((pxl, vx, vy))
            self.pt_btns.append((b_pt, b_um, ex, ey))
        self.snap_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(f, text="吸附到最近的 marker 中心（金色）", variable=self.snap_var,
                        style=f"{KEY}.TCheckbutton").pack(anchor="w", pady=(4, 0))
        r3 = WrapRow(f, bg=T.CARD, padx=4)
        r3.pack(fill="x", pady=(6, 0))
        r3.add(ttk.Button(r3, text="✓ 計算對位", style=f"{KEY}.Accent.TButton", command=self.solve_alignment))
        r3.add(ttk.Button(r3, text="⟷ 比例尺", style=f"{KEY}.Small.TButton", command=lambda: self.start_mode("scalebar")))
        f = outer
        self.check_box = tk.Frame(f, bg=T.CARD)
        self.check_box.pack(fill="x", pady=(6, 0))
        self.open_points(bool(self.st.get("pts_open", False)), save=False)
        self._sec(f, "照片顯示")
        self.alpha_var = tk.DoubleVar(value=1.0)
        self.alpha_scale = ttk.Scale(f, from_=0.15, to=1.0, variable=self.alpha_var, command=lambda v: self._set_alpha())
        self.alpha_scale.pack(fill="x")
        self._hint(f, "照片透明度（看設計圖和照片對得準不準）")
        # v0.43：亮度、對比（只改畫面上的樣子，看淡的 flake 比較清楚）
        bc = tk.Frame(f, bg=T.CARD)
        bc.pack(fill="x", pady=(4, 0))
        self.bright_var, self.contrast_var = tk.DoubleVar(value=1.0), tk.DoubleVar(value=1.0)
        for lab, var in (("亮度", self.bright_var), ("對比", self.contrast_var)):
            tk.Label(bc, text=lab, bg=T.CARD, fg=T.TEXT, font=T.font(9)).pack(side="left")
            ttk.Scale(bc, from_=0.4, to=2.5, variable=var, command=lambda v: self._set_bc()).pack(
                side="left", fill="x", expand=True, padx=(4, 8))

    # ---- 3 描 flake
    def _panel_trace(self, f):
        self._sec(f, "要描的是", 4)
        r = tk.Frame(f, bg=T.CARD)
        r.pack(fill="x")
        tk.Label(r, text="材料", bg=T.CARD, anchor="w").pack(side="left", padx=(0, 6))
        self.mat_var = tk.StringVar(value=self.st.get("material", "graphene"))
        self.mat_cb = ttk.Combobox(r, textvariable=self.mat_var, values=self._materials(), width=14)
        self.mat_cb.pack(side="left", fill="x", expand=True)
        self.role_var = tk.StringVar(value=FLAKE_ROLES["target"])
        ttk.Combobox(f, textvariable=self.role_var, values=list(FLAKE_ROLES.values()), state="readonly").pack(
            fill="x", pady=(4, 0))
        self.layer_hint = self._hint(f, "")
        self.mat_var.trace_add("write", lambda *x: self._update_layer_hint())
        self._update_layer_hint()
        self._sec(f, "工具")
        r2 = WrapRow(f, bg=T.CARD, padx=4)
        r2.pack(fill="x")
        r2.add(ttk.Button(r2, text="✏ 描多邊形", style=f"{KEY}.Ghost.TButton", command=lambda: self.start_mode("poly", "flake")))
        r2.add(ttk.Button(r2, text="✧ 魔術棒", style=f"{KEY}.Ghost.TButton", command=lambda: self.start_mode("wand")))
        self._hint(f, "✏：一點一點點，雙擊或 Enter 結束、Backspace 刪最後一點、Esc 取消。✧：在 flake 上點一下。")
        r3 = tk.Frame(f, bg=T.CARD)
        r3.pack(fill="x", pady=(4, 0))
        tk.Label(r3, text="魔術棒容許度", bg=T.CARD, font=T.font(9)).pack(side="left")
        self.tol_var = tk.DoubleVar(value=float(self.st.get("wand_tol", 12)))
        ttk.Scale(r3, from_=3, to=40, variable=self.tol_var).pack(side="left", fill="x", expand=True, padx=6)
        self.tol_lab = tk.Label(r3, text="", bg=T.CARD, fg=T.MUTED, font=T.font(9), width=3)
        self.tol_lab.pack(side="left")
        self.tol_var.trace_add("write", lambda *x: self.tol_lab.configure(text=f"{self.tol_var.get():.0f}"))
        self.tol_lab.configure(text=f"{self.tol_var.get():.0f}")
        # v0.18：框選一塊範圍 → 自動找 flake、用 OM 顏色校正挑目標厚度
        self._sec(f, "框選找 flake")
        from .widgets import Flow
        fr = Flow(f, bg=T.CARD, padx=2)
        fr.pack(fill="x")
        g = fr.group()
        tk.Label(g, text="目標厚度", bg=T.CARD, font=T.font(9)).pack(side="left")
        self.find_min_var = tk.StringVar(value=str(self.st.get("find_min", "")))
        self.find_max_var = tk.StringVar(value=str(self.st.get("find_max", "")))
        ttk.Entry(g, textvariable=self.find_min_var, width=5).pack(side="left", padx=(4, 2))
        tk.Label(g, text="–", bg=T.CARD).pack(side="left")
        ttk.Entry(g, textvariable=self.find_max_var, width=5).pack(side="left", padx=(2, 2))
        tk.Label(g, text="nm", bg=T.CARD, fg=T.MUTED, font=T.font(9)).pack(side="left")
        rf = WrapRow(f, bg=T.CARD, padx=4)
        rf.pack(fill="x", pady=(4, 0))
        self.find_btn = rf.add(ttk.Button(rf, text="⬚ 框選找 flake", style=f"{KEY}.Ghost.TButton",
                                          command=lambda: self.start_mode("boxfind")))
        self._hint(f, "在照片上拖一個框：框裡和基板顏色不一樣的區域自動描好、用下面的 OM 校正估厚度，"
                      "在目標厚度裡的先勾好，確認後加入（之後可以拖頂點調整）。空白 = 不限厚度。")
        self._find_preview = []
        self._box = None
        self._sec(f, "Raman mapping")
        rm = WrapRow(f, bg=T.CARD, padx=4)
        rm.pack(fill="x")
        rm.add(ttk.Button(rm, text="⌗ 疊 Raman mapping", style=f"{KEY}.Ghost.TButton", command=self.raman_overlay))
        self._hint(f, "把 Raman 頁畫好的分布圖放到照片上（拖曳或兩點對齊）；放好後可以拿描好的 flake 當 Raman 的區域，"
                      "Raman 頁的「底圖」也能選 OM 照片。")
        self._sec(f, "外面的 flake")
        r4 = WrapRow(f, bg=T.CARD, padx=4)
        r4.pack(fill="x")
        r4.add(ttk.Button(r4, text="⌕ 自動找（這張照片）", style=f"{KEY}.Ghost.TButton", command=self.auto_others))
        self.others_all_btn = r4.add(ttk.Button(r4, text="⌕ 全部照片一起找", style=f"{KEY}.Ghost.TButton",
                                                command=self.auto_others_all))
        self._hint(f, "照片裡顏色和基板不一樣的地方都會被標成「外面的 flake」（marker、已經描的不算）；不要的可以刪。"
                      "「全部照片一起找」：每個地方用最清楚（倍率最高）的那張照片找，髒點、小 flake 都標出來，繞線會避開。")
        self.av.build(f)
        FF.build_dirt_section(self, f)                    # v0.48：髒東西（氣泡、殘膠）
        self._sec(f, "已經描好的")
        lf = tk.Frame(f, bg=T.CARD)
        lf.pack(fill="x")
        self.flake_tree = ttk.Treeview(lf, columns=("name", "layer", "role", "area"), show="headings", height=6,
                                       style=f"{KEY}.Treeview", selectmode="browse")
        for c, t, w in (("name", "名稱", 80), ("layer", "圖層", 44), ("role", "用途", 60), ("area", "µm²", 56)):
            self.flake_tree.heading(c, text=t)
            self.flake_tree.column(c, width=T.px(w), anchor="w", stretch=c == "name")
        from .widgets import tree_tools                    # v0.78：點欄位名稱排序、Ctrl+C 複製
        tree_tools(self.flake_tree, lambda n: self.app.status(f"已複製 {n} 列（可以貼到 Excel）", "ok"))
        self.flake_tree.pack(fill="x")
        self.flake_tree.bind("<<TreeviewSelect>>", lambda e: self._pick_flake_row())
        from .widgets import EmptyHint                     # v0.40
        self._flake_hint = EmptyHint(self.flake_tree, "還沒有描好的 flake\n用上面的工具在照片上描一片")
        r5 = WrapRow(f, bg=T.CARD, padx=4)
        r5.pack(fill="x", pady=(4, 0))
        r5.add(ttk.Button(r5, text="刪除", style=f"{KEY}.Danger.TButton", command=self.delete_selected))
        r5.add(ttk.Button(r5, text="刪除全部外面的", style=f"{KEY}.Danger.TButton", command=self.delete_others))
        r5.add(ttk.Button(r5, text="▤ 圖層表…", style=f"{KEY}.Small.TButton", command=self.open_layers))
        r5.add(FH.attach(ttk.Button(r5, text="讀 CSV…", style=f"{KEY}.Small.TButton", command=self.import_csv),
                         "engauge_csv"))
        # v0.17：OM 顏色估厚度（實驗室自己的校正：OM 對比 + AFM 厚度）
        self._sec(f, "厚度（OM 顏色）")
        from .flake_find_ui import setup_values
        sr = tk.Frame(f, bg=T.CARD)
        sr.pack(fill="x", pady=(0, 4))
        tk.Label(sr, text="顯微鏡設定", bg=T.CARD, font=T.font(9)).pack(side="left")
        self.setup_var = tk.StringVar(value=self.st.get("om_setup", "預設"))
        self.setup_cb = ttk.Combobox(sr, textvariable=self.setup_var, values=setup_values(self.st.get("om_setups", [])),
                                     state="readonly", width=12)
        self.setup_cb.pack(side="left", fill="x", expand=True, padx=(6, 0))
        self.setup_cb.bind("<<ComboboxSelected>>", lambda e: self.setup_changed())
        r6 = WrapRow(f, bg=T.CARD, padx=4)
        r6.pack(fill="x")
        self.om_btn = ttk.Button(r6, text="◐ 估厚度", style=f"{KEY}.Ghost.TButton", command=self.om_estimate)
        r6.add(self.om_btn)
        r6.add(ttk.Button(r6, text="＋ 加入校正…", style=f"{KEY}.Small.TButton", command=self.om_add_point))
        self.om_lab = fit_label(tk.Label(f, text="選一片描好的 flake 按「◐ 估厚度」。第一次用：先拿幾片 AFM 量過的，"
                                                 "按「＋ 加入校正」填 AFM 厚度。", bg=T.CARD, fg=T.MUTED, font=T.font(9),
                                         anchor="w", justify="left"), 14)
        self.om_lab.pack(fill="x", pady=(4, 0))

    # ---- 4 電極
    def _panel_electrode(self, f):
        self._sec(f, "contact", 4)
        # v0.36：新的 contact 陣列先設定好再放（會記住）
        na = self.new_array_params()
        # v0.64：數量、寬、間距、長、角度、末端圓角平常收起來（24 個元件），旁邊一行寫目前的數字；點那一列打開（會記住）
        nh = self.na_head = tk.Frame(f, bg=T.CARD, cursor="hand2")
        nh.pack(fill="x")
        self.na_btn = ttk.Button(nh, text="▸ 新的 contact 陣列", style=f"{KEY}.Small.TButton", command=self.toggle_na)
        self.na_btn._tip_label = "▸ 新的 contact 陣列"
        self.na_btn._tip_text = "新的 contact 陣列的數量、寬、間距、長、角度、末端圓角（放之前先設好，會記住）：點這一列打開 / 收起"
        self.na_btn.pack(side="left")
        self.na_sum = fit_label(tk.Label(nh, text="", bg=T.CARD, fg=T.MUTED, font=T.font(9), anchor="w", justify="left"), 4)
        self.na_sum.pack(side="left", fill="x", expand=True, padx=(6, 0))
        self.na_box = tk.Frame(f, bg=T.CARD)
        self.na_box._fold_skip = lambda: not self._na_open
        self._na_open = False
        f_outer, f = f, self.na_box
        nr = WrapRow(f, bg=T.CARD, padx=8)
        nr.pack(fill="x")
        self.na_vars = {}
        for k, lab, unit, wd in (("n", "數量", "條", 4), ("w", "寬", "µm", 6), ("s", "間距", "µm", 6), ("L", "長", "µm", 6),
                                 ("angle", "角度", "°", 6), ("r", "末端圓角", "µm", 5)):
            cell = tk.Frame(nr, bg=T.CARD)
            tk.Label(cell, text=lab, bg=T.CARD, fg=T.TEXT, font=T.font(9)).pack(side="left")
            v = tk.StringVar(value=f"{na[k]:g}")
            e = ttk.Entry(cell, textvariable=v, width=wd)
            e.pack(side="left", padx=(3, 2))
            e.bind("<FocusOut>", lambda ev: self._save_new_array())
            e.bind("<Return>", lambda ev: self._save_new_array())
            tk.Label(cell, text=unit, bg=T.CARD, fg=T.MUTED, font=T.font(8)).pack(side="left")
            self.na_vars[k] = v
            nr.add(cell)
        self.na_vars["trim"] = tk.BooleanVar(value=bool(na["trim"]))
        ttk.Checkbutton(f, text="放好裁到 flake 邊緣", variable=self.na_vars["trim"],
                        style=f"{KEY}.TCheckbutton", command=self._save_new_array).pack(anchor="w")
        self._hint(f, "勾著：長度 = 到 flake 邊緣 + 超出量；不勾 = 用上面的長。")
        f = f_outer
        from .widgets import row_toggle
        row_toggle(nh, self.toggle_na)
        self.toggle_na(bool(self.st.get("na_open", False)), save=False)
        r = WrapRow(f, bg=T.CARD, padx=4)
        r.pack(fill="x")
        r.add(ttk.Button(r, text="＋ contact 陣列", style=f"{KEY}.Ghost.TButton", command=lambda: self.add_array(ask=True)))
        r.add(ttk.Button(r, text="▦ 樣板…", style=f"{KEY}.Ghost.TButton", command=self.open_templates))
        r.add(ttk.Button(r, text="✏ 自己畫電極", style=f"{KEY}.Small.TButton", command=lambda: self.start_mode("poly", "free")))
        self._hint(f, "選了 contact 陣列以後，右邊可以打數字（數量、寬、間距、長、角度、中心、末端圓角）；"
                      "畫布上拖曳移動、圓點旋轉、拉每條的外端改長度。末端圓角：樣品上那一端做圓的（曝光不容易 cracking 連在一起）。")
        FF.build_comb_row(self, f)                        # v0.48：沿長邊排一排
        self._sec(f, "往外的引線")
        g = tk.Frame(f, bg=T.CARD)
        g.pack(fill="x")
        self.taper_vars = {}
        rows = (("w1", "d1", "寬度 µm", "在距離 µm"), ("w2", "d2", "最後寬度 µm", "在距離 µm"))
        for i, (kw, kd, tw, td) in enumerate(rows):
            tk.Label(g, text=tw, bg=T.CARD, font=T.font(9)).grid(row=i, column=0, sticky="w")
            vw = tk.StringVar(value=f"{self.d['taper'][kw]:g}")
            ttk.Entry(g, textvariable=vw, width=6).grid(row=i, column=1, padx=3)
            tk.Label(g, text=td, bg=T.CARD, font=T.font(9)).grid(row=i, column=2, sticky="w")
            vd = tk.StringVar(value=f"{self.d['taper'][kd]:g}")
            ttk.Entry(g, textvariable=vd, width=6).grid(row=i, column=3, padx=3)
            self.taper_vars[kw], self.taper_vars[kd] = vw, vd
        self._hint(f, "contact 本身的寬度（flake 上 1–3 µm）往外漸寬；預設 60 µm 外約 7 µm、200 µm 外 12 µm。")
        tk.Label(f, text="U 形（包住外圍引線的尖端）", bg=T.CARD, font=T.font(9, "bold"), anchor="w").pack(fill="x", pady=(6, 0))
        g2 = WrapRow(f, bg=T.CARD, padx=4)                    # 欄位窄、字比較寬的時候第二組換到下一行（v0.121.0 雲端 Mac：「邊框寬」的框被切掉）
        g2.pack(fill="x")
        self.land_vars = {}
        for k, t in (("L", "沿引線包多長 µm"), ("b", "邊框寬 µm")):
            lab = tk.Label(g2, text=t, bg=T.CARD, font=T.font(9))
            lab._wrap_head = True                             # 名稱和它的框一起換行
            g2.add(lab)
            v = tk.StringVar(value=f"{self.d['landing'][k]:g}")
            g2.add(ttk.Entry(g2, textvariable=v, width=6))
            self.land_vars[k] = v
        g3 = tk.Frame(f, bg=T.CARD)                       # v0.49：接法（U 形包住 / 直接疊上去）
        g3.pack(fill="x", pady=(2, 0))
        tk.Label(g3, text="接法", bg=T.CARD, font=T.font(9)).grid(row=0, column=0, sticky="w")
        self.land_mode_var = tk.StringVar(value=LAND_MODES.get((self.d.get("landing") or {}).get("mode") or "U"))
        lcb = ttk.Combobox(g3, textvariable=self.land_mode_var, values=list(LAND_MODES.values()), state="readonly", width=13)
        lcb.grid(row=0, column=1, padx=3, sticky="w")
        lcb.bind("<<ComboboxSelected>>", lambda e: self._land_mode_picked())
        tk.Label(g3, text="重疊 µm", bg=T.CARD, font=T.font(9)).grid(row=1, column=0, sticky="w")
        v_ov = tk.StringVar(value=f"{float((self.d.get('landing') or {}).get('ov', E.DEFAULT_LANDING['ov'])):g}")
        ttk.Entry(g3, textvariable=v_ov, width=6).grid(row=1, column=1, padx=3, sticky="w")
        self.land_vars["ov"] = v_ov
        for v in list(self.taper_vars.values()) + list(self.land_vars.values()):
            v.trace_add("write", lambda *x: self._read_lead_params())
        FF.build_fab_section(self, f)                     # v0.48：曝光、外圍間距、marker 規則
        self._sec(f, "建議路線")
        r2 = WrapRow(f, bg=T.CARD, padx=4)
        r2.pack(fill="x")
        r2.add(ttk.Button(r2, text="⊹ 建議路線…", style=f"{KEY}.Accent.TButton", command=self.suggest_routes))
        r2.add(ttk.Button(r2, text="清除路線", style=f"{KEY}.Small.TButton", command=self.clear_routes))
        self._hint(f, "避開外面的 flake、轉彎不超過 22.5°、引線之間保持間距（lift-off 才不會黏在一起）。"
                      "套用前會顯示外面的 flake 和安全距離；套用後每條都可以拖點編輯。")
        g4 = tk.Frame(f, bg=T.CARD)                       # v0.49：轉角圓弧、避開另一片要接的 flake
        g4.pack(fill="x", pady=(2, 0))
        tk.Label(g4, text="轉角圓弧 µm", bg=T.CARD, font=T.font(9)).pack(side="left")
        self.round_var = tk.StringVar(value=f"{float((self.d.get('route') or {}).get('round') or 0):g}")
        e4 = ttk.Entry(g4, textvariable=self.round_var, width=6)
        e4.pack(side="left", padx=3)
        e4.bind("<FocusOut>", lambda ev: self._route_round_changed())
        e4.bind("<Return>", lambda ev: self._route_round_changed())
        self.avoid_other_var = tk.BooleanVar(value=bool((self.d.get("route") or {}).get("avoid_other_targets", True)))
        ttk.Checkbutton(f, text="引線盡量不經過另一片要接的 flake", variable=self.avoid_other_var, style=f"{KEY}.TCheckbutton",
                        command=self._avoid_other_changed).pack(anchor="w")
        self.route_lab = fit_label(tk.Label(f, text="", bg=T.CARD, fg=T.MUTED, font=T.font(9), anchor="w",
                                            justify="left"), 14)
        self.route_lab.pack(fill="x", pady=(4, 0))

    # ---- 5 匯出
    def _panel_export(self, f):
        self._sec(f, "存到", 4)
        self.dest_var = tk.StringVar()
        self.dest_cb = ttk.Combobox(f, textvariable=self.dest_var, state="readonly")
        self.dest_cb.pack(fill="x")
        self.dest_cb.bind("<Button-1>", lambda e: self._fill_dest(), add="+")
        self.dest_cb.bind("<<ComboboxSelected>>", lambda e: self._dest_changed())
        r = WrapRow(f, bg=T.CARD, padx=4)
        r.pack(fill="x", pady=(4, 0))
        r.add(FH.attach(ttk.Button(r, text="選資料夾…", style=f"{KEY}.Small.TButton", command=self.pick_dest),
                        "export_dest", folder=True))
        self.dest_lab = fit_label(tk.Label(f, text="", bg=T.CHIP, fg=T.MUTED, font=T.font(8), anchor="w",
                                           justify="left", padx=6, pady=3), 14)
        self.dest_lab.pack(fill="x", pady=(4, 0))
        self._hint(f, "選樣品 → 存在樣品資料夾的 flake_design 裡（樣品頁的俯視圖會讀 CSV）。")
        self._sec(f, "檔名")
        self.base_var = tk.StringVar()
        ttk.Entry(f, textvariable=self.base_var).pack(fill="x")
        self._sec(f, "要輸出的")
        self.opt_vars = {}
        for k, t, tip, dv in (("csv", "flake 輪廓 CSV", "flake 輪廓存成 CSV（Engauge 格式），樣品頁的俯視圖會讀", True),
                              ("per_layer", "每種金屬分開的檔案", "10 / 11 / 12 這些金屬層各存一份 DXF / GDS", False),
                              ("others", "包含外面的 flake", "外面的 flake 也輸出（放在另一個圖層）", False)):
            v = tk.BooleanVar(value=bool(self.st.get("opt_" + k, dv)))
            cb_ = ttk.Checkbutton(f, text=t, variable=v, style=f"{KEY}.TCheckbutton")   # 字短一點：窄的欄位不會被切掉
            cb_._tip_text = tip
            cb_.pack(anchor="w")
            self.opt_vars[k] = v
        for k, t, tip, dv in (("keep_cells", "保留區塊（SREF / AREF）", "GDS 裡區塊是區塊（KLayout 看得到 cell 樹），不拆成多邊形", False),
                              ("rulers", "尺規輸出到標註層", "留在畫面上的尺規變成 63/0 的線和長度文字（不曝光用）", False)):
            v = tk.BooleanVar(value=bool(self.st.get("opt_" + k, dv)))       # v0.43
            cb_ = ttk.Checkbutton(f, text=t, variable=v, style=f"{KEY}.TCheckbutton")
            cb_._tip_text = tip
            cb_.pack(anchor="w")
            self.opt_vars[k] = v
        dr_ = tk.Frame(f, bg=T.CARD)
        dr_.pack(fill="x", pady=(2, 0))
        tk.Label(dr_, text="資料庫單位", bg=T.CARD, font=T.font(9)).pack(side="left")
        self.dbu_var = tk.StringVar(value=self.st.get("dbu_label") or "1 nm")
        ttk.Combobox(dr_, textvariable=self.dbu_var, values=["0.1 nm", "1 nm", "10 nm"], state="readonly",
                     width=7).pack(side="left", padx=(4, 0))
        self._hint(f, "一定會輸出：整張設計圖 DXF（R12，和 marker_A 一樣的圖層名稱）＋ GDS（1 nm）＋ 設計檔（之後可以再開來改）。")
        # v0.17：設計規則檢查（匯出前自動跑；有錯誤會先問）
        self._sec(f, "設計規則檢查")
        from .widgets import Flow
        from ..layout.drc import DEFAULTS
        dr = Flow(f, bg=T.CARD, padx=2)                    # 窄的時候兩組自動換行（不會被切掉）
        dr.pack(fill="x")
        self.drc_w_var = tk.StringVar(value=str(self.st.get("drc_w", DEFAULTS["min_width"])))
        self.drc_s_var = tk.StringVar(value=str(self.st.get("drc_s", DEFAULTS["min_space"])))
        for text, var in (("最小線寬", self.drc_w_var), ("最小間距", self.drc_s_var)):
            g = dr.group()
            tk.Label(g, text=text, bg=T.CARD, font=T.font(9)).pack(side="left")
            ttk.Entry(g, textvariable=var, width=5).pack(side="left", padx=(2, 2))
            tk.Label(g, text="µm", bg=T.CARD, fg=T.MUTED, font=T.font(9)).pack(side="left", padx=(0, 6))
        r1 = WrapRow(f, bg=T.CARD, padx=4)
        r1.pack(fill="x", pady=(4, 0))
        self.drc_btn = ttk.Button(r1, text="⌕ 檢查", style=f"{KEY}.Small.TButton", command=self.run_drc)
        r1.add(self.drc_btn)
        self.drc_lab = fit_label(tk.Label(f, text="匯出前會自動檢查：線太細、間距太小、短路、壓到外面的 flake、超出晶片。",
                                          bg=T.CARD, fg=T.MUTED, font=T.font(9), anchor="w", justify="left"), 14)
        self.drc_lab.pack(fill="x", pady=(2, 0))
        r2 = WrapRow(f, bg=T.CARD, padx=4)
        r2.pack(fill="x", pady=(8, 0))
        r2.add(ttk.Button(r2, text="⇑ 匯出", style=f"{KEY}.Accent.TButton", command=self.export_checked))
        r2.add(ttk.Button(r2, text="在 KLayout 開啟", style=f"{KEY}.Ghost.TButton", command=self.open_klayout))
        self.export_lab = fit_label(tk.Label(f, text="", bg=T.CARD, fg=T.MUTED, font=T.font(9), anchor="w",
                                             justify="left"), 14)
        self.export_lab.pack(fill="x", pady=(6, 0))
        self.last_export = None

    # ---------------------------------------------------------------- 中：畫布
    def _build_center(self, p):
        a = self.a
        bar = tk.Frame(p, bg=T.SUBTLE, padx=6, pady=4)
        bar.pack(fill="x")
        from .flake_menu import build as build_menu       # v0.48：選單列（照 KLayout 分類：檔案、編輯、顯示…）
        self.menu_row = build_menu(self, bar)
        # v0.41：分頁式工具列（檢視｜畫圖｜編輯｜量測｜匯出），常用的（步驟欄、選取、平移、復原）一直都在
        FMo.build_toolbar(self, bar).pack(fill="x", pady=(2, 3))    # v0.50：工具列（像 KLayout：選取、移動、局部、量距離…）
        from .flake_ribbon import Ribbon
        rb = self.ribbon = Ribbon(bar, a["main"], on_change=self._ribbon_changed, initial=self.st.get("ribbon_tab", "view"))
        rb.pack(fill="x")
        tb = rb.top
        self.tool_btns = {}
        tb.add(ttk.Button(tb, text="◧ 步驟欄", style=f"{KEY}.Small.TButton", command=self.toggle_left), compact="◧")
        self.mini_btns = {}                                 # v0.50：視窗很矮、工具列收起來時才出現的模式小按鈕
        for k, t, c in (("select", "↖ 選取", "↖"), ("move", "✣ 移動", "✣"), ("partial", "⬚ 局部", "⬚"),
                        ("pan", "✥ 平移", "✥")):
            self.mini_btns[k] = tb.add(ttk.Button(tb, text=t, style=f"{KEY}.Small.TButton",
                                                  command=lambda k=k: self.start_mode(k)), compact=c)
        tb.add(ttk.Button(tb, text="↶", width=3, style=f"{KEY}.Small.TButton", command=self.undo))
        tb.add(ttk.Button(tb, text="↷", width=3, style=f"{KEY}.Small.TButton", command=self.redo))
        tb.add(ttk.Button(tb, text="⌘ 快捷鍵", style=f"{KEY}.Small.TButton", command=lambda: FE.open_shortcuts(self)),
               side="right", compact="⌘")                     # v0.39：快捷鍵表
        rb.finish()
        self.toolbar.set_short(True)                        # 先當成矮的（小按鈕在）；視窗量好大小後 _fit 決定
        self.toolbar.after_idle(self.toolbar._fit)
        # ---- 檢視
        tv = rb.page("view")
        tv.add(ttk.Button(tv, text="⤢ 全部", style=f"{KEY}.Small.TButton", command=self.zoom_all), compact="⤢")
        tv.add(ttk.Button(tv, text="◎ 樣品", style=f"{KEY}.Small.TButton", command=self.zoom_sample), compact="◎")
        # v0.38：視角上一步 / 下一步、書籤
        tv.add(ttk.Button(tv, text="◀", width=3, style=f"{KEY}.Small.TButton", command=self.view_back))
        tv.add(ttk.Button(tv, text="▶", width=3, style=f"{KEY}.Small.TButton", command=self.view_forward))
        self.view_btn = tv.add(ttk.Button(tv, text="★ 視角", style=f"{KEY}.Small.TButton",
                                          command=lambda: FX.view_menu(self, self.view_btn)), compact="★")
        # v0.43：剖面、3D、第二個視窗、寫場、格點種類 → v0.55 收進「⋯ 更多 ▾」（切到 Flake 少排一些元件、工具列矮一點）
        mv = self._more(tv)
        mv.button("⊟ 剖面", lambda: self.start_mode("section"))
        mv.button("◈ 3D", lambda: FM.show_3d(self))
        mv.button("◫ 第二個視窗", lambda: FM.open_second_view(self))
        mv.button("◩ 參考圖…", lambda: FF.open_reference(self))          # v0.49：不用對位的參考圖，放旁邊看
        mv.sep()
        self.field_var = mv.combo("寫場", FM.FIELDS, str(int(float(self.st.get("write_field") or 0))), self._field_picked)
        self.grid_kind_var = mv.combo("格點種類", FM.GRID_KINDS, self.st.get("grid_kind") or "square",
                                      self._grid_kind_picked)
        # v0.63：照片 / 範本 / flake / 電極 / 填色 / 髒東西 的顯示勾選收進「◉ 顯示 ▾」（原本 6 個勾選框；選單列「顯示」也有）
        self.vis_vars = {}
        self.vis_menu = tk.Menu(self.frame, tearoff=0)
        for k, t in (("photo", "照片"), ("template", "範本"), ("flake", "flake"), ("electrode", "電極"), ("fill", "填色"),
                     ("dirt", "髒東西")):
            v = tk.BooleanVar(value=self.show[k])
            self.vis_vars[k] = v
            self.vis_menu.add_checkbutton(label=t, variable=v, command=self._vis_changed)
        self.vis_btn = tv.add(ttk.Button(tv, text="◉ 顯示 ▾", style=f"{KEY}.Small.TButton", command=self._post_vis),
                              side="right", compact="◉")
        # ---- 畫圖
        td = rb.page("draw")
        # v0.37：畫矩形 / 多邊形、打座標加形狀；新增到哪一層（沒選 = 新增完再問）
        td.add(ttk.Button(td, text="▭ 矩形", style=f"{KEY}.Small.TButton", command=lambda: self.start_mode("rect")),
               compact="▭")
        td.add(ttk.Button(td, text="⬠ 多邊形", style=f"{KEY}.Small.TButton",
                          command=lambda: self.start_mode("poly", "free")), compact="⬠")
        td.add(ttk.Button(td, text="〰 路徑", style=f"{KEY}.Small.TButton", command=lambda: self.start_mode("path")),
               compact="〰")
        td.add(ttk.Button(td, text="A 文字…", style=f"{KEY}.Small.TButton", command=lambda: FX.open_text_dialog(self)),
               compact="A")                                   # v0.38
        td.add(ttk.Button(td, text="⌨ 打座標…", style=f"{KEY}.Small.TButton", command=self.open_shape_dialog),
               compact="⌨")
        nl = tk.Frame(td, bg=T.SUBTLE)
        tk.Label(nl, text="新增到", bg=T.SUBTLE, fg=T.TEXT, font=T.font(9)).pack(side="left")
        self.new_layer_var = tk.StringVar(value=FS.ASK)
        self.new_layer_cb = ttk.Combobox(nl, textvariable=self.new_layer_var, state="readonly", width=14)
        self.new_layer_cb.pack(side="left", padx=(4, 0))
        self.new_layer_cb.bind("<<ComboboxSelected>>", lambda e: self._new_layer_picked())
        td.add(nl)
        from ..layout import combine as CB_                 # v0.53：組合方式（照 KLayout 的 Add / Merge / Erase / Mask / Diff）
        cm = tk.Frame(td, bg=T.SUBTLE)
        tk.Label(cm, text="組合", bg=T.SUBTLE, fg=T.TEXT, font=T.font(9)).pack(side="left")
        self.combine_var = tk.StringVar(value=CB_.NAMES[FX.combine_mode(self)])
        self.combine_cb = ttk.Combobox(cm, textvariable=self.combine_var, state="readonly", width=5,
                                       values=[n for _, n, _ in CB_.MODES])
        self.combine_cb.pack(side="left", padx=(4, 0))
        self.combine_cb.bind("<<ComboboxSelected>>", lambda e: FX.set_combine_mode(
            self, next((k for k, n, _ in CB_.MODES if n == self.combine_var.get()), "add")))
        td.add(cm)
        gc = tk.Frame(td, bg=T.SUBTLE)                    # 格點、路徑寬
        tk.Label(gc, text="格點", bg=T.SUBTLE, fg=T.TEXT, font=T.font(9)).pack(side="left")
        self.grid_var = tk.StringVar(value=self._grid_text())
        gcb = ttk.Combobox(gc, textvariable=self.grid_var,
                           values=["關"] + [self.auto_grid_label(v) for v in self.AUTO_GRID_CHOICES] +
                                  ["0.01", "0.1", "0.5", "1", "5", "10"], width=8)
        gcb.pack(side="left", padx=(4, 2))
        self.grid_cb = gcb
        gcb.bind("<<ComboboxSelected>>", lambda e: self._grid_picked())
        gcb.bind("<Return>", lambda e: self._grid_picked())
        tk.Label(gc, text="µm", bg=T.SUBTLE, fg=T.TEXT, font=T.font(9)).pack(side="left")
        td.add(gc)
        pw = tk.Frame(td, bg=T.SUBTLE)
        tk.Label(pw, text="路徑寬", bg=T.SUBTLE, fg=T.TEXT, font=T.font(9)).pack(side="left")
        self.path_w_var = tk.StringVar(value=f"{float(self.st.get('path_w') or 2.0):g}")
        ttk.Entry(pw, textvariable=self.path_w_var, width=5).pack(side="left", padx=(4, 2))
        tk.Label(pw, text="µm", bg=T.SUBTLE, fg=T.TEXT, font=T.font(9)).pack(side="left")
        td.add(pw)
        from ..layout import offset as _O                     # v0.41：新畫的路徑用哪一種端點
        pe = tk.Frame(td, bg=T.SUBTLE)
        tk.Label(pe, text="端點", bg=T.SUBTLE, fg=T.TEXT, font=T.font(9)).pack(side="left")
        ends0 = self.st.get("path_ends") if self.st.get("path_ends") in ("flat", "square", "round") else "flat"
        self.path_ends_var = tk.StringVar(value=PATH_ENDS_SHORT[ends0])
        self.path_ends_cb = ttk.Combobox(pe, textvariable=self.path_ends_var, values=list(PATH_ENDS_SHORT.values()),
                                         state="readonly", width=5)
        self.path_ends_cb.pack(side="left", padx=(4, 0))
        self.path_ends_cb.bind("<<ComboboxSelected>>", lambda e: self._path_ends_picked())
        td.add(pe)
        # v0.42：對稱畫、打下一點、變數
        npf = tk.Frame(td, bg=T.SUBTLE)
        tk.Label(npf, text="下一點", bg=T.SUBTLE, fg=T.TEXT, font=T.font(9)).pack(side="left")
        self.next_pt_var = tk.StringVar()
        self.next_pt_e = ttk.Entry(npf, textvariable=self.next_pt_var, width=12)
        self.next_pt_e.pack(side="left", padx=(4, 0))
        self.next_pt_e.bind("<Return>", lambda e: self._next_pt_enter())
        self.next_pt_e._tip_text = ("畫矩形 / 多邊形 / 路徑時打座標：x, y（絕對）、@dx, dy（相對上一點）、@長度<角度；"
                                    "可以用公式和變數；空白按 Enter = 結束")
        td.add(npf)
        self.angle_var = self._ribbon_combo(td, "角度", FM.ANGLE_LOCKS, self.st.get("angle_lock") or "any",
                                            self._angle_picked, 5)
        # v0.55：很少用的收進「⋯ 更多 ▾」：區塊、變數、曲線、對稱、匯入圖形
        md = self._more(td)
        md.button("∿ 曲線", lambda: self.start_mode("path", "curve"))       # v0.43：曲線（平滑 / 三點圓弧）
        self.curve_var = md.combo("曲線", {"spline": "平滑", "arc": "三點圓弧"}, self.st.get("curve_kind") or "spline",
                                  self._curve_picked)
        self.sym_var = md.combo("對稱", FD.SYM_MODES, self.st.get("sym") or "off", lambda k: self._sym_picked())
        md.sep()
        md.button("▣ 區塊…", lambda: FX.open_cell_dialog(self))
        md.button("ƒ 變數…", lambda: FV.open_vars(self))
        FH.attach(md.button("⇱ 匯入 SVG / PNG…", lambda: FM.import_vector(self)), "vector_import")
        # ---- 編輯
        te = rb.page("edit")
        self.tool_btns["partial"] = te.add(ttk.Button(te, text="⬚ 拖邊 / 點", style=f"{KEY}.Small.TButton",
                                                      command=lambda: self.start_mode("partial")), compact="⬚")   # v0.39
        # v0.50：合併 / 相減 / 交集（選的形狀）、換圖層（Ctrl+L）
        for t_, k_, c_ in (("⊕ 合併", "union", "∪"), ("⊖ 相減", "subtract", "∖"), ("⊗ 交集", "intersect", "∩")):
            te.add(ttk.Button(te, text=t_, style=f"{KEY}.Small.TButton", command=lambda k_=k_: FX.boolean_op(self, k_)),
                   compact=c_)
        self.chg_layer_btn = te.add(ttk.Button(te, text="⇢ 換圖層…", style=f"{KEY}.Small.TButton",
                                               command=lambda: FMo.change_layer_menu(
                                                   self, self.chg_layer_btn.winfo_rootx(),
                                                   self.chg_layer_btn.winfo_rooty() + self.chg_layer_btn.winfo_height())),
                                    compact="⇢")
        te.add(ttk.Button(te, text="⌖ 移到座標", style=f"{KEY}.Small.TButton", command=lambda: self.gs.start_move_to()),
               compact="⌖")
        te.add(ttk.Button(te, text="↦ 移動距離…", style=f"{KEY}.Small.TButton", command=lambda: self.gs.start_move_by()),
               compact="↦")                                # v0.53：像 KLayout 的 Move By
        te.add(ttk.Button(te, text="⟲ 旋轉…", style=f"{KEY}.Small.TButton", command=lambda: self.gs.start_rotate()),
               compact="⟲")
        self.sel_filter_var = self._ribbon_combo(te, "選取", FM.SEL_FILTERS, self.st.get("sel_filter") or "all",
                                                 self._sel_filter_picked, 9)       # v0.43：只選某一種
        self.guides_var = tk.BooleanVar(value=bool(self.st.get("guides", True)))
        gck = ttk.Checkbutton(te, text="參考線", variable=self.guides_var, style=f"{KEY}.TCheckbutton",
                              command=lambda: self.st.__setitem__("guides", bool(self.guides_var.get())))
        gck._tip_text = "拖曳時對齊別的東西的邊 / 中心（粉紅色線）；關掉 = 照滑鼠移動多少就多少"
        te.add(gck)
        self.hist_btn = te.add(ttk.Button(te, text="◷ 步驟", style=f"{KEY}.Small.TButton",
                                          command=lambda: FE.history_menu(self, self.hist_btn)), compact="◷")   # v0.39
        # v0.55：很少用的收進「⋯ 更多 ▾」：陣列、整層 Boolean、偏移、全部顯示、改快捷鍵
        me = self._more(te)
        me.button("⊞ 複製成陣列…", lambda: self.gs.start_array())
        me.button("⊕ Boolean…", lambda: FE.open_boolean(self))              # v0.39：整層 Boolean
        me.button("⫽ 偏移…", lambda: FD.open_offset(self))                  # v0.42：平行線 / 等距外框
        me.sep()
        me.button("⊙ 全部顯示", lambda: FM.show_all_hidden(self))
        me.button("⌘ 改快捷鍵…", lambda: HK.open_dialog(self.app, "Flake"))   # v0.47：任何按鈕都可以加
        # ---- 量測
        tm = rb.page("measure")
        tm.add(ttk.Button(tm, text="⟷ 量距離", style=f"{KEY}.Small.TButton", command=lambda: self.start_mode("measure")),
               compact="⟷")
        rk = tk.Frame(tm, bg=T.SUBTLE)                    # v0.39：尺的種類（v0.53 照 KLayout 的九種）
        tk.Label(rk, text="尺", bg=T.SUBTLE, fg=T.TEXT, font=T.font(9)).pack(side="left")
        self.ruler_var = tk.StringVar(value=dict(FE.RULER_KINDS).get(FE.ruler_kind(self), "尺"))
        self.ruler_cb = ttk.Combobox(rk, textvariable=self.ruler_var, values=[t for _, t in FE.RULER_KINDS],
                                     state="readonly", width=6)
        self.ruler_cb.pack(side="left", padx=(4, 0))
        self.ruler_cb.bind("<<ComboboxSelected>>", lambda e: self._ruler_kind_picked())
        tm.add(rk)
        tm.add(ttk.Button(tm, text="⌧ 清尺規", style=f"{KEY}.Small.TButton", command=lambda: FX.clear_rulers(self)),
               compact="⌧")
        # ---- 匯出（完整的設定在左邊第 5 步）
        tx = rb.page("export")
        tx.add(ttk.Button(tx, text="⌕ 設計規則檢查", style=f"{KEY}.Small.TButton", command=self.run_drc), compact="⌕")
        tx.add(ttk.Button(tx, text="⇑ 到第 5 步匯出", style=f"{KEY}.Small.TButton", command=self._goto_export),
               compact="⇑")
        tx.add(ttk.Button(tx, text="◈ 用 KLayout 看", style=f"{KEY}.Small.TButton", command=self.open_klayout),
               compact="◈")
        # v0.43：每層規則、匯出圖、比較兩版、腳本、從別的設計匯入
        tx.add(ttk.Button(tx, text="⌕ 規則…", style=f"{KEY}.Small.TButton", command=lambda: FM.RulesDialog(self)),
               compact="⌕")
        tx.add(ttk.Button(tx, text="⇩ 匯出圖（PDF / SVG）…", style=f"{KEY}.Small.TButton", command=self.export_figure),
               compact="⇩")
        tx.add(ttk.Button(tx, text="⧉ 複製圖", style=f"{KEY}.Small.TButton", command=self.copy_figure), compact="⧉")
        tx.add(ttk.Button(tx, text="⇄ 比較…", style=f"{KEY}.Small.TButton", command=lambda: FM.compare_dialog(self)),
               compact="⇄")
        tx.add(ttk.Button(tx, text="⌨ 腳本…", style=f"{KEY}.Small.TButton", command=lambda: FM.open_script(self)),
               compact="⌨")
        b_id = ttk.Button(tx, text="⇱ 從別的設計匯入…", style=f"{KEY}.Small.TButton", command=self.import_other_design)
        FH.attach(b_id, "flake_design")
        tx.add(b_id, compact="⇱")
        from .flake_ribbon import Pins                     # 自己放到最前面的按鈕（右鍵分頁裡的按鈕）
        self.pins = Pins(rb, self.st, save=self.app.save_state_soon)
        FM.install(self)                                  # v0.43：複製帶區塊定義、選取過濾
        self.canvas = LayoutCanvas(p, on_click=self._click, on_drag=self._drag, on_release=self._release,
                                   on_motion=self._motion, on_double=self._double, on_right=self._right_click)
        self.canvas.layers_fn = self.draw_layers
        self.canvas.dyn_fn = self.draw_dynamic             # v0.44：拖曳中只重畫會動的
        self.canvas.overlay_fn = self.draw_overlay
        st = tk.Frame(p, bg=T.SUBTLE, padx=8, pady=3)
        st.pack(side="bottom", fill="x")                 # v0.38：先排下面的提示列（工具列變多、視窗矮時縮的是畫布，不是提示）
        self._vtx_xy = None
        self.canvas.pack(fill="both", expand=True)
        tk.Label(st, textvariable=self.canvas.coord_var, bg=T.SUBTLE, fg=T.TEXT, font=(T.MONO_FAMILY, 9)).pack(side="right")
        # v0.53：選的東西在哪一層、滑到的頂點座標 → 畫在畫布左上角（不佔排版的空間）；Ctrl+Shift+C 複製座標
        self.sel_layer_var = tk.StringVar(value="")
        self.vtx_var = tk.StringVar(value="")
        self._hud_ids = None
        self.mode_lab = tk.Label(st, text="", bg=T.SUBTLE, fg=a["text"], font=T.font(9, "bold"), anchor="w",
                                 justify="left")
        self.mode_lab.pack(side="left", fill="x", expand=True)
        # v0.55：最多兩行，放不下的用「…」、滑鼠停上去看全部（工具列很多、視窗小時，四、五行的說明會被切掉）
        self.mode_lab._no_wrap = True
        self._mode_full, self._mode_font = "", None
        self.mode_lab.bind("<Configure>", lambda e: self._fit_mode_label(e.width), add="+")
        cv = self.canvas.cv
        cv.bind("<Escape>", lambda e: self._escape())
        cv.bind("<Return>", lambda e: self._enter())
        cv.bind("<BackSpace>", lambda e: self._backspace())
        cv.bind("<Delete>", lambda e: self.delete_selected())
        for mod in (("Control", "Command") if sys.platform == "darwin" else ("Control",)):
            cv.bind(f"<{mod}-z>", lambda e: (self.undo(), "break")[1])     # break：不要再被整個視窗的 Ctrl+Z 做一次
            cv.bind(f"<{mod}-y>", lambda e: (self.redo(), "break")[1])
        for mod in (("Control", "Command") if sys.platform == "darwin" else ("Control",)):     # v0.37：像 KLayout
            cv.bind(f"<{mod}-c>", lambda e: (self.gs.copy(), "break")[1])
            cv.bind(f"<{mod}-C>", lambda e: (self.copy_coord(), "break")[1])    # v0.53：Ctrl+Shift+C 複製游標 / 頂點座標
            cv.bind(f"<{mod}-v>", lambda e: (self.gs.paste(at=self._last_xy), "break")[1])
            cv.bind(f"<{mod}-d>", lambda e: (self.gs.duplicate(), "break")[1])
            cv.bind(f"<{mod}-a>", lambda e: (self.gs.select_all(), "break")[1])
        cv.bind("<Alt-Left>", lambda e: (self.view_back(), "break")[1])        # v0.38：視角上一個 / 下一個
        cv.bind("<Alt-Right>", lambda e: (self.view_forward(), "break")[1])
        # v0.39：快捷鍵（照 KLayout；單一字母只在畫布有焦點時有效）
        self.rebind_keys()                              # v0.43：快捷鍵可以自己改（⌘ 改快捷鍵…）
        cv.bind("<F2>", lambda e: (self.zoom_all(), "break")[1])
        cv.bind("<Shift-F2>", lambda e: (FE.zoom_selection(self), "break")[1])
        cv.bind("<question>", lambda e: (FE.open_shortcuts(self), "break")[1])
        for mod in (("Control", "Command") if sys.platform == "darwin" else ("Control",)):
            cv.bind(f"<{mod}-slash>", lambda e: (FE.open_shortcuts(self), "break")[1])
            cv.bind(f"<{mod}-g>", lambda e: (FX.make_cell(self), "break")[1])
            cv.bind(f"<{mod}-l>", lambda e: (FMo.change_layer_menu(self), "break")[1])     # v0.50：換圖層
            cv.bind(f"<{mod}-G>", lambda e: (self._explode_selected_insts(), "break")[1])
        for k, (dx, dy) in (("Left", (-1, 0)), ("Right", (1, 0)), ("Up", (0, 1)), ("Down", (0, -1))):
            cv.bind(f"<{k}>", lambda e, dx=dx, dy=dy: self.nudge(dx, dy, 1.0))
            cv.bind(f"<Shift-{k}>", lambda e, dx=dx, dy=dy: self.nudge(dx, dy, 0.1))
        self._update_mode_label()

    def _ribbon_changed(self, key):
        self.st["ribbon_tab"] = key
        try:
            self.app.save_state_soon()
        except Exception:
            pass

    def _goto_export(self):
        """工具列「匯出」→ 打開左邊的步驟欄、切到第 5 步（檔名、要輸出的、設計規則都在那裡）。"""
        if hasattr(self, "left_shown") and not self.left_shown():
            self.toggle_left()
        self.show_step(4)
        self.app.status("第 5 步：選存到哪裡、檔名，按「⇑ 匯出」（會先自動檢查設計規則）", "info")

    # ---------------------------------------------------------------- 右：圖層、屬性
    def _right_configure(self, e):
        wh = (int(e.width), int(e.height))
        try:
            if not self._right_col.winfo_ismapped():     # 藏著的時候改了大小：_fit_right 不會做，下次顯示要重算
                self._right_wh = None
                self._fit_right_soon()
                return
        except tk.TclError:
            return
        if wh == self._right_wh:                 # v0.54：切回這一頁（大小沒變）：不用重算右欄（切換頁面比較快）
            return
        self._right_wh = wh
        self._fit_right_soon()

    def _fit_right_soon(self):
        if self._fit_right_job is None:
            try:
                self._fit_right_job = self.frame.after_idle(self._fit_right)
            except tk.TclError:
                self._fit_right_job = None

    def _fit_right(self):
        """右欄放不下時，清單（問題 → 照片 → 圖層）一列一列減少；空間夠了再加回來。"""
        from .widgets import fixed_height
        self._fit_right_job = None
        p = self._right_col
        try:
            if not p.winfo_ismapped():
                return
            H = p.winfo_height()
            if H <= 1:
                return
            rowh = T.px(26)
            spare = H - fixed_height(p, T.px(60))           # 屬性欄（可以捲）至少留 60
            changed = False
            if spare < 0:                                    # 不夠：從前面的清單開始減
                need = -spare
                for tv, full, mn in self._tree_rows:
                    cur = int(tknum(tv.cget("height")))
                    while need > 0 and cur > mn:
                        cur -= 1
                        need -= rowh
                        changed = True
                    tv.configure(height=cur)
                    if need <= 0:
                        break
                if need > 0:
                    # 都減到最少還是不夠（很矮的視窗、問題清單也開著）：每個清單再減到 1 列（可以捲），
                    # 標題和按鈕不會被切掉（v0.64.0：自我測試只跑部分項目時，問題清單開著 + 1500x480 抓到「照片」標題被切）
                    for tv, _full, _mn in self._tree_rows:
                        cur = int(tknum(tv.cget("height")))
                        while need > 0 and cur > 1:
                            cur -= 1
                            need -= rowh
                            changed = True
                        tv.configure(height=cur)
            elif spare > rowh + T.px(8):                     # 夠：從後面的清單開始加回去（留一點餘量，不會一直跳）
                room = spare - T.px(8)
                for tv, full, mn in reversed(self._tree_rows):
                    cur = int(tknum(tv.cget("height")))
                    while room >= rowh and cur < full:
                        cur += 1
                        room -= rowh
                        changed = True
                    tv.configure(height=cur)
            if changed:
                self._fit_right_soon()                      # 再看一次（列高可能和估的不一樣）
        except tk.TclError:
            pass

    def _build_right(self, p):
        a = self.a
        row, _ = section_title(p, "選取的物件", "▣", a["main"])
        row.pack(fill="x")
        self._right_top = row
        self.prop_host = ScrollFrame(p, bg=T.CARD)
        self.prop_host.pack(fill="both", expand=True, pady=(4, 6))
        # v0.43：即時檢查的問題清單（有問題才出現；點一下跳到那裡）
        self.live_box = tk.Frame(p, bg=T.CARD)
        self.live_lab = tk.Label(self.live_box, text="", bg=T.CARD, fg=T.ERROR, font=T.font(9, "bold"), anchor="w")
        self.live_lab.pack(fill="x")
        self.live_tree = ttk.Treeview(self.live_box, columns=("lv", "msg"), show="headings", height=4,
                                      style=f"{KEY}.Treeview", selectmode="browse")
        self.live_tree.heading("lv", text="")
        self.live_tree.heading("msg", text="問題（點一下跳過去）")
        self.live_tree.column("lv", width=T.px(24), stretch=False, anchor="center")
        self.live_tree.column("msg", width=T.px(200), stretch=True, anchor="w")
        self.live_tree.pack(fill="x")
        self.live_tree.bind("<<TreeviewSelect>>", lambda e: FM.goto_issue_sel(self))
        row2, _ = section_title(p, "圖層", "▤", a["main"])
        row2.pack(fill="x")
        lf = tk.Frame(p, bg=T.CARD)
        lf.pack(fill="x")
        # v0.41：第一欄是色塊（顏色 + 花紋 + 線型）；有群組的收在群組底下
        self.layer_tree = ttk.Treeview(lf, columns=("vis", "ly", "name", "n"), show="tree headings", height=6,
                                       style=f"{KEY}.Treeview", selectmode="extended")
        self.layer_tree.heading("#0", text="")
        self.layer_tree.column("#0", width=T.px(40), minwidth=T.px(34), stretch=False, anchor="w")
        for c, t, w in (("vis", "顯示", 34), ("ly", "編號", 46), ("name", "名稱", 90), ("n", "數量", 38)):
            self.layer_tree.heading(c, text=t)
            self.layer_tree.column(c, width=T.px(w), anchor="center" if c == "vis" else "w", stretch=c == "name")
        self.layer_tree.pack(fill="x")
        self.layer_tree.bind("<<TreeviewSelect>>", lambda e: self._layer_filter_changed())
        # v0.37（像 KLayout）：點「顯示」那一欄 = 這一層顯示 / 隱藏；雙擊一層 = 之後畫的都放這一層（✎）
        self.layer_tree.bind("<ButtonPress-1>", self._layer_tree_press)
        self.layer_tree.bind("<Double-1>", self._layer_tree_double)
        from . import flake_layer_panel as FLP               # v0.41：右鍵（只顯示這一層、顏色、線型…）、拖曳排順序
        FLP.install(self)
        lb = ttk.Button(p, text="▤ 編輯圖層表…", style=f"{KEY}.Small.TButton", command=self.open_layers)
        lb.pack(anchor="w", pady=(4, 0))
        self._layer_btn = lb
        # v0.36：在圖層表點選圖層 = 框選、點範本只選這幾層（Ctrl / Shift 多選）；有選才出現這一列（不佔小視窗的高度）
        self.layer_filter_row = tk.Frame(p, bg=T.CARD)
        ttk.Button(self.layer_filter_row, text="全部圖層", style=f"{KEY}.Small.TButton",
                   command=self.clear_layer_filter).pack(side="right")
        self.layer_filter_lab = fit_label(tk.Label(self.layer_filter_row, text="", bg=T.CARD, fg=self.a["text"],
                                                   font=T.font(8), anchor="w", justify="left"), 4)
        self.layer_filter_lab.pack(side="left", fill="x", expand=True)
        # v0.25：照片圖層（依倍率排；◉ 點一下顯示 / 隱藏、雙擊 = 選這張）
        row3, _ = section_title(p, "照片（高倍率在上）", "▦", a["main"])
        row3.pack(fill="x")
        pf = tk.Frame(p, bg=T.CARD)
        pf.pack(fill="x")
        self.photo_tree = ttk.Treeview(pf, columns=("vis", "name", "res"), show="headings", height=4,
                                       style=f"{KEY}.Treeview", selectmode="browse")
        for c, t, w in (("vis", "顯示", 44), ("name", "照片", 110), ("res", "µm/px", 64)):
            self.photo_tree.heading(c, text=t)
            self.photo_tree.column(c, width=T.px(w), anchor="w" if c == "name" else "center", stretch=c == "name")
        self.photo_tree.pack(fill="x")
        from .list_thumbs import ListThumbs                # v0.114：每張照片前面一張小圖（不同倍率一眼分得出來）
        self._photo_paths = {}
        self.photo_thumbs = ListThumbs(self.app, self.photo_tree, KEY, self._photo_thumb, size=(34, 20), local=True,
                                       sig=lambda i: (self._photo_paths.get(i), ListThumbs._file_sig(self._photo_paths.get(i) or "")))
        self.photo_tree.bind("<ButtonRelease-1>", self._photo_tree_click)
        from .widgets import EmptyHint                     # v0.40：空的時候給一句引導
        self._photo_hint = EmptyHint(self.photo_tree, "還沒有照片", "＋ 開啟照片", self.add_photo_dialog,
                                     style=f"{KEY}.Link.TButton")
        self.photo_tree.bind("<Double-1>", self._photo_tree_double)
        # 圖層表、按鈕先排在最下面：視窗矮的時候縮的是上面可以捲動的屬性欄，按鈕不會被擠掉
        for w in (lb, lf, row2, pf, row3):
            w.pack_configure(side="bottom", before=self.prop_host)
        self._layer_filter_changed()
        # v0.44：右欄太矮（視窗小、字大）：圖層、照片、問題清單少顯示幾列（可以捲），標題和按鈕不會被切一半
        self._right_col = p
        self._tree_rows = [(self.live_tree, 4, 2), (self.photo_tree, 4, 2), (self.layer_tree, 6, 3)]
        self._fit_right_job = None
        self._right_wh = None
        p.bind("<Configure>", self._right_configure, add="+")
        self.fill_props()

    # ================================================================== 步驟
    def reveal_for(self, w):
        """功能搜尋、提示列「指給我看」：要指的按鈕在別一步的面板裡 → 先切到那一步；在收起來的三點對位裡 → 打開；
        在收起來的一段（v0.64，描 flake / 電極）裡 → 打開那一段。"""
        chain = []
        m = w
        while m is not None:
            chain.append(m)
            m = getattr(m, "master", None)
        for sec in getattr(self, "_folds", []):
            if not sec["open"] and any(mm in chain for mm, _info in sec["members"]):
                self.toggle_fold(sec, True)
        body = getattr(self, "pts_body", None)
        m = w
        while body is not None and m is not None:
            if m is body:
                self.open_points(True)
                break
            m = getattr(m, "master", None)
        for k, f in enumerate(self.panels):
            m = w
            while m is not None:
                if m is f:
                    if k != self.step:
                        self.show_step(k)
                    return True
                m = getattr(m, "master", None)
        return False

    def points_open(self):
        return getattr(self, "pts_body", None) is not None and bool(self.pts_body.winfo_manager())

    def open_points(self, on=True, save=True):
        """三點手動對位那一段：打開 / 收起（v0.55；記在設定裡）。"""
        body = getattr(self, "pts_body", None)
        if body is None:
            return
        if on and not body.winfo_manager():
            body.pack(fill="x", after=self.pts_head)
        elif not on and body.winfo_manager():
            body.pack_forget()
        self.pts_head.configure(text=("▾ " if on else "▸ ") + "三個對位點（手動；自動對不上時用）")
        if save:
            self.st["pts_open"] = bool(on)

    def ref_photos(self):
        """可以拿來對照的照片：已經對好、不是目前這張 → [照片]（倍率高的先）。"""
        cur = self.photo()
        out = [ph for ph in self.d.get("photos", []) if ph.get("affine") and ph is not cur]
        out.sort(key=lambda ph: P.photo_um_px(ph, self.d["photos"])[0] or 1e9)
        return out

    def _fill_refs(self):
        refs = self.ref_photos()
        names = [ph["name"] for ph in refs]
        if list(self.ref_cb.cget("values") or ()) != names:
            self.ref_cb.configure(values=names)
        if self.ref_cb.current() < 0 or self.ref_var.get() not in names:
            if names:
                self.ref_cb.current(0)
            else:
                self.ref_var.set("")

    def ref_photo(self):
        refs = self.ref_photos()
        k = self.ref_cb.current() if getattr(self, "ref_cb", None) is not None else -1
        if 0 <= k < len(refs):
            return refs[k]
        return refs[0] if refs else None

    def show_step(self, i):
        i = max(0, min(len(STEPS) - 1, int(i)))
        same = getattr(self, "step", None) == i and self.panels[i].winfo_manager() == "pack"
        self.step = i
        self.st["step"] = i
        if not same:                                       # v0.46：已經在這一步：面板不用重新排
            for k, f in enumerate(self.panels):
                if k == i:
                    f.pack(fill="both", expand=True)
                elif f.winfo_manager():
                    f.pack_forget()
        self.panel_host.to_top()
        self._paint_steps()
        if STEPS[i][0] == "align":
            self._fill_photos()
            self._fill_points()
        if STEPS[i][0] == "export":
            self._fill_dest()
        if self.mode not in ("select", "pan"):
            self.cancel_mode()
        if (self.d or {}).get("photos"):
            self._sync_photos()                            # 照片疊放順序跟步驟有關（對位時目前這張在上）
        if getattr(self, "demos", None):
            self.demos[i].maybe_autoplay()
        self.canvas.redraw_soon(content=False)             # v0.46：設計沒改（只有步驟相關的把手 / 照片順序）：形狀用算好的

    def _paint_steps(self):
        a = self.a
        self.step_list.paint(self.step, self._done_steps(), a)
        if self.simple:
            self.say()

    def _done_steps(self):
        d = self.d
        return [self.tpl is not None and d["template"].get("pos") is not None,
                any(ph.get("affine") for ph in d["photos"]),
                any(f.get("role") == "target" for f in d["flakes"]),
                bool(d["arrays"]),
                self.last_export is not None]

    # ================================================================== 設計檔
    def new_design(self, ask=True):
        if ask and self.dirty and not messagebox.askyesno("新設計", "目前的設計還沒存檔，要放棄嗎？", parent=self.app.root):
            return
        tpl_path = self.d["template"].get("path") if self.d else ""
        mine = self._leave_demo()
        if mine and tpl_path == mine["demo"]:
            tpl_path = mine["template"]                     # 範例的範本不帶到新的設計
        self.d = P.new_design()
        self.path = None
        self.photo_i = 0
        self.gs.reset()
        self.sel = None
        self.multi = []
        self.undo_stack.clear()
        self.redo_stack.clear()
        self.dirty = False
        self._cancel_autosave()
        autosave.clear("flake")
        self.last_export = None
        self.last_routes = None
        if tpl_path and os.path.isfile(tpl_path):
            self.load_template(tpl_path, quiet=True)
        self.refresh_all()
        from . import flake_layer_panel as FLP             # v0.41：新設計自動套用的圖層樣式預設
        nm = FLP.new_design_preset(self.app)
        if nm:
            FLP.apply_preset(self, nm)

    def _leave_demo(self):
        """離開範例：圖層表放回看範例之前的。→ 看範例之前記的東西（沒在看範例：None）。"""
        mine, self.demo_keep = self.demo_keep, None
        if mine is not None:
            self.layers = LayerTable(mine["layers"])
        return mine

    def open_demo(self):
        """v0.100：用合成的設計檔、OM 照片從頭做一次給你看（flake_demo.py）。"""
        from . import flake_demo
        return flake_demo.start(self)

    def open_design_dialog(self):
        if self.dirty and not messagebox.askyesno("開啟設計檔", "目前的設計還沒存檔，要放棄嗎？", parent=self.app.root):
            return
        init = os.path.dirname(self.path) if self.path else (self._sample_dir() or "")
        p = FH.ask_open("flake_design", self.app.root, "開啟 flake 設計檔", multiple=False, initialdir=init or None)
        if p:
            self.open_design(p)
            autosave.clear("flake")

    def recover(self, rec):
        """把自動暫存的設計放回來（上次沒有存檔就結束了）：內容是暫存的，檔名是原本的，標成還沒存檔。"""
        meta = rec.get("meta") or {}
        d = P.normalize(rec["payload"])
        path = meta.get("path") or None
        self._load_d(d, path, quiet=True)
        self.dirty = True
        self._update_name()
        self._paint_steps()
        self.app.status(f"已復原 {rec.get('saved_at', '')} 自動暫存的設計：確認沒問題後記得「存檔」", "ok")

    def open_design(self, path, quiet=False):
        self._load_d(P.load(path), path, quiet)
        if path:
            from . import recent
            recent.add(self.app, "Flake", path)
            self.app.note_work(path, "Flake")

    def open_recent(self, path):
        """◷ 最近：打開最近開過的設計檔（目前的設計沒存檔時先問）。"""
        if self.dirty and not messagebox.askyesno("開啟設計檔", "目前的設計還沒存檔，要放棄嗎？", parent=self.app.root):
            return False
        try:
            self.open_design(path)
        except Exception as e:
            messagebox.showerror("開啟設計檔", f"開不了：{e}", parent=self.app.root)
            return False
        autosave.clear("flake")
        return True

    def _load_d(self, d, path, quiet=False):
        self._leave_demo()
        self.d = d
        self._photo_bad = set()
        self._wait_gen = getattr(self, "_wait_gen", 0) + 1   # 上一份還在讀的照片：不要放上來
        self._loading.difference_update(getattr(self, "_photo_wait", ()))
        self._photo_wait = self._big_photos(d)           # v0.112：大的照片先不畫，下面 _preload_photos 在背景讀好再放上來
        self.path = path
        if path:
            self.st["last_design"] = path
        self.sel = None
        self.multi = []
        self.undo_stack.clear()
        self.redo_stack.clear()
        self.dirty = False
        if d.get("layers"):
            self.layers = LayerTable(d["layers"])
        tp = d["template"].get("path")
        self.tpl = None
        self.tips = []
        if tp and os.path.isfile(tp):
            self.load_template(tp, quiet=True, keep=True)
        elif tp and not quiet:
            self.app.status(f"找不到範本檔：{tp}（請重新選範本）", "warn")
        self.photo_i = 0
        self.gs.reset()
        if hasattr(self, "dirt_level_var"):            # v0.48
            from ..layout import dirt as DT_
            self.dirt_level_var.set(DT_.LEVELS[FF.default_level(self)])
        for k, v in (getattr(self, "fab_vars", None) or {}).items():
            from ..layout import fabrules as FR_
            v.set(f"{FR_.fab_params(self.d)[k]:g}")
        self._fab_sig = None
        if hasattr(self, "land_mode_var"):             # v0.49
            self.land_mode_var.set(LAND_MODES.get((d.get("landing") or {}).get("mode") or "U"))
            self.round_var.set(f"{float((d.get('route') or {}).get('round') or 0):g}")
            self.avoid_other_var.set(bool((d.get("route") or {}).get("avoid_other_targets", True)))
            if "ov" in self.land_vars:
                self.land_vars["ov"].set(f"{float((d.get('landing') or {}).get('ov', E.DEFAULT_LANDING['ov'])):g}")
        self.refresh_all()
        self.zoom_all()
        self._preload_photos()
        if not quiet:
            self.app.status(f"已開啟設計檔：{path}", "ok")

    def save_design(self, path=None, quiet=False):
        if path is None:
            path = self.path
        if path is None:
            sd = self._sample_dir()
            folder = P.design_dir(sd) if sd else os.path.join(str(S.output_root(self.app.settings)), "flake_design")
            os.makedirs(folder, exist_ok=True)
            base = self.base_var.get().strip() if hasattr(self, "base_var") else ""
            path = os.path.join(folder, P.safe_name(base or self._default_base()) + P.EXT)
            if not quiet:                                 # v0.49：第一次存檔選存到哪裡
                from . import export_dest as XD
                path = XD.ask_file(self.app, "flake_design", self.app.root, path, "設計檔存到哪裡",
                                   hint="flake_design", filetypes=[("Flake 設計檔", "*" + P.EXT), ("JSON", "*.json")])
                if not path:
                    return None
        self.d["layers"] = self.layers.to_list()
        P.save(self.d, path)
        self.path = path
        self.st["last_design"] = path
        self.dirty = False
        self._cancel_autosave()
        autosave.clear("flake")
        self._update_name()
        if not quiet:
            self.app.status(f"已存設計檔：{path}", "ok", open_path=os.path.dirname(path))
        return path

    def save_design_as(self):
        """v0.49：另存新檔（自己選資料夾、檔名）。"""
        from . import export_dest as XD
        cur = self.path or os.path.join(self._dest_folder(), P.safe_name(
            (self.base_var.get().strip() if hasattr(self, "base_var") else "") or self._default_base()) + P.EXT)
        p = FH.ask_save("flake_design", self.app.root, "設計檔另存到哪裡", initialdir=XD.last_dir(
            self.app, "flake_design", os.path.dirname(cur)), initialfile=os.path.basename(cur),
            defaultextension=".json", filetypes=[("Flake 設計檔", "*" + P.EXT), ("JSON", "*.json")])
        if not p:
            return None
        XD.remember(self.app, "flake_design", os.path.dirname(p))
        return self.save_design(p)

    def _update_name(self):
        nm = os.path.basename(self.path) if self.path else "（新設計，還沒存檔）"
        smp = self.d.get("sample") or ""
        self.name_lab.configure(text=(f"樣品 {smp}　" if smp else "") + nm + ("　●" if self.dirty else ""))

    def changed(self, redraw=True):
        self.dirty = True
        self._rev = getattr(self, "_rev", 0) + 1         # v0.39：吸附用的形狀快取跟著重算
        FM.live_check_soon(self)                         # v0.43：即時檢查（勾了才跑；背景做）
        av = getattr(self, "av", None)
        if av is not None:
            av.invalidate()                       # flake 改了：分級重新算（畫的時候才算）
        if not self._dragging_now():              # v0.44：拖曳中只重畫（放開時 release 會再呼叫一次，這些再更新）
            self._map_provider()
            self._update_name()
            self._paint_steps()
            FF.fill_fab(self)                     # v0.48：曝光設定（用到的層變了才重建）
            FF.refresh(self)
        self._autosave_soon()
        if redraw:
            self.canvas.redraw_soon(light=self._dragset is not None and self._dragging_now(any_drag=True))
        # 框選的一組改了：右邊的摘要（範圍、總面積）晚一點再更新。v0.40：拖曳中不更新（每動一下就重建右邊整欄會卡），
        # 連按方向鍵也只在停下來 0.15 秒後更新一次；放開滑鼠時 release 會更新
        job = getattr(self, "_props_job", None)
        if job is not None:                             # 之前排的（拖曳前的）也取消：拖曳中一律不重建
            try:
                self.app.root.after_cancel(job)
            except Exception:                           # noqa: BLE001
                pass
            self._props_job = None
        if self.sel is None and self.drag is None and not self._dragging_now():
            self._props_job = self.app.root.after(150, self._refresh_summary)

    def _dragging_now(self, any_drag=False):
        gs = getattr(self, "gs", None)
        pe = getattr(self, "pe", None)
        if any_drag and getattr(self, "drag", None) is not None:
            return True
        return bool((gs is not None and gs.drag is not None) or (pe is not None and pe.drag is not None))

    # ---------------------------------------------------------------- v0.44 拖曳時只重畫會動的
    _dragset = None

    def begin_fast_drag(self, items, arrays=()):
        """開始拖：記下哪些會動（自己畫的、flake、contact、文字、區塊）。之後每一格只重畫這些（不會動的畫一次就好）。
        有範本形狀、照片、引線這種不好分開的 → 不用（照舊整個重畫）。"""
        ds = {"free": set(), "flake": set(), "array": set(arrays), "xy": set()}
        for k, oid in items:
            if k in ("free", "flake", "array"):
                ds[k].add(oid)
            elif k in ("text", "inst"):
                ds["xy"].add(oid)
            else:
                self._dragset = None
                return False
        self._dragset = ds
        self.canvas.redraw_soon()                          # 下一格先整個重畫一次（不會動的那一層拿掉會動的）
        return True

    def end_fast_drag(self):
        if self._dragset is not None:
            self._dragset = None
            self.canvas.redraw_soon()

    def _moving(self, s):
        """這個形狀（electrode_shapes 的一個）是不是拖曳中會動的。"""
        ds = self._dragset
        if ds is None:
            return False
        m = s.meta or {}
        if s.tag == "free":
            return m.get("id") in ds["free"]
        if s.tag == "electrode":
            return m.get("array") in ds["array"]
        if s.tag in ("text", "inst"):
            return m.get("id") in ds["xy"]
        return False

    TPL_IMAGE_MIN = 250

    def _draw_tpl_batch(self, cv, batch, photos_on, hid):
        """v0.45：範本形狀很多（上千個 marker / pad）時合成一張圖畫（Tk 一個一個畫幾千個很慢）；
        視角、範本、圖層樣式都沒變（拖形狀、選東西）就直接用上一次那張。少的時候照舊一個一個畫。"""
        if len(batch) < self.TPL_IMAGE_MIN:
            for pts, sty in batch:
                cv.poly(pts, fill="" if photos_on else sty[0], outline=sty[1], width=sty[2])
            return False
        w, h = cv.size()
        # v0.56：以前 key 有 _rev（設計任何地方改了都 +1）→ 畫一個矩形、套用長大縮小，範本那張整張重畫（大視窗幾十 ms）；
        # 範本形狀只有範本變了才會變（placed() 重算時 _tpl_gen +1），改看這個
        key = (round(cv.s, 12), round(cv.ox, 3), round(cv.oy, 3), w, h, getattr(self, "_tpl_gen", 0), id(self.tpl),
               id(self.d), tuple(sorted(hid)), photos_on, len(batch), getattr(cv, "_dark", False),
               tuple(sorted({sty for _, sty in batch}, key=repr)))
        got = getattr(self, "_tpl_img", None)
        if got is None or got[0] != key:
            from PIL import Image, ImageDraw, ImageTk
            img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            dr = ImageDraw.Draw(img)
            rgb = {}

            def col(c):
                if not c:
                    return None
                v = rgb.get(c)
                if v is None:
                    v = rgb[c] = FST._rgb(c) + (255,)
                return v
            for pts, sty in batch:
                a = np.asarray(pts, float)
                if len(a) < 2:
                    continue
                xy = np.column_stack((a[:, 0] * cv.s + cv.ox, cv.oy - a[:, 1] * cv.s)).ravel().tolist()
                fc = None if photos_on else col(cv._paper(sty[0]))       # 深色模式：和 cv.poly 一樣換色
                oc = col(cv._ink(sty[1]))
                if len(a) >= 3:
                    dr.polygon(xy, fill=fc, outline=oc)
                    if sty[2] and int(sty[2]) > 1 and oc:
                        dr.line(xy + xy[:2], fill=oc, width=int(sty[2]))
                else:
                    dr.line(xy, fill=oc, width=max(1, int(sty[2] or 1)))
            bb = crop_box(img)                         # v0.59：只留有畫東西的範圍（顯示時要處理的 pixel 少）
            if bb == ():
                got = self._tpl_img = (key, None, 0, 0)
            else:
                got = self._tpl_img = (key, ImageTk.PhotoImage(img.crop(bb) if bb else img),
                                       bb[0] if bb else 0, bb[1] if bb else 0)
        if got[1] is not None:
            cv._tk_imgs.append(got[1])
            cv.cv.create_image(got[2], got[3], image=got[1], anchor="nw", tags=("tplimg",))
        return True

    def draw_dynamic(self, cv):
        """拖曳中會動的形狀（每一格重畫；填色用淡色，不用半透明的圖）。"""
        ds = self._dragset
        if ds is None:
            return
        d = self.d
        fill = self.show["fill"] and not cv.photos
        if self.show["flake"]:
            for f in d["flakes"]:
                if f["id"] in ds["flake"]:
                    e = self.layers.find(f["layer"][0], f["layer"][1]) or {}
                    col = e.get("color", "#1D9E75")
                    cv.poly(f["pts"], fill=lighten(col, 0.55) if fill else "", outline=col, width=2)
        if self.show["electrode"] and (ds["free"] or ds["array"] or ds["xy"]):
            sub = dict(d)
            sub["arrays"] = [a for a in d["arrays"] if a["id"] in ds["array"]]
            sub["free"] = [g for g in d.get("free", []) if g["id"] in ds["free"]]
            sub["texts"] = [t for t in d.get("texts", []) if t["id"] in ds["xy"]]
            sub["insts"] = [i for i in d.get("insts", []) if i["id"] in ds["xy"]]
            sty = {}
            for s_ in P.electrode_shapes(sub, self.tips):
                k = (s_.layer, s_.datatype)
                st = sty.get(k)
                if st is None:
                    e = self.layers.find(*k) or {}
                    col = e.get("color", "#3b82f6")
                    st = sty[k] = (lighten(col, 0.5) if self.show["fill"] else "", T.mix_color("#000000", col, 0.55))
                cv.poly(s_.pts, fill=st[0], outline=st[1], width=1)

    def _refresh_summary(self):
        self._props_job = None
        if self.sel is None and not self._dragging_now():
            self.fill_props()

    # ================================================================== 自動暫存
    def _autosave_soon(self):
        if self._as_job is None:
            self._as_job = self.app.root.after(AUTOSAVE_MS, self._autosave)

    def _cancel_autosave(self):
        self._save_gen += 1
        if self._as_job is not None:
            try:
                self.app.root.after_cancel(self._as_job)
            except Exception:
                pass
            self._as_job = None

    def _autosave(self, sync=False):
        """把還沒存檔的設計寫一份暫存（在背景寫檔，不卡畫面）。sync=True：關程式時，直接寫完。"""
        self._as_job = None
        if not self.dirty:
            return None
        d = dict(self.d)
        d["layers"] = self.layers.to_list()
        payload = P._jsonable(d)                   # 同時也是一份複本：背景寫檔時繼續改也不會互相影響
        meta = {"path": self.path or "", "sample": self.d.get("sample") or "",
                "name": os.path.basename(self.path) if self.path else "（新設計，還沒存檔）",
                "flakes": len(self.d.get("flakes", [])), "arrays": len(self.d.get("arrays", [])),
                "photos": len(self.d.get("photos", []))}
        if sync:
            try:
                return autosave.write("flake", payload, meta)
            except OSError:
                return None
        gen = self._save_gen

        def work():
            if gen == self._save_gen:                  # 這中間存檔了：不要再寫回去
                autosave.write("flake", payload, meta)
        self.app.submit(work)
        return True

    def flush(self):
        """關程式時：還沒存檔的設計先寫一份暫存，下次開啟會問要不要復原（不會擋著不讓關）。"""
        self._cancel_autosave()
        if self.dirty:
            self._autosave(sync=True)

    # ================================================================== 復原
    UNDO_KEYS = ("flakes", "arrays", "leads", "free", "photos", "template", "wafer", "taper", "landing", "raman_maps",
                 "texts", "cells", "insts", "rulers", "vars")  # v0.38：文字、區塊、尺規也可以復原；v0.42 變數

    def snapshot(self, label=None):
        """記一步復原；v0.39：每一步有名字和時間（◷ 步驟清單用），沒給名字就看是誰叫的。"""
        keys = self.UNDO_KEYS
        part = {k: self.d[k] for k in keys if k in self.d}
        try:                                               # v0.45：pickle 來回比 deepcopy 快好幾倍（大設計複製成陣列要 77 ms）
            snap = pickle.loads(pickle.dumps(part, protocol=pickle.HIGHEST_PROTOCOL))
        except Exception:                                  # noqa: BLE001
            snap = copy.deepcopy(part)
        if label is None:
            try:
                label = FE.label_for(sys._getframe(1).f_code.co_name)
            except Exception:                            # noqa: BLE001
                label = "編輯"
        snap["__label__"], snap["__time__"] = label, time.time()
        self.undo_stack.append(snap)
        del self.undo_stack[:-80]
        self.redo_stack.clear()

    def _restore_snap(self, snap):
        for k, v in snap.items():
            if not k.startswith("__"):
                self.d[k] = v
        self._tpl_cache = None
        self.gs._tm = (None, {})
        self.refresh_all(keep_view=True)
        self.changed()

    def undo(self):
        if not self.undo_stack:
            return
        keys = self.UNDO_KEYS
        top = self.undo_stack[-1]
        cur = copy.deepcopy({k: self.d[k] for k in keys if k in self.d})
        cur["__label__"], cur["__time__"] = top.get("__label__", "編輯"), top.get("__time__")
        self.redo_stack.append(cur)
        self._restore_snap(self.undo_stack.pop())
        self.app.status(f"已復原「{top.get('__label__', '編輯')}」（◷ 步驟 可以一次往回好幾步）")

    def redo(self):
        if not self.redo_stack:
            return
        keys = self.UNDO_KEYS
        top = self.redo_stack[-1]
        cur = copy.deepcopy({k: self.d[k] for k in keys if k in self.d})
        cur["__label__"], cur["__time__"] = top.get("__label__", "編輯"), top.get("__time__")
        self.undo_stack.append(cur)
        self._restore_snap(self.redo_stack.pop())

    # ================================================================== 1 版圖
    def pick_template(self):
        p = FH.ask_open("flake_template", self.app.root, "選 marker 範本", multiple=False)
        if p:
            self.load_template(p)

    def load_template(self, path, quiet=False, keep=False):
        try:
            tpl = P.Template(path)
        except Exception as e:
            if not quiet:
                messagebox.showerror("範本", f"讀不了這個檔：{e}\n\n{FH.explain('flake_template')}", parent=self.app.root)
            raise
        self.tpl = tpl
        t = self.d["template"]
        if t.get("path") != path:
            self.gs.reset()                                  # 換了範本：之前選的範本形狀編號不對了
            t["moves"] = {}
        if (not keep or t.get("path") != path) and not quiet:
            self.snapshot()
        t["path"] = path
        t["auto_center"] = tpl.auto_center
        if not keep:
            t["center"] = None
        self.st["template"] = path
        self.layers.merge(tpl.layers)
        self._save_layers()
        if tpl.wafer is not None and not keep:
            w, h = np.ptp(tpl.wafer, axis=0)
            self.d["wafer"] = {"w": round(float(w), 3), "h": round(float(h), 3)}
        if t.get("pos") is None:
            t["pos"] = list(P.template_center(self.d, tpl))      # 還沒輸入樣品位置：先放在範本原本的位置
        self._update_tips()
        self.refresh_all(keep_view=quiet)
        if not quiet:
            self.zoom_sample()
            self.changed()
            n_tip = len(self.tips)
            self.app.status(f"範本：{os.path.basename(path)}（{len(tpl.shapes)} 個形狀，外圍引線 {n_tip} 條）", "ok")

    def _update_tips(self):
        self.tips = P.placed_tips(self.d, self.tpl) if self.tpl is not None else []
        self._tpl_cache = None

    def placed(self):
        if self._tpl_cache is None:
            shapes = P.placed_template(self.d, self.tpl, include_deleted=True) if self.tpl is not None else []
            self._tpl_cache = [(s, geom.bbox(s.pts)) for s in shapes]
            self._tpl_gen = getattr(self, "_tpl_gen", 0) + 1     # v0.56：範本真的變了才 +1（合成圖看這個）
        return self._tpl_cache

    def apply_layout(self):
        d = self.d
        ch = False
        lay = []
        for part in self.tpl_layers_var.get().replace(";", ",").split(","):
            bits = [b for b in part.strip().split("/") if b.strip()]
            try:
                if len(bits) == 2:
                    lay.append([int(bits[0]), int(bits[1])])
                elif len(bits) == 1:
                    lay.append([int(bits[0]), 0])
            except ValueError:
                pass
        lay = lay or [[1, 1]]
        new = {"layers": lay}
        cx, cy = _num(self.tc_x.get()), _num(self.tc_y.get())
        auto = d["template"].get("auto_center")
        if cx is not None and cy is not None and (auto is None or abs(cx - auto[0]) > 5e-4 or abs(cy - auto[1]) > 5e-4):
            new["center"] = [round(cx, 3), round(cy, 3)]
        elif cx is not None and cy is not None:
            new["center"] = None
        px_, py_ = _num(self.pos_x.get()), _num(self.pos_y.get())
        if px_ is not None and py_ is not None:
            new["pos"] = [round(px_, 3), round(py_, 3)]
        w, h = _num(self.wafer_w.get()), _num(self.wafer_h.get())
        wafer = {"w": round(w, 3), "h": round(h, 3)} if w and h and w > 0 and h > 0 else d["wafer"]
        for k, v in new.items():
            if d["template"].get(k) != v:
                ch = True
        if wafer != d["wafer"]:
            ch = True
        if not ch:
            return
        self.snapshot()
        d["template"].update(new)
        d["wafer"] = wafer
        self._update_tips()
        self.changed()

    def tc_box_preview(self, box):
        """v0.59：框範本中心時的預覽 → (中心 or None, 框到的形狀的外框 [bbox])。用 placed() 算好的外框，不重算形狀。"""
        x0, y0, x1, y1 = (min(box[0], box[2]), min(box[1], box[3]), max(box[0], box[2]), max(box[1], box[3]))
        inside = [b for s, b in self.placed()
                  if len(s.pts) and not (s.meta or {}).get("deleted")
                  and b[0] >= x0 and b[1] >= y0 and b[2] <= x1 and b[3] <= y1]
        if not inside:
            return None, []
        u = geom.bbox_union(inside)
        return ((u[0] + u[2]) / 2.0, (u[1] + u[3]) / 2.0), inside

    def _draw_tc_preview(self, cv, box):
        c, inside = self.tc_box_preview(box)
        self._tc_preview = c
        if c is None:
            return
        col = "#f97316"
        for b in inside[:400]:                            # 框到的 marker：橘色細框
            cv.poly([(b[0], b[1]), (b[2], b[1]), (b[2], b[3]), (b[0], b[3])], outline=col, width=1)
        r = 14 / max(cv.s, 1e-12)                         # 十字：螢幕上 14 pixel
        cv.poly([(c[0] - r, c[1]), (c[0] + r, c[1])], outline="#ffffff", width=5, closed=False)
        cv.poly([(c[0], c[1] - r), (c[0], c[1] + r)], outline="#ffffff", width=5, closed=False)
        cv.poly([(c[0] - r, c[1]), (c[0] + r, c[1])], outline=col, width=2, closed=False)
        cv.poly([(c[0], c[1] - r), (c[0], c[1] + r)], outline=col, width=2, closed=False)
        u, v = cv.w2s(*c)
        cv.cv.create_text(u + 10, v - 10, text=f"中心（{len(inside)} 個）", fill=col, anchor="sw",
                          font=T.font_exact(9, "bold"))

    def pick_template_center(self, point=None, box=None):
        """v0.59：在設計圖上點一點（吸附）或框一塊（框裡的範本形狀合起來的中心）→ 範本中心。
        範本中心會放到樣品的位置 → 點的那一點（例如中間 marker 陣列的中心）就對到樣品。→ 新的中心（範本座標）或 None。"""
        if self.tpl is None:
            self.app.status("先在第 1 步選範本檔", "warn")
            return None
        how = ""
        if box is not None:
            got = P.center_in_box([s for s, _b in self.placed() if not (s.meta or {}).get("deleted")], box)
            if got is None:
                self.app.status("框裡沒有整個框到的範本形狀：框大一點，把中間的 marker 陣列整個框進去", "warn")
                return None
            x, y = got
            how = "框裡 marker 的正中心"
        else:
            x, y = self._snap_design(*point) if not getattr(self, "_no_snap", False) else point
            how = "點的位置" if (x, y) == tuple(point) else "吸附到的頂點 / marker 中心"
        c = P.design_to_template(self.d, self.tpl, x, y)
        self.snapshot()
        self.d["template"]["center"] = [round(c[0], 3), round(c[1], 3)]
        self._fill_layout()
        self._update_tips()
        self.changed()
        self.zoom_sample(tight=False)
        where = ("這一點已經放到樣品的位置" if self.d["template"].get("pos") else
                 "設好樣品位置（「⊙ 貼上平台座標表…」）後這一點會放到樣品那裡")
        self.app.status(f"範本中心 = {how}（範本座標 {c[0]:,.3f}, {c[1]:,.3f}）：{where}"
                        "（Ctrl+Z 復原；「用視野框中心」換回來）", "ok")
        return self.d["template"]["center"]

    def reset_center(self):
        self.snapshot()
        self.d["template"]["center"] = None
        self._fill_layout()
        self._update_tips()
        self.changed()

    def set_sample_pos(self, x, y):
        self.snapshot()
        self.d["template"]["pos"] = [round(float(x), 3), round(float(y), 3)]
        self._fill_layout()
        self._update_tips()
        self.changed()
        self.zoom_sample()

    def open_stage(self):
        from .flake_dialogs import StageDialog
        return StageDialog(self)

    def _fill_layout(self):
        t = self.d["template"]
        self.tpl_lab.configure(text=os.path.basename(t["path"]) if t.get("path") else "（還沒選範本：例如 marker_A.dxf；想先看看按「▶ 看範例」）")
        self.tpl_layers_var.set(", ".join(f"{a}/{b}" for a, b in (t.get("layers") or [[1, 1]])))
        c = P.template_center(self.d, self.tpl)
        self.tc_x.set(_f3(c[0]))
        self.tc_y.set(_f3(c[1]))
        pos = t.get("pos")
        self.pos_x.set(_f3(pos[0]) if pos else "")
        self.pos_y.set(_f3(pos[1]) if pos else "")
        self.wafer_w.set(f"{self.d['wafer']['w']:g}")
        self.wafer_h.set(f"{self.d['wafer']['h']:g}")

    def export_layout_only(self, folder=None):
        if self.tpl is None:
            self.app.status("先選範本檔", "warn")
            return None
        if folder is None:                                # v0.49：選存到哪裡
            from . import export_dest as XD
            folder = XD.ask_folder(self.app, "flake_export", self.app.root, self._dest_folder(), "匯出版圖到哪個資料夾")
            if folder is None:
                return None
        base = P.safe_name((self.base_var.get().strip() or self._default_base()) + "_markers")
        from ..layout import dxf, gds
        shapes = P.all_shapes(self.d, self.tpl, which=("wafer", "template"))
        os.makedirs(folder, exist_ok=True)
        p1 = dxf.write(os.path.join(folder, base + ".dxf"), shapes, self.layers.triples())
        texts = P.empty_layer_texts(shapes, self.layers.triples())      # v0.58：每一層都在（空的層放文字標籤）
        gds.write_hier(os.path.join(folder, base + ".gds"), shapes, {}, (), texts)
        P.write_lyp(os.path.join(folder, base + ".lyp"), list(self.layers.entries))
        self.app.status(f"已匯出版圖：{p1}（與 .gds）", "ok", open_path=folder)
        return p1

    # ================================================================== 2 對位
    def add_photo_dialog(self):
        init = self._sample_dir() or None
        ps = FH.ask_open("om_photo", self.app.root, "開啟 OM 照片", multiple=True, initialdir=init)
        self.add_photos(list(ps))

    def add_photos(self, paths):
        """一次加好幾張：在背景讀檔（大的 TIFF 讀好幾秒時畫面不會停住），讀好再放上來。"""
        paths = [p for p in paths if p]
        if not paths:
            return
        if len(paths) == 1 and os.path.getsize(paths[0]) < 8 * 1024 * 1024:
            self.add_photo(paths[0])               # 一張、不大：直接開
            return
        self.app.status(f"讀取照片中…（{len(paths)} 張）")

        def work():
            out = [(p, _read_rgb(p)) for p in paths]
            self.app.post(("call", lambda: self._photos_read(out)))
        self.app.submit(work)

    def _photos_read(self, out):
        for p, im in out:
            if isinstance(im, Exception):
                self.app.status(f"開不了照片 {os.path.basename(p)}：{im}。{FH.explain('om_photo')}", "error")
                continue
            self._keep_img(p, im)
            self.add_photo(p)

    def add_photo(self, path):
        img = self._image(path)
        if img is None:
            return None
        self.snapshot()
        ph = P.new_photo(path)
        ph["size"] = [img.width, img.height]
        self.d["photos"].append(ph)
        self.photo_i = len(self.d["photos"]) - 1
        self._fill_photos()
        self._fill_points()
        self._sync_photos()
        self.changed()
        self.zoom_photo()
        self.app.status(f"已開啟照片 {os.path.basename(path)}（{img.width}×{img.height}）：接著點三個對位點")
        return ph

    def _image(self, path):
        """原尺寸照片（點對位點、放大鏡、魔術棒要用）。最近用過的 FULL_KEEP 張留在記憶體，其他的關掉。"""
        if path in self._imgs:
            im = self._imgs.pop(path)
            self._imgs[path] = im                  # 移到最後 = 最近用過
            return im
        im = _read_rgb(path)
        if isinstance(im, Exception):
            self.app.status(f"開不了照片：{im}", "error")
            return None
        self._keep_img(path, im)
        return im

    # ================================================================== v0.25 自動對位
    @property
    def auto(self):
        if getattr(self, "_auto", None) is None:
            from .flake_autoalign import AutoAligner
            self._auto = AutoAligner(self)
        return self._auto

    def auto_status(self, text, kind="ok"):
        col = {"ok": T.SUCCESS, "warn": T.WARNING, "error": T.ERROR, "busy": T.TEXT}.get(kind, T.MUTED)
        try:
            self.auto_lab.configure(text=text, fg=col)
        except tk.TclError:
            pass
        busy = kind == "busy"
        for b in (self.auto_btn, self.auto_all_btn, self.refine_btn, self.next_btn):
            try:
                b.state(["disabled"] if busy else ["!disabled"])
            except tk.TclError:
                pass

    def auto_align_one(self, on_done=None):
        return self.auto.run_one(on_done)

    def auto_align_all(self, on_done=None):
        return self.auto.run_all(on_done)

    def auto_refine(self, on_done=None):
        return self.auto.refine_current(on_done)

    def auto_next(self):
        return self.auto.next_candidate()

    def _keep_img(self, path, im):
        self._photo_bad.discard(path)
        self._imgs[path] = im
        tb = getattr(self, "photo_thumbs", None)
        if tb is not None:
            tb.opened([i for i, p in self._photo_paths.items() if p == path])      # 大檔讀進來了：小圖補上
        while len(self._imgs) > self.full_keep:
            self._imgs.pop(next(iter(self._imgs)))

    def _display(self, path, current):
        """畫布用的照片：目前這張用原尺寸（對位要準）；其他已對位的照片用縮小版（省記憶體）。
        回傳 (照片, 倍率)：倍率 = 原尺寸 pixel / 這張照片的 pixel。"""
        if current:
            im = self._image(path)
            return (im, 1.0) if im is not None else (None, 1.0)
        if path in self._disp:
            return self._disp[path]
        im = self._imgs.get(path)
        if im is None:                             # 不放進原尺寸的快取：不要把目前這張擠掉
            im = _read_rgb(path)
            if isinstance(im, Exception):
                return None, 1.0
        small, f = _shrink(im, self.display_max)
        if f <= 1.0:
            return im, 1.0
        self._disp[path] = (small, f)
        return self._disp[path]

    def _preload_photos(self):
        """開設計檔時：在背景先讀好照片（之後切換照片不用等）。"""
        if self._photo_wait:
            self._load_waiting()
            return
        paths = [ph["path"] for ph in self.d.get("photos", []) if os.path.isfile(ph.get("path", ""))]
        cur = self.photo()
        want = [cur["path"]] if cur and cur["path"] in paths else []
        want += [p for p in paths if p not in want][:self.full_keep - len(want)]
        todo = [p for p in want if p not in self._imgs and p not in self._loading]
        if not todo:
            return
        self._loading.update(todo)

        def work():
            out = [(p, _read_rgb(p)) for p in todo]
            self.app.post(("call", lambda: self._preloaded(out)))
        self.app.submit(work)

    def _big_photos(self, d):
        """這份設計要在背景讀的照片：還沒讀過、檔案加起來超過 BG_PHOTO_BYTES 才需要（小的當場讀，和以前一樣）。→ {路徑}"""
        todo, size = [], 0
        for ph in d.get("photos", []):
            p = ph.get("path") or ""
            if p in todo or p in self._imgs or p in self._disp:
                continue
            try:
                size += os.path.getsize(p)
            except OSError:
                continue
            todo.append(p)
        return set(todo) if size > BG_PHOTO_BYTES else set()

    def _load_waiting(self):
        """背景讀 _photo_wait 的照片：一張讀好就放上去一張（目前那張最先）。不是目前那張的在背景就縮好。
        原尺寸的留 full_keep 張（之後切換照片不用等），其他只留縮小的。途中開了別的設計 → 剩下的不讀、不放
        （用流水號認，不用 self.d 認：復原會把 self.d 換成另一份，照片還是要放上來）。"""
        cur = self.photo()
        first = cur["path"] if cur else None
        self._wait_gen = gen = getattr(self, "_wait_gen", 0) + 1
        todo = sorted((p for p in self._photo_wait), key=lambda p: (p != first, p))
        self._loading.update(todo)

        def work():
            for i, p in enumerate(todo):
                if self._wait_gen != gen or self.app.dead:
                    return
                im, small = _read_rgb(p), None
                if p != first and not isinstance(im, Exception):
                    small = _shrink(im, self.display_max)
                    if i >= self.full_keep:
                        im = None                        # 原尺寸的不留（好幾張一起留會用掉幾百 MB）
                self.app.post(("call", lambda p=p, im=im, small=small: self._waited(gen, p, im, small)))
        self.app.submit(work)

    def _waited(self, gen, path, im, small):
        if self._wait_gen != gen:
            return
        self._loading.discard(path)
        self._photo_wait.discard(path)
        if isinstance(im, Exception):
            self.app.status(f"開不了照片 {os.path.basename(path)}：{im}", "error")
            self._photo_bad.add(path)
            return
        if small is not None:
            self._disp[path] = small
        if im is not None:
            self._keep_img(path, im)
        self._sync_photos()
        self.canvas.redraw_soon()

    def _preloaded(self, out):
        for p, im in out:
            self._loading.discard(p)
            if not isinstance(im, Exception) and p not in self._imgs:
                self._keep_img(p, im)

    def photo(self):
        ph = self.d["photos"]
        if not ph:
            return None
        self.photo_i = max(0, min(self.photo_i, len(ph) - 1))
        return ph[self.photo_i]

    def remove_photo(self):
        ph = self.photo()
        if ph is None:
            return
        self.snapshot()
        self.d["photos"].remove(ph)
        self.photo_i = max(0, self.photo_i - 1)
        self._fill_photos()
        self._fill_points()
        self._sync_photos()
        self.changed()

    def pick_photo(self, i):
        if i is None or i < 0:
            return
        self.photo_i = i
        self._fill_points()
        self._sync_photos()
        ph = self.photo()
        if ph and not ph.get("affine"):
            self.zoom_photo()
        self.canvas.redraw_soon()

    def _photo_thumb(self, iid):
        """照片小圖（背景）：已經讀進來的直接縮；沒讀過的只讀小檔、JPG（JPG 可以只解一小張，很快）。"""
        from PIL import Image, ImageOps
        path = self._photo_paths.get(iid)
        im = self._imgs.get(path) or (self._disp.get(path) or (None,))[0]
        w, h = self.photo_thumbs.w, self.photo_thumbs.h
        if im is None:
            jpg = str(path).lower().endswith((".jpg", ".jpeg"))
            if not path or (not jpg and os.path.getsize(path) > 4_000_000):
                return None
            with Image.open(path) as f:
                f.draft("RGB", (w * 4, h * 4))
                im = f.convert("RGB")
        from ..core import thumbs as TH
        return TH._done(ImageOps.fit(im, (w, h)), w, h, T.CARD)

    def _fill_photo_tree(self):
        tv = getattr(self, "photo_tree", None)
        if tv is None:
            return
        tv.delete(*tv.get_children())
        photos = (self.d or {}).get("photos", [])
        now = {str(i): ph.get("path") for i, ph in enumerate(photos)}
        for i, p in list(self._photo_paths.items()):         # 刪掉、換過的照片：編號一樣也不能沿用舊的小圖
            if now.get(i) != p:
                self.photo_thumbs._photos.pop(i, None)
        self._photo_paths = now
        for i in P.mag_order(photos):                     # 倍率最大（µm/pixel 最小、看到的 marker 最少）在最上面
            ph = photos[i]
            res, how = P.photo_um_px(ph, photos)
            txt = "未知" if res is None else (f"{res:.3g}" if how == "對位" else f"≈{res:.2g}")
            tv.insert("", "end", iid=str(i), image=self.photo_thumbs.image(str(i)),
                      values=("✓" if ph.get("visible", True) else "—", ph["name"], txt))
        self.photo_thumbs.changed()
        if self.d and self.d.get("photos") and tv.exists(str(self.photo_i)):
            tv.selection_set(str(self.photo_i))
        hint = getattr(self, "_photo_hint", None)
        if hint is not None:
            hint.refresh()

    def _photo_tree_click(self, e):
        tv = self.photo_tree
        iid = tv.identify_row(e.y)
        if not iid:
            return None
        if tv.identify_column(e.x) == "#1":
            return self.toggle_photo_visible(int(iid))
        ph = self.d["photos"][int(iid)] if int(iid) < len(self.d["photos"]) else None
        if ph is not None and self.mode == "select" and ph.get("visible", True) and self.gs.photo_rec(ph["id"]):
            self.gs.select_photo(ph["id"])               # v0.36：點一下 = 在畫布上選這張（可以拖、轉）
        return None

    def _photo_tree_double(self, e):
        iid = self.photo_tree.identify_row(e.y)
        if iid:
            self.pick_photo(int(iid))

    def toggle_photo_visible(self, i):
        ph = self.d["photos"][i]
        ph["visible"] = not ph.get("visible", True)
        self._fill_photo_tree()
        self._sync_photos()
        self.canvas.redraw_soon()
        self.changed(redraw=False)
        return ph["visible"]

    def _fill_photos(self):
        self._fill_photo_tree()
        names = []
        photos = self.d["photos"]
        self._photo_order = P.mag_order(photos)           # v0.36：照倍率排（倍率最大的在最上面）
        for i in self._photo_order:
            ph = photos[i]
            res, how = P.photo_um_px(ph, photos)
            mag = "" if res is None else (f"　{res:.3g} µm/px" if how == "對位" else f"　≈{res:.2g} µm/px（{how}）")
            names.append(f"{i + 1}. {ph['name']}" + ("　✓ 已對位" if ph.get("affine") else "　（未對位）") + mag)
        self.photo_cb.configure(values=names)
        if names:
            k = self._photo_order.index(self.photo_i) if self.photo_i in self._photo_order else 0
            self.photo_cb.current(k)
        else:
            self.photo_var.set("（還沒有照片）")

    def _photo_cb_picked(self):
        k = self.photo_cb.current()
        order = getattr(self, "_photo_order", None) or list(range(len(self.d["photos"])))
        if 0 <= k < len(order):
            self.pick_photo(order[k])

    def _fill_points(self):
        ph = self.photo()
        if getattr(self, "ref_cb", None) is not None:
            self._fill_refs()
        for i, (pxl, vx, vy) in enumerate(self.pt_rows):
            pt = (ph["points"][i] if ph and i < len(ph["points"]) else {"px": None, "um": None})
            pxl.configure(text=f"pixel ({pt['px'][0]:.1f}, {pt['px'][1]:.1f})" if pt.get("px") else "未點選",
                          fg=T.TEXT if pt.get("px") else T.FAINT)
            vx.set(_f3(pt["um"][0]) if pt.get("um") else "")
            vy.set(_f3(pt["um"][1]) if pt.get("um") else "")
        if getattr(self, "pt_table", None) is not None:
            self.pt_table.redraw_soon()                       # pixel 狀態改了：表重畫（v0.64）
        self._show_checks()
        if ph is not None:
            self.alpha_var.set(float(ph.get("alpha", 1.0)))
        mk = getattr(self, "mk", None)
        if mk is not None:
            if ph is None or ph.get("id") != getattr(mk, "_ph_id", None):
                mk.sel = None                              # 換照片：不要留著上一張選的 marker
                mk._ph_id = ph.get("id") if ph else None
            mk.refresh()

    def read_point_um(self, i):
        ph = self.photo()
        if ph is None:
            return
        _, vx, vy = self.pt_rows[i]
        x, y = _num(vx.get()), _num(vy.get())
        pt = ph["points"][i]
        new = [round(x, 3), round(y, 3)] if x is not None and y is not None else None
        if new != pt.get("um"):
            self.snapshot()
            pt["um"] = new
            self.changed()

    def _commit_typed(self):
        """座標欄位打好了、但還沒離開欄位（例如直接去照片上點下一個 marker）：先存起來，
        不然重新顯示對位點時會被清掉（同一張照片才這樣做；換照片時欄位是上一張的）。"""
        for i in range(len(self.pt_rows)):
            self.read_point_um(i)

    def set_point(self, i, px=None, um=None):
        """程式用（自我測試）：直接設定對位點。"""
        self._commit_typed()
        ph = self.photo()
        if px is not None:
            ph["points"][i]["px"] = [float(px[0]), float(px[1])]
        if um is not None:
            ph["points"][i]["um"] = [round(float(um[0]), 3), round(float(um[1]), 3)]
        self._fill_points()

    def solve_alignment(self):
        ph = self.photo()
        if ph is None:
            self.app.status("先開一張 OM 照片", "warn")
            return None
        for i in range(4):
            self.read_point_um(i)
        missing = [str(i + 1) for i in range(3) if not (ph["points"][i].get("px") and ph["points"][i].get("um"))]
        if missing:
            self.app.status(f"點 {'、'.join(missing)} 還沒點選或還沒輸入座標", "warn")
            return None
        self.snapshot()
        try:
            aff = P.solve_photo(ph)
        except ValueError as e:
            self.app.status(str(e), "warn")
            return None
        self._fill_photos()
        self._show_checks()
        self._sync_photos()
        self.changed()
        self.zoom_photo()
        return aff

    def _show_checks(self):
        for w in self.check_box.winfo_children():
            w.destroy()
        ph = self.photo()
        if ph is None or not ph.get("affine"):
            return
        ch = P.photo_checks(ph)
        icon = {"ok": ("✓", T.SUCCESS), "warn": ("!", T.WARNING), "bad": ("✗", T.ERROR)}
        lvl = worst(ch)
        tk.Label(self.check_box, text=["對位看起來沒問題", "對位要注意", "對位可能有錯"][lvl], bg=T.CARD,
                 fg=[T.SUCCESS, T.WARNING, T.ERROR][lvl], font=T.font(10, "bold"), anchor="w").pack(fill="x")
        for l, msg in ch:
            ic, col = icon[l]
            r = tk.Frame(self.check_box, bg=T.CARD)
            r.pack(fill="x")
            tk.Label(r, text=ic, bg=T.CARD, fg=col, font=T.font(9, "bold"), width=2).pack(side="left", anchor="n")
            fit_label(tk.Label(r, text=msg, bg=T.CARD, fg=T.TEXT, font=T.font(8), anchor="w", justify="left"), 12).pack(
                side="left", fill="x", expand=True)

    def _sync_photos(self):
        """畫布上的照片：已對位 → 用對位；沒對位 → 只有目前這張，暫時 1 pixel = 1 µm。"""
        out = []
        for i, ph in enumerate(self.d["photos"]):
            if not os.path.isfile(ph["path"]):
                continue
            if ph["path"] in self._photo_wait or ph["path"] in self._photo_bad:
                continue                               # 還在背景讀（讀好會再叫一次）；讀不了的不要每次重畫都再試
            aff = P.photo_affine(ph)
            if aff is None and i != self.photo_i:
                continue
            img, f = self._display(ph["path"], i == self.photo_i)
            if img is None:
                continue
            if aff is None:
                aff = Affine.identity_flip(1.0, img.height)
                aff.M[:, 2] += np.array(self._photo_origin(), float)
                pl = P.photo_place(ph)                 # v0.36：沒對位的照片也可以先拖、轉（暫時放的位置）
                if pl is not None:
                    aff = aff.then(pl)
            elif f != 1.0:                         # 縮小版：先放大回原尺寸的 pixel，再用原本的對位
                aff = Affine([[f, 0.0, 0.0], [0.0, f, 0.0]]).then(aff)
            rec = {"img": img, "aff": aff, "scale": f, "visible": ph.get("visible", True), "alpha": float(ph.get("alpha", 1.0)),
                   "bright": float(ph.get("bright", 1.0)), "contrast": float(ph.get("contrast", 1.0)),   # v0.43
                   "id": ph["id"], "aligned": ph.get("affine") is not None}
            # 目前這張畫在最上面
            if i == self.photo_i:
                out.append(rec)
            else:
                out.insert(0, rec)
        # 已對位的照片依倍率疊：低倍率（µm/pixel 大）先畫在下面，倍率最大（看到的 marker 最少）的在最上面
        out.sort(key=lambda r: (r["aligned"], -r["aff"].info()["um_per_px_x"] / max(r["scale"], 1e-9)
                                if r["aligned"] else 0))
        cur = self.photo()
        on_top = cur is not None and (self.mode in ("pt", "pick_um", "scalebar") or not cur.get("affine"))
        if self.mode == "pick_ref":                        # 點對照的照片：它要在最上面（目前這張還沒對好，放在旁邊）
            on_top = False
        if on_top:                                         # 正在點對位點時目前這張在最上面；其他時候高倍率在上
            idx = next((k for k, r in enumerate(out) if r["id"] == cur["id"]), None)
            if idx is not None:
                out.append(out.pop(idx))
        for r in out:
            old = next((p for p in self.canvas.photos if p.get("id") == r["id"] and p.get("img") is r["img"]), None)
            if old is not None and "rgba" in old:
                r["rgba"] = old["rgba"]
        if self.show["photo"]:
            from .flake_raman_ui import layer_records
            out += layer_records(self)                     # Raman 分布圖疊在照片上面
        self.canvas.photos = out if self.show["photo"] else []

    def _photo_origin(self):
        """沒對位的照片暫時放在哪裡（設計圖座標）：晶片左上角外面，不會和設計圖重疊。"""
        return (0.0, float(self.d["wafer"]["h"]) + 500.0)

    def _set_alpha(self):
        ph = self.photo()
        if ph is None:
            return
        ph["alpha"] = round(float(self.alpha_var.get()), 2)
        for r in self.canvas.photos:
            if r.get("id") == ph["id"]:
                r["alpha"] = ph["alpha"]
        self.canvas.redraw_soon(30)

    def _set_bc(self, bright=None, contrast=None):
        """v0.43：目前這張照片的亮度 / 對比（存在設計檔，只影響畫面）。"""
        ph = self.photo()
        if ph is None:
            return
        ph["bright"] = round(float(self.bright_var.get() if bright is None else bright), 2)
        ph["contrast"] = round(float(self.contrast_var.get() if contrast is None else contrast), 2)
        for r in self.canvas.photos:
            if r.get("id") == ph["id"]:
                r["bright"], r["contrast"] = ph["bright"], ph["contrast"]
        self.canvas.redraw_soon(60)

    def photo_px(self, x, y):
        """設計圖座標 → 目前這張照片的 pixel。"""
        rec = next((r for r in self.canvas.photos if self.photo() and r.get("id") == self.photo()["id"]), None)
        if rec is None:
            return None
        return rec["aff"].inverse()(np.array([x, y], float))

    def photo_to_um(self, px):
        rec = next((r for r in self.canvas.photos if self.photo() and r.get("id") == self.photo()["id"]), None)
        if rec is None:
            return None
        return rec["aff"](np.asarray(px, float))

    def zoom_photo(self, ph=None):
        ph = ph or self.photo()
        if ph is None:
            return
        rec = next((r for r in self.canvas.photos if r.get("id") == ph["id"]), None)
        if rec is None:
            self._sync_photos()
            rec = next((r for r in self.canvas.photos if r.get("id") == ph["id"]), None)
        if rec is None:
            return
        w, h = rec["img"].width, rec["img"].height
        c = rec["aff"](np.array([(0, 0), (w, 0), (0, h), (w, h)], float))
        self.canvas.fit((c[:, 0].min(), c[:, 1].min(), c[:, 0].max(), c[:, 1].max()), 0.03)

    def _snap_px(self, px):
        if not self.snap_var.get():
            return px
        ph = self.photo()
        img = self._image(ph["path"]) if ph else None
        if img is None:
            return px
        x0, y0 = int(px[0]) - 60, int(px[1]) - 60
        crop = np.asarray(img.crop((x0, y0, x0 + 120, y0 + 120)))
        blobs = FL.gold_blobs(crop, min_area=12)
        if not blobs:
            return px
        bx, by, _ = min(blobs, key=lambda b: (b[0] + x0 - px[0]) ** 2 + (b[1] + y0 - px[1]) ** 2)
        if math.hypot(bx + x0 - px[0], by + y0 - px[1]) < 40:
            return [bx + x0, by + y0]
        return px

    def _snap_ref(self, ref, x, y, tol_px=12):
        """從對好的照片點（v0.55）：吸附到附近描好的 flake 的角、或對照照片裡的金色 marker 中心（螢幕上 tol_px 以內）。
        → (x, y, 吸到什麼 or "")。按住 Alt 不吸附。"""
        if getattr(self, "_no_snap", False):
            return x, y, ""
        tol = tol_px / max(self.canvas.s, 1e-12)
        best = (None, tol * tol, "")
        for f in self.d.get("flakes", []):
            for q in f.get("pts") or []:
                d2 = (q[0] - x) ** 2 + (q[1] - y) ** 2
                if d2 < best[1]:
                    best = ((float(q[0]), float(q[1])), d2, "flake 的角")
        rec = next((r for r in self.canvas.photos if r.get("id") == ref.get("id")), None)
        img = self._image(ref["path"]) if rec is not None else None
        if img is not None:
            try:
                px = rec["aff"].inverse()(np.array([x, y], float))
                um_px = max(abs(float(rec["aff"].info()["um_per_px_x"])), 1e-12)
                r_px = int(min(80, max(10, tol / um_px)))
                x0, y0 = int(px[0]) - r_px, int(px[1]) - r_px
                crop = np.asarray(img.crop((x0, y0, x0 + 2 * r_px, y0 + 2 * r_px)))
                for bx, by, _ in FL.gold_blobs(crop, min_area=12):
                    q = rec["aff"](np.array([bx + x0, by + y0], float))
                    d2 = (q[0] - x) ** 2 + (q[1] - y) ** 2
                    if d2 < best[1]:
                        best = ((float(q[0]), float(q[1])), d2, "marker 中心")
            except Exception:                              # noqa: BLE001 - 吸不到就照點的位置
                pass
        if best[0] is None:
            return x, y, ""
        return best[0][0], best[0][1], best[2]

    def _snap_design(self, x, y):
        """設計圖上點一下 → 吸附到最近的範本頂點或小形狀（marker）的中心。"""
        best = (None, 1e18)
        tol = 12 / self.canvas.s
        for s, b in self.placed():
            if b[0] - tol > x or b[2] + tol < x or b[1] - tol > y or b[3] + tol < y:
                continue
            cand = list(s.pts)
            if max(b[2] - b[0], b[3] - b[1]) < 60:
                cand.append(np.array(geom.centroid(s.pts)))
            for q in cand:
                d = (q[0] - x) ** 2 + (q[1] - y) ** 2
                if d < best[1]:
                    best = (q, d)
        if best[0] is not None and best[1] <= tol * tol * 4:
            return float(best[0][0]), float(best[0][1])
        return x, y

    # ================================================================== 3 描 flake
    def _materials(self):
        names = [e.get("name") for e in self.layers.role("flake") if e.get("name")]
        return list(dict.fromkeys(names + MATERIALS))

    def _update_layer_hint(self):
        nm = self.mat_var.get().strip()
        if not nm:
            self.layer_hint.configure(text="")
            return
        e = self.layers.by_name(nm, "flake") or self.layers.by_name(nm)
        if e is not None:
            self.layer_hint.configure(text=f"圖層 {e['layer']}/{e['datatype']} {e.get('name', '')}")
        else:
            n = self.layers.next_free()
            self.layer_hint.configure(text=f"新材料 → 會用圖層 {n}/0（下一個空的編號），可以在圖層表改")

    def _role_key(self):
        v = self.role_var.get()
        return next((k for k, t in FLAKE_ROLES.items() if t == v), "target")

    def add_flake(self, pts, name=None, role=None, source="manual"):
        pts = geom.snap(geom.dedupe(pts))
        if len(pts) < 3 or abs(geom.area(pts)) < 1e-6:
            return None
        name = (name or self.mat_var.get().strip() or "flake")
        role = role or self._role_key()
        if role == "other":
            e = self.layers.by_name("other flakes") or self.layers.set(self.layers.next_free(20, 99), 0,
                                                                    name="other flakes", role="flake")
        else:
            e = self.layers.for_material(name)
        self._save_layers()
        f = {"id": E.new_id("f"), "name": name if role != "other" else "外面的 flake", "layer": [e["layer"], e["datatype"], e.get("name", "")],
             "role": role, "pts": pts.tolist(), "source": source, "visible": True}
        self.d["flakes"].append(f)
        self.st["material"] = name
        self.mat_cb.configure(values=self._materials())
        return f

    def finish_poly(self):
        if self.mode != "poly" or len(self.poly_pts) < 3:
            return
        pts = list(self.poly_pts)
        target = self.mode_arg
        self.poly_pts = []
        self.snapshot()
        if target == "dirt":                      # v0.48：描髒東西
            it = FF.add_dirt(self, pts, "manual")
            FF.refresh(self)
            self.changed()
            if it:
                self.app.status(f"標了一個髒東西（{it['area']:.2f} µm²）", "ok")
            return
        if target in ("free", None):              # v0.57：沒指定 = 一般多邊形（放選的圖層、實心），不是 flake
            ly = self.new_layer() or self._electrode_layer()
            self.d["free"].append({"id": E.new_id("e"), "layer": ly, "pts": geom.snap(pts).tolist(), "kind": "poly"})
            g0 = self.d["free"][-1]
            self.sel = ("free", g0["id"])
            objs = [("free", g0["id"])] + [("free", c["id"]) for c in FD.sym_copies(self, g0)]   # v0.42：對稱畫
            if self.new_layer() is None:          # v0.37：沒有先選圖層 → 加好再問要放哪一層
                self.app.root.after_idle(lambda o=objs: self.ask_layer(o, "多邊形"))
            FX.apply_combine(self, g0, refresh=False)    # v0.53：組合方式；右邊下面一起填（v0.56 不填兩次）
        else:
            f = self.add_flake(pts)
            if f:
                self.sel = ("flake", f["id"])
        self._fill_flakes()
        self.fill_props()
        self.changed()

    def wand_at(self, x, y):
        ph = self.photo()
        if ph is None or not ph.get("affine"):
            self.app.status("魔術棒要先有已對位的照片（第 2 步）", "warn")
            return None
        img = self._image(ph["path"])
        aff = P.photo_affine(ph)
        px = aff.inverse()(np.array([x, y]))
        lim = (px[0] - 700, px[1] - 700, px[0] + 700, px[1] + 700)
        self.st["wand_tol"] = float(self.tol_var.get())
        poly = FL.magic_wand(np.asarray(img), px, tol=float(self.tol_var.get()), limit=lim)
        if poly is None:
            self.app.status("這裡長不出區域：換個地方點，或把容許度調大", "warn")
            return None
        um = aff(poly)
        if abs(geom.area(um)) > 0.25 * float(self.d["wafer"]["w"]) * float(self.d["wafer"]["h"]) or len(um) < 3:
            return None
        self.snapshot()
        f = self.add_flake(um, source="wand")
        if f:
            self.sel = ("flake", f["id"])
            self._fill_flakes()
            self.fill_props()
            self.changed()
            self.app.status(f"✧ {f['name']}：{abs(geom.area(f['pts'])):.1f} µm²（不滿意可以 Ctrl+Z、調容許度再點）", "ok")
        return f

    def auto_others(self):
        ph = self.photo()
        if ph is None or not ph.get("affine"):
            self.app.status("先在第 2 步對位這張照片", "warn")
            return []
        img = np.asarray(self._image(ph["path"]))
        aff = P.photo_affine(ph)
        inv = aff.inverse()
        excl, outlines = [], []
        H_, W_ = img.shape[:2]
        for f in self.d["flakes"]:
            excl.append(inv(np.asarray(f["pts"], float)))
        for s, b in self.placed():
            if s.tag == "template":
                p_ = inv(np.asarray(s.pts, float))
                # v0.46：很大的範本形狀（晶片外框、視野框，範本圖層選了 0/0 時會有）只擋外框線，
                # 不要整片塗掉（以前整張照片都被擋掉 → 找到 0 個）
                if not s.closed or abs(geom.area(p_)) > 0.2 * H_ * W_:
                    outlines.append(p_)
                else:
                    excl.append(p_)
        mask = FL.rasterize(excl, img.shape)
        if outlines:
            mask |= FL.rasterize_lines(outlines, img.shape, width=5)
        from scipy import ndimage
        mask = ndimage.binary_dilation(mask, iterations=4)
        um_px = aff.info()["um_per_px_x"]
        min_px = max(30, int(4.0 / max(um_px ** 2, 1e-9)))          # 至少 4 µm²
        polys = FL.auto_flakes(img, min_area_px=min_px, exclude=mask)
        self._auto_dbg = {"照片": tuple(img.shape), "擋掉的比例": round(float(mask.mean()), 3), "flake": len(self.d["flakes"]),
                          "範本形狀（塗滿）": len(excl) - len(self.d["flakes"]), "範本外框（只擋線）": len(outlines),
                          "範本圖層": self.d["template"].get("layers"), "最小 px": min_px, "找到": len(polys)}
        if not polys:
            self.app.status("沒有找到外面的 flake", "ok")
            return []
        self.snapshot()
        added = []
        for p in polys:
            f = self.add_flake(aff(p), role="other", source="auto")
            if f:
                added.append(f)
        self._fill_flakes()
        self.changed()
        self.app.status(f"找到 {len(added)} 個外面的 flake（紅色）；不要的選了按 Delete", "ok")
        return added

    def auto_others_all(self, on_done=None):
        """v0.25：每張對好的照片都找「外面的 flake / 髒點」；同一個地方只用倍率最高的那張（低倍率只補高倍率沒拍到的地方）。
        影像處理在背景做，找到的再回到主執行緒加進設計。"""
        from .flake_autoalign import obstacles_all
        return obstacles_all(self, on_done)

    def scan_sig(self):
        """「找要避開的東西」是用哪些照片、哪個對位找的（照片換了、重新對位 → 繞線前要再找一次）。"""
        return [[ph["id"], [round(float(v), 3) for r in ph["affine"] for v in r]]
                for ph in self.d.get("photos", []) if ph.get("affine")]

    def need_obstacle_scan(self):
        sig = self.scan_sig()
        return bool(sig) and self.d.get("obstacle_scan") != sig

    def delete_others(self):
        if not any(f.get("role") == "other" for f in self.d["flakes"]):
            return
        self.snapshot()
        self.d["flakes"] = [f for f in self.d["flakes"] if f.get("role") != "other"]
        self.sel = None
        self._fill_flakes()
        self.fill_props()
        self.changed()

    def import_csv(self):
        ps = FH.ask_open("engauge_csv", self.app.root, "讀 flake 輪廓的 CSV（µm 座標）", multiple=True)
        n, bad = 0, []
        for p in ps:
            try:
                pts = P.read_engauge_csv(p)
            except (OSError, UnicodeDecodeError, ValueError):
                pts = None
            if pts is None:
                bad.append(os.path.basename(p))
                continue
            if n == 0:
                self.snapshot()
            nm = os.path.splitext(os.path.basename(p))[0]
            if self.add_flake(pts, nm, "stack" if "hbn" in nm.lower() else "target", "csv"):
                n += 1
        if n:
            self._fill_flakes()
            self.changed()
            self.app.status(f"讀了 {n} 個輪廓（座標當成設計圖的 µm）" + (f"；讀不了：{'、'.join(bad)}" if bad else ""),
                            "warn" if bad else "ok")
        elif bad:                                        # 以前讀不了時什麼都不說：現在說哪裡不對
            self.app.status(f"讀不到輪廓：{'、'.join(bad)}。{FH.explain('engauge_csv')}（每一行「x, y」，至少 3 點）",
                            "error")

    def _fill_flakes(self):
        t = self.flake_tree
        t.delete(*t.get_children())
        self.av.invalidate()
        from ..layout import obstacles as OB
        for f in self.d["flakes"]:
            ly = f.get("layer") or ["", "", ""]
            role = {"target": "目標", "stack": "上下層", "other": "外面"}.get(f.get("role"), "")
            if f.get("role") == "other":
                role = f"外面·{OB.SHORT[self.av.level(f)]}"
            t.insert("", "end", iid=f["id"], values=(f.get("name", ""), f"{ly[0]}/{ly[1]}", role,
                                                      f"{abs(geom.area(f['pts'])):.1f}"))
        from .widgets import tree_resort                   # v0.78：照上次點的欄位排
        tree_resort(t)
        if self.sel and self.sel[0] == "flake" and t.exists(self.sel[1]):
            t.selection_set(self.sel[1])
        hint = getattr(self, "_flake_hint", None)
        if hint is not None:
            hint.refresh()
        self._fill_layer_tree()
        self.av.refresh()

    def _pick_flake_row(self):
        s = self.flake_tree.selection()
        if s and (self.sel != ("flake", s[0])):
            self.sel = ("flake", s[0])
            self.fill_props()
            self.canvas.redraw_soon()

    def flake(self, fid):
        return next((f for f in self.d["flakes"] if f["id"] == fid), None)

    def target_flake(self):
        return next((f for f in self.d["flakes"] if f.get("role") == "target"), None)

    def open_layers(self):
        from .flake_dialogs import LayerDialog
        return LayerDialog(self)

    def layers_changed(self):
        # 圖層名稱改了：flake / 電極用到的名稱跟著改
        for f in self.d["flakes"]:
            e = self.layers.find(f["layer"][0], f["layer"][1])
            if e:
                f["layer"] = [e["layer"], e["datatype"], e.get("name", "")]
        for a in self.d["arrays"]:
            e = self.layers.find(a["layer"][0], a["layer"][1])
            if e:
                a["layer"] = [e["layer"], e["datatype"], e.get("name", "")]
        self._save_layers()
        self._fill_flakes()
        self.mat_cb.configure(values=self._materials())
        self._update_layer_hint()
        self.fill_props()
        self.changed()

    def renumber_layer(self, oly, odt, ly, dt):
        e = self.layers.find(oly, odt)
        nm = e.get("name", "") if e else ""
        for f in self.d["flakes"]:
            if f["layer"][:2] == [oly, odt]:
                f["layer"] = [ly, dt, nm]
        for a in self.d["arrays"]:
            if list(a["layer"][:2]) == [oly, odt]:
                a["layer"] = [ly, dt, nm]
        objs = list(self.d.get("free", [])) + list(self.d.get("texts", []))       # v0.37 形狀、v0.38 文字、區塊裡的
        for c in self.d.get("cells", []):
            objs += list(c.get("shapes", [])) + list(c.get("texts", []))
        for o in objs:
            if o.get("layer") and [int(o["layer"][0]), int(o["layer"][1])] == [oly, odt]:
                o["layer"] = [ly, dt, nm]

    def _save_layers(self):
        self.app.state["flake_layers"] = self.layers.to_list()
        self.app.save_state_soon()

    def _fill_layer_tree(self, force=False):
        from . import flake_layer_panel as FLP
        # v0.44：選一個形狀時每次都把整個設計數一次、圖層表整個重填（Windows 選一下要 46 ms）→ 沒變就不重填
        try:
            key = (getattr(self, "_rev", 0), id(self.d), id(self.layers), repr(self.layers.entries),
                   tuple(sorted(self.hidden_layers())), tuple(self.new_layer() or ()), T.DARK,
                   len(self.layer_tree.get_children()), id(self.tpl), len(self.tips or ()))
        except Exception:                                  # noqa: BLE001
            key = None
        if not force and key is not None and key == getattr(self, "_lt_key", None):
            return
        self._lt_key = key
        counts = {}
        for s in self._all_shapes():
            k = (s.layer, s.datatype)
            counts[k] = counts.get(k, 0) + 1
        FLP.fill(self, counts, self.hidden_layers(), self.new_layer())
        self._fill_new_layer_cb()

    # ---- v0.37：每一層顯示 / 隱藏、雙擊 = 畫在這一層、格點
    def hidden_layers(self):
        out = set()
        for k in self.st.get("hidden_layers") or []:
            try:
                a, b = str(k).split("/")
                out.add((int(a), int(b)))
            except ValueError:
                pass
        return out

    def layer_hidden(self, ly, dt):
        return (int(ly), int(dt)) in self.hidden_layers()

    def toggle_layer(self, iid, show=None):
        """這一層顯示 / 隱藏（只是畫面上，匯出照樣有）。→ 現在看不看得到。"""
        hid = {f"{a}/{b}" for a, b in self.hidden_layers()}
        vis = iid in hid if show is None else bool(show)
        if vis:
            hid.discard(iid)
        else:
            hid.add(iid)
        self.st["hidden_layers"] = sorted(hid)
        self.gs._tm = (None, {})
        if not vis:                                     # 藏起來的那一層：選著的東西拿掉
            self.gs.items = [it for it in self.gs.items if self.gs.layer_of(it) is None or
                             f"{self.gs.layer_of(it)[0]}/{self.gs.layer_of(it)[1]}" != iid]
        self._fill_layer_tree()
        self.canvas.redraw_soon()
        self.app.status(f"{iid} {'顯示' if vis else '隱藏'}（只影響畫面，匯出還是有）", "info")
        return vis

    def _layer_tree_press(self, e):
        t = self.layer_tree
        self._lt_prev = tuple(t.selection())
        row = t.identify_row(e.y)
        if row and t.identify_column(e.x) == "#1":
            from . import flake_layer_panel as FLP
            if FLP.is_group(row):
                FLP.toggle_group(self, row)                # v0.41：群組的「顯示」= 整組
            else:
                self.toggle_layer(row)
            return "break"                                 # 點眼睛那一欄不要改到框選的圖層
        if row and row.startswith("g:") and not (getattr(e, "state", 0) & 0x0005):
            # v0.64：群組點一下（整列哪裡都可以）= 展開 / 收起（以前要雙擊）；點左邊的小三角形照 Tk 自己的（不要切兩次）
            try:
                el = str(t.identify_element(e.x, e.y))
            except tk.TclError:
                el = ""
            if "indicator" not in el:
                t.item(row, open=not t.item(row, "open"))
            return None
        if row and not row.startswith("g:") and not (getattr(e, "state", 0) & 0x0005):
            self.app.root.after_idle(lambda r=row: self.layer_click_draw(r))   # v0.53：像 KLayout，點一層 = 之後畫在這一層
        return None

    def layer_click_draw(self, row):
        """圖層表點一層（沒按 Ctrl / Shift）→ 之後畫的矩形、多邊形、路徑放這一層（像 KLayout 的「目前圖層」）。"""
        t = self.layer_tree
        try:
            if tuple(t.selection()) != (row,):
                return None
            a, b = (int(v) for v in row.split("/"))
        except (tk.TclError, ValueError):
            return None
        cur = self.new_layer()
        if not cur or tuple(cur[:2]) != (a, b):
            self.set_new_layer([a, b])
            self._update_mode_label()
        FX.text_dialog_follow_layer(self)                   # v0.57：加文字的小視窗也跟著換層
        ly = self.new_layer()
        if ly:
            self.app.status(f"之後畫的矩形、多邊形、路徑、文字放在 {ly[0]}/{ly[1]} {ly[2]}（✎）".strip() +
                            "；框選也只選這一層（Ctrl / Shift 點 = 多選幾層、不換畫的圖層）", "info")
        return ly

    def _layer_tree_double(self, e):
        t = self.layer_tree
        row = t.identify_row(e.y)
        if not row or t.identify_column(e.x) == "#1":
            return "break"
        if row.startswith("g:"):                           # 群組：v0.64 起點一下就展開 / 收起（雙擊的第一下已經切過了）
            return "break"
        a, b = (int(v) for v in row.split("/"))
        self.set_new_layer([a, b])
        prev = [i for i in getattr(self, "_lt_prev", ()) if t.exists(i)]
        if prev:
            t.selection_set(prev)                          # 雙擊只是選「畫在哪一層」：框選的圖層照舊
        elif t.selection():
            t.selection_remove(*t.selection())
        self._layer_filter_changed()
        ly = self.new_layer()
        self.app.status(f"之後畫的矩形、多邊形、路徑、contact 都放在 {ly[0]}/{ly[1]} {ly[2]}（✎）".strip(), "ok")
        return "break"

    AUTO_GRID_PX = 6                                       # v0.58：格點「自動」預設螢幕上大約 6 pixel 一格
    AUTO_GRID_CHOICES = (3, 6, 12, 24)                     # v0.59：下拉選單的粗細（也可以自己打「自動 10px」）

    def grid(self, snap=False):
        """格點（µm；0 = 關）。「自動」= 跟著縮放（拉近就變細，拖到哪裡就在哪裡）。
        snap=True：拖曳 / 畫點用 → 按住 Alt 時不對齊格點（v0.57）。"""
        if snap and getattr(self, "_no_snap", False):
            return 0.0
        v = self.st.get("grid")
        if v == "auto":
            return self.auto_grid()
        try:
            return max(0.0, float(v or 0.0))
        except (TypeError, ValueError):
            return 0.0

    def grid_is_auto(self):
        return self.st.get("grid") == "auto"

    def auto_grid(self):
        """現在的縮放下「自動」格點多大：1、2、5 × 10ⁿ µm 裡，螢幕上 ≥ 6 pixel 的最小那個（最小 1 nm）。"""
        cv = getattr(self, "canvas", None)
        s = float(getattr(cv, "s", 0.0) or 0.0)
        return nice_step(self.auto_grid_px() / s) if s > 0 else 1.0

    def auto_grid_px(self):
        """v0.59：「自動」格點的粗細 = 螢幕上大約幾 pixel 一格（2 ～ 50；預設 6）。"""
        try:
            v = float(self.st.get("auto_grid_px") or self.AUTO_GRID_PX)
        except (TypeError, ValueError):
            v = self.AUTO_GRID_PX
        return max(2.0, min(50.0, v))

    @staticmethod
    def auto_grid_label(px):
        return f"自動 {px:g}px"

    def _grid_text(self):
        if self.grid_is_auto():
            return self.auto_grid_label(self.auto_grid_px())
        return "關" if not self.grid() else f"{self.grid():g}"

    def set_grid(self, g):
        self.st["grid"] = "auto" if g == "auto" else float(g or 0.0)
        v = getattr(self, "grid_var", None)
        if v is not None:
            txt = self._grid_text()
            if v.get() != txt:
                v.set(txt)
        self.canvas.redraw_soon()

    def _grid_picked(self):
        t = self.grid_var.get().strip()
        if t.startswith("自動") or t.lower().startswith("auto"):
            m = re.search(r"\d+(?:\.\d+)?", t)              # v0.59：「自動 12px」= 粗細自己選 / 自己打
            self.st["auto_grid_px"] = max(2.0, min(50.0, float(m.group()))) if m else self.AUTO_GRID_PX
            self.set_grid("auto")
            self.app.status(f"格點自動（螢幕上大約 {self.auto_grid_px():g} pixel 一格，跟著縮放變細；數字越大越粗）；"
                            "按住 Alt 拖 = 完全不對齊", "info")
            return
        try:
            g = 0.0 if t == "關" else float(t)
        except ValueError:
            g = 0.0
        self.set_grid(g)
        self.app.status(f"格點 {g:g} µm：畫的點、拖曳的距離都對齊格點（按住 Alt 拖 = 不對齊）" if g else "格點關掉", "info")

    def grid_xy(self, x, y):
        if (self.st.get("grid_kind") or "square") == "polar" and self.grid():   # v0.43：極座標格點
            return FM.polar_snap(self, x, y)
        return FS.snap_grid(x, y, self.grid())

    def _draw_grid(self, cv, vb):
        g = self.grid()
        if not g:
            return
        step = next((g * m for m in (1, 5, 10, 50, 100, 500, 1000, 5000, 10000, 50000, 100000) if g * m * cv.s >= 10),
                    None)                                  # 太密：每 5 / 10 / 50… 格畫一個點
        if step is None:
            return
        x0, y0, x1, y1 = vb
        i0, i1 = math.floor(x0 / step), math.ceil(x1 / step)
        j0, j1 = math.floor(y0 / step), math.ceil(y1 / step)
        if (i1 - i0) * (j1 - j0) > 6000:
            return
        c = cv.cv
        for i in range(i0, i1 + 1):
            for j in range(j0, j1 + 1):
                u, v = cv.w2s(i * step, j * step)
                c.create_line(u, v, u + 1, v, fill="#9ca3af")

    def _layer_filter_changed(self):
        lab = getattr(self, "layer_filter_lab", None)
        if lab is None:
            return
        flt = self.gs.layer_filter()
        txt = ("框選只選：" + "、".join(f"{a}/{b}" for a, b in sorted(flt)) if flt else "框選：全部圖層")
        if str(lab.cget("text")) != txt:
            lab.configure(text=txt)
        row = self.layer_filter_row
        try:
            if flt and not row.winfo_manager():
                row.pack(side="bottom", fill="x", after=self._layer_btn)
            elif not flt and row.winfo_manager():
                row.pack_forget()
        except tk.TclError:
            pass

    def clear_layer_filter(self):
        t = self.layer_tree
        if t.selection():
            t.selection_remove(*t.selection())
        self._layer_filter_changed()

    def set_layer_filter(self, keys):
        """程式用（自我測試）：框選只選這些圖層（[(layer, datatype)]；空的 = 全部）。"""
        t = self.layer_tree
        ids = [f"{int(a)}/{int(b)}" for a, b in keys if t.exists(f"{int(a)}/{int(b)}")]
        if ids:
            t.selection_set(ids)
        else:
            self.clear_layer_filter()
        self._layer_filter_changed()
        return ids

    # ================================================================== 4 電極
    def _electrode_layer(self):
        cur = self.st.get("electrode_layer")
        el = self.layers.electrode_layers()
        if cur:
            e = self.layers.find(cur[0], cur[1])
            if e and e.get("role") == "electrode":
                return [e["layer"], e["datatype"], e.get("name", "")]
        e = self.layers.find(11, 11) or (el[0] if el else {"layer": 11, "datatype": 11, "name": "LC"})
        return [e["layer"], e["datatype"], e.get("name", "")]

    def _flake_center(self):
        f = self.target_flake()
        if f:
            return geom.centroid(f["pts"])
        x0, y0, x1, y1 = self.canvas.view_box()
        return ((x0 + x1) / 2, (y0 + y1) / 2)

    NEW_ARRAY = {"n": 4, "w": 1.0, "s": 2.0, "L": 4.0, "angle": 0.0, "trim": True, "r": 0.3}

    def new_array_params(self):
        """v0.36：左邊「新的 contact 陣列」那一排（放之前就可以改：數量、寬、間距、長、角度、要不要裁到 flake 邊緣）。"""
        p = dict(self.NEW_ARRAY, **(self.st.get("new_array") or {}))
        vs = getattr(self, "na_vars", None) or {}
        for k, v in vs.items():
            try:
                x = v.get() if k == "trim" else float(str(v.get()).strip())
            except (ValueError, tk.TclError):
                continue
            if k == "n":
                if x >= 1 and x == int(x) and x <= 64:
                    p[k] = int(x)
            elif k == "angle":
                p[k] = round(x % 360.0, 3)
            elif k == "trim":
                p[k] = bool(x)
            elif k == "r":
                if x >= 0:
                    p[k] = round(x, 4)
            elif x > 0:
                p[k] = round(x, 4)
        return p

    def _save_new_array(self):
        self.st["new_array"] = self.new_array_params()
        self.na_summary()

    def add_array(self, ask=False, **kw):
        cx, cy = self._flake_center()
        na = self.new_array_params()
        self._save_new_array()
        p = dict(n=na["n"], w=na["w"], s=na["s"], L=na["L"], angle=na["angle"], cx=round(cx, 3), cy=round(cy, 3),
                 layer=self.new_layer() or self._electrode_layer())
        trim = kw.pop("trim", na["trim"])
        tip_r = kw.pop("tip_r", na.get("r", 0.0))
        p.update(kw)
        self.snapshot()
        a = E.make_array(**p)
        a["tip_r"] = round(min(float(tip_r or 0.0), float(a["w"]) / 2), 4)      # v0.48：末端圓角
        f = self._flake_for_new()                         # v0.49：選著的那片（例如 TaS2）
        if f is not None:
            a["flake"] = f["id"]
            if "cx" not in kw:
                c_ = geom.centroid(np.asarray(f["pts"], float))
                a["cx"], a["cy"] = round(float(c_[0]), 3), round(float(c_[1]), 3)
        if f is not None and trim:
            E.trim_to_flake(a, np.asarray(f["pts"], float))
        self.d["arrays"].append(a)
        self.sel = ("array", a["id"])
        self.multi = []
        self.fill_props()
        self.changed()
        if ask and self.new_layer() is None:      # v0.37：沒有先選圖層 → 加好再問
            self.ask_layer([("array", a["id"])], "contact 陣列", electrode_first=True)
        return a

    def open_templates(self):
        from .flake_dialogs import TemplateDialog
        return TemplateDialog(self)

    def place_template(self, kind, custom=None, ask=False, **p):
        cx, cy = self._flake_center()
        ly = self.new_layer() or self._electrode_layer()
        if custom is not None:
            arrs = E.from_template(custom, round(cx, 3), round(cy, 3), 0.0, ly)
        else:
            arrs = E.template_arrays(kind, round(cx, 3), round(cy, 3), 0.0, ly, **p)
        self.snapshot()
        f = self._flake_for_new()                         # v0.49
        r_ = float(self.new_array_params().get("r", 0.0))
        for a in arrs:
            if f is not None:
                a["flake"] = f["id"]
            a.setdefault("tip_r", round(min(r_, float(a["w"]) / 2), 4))
            if f is not None:
                E.trim_to_flake(a, np.asarray(f["pts"], float))
            self.d["arrays"].append(a)
        self.multi = [a["id"] for a in arrs]
        self.sel = ("array", arrs[0]["id"]) if arrs else None
        self.fill_props()
        self.changed()
        if ask and arrs and self.new_layer() is None:
            self.ask_layer([("array", a["id"]) for a in arrs], "樣板（contact）", electrode_first=True)
        return arrs

    # ---- v0.37：新增到哪一層、矩形 / 多邊形、打座標
    def new_layer(self):
        """工具列「新增到」選的圖層 [layer, datatype, name]；沒選（新增完再問）= None。"""
        k = self.st.get("new_layer")
        if not k:
            return None
        e = self.layers.find(int(k[0]), int(k[1]))
        return [int(e["layer"]), int(e["datatype"]), e.get("name", "")] if e else None

    def set_new_layer(self, ly):
        """ly = [layer, datatype, …] 或 None（新增完再問）。"""
        self.st["new_layer"] = [int(ly[0]), int(ly[1])] if ly else None
        self._fill_new_layer_cb()
        if hasattr(self, "layer_tree"):
            self._fill_layer_tree()                         # 圖層表上的 ✎

    def _fill_new_layer_cb(self):
        cb = getattr(self, "new_layer_cb", None)
        if cb is None:
            return
        ch = FS.layer_choices(self)
        vals = [FS.ASK] + [c[0] for c in ch]
        if tuple(cb.cget("values") or ()) != tuple(vals):
            cb.configure(values=vals)
        cur = self.new_layer()
        txt = next((lab for lab, ly in ch if cur and ly[:2] == cur[:2]), FS.ASK)
        if self.new_layer_var.get() != txt:
            self.new_layer_var.set(txt)

    def _new_layer_picked(self):
        i = self.new_layer_cb.current()
        ch = FS.layer_choices(self)
        self.set_new_layer(ch[i - 1][1] if i >= 1 and i - 1 < len(ch) else None)
        ly = self.new_layer()
        self.app.status(f"新增的矩形、多邊形、contact 放在 {ly[0]}/{ly[1]} {ly[2]}".strip() if ly else
                        "新增完再問要放哪一層", "info")
        self._update_mode_label()

    def ask_layer(self, objs, what="新增的東西", electrode_first=False):
        """新增完問要放哪一層（工具列「新增到」沒選時）。"""
        return FS.LayerAskDialog(self, objs, what, electrode_first)

    def set_objs_layer(self, objs, ly):
        """把剛剛加的東西放到 ly（和加的時候算同一步：不另外記復原）。"""
        ly = [int(ly[0]), int(ly[1]), ly[2] if len(ly) > 2 else ""]
        for k, oid in objs:
            o = self.array(oid) if k == "array" else next((g for g in self.d["free"] if g["id"] == oid), None)
            if o is not None:
                o["layer"] = list(ly)
        if self.undo_stack is not None:
            self.redo_stack.clear()
        self.changed()
        self.fill_props()

    def _new_id(self, prefix="e"):
        return E.new_id(prefix)

    def selected_free_ids(self):
        """選著的自己畫的形狀（單選 + 框選）。"""
        ids = [oid for k, oid in self.gs.items if k == "free"]
        if self.sel and self.sel[0] == "free" and self.sel[1] not in ids:
            ids.append(self.sel[1])
        return ids

    def add_shape(self, pts, kind="poly", layer=None, ask=True, what="形狀", extra=None, sym=False, refresh=True):
        """加一個自己畫的形狀（矩形 / 多邊形 / 路徑，存在 free）：放在 layer → 工具列「新增到」→ 都沒有就先放電極層、加好再問。"""
        ly = layer or self.new_layer()
        self.snapshot()
        g = {"id": E.new_id("e"), "layer": list(ly or self._electrode_layer()), "pts": geom.snap(np.asarray(pts, float)).tolist(),
             "kind": kind}
        g.update(extra or {})
        self.d["free"].append(g)
        copies = FD.sym_copies(self, g) if sym else []      # v0.42：對稱畫（另一邊同步一份）
        self.sel, self.multi = ("free", g["id"]), []
        self.gs.items = []
        if refresh:                                         # v0.56：refresh=False = 呼叫的人之後自己填右邊（不重建兩次）
            self.fill_props()
        self.changed()
        if copies:
            self.app.status(f"{what}和對稱的 {len(copies)} 份一起加好了（Ctrl+Z 一起復原）", "ok")
        if ly is None and ask:
            self.ask_layer([("free", g["id"])] + [("free", c["id"]) for c in copies], what)
        return g

    def open_shape_dialog(self):
        d = self._shape_dlg
        if d is not None and d.winfo_exists():
            d.lift()
            return d
        self._shape_dlg = FS.ShapeDialog(self)
        return self._shape_dlg

    def custom_templates(self):
        lst = self.app.state.get("electrode_templates")
        if not isinstance(lst, list):
            lst = []
            self.app.state["electrode_templates"] = lst
        return lst

    def save_custom_templates(self, lst):
        self.app.state["electrode_templates"] = lst
        self.app.save_state_soon()

    def selected_arrays(self):
        ids = list(self.multi)
        if self.sel and self.sel[0] == "array" and self.sel[1] not in ids:
            ids.append(self.sel[1])
        return [a for a in self.d["arrays"] if a["id"] in ids]

    def array(self, aid):
        return P.array_by_id(self.d, aid)

    def _read_lead_params(self):
        t, l = {}, {}
        for k, v in self.taper_vars.items():
            x = _num(v.get())
            if x is not None and x > 0:
                t[k] = x
        for k, v in self.land_vars.items():
            x = _num(v.get())
            if x is not None and x > 0:
                l[k] = x
        if t.get("d2", 1e9) <= t.get("d1", 0):
            return
        nt, nl = dict(self.d["taper"], **t), dict(self.d["landing"], **l)
        if nt != self.d["taper"] or nl != self.d["landing"]:
            self.d["taper"], self.d["landing"] = nt, nl
            self.changed()

    def contacts_for_routing(self, arrays=None):
        out, names, segs, order = [], {}, {}, []
        arrays = arrays if arrays is not None else self.d["arrays"]
        k = 0
        avoid_other = bool((self.d.get("route") or {}).get("avoid_other_targets", True))
        for ai, a in enumerate(arrays):
            own = self.flake_of_array(a)                 # v0.49：每組 contact 接自己那片（graphene、TaS2…）
            tp = None if own is None else np.asarray(own["pts"], float)
            oth = [np.asarray(f["pts"], float) for f in self.contact_flakes() if own is None or f["id"] != own["id"]] \
                if avoid_other else []
            for i in range(a["n"]):
                k += 1
                key = P.lead_key(a["id"], i)
                seg = E.segment(a, i)
                out.append({"key": key, "seg": seg, "w": E.widths(a)[i], "gap_near": a["s"], "target": tp,
                            "avoid_soft": oth})
                names[key] = (a.get("names") or [""] * a["n"])[i] or f"{chr(65 + ai % 26)}{i + 1}"
                segs[key] = seg
                order.append(key)
        return out, names, segs, order

    def _land_mode_picked(self):
        mode = next((k for k, v in LAND_MODES.items() if v == self.land_mode_var.get()), "U")
        if (self.d.get("landing") or {}).get("mode", "U") != mode:
            self.snapshot()
            self.d["landing"] = dict(self.d.get("landing") or {}, mode=mode)
            self.changed()

    def _route_round_changed(self):
        x = _num(self.round_var.get())
        if x is None or x < 0:
            return
        r = self.d.setdefault("route", {})
        if abs(float(r.get("round") or 0) - x) > 1e-9:
            self.snapshot()
            r["round"] = round(x, 3)
            self.changed()

    def _avoid_other_changed(self):
        self.d.setdefault("route", {})["avoid_other_targets"] = bool(self.avoid_other_var.get())
        self.changed(redraw=False)

    def flake_of_array(self, a):
        """v0.49：這組 contact 接在哪一片（放的時候記住的；沒記 = 目標 flake）。"""
        fid = a.get("flake")
        f = self.flake(fid) if fid else None
        return f if f is not None else self.target_flake()

    def contact_flakes(self):
        """有接 contact 的 flake（每組 contact 記住的那片 + 目標 flake）。"""
        out, seen = [], set()
        for f in [self.flake(a.get("flake")) for a in self.d.get("arrays", []) if a.get("flake")] + \
                [f for f in self.d.get("flakes", []) if f.get("role") == "target"]:
            if f is not None and f["id"] not in seen:
                seen.add(f["id"])
                out.append(f)
        return out

    def _flake_for_new(self):
        """新的 contact 要接哪一片：畫布上選著的 flake（任何用途），沒選 = 目標 flake。"""
        if self.sel and self.sel[0] == "flake":
            f = self.flake(self.sel[1])
            if f is not None and f.get("role") in ("target", "stack"):
                return f
        return self.target_flake()

    def route_context(self):
        contacts, names, segs, order = self.contacts_for_routing()
        tgt = self.target_flake()
        others, soft_others, ignored = self.av.split3()   # v0.26：不用避開的不放進去；盡量避開的當 soft
        stack = [np.asarray(f["pts"], float) for f in self.d["flakes"] if f.get("role") == "stack"]
        tmetal, markers, tview = [], [], []
        for k, (s, b) in enumerate(self.placed()):
            if s.tag != "template":
                continue
            big = max(b[2] - b[0], b[3] - b[1]) > 100
            if big:
                tmetal.append((k, s.pts))
            else:
                markers.append(s.pts)                     # v0.48：marker 分開（最後手段、一個最多一根）
            tview.append(s.pts)
        # 尖端的 shape 編號要對到 placed() 的編號
        cshape = {}
        for t in self.tips:
            cshape[t["id"]] = t["shape"]
        free = [np.asarray(f["pts"], float) for f in self.d.get("free", [])]
        free += [np.asarray(s.pts, float) for s in P.text_shapes(self.d) + P.inst_shapes(self.d)]   # v0.38：文字、區塊也要繞開
        dmust, dsoft = FF.obstacles(self)                 # v0.48：髒東西（藏起來也算）
        soft = list(soft_others) + list(dsoft)
        return {"contacts": contacts, "names": names, "segs": segs, "order": order, "target": None if tgt is None else
                np.asarray(tgt["pts"], float), "others": others, "stack": stack, "template_metal": tmetal,
                "soft": soft, "template": tview, "free": free + list(dmust), "soft_others": soft_others, "ignored": ignored,
                "markers": markers, "dirt_must": dmust, "dirt_soft": dsoft,
                "contact_polys": [E.contact_poly(a, i) for a in self.d["arrays"] for i in range(a["n"])]}

    def route_work(self):
        """→ (work, ctx)：繞線要用的資料先在主執行緒讀好，work() 只做計算，可以放背景跑。"""
        ctx = self.route_context()
        ctx["contacts_draw"] = ctx["contact_polys"]
        self.st["route"] = {k: self.route_params[k] for k in ("gap", "flake_margin", "max_turn", "straight")}

        def work(progress=None):
            # 範本的引線形狀編號：placed() 的順序和 find_tips 用的 shapes 一樣（都從 placed_template 來）
            return R.suggest(ctx["contacts"], self.tips, ctx["others"], target=ctx["target"], metal=ctx["free"],
                             soft=ctx["soft"], taper=self.d["taper"], landing=self.d["landing"],
                             params=self.route_params, template_metal=ctx["template_metal"], progress=progress,
                             markers=ctx["markers"])
        return work, ctx

    def suggest_routes(self, sync=False):
        """背景計算建議路線 → 預覽（顯示外面的 flake 與怎麼避開）→ 套用。sync=True：直接算完回傳結果（自我測試）。"""
        if not self.d["arrays"]:
            self.app.status("先放 contact 陣列", "warn")
            return None
        if self.tpl is None or not self.tips:
            self.app.status("範本裡找不到外圍引線（第 1 步選範本）", "warn")
            return None
        self._read_lead_params()
        if not sync and self.need_obstacle_scan():
            # v0.36：照片上看得到、但還沒標的外面的 flake → 先在背景找（每張對好的照片），找完再繞線（不然會壓過去）
            self.route_lab.configure(text="先找照片上看得到的 flake（繞線要避開）…")
            if self.auto_others_all(on_done=lambda added: self.after(10, self.suggest_routes)):
                return None
        work, ctx = self.route_work()
        if sync:
            res = work()
            self.last_routes = (res, ctx)
            return res
        self.route_lab.configure(text="計算中…")
        box = {}

        def run():
            from ..core import gilshare
            try:
                with gilshare.working():
                    box["res"] = work()
            except Exception as e:          # pragma: no cover - 顯示給使用者
                box["err"] = e

        th = threading.Thread(target=run, daemon=True)
        th.start()
        t0 = time.time()

        def poll():
            if th.is_alive():
                self.route_lab.configure(text=f"計算中…（{time.time() - t0:.0f} 秒）")
                self._route_job = self.after(120, poll)
                return
            self._route_job = None
            if "err" in box:
                self.route_lab.configure(text=f"計算失敗：{box['err']}")
                return
            res = box["res"]
            self.last_routes = (res, ctx)
            self.route_lab.configure(text=f"建議 {len(res['routes'])} 條，{len(res['failed'])} 條找不到")
            from .flake_dialogs import RoutePreview
            ctx2 = dict(ctx, contacts=ctx["contacts_draw"])
            self.preview = RoutePreview(self, res, ctx2)
        poll()
        return None

    def apply_routes(self, res):
        self.snapshot()
        for key, r in res["routes"].items():
            self.d["leads"][key] = {"pts": [list(map(float, q)) for q in r["pts"]], "tip": r["tip"]}
        self.changed()
        self.fill_props()
        self.app.status(f"已套用 {len(res['routes'])} 條路線：選一條可以拖它的轉折點；Ctrl+Z 復原", "ok")

    def clear_routes(self):
        if not self.d["leads"]:
            return
        self.snapshot()
        self.d["leads"] = {}
        self.changed()
        self.fill_props()

    def reroute_one(self, key):
        aid, i = key.rsplit(":", 1)
        a = self.array(aid)
        if a is None:
            return
        old = self.d["leads"].pop(key, None)
        ctx = self.route_context()
        c = [x for x in ctx["contacts"] if x["key"] == key]
        metal = list(ctx["free"]) + [s.pts for s in P.electrode_shapes(self.d, self.tips)
                                     if (s.meta or {}).get("array") != aid or (s.meta or {}).get("i") != int(i)]
        tip_used = {ld.get("tip") for k, ld in self.d["leads"].items()}
        free_tips = [t for t in self.tips if t["id"] not in tip_used]
        res = R.suggest(c, free_tips or self.tips, ctx["others"], target=ctx["target"], metal=metal, soft=ctx["soft"],
                        taper=self.d["taper"], landing=self.d["landing"], params=self.route_params,
                        template_metal=ctx["template_metal"], markers=ctx["markers"])
        if old is not None:
            self.d["leads"][key] = old
        if key in res["routes"]:
            self.snapshot()
            r = res["routes"][key]
            self.d["leads"][key] = {"pts": [list(map(float, q)) for q in r["pts"]], "tip": r["tip"]}
            self.changed()
            self.app.status("已重新繞這一條", "ok")
        else:
            self.app.status("這一條找不到路線（試試把間距調小，或自己拖）", "warn")

    # ================================================================== 5 匯出
    def _samples(self):
        sp = self.app.pages.get("Samples")
        if sp is None or sp.lib is None:
            return []
        return [s for s in sp.lib.samples if s.get("dir")]

    def _fill_dest(self):
        ss = self._samples()
        names = [f"樣品 {s['label']}" for s in ss] + ["輸出資料夾（Magic Tool）", "自己選的資料夾"]
        self.dest_cb.configure(values=names)
        cur = self.d.get("sample")
        if cur and f"樣品 {cur}" in names:
            self.dest_var.set(f"樣品 {cur}")
        elif self.st.get("dest_custom") and self.dest_var.get() == "自己選的資料夾":
            pass
        elif not self.dest_var.get():
            guess = self._guess_sample()
            self.dest_var.set(f"樣品 {guess}" if guess and f"樣品 {guess}" in names else "輸出資料夾（Magic Tool）")
        if not self.base_var.get():
            self.base_var.set(self._default_base())
        self.dest_lab.configure(text=self._dest_folder())

    def _guess_sample(self):
        for ph in self.d["photos"]:
            m = os.path.basename(ph["path"]).split("_")[0]
            if any(s["label"] == m for s in self._samples()):
                return m
        sp = self.app.pages.get("Samples")
        if sp is not None and getattr(sp, "sample", None):
            return sp.sample.get("label")
        return ""

    def _dest_changed(self):
        v = self.dest_var.get()
        if v.startswith("樣品 "):
            self.d["sample"] = v[3:]
            self.base_var.set(self._default_base())
        self.dest_lab.configure(text=self._dest_folder())
        self._update_name()

    def pick_dest(self):
        p = FH.ask_dir("export_dest", self.app.root, "匯出到哪個資料夾", inside=False)
        if p:
            self.st["dest_custom"] = p
            self.dest_var.set("自己選的資料夾")
            self.dest_lab.configure(text=self._dest_folder())

    def _sample_dir(self):
        smp = self.d.get("sample")
        for s in self._samples():
            if s["label"] == smp:
                return s["dir"]
        return ""

    def _dest_folder(self):
        v = self.dest_var.get() if hasattr(self, "dest_var") else ""
        if v.startswith("樣品 "):
            for s in self._samples():
                if s["label"] == v[3:]:
                    return P.design_dir(s["dir"])
        if v == "自己選的資料夾" and self.st.get("dest_custom"):
            return self.st["dest_custom"]
        return os.path.join(str(S.output_root(self.app.settings)), "flake_design")

    def _default_base(self):
        smp = self.d.get("sample") or self._guess_sample() or "flake"
        return f"{smp}_{time.strftime('%y%m%d')}_design"

    # ---------------------------------------------------------------- v0.17 工具
    # ---------------------------------------------------------------- v0.18：拼接、框選找 flake、顯微鏡設定
    def stitch_dialog(self, paths=None):
        from .flake_find_ui import StitchDialog
        return StitchDialog(self, paths)

    def setup_changed(self):
        from .flake_find_ui import setup_changed
        return setup_changed(self)

    def find_in_box(self, box_um, done=None):
        from .flake_find_ui import run_find
        self.st["find_min"], self.st["find_max"] = self.find_min_var.get(), self.find_max_var.get()
        return run_find(self, box_um, done)

    def om_estimate(self, done=None):
        from .flake_tools import om_estimate
        return om_estimate(self, done)

    def om_add_point(self, t_nm=None, done=None):
        from .flake_tools import om_add_point
        return om_add_point(self, t_nm, done)

    def run_drc(self, for_export=False, on_answer=None):
        from .flake_tools import run_drc
        return run_drc(self, for_export, on_answer)

    def export_checked(self, folder=None):
        """⇑ 匯出：先做設計規則檢查，有問題先問要不要繼續。"""
        def go(ok):
            if ok:
                self.export_design(folder)
        issues, dlg = self.run_drc(for_export=True, on_answer=go)
        return dlg

    def export_design(self, folder=None):
        if folder is None:
            if hasattr(self, "dest_var") and not self.dest_var.get():
                self._fill_dest()
            folder = self._dest_folder()
            from . import export_dest as XD              # v0.49：匯出前選存到哪裡（預設 = 上面「存到」的資料夾）
            got = XD.ask_folder(self.app, "flake_export", self.app.root, folder, "匯出 DXF / GDS 到哪個資料夾")
            if got is None:
                self.app.status("沒有匯出（取消了）", "info")
                return None
            if os.path.normpath(got) != os.path.normpath(folder):
                self.st["dest_custom"] = got
                if hasattr(self, "dest_var"):
                    self.dest_var.set("自己選的資料夾")
                    self.dest_lab.configure(text=got)
            folder = got
        base = (self.base_var.get().strip() if hasattr(self, "base_var") else "") or self._default_base()
        self._read_lead_params()
        d = self.d
        hidden = []
        if not self.opt_vars["others"].get():
            hidden = [f for f in d["flakes"] if f.get("role") == "other"]
            d["flakes"] = [f for f in d["flakes"] if f.get("role") != "other"]
        try:
            d["layers"] = self.layers.to_list()
            dbu = {"0.1 nm": 0.0001, "1 nm": 0.001, "10 nm": 0.01}.get(self.dbu_var.get(), 0.001) \
                if hasattr(self, "dbu_var") else 0.001
            self.st["dbu_label"] = self.dbu_var.get() if hasattr(self, "dbu_var") else "1 nm"
            opts = {"keep_cells": bool(self.opt_vars["keep_cells"].get()) if "keep_cells" in self.opt_vars else False,
                    "rulers": (63, 0) if "rulers" in self.opt_vars and self.opt_vars["rulers"].get() else None,
                    "dbu": dbu, "layer_map": self.st.get("layer_map") or {}}                 # v0.43
            res = P.export(d, folder, base, self.tpl, per_layer=self.opt_vars["per_layer"].get(),
                           csv_out=self.opt_vars["csv"].get(), layers=self.layers, opts=opts)
        except Exception as e:
            messagebox.showerror("匯出", f"匯出失敗：{e}", parent=self.app.root)
            return None
        finally:
            if hidden:
                d["flakes"] += hidden
        for k, v in self.opt_vars.items():
            self.st["opt_" + k] = bool(v.get())
        self.save_design(os.path.join(folder, P.safe_name(base) + P.EXT), quiet=True)
        self.last_export = res
        n_csv = len(res["csv"])
        self.export_lab.configure(text=f"✓ {os.path.basename(res['dxf'])}、{os.path.basename(res['gds'])}"
                                       + (f"、CSV {n_csv} 個" if n_csv else "")
                                       + (f"、分開的檔案 {len(res['per_layer'])} 個" if res["per_layer"] else ""))
        self._paint_steps()
        self.app.status(f"已匯出到 {folder}", "ok", open_path=folder)
        sp = self.app.pages.get("Samples")
        if sp is not None and self.d.get("sample") and getattr(sp, "sample", None) and sp.sample.get("label") == self.d["sample"]:
            try:
                sp._show_sample(sp.sample, keep_step=True)
            except Exception:
                pass
        return res

    def open_klayout(self):
        path = (self.last_export or {}).get("gds") or (self.last_export or {}).get("dxf")
        if not path:
            res = self.export_design()
            if not res:
                return None
            path = res["gds"]
        return self.app.page("Samples").open_cad(path, "klayout")

    def open_for_sample(self, s):
        """從樣品頁過來：選好樣品；資料夾裡有設計檔就打開最新的。"""
        if s is None:
            return
        self.d["sample"] = s.get("label", "")
        if s.get("dir"):
            ds = P.find_designs(s["dir"])
            if ds and (self.path is None or os.path.normcase(self.path) != os.path.normcase(ds[0])):
                if not self.dirty or messagebox.askyesno("Flake 定位", "目前的設計還沒存檔，要打開這個樣品的設計檔嗎？",
                                                         parent=self.app.root):
                    self.open_design(ds[0], quiet=True)
                    self.d["sample"] = s.get("label", "")
        if hasattr(self, "dest_var"):
            self.dest_var.set("")
            self._fill_dest()
        self._update_name()

    # ================================================================== 畫布：模式
    def start_mode(self, mode, arg=None):
        if mode in ("pt", "pick_um", "scalebar") and self.photo() is None and mode != "pick_um":
            self.app.status("先開一張 OM 照片", "warn")
            return
        if mode in ("wand", "boxfind"):
            ph = self.photo()
            if ph is None or not ph.get("affine"):
                self.app.status(("魔術棒" if mode == "wand" else "框選找 flake") + "要先有已對位的照片（第 2 步）", "warn")
                return
        self.mode = mode
        self.mode_arg = arg
        rb = getattr(self, "ribbon", None)                 # v0.41：開始畫 / 量（快捷鍵也是）→ 工具列切到那一頁
        if rb is not None and (mode != "poly" or arg == "free"):
            rb.show_for_mode(mode)
        self.poly_pts = []
        self.measure = []
        self.pe.reset()                           # v0.39
        self._gap_preview = None
        self.gs.mark = None
        self.canvas.pan_tool = mode == "pan"
        self.canvas.loupe_on = mode in ("pt", "scalebar", "wand")
        self.canvas.cv.configure(cursor="fleur" if mode == "pan" else "crosshair")
        self._box = None
        if mode in ("pt", "scalebar", "wand", "boxfind", "mapmove", "mapalign") and not self.show["photo"]:
            self.show["photo"] = True
            self.vis_vars["photo"].set(True)
            self._sync_photos()
        if mode == "pt":
            ph = self.photo()
            if ph and not ph.get("affine"):
                self.zoom_photo()
        if mode == "pick_um":
            self._pick_um_prev = self.show["photo"]
            self.zoom_sample(tight=False)
        if mode == "pick_tc":                     # v0.59：在範本上點 / 框 → 範本中心
            if self.tpl is None:
                self.cancel_mode()
                self.app.status("先在第 1 步選範本檔", "warn")
                return
            self.zoom_sample(tight=False)
        if mode == "pick_ref":                    # v0.55：在已經對好的照片上點同一個特徵 → 那裡的 µm
            ref = self.ref_photo()
            if ref is None:
                self.mode = "select"
                self.app.status("還沒有已經對好的照片可以對照：先對好一張（例如低倍率、看得到 marker 的），"
                                "或用「從設計圖」", "warn")
                self._update_mode_label()
                return
            if not self.show["photo"]:
                self.show["photo"] = True
                self.vis_vars["photo"].set(True)
                self._sync_photos()
            self.canvas.loupe_on = True
            self.zoom_photo(ref)
        self._update_mode_label()
        self.canvas.cv.focus_set()
        self.canvas.redraw_soon()

    def _escape(self):
        """Esc：在做的事取消；選取時取消框選的一組。"""
        if getattr(self, "_compare", None) and self.mode == "select":   # v0.43：清掉比較的結果
            self._compare = None
            self.canvas.redraw_soon()
        if self.mode == "select" and (self.gs.items or self.gs.box is not None):
            self.gs.clear()
            self.fill_props()
            return
        self.cancel_mode()

    def _right_click(self, e, x, y):
        """右鍵（沒有拖，拖 = 平移）：移到座標時 = 用選取的中心當基準點；選了東西 = 選單（移到座標、旋轉、複製成陣列）。"""
        if self.mode == "movebase":
            self.gs.pick_base(x, y, use_center=True)
            return
        if self.mode == "measure":                # v0.38：右鍵點一條尺規 = 刪掉
            i = FX.ruler_near(self, e.x, e.y)
            if i is not None:
                FX.delete_ruler(self, i)
            return
        if self.mode in ("select", "dirt_mark", "dirt_del") and FF.dirt_menu(self, e, x, y):   # v0.49：每一顆髒東西
            return
        if self.mode == "select" and self.gs.targets():
            self.gs.context_menu(e, x, y)

    def cancel_mode(self):
        m0 = self.mode
        if m0 in ("movebase", "movetarget", "rotpivot") and self.gs.dlg is not None:
            self.gs.close_dialog(keep_mode=True)
        if m0 == "textpos" and self._text_dlg is not None:
            td, self._text_dlg = self._text_dlg, None
            self.mode = "select"
            try:
                td.close()
            except tk.TclError:
                pass
        self._inst_ghost = None
        self.pe.reset()                           # v0.39
        self._gap_preview = None
        self.gs.mark = None
        self.rect.reset()
        self.path_pts = []
        self._map_pairs = []
        self._map_drag = None
        self.mode = "select"
        self.mode_arg = None
        self._box = None
        self.poly_pts = []
        self.measure = []
        self.canvas.pan_tool = False
        self.canvas.loupe_on = False
        self.canvas._hide_loupe()
        self.canvas.cv.configure(cursor="crosshair")
        self._update_mode_label()
        self.canvas.redraw_soon()

    def _update_mode_label(self):
        # 對位點、設計圖的點：mode_arg 是第幾點（整數）；描多邊形時是 "flake" / "free"（文字），不能拿來加 1
        k = (self.mode_arg + 1) if isinstance(self.mode_arg, int) and not isinstance(self.mode_arg, bool) else 1
        txt = {
            "select": "選取：點物件 / 範本形狀 / 照片選它，拖曳移動；空白處拖框 = 框選（左→右整個在框裡、右→左碰到就選，"
                      "Shift 加選）；右鍵 = 移到座標；Delete 刪除",
            "rect": "矩形：在畫布上拖一個框（或點兩個角）；Shift = 正方形；會吸附到頂點；畫完可以接著畫，Esc 結束",
            "section": "剖面：點兩點拉一條線，看那一段每一層的疊法（flake 用 AFM 量的厚度，其他照圖層表）；Esc 取消",
            "path": "路徑（有寬度的線）：點每個轉折點，Shift = 水平 / 垂直 / 45°，雙擊或 Enter 結束、Backspace 刪最後一點、Esc 取消",
            "movebase": "移到座標：點基準點（左鍵；會吸附到頂點 / 中心）、右鍵 = 用選取的中心；Esc 取消",
            "movetarget": "移到座標：在小視窗打目標座標，或在畫布上點目標（會吸附）；Esc 取消",
            "rotpivot": "旋轉：在小視窗打角度（0.1°）；在畫布上點 = 改旋轉的原點（會吸附到頂點 / 照片的角）；Esc 取消",
            "boxfind": "框選找 flake：在照片上拖一個框（框裡的 flake 會自動描好）；Esc 取消",
            "mapmove": "移動 Raman 分布圖：按住拖曳；Esc 結束",
            "mapalign": "兩點對齊：先點分布圖上的特徵，再點照片上同一個特徵（兩組）；Esc 取消",
            "pan": "平移：拖曳移動畫面（滾輪縮放）",
            "move": "移動：按住在哪裡拖都是移動選著的東西（不用剛好按在形狀上）；還沒選 = 按到的那個；會吸附、Shift 鎖方向、"
                    "Alt = 不對齊格點（放到任意位置）；Esc 回到選取",
            "pt": f"點選對位點 {k}：在照片上點 marker（左上角是放大鏡）；Esc 取消",
            "pick_um": f"從設計圖點選點 {k} 的座標：點範本上的 marker（會吸附到頂點或中心）",
            "pick_tc": "範本中心：框住中間的 marker 陣列 = 陣列正中心；或點一下（吸附到頂點 / marker 中心，Alt 不吸附）；"
                       "這一點會放到樣品的位置；Esc 取消",
            "pick_ref": f"從對好的照片點選點 {k}：在「{self.ref_var.get() if hasattr(self, 'ref_var') else ''}」上點"
                        "和這張照片同一個特徵（左上角是放大鏡；會吸附到 flake 的角、marker 中心，Alt = 不吸附）；Esc 取消",
            "poly": "描多邊形：點每個頂點，雙擊或 Enter 結束、Backspace 刪最後一點、Esc 取消",
            "wand": "魔術棒：在 flake 上點一下（容許度在左邊調）",
            "scalebar": "比例尺：點比例尺的兩端",
            "measure": "量距離（照 KLayout：工具列「⟷」旁的 ▾ 或上面「尺」選尺 / 多段尺 / 十字 / 自動量 / 量邊長 / 角度 / "
                       "半徑 / 橢圓 / 方框）：會吸附；量過的留在畫面上，可以一直量；多段尺雙擊或 Enter 結束；"
                       "右鍵點一條 = 刪掉；Esc 結束",
            "textpos": "加文字：在畫布上點 = 文字放在那裡（會吸附）；小視窗按「✓ 加上去」；Esc 關掉",
            "placeinst": "放區塊：點一下放一個（會吸附），可以一直放；Esc 結束",
            "partial": "局部：拖邊 = 整條邊平移（Shift 自由移動）；點一下邊 = 加一個頂點、Ctrl + 拖邊 = 加頂點拉出去；"
                       "點頂點選它（Shift 加選）、空白處拖框 = 框選頂點一起拖；會吸附到別的形狀的頂點 / 中點；Esc 結束",
            "cut": "切開：點兩點畫一條線（會往兩邊延長，Shift 鎖角度），形狀沿線切成兩塊；Esc 取消",
            "dirt_mark": "標髒東西：在照片上的髒點 / 氣泡點一下（自動長出外框，長不出來用小圓）；可以一直點，Esc 結束",
            "dirt_del": "點掉髒東西：點黃色的髒東西拿掉（Ctrl+Z 復原）；可以一直點，Esc 結束",
        }.get(self.mode, "")
        if self.mode == "poly" and self.mode_arg == "dirt":
            txt = "描髒東西：點每個頂點，雙擊或 Enter 結束、Backspace 刪最後一點、Esc 取消"
        if self.mode in ("rect", "path") or (self.mode == "poly" and self.mode_arg in ("free", None)):   # v0.53：畫之前就看到畫在哪一層
            ly = self.new_layer()
            txt = (f"【畫在 {ly[0]}/{ly[1]} {ly[2]}".rstrip() + "】" if ly else "【畫完再問圖層】") + txt
        if self.mode in ("dirt_mark", "dirt_del") or (self.mode == "poly" and self.mode_arg == "dirt"):
            if not self.show.get("dirt", True):
                FF.set_show(self, True)
        self._mode_full = txt
        self._fit_mode_label()
        for k, b in list(self.tool_btns.items()) + list(getattr(self, "mini_btns", {}).items()):
            try:
                b.configure(style=f"{KEY}.Ghost.TButton" if k == self.mode else f"{KEY}.Small.TButton")
            except tk.TclError:
                pass
        if getattr(self, "toolbar", None) is not None:          # v0.50 工具列：選著的模式有色框
            self.toolbar.sync(self.mode)

    def _fit_mode_label(self, width=None, lines=2):
        """下面的模式說明：照寬度換行，最多 lines 行；超過就截掉加「…」，完整的放在滑鼠停上去的說明。"""
        lab = self.mode_lab
        full = self._mode_full
        try:
            w = int(width or lab.winfo_width())
        except tk.TclError:
            return
        if w <= 20:                                   # 還沒排版：先放全部（排好會收到 <Configure> 再算）
            set_if_changed(lab, text=full)
            return
        if self._mode_font is None:
            import tkinter.font as tkfont
            self._mode_font = tkfont.Font(font=lab.cget("font"))
        f = self._mode_font
        budget = lines * w * 0.9                      # 換行會浪費一點：留 10%
        text = full
        if f.measure(full) > budget:
            lo, hi = 0, len(full)
            while lo < hi:
                mid = (lo + hi + 1) // 2
                if f.measure(full[:mid] + "…") <= budget:
                    lo = mid
                else:
                    hi = mid - 1
            text = full[:lo] + "…"
        set_if_changed(lab, text=text, wraplength=w)
        lab._tip_text = full if text != full else ""

    def _vis_changed(self):
        for k, v in self.vis_vars.items():
            self.show[k] = bool(v.get())
        if bool(self.st.get("show_dirt", True)) != self.show.get("dirt", True):     # v0.48
            FF.set_show(self, self.show["dirt"])
        self._sync_photos()
        self.canvas.redraw_soon()

    # ================================================================== 畫布：滑鼠
    def _mods(self, e):
        """按住 Alt = 這一下不吸附（v0.39）。"""
        self._no_snap = bool(getattr(e, "state", 0) & FE.ALT_MASK)

    def _click(self, e, x, y):
        self._mods(e)
        m = self.mode
        if m == "partial":                        # v0.39 拖邊 / 點
            self.pe.press(e, x, y)
            return
        if m == "cut":                            # v0.39 切開
            FE.cut_click(self, e, x, y)
            return
        if m == "measure" and FE.measure_click(self, e, x, y):     # v0.39 角度 / 折線 / 量間距
            return
        if m == "rect":                           # v0.37 畫矩形
            self.rect.press(e, x, y)
            return
        if m == "dirt_mark":                      # v0.48 點一下標髒東西
            FF.mark_at(self, x, y)
            return
        if m == "dirt_del":                       # v0.48 點掉髒東西
            FF.delete_at(self, x, y)
            return
        if m == "section":                        # v0.43 剖面：點兩點
            self._sec_pts = (getattr(self, "_sec_pts", None) or []) + [(x, y)]
            if len(self._sec_pts) >= 2:
                p1, p2 = self._sec_pts[:2]
                self._sec_pts = []
                self.cancel_mode()
                FM.show_section(self, p1, p2)
            self.canvas.redraw_soon()
            return
        if m == "path":                           # v0.37 路徑
            self.path_pts.append(self._draw_pt(e, x, y, self.path_pts))
            self.canvas.redraw_soon()
            return
        if m == "movebase":                       # v0.36 移到座標：基準點
            self.gs.pick_base(x, y)
            return
        if m == "movetarget":                     # 移到座標：目標點（填進小視窗）
            self.gs.pick_target(x, y)
            return
        if m == "textpos":                        # v0.38：文字放在哪裡
            if self._text_dlg is not None and self._text_dlg.winfo_exists():
                self._text_dlg.set_xy(x, y)
            return
        if m == "placeinst":                      # v0.38：放區塊
            FX.place_click(self, x, y)
            return
        if m == "rotpivot":                       # 旋轉：原點
            dlg = self.gs.dlg
            if isinstance(dlg, RotateDialog) and dlg.winfo_exists():
                dlg.set_pivot(x, y)
            return
        if m in ("mapmove", "mapalign"):
            from .flake_raman_ui import on_click
            on_click(self, x, y)
            return
        if m == "pt":
            ph = self.photo()
            px = self.photo_px(x, y)
            if ph is None or px is None:
                return
            px = self._snap_px([float(px[0]), float(px[1])])
            self._commit_typed()
            self.snapshot()
            i = self.mode_arg or 0
            ph["points"][i]["px"] = [round(float(px[0]), 2), round(float(px[1]), 2)]
            if not ph["points"][i].get("um"):             # v0.25：已經有轉換（或兩點）→ 自動帶入設計圖上最近的 marker
                um = self.auto.predict_um(ph, ph["points"][i]["px"])
                if um is not None:
                    ph["points"][i]["um"] = um
                    self.app.status(f"點 {i + 1}：已自動帶入設計圖上最近的 marker 座標 ({um[0]:.3f}, {um[1]:.3f}) µm；"
                                    "不對的話直接改", "ok")
            self._fill_points()
            self.changed()
            nxt = i + 1
            if nxt < 3 and not ph["points"][nxt].get("px"):
                self.mode_arg = nxt
                self._update_mode_label()
            else:
                self.cancel_mode()
            return
        if m == "pick_ref":
            ph, ref = self.photo(), self.ref_photo()
            fr = self.gs.photo_frame(ref["id"]) if ref is not None else None
            if ph is None or fr is None or not geom.inside(fr, x, y):
                self.app.status(f"要點在「{ref['name'] if ref else '對照的照片'}」的範圍裡", "warn")
                return
            x, y, what = self._snap_ref(ref, x, y)
            self._commit_typed()
            self.snapshot()
            i = self.mode_arg or 0
            ph["points"][i]["um"] = [round(float(x), 3), round(float(y), 3)]
            self._fill_points()
            self.changed()
            self.app.status(f"點 {i + 1}：在「{ref['name']}」上 ({x:.3f}, {y:.3f}) µm" +
                            (f"（吸附到{what}；按住 Alt 不吸附）" if what else ""), "ok")
            self.cancel_mode()
            if not ph.get("affine"):
                self.zoom_photo()
            return
        if m == "pick_um":
            sx, sy = self._snap_design(x, y)
            ph = self.photo()
            if ph is not None:
                self._commit_typed()
                self.snapshot()
                ph["points"][self.mode_arg or 0]["um"] = [round(sx, 3), round(sy, 3)]
                self._fill_points()
                self.changed()
            self.cancel_mode()
            if ph is not None and not ph.get("affine"):
                self.zoom_photo()
            return
        if m == "poly":
            if self.poly_pts and len(self.poly_pts) >= 3:
                u0, v0 = self.canvas.w2s(*self.poly_pts[0])
                if math.hypot(e.x - u0, e.y - v0) < 8:
                    return self.finish_poly()
            if self.mode_arg in ("free", None):       # v0.37：自己畫的多邊形：吸附、格點、Shift 鎖角度（描 flake 不吸附）
                x, y = self._draw_pt(e, x, y, self.poly_pts)
            self.poly_pts.append((x, y))
            self.canvas.redraw_soon()
            return
        if m == "wand":
            self.wand_at(x, y)
            return
        if m in ("boxfind", "pick_tc"):
            self._box = [(x, y), (x, y)]
            self.canvas.redraw_soon()
            return
        if m in ("scalebar", "measure"):
            if m == "measure":                    # v0.38：量距離會吸附到頂點 / 格點
                x, y = self._draw_pt(e, x, y, self.measure)
            self.measure.append((x, y))
            if len(self.measure) == 2:
                self._finish_measure()
            self.canvas.redraw_soon()
            return
        if m == "move" and FMo.move_press(self, e, x, y):   # v0.50 移動：按哪裡都拖選著的東西
            self.canvas.redraw_soon()
            return
        # 選取
        if self.mk.click(e.x, e.y, x, y):          # v0.26：marker 誤差箭頭（選、拖量到的中心）
            return
        shift = bool(getattr(e, "state", 0) & 0x0001)
        hit = self._hit_handle(e.x, e.y)
        self.sel_vertex = hit[1] if (hit is not None and hit[0] == "fv") else None
        if hit is not None:
            self.snapshot()
            self.drag = {"kind": "handle", "hit": hit, "x0": x, "y0": y, "orig": self._orig_of(hit), "moved": False}
            self.canvas.redraw_soon()
            return
        obj = self._hit_object(x, y)
        if obj is None and self._near_sel_edge(e.x, e.y):
            obj = self.sel                        # 點在選取的 flake 邊上（稍微在外面）：不要取消選取（雙擊加點用）
        if self.gs.press(e, x, y, obj, shift):    # v0.36：框選、整組拖曳、選範本形狀 / 照片
            return
        if obj is None:
            self.sel = None
            self.multi = []
            self.fill_props()
            self.canvas.redraw_soon()
            return
        if shift and obj[0] == "array":
            if self.sel and self.sel[0] == "array" and self.sel[1] not in self.multi:
                self.multi.append(self.sel[1])
            if obj[1] in self.multi:
                self.multi.remove(obj[1])
            else:
                self.multi.append(obj[1])
        elif not (self.sel == obj or (obj[0] == "array" and obj[1] in self.multi)):
            self.multi = []
        prev = self.sel
        self.sel = obj
        # v0.46：點一下（還沒拖）先不記復原：真的拖了才記（以前每點一下都把整個設計複製一份）
        self.drag = {"kind": "move", "obj": obj, "x0": x, "y0": y, "orig": self._orig_of(("move", obj)), "moved": False,
                     "lazy_snap": True}
        if obj[0] == "flake" and self.flake_tree.exists(obj[1]):
            self.flake_tree.selection_set(obj[1])
        self.fill_props()
        # 選取框畫在上面那層；flake 選不選會影響設計圖那層（選到的 flake 畫粗）→ 那時才整個重畫
        flake_involved = (obj[0] == "flake") or (prev is not None and prev[0] == "flake")
        self.canvas.redraw_soon(light=not flake_involved)

    def _drag(self, e, x, y):
        self._mods(e)
        if self.mode == "partial":
            self.pe.drag_to(e, x, y)
            return
        if self.mode == "rect":
            self.rect.drag(e, x, y)
            return
        if self.mode == "mapmove":
            from .flake_raman_ui import on_drag
            on_drag(self, x, y)
            return
        if self.mode in ("boxfind", "pick_tc") and self._box:
            self._box[1] = (x, y)
            self.canvas.redraw_soon(20, light=True)
            return
        if self.mk.drag is not None:
            self.mk.drag_to(x, y)
            return
        if self.gs.dragging():
            self.gs.drag_to(e, x, y)
            return
        dr = self.drag
        if dr is None:
            return
        dx, dy = x - dr["x0"], y - dr["y0"]
        if not dr["moved"] and math.hypot(dx, dy) * self.canvas.s < 3:
            return
        if not dr["moved"] and dr.get("lazy_snap"):
            self.snapshot("點選 / 拖曳")           # v0.46：真的拖了才記一步復原
            dr["lazy_snap"] = False
        if not dr["moved"] and dr["kind"] == "move" and dr["obj"][0] in ("free", "flake", "array", "text", "inst"):
            arrs = [t[0] for t in (dr["orig"] or {}).get("arrays", [])] if dr["obj"][0] == "array" and \
                isinstance(dr["orig"], dict) else ()
            self.begin_fast_drag([dr["obj"]], arrays=arrs)
        dr["moved"] = True
        if self.grid(snap=True):                  # v0.37：格點：拖的距離 / 拖到的點對齊格點（v0.57：Alt = 不對齊）
            dx, dy = self.grid_xy(dx, dy)
            if dr["kind"] == "handle" and dr["hit"][0] in ("ev", "lv"):
                x, y = self.grid_xy(x, y)
        if dr["kind"] == "move":
            self._apply_move(dr["obj"], dr["orig"], dx, dy)
        else:
            self._apply_handle(dr["hit"], dr["orig"], x, y, dx, dy)
        self.changed()
        if dr["kind"] == "handle" or dr["obj"][0] == "array":
            self._fill_array_fields()

    def _release(self, e, x, y):
        r = self._release_raw(e, x, y)
        if self.mode == "select" and self.sel and self.sel[0] == "free" and not self.gs.items:   # v0.43：群組 = 整組選
            mem = FM.group_members(self, self.sel[1])
            if len(mem) > 1:
                self.sel, self.multi = None, []
                self.gs.items = [("free", m) for m in mem]
                self.fill_props()
                self.canvas.redraw_soon()
        return r

    def _release_raw(self, e, x, y):
        if self.mode == "partial":
            self.pe.release(e, x, y)
            return
        if self.mode == "rect":
            self.rect.release(e, x, y)
            return
        if self.mode == "mapmove":
            from .flake_raman_ui import on_release
            on_release(self, x, y)
            return
        if self.mode == "pick_tc" and self._box:     # v0.59：範本中心
            (x0, y0), _ = self._box
            self._box = None
            self.cancel_mode()
            if abs(x - x0) * self.canvas.s < 8 and abs(y - y0) * self.canvas.s < 8:
                self.pick_template_center(point=(x0, y0))
            else:
                self.pick_template_center(box=(x0, y0, x, y))
            return
        if self.mode == "boxfind" and self._box:
            (x0, y0), _ = self._box
            self._box = None
            box = (min(x0, x), min(y0, y), max(x0, x), max(y0, y))
            self.cancel_mode()
            if (box[2] - box[0]) * self.canvas.s < 8 or (box[3] - box[1]) * self.canvas.s < 8:
                self.app.status("框太小：按住滑鼠拖一個框", "warn")
                return
            self.find_in_box(box)
            return
        if self.mk.drag is not None:
            self.mk.release()
            return
        if self.gs.dragging():
            self.gs.release(e, x, y)
            return
        dr = self.drag
        self.drag = None
        self.end_fast_drag()                      # v0.44：放開 = 整個重畫一次
        if dr is None:
            return
        if not dr["moved"] and not dr.get("lazy_snap") and self.undo_stack:
            self.undo_stack.pop()                 # 沒有拖：不用記復原（v0.46：點一下的那種本來就還沒記）
        else:
            self.fill_props()

    def _double(self, e, x, y):
        if self.mode == "measure" and FE.ruler_kind(self) == "poly":
            if len(self.measure) >= 2 and self.measure[-1] == self.measure[-2]:
                self.measure.pop()
            FE.finish_poly_ruler(self)
            return
        if self.mode == "path":
            if len(self.path_pts) >= 2 and self.path_pts[-1] == self.path_pts[-2]:
                self.path_pts.pop()               # 雙擊的第二下多加的那一點
            self.finish_path()
            return
        if self.mode == "poly":
            if self.poly_pts:
                self.poly_pts.pop()               # 雙擊的第二下會多加一點
            self.finish_poly()
            return
        if self.mode == "select" and self.sel and self.sel[0] == "flake" and self._near_sel_edge(e.x, e.y):
            self.insert_vertex(e.x, e.y, x, y)
            return
        if self.mode in ("select", "move"):                # v0.53：像 KLayout，雙擊形狀 = 形狀屬性（每個點的座標）
            from . import shape_props as SP
            t = SP.target_at(self, e, x, y)
            if t is not None:
                self.drag = None
                SP.open_for(self, *t)

    def _near_sel_edge(self, u, v, tol_px=8):
        if not self.sel or self.sel[0] != "flake":
            return False
        f = self.flake(self.sel[1])
        if f is None:
            return False
        sp = self.canvas.pts2s(f["pts"])
        p = np.array([u, v], float)
        for i in range(len(sp)):
            a, b = sp[i], sp[(i + 1) % len(sp)]
            ab = b - a
            t = float(np.clip(np.dot(p - a, ab) / max(float(ab @ ab), 1e-12), 0, 1))
            if np.hypot(*(a + t * ab - p)) <= tol_px:
                return True
        return False

    def insert_vertex(self, u, v, x, y, tol_px=8):
        """選取的 flake：在滑鼠指的邊上加一個頂點（畫面上 tol_px 以內）。回傳新頂點的編號或 None。"""
        f = self.flake(self.sel[1]) if self.sel and self.sel[0] == "flake" else None
        if f is None:
            return None
        pts = np.asarray(f["pts"], float)
        best, bi, bq = None, None, None
        for i in range(len(pts)):
            a, b = pts[i], pts[(i + 1) % len(pts)]
            ab = b - a
            t = float(np.clip(np.dot(np.array([x, y]) - a, ab) / max(float(ab @ ab), 1e-12), 0, 1))
            q = a + t * ab
            qu, qv = self.canvas.w2s(*q)
            d = math.hypot(qu - u, qv - v)
            if best is None or d < best:
                best, bi, bq = d, i, q
        if best is None or best > tol_px:
            return None
        if self.drag is not None and self.undo_stack and not self.drag.get("moved"):
            self.undo_stack.pop()                 # 雙擊的第一下記的復原（沒有拖）不要留
        self.drag = None
        self.snapshot()
        f["pts"].insert(bi + 1, [round(float(bq[0]), 3), round(float(bq[1]), 3)])
        self.sel_vertex = (f["id"], bi + 1)
        self.changed()
        self.app.status(f"加了一個頂點（共 {len(f['pts'])} 個）：可以拖；選頂點按 Delete 刪掉", "ok")
        return bi + 1

    def delete_vertex(self):
        """刪除選取的 flake 頂點（至少留 3 個）。"""
        sv = getattr(self, "sel_vertex", None)
        if not sv or not self.sel or self.sel[0] != "flake" or self.sel[1] != sv[0]:
            return False
        f = self.flake(sv[0])
        if f is None or not (0 <= sv[1] < len(f["pts"])):
            return False
        if len(f["pts"]) <= 3:
            self.app.status("至少要留 3 個頂點（要刪整片請先點 flake 本身再按 Delete）", "warn")
            return True
        self.snapshot()
        del f["pts"][sv[1]]
        self.sel_vertex = None
        self.changed()
        self.app.status(f"刪掉一個頂點（剩 {len(f['pts'])} 個）", "ok")
        return True

    def _coord_hover(self, e):
        """v0.53：滑鼠靠近任何形狀的頂點 → 下面寫那個頂點的絕對座標（對位用）。"""
        if self.mode not in ("select", "move", "partial", "measure", "movebase", "movetarget", "rotpivot"):
            if self._vtx_xy is not None:
                self._set_vtx(None)
            return
        self._ch_uv = (e.x, e.y)                       # 形狀很多時每動一下都找會卡：最多 40 ms 找一次
        if getattr(self, "_ch_job", None) is None:
            self._ch_job = self.after(40, self._coord_hover_run)

    def _coord_hover_run(self):
        self._ch_job = None
        u, v = getattr(self, "_ch_uv", (None, None))
        if u is None:
            return
        try:
            h = self.pe.hit(u, v)
        except Exception:                                  # noqa: BLE001 - 只是顯示，壞了就不寫
            h = None
        q = None
        if h is not None and h[0] == "v":
            ob = self.pe._obj(h[1], h[2])
            if ob is not None and 0 <= h[3] < len(ob["pts"]):
                q = (float(ob["pts"][h[3]][0]), float(ob["pts"][h[3]][1]))
        if q is not None or self._vtx_xy is not None:
            self._set_vtx(q, h[3] + 1 if q is not None else 0)

    def _set_vtx(self, q, k=0):
        """滑到頂點：前面寫「頂點 #k」、座標換成那個頂點的絕對座標；離開 = 「游標」、照游標的位置。"""
        self._vtx_xy = q
        try:
            if q is None:
                self.vtx_var.set("")
                xy = getattr(self, "_last_xy", None)
                if xy is not None:
                    self.canvas.coord_var.set(f"x {xy[0]:,.3f}　y {xy[1]:,.3f} µm")
            else:
                self.vtx_var.set(f"頂點 #{k}　x {q[0]:,.3f}　y {q[1]:,.3f} µm（Ctrl+Shift+C 複製）")
                self.canvas.coord_var.set(f"x {q[0]:,.3f}　y {q[1]:,.3f} µm")
        except tk.TclError:
            pass
        self._hud_update()

    def _hud_update(self):
        """畫布左上角的小字：選的東西在哪一層、滑到的頂點座標（v0.53）。重畫後不見了就重新加上。"""
        cv = self.canvas.cv
        txt = "\n".join(t for t in (self.sel_layer_var.get(), self.vtx_var.get()) if t)
        ids = self._hud_ids
        try:
            alive = ids is not None and bool(cv.type(ids[1]))
            if not txt:
                if alive:
                    cv.delete("hud")
                self._hud_ids = None
                return
            dark = getattr(self.canvas, "_dark", False)
            fg, bg = ("#e5e7eb", "#1f232b") if dark else ("#0f172a", "#ffffff")
            if not alive:
                cv.delete("hud")
                t = cv.create_text(10, 8, text=txt, anchor="nw", fill=fg, font=T.font_exact(9, "bold"), tags=("hud",))
                r = cv.create_rectangle(0, 0, 1, 1, fill=bg, outline="#94a3b8", tags=("hud",))
                self._hud_ids = (r, t)
            else:
                cv.itemconfigure(ids[1], text=txt)
            r, t = self._hud_ids
            bb = cv.bbox(t)
            if bb:
                cv.coords(r, bb[0] - 5, bb[1] - 3, bb[2] + 5, bb[3] + 3)
            cv.tag_raise(r)
            cv.tag_raise(t)
        except tk.TclError:
            pass

    def copy_coord(self):
        """「⧉ 複製座標」：滑到頂點 = 那個頂點；不然 = 最後游標的位置（x、y 用 Tab 分開，貼到 Excel 是兩欄）。"""
        q = self._vtx_xy or getattr(self, "_last_xy", None)
        if q is None:
            self.app.status("先把滑鼠移到畫布上（指到哪裡就複製哪裡的座標）", "info")
            return None
        txt = f"{q[0]:.4f}\t{q[1]:.4f}"
        try:
            self.app.root.clipboard_clear()
            self.app.root.clipboard_append(txt)
        except tk.TclError:
            pass
        self.app.status(f"複製了{'頂點' if self._vtx_xy else '游標'}的座標：x {q[0]:,.4f}、y {q[1]:,.4f} µm", "ok")
        return txt

    def _motion(self, e, x, y):
        self._last_xy = (x, y)
        self._mods(e)
        self._coord_hover(e)
        if self.mode == "partial":                # v0.39
            self.pe.motion(e, x, y)
            return
        if self.mode == "measure" and FE.ruler_kind(self) == "edge":     # v0.53 量邊長：滑到的邊變粗
            ed = FE.edge_at(self, x, y)
            if ed != getattr(self, "_edge_preview", None):
                self._edge_preview = ed
                self.canvas.redraw_soon(20, light=True)
            return
        if self.mode == "measure" and FE.ruler_kind(self) == "gap":
            g = FE.gap_at(self, x, y)
            self._gap_preview = g
            self.canvas.redraw_soon(20, light=True)
            return
        if self.mode == "cut" and self.measure:
            self._rubber = self._draw_pt(e, x, y, self.measure)
            self.canvas.redraw_soon(20, light=True)
            return
        if self.mode == "rect":
            self.rect.motion(e, x, y)
            return
        if self.mode == "path" and self.path_pts:
            self._rubber = self._draw_pt(e, x, y, self.path_pts)
            self.canvas.redraw_soon(20, light=True)
            return
        if self.mode == "section" and getattr(self, "_sec_pts", None):
            self._rubber = (x, y)
            self.canvas.redraw_soon(20, light=True)
            return
        if self.mode in ("poly", "measure", "scalebar") and (self.poly_pts or self.measure):
            self._rubber = (self._draw_pt(e, x, y, self.measure) if self.mode == "measure" else
                            self._draw_pt(e, x, y, self.poly_pts) if self.mode_arg in ("free", None) else (x, y))
            self.canvas.redraw_soon(20, light=True)
        if self.mode in FMo.HOVER_MODES:          # v0.51：量距離、移到座標：滑過去就看到會吸到哪裡
            FMo.hover_snap(self, x, y)
        if self.mode == "placeinst":              # v0.38：放區塊的預覽跟著游標
            self._inst_ghost = FX.inst_ghost(self, x, y)
            self.canvas.redraw_soon(20, light=True)

    def _backspace(self):
        if self.mode in ("measure", "cut") and self.measure:
            self.measure.pop()
            self.canvas.redraw_soon()
        if self.mode == "poly" and self.poly_pts:
            self.poly_pts.pop()
            self.canvas.redraw_soon()
        if self.mode == "path" and self.path_pts:
            self.path_pts.pop()
            self.canvas.redraw_soon()

    def _draw_pt(self, e, x, y, prev):
        """畫圖時的點：Shift = 從上一點鎖水平 / 垂直 / 45°；不然吸附到附近的頂點，再對齊格點。"""
        if prev and getattr(e, "state", 0) & 0x0001:
            q = FS.ortho(prev[-1], (x, y))
            return self.grid_xy(*q) if self.grid(snap=True) else q
        sx, sy, _ = self.gs.snap(x, y, tol_px=10)
        if prev and (self.st.get("angle_lock") or "any") != "any":       # v0.43：角度限制
            return FM.lock_angle(self, prev, sx, sy)
        return sx, sy

    def path_width(self):
        try:
            w = float(str(self.path_w_var.get()).replace(",", "").strip())
        except (ValueError, AttributeError, tk.TclError):
            w = float(self.st.get("path_w") or 2.0)
        w = w if w > 0 else 2.0
        self.st["path_w"] = w
        return w

    def path_ends(self):
        """新畫的路徑的端點（工具列「端點」）：flat / square / round。"""
        v = getattr(self, "path_ends_var", None)
        lab = v.get() if v is not None else ""
        k = next((k for k, t in PATH_ENDS_SHORT.items() if t == lab), None)
        return k or (self.st.get("path_ends") if self.st.get("path_ends") in PATH_ENDS_SHORT else "flat")

    def _path_ends_picked(self):
        self.st["path_ends"] = self.path_ends()
        self.app.status(f"之後畫的路徑：{PATH_ENDS_SHORT[self.path_ends()]}（畫好的在右邊改）", "info")
        self.canvas.redraw_soon()

    # ---- v0.43
    def _props_user(self, host, gid):
        """v0.43：自訂屬性（例如 用途=Hall 電壓、通道=3）：一行一個「名稱=值」，存在設計檔裡。
        gid 可以是函式（v0.46：右欄換選同樣子的形狀時，存到現在選的那個）。"""
        cur = gid if callable(gid) else (lambda: gid)
        g = next((x for x in self.d["free"] if x["id"] == cur()), None)
        if g is None:
            return
        txt = "；".join(f"{k}={v}" for k, v in (g.get("props") or {}).items())
        fm = self._form(host)

        def save():
            g = next((x for x in self.d["free"] if x["id"] == cur()), None)
            if g is None:
                return
            raw = pv.get().strip()
            props = {}
            for part in re.split(r"[;；\n]", raw):
                if "=" in part:
                    k, v = part.split("=", 1)
                    if k.strip():
                        props[k.strip()] = v.strip()
            if props != (g.get("props") or {}):
                self.snapshot("自訂屬性")
                if props:
                    g["props"] = props
                else:
                    g.pop("props", None)
                self.changed()
        pv = self._field(fm, "屬性", txt, 16, save, "")
        self._props_user_var, self._props_user_save = pv, save

    def _outline_ask(self, fid):
        from tkinter import simpledialog
        t = simpledialog.askstring("沿 flake 外框", "往外多少 µm（往內打負的，例如 -0.5）？", initialvalue="1",
                                   parent=self.app.root)
        d = self.num(t or "")
        return FM.outline_of(self, fid, d) if d else None

    def _extend_report(self, n, trim=False):
        self.app.status((f"{n} 端{'剪到' if trim else '延伸到'}最近的邊（Ctrl+Z 復原）") if n else
                        ("頭尾附近沒有可以剪的交點" if trim else "頭尾的方向上沒有碰到別的形狀"), "ok" if n else "info")
        return n

    def _flags_row(self, host, ids):
        """v0.43：鎖定 / 隱藏 / 群組 / 倒角（單選、框選都用）。"""
        fr = WrapRow(host, bg=T.CARD, padx=4)
        fr.pack(fill="x", pady=(4, 0))
        fr.add(ttk.Button(fr, text="⊘ 鎖定", style=f"{KEY}.Small.TButton",
                          command=lambda: FM.set_flag(self, set(ids), "locked", True)))
        fr.add(ttk.Button(fr, text="◌ 隱藏", style=f"{KEY}.Small.TButton",
                          command=lambda: FM.set_flag(self, set(ids), "hidden", True)))
        if len(ids) >= 2:
            fr.add(ttk.Button(fr, text="⧉ 組成群組", style=f"{KEY}.Small.TButton", command=lambda: FM.group(self, set(ids))))
        if any(g.get("grp") for g in self.d["free"] if g["id"] in ids):
            fr.add(ttk.Button(fr, text="解散群組", style=f"{KEY}.Small.TButton", command=lambda: FM.ungroup(self, set(ids))))
        fr.add(ttk.Button(fr, text="◣ 倒角…", style=f"{KEY}.Small.TButton", command=lambda: self.chamfer_selected(ids)))
        return fr

    def chamfer_selected(self, ids, c=None):
        if c is None:
            from tkinter import simpledialog
            t = simpledialog.askstring("倒角", "每個角切掉多少（µm）？", initialvalue="1", parent=self.app.root)
            c = self.num(t or "")
        if not c or c <= 0:
            return 0
        shapes = [g for g in self.d["free"] if g["id"] in set(ids) and not g.get("path")]
        if not shapes:
            return 0
        self.snapshot("倒角")
        for g in shapes:
            g["pts"] = geom.snap(FM.chamfer(g["pts"], float(c))).tolist()
            g["kind"] = "poly"
            g.pop("param", None)
        self.changed()
        self.fill_props()
        self.app.status(f"{len(shapes)} 個形狀倒角 {c:g} µm（Ctrl+Z 復原）", "ok")
        return len(shapes)

    def _post_vis(self):
        """「◉ 顯示 ▾」：照片、範本、flake、電極、填色、髒東西要不要畫（勾選選單）。"""
        b = self.vis_btn
        try:
            self.vis_menu.tk_popup(b.winfo_rootx(), b.winfo_rooty() + b.winfo_height())
        finally:
            try:
                self.vis_menu.grab_release()
            except tk.TclError:
                pass

    def _more(self, row):
        """工具列一頁的「⋯ 更多 ▾」：很少用的按鈕放這裡（v0.55）。按鈕還在、只是不排出來：
        選單列、快捷鍵、功能搜尋都找得到；提示列「指給我看」會閃「⋯ 更多 ▾」。"""
        mm = _MoreMenu(self, row)
        rb = getattr(self, "ribbon", None)
        key = next((k for k, v in (rb.pages.items() if rb is not None else ()) if v is row), str(row))
        self.__dict__.setdefault("_more_menus", {})[key] = mm
        return mm

    def _ribbon_combo(self, row, label, choices, cur, cmd, width):
        fr = tk.Frame(row, bg=T.SUBTLE)
        tk.Label(fr, text=label, bg=T.SUBTLE, fg=T.TEXT, font=T.font(9)).pack(side="left")
        var = tk.StringVar(value=choices.get(cur, list(choices.values())[0]))
        cb = ttk.Combobox(fr, textvariable=var, values=list(choices.values()), state="readonly", width=width)
        cb.pack(side="left", padx=(4, 0))
        cb.bind("<<ComboboxSelected>>", lambda e: cmd(next((k for k, t in choices.items() if t == var.get()), cur)))
        row.add(fr)
        var._cb = cb
        return var

    def builtin_key_names(self):
        """v0.47：本來的快捷鍵 → 做什麼（⌨ 快捷鍵設定檢查有沒有撞到）。"""
        return FE.builtin_key_names(self)

    def rebind_keys(self):
        FM.bind_keys(self, self.canvas.cv, {"text": lambda: FX.open_text_dialog(self), "grid": lambda: FE.toggle_grid(self)})

    def _field_picked(self, k):
        self.st["write_field"] = float(k)
        n = len(FM.field_crossings(self))
        self.app.status(f"寫場 {FM.FIELDS[k]}：橘色虛線 = 寫場邊界；{n} 個形狀跨過邊界（橘色 ✕，拼接處容易錯位）"
                        if float(k) else "寫場關掉", "warn" if n else "info")
        self.canvas.redraw_soon()

    def _grid_kind_picked(self, k):
        self.st["grid_kind"] = k
        if k == "polar" and not self.grid():
            self.set_grid(5)
        self.app.status("極座標格點：以對稱中心（目標 flake 中心）畫同心圓和放射線，點會吸到半徑 / 角度格點"
                        if k == "polar" else "方格格點", "info")
        self.canvas.redraw_soon()

    def _curve_picked(self, k):
        self.st["curve_kind"] = k
        self.app.status("曲線：平滑（通過每一點）" if k == "spline" else "曲線：三點圓弧（起點、經過的點、終點）", "info")

    def _angle_picked(self, k):
        self.st["angle_lock"] = k
        self.app.status(f"畫多邊形 / 路徑時角度只能是 {FM.ANGLE_LOCKS[k]} 的倍數" if k != "any" else "角度不限制", "info")

    def _sel_filter_picked(self, k):
        self.st["sel_filter"] = k
        self.gs.items = FM.filter_items(self, self.gs.items)
        self.fill_props()
        self.canvas.redraw_soon()
        self.app.status(f"點選、框選只選：{FM.SEL_FILTERS[k]}", "info")

    def copy_figure(self):
        """「⧉ 複製圖」（v0.112）：畫面上這個範圍（照片、範本、flake、電極、比例尺）複製到剪貼簿。→ 成功沒。
        畫布上的 Ctrl+Shift+C 本來就是複製座標，照舊。"""
        from . import clip
        from .flake_shot import view_image
        return clip.copy_from(self.app, lambda: view_image(self), "請用「匯出圖」")

    def export_figure(self):
        path = FH.ask_save("figure_out", self.app.root, "設計圖存成 PDF / SVG", defaultextension=".pdf",
                           initialfile=(self._default_base() or "design") + ".pdf")
        if not path:
            return None
        try:
            FM.export_figure(self, path)
        except Exception as ex:                          # noqa: BLE001
            self.app.status(f"存不了：{ex}", "error")
            return None
        self.app.status(f"存好了：{path}（畫面範圍、圖層顏色）", "ok")
        return path

    def import_other_design(self):
        path = FH.ask_open("flake_design", self.app.root, "從別的設計匯入（形狀、文字、區塊）", multiple=False)
        if not path:
            return 0
        try:
            n = FM.import_design(self, path)
        except Exception as ex:                          # noqa: BLE001
            self.app.status(f"讀不了：{ex}", "error")
            return 0
        self.app.status(f"從「{os.path.basename(path)}」匯入 {n} 個（Ctrl+Z 復原）", "ok")
        return n

    def _sym_picked(self):
        k = next((k for k, t in FD.SYM_MODES.items() if t == self.sym_var.get()), "off")
        self.st["sym"] = k
        if k != "off":
            c = FD.sym_center(self)
            self.app.status(f"{FD.SYM_MODES[k]}：畫的矩形 / 多邊形 / 路徑另一邊同步一份（中心 {c[0]:,.1f}, {c[1]:,.1f}，"
                            "藍色虛線）", "info")
        else:
            self.app.status("對稱畫關掉", "info")
        self.canvas.redraw_soon()

    def _next_pt_enter(self):
        t = self.next_pt_var.get().strip()
        if not t:
            FD.finish_typed(self)
            return "break"
        if FD.type_point(self, t) is not None:
            self.next_pt_var.set("")
        return "break"

    def finish_path(self):
        """路徑畫完：中心線 + 寬度 → 封閉多邊形（之後右邊還可以改寬度、每個轉折點）。"""
        if self.mode != "path":
            return None
        pts = [tuple(p) for p in geom.dedupe(np.asarray(self.path_pts, float).reshape(-1, 2))] if self.path_pts else []
        self.path_pts = []
        self._rubber = None
        if len(pts) < 2:
            self.canvas.redraw_soon()
            return None
        w = self.path_width()
        ends = self.path_ends()
        ctrl = None
        if self.mode_arg == "curve":                       # v0.43：曲線（平滑 / 三點圓弧）→ 很多點的路徑
            if len(pts) < 3:
                self.app.status("曲線至少要 3 點（三點圓弧：起點、經過的點、終點）", "warn")
                self.canvas.redraw_soon()
                return None
            ctrl = [[round(p[0], 4), round(p[1], 4)] for p in pts]
            pts = [tuple(q) for q in FM.curve_points(self.st.get("curve_kind") or "spline", pts)]
        poly = FS.path_polygon(pts, w, ends)
        path = {"pts": [[round(p[0], 4), round(p[1], 4)] for p in pts], "w": w}
        if ctrl:
            path["curve"] = {"kind": self.st.get("curve_kind") or "spline", "ctrl": ctrl}
        if ends != "flat":
            path["ends"] = ends
        g = self.add_shape(poly, kind="path", ask=True, what="路徑", extra={"path": path}, sym=True)
        self.canvas.redraw_soon()
        return g

    def _finish_measure(self):
        p1, p2 = self.measure
        d = math.hypot(p2[0] - p1[0], p2[1] - p1[1])
        if self.mode == "scalebar":
            ph = self.photo()
            a = self.photo_px(*p1)
            b = self.photo_px(*p2)
            from .flake_dialogs import AskText

            def ok(v):
                L = _num(v)
                if L and ph is not None:
                    self.snapshot()
                    ph["scalebar"] = {"p1": [float(a[0]), float(a[1])], "p2": [float(b[0]), float(b[1])], "len": L}
                    self._show_checks()
                    self.changed()
            AskText(self.app.root, "比例尺", "比例尺代表多少 µm？", "10", ok)
            self.cancel_mode()
        else:
            self.app.status(f"距離 {d:.3f} µm（Δx {p2[0] - p1[0]:.3f}、Δy {p2[1] - p1[1]:.3f}）：留在畫面上了，"
                            "可以接著量；「⌧ 清尺規」全部清掉", "ok")
            self.measure_result = (p1, p2, d)
            FX.add_ruler(self, p1, p2)            # v0.38：量過的留在畫面上
            self.measure = []
            self._rubber = None

    def nudge(self, dx, dy, step):
        if not self.sel and self.gs.items:        # v0.36：框選的一組 / 選的照片
            self.gs.nudge(dx * step, dy * step)
            return
        if not self.sel:
            return
        self.snapshot()
        self._apply_move(self.sel, self._orig_of(("move", self.sel)), dx * step, dy * step)
        self.changed()
        self._fill_array_fields()

    # ---- v0.39 快捷鍵、Enter、尺的種類
    def _key_cmd(self, e, fn):
        if getattr(e, "state", 0) & FE.MOD_MASK:        # 有按 Ctrl / Command / Alt：不是單一字母
            return None
        fn()
        return "break"

    def _enter(self):
        if self.mode == "path":
            return self.finish_path()
        if self.mode == "measure":
            return FE.finish_poly_ruler(self)
        return self.finish_poly()

    def _ruler_kind_picked(self):
        k = next((k for k, t in FE.RULER_KINDS if t == self.ruler_var.get()), "line")
        self.set_ruler_kind(k)

    def set_ruler_kind(self, k):
        """v0.53：換尺的種類（上面的「尺」選單、工具列 ⟷ 旁的 ▾ 都走這裡），然後開始量。"""
        from ..layout import rulers as RU
        k = k if k in RU.NAMES else "line"
        self.st["ruler_kind"] = k
        try:
            self.ruler_var.set(RU.NAMES[k])
        except (AttributeError, tk.TclError):
            pass
        self.measure = []
        self._edge_preview = None
        self.start_mode("measure")
        self.app.status(RU.HELP[k], "info")
        return k

    def _explode_selected_insts(self):
        ids = [oid for k, oid in self.gs.targets() if k == "inst"]
        if not ids:
            self.app.status("先選放好的區塊（Ctrl+Shift+G = 拆開）", "warn")
            return 0
        for i in ids:
            FX.explode_inst(self, i)
        return len(ids)

    # ---- 命中測試
    def _hit_object(self, x, y):
        """v0.43：鎖住 / 藏起來的點不到；選取過濾（只選某一種）。"""
        it = self._hit_object_raw(x, y)
        if it is None or FM.is_locked(self, it) or not FM.kind_ok(self, it):
            return None
        return it

    def _hit_object_raw(self, x, y):
        tol = 5 / self.canvas.s
        hid = self.hidden_layers()                    # v0.37：藏起來的圖層點不到
        # 電極（contact、引線）
        if self.show["electrode"]:
            for t in self.d.get("texts", [])[::-1]:         # v0.38：文字（點在字的範圍裡就算，細的筆畫也點得到）
                ly = t.get("layer") or [11, 11]
                if hid and (int(ly[0]), int(ly[1])) in hid:
                    continue
                ps = P.text_polys_of(t)
                if ps:
                    b = geom.bbox_union([geom.bbox(p) for p in ps])
                    if b[0] - tol <= x <= b[2] + tol and b[1] - tol <= y <= b[3] + tol:
                        return ("text", t["id"])
            for s in P.electrode_shapes(self.d, self.tips)[::-1]:
                if hid and (s.layer, s.datatype) in hid:
                    continue
                if s.tag == "inst" and geom.inside(s.pts, x, y):
                    return ("inst", s.meta["id"])
                if s.tag == "electrode" and geom.inside(s.pts, x, y):
                    a, i = s.meta["array"], s.meta["i"]
                    key = P.lead_key(a, i)
                    a_obj = self.array(a)
                    seg = E.segment(a_obj, i)
                    c = E.contact_poly(a_obj, i)
                    if key in self.d["leads"] and not geom.inside(c, x, y):
                        return ("lead", key)
                    return ("array", a)
                if s.tag == "free" and geom.inside(s.pts, x, y):
                    return ("free", s.meta["id"])
        if self.show["flake"]:
            for f in self.d["flakes"][::-1]:
                if hid and (int(f["layer"][0]), int(f["layer"][1])) in hid:
                    continue
                if geom.inside(f["pts"], x, y):
                    return ("flake", f["id"])
                if geom.points_to_segments([[x, y]], np.asarray(f["pts"]), np.roll(np.asarray(f["pts"]), -1, 0))[0] < tol:
                    return ("flake", f["id"])
        return None

    def _handles(self):
        """目前選取物件的把手：[(種類, 參數, x, y, 形狀)]"""
        out = []
        if not self.sel:
            return out
        k, oid = self.sel
        if k == "array":
            a = self.array(oid)
            if a is None:
                return out
            h = E.handles(a)
            c = np.array([a["cx"], a["cy"]], float)
            rv = h["rotate"] - c                      # 整組旋轉的圓點：至少離中心 28 pixel（拉遠看也點得到）
            rn = float(np.hypot(*rv)) or 1.0
            rp = c + rv / rn * max(rn, 28.0 / self.canvas.s)
            out.append(("rot", oid, rp[0], rp[1], "circle"))
            for i, p in enumerate(h["ends"]):
                out.append(("end", (oid, i), p[0], p[1], "square"))
            # v0.36：每條自己轉的圓點（在離陣列線最遠那一端再往外 16 pixel）
            for i in range(a["n"]):
                s0, e0 = E.segment(a, i)
                base = e0 if a.get("anchor", "inner") == "outer" else s0
                far = s0 if a.get("anchor", "inner") == "outer" else e0
                dv = far - base
                dn = float(np.hypot(*dv)) or 1.0
                q = far + dv / dn * (16.0 / self.canvas.s)
                out.append(("tilt", (oid, i), q[0], q[1], "circle"))
        elif k == "lead":
            ld = self.d["leads"].get(oid)
            if ld:
                for i, q in enumerate(ld["pts"][1:-1], 1):
                    out.append(("lv", (oid, i), q[0], q[1], "square"))
        elif k == "flake":
            f = self.flake(oid)
            if f and len(f["pts"]) <= 400:
                for i, q in enumerate(f["pts"]):
                    out.append(("fv", (oid, i), q[0], q[1], "square"))
        elif k == "free":
            f = next((g for g in self.d["free"] if g["id"] == oid), None)
            if f:
                for i, q in enumerate(f["pts"]):
                    out.append(("ev", (oid, i), q[0], q[1], "square"))
        return out

    def _hit_handle(self, u, v):
        for h in self._handles():
            hu, hv = self.canvas.w2s(h[2], h[3])
            if abs(hu - u) <= 7 and abs(hv - v) <= 7:
                return h
        return None

    def _orig_of(self, hit):
        if hit[0] == "move":
            k, oid = hit[1]
            if k == "array":
                a = self.array(oid)
                arrs = self.selected_arrays() if oid in self.multi or (self.sel and self.sel[1] == oid) else [a]
                return {"arrays": [(x["id"], x["cx"], x["cy"]) for x in (arrs or [a])],
                        "leads": {kk: copy.deepcopy(v) for kk, v in self.d["leads"].items()}}
            if k == "flake":
                return copy.deepcopy(self.flake(oid)["pts"])
            if k == "free":
                g = next(g for g in self.d["free"] if g["id"] == oid)
                return {"pts": copy.deepcopy(g["pts"]),                 # 路徑：中心線也要跟著動（v0.37）
                        "path": copy.deepcopy(g["path"]["pts"]) if g.get("path") else None}
            if k == "lead":
                return copy.deepcopy(self.d["leads"][oid]["pts"])
            if k in ("text", "inst"):                         # v0.38
                ob = FX.text_by_id(self, oid) if k == "text" else FX.inst_by_id(self, oid)
                return None if ob is None else (float(ob["x"]), float(ob["y"]))
            return None
        kind, arg = hit[0], hit[1]
        if kind == "rot":
            a = self.array(arg)
            return {"angle": a["angle"], "cx": a["cx"], "cy": a["cy"]}
        if kind == "end":
            a = self.array(arg[0])
            return {"lengths": list(E.lengths(a))}
        if kind == "tilt":
            a = self.array(arg[0])
            return {"tilts": list(E.tilts(a))}
        return None

    def _apply_move(self, obj, orig, dx, dy):
        k, oid = obj
        if orig is None:
            return
        if k == "array":
            for aid, cx, cy in orig["arrays"]:
                a = self.array(aid)
                if a is None:
                    continue
                a["cx"], a["cy"] = round(cx + dx, 3), round(cy + dy, 3)
                # 引線的第一個轉折跟著移動（前面幾個點），後面不動
                for i in range(a["n"]):
                    key = P.lead_key(aid, i)
                    if key in self.d["leads"] and key in orig["leads"]:
                        pts = copy.deepcopy(orig["leads"][key]["pts"])
                        if pts:
                            pts[0] = [pts[0][0] + dx, pts[0][1] + dy]
                            if len(pts) > 3:
                                pts[1] = [pts[1][0] + dx, pts[1][1] + dy]
                        self.d["leads"][key]["pts"] = pts
        elif k == "flake":
            f = self.flake(oid)
            f["pts"] = geom.snap(np.asarray(orig, float) + (dx, dy)).tolist()
        elif k == "free":
            g = next(g for g in self.d["free"] if g["id"] == oid)
            o = orig if isinstance(orig, dict) else {"pts": orig, "path": None}
            g["pts"] = geom.snap(np.asarray(o["pts"], float) + (dx, dy)).tolist()
            if o.get("path") is not None and g.get("path"):
                g["path"]["pts"] = geom.snap(np.asarray(o["path"], float) + (dx, dy)).tolist()
        elif k == "lead":
            pts = copy.deepcopy(orig)
            for i in range(1, len(pts) - 1):
                pts[i] = [pts[i][0] + dx, pts[i][1] + dy]
            self.d["leads"][oid]["pts"] = pts
        elif k in ("text", "inst"):
            ob = FX.text_by_id(self, oid) if k == "text" else FX.inst_by_id(self, oid)
            if ob is not None:
                ob["x"], ob["y"] = round(orig[0] + dx, 4), round(orig[1] + dy, 4)

    def _apply_handle(self, hit, orig, x, y, dx, dy):
        kind, arg = hit[0], hit[1]
        if kind == "rot":
            a = self.array(arg)
            c = np.array([a["cx"], a["cy"]])
            v = np.array([x, y]) - c
            ang = math.degrees(math.atan2(v[1], v[0]))
            # 把手在 -d 方向：d = (-sinθ, cosθ) → -d 的角度 = θ - 90
            new = (ang + 90) % 360
            a["angle"] = round(new, 1)                    # 拖曳：0.1°（要更準就打數字）
        elif kind == "end":
            aid, i = arg
            a = self.array(aid)
            s, e = E.segment(a, i)
            dvec = (e - s) / (np.linalg.norm(e - s) or 1)
            L0 = orig["lengths"][i]
            delta = float(np.array([dx, dy]) @ dvec)
            if a.get("anchor", "inner") == "outer":
                delta = -delta
            L = list(orig["lengths"])
            if self.together_var.get():
                L = [max(0.1, round(v + delta, 3)) for v in L]
            else:
                L[i] = max(0.1, round(L0 + delta, 3))
            a["lengths"] = L
        elif kind == "tilt":                      # v0.36：轉單一條 contact（繞陣列線上那一端）
            aid, i = arg
            a = self.array(aid)
            p, d = E.axes(a)
            base = np.array([a["cx"], a["cy"]], float) + p * E.offsets(a)[i]
            v = np.array([x, y]) - base
            if float(np.hypot(*v)) > 1e-9:
                ang = math.degrees(math.atan2(v[1], v[0]) - math.atan2(d[1], d[0]))
                ang = (ang + 180.0) % 360.0 - 180.0
                if abs(ang) < 1.0:
                    ang = 0.0                         # 接近直的：吸附回 0°
                t = list(orig["tilts"])
                if self.together_var.get():
                    t = [round(ang, 1)] * a["n"]
                else:
                    t[i] = round(ang, 1)
                a["tilts"] = t if any(abs(v) > 1e-9 for v in t) else []
        elif kind == "lv":
            key, i = arg
            self.d["leads"][key]["pts"][i] = [round(x, 3), round(y, 3)]
        elif kind == "fv":
            fid, i = arg
            self.flake(fid)["pts"][i] = [round(x, 3), round(y, 3)]
        elif kind == "ev":
            gid, i = arg
            g = next(g for g in self.d["free"] if g["id"] == gid)
            g["pts"][i] = [round(x, 3), round(y, 3)]
            if g.pop("path", None) is not None or g.get("kind") == "rect":    # 直接拖外框的點：變成一般的多邊形
                g["kind"] = "rect" if FS.is_rect(g["pts"]) else "poly"

    def delete_selected(self):
        if self.step == 1 and self.mk.sel is not None and self.mk.visible_now():
            self.mk.toggle()                      # v0.26：選的是 marker：排除 / 加回
            return
        if not self.sel and self.gs.items:        # v0.36：框選的一組
            self.gs.delete()
            return
        if not self.sel:
            return
        if self.delete_vertex():                  # 選的是 flake 的一個頂點：只刪那一點
            return
        k, oid = self.sel
        self.snapshot()
        if k == "array":
            ids = {a["id"] for a in self.selected_arrays()} or {oid}
            self.d["arrays"] = [a for a in self.d["arrays"] if a["id"] not in ids]
            self.d["leads"] = {kk: v for kk, v in self.d["leads"].items() if kk.rsplit(":", 1)[0] not in ids}
        elif k == "flake":
            self.d["flakes"] = [f for f in self.d["flakes"] if f["id"] != oid]
        elif k == "lead":
            self.d["leads"].pop(oid, None)
        elif k == "free":
            self.d["free"] = [g for g in self.d["free"] if g["id"] != oid]
        elif k == "text":
            self.d["texts"] = [t for t in self.d.get("texts", []) if t["id"] != oid]
        elif k == "inst":
            self.d["insts"] = [t for t in self.d.get("insts", []) if t["id"] != oid]
            FX.refresh_cell_dialog(self)
        self.sel = None
        self.multi = []
        self._fill_flakes()
        self.fill_props()
        self.changed()

    # ================================================================== 畫
    def _all_shapes(self):
        try:
            return P.all_shapes(self.d, self.tpl, self.tips)
        except Exception:
            return []

    def eshapes(self, cv=None):
        """v0.44：電極、自己畫的、文字、區塊的多邊形 + 範圍（重畫時用；平移 / 縮放這種設計沒改的重畫用上一次算好的）。
        設計改了（_rev）、換了設計、或這次重畫可能有改（canvas.content_dirty）就重算，一次重畫最多算一次。"""
        key = (getattr(self, "_rev", 0), id(self.d), id(self.tips), len(self.tips or ()))
        c = getattr(self, "_esc", None)
        if cv is not None and getattr(cv, "content_dirty", True) and c is not None and c[1] != (id(cv), cv.serial):
            c = None
        if c is None or c[0] != key:
            sh = P.electrode_shapes(self.d, self.tips)
            bb = [geom.bbox(s_.pts) for s_ in sh]
            c = self._esc = (key, (id(cv), getattr(cv, "serial", -1)), sh, bb)
        return c[2], c[3]

    def draw_layers(self, cv):
        d = self.d
        vb = cv.view_box()
        pad = 4 / cv.s
        photos_on = bool(cv.photos)
        fill = self.show["fill"] and not photos_on
        # 晶片外框
        w, h = float(d["wafer"]["w"]), float(d["wafer"]["h"])
        cv.poly([(0, 0), (0, h), (w, h), (w, 0)], outline="#3B6D11", width=2, dash=(6, 4))
        if (self.st.get("grid_kind") or "square") == "polar":
            FM.draw_polar(self, cv)                        # v0.43：極座標格點
        else:
            self._draw_grid(cv, vb)                        # v0.37：格點
        FM.draw_fields(self, cv)                           # v0.43：寫場
        hid = self.hidden_layers()
        rank = {k: i for i, k in enumerate(self.layers.draw_order())}     # v0.41：照圖層面板的順序疊（上面的畫在上面）
        pil_groups = {}                                    # 有設花紋的 flake 層：和電極一樣用 PIL 疊半透明
        if self.show["template"]:
            tst = {}                                       # v0.41：範本的圖層有自己設顏色 / 線型就照設定畫
            tbatch = []                                    # v0.45：實線的範本形狀先收起來（很多的時候合成一張圖畫）
            for s, b in self.placed():
                if not cv.visible(b, pad):
                    continue
                if hid and (s.layer, s.datatype) in hid and s.tag != "field":
                    continue
                if s.tag == "field":
                    cv.poly(s.pts, outline="#3B6D11", width=1, dash=(3, 3))
                    continue
                if s.meta.get("deleted"):                  # v0.39：刪掉的範本形狀（匯出時拿掉）：灰色虛線
                    if not s.meta.get("absorbed"):         # v0.55：被合併 / 組合吃掉的不畫（新的形狀已經包含它）
                        cv.poly(s.pts, outline="#9ca3af", width=1, dash=(2, 3))
                    continue
                if (b[2] - b[0]) * cv.s < 1.2 and (b[3] - b[1]) * cv.s < 1.2:
                    u, v = cv.w2s((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)
                    cv.cv.create_rectangle(u, v, u + 1, v + 1, outline="#d6819f")
                    continue
                k = (s.layer, s.datatype)
                sty = tst.get(k)
                if sty is None:
                    e = self.layers.find(*k) or {}
                    if e.get("color_custom") or any(e.get(x) for x in ("pattern", "width", "line")):
                        col = e.get("color", "#d6819f")
                        lw, dash = FST.line_of(e)
                        _al, pat = FST.style_of(e)
                        sty = (lighten(col, 0.6) if pat != "none" else "", col, lw, dash)
                    else:
                        sty = ("#f6d3df", "#d6819f", 1, None)
                    tst[k] = sty
                if sty[3]:                                 # 虛線：Tk 畫
                    cv.poly(s.pts, fill="" if photos_on else sty[0], outline=sty[1], width=sty[2], dash=sty[3])
                else:
                    tbatch.append((s.pts, sty))
            self._draw_tpl_batch(cv, tbatch, photos_on, hid)
            if self.step == 3 and self.tips:
                for t in self.tips:
                    cv.handle(t["mid"][0], t["mid"][1], r=3, fill="#be185d", outline="#be185d", shape="circle")
        ds = self._dragset                                 # v0.44：拖曳中會動的畫在記號之後（draw_dynamic）
        if self.show["flake"]:
            for f in sorted(d["flakes"], key=lambda f_: rank.get((int(f_["layer"][0]), int(f_["layer"][1])), -1)):
                if ds is not None and f["id"] in ds["flake"]:
                    continue
                b = geom.bbox(f["pts"])
                if not cv.visible(b, pad):
                    continue
                e = self.layers.find(f["layer"][0], f["layer"][1]) or {}
                sel = self.sel == ("flake", f["id"])
                if hid and (int(f["layer"][0]), int(f["layer"][1])) in hid and not sel:
                    continue
                if f.get("role") == "other":                # v0.26：依分級畫（紅 必須、橘 盡量、灰點線 不用）
                    col, wd, dash, show = self.av.style(f)
                    if not show and not sel:
                        continue
                    cv.poly(f["pts"], fill=lighten(col, 0.55) if fill else "", outline=col, width=3 if sel else wd,
                            dash=None if fill else dash)
                    continue
                col = e.get("color", "#1D9E75")
                lw, dash = FST.line_of(e)
                if fill and e.get("pattern"):              # v0.41：自己設了花紋（圖層面板右鍵）→ 照花紋、不透明度填
                    k = (int(f["layer"][0]), int(f["layer"][1]))
                    g = pil_groups.get(k)
                    if g is None:
                        al, pat = FST.style_of(e)
                        g = pil_groups[k] = [col, al, pat, []]
                    g[3].append(cv.pts2s(f["pts"]))
                    cv.poly(f["pts"], outline=col, width=3 if sel else max(2, lw), dash=dash)
                    continue
                cv.poly(f["pts"], fill=lighten(col, 0.55) if fill else "", outline=col, width=3 if sel else max(2, lw),
                        dash=dash)
        if self.show["electrode"]:
            # v0.36：contact 和接出去的引線畫成實心（和匯出的封閉多邊形一樣）；「填色」關掉 = 只畫外框
            # v0.38：每一層自己的花紋、透明度（圖層表設定）；填色用 PIL 疊一張半透明的圖，底下的 flake 看得到
            groups, outlines = dict(pil_groups), []
            hidden_ids = {g["id"] for g in d.get("free", []) if g.get("hidden")}    # v0.43：藏起來的形狀
            for t in d.get("texts", []):                   # v0.43：GDS 文字標籤（不曝光）：虛線
                if t.get("label"):
                    for q in P.text_polys_of(t):
                        cv.poly(q, outline="#64748b", width=1, dash=(2, 2))
            esh, ebb = self.eshapes(cv)
            for s, b in zip(esh, ebb):
                if hidden_ids and s.tag == "free" and (s.meta or {}).get("id") in hidden_ids:
                    continue
                if ds is not None and self._moving(s):
                    continue
                if not cv.visible(b, pad):
                    continue
                if hid and (s.layer, s.datatype) in hid:
                    continue
                k = (s.layer, s.datatype)
                g = groups.get(k)
                if g is None:
                    e = self.layers.find(s.layer, s.datatype) or {}
                    col = e.get("color", "#3b82f6")
                    al, pat = FST.style_of(e)
                    g = groups[k] = [col, al, pat, []]
                    g.append(FST.line_of(e))
                if self.show["fill"]:
                    g[3].append(cv.pts2s(s.pts))
                outlines.append((s.pts, g[0], g[4] if len(g) > 4 else (1, None), k))
            pil_groups = {}
        if pil_groups:                                     # 電極沒顯示、但 flake 有花紋
            groups, outlines = pil_groups, []
        if (self.show["electrode"] or pil_groups) and groups:
            if self.show["fill"]:
                try:
                    order = sorted(groups, key=lambda k_: rank.get(k_, -1))
                    img = FST.render([tuple(groups[k_][:4]) for k_ in order], cv.size())
                except Exception:
                    img = None
                if img is not None:
                    from PIL import ImageTk
                    last = getattr(self, "_fill_tk", None)       # v0.44：填色的圖沒變（選取、游標）→ 不用再轉一次給 Tk
                    if last is not None and last[0] is img:
                        tkimg, fx0, fy0 = last[1], last[2], last[3]
                    else:
                        # v0.59：只留有顏色的那一塊。半透明的圖 Tk 每次顯示（切回 Flake、蓋住再露出）都要和底下的畫面
                        # 一個一個 pixel 混色，整個畫布大小的圖在大螢幕上很慢；裁到有東西的範圍，要混的 pixel 少很多
                        bb = crop_box(img)
                        fx0, fy0 = (bb[0], bb[1]) if bb else (0, 0)
                        tkimg = ImageTk.PhotoImage(img.crop(bb) if bb else img) if bb != () else None
                        self._fill_tk = (img, tkimg, fx0, fy0)
                    if tkimg is not None:
                        cv._tk_imgs.append(tkimg)
                        cv.cv.create_image(fx0, fy0, image=tkimg, anchor="nw", tags=("fills",))
            ocol = {}                                          # v0.44：外框顏色每種算一次（以前每個形狀算一次）
            ztag = {}                                          # v0.47：縮放中（填色的圖不能跟著縮放）暫時用的實心淡色
            for pts, col, (lw, dash), k_ in outlines:
                oc = ocol.get(col)
                if oc is None:
                    oc = ocol[col] = T.mix_color("#000000", col, 0.55)
                zt = ztag.get(k_)
                if zt is None:
                    zt = ztag[k_] = f"ezf{len(ztag)}"
                    g_ = groups.get(k_)
                    if self.show["fill"] and g_ is not None and g_[2] != "none" and g_[1] > 0:
                        a_ = float(g_[1]) * (1.0 if g_[2] == "solid" else 0.5)
                        cv.zoom_fills[zt] = T.mix_color(cv.bg, cv._paper(g_[0]), max(0.0, min(1.0, a_)))
                cv.poly(pts, outline=oc, width=lw, dash=dash, tags=("ezf", zt))
        FF.draw(self, cv, photos_on)                       # v0.48：髒東西（畫在電極上面，壓到看得出來）
        # 對位點
        ph = self.photo()
        if ph is not None and (self.step == 1 or self.mode in ("pt", "pick_um")):
            rec = next((r for r in cv.photos if r.get("id") == ph["id"]), None)
            for i, pt in enumerate(ph["points"]):
                if pt.get("px") and rec is not None:
                    q = rec["aff"](np.array(pt["px"], float))
                    cv.cross(q[0], q[1], 9, "#dc2626" if i < 3 else "#f59e0b", str(i + 1) if i < 3 else "檢")
                if pt.get("um") and ph.get("affine"):
                    cv.handle(pt["um"][0], pt["um"][1], r=3, fill="#22c55e", outline="#14532d", shape="circle")

    def draw_overlay(self, cv):
        self._hud_ids = None                      # v0.53：整個重畫過了，左上角的小字重新加
        self.after(0, self._hud_update)
        self.mk.draw(cv)                          # v0.26：每個 marker 的誤差箭頭
        FD.draw_axis(self, cv)                    # v0.42：對稱畫的軸
        FM.draw_live(self, cv)                    # v0.43：即時檢查
        FM.draw_compare(self, cv)                 # v0.43：和另一版比較
        FM.draw_guides(self, cv)                  # v0.43：拖曳時的智慧參考線
        if self.mode == "section" and getattr(self, "_sec_pts", None):
            pts = list(self._sec_pts) + ([self._rubber] if getattr(self, "_rubber", None) else [])
            if len(pts) >= 2:
                cv.poly(pts[:2], outline="#0ea5e9", width=2, closed=False, dash=(6, 3))
        for g in self.d.get("free", []):          # v0.43：鎖住的形狀：小鎖記號（灰色虛線框）
            if g.get("locked") and not g.get("hidden"):
                cv.poly(g["pts"], outline="#94a3b8", width=1, dash=(1, 3))
        # 選取
        if self.sel:
            k, oid = self.sel
            ids = [oid] + [m for m in self.multi if m != oid] if k == "array" else [oid]
            # v0.44：只算選的那幾個（拖曳中每一格都要畫，不用每次把整個設計的形狀重算一次）
            d0 = self.d
            sub = dict(d0, arrays=[], free=[], texts=[], insts=[])
            if k == "array":
                sub["arrays"] = [a for a in d0["arrays"] if a["id"] in ids]
            elif k == "lead":
                aid = str(oid).split(":")[0]
                sub["arrays"] = [a for a in d0["arrays"] if a["id"] == aid]
            elif k == "free":
                sub["free"] = [g for g in d0.get("free", []) if g["id"] == oid]
            elif k == "text":
                sub["texts"] = [t for t in d0.get("texts", []) if t["id"] == oid]
            elif k == "inst":
                sub["insts"] = [i for i in d0.get("insts", []) if i["id"] == oid]
            for s in (P.electrode_shapes(sub, self.tips) if k in ("array", "lead", "free", "text", "inst") else []):
                if s.tag == "electrode" and ((k == "array" and s.meta["array"] in ids) or
                                             (k == "lead" and P.lead_key(s.meta["array"], s.meta["i"]) == oid)):
                    cv.highlight(s.pts)                   # v0.49：選到的看得很清楚
                if s.tag in ("free", "text", "inst") and k == s.tag and s.meta["id"] == oid:
                    cv.highlight(s.pts)
            if k == "flake":
                f_ = self.flake(oid)
                if f_ is not None:
                    cv.highlight(f_["pts"])
            if k == "array":
                a = self.array(oid)
                rh = next((hh for hh in self._handles() if hh[0] == "rot"), None) if a is not None else None
                if rh is not None:
                    u0, v0 = cv.w2s(a["cx"], a["cy"])
                    u1, v1 = cv.w2s(rh[2], rh[3])
                    cv.cv.create_line(u0, v0, u1, v1, fill="#f97316", dash=(3, 2))
                    cv.cv.create_text(u1 + 9, v1, text="⟲", fill="#c2410c", anchor="w", font=T.font_exact(9, "bold"))
                    for hh in self._handles():          # 每條自己轉的小圓點：和外端連一條細虛線
                        if hh[0] == "tilt":
                            s0, e0 = E.segment(a, hh[1][1])
                            far = s0 if a.get("anchor", "inner") == "outer" else e0
                            ua, va = cv.w2s(*far)
                            ub, vb = cv.w2s(hh[2], hh[3])
                            cv.cv.create_line(ua, va, ub, vb, fill="#fb923c", dash=(2, 2))
            if k == "lead":
                ld = self.d["leads"].get(oid)
                if ld:
                    cv.poly(ld["pts"], outline="#f97316", width=1, closed=False, dash=(4, 2))
            for hnd in self._handles():
                cv.handle(hnd[2], hnd[3], r=5 if hnd[4] == "circle" else 4,
                          fill="#ffffff" if hnd[0] != "rot" else "#fed7aa", outline="#c2410c", shape=hnd[4])
        sv = getattr(self, "sel_vertex", None)
        if sv and self.sel and self.sel[0] == "flake" and self.sel[1] == sv[0]:
            f = self.flake(sv[0])
            if f is not None and 0 <= sv[1] < len(f["pts"]):
                q = f["pts"][sv[1]]
                cv.handle(q[0], q[1], r=6, fill="#f97316", outline="#7c2d12")
        # Raman 分布圖：視窗開著或在移動 / 對齊時畫外框
        dlg = getattr(self, "_map_dlg", None)
        if self.d.get("raman_maps") and (self.mode in ("mapmove", "mapalign") or (dlg is not None and dlg.winfo_exists())):
            from .flake_raman_ui import draw_overlay
            draw_overlay(self, cv)
        # 框選找 flake：拖的框、找到的預覽（虛線；勾起來的實線）
        if getattr(self, "_box", None):
            (bx0, by0), (bx1, by1) = self._box
            cv.poly([(bx0, by0), (bx1, by0), (bx1, by1), (bx0, by1)], outline="#0ea5e9", width=2, dash=(5, 3))
            if self.mode == "pick_tc":                    # v0.59：放開前就看到算出來的中心（框到的 marker 也框起來）
                self._draw_tc_preview(cv, (bx0, by0, bx1, by1))
        hi = getattr(self, "_find_hi", None)
        for pts, on, num in getattr(self, "_find_preview", None) or []:
            if num == hi:                                 # 要加校正的那一片
                cv.poly(pts, outline="#f97316", width=4)
            cv.poly(pts, outline="#16a34a" if on else "#9ca3af", width=2 if on else 1, dash=None if on else (4, 3))
            c = geom.centroid(np.asarray(pts, float))
            cv.text(c[0], c[1], str(num), "#14532d" if on else "#4b5563", 9)
        # 描到一半的多邊形
        rub = getattr(self, "_rubber", None)
        if self.mode == "poly" and self.poly_pts:
            pts = list(self.poly_pts) + ([rub] if rub else [])
            cv.poly(pts, outline="#f97316", width=2, closed=False)
            for q in self.poly_pts:
                cv.handle(q[0], q[1], r=3, fill="#ffffff", outline="#c2410c")
        if self.mode in ("measure", "scalebar") and self.measure:
            pts = list(self.measure) + ([rub] if rub and len(self.measure) < 2 else [])
            cv.poly(pts, outline="#0ea5e9", width=2, closed=False)
            if len(pts) == 2:
                d = math.hypot(pts[1][0] - pts[0][0], pts[1][1] - pts[0][1])
                cv.text((pts[0][0] + pts[1][0]) / 2, (pts[0][1] + pts[1][1]) / 2, f"{d:.3f} µm", "#0369a1", 9)
        self.gs.draw(cv)                          # v0.36：框選的一組、框、移到座標 / 旋轉照片的預覽
        if self.mode == "rect":                   # v0.37：畫到一半的矩形
            self.rect.draw(cv)
        if self.mode == "path" and self.path_pts:  # 畫到一半的路徑（虛線 = 有寬度的樣子）
            rub = getattr(self, "_rubber", None)
            pts = list(self.path_pts) + ([rub] if rub else [])
            if len(pts) >= 2:
                if self.mode_arg == "curve" and len(pts) >= 3:
                    pts = [tuple(q) for q in FM.curve_points(self.st.get("curve_kind") or "spline", pts)]
                cv.poly(FS.path_polygon(pts, self.path_width(), self.path_ends()), outline="#7c3aed", width=1,
                        dash=(4, 3))
            cv.poly(pts, outline="#7c3aed", width=2, closed=False)
            for q in self.path_pts:
                cv.handle(q[0], q[1], r=3, fill="#ffffff", outline="#7c3aed")
        FX.draw_rulers(self, cv)                  # v0.38：留在畫面上的尺規
        if self.mode == "measure":                # v0.39：角度 / 折線畫到一半、量間距的預覽
            FE.draw_measure(self, cv)
        if self.mode == "partial":
            self.pe.draw(cv)
        if self.mode == "cut" and self.measure:
            rub = getattr(self, "_rubber", None)
            pts = list(self.measure) + ([rub] if rub else [])
            if len(pts) >= 2:
                cv.poly(pts, outline="#dc2626", width=2, closed=False, dash=(6, 3))
        eg = self._edit_ghost
        if eg:
            for p in eg[:2000]:
                cv.poly(p, outline=GHOST_C, width=1.5, dash=(5, 3))
        td = self._text_dlg
        if self._text_ghost and td is not None and td.winfo_exists():
            for p in self._text_ghost:
                cv.poly(p, outline=GHOST_C, width=1, dash=(4, 2))
        if self.mode == "placeinst" and self._inst_ghost:
            for p in self._inst_ghost:
                cv.poly(p, outline=GHOST_C, width=1.5, dash=(5, 3))
        sd = self._shape_dlg
        if self._shape_ghost is not None and sd is not None and sd.winfo_exists():
            gh = self._shape_ghost
            for q in (gh if isinstance(gh, list) else [gh]):          # v0.42：參數化元件可能好幾塊
                cv.poly(q, outline="#7c3aed", width=2, dash=(5, 3))
        hl = self._vx_hl                          # 右邊點的表格正在改的那一點
        if hl and self.sel and self.sel[1] == hl[1] and (self.sel[0] == hl[0] or (hl[0] == "path" and self.sel[0] == "free")):
            o = self.flake(hl[1]) if hl[0] == "flake" else next((g for g in self.d["free"] if g["id"] == hl[1]), None)
            pts_ = (o.get("path") or {}).get("pts") if (o is not None and hl[0] == "path") else (o or {}).get("pts")
            if pts_ and 0 <= hl[2] < len(pts_):
                q = pts_[hl[2]]
                cv.handle(q[0], q[1], r=7, fill="#7c3aed", outline="#ffffff", shape="circle")
                cv.text(q[0], q[1], f"  #{hl[2] + 1}", "#5b21b6", 9, anchor="w")

    # ================================================================== 視角
    def view_back(self):
        """◀ 回到上一個縮放 / 位置（v0.38）。"""
        ok = self.canvas.view_back()
        if not ok:
            self.app.status("沒有更早的視角了", "info")
        return ok

    def view_forward(self):
        ok = self.canvas.view_forward()
        if not ok:
            self.app.status("已經是最新的視角", "info")
        return ok

    def zoom_all(self):
        boxes = [geom.bbox(f["pts"]) for f in self.d["flakes"]]
        if self.tpl is not None:
            boxes += [b for s, b in self.placed()]
        if not boxes:
            w, h = self.d["wafer"]["w"], self.d["wafer"]["h"]
            boxes = [(0, 0, w, h)]
        self.canvas.fit(geom.bbox_union(boxes), 0.05)

    def zoom_sample(self, tight=True):
        f = self.target_flake()
        if f is not None and tight:
            b = geom.bbox(f["pts"])
            m = max(b[2] - b[0], b[3] - b[1]) * 2 + 20
            self.canvas.fit((b[0] - m, b[1] - m, b[2] + m, b[3] + m), 0.02)
            return
        pos = self.d["template"].get("pos")
        if pos:
            self.canvas.fit((pos[0] - 420, pos[1] - 420, pos[0] + 420, pos[1] + 420), 0.02)
        else:
            self.zoom_all()

    # ================================================================== 右邊：屬性
    def _props_sig(self):
        """v0.46：右欄的「樣子」：一樣（例如兩個都是 4 點的矩形）就只換數字，不整個重建。None = 一定重建。"""
        if not self.sel:
            return None if self.gs.items else ("none",)
        k, oid = self.sel
        if k != "free":
            return None
        g = next((x for x in self.d["free"] if x["id"] == oid), None)
        if g is None or g.get("path") or g.get("param") or g.get("cell_src"):
            return None
        rect = g.get("kind") == "rect" or (g.get("kind") is None and FS.is_rect(g["pts"]))
        box = bool(rect) and FS.is_box(g["pts"])           # v0.57：沒轉角度的矩形才有「左下 / 右上」
        return ("free", bool(rect), box, len(g["pts"]), bool(g.get("grp")), hash(repr(self.layers.entries)),
                id(self.layers), T.DARK)

    def sel_layer_text(self):
        """v0.53：選的東西在哪一層（像 KLayout 下面寫的 on 1/1）→ 文字；沒選 = ""。"""
        items = list(self.gs.items) or ([tuple(self.sel)] if self.sel else [])
        if not items:
            return ""
        lys = []
        for it in items[:200]:
            try:
                ly = self.gs.layer_of(tuple(it))
            except Exception:                              # noqa: BLE001 - 只是顯示
                ly = None
            if ly is not None and ly not in lys:
                lys.append(ly)
        if not lys:
            return ""

        def nm(ly):
            e = self.layers.find(int(ly[0]), int(ly[1]))
            return f"{ly[0]}/{ly[1]} {e.get('name', '') if e else ''}".rstrip()
        head = f"選了 {len(items)} 個" if len(items) > 1 else "選取"
        return f"{head}：圖層 " + ("、".join(nm(ly) for ly in lys[:4]) + ("…" if len(lys) > 4 else ""))

    def _update_sel_layer(self):
        v = getattr(self, "sel_layer_var", None)
        if v is None:
            return
        txt = self.sel_layer_text()
        if v.get() != txt:
            v.set(txt)
            self._hud_update()

    def fill_props(self):
        if self.simple:
            self.say()
        self._update_sel_layer()                      # v0.53：選了什麼 → 下面寫在哪一層
        host = self.prop_host.body
        sig = self._props_sig()
        fn = getattr(self, "_retarget_fn", None)
        if sig is not None and fn is not None and sig == getattr(self, "_props_sig_shown", None):
            try:
                ok = fn(self.sel)
            except tk.TclError:
                ok = False
            if ok:                                         # v0.46：同樣子：只換數字（選一個形狀快很多）
                if hasattr(self, "layer_tree"):
                    self._fill_layer_tree()
                return
        self._retarget_fn, self._props_sig_shown = None, None
        for w in host.winfo_children():
            w.destroy()
        self._arr_vars = None
        if not hasattr(self, "together_var"):
            self.together_var = tk.BooleanVar(value=False)
        if not self.sel:
            if self.gs.items:
                self.gs.props(host)               # v0.36：框選的一組 / 照片
            else:
                self._props_none(host)
            self._fill_layer_tree() if hasattr(self, "layer_tree") else None
            return
        k, oid = self.sel
        if k != "free":                                    # v0.40：單選的東西放在有標題的卡片裡（自己畫的形狀分成三張）
            from .widgets import prop_card
            host = prop_card(host, {"array": "contact 陣列", "flake": "flake", "lead": "引線", "text": "文字",
                                    "inst": "區塊"}.get(k, "選的東西"), pad=6)
        if k == "array" and self.array(oid):
            self._props_array(host, self.array(oid))
        elif k == "flake" and self.flake(oid):
            self._props_flake(host, self.flake(oid))
        elif k == "lead" and oid in self.d["leads"]:
            self._props_lead(host, oid)
        elif k == "free":
            self._props_free(host, oid)
        elif k == "text" and FX.text_by_id(self, oid):
            FX.props_text(self, host, FX.text_by_id(self, oid))
        elif k == "inst" and FX.inst_by_id(self, oid):
            FX.props_inst(self, host, FX.inst_by_id(self, oid))
        else:
            self.sel = None
            self._props_none(host)
        if hasattr(self, "layer_tree"):
            self._fill_layer_tree()

    def _props_none(self, host):
        """還沒選東西：這張設計做到哪裡（v0.116：四格數字，點一格 = 到那一步；以前是四行小字）。"""
        from .canvas_rows import StatTiles
        where = ("align", "trace", "electrode", "electrode")
        tiles = StatTiles(host, self.a["main"], self.a["soft"],
                          on_click=lambda k: self.show_step([s[0] for s in STEPS].index(where[k])))
        tiles._tip_text = "這張設計現在有什麼。點一格：到那一步（照片 → 對位、flake → 描 flake、contact 和引線 → 電極）"
        tiles.pack(fill="x")
        tiles.set_items(*self._design_stats())
        self._hint(host, "在畫布上點一個物件（flake、contact、引線）就可以在這裡改它。")

        def retarget(_sel):                                # v0.46：沒選東西的摘要：只換數字
            tiles.set_items(*self._design_stats())
            return tiles.winfo_exists()
        self._retarget_fn, self._props_sig_shown = retarget, ("none",)

    def _design_stats(self):
        """→ ([(圖示, 名稱, 數字, 說明, 狀態)], 範本的檔名)（StatTiles 用）。"""
        d = self.d
        role = {r: sum(1 for f in d["flakes"] if f.get("role") == r) for r in ("target", "stack", "other")}
        n_p, ok = len(d["photos"]), sum(1 for p in d["photos"] if p.get("affine"))
        n_c, n_l = sum(a["n"] for a in d["arrays"]), len(d["leads"])
        path = d["template"].get("path")
        return [("image", "照片", str(n_p), ("都對位了" if ok == n_p else f"還有 {n_p - ok} 張沒對位") if n_p else "還沒有照片",
                 ("ok" if ok == n_p else "todo") if n_p else ""),
                ("polygon", "flake", str(sum(role.values())),
                 "・".join(f"{t} {role[r]}" for r, t in (("target", "目標"), ("stack", "上下"), ("other", "外面")) if role[r]) or "還沒有描", ""),
                ("rect", "contact", str(n_c), f"{len(d['arrays'])} 組" if n_c else "還沒有電極", ""),
                ("route", "引線", str(n_l), ("都有路線了" if n_l >= n_c else f"還有 {n_c - n_l} 條沒繞") if n_c else "放了 contact 再繞",
                 ("ok" if n_l >= n_c else "todo") if n_c else "")], f"範本：{os.path.basename(path) if path else '—'}"

    def _props_param(self, outer, gid, pm):
        """參數卡片：每個欄位改完按 Enter（或離開欄位）就重新產生；「存成樣板」之後在「打座標加形狀」選得到。
        v0.42：欄位可以打公式 / 用變數；參數化元件（好幾塊）一起重新產生。"""
        from .widgets import prop_card
        k = pm["kind"]
        host = prop_card(outer, f"參數（{FS.PARAM_NAMES.get(k, '形狀')}）", pad=6)
        form = self._form(host)
        vars_ = {}

        def apply():
            v = {f: vars_[f].get().strip() for f in vars_}
            return self.apply_param(gid, k, v)
        for f, lab in FS.PARAM_FIELDS[k]:
            unit = "°" if "°" in lab or f in ("angle",) else (
                "邊" if lab.startswith("幾邊") or lab.startswith("整圈") else "個" if lab.startswith("幾") else
                "圈" if f == "turns" else "µm")
            vars_[f] = self._field(form, lab.replace(" °", ""), str(pm["v"].get(f, "")), 9, apply, unit)
        self._param_vars, self._param_apply = vars_, apply
        vv = self.var_values()
        used = sorted({n for x in pm["v"].values() for n in PR.names_in(x) if n in vv})
        if used:
            fit_label(tk.Label(host, text="用到變數：" + "、".join(f"{n} = {vv[n]:g}" for n in used) + "（改變數會跟著變）",
                               bg=T.CARD, fg=T.MUTED, font=T.font(8), anchor="w", justify="left"), 8).pack(fill="x")

        def save_tpl():
            from tkinter import simpledialog
            o = next((x for x in self.d["free"] if x["id"] == gid), None)
            cur = FS.param_sync(o, self.var_values()) if o is not None else None
            if cur is None:
                return None
            nm = simpledialog.askstring("存成樣板", "樣板名稱：", initialvalue=FS.PARAM_NAMES.get(k, "形狀"),
                                        parent=self.app.root)
            if not nm:
                return None
            t = FS.save_template(self.app, nm, cur)
            self.app.status(f"存成樣板「{t['name']}」：「⌨ 打座標加形狀」上面選得到", "ok")
            return t
        rb = WrapRow(host, bg=T.CARD, padx=4)
        rb.pack(fill="x", pady=(4, 0))
        rb.add(ttk.Button(rb, text="✓ 套用參數", style=f"{KEY}.Small.TButton", command=apply))
        rb.add(ttk.Button(rb, text="☆ 存成樣板", style=f"{KEY}.Small.TButton", command=save_tpl))
        self._param_save_tpl = save_tpl

    # ---- v0.42：變數、參數化的形狀
    def var_values(self):
        """設計的變數 → {名稱: 數字}（算不出來的不放）。"""
        vs = self.d.get("vars") if isinstance(getattr(self, "d", None), dict) else None
        if not vs:
            return {}
        key = tuple(sorted((str(a), str(b)) for a, b in vs.items()))
        c = getattr(self, "_vv_cache", None)
        if c and c[0] == key:
            return c[1]
        vals = PR.resolve(vs)[0]
        self._vv_cache = (key, vals)
        return vals

    def num(self, text, default=None):
        """欄位 → 數字（可以是公式、用變數）。"""
        return PR.num(text, self.var_values(), default)

    def _param_members(self, o):
        pid = (o.get("param") or {}).get("pid")
        if not pid:
            return [o]
        mem = [g for g in self.d["free"] if (g.get("param") or {}).get("pid") == pid]
        return sorted(mem, key=lambda g: int((g.get("param") or {}).get("part", 0) or 0))

    def _set_param_shapes(self, members, kind, v, polys, layer=None):
        """一組參數化的形狀換成新的多邊形（塊數一樣就原地改；不一樣就拿掉重加）。不記復原（呼叫的人先 snapshot）。"""
        pid = (members[0].get("param") or {}).get("pid") if members else None
        if pid is None and len(polys) > 1:
            pid = E.new_id("pc")
        ly = list(layer or members[0]["layer"])
        if len(members) == len(polys):
            out = members
        else:
            ids = {g["id"] for g in members}
            i0 = next((i for i, g in enumerate(self.d["free"]) if g["id"] in ids), len(self.d["free"]))
            self.d["free"] = [g for g in self.d["free"] if g["id"] not in ids]
            out = [{"id": members[0]["id"] if (members and i == 0) else E.new_id("e"), "layer": ly} for i in range(len(polys))]
            self.d["free"][i0:i0] = out
        for i, (g, q) in enumerate(zip(out, polys)):
            g["pts"] = geom.snap(np.asarray(q, float)).tolist()
            g["kind"] = "rect" if kind in ("corners", "center") and FS.is_rect(g["pts"]) else "poly"
            pm = FS.make_param(kind, v)
            if len(polys) > 1:
                pm["part"], pm["pid"] = i, pid
            g["param"] = pm
        return out

    def apply_param(self, gid, kind, v):
        """右邊參數卡片改了：照新的參數重新產生（參數化元件整組一起）。→ 有沒有改。"""
        o = next((x for x in self.d["free"] if x["id"] == gid), None)
        if o is None:
            return False
        cur = FS.param_sync(o, self.var_values())
        if cur is not None and cur["v"] == v:
            return False                                    # 沒有改
        polys = FS.param_polys(kind, v, self.var_values())
        if not polys:
            self.app.status("參數不對（半徑、寬高要 > 0；內半徑要比外半徑小；公式的變數要先定義）", "warn")
            return False
        self.snapshot()
        out = self._set_param_shapes(self._param_members(o), kind, v, polys)
        if self.sel and self.sel[0] == "free" and self.sel[1] not in {g["id"] for g in out}:
            self.sel = ("free", out[0]["id"])
        self.changed()
        self.app.root.after_idle(self.fill_props)
        self.app.status(f"{FS.PARAM_NAMES.get(kind, '形狀')}照新的參數重新產生（Ctrl+Z 復原）", "ok")
        return True

    def add_param_group(self, polys, pm, layer, name="參數化元件"):
        """參數化元件產生的好幾塊：一次加（一步復原），每塊記得自己是第幾塊、同一組。"""
        self.snapshot()
        out = self._set_param_shapes([], pm["kind"], pm["v"], polys, layer=layer)
        self.sel, self.multi = None, []
        self.gs.items = [("free", g["id"]) for g in out]
        self.fill_props()
        self.changed()
        self.app.status(f"加了{name}（{len(out)} 塊，{layer[0]}/{layer[1]}）：點其中一塊，右邊可以改參數（整組一起變）", "ok")
        return out

    def set_vars(self, table):
        """換整張變數表：先把用參數做的形狀照舊的變數對好位置（移動過的記下來），再用新的變數全部重新產生。→ 重新產生了幾組。"""
        old = self.var_values()
        groups, seen = [], set()
        for g in list(self.d["free"]):
            if not g.get("param") or g["id"] in seen:
                continue
            mem = self._param_members(g)
            seen |= {m["id"] for m in mem}
            cur = FS.param_sync(mem[0], old)
            if cur is None:
                continue
            groups.append((mem, cur))
        self.snapshot()
        self.d["vars"] = {str(k): str(v) for k, v in (table or {}).items()}
        self._vv_cache = None
        new = self.var_values()
        n = 0
        for mem, cur in groups:
            if not any(PR.names_in(x) for x in cur["v"].values()):
                continue
            polys = FS.param_polys(cur["kind"], cur["v"], new)
            if polys:
                self._set_param_shapes(mem, cur["kind"], cur["v"], polys)
                n += 1
        self.changed()
        self.fill_props()
        return n

    def _form(self, parent):
        f = tk.Frame(parent, bg=T.CARD)
        f.pack(fill="x")
        f._row = 0
        return f

    def _field(self, form, label, value, width=10, on=None, unit=""):
        """一列：名稱｜輸入框｜單位（用 grid 對齊；名稱多長欄就多寬，不會被切掉）。"""
        r = form._row
        form._row += 1
        tk.Label(form, text=label, bg=T.CARD, fg=T.TEXT, font=T.font(9), anchor="w").grid(row=r, column=0, sticky="w",
                                                                                         padx=(0, 6), pady=1)
        v = tk.StringVar(value=value)
        e = ttk.Entry(form, textvariable=v, width=width)
        e.grid(row=r, column=1, sticky="w", pady=1)
        if unit:
            tk.Label(form, text=unit, bg=T.CARD, fg=T.MUTED, font=T.font(9), anchor="w").grid(row=r, column=2, sticky="w",
                                                                                            padx=3)
        if on:
            e.bind("<Return>", lambda ev: on())
            e.bind("<FocusOut>", lambda ev: on())
        return v

    def _props_array(self, host, a):
        n_sel = len(self.selected_arrays())
        tk.Label(host, text=f"contact 陣列（{a['n']} 條）" + (f"　已選 {n_sel} 組" if n_sel > 1 else ""), bg=T.CARD,
                 fg=self.a["text"], font=T.font(10, "bold"), anchor="w").pack(fill="x")
        v = {}
        fm = self._form(host)
        v["n"] = self._field(fm, "數量", str(a["n"]), 6, self._apply_array_fields)
        v["w"] = self._field(fm, "寬", _f3(a["w"]), 9, self._apply_array_fields, "µm")
        v["s"] = self._field(fm, "間距", _f3(a["s"]), 9, self._apply_array_fields, "µm")
        v["L"] = self._field(fm, "長度（全部）", _f3(a["L"]), 9, self._apply_array_fields, "µm")
        v["angle"] = self._field(fm, "角度", f"{a['angle']:g}", 9, self._apply_array_fields, "°")
        v["cx"] = self._field(fm, "中心 x", _f3(a["cx"]), 11, self._apply_array_fields, "µm")
        v["cy"] = self._field(fm, "中心 y", _f3(a["cy"]), 11, self._apply_array_fields, "µm")
        v["overhang"] = self._field(fm, "超出 flake", _f3(a.get("overhang", 1.0)), 9, self._apply_array_fields, "µm")
        v["tip_r"] = self._field(fm, "末端圓角", _f3(a.get("tip_r", 0.0)), 9, self._apply_array_fields, "µm")   # v0.48
        self._hint(host, "角度：逆時針（和 KLayout 一樣）；0° = contact 往上伸。")
        gt = FF.gap_text(self, a)                       # v0.49：離另一片材料（例如 TaS2）多近
        if gt:
            self.gap_lab = fit_label(tk.Label(host, text="⇔ " + gt, bg=T.CARD, fg=T.WARNING if "碰到" in gt else T.MUTED,
                                              font=T.font(9), anchor="w", justify="left"), 6)
            self.gap_lab.pack(fill="x")
        r = tk.Frame(host, bg=T.CARD)
        r.pack(fill="x", pady=1)
        tk.Label(r, text="圖層（金屬）", bg=T.CARD, font=T.font(9), anchor="w").pack(side="left", padx=(0, 6))
        els = self.layers.electrode_layers()
        names = [self.layers.label(e) for e in els]
        lv = tk.StringVar(value=self.layers.label(self.layers.find(a["layer"][0], a["layer"][1]) or
                                                  {"layer": a["layer"][0], "datatype": a["layer"][1], "name": a["layer"][2] if len(a["layer"]) > 2 else ""}))
        self._keep = [lv]                               # 區域變數的 StringVar 被回收的話，下拉選單會變空白
        cb = ttk.Combobox(r, textvariable=lv, values=names, state="readonly", width=12)
        cb.pack(side="left")
        cb.bind("<<ComboboxSelected>>", lambda e: self._set_array_layer(els[cb.current()]))
        self.uni_var = tk.BooleanVar(value=a.get("uniform", True))
        ttk.Checkbutton(host, text="⊠ 保持等寬等距", variable=self.uni_var, style=f"{KEY}.TCheckbutton",
                        command=self._toggle_uniform).pack(anchor="w", pady=(4, 0))
        self.anchor_var = tk.StringVar(value=a.get("anchor", "inner"))
        r2 = WrapRow(host, bg=T.CARD, padx=4)
        r2.pack(fill="x")
        r2.add(tk.Label(r2, text="陣列線在", bg=T.CARD, font=T.font(9)))
        for val, t in (("inner", "flake 上（往外伸）"), ("outer", "外面（往內伸）")):
            r2.add(ttk.Radiobutton(r2, text=t, value=val, variable=self.anchor_var, style=f"{KEY}.TRadiobutton",
                                   command=self._apply_array_fields))
        rb = WrapRow(host, bg=T.CARD, padx=4)
        rb.pack(fill="x", pady=(6, 2))
        rb.add(ttk.Button(rb, text="✂ 裁到 flake 邊緣", style=f"{KEY}.Ghost.TButton", command=self.trim_selected))
        rb.add(ttk.Button(rb, text="複製", style=f"{KEY}.Small.TButton", command=self.duplicate_selected))
        rb.add(ttk.Button(rb, text="刪除", style=f"{KEY}.Danger.TButton", command=self.delete_selected))
        rb.add(ttk.Button(rb, text="↦ 移動距離…", style=f"{KEY}.Small.TButton", command=lambda: self.gs.start_move_by()))
        rb.add(ttk.Button(rb, text="⟲ 旋轉…", style=f"{KEY}.Small.TButton", command=lambda: self.gs.start_rotate()))
        rb.add(ttk.Button(rb, text="⊞ 複製成陣列…", style=f"{KEY}.Small.TButton", command=lambda: self.gs.start_array()))
        if a["n"] > 1:
            rb.add(ttk.Button(rb, text="拆成單條", style=f"{KEY}.Small.TButton", command=self.explode_selected))
        tk.Label(host, text="每條的長度（µm）", bg=T.CARD, fg=T.TEXT, font=T.font(9, "bold"), anchor="w").pack(fill="x", pady=(6, 0))
        ttk.Checkbutton(host, text="拉外端時全部一起調整", variable=self.together_var,
                        style=f"{KEY}.TCheckbutton").pack(anchor="w")
        lens = tk.Frame(host, bg=T.CARD)
        lens.pack(fill="x")
        v["lengths"] = []
        v["widths"] = []
        for i, L in enumerate(E.lengths(a)):
            rr = tk.Frame(lens, bg=T.CARD)
            rr.pack(fill="x", pady=1)
            tk.Label(rr, text=f"#{i + 1}", bg=T.CARD, fg=T.MUTED, font=T.font(9), width=4, anchor="w").pack(side="left")
            vl = tk.StringVar(value=_f3(L))
            e = ttk.Entry(rr, textvariable=vl, width=9)
            e.pack(side="left")
            e.bind("<Return>", lambda ev: self._apply_array_fields())
            e.bind("<FocusOut>", lambda ev: self._apply_array_fields())
            v["lengths"].append(vl)
            if not a.get("uniform", True):
                tk.Label(rr, text="寬", bg=T.CARD, fg=T.MUTED, font=T.font(9)).pack(side="left", padx=(6, 2))
                vw = tk.StringVar(value=_f3(E.widths(a)[i]))
                e2 = ttk.Entry(rr, textvariable=vw, width=7)
                e2.pack(side="left")
                e2.bind("<Return>", lambda ev: self._apply_array_fields())
                e2.bind("<FocusOut>", lambda ev: self._apply_array_fields())
                v["widths"].append(vw)
        # v0.36：每條自己轉幾度（相對整組；0 = 和整組一樣）
        tk.Label(host, text="每條的角度（°，逆時針為正）", bg=T.CARD, fg=T.TEXT, font=T.font(9, "bold"),
                 anchor="w").pack(fill="x", pady=(6, 0))
        tr = WrapRow(host, bg=T.CARD, padx=6)
        tr.pack(fill="x")
        v["tilts"] = []
        for i, t in enumerate(E.tilts(a)):
            cell = tk.Frame(tr, bg=T.CARD)
            tk.Label(cell, text=f"#{i + 1}", bg=T.CARD, fg=T.MUTED, font=T.font(9)).pack(side="left", padx=(0, 2))
            vt = tk.StringVar(value=f"{t:g}")
            et = ttk.Entry(cell, textvariable=vt, width=6)
            et.pack(side="left")
            et.bind("<Return>", lambda ev: self._apply_array_fields())
            et.bind("<FocusOut>", lambda ev: self._apply_array_fields())
            v["tilts"].append(vt)
            tr.add(cell)
        rt = WrapRow(host, bg=T.CARD, padx=4)
        rt.pack(fill="x", pady=(2, 0))
        rt.add(ttk.Button(rt, text="⟲ 整組 +5°", style=f"{KEY}.Small.TButton", command=lambda: self.rotate_selected(5)))
        rt.add(ttk.Button(rt, text="⟳ 整組 −5°", style=f"{KEY}.Small.TButton", command=lambda: self.rotate_selected(-5)))
        rt.add(ttk.Button(rt, text="每條轉回 0°", style=f"{KEY}.Small.TButton", command=self.reset_tilts))
        self._arr_vars = v
        self._arr_id = a["id"]
        self._hint(host, "解除 ⊠ 以後可以改每一條的寬度；在畫布上左右拖曳單一條會改它的位置。"
                         "整組旋轉：拖中心旁邊的圓點或改「角度」；單一條：拖它外端旁邊的小圓點（勾「全部一起調整」= 每條轉一樣）。")
        FMo.array_coords(self, host, a)                 # v0.51：每個點的座標（唯讀、可以複製到 Excel）

    def _fill_array_fields(self):
        v = getattr(self, "_arr_vars", None)
        if not v or not self.sel or self.sel[0] != "array":
            return
        a = self.array(self._arr_id)
        if a is None:
            return
        v["cx"].set(_f3(a["cx"]))
        v["cy"].set(_f3(a["cy"]))
        v["angle"].set(f"{a['angle']:g}")
        for vl, L in zip(v["lengths"], E.lengths(a)):
            vl.set(_f3(L))
        for vt, t in zip(v.get("tilts") or [], E.tilts(a)):
            vt.set(f"{t:g}")

    def explode_selected(self):
        """v0.36：選的 contact 陣列拆成每條一組（之後每一條都可以單獨拖、框選、移到座標、旋轉）；接好的引線跟著。"""
        arrs = [a for a in self.selected_arrays() if a["n"] > 1]
        if not arrs:
            self.app.status("選一組 2 條以上的 contact 陣列", "warn")
            return []
        self.snapshot()
        new_ids = []
        for a in arrs:
            parts = E.explode(a)
            k = self.d["arrays"].index(a)
            self.d["arrays"][k:k + 1] = [b for _, b in parts]
            for i, b in parts:
                old = P.lead_key(a["id"], i)
                if old in self.d["leads"]:
                    self.d["leads"][P.lead_key(b["id"], 0)] = self.d["leads"].pop(old)
                new_ids.append(b["id"])
        self.sel, self.multi = None, []
        self.gs.items = [("array", i) for i in new_ids]
        self.fill_props()
        self.changed()
        self.app.status(f"拆成 {len(new_ids)} 條：每一條都可以單獨拖、移到座標、旋轉（現在全部選著；先點空白處取消，"
                        "再點一條 = 只選那條）", "ok")
        return new_ids

    def rotate_selected(self, deg):
        """選的 contact 陣列整組轉 deg 度（繞各自的中心）。"""
        arrs = self.selected_arrays()
        if not arrs:
            return False
        self.snapshot()
        for a in arrs:
            a["angle"] = round((float(a["angle"]) + deg) % 360, 3)
        self.changed()
        self._fill_array_fields()
        return True

    def reset_tilts(self):
        arrs = [a for a in self.selected_arrays() if a.get("tilts")]
        if not arrs:
            return False
        self.snapshot()
        for a in arrs:
            a["tilts"] = []
        self.changed()
        self._fill_array_fields()
        return True

    def _apply_array_fields(self):
        v = getattr(self, "_arr_vars", None)
        if not v:
            return
        a = self.array(self._arr_id)
        if a is None:
            return
        before = copy.deepcopy(a)
        n = _num(v["n"].get())
        if n and int(n) != a["n"] and 1 <= int(n) <= 64:
            E.set_count(a, int(n))
        for k in ("w", "s", "angle", "cx", "cy", "overhang"):
            x = _num(v[k].get())
            if x is not None and (k not in ("w",) or x > 0):
                a[k] = round(x, 3) if k != "angle" else round(x % 360, 3)
        if "tip_r" in v:                                # v0.48：末端圓角（0 = 直角；最大 = 半寬 = 半圓頭）
            x = _num(v["tip_r"].get())
            if x is not None and x >= 0:
                a["tip_r"] = round(min(x, max(E.widths(a)) / 2), 3)
        L = _num(v["L"].get())
        if L and L > 0 and abs(L - a["L"]) > 5e-4:
            a["L"] = round(L, 3)
            a["lengths"] = [a["L"]] * a["n"]
        elif len(v["lengths"]) == a["n"]:
            lens = [_num(x.get()) for x in v["lengths"]]
            if all(x is not None and x > 0 for x in lens):
                a["lengths"] = [round(x, 3) for x in lens]
        if not a.get("uniform", True) and len(v.get("widths") or []) == a["n"]:
            ws = [_num(x.get()) for x in v["widths"]]
            if all(x is not None and x > 0 for x in ws):
                a["widths"] = [round(x, 3) for x in ws]
        if len(v.get("tilts") or []) == a["n"]:
            ts = [_num(x.get()) for x in v["tilts"]]
            if all(x is not None and -180 <= x <= 180 for x in ts):
                ts = [round(x, 3) for x in ts]
                if ts != E.tilts(a):
                    a["tilts"] = ts if any(abs(x) > 1e-9 for x in ts) else []
        a["anchor"] = self.anchor_var.get()
        if a != before:
            snap = {k: copy.deepcopy(self.d[k]) for k in ("flakes", "arrays", "leads", "free", "photos", "template",
                                                           "wafer", "taper", "landing")}
            idx = next(i for i, x in enumerate(snap["arrays"]) if x["id"] == a["id"])
            snap["arrays"][idx] = before
            self.undo_stack.append(snap)
            self.redo_stack.clear()
            n_changed = a["n"] != before["n"]
            self.changed()
            if n_changed:
                self.fill_props()

    def _set_array_layer(self, e):
        self.snapshot()
        for a in self.selected_arrays():
            a["layer"] = [e["layer"], e["datatype"], e.get("name", "")]
        self.st["electrode_layer"] = [e["layer"], e["datatype"]]
        self.changed()

    def _toggle_uniform(self):
        a = self.array(self._arr_id)
        if a is None:
            return
        self.snapshot()
        if self.uni_var.get():
            E.lock(a)
        else:
            E.unlock(a)
        self.fill_props()
        self.changed()

    def trim_selected(self):
        if self.target_flake() is None and not any(a.get("flake") for a in self.selected_arrays()):
            self.app.status("先描目標 flake（第 3 步）", "warn")
            return
        self.snapshot()
        n = 0
        for a in self.selected_arrays():
            f = self.flake_of_array(a)                    # v0.49：每組照自己接的那片裁
            if f is not None:
                n += E.trim_to_flake(a, np.asarray(f["pts"], float))
        self.fill_props()
        self.changed()
        self.app.status(f"已把 {n} 條 contact 裁到 flake 邊緣 + 超出量", "ok")

    def duplicate_selected(self):
        arrs = self.selected_arrays()
        if not arrs:
            return
        self.snapshot()
        new = []
        for a in arrs:
            b = copy.deepcopy(a)
            b["id"] = E.new_id("a")
            b["cx"] = round(b["cx"] + 5, 3)
            self.d["arrays"].append(b)
            new.append(b["id"])
        self.multi = new
        self.sel = ("array", new[0])
        self.fill_props()
        self.changed()

    def _props_flake(self, host, f):
        tk.Label(host, text="flake", bg=T.CARD, fg=self.a["text"], font=T.font(10, "bold"), anchor="w").pack(fill="x")
        if f.get("role") != "other":                         # v0.43：二維材料：依 flake 建議 Hall bar、沿外框
            fr2 = WrapRow(host, bg=T.CARD, padx=4)
            fr2.pack(side="bottom", fill="x", pady=(4, 0))
            fr2.add(ttk.Button(fr2, text="▦ 建議 Hall bar", style=f"{KEY}.Small.TButton",
                               command=lambda fid=f["id"]: FM.add_hallbar_for(self, fid)))
            fr2.add(ttk.Button(fr2, text="◫ 沿外框…", style=f"{KEY}.Small.TButton",
                               command=lambda fid=f["id"]: self._outline_ask(fid)))
            # 厚度（剖面 / 3D 用）：空白 = 用 AFM 量的（照材料，從連到的樣品讀）、沒有再用圖層表
            fm_t = self._form(host)
            fm_t.pack_configure(side="bottom")
            auto = dict(f)
            auto.pop("thick_nm", None)
            t_auto, src_auto = FM.flake_thick(self, auto)
            fid_ = f["id"]

            def save_t():
                txt = tv_.get().strip()
                v = self.num(txt) if txt else None
                fl = self.flake(fid_)
                if fl is None or (txt and (v is None or v < 0)) or v == fl.get("thick_nm"):
                    return
                self.snapshot("flake 厚度")
                if v is None:
                    fl.pop("thick_nm", None)
                else:
                    fl["thick_nm"] = round(float(v), 3)
                self.changed()
            tv_ = self._field(fm_t, "厚度", "" if f.get("thick_nm") is None else f"{float(f['thick_nm']):g}", 7, save_t, "nm")
            fit_label(tk.Label(host, text=f"厚度空白 = {'AFM 量的' if src_auto == 'AFM' else '圖層表的'} {t_auto:g} nm"
                                          "（剖面、3D 用）", bg=T.CARD, fg=T.FAINT, font=T.font(8), anchor="w",
                               justify="left"), 8).pack(side="bottom", fill="x")
            self._flake_thick_var, self._flake_thick_save = tv_, save_t
        fm = self._form(host)
        nv = self._field(fm, "名稱 / 材料", f.get("name", ""), 14)
        rv = tk.StringVar(value=FLAKE_ROLES.get(f.get("role"), FLAKE_ROLES["stack"]))
        ttk.Combobox(host, textvariable=rv, values=list(FLAKE_ROLES.values()), state="readonly").pack(fill="x", pady=2)
        ly = f.get("layer") or ["", "", ""]
        fit_label(tk.Label(host, text=f"圖層 {ly[0]}/{ly[1]} {ly[2] if len(ly) > 2 else ''}　面積 {abs(geom.area(f['pts'])):.2f} µm²　"
                                      f"{len(f['pts'])} 點", bg=T.CARD, fg=T.MUTED, font=T.font(8), anchor="w",
                           justify="left"), 8).pack(fill="x", pady=(2, 0))         # 窄的欄位自動換行
        c = geom.centroid(f["pts"])
        tk.Label(host, text=f"重心 ({c[0]:.3f}, {c[1]:.3f}) µm", bg=T.CARD, fg=T.MUTED, font=T.font(8), anchor="w").pack(fill="x")
        # v0.39：被 contact / 電極蓋住的面積（接觸面積）。v0.45：Boolean 很花時間（選 flake 要 0.25 秒）→ 背景算、記住
        cov_lab = tk.Label(host, text="", bg=T.CARD, fg=T.MUTED, font=T.font(8), anchor="w")
        cov_lab.pack(fill="x")
        self._covered_soon(f, cov_lab)
        tv = self._field(self._form(host), "厚度", "" if f.get("thickness") is None else f"{f['thickness']:g}", 8,
                         unit="nm（選填）")
        if f.get("role") == "other":                     # v0.26：要不要避開（自動分級，可以手動改）
            from ..layout import obstacles as OB
            g = self.av.info(f) or {}
            lv = g.get("level", "must")
            tk.Label(host, text=f"分級：{OB.LEVELS[lv]}（{g.get('why', '')}）", bg=T.CARD, fg=OB.COLORS[lv],
                     font=T.font(9, "bold"), anchor="w", wraplength=T.px(260), justify="left").pack(fill="x", pady=(4, 0))
            if g.get("thin_why"):                        # v0.27：厚度 / OM 對比（很薄的降一級）
                tk.Label(host, text=f"{g['thin_why']}" + ("：很薄" if g.get("thin") else "：不算薄"), bg=T.CARD,
                         fg=T.MUTED, font=T.font(8), anchor="w").pack(fill="x")
            av_var = tk.StringVar(value=OB.CHOICES[f.get("avoid") if f.get("avoid") in OB.LEVELS else "auto"])
            self.avoid_cb = ttk.Combobox(host, textvariable=av_var, values=list(OB.CHOICES.values()), state="readonly")
            self.avoid_cb.pack(fill="x", pady=2)

            def set_avoid(_e=None):
                ch = next((k for k, t in OB.CHOICES.items() if t == av_var.get()), "auto")
                if self.av.set_manual(f, ch):
                    self.app.root.after_idle(self.fill_props)     # 不要在下拉選單自己的事件裡把它刪掉
            self.avoid_cb.bind("<<ComboboxSelected>>", set_avoid)

        def apply():
            new_name = nv.get().strip() or f.get("name", "flake")
            role = next((k for k, t in FLAKE_ROLES.items() if t == rv.get()), "stack")
            th = _num(tv.get())
            if new_name == f.get("name") and role == f.get("role") and th == f.get("thickness"):
                return
            self.snapshot()
            if role != "other" and (new_name != f.get("name") or f.get("role") == "other"):
                e = self.layers.for_material(new_name)
                f["layer"] = [e["layer"], e["datatype"], e.get("name", "")]
                self._save_layers()
            f["name"], f["role"], f["thickness"] = new_name, role, th
            self._fill_flakes()
            self.changed()
            self.fill_props()
        rb = WrapRow(host, bg=T.CARD, padx=4)
        rb.pack(fill="x", pady=(6, 0))
        rb.add(ttk.Button(rb, text="套用", style=f"{KEY}.Ghost.TButton", command=apply))
        rb.add(ttk.Button(rb, text="簡化頂點", style=f"{KEY}.Small.TButton", command=lambda: self.simplify_flake(f)))
        rb.add(ttk.Button(rb, text="刪除", style=f"{KEY}.Danger.TButton", command=self.delete_selected))
        rb.add(ttk.Button(rb, text="加入 flake 資料庫", style=f"{KEY}.Small.TButton", command=lambda: self.add_to_library(f)))
        FE.group_buttons(self, rb, [("flake", f["id"])])          # v0.39：長大 / 縮小、圓角、切開…
        self._hint(host, "拖曳整個 flake 移動、拖白色方塊改頂點。")
        fid = f["id"]

        def cur_pts():
            o = self.flake(fid)
            return None if o is None else o["pts"]

        def set_pts(new):
            o = self.flake(fid)
            if o is None:
                return
            self.snapshot()
            o["pts"] = geom.snap(np.asarray(new, float)).tolist()
            self.changed()
            self.app.root.after_idle(self.fill_props)
        self._vx_ed = FS.vertex_editor(self, host, cur_pts, set_pts, kind="flake", oid=fid)   # v0.37：每個點的座標

    def _covered_soon(self, f, lab):
        """flake 被電極蓋住的面積：算過的（設計沒改）直接寫；沒有就背景算，算好再寫上去。"""
        key = (getattr(self, "_rev", 0), id(self.d), f["id"], len(f["pts"]))
        cache = self.__dict__.setdefault("_cov_cache", {})

        def show(cov):
            try:
                if lab.winfo_exists():
                    if cov:
                        lab.configure(text=f"被電極蓋住 {cov:,.3f} µm²")
                    else:
                        lab.pack_forget()
            except tk.TclError:
                pass
        if key in cache:
            show(cache[key])
            return
        lab.configure(text="被電極蓋住：計算中…")
        fp = [list(p) for p in f["pts"]]
        shapes = [np.asarray(s_.pts, float) for s_ in self.eshapes()[0]]
        app = self.app

        def work():
            try:
                cov = FE.covered_area_of(fp, shapes)
            except Exception:                            # noqa: BLE001
                cov = None
            if len(cache) > 200:
                cache.clear()
            cache[key] = cov
            app.post(("call", lambda: show(cov)))
        app.submit(work)

    def simplify_flake(self, f):
        self.snapshot()
        b = geom.bbox(f["pts"])
        tol = max(b[2] - b[0], b[3] - b[1]) * 0.004
        f["pts"] = geom.snap(geom.simplify(f["pts"], tol)).tolist()
        self.fill_props()
        self.changed()

    def add_to_library(self, f):
        from ..fab import flakelib
        try:
            row = flakelib.add_local(self.app, f, self.d)
        except Exception as e:
            self.app.status(f"加入資料庫失敗：{e}", "error")
            return None
        self.app.status(f"已加入 flake 資料庫：{row['material']} {row['size']}（⚙ 設定 → 蝕刻紀錄 的表單會同步到「Flake 資料庫」分頁）", "ok")
        flakelib.sync_soon(self.app)
        return row

    def _props_lead(self, host, key):
        ld = self.d["leads"][key]
        tk.Label(host, text="引線", bg=T.CARD, fg=self.a["text"], font=T.font(10, "bold"), anchor="w").pack(fill="x")
        pts = np.asarray(ld["pts"], float)
        L = geom.path_length(pts)
        fit_label(tk.Label(host, text=f"接到尖端 {ld.get('tip')}　長 {L:.1f} µm　轉折 {max(0, len(pts) - 2)} 個　"
                                      f"最大轉角 {max(geom.turn_angles(pts) or [0]):.0f}°", bg=T.CARD, fg=T.MUTED,
                           font=T.font(8), anchor="w", justify="left"), 8).pack(fill="x")
        r = tk.Frame(host, bg=T.CARD)
        r.pack(fill="x", pady=(4, 0))
        tk.Label(r, text="接到", bg=T.CARD, font=T.font(9), anchor="w").pack(side="left", padx=(0, 6))
        tv = tk.StringVar(value=ld.get("tip") or "")
        cb = ttk.Combobox(r, textvariable=tv, values=[t["id"] for t in self.tips], state="readonly", width=10)
        cb.pack(side="left")

        def set_tip(e=None):
            self.snapshot()
            ld["tip"] = tv.get()
            t = next((t for t in self.tips if t["id"] == ld["tip"]), None)
            if t is not None:
                land = E.landing(t, self.d["landing"]["L"], self.d["landing"]["b"])
                ld["pts"][-1] = [float(v) for v in land[1]]
            self.changed()
        cb.bind("<<ComboboxSelected>>", set_tip)
        rb = WrapRow(host, bg=T.CARD, padx=4)
        rb.pack(fill="x", pady=(6, 0))
        rb.add(ttk.Button(rb, text="↻ 重新繞這條", style=f"{KEY}.Ghost.TButton", command=lambda: self.reroute_one(key)))
        rb.add(ttk.Button(rb, text="＋ 轉折點", style=f"{KEY}.Small.TButton", command=lambda: self.add_lead_vertex(key)))
        rb.add(ttk.Button(rb, text="－ 轉折點", style=f"{KEY}.Small.TButton", command=lambda: self.remove_lead_vertex(key)))
        rb.add(ttk.Button(rb, text="刪除路線", style=f"{KEY}.Danger.TButton", command=self.delete_selected))
        self._hint(host, "拖白色方塊移動轉折點；拖整條平移中間的點（頭尾接著 contact 和 U 形不動）。")

    def add_lead_vertex(self, key):
        ld = self.d["leads"][key]
        pts = ld["pts"]
        if len(pts) < 2:
            return
        seg = np.diff(np.asarray(pts, float), axis=0)
        i = int(np.argmax(np.linalg.norm(seg, axis=1)))
        self.snapshot()
        mid = ((pts[i][0] + pts[i + 1][0]) / 2, (pts[i][1] + pts[i + 1][1]) / 2)
        pts.insert(i + 1, [round(mid[0], 3), round(mid[1], 3)])
        self.changed()
        self.fill_props()

    def remove_lead_vertex(self, key):
        ld = self.d["leads"][key]
        if len(ld["pts"]) <= 2:
            return
        self.snapshot()
        turns = geom.turn_angles(ld["pts"])
        i = 1 + int(np.argmin(turns)) if turns else 1
        ld["pts"].pop(min(i, len(ld["pts"]) - 2))
        self.changed()
        self.fill_props()

    def _props_free(self, host, gid):
        g = next((g for g in self.d["free"] if g["id"] == gid), None)
        if g is None:
            return
        ctx = {"gid": gid}                                 # v0.46：換選同樣子的形狀時只改這裡（欄位不重建）
        rect = g.get("kind") == "rect" or (g.get("kind") is None and FS.is_rect(g["pts"]))
        is_path = bool(g.get("path"))
        from .widgets import prop_card                     # v0.40：分成三張小卡片：這個形狀 / 座標 / 編輯
        outer = host
        host = prop_card(outer, ("路徑" if is_path else "矩形" if rect else "多邊形") + "（自己畫的）", pad=6)
        # v0.37：可以放在任何一層（電極層先列）
        ch = FS.layer_choices(self, electrode_first=True)
        names = [c[0] for c in ch]
        cur = next((lab for lab, ly in ch if ly[:2] == [int(g["layer"][0]), int(g["layer"][1])]),
                   f"{g['layer'][0]}/{g['layer'][1]}")
        lv = tk.StringVar(value=cur)
        self._keep = [lv]
        lr = tk.Frame(host, bg=T.CARD)
        lr.pack(fill="x")
        tk.Label(lr, text="圖層", bg=T.CARD, fg=T.TEXT, font=T.font(9)).pack(side="left", padx=(0, 6))
        cb = ttk.Combobox(lr, textvariable=lv, values=names, state="readonly")
        cb.pack(side="left", fill="x", expand=True)

        def set_layer(e=None):
            i = cb.current()
            o = next((x for x in self.d["free"] if x["id"] == ctx["gid"]), None)
            if i < 0 or o is None:
                return
            self.snapshot()
            o["layer"] = list(ch[i][1])
            self.changed()
        cb.bind("<<ComboboxSelected>>", set_layer)

        def info_text(o):
            b_ = geom.bbox(o["pts"])
            return (f"{len(o['pts'])} 點　範圍 {b_[2] - b_[0]:,.3f} × {b_[3] - b_[1]:,.3f} µm　"
                    f"面積 {abs(geom.area(o['pts'])):,.3f} µm²")
        info_lab = fit_label(tk.Label(host, text=info_text(g), bg=T.CARD, fg=T.MUTED, font=T.mono(8), anchor="w",
                                      justify="left"), 8)
        info_lab.pack(fill="x", pady=(2, 0))
        self._param_vars = None
        pm = FS.param_sync(g, self.var_values()) if not is_path else None
        if pm is not None:                                 # v0.41：用參數做的形狀：改半徑 / 寬高就重新產生
            self._props_param(outer, gid, pm)

        host = prop_card(outer, "座標", pad=6)

        def cur_pts():
            o = next((x for x in self.d["free"] if x["id"] == ctx["gid"]), None)
            return None if o is None else o["pts"]

        def set_pts(new, keep_rect=False):
            o = next((x for x in self.d["free"] if x["id"] == ctx["gid"]), None)
            if o is None:
                return
            self.snapshot()
            o["pts"] = geom.snap(np.asarray(new, float)).tolist()
            if keep_rect or FS.is_rect(o["pts"]):
                o["kind"] = "rect" if FS.is_rect(o["pts"]) else "poly"
            else:
                o["kind"] = "poly"
            self.changed()
            self.app.root.after_idle(self.fill_props)      # 不要在輸入框自己的事件裡把它刪掉
        if is_path:                                   # v0.37：路徑 = 中心線 + 寬度（像 KLayout 的 Path）
            def cur_cl():
                o = next((x for x in self.d["free"] if x["id"] == gid), None)
                return o["path"]["pts"] if o and o.get("path") else None

            def set_path(cl=None, w=None, ends=None, ext=None, w2="keep", r="keep"):
                o = next((x for x in self.d["free"] if x["id"] == gid), None)
                if o is None or not o.get("path"):
                    return
                cl = cl if cl is not None else o["path"]["pts"]
                w = float(o["path"]["w"]) if w is None else float(w)
                ends = ends or o["path"].get("ends", "flat")       # v0.41：端點（平頭 / 方頭 / 圓頭 / 延伸）
                ext = ext if ext is not None else o["path"].get("ext")
                new = {k: v for k, v in o["path"].items() if k in ("curve", "w2", "r")}   # v0.43：錐形、圓角、曲線留著
                new.update({"pts": [[round(float(q[0]), 4), round(float(q[1]), 4)] for q in cl], "w": round(w, 4)})
                if ends != "flat":
                    new["ends"] = ends
                if ends == "ext" and ext:
                    new["ext"] = [round(float(ext[0]), 4), round(float(ext[1]), 4)]
                for k, v in (("w2", w2), ("r", r)):
                    if v != "keep":
                        if v:
                            new[k] = round(float(v), 4)
                        else:
                            new.pop(k, None)
                poly = O.path_shape(new)
                if len(poly) < 3:
                    return
                self.snapshot()
                o["path"] = new
                o["pts"] = geom.snap(poly).tolist()
                self.changed()
                self.app.root.after_idle(self.fill_props)
            hold = {}

            def set_w():
                w = _num(hold["v"].get())
                if w and w > 0 and abs(w - float(g["path"]["w"])) > 1e-9:
                    set_path(w=w)
            hold["v"] = self._field(self._form(host), "路徑寬", f"{float(g['path']['w']):g}", 8, set_w, "µm")
            self._path_w = hold["v"]
            self._path_set_w = set_w
            from ..layout import offset as _O                 # v0.41：端點
            er = tk.Frame(host, bg=T.CARD)
            er.pack(fill="x", pady=(2, 0))
            tk.Label(er, text="端點", bg=T.CARD, fg=T.TEXT, font=T.font(9)).pack(side="left", padx=(0, 6))
            ev = tk.StringVar(value=_O.PATH_ENDS.get(g["path"].get("ends", "flat"), _O.PATH_ENDS["flat"]))
            ecb = ttk.Combobox(er, textvariable=ev, values=list(_O.PATH_ENDS.values()), state="readonly", width=16)
            ecb.pack(side="left", fill="x", expand=True)
            self._path_ends_cb = ecb
            ex0 = g["path"].get("ext") or [0, 0]
            fm2 = self._form(host)
            xb = self._field(fm2, "起點延伸", f"{float(ex0[0]):g}", 7, lambda: self._path_set_ends(), "µm")
            xe = self._field(fm2, "終點延伸", f"{float(ex0[1]):g}", 7, lambda: self._path_set_ends(), "µm")

            def set_ends(e=None):
                k = next((k for k, v in _O.PATH_ENDS.items() if v == ev.get()), "flat")
                ext = (_num(xb.get()) or 0.0, _num(xe.get()) or 0.0) if k == "ext" else None
                o = next((x for x in self.d["free"] if x["id"] == gid), None)
                if o is None or not o.get("path"):
                    return
                old = (o["path"].get("ends", "flat"), tuple(o["path"].get("ext") or ()) if k == "ext" else None)
                if old == (k, tuple(round(v, 4) for v in ext) if ext else None):
                    return                                     # 沒有變：不要多一步復原
                set_path(ends=k, ext=ext)
            ecb.bind("<<ComboboxSelected>>", set_ends)
            self._path_set_ends = set_ends
            # v0.43：錐形（終點寬）、轉角圓角、延伸 / 修剪到邊
            fm3 = self._form(host)
            w2v = self._field(fm3, "終點寬（錐形）", "" if g["path"].get("w2") is None else f"{float(g['path']['w2']):g}", 7,
                              lambda: set_path(w2=self.num(w2v.get()) if w2v.get().strip() else None)
                              if (self.num(w2v.get()) if w2v.get().strip() else None) != g["path"].get("w2") else None,
                              "µm")
            rv_ = self._field(fm3, "轉角圓角", f"{float(g['path'].get('r') or 0):g}", 7,
                              lambda: set_path(r=self.num(rv_.get(), 0.0) or None)
                              if (self.num(rv_.get(), 0.0) or None) != g["path"].get("r") else None, "µm")
            self._hint(host, "終點寬空白 = 整條一樣寬。")          # v0.121：以前寫在欄位右邊，Windows 的字比較寬、會被切掉
            self._path_w2, self._path_r = w2v, rv_
            pr = WrapRow(host, bg=T.CARD, padx=4)
            pr.pack(fill="x", pady=(2, 0))
            pr.add(ttk.Button(pr, text="⇥ 延伸到邊", style=f"{KEY}.Small.TButton",
                              command=lambda: self._extend_report(FM.extend_path(self, gid, "both"))))
            pr.add(ttk.Button(pr, text="✂ 修剪到邊", style=f"{KEY}.Small.TButton",
                              command=lambda: self._extend_report(FM.extend_path(self, gid, "both", trim=True), True)))
            self._vx_ed = FS.vertex_editor(self, host, cur_cl, lambda new: set_path(cl=new), kind="path", oid=gid,
                                           title="路徑的轉折點（中心線，µm）", min_n=2)
        else:
            if rect and len(g["pts"]) == 4:
                self._rect_ed = FS.rect_editor(self, host, cur_pts, lambda new: set_pts(new, True))
            else:
                self._rect_ed = None
            self._vx_ed = FS.vertex_editor(self, host, cur_pts, set_pts, kind="free", oid=lambda: ctx["gid"],
                                           as_box=rect and len(g["pts"]) == 4)
        host = prop_card(outer, "編輯", pad=6)
        ids_ref = [gid]
        self._flags_row(host, ids_ref)
        self._props_user(host, lambda: ctx["gid"])
        rb = WrapRow(host, bg=T.CARD, padx=4)
        rb.pack(fill="x")
        rb.add(ttk.Button(rb, text="刪除", style=f"{KEY}.Danger.TButton", command=self.delete_selected))
        rb.add(ttk.Button(rb, text="↦ 移動距離…", style=f"{KEY}.Small.TButton", command=lambda: self.gs.start_move_by()))
        rb.add(ttk.Button(rb, text="⟲ 旋轉…", style=f"{KEY}.Small.TButton", command=lambda: self.gs.start_rotate()))
        rb.add(ttk.Button(rb, text="⊞ 複製成陣列…", style=f"{KEY}.Small.TButton", command=lambda: self.gs.start_array()))
        FE.group_buttons(self, rb, [("free", gid)])              # v0.39：長大 / 縮小、圓角、放大縮小、切開、拆開、轉成路徑
        if g.get("cell_src") and FX.cell_by_id(self, g["cell_src"].get("cell")) is not None:     # v0.38：編輯區塊中
            rb.add(ttk.Button(rb, text="✓ 存回區塊", style=f"{KEY}.Accent.TButton", command=lambda: FX.save_back(self)))
        else:
            rb.add(ttk.Button(rb, text="▣ 存成區塊", style=f"{KEY}.Small.TButton", command=lambda: FX.make_cell(self)))
        self._hint(outer, "每個點的 x, y 都可以打數字（Enter 套用）；在畫布上也可以拖白色方塊。"
                          "Shift 加選同一層的其他形狀 → 合併 / 相減 / 取交集。")
        if is_path or pm is not None or g.get("cell_src"):
            return

        def retarget(sel):
            """v0.46：換選另一個同樣子的形狀：欄位留著，只換數字（以前整欄重建，Windows 要 100 ms）。"""
            g2 = next((x for x in self.d["free"] if x["id"] == sel[1]), None)
            if g2 is None or not info_lab.winfo_exists():
                return False
            ctx["gid"] = ids_ref[0] = sel[1]
            lab2 = next((lab for lab, ly in ch if ly[:2] == [int(g2["layer"][0]), int(g2["layer"][1])]),
                        f"{g2['layer'][0]}/{g2['layer'][1]}")
            lv.set(lab2)
            info_lab.configure(text=info_text(g2))
            red = getattr(self, "_rect_ed", None)
            if red is not None and len(g2["pts"]) == 4:
                cx, cy, w, h, ang = FS.rect_params(g2["pts"])
                for k_, val in (("cx", cx), ("cy", cy), ("w", w), ("h", h), ("ang", ang)):
                    red["vars"][k_].set(f"{val:.3f}" if k_ != "ang" else (f"{val:.3f}".rstrip("0").rstrip(".") or "0"))
            vx = getattr(self, "_vx_ed", None)
            if vx is not None:
                vx["sync"](g2["pts"])                       # v0.57：每個點 + 左下 / 右上一起換
            pv = getattr(self, "_props_user_var", None)
            if pv is not None:
                pv.set("；".join(f"{k_}={v_}" for k_, v_ in (g2.get("props") or {}).items()))
            self._vx_hl = None
            return True
        self._retarget_fn = retarget
        self._props_sig_shown = self._props_sig()

    # ================================================================== 全部更新
    def _map_provider(self):
        """Raman 頁「底圖：OM 照片」要用的對位資料（主執行緒整理好，背景計算只讀）。"""
        try:
            from .flake_raman_ui import refresh_provider
            refresh_provider(self)
        except Exception as e:                            # 不能讓這個擋住編輯
            self.app.log(f"[Flake] Raman 疊圖資料：{e}")

    def raman_overlay(self):
        from .flake_raman_ui import RamanOverlayDialog
        dlg = getattr(self, "_map_dlg", None)
        if dlg is not None and dlg.winfo_exists():
            dlg.lift()
            dlg.fill()
            return dlg
        if not self.show["photo"]:
            self.show["photo"] = True
            self.vis_vars["photo"].set(True)
            self._sync_photos()
        self._map_dlg = RamanOverlayDialog(self)
        self.canvas.redraw_soon()
        return self._map_dlg

    def refresh_all(self, keep_view=False):
        self._rev = getattr(self, "_rev", 0) + 1          # v0.44：形狀快取一定重算（換設計、復原、載入）
        self._dragset = None
        self.d.setdefault("raman_maps", [])
        for k in ("texts", "cells", "insts", "rulers", "views"):     # v0.38
            self.d.setdefault(k, [])
        self._map_provider()
        self._fill_layout()
        self._fill_photos()
        self._fill_points()
        self._sync_photos()
        self._fill_flakes()
        for k, v in self.taper_vars.items():
            v.set(f"{self.d['taper'][k]:g}")
        for k, v in self.land_vars.items():
            v.set(f"{self.d['landing'][k]:g}")
        self._update_tips()
        self.fill_props()
        self._update_name()
        self._paint_steps()
        self.canvas.redraw_soon()
