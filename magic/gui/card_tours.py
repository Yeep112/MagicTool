"""說明卡片的「▶ 帶我走一次」：每一張卡片講的功能，都可以一步一步亮起要按、要看的地方。

CARD_TOURS[頁面][卡片標題] = [步驟, …]；步驟和 guide.STEPS 一樣：(標題, 說明, 做完了沒(page, app), 要指的地方, 先做什麼(page))。
‧ 要指的地方：按鈕、勾選框、選項的文字（比對時去掉圖示），或 "@屬性.鍵.索引"（例如 "@data.tree"）。
‧ 做完了沒：按過那個按鈕就算（tips.mark_used 記的「用過的功能」）；看的、說明的步驟按「下一步」。
‧ 走到要打開小視窗（蝕刻精靈、匯出 PPT）的那一步：小視窗打開時自動接著在裡面帶（app.dialog_opened）。
‧ 這個模組不碰 Tk（pytest 可以直接檢查每一張卡片都有導覽）。
"""
from __future__ import annotations

from . import filehints as FH
from .guide import FLAKE_ALIGN_STEPS, _used


def _never(p, a):
    return False


def _click(scope, *labels):
    return lambda p, a: _used(a, scope, *labels)


def _alive(w):
    """小視窗開著沒。"""
    try:
        return w is not None and bool(w.winfo_exists())
    except Exception:                                        # noqa: BLE001（關掉了）
        return False


def _step(title, hint, targets, done=_never, before=None):
    return (title, hint, done, list(targets), before)


def _flake_step(i):
    def before(p):
        try:
            if getattr(p, "step", None) != i:
                p.show_step(i)
        except Exception:
            pass
    return before


def _afm_meas(mode):
    def before(p):
        try:
            if p.meas_var.get() != mode:
                p.meas_var.set(mode)
                p._meas_changed()
        except Exception:
            pass
    return before


def _sample_view(view):
    def before(p):
        try:
            p.set_view(view)
        except Exception:
            pass
    return before


def _to_page(key):
    def before(p):
        try:
            if getattr(p.app.current, "key", None) != key:
                p.app.segment.select(key)
        except Exception:
            pass
    return before


def _style_open(p):
    """打開圖的樣式列（圖的大小、字體在裡面）。"""
    try:
        if not p.right.view.get("style_open", False):
            p.right.toggle_style()
    except Exception:
        pass


def _pick(name):
    """「做完了沒」：左邊選了這個分析；「先做什麼」：幫你選好。"""
    def done(p, a):
        return getattr(getattr(p, "current", None), "name", None) == name

    def before(p):
        try:
            if getattr(getattr(p, "current", None), "name", None) != name:
                p.features.select(name)
        except Exception:
            pass
    return done, before


def _analysis_steps(name, hint, param_hint, params_target="@p_scroll"):
    done, before = _pick(name)
    return [_step(name, hint, [f"@features.cards.{name}.frame", "@features"], done=done),
            _step("參數", param_hint, [params_target], before=before),
            _step("看結果", "圖上面的結果卡片是最重要的幾個數字；下面的結果文字有細節、警告", ["@right.card_row", "@right.head_cv"],
                  before=before)]


# ---------------------------------------------------------------------------------------------- 每一頁都有的
def _hint_card(key):
    return [
        _step("滑鼠停在按鈕上", "任何按鈕停 0.5 秒會說明它做什麼；還不能按時會說要先做什麼", ["指給我看", "❏ 看說明"]),
        _step("提示列：下一步", "上面這一列寫著下一步要做什麼；「指給我看」閃一下要按的地方", ["指給我看", "❏ 看說明"]),
        _step("❏ 看說明", "直接翻到下一步那一張說明卡片（有圖、有例子）", ["❏ 看說明"]),
        _step("⌕ 我想要…", "打幾個字（例如「厚度」「DXF」）找功能，點了直接帶你去（F1 或 Ctrl+K）",
              ["⌕ 我想要"], done=_click("App", "⌕ 我想要")),
        _step("▶ 帶我走一次", "用範例資料把這一頁的基本流程走一次", ["▶ 帶我走一次"]),
    ]


def _file_steps(items):
    """「⇱ 可以讀的檔案」：一個開檔的地方一步。items = [(filehints 種類, 要指的地方, 先做什麼)]"""
    out = []
    for kind, targets, before in items:
        h = FH.get(kind)
        hint = h.what + (f"；例如 {h.example}" if h.example else "") + (f"。{h.cant}" if h.cant else "")
        out.append(_step(FH.name(kind), hint, targets, before=before))
    return out


