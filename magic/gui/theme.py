"""介面配色、字型、介面大小（取自 LowTempAnalysis 的 theme.py；主色改成每台機台一個）。"""
from __future__ import annotations

import sys

from .colors import mix, shades

BG = "#eef2f8"
CARD = "#ffffff"
BORDER = "#dfe5ef"
HEADER = "#18223d"
HEADER_2 = "#253257"
HEADER_TEXT = "#ffffff"
HEADER_MUTED = "#9fb0d6"
TEXT = "#1f2937"
MUTED = "#6b7280"
FAINT = "#9ca3af"
HOVER = "#f3f6fc"
STRIPE = "#f8fafd"
SUBTLE = "#f6f8fc"
FIELD = "white"
CHIP = "#f1f4f9"
TEXT_BG = "#f8fafc"
SUCCESS = "#107a38"
WARNING = "#a15804"
ERROR = "#cf2424"

# v0.40：其他地方用到的顏色（不要在程式裡寫死，深色外觀才會跟著變）
HEADER_HOVER = "#33416b"
HEADER_PRESS = "#3b4a78"
HEADER_SUB = "#6f80a8"        # 上方分頁的副標
CANVAS = "#f7f8fb"            # Flake 設計圖、示意圖的底色
WARN_BG = "#fef3c7"           # 黃色提醒框
WARN_FG = "#92400e"
NOTE_BG = "#fffbeb"           # 淡黃色的「待確認」
BAD_BG = "#fef2f2"            # 打錯的欄位
TIP_BG = "#111827"            # 滑鼠提示
TIP_FG = "#ffffff"
DARK = False                  # 深色外觀
INK_ART = "#231d3a"           # v0.114.0：小圖、剖面圖的深色底（和首頁的卡片同一個顏色；深色外觀用比卡片亮一點的）
ART_MUTED = "#a89fc6"         # 上面那個底的次要文字
BTN, BTN_HOVER = "#f1f4f9", "#e4e9f2"       # v0.106.0：次要按鈕的底 / 滑過（不再是白底灰框）
LINE = "#d5dbe6"              # 輸入框的框
CHECK_LINE = "#aab3c5"        # 沒勾的勾選框
CHECK_ON = "#2563eb"          # 勾了（不屬於哪一頁的地方）
SCROLL = "#c9d0dd"            # 捲軸
FOCUS = ""                    # 正在打字的輸入框的框（空的 = 藍）
FILM = {}                     # 「薄膜」外觀：每一頁在干涉色帶上的顏色（亮的，用在深色標題列）；其他外觀是空的
TAB_STYLE = "pill"            # 上方分頁：pill = 選到的整塊上色；underline = 下面一條線（會滑過去）

ACCENTS: dict = {}

# ---------------------------------------------------------------------------
# v0.40：三種外觀（設定 → 外觀，重新開啟後套用）
# ---------------------------------------------------------------------------
# v0.106.0「薄膜」：每一頁 = hBN 在 285 nm SiO₂/Si 上某個厚度的干涉色（core/film.py 算的，單位 nm）。
# 色相照以前的（PPMS 藍、SQUID 紫、樣品粉紅…），不用重新習慣。main 是同一個色相調深到白字看得清楚（≥ 4.5:1）。
FILM_NM = {"Samples": 114, "Flake": 26, "Etching": 95, "AFM": 80, "PPMS": 13, "SQUID": 0, "Raman": 163}

