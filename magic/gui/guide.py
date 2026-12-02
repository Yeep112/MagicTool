"""每個功能怎麼提示，集中寫在這裡（寫一次，到處都有）：

‧ TIPS：滑鼠停在按鈕上 0.5 秒出現的一句話（做什麼、什麼時候用）。值可以是 (說明, 還不能按的原因)。
‧ STEPS：每一頁的基本流程（上方「下一步」提示列、導覽都用這個）。
‧ EXTRA_SEARCH：「🔎 我想要…」搜尋時，除了按鈕以外還找得到的功能（例如左邊的分析清單）。
‧ NEW：每一版新增的功能（更新後在提示列和搜尋結果標「新」，用過一次就不再標）。

新增按鈕時在 TIPS 加一行；GUI 自我測試會檢查畫面上每個按鈕都有說明，沒有就不能發佈。
找說明的順序：小視窗（類別名稱）→ 頁面 → 頁面的上一層（例如四台量測共用的 _meas）→ 全部共用的 "*"。
按鈕文字比對時會去掉開頭的圖示、結尾的「…」「▾」，所以寫「選資料夾」就對得到「📂 選資料夾…」。
"""
from __future__ import annotations

import re

# ---------------------------------------------------------------------------------------------- 按鈕說明
TIPS = {
    # ---- 到處都有的
    "*": {
        "取消": "不儲存，關掉這個視窗",
        "關閉": "關掉這個視窗（已經做好的不會不見）",
        "儲存": "把這個視窗裡的修改存起來",
        "確定": "照目前填的套用",
        "完成": "套用並關掉這個視窗",
        "套用": "照目前的設定套用（視窗不關，可以繼續改）",
        "好": "知道了，關掉這個視窗",
        "刪除": "刪掉選取的項目",
        "開啟": "用電腦預設的程式打開",
        "選…": "選一個資料夾或檔案",
        "瀏覽": "選一個資料夾或檔案",
        "選資料夾": "選放資料的資料夾，裡面的檔案會列在下面",
        "選檔案": "只選幾個檔案（不用整個資料夾）",
        "↻": "重新讀一次（資料夾裡加了新檔案、別人改過時按）",
        "?": "這一頁的說明卡片：每個功能一張圖加一句話",
        "↶": "復原上一步（Ctrl+Z）",
        "↷": "重做（Ctrl+Y）",
        "復原": "復原上一步（Ctrl+Z）",
        "重做": "重做剛剛復原的那一步（Ctrl+Y）",
        "恢復預設": "這一區的設定全部回到預設值",
        "存圖": "把圖存成 PNG / PDF / SVG（Ctrl+S）",
        "複製": "複製選取的項目",
        "測試連線": "試著連到試算表，看設定對不對（不會寫入資料）",
        "📋 複製 Apps Script 程式碼": "複製要貼到試算表「擴充功能 → Apps Script」的程式碼",
        "📥 貼上團隊設定碼": "貼上管理者私下給的團隊設定碼，一次設定好實驗室的試算表（設定碼不要公開貼）",
        "📋 複製團隊設定碼": "把這台電腦的試算表設定複製成設定碼，私下傳給同事（裡面有通行碼，不要公開貼）",
        "🌐 打開試算表": "用瀏覽器打開試算表",
        "稍後": "先不要，之後再說",
        "開啟資料夾": "打開剛剛存檔的資料夾",
        "其他": "選其他顏色",
        "填入": "把選好的值填回原本的欄位",
        "寫入": "寫進樣品紀錄",
        "全部恢復自動": "所有手動調過的範圍、刻度回到自動",
        "📋 複製欄位清單": "複製試算表第一列要有的欄位名稱",
        "選圖": "選一張 OM 照片",
        "移除": "拿掉這一項（檔案本身不會被刪）",
        # matplotlib 圖下面的工具列
        "Home": "圖回到原本的範圍（也可以按「↺ 回到初始」）",
        "Back": "回到上一個縮放 / 平移的範圍",
        "Forward": "前進到下一個縮放 / 平移的範圍",
        "Pan": "平移：按住左鍵拖曳移動圖、右鍵拖曳縮放",
        "Zoom": "框選放大：拖一個框放大那一塊（Ctrl + 滾輪也可以）",
        "Subplots": "調整圖的邊界和子圖之間的距離",
        "Save": "把這張圖存成檔案（Ctrl+S 存到輸出資料夾）",
        "Customize": "改線條、座標軸的樣式",
    },
    # ---- 主視窗
    "App": {
        "⚙ 設定": "輸出資料夾、介面大小、試算表、更新、打包錯誤紀錄、舊電腦模式",
        "⚙": "設定：輸出資料夾、介面大小、試算表、更新、打包錯誤紀錄",
        "📂 輸出資料夾": "打開存圖、匯出結果的資料夾",
        "📂": "打開存圖、匯出結果的資料夾",
        "📝 筆記": "這個資料夾的分析筆記：記下想法、參數為什麼這樣設；AI 的建議也存在這裡（跟著資料走）",
        "📝": "分析筆記：記下想法和 AI 的建議，存在資料夾裡跟著資料走",
        "📥 收更新": "（開發用）把 Claude 準備好的新版拿下來；雲端測試還在跑會等它跑完，在這台電腦測試通過才發佈",
        "🔎 審查與測試": "用瀏覽器打開這一版的雲端測試結果和 AI 程式審查意見",
        "re:^⬆ 有新版": "GitHub 上有新版本：按一下看更新內容、決定要不要更新",
        "▶ 帶我走一次": "用範例資料，一步一步亮起要按的按鈕，你自己按一次就會了",
        "🔎 我想要": "打幾個字（例如「厚度」「DXF」「大照片」）找功能，點了直接帶你去（F1 或 Ctrl+K）",
        "指給我看": "閃一下下一步要按的地方",
        "📖 看說明": "打開這一頁的說明卡片，直接翻到下一步要做的那一張（有圖、有例子）",
        "✕": "收起提示列（設定裡可以再打開；F1 一樣可以找功能）",
        "re:^🆕": "這一頁有新功能：點一下看是哪些，可以直接帶你去",
        "■ 停止 AI": "馬上關掉 AI 連線（AI 就看不到、也不能操作了；下次開軟體也不會自動打開）",
    },
    # ---- 四台量測共用（PPMS / SQUID / Raman / Etching）
    "_meas": {
        "選資料夾": "選放量測檔的資料夾，裡面認得的檔案會列在下面",
        "選檔案": "只選幾個量測檔",
        "先用範例資料試試看": "產生一份範例資料（程式合成的，不是真的量測）讓你先試每個功能",
        "▶ 繪圖": "用勾選的檔案和下面的參數畫圖（勾了「自動重畫」時改參數會自己重畫）",
        "匯出結果": "把分析結果（數值、擬合參數）存成 CSV / Excel（Ctrl+E）",
        "📌 寫到樣品": "把 Tc、低溫電阻等結果寫進樣品紀錄的「結果」",
        "📌": "寫到樣品：把 Tc、低溫電阻等結果寫進樣品紀錄",
        "✎ 編修光譜（橡皮擦 / 手動背景）": "擦掉雜訊點、手動定義背景；只影響顯示與分析，原始檔不會被改",
        "🏷 峰標註": "在光譜上標峰的名稱（G、2D、E2g…），可以拖曳、改樣式",
        "re:^(🎨 圖標題與樣式|▾ 收起圖標題與樣式)": "圖的標題、大小、字體、格線（所有機台一起套用）",
        "↺ 回到初始": "拖過的圖例、標註回到原位，隱藏的資料重新顯示，縮放回到全部範圍",
        "✎ 標題與軸標籤": "改圖的標題和 x / y 軸的文字（可以用上下標、希臘字母）",
        "插入": "插入常用的符號或變數（例如樣品名稱、日期、溫度）",
        "✕ 移除": "拿掉圖的標題",
        "複製": "複製上面的結果文字，可以直接貼到 Excel 或筆記",
        "＋ 新增紀錄": "用精靈一步一步填一筆蝕刻紀錄（會自動算蝕刻速率）",
        "☁ 同步": "比對本機 CSV 和 Google Sheet，補上兩邊少的紀錄",
        "✎ 修改": "修改選取的那一筆（也可以在表格上雙擊）；修改前的值會留在修改歷史",
        "🗑 刪除": "刪除選取的紀錄；刪掉的會留在修改歷史，可以還原",
        "🕘 修改歷史": "看修改、刪除過哪些紀錄，可以還原",
        "🖼 OM": "看選取那一筆的蝕刻前 / 後 OM 照片",
        "複製條件": "用選取那一筆的條件開新紀錄（量測值留空）",
        "匯出 Excel": "把目前篩選出來的紀錄存成 Excel",
        "備份並升級": "先備份舊格式的紀錄檔，再升級成新格式（舊檔會留著）",
        "還原這一筆": "把這一筆改回修改前的樣子",
        "re:^⬇ 加到本機 CSV": "把只有 Google Sheet 才有的紀錄加到本機 CSV",
        "re:^⬆ 上傳到 Google Sheet": "把只有本機才有的紀錄上傳到 Google Sheet",
        "↶ 復原": "把剛剛「回到初始」的動作復原",
        "📚 整批…": "同一個分析＋參數套到資料夾裡每個檔案，結果接成一張摘要表（每個檔案一列）",
        "📚": "整批跑：同一個分析＋參數套到資料夾裡每個檔案 → 摘要表",
        "★ 範本": "分析範本：把這個分析＋參數存起來，下次一鍵套用（整批跑也用得到）",
        "📡 即時更新": "量測中：選的檔案有新的資料（.dat 變長）就自動重畫，每 4 秒看一次",
        "📋 複製方法": "複製這次分析的方法敘述（英文一段可以直接貼進論文，附參數、檔案、軟體版本）",
        "🧪 先用範例資料試試看": "產生一份範例資料（程式合成的，不是真的量測）讓你先試每個功能",
        "📂 選資料夾": "選放量測檔的資料夾，裡面認得的檔案會列在下面",
        "↻ 重現…": "選以前「匯出結果」的 result.json：自動切到那一頁、選同樣的檔案、分析和參數，重畫同一張圖"
                   "（檔案改過、搬過家會提醒）",
        "📚 材料資料庫": "Raman 材料資料庫：常用 2D 材料的特徵峰、判斷層數的規則；可以加自己的材料、改峰位",
        "📏 厚度校正": "Raman 強度比（主峰 / Si）換算厚度的校正點：用 AFM 量過的 flake 光譜加幾點",
    },
    "MaterialDBDialog": {
        "💾 存成我的版本": "存成自己的版本（設定資料夾 raman_materials.json）；同名的會蓋掉內建的，分析的選單馬上更新",
        "＋ 新材料": "加一個資料庫沒有的材料：打名稱和峰（名稱 位置 半寬）",
        "刪除我的版本": "刪掉自己的版本（內建的材料會回到內建的峰位）",
    },
    "ThicknessCalDialog": {
        "＋ 用選的光譜加一點…": "用上面選的那條光譜（材料峰分析的結果）加一個校正點：填這片用 AFM 量到的厚度",
        "刪除選的": "刪掉表格裡選的校正點",
    },
    "StitchDialog": {
        "選照片…": "選好幾張互相有重疊的 OM 照片（順序不重要）",
        "✓ 存成一張、加進照片": "把拼好的照片存在第一張照片的資料夾（拼接_日期時間.jpg），加進這個設計，接著對位",
    },
    "FindFlakeDialog": {
        "✓ 加入勾選的": "把勾起來的加進設計（目前的材料和用途）；之後可以拖頂點、雙擊邊加點",
        "全部勾 / 全部不勾": "全部勾起來，或全部取消",
    },
    "BatchDialog": {
        "▶ 開始": "每個檔案分開跑一次（背景執行，畫面不會卡），結果接成一張摘要表",
        "■ 停止": "這個檔案跑完就停，已經跑完的會留著",
        "📂 開結果資料夾": "打開這次整批的資料夾：summary.csv、方法.txt、每個檔案的圖",
    },
    "EtchWizard": {
        "▶ 帶我走一次": "一段一段帶你填這一筆：樣品 → 蝕刻製程 → SiO2 深度 → 材料深度 → 看結果、寫入",
        "寫入紀錄": "把這一筆存進蝕刻紀錄（本機 CSV，有設定時也寫進 Google Sheet）",
        "▶ 播放蝕刻": "播放蝕刻這一步的動畫（依算出來的速率）",
        "▶▶ 播放全流程": "從頭播放整個製程（轉移 → 曝光 → 蝕刻 → 去光阻）",
        "■ 停止": "停止動畫",
        "📈": "從 AFM line profile 檔自動找台階高度；可以一次選好幾條",
        "儲存修改": "把這一筆的修改存起來（修改前的值會留在修改歷史）",
    },
    "AfmImportDialog": {
        "選檔案": "選 AFM line profile 的文字檔（Gwyddion / NanoScope 匯出的）",
        "清空": "清掉左邊的檔案清單",
        "填入": "把算好的台階高度填回精靈的欄位",
        "re:^填入（": "把算好的台階高度填回精靈的欄位",
    },
    "PeakLabelDialog": {
        "＋ 新增常見的峰": "從清單選常見的峰（例如石墨烯 G、2D）直接加上",
        "⌖ 在圖上點選新增": "在圖上點一下要標的峰，自動找最近的峰位",
        "標註回原位": "拖曳過的標註回到峰的正上方",
        "恢復預設": "清掉所有標註和樣式，回到預設",
        "這個樣式套用到全部標註（大小、字型、粗斜體）": "把選取那個標註的樣式套到所有標註",
    },
    "RamanEditor": {
        "個錨點（沿 ALS 背景）": "沿著自動算的背景（ALS）平均放幾個錨點，再自己微調",
        "還原所有擦掉的點": "把這個檔案擦掉的點全部找回來",
        "清除錨點": "清掉手動背景的所有錨點",
        "🔍 找尖峰（宇宙射線）": "自動找很窄的尖峰（通常是宇宙射線），先標出來讓你確認",
        "re:^⌫ 擦掉這": "擦掉剛剛找到的尖峰（之後還可以復原）",
        "取消": "不擦，取消剛剛找到的尖峰",
        "完成": "關掉編修視窗（編修已經自動存好）",
    },
    # ---- 樣品
    "Samples": {
        "🏷 QR 標籤": "做 QR 標籤（A4 標籤紙 PDF）：這一顆或清單上全部；手機相機一掃就看到樣品編號、類型、日期",
        "📋 看板": "依狀態分欄看所有樣品（製作中 / 擱置 / 量測中 / 已量測 / 放棄），點一張卡片就選那顆",
        "選資料夾": "選放所有樣品資料夾的那一層（例如 D:\\Samples）",
        "⚙ 樣品設定": "樣品資料夾、試算表網址、自動更新試算表",
        "⚙": "樣品設定：樣品資料夾、試算表網址、自動更新試算表",
        "＋ 新樣品": "建立一顆新樣品（資料夾和紀錄檔）",
        "re:^☁ 試算表": "把樣品的步驟、狀態、結果寫到 Google 試算表",
        "📥 從試算表匯入": "從試算表的一列讀進來，建立這顆樣品的紀錄檔",
        "re:^⚠ 待確認": "自動判讀不確定的步驟（例如照片日期和紀錄不一樣），一個一個確認",
        "✓ 沒有待確認": "目前沒有需要確認的步驟",
        "↺ 取消放棄": ("把放棄的樣品改回製作中", "先在左邊選一個樣品"),
        "✎ 修改": "修改這一步（照提示把不確定的地方改好）",
        "範例樣品": "產生幾顆範例樣品（程式合成的資料）讓你先試",
        "📂 開啟樣品資料夾": ("打開這顆樣品的資料夾", "先在左邊選一個樣品"),
        "📂": ("打開資料夾", "先在左邊選一個樣品"),
        "📤 匯出 PPT": ("把這顆（或選好的幾顆）樣品做成 PPT 或網頁簡報", "先在左邊選一個樣品"),
        "📤": ("匯出 PPT / 網頁簡報", "先在左邊選一個樣品"),
        "🔬 Flake 定位": ("到 Flake 定位頁：對位 OM 照片、描 flake、設計電極", "先在左邊選一個樣品"),
        "🔬": ("到 Flake 定位頁", "先在左邊選一個樣品"),
        "建立紀錄檔": "這顆樣品還沒有紀錄檔：依資料夾裡的照片、檔名自動建立一份",
        "⏸ 擱置": ("把樣品標成擱置（暫時不做，之後可以繼續）", "先在左邊選一個樣品"),
        "⏸": ("擱置這顆樣品", "先在左邊選一個樣品"),
        "re:^▶ 繼續": ("把擱置的樣品改回製作中", "先在左邊選一個樣品"),
        "✕ 放棄": ("把樣品標成放棄（紀錄留著，清單可以篩選掉）", "先在左邊選一個樣品"),
        "✕": ("放棄這顆樣品", "先在左邊選一個樣品"),
        "✎ 結果": ("填這顆樣品的結果（Tc、電阻、備註…）", "先在左邊選一個樣品"),
        "✎": ("填結果", "先在左邊選一個樣品"),
        "＋ 新增步驟": ("在時間軸加一步（轉移、AFM、contact…）", "先在左邊選一個樣品"),
        "＋": ("新增步驟", "先在左邊選一個樣品"),
        "✎ 編輯": ("編輯時間軸上選取的那一步", "先在左邊選一個樣品"),
        "↑": ("選取的步驟往上移", "先在左邊選一個樣品"),
        "↓": ("選取的步驟往下移", "先在左邊選一個樣品"),
        "🗑": ("刪掉選取的步驟", "先在左邊選一個樣品"),
        "✎ 修改這一步": "修改這個待確認的步驟",
        "✓ 已確認": "這一步沒問題，從待確認清單拿掉",
        "跳到樣品": "在清單選到這顆樣品",
        "📋 細節": "右邊顯示這一步的參數、照片、備註",
        "🎞 示意圖（剖面 / 俯視）": "右邊顯示製程示意圖：剖面、俯視和逐步動畫",
        "✎ 編輯這一步": "修改這一步的日期、參數、照片、備註",
        "在 Magic Tool 開啟": "在 Magic Tool 打開這個量測檔（自動切到對應的機台）",
        "re:^(KLayout|AutoCAD)": "用這個程式打開設計檔（DXF / GDS）",
        "⏮": "回到第一步",
        "◀": "上一步",
        "▶ 播放": "一步一步播放製程動畫",
        "re:^⏸ 暫停": "暫停動畫",
        "▶": "下一步",
        "⏭": "跳到最後一步",
        "✂ 切線": "在俯視圖上拉一條線，剖面圖就畫這條線切下去的樣子",
        "↺ 自動": "剖面的切線回到自動（穿過 flake 中間）",
        "兩張": "剖面和俯視一樣大",
        "放大剖面": "剖面放大、俯視縮小",
        "放大俯視": "俯視放大、剖面縮小",
        "讀取": "讀這個試算表檔，列出可以匯入的樣品",
        "💡 建議時間": "依這台 RIE 的蝕刻紀錄和要蝕刻的厚度，算建議的時間",
        "re:^套用 \\d": "把建議的時間填進去",
        "全部樣品重新寫入": "把所有樣品重新寫一次到試算表（欄位改過、資料亂掉時用）",
        "⬆ 更新待更新的樣品": "只寫入有改過、還沒寫進試算表的樣品",
        "建立": "建立這顆新樣品",
    },
    "ExportDialog": {
        "▶ 帶我走一次": "一步一步帶你：選樣品 → 標題 → 每一步放不放、大照片 → 給教授的說明 → 匯出",
        "📤 匯出 PPT": "照目前的設定做成 .pptx（PowerPoint 開得起來）",
        "🌐 做成網頁簡報": "照目前的設定做成網頁簡報（瀏覽器打開就能全螢幕播放）",
        "儲存模板": "把標題、要放的內容、跳過的步驟、大照片等設定存進樣品，下次沿用",
        "🖼 全部用大照片": "每一步都只放一張大的 OM 照片（投影時看得清楚）",
        "全部用一般版面": "每一步都用一般版面（照片、剖面、參數、備註一起放）",
        "🎨 ① 產生風格預覽": "用這份簡報的封面和第二頁做 3 種風格加上目前的 PPT 樣式，在瀏覽器並排比較",
        "▶ ③ 用這個風格做整份網頁簡報": "照選好的風格做整份網頁簡報",
        "re:^▶ ③ 用": "照選好的風格做整份網頁簡報",
    },
    "SampleSettings": {
        "📋 複製 Apps Script 程式碼": "複製要貼到樣品試算表的 Apps Script 程式碼（自動更新試算表要用）",
    },
    "StateDialog": {"re:^(?!取消)": "照填的原因（和預定日期）改變樣品的狀態"},
    "ImportDialog": {
        "選檔案": "選試算表檔（.xlsx / .csv）",
        "建立紀錄檔": "用選好的那一列建立樣品紀錄檔",
    },
    "ReviewDialog": {
        "✓ 已確認": "這一步沒問題，從待確認清單拿掉",
    },
    # ---- Flake 定位
    "Flake": {
        "🎨 估厚度": "用 OM 照片的顏色（選的 flake 和旁邊基板的對比）估厚度：用實驗室自己的校正點（目前的顯微鏡設定）",
        "🧩 拼接照片…": "好幾張有重疊的 OM 照片自動拼成一張（背景做），存好後加進設計、接著對位",
        "⬚ 框選找 flake": "在照片上拖一個框：框裡的 flake 自動描好、用 OM 校正估厚度，在目標厚度裡的先勾好讓你確認",
        "＋ 加入校正…": "把選的 flake 加成校正點：填這片用 AFM 量到的厚度（校正點越多越準）",
        "🔍 檢查": "設計規則檢查：線太細、間距太小、短路、壓到外面的 flake、超出晶片（匯出前也會自動檢查）",
        "＋ 新設計": "開一份新的設計（目前的還沒存會先問）",
        "📂 開啟": "開以前存的設計檔（.flake.json）",
        "💾 存檔": "存設計檔（之後可以再開來改）；沒存檔時每 15 秒也會自動暫存，閃退救得回來",
        "選範本檔（DXF / GDS）": "選 marker 範本（例如 208a 的設計檔），會放到樣品的位置",
        "📍 貼上平台座標表": "貼上顯微鏡平台的座標表（晶片左下角、樣品），自動算樣品在晶片上的位置",
        "用視野框中心": "範本中心改回 500 µm 視野框的中心",
        "📤 只匯出版圖": "只把範本和晶片外框存成 DXF / GDS（還沒畫電極時用）",
        "下一步：對位": "到第 2 步：開 OM 照片、點三個 marker 對位",
        "＋ 開啟照片": "開 OM 照片（可以一次選好幾張；大照片會在背景讀，不會卡住）",
        "移除": "把選取的照片從設計拿掉（照片檔不會被刪）",
        "📍 在照片上點選": "在照片上點這個 marker 的中心（左上角會出現放大鏡）",
        "從設計圖": "在設計圖上點這個 marker，自動填它的座標",
        "✓ 計算對位": "用點好的三個（以上）點算照片和設計圖的對應；第四點會拿來檢查",
        "📏 比例尺": "在照片上量一段已知長度，檢查 µm / pixel",
        "✏ 描多邊形": "在照片上一點一點描 flake 的外框，雙擊結束",
        "🪄 魔術棒": "點 flake 一下，自動長出同顏色的區域（沒反應時調「容許度」）",
        "🔍 自動找（這張照片）": "自動找照片上其他的 flake（之後繞線會避開）",
        "刪除全部外面的": "刪掉所有「外面的 flake」",
        "▤ 圖層表": "看 / 改每種材料的圖層編號和顏色",
        "▤ 編輯圖層表": "看 / 改每種材料的圖層編號和顏色",
        "讀 CSV": "讀 Engauge 格式的 flake 輪廓 CSV",
        "＋ contact 陣列": "加一組等寬、等距的 contact（數量、寬度、間距、角度都可以打數字）",
        "▦ 樣板": "Hall bar、四點、兩點等樣板，也可以存自己的樣板",
        "✏ 自己畫電極": "自己畫一條電極（點轉折點，雙擊結束）",
        "🧭 建議路線": "自動把 contact 接到外圍引線：往外漸寬、避開外面的 flake，套用前先預覽",
        "清除路線": "刪掉所有自動繞的路線",
        "選資料夾": "選匯出的資料夾（預設 = 樣品資料夾裡的 flake_design）",
        "📤 匯出": "存成 DXF（R12）+ GDS（1 nm）+ 設計檔，可以直接在 KLayout 開",
        "在 KLayout 開啟": "用 KLayout 打開剛匯出的 GDS",
        "↖ 選取": "選取模式：點選、拖曳移動",
        "↖": "選取模式：點選、拖曳移動",
        "✋ 平移": "平移模式：拖曳移動畫面（滾輪縮放）",
        "✋": "平移模式：拖曳移動畫面",
        "⤢ 全部": "畫面縮放到看得到全部",
        "⤢": "看全部",
        "◎ 樣品": "畫面移到樣品（照片 / flake）附近",
        "◎": "移到樣品附近",
        "📏 量距離": "在畫面上點兩點量距離（µm）",
        "📏": "量距離",
        "✂ 裁到 flake 邊緣": "每條 contact 的內端剛好停在 flake 邊緣",
        "簡化頂點": "減少 flake 外框的點（形狀幾乎不變，檔案比較小）",
        "加入 flake 資料庫": "把這片 flake 存進 flake 資料庫（之後可以查、比較）",
        "↻ 重新繞這條": "只重新繞選取的這條路線",
        "＋ 轉折點": "在這條路線加一個轉折點",
        "－ 轉折點": "刪掉這條路線的一個轉折點",
        "刪除路線": "刪掉選取的路線",
        "重新點三點": "重新點三個對位點",
        "🎯 一步一步帶我對位": "第一次對位？一點一點帶你：開照片 → 點第 1 個 marker → 填座標 → 第 2、3 個 → 計算對位 → 檢查",
    },
    "StageDialog": {"套用到版圖": "把算出來的樣品位置放到版圖上"},
    "LayerDialog": {"儲存這一層": "存這一層的名稱、編號和顏色", "刪除": "刪掉選取的圖層"},
    "RoutePreview": {"✓ 套用（之後還可以編輯）": "用這些路線（之後還可以拖轉折點、重新繞）",
                     "↻ 重新計算": "用改過的參數重新算路線"},
    "TemplateDialog": {"放到 flake 上": "把選的樣板放到目前的 flake 上", "＋ 把選的陣列存成樣板": "把畫面上選取的 contact 陣列存成自己的樣板",
                       "匯出": "把自己的樣板存成檔案（給同事用）", "匯入": "讀同事給的樣板檔", "刪除": "刪掉選取的自己的樣板"},
    # ---- AFM
    "AFM": {
        "📈 PSD / 自相關": "功率譜密度和自相關（相關長度）：看表面有沒有週期性結構、粗糙的尺度",
        "🧊 3D": "3D 看影像（拖曳旋轉、可以放大 Z）",
        "📚 整批粗糙度": "用目前的校正參數處理資料夾裡每個檔案：Sa、Sq、Sz 總表和縮圖（在背景做）",
        "📰 論文用圖": "期刊單欄 89 mm、字 7 pt、內嵌比例尺、600 dpi PNG + PDF（用選的色盤）",
        "選資料夾": "選放 AFM 檔（Park TIFF、Gwyddion .gwy）的資料夾",
        "選檔案": "只開幾個 AFM 檔",
        "在 Gwyddion 開啟": "用 Gwyddion 打開原始檔，可以對照",
        "（處理後的）": "用 Gwyddion 打開校正後的影像",
        "↔ 水平": "line profile 改成水平",
        "↕ 垂直": "line profile 改成垂直",
        "⇤ 延長到邊": "line profile 兩端延長到影像邊緣",
        "清除範圍": "清掉在 profile 上自己選的基板 / flake 頂範圍",
        "🪄 自動框": "依遮罩自動框基板（藍）和 flake 頂（紅）：先預覽、列出預估高度，問你要不要套用",
        "刪掉選取的": "刪掉選取的框（也可以按 Delete 或右鍵）",
        "選取的：基板 ↔ flake": "選取的框在基板（藍）和 flake（紅）之間切換",
        "刪最後一個": "刪掉最後畫的框",
        "全部清除": "刪掉所有框",
        "✓ 套用": "用自動框（取代現有的框）",
        "＋ 加到現有的框": "自動框加在現有的框旁邊",
        "✕ 不用": "不用自動框",
        "✍ 寫入樣品": "把量到的厚度寫進樣品紀錄（AFM 那一步）",
        "→ 蝕刻精靈": "把台階高度送到 Etching 的新增紀錄精靈",
        "🖼 匯出 PNG": "存影像和 profile 的圖",
        "📄 匯出 CSV": "存 profile 數值（距離、高度）；粗糙度模式存 Sa、Sq…和每個顆粒的面積、高度",
        "🖼": "匯出 PNG：存影像和 profile 的圖",
        "📄": "匯出 CSV：存數值",
        "re:^(▸ 展開|▾ 收起)$": "校正的每一步（平面、逐行、遮罩、去刮痕、歸零）：平常收起來只看摘要",
        "re:^(▾ 全部|▴ 收起)": "結果的細節：平常只顯示前三行，按這裡看全部",
        "💾 存這次量測": "把檔案、方法、線或框的位置、結果存起來，之後可以比較、還原",
        "↺ 還原": "回到選取那一筆量測當時的線和框",
        "🗑 刪除": "刪掉選取的量測紀錄",
        "重新點三點": "重新放三點校正的三個綠色十字",
    },
    "WriteSampleDialog": {"寫入": "把厚度寫進選的樣品"},
    "SendEtchDialog": {"填入": "打開蝕刻精靈並填好台階高度"},
    # ---- 設定
    "SettingsDialog": {
        "儲存": "存設定（有些設定重新開啟後才生效）",
        "瀏覽": "選一個資料夾或檔案",
        "開啟": "打開這個資料夾",
        "💾 存成團隊設定檔": "存成 team_sheet_secret.txt，放進同事的工具資料夾就自動接上（不要上傳到 GitHub）",
        "🧭 一步一步接 Apps Script": "一步一步帶你把試算表接上（打開試算表、貼程式碼、測試）",
        "📖 設定教學": "打開試算表設定的教學",
        "👁": "顯示 / 隱藏通行碼",
        "檢查更新": "現在去 GitHub 看有沒有新版本",
        "還原上一版": "回到上一次更新前的版本（新版有問題時用）",
        "清除快取": "清掉讀過的檔案快取（記憶體）；下次開檔會重讀",
        "📦 打包錯誤紀錄": "把錯誤紀錄、卡頓紀錄和電腦環境打包成 zip（放在桌面），傳給維護的人",
        "📜 AI 操作紀錄": "打開 logs\\ai.log：AI 什麼時候做了什麼（看了哪一頁、改了哪個參數、被拒絕的動作）",
        "➕ 加到 Claude Desktop": "把 magic-tool 寫進 Claude Desktop 的設定檔（原本的設定都留著，會先備份）",
        "📋 複製設定（JSON）": "複製 Claude Desktop 的設定，自己貼進 claude_desktop_config.json",
        "📋 複製 Claude Code 指令": "複製 claude mcp add …，在命令列貼上執行一次就接上",
    },
    "AIConsentDialog": {
        "打開 AI 連線": "照選的權限打開（要先勾「我了解」）；之後狀態列按「■ 停止 AI」隨時關掉",
    },
    "AnalysisNotes": {
        "加入筆記": "把上面寫的加進筆記（Ctrl+Enter）；會一起記下時間、分析、檔案和參數",
        "關閉": "關掉筆記視窗（寫到一半會先問）",
        "📄 用編輯器開": "用記事本等編輯器打開筆記檔（Markdown，自己改也可以）",
        "↶ 放回刪掉的": "把剛剛刪掉的那一筆放回來（Ctrl+Z 也可以）",
        "記下分析、檔案和參數": "這一筆也記下目前的分析、選的檔案和參數（之後才知道當時怎麼算的）",
        "附上目前的圖": "把畫面上的圖存一張到「筆記圖」資料夾，筆記裡點一下就能打開",
        "這段是 AI 的建議（貼上的）": "貼上 AI 的建議時勾這個：這一筆會標成「🤖 AI」，和自己寫的分得出來",
    },
    "DrcDialog": {
        "先不要匯出": "回去改設計（不匯出）",
        "還是要匯出": "知道有這些問題，還是照現在的設計匯出",
    },
    "AIAskDialog": {
        "允許": "讓 AI 做這個修改（之後可以 Ctrl+Z 退回）",
        "拒絕": "不要做（AI 會收到「使用者拒絕」，不會重試）",
    },
    "TeamCodePrompt": {
        "不要再問": "以後都不要再跳出這個視窗（設定裡還是可以貼）",
        "以後再說": "這次先不要，下次開啟再問",
        "儲存並開始使用": "存好設定碼，開始用實驗室的試算表",
    },
    "ScriptGuide": {
        "重新測試": "再測一次連線",
        "套用並儲存": "存好網址和通行碼",
    },
    "OMSlot": {"選圖": "選一張 OM 照片", "移除": "拿掉這張照片（照片檔不會被刪）"},
    "NotesDialog": {
        "現在更新": "下載新版並更新（設定、紀錄、量測資料都不會被覆蓋），更新完自動重新開啟",
        "稍後": "這一版先不要（有更新的版本時會再問）",
        "復原": "把自動暫存的內容放回來（記得確認後存檔）",
        "刪掉暫存": "不要了：刪掉自動暫存（之後救不回來）",
        "稍後再說": "暫存留著，下次開啟再問",
        "開啟（重新開啟後生效）": "打開舊電腦模式（下次開啟軟體時完全生效）",
        "不用": "不要開；之後可以在「⚙ 設定 → 外觀」打開",
    },
    "HelpCard": {"關閉": "關掉說明卡片"},
}

