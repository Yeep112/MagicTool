# Magic Tool：架構、資料夾、測試、發佈

實驗室分析工具（Python + Tk）：PPMS、SQUID、Raman、AFM、蝕刻紀錄、樣品製程、Flake 定位與電極設計。
使用者是實驗室的研究生，介面一律繁體中文。量測電腦是 qcodes 0.38.1 + Python 3.9，所以程式要能在 3.9 跑。

## 資料夾

| 位置 | 內容 |
|---|---|
| `MagicTool.pyw`、`run_magic.*` | 啟動 |
| `magic/gui/` | 介面（每一頁、小視窗、說明 / 導覽內容 `guide.py`、說明卡片 `help_cards.py`） |
| `magic/core/` | 不碰 Tk 的共用部分：設定（Magic Tool 的預設值）、匯出結果、整批、重現、處理流程 |
| `magic/yeep_core/` | **之後要抽成共用核心（yeep-core）的模組**：設定、身分、暫存、備份、結果檔、排版檢查、說明引擎、Google Sheet、發佈前檢查、更新小工具（見 `docs/core-modules.md`） |
| `magic/ppms`、`squid`、`raman`、`afm`、`readers/` | 各機台的讀檔與分析 |
| `magic/etching/` | 蝕刻紀錄、蝕刻率算法（`docs/etch-rate-methods.md`）、Google Sheet 同步 |
| `magic/layout/`、`magic/fab/` | Flake 定位、電極設計、繞線、製程規則、DXF / GDS |
| `magic/updater.py` | 檢查更新、發佈（publish）、收更新（receive） |
| `magic/selftest.py` | 自我測試（實際開視窗操作每個功能、排版、流暢度） |
| `tests/` | pytest（數值計算、檔案格式、不需要視窗的部分） |
| `notebooks/` | Jupyter 範例（發佈前會清掉輸出） |

每台電腦自己的設定在 `%LOCALAPPDATA%\MagicTool\`（Mac：`~/Library/Application Support/MagicTool/`）：
`settings.toml`、`gui_state.json`、`secrets\`（金鑰）、`logs\`、`autosave\`。使用者名字在所有軟體共用的
`%LOCALAPPDATA%\Yeep\identity.json`。這些都不在程式資料夾裡，也不會上 GitHub。

## 資料約定
- 匯出的 `result.json` 是 schema 2：原本的欄位全部保留，另外加 `schema`、`format`（magic-sample-result）、
  `provenance`（params、app、app_version、user，來源是 qcodes 時有 qcodes_guid）。沒有 schema 的舊檔當作 schema 1，照樣讀得到
- 軟體互相呼叫的網址格式先定為 `yeep://<軟體>/<動作>?參數`（這一輪只定格式）

## 怎麼測試
```
python -m pytest -q tests              # 數值、格式（沒有 tkinter 的電腦會跳過介面相關的）
python -m magic selftest --release      # 實際開視窗：每個功能、每個按鈕、排版（100% / 125% / 150%）、流暢度
```
雲端（`.github/workflows/test.yml`）：Windows、Windows cp950、Mac、Linux、Linux 125%、Linux 150%、Linux 舊電腦（1 CPU / 2 GB）、
Windows Python 3.9（量測電腦）全部都要過。

## 怎麼發佈
Claude 推到 `pending` → 雲端測試 → 開 pending → main 的 PR（AI 審查）→ 使用者在自己電腦雙擊 `收更新.bat`
（再測一次、量流暢度、發佈前檢查）→ 發佈到 main。不要在 GitHub 上按 Merge，也不要直接推到 main。詳見 `發佈與更新.md`。

發佈前檢查（`magic/yeep_core/release.py`，任何一項沒過就停下來說明）：git 的 user.email 是 GitHub 的 noreply 地址；
CLAUDE.md、docs/ 都在；要發佈的檔案裡沒有 .db、token 格式的字串、寫死的 IP、Google Sheet 網址；自我測試通過。

commit 第一行（GitHub Desktop 的 Summary）：`Magic Tool v0.52.0：<重點>`。
