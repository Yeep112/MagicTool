# 開發紀錄（給接手的對話 / AI 看）

每次改程式都在這裡記一段：改了什麼、改了哪些檔案、為什麼這樣做、還沒做完的。
**開始改之前先讀這份**，再到 GitHub 看 `pending` 和 `claude/*` 分支有沒有還沒發佈的工作，
新的工作要接在它們後面（不然推 pending 會蓋掉別人的）。
使用者看的更新說明在 `release.json`；這份寫給開發的人，可以寫技術細節。

---

## v0.54.0（推到 pending，等使用者收更新）

### 共用程式碼紀錄（2026-12-07，另一個對話接著做，一起放在 v0.54.0）
- 新增 `docs/shared-code.md`（LowTempAnalysis 的 repo 裡有一份一模一樣的）：記哪些程式碼 / 檔案格式兩邊共用、正本在哪、
  另一邊有沒有在用、最近一次改、指紋。第一筆：`numbering.py`（正本 = 這裡的 `magic/yeep_core/numbering.py`，
  LowTempAnalysis 還沒用，之後「樣品資料夾」從 .db 路徑找樣品編號時整個複製成 `lta/core/numbering.py`）。
- 規則：改共用的模組或格式 → 兩個 repo 的 `docs/shared-code.md` 一起更新，**兩個 repo 的 `docs/worklog.md` 都記一筆**。
  寫進 CLAUDE.md / AGENTS.md 的固定規則、`docs/core-modules.md` 的 numbering 那一列。
- `tests/test_shared_code.py`：比對 numbering.py 的指紋（換行統一成 \n 的 SHA-256 前 12 碼）和紀錄一樣；
  改了 numbering.py 卻沒更新紀錄就失敗。
- LowTempAnalysis 那邊同時記在它的 v2.47.0 worklog。

接在 pending 的 4f3a66c（另一個對話的「v0.53.0：收更新的自我測試在背景跑、電腦忙時等一下再量流暢度」）後面。
那一版還沒收更新，所以 v0.54.0 推 pending 時兩個會一起發佈。

### 研究日誌（設計見 `docs/research-log.md`）
- 新增 `magic/yeep_core/journal.py`：一筆一列、只新增；修改 = 新增一筆 `supersedes` 指向舊的、刪除 = state=deleted；
  `fold()` 套用；`check()` 規則（contact / top gate 之前要有 marker、對準的 marker 要存在）；
  本機快取 `journal_cache.json` + 待送 `journal_outbox.json`（`Journal` 類別，鎖只鎖改清單那一下，不鎖網路）；
  寫進試算表每格加 `'`（不然日期、038 會被 Google Sheet 轉格式）。