# 頁面 → 上一層（共用的說明）
PARENT = {"PPMS": "_meas", "SQUID": "_meas", "Raman": "_meas", "Etching": "_meas",
          "EtchWizard": "Etching", "AfmImportDialog": "Etching", "PeakLabelDialog": "Raman", "RamanEditor": "Raman",
          "ExportDialog": "Samples", "SampleSettings": "Samples", "ImportDialog": "Samples", "ReviewDialog": "Samples",
          "StepEditor": "Samples", "StateDialog": "Samples", "ResultDialog": "Samples", "NewSampleDialog": "Samples",
          "SyncDialog": "Samples", "StageDialog": "Flake", "LayerDialog": "Flake", "RoutePreview": "Flake",
          "TemplateDialog": "Flake", "AskText": "Flake", "WriteSampleDialog": "AFM", "SendEtchDialog": "AFM",
          "BatchDialog": "_meas"}

_LEAD = re.compile(r"^[^\w（(]+")
_TAIL = re.compile(r"[\s…▾▸→←.]+$")


def norm(text):
    """比對用：去掉開頭的圖示、結尾的「…」「▾」「→」。只剩圖示時回傳原本的字（例如 "↻"）。"""
    t = str(text or "").strip()
    n = _TAIL.sub("", _LEAD.sub("", t)).strip()
    n = re.sub(r"\s+", " ", n)
    return n or t