# ---------------------------------------------------------------------------------------------- 量測頁
def _meas_tours(key):
    file_kind = key if key in FH.HINTS else "PPMS"
    zoom = [_step("在圖上放大", "滑鼠移到圖上，按住 Ctrl（Mac 是 ⌘）轉滾輪：以滑鼠指的地方放大縮小；縮回原本大小就停",
                  ["@right.canvas_w"]),
            _step("回到初始", "放大、拖過圖例之後想回到原本的樣子：按「↺ 回到初始」", ["↺ 回到初始"])]
    save = [_step("存圖（Ctrl+S）", "存成圖片到輸出資料夾（設定裡可以改格式）", ["存圖"], done=_click(key, "存圖")),
            _step("匯出結果（Ctrl+E）", "圖、表格 CSV、結果文字一起存（寫論文時可以重現）", ["匯出結果"],
                  done=_click(key, "匯出結果")),
            _step("輸出資料夾", "存好的檔案都在這裡，按一下打開", ["@app.out_btn", "⇱ 輸出資料夾"])]
    if key == "Etching":
        return {
            "⇱ 可以讀的檔案": _file_steps([("afm_profile", ["＋ 新增紀錄"], None), ("om_slot", ["＋ 新增紀錄"], None)]),
            "新增紀錄": [_step("＋ 新增紀錄", "打開精靈：蝕刻前後的高度、時間一步一步填，速率自動算；打開後會接著在精靈裡帶",
                               ["＋ 新增紀錄"], done=_click(key, "＋ 新增紀錄"))],
            "精靈的導覽": [_step("打開精靈", "按「＋ 新增紀錄」；精靈右上角也有「▶ 帶我走一次」（這次會自動接著帶）",
                                 ["＋ 新增紀錄"], done=_click(key, "＋ 新增紀錄"))],
            "自動暫存": [_step("精靈會自動暫存", "填到一半每 8 秒自動暫存；閃退或直接關掉，下次開啟按「復原」數字就回來（不用做什麼）",
                               ["＋ 新增紀錄"])],
            "AFM 台階": [_step("到 AFM 頁量台階", "AFM 頁量好厚度後按「→ 蝕刻精靈…」，台階高度自動填進精靈的欄位",
                               ["@app.pages.AFM.send_btn"], before=_to_page("AFM"))],
            "實際樣品（光阻還在）": [_step("＋ 新增紀錄", "打開精靈，最上面的「樣品情境」選「實際樣品」；左邊的圖會換成蝕刻前 / 後的剖面",
                                       ["＋ 新增紀錄"], done=_click(key, "＋ 新增紀錄"))],
            "計算過程": [_step("∑ 計算過程", "在紀錄表選一筆，按這個：每個算法各自一塊（示意圖 + 計算過程，點標題展開）",
                             ["∑ 計算過程"], done=_click(key, "∑ 計算過程"))],
            "推導動畫": [_step("＋ 新增紀錄", "打開精靈選「實際樣品」，左上「▶ 這個算法怎麼算」按一下就自動播完"
                                           "（先介紹每個量的物理意義、為什麼要它，再推導）；測試片是「▶ 這個量法怎麼算」",
                             ["＋ 新增紀錄"], done=_click(key, "＋ 新增紀錄"))],
            "看紀錄": [_step("紀錄表", "中間是所有蝕刻紀錄；點一筆看細節、修改", ["@data.tree"]),
                       _step("資料來源", "選本機 CSV、Google Sheet，或範例資料（唯讀）", ["@data.source_cb"]),
                       _step("重新讀", "別人剛新增紀錄：按「↻」重新讀一次", ["↻"])],
            "看趨勢": [_step("左邊選分析", "蝕刻速率趨勢、多時間線性擬合、條件比較（平均 ± 標準差）", ["@features"]),
                       _step("出圖", "選好按「▶ 繪圖」（勾了自動重畫就會自己畫）", ["▶ 繪圖"], done=_click(key, "▶ 繪圖"))],
            "重現以前的圖": _repro_steps(key),
            "管制圖": _analysis_steps("管制圖（製程穩定度）", "左邊選「管制圖（製程穩定度）」，紀錄表選同一個配方的紀錄",
                                      "用前幾筆當基準算 ±3σ、每組至少幾筆"),
            "反推蝕刻時間": _analysis_steps("反推蝕刻時間", "左邊選「反推蝕刻時間」，紀錄表選同一個配方的紀錄",
                                            "目標深度 (nm)、只用最近幾筆、起始延遲 t₀（空白 = 自動）"),
            "沒網路的時候（離線）": [
                _step("紀錄先存本機", "「＋ 新增紀錄」寫的紀錄一定先存進本機 CSV；沒網路時 Google Sheet 那份排進待送清單，連上網路自動補送",
                      ["＋ 新增紀錄"]),
                _step("☁ 待送", "右上角「☁ N 筆待送」（有待送的才出現）：按一下看清單、「⇪ 現在送出」",
                      ["@app.offline.badge", "⚙ 設定", "⚙"]),
                _step("離線模式", "⚙ 設定 →「連線與更新」勾「離線模式」：網路不穩時打開，不自動連網；按 ☁「⇪ 現在送出」或關掉時才送",
                      ["⚙ 設定", "⚙"], done=_click("App", "⚙ 設定", "⚙"))],
            "配方速率總表": [
                _step("▮ 速率總表", "每個配方 × 材料一格：最近 5 筆的平均 ± 標準差、筆數，⚠ = 最近一筆偏離平均",
                      ["▮ 速率總表", "@data"], done=_click(key, "▮ 速率總表")),
                _step("點一格", "下面列出那一格的每一筆紀錄和管制圖；「開管制圖」在主畫面打開，「匯出 CSV」存整張表",
                      ["▮ 速率總表", "@data"])],
        }
    out = {
        "⇱ 可以讀的檔案": _file_steps([(file_kind, ["選資料夾"], None), (file_kind, ["選檔案"], None)]),
        "選資料": [_step("選資料夾", "選放量測檔的資料夾，裡面認得的檔案會列在下面", ["選資料夾"],
                         done=_click(key, "選資料夾", "先用範例資料試試看")),
                   _step("◷ 最近", "最近開過的資料夾點一下就開", ["@data.recent_btn"]),
                   _step("選檔案", "清單裡點一個檔；按住 Ctrl / Shift 可以選好幾個疊在一起比", ["@data.tree"])],
        "選分析": [_step("左邊選功能", "快速檢視、參數萃取、批次比較：點一個，右邊就出圖", ["@features"]),
                   _step("調參數、出圖", "中間下面是這個功能的參數，改了按「▶ 繪圖」（勾了自動重畫就會自己畫）", ["▶ 繪圖"],
                         done=_click(key, "▶ 繪圖"))],
        "存圖、匯出": save,
        "Ctrl + 滾輪放大": zoom,
        "整批跑、分析範本": [
            _step("★ 範本", "把現在的分析＋參數存成範本；之後在這裡一鍵套用", ["@tpl_btn"]),
            _step("▥ 整批…", "同一個分析＋參數套到資料夾裡每個檔案，結果接成一張摘要表（打開後按「▶ 開始」）", ["@batch_btn"],
                  done=_click(key, "▥ 整批…"))],
        "復原、進階設定": [
            _step("↶ 復原", "改錯參數按這裡（或 Ctrl+Z）退回；Ctrl+Y 重做", ["@undo_btn"]),
            _step("進階設定", "比較少改的參數收在下面的「▸ 進階設定」，改過幾項會寫在標題上", ["@p_scroll"])],
        "處理方法（論文用）": [
            _step("☰ 複製方法", "複製一段英文方法敘述（可以直接貼進論文），附參數、檔案、軟體版本", ["@right.method_btn"]),
            _step("匯出結果", "匯出的資料夾裡會多一個方法.txt", ["匯出結果"])],
    }
    if key in ("PPMS", "SQUID"):
        out["量測中即時看"] = [_step("≈ 即時更新", "勾起來：選的 .dat 檔有新的資料就自動重畫（每 4 秒看一次）", ["@live_chk"])]
    out["重現以前的圖"] = _repro_steps(key)
    out["色盲友善配色"] = [_step("⚙ 設定", "⚙ 設定 → 外觀 →「曲線配色」：預設色盲友善（Okabe–Ito），也可以換回舊的鮮豔配色",
                                  ["⚙ 設定", "⚙"], done=_click("App", "⚙ 設定", "⚙"))]
    out["一句話說結論（簡單模式）"] = [
        _step("☆ 簡單 / ☰ 完整", "點一下換成「☆ 簡單」：圖上面會出現一句話的結論", ["@app.mode_btn"], done=lambda p, a: p.app.ui_simple()),
        _step("▸ 詳細數字", "點結論那一塊：打開 / 收起詳細數字和提醒", ["@right.band", "@right.canvas_w"])]
    out["圖上的字換成英文"] = [
        _step("◐ 圖標題與樣式", "打開圖的樣式列", ["@right.style_btn"]),
        _step("圖上的字", "選 English：標題、軸、圖例都換成英文，介面還是中文（存圖小視窗也可以選）", ["@right.lang_cb"],
              done=lambda p, a: p.right.lang_var.get() == "English", before=_style_open)]
    out["圖卡（貼到 LINE、投影片）"] = [
        _step("⇩ 結果 ▾", "打開選單，選「▣ 圖卡…」", ["⇩ 結果 ▾", "⇩ ▾"], done=lambda p, a: _alive(getattr(p, "_card_dlg", None))),
        _step("形狀、字", "左邊選直的（LINE）或橫的 16:9（投影片），標題和一句話可以改；右邊就是做出來的樣子", ["⇩ 結果 ▾", "⇩ ▾"]),
        _step("⧉ 複製 / ⇩ 存成 PNG…", "Windows 按「⧉ 複製」直接貼上；或存成 PNG", ["⇩ 結果 ▾", "⇩ ▾"])]
    out["期刊尺寸、結果卡片"] = [
        _step("◐ 圖標題與樣式", "打開圖的樣式列（圖的大小、字體在這裡）", ["@right.style_btn"]),
        _step("圖的大小", "選「期刊單欄 89 mm」「期刊 1.5 欄」（120 mm）「期刊雙欄 183 mm」：字自動換成 7 pt，存圖就是實際大小",
              ["@right.size_cb"], done=lambda p, a: p.right.journal() is not None, before=_style_open),
        _step("結果卡片", "圖上面列出這次最重要的幾個數字（畫好圖才會出現）", ["@right.card_row", "@right.head_cv"])]
    out.update(_extra_meas(key))
    return out


def _repro_steps(key):
    return [_step("↻ 重現…", "選以前「匯出結果」資料夾裡的 result.json：同樣的檔案、分析、參數重畫一次（檔案改過會提醒）",
                  ["@repro_btn", "↻ 重現…"], done=_click(key, "↻ 重現…")),
            _step("匯出結果", "要能重現：先用「匯出結果」存一次（資料夾裡會有 result.json）", ["匯出結果"])]


def _geom_set(p, a):
    try:
        return p.panel().values().get("geom", "電阻 R") != "電阻 R"
    except Exception:
        return False


def _custom_fit(key):
    return _analysis_steps("自訂公式擬合", "左邊選「自訂公式擬合」（參數萃取那一組）",
                           "選 X / Y 欄位；「範本」挑常用的公式，或選「自己打公式」在「公式」打、"
                           "「參數」一行一個 A = 1e-3 [0, 1]（Ea = 100 固定）；下面畫殘差，匯出結果時參數進 result.json")


