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
SUCCESS = "#16a34a"
WARNING = "#d97706"
ERROR = "#dc2626"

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
TAB_STYLE = "pill"            # 上方分頁：pill = 選到的整塊上色；underline = 下面一條線（會滑過去）

ACCENTS: dict = {}

# ---------------------------------------------------------------------------
# v0.40：三種外觀（設定 → 外觀，重新開啟後套用）
# ---------------------------------------------------------------------------
THEMES = {
    "B": dict(label="B 深藍專業", BG="#f1f5f9", CARD="#ffffff", BORDER="#e2e8f0", HEADER="#0f172a",
              HEADER_2="#1e293b", HEADER_TEXT="#ffffff", HEADER_MUTED="#94a3b8", HEADER_SUB="#64748b",
              HEADER_HOVER="#334155", HEADER_PRESS="#475569", TEXT="#1e293b", MUTED="#64748b", FAINT="#94a3b8",
              HOVER="#f1f5f9", STRIPE="#f8fafc", SUBTLE="#f8fafc", FIELD="#ffffff", CHIP="#f1f5f9",
              TEXT_BG="#f8fafc", CANVAS="#f8fafc", TAB_STYLE="pill", DARK=False),
    "A": dict(label="A 清爽淺色（預設）", BG="#f7f8fa", CARD="#ffffff", BORDER="#e5e7eb", HEADER="#ffffff",
              HEADER_2="#ffffff", HEADER_TEXT="#111827", HEADER_MUTED="#6b7280", HEADER_SUB="#9ca3af",
              HEADER_HOVER="#f3f4f6", HEADER_PRESS="#e5e7eb", TEXT="#1f2937", MUTED="#6b7280", FAINT="#9ca3af",
              HOVER="#f3f4f6", STRIPE="#fafafa", SUBTLE="#f9fafb", FIELD="#ffffff", CHIP="#f3f4f6",
              TEXT_BG="#f9fafb", CANVAS="#fbfbfc", TAB_STYLE="underline", DARK=False),
    "C": dict(label="C 深色模式", BG="#0f1115", CARD="#181b21", BORDER="#2a2f38", HEADER="#16191f",
              HEADER_2="#16191f", HEADER_TEXT="#f3f4f6", HEADER_MUTED="#9ca3af", HEADER_SUB="#6b7280",
              HEADER_HOVER="#232831", HEADER_PRESS="#2d333d", TEXT="#e5e7eb", MUTED="#9ca3af", FAINT="#6b7280",
              HOVER="#20242c", STRIPE="#1c1f26", SUBTLE="#1c1f26", FIELD="#11141a", CHIP="#232831",
              TEXT_BG="#11141a", CANVAS="#0c0e12", TAB_STYLE="underline", DARK=True,
              SUCCESS="#22c55e", WARNING="#f59e0b", ERROR="#f87171", WARN_BG="#3a2c12", WARN_FG="#fcd34d",
              NOTE_BG="#2e2614", BAD_BG="#3b1f22", TIP_BG="#f3f4f6", TIP_FG="#111827"),
}
THEME = "B"
DEFAULT_THEME = "A"      # v0.68.0（使用者 2026-12-18「介面輕一點、乾淨一些」，和 LowTempAnalysis v2.76.0 一樣）：沒選過外觀的用白色標題列


def theme_choices():
    return [(v["label"], k) for k, v in THEMES.items()]


def apply_theme(key):
    """換外觀：改這個模組的顏色常數（要在建立任何視窗元件之前呼叫）。→ 用的是哪一個。"""
    global THEME
    key = key if key in THEMES else "B"
    g = globals()
    base = dict(SUCCESS="#16a34a", WARNING="#d97706", ERROR="#dc2626", WARN_BG="#fef3c7", WARN_FG="#92400e",
                NOTE_BG="#fffbeb", BAD_BG="#fef2f2", TIP_BG="#111827", TIP_FG="#ffffff")
    for k, v in {**base, **THEMES[key]}.items():
        if k != "label":
            g[k] = v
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
        ACCENTS[key] = make_accent(inst.color)