def _build():
    plain, pats = {}, {}
    for scope, tbl in TIPS.items():
        p, r = plain.setdefault(scope, {}), pats.setdefault(scope, [])
        for k, v in tbl.items():
            if v is None or not isinstance(k, str):
                continue
            if k.startswith("re:"):
                r.append((re.compile(k[3:]), v))
            else:
                p.setdefault(norm(k), v)
                p.setdefault(k.strip(), v)
    return plain, pats


_PLAIN, _PATS = _build()


def chain(scopes):
    """要找的範圍（由內而外），加上每一層的上一層和 "*"。"""
    out = []
    for s in scopes:
        while s and s not in out:
            out.append(s)
            s = PARENT.get(s)
    out.append("*")
    return out


def lookup(label, scopes):
    """按鈕文字 → (說明, 還不能按的原因)；找不到回傳 ("", "")。"""
    raw = str(label or "").strip()
    if not raw:
        return "", ""
    n = norm(raw)
    for s in chain(scopes):
        tbl = _PLAIN.get(s, {})
        v = tbl.get(raw) or tbl.get(n)
        if v is None:
            for rx, vv in _PATS.get(s, []):
                if rx.search(raw):
                    v = vv
                    break
        if v is not None:
            return (v, "") if isinstance(v, str) else (v[0], v[1])
    return "", ""