def _extra_meas(key):
    """0.17 的分析：每一張卡片 = 選那個分析 → 參數 → 看結果。"""
    if key == "PPMS":
        return {
            "自訂公式擬合": _custom_fit(key),
            "R–H：磁阻與 Hall": _analysis_steps("R–H：磁阻與 Hall", "左邊選「R–H：磁阻與 Hall」（來回掃的 R–H 檔）",
                                                 "選 Rxx、Rxy 欄位；有磁滯選「上升 / 下降支分開」；填寬 W、長 L 算遷移率"),
            "Hc2 相圖、GL 擬合": _analysis_steps("Hc2(T) 相圖與 GL 擬合", "左邊選「Hc2(T) 相圖與 GL 擬合」，選好幾條不同磁場的 R–T",
                                                  "資料是 R–T 或 R–H、判斷標準 50 / 90 / 10% Rn、磁場方向（垂直 / 平行）"),
            "BKT 轉變": _analysis_steps("BKT 轉變（2D 超導）", "左邊選「BKT 轉變（2D 超導）」",
                                        "用 R–T（Halperin–Nelson）或 I–V（V ∝ I^α）；R–T 的擬合範圍用 R/Rn 設"),
            "片電阻、電阻率": [_step("R–T 與 Tc", "左邊選「R–T 與 Tc」（R–H 也有一樣的設定）",
                                     ["@features.cards.R–T 與 Tc.frame", "@features"], done=_pick("R–T 與 Tc")[0]),
                               _step("幾何", "「幾何」選片電阻 R□ 或電阻率 ρ，下面填寬、長（電阻率再填厚度）", ["@p_scroll"],
                                     before=_pick("R–T 與 Tc")[1], done=_geom_set)],
        }
    if key == "SQUID":
        return {
            "自訂公式擬合": _custom_fit(key),
            "換算 emu/g、χ": [_step("M–T 與 Tc", "左邊選「M–T 與 Tc」（M–H 迴線也有一樣的設定）",
                                    ["@features.cards.M–T 與 Tc.frame", "@features"], done=_pick("M–T 與 Tc")[0]),
                              _step("換算", "「換算」選 emu/g、emu/cm³ 或 χ；質量自動讀檔頭，沒有就填質量 (mg)", ["@p_scroll"],
                                    before=_pick("M–T 與 Tc")[1])],
            "扣基板背景": _analysis_steps("扣基板背景", "左邊選「扣基板背景」，樣品和基板兩個檔一起選（按住 Ctrl）",
                                          "背景檔名的關鍵字（預設 bg、substrate、基板）、背景要不要縮放、扣完要不要找 Tc"),
            "超導體積分率": _analysis_steps("超導體積分率（ZFC / FC）", "左邊選「超導體積分率（ZFC / FC）」",
                                            "樣品形狀、長 × 寬 × 高（mm，磁場沿著高）；退磁因子 N 自動算"),
            "Curie–Weiss 擬合": _analysis_steps("Curie–Weiss 擬合", "左邊選「Curie–Weiss 擬合」",
                                                "擬合的溫度範圍（避開低溫的磁有序）、要不要加 χ0、莫耳質量"),
        }
    if key == "Raman":
        return {
            "處理流程（存檔分享）": [
                _step("處理流程", "參數上方這一排是處理的步驟（去宇宙射線 → Si 校正 → 平滑 → 背景 → 擬合），點一格跳到那個設定",
                      ["@flow", "@p_scroll"], before=_pick("石墨烯 G / 2D 峰")[1]),
                _step("⇩ 存流程…", "把這串步驟和參數存成 .magicflow.json，傳給同學", ["@flow.save_b", "⇩ 存流程…"],
                      done=_click(key, "⇩ 存流程…"), before=_pick("石墨烯 G / 2D 峰")[1]),
                _step("⇱ 讀流程…", "讀同學給的流程檔（或以前匯出的 result.json），參數一次套好", ["@flow.load_b", "⇱ 讀流程…"],
                      before=_pick("石墨烯 G / 2D 峰")[1])],
            "前處理：校正、去宇宙射線": [
                _step("石墨烯 G / 2D 峰", "左邊選「石墨烯 G / 2D 峰」（找峰、背景扣除也有一樣的設定）",
                      ["@features.cards.石墨烯 G / 2D 峰.frame", "@features"], done=_pick("石墨烯 G / 2D 峰")[0]),
                _step("前處理", "勾「自動去除宇宙射線」「用 Si 520.7 cm⁻¹ 校正位移」", ["@p_scroll"],
                      before=_pick("石墨烯 G / 2D 峰")[1])],
            "應變 / 摻雜分解": _analysis_steps("應變 / 摻雜分解（ωG–ω2D）", "左邊選「應變 / 摻雜分解（ωG–ω2D）」，選好幾條光譜",
                                               "雷射波長（原點自動換算）；係數在進階設定可以改"),
            "材料資料庫、層數": _analysis_steps("材料峰分析（選材料）", "左邊選「材料峰分析（選材料）」",
                                                "「材料」選 MoS₂、WSe₂、NbSe₂、hBN…；雷射波長；量測設定（厚度校正用）") + [
                _step("▥ 材料資料庫", "看每個材料的峰位、層數規則；可以加自己的材料、改峰位", ["▥ 材料資料庫"],
                      done=_click(key, "▥ 材料資料庫"))],
            "厚度（強度比）": [
                _step("材料峰分析", "先用「材料峰分析（選材料）」畫 AFM 量過的 flake 光譜（要看得到 Si 520.7）",
                      ["@features.cards.材料峰分析（選材料）.frame", "@features"], done=_pick("材料峰分析（選材料）")[0]),
                _step("⟷ 厚度校正", "選一條光譜、填 AFM 厚度加一點；同一個材料、量測設定加 2–3 點以後就會換算厚度",
                      ["⟷ 厚度校正"], done=_click(key, "⟷ 厚度校正"))],
            "Raman mapping": _analysis_steps("Raman mapping（分布圖）", "左邊選「Raman mapping（分布圖）」，選一個 mapping 檔",
                                             "材料、要畫什麼（峰位、層數、應變…）、訊號門檻；在分布圖上點一下看那一點的光譜"),
            "線掃描、深度、時間序列": _analysis_steps("線掃描 / 序列（色圖）", "左邊選「線掃描 / 序列（色圖）」，選一個線掃描或深度的 .wdf",
                                             "「追蹤的峰」填範圍（空白 = 自動）、下面畫峰位、強度還是寬度"),
            "mapping 的區域、層數、底圖": _analysis_steps("Raman mapping（分布圖）", "左邊選「Raman mapping（分布圖）」，選一個 mapping 檔",
                                                         "「只看哪幾類」（例如 1 層）、「底圖」（OM 照片）；在分布圖上按住拖一圈 = 區域"),
            "偏振": _analysis_steps("偏振（XX / XY、角度）", "左邊選「偏振（XX / XY、角度）」，選 XX / XY 一對或一組角度的檔",
                                    "材料、資料是 XX / XY 還是角度掃描（自動看檔名）、強度用面積或高度"),
            "Voigt、層數參考": [
                _step("石墨烯 G / 2D 峰", "左邊選「石墨烯 G / 2D 峰」", ["@features.cards.石墨烯 G / 2D 峰.frame", "@features"],
                      done=_pick("石墨烯 G / 2D 峰")[0]),
                _step("峰形", "「峰形」選 Voigt（pseudo-Voigt）", ["@p_scroll"], before=_pick("石墨烯 G / 2D 峰")[1]),
                _step("層數參考", "結果卡片、結果文字附層數參考（只是參考）", ["@right.card_row", "@right.head_cv"],
                      before=_pick("石墨烯 G / 2D 峰")[1])],
        }
    return {}


