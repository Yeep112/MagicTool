"""「存圖」小視窗（v0.28；v0.29 起 AFM 頁、樣品頁也用）：先看存出來的樣子，確認標題和大小再存。

左邊：這種圖可以選的（例如 要存的、範圍）、標題（顯示 / 改字）、大小、格式。
右邊：預覽縮圖 = 用存圖一模一樣的設定（dpi、裁邊、期刊尺寸）畫一張小的；下面寫存出來是幾 × 幾 pixel（期刊尺寸也寫 mm）。
v0.30：每一頁記住上次存圖的選擇（app.state["save_dlg"][頁]：要存的、範圍、格式…；樣品頁也記標題開關），
下次打開直接是那個設定；「↺ 回到預設」清掉。
v0.31：「存到」：資料夾（最近存過的，預設 = 這一頁上次存的地方）、檔名（可以改；下拉 = 這一頁最近用的檔名）；
「⇩ 直接存」不開存檔視窗、存到那裡（同名就加 _2、_3，不會蓋掉）；最近存過的記在 app.state["save_recent"]（最多 30 筆）。
v0.32：AFM 頁「一次存整批」：同資料夾的其他檔案用這次的設定（要存的、範圍、格式、存到的資料夾）一個一個打開、存圖
（各自用自己的線和框；檔名把現在這個檔名換成各自的）；每一步之間讓畫面喘口氣，可以停；做完回到原本的檔案。
provider 可以有 mem_key（記住的選擇、最近的檔名用這個名字分開；例如 3D 剖面圖和 AFM 頁的圖）。
v0.33：整批也能用在 PPMS / SQUID / Raman（MeasProvider.batch：選一個檔案 → 等畫完 → 存；做完選回原本的檔案）；
整批做完可以順便做「總表」（core/overview.py：縮圖排成一張大圖 PNG、網頁簡報 HTML：總表頁 + 一個檔案一頁，在背景做）。
整批要的 provider 介面：batch_files、current_file、base_of、batch_begin / batch_end、open_one、batch_ready / batch_failed、
render_file、batch_default、batch_info、thumb_png。
v0.34：整批清單可以篩選（空白分開 = 都要有）、全選 / 全不選；總表可以照數值、檔名排序、依樣品編號 / 日期分組；
也存數值總表（CSV：batch_values = AFM 厚度、量測頁結果卡片的數值）；做好的網頁簡報「＋ 加進樣品的網頁簡報」
（fab.html_deck.merge_decks：接在樣品頁做的那份後面，存成新的檔）。
v0.35：篩選可以存成常用的（☆ 存成常用，每一頁分開記）；數值總表只要哪幾欄（關鍵字）、趨勢圖（網頁簡報多一頁、也存 PNG）；
「↻ 重做總表」用新的設定重做總表（不用重存每張圖）；整批做的網頁簡報記在 app.state["batch_decks"]（樣品頁做簡報時可以附上）；
provider 可以有 build_extra(dialog, parent, accent)（自己的控制項，例如 3D 比較圖每一格的視角）。
改了任何一項，0.3 秒後重畫預覽（matplotlib 在主執行緒畫；小圖很快）。

每一種頁面一個「provider」，說明有哪些選項、怎麼畫、怎麼存：
  MeasProvider（PPMS / SQUID / Raman / Etching）：修正後 / 原始 / 對比、只存其中一張、標題和大小直接改右邊的圖
  AfmProvider：處理後 / 原始 / 對比、整張 / 只有影像和色條 / 只有下面的圖
  SampleProvider：剖面 + 俯視 / 只有剖面 / 只有俯視、畫到哪一步、中文 / English、標題、大小（簡報 / 期刊）
"""
from __future__ import annotations

import io
import os
import time
import tkinter as tk
from tkinter import filedialog, ttk

import numpy as np

from . import filehints as FH
from . import theme as T
from .widgets import Paned, ScrollFrame, WrapRow, fit_label, fit_window

FORMATS = ("png", "jpg", "pdf", "svg")
SCOPE = "只有這張圖"
MAX_RECENT = 30
BAD_CHARS = '<>:"/\\|?*'


def clean_name(name):
    """檔名裡 Windows 不能用的字換成 _，前後空白、句點、打進去的副檔名（.png…）去掉；空的回傳 ""。"""
    t = "".join("_" if (ch in BAD_CHARS or ord(ch) < 32) else ch for ch in str(name)).strip()
    low = t.lower()
    for ext in (".png", ".jpg", ".jpeg", ".pdf", ".svg"):
        if low.endswith(ext):
            t = t[:-len(ext)]
            break
    return t.strip().strip(".")


def unique_path(folder, stem, ext):
    """folder/stem.ext 已經有了就加 _2、_3…（直接存不會蓋掉舊的圖）。"""
    p = os.path.join(folder, f"{stem}.{ext}")
    k = 2
    while os.path.exists(p):
        p = os.path.join(folder, f"{stem}_{k}.{ext}")
        k += 1
    return p


def batch_stem(tpl, cur_base, base, default_name):
    """整批存圖的檔名：檔名裡有現在這個檔名（cur_base）就換成那個檔案的（base）；沒有的話用那個檔案的預設檔名。"""
    if cur_base and cur_base in tpl:
        return clean_name(tpl.replace(cur_base, base)) or base
    return clean_name(default_name) or base


def recent_list(state):
    lst = state.get("save_recent") if isinstance(state, dict) else None
    return [e for e in (lst or []) if isinstance(e, dict) and isinstance(e.get("path"), str)]


def add_recent(state, path, key):
    """最近存過的圖：新的放最前面、同一個檔案只留一筆、最多 MAX_RECENT 筆。"""
    p = os.path.abspath(path)
    lst = [e for e in recent_list(state) if os.path.normcase(os.path.abspath(e["path"])) != os.path.normcase(p)]
    state["save_recent"] = [{"path": p, "key": key}] + lst[:MAX_RECENT - 1]
    return state["save_recent"]


def recent_dirs(state, key=None, exists=os.path.isdir, n=8):
    """最近存過的資料夾（新的在前、不重複、還在的）；key 有給就把這一頁的排前面。"""
    lst = recent_list(state)
    if key is not None:
        lst = [e for e in lst if e.get("key") == key] + [e for e in lst if e.get("key") != key]
    out, seen = [], set()
    for e in lst:
        d = os.path.dirname(e["path"])
        k = os.path.normcase(d)
        if d and k not in seen and exists(d):
            seen.add(k)
            out.append(d)
        if len(out) >= n:
            break
    return out


def recent_names(state, key, n=8):
    """這一頁最近用過的檔名（不含副檔名，新的在前、不重複）。"""
    out = []
    for e in recent_list(state):
        if e.get("key") != key:
            continue
        stem = os.path.splitext(os.path.basename(e["path"]))[0]
        if stem not in out:
            out.append(stem)
        if len(out) >= n:
            break
    return out


def _px(w_in, h_in, dpi):
    """matplotlib 存出來的 pixel（寬 × dpi 無條件捨去；4.1 × 170 = 696.99999… 要算 697）。"""
    return int(float(w_in) * dpi + 1e-6), int(float(h_in) * dpi + 1e-6)


