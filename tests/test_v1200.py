"""v0.120.0：小視窗統一——標題列、同一種工具列、沒有黑色硬框。以後新的小視窗也照這樣（這裡會擋）。"""
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GUI = os.path.join(ROOT, "magic", "gui")

# 不用標題列的：全螢幕看照片 / 3D、自己有標題的、提示框、AI 詢問（整段字都要看得到，不能省略）
NO_HEAD = {"Height3D", "ProfileWindow", "OMViewer", "ReferenceViewer", "Finder", "Tour", "AskText", "AIAskDialog", "AIConsentDialog", "MethodAnimDialog",
           "TeamCodePrompt", "ScriptGuide", "_FigWindow", "PsdWindow", "SaveFigDialog", "AfmSaveDialog", "SampleSaveDialog", "TestMethodAnimDialog"}


def _files():
    for f in sorted(os.listdir(GUI)):
        if f.endswith(".py"):
            with open(os.path.join(GUI, f), encoding="utf-8") as fh:
                yield f, fh.read()


def test_every_small_window_has_the_same_head():
    bad, seen = [], set()
    for f, s in _files():
        for m in re.finditer(r"^class (\w+)\(([^)]*)\):", s, re.M):
            name, base = m.groups()
            if "Toplevel" not in base:
                continue
            e = re.search(r"^(class|def) ", s[m.end():], re.M)
            body = s[m.end(): m.end() + (e.start() if e else len(s))]
            seen.add(name)
            if not re.search(r"\b(DialogHead|add_head|_header)\(", body) and name not in NO_HEAD and name != "_Dialog":
                bad.append(f"{f}:{name}")
    assert len(seen) > 40 and not bad, f"這些小視窗沒有標題列（gui/dialog_head.add_head 一行就好）：{bad}"


def test_no_hard_black_frames():
    bad = [f"{f}:{k}" for f, s in _files() for k, line in enumerate(s.split("\n"), 1)
           if re.search(r"relief=\"solid\"", line) and "tip" not in f and not line.strip().startswith("#")]
    assert not bad, f"黑色的硬框換成 highlightthickness=1、highlightbackground=T.LINE：{bad}"


def test_only_our_own_toolbar():
    bad = [f for f, s in _files() if re.search(r"NavigationToolbar2Tk\(", s)]
    assert not bad, f"matplotlib 灰色的工具列換成 gui/navbar.CanvasToolbar：{bad}"


def test_notes_windows_have_icons():
    from magic.gui import icons as I
    from magic.gui.notes_dialog import ICONS
    with open(os.path.join(GUI, "app.py"), encoding="utf-8") as fh:
        titles = set(re.findall(r"NotesDialog\(self\.root, \"([^\"]+)\"", fh.read()))
    assert titles and titles <= set(ICONS) and set(ICONS.values()) <= set(I.ACTIONS)


def test_new_icons_are_drawn():
    from magic.gui import icons as I
    for n in ("text", "fx"):
        m = I.mask(n, 24)
        px = list(m.getdata())
        assert sum(1 for v in px if v > 128) > 20, n
        assert m.getbbox()[0] >= 1 and m.getbbox()[2] <= 23, f"{n} 畫到格子外面"