def accent(key):
    return ACCENTS.get(key) or make_accent("#2563eb")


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
    """ttk 元件樣式（clam 主題可以自由上色）。

    每台機台各有一組樣式（prefix = "PPMS." 等），啟動時一次設定好；
    換機台時不用重新設定樣式，介面不會因為整個重畫而卡頓。"""
    a = accent(key)
    if not prefix:
        if "clam" in style.theme_names():
            style.theme_use("clam")
        style.configure(".", background=CARD, foreground=TEXT, font=font(10), bordercolor=BORDER,
                        focuscolor=a["main"])
        style.configure("TFrame", background=CARD)
        style.configure("TLabel", background=CARD, foreground=TEXT)
        style.configure("Muted.TLabel", background=CARD, foreground=MUTED, font=font(9))
        style.configure("TEntry", fieldbackground=FIELD, foreground=TEXT, insertcolor=TEXT, bordercolor=BORDER,
                        lightcolor=BORDER, darkcolor=BORDER, padding=(6, 4))
        style.map("TEntry", bordercolor=[("focus", a["main"])], lightcolor=[("focus", a["main"])])
        style.configure("Bad.TEntry", fieldbackground=BAD_BG, bordercolor=ERROR, lightcolor=ERROR,
                        darkcolor=ERROR)
        style.configure("TCombobox", fieldbackground=FIELD, background=FIELD, foreground=TEXT, bordercolor=BORDER,
                        lightcolor=BORDER, darkcolor=BORDER, arrowcolor=MUTED, padding=(6, 3))
        style.map("TCombobox", fieldbackground=[("readonly", FIELD)], bordercolor=[("focus", a["main"])],
                  selectbackground=[("readonly", FIELD)], selectforeground=[("readonly", TEXT)])
        style.configure("Header.TButton", background=HEADER_2, foreground=HEADER_TEXT, borderwidth=0,
                        padding=(10, 6), width=0)          # v0.71：width=0 → 照字寬（以前只剩圖示時還是一格 11 個字寬，四顆散開）
        style.map("Header.TButton", background=[("active", HEADER_HOVER), ("pressed", HEADER_PRESS)])
        for orient in ("Vertical", "Horizontal"):
            style.configure(f"{orient}.TScrollbar", background=BORDER, troughcolor=CARD, borderwidth=0,
                            arrowcolor=MUTED, gripcount=0)
        style.configure("TNotebook", background=BG, borderwidth=0)
        style.configure("TNotebook.Tab", background=SUBTLE, foreground=MUTED, padding=(12, 5))
        style.map("TNotebook.Tab", background=[("selected", CARD)], foreground=[("selected", a["text"])])
    p = prefix
    style.configure(f"{p}TCheckbutton", background=CARD, foreground=TEXT)
    style.map(f"{p}TCheckbutton", background=[("active", CARD)],
              indicatorcolor=[("selected", a["main"]), ("!selected", FIELD)])
    style.configure(f"{p}TRadiobutton", background=CARD, foreground=TEXT)
    style.map(f"{p}TRadiobutton", background=[("active", CARD)],
              indicatorcolor=[("selected", a["main"]), ("!selected", FIELD)])
    style.configure(f"{p}Accent.TButton", background=a["main"], foreground=a.get("on", "white"), borderwidth=0,
                    focusthickness=0, padding=(16, 8), font=font(10, "bold"))
    style.map(f"{p}Accent.TButton", background=[("pressed", a["dark"]), ("active", a["dark"]),
                                                ("disabled", BORDER)])
    style.configure(f"{p}Ghost.TButton", background=CARD, foreground=a["text"], borderwidth=1, bordercolor=BORDER,
                    lightcolor=CARD, darkcolor=CARD, padding=(10, 7))
    style.map(f"{p}Ghost.TButton", background=[("active", a["soft"])], bordercolor=[("active", a["main"])])
    style.configure(f"{p}Small.TButton", background=CARD, foreground=MUTED, borderwidth=1, bordercolor=BORDER,
                    lightcolor=CARD, darkcolor=CARD, padding=(8, 3), font=font(9))
    style.map(f"{p}Small.TButton", background=[("active", a["soft"])], foreground=[("active", a["text"])])
    # v0.50：工具列（圖示在上、字在下，像 KLayout）：平常沒有框，滑過去白底，選著的那個淡色底 + 色框
    style.configure(f"{p}Tool.TButton", background=SUBTLE, foreground=TEXT, borderwidth=1, bordercolor=SUBTLE,
                    lightcolor=SUBTLE, darkcolor=SUBTLE, focusthickness=0, padding=(6, 3), font=font(9))
    style.map(f"{p}Tool.TButton", background=[("pressed", a["soft"]), ("active", CARD)],
              bordercolor=[("active", BORDER)], lightcolor=[("active", CARD)], darkcolor=[("active", CARD)])
    style.configure(f"{p}ToolOn.TButton", background=a["soft"], foreground=a["text"], borderwidth=1,
                    bordercolor=a["main"], lightcolor=a["soft"], darkcolor=a["soft"], focusthickness=0,
                    padding=(6, 3), font=font(9, "bold"))
    style.map(f"{p}ToolOn.TButton", background=[("active", a["soft"])])
    # v0.40：按鈕三種——主要（Accent，實心）、次要（Ghost / Small，外框）、文字按鈕（Link）；刪除一律紅字（Danger）
    style.configure(f"{p}Link.TButton", background=CARD, foreground=a["text"], borderwidth=0, focusthickness=0,
                    lightcolor=CARD, darkcolor=CARD, padding=(4, 3), font=font(9))
    style.map(f"{p}Link.TButton", background=[("active", a["soft"])], foreground=[("active", a["text"])])
    style.configure(f"{p}Danger.TButton", background=CARD, foreground=ERROR, borderwidth=1, bordercolor=BORDER,
                    lightcolor=CARD, darkcolor=CARD, padding=(8, 3), font=font(9))
    style.map(f"{p}Danger.TButton", background=[("active", mix(ERROR, CARD, 0.88))],
              bordercolor=[("active", ERROR)], foreground=[("disabled", FAINT)])
    style.configure(f"{p}Treeview", background=CARD, fieldbackground=CARD, foreground=TEXT, rowheight=px(26),
                    borderwidth=0, font=font(10))
    style.map(f"{p}Treeview", background=[("selected", a["soft"])], foreground=[("selected", a["text"])])
    style.configure(f"{p}Treeview.Heading", background=SUBTLE, foreground=MUTED, relief="flat", borderwidth=0,
                    font=font(9, "bold"), padding=(4, 5))
    style.map(f"{p}Treeview.Heading", background=[("active", a["soft"])])
    style.configure(f"{p}Horizontal.TProgressbar", background=a["main"], troughcolor=CHIP, borderwidth=0,
                    lightcolor=a["main"], darkcolor=a["main"])
    return a


def setup_all(style, keys):
    setup_ttk(style, None, "")
    setup_ttk(style, None, "Neutral.")
    for k in keys:
        setup_ttk(style, k, f"{k}.")
    # 「寫入紀錄」可以按了（必填都填好、算得出來）：綠色
    style.configure("Ready.TButton", background=SUCCESS, foreground="white", borderwidth=0, focusthickness=0,
                    padding=(16, 8), font=font(10, "bold"))
    style.map("Ready.TButton", background=[("pressed", "#15803d"), ("active", "#15803d"), ("disabled", BORDER)])