THEMES = {
    "D": dict(label="D 薄膜（預設）", BG="#efeef4", CARD="#ffffff", BORDER="#e2dfeb", HEADER="#231d3a", HEADER_2="#231d3a", HEADER_TEXT="#ffffff",
              HEADER_MUTED="#bdb5d8", HEADER_SUB="#9d94bd", HEADER_HOVER="#372e58", HEADER_PRESS="#443a69", TEXT="#231e33", MUTED="#655e7a",
              FAINT="#6d6781", HOVER="#f5f4f9", STRIPE="#faf9fc", SUBTLE="#f7f6fa", FIELD="#ffffff", CHIP="#f1eff6", TEXT_BG="#faf9fc",
              CANVAS="#faf9fc", TAB_STYLE="pill", DARK=False, BTN="#ecebf3", BTN_HOVER="#dedaea", LINE="#d6d1e3", CHECK_LINE="#aaa2bf",
              SCROLL="#cdc7dc", TIP_BG="#231d3a", FOCUS="#7160c2", CHECK_ON="#4c4077"),
    "B": dict(label="B 深藍專業", BG="#f1f5f9", CARD="#ffffff", BORDER="#e2e8f0", HEADER="#0f172a",
              HEADER_2="#1e293b", HEADER_TEXT="#ffffff", HEADER_MUTED="#94a3b8", HEADER_SUB="#748297",
              HEADER_HOVER="#334155", HEADER_PRESS="#475569", TEXT="#1e293b", MUTED="#5b6a81", FAINT="#647185",
              HOVER="#f1f5f9", STRIPE="#f8fafc", SUBTLE="#f8fafc", FIELD="#ffffff", CHIP="#f1f5f9",
              TEXT_BG="#f8fafc", CANVAS="#f8fafc", TAB_STYLE="pill", DARK=False),
    "A": dict(label="A 清爽淺色", BG="#f7f8fa", CARD="#ffffff", BORDER="#e5e7eb", HEADER="#ffffff",
              HEADER_2="#ffffff", HEADER_TEXT="#111827", HEADER_MUTED="#6b7280", HEADER_SUB="#707783",
              HEADER_HOVER="#f3f4f6", HEADER_PRESS="#e5e7eb", TEXT="#1f2937", MUTED="#626977", FAINT="#68707d",
              HOVER="#f3f4f6", STRIPE="#fafafa", SUBTLE="#f9fafb", FIELD="#ffffff", CHIP="#f3f4f6",
              TEXT_BG="#f9fafb", CANVAS="#fbfbfc", TAB_STYLE="underline", DARK=False),
    "C": dict(label="C 深色模式", BG="#0f1115", CARD="#181b21", BORDER="#2a2f38", HEADER="#16191f",
              HEADER_2="#16191f", HEADER_TEXT="#f3f4f6", HEADER_MUTED="#9ca3af", HEADER_SUB="#7b828e",
              HEADER_HOVER="#232831", HEADER_PRESS="#2d333d", TEXT="#e5e7eb", MUTED="#9ca3af", FAINT="#8a8f9b",
              HOVER="#20242c", STRIPE="#1c1f26", SUBTLE="#1c1f26", FIELD="#11141a", CHIP="#232831",
              TEXT_BG="#11141a", CANVAS="#0c0e12", TAB_STYLE="underline", DARK=True,
              SUCCESS="#22c55e", WARNING="#f59e0b", ERROR="#f87171", WARN_BG="#3a2c12", WARN_FG="#fcd34d",
              NOTE_BG="#2e2614", BAD_BG="#3b1f22", TIP_BG="#f3f4f6", TIP_FG="#111827"),
}
THEME = "B"
DEFAULT_THEME = "D"      # v0.106.0（使用者 2026-12-24「一眼就覺得被專業的美術團隊打磨過」）；v0.68.0–v0.105.0 是 A。自己選過外觀的不變


def theme_choices():
    return [(v["label"], k) for k, v in THEMES.items()]


def apply_theme(key):
    """換外觀：改這個模組的顏色常數（要在建立任何視窗元件之前呼叫）。→ 用的是哪一個。"""
    global THEME
    key = key if key in THEMES else "B"
    g = globals()
    base = dict(SUCCESS="#107a38", WARNING="#a15804", ERROR="#cf2424", WARN_BG="#fef3c7", WARN_FG="#92400e",
                NOTE_BG="#fffbeb", BAD_BG="#fef2f2", TIP_BG="#111827", TIP_FG="#ffffff", FOCUS="", CHECK_ON="#2563eb")
    t = {**base, **THEMES[key]}
    t.setdefault("BTN", t["CHIP"])
    t.setdefault("BTN_HOVER", mix(t["CHIP"], t["TEXT"], 0.09))
    t.setdefault("LINE", mix(t["BORDER"], t["TEXT"], 0.10))
    t.setdefault("CHECK_LINE", mix(t["BORDER"], t["TEXT"], 0.30))
    t.setdefault("SCROLL", mix(t["BORDER"], t["TEXT"], 0.16))
    for k, v in t.items():
        if k != "label":
            g[k] = v
    FILM.clear()
    if key == "D":
        from ..core import film
        FILM.update({k: film.hex_at(nm) for k, nm in FILM_NM.items()})
    THEME = key
    return key


def make_accent(color):
    """一個主色 → 介面用的深淺（深色外觀：淡色底改成暗的、文字改亮的）。"""
    a = shades(color)
    if DARK:
        a["soft"] = mix(a["main"], CARD, 0.78)
        a["text"] = mix(a["main"], "#ffffff", 0.35)
        a["dark"] = mix(a["main"], "#ffffff", 0.15)
    a["on"] = "#ffffff"
    return a