# ---------------------------------------------------------------------------------------------- AFM
def _afm_tours():
    k = "AFM"
    return {
        "⇱ 可以讀的檔案": _file_steps([("afm", ["選資料夾"], None), ("afm", ["選檔案"], None)]),
        "開啟 TIFF": [_step("選資料夾 / 選檔案", "選放 AFM 檔的資料夾（或只選幾個檔）", ["選資料夾", "選檔案"],
                            done=_click(k, "選資料夾", "選檔案")),
                      _step("點一個檔", "清單裡點一個檔就開；檔名 202_261014_… 會自動讀出樣品、日期", ["@tree"],
                            done=lambda p, a: getattr(p, "img", None) is not None),
                      _step("只看高度", "勾著就只列高度通道（Z Height）", ["只顯示高度（Z Height）"])],
        "校正": [_step("平面校正", "平面、三點、多項式…和 Gwyddion 一樣", ["@combo_w.level"]),
                 _step("逐行校正", "去掉每一列的高低差（中位數最常用）", ["@combo_w.rows"]),
                 _step("遮罩", "遮罩 = flake 的範圍，不參與校正；可以調門檻、外擴", ["@combo_w.mask"]),
                 _step("去刮痕、歸零", "去掉掃描的刮痕；歸零選基板 = 0", ["去刮痕（Remove scars）", "@combo_w.zero"])],
        "line profile 與台階": [
            _step("選 Line profile", "量測方法選「Line profile」", ["Line profile"],
                  done=lambda p, a: p.meas_var.get() == "line"),
            _step("拉一條線", "在影像上拖一條線；拖兩端圓點拉長、轉方向，拖中間平移", ["@canvas_w"], before=_afm_meas("line")),
            _step("線寬、台階判斷", "線寬 = 取平均的寬度；線寬和台階判斷都在「▸ 線寬、座標、台階判斷」裡，選「兩側基板拉成水平」最穩",
                  ["@width_spin", "@lineadv_btn", "@step_cb"], before=_afm_meas("line")),
            _step("扣掉基準線", "左右基板拉平再看 profile", ["profile 扣掉基準線（左右基板拉平再看）"], before=_afm_meas("line"))],
        "平台框選（最準）": [
            _step("選平台框選", "量測方法選「平台框選（高度差）」", ["平台框選（高度差）"],
                  done=lambda p, a: p.meas_var.get() == "boxes"),
            _step("框基板（藍）", "下一個框選「基板」，在 flake 旁邊框幾塊乾淨的基板", ["@box_radios.sub"], before=_afm_meas("boxes")),
            _step("框 flake（紅）", "下一個框選「flake」，框在要量的那一層上；高度 = 紅框 − 藍框", ["@box_radios.top"],
                  before=_afm_meas("boxes")),
            _step("去傾斜", "兩個以上基板框時，用它們擬合平面去傾斜", ["用基板框擬合平面（去傾斜；要兩個以上基板框）"],
                  before=_afm_meas("boxes")),
            _step("整理框", "點一下選取；可以刪掉、基板 ↔ flake 對調、全部清除", ["刪除選取的", "選取的：基板 ↔ flake"],
                  before=_afm_meas("boxes"))],
        "自動框": [_step("選平台框選", "量測方法選「平台框選（高度差）」", ["平台框選（高度差）"],
                         done=lambda p, a: p.meas_var.get() == "boxes"),
                   _step("✧ 自動框…", "依遮罩自動框基板和 flake，先畫虛線、列出預估高度", ["✧ 自動框…"],
                         done=_click(k, "✧ 自動框…"), before=_afm_meas("boxes")),
                   _step("套用", "看預估高度，按「✓ 套用」（或「＋ 加到現有的框」）；套用後還可以拖", ["✓ 套用", "✧ 自動框…"],
                         before=_afm_meas("boxes"))],
        "量測紀錄": [_step("⇩ 存這次量測", "把檔案、方法、線或框、校正參數和結果存起來", ["⇩ 存這次量測"],
                           done=_click(k, "⇩ 存這次量測")),
                     _step("比較、還原", "選一筆按「↺ 還原」（或連點兩下）", ["@htree", "↺ 還原"]),
                     _step("自動還原", "重開同一個檔案時，自動還原上次的線和框", ["重開同一個檔案時還原上次的線和框"])],
        "正反方向平均": [_step("勾這個", "有同一次掃描的 Forward / Backward 時，同樣的線或框兩個都量、取平均",
                               ["同時量另一個方向（Forward / Backward）取平均"])],
        "平行線": [_step("平行線條數", "設成 5：一次拉 5 條平行線；間距空白 = 自動", ["@nlines_spin"], before=_afm_meas("line")),
                   _step("看結果", "每條一個值，給出平均 ± 標準差", ["@res_box"], before=_afm_meas("line"))],
        "Ctrl + 滾輪放大": [_step("在影像上放大", "按住 Ctrl（Mac 是 ⌘）轉滾輪：以滑鼠指的地方放大縮小；縮回原本大小就停",
                                  ["@canvas_w"])],
        "厚度分布圖": [_step("選厚度分布圖", "量測方法選「厚度分布圖」", ["厚度分布圖"], done=lambda p, a: p.meas_var.get() == "map"),
                       _step("看圖", "最厚 ▲、最薄 ▼、最接近平均 ●：頂面不平時看哪裡最適合量", ["@canvas_w"], before=_afm_meas("map"))],
        "三點校正": [_step("平面校正選三點", "平面校正選「三點」", ["@combo_w.level"],
                           done=lambda p, a: p._val("level") == "three"),
                     _step("拖綠色十字", "在影像上拖三個綠色十字（或在表格打座標）；每一點取平均半徑內的平均", ["重新點三點", "@canvas_w"])],
        "寫入樣品、送到蝕刻": [_step("✍ 寫入樣品…", "量到的厚度寫進樣品紀錄（AFM 那一步）", ["✍ 寫入樣品…"],
                                     done=_click(k, "✍ 寫入樣品…")),
                               _step("→ 蝕刻精靈…", "台階高度送到 Etching 的精靈", ["→ 蝕刻精靈…"]),
                               _step("匯出", "影像和 profile 存成 PNG、數字存成 CSV", ["▨ 匯出 PNG", "▦ 匯出 CSV"]),
                               _step("在 Gwyddion 開啟", "想用 Gwyddion 再處理：直接打開（也可以開處理後的）", ["在 Gwyddion 開啟"])],
        "粗糙度、顆粒": [
            _step("選粗糙度、顆粒", "量測方法選「粗糙度、顆粒」", ["粗糙度、顆粒"], done=lambda p, a: p.meas_var.get() == "rough"),
            _step("範圍", "框起來的區域、基板（遮罩外）、flake 上（遮罩內）或整張；選「框」時在影像上拖拉畫框",
                  ["@rough_cbs.0"], before=_afm_meas("rough")),
            _step("顆粒門檻", "自動（Otsu，至少 3 倍雜訊）或自己打 nm；可以分開黏在一起的、改找凹洞", ["@rough_cbs.1"],
                  before=_afm_meas("rough")),
            _step("看結果", "Sq 和顆粒數在最上面；影像上黃色外框 = 顆粒；匯出 CSV 有每個顆粒的面積、高度",
                  ["@res_box"], before=_afm_meas("rough"))],
        "論文用圖、色盤": [
            _step("色盤", "afmhot、gray、cividis、viridis…（cividis、viridis 色盲也看得清楚）", ["@cmap_cb"]),
            _step("≣ 論文用圖", "存一張有比例尺、色條、pt 字的影像（600 dpi PNG ＋ PDF）", ["≣ 論文用圖"],
                  done=_click(k, "≣ 論文用圖"))],
        "PSD / 自相關、3D": [
            _step("↗ PSD / 自相關", "功率譜密度、自相關函數：看表面起伏的特徵長度（另外開一個視窗）", ["↗ PSD / 自相關"],
                  done=_click(k, "↗ PSD / 自相關")),
            _step("◈ 3D 高度", "3D 高度分析：拖曳旋轉、高度平面、兩點高度差（另外開一個視窗）", ["◈ 3D 高度"],
                  done=_click(k, "◈ 3D 高度"))],
        "3D 高度分析": [
            _step("◈ 3D 高度", "打開 3D 視窗：拖曳旋轉、Shift + 拖曳平移、滾輪縮放、雙擊回到初始；斜看 / 正上方 / 側面一鍵切換",
                  ["◈ 3D 高度"], done=_click(k, "◈ 3D 高度")),
            _step("高度平面", "視窗右邊「✧ 自動找台階」：平面放在基板和 flake 的分界，寫出台階高度、平面以上的面積和體積；"
                             "點表面兩下量高度差", ["◈ 3D 高度"]),
            _step("存圖、旋轉 GIF", "視窗下面「⇩ 存圖…」（2 倍解析度）、「◩ 存旋轉 GIF…」（簡報用）", ["◈ 3D 高度"])],
        "處理紀錄（套到整批）": [
            _step("先處理好一張", "校正（整平、去刮痕）和量台階（線、框或直方圖）先在這一張調好", ["@canvas_w"]),
            _step("☰ 處理紀錄…", "把剛剛的步驟記成一條紀錄：存檔分享、讀同學的紀錄、一鍵套到整個資料夾（每張的台階 + summary.csv）",
                  ["☰ 處理紀錄…", "@canvas_w"], done=_click(k, "☰ 處理紀錄…"))],
        "整批粗糙度": [_step("▥ 整批粗糙度", "目前資料夾裡的每個檔案都用現在的校正算 Sa、Sq、Sz（背景跑），存成 summary.csv ＋ 縮圖",
                             ["▥ 整批粗糙度"], done=_click(k, "▥ 整批粗糙度"))],
        "層數、台階擬合": [
            _step("選 Line profile", "量測方法選「Line profile」，拉一條跨過台階的線", ["Line profile"],
                  done=lambda p, a: p.meas_var.get() == "line"),
            _step("看結果", "結果多了層數換算（hBN 0.333 nm、石墨烯 0.335 nm 一層）和台階函數擬合的高度", ["@res_box"],
                  before=_afm_meas("line"))],
        "結果在最上面、復原": [
            _step("結果", "量到的結果固定在最上面，「▾ 全部」看細節", ["@res_box"]),
            _step("校正摘要", "校正平常收起來；點這一行（或「▸ 展開」）看每一步", ["@log_lab"]),
            _step("↶ 復原", "拉錯線、框錯了按這裡（或 Ctrl+Z）退回；Ctrl+Y 重做", ["@undo_btn"])],
    }


