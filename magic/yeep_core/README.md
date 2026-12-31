# yeep_core 各模組（yeep-core 1.9.0）

2026-12-12 從 Magic Tool 的 `magic/yeep_core/`（v0.63.0）抽成獨立 repo `Yeep112/yeep-core`；各軟體用 `tools/vendor.py` 複製固定版本。
下面是當時 Magic Tool 寫的說明（「從哪裡搬來」「Magic Tool 專用、留在原地的」指的是 Magic Tool 裡的位置）。

| 模組 | 做什麼 |
|---|---|
| `sampletags.py` | 1.9.0 新增：樣品的標籤，所有軟體共用（`%LOCALAPPDATA%\Yeep\sample_tags.json`；`get`／`set_tags`／`add`／`remove`／`all_tags`／`samples_with`；別的軟體改了會重讀、只改自己那個樣品） |
| `pptx.py` | 1.10.0 新增（從 Magic Tool 的 fab/pptx_writer.py 搬來）：不用 python-pptx 的最小 .pptx 產生器（`Deck`、`Slide.text/image/table/rect/line`）；LowTempAnalysis 簡報籃、Magic Tool 匯出 PPT 共用 |
| `telegram.py` | 1.11.0 新增（從 LowTempAnalysis 的 lta/core/telegram.py 搬來）：用你自己的 bot 傳訊息給你自己（`%LOCALAPPDATA%\Yeep\telegram.json`，token 在 Windows 用 DPAPI 加密）；`deliver`／`notify` 沒網路先排隊（`telegram_outbox.json`），`flush` 補傳；`get_updates` 讀你傳給 bot 的訊息（Tallomi 傳訊息記帳）；1.12.0 加附圖的 `send_photo`／`deliver_photo`（LowTempAnalysis 量完的 run 附縮圖） | 1.12.0 |
| `findhelp.py` | 1.8.0 新增：找功能的引擎（同義字、打錯一個字也找得到、用過次數加分、找不到時「最接近的」、快捷鍵）、`UseLog`（用了幾次，只存在這台電腦）、`MissLog`（找不到的字）。內容由各軟體給；LowTempAnalysis v2.67.0 起用，Magic Tool 的 `featuremap.py` 之後可以換成它 |
| `yeepmsg.py` | 1.6.0 新增：軟體之間互傳的小訊息（收件匣 `%LOCALAPPDATA%\Yeep\inbox\<id>\`；open／updated／prefs／note，context 只收安全的名字和編號、7 天過期、`_log.jsonl` 傳送紀錄）、共用外觀設定 `prefs.json`、`announce`／`announced`（各軟體認得的訊息格式，Yeep Hub 體檢比對）；1.7.0 多 `forget_taken`（紀錄裡拿走了的刪掉）、`clear_prefs`（不再共用外觀） |
| `ghauth.py` | 1.2.0 新增：查 api.github.com 時借用這台電腦已登入 GitHub 的帳號（`git credential fill`，不跳登入視窗、只放記憶體、只加在 api.github.com）；`rate_limited` 認得查詢次數用完 |
| `mcpconfig.py` | 1.4.0 新增：把 MCP 伺服器加進 Claude Desktop 的設定（只動自己那一項、留 .bak、寫完再讀確認）；`claude_running` 看 Claude Desktop 是不是開著（開著時它會把設定存回去、蓋掉剛加的）；`has_server` 隨時檢查還在不在；Store 版的設定位置也找 |
| `receivemark.py` | 1.3.0 新增：收更新「正在收」「上次收」的紀錄（開發資料夾的 `.git/yeep-receive.json`）；資料夾雙擊的收更新和 Yeep Hub 的收更新互相知道，同時收會擋下來（`Busy`），收完留下誰收了哪一版、有沒有發佈；1.5.0 起 `Capture`＋`finish(tail=)` 存收更新視窗最後幾行（沒發佈時 Yeep Hub 說得出原因） |
| `testguard.py` | 1.13.0 新增：**只給測試用**。測試只能碰暫存資料夾：`guard_receivemark(那個軟體的 receivemark)` 讓收更新紀錄碰到暫存以外就直接失敗（使用者電腦上有真的開發資料夾，讀到真的紀錄測試結果會跟著變；雲端也抓得到）；1.14.0 `guard_shared_data(identity=, sampletags=, telegram=)`：共用的 identity.json、sample_tags.json、telegram.json 也只能在暫存裡（看函式回傳的路徑，`only_temp_result`）；`guard(obj, name, mode="raise"／"quiet")` 包別的函式、`inside_temp`、`allowed()`、`YEEP_TEST_ROOTS` |
| `hang.py` | 1.18.0 新增：整個視窗停住再也沒回來（只好強制關掉）、突然不見時，下次打開交出「停在哪個檔第幾行」；只有檔名、行號、函式名 |
| `tkgc.py` | 1.19.0 新增：tkinter 的變數、圖、字型在背景執行緒被回收時先記下來，輪到主執行緒再刪；以前會停下來等，兩邊互等整個軟體卡死（從 LowTempAnalysis v2.166.0 搬來） |
| `keyclick.py` | 1.20.0 新增：tkinter 用 Frame／Label 拼的「可以點的方塊」，Tab 走得到、Enter 或空白鍵＝點一下、走到時有框、會自己捲進來；`install(root)` 叫一次就好 |
| `prepush.py` | 1.3.0 新增：推 pending 之前的檢查（版本號要比 main 新＝收過的版號不再推、接在最新的 pending 和 main 後面；launcher 同版號可以但 tag 在就不行）；各軟體 `tools/prepush.py` 呼叫 |
| `hubstatus.py` | 1.1.0 新增：寫給 Yeep Hub 卡片的即時數據（`%LOCALAPPDATA%\Yeep\status\<id>.json`；`YEEPHUB_STATUS_DIR` 改位置），錯誤一律吞掉 |
| `updategate.py` | 1.15.0 新增：收更新時用**舊版**檢查新版多了什麼（連網、叫別的程式、新網站、看不懂的程式檔、動到檢查本身）；有才停下來問，背景收的跳視窗 |
| `netlock.py` | 1.15.0 新增：不用連網的軟體給一份專用的 Python，用 Windows 防火牆整個擋掉往外的連線（規則由使用者按一次同意） |
| `vendor.py` | 1.0.0 新增：把這個套件（或幾個模組）複製進某個軟體、寫 `_yeep_core.json`（版本、指紋）、`verify` 檢查複製來的檔沒有被直接改 |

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
| `updater_base.py` | 版本號比較、release.json、更新說明、GitHub 網址、下載 | `magic/updater.py` | 收更新 / 發佈的流程、「沒通過雲端測試不能發佈」那道關卡（`magic/updater.py`；這是發佈的安全關卡，要搬要另外確認） |

## 之後抽出去的步驟（還沒做）
1. `magic/yeep_core/` 搬成獨立的 repo / 套件 `yeep_core`
2. Magic Tool 的 `from ..yeep_core import X` 改成 `from yeep_core import X`
3. LowTempAnalysis 等軟體開始用同一份
