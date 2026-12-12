# 共用核心模組（yeep_core）

之後要把幾個軟體都要用的東西抽成一個共用核心（yeep-core），LowTempAnalysis、launcher 等 Python 程式直接拿去用，
不用每個軟體各寫一份、各自修 bug。這一輪（v0.52）先把它們集中到 `magic/yeep_core/`，把 Magic Tool 專用的部分切開。
**功能不變**；舊的 import 路徑都還能用。要抽出去時，整個 `magic/yeep_core/` 搬走即可。

規則（pytest `tests/test_v0520.py` 會檢查）：yeep_core 裡只能 import 標準函式庫、第三方套件或 yeep_core 自己；
能在 Python 3.9 跑；文字檔一律 utf-8。

| 模組 | 做什麼 | 從哪裡搬來 | Magic Tool 專用、留在原地的 |
|---|---|---|---|
| `settings.py` | 設定資料夾位置（Windows / Mac / Linux）、讀寫 JSON / TOML、合併預設值、安全寫檔 | `magic/core/settings.py` | 預設值（DEFAULTS）、設定檔名、輸出資料夾、蝕刻紀錄 / 金鑰位置（`magic/core/settings.py`） |
| `identity.py` | 共用的 `%LOCALAPPDATA%\Yeep\identity.json`（`{"name": ...}`） | 新的 | 樣品設定、蝕刻精靈怎麼用它（`samples_page.py`、`etch_wizard.py`）；測試時放到 MAGIC_DATA 裡（`core/settings.py`） |
| `autosave.py` | 沒存檔的工作自動暫存 / 復原 | `magic/core/autosave.py`（整個） | 暫存資料夾、各種工作的名稱（`core/autosave.py` 呼叫 configure）；編輯視窗的 `DraftMixin`（`gui/drafts.py`） |
| `backup.py` | 改檔前留一份（加時間）、只留最近 N 份、還原 | 新的（整理自更新、紀錄檔升級的備份做法） | 什麼時候要備份 |
| `result.py` | result.json schema 2（provenance）、讀 schema 1 / 2、參數和預設的差異、重現時找來源檔 | `magic/core/reproduce.py`、`core/records.py` | 每一頁要存哪些參數、匯出的圖和表（`core/records.py`、`gui/page.py`）；差異的小視窗（`gui/repro_diff.py`） |
| `layoutcheck.py` | 被切掉的文字 / 按鈕、超出視窗 | `magic/selftest.py` | 要檢查哪些頁、哪些小視窗、截圖（`selftest.py`） |
| `help.py` | 說明引擎：去圖示比對、由內而外找範圍、正規表示式、「我想要…」搜尋 | `magic/gui/guide.py` | 說明的內容（TIPS、STEPS、NEW…）、滑鼠提示和說明卡片的畫面（配合主題顏色） |
| `gsync.py` | Google Sheet：Apps Script / 服務帳號兩種寫入、公開連結讀取、A1 位置、SheetError | `magic/etching/gsync.py`、`etching/store.py` | 蝕刻紀錄的欄位對應、別名、設定（`etching/gsync.py`） |
| `release.py` | 發佈前檢查：git noreply email、CLAUDE.md / docs、.db / token / IP / Google Sheet 網址 | 新的 | 在哪裡呼叫（`updater.publish`，publish.bat 和收更新都會跑） |
| `journal.py` | v0.54 研究日誌：一筆一列、只新增（修改 / 刪除 = 新增一筆取代）、規則檢查（contact 之前要有 marker）、時間軸、和試算表的一列互轉、本機快取 + 待送清單（沒網路也能記） | 新的 | 樣品紀錄 ↔ 日誌（`magic/fab/journal_link.py`）、日誌視窗（`gui/journal_window.py`） |
| `numbering.py` | v0.54 樣品編號規則：從範例學系列（P038 → 字首 P、三位數）、展開簡寫（P038,39,35,36）、從 db / 照片檔名找編號、從 `D:\data\<使用者>\` 找使用者 | 新的 | 之後的「編號規則」分頁、LowTempAnalysis 連到樣品（兩邊共用：改了要照 `docs/shared-code.md` 兩個 repo 都記一筆） |
| `tmpfiles.py` | v0.60 暫存資料用完就刪：`mkdtemp(prefix)` 記下來、`remove`、結束時 `cleanup`（atexit）、`sweep_old("magic_")` 清掉超過兩天的殘留 | 新的 | 自我測試、匯出 PPT、更新；LowTempAnalysis 有一模一樣的 `lta/core/tmpfiles.py`（見 `docs/shared-code.md`） |
| `testtiming.py` | v0.62 自我測試計時：每一段花多久（巢狀扣掉裡面的）、最花時間的 5 項、預計還要幾分鐘、`lap` 不用重新縮排就能分段 | 新的 | `magic/selftest.py`；LowTempAnalysis 有一模一樣的 `lta/core/testtiming.py`（見 `docs/shared-code.md`） |
| `netstate.py` | v0.63 網路狀態（`is_offline_error` 分辨沒網路和真的壞了、`probe`）、和 LowTempAnalysis 共用的離線模式開關（`Yeep\network.json`）、`state_text` | 新的 | `gui/offline_sync.py`（離線模式跟著共用開關）、`updater.net_ok`（收更新先看網路）、檢查更新的離線說明；LowTempAnalysis 有一模一樣的 `lta/core/netstate.py`（見 `docs/shared-code.md`） |
| `sharedqueue.py` | v0.63 待同步摘要（和 LowTempAnalysis 共用）：`write` / `read_all`、`stale` / `remind_due`（排超過 7 天提醒一次）、`recovered_text` | 新的 | `gui/offline_sync.py`（寫自己的摘要、清單裡列出 LowTempAnalysis 排隊的、恢復提示、7 天提醒）；LowTempAnalysis 有一模一樣的 `lta/core/sharedqueue.py` |
| `helprefs.py` | v0.63 說明對照介面：找出「⚙ 設定 → 分頁 →「選項」」、比對設定視窗真的有 | 新的 | `selftest._gui_help_refs`；LowTempAnalysis 的自我測試也用一模一樣的 `lta/core/helprefs.py` |
| `updater_base.py` | 版本號比較、release.json、更新說明、GitHub 網址、下載 | `magic/updater.py` | 收更新 / 發佈的流程、「沒通過雲端測試不能發佈」那道關卡（`magic/updater.py`；這是發佈的安全關卡，要搬要另外確認） |

## 之後抽出去的步驟
0. **v0.54 試抽**：`python tools/extract_yeep_core.py [輸出資料夾]` 把 `magic/yeep_core/` 複製成獨立的 `yeep_core` 套件
   （含 pyproject.toml，版本 = Magic Tool 的版本），再開一個乾淨的 Python（`-I`）只看那個資料夾，每個模組 import 一次。
   pytest（`tests/test_journal.py`）每次都跑：任何模組偷偷依賴 Magic Tool 就會失敗。
   LowTempAnalysis 要先用研究日誌時，可以把輸出的 `yeep_core/` 整個複製過去（或 `pip install <輸出資料夾>`）。
1. `magic/yeep_core/` 搬成獨立的 repo / 套件 `yeep_core`（還沒做）
2. Magic Tool 的 `from ..yeep_core import X` 改成 `from yeep_core import X`
3. LowTempAnalysis 等軟體開始用同一份
