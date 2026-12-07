# 研究日誌（併入 Magic Tool）——設計文件（這一輪只是文件，還沒實作）

## 資料中心
- 實驗室共用的 Google Sheet「Sample Tracking」。「工作表1」只讀不寫（實驗室的人都會編輯）
- 程式新增四個分頁：步驟紀錄、樣品別名、製程計畫、編號規則
- 寫入用 Apps Script + LockService（共用的寫入方式在 `magic/yeep_core/gsync.py`）
- 表格維持「知道連結就能看」，所以表格裡不放任何 token；表格網址、通行碼只存在使用者電腦的設定裡

## 步驟紀錄（一步一列）
時間、樣品、步驟類型、輪次（marker n / contact n 對準 marker n）、參數（原文 + 結構化）、結果、備註、檔案路徑、記錄者、來源。
記錄者用共用的 `%LOCALAPPDATA%\Yeep\identity.json`。

## 縮寫
- (E) e-beam 蒸鍍、(S) 濺鍍
- OE_3nm = over-etching 3 nm
- R_1700 (SC) = 1700 Ω 且有超導
- hBN_32 = hBN 32 nm
- 舊資料由左到右視為先後順序；看不懂的列放進待確認清單

## 規則
- 每個樣品順序不同；一定要先有 marker 才能寫 contact（只提醒，不擋）
- 編號：每個使用者編號邏輯不同（例如 P038,39,35,36），用「別名」對應；從 `D:\data\<使用者>\` 判斷擁有者；
  用範例框選設定規則；比對不到就問一次並記住
- 照片：Synology Drive Client 同步資料夾（兩台電腦都已安裝），表格只存相對路徑；NAS 資料夾結構待提供
- 手機入口：未來實驗室助手的 Telegram bot（#樣品、拍照、/sample、/todo）

## 這一輪不做
研究日誌、別名、製程計畫的實作。