# ============================================================================================ 各頁的 provider
class MeasProvider:
    """量測頁（PPMS / SQUID / Raman / Etching）：右邊的 matplotlib 圖。"""
    formats = FORMATS
    remember = ("view",)                          # 「只存第幾張」每個分析不一樣：不記
    remember_title = False                        # 標題是圖的設定（◐ 圖標題與樣式），本來就會留著

    def __init__(self, page):
        from ..core import rawview as RV
        from .fig_tools import panel_axes
        from .figure_panel import SIZE_MODES
        self.page = page
        self.key = page.key
        a = page.last["analysis"]
        self.has_views = RV.has(a)
        self.panels = [name for _, name in panel_axes(page.right.fig)]
        self.sizes = list(SIZE_MODES)
        self.size_default = page.right.size_var.get()
        text, _ = page.title_effective()
        self.has_title = True
        self.title_on, self.title_default = bool(text), text or page.current.name
        self.groups = []
        if self.has_views:
            self.groups.append(("要存的", "view", [(v, RV.SAVE_LABELS[v].replace("存", "", 1)) for v in RV.VIEWS],
                                page._view_now))
        if len(self.panels) >= 2:
            self.groups.append(("範圍", "panel", [("all", "整張圖")] +
                                [(str(k), f"只存 {k + 1}. {n[:30]}") for k, n in enumerate(self.panels)], "all"))
        fmt = str(page.app.settings.get("fig_format", "png")).lower()
        self.fmt_default = fmt if fmt in FORMATS else "png"

    @staticmethod
    def _vp(o):
        return o.get("view") if "view" in o else None, (None if o.get("panel", "all") == "all" else int(o["panel"]))

    def set_title(self, show, text):
        pg = self.page
        if show:
            pg.title_set(SCOPE, text.strip() or pg.current.name)
        else:
            pg.title_remove(SCOPE)
        try:
            pg.right.title_scope.set(SCOPE)
        except (AttributeError, tk.TclError):
            pass
        pg.right.sync_title()
        pg.right.restyle()

    def shown_title(self, show, text):
        return self.page.figure_title() if show else ""

    def set_size(self, mode):
        r = self.page.right
        if r.size_var.get() != mode:
            r.size_var.set(mode)
            r._style_changed()
        return 350

    def set_lang(self, name):
        """圖上的字 中文 / English：和「◐ 圖標題與樣式」同一個設定（每一頁共用）。"""
        if self.page.app.view.get("fig_lang") != name:
            self.page.app.view["fig_lang"] = name
            self.page.app.on_view_change()

    def size_text(self, mode):
        from .figure_panel import JOURNAL
        mm = JOURNAL.get(mode)
        kw = self.page.save_kw()
        if mm:
            return f"期刊尺寸：{mm[0]:g} × {mm[1]:g} mm、{kw['dpi']} dpi，不裁邊（放進論文不用再縮放，字的 pt 就是印出來的大小）"
        return f"{kw['dpi']} dpi、四周空白自動裁掉（「固定大小」的寬高在「◐ 圖標題與樣式」改；dpi 在 ⚙ 設定）"

    def mm(self, mode):
        from .figure_panel import JOURNAL
        return JOURNAL.get(mode)

    def ready(self):
        return self.page.last is not None

    def render(self, o, fp, fit):
        """用存圖的設定畫進 fp（預覽：fit(寬, 高 英寸) 給的小 dpi）→ (預覽 dpi, 存檔時的 dpi, 存出來的 pixel 或 None)。"""
        view, panel = self._vp(o)
        with self.page.figure_as(view, panel) as (fig, kw):
            w_in, h_in = fig.get_size_inches()             # 在 figure_as 裡量：期刊尺寸會先把圖改成那個大小
            dpi = fit(w_in, h_in)
            crop = "bbox_inches" in kw
            fig.savefig(fp, format="png", dpi=dpi, **({"bbox_inches": kw["bbox_inches"]} if crop else {}))
            return dpi, kw["dpi"], None if crop else _px(w_in, h_in, kw["dpi"])

    def default_name(self, o):
        view, panel = self._vp(o)
        return self.page.default_fig_name(view, panel)

    def out_dir(self):
        d = self.page._out_dir()
        d.mkdir(parents=True, exist_ok=True)
        return str(d)

    def save(self, o, path):
        view, panel = self._vp(o)
        return self.page._save_figure(view, path, panel)

    # ---- 一次存整批（v0.33）：同資料夾的其他量測檔，同一個分析、同樣的參數
    @property
    def batch(self):
        return getattr(getattr(self.page, "inst", None), "source", "") == "files"

    def batch_files(self):
        tree = self.page.data.tree
        out = []
        for iid in tree.get_children():
            try:
                name = tree.set(iid, "name") or os.path.basename(iid)
            except tk.TclError:
                name = os.path.basename(iid)
            out.append((iid, name))
        return out

    def current_file(self):
        sel = self.page.data.selected_paths()
        return sel[0] if len(sel) == 1 else None

    def base_of(self, path):
        return os.path.splitext(os.path.basename(path))[0]

    def batch_begin(self):
        return tuple(self.page.data.selected_paths())

    def batch_end(self, token):
        tree = self.page.data.tree
        keep = [p for p in token if tree.exists(p)]
        if keep:
            tree.selection_set(keep)
            tree.see(keep[0])
        self.page.schedule_plot(10)

    def open_one(self, path):
        """選這一個檔案、重畫（畫圖在背景：batch_ready 之後才存）。"""
        tree = self.page.data.tree
        if not tree.exists(path):
            return False
        self._target = path
        tree.selection_set([path])
        tree.see(path)
        self.page.schedule_plot(10)              # 選取的事件來了會再排一次（200 ms），只會畫一次
        return True

    def _settled(self):
        pg = self.page
        return pg.busy is None and pg._plot_job is None

    def batch_ready(self):
        last = self.page.last
        return self._settled() and last is not None and [it.path for it in last["items"]] == [self._target]

    def batch_failed(self):
        return "畫不出來" if (self._settled() and self.page.last is None) else ""

    def render_file(self, o, path, fmt):
        view, panel = self._vp(o)
        out = self.page._save_figure(view, path, panel)
        if not out:
            raise RuntimeError("存不了")
        return out

    def batch_default(self, o, path):
        d = clean_name(self.default_name(o))
        base = self.base_of(path)
        return d if base in d else f"{base}_{d}"

    def batch_info(self):
        res = (self.page.last or {}).get("result")
        card = getattr(res, "card", None) or []
        if card and len(card[0]) >= 2:
            return f"{card[0][0]} {card[0][1]}"[:48]
        for ln in str(getattr(res, "text", "") or "").splitlines():
            ln = ln.strip()
            if ln:
                return ln[:48]
        return ""

    def batch_values(self):
        """這個檔案的數值（數值總表 CSV、排序用）：結果的大字卡片；沒有卡片就用 summary 裡的數字。"""
        from ..core import overview as OV
        res = (self.page.last or {}).get("result")
        vals = OV.card_values(getattr(res, "card", None))
        return vals or OV.flat_values(getattr(res, "summary", None) or {})

    def batch_meta(self, path):
        from ..core import overview as OV
        return OV.guess_meta(path)

    def thumb_png(self, o):
        buf = io.BytesIO()
        self.render(o, buf, lambda w, h: 100.0)
        return buf.getvalue()


class AfmProvider:
    """AFM 頁：影像 + 下面的 profile / 直方圖；對比 = 原始和處理後左右並排。"""
    formats = ("png", "pdf", "svg")
    batch = True                                  # 可以一次存同資料夾的其他檔案
    remember = ("view", "part")
    remember_title = False
    has_title = False
    sizes = None
    DPI = 200

    def __init__(self, page):
        from ..core import rawview as RV
        self.page = page
        self.key = "AFM"
        self.has_views, self.panels = True, ["影像", "下面的圖"]
        cur = RV.RAW if page.showing_raw() else RV.CORRECTED
        self.groups = [("要存的", "view", [(RV.CORRECTED, "處理後的圖（整平後）"), (RV.RAW, "原始的圖（整平前）"),
                                         (RV.BOTH, "對比（原始和處理後左右並排）")], cur),
                       ("範圍", "part", [("all", "整張"), ("image", "只有影像和色條"),
                                       ("bottom", "只有下面的圖（profile / 直方圖）")], "all")]
        self.fmt_default = "png"

    def ready(self):
        return self.page.img is not None and self.page.z is not None

    def render(self, o, fp, fit):
        from ..core import rawview as RV
        part = None if o.get("part", "all") == "all" else o["part"]
        w_in, h_in = (10.0, 4.4) if o.get("view") == RV.BOTH else self.page.fig.get_size_inches()
        dpi = fit(w_in, h_in)
        self.page.render_png(fp, o.get("view"), part, dpi=dpi, fmt="png")
        return dpi, self.DPI, (_px(w_in, h_in, self.DPI) if part is None else None)

    def mm(self, mode):
        return None

    def default_name(self, o):
        from ..core import rawview as RV
        tail = {"image": "_影像", "bottom": "_profile"}.get(o.get("part"), "")
        return f"{self.page._base()}_分析{RV.suffix(o.get('view'))}{tail}"

    def out_dir(self):
        return self.page._out_dir()

    def save(self, o, path):
        return self.page.export_png(path=path, view=o.get("view"), part=None if o.get("part", "all") == "all" else o["part"])

    # ---- 一次存整批（v0.32）
    def batch_files(self):
        """同資料夾、清單上看得到的檔案（照清單的順序）→ [(路徑, 檔名)]。"""
        pg = self.page
        try:
            shown = list(pg.tree.get_children())
        except (AttributeError, tk.TclError):
            shown = []
        known = {f["path"]: f["name"] for f in pg.files or []}
        return [(p, known[p]) for p in shown if p in known]

    def current_file(self):
        return self.page.img.path if self.page.img is not None else None

    def base_of(self, path):
        return os.path.splitext(os.path.basename(path))[0]

    def open_one(self, path):
        return self.page.open_file(path) is not None

    def batch_begin(self):
        return self.current_file()

    def batch_end(self, token):
        if token and self.current_file() != token:
            self.open_one(token)                 # 回到原本的檔案

    def batch_ready(self):
        return True

    def batch_failed(self):
        return ""

    def render_file(self, o, path, fmt, dpi=None):
        part = None if o.get("part", "all") == "all" else o["part"]
        self.page.render_png(path, o.get("view"), part, fmt=fmt, **({"dpi": dpi} if dpi else {}))
        return path

    def batch_default(self, o, path):
        return self.default_name(o)

    def batch_info(self):
        try:
            t, how = self.page.thickness()
        except Exception:                                 # noqa: BLE001
            return ""
        return f"{abs(t):.2f} {self.page.img.unit}" if t is not None and np.isfinite(t) else ""

    def batch_values(self):
        from ..afm.extras import layers
        try:
            t, err, how = self.page._result_info()
        except Exception:                                 # noqa: BLE001
            return {}
        u = self.page.img.unit
        if t is None or not np.isfinite(t):
            return {"方法": how or ""}
        out = {f"厚度 ({u})": abs(float(t))}
        if err is not None and np.isfinite(err):
            out[f"± ({u})"] = float(err)
        if u == "nm":
            out["層數 hBN"] = float(layers(abs(t), "hBN") or 0)
        out["方法"] = how or ""
        return out

    def batch_meta(self, path):
        from ..afm import io as AIO
        n = AIO.parse_name(path)
        return {"sample": n.get("sample") or "", "date": n.get("date") or ""}

    def thumb_png(self, o):
        buf = io.BytesIO()
        self.render_file(o, buf, "png", dpi=100)
        return buf.getvalue()