def set_accents(instruments):
    """每台機台一個主色（registry 的 Instrument.color）。"""
    for key, inst in instruments.items():
        ACCENTS[key] = page_accent(key, inst.color)


def page_accent(key, color):
    """這一頁的主色：「薄膜」外觀用干涉色（調深到白字看得清楚），其他外觀用原本登記的顏色。"""
    c = FILM.get(key)
    if not c:
        return make_accent(color)
    main = _deep(c)
    a = make_accent(main)
    a["bright"] = c
    a["soft"] = mix(c, CARD, 0.84)
    return a


def _deep(c, need=4.6):
    """同一個色相調深到白字看得清楚；飽和度留著（不是混黑，不會變髒）。"""
    import colorsys

    from .colors import contrast, to_hex, to_rgb
    h, li, s = colorsys.rgb_to_hls(*(v / 255 for v in to_rgb(c)))
    s = min(max(s, 0.45), 0.86)
    while True:
        out = to_hex([v * 255 for v in colorsys.hls_to_rgb(h, li, s)])
        if contrast(out, "#ffffff") >= need or li < 0.1:
            return out
        li -= 0.01


def to_rgb_(c):
    """"#rrggbb" → (r, g, b)（自我測試用）。"""
    from .colors import to_rgb
    return to_rgb(c)


def accent(key):
    return ACCENTS.get(key) or make_accent(CHECK_ON)


FONT_FAMILY = "TkDefaultFont"
MONO_FAMILY = "Consolas"


def pick_fonts(tkfont):
    global FONT_FAMILY, MONO_FAMILY
    fams = set(tkfont.families())
    for f in ("Microsoft JhengHei UI", "Microsoft JhengHei", "PingFang TC", "Heiti TC", "Noto Sans CJK TC",
              "Noto Sans TC", "Noto Sans CJK JP", "Segoe UI"):
        if f in fams:
            FONT_FAMILY = f
            break
    for f in ("Cascadia Mono", "Consolas", "Menlo", "SF Mono", "Monaco", "Noto Sans Mono CJK TC", "DejaVu Sans Mono"):
        if f in fams:
            MONO_FAMILY = f
            break


def mix_color(c1, c2, t):
    return mix(c1, c2, t)


# v0.40：字只分 4 級（說明 9、內文 10、小標 11、標題 13）；15 以上是特別大的數字（結果卡片、啟動畫面），照原樣
LEVELS = (9, 10, 11, 13)


def level(size):
    try:
        s = float(size)
    except (TypeError, ValueError):
        return 10
    if s >= 15:
        return int(round(s))
    if s <= 9:
        return 9
    if s < 10.5:
        return 10
    if s < 12.5:
        return 11
    return 13


def font(size=10, weight="normal"):
    return (FONT_FAMILY, level(size), weight)


def font_exact(size=10, weight="normal"):
    """畫在畫布上的示意圖（說明卡片、動畫、剖面圖）：照原本的大小，不套 4 級（圖裡的空間是算好的）。"""
    return (FONT_FAMILY, size, weight)


def mono(size=10, weight="normal"):
    """數字用的等寬字（座標、µm 上下對齊）。"""
    return (MONO_FAMILY, level(size), weight)


# ---------------------------------------------------------------------------
# 介面大小（依螢幕自動判斷，或在設定裡選 80%–175%）
# ---------------------------------------------------------------------------
UI_FACTOR = 1.0
PX = 1.0
SCREEN = {}
_BASE_DPI = None
SCALE_CHOICES = [("自動（依螢幕判斷）", "auto"), ("80%", 0.8), ("90%", 0.9), ("100%", 1.0), ("110%", 1.1),
                 ("125%", 1.25), ("150%", 1.5), ("175%", 1.75)]


def px(n):
    return int(round(n * PX))


def px_min(n):
    """最小視窗大小：螢幕縮放（125%、150%）時跟著放大；小螢幕（介面縮到 90%）時不跟著縮小，維持 100% 的大小。"""
    return int(round(n * max(PX, 1.0)))