# ---------------------------------------------------------------------------------------------- 每一頁的步驟
def _files(p):
    d = getattr(p, "data", None)
    return bool(getattr(d, "files", None)) or getattr(d, "df", None) is not None


def _used(app, scope, *labels):
    u = app.state.get("used", [])
    return any(f"{scope}:{norm(l)}" in u for l in labels)


def _samples_loaded(p):
    return bool(getattr(p, "lib", None) and p.lib.samples)


def _flake_done(p, k):
    try:
        return bool(p._done_steps()[k])
    except Exception:
        return False


# (標題, 下一步要做什麼, 做完了沒 (page, app) -> bool, 要指的按鈕文字（找得到就閃）)
_MEAS_STEPS = [
    ("選資料", "按中間的「選資料夾」，選放量測檔的資料夾（第一次用可以按「先用範例資料試試看」）",
     lambda p, a: _files(p), ["選資料夾", "先用範例資料試試看"]),
    ("選分析", "左邊選要做的分析，中間勾選要畫的檔案，圖就會出來",
     lambda p, a: getattr(p, "last", None) is not None, ["▶ 繪圖"]),
    ("存圖 / 匯出", "滿意了就「存圖」（Ctrl+S）或「匯出結果」（Ctrl+E）；Ctrl + 滾輪可以放大圖上的某一塊",
     lambda p, a: _used(a, p.key, "存圖", "匯出結果"), ["存圖", "匯出結果"]),
]
_ETCH_STEPS = [
    ("看紀錄", "中間是蝕刻紀錄（本機 CSV 或 Google Sheet）；第一次用可以先選「範例資料」",
     lambda p, a: _files(p), ["↻"]),
    ("新增一筆", "按「＋ 新增紀錄」：精靈一步一步填，蝕刻速率自動算",
     lambda p, a: _used(a, "Etching", "＋ 新增紀錄", "寫入紀錄"), ["＋ 新增紀錄"]),
    ("看趨勢", "左邊選分析（速率趨勢、多時間擬合、條件比較），圖就會出來",
     lambda p, a: getattr(p, "last", None) is not None, ["▶ 繪圖"]),
]
STEPS = {
    "PPMS": _MEAS_STEPS, "SQUID": _MEAS_STEPS, "Raman": _MEAS_STEPS, "Etching": _ETCH_STEPS,
    "Samples": [
        ("選樣品資料夾", "按「選資料夾」選放樣品的那一層；第一次用可以按「範例樣品」",
         lambda p, a: _samples_loaded(p), ["選資料夾", "範例樣品"]),
        ("選一顆樣品", "在左邊清單點一顆樣品，中間會出現它的製程時間軸",
         lambda p, a: getattr(p, "sample", None) is not None, []),
        ("看 / 新增步驟", "時間軸上點一步看細節；「＋ 新增步驟」加轉移、AFM、contact…",
         lambda p, a: _used(a, "Samples", "＋ 新增步驟", "✎ 編輯", "✎ 編輯這一步", "🎞 示意圖（剖面 / 俯視）"),
         ["＋ 新增步驟"]),
        ("匯出簡報", "「📤 匯出 PPT」：做成 PPT 或網頁簡報（投影時可以讓某一步只放一張大照片）",
         lambda p, a: _used(a, "ExportDialog", "📤 匯出 PPT", "🌐 做成網頁簡報", "▶ ③ 用這個風格做整份網頁簡報"),
         ["📤 匯出 PPT"]),
    ],
    "Flake": [
        ("版圖", "「選範本檔」選 marker 範本，再「📍 貼上平台座標表」放到樣品的位置",
         lambda p, a: _flake_done(p, 0), ["選範本檔（DXF / GDS）", "📍 貼上平台座標表…"]),
        ("對位", "第一次對位按「🎯 一步一步帶我對位」：開照片 → 在照片上點三個 marker、填它們在設計圖上的座標 → 「✓ 計算對位」",
         lambda p, a: _flake_done(p, 1), ["🎯 一步一步帶我對位", "＋ 開啟照片", "✓ 計算對位"]),
        ("描 flake", "用「🪄 魔術棒」點 flake 一下自動長出外框，或「✏ 描多邊形」自己描",
         lambda p, a: _flake_done(p, 2), ["🪄 魔術棒", "✏ 描多邊形"]),
        ("電極", "「＋ contact 陣列」放 contact，再「🧭 建議路線」自動接到外圍引線",
         lambda p, a: _flake_done(p, 3), ["＋ contact 陣列", "🧭 建議路線…"]),
        ("匯出", "「📤 匯出」存成 DXF + GDS，可以直接在 KLayout 開",
         lambda p, a: _flake_done(p, 4), ["📤 匯出"]),
    ],
    "AFM": [
        ("開檔案", "按「選資料夾」或「選檔案」開 Park TIFF / Gwyddion 檔，再點清單裡的一個檔",
         lambda p, a: getattr(p, "img", None) is not None, ["選資料夾", "選檔案"]),
        ("量厚度", "選量法：Line profile（快速）或平台框選（最準，可以「🪄 自動框」）",
         lambda p, a: bool(getattr(p, "result", None)), ["🪄 自動框…"]),
        ("存起來", "「💾 存這次量測」留紀錄，或「✍ 寫入樣品」寫進樣品的 AFM 那一步",
         lambda p, a: _used(a, "AFM", "💾 存這次量測", "✍ 寫入樣品…", "→ 蝕刻精靈…", "📄 匯出 CSV", "🖼 匯出 PNG"),
         ["💾 存這次量測", "✍ 寫入樣品…"]),
    ],
}