- 新增 `magic/yeep_core/numbering.py`：每個使用者的編號系列（learn / canonical / expand 簡寫 P038,39,35,36 /
  find_in_name 從 db 檔名找編號 / user_from_path 從 `D:\data\<使用者>\`）。還沒有介面用到，給之後的「編號規則」分頁、LowTempAnalysis。
- 新增 `magic/fab/journal_link.py`：樣品紀錄 ↔ 日誌（step_entry、state_entry、result_entry、new_sample_entry、
  import_entries 每顆樣品一筆舊紀錄、writer 寫「日誌」分頁、line 時間軸一行）。
- 新增 `magic/gui/journal_window.py`：日誌視窗（時間軸、篩選、搜尋、雙擊跳到那一步、＋ 記一筆、↻ 同步、⇩ 匯入舊資料…）。
- `magic/gui/samples_page.py`：add_step / edit_step / delete / change_state / save_results / create_sample 之後記一筆
  （`log_journal`、`journal_step`、`journal_delete`、`sync_journal`）；按鈕「≣ 日誌」在中欄「製程時間軸」標題那一排（放左欄會把很擠時的「待確認」擠掉，自我測試抓到）。
  設定 `samples.journal`（預設開）。
- `magic/gui/samples_edit.py` StepEditor：`marker_rule()`。新增時看插入位置之前有沒有 marker；編輯時只有「改成」contact / top gate 才檢查。

### 工作表1 安全寫回（`magic/fab/sheet_sync.py`）
- `push(rec, sheet, values, owner, force)`：紀錄的 user ≠ 這台的使用者 → `NotMine`（不寫）。
- 寫完記 `rec["sync_base"]`（那一列軟體管的格子：status / type / start / process / remark）。下次寫之前比對：
  試算表現在 ≠ base 而且 ≠ 軟體要寫的 → `SyncConflict(diff)`，不覆蓋。`force=True` 才覆蓋。沒有 base 的舊紀錄照舊寫（寫完開始記）。
- update 時 expect 帶上剛剛讀到的格子（Apps Script / gspread 會再比對一次）。
- samples_page `_push_jobs`：每個樣品最新的 base 記在 `self._sync_bases`（背景執行緒寫完馬上更新），
  連續改好幾次時才不會拿舊的 base 誤判衝突；`rec["sync"]["seq"]` 讓舊的寫入結果不會把新的修改標成已寫（自我測試抓到的 bug）。
- SyncDialog：「⚠ 被別人改過的（N）」列出差異 → 問要不要用軟體的覆蓋。

### 其他
- `magic/fab/sheet.py` parse_status：「-」= 放棄，不再加待確認（使用者確認過：31 筆「-」都是放棄）。
- `magic/gui/app.py`：`App(start="journal")`（不預先建其他頁，切到別頁才開始 `_prebuild`）；常用頁 `state["fav_pages"]`、
  `all_keys(favs)`、`nav_menu`（NavBar 右鍵）、`toggle_fav` 重建切換列；最近用過 `state["recent_pages"]`、Ctrl+Tab `switch_back`；
  每 20 秒寫心跳 `updater.heartbeat_write()`。`magic/gui/widgets.py` NavBar 多 `on_menu`。
- 入口：`python -m magic journal`、`run_magic.bat journal`、`run_magic.command journal`、`magic/install.py` 開始功能表
  「Magic Tool 研究日誌」（使用者要重新跑一次 install.bat）。
- `magic/updater.py` 收更新：`wait_others_closed()` 量流暢度前偵測開著的 Magic Tool（心跳 60 秒內），響一聲請使用者關掉，
  最多等 45 秒，沒關照樣測；完成提醒用 `summarize_success / summarize_failure` 寫通過幾項 / 哪一項沒過。
  （「最後再量一次、兩次取好的」沒有做：等於放寬流暢度門檻，要使用者明確同意才做。）
- `tools/extract_yeep_core.py`：試抽 yeep_core 成獨立套件並在乾淨的 Python 裡逐一 import；`tests/test_journal.py` 每次檢查。
- 說明：guide.py TIPS（新按鈕）、PARENT（JournalWindow、PickSample）、NEW["0.54.0"]；README、docs/core-modules.md、
  docs/research-log.md、發佈與更新.md；release.json → 0.54.0。
- 測試：`tests/test_journal.py`、`tests/test_v0540.py`；selftest `_gui_v0540`（日誌、marker 規則、常用頁、Ctrl+Tab）。

### 狀態 / 還沒做完
- pytest 全過；GUI 自我測試全過（Linux、Python 3.12、Xvfb）。
  - 自我測試抓到、已修：①連續改好幾次時拿到舊的 sync_base 誤判衝突（`_sync_bases`、`seq`）；
    ②「≣ 日誌」放左欄會把很擠時的「✓ 沒有待確認」擠掉 → 移到中欄時間軸標題；
    ③ `_gui_samples_091` 把「推測是 marker」的步驟改成 contact 被擋 → 推測（`guess`）的步驟改種類不擋（使用者同意）。
  - 這個沙箱沒有中文字型：`_gui_v0440` 的 Flake 右欄 1500×480 排版在 v0.53 基準版也一樣過不了，以雲端為準。
  - 在 git clone 裡跑自我測試時，開發資料夾會真的去問 GitHub 有沒有 pending，「待發佈提示列」會出現、把視窗擠矮；
    要和基準版比較請在 worktree 裡跑。
- 還沒做：LowTempAnalysis 連到樣品寫量測紀錄、自由筆記介面、編號規則分頁、製程計畫 / 待辦、Telegram。