SAMPLE_SIZES = {"簡報 16:9（9 × 5.4 in）": (9.0, 5.4), "寬版（12 × 5 in）": (12.0, 5.0), "正方形（6 × 6 in）": (6.0, 6.0),
                "期刊單欄 89 mm": (89.0 / 25.4, 66.0 / 25.4), "期刊雙欄 183 mm": (183.0 / 25.4, 100.0 / 25.4)}
SAMPLE_MM = {"期刊單欄 89 mm": (89.0, 66.0), "期刊雙欄 183 mm": (183.0, 100.0)}


class SampleProvider:
    """樣品頁的示意圖（剖面 / 俯視）。"""
    formats = ("png", "pdf", "svg")
    remember = ("what", "upto", "lang")
    remember_title = True                         # 記「顯示標題」開不開（字每顆樣品不一樣，不記）
    has_title = True

    def __init__(self, page):
        self.page = page
        self.key = "Samples"
        self.has_views, self.panels = False, []
        from ..fab import steps as K
        rec = page.record() or {}
        steps = rec.get("steps") or []
        cur = page.vis_step
        name = ""
        if cur is not None and 0 <= cur < len(steps):
            try:
                name = K.step_name(steps[cur])
            except Exception:                               # noqa: BLE001  （舊紀錄的步驟沒有 kind）
                name = f"第 {cur + 1} 步"
        self.groups = [("要存的", "what", [("both", "剖面 + 俯視"), ("section", "只有剖面"), ("top", "只有俯視")], "both"),
                       ("畫到", "upto", [("cur", f"目前這一步（{name}）" if name else "目前這一步"), ("all", "全部做完")],
                        "cur"),
                       ("語言", "lang", [("zh", "中文"), ("en", "English")], "zh")]
        self.sizes = list(SAMPLE_SIZES)
        vs = page.st.get("save_size")
        self.size_default = vs if vs in SAMPLE_SIZES else self.sizes[0]
        self.title_on = False
        self.title_default = page.sample["label"] + (f"　{name}" if name else "")
        self.fmt_default = "png"
        self._title = (False, self.title_default)
        self._size = self.size_default

    def set_title(self, show, text):
        self._title = (bool(show), text)

    def shown_title(self, show, text):
        return text.strip() if show else ""

    def set_size(self, mode):
        self._size = mode
        self.page.st["save_size"] = mode
        return 50

    def save_dpi(self):
        base = int(self.page.app.settings.get("dpi", 200))
        return max(600, base) if self._size in SAMPLE_MM else max(200, base)

    def size_text(self, mode):
        mm = SAMPLE_MM.get(mode)
        if mm:
            return f"期刊尺寸：{mm[0]:g} × {mm[1]:g} mm、{max(600, int(self.page.app.settings.get('dpi', 200)))} dpi"
        w, h = SAMPLE_SIZES[mode]
        return f"{w:g} × {h:g} 英寸、{max(200, int(self.page.app.settings.get('dpi', 200)))} dpi（簡報、報告用）"

    def mm(self, mode):
        return SAMPLE_MM.get(mode)

    def _args(self, o):
        pg = self.page
        upto = pg.vis_step if o.get("upto", "cur") == "cur" else None
        show, text = self._title
        return dict(rec=pg.record(), outlines=pg.outlines(pg.sample), upto=upto, lang=o.get("lang", "zh"),
                    what=o.get("what", "both"), size=SAMPLE_SIZES[self._size], title=text.strip() if show else None)

    def ready(self):
        return bool(self.page.sample) and bool(self.page.record())

    def render(self, o, fp, fit):
        from ..fab import visual as V
        a = self._args(o)
        dpi = fit(*a["size"])
        V.render_png(fp, a["rec"], a["outlines"], a["upto"], a["lang"], a["what"], a["size"], dpi, title=a["title"],
                     fmt="png")
        return dpi, self.save_dpi(), _px(*a["size"], self.save_dpi())

    def default_name(self, o):
        from ..fab import records as R
        tail = {"section": "_剖面", "top": "_俯視"}.get(o.get("what"), "")
        return f"{R.safe_name(self.page.sample['label'])}_示意圖{tail}"

    def out_dir(self):
        d = self.page.sample.get("dir")
        return d if d and os.path.isdir(d) else os.path.expanduser("~")

    def save(self, o, path):
        from ..fab import visual as V
        a = self._args(o)
        fmt = os.path.splitext(path)[1].lstrip(".").lower() or "png"
        V.render_png(path, a["rec"], a["outlines"], a["upto"], a["lang"], a["what"], a["size"], self.save_dpi(),
                     title=a["title"], fmt=fmt)
        self.page.app.status(f"已存圖：{path}", "ok", open_path=path)
        return path


