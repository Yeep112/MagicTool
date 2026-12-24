"""開檔、選資料夾的提示：每個「選檔案 / 選資料夾 / 開啟 / 選圖…」可以讀什麼、檔案長什麼樣子、例子。

同一份說明用在四個地方（改這裡就全部一起改）：
  ‧ 滑鼠停在按鈕上：按鈕原本的一句話下面加「⇱ 可以讀：…」（attach(按鈕, 種類)）
  ‧ 開檔視窗：標題寫出可以讀什麼，檔案類型的名稱也寫清楚（ask_open / ask_dir）
  ‧ 讀不了的時候：錯誤訊息後面接「可以讀：…」（explain）
  ‧ 功能搜尋（F1）：打副檔名（dat、gwy、dxf、tiff…）就找得到可以開它的地方（search_items）
這個模組不在匯入時碰 Tk（數值測試也能用）。
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Hint:
    what: str                     # 一句話：可以讀什麼
    types: tuple = ()             # 開檔視窗的檔案類型 ((名稱, "*.a *.b"), …)；空 = 選資料夾或程式
    looks: str = ""               # 檔案（或資料夾）長什麼樣子
    example: str = ""             # 例子（檔名或資料夾）
    folder: str = ""              # 選資料夾時：會找哪些檔案
    cant: str = ""                # 讀不了的、要先轉的
    many: bool = False            # 可以一次選好幾個
    where: tuple = ()             # 功能搜尋：(頁面, 按鈕文字)


_PROGRAM = (("程式", "*.exe *.app"), )

HINTS = {
    "settings_pack": Hint(
        "Magic Tool 匯出的設定檔（.zip：設定、範本、釘選；不含金鑰和量測資料）",
        (("Magic Tool 設定（.zip）", "*.zip"),),
        looks="在狀態列按右鍵 →「匯出設定…」存出來的 zip",
        example="MagicTool_設定_20261222.zip",
        cant="別的 zip、整個資料夾壓縮的檔讀不了"),
    "any_data": Hint(
        "PPMS / SQUID 的 .dat、Raman 的 .txt .csv .wdf、AFM 的 .tiff .spm .gwy",
        (("量測檔", "*.dat *.txt *.csv *.wdf *.tiff *.tif *.spm *.gwy *.000 *.001 *.002 *.003"),),
        example="901_RT_cooldown.dat",
        cant="Excel 另存的檔、儀器的序列檔讀不了"),
    # ---------------------------------------------------------------- 量測頁
    "PPMS": Hint(
        "Quantum Design PPMS（MultiVu）存的 .dat 量測檔",
        (("PPMS 量測檔（.dat）", "*.dat"),),
        looks="開頭是 [Header]，中間一行 [Data]，下一行是欄位名稱（Temperature (K)、Bridge 1 Resistance…），"
              "下面是逗號分隔的數字",
        example="901_RT_cooldown.dat",
        folder="選資料夾：裡面的 .dat 都會列出來；勾「含子資料夾」連子資料夾一起找。混到 SQUID 的檔也沒關係，"
               "「種類」欄會標出來",
        cant="Excel 另存的檔、量測序列（.seq）讀不了",
        many=True, where=("PPMS", "選檔案")),
    "SQUID": Hint(
        "Quantum Design MPMS（SQUID）存的 .dat 量測檔",
        (("SQUID 量測檔（.dat）", "*.dat"),),
        looks="和 PPMS 一樣：[Header] → [Data] → 欄位名稱（Temperature (K)、Magnetic Field (Oe)、"
              "DC Moment (emu) 或 Moment (emu)）→ 逗號分隔的數字",
        example="901_MT_ZFC_1000Oe.dat",
        folder="選資料夾：裡面的 .dat 都會列出來；勾「含子資料夾」連子資料夾一起找。混到 PPMS 的檔也沒關係，"
               "「種類」欄會標出來",
        cant="Excel 另存的檔讀不了；請直接選儀器存的 .dat",
        many=True, where=("SQUID", "選檔案")),
    "afm_recipe": Hint(
        "AFM 處理紀錄（.afmrecipe.json）：整平、去刮痕的參數和量台階的方式（線 / 框的相對位置）",
        (("AFM 處理紀錄（.afmrecipe.json）", "*.afmrecipe.json"), ("JSON", "*.json")),
        looks="JSON 文字檔，裡面有 \"magic_afm_recipe\"、\"process\"（校正參數）、\"measure\"（怎麼量台階）",
        example="flake 台階.afmrecipe.json",
        where=("AFM", "☰ 處理紀錄…")),
    "flow": Hint(
        "Magic Tool 的處理流程檔（.magicflow.json）：哪一個分析＋全部參數；也可以選匯出結果的 result.json",
        (("處理流程（.magicflow.json）", "*.magicflow.json"), ("result.json", "*.json")),
        looks="JSON 文字檔，裡面有 \"magic_flow\"、\"analysis\"（分析名稱）、\"params\"（參數）、\"steps\"（步驟）",
        example="Raman_石墨烯 G _ 2D 峰.magicflow.json",
        cant="範本（★ 範本）存在這台電腦的設定裡，不是檔案；要分享請用「⇩ 存流程…」",
        where=("Raman", "⇱ 讀流程…")),
    "Raman": Hint(
        "Raman 光譜：兩欄數字的文字檔（.txt / .csv），或 Renishaw WiRE 的 .wdf；兩種都可以是 mapping",
        (("光譜（.txt / .csv / .wdf）", "*.txt *.csv *.wdf"),),
        looks="每一行兩個數字，用空白、Tab、逗號或分號分開都可以；上面有標題、說明文字也沒關係（會略過）；"
              "超過兩欄時用前兩欄。mapping：第一列是波數、之後每列「x y 強度…」（LabSpec），"
              "或每列「X Y 波數 強度」（WiRE）",
        example="901_G2D_532nm.txt",
        folder="選資料夾：裡面的 .txt、.csv、.wdf 都會列出來；勾「含子資料夾」連子資料夾一起找",
        cant="其他儀器軟體的原始檔（例如 .spe、WITec 的 .wip）要先在儀器軟體「匯出成文字檔」",
        many=True, where=("Raman", "選檔案")),
    "web_deck": Hint(
        "Magic Tool 做的網頁簡報（.html）：樣品頁「⇑ 做簡報」→「◍ 做成網頁簡報」做的（瀏覽器裡按 Ctrl+S 存過的也可以）",
        (("網頁簡報（.html）", "*.html"),),
        looks="用瀏覽器打開是一頁一頁的簡報（← → 翻頁、E 編輯）",
        example="901_製程報告.html",
        cant="PowerPoint（.pptx）、別的軟體做的網頁不行",
        where=("Samples", "⇑ 做簡報")),
    # ---------------------------------------------------------------- AFM
    "afm": Hint(
        "AFM 影像：Park Systems（XEI / SmartScan）存的 TIFF、Bruker NanoScope（.spm、.000 ~ .999），或 Gwyddion 的 .gwy",
        (("AFM 影像（Park TIFF、NanoScope、.gwy）", "*.tif *.tiff *.spm *.gwy"),),
        looks="Park 的檔名像「樣品_日期_通道_方向_編號」，會自動讀出樣品編號、日期、通道（Z Height…）；"
              "NanoScope 一個檔有好幾個通道，自動用 Height Sensor（沒有就用 Height）；選 .000 ~ .999 時，右下角的類型換成「所有檔案」",
        example="202_261014_Z_Height_Forward_009.tiff",
        folder="選資料夾：裡面的 .tif / .tiff / .spm / .000 ~ .999 / .gwy 都會列出來（可以只看 Height）",
        cant="一般的截圖 TIFF 沒有高度資料，讀不了；NanoScope 4 以前的檔、力曲線、其他廠牌請先用 Gwyddion 存成 .gwy",
        many=True, where=("AFM", "選檔案")),
    "afm_profile": Hint(
        "AFM line profile 的文字檔：Gwyddion「匯出文字」或 NanoScope Analysis 的 section 匯出",
        (("line profile 文字檔（.txt / .csv / .dat / .asc）", "*.txt *.csv *.dat *.asc"),),
        looks="兩欄一組（位置、高度），至少 10 行數字；一個檔有好幾條 profile 時就是好幾組欄位；上面的標題會略過",
        example="901_step_profile.txt",
        cant="AFM 影像本身（TIFF / .gwy）請到 AFM 頁量",
        many=True, where=("Etching", "＋ 新增紀錄")),
    # ---------------------------------------------------------------- Flake 定位
    "flake_design": Hint(
        "Flake 定位存的設計檔（.flake.json）",
        (("Flake 設計檔（.flake.json）", "*.flake.json"), ("JSON", "*.json")),
        looks="按「⇩ 存檔」存的檔，通常在樣品資料夾的 flake_design 裡面",
        example="901.flake.json",
        cant="DXF / GDS 版圖請用「選範本檔」；OM 照片請用「＋ 開啟照片」",
        where=("Flake", "⇱ 開啟")),
    "flake_template": Hint(
        "marker 範本的版圖：DXF 或 GDS",
        (("版圖（DXF / GDS）", "*.dxf *.gds *.gds2 *.gdsii"),),
        looks="畫 marker 和 pad 的那一份設計檔（AutoCAD、KLayout 存的都可以）",
        example="208a.dxf",
        cant="AutoCAD 的 .dwg 請先另存成 .dxf",
        where=("Flake", "選範本檔（DXF / GDS）")),
    "vector_import": Hint(
        "向量圖 SVG 或黑白圖片（PNG / JPG）：變成多邊形",
        (("SVG / 圖片", "*.svg *.png *.jpg *.jpeg *.bmp"),),
        looks="SVG：有填色的形狀（path、rect、circle、polygon）；圖片：黑色的部分變成形狀（白底黑字最好）",
        example="logo.svg、sample_id.png",
        where=("Flake", "⇱ 匯入 SVG / PNG…")),
    "figure_out": Hint(
        "設計圖（PDF / SVG）",
        (("PDF", "*.pdf"), ("SVG", "*.svg"))),
    "lyp": Hint(
        "KLayout 的圖層樣式檔（.lyp）：每一層的顏色、花紋、線型、群組",
        (("圖層樣式（.lyp）", "*.lyp"),),
        looks="KLayout「File → Save Layer Properties」存的那一個；匯出的也能在 KLayout 用「Load Layer Properties」開",
        example="layers.lyp",
        where=("Flake", "⇱ 匯入 .lyp")),
    "om_photo": Hint(
        "OM（光學顯微鏡）照片：JPG、PNG、TIFF、BMP",
        (("照片（JPG / PNG / TIFF / BMP）", "*.jpg *.jpeg *.png *.tif *.tiff *.bmp"),),
        looks="相機直接存的檔就可以；16 bit 的 TIFF、很大的照片也可以（在背景讀，不會卡住）",
        example="20250410_140104.jpg",
        cant="PDF、PPT 裡的照片要先另存成圖檔",
        many=True, where=("Flake", "＋ 開啟照片")),
    "om_tiles": Hint(
        "要拼接的 OM 照片（好幾張，互相要有重疊）：JPG、PNG、TIFF、BMP",
        (("照片（JPG / PNG / TIFF / BMP）", "*.jpg *.jpeg *.png *.tif *.tiff *.bmp"),),
        looks="同一個倍率、平台只有平移（沒有轉）；相鄰兩張至少重疊一成；順序不重要",
        example="tile_01.jpg、tile_02.jpg…",
        cant="倍率不同、轉過的照片拼不起來；全部都是空白基板（沒有特徵）的照片也很難對",
        many=True, where=("Flake", "◇ 拼接照片…")),
    "result_json": Hint(
        "Magic Tool 匯出結果資料夾裡的 result.json（記錄了分析、參數和來源檔）",
        (("匯出的結果（result.json）", "*.json"),),
        looks="「匯出結果」存的資料夾裡會有 figure.png、表格 CSV、result.txt 和 result.json",
        example="20261202_143015_R–T 與 Tc\\result.json",
        cant="範本檔、其他程式的 JSON 不行",
        where=("PPMS", "↻ 重現…")),
    "om_slot": Hint(
        "OM（光學顯微鏡）照片：JPG、PNG、TIFF、BMP、GIF",
        (("照片（JPG / PNG / TIFF / BMP / GIF）", "*.jpg *.jpeg *.png *.tif *.tiff *.bmp *.gif"),),
        looks="一格放一張；相機直接存的檔就可以",
        example="20250410_140104.jpg",
        cant="PDF、PPT 裡的照片要先另存成圖檔"),
    "engauge_csv": Hint(
        "flake 輪廓的 CSV：兩欄數字 x、y（設計圖的 µm 座標），例如 Engauge Digitizer 匯出的",
        (("輪廓 CSV（x, y µm）", "*.csv"),),
        looks="每一行一個點「x, y」，至少 3 點；標題列會略過。一個檔 = 一個輪廓，可以一次選好幾個；"
              "檔名有 hBN 的會當成上下層",
        example="graphene_1.csv",
        many=True, where=("Flake", "讀 CSV")),
    "contact_template": Hint(
        "contact 樣板檔（.json）：在這個視窗按「匯出…」存的",
        (("contact 樣板（.json）", "*.json"),),
        looks="別人分享給你的樣板也可以，裡面要有 contact 陣列的設定",
        example="Hall bar 6 端.json"),
    "export_dest": Hint(
        "匯出到哪個資料夾（DXF、GDS、CSV 都會放在這裡）",
        folder="預設 = 樣品資料夾裡的 flake_design；選了別的資料夾就放那裡"),
    "export_out": Hint(                                  # v0.49：匯出時選資料夾
        "要存到哪個資料夾（存出來的檔案都放在這裡）",
        folder="⚙ 設定 → 資料夾 可以關掉「匯出時問我存到哪裡」（直接存到預設的資料夾）"),
    "export_file": Hint(
        "要存成哪個檔案（資料夾、檔名都可以改）"),
    # ---------------------------------------------------------------- 樣品
    "samples_root": Hint(
        "樣品根目錄：放所有樣品資料夾的那一層（中間可以有專案資料夾）",
        looks="每顆樣品一個資料夾，裡面是「NN 步驟名稱」的子資料夾（01 Transfer、05 Lithography、06 Lift Off…），"
              "照片、量測檔放在子資料夾裡；照片檔名有日期會自動讀出",
        example="…\\00 Samples\\09 TaS2 project\\102\\05 Lithography",
        folder="選最上面那一層就好，底下的樣品會自動找出來（不會改到任何檔案）",
        where=("Samples", "選資料夾")),
    "samples_sheet": Hint(
        "製程紀錄試算表：下載的 .xlsx / .csv / .tsv（也可以在欄位直接貼 Google Sheet 網址）",
        (("試算表（.xlsx / .csv / .tsv）", "*.xlsx *.csv *.tsv"),),
        looks="一列一顆樣品：Status | Label | Type | Start Time | 之後每一格一步（例如 transfer、marker、"
              "plasma 40W 30sccm 30s）| 備註",
        example="Sample Tracking.xlsx",
        cant="舊版 Excel 的 .xls 請先另存成 .xlsx",
        where=("Samples", "⇓ 從試算表匯入")),
    "journal_files": Hint(
        "要附在日誌筆記上的檔案（照片、PDF、簡報…）：要放在 Synology 同步資料夾（樣品根目錄那一份）裡",
        (("照片、PDF", "*.png *.jpg *.jpeg *.tif *.tiff *.bmp *.pdf"), ("簡報、文件", "*.pptx *.docx *.xlsx *.txt *.md")),
        looks="只記檔案在同步資料夾裡的相對位置（每台電腦都打得開）；檔案本身不會被複製或上傳",
        example="00 Users\\01 Yeep\\Papers\\2026 graphene TaS2.pdf",
        cant="同步資料夾外面的檔案（例如下載資料夾）：先搬進同步資料夾再附",
        many=True),
    "service_account": Hint(
        "Google 服務帳號的金鑰（.json）",
        (("服務帳號金鑰（.json）", "*.json"),),
        looks="Google Cloud 下載的那一個 .json；只存在這台電腦，不要傳給別人、不要放到網路上"),
    "klayout": Hint(
        "KLayout 的程式",
        _PROGRAM,
        example="Windows：…\\KLayout\\klayout_app.exe；Mac：KLayout.app"),
    "autocad": Hint(
        "AutoCAD 的程式",
        _PROGRAM,
        example="C:\\Program Files\\Autodesk\\AutoCAD 20xx\\acad.exe"),
    "gwyddion": Hint(
        "Gwyddion 的程式",
        _PROGRAM,
        example="Windows：…\\Gwyddion\\bin\\gwyddion.exe；Mac：Gwyddion.app"),
    # ---------------------------------------------------------------- 設定
    "etch_log": Hint(
        "蝕刻紀錄檔（.csv）：Etching 頁的紀錄存在這裡",
        (("蝕刻紀錄（.csv）", "*.csv"),),
        looks="這個軟體建立的紀錄檔；沒有的話選一個新的位置，會自動建立",
        example="etch_rate_log.csv"),
    "etch_rates": Hint(
        "配方速率總表（.csv）：每個配方 × 材料的平均蝕刻率、筆數、狀態",
        (("CSV", "*.csv"),), example="配方速率總表.csv"),
    "folder": Hint("一個資料夾"),
}


def _exts(types):
    out = []
    for _, pats in types:
        for p in pats.split():
            e = p.lstrip("*")
            if e and e not in out and e != ".*":
                out.append(e)
    return out


def get(key):
    return HINTS.get(key) or HINTS["folder"]


def name(key):
    """短的名稱：「PPMS 量測檔（.dat）」「版圖（DXF / GDS）」；程式、資料夾用一句話的前半。"""
    h = get(key)
    if h.types and h.types[0][0] != "程式":
        return h.types[0][0]
    return h.what.split("：")[0]


def short(key):
    """一行：開檔視窗標題用。"""
    return name(key) + ("，可以多選" if get(key).many else "")


def text(key, folder=False):
    """滑鼠停上去的說明（幾行）。folder=True：這個按鈕是選資料夾。"""
    h = get(key)
    lines = [f"⇱ 可以讀：{h.what}"]
    if folder and h.folder:
        lines.append(h.folder)
    if h.looks:
        lines.append(f"長這樣：{h.looks}")
    if h.example:
        lines.append(f"例如：{h.example}")
    if h.cant:
        lines.append(f"不行：{h.cant}")
    return "\n".join(lines)


def card_text(keys):
    """說明卡片「⇱ 可以讀的檔案」：一種就寫完整；好幾種就一種一行。"""
    if len(keys) == 1:
        h = get(keys[0])
        parts = [h.what]
        for lab, v in (("", h.folder), ("長這樣：", h.looks), ("例如：", h.example), ("不行：", h.cant)):
            if v:
                parts.append(lab + v)
        return "\n".join(parts)
    out = []
    for k in keys:
        h = get(k)
        out.append(f"• {name(k)}" + (f"，例如 {h.example}" if h.example else "") + (f"\n   {h.looks}" if h.looks else ""))
    return "\n".join(out)


def exts_of(keys):
    out = []
    for k in keys:
        for e in _exts(get(k).types):
            if e not in out:
                out.append(e)
    return out


def explain(key):
    """讀不了的時候接在錯誤訊息後面。"""
    h = get(key)
    s = f"這裡可以讀：{h.what}"
    if h.cant:
        s += f"（{h.cant}）"
    return s


def filetypes(key):
    """開檔視窗的檔案類型：清楚的名稱 + 「所有檔案」。"""
    h = get(key)
    return [*h.types, ("所有檔案", "*.*")]


def search_items():
    """功能搜尋用：[(標題, 頁面, 說明, 關鍵字, 動作)]，打副檔名就找得到可以開它的地方。"""
    out = []
    for key, h in HINTS.items():
        if not h.where:
            continue
        page, button = h.where
        kw = " ".join(e.lstrip(".") for e in _exts(h.types)) + " 開檔 開啟 讀檔 格式 檔案 可以讀"
        out.append((f"{'開' if h.types else '選'} {name(key)}", page, h.what, kw, ("button", button)))
    return out


# ------------------------------------------------------------------------------------------- 接到介面（要 Tk）
def attach(widget, key, folder=False):
    """滑鼠停在這個按鈕上時，原本的說明下面加「⇱ 可以讀：…」。"""
    try:
        widget._file_hint = (key, bool(folder))
    except Exception:
        pass
    return widget


def hint_of(widget):
    v = getattr(widget, "_file_hint", None)
    if not v:
        return ""
    key, folder = v
    return text(key, folder)


def _mac_message(kw, msg):
    """Mac 的開檔視窗沒有標題列：說明放在視窗裡（-message 只有 Mac 有）。"""
    import sys
    if sys.platform == "darwin" and msg:
        kw.setdefault("message", msg)


def ask_open(key, parent, title, multiple=None, **kw):
    """開檔視窗：標題寫出可以讀什麼。multiple=None → 照這個種類可不可以多選。"""
    from tkinter import filedialog
    h = get(key)
    many = h.many if multiple is None else bool(multiple)
    full = f"{title}　｜　可以讀：{short(key)}" if h.types else title
    kw.setdefault("filetypes", filetypes(key))
    _mac_message(kw, f"可以讀：{h.what}" + (f"\n例如：{h.example}" if h.example else ""))
    fn = filedialog.askopenfilenames if many else filedialog.askopenfilename
    return fn(parent=parent, title=full, **kw)


def ask_dir(key, parent, title, inside=True, **kw):
    """選資料夾視窗：標題寫出要選哪一層。inside=True：資料夾裡要放這種檔案（量測頁、AFM）。"""
    from tkinter import filedialog
    h = get(key)
    desc = f"資料夾裡要有：{h.what}" if inside else h.what
    full = f"{title}　｜　{desc}" if h.what and h.what not in title else title
    _mac_message(kw, desc + (f"\n{h.folder}" if h.folder else ""))
    return filedialog.askdirectory(parent=parent, title=full, **kw)


def ask_save(key, parent, title, **kw):
    """另存視窗（例如設定裡的蝕刻紀錄 CSV）：標題寫出存的是什麼。"""
    from tkinter import filedialog
    h = get(key)
    kw.setdefault("filetypes", filetypes(key))
    _mac_message(kw, h.what)
    return filedialog.asksaveasfilename(parent=parent, title=f"{title}　｜　{h.what}", **kw)