# ---- 小視窗裡的導覽（蝕刻精靈、匯出 PPT）：(標題, 要做什麼, 做完了沒 (視窗, app), 要指的元件, 顯示這一步之前要做的事)
# 要指的元件："@屬性.鍵.索引"（例如 @widgets.material.1 = 精靈裡「要蝕刻的材料」的輸入框）或按鈕文字
def _v(d, key):
    try:
        return str(d.vars[key].get()).strip()
    except Exception:
        return ""


def _sio2_done(d):
    try:
        need = [k for k in d.sio2_rows.get(d.vars["sio2_method"].get(), []) if k != "marker_after_own"]
    except Exception:
        return False
    return all(_v(d, k) for k in need)


def _stage(i):
    return lambda d: d.select_stage(i)


def _tpl(d, key):
    t = getattr(d, "tpl", None) or {}
    return t.get(key) or {}


DIALOG_STEPS = {
    "EtchWizard": [
        ("樣品", "① 選要蝕刻的材料、光阻，填 pattern 線寬（比較不同線寬時一定要填）；左邊的示意圖會跟著亮",
         lambda d, a: bool(_v(d, "material") and _v(d, "line_width")), ["@widgets.material.1", "@widgets.line_width.1"],
         _stage(0)),
        ("蝕刻製程", "⑤ 機台、氣體流量、功率、蝕刻時間（分段可以寫 20+20+20 或 3x20）",
         lambda d, a: bool(_v(d, "steps") and _v(d, "instrument")), ["@widgets.instrument.1", "@widgets.steps.1"],
         _stage(4)),
        ("SiO2 蝕刻深度", "⑦ 選量法（大部分用 AFM 台階），填量到的數字；好幾個點用空白分開會自動算平均 ± 標準差，"
                        "📈 可以直接讀 AFM line profile 檔",
         lambda d, a: _sio2_done(d), ["@widgets.sio2_step.1", "@widgets.marker_before.1", "@widgets.sio2_before.1"],
         _stage(6)),
        ("材料蝕刻深度", "⑦ 選量法、填數字；下面會即時算出蝕刻率 ± 誤差和選擇比",
         lambda d, a: getattr(d, "result", None) is not None, ["@widgets.mat_out.1", "@widgets.mat_step.1"], _stage(6)),
        ("看結果、寫入", "看下面的蝕刻率、檢查（有沒有蝕穿、marker 有沒有被吃掉）和代入數字的算式；沒問題就按「寫入紀錄」",
         lambda d, a: False, ["寫入紀錄", "儲存修改"], None),
    ],
    "ExportDialog": [
        ("選樣品", "左邊選一顆樣品；選好幾顆（Ctrl / Shift）= 同一份簡報裡比較",
         lambda d, a: bool(d.selected()), ["@slist"], None),
        ("標題、報告人", "可以空白（用預設：「材料 + 編號 樣品製程報告」、使用者名稱）；改了按「儲存模板」下次沿用",
         lambda d, a: bool(d.t_title.get().strip() or d.t_rep.get().strip()), ["@t_entries.0"], None),
        ("每一步放不放、大照片", "「每一步」分頁：點「放」那一欄切換要不要放進簡報；點「大照片」那一欄 = 這一步只放一張大的 OM 照片"
                           "（投影時看得清楚）",
         lambda d, a: bool(_tpl(d, "skip_steps") or _tpl(d, "big_photo")), ["@steps", "🖼 全部用大照片"], None),
        ("給教授的說明", "在清單選一步，下面寫重點（會放在那一步的「備註 / 重點」）",
         lambda d, a: any(str(v).strip() for v in dict(_tpl(d, "step_notes")).values()), ["@note"], None),
        ("總覽、結果、問題、下一步", "（選填）第二個分頁：一句話摘要、目前結果、遇到的問題、下一步，一行一項",
         lambda d, a: bool(d.story.get("1.0", "end-1c").strip()), ["@story"], None),
        ("匯出", "按「📤 匯出 PPT」，或「🌐 做成網頁簡報」（投影用；可以先在「🎨 網頁簡報」分頁比較 3 種風格）",
         lambda d, a: bool(getattr(d, "_exported", False)), ["📤 匯出 PPT", "🌐 做成網頁簡報"], None),
    ],
}
DIALOG_PAGE = {"EtchWizard": "Etching", "ExportDialog": "Samples"}   # 從哪一頁的導覽接過來