# ============================================================================================ 小視窗
class PreviewSaveDialog(tk.Toplevel):
    def __init__(self, provider):
        page = provider.page
        super().__init__(page.app.root)
        self._tip_scope = "SaveFigDialog"                # 按鈕說明（guide.TIPS）三種頁面共用
        self.p = provider
        self.page, self.app = page, page.app
        self.key = provider.key
        self.mem_key = getattr(provider, "mem_key", provider.key)   # 記住的選擇、最近的檔名用這個分開
        self.batch = None
        self.title("存圖")
        self.configure(bg=T.CARD)
        self.transient(page.app.root)
        fit_window(self, T.px(980), T.px(620), T.px_min(640), T.px_min(460))
        a = T.accent(self.key)
        self.renders = 0
        self.last_ms = 0.0
        self.out_px = None
        self.prev_img = None
        self._job = None
        self._title_job = None
        self._img = None
        self.has_views = provider.has_views
        self.panels = provider.panels
        self.vars = {}
        self.show_title = tk.BooleanVar(value=bool(getattr(provider, "title_on", False)))
        self.title_var = tk.StringVar(value=getattr(provider, "title_default", ""))
        self.size_var = tk.StringVar(value=getattr(provider, "size_default", ""))
        self.fmt_var = tk.StringVar(value=provider.fmt_default)
        self.pref_var = tk.BooleanVar(value=bool(self.app.state.get("save_preview", True)))
        # ---- 標題列
        from .dialog_head import DialogHead
        DialogHead(self, "⇩ 存圖", self.key, sub="右邊就是存出來的樣子").pack(fill="x", padx=T.px(10), pady=T.px(10))
        # ---- 下面
        bot = tk.Frame(self, bg=T.CARD, padx=12, pady=8)          # v0.121：和別的小視窗一樣白底（以前灰底，左邊的勾選是一塊白的）
        bot.pack(side="bottom", fill="x")
        br = WrapRow(bot, bg=T.CARD, padx=4)
        br.pack(side="right", fill="x", expand=True)            # 給滿寬度才量得準（以前照「一開始的寬度」排，取消被擠到第二行）
        if hasattr(page, "card_info"):                          # v0.121：圖＋重點數字
            self.card_btn = br.add(ttk.Button(br, text="▣ 圖卡…", style=f"{self.key}.Small.TButton", command=self.share_card), side="right")
        self.direct_btn = br.add(ttk.Button(br, text="⇩ 直接存", style=f"{self.key}.Small.TButton",
                                            command=lambda: self.save(direct=True)), side="right")
        self.save_btn = br.add(ttk.Button(br, text="⇩ 存檔…", style=f"{self.key}.Accent.TButton", command=self.save), side="right")
        br.add(ttk.Button(br, text="取消", style="Neutral.Ghost.TButton", command=self.destroy), side="right")
        self.pref_chk = ttk.Checkbutton(bot, text="每次存圖都先看預覽", variable=self.pref_var,
                                        style=f"{self.key}.TCheckbutton", command=self._pref_changed)
        self.pref_chk._tip_text = "取消勾：之後按「存圖」直接選檔名（⚙ 設定 → 資料夾可以再打開）"
        self.pref_chk.pack(side="left", anchor="w")
        # ---- 中間：左邊選項、右邊預覽
        pw = Paned(self, orient="horizontal", bg=T.BORDER)
        pw.pack(fill="both", expand=True)
        left = ScrollFrame(pw, bg=T.CARD)
        right = tk.Frame(pw, bg=T.SUBTLE, padx=12, pady=10)
        pw.add_pane(left, stretch=False, size=T.px(320), minsize=T.px(250))
        pw.add_pane(right, stretch=True, minsize=T.px(300))
        b = left.body
        b.configure(padx=12, pady=8)
        mem = self.memory()
        self.used_memory = False
        rr = WrapRow(b, bg=T.CARD, padx=4)
        rr.pack(fill="x")
        self.mem_lab = rr.add(tk.Label(rr, text="", bg=T.CARD, fg=T.MUTED, font=T.font(8)))
        self.reset_btn = rr.add(ttk.Button(rr, text="↺ 回到預設", style=f"{self.key}.Small.TButton", command=self.reset))
        self.defaults = {}
        for label, key, choices, default in provider.groups:
            self._sec(b, label, a)
            self.defaults[key] = default
            got = mem.get("vars", {}).get(key)
            if key in getattr(provider, "remember", ()) and got in [c[0] for c in choices] and got != default:
                default = got
                self.used_memory = True
            v = tk.StringVar(value=default)
            self.vars[key] = v
            for val, text in choices:
                ttk.Radiobutton(b, text=text, value=val, variable=v, style=f"{self.key}.TRadiobutton",
                                command=self.refresh_soon).pack(anchor="w")
        if hasattr(provider, "build_extra"):
            provider.build_extra(self, b, a)
        if hasattr(provider, "set_lang"):                       # v0.104：論文、投影片要英文圖
            from ..core.figlang import LANGS
            self._sec(b, "圖上的字", a)
            self.lang_var = tk.StringVar(value=self.app.view.get("fig_lang", LANGS[0]))
            lr = WrapRow(b, bg=T.CARD, padx=4)
            lr.pack(fill="x")
            for v in LANGS:
                lr.add(ttk.Radiobutton(lr, text=v, value=v, variable=self.lang_var, style=f"{self.key}.TRadiobutton",
                                       command=lambda: (provider.set_lang(self.lang_var.get()), self.refresh_soon(200))))
        if provider.has_title:
            self._sec(b, "標題", a)
            ttk.Checkbutton(b, text="顯示標題", variable=self.show_title, style=f"{self.key}.TCheckbutton",
                            command=self._title_toggled).pack(anchor="w")
            self.title_entry = ttk.Entry(b, textvariable=self.title_var)
            self.title_entry.pack(fill="x", pady=(2, 0))
            self.title_var.trace_add("write", lambda *x: self._title_typed())
            hint = ("可以用 {日期}、{檔名}、{功能}；只改這張圖的標題（和「◐ 圖標題與樣式」同一個設定）"
                    if isinstance(provider, MeasProvider) else "標題放在圖的最上面（只有存出來的圖有）")
            fit_label(tk.Label(b, text=hint, bg=T.CARD, fg=T.FAINT, font=T.font(8), anchor="w", justify="left",
                               wraplength=T.px(280)), 6).pack(fill="x")
        if provider.sizes:
            self._sec(b, "大小", a)
            self.size_cb = ttk.Combobox(b, textvariable=self.size_var, values=provider.sizes, state="readonly")
            self.size_cb.pack(fill="x")
            self.size_cb.bind("<<ComboboxSelected>>", lambda e: self._size_changed())
            self.size_lab = fit_label(tk.Label(b, text=provider.size_text(self.size_var.get()), bg=T.CARD, fg=T.FAINT,
                                               font=T.font(8), anchor="w", justify="left", wraplength=T.px(280)), 6)
            self.size_lab.pack(fill="x")
        if mem.get("fmt") in provider.formats and mem["fmt"] != self.fmt_var.get():
            self.fmt_var.set(mem["fmt"])
            self.used_memory = True
        if provider.has_title and getattr(provider, "remember_title", False) and "title_on" in mem \
                and bool(mem["title_on"]) != bool(self.show_title.get()):
            self.show_title.set(bool(mem["title_on"]))
            provider.set_title(bool(mem["title_on"]), self.title_var.get())
            self.used_memory = True
        self._mem_text()
        self._sec(b, "格式", a)
        fr = WrapRow(b, bg=T.CARD, padx=4)
        fr.pack(fill="x")
        for f in provider.formats:
            fr.add(ttk.Radiobutton(fr, text=f.upper(), value=f, variable=self.fmt_var, style=f"{self.key}.TRadiobutton"))
        # 存到（v0.31）：最近存過的資料夾、檔名
        self._sec(b, "存到", a)
        dirs = recent_dirs(self.app.state, self.mem_key)
        out0 = str(provider.out_dir())
        if not any(os.path.normcase(d) == os.path.normcase(out0) for d in dirs):
            dirs.append(out0)
        mine = [os.path.dirname(e["path"]) for e in recent_list(self.app.state) if e.get("key") == self.mem_key]
        start = next((d for d in mine if os.path.isdir(d)), out0)
        self.dir_var = tk.StringVar(value=start)
        tk.Label(b, text="資料夾（最近存過的）", bg=T.CARD, fg=T.MUTED, font=T.font(8), anchor="w").pack(fill="x")
        self.dir_cb = ttk.Combobox(b, textvariable=self.dir_var, values=dirs, state="readonly")
        self.dir_cb.pack(fill="x")
        tk.Label(b, text="檔名（下拉 = 最近用的）", bg=T.CARD, fg=T.MUTED, font=T.font(8), anchor="w").pack(fill="x",
                                                                                                    pady=(4, 0))
        self._name_auto = True
        self._setting_name = False
        self.name_var = tk.StringVar(value=provider.default_name(self.opts()))
        self.name_cb = ttk.Combobox(b, textvariable=self.name_var, values=recent_names(self.app.state, self.mem_key))
        self.name_cb.pack(fill="x")
        self.name_var.trace_add("write", lambda *x: self._name_typed())
        fit_label(tk.Label(b, text="「⇩ 直接存」不開存檔視窗，存到這個資料夾、用這個檔名（同名就自動加 _2，不會蓋掉）；"
                                   "「⇩ 存檔…」可以另外選", bg=T.CARD, fg=T.FAINT, font=T.font(8), anchor="w", justify="left",
                           wraplength=T.px(280)), 6).pack(fill="x")
        if getattr(provider, "batch", False):
            self._build_batch(b, a)
        # 預覽
        tk.Label(right, text="存出來的樣子", bg=T.SUBTLE, fg=T.TEXT, font=T.font(10, "bold"), anchor="w").pack(fill="x")
        self.prev_host = tk.Frame(right, bg=T.SUBTLE)
        self.prev_host.pack(fill="both", expand=True, pady=(6, 6))
        self.prev = tk.Label(self.prev_host, bg="#ffffff", bd=0, highlightthickness=1, highlightbackground=T.BORDER, text="畫預覽中…", fg=T.MUTED)
        self.prev.place(relx=0.5, rely=0.5, anchor="center")
        self.info = fit_label(tk.Label(right, text="", bg=T.SUBTLE, fg=T.TEXT, font=T.font(9), anchor="w", justify="left"), 6)
        self.info.pack(fill="x")
        self.prev_host.bind("<Configure>", lambda e: self.refresh_soon(150))
        self.bind("<Destroy>", lambda e: self.stop_batch() if e.widget is self else None, add="+")
        self.after(60, self.refresh)

    def share_card(self):
        """改做圖卡（這個小視窗關掉）。→ 圖卡的視窗"""
        from .share_card import open_card
        page = self.page
        self.destroy()
        return open_card(page)

    # 舊的名字（v0.28 的自我測試、程式用）
    @property
    def view_var(self):
        return self.vars.get("view")

    @property
    def panel_var(self):
        return self.vars.get("panel") or self.vars.get("part")

    def _sec(self, parent, text, a):
        tk.Label(parent, text=text, bg=T.CARD, fg=a["text"], font=T.font(10, "bold"), anchor="w").pack(fill="x", pady=(10, 2))

    def opts(self):
        return {k: v.get() for k, v in self.vars.items()}

    # ------------------------------------------------------------------ 一次存整批（v0.32，AFM 頁）
    def _build_batch(self, b, a):
        self._sec(b, "一次存整批（同資料夾）", a)
        what = "各自用自己的線和框（有存過的話）" if isinstance(self.p, AfmProvider) else "同一個分析、同樣的參數"
        fit_label(tk.Label(b, text=f"用這次的設定（要存的、範圍、格式、存到的資料夾）存下面選的檔案：一個一個打開，{what}；"
                                   "檔名把現在這個檔名換成各自的。Ctrl / Shift 點可以多選。",
                           bg=T.CARD, fg=T.FAINT, font=T.font(8), anchor="w", justify="left", wraplength=T.px(280)),
                  6).pack(fill="x")
        fr = tk.Frame(b, bg=T.CARD)
        fr.pack(fill="x", pady=(2, 0))
        tk.Label(fr, text="篩選", bg=T.CARD, fg=T.TEXT, font=T.font(9)).pack(side="left")
        self.filter_var = tk.StringVar(value="")
        self.filter_entry = ttk.Combobox(fr, textvariable=self.filter_var, values=self.filter_presets())
        self.filter_entry.pack(side="left", fill="x", expand=True, padx=(6, 0))
        self.filter_entry.bind("<<ComboboxSelected>>", lambda e: self._fill_list())
        self.filter_var.trace_add("write", lambda *x: self._filter_soon())
        fpr = WrapRow(b, bg=T.CARD, padx=4)
        fpr.pack(fill="x", pady=(2, 0))
        self.preset_btn = fpr.add(ttk.Button(fpr, text="☆ 存成常用", style=f"{self.key}.Small.TButton",
                                             command=self.toggle_preset))
        fit_label(tk.Label(b, text="例如 height forward、261014、901（空白分開 = 都要有）；清單只列符合的，並選好它們。"
                                   "常用的篩選在下拉裡，點一下就套用",
                           bg=T.CARD, fg=T.FAINT, font=T.font(8), anchor="w", justify="left", wraplength=T.px(280)),
                  6).pack(fill="x")
        lf = tk.Frame(b, bg=T.CARD)
        lf.pack(fill="x", pady=(2, 0))
        self.batch_list = tk.Listbox(lf, height=6, selectmode="extended", exportselection=False, font=T.font(9),
                                     activestyle="none", relief="flat", bd=0, highlightthickness=1, highlightbackground=T.LINE)
        sb = ttk.Scrollbar(lf, orient="vertical", command=self.batch_list.yview)
        self.batch_list.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.batch_list.pack(side="left", fill="x", expand=True)
        self.batch_files = self.p.batch_files()
        self._filter_job = None
        self._fill_list()
        self.batch_list.bind("<<ListboxSelect>>", lambda e: self._batch_text())
        sr = WrapRow(b, bg=T.CARD, padx=4)
        sr.pack(fill="x", pady=(2, 0))
        sr.add(ttk.Button(sr, text="全選", style=f"{self.key}.Small.TButton", command=lambda: self.select_batch(True)))
        sr.add(ttk.Button(sr, text="全不選", style=f"{self.key}.Small.TButton", command=lambda: self.select_batch(False)))
        ov = self.app.state.get("batch_overview") if isinstance(self.app.state.get("batch_overview"), dict) else {}
        self.sheet_var = tk.BooleanVar(value=bool(ov.get("sheet", True)))
        self.deck_var = tk.BooleanVar(value=bool(ov.get("deck", True)))
        self.csv_var = tk.BooleanVar(value=bool(ov.get("csv", True)))
        for text, var in (("也存總表（縮圖大圖）", self.sheet_var), ("也做網頁簡報（HTML）", self.deck_var),
                          ("也存數值總表（CSV）", self.csv_var)):
            ttk.Checkbutton(b, text=text, variable=var, style=f"{self.key}.TCheckbutton",
                            command=self._overview_pref).pack(anchor="w")
        fit_label(tk.Label(b, text="總表：每個檔案的縮圖排成一張大圖（寫檔名和數值）；網頁簡報：第一頁總表、之後一個檔案一頁；"
                                   "數值總表：每個檔案一列（厚度、Tc、峰位…），Excel / Origin 直接畫趨勢",
                           bg=T.CARD, fg=T.FAINT, font=T.font(8), anchor="w", justify="left", wraplength=T.px(280)),
                  6).pack(fill="x")
        from ..core import overview as OV
        orow = WrapRow(b, bg=T.CARD, padx=4)
        orow.pack(fill="x", pady=(2, 0))
        orow.add(tk.Label(orow, text="排序", bg=T.CARD, fg=T.TEXT, font=T.font(9)))
        so = ov.get("sort") if ov.get("sort") in OV.SORTS else "order"
        gr = ov.get("group") if ov.get("group") in OV.GROUPS else "none"
        self.sort_var = tk.StringVar(value=OV.SORTS[so])
        self.sort_cb = orow.add(ttk.Combobox(orow, textvariable=self.sort_var, values=list(OV.SORTS.values()),
                                             state="readonly", width=13))
        orow.add(tk.Label(orow, text="分組", bg=T.CARD, fg=T.TEXT, font=T.font(9)))
        self.group_var = tk.StringVar(value=OV.GROUPS[gr])
        self.group_cb = orow.add(ttk.Combobox(orow, textvariable=self.group_var, values=list(OV.GROUPS.values()),
                                              state="readonly", width=10))
        for cb in (self.sort_cb, self.group_cb):
            cb.bind("<<ComboboxSelected>>", lambda e: self._overview_pref())
        fit_label(tk.Label(b, text="數值 = 總表上寫的那個（AFM 厚度、量測頁結果卡片的第一個；有選欄位就是選的第一個）；"
                                   "樣品編號、日期從檔名讀",
                           bg=T.CARD, fg=T.FAINT, font=T.font(8), anchor="w", justify="left", wraplength=T.px(280)),
                  6).pack(fill="x")
        cr = tk.Frame(b, bg=T.CARD)
        cr.pack(fill="x", pady=(4, 0))
        tk.Label(cr, text="欄位", bg=T.CARD, fg=T.TEXT, font=T.font(9)).pack(side="left")
        self.cols_var = tk.StringVar(value=str(ov.get("cols", "") or ""))
        self.cols_entry = ttk.Entry(cr, textvariable=self.cols_var)
        self.cols_entry.pack(side="left", fill="x", expand=True, padx=(6, 0))
        self.cols_entry.bind("<FocusOut>", lambda e: self._overview_pref())
        self.cols_entry.bind("<Return>", lambda e: self._overview_pref())
        self.cols_lab = fit_label(tk.Label(b, text="只要哪幾欄（數值總表、趨勢圖、排序）：打欄名裡的字，逗號分開，例如「Tc 50%, 厚度」；"
                                                   "空白 = 全部", bg=T.CARD, fg=T.FAINT, font=T.font(8), anchor="w",
                                           justify="left", wraplength=T.px(280)), 6)
        self.cols_lab.pack(fill="x")
        trow = WrapRow(b, bg=T.CARD, padx=4)
        trow.pack(fill="x", pady=(2, 0))
        trow.add(tk.Label(trow, text="趨勢圖", bg=T.CARD, fg=T.TEXT, font=T.font(9)))
        tr = ov.get("trend") if ov.get("trend") in OV.TRENDS else "sample"
        self.trend_var = tk.StringVar(value=OV.TRENDS[tr])
        self.trend_cb = trow.add(ttk.Combobox(trow, textvariable=self.trend_var, values=list(OV.TRENDS.values()),
                                              state="readonly", width=11))
        self.trend_cb.bind("<<ComboboxSelected>>", lambda e: self._overview_pref())
        fit_label(tk.Label(b, text="趨勢圖：每個數值欄一張（點 = 每個檔案、線 = 同一個樣品 / 日期的平均），放進網頁簡報，也存成 PNG",
                           bg=T.CARD, fg=T.FAINT, font=T.font(8), anchor="w", justify="left", wraplength=T.px(280)),
                  6).pack(fill="x")
        br = WrapRow(b, bg=T.CARD, padx=4)
        br.pack(fill="x", pady=(4, 0))
        self.batch_btn = br.add(ttk.Button(br, text="▥ 套用到其他檔案", style=f"{self.key}.Small.TButton",
                                           command=self.run_batch))
        self.stop_btn = br.add(ttk.Button(br, text="■ 停止", style=f"{self.key}.Small.TButton", command=self.stop_batch))
        self.stop_btn.state(["disabled"])
        self.remake_btn = br.add(ttk.Button(br, text="↻ 重做總表", style=f"{self.key}.Small.TButton",
                                            command=self.remake_overview))
        self.remake_btn.state(["disabled"])
        self.batch_lab = fit_label(tk.Label(b, text="", bg=T.CARD, fg=T.TEXT, font=T.font(9), anchor="w", justify="left",
                                            wraplength=T.px(280)), 6)
        self.batch_lab.pack(fill="x")
        mr = WrapRow(b, bg=T.CARD, padx=4)
        mr.pack(fill="x", pady=(2, 0))
        self.merge_btn = mr.add(ttk.Button(mr, text="＋ 加進樣品的網頁簡報", style=f"{self.key}.Small.TButton",
                                           command=self.merge_into_last))
        self.merge_other_btn = mr.add(FH.attach(ttk.Button(mr, text="＋ 加進別份…", style=f"{self.key}.Small.TButton",
                                                           command=self.merge_into_other), "web_deck"))
        self.merge_lab = fit_label(tk.Label(b, text="", bg=T.CARD, fg=T.FAINT, font=T.font(8), anchor="w", justify="left",
                                            wraplength=T.px(280)), 6)
        self.merge_lab.pack(fill="x")
        self.last_deck = None
        self._merge_state()
        self._batch_text()

    def _overview_pref(self):
        sort, group = self._sort_group()
        self.app.state["batch_overview"] = {"sheet": bool(self.sheet_var.get()), "deck": bool(self.deck_var.get()),
                                            "csv": bool(self.csv_var.get()), "sort": sort, "group": group,
                                            "cols": self.cols_var.get().strip(), "trend": self._trend()}
        self.app.save_state_soon()

    def _trend(self):
        from ..core import overview as OV
        inv = {v: k for k, v in OV.TRENDS.items()}
        return inv.get(self.trend_var.get(), "none")

    # ---- 常用的篩選（v0.35）
    def filter_presets(self):
        d = self.app.state.get("batch_filters")
        lst = d.get(self.mem_key) if isinstance(d, dict) else None
        return [str(x) for x in (lst or []) if str(x).strip()]

    def toggle_preset(self):
        """現在的篩選存成常用的；已經是常用的就取消。每一頁最多記 10 個。"""
        text = " ".join(self.filter_var.get().split())
        if not text:
            return None
        d = self.app.state.get("batch_filters")
        d = d if isinstance(d, dict) else {}
        lst = [x for x in self.filter_presets() if x != text]
        if text not in self.filter_presets():
            lst = [text] + lst[:9]
        d[self.mem_key] = lst
        self.app.state["batch_filters"] = d
        self.app.save_state_soon()
        self.filter_entry.configure(values=lst)
        self._preset_state()
        return lst

    def _preset_state(self):
        text = " ".join(self.filter_var.get().split())
        self.preset_btn.configure(text="★ 取消常用" if text and text in self.filter_presets() else "☆ 存成常用")
        self.preset_btn.state(["!disabled"] if text else ["disabled"])

    def _sort_group(self):
        from ..core import overview as OV
        inv_s = {v: k for k, v in OV.SORTS.items()}
        inv_g = {v: k for k, v in OV.GROUPS.items()}
        return inv_s.get(self.sort_var.get(), "order"), inv_g.get(self.group_var.get(), "none")

    # ---- 清單：篩選、全選
    def _filter_soon(self):
        if self._filter_job is not None:
            try:
                self.after_cancel(self._filter_job)
            except tk.TclError:
                pass
        self._filter_job = self.after(150, self._fill_list)

    def _fill_list(self):
        """照篩選列出檔案（空白分開 = 每一個字都要有，不分大小寫），符合的都選好（現在這個除外）。"""
        self._filter_job = None
        terms = [t.lower() for t in self.filter_var.get().split()]
        cur = self.p.current_file()
        self._shown = [(p, n) for p, n in self.batch_files if all(t in n.lower() for t in terms)]
        self.batch_list.delete(0, "end")
        for i, (path, name) in enumerate(self._shown):
            self.batch_list.insert("end", name + ("（現在這個）" if path == cur else ""))
            if path != cur:
                self.batch_list.selection_set(i)
        if hasattr(self, "batch_lab"):
            self._batch_text()
        if hasattr(self, "preset_btn"):
            self._preset_state()

    def select_batch(self, on):
        if on:
            self.batch_list.selection_set(0, "end")
        else:
            self.batch_list.selection_clear(0, "end")
        self._batch_text()

    def selected_batch(self):
        return [self._shown[i][0] for i in self.batch_list.curselection()]

    def _batch_text(self):
        n = len(self.batch_list.curselection())
        shown = len(self._shown)
        extra = f"（篩選後 {shown} / {len(self.batch_files)} 個）" if shown != len(self.batch_files) else ""
        self.batch_lab.configure(text=(f"選了 {n} 個檔案" if n else "清單裡選要一起存的檔案") + extra, fg=T.MUTED)

    # ---- 網頁簡報加進樣品頁做的那份（v0.34）
    def _merge_state(self):
        last = self.app.state.get("last_web_deck")
        ok_last = bool(self.last_deck and last and os.path.isfile(last))
        self.merge_btn.state(["!disabled"] if ok_last else ["disabled"])
        self.merge_other_btn.state(["!disabled"] if self.last_deck else ["disabled"])
        if not self.last_deck:
            self.merge_lab.configure(text="做好網頁簡報後，可以一鍵加進樣品頁「⇑ 做簡報」做的網頁簡報（存成新的一份）")
        elif ok_last:
            self.merge_lab.configure(text=f"樣品頁最近做的網頁簡報：{os.path.basename(last)}")
        else:
            self.merge_lab.configure(text="樣品頁還沒做過網頁簡報：按「＋ 加進別份…」選一份")

    def merge_into_last(self):
        last = self.app.state.get("last_web_deck")
        if not (self.last_deck and last and os.path.isfile(last)):
            self._merge_state()
            return None
        return self.merge_into(last)

    def merge_into_other(self, path=None):
        if not self.last_deck:
            return None
        if path is None:
            last = self.app.state.get("last_web_deck")
            path = FH.ask_open("web_deck", self, "選要加進去的網頁簡報",
                               initialdir=os.path.dirname(last) if last and os.path.isfile(last) else self.p.out_dir())
            if not path:
                return None
        return self.merge_into(path)

    def merge_into(self, base):
        """整批的網頁簡報接在 base 後面 → 存成「base 檔名_含整批.html」（不改 base）。"""
        from ..fab.html_deck import merge_decks
        stem = os.path.splitext(os.path.basename(base))[0] + "_含整批"
        out = unique_path(os.path.dirname(base), stem, "html")
        try:
            out, n = merge_decks(base, self.last_deck, out)
        except (OSError, ValueError) as e:
            self.merge_lab.configure(text=f"加不進去：{e}", fg=T.ERROR)
            self.app.status(f"加不進去：{e}", "error")
            return None
        self.merge_lab.configure(text=f"已加進 {n} 頁 → {os.path.basename(out)}（原本那份沒有改）", fg=T.TEXT)
        self.app.status(f"整批的網頁簡報已加進 {os.path.basename(base)}（{n} 頁）：{out}", "ok", open_path=out)
        return out

    def batch_name(self, tpl, cur_base, path, o):
        default = self.p.batch_default(o, path) if hasattr(self.p, "batch_default") else self.p.default_name(o)
        return batch_stem(tpl, cur_base, self.p.base_of(path), default)

    def _entry(self, path, src):
        """總表的一格：檔名、說明、圖、數值（CSV、排序）、分組（樣品編號 / 日期）。"""
        from ..core import overview as OV
        vals = self.p.batch_values() if hasattr(self.p, "batch_values") else {}
        meta = self.p.batch_meta(path) if hasattr(self.p, "batch_meta") else OV.guess_meta(path)
        _, gr = self._sort_group()
        return {"name": self.p.base_of(path), "info": self.p.batch_info(), "src": src, "values": vals,
                "value": OV.first_number(vals), "group": meta.get(gr) if gr != "none" else None, "meta": meta}

    def _settings_text(self, o):
        """這次的設定（總表的副標題）：每一組選的字。"""
        out = []
        for label, key, choices, default in self.p.groups:
            t = dict(choices).get(o.get(key))
            if t:
                out.append(t)
        return "、".join(out)

    def run_batch(self, paths=None, on_done=None):
        """一個一個打開、存圖（主執行緒：頁面的圖是 Tk 的）；每一步之間讓畫面處理事件。回傳要存的檔案數。"""
        if self.batch and self.batch.get("running"):
            return 0
        if paths is None:
            paths = self.selected_batch()
        folder = self.dir_var.get()
        if not paths:
            self.batch_lab.configure(text="先在清單裡選檔案", fg=T.WARNING)
            return 0
        if not folder or not os.path.isdir(folder):
            self.batch_lab.configure(text=f"找不到資料夾 {folder}：先在「存到」選一個", fg=T.WARNING)
            return 0
        if self._title_job is not None:
            self.after_cancel(self._title_job)
            self._apply_title()
        o = self.opts()
        cur = self.p.current_file()
        overview = bool(self.sheet_var.get() or self.deck_var.get() or self.csv_var.get())
        entries = []
        if overview and cur and cur not in paths:          # 總表也放現在這個（不另外存）
            try:
                entries.append(self._entry(cur, self.p.thumb_png(o)))
            except Exception:                             # noqa: BLE001
                pass
        self.batch = {"paths": list(paths), "i": 0, "done": [], "errors": [], "stop": False, "running": True,
                      "token": self.p.batch_begin(), "opts": o, "fmt": self.fmt_var.get(), "folder": folder,
                      "tpl": self.name_var.get(), "cur_base": self.p.base_of(cur) if cur else "", "on_done": on_done,
                      "slowest": 0.0, "entries": entries, "overview": overview, "sheet": None, "deck": None, "csv": None,
                      "trend": None,
                      "settings": self._settings_text(o)}
        for w in (self.batch_btn, self.direct_btn, self.save_btn, self.remake_btn):
            w.state(["disabled"])
        self.stop_btn.state(["!disabled"])
        self.app.root.after(10, self._batch_step)
        return len(paths)

    def stop_batch(self):
        if self.batch and self.batch.get("running"):
            self.batch["stop"] = True

    def _alive(self):
        try:
            return bool(self.winfo_exists())
        except tk.TclError:
            return False

    def _batch_step(self):
        B = self.batch
        if B["stop"] or B["i"] >= len(B["paths"]):
            return self._batch_finish()
        path = B["paths"][B["i"]]
        t0 = time.perf_counter()
        try:
            ok = self.p.open_one(path)
            err = "" if ok else "讀不了"
        except Exception as e:                            # noqa: BLE001  （一個檔案壞掉不影響其他的）
            ok, err = False, str(e)
        B["slowest"] = max(B["slowest"], time.perf_counter() - t0)
        if not ok:
            B["errors"].append((path, err))
            B["i"] += 1
            self.app.root.after(10, self._batch_step)
            return
        B["t_open"] = time.perf_counter()
        self.app.root.after(1, self._batch_wait)

    def _batch_wait(self):
        """等頁面畫好（量測頁的分析在背景算；AFM 頁打開就畫好了）。"""
        B = self.batch
        if B["stop"]:
            return self._batch_finish()
        path = B["paths"][B["i"]]
        if self.p.batch_ready():
            return self._batch_render()
        fail = self.p.batch_failed()
        if fail or time.perf_counter() - B["t_open"] > 120:
            B["errors"].append((path, fail or "等太久（超過 2 分鐘）"))
            B["i"] += 1
            self.app.root.after(10, self._batch_step)
            return
        self.app.root.after(50, self._batch_wait)

    def _batch_render(self):
        B = self.batch
        path = B["paths"][B["i"]]
        t0 = time.perf_counter()
        try:
            stem = self.batch_name(B["tpl"], B["cur_base"], path, B["opts"])
            out = unique_path(B["folder"], stem, B["fmt"])
            self.p.render_file(B["opts"], out, B["fmt"])
            B["done"].append(out)
            if B["overview"]:
                src = out if B["fmt"] in ("png", "jpg") else self.p.thumb_png(B["opts"])
                B["entries"].append(self._entry(path, src))
        except Exception as e:                            # noqa: BLE001
            B["errors"].append((path, str(e)))
        B["slowest"] = max(B["slowest"], time.perf_counter() - t0)
        B["i"] += 1
        if self._alive():
            self.batch_lab.configure(text=f"存整批：{B['i']} / {len(B['paths'])}（{os.path.basename(path)}）", fg=T.TEXT)
        self.app.status(f"存整批：{B['i']} / {len(B['paths'])}", "info")
        self.app.root.after(10, self._batch_step)

    def _batch_finish(self):
        B = self.batch
        try:
            self.p.batch_end(B["token"])                  # 回到原本的檔案 / 選取
        except Exception:                                 # noqa: BLE001
            pass
        n, m = len(B["done"]), len(B["errors"])
        msg = f"整批存好 {n} 個" + (f"、{m} 個失敗（{os.path.basename(B['errors'][0][0])}：{B['errors'][0][1]}）" if m else "") + \
              ("（按了停止）" if B["stop"] and B["i"] < len(B["paths"]) else "") + f" → {B['folder']}"
        if B["done"]:
            add_recent(self.app.state, B["done"][-1], self.mem_key)
            self.app.save_state_soon()
        B["msg"] = B["msg0"] = msg
        if B["overview"] and B["done"] and len(B["entries"]) >= 1:
            self._make_overview(B)                        # 總表在背景做，做完才算完成
            return B
        return self._batch_done(B)

    def _make_overview(self, B):
        from ..core import overview as OV
        from ..core import plotstyle
        plotstyle.apply()                                 # 中文字型（rcParams）在主執行緒設好
        stamp = time.strftime("%Y%m%d_%H%M%S")
        src_dir = os.path.basename(os.path.dirname(B["paths"][0])) or "整批"
        kind = {"AFM": "AFM"}.get(self.key, self.key)
        title = f"{kind} 整批：{src_dir}"
        sub = f"{len(B['entries'])} 個檔案　{B['settings']}　{time.strftime('%Y-%m-%d')}"
        base0 = os.path.join(B["folder"], f"總表_{clean_name(src_dir) or '整批'}_{stamp}")
        base, k = base0, 2
        while any(os.path.exists(base + ext) for ext in (".png", ".html", "_數值.csv", "_趨勢.png")):
            base, k = f"{base0}_{k}", k + 1                # 同一秒重做：不蓋掉剛剛那份
        want_sheet, want_deck, want_csv = bool(self.sheet_var.get()), bool(self.deck_var.get()), bool(self.csv_var.get())
        sort, group = self._sort_group()
        trend = self._trend()
        B["msg"] = B.get("msg0", B.get("msg", ""))
        entries = [dict(e) for e in B["entries"]]
        cols = OV.pick_columns(entries, self.cols_var.get())
        allc = OV.all_columns(entries)
        for e in entries:                                 # 排序的數值 = 選的欄的第一個；分組照現在選的
            e["value"] = OV.first_number({c: (e.get("values") or {}).get(c) for c in cols})
            e["group"] = (e.get("meta") or {}).get(group) if group != "none" else None
        num = OV.numeric_columns(entries, cols)
        B["columns"], B["all_columns"] = cols, allc
        if group != "none":
            sub += f"　{dict(OV.GROUPS)[group]}"
        if sort != "order":
            sub += f"　{dict(OV.SORTS)[sort]}"
        if self._alive():
            self.batch_lab.configure(text=B["msg"] + "\n做總表中…（在背景）", fg=T.TEXT)
        app = self.app

        def work():
            out, err = {}, None
            try:
                ordered = [e for _, es in OV.arrange(entries, sort, group) for e in es]
                trends = []
                if trend != "none" and num:
                    xl = dict(OV.TRENDS)[trend]
                    out["trend"] = OV.trend_png(ordered, num, trend, base + "_趨勢.png", f"{title}　{xl}")
                    for c in num[:6]:
                        buf = io.BytesIO()
                        OV.trend_png(ordered, [c], trend, buf, size=(11.0, 5.4))
                        trends.append((f"趨勢圖：{c}　{xl}", buf.getvalue()))
                if want_sheet:
                    out["sheet"] = OV.contact_sheet(entries, base + ".png", title, sub, sort=sort, group=group)
                if want_deck:
                    out["deck"] = OV.html_deck(entries, base + ".html", title, sub, sort=sort, group=group, trends=trends)
                if want_csv:
                    out["csv"] = OV.values_csv(ordered, base + "_數值.csv", cols)
            except Exception as e:                        # noqa: BLE001
                err = e
            app.post(("call", lambda: self._overview_done(B, out, err)))
        app.submit(work)

    def _overview_done(self, B, out, err):
        B["sheet"], B["deck"], B["csv"], B["trend"] = out.get("sheet"), out.get("deck"), out.get("csv"), out.get("trend")
        if err is not None:
            B["msg"] += f"\n總表做不出來：{err}"
        else:
            got = [f"總表 {os.path.basename(v)}" for v in (B["sheet"], B["deck"], B["csv"], B["trend"]) if v]
            if got:
                B["msg"] += "\n" + "、".join(got)
        if B["deck"]:
            lst = [d for d in (self.app.state.get("batch_decks") or []) if isinstance(d, dict) and d.get("path") != B["deck"]]
            self.app.state["batch_decks"] = [{"path": B["deck"], "title": os.path.basename(os.path.dirname(B["paths"][0]))
                                              or "整批", "kind": self.key, "n": len(B["entries"]),
                                              "time": time.strftime("%m/%d %H:%M")}] + lst[:9]
            self.app.save_state_soon()
        if self._alive():
            if B["deck"]:
                self.last_deck = B["deck"]
                self._merge_state()
            allc = B.get("all_columns") or []
            if allc:
                pick = B.get("columns") or []
                self.cols_lab.configure(text="這次的欄位：" + "、".join(f"【{c}】" if c in pick and len(pick) < len(allc) else c
                                                                   for c in allc)[:400]
                                        + ("（【】= 選到的）" if len(pick) < len(allc) else "")
                                        + "\n只要哪幾欄：打欄名裡的字，逗號分開；改了按「↻ 重做總表」", fg=T.TEXT)
        return self._batch_done(B)

    def remake_overview(self, on_done=None):
        """用現在的設定（排序、分組、欄位、趨勢圖、要做哪些）重做總表：不用重新打開、重存每張圖。"""
        B = self.batch
        if not B or B.get("running") or not B.get("entries"):
            return False
        if not (self.sheet_var.get() or self.deck_var.get() or self.csv_var.get()):
            self.batch_lab.configure(text="先勾要做哪些總表", fg=T.WARNING)
            return False
        self._overview_pref()
        B["running"] = True
        B["on_done"] = on_done
        for w in (self.batch_btn, self.direct_btn, self.save_btn, self.remake_btn):
            w.state(["disabled"])
        self._make_overview(B)
        return True

    def _batch_done(self, B):
        B["running"] = False
        m = len(B["errors"])
        self.app.status(B["msg"].replace("\n", "；"), "ok" if not m else "warn", open_path=B.get("deck") or B["folder"])
        if self._alive():
            self._remember()
            self.batch_lab.configure(text=B["msg"], fg=T.TEXT if not m else T.WARNING)
            for w in (self.batch_btn, self.direct_btn, self.save_btn):
                w.state(["!disabled"])
            self.stop_btn.state(["disabled"])
            self.remake_btn.state(["!disabled"] if B.get("entries") else ["disabled"])
            self.refresh_soon(300)
        if B.get("on_done"):
            B["on_done"](B)
        return B

    # ------------------------------------------------------------------ 記住上次的選擇（v0.30）
    def memory(self):
        m = self.app.state.get("save_dlg", {}).get(self.mem_key)
        return m if isinstance(m, dict) else {}

    def _mem_text(self):
        self.mem_lab.configure(text="用上次存圖的選擇" if self.used_memory else "預設的選擇")

    def _remember(self):
        p = self.p
        m = {"vars": {k: v.get() for k, v in self.vars.items() if k in getattr(p, "remember", ())},
             "fmt": self.fmt_var.get()}
        if p.has_title and getattr(p, "remember_title", False):
            m["title_on"] = bool(self.show_title.get())
        self.app.state.setdefault("save_dlg", {})[self.mem_key] = m
        self.app.save_state_soon()

    def reset(self):
        """回到預設的選擇（不記上次的）。"""
        for k, v in self.vars.items():
            v.set(self.defaults[k])
        self.fmt_var.set(self.p.fmt_default)
        if self.p.has_title and getattr(self.p, "remember_title", False):
            self.show_title.set(bool(getattr(self.p, "title_on", False)))
            self.p.set_title(bool(self.show_title.get()), self.title_var.get())
        self.app.state.get("save_dlg", {}).pop(self.mem_key, None)
        self.app.save_state_soon()
        self.used_memory = False
        self._mem_text()
        self.refresh_soon(50)

    # ------------------------------------------------------------------ 選項
    def _pref_changed(self):
        self.app.state["save_preview"] = bool(self.pref_var.get())
        self.app.save_state_soon()

    def _title_typed(self):
        if not self.show_title.get():
            return
        if self._title_job is not None:
            self.after_cancel(self._title_job)
        self._title_job = self.after(400, self._apply_title)

    def _title_toggled(self):
        self._apply_title()

    def _apply_title(self):
        self._title_job = None
        self.p.set_title(bool(self.show_title.get()), self.title_var.get())
        self.refresh_soon(250)

    def _size_changed(self):
        ms = self.p.set_size(self.size_var.get())
        self.size_lab.configure(text=self.p.size_text(self.size_var.get()))
        self.refresh_soon(ms or 300)

    # ------------------------------------------------------------------ 預覽
    def refresh_soon(self, ms=300):
        if self._job is not None:
            try:
                self.after_cancel(self._job)
            except tk.TclError:
                pass
        try:
            self._job = self.after(ms, self.refresh)
        except tk.TclError:
            self._job = None

    def refresh(self):
        """用存圖一模一樣的設定畫一張小的 → 右邊的預覽；回傳存出來的 (寬, 高) pixel。"""
        import time
        from PIL import Image, ImageTk
        self._job = None
        if not self.winfo_exists() or not self.p.ready() or (self.batch and self.batch.get("running")):
            return None                                  # 整批在跑：AFM 頁現在是別的檔案，先不畫預覽
        hw = max(120, self.prev_host.winfo_width() - 16)
        hh = max(120, self.prev_host.winfo_height() - 16)
        t0 = time.perf_counter()
        buf = io.BytesIO()
        dpi, save_dpi, exact = self.p.render(self.opts(), buf, lambda w_in, h_in: max(20.0, min(
            150.0, hw / max(w_in, 1e-3), hh / max(h_in, 1e-3))))
        buf.seek(0)
        im = Image.open(buf)
        im.load()
        f = min(1.0, hw / im.width, hh / im.height)
        if f < 1.0:
            im = im.resize((max(1, int(im.width * f)), max(1, int(im.height * f))), Image.LANCZOS)
        # 存出來的大小：沒裁邊的照圖的英寸算（準）；裁邊的用預覽換算（差 1、2 pixel）
        self.out_px = exact or (int(round(im.width / f * save_dpi / dpi)), int(round(im.height / f * save_dpi / dpi)))
        self.prev_img = im
        self._img = ImageTk.PhotoImage(im)
        self.prev.configure(image=self._img, text="")
        self.last_ms = (time.perf_counter() - t0) * 1000
        self.renders += 1
        mm = self.p.mm(self.size_var.get()) if self.p.sizes else None
        txt = f"存出來：{self.out_px[0]} × {self.out_px[1]} pixel（{save_dpi} dpi" + \
              (f"、{mm[0]:g} × {mm[1]:g} mm）" if mm else "）")
        if self.p.has_title:
            t = self.p.shown_title(self.show_title.get(), self.title_var.get())
            txt += f"　標題：{t}" if t else "　（沒有標題）"
        self.info.configure(text=txt, fg=T.TEXT)
        if self._name_auto:                              # 沒改過檔名：跟著選項（要存的、範圍…）換預設的檔名
            self._set_name(self.p.default_name(self.opts()))
        return self.out_px

    def _name_typed(self):
        if not self._setting_name:
            self._name_auto = False

    def _set_name(self, name):
        self._setting_name = True
        try:
            if self.name_var.get() != name:
                self.name_var.set(name)
        finally:
            self._setting_name = False

    # ------------------------------------------------------------------ 存
    def save(self, path=None, direct=False):
        """存。path 有給就存那裡；direct = 存到「存到」的資料夾和檔名（不開存檔視窗；同名加 _2）；都沒有就開存檔視窗。"""
        if self._title_job is not None:                  # 剛打完標題還沒套用：先套用
            self.after_cancel(self._title_job)
            self._apply_title()
        fmt = self.fmt_var.get()
        o = self.opts()
        stem = clean_name(self.name_var.get()) or clean_name(self.p.default_name(o)) or "figure"
        folder = self.dir_var.get()
        if path is None and direct:
            if not folder or not os.path.isdir(folder):
                self.app.status(f"找不到資料夾 {folder}：改用「⇩ 存檔…」選一個", "warn")
                direct = False
            else:
                path = unique_path(folder, stem, fmt)
        if path is None:
            path = filedialog.asksaveasfilename(parent=self, title="存圖（檔名可以直接改）",
                                                initialdir=folder if os.path.isdir(folder) else self.p.out_dir(),
                                                initialfile=f"{stem}.{fmt}", defaultextension=f".{fmt}",
                                                filetypes=[(f.upper(), f"*.{f}") for f in
                                                           (fmt,) + tuple(x for x in self.p.formats if x != fmt)])
            if not path:
                return None
        if not os.path.splitext(path)[1]:
            path += f".{fmt}"
        out = self.p.save(o, path)
        if out:
            self._remember()
            add_recent(self.app.state, out if isinstance(out, str) else path, self.mem_key)
            self.app.save_state_soon()
            self.destroy()
        return out


class SaveFigDialog(PreviewSaveDialog):
    """量測頁的「存圖」。"""

    def __init__(self, page):
        super().__init__(MeasProvider(page))


class AfmSaveDialog(PreviewSaveDialog):
    """AFM 頁的「▨ 存圖」。"""

    def __init__(self, page):
        super().__init__(AfmProvider(page))


class SampleSaveDialog(PreviewSaveDialog):
    """樣品頁示意圖的「存圖」。"""

    def __init__(self, page):
        super().__init__(SampleProvider(page))