def detect_screen(root):
    global _BASE_DPI
    if _BASE_DPI is None:
        try:
            _BASE_DPI = float(root.winfo_fpixels("1i"))
        except Exception:
            _BASE_DPI = 96.0
        if not (48 <= _BASE_DPI <= 480):
            _BASE_DPI = 96.0
        if sys.platform == "darwin":
            _BASE_DPI = 96.0      # macOS 的座標是「點」（Retina 也一樣），版面照 Windows 100% 的尺寸排
    try:
        sw, sh = int(root.winfo_screenwidth()), int(root.winfo_screenheight())
    except Exception:
        sw, sh = 1920, 1080
    win_scale = _BASE_DPI / 96.0
    lw, lh = sw / win_scale, sh / win_scale
    if sys.platform == "darwin":
        lh -= 110                 # 選單列與 Dock
    if lh >= 2000:
        auto = 1.5
    elif lh >= 1600:
        auto = 1.25
    elif lw < 1400 or lh < 820:
        auto = 0.9
    else:
        auto = 1.0
    return dict(width=sw, height=sh, dpi=_BASE_DPI, win_scale=win_scale, logical=(round(lw), round(lh)), auto=auto)


def apply_scaling(root, setting="auto"):
    global UI_FACTOR, PX, SCREEN
    SCREEN = detect_screen(root)
    try:
        f = SCREEN["auto"] if setting in (None, "", "auto") else float(setting)
    except (TypeError, ValueError):
        f = SCREEN["auto"]
    f = min(max(f, 0.6), 2.5)
    UI_FACTOR = f
    PX = SCREEN["win_scale"] * f
    try:
        root.tk.call("tk", "scaling", SCREEN["dpi"] / 72.0 * f)
    except Exception:
        pass
    return SCREEN


