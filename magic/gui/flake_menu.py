"""v0.48 Flake 頁的選單列（照 KLayout 的分類：檔案、編輯、顯示…）：每個功能都找得到在哪一類。

  檔案  編輯  顯示  樣品  繪圖  電極  工具  說明
每一項按下去 = 按頁面上那一個按鈕（同一份程式；按鈕在別的步驟 → 先切到那一步，看得到在做什麼）。
選單打開時才建（快捷鍵、能不能按都是最新的）。顯示 / 隱藏是勾選項目，和工具列「檢視」那一頁同步。
"""
from __future__ import annotations

import tkinter as tk

from . import guide
from . import hotkeys as HK
from . import theme as T

KEY = "Flake"
SEP = None
# (選單名稱, 說明, [項目])；項目 = 按鈕文字、(顯示文字, 按鈕文字)、("sub", 名稱, [項目])、("show", 名稱, show 的 key)、SEP
MENUS = [
    ("檔案", "新設計、開啟、存檔、範本、照片、讀 CSV、匯入、匯出 DXF / GDS、用 KLayout 看", [
        "＋ 新設計", "⇱ 開啟", "⇩ 存檔", "⇩ 另存…", SEP,
        "選範本檔（DXF / GDS）", "⊙ 貼上平台座標表…", "＋ 開啟照片", "◇ 拼接照片…", SEP,
        "讀 CSV…", "⇱ 從別的設計匯入…", "⇱ 匯入 SVG / PNG…", SEP,
        "⇑ 匯出", "⇑ 只匯出版圖", "⇩ 匯出圖（PDF / SVG）…", "◈ 用 KLayout 看"]),
    ("編輯", "復原 / 重做、工具模式（選取、移動、局部、量測）、合併 / 相減 / 交集、換圖層、移到座標、移動距離、旋轉、陣列、偏移", [
        ("↶ 復原", "↶"), ("↷ 重做", "↷"), "◷ 步驟", SEP,
        "↖ 選取", "✣ 移動", "⬚ 局部", "⟷ 量距離", "✥ 平移", SEP,
        "⊕ 合併", "⊖ 相減", "⊗ 交集", "⇢ 換圖層…", SEP,
        "⌖ 移到座標", "↦ 移動距離…", "⟲ 旋轉…", "⊞ 複製成陣列…", "⫽ 偏移…", "⊕ Boolean…", SEP, "⌘ 改快捷鍵…"]),
    ("顯示", "看全部、看樣品、視角、顯示 / 隱藏（照片、範本、flake、電極、填色、髒東西）、剖面、3D", [
        "⤢ 全部", "◎ 樣品", ("◀ 上一個視角", "◀"), ("▶ 下一個視角", "▶"), "★ 視角", SEP,
        ("show", "照片", "photo"), ("show", "範本", "template"), ("show", "flake", "flake"),
        ("show", "電極", "electrode"), ("show", "填色", "fill"), ("show", "髒東西", "dirt"), SEP,
        "⊟ 剖面", "◈ 3D", "◫ 第二個視窗", "◩ 參考圖…", "◧ 步驟欄", "⚙ 自訂工具列…"]),
    ("樣品", "對位、描 flake、外面的 flake、髒東西、厚度、Raman", [
        ("sub", "對位", ["⊛ 全部照片一鍵對位", "⊛ 自動對位這張", "◎ 用所有 marker 精修", "◎ 一步一步帶我對位"]),
        ("sub", "描 flake", ["✧ 魔術棒", "✏ 描多邊形", "⬚ 框選找 flake", "◐ 估厚度"]),
        ("sub", "外面的 flake", ["⌕ 自動找（這張照片）", "⌕ 全部照片一起找", "刪除全部外面的"]),
        ("sub", "髒東西", ["⌕ 找髒東西（這張照片）", "⌕ 全部照片找髒東西", SEP, "✧ 點一下標", "✏ 描髒東西", "✕ 點掉",
                         "全部拿掉"]),
        SEP, "⌗ 疊 Raman mapping", "▤ 圖層表…"]),
    ("繪圖", "矩形、多邊形、路徑、曲線、文字、打座標加形狀、區塊（像 KLayout 的 Box / Polygon / Path / Text / Instance）", [
        "▭ 矩形", "⬠ 多邊形", "〰 路徑", "∿ 曲線", "A 文字…", SEP, "⌨ 打座標…", "▣ 區塊…"]),
    ("電極", "沿長邊排 contact、contact 陣列、樣板、建議路線、製程規則", [
        "⟂ 沿長邊排", "⟂ 兩片一起排", "⇅ 換邊", "＋ contact 陣列", "▦ 樣板…", "✏ 自己畫電極", SEP,
        "⊹ 建議路線…", "清除路線", SEP, "⌕ 檢查製程規則"]),
    ("工具", "量距離、設計規則檢查、規則、變數、腳本、比較", [
        "⟷ 量距離", "⌧ 清尺規", SEP, "⌕ 設計規則檢查", "⌕ 規則…", "⌕ 檢查製程規則", SEP,
        "ƒ 變數…", "⌨ 腳本…", "⇄ 比較…"]),
    ("說明", "快捷鍵表、自己加快捷鍵", ["⌘ 快捷鍵", "⌘ 改快捷鍵…"]),
]
ACCEL = {"⇢ 換圖層…": "Ctrl+L", "⇩ 存檔": "Ctrl+S", "↶": "Ctrl+Z", "↷": "Ctrl+Y", "⤢ 全部": "F2", "⊟ 剖面": "X", "⟷ 量距離": "R",
         "⌘ 快捷鍵": "?"}