# ---- Flake 定位：對位一點一點帶（最多人卡住的地方）。要指的元件 @pt_btns.<第幾點>.<0 點選 / 1 從設計圖 / 2 x 欄 / 3 y 欄>
def _photo(p):
    try:
        return p.photo()
    except Exception:
        return None


def _pt_px(p, i):
    ph = _photo(p)
    return bool(ph and i < len(ph.get("points") or []) and ph["points"][i].get("px"))


def _num_ok(t):
    try:
        float(str(t).strip().replace("，", ".").replace(",", "."))
        return True
    except ValueError:
        return False


def _pt_um(p, i):
    """設計座標：欄位裡已經打好兩個數字（不用等離開欄位）。"""
    try:
        _, vx, vy = p.pt_rows[i]
        return _num_ok(vx.get()) and _num_ok(vy.get())
    except Exception:
        return False


def _fstep(i):
    return lambda p: p.step != i and p.show_step(i)


FLAKE_ALIGN_STEPS = [
    ("開 OM 照片", "按「＋ 開啟照片」選這顆樣品的 OM 照片（可以一次選好幾張；大照片在背景讀，不會卡住）",
     lambda p, a: _photo(p) is not None, ["＋ 開啟照片"], _fstep(1)),
    ("點 1：在照片上點 marker", "按點 1 的「📍 在照片上點選」，再到照片上點一個 marker 的中心。"
                           "左上角會出現放大 8 倍的放大鏡，可以點得很準；點錯就再按一次重點",
     lambda p, a: _pt_px(p, 0), ["@pt_btns.0.0"], _fstep(1)),
    ("點 1：填設計座標", "在點 1 的 x、y 填這個 marker 在設計圖上的座標（µm）。不知道座標：按「從設計圖」，在範本上點同一個 marker",
     lambda p, a: _pt_um(p, 0), ["@pt_btns.0.2", "@pt_btns.0.1"], _fstep(1)),
    ("點 2", "第二個 marker：一樣先「📍 在照片上點選」，再填座標（或「從設計圖」）。離點 1 遠一點，對位比較準",
     lambda p, a: _pt_px(p, 1) and _pt_um(p, 1), ["@pt_btns.1.0", "@pt_btns.1.2"], _fstep(1)),
    ("點 3", "第三個 marker：點選、填座標。三個點不要排成一直線（例如選三個角）",
     lambda p, a: _pt_px(p, 2) and _pt_um(p, 2), ["@pt_btns.2.0", "@pt_btns.2.2"], _fstep(1)),
    ("計算對位", "按「✓ 計算對位」：照片會疊到設計圖上。有第四個點（檢查點，選填）的話，會用它算誤差",
     lambda p, a: bool(_photo(p) and _photo(p).get("affine")), ["✓ 計算對位"], _fstep(1)),
    ("檢查對得準不準", "拉「照片透明度」看照片上的 marker 和設計圖有沒有重疊；下面的 ✓ / ! / ✗ 是誤差檢查。"
                    "不準就重點那一點（或換一個 marker），再按一次「✓ 計算對位」",
     lambda p, a: False, ["@alpha_scale", "✓ 計算對位"], _fstep(1)),
]


def resolve(host, target):
    """要指的元件：按鈕文字以外的 "@屬性.鍵.索引" → 元件；找不到回傳 None。"""
    if not str(target).startswith("@"):
        return None
    obj = host
    for part in str(target)[1:].split("."):
        try:
            if isinstance(obj, dict):
                obj = obj[part]
            elif isinstance(obj, (list, tuple)):
                obj = obj[int(part)]
            else:
                obj = getattr(obj, part)
        except (KeyError, IndexError, ValueError, AttributeError, TypeError):
            return None
    return obj


def progress(key, page, app):
    """(步驟清單 [(標題, 做完了沒)], 下一步的 index 或 None = 都做過了)。"""
    steps = STEPS.get(key) or []
    done = []
    for t, _, f, _ in steps:
        try:
            ok = bool(f(page, app))
        except Exception:
            ok = False
        done.append((t, ok))
    nxt = next((i for i, (_, ok) in enumerate(done) if not ok), None)
    return done, nxt


