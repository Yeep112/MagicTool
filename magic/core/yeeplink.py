"""別的 Yeep 軟體傳來的訊息、Yeep Hub 共用的外觀（v0.65.0；yeep-core 1.7.0 的 yeepmsg，格式見 Yeep112/YeepHub 的 docs/integration.md「軟體之間」）。

- 收件匣 `%LOCALAPPDATA%\\Yeep\\inbox\\magictool\\`：Magic Tool 打開時、視窗回到前面時拿一次（2 秒最多一次，不輪詢）。
  open（Yeep Hub「用 Magic Tool 打開（sample P038）」、LowTempAnalysis「把樣品傳給 Magic Tool」）→ 只在樣品資料夾裡找那個編號；
  updated（收更新發佈了新版）→ 狀態列說「關掉再打開就是新版」；note → 狀態列。訊息不能叫 Magic Tool 開任意路徑或執行什麼。
- 共用外觀 `prefs.json`：Yeep Hub「其他軟體跟著 Yeep Hub 的深色／淺色」開著時，打開 Magic Tool 就照它（深色 → C 深色模式、
  淺色而自己選的是 C → B）、字大小乘在介面大小上。**存檔的外觀設定不改**；Magic Tool 的外觀要重開才換，所以開著時改了只提醒。
- 測試（MAGIC_DATA 指到暫存資料夾）而且沒設 YEEP_MSG_DIR、YEEPHUB_STATUS_DIR 時，收件匣放在 MAGIC_DATA\\Yeep\\inbox，不碰真的收件匣（跟 hubcard 一樣）。
- 任何錯誤都吞掉：別的軟體的訊息不能讓 Magic Tool 本身出錯。
"""
from __future__ import annotations

import os
import re
from pathlib import Path

APP_ID = "magictool"
SAMPLE_OK = re.compile(r"^[A-Za-z0-9_. -]{1,80}$")


def msg_base():
    """None = 用 yeepmsg 的預設位置（它自己會看 YEEP_MSG_DIR、YEEPHUB_STATUS_DIR）。"""
    if os.environ.get("YEEP_MSG_DIR") or os.environ.get("YEEPHUB_STATUS_DIR"):
        return None
    if os.environ.get("MAGIC_DATA"):
        return str(Path(os.environ["MAGIC_DATA"]) / "Yeep" / "inbox")
    return None


def take():
    """拿走給 Magic Tool 的訊息（舊的在前）；拿不到回傳 []。"""
    try:
        from ..yeep_core import yeepmsg
        return yeepmsg.take(APP_ID, base=msg_base())
    except Exception:  # noqa: BLE001
        return []


def announce(version):
    """說一次「我認得第幾版的訊息格式」（Yeep Hub 體檢比對）。"""
    try:
        from ..yeep_core import yeepmsg
        return yeepmsg.announce(APP_ID, version, base=msg_base())
    except Exception:  # noqa: BLE001
        return None


def shared_prefs():
    """Yeep Hub 共用的外觀 {theme, font_scale, by, t}；沒開 → {}。"""
    try:
        from ..yeep_core import yeepmsg
        return yeepmsg.read_prefs(base=msg_base())
    except Exception:  # noqa: BLE001
        return {}


def look_theme(own, prefs, themes):
    """自己選的外觀（A／B／C）＋共用設定 → 這次要用的外觀：深淺色和自己的不一樣才換。"""
    own = own if own in themes else "B"
    want = prefs.get("theme")
    dark = bool(themes[own].get("DARK"))
    if want == "dark" and not dark:
        return "C"
    if want == "light" and dark:
        return "B"
    return own


def sample_of(msg):
    """open 訊息裡的樣品編號（只收安全的字）；沒有回傳 None。"""
    s = str(((msg or {}).get("context") or {}).get("sample") or "").strip()
    return s if s and SAMPLE_OK.match(s) and ".." not in s else None
