# 研究日誌（實驗筆記）——v0.54 起已實作

## 資料放哪裡
- 實驗室共用的 Google Sheet「Sample Tracking」。
  - **「日誌」分頁**：一筆紀錄一列，只新增、不改舊的列（第一次寫入時自動新增分頁）。
  - **「工作表1」**：實驗室的人都會手動編輯。軟體寫回時只寫自己的樣品；那一列被別人手動改過（而且和軟體要寫的不一樣）
    就先不覆蓋，列在 ☁ 試算表 →「⚠ 被別人改過的」讓使用者決定（`magic/fab/sheet_sync.py` 的 `sync_base`、`SyncConflict`）。
- 寫入用 Apps Script + LockService（和樣品試算表同一組網址、通行碼；`magic/yeep_core/gsync.py`），或服務帳號。
- 表格維持「知道連結就能看」，所以表格裡不放任何 token；表格網址、通行碼只存在使用者電腦的設定裡。
- 這台電腦另外存一份：`%LOCALAPPDATA%\MagicTool\journal\journal_cache.json`（讀回來的）、`journal_outbox.json`（還沒送出的）。
  沒網路時先存在這裡，下次再送；送過但沒收到回應的，下次會先比對 ID，不會送兩次。

## 一筆紀錄（`magic/yeep_core/journal.py`）
ID、時間、使用者（樣品擁有者）、樣品（可以空、可以好幾顆）、類型、輪次、對準（contact 對準第幾次 marker）、參數原文（試算表的寫法）、
參數（JSON）、結果（JSON）、備註、檔案（Synology 的相對路徑）、連結、記錄者、來源、取代、狀態（ok / draft / deleted）。
- 修改 = 新增一筆「取代」舊的；刪除 = 新增一筆 state=deleted。好幾個人同時寫不會互相蓋掉，也留得下完整歷史。
- 每一格都用 `'` 開頭寫進去（Google Sheet 才不會把「2026-12-07 18:05」、「038」轉成日期、數字）。
- 記錄者用共用的 `%LOCALAPPDATA%\Yeep\identity.json`。
- 類型已經預留自由筆記：idea（想法）、meeting（組會）、literature（文獻）。介面之後再開放，資料格式不用改。

## 什麼時候記
樣品頁每次新增 / 修改 / 刪除一步、改狀態、填結果、建立新樣品，都同時記一筆（`magic/fab/journal_link.py`）。
「⇩ 匯入舊資料…」：每顆樣品記一筆舊紀錄（以前每一步沒有日期，只用開始日期）；匯入過的不重複。

## 入口
- 樣品頁「≣ 日誌」：依日期排的時間軸、我的樣品 / 全部使用者、種類、搜尋；雙擊跳到樣品頁的那一步。
- 「✎ 寫筆記…」（日誌視窗）：自由筆記 idea（想法）/ meeting（組會）/ literature（文獻）。
  標題 → 「參數原文」、內容 → 「備註」、DOI / 網址 → 「連結」；樣品可以空白（一般想法）或好幾顆（組會討論 150、151）。
  雙擊筆記 = 修改 / 刪除（一樣是新增一筆取代）；種類篩選「自由筆記」只看筆記。沒網路也能記（outbox），寫到一半自動暫存。
- 篩選：樣品（完全相同、不分大小寫；好幾顆用 、 分開 = 任一顆）、期間（最近 7 / 30 / 90 天、今年、自訂日期），
  有設日期時沒有日期的舊資料不顯示（`journal_link.filter_entries`）。
- 附件：筆記的「檔案」欄只存同步資料夾裡的相對路徑（從樣品根目錄往上找名字是 SynologyDrive… 的那一層算；
  找不到就從樣品根目錄算），用 / 分開；同步資料夾外面的檔案不收（別台電腦打不開）。檔案本身不複製、不上傳。
- 開始功能表「Magic Tool 研究日誌」（`python -m magic journal`、`run_magic.bat journal`）：直接打開日誌，
  其他頁要切過去才建立（開起來比較快）。

## 縮寫（試算表的寫法）
- (E) e-beam 蒸鍍、(S) 濺鍍
- OE_3nm = over etching 3 nm
- R_1700 (SC) = 電阻 1700 Ω，有量到超導
- hBN_32 = hBN 32 nm
- 狀態「-」= 放棄（v0.54 起不再列進待確認）
- 舊資料由左到右視為先後順序；看不懂的列放進待確認清單

## 規則
- 每個樣品的順序、要做的事都不同；但**一定要先有 marker 才能做 contact / top gate**：新增時擋下來並說明
  （舊資料原本就沒有 marker 的不擋，只在「改成 contact」時檢查）。
- 編號：每個使用者的編號邏輯不同（例如另一位使用者的 P038,39,35,36）。樣品的身分 = 使用者 + 編號；
  `magic/yeep_core/numbering.py` 從範例學系列、展開簡寫、從 db 檔名（db 通常用編號取名）和 `D:\data\<使用者>\` 找出是誰的哪一顆。
- 照片：Synology Drive Client 同步資料夾，表格只存相對路徑。

## 之後
- LowTempAnalysis 存圖時連到樣品，寫一筆量測紀錄（db 檔、run ID、R、Tc）：用 `yeep_core.journal` + `yeep_core.numbering`
- 手機入口：Telegram bot（獨立的 Apps Script 專案接，bot token 不放在 Sample Tracking 的 Apps Script 裡：有編輯權的人看得到）
- 製程計畫 / 待辦（取代 Status 欄裡的「RIE(8/7)」）、每週摘要 PPT