MODE_LETTER = {"▭ 矩形": "rect", "⬠ 多邊形": "poly", "〰 路徑": "path", "∿ 曲線": "curve", "A 文字…": "text",
               "⬚ 拖邊 / 點": "partial", "⌖ 移到座標": "moveto", "↦ 移動距離…": "moveby", "⟲ 旋轉…": "rotate", "⟷ 量距離": "measure",
               "⊟ 剖面": "section", "↖ 選取": "select", "✣ 移動": "move", "⬚ 局部": "partial"}


def _label(it):
    return it if isinstance(it, str) else it[1]


def _shown(it):
    return it if isinstance(it, str) else it[0]


def accel(pg, label):
    s = HK.seq_for(pg.app, KEY, label)
    if s:
        return s
    a = MODE_LETTER.get(label)
    if a:
        try:
            from .flake_more import key_map
            k = key_map(pg).get(a)
            if k:
                return k.upper()
        except Exception:                                  # noqa: BLE001
            pass
    return ACCEL.get(label, "")


def press(pg, label):
    """按頁面上那個按鈕：在別的步驟的面板裡 → 先切到那一步。"""
    b = HK.find_button(pg, label)
    if b is None:
        pg.app.status(f"找不到「{guide.norm(label)}」", "warn")
        return False
    panels = getattr(pg, "panels", None) or []
    name = str(b)
    for i, pn in enumerate(panels):
        if name.startswith(str(pn) + "."):
            if getattr(pg, "step", None) != i:
                pg.show_step(i)
            break
    if HK._disabled(b):
        HK.press(pg.app, pg, label, "選單")
        return False
    b.invoke()
    return True


def _lookup(pg):
    """按鈕文字 → 元件（打開選單時建一次；不要每一項都把整頁走一遍）。"""
    return {guide.norm(lab): w for lab, w in HK.buttons_of(pg)}


def _fill(pg, m, items, look=None):
    look = _lookup(pg) if look is None else look
    m.delete(0, "end")
    for it in items:
        if it is SEP:
            m.add_separator()
            continue
        if isinstance(it, tuple) and it[0] == "sub":
            sub = tk.Menu(m, tearoff=0)
            _fill(pg, sub, it[2], look)
            m.add_cascade(label=it[1], menu=sub)
            continue
        if isinstance(it, tuple) and it[0] == "show":
            v = getattr(pg, "vis_vars", {}).get(it[2])
            if v is not None:
                m.add_checkbutton(label=it[1], variable=v, command=pg._vis_changed)
            continue
        lab = _label(it)
        b = look.get(guide.norm(lab))
        st = "disabled" if b is None or HK._disabled(b) else "normal"
        m.add_command(label=guide.norm(_shown(it)) if not _shown(it).startswith(("↶", "↷", "◀", "▶")) else _shown(it),
                      accelerator=accel(pg, lab), state=st, command=lambda l=lab: press(pg, l))


def build(pg, parent):
    """選單列（放在工具列上面）。→ {名稱: (menubutton, menu)}"""
    from .widgets import WrapRow
    row = WrapRow(parent, bg=T.SUBTLE, padx=2)          # 窄的時候自動換行（不會被切掉）
    row.pack(fill="x", pady=(0, 3))
    pg.menus = {}
    for name, tip, items in MENUS:
        mb = tk.Menubutton(row, text=name, bg=T.SUBTLE, fg=T.TEXT, activebackground=T.CARD, activeforeground=T.TEXT,
                           font=T.font(10), relief="flat", bd=0, padx=8, pady=1, cursor="hand2", takefocus=0)
        m = tk.Menu(mb, tearoff=0, postcommand=lambda items=items, nm=name: _fill(pg, pg.menus[nm][1], items))
        mb.configure(menu=m)
        mb._tip_text = f"{name}：{tip}"
        row.add(mb)
        pg.menus[name] = (mb, m)
    return row


def all_labels():
    """選單裡每一個按鈕的文字（自我測試：每一項都要找得到按鈕）。"""
    out = []

    def walk(items):
        for it in items:
            if it is SEP:
                continue
            if isinstance(it, tuple) and it[0] == "sub":
                walk(it[2])
            elif isinstance(it, tuple) and it[0] == "show":
                continue
            else:
                out.append(_label(it))
    for _n, _t, items in MENUS:
        walk(items)
    return out