# ---------------------------------------------------------------------------------------------- Flake 定位
def _flake_tours():
    k = "Flake"
    return {
        "⇱ 可以讀的檔案": _file_steps([("flake_template", ["選範本檔（DXF / GDS）"], _flake_step(0)),
                                        ("om_photo", ["＋ 開啟照片"], _flake_step(1)),
                                        ("flake_design", ["⇱ 開啟"], None),
                                        ("engauge_csv", ["讀 CSV…"], _flake_step(2))]),
        "版圖：放好範本": [
            _step("貼上平台座標表", "顯微鏡平台的座標表（晶片左下角、樣品），會算出樣品在晶片上的位置", ["⊙ 貼上平台座標表…"],
                  before=_flake_step(0)),
            _step("選範本檔", "選 208a 之類的 marker 範本（DXF / GDS）", ["選範本檔（DXF / GDS）"],
                  done=_click(k, "選範本檔（DXF / GDS）"), before=_flake_step(0)),
            _step("範本中心", "預設是 500 µm 視野框中心；不對就按「用視野框中心」或自己打", ["用視野框中心"], before=_flake_step(0))],
        "自動對位（各倍率一次）": [
            _step("＋ 開啟照片", "各倍率的 OM 照片一次加進來（至少一張低倍率看得到 pad、marker）", ["＋ 開啟照片"],
                  before=_flake_step(1)),
            _step("⊛ 全部照片一鍵對位", "低倍率用 marker 的形狀和設計圖比對，其他倍率一張接一張接上；三個點和座標自動填好",
                  ["⊛ 全部照片一鍵對位", "@auto_all_btn"], done=_click(k, "⊛ 全部照片一鍵對位"), before=_flake_step(1)),
            _step("◎ 用所有 marker 精修", "這張照片裡每個完整的 marker 都拿來擬合，列出每個的誤差", ["◎ 用所有 marker 精修", "@refine_btn"],
                  before=_flake_step(1)),
            _step("下一個可能 ▸", "marker 長得一樣排成格子時可能對到隔壁：按這個換下一個可能的位置", ["下一個可能 ▸", "@next_btn"],
                  before=_flake_step(1))],
        "對位：點三個點": list(FLAKE_ALIGN_STEPS),
        "每一步的小動畫": [
            _step("看動畫", "每一步上面的小動畫示範這一步在做什麼；第一次進到那一步自動播，點一下重播", ["@demos.1", "@demos.0"],
                  before=_flake_step(1))],
        "marker 誤差箭頭（可以編輯）": [
            _step("畫誤差箭頭", "勾著：對位後畫布上每個 marker 有一支放大的誤差箭頭（綠 < 1 pixel、橘 1–3、紅 > 3）",
                  ["@mk.show_chk", "畫誤差箭頭"], before=_flake_step(1)),
            _step("清單", "每個 marker 的誤差；點一列選它（畫布上也會標出來），雙擊 = 不用 / 再用", ["@mk.tree"],
                  before=_flake_step(1)),
            _step("⌕ 看這個 marker", "拉近到選的 marker：拖紫色十字到照片上 marker 真正的中心，放開後重新擬合",
                  ["@mk.look_btn", "⌕ 看這個 marker"], before=_flake_step(1)),
            _step("排除 / 加回", "配錯、被髒東西蓋住的 marker 不用它（也可以按 Delete），馬上用剩下的重新擬合",
                  ["@mk.toggle_btn", "排除 / 加回"], done=_click(k, "排除 / 加回"), before=_flake_step(1)),
            _step("⌧ 找離群的", "誤差 > 幾倍其他的 RMS（右邊選）的自動排除、標灰；對位後也會自動找，上面出現黃色的確認列",
                  ["@mk.out_btn", "⌧ 找離群的"], before=_flake_step(1))],
        "要避開的東西：分級": [
            _step("門檻", "太小、太遠的不用避開；近的、很大的必須避開（距離 = 到目標 flake 的邊）",
                  ["@av.spins.max_dist", "@av.sum_lab"], before=_flake_step(2)),
            _step("看分級", "紅 = 必須、橘 = 盡量、灰色點線 = 不用；清單的「用途」也寫了。選一片可以在右邊手動改",
                  ["@av.sum_lab", "@flake_tree"], before=_flake_step(2)),
            _step("⌫ 刪除不用避開的", "一次清掉太小、太遠的（Ctrl+Z 可以復原）", ["@av.del_btn", "⌫ 刪除不用避開的"],
                  done=_click(k, "⌫ 刪除不用避開的"), before=_flake_step(2)),
            _step("很薄的降一級", "厚度 ≤ 門檻（手動填的、或用選的材料的 OM 校正估的），沒有厚度時看 OM 對比夠不夠淡；"
                                 "「◐ 估外面的厚度」重新量", ["@av.thick_btn", "@av.thin_chk"], before=_flake_step(2))],
        "要避開的東西": [
            _step("⌕ 全部照片一起找", "每張照片找髒點、外面的 flake（同一個地方用最清楚的照片），繞線時一起避開",
                  ["⌕ 全部照片一起找", "@others_all_btn"], done=_click(k, "⌕ 全部照片一起找"), before=_flake_step(2)),
            _step("看清單", "找到的標成外面的 flake；不用避開的刪掉", ["@flake_tree"], before=_flake_step(2)),
            _step("照片清單", "右邊的照片清單：高倍率在上（拉近時看到最清楚的那張），勾掉可以隱藏", ["@photo_tree", "@canvas"])],
        "放大鏡": [_step("⊙ 在照片上點選", "點對位點時，左上角會出現放大 8 倍的照片和十字線，點得更準", ["@pt_btns.0.0"],
                         before=_flake_step(1)),
                   _step("吸附 marker", "要自動吸到最近的 marker 中心就勾這個（預設關閉）", ["吸附到最近的 marker 中心（金色）"],
                         before=_flake_step(1))],
        "Ctrl + 滾輪放大": [_step("在畫布上放大", "按住 Ctrl（Mac 是 ⌘）轉滾輪：以滑鼠指的地方放大縮小", ["@canvas"]),
                            _step("⤢ 全部 / ◎ 樣品", "看整張設計圖 / 跳到樣品", ["⤢ 全部", "◎ 樣品"])],
        "描 flake": [_step("✏ 描多邊形", "一點一點描，雙擊或 Enter 結束", ["✏ 描多邊形"], before=_flake_step(2)),
                     _step("✧ 魔術棒", "點一下自動長出同顏色的區域", ["✧ 魔術棒"], before=_flake_step(2)),
                     _step("目標 / 上下層 / 外面", "分開標：外面的 flake 繞線時會避開", ["@flake_tree"], before=_flake_step(2)),
                     _step("⌕ 自動找", "這張照片上其他的 flake 自動找出來（標成外面的）", ["⌕ 自動找（這張照片）"],
                           before=_flake_step(2))],
        "contact 陣列": [_step("＋ contact 陣列", "加一組等寬、等距的 contact", ["＋ contact 陣列"],
                               done=_click(k, "＋ contact 陣列"), before=_flake_step(3)),
                         _step("打數字", "數量、寬度、間距、長度、角度、中心 x / y 都可以打（右邊）", ["@prop_host"], before=_flake_step(3)),
                         _step("✂ 裁到 flake 邊緣", "一次把每條 contact 的內端對齊 flake 邊緣", ["✂ 裁到 flake 邊緣", "＋ contact 陣列"],
                               before=_flake_step(3)),
                         _step("▦ 樣板", "Hall bar / 四點 / 兩點，也可以存自己的樣板", ["▦ 樣板…"], before=_flake_step(3))],
        "建議路線": [_step("⊹ 建議路線…", "引線往外漸寬、避開外面的 flake；套用前先讓你看", ["⊹ 建議路線…"],
                           done=_click(k, "⊹ 建議路線…"), before=_flake_step(3)),
                     _step("清除路線", "不滿意可以清掉重來", ["清除路線"], before=_flake_step(3))],
        "對位導覽": [_step("◎ 一步一步帶我對位", "第一次對位按這個：開照片 → 點 marker → 填座標 → 計算對位 → 檢查",
                           ["◎ 一步一步帶我對位"], done=_click(k, "◎ 一步一步帶我對位"), before=_flake_step(1))],
        "自動暫存": [_step("⇩ 存檔", "沒存檔時每 15 秒自動暫存；確定沒問題後按「⇩ 存檔」", ["⇩ 存檔"], done=_click(k, "⇩ 存檔")),
                     _step("◷ 最近", "最近開過的設計檔點一下就開", ["@recent_btn"])],
        "拼接照片": [_step("◇ 拼接照片…", "選好幾張有重疊的 OM 照片：自動拼成一張，存好後加進設計、接著對位", ["◇ 拼接照片…"],
                           done=_click(k, "◇ 拼接照片…"), before=_flake_step(1))],
        "框選找 flake": [
            _step("目標厚度", "填想要的厚度範圍（nm，空白 = 不限）；厚度用下面的 OM 校正點估", ["@find_btn"], before=_flake_step(2)),
            _step("⬚ 框選找 flake", "按下去以後在照片上拖一個框：框裡的 flake 自動描好，在範圍裡的先勾好", ["@find_btn"],
                  done=_click(k, "⬚ 框選找 flake"), before=_flake_step(2))],
        "疊 Raman mapping": [
            _step("⌗ 疊 Raman mapping", "先在 Raman 頁畫好分布圖，再按這個：加入、拖曳或兩點對齊；選一片 flake 可以當 Raman 的區域",
                  ["⌗ 疊 Raman mapping"], done=_click(k, "⌗ 疊 Raman mapping"), before=_flake_step(2))],
        "編輯邊框": [
            _step("↖ 選取", "選取模式下點一片 flake", ["↖ 選取"]),
            _step("拖頂點、加點、刪點", "拖白色方塊改形狀；邊上雙擊加點；點一個頂點再按 Delete 只刪那一點", ["@canvas"])],
        "框選、移動、移到座標": [
            _step("↖ 選取", "選取模式：點範本的 marker / pad 也可以選", ["↖ 選取"]),
            _step("拖一個框", "在空白處按住拖：左→右（藍）= 整個在框裡的才選，右→左（綠虛線）= 碰到就選；Shift 加選",
                  ["@canvas"]),
            _step("只選某幾層", "在圖層表點選圖層（Ctrl / Shift 多選）= 框選只選那幾層；「全部圖層」= 不限",
                  ["@layer_tree", "全部圖層"]),
            _step("⌖ 移到座標", "點基準點（會吸附；右鍵 = 用中心）→ 打目標座標或在畫布上點 → 預覽 → ✓ 套用",
                  ["⌖ 移到座標"], done=_click(k, "⌖ 移到座標"))],
        "照片：倍率排序、微調、旋轉": [
            _step("照片清單", "照倍率排：倍率最大（看到最少 marker）的在最上面；點一列 = 在畫布上選這張", ["@photo_tree"]),
            _step("選照片、微調", "選取模式在照片上點一下 = 選它；拖曳或方向鍵（Shift = 0.1 µm）微調位置", ["@canvas"]),
            _step("⟲ 旋轉…", "選了照片後按：繞左下角（或中心、自己點）轉幾度（0.1°），預覽後再套用", ["⟲ 旋轉…", "@prop_host"])],
        "矩形、多邊形、每個點的座標": [
            _step("新增到", "先在工具列選要放哪一層（或選「新增完再問」）", ["@new_layer_cb"]),
            _step("▭ 矩形", "按下去以後在畫布上拖一個框（或點兩個角）；Shift = 正方形", ["▭ 矩形"], done=_click(k, "▭ 矩形")),
            _step("⬠ 多邊形", "一點一點點，雙擊或 Enter 結束", ["⬠ 多邊形"]),
            _step("⌨ 打座標…", "打數字加矩形，或貼上座標加多邊形", ["⌨ 打座標…"], done=_click(k, "⌨ 打座標…")),
            _step("改每個點", "選了矩形 / 多邊形以後，右邊每個點的 x, y 都可以打數字", ["@prop_host"])],
        "像 KLayout 的編輯": [
            _step("〰 路徑", "有寬度的線：點轉折點，雙擊或 Enter 結束（寬度在旁邊的「路徑寬」）", ["〰 路徑"], done=_click(k, "〰 路徑")),
            _step("格點", "選 0.1 / 0.5 / 1 µm…：畫的點、拖的距離都對齊格點", ["@grid_cb", "@canvas"]),
            _step("圖層顯示 / 畫在哪一層", "點「顯示」那一欄 = 顯示 / 隱藏；雙擊一層 = 之後畫的放這一層", ["@layer_tree"]),
            _step("複製、翻轉", "Ctrl+C / Ctrl+V / Ctrl+D；選了以後右邊有「⇋ 左右翻」「⇅ 上下翻」", ["@canvas", "@prop_host"])],
        "文字、布林運算、更多形狀": [
            _step("A 文字…", "打內容、字高、角度，選放哪一層；在畫布上點 = 放在那裡", ["A 文字…"], done=_click(k, "A 文字…")),
            _step("布林運算", "選同一層的兩個以上形狀（Shift 加選或框選），右邊按「⊕ 合併」「⊖ 相減」「⊗ 取交集」",
                  ["@canvas", "@prop_host"]),
            _step("更多形狀", "「⌨ 打座標…」裡有圓環、圓角矩形、圓弧", ["⌨ 打座標…"])],
        "尺規、視角、圖層樣式": [
            _step("⟷ 量距離", "點兩點：量過的留在畫面上，可以一直量；右鍵點一條 = 刪掉", ["⟷ 量距離"],
                  done=_click(k, "⟷ 量距離")),
            _step("⌧ 清尺規", "全部清掉（Ctrl+Z 可以拿回來）", ["⌧ 清尺規"]),
            _step("◀ ▶", "回到上一個 / 下一個縮放（Alt + ← / →）", ["◀", "▶"]),
            _step("★ 視角", "記住現在的視角，之後一點就跳回去", ["★ 視角"]),
            _step("圖層樣式", "「▤ 編輯圖層表…」每一層設不透明度、花紋", ["▤ 編輯圖層表…"])],
        "重複使用的區塊": [
            _step("先選形狀", "點或框選矩形 / 多邊形 / 文字，右邊按「▣ 存成區塊」", ["@canvas", "@prop_host"]),
            _step("▣ 區塊…", "區塊表：「⊕ 在畫布上點著放」放更多個、改名、刪除", ["▣ 區塊…"], done=_click(k, "▣ 區塊…")),
            _step("改一次全部跟著改", "選一個放好的區塊 →「✎ 編輯區塊」改好 →「✓ 存回區塊」", ["@prop_host"])],
        "長大縮小、圓角、對齊、切開": [
            _step("先選東西", "點或框選形狀 / flake / contact；選兩個以上才有對齊", ["↖ 選取", "@canvas"]),
            _step("◫ 長大 / 縮小…", "打長多少（負數 = 縮），勾「另外加一份」、選「放到」哪一層，紫色虛線預覽後「✓ 套用」",
                  ["@prop_host"]),
            _step("對齊、換層", "右邊「靠左」…「垂直等距」、「換到哪一層」", ["@prop_host"]),
            _step("⬚ 拖邊 / 點", "靠近一條邊拖 = 整條邊平移；框住幾個頂點一起拖（L）", ["⬚ 拖邊 / 點"],
                  done=_click(k, "⬚ 拖邊 / 點"))],
        "整層 Boolean、範本形狀": [
            _step("⊕ Boolean…", "選 A、B 兩層、運算，A 可以先長大；「預覽」→「✓ 套用」", ["⊕ Boolean…"],
                  done=_click(k, "⊕ Boolean…")),
            _step("範本形狀", "選範本的 marker 按 Delete = 匯出拿掉（灰色虛線）；右邊可以換層、轉成自己畫的形狀", ["@canvas", "@prop_host"]),
            _step("↺ 範本回原位", "刪掉、移過的範本形狀全部恢復", ["@prop_host"])],
        "量測、步驟、快捷鍵": [
            _step("尺", "選尺 / 多段尺 / 十字 / 自動量 / 量邊長 / 角度 / 半徑 / 橢圓 / 方框（照 KLayout），再按「⟷ 量距離」（R）",
                  ["@ruler_cb", "⟷ 量距離"],
                  done=_click(k, "⟷ 量距離")),
            _step("◷ 步驟", "點一步 = 一次往回好幾步", ["◷ 步驟", "@hist_btn"]),
            _step("⌘ 快捷鍵", "所有快捷鍵（可以搜尋）；在畫布上按 ? 也可以", ["⌘ 快捷鍵"], done=_click(k, "⌘ 快捷鍵"))],
        "畫布變大、右鍵選單": [
            _step("◧ 步驟欄", "左邊的步驟收起來 / 打開（畫布變大）", ["◧ 步驟欄"], done=_click(k, "◧ 步驟欄")),
            _step("右鍵選單", "選了東西按右鍵：常用的在上面、刪除在最下面", ["@canvas"]),
            _step("小卡片", "右邊分成摘要、編輯、對齊與圖層", ["@prop_host"])],
        "選單列（照 KLayout 分類）": [                     # v0.48
            _step("選單列", "畫布最上面：檔案、編輯、顯示、樣品、繪圖、電極、工具、說明（像 KLayout 的 File / Edit / View…）",
                  ["@menu_row"]),
            _step("找功能", "點一類打開，每一項旁邊寫快捷鍵；按了 = 按那個按鈕（在別的步驟會先切過去）", ["@menu_row"])],
        "髒東西（氣泡、殘膠）": [
            _step("自動找", "「⌕ 全部照片找髒東西」：基板上的髒點、flake 上的氣泡都找得到", ["⌕ 全部照片找髒東西"],
                  done=_click(k, "⌕ 全部照片找髒東西", "⌕ 找髒東西（這張照片）"), before=_flake_step(2)),
            _step("自己標 / 拿掉", "「✧ 點一下標」點髒點；「✕ 點掉」拿掉找錯的", ["✧ 點一下標", "✕ 點掉"], before=_flake_step(2)),
            _step("隱藏", "勾掉「顯示髒東西」只是不畫，繞線、contact 還是會避開", ["顯示髒東西"], before=_flake_step(2))],
        "沿長邊排 contact、末端圓角": [
            _step("數量、寬、間距、圓角", "「新的 contact 陣列」那一排先填好（末端圓角預設 0.3 µm）", ["＋ contact 陣列"],
                  before=_flake_step(3)),
            _step("⟂ 沿長邊排", "選一片 flake（沒選 = 目標 flake）再按：自動角度、橫跨 flake、避開髒東西", ["⟂ 沿長邊排"],
                  done=_click(k, "⟂ 沿長邊排"), before=_flake_step(3)),
            _step("⇅ 換邊", "換到 flake 的另一邊出線", ["⇅ 換邊"], before=_flake_step(3))],
        "曝光與製程規則": [
            _step("第幾次曝光", "每一層設定第幾次曝光（鍍哪一種金屬）：不同次碰在一起 = short", ["@fab_box"], before=_flake_step(3)),
            _step("外圍間距", "樣品周圍以外 ≥ 外圍最小間距（預設 2 µm）；樣品正上方照你自己判斷", ["@fab_box", "⌕ 檢查製程規則"],
                  before=_flake_step(3)),
            _step("⌕ 檢查製程規則", "列出問題，畫布上 ✕；建議路線也照這些規則（marker 最後手段、一個最多一根）",
                  ["⌕ 檢查製程規則"], done=_click(k, "⌕ 檢查製程規則"), before=_flake_step(3))],
        "工具模式、圖層編輯": [
            _step("工具模式", "選取｜移動｜局部｜量距離｜平移：一次只有一個亮著（S / V / L / R）", ["✣ 移動", "⬚ 局部"]),
            _step("⬚ 局部", "點一下邊 = 加頂點、拖頂點會吸附到別的形狀的頂點 / 中點", ["⬚ 局部"], done=_click(k, "⬚ 局部")),
            _step("圖層", "右鍵一層：改名稱、改編號、把選的移到這一層；Ctrl+L 換圖層", ["@layer_tree", "⇢ 換圖層…"]),
            _step("⚙ 自訂工具列", "自己決定工具列放哪些按鈕、什麼順序", ["⚙ 自訂工具列…"])],
        "工具列分頁": [
            _step("分頁", "檢視｜畫圖｜編輯｜量測｜匯出：點一頁看那一組按鈕", ["@ribbon.strip"]),
            _step("畫圖", "矩形、多邊形、路徑、文字…；新增到哪一層、格點、路徑寬", ["▭ 矩形"]),
            _step("常用", "選取、平移、復原一直都在最前面", ["↖ 選取"])],
        "編輯、曲線、二維材料": [
            _step("∿ 曲線", "平滑曲線或三點圓弧（C）", ["∿ 曲線"]),
            _step("⊟ 剖面", "點兩點看疊層（X）", ["⊟ 剖面"]),
            _step("⌕ 規則…", "每一層的規則、即時檢查", ["⌕ 規則…"]),
            _step("⌨ 腳本…", "用 Python 產生圖形、錄製巨集", ["⌨ 腳本…"])],
        "變數、參數化元件": [
            _step("ƒ 變數…", "定義 W、gap 這類變數，欄位可以打公式", ["ƒ 變數…"]),
            _step("⌨ 打座標…", "形狀選 ▦ Hall bar、TLM…，填數字就產生", ["⌨ 打座標…"]),
            _step("下一點", "畫的時候打 @dx, dy 或 @長度<角度", ["@next_pt_e"]),
            _step("⫽ 偏移…", "平行路徑、等距外框", ["⫽ 偏移…"])],
        "圖層樣式、字型、參數": [
            _step("圖層", "色塊 = 畫布上的顏色和花紋；右鍵一層：只顯示這一層、顏色、線型、花紋、群組；拖曳改順序", ["@layer_tree"]),
            _step("▤ 編輯圖層表…", "匯入 / 匯出 KLayout 的 .lyp", ["▤ 編輯圖層表…"]),
            _step("A 文字…", "選字型：標楷體、筆畫字、方塊字", ["A 文字…"]),
            _step("⌨ 打座標…", "圓、圓環、圓弧記住參數：選它，右邊改半徑；可以存成樣板", ["⌨ 打座標…"])],
        "旋轉、複製成陣列": [
            _step("先選東西", "點 contact / 多邊形 / 範本形狀，或在空白處拖框框選", ["↖ 選取", "@canvas"]),
            _step("⟲ 旋轉…", "打角度（逆時針為正，精準到 0.1°）、選原點，看紫色虛線預覽後「✓ 套用」；「套用，繼續轉」= 再轉一次",
                  ["⟲ 旋轉…"], done=_click(k, "⟲ 旋轉…")),
            _step("⊞ 複製成陣列…", "打幾列 × 幾排、間隔（邊到邊）或中心距、方向（0.1°），先看預覽再套用",
                  ["⊞ 複製成陣列…"], done=_click(k, "⊞ 複製成陣列…")),
            _step("新的 contact 陣列", "放之前先在左邊打好數量、寬、間距、長、角度（第 4 步）", ["＋ contact 陣列"],
                  before=_flake_step(3))],
        "顯微鏡設定": [_step("顯微鏡設定", "選目前用的顯微鏡（＋ 新增設定…）；校正、估厚度、框選找 flake 都只用這個設定的校正點",
                             ["@setup_cb"], before=_flake_step(2))],
        "OM 顏色估厚度": [
            _step("選一片 flake", "在「已經描好的」清單點一片", ["@flake_tree"], before=_flake_step(2)),
            _step("◐ 估厚度", "比較 flake 和旁邊基板的顏色對比，用校正點估厚度", ["@om_btn"], done=_click(k, "◐ 估厚度"),
                  before=_flake_step(2)),
            _step("＋ 加入校正…", "AFM 量過的 flake：按這個填厚度當校正點（同一種材料至少 2 點）", ["＋ 加入校正…"],
                  before=_flake_step(2))],
        "設計規則檢查": [
            _step("最小線寬、間距", "填你們製程做得出來的最小線寬、間距（µm）", ["@drc_btn"], before=_flake_step(4)),
            _step("⌕ 檢查", "找太細、太近（短路）、碰到外面的 flake、超出晶片；按「⇑ 匯出」時也會自動檢查", ["@drc_btn"],
                  done=_click(k, "⌕ 檢查"), before=_flake_step(4))],
        "匯出": [_step("要輸出的", "flake 輪廓 CSV（給樣品頁）、每種金屬分開、外面的 flake", ["flake 輪廓 CSV"],
                       before=_flake_step(4)),
                 _step("選資料夾", "預設 = 樣品資料夾裡的 flake_design", ["選資料夾…"], before=_flake_step(4)),
                 _step("⇑ 匯出", "DXF（R12）＋ GDS（1 nm）＋ 設計檔", ["⇑ 匯出"], done=_click(k, "⇑ 匯出"), before=_flake_step(4)),
                 _step("在 KLayout 開啟", "匯出後直接打開看", ["在 KLayout 開啟"], before=_flake_step(4))],
    }