# ---------------------------------------------------------------------------------------------- 搜尋
# 不是按鈕、但找得到的功能：(標題, 頁面, 說明, 關鍵字, 動作) 動作 = ("analysis", 名稱) / ("help", 頁面) / ("button", 文字)
EXTRA_SEARCH = [
    ("R–T 與 Tc", "PPMS", "電阻對溫度、找超導轉變溫度 Tc", "電阻 溫度 超導 轉變 Tc RT", ("analysis", "R–T 與 Tc")),
    ("多樣品 R–T 比較", "PPMS", "好幾顆樣品的 R–T 疊在一起比較", "比較 疊圖 多個", ("analysis", "多樣品 R–T 比較")),
    ("M–T 與 Tc", "SQUID", "磁矩對溫度、找 Tc", "磁化 磁矩 溫度 ZFC FC", ("analysis", "M–T 與 Tc")),
    ("M–H 迴線", "SQUID", "磁矩對磁場的迴線", "磁滯 hysteresis 迴線 磁場", ("analysis", "M–H 迴線")),
    ("石墨烯 G / 2D 峰", "Raman", "擬合 G、2D 峰，算層數相關的比值", "石墨烯 graphene 層數 擬合", ("analysis", "石墨烯 G / 2D 峰")),
    ("背景扣除", "Raman", "扣掉螢光背景", "baseline 背景 ALS", ("analysis", "背景扣除")),
    ("多檔峰值總表", "Raman", "很多檔的峰位、強度列成一張表", "峰值 表格 總表", ("analysis", "多檔峰值總表")),
    ("R–H：磁阻與 Hall", "PPMS", "磁阻 MR、Hall 載子濃度 n、遷移率 μ（自動對稱化 / 反對稱化）",
     "磁阻 MR Hall 霍爾 載子 濃度 遷移率 mobility 對稱化 RH", ("analysis", "R–H：磁阻與 Hall")),
    ("Hc2(T) 相圖與 GL 擬合", "PPMS", "上臨界場相圖、相干長度 ξ、WHH 的 Hc2(0)、平行場算厚度",
     "Hc2 臨界磁場 相圖 GL 相干長度 coherence WHH", ("analysis", "Hc2(T) 相圖與 GL 擬合")),
    ("BKT 轉變（2D 超導）", "PPMS", "Halperin–Nelson 擬合、I–V 的 α = 3",
     "BKT KT 二維 2D Halperin Nelson IV 冪次", ("analysis", "BKT 轉變（2D 超導）")),
    ("片電阻、電阻率", "PPMS", "R–T、R–H 的「幾何」換成 Ω/□ 或 Ω·cm（填寬、長、厚度）",
     "片電阻 sheet resistance 電阻率 resistivity 幾何", ("analysis", "R–T 與 Tc")),
    ("扣基板背景", "SQUID", "另外量一片基板，內插相減", "背景 基板 substrate Si 抗磁 扣除", ("analysis", "扣基板背景")),
    ("超導體積分率（ZFC / FC）", "SQUID", "−4πχ、退磁因子 N、屏蔽 / Meissner 比例",
     "體積分率 superconducting fraction 退磁 demagnetization 屏蔽 Meissner", ("analysis", "超導體積分率（ZFC / FC）")),
    ("Curie–Weiss 擬合", "SQUID", "χ = C/(T − θ) + χ0，有效磁矩 μ_eff", "居禮 外斯 順磁 有效磁矩 Curie Weiss",
     ("analysis", "Curie–Weiss 擬合")),
    ("emu/g、χ 換算", "SQUID", "M–T、M–H 的「換算」：除以質量（讀檔頭）或體積、換成 χ", "質量 mass 體積 磁化率 換算 單位",
     ("analysis", "M–T 與 Tc")),
    ("應變 / 摻雜分解（ωG–ω2D）", "Raman", "石墨烯的應變 ε 和摻雜 n（Lee 2012）", "應變 strain 摻雜 doping 向量 Lee",
     ("analysis", "應變 / 摻雜分解（ωG–ω2D）")),
    ("Si 校正、去宇宙射線、Voigt", "Raman", "光譜前處理：Si 520.7 校正位移、去尖刺；峰形 Voigt", "校正 Si 520 宇宙射線 cosmic 尖峰 Voigt",
     ("analysis", "石墨烯 G / 2D 峰")),
    ("管制圖（製程穩定度）", "Etching", "蝕刻率 ±3σ、連續偏移提醒", "管制圖 control chart SPC 3σ 穩定 腔體",
     ("analysis", "管制圖（製程穩定度）")),
    ("反推蝕刻時間", "Etching", "目標深度 → 建議蝕刻時間 ± 不確定度", "反推 時間 深度 目標 要蝕多久", ("analysis", "反推蝕刻時間")),
    ("期刊尺寸的圖", "PPMS", "圖的大小選期刊單欄 89 mm / 雙欄 183 mm：字 7 pt、存實際大小", "期刊 論文 尺寸 mm pt 單欄 雙欄 Nature",
     ("help", "PPMS")),
    ("材料峰分析（選材料）", "Raman", "選材料自動擬合特徵峰、判斷層數（MoS₂、WS₂、MoSe₂、WSe₂、NbSe₂、TaS₂、hBN…）",
     "材料 資料庫 MoS2 WS2 MoSe2 WSe2 MoTe2 NbSe2 TaS2 TaSe2 hBN 黑磷 Bi2Se3 TMD 層數 E2g A1g B2g",
     ("analysis", "材料峰分析（選材料）")),
    ("Raman mapping（分布圖）", "Raman", "mapping 檔的峰位、峰寬、層數、應變 / 摻雜、厚度分布圖",
     "mapping map 分布圖 掃描 影像 hyperspectral 應變 摻雜", ("analysis", "Raman mapping（分布圖）")),
    ("偏振（XX / XY、角度）", "Raman", "交叉 / 平行偏振分 A、E 模；角度掃描找主軸、異向比",
     "偏振 polarization XX XY 角度 異向 扶手椅 armchair", ("analysis", "偏振（XX / XY、角度）")),
    ("hBN 厚度（Raman 強度比）", "Raman", "主峰 / Si 強度比配合 AFM 校正換算厚度（📏 厚度校正）",
     "hBN 厚度 強度比 Si 校正 thickness", ("button", "📏 厚度校正")),
    ("OM 照片拼接", "Flake", "好幾張有重疊的照片自動拼成一張", "拼接 stitch mosaic 拼圖 大圖 tile", ("button", "🧩 拼接照片…")),
    ("框選找 flake（目標厚度）", "Flake", "框一塊範圍，自動描 flake、用 OM 校正挑目標厚度",
     "找 flake 框選 自動 厚度 篩選 搜尋 hunting", ("button", "⬚ 框選找 flake")),
    ("編輯 flake 邊框", "Flake", "選 flake 後拖頂點、雙擊邊加點、點頂點按 Delete 刪點", "頂點 邊框 編輯 加點 刪點 vertex",
     ("help", "Flake")),
    ("重現以前的圖（result.json）", "PPMS", "讀匯出的 result.json，同樣的檔案、分析、參數重畫",
     "重現 reproduce result.json 以前 同一張圖 重畫", ("button", "↻ 重現…")),
    ("色盲友善配色", "App", "曲線配色（⚙ 設定 → 外觀）", "色盲 配色 顏色 colorblind Okabe palette", ("settings", "外觀")),
    ("蝕刻速率趨勢", "Etching", "每次蝕刻的速率畫成趨勢", "速率 RIE 趨勢", ("analysis", "蝕刻速率趨勢")),
    ("多時間線性擬合", "Etching", "不同蝕刻時間的深度做線性擬合", "擬合 斜率 時間", ("analysis", "多時間線性擬合")),
    ("條件比較", "Etching", "不同條件的速率平均 ± 標準差", "比較 平均 標準差 條件", ("analysis", "條件比較（平均 ± 標準差）")),
    ("厚度分布圖", "AFM", "flake 每一點的厚度，標出最厚、最薄", "厚度 分布 平整", ("button", "厚度分布圖")),
    ("Ctrl + 滾輪放大圖", "PPMS", "按住 Ctrl（Mac 是 ⌘）在任何圖上轉滾輪，以滑鼠指的地方放大縮小", "放大 縮小 zoom 局部", ("help", "PPMS")),
    ("大照片（投影用）", "Samples", "匯出時讓某一步只放一張大的 OM 照片", "投影 照片 大 PPT 簡報", ("button", "📤 匯出 PPT")),
    ("網頁簡報", "Samples", "做成瀏覽器打開就能全螢幕播放的簡報", "html 網頁 簡報 投影 播放", ("button", "📤 匯出 PPT")),
    ("最近開過的資料夾", "PPMS", "「選資料夾」旁邊的「🕘 最近」：最近開過的資料夾點一下就開（AFM、樣品頁也有）",
     "最近 常用 歷史 上次 資料夾", ("button", "🕘 最近")),
    ("最近開過的設計檔", "Flake", "「📂 開啟」旁邊的「🕘 最近」：最近開過的 Flake 設計檔點一下就開",
     "最近 常用 歷史 上次 設計檔", ("button", "🕘 最近")),
    ("復原沒存檔的設計", "Flake", "Flake 設計沒存檔就關掉（或閃退）：下次開啟會問要不要復原", "閃退 當機 暫存 救回", ("help", "Flake")),
    ("打包錯誤紀錄", "App", "出問題時把錯誤紀錄、卡頓紀錄打包傳給維護的人", "錯誤 閃退 卡 回報", ("settings", "更新")),
    ("舊電腦模式", "App", "關掉動畫、照片用小一點，舊電腦比較順", "慢 卡 舊電腦 效能 省資源", ("settings", "外觀")),
    ("AI 連線（Claude）", "App", "讓 Claude 等 AI 看畫面、參數和結果，回答問題、給建議（預設關閉，你決定權限）",
     "AI Claude MCP ChatGPT 助理 建議 連線 截圖", ("settings", "AI 連線")),
]

