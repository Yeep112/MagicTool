"""軟體裡不要直接呼叫 Tk 的 update()：Mac 版 Tk 偶爾會停不下來。要先把畫面畫出來用 gui/tkpump.pump_events。"""
import re
from pathlib import Path

GUI = Path(__file__).resolve().parents[1] / "magic" / "gui"
ALLOWED = ("toolbar.update()",)          # matplotlib 工具列的 update（重設上一步 / 下一步），不是 Tk 的


def test_no_tk_update_in_gui():
    bad = []
    for p in sorted(GUI.glob("*.py")):
        for i, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
            code = line.split("#", 1)[0]
            for m in re.finditer(r"([A-Za-z_][A-Za-z_0-9\.]*)\.update\(\)", code):
                if not any(m.group(0).endswith(a) for a in ALLOWED):
                    bad.append(f"{p.name}:{i}: {line.strip()}")
    assert not bad, "改用 tkpump.pump_events（有時間上限）：\n" + "\n".join(bad)