def setup_ttk(style, key=None, prefix=""):
    """ttk 元件樣式。v0.106.0：形狀（圓角、勾選、捲軸）是 skin.py 用小圖拼的，這裡決定顏色、字、留白。

    每台機台各有一組樣式（prefix = "PPMS." 等），啟動時一次設定好；
    換機台時不用重新設定樣式，介面不會因為整個重畫而卡頓。"""
    from . import skin as K
    a = accent(key)
    if not prefix:
        if "clam" in style.theme_names():
            style.theme_use("clam")
        style.configure(".", background=CARD, foreground=TEXT, font=font(10), bordercolor=BORDER,
                        focuscolor=a["main"])
        pick = mix_color(FOCUS or CHECK_ON, CARD, 0.72)      # v0.120：反白的字用這個外觀的顏色（clam 預設是暗藍灰配白字）
        style.configure(".", selectbackground=pick, selectforeground=TEXT)
        style.map(".", selectbackground=[("!focus", mix_color(TEXT, CARD, 0.86))], selectforeground=[("!focus", TEXT)])
        style.configure("TFrame", background=CARD)
        style.configure("TLabel", background=CARD, foreground=TEXT)
        style.configure("Muted.TLabel", background=CARD, foreground=MUTED, font=font(9))
        K.setup_common(style)
        for n in ("TEntry", "Bad.TEntry"):
            style.configure(n, fieldbackground=FIELD, foreground=TEXT, insertcolor=TEXT, padding=(6, 4), borderwidth=1)
        style.configure("TCombobox", fieldbackground=FIELD, background=FIELD, foreground=TEXT, arrowcolor=MUTED, padding=(6, 4), borderwidth=1)
        style.configure("TSpinbox", fieldbackground=FIELD, background=FIELD, foreground=TEXT, arrowcolor=MUTED, padding=(6, 4), borderwidth=1)
        style.map("TCombobox", fieldbackground=[("readonly", FIELD)],
                  selectbackground=[("readonly", FIELD)], selectforeground=[("readonly", TEXT)])
        K.button_style(style, "Header.TButton", HEADER_2, HEADER_HOVER, HEADER_PRESS, HEADER_TEXT, font(10), (10, 6), bg=HEADER)
        style.configure("Header.TButton", width=0)         # v0.71：width=0 → 照字寬（以前只剩圖示時還是一格 11 個字寬，四顆散開）
        K.button_style(style, "TButton", BTN, BTN_HOVER, mix(BTN_HOVER, TEXT, 0.08), TEXT, font(10), (10, 6), ring=a["main"])
        style.configure("TButton", width=-8)                # 最小寬度：太短的字（「關閉」）也好按
        style.configure("Small.TButton", width=-4)
        style.configure("Link.TButton", width=0)
        style.configure("TNotebook", background=BG, borderwidth=0)
        style.configure("TNotebook.Tab", background=BG, foreground=MUTED, padding=(px(12), px(7)), font=font(10), borderwidth=0)
        style.map("TNotebook.Tab", background=[], foreground=[("selected", a["text"])], font=[("selected", font(10, "bold"))], expand=[], padding=[])
    p = prefix
    K.setup_checks(style, p, a["main"])
    for cls in ("TCheckbutton", "TRadiobutton"):
        style.configure(f"{p}{cls}", background=CARD, foreground=TEXT)
        style.map(f"{p}{cls}", background=[("active", CARD)], foreground=[("disabled", FAINT)])
    press = mix(BTN_HOVER, TEXT, 0.08)
    btn = K.button_style
    btn(style, f"{p}Accent.TButton", a["main"], a["dark"], mix(a["dark"], "#000000", 0.12), a.get("on", "white"), font(10, "bold"), (16, 8),
        dis=BORDER, ring=TEXT)
    btn(style, f"{p}Ghost.TButton", a["soft"], mix(a["soft"], a["main"], 0.14), mix(a["soft"], a["main"], 0.24), a["text"], font(10), (10, 7),
        dis=BTN, ring=a["main"])
    btn(style, f"{p}Small.TButton", BTN, BTN_HOVER, press, TEXT if not DARK else MUTED, font(9), (8, 3), ring=FOCUS or CHECK_ON)
    btn(style, f"{p}On.TButton", a["main"], a["dark"], a["dark"], "#ffffff", font(9, "bold"), (8, 3), ring=TEXT)      # 切換鈕選到的那一顆（和旁邊的 Small 一樣高）
    # v0.50：工具列（圖示在上、字在下，像 KLayout）：平常沒有底，滑過去白底，選著的那個淡色底 + 色框
    btn(style, f"{p}Tool.TButton", SUBTLE, CARD, a["soft"], TEXT, font(9), (6, 3), bg=SUBTLE, hover_line=BORDER, ring=FOCUS or CHECK_ON, fixed=False)
    btn(style, f"{p}ToolOn.TButton", a["soft"], a["soft"], a["soft"], a["text"], font(9, "bold"), (6, 3), bg=SUBTLE, line=a["main"], hover_line=a["main"], fixed=False)
    # v0.40：按鈕三種——主要（Accent，實心）、次要（Ghost 主色淡底 / Small 灰底）、文字按鈕（Link）；刪除一律紅字（Danger）
    btn(style, f"{p}Link.TButton", "", a["soft"], mix(a["soft"], a["main"], 0.14), a["text"], font(9), (4, 3), ring=a["main"])
    btn(style, f"{p}Danger.TButton", BTN, mix(ERROR, CARD, 0.86), mix(ERROR, CARD, 0.78), ERROR, font(9), (8, 3), ring=ERROR)
    style.configure(f"{p}Treeview", background=CARD, fieldbackground=CARD, foreground=TEXT, rowheight=px(26),
                    borderwidth=0, font=font(10), bordercolor=CARD, lightcolor=CARD, darkcolor=CARD)
    style.map(f"{p}Treeview", background=[("selected", a["soft"])], foreground=[("selected", a["text"])])
    style.configure(f"{p}Treeview.Heading", background=CARD, foreground=MUTED, relief="flat", borderwidth=0,
                    font=font(9, "bold"), padding=(4, 5), bordercolor=BORDER, lightcolor=CARD, darkcolor=CARD)
    style.map(f"{p}Treeview.Heading", background=[("active", a["soft"])])
    style.configure(f"{p}Horizontal.TProgressbar", background=a["main"], troughcolor=CHIP, borderwidth=0,
                    lightcolor=a["main"], darkcolor=a["main"], bordercolor=CHIP, thickness=px(6))
    return a


LATER = {}                                                   # 還沒做的頁面樣式 {頁: ttk.Style}


def setup_all(style, keys, first=None):
    """first = 只先做這一頁的樣式（開軟體時，v0.115.0：一頁的樣式要做十幾張小圖，七頁一次做完要 0.4 秒，慢的電腦 1 秒以上）；
    其他頁等到要建那一頁、或有元件用到時再做（need_style）。"""
    from . import skin as K
    K.reset(style.master)                                    # 同一個程式開第二個視窗（測試）：樣式、圖都要重做
    LATER.clear()
    setup_ttk(style, None, "")
    setup_ttk(style, None, "Neutral.")
    for k in keys:
        if first is None or k == first:
            setup_ttk(style, k, f"{k}.")
        else:
            LATER[k] = style
    # 「寫入紀錄」可以按了（必填都填好、算得出來）：綠色
    K.button_style(style, "Ready.TButton", SUCCESS, "#15803d", "#166534", "#ffffff", font(10, "bold"), (16, 8), dis=BORDER)


def need_style(key):
    """這一頁的按鈕、勾選、清單的樣式還沒做 → 現在做。"""
    st = LATER.pop(key, None)
    if st is not None:
        setup_ttk(st, key, f"{key}.")