# ---------------------------------------------------------------------------------------------- 樣品
def _sample_tours():
    k = "Samples"
    export = _step("⇑ 做簡報", "打開做簡報視窗；打開後會接著在視窗裡帶（選樣品 → 標題 → 大照片 → 說明 → 做成簡報）",
                   ["⇑ 做簡報"], done=_click(k, "⇑ 做簡報"))
    return {
        "⇱ 可以讀的檔案": _file_steps([("samples_root", ["選資料夾"], None), ("samples_sheet", ["⇓ 從試算表匯入"], None)]),
        "選樣品": [_step("樣品清單", "點一顆樣品，中間會出現它的時間軸", ["@tree"],
                         done=lambda p, a: getattr(p, "sample", None) is not None),
                   _step("搜尋、篩選", "打編號、材料搜尋；右邊選狀態（進行中、擱置…）", ["@filter_entry"]),
                   _step("◷ 最近", "最近用過的樣品根目錄點一下就換過去", ["@recent_btn"])],
        "時間軸": [_step("時間軸", "每一步（轉移、AFM、contact…）的日期、資料夾、內容", ["@tl"], before=_sample_view("detail")),
                   _step("＋ 新增步驟", "新增一步（日期、參數、照片資料夾、備註）", ["＋ 新增步驟"], done=_click(k, "＋ 新增步驟")),
                   _step("✎ 編輯", "選一步按「✎ 編輯」（或連點兩下）", ["✎ 編輯"])],
        "flake 設計": [_step("◩ 示意圖", "俯視圖會畫出 Flake 定位匯出的 flake 輪廓", ["◩ 示意圖（剖面 / 俯視）"]),
                       _step("⊚ Flake 定位", "到 Flake 定位頁設計這顆樣品（設計檔存在 flake_design）", ["⊚ Flake 定位"])],
        "做簡報（網頁簡報）": [export],
        "在瀏覽器裡編輯簡報": [export],
        "自動暫存": [_step("編輯視窗會自動暫存", "步驟、結果的編輯視窗打到一半每 8 秒自動暫存；閃退下次開啟按「復原」（不用做什麼）",
                           ["✎ 編輯", "＋ 新增步驟"])],
        "做簡報的導覽": [export],
        "大照片（投影用）": [_step("⇑ 做簡報", "打開做簡報視窗，在步驟清單點「大照片」欄（出現 ▨）；打開後會接著帶",
                                   ["⇑ 做簡報"], done=_click(k, "⇑ 做簡報"))],
        "QR 標籤": [_step("＃ QR 標籤", "選的樣品或清單裡全部，做成 A4 貼紙（PDF / PNG）", ["@qr_btn", "＃ QR 標籤"],
                          done=_click(k, "＃ QR 標籤"))],
        "看板": [_step("☰ 看板", "依狀態分欄看所有樣品；點一張卡片跳到那顆", ["@kanban_btn", "☰ 看板"],
                       done=_click(k, "☰ 看板"))],
        "進階搜尋": [_step("搜尋框", "打 hbn<20、tc>5、有:afm、狀態:量測中…（空白隔開 = 而且）", ["@filter_entry"],
                           done=lambda p, a: any(ch in (getattr(p, "filter_var", None).get() if getattr(p, "filter_var", None)
                                                        else "") for ch in "<>:"))],
        "相關量測檔": [_step("選一顆樣品", "點一顆樣品", ["@tree"], done=lambda p, a: getattr(p, "sample", None) is not None),
                       _step("相關量測檔", "概覽最下面：各機台資料夾裡檔名有這個編號的檔案；按「在 Magic Tool 開啟」",
                             ["@body", "@tree"], before=_sample_view("detail"))],
        "Ctrl + 滾輪放大": [_step("◩ 示意圖", "切到示意圖", ["◩ 示意圖（剖面 / 俯視）"]),
                            _step("放大", "按住 Ctrl（Mac 是 ⌘）轉滾輪放大；也可以按「放大剖面」「放大俯視」",
                                  ["放大剖面", "放大俯視"], before=_sample_view("visual"))],
    }


