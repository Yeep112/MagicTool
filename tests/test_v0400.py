"""v0.40：外觀 A / B / C、字只分 4 級、圖示統一（沒有彩色 emoji）、按鈕三種、設定也搜得到。不需要開視窗。"""
import glob
import os
import re

import pytest

from magic.gui import colors as C
from magic.gui import theme as T

KEYS = ("BG", "CARD", "BORDER", "HEADER", "HEADER_2", "HEADER_TEXT", "HEADER_MUTED", "HEADER_SUB", "HEADER_HOVER",
        "HEADER_PRESS", "TEXT", "MUTED", "FAINT", "HOVER", "STRIPE", "SUBTLE", "FIELD", "CHIP", "TEXT_BG", "CANVAS")


def _lum(c):
    r, g, b = (x / 255 for x in C.to_rgb(c))
    f = [(x / 12.92) if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in (r, g, b)]
    return 0.2126 * f[0] + 0.7152 * f[1] + 0.0722 * f[2]


def contrast(a, b):
    la, lb = sorted((_lum(a), _lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


@pytest.fixture(autouse=True)
def _restore_theme():
    yield
    T.apply_theme("B")


@pytest.mark.parametrize("key", list(T.THEMES))
def test_theme_complete_and_readable(key):
    assert T.apply_theme(key) == key and T.THEME == key
    for k in KEYS:
        C.parse_color(getattr(T, k))                              # 每個顏色都是合法的
    assert contrast(T.TEXT, T.CARD) >= 7, "內文要很清楚"
    assert contrast(T.MUTED, T.CARD) >= 3.5, "說明文字也要看得清楚"
    assert contrast(T.HEADER_TEXT, T.HEADER) >= 7, "標頭的字"
    assert contrast(T.HEADER_MUTED, T.HEADER) >= 3, "標頭的副標"
    assert T.DARK == (key == "C")
    a = T.make_accent("#0d9488")
    assert contrast(a["text"], T.CARD) >= 3, "主色的字在卡片上要看得到（深色外觀用亮的）"
    assert contrast(a["on"], a["main"]) >= 2.5


def test_unknown_theme_falls_back():
    assert T.apply_theme("Z") == "B"
    assert [k for _, k in T.theme_choices()] == ["D", "B", "A", "C"]


def test_font_levels():
    assert {T.level(s) for s in (6, 7, 8, 9)} == {9}
    assert T.level(10) == 10 and T.level(11) == 11 and T.level(12) == 11 and T.level(13) == 13 and T.level(14) == 13
    assert T.level(16) == 16, "特別大的數字（結果卡片）照原樣"
    assert T.font(7)[1] == 9 and T.font_exact(7)[1] == 7, "畫布上的示意圖照原本的大小"
    assert T.mono(8)[0] == T.MONO_FAMILY and T.mono(8)[1] == 9
    used = set()
    for f in glob.glob("magic/gui/*.py"):
        for m in re.finditer(r"T\.font\((\d+)", open(f, encoding="utf-8").read()):
            used.add(T.level(int(m.group(1))))
    assert used <= {9, 10, 11, 13, 15, 16, 18, 20}, used


def test_no_color_emoji_in_ui():
    """圖示統一：不用彩色 emoji（Mac 上是彩色、Windows 上是黑白的，長得不一樣）。"""
    bad = {}
    for f in glob.glob("magic/**/*.py", recursive=True):
        if f.replace(os.sep, "/") == "magic/yeep_core/telegram.py":
            continue        # v0.82.0：從 yeep-core 整包複製來的（LowTempAnalysis、Tallomi 傳 Telegram 訊息用的字），Magic Tool 沒有用到、不是這裡的介面
        s = open(f, encoding="utf-8").read()
        hits = set(re.findall(r"[\U0001F000-\U0001FAFF]", s))
        if hits:
            bad[f] = hits
    assert not bad, bad


def test_delete_buttons_are_red():
    """「刪除」的按鈕一律用紅字（Danger）。"""
    bad = []
    for f in glob.glob("magic/gui/*.py"):
        lines = open(f, encoding="utf-8").read().split("\n")
        for i, line in enumerate(lines):
            m = re.search(r'ttk\.Button\([^)]*text="([^"]*)"', line)
            if not m or not re.search(r"刪除|刪掉|刪這", m.group(1)) or "放回" in m.group(1):
                continue
            seg = line + (lines[i + 1] if i + 1 < len(lines) else "")
            if "Danger.TButton" not in seg:
                bad.append(f"{f}:{i + 1} {m.group(1)}")
    assert not bad, bad


def test_settings_searchable():
    from magic.gui import guide
    titles = " ".join(t for t, *_ in guide.EXTRA_SEARCH)
    for w in ("外觀", "介面大小", "資料夾", "蝕刻紀錄", "清除快取"):
        assert w in titles, w
    assert any(a == ("settings", "外觀") and "深色" in kw for _, _, _, kw, a in guide.EXTRA_SEARCH)


def test_flake_toggle_tip():
    from magic.gui import guide
    assert "◧ 步驟欄" in guide.TIPS["Flake"] and "◧" in guide.TIPS["Flake"]