# ---------------------------------------------------------------------------------------------- 新功能
# 版本 → [(頁面, 按鈕文字或功能標題, 一句話)]；更新後這些在提示列、搜尋結果標「新」，用過（按過）一次就不再標
NEW = {
    "0.18.0": [
        ("Raman", "材料峰分析（選材料）", "Raman 材料資料庫：MoS₂、WS₂、MoSe₂、WSe₂、NbSe₂、TaS₂、hBN…選材料自動擬合特徵峰、判斷層數"),
        ("Raman", "Raman mapping（分布圖）", "Raman mapping：峰位、峰寬、層數、應變 / 摻雜、厚度的分布圖，點一下看那一點的光譜"),
        ("Raman", "偏振（XX / XY、角度）", "偏振：XX / XY 分 A、E 模；角度掃描找主軸方向、異向比"),
        ("Raman", "📏 厚度校正", "Raman 強度比（主峰 / Si）→ 厚度的校正"),
        ("Flake", "🧩 拼接照片…", "OM 照片自動拼接；⬚ 框選找 flake（用 OM 校正挑目標厚度）；頂點可以拖、加、刪；顯微鏡設定分開校正"),
        ("Flake", "⬚ 框選找 flake", "框選一塊範圍，自動找目標厚度的 flake，不用一點一點描"),
        ("PPMS", "↻ 重現…", "從匯出的 result.json 一鍵重畫同一張圖（SQUID、Raman、Etching 也有）"),
        ("App", "⚙ 設定", "曲線預設改成色盲友善的配色（⚙ 設定 → 外觀可以換）；讀過的檔案快取有上限"),
    ],
    "0.17.0": [
        ("PPMS", "R–H：磁阻與 Hall", "R–H：對稱化 / 反對稱化、MR、載子濃度、遷移率（有磁滯可以分開上升 / 下降支）"),
        ("PPMS", "Hc2(T) 相圖與 GL 擬合", "Hc2(T) 相圖：GL 擬合相干長度 ξ、WHH 估 Hc2(0)、平行場算超導層厚度"),
        ("PPMS", "BKT 轉變（2D 超導）", "BKT：Halperin–Nelson 擬合 R(T)、I–V 的 α = 3"),
        ("SQUID", "扣基板背景", "扣基板背景（另外量一片基板，內插相減）；emu/g、χ 換算（質量讀檔頭）"),
        ("SQUID", "超導體積分率（ZFC / FC）", "超導體積分率，含退磁因子；Curie–Weiss 擬合"),
        ("Raman", "應變 / 摻雜分解（ωG–ω2D）", "應變 / 摻雜分解；Si 520.7 校正、Voigt、自動去宇宙射線、層數參考"),
        ("Etching", "管制圖（製程穩定度）", "管制圖：±3σ、連續偏移提醒；反推蝕刻時間"),
        ("AFM", "📰 論文用圖", "AFM：論文用圖、色盤、PSD / 自相關、3D、整批粗糙度、層數換算、台階函數擬合"),
        ("Flake", "🎨 估厚度", "用 OM 顏色估厚度（實驗室自己的校正）；匯出前自動做設計規則檢查"),
        ("Samples", "🏷 QR 標籤", "樣品 QR 標籤、狀態看板、進階搜尋（hbn<20 tc>5 有:afm）、相關量測檔"),
    ],
    "0.16.0": [
        ("App", "📝 筆記", "分析筆記：每個資料夾一份，記下想法和參數；AI 的建議也存在這裡（標成 🤖 AI），跟著資料走"),
    ],
    "0.15.0": [
        ("App", "⚙ 設定", "🤖 AI 連線：讓 Claude 等 AI 看畫面、參數和結果，回答問題、給建議（⚙ 設定 → AI 連線，預設關閉）"),
    ],
    "0.14.0": [
        ("PPMS", "📚 整批…", "整批跑：同一個分析＋參數套到資料夾裡每個檔案，結果接成一張摘要表（SQUID、Raman 也有）"),
        ("PPMS", "★ 範本", "分析範本：分析＋參數存起來，一鍵套用；改參數可以 Ctrl+Z 復原、Ctrl+Y 重做"),
        ("PPMS", "📋 複製方法", "複製處理方法：英文一段可以直接貼進論文；匯出結果、存圖也會附上方法"),
        ("AFM", "📄 匯出 CSV", "AFM 新的量法「粗糙度、顆粒」：Sa、Sq、Sz…，自動標出氣泡、殘膠；結果固定在最上面、校正收起來"),
    ],
    "0.12.9": [
        ("AFM", "?", "說明卡片的每一張都可以「▶ 帶我走一次」：一步一步亮起那個功能要按、要看的地方"),
    ],
    "0.12.7": [
        ("App", "📖 看說明", "提示列多了「📖 看說明」：直接翻到下一步那一張說明卡片；功能搜尋的結果也可以看說明"),
        ("Samples", "?", "說明卡片上面有目錄（點了直接跳過去）和搜尋框（打 CSV 只留下有提到的卡片）"),
    ],
    "0.12.5": [
        ("Flake", "?", "說明卡片可以用滾輪、PageUp / PageDown 捲到最下面；標題列寫還有幾張"),
    ],
    "0.12.4": [
        ("PPMS", "選檔案", "開檔前就知道可以讀什麼：滑鼠停在「選檔案」「選資料夾」上，寫出可以讀哪種檔、長什麼樣子、例子"),
        ("AFM", "選檔案", "滑鼠停在「選檔案」上：可以讀 Park 的 TIFF、Gwyddion 的 .gwy，還有例子和讀不了的"),
        ("Flake", "選範本檔（DXF / GDS）", "每個開檔按鈕都寫出可以讀什麼；讀不了時也會說這裡可以讀哪種檔"),
        ("Samples", "選資料夾", "樣品根目錄要選哪一層、樣品資料夾長什麼樣子，滑鼠停上去就看得到"),
    ],
    "0.12.3": [
        ("Flake", "🎯 一步一步帶我對位", "Flake 對位一點一點帶：點 marker、填座標、計算對位、檢查誤差"),
        ("Etching", "＋ 新增紀錄", "蝕刻精靈填到一半也會自動暫存：閃退、直接關掉，下次開啟問要不要復原"),
    ],
    "0.12.1": [
        ("EtchWizard", "▶ 帶我走一次", "新增蝕刻紀錄的精靈裡面也有導覽，一段一段帶你填"),
        ("ExportDialog", "▶ 帶我走一次", "匯出 PPT 視窗裡面也有導覽：選樣品 → 標題 → 大照片 → 說明 → 匯出"),
        ("Samples", "＋ 新增步驟", "步驟、結果的編輯視窗也會自動暫存：打到一半閃退、直接關掉，下次開啟問要不要復原"),
    ],
    "0.12.0": [
        ("App", "🔎 我想要", "打幾個字找功能，點了直接帶你去（F1 / Ctrl+K）"),
        ("App", "▶ 帶我走一次", "每一頁都有導覽：用範例資料一步一步帶你按一次"),
        ("Flake", "💾 存檔", "沒存檔時每 15 秒自動暫存，閃退、直接關掉都救得回來"),
        ("SettingsDialog", "📦 打包錯誤紀錄", "也會帶上卡頓紀錄：畫面停住超過 1 秒時在做什麼"),
    ],
    "0.11.1": [
        ("ExportDialog", "🖼 全部用大照片", "某一步只放一張大的 OM 照片（投影用）"),
    ],
}


# ---------------------------------------------------------------------------------------------- 功能搜尋、新功能（不碰 Tk）
PAGE_NAMES = {"PPMS": "PPMS", "SQUID": "SQUID", "Raman": "Raman", "Etching": "Etching", "Samples": "樣品",
              "Flake": "Flake 定位", "AFM": "AFM", "App": "上方工具列", "_meas": "量測頁"}
# 小視窗 → 打開它的按鈕（功能搜尋找到小視窗裡的功能時，先指這個按鈕）
DIALOG_OPEN = {"ExportDialog": ("Samples", "📤 匯出 PPT"), "SampleSettings": ("Samples", "⚙ 樣品設定"),
               "ImportDialog": ("Samples", "📥 從試算表匯入"), "ReviewDialog": ("Samples", "⚠ 待確認"),
               "EtchWizard": ("Etching", "＋ 新增紀錄"), "AfmImportDialog": ("Etching", "＋ 新增紀錄"),
               "PeakLabelDialog": ("Raman", "🏷 峰標註"), "RamanEditor": ("Raman", "✎ 編修光譜（橡皮擦 / 手動背景）"),
               "StageDialog": ("Flake", "📍 貼上平台座標表…"), "TemplateDialog": ("Flake", "▦ 樣板…"),
               "LayerDialog": ("Flake", "▤ 圖層表…"), "RoutePreview": ("Flake", "🧭 建議路線…"),
               "WriteSampleDialog": ("AFM", "✍ 寫入樣品…"), "SendEtchDialog": ("AFM", "→ 蝕刻精靈…"),
               "SettingsDialog": ("App", "⚙ 設定"), "TeamCodePrompt": ("App", "⚙ 設定"),
               "ScriptGuide": ("App", "⚙ 設定"), "BatchDialog": ("PPMS", "📚 整批…"),
               "DrcDialog": ("Flake", "📤 匯出"), "KanbanDialog": ("Samples", "📋 看板"),
               "MaterialDBDialog": ("Raman", "📚 材料資料庫"), "ThicknessCalDialog": ("Raman", "📏 厚度校正"),
               "StitchDialog": ("Flake", "🧩 拼接照片…"), "FindFlakeDialog": ("Flake", "⬚ 框選找 flake")}
MEAS = ("PPMS", "SQUID", "Raman", "Etching")


def used_key(scope, label):
    return f"{scope}:{norm(label)}"


def _vt(v):
    from .. import updater
    return updater.parse_version(v)


def _version():
    from .. import __version__
    return __version__


# ---------------------------------------------------------------------------------------------- 新功能
def new_items(app, key=None):
    """還沒用過的新功能 [(版本, 範圍, 文字, 說明)]；key = 只要這一頁（加上到處都有的 App）。"""
    since = app.state.get("new_from")
    if not since:
        return []
    out = []
    used = app.state.get("used", [])
    for ver, items in NEW.items():
        try:
            if not (_vt(since) < _vt(ver) <= _vt(_version())):
                continue
        except Exception:
            continue
        for scope, label, desc in items:
            if used_key(scope, label) in used:
                continue
            page = scope if scope in PAGE_NAMES else DIALOG_OPEN.get(scope, (scope,))[0]
            if key is None or page in (key, "App"):
                out.append((ver, scope, label, desc))
    return out


def build_index(app):
    """[(標題, 在哪裡, 說明, 範圍, 動作)]：按鈕（TIPS）＋ 分析清單 ＋ 其他（EXTRA_SEARCH）。"""
    out, seen = [], set()
    for scope, tbl in TIPS.items():
        if scope in ("*", "OMSlot", "NotesDialog", "HelpCard", "FigTools"):
            continue
        for label, v in tbl.items():
            if v is None or not isinstance(label, str) or label.startswith("re:"):
                continue
            title = norm(label)
            if len(title) <= 2 and not any(ch.isalnum() for ch in title):      # 只有圖示的（↑、⤢）：有完整名稱的那一個
                continue
            tip = v if isinstance(v, str) else v[0]
            if scope in DIALOG_OPEN:
                page, opener = DIALOG_OPEN[scope]
                where = f"{PAGE_NAMES.get(page, page)} →「{norm(opener)}」裡面"
            else:
                page = scope
                where = PAGE_NAMES.get(scope, scope)
            k = (title, where)
            if k in seen:
                continue
            seen.add(k)
            out.append((title, where, tip, scope, ("button", label)))
    for title, page, desc, kw, act in EXTRA_SEARCH:
        out.append((title, PAGE_NAMES.get(page, page), desc + "　" + kw, page, act))
    from . import filehints                       # 打副檔名（dat、gwy、dxf、tiff…）找得到可以開它的地方
    for title, page, desc, kw, act in filehints.search_items():
        out.append((title, PAGE_NAMES.get(page, page), desc + "　" + kw, page, act))
    return out


def search(index, query, limit=60):
    q = [t for t in query.lower().split() if t]
    if not q:
        return index[:limit]
    scored = []
    for e in index:
        title, where, desc = e[0].lower(), e[1].lower(), e[2].lower()
        hay = f"{title} {where} {desc}"
        if not all(t in hay for t in q):
            continue
        sc = sum(3 if t in title else (2 if t in where else 1) for t in q)
        if title.startswith(q[0]):
            sc += 2
        scored.append((-sc, len(title), e))
    scored.sort(key=lambda x: (x[0], x[1]))
    return [e for _, _, e in scored[:limit]]