HINT_TITLE = "找不到功能？"          # = help_cards.HINT_CARD 的標題（pytest 會檢查一樣）
AI_TITLE = "✱ AI 連線"               # = help_cards.AI_CARD 的標題
NOTES_TITLE = "✎ 分析筆記"           # = help_cards.NOTES_CARD 的標題


def _notes_card():
    return [_step("✎ 筆記", "打開這個資料夾的分析筆記：寫下想法，會一起記下分析、檔案和參數；AI 的建議也可以存在這裡",
                  ["✎ 筆記", "✎"], done=_click("App", "✎ 筆記", "✎"))]


def _ai_card():
    return [_step("⚙ 設定", "打開設定，選「AI 連線」分頁：權限（預設關閉）、AI 操作紀錄、接上 Claude Desktop / Claude Code",
                  ["⚙ 設定", "⚙"], done=_click("App", "⚙ 設定", "⚙"))]


def build():
    tours = {k: _meas_tours(k) for k in ("PPMS", "SQUID", "Raman", "Etching")}
    tours["AFM"] = _afm_tours()
    tours["Flake"] = _flake_tours()
    tours["Samples"] = _sample_tours()
    for k in tours:
        tours[k][HINT_TITLE] = _hint_card(k)
        tours[k][NOTES_TITLE] = _notes_card()
        tours[k][AI_TITLE] = _ai_card()
    return tours


_CACHE = {}


def tours():
    if not _CACHE:
        _CACHE.update(build())
    return _CACHE


def steps_for(key, title):
    return tours().get(key, {}).get(title)
