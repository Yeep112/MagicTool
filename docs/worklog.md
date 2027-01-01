# 開發紀錄（給接手的對話 / AI 看）

每次改程式都在這裡記一段：改了什麼、改了哪些檔案、為什麼這樣做、還沒做完的。**新的在最上面，一個版號一段**（v0.74.0 整理過）。
**開始改之前先讀這份**，再到 GitHub 看 `pending` 和 `claude/*` 分支有沒有還沒發佈的工作，
新的工作要接在它們後面（不然推 pending 會蓋掉別人的）。
使用者看的更新說明在 `release.json`；這份寫給開發的人，可以寫技術細節。

---

## 進行中

- **`claude/rules` 上等著的（2027-01-01，Yeep Hub 對話，只改規則，跟著下一版一起收）**：使用者 21:21「如果開始跑測試了 新加的任何功能都可以並進下一個版本 不要因此打斷測試 寫進所有軟體的repo中」。`CLAUDE.md`（有整份規則的 `AGENTS.md` 也是）多一節「測試跑起來以後，新加的功能併進下一版」。原本「不打斷已經在跑的測試」裡「沒過 → 修正和新功能一起推」改成只推修正。

（多對話更新規則，見 CLAUDE.md「好幾個對話同時更新」：開工時在這裡寫一行「誰（哪個對話／主題）、佔哪個版本、改哪些檔案、開始時間」，推上 pending 後拿掉）

## v0.127.0（2026-12-31，Yeep Hub 對話）— 給別人用之前的 20 件事補完：看得清楚、只用鍵盤、送出去之前先問、簡報不連網；圖在背景被回收不再停住｜狀態：做完，推 pending

使用者 2026-12-31 13:13 給影片「App 不會被告的 20 件事」（以後任何軟體都要確認），13:44「把沒有完成的都做完」。`docs/上線檢查.md` 原本 7 項「還沒」→ 0。

- **對比**（`theme.py`）：量四種外觀 × 8 種底色。最小的說明字（`FAINT`，8pt）只有 2.3～3.6:1，`SUCCESS`、`WARNING` 的字 2.8～3.3 → 全部 ≥ 4.5。色調照舊，只往深（深色外觀往亮）調。
- **只用鍵盤**（新檔 `gui/keynav.py`）：Tab 走到整個元件、方向鍵換格、Enter／空白鍵走同一個 `_click`。接在 `_CanvasRow`（按鈕列、標籤、單選、步驟、分頁…全部）、`NavBar`、`FeatureList`；`keynav.one` 給可以點的字（左上角標誌、訊息、網路、說明的「⋯」）。沒有格子時 Tab 跳過。
  用程式在每一頁按 Tab 走過：以前 PPMS 頁 25 個可點的走不到 10 個（分頁、分析清單都到不了），現在看得到的都到得了。Flake 畫布上的拖拉照舊要滑鼠。
- **送出去之前先問**（`sheet_setup.ok_to_send`，`etch_wizard` 寫入時）：只有「資料夾裡有團隊設定檔而自動接上」的電腦問一次；自己貼設定碼的，接的時候畫面就寫了。選「否」＝關掉 `gsheet_enabled`。自動測試（`prompts=False`）不跳。
- **簡報不連網**（`html_deck.py`）：拿掉 Google Fonts／Fontshare 的連結，每種風格換成 Windows、Mac 本來就有、感覺接近的字型（`_NEAR`）。
- **圖在背景被回收**：以前 `app.py` 自己的 `safe_del` 只管變數；`Image.__del__` 照舊等主執行緒（v0.125.0 雲端紀錄 Mac、Linux 各一次 `main thread is not in main loop`）。換成 yeep-core 1.19.1 的 `tkgc`（圖、字型、Pillow 的圖都管），`prepare()` 就接上，`_poll` 時刪。
- **`docs/隱私.md`**：會連出去的每一項、擋不住的、怎麼全部刪掉；README「你的資料」。
- **雲端分兩台**（`test.yml`）：Windows、Windows 3.9、Mac 各分「開視窗的整套」和「程式」（pytest、輕量測試）同時跑，測的一樣多。以前 Windows 一台 21 分鐘。
- **共用程式**換到 yeep-core 1.19.1（`updategate` 1.18）：LowTempAnalysis v2.215.0 同時換；**收更新會問一項「動到檢查本身：updategate.py」**。
- 沒做：Flake 畫布上用鍵盤拖拉（座標可以打字）。
- 雲端第一次（52921771119）：11 項過、Windows（程式）兩個測試沒過：同一個程式開過很多次 Tk 之後 `tk_focusNext` 不認得（測試環境的問題，軟體只開一個 Tk）。測試改成直接讀 Tk 的 focus.tcl。測試分兩半之後，Windows 從 21 分變 12 分。
- 雲端第二次：Linux 一個舊的測試（`test_v1170`）沒過。它拿「資料夾裡第一個 csv」，那個資料夾有好幾個，順序看運氣；改成指定那一個。

## v0.126.0（2026-12-31，「Magic Tool 功能整理」對話）— 介面細節：骨架、檔名標籤、下拉選單打字找、不切半列｜狀態：做完，推 pending

使用者 12/31 給一段影片（一份介面設計名詞清單），要挑適合的來用。先截每一頁的圖對照，只做真的缺的：

- **Skeleton、Dot grid**（`core/ghost.py`）：選了檔、還在算時以前寫「還沒有選資料」。算超過 0.25 秒（`page.WAIT_MS`）又沒有舊圖 → 畫骨架。不建座標軸（`fig.axes` 空的 = 還沒有圖，很多地方靠它判斷）。
  沒選檔時「這個檔：…」那一列也收起來（以前留著上一個檔的結論）。
- **Chip**（`core/filetags.py`、`FileHead.set_chips`）：檔案 ≥ 8 個時，檔名裡好幾個檔都有的字畫成標籤，點了 = 搜尋框加上那個字。畫在原本的畫布上，沒有多元件；視窗高度 < 760（縮放前）不放。
- **Combobox**（`gui/combo_find.py`）：唯讀的下拉選單點開後打字就跳過去（`bind_class`，一次套全部）。
- **Edge fade**：Tk 沒有半透明，改成最後一列放不下就不畫（`SkinTree._sk_whole`：多的像素放進表格自己的 padding，外面大小不變、不會重排）。
- **Line clamp**：`widgets.clamp_col`（時間軸「內容」；完整的字留在原本的欄，讀和複製都是完整的）；蝕刻「±」很小的值以前被切成 0.0003（其實是 0.00038），改寫 0.0004。
- **Balanced text**（`cjk_wrap.balanced`）：剛好兩行、第二行只剩幾個字時換一個斷點，優先斷在標點。
- **Hairline**：「待確認」清單的方框拿掉，改淡底、字不貼邊。
- **舊錯：第一張圖偶爾失敗**（`core/libs.py`）：開軟體後背景載入 scipy，和第一張圖同時第一次 import → `cannot import name 'PytestTester' from partially initialized module`。
  直接測多執行緒同時 import：25 次有 4 次。改成都從 `libs.ensure()` 排隊載入；`App.submit(fn, sci=True)` 給一定會用 scipy 的（讀檔畫圖、AFM）。
- `SkinTree` 的留白會讓「匯出」視窗的橫向捲軸出現、高度又變，150% 縮放時停不下來 → 高度來回跳就不留白（`_sk_hist`）。
- **沒做**：Backdrop blur、Grain、Mesh gradient、Scrim（要半透明或每次重畫，Tk 切頁會慢 3～7 倍）；Masonry、Zigzag、Full-bleed（網站用的）；Stepper、Tabs、Segmented control、Command palette 已經有。

## v0.125.0（2026-12-29，Yeep Hub 對話）— 整個停住、被強制關掉時記下停在哪裡｜狀態：做完，推 pending

- 使用者 12/29 20:03 從 Yeep Hub 的建議清單選的第 3 項。`stallwatch` 要等畫面回來才寫得進 `stall.log`；停住再也沒回來、從工作管理員關掉的什麼都沒有。
- `gui/launcher.py` `watch_hang`：用 yeep-core 1.15.1 的 `hang`（`crash=False`、`back=False`：當掉照舊記 `crash.log`、停一下又好的照舊記 `stall.log`）。下次打開搬進 `logs/freeze.log`，狀態列說一句（和上次閃退同一個地方）。
- **隱私**：只有檔名（最後兩層）、行號、函式名；`ai/devinfo.py` 沒有列它，AI 連線讀不到；使用者自己按「打包診斷」才帶出去（`core/report.py`）。`tests/test_freeze.py` 檢查。
- yeep-core 1.15.0 → 1.15.1（只多 `hang.py`，分支 `claude/v1.15.x`）；`updategate` 1.18 要和另一邊同時換，這次先不動，所以收的時候不會多問。
- `.github/claim_cleanup.py`：多清 `claude/*`（內容全部在 main、14 天沒動、不是 `claude/rules`）。現在會刪的只有 `claude/v0540-more`、`claude/v0600-g`；其他都有沒發佈過的 commit，會留著。
- 合進 `claude/rules` 的兩節共用規則。
- **清單小圖補不齊**（`gui/list_thumbs.py`）：背景正在畫時又捲動或排版（`_start` 看到 `_busy` 就直接回去），畫完沒有人再看一次，新露出來的列一直空著。範例樣品 12 次有 12 次重現；加 `_again` 之後 0 次。
- **電腦忙的時候小圖整個停掉**（同一個檔）：說明寫「連續兩次」讀超過 1.5 秒才停，程式是累計兩次、不歸零；樣品頁不讀檔也算。改成真的連續、樣品不算、停下來 20 秒後再試一次。
  起因是推 pending 後雲端兩次沒過：Mac「樣品清單要有剖面小圖」、Linux 125%「清單前面要有小圖」。把門檻調低就重現同一個錯誤。`tests/test_list_thumbs.py`（假的時鐘）。
- 雲端 Mac 的紀錄裡有好幾次 `Image.__del__ … main thread is not in main loop`：圖在背景執行緒被回收。LowTempAnalysis v2.166.0 的 `gui/tkgc.py` 說這種情形會讓整個軟體卡死，這邊還沒有那個修正 → 下一步。

## v0.124.0（2026-12-29，「Magic Tool 功能整理」對話）— 鐵磁 M–H、Dingle 溫度、m* 不再偏低、± 誤差、樣品頁瘦身｜狀態：做完，推 pending（v0.123.0 已經收了）

使用者 12/29 貼回建議清單第 1～6 項。做的時候另外找到三個錯，一起修：

- **SdH 的 m* 一直偏低**（v0.73.0 起）：LK 用 Beff = 2/(1/Bmin + 1/Bmax) 一個磁場代表整段，但 FFT 振幅大多來自高磁場。0.9–9 T 時只有 44–62%，2 T 起 78–86%，
  4 T 起 95–97%。改成 `quantum.sdh_model_fit`：所有溫度、每個磁場點一起擬合（F、D、m 非線性；背景、振幅、相位線性，變數投影），順便有 F、m*、T_D 的誤差。
  `lk_fit` 只剩用來找起始值。
- **v0.123.0 的 `oscillation`**：兩個一樣強的頻率會說看不到 → 一個說不通就把 FFT 其他的峰一起放進去；前後點有關聯的雜訊有 13–40% 被當成振盪 →
  `quantum._repeats`：正、負磁場各自擬合要一致（真的 ≥ 0.93）、FFT 峰要比附近高。模擬：誤判 ≤ 4%，真的 98% 以上認得出來。
- **M–H「扣除線性背景」**：一條直線擬合兩端，鐵磁體的 Ms 被當成斜率 → `mhloop.high_field` 兩端各自有截距。

六項：
- `core/mhloop.py`（新）：M = χH + Ms·sgn(H) + c；Ms ≥ 最大 |M| 的一半才當鐵磁（超導體 ≈ 0）。60～200 組模擬，±2 倍誤差蓋住 93% 以上；雜訊、超導體、順磁沒有誤判。
- `quantum.dingle`；`ppms/sdh._fit_all` 決定列不列（≥ 5 個週期、單一頻率、誤差 < 1/3；背景高 2 次再算一次，差多少也算進誤差）。
- Raman 面積：`peaks.window_area`。真正的原因是擬合多扣了一層底，不是 v0.123.0 文件寫的「算到無限遠」，`docs/validation*.md` 更正了。舊的欄位留著，標「以前的算法」。
- 誤差：`transition.tc_error`、`fit_peak` 的 fwhm_err / height_err（照有效點數放大）、`hln_fit` 的 l_phi_err；寫法用 `qd.pair` / `qd.with_err`（數值和誤差同一位小數）；
  卡片第三格寫「± …」，`overview.card_values` 會拆成「… 誤差」欄。表格的新欄位加在最後面（有程式照位置讀）。**還沒有誤差的**：兩種載子、Hc2、BKT。
- 提醒：`FigurePanel._warn_lines` 收成一行、最多 3 則；內容用 elide 藏著，要完整文字用 `full_text()`（不要直接 `text.get`，會有「▾ 看全部」）。
- 樣品頁：三排 WrapRow → `ActionFlow` / `GroupFlow`，元件少 14 個，`perf_budget.json` 58 → 40（雲端 36 個）。縮字的規則改成「縮了行數不會變少就不縮」。
  `HeadCanvas.partial`：視窗矮、數字那一列收起來時，標題右邊至少放第一個。
- 第一次推雲端 7 / 8：Windows Python 3.9「測試的暫存資料用完都刪掉」沒過（`magic_selftest_*` 刪不掉）。只試刪一次、沒寫是哪個檔，查不出是誰開著；最近 8 次失敗裡第一次。
  改成最多試 20 秒（`still_there`），真的沒關的檔還是不過，並印出檔名。這一項收更新的輕量路徑也會跑。
- 真實資料：SdH、鐵磁 M–H 都還沒有真實資料核對過（只有合成資料）。
- 收更新不會問（沒有新的連網、叫別的程式，沒動收更新和檢查）。

## v0.123.0（2026-12-28，「Magic Tool 功能整理」對話）— 沒有訊號時不再硬給數字；每個結果標可信度；公開檔案清掉擁有者的資料夾名稱｜狀態：做完，推 pending

使用者 12/28：「不用擔心我更新太頻繁 持續給我更多建議」「好 能做的都做吧」。用合成的雜訊、壞檔把每個分析跑一遍找到的（v0.122.0 的實際輸出）：

- **只有雜訊也給數字**：SdH F = 0.146 T、HLN lφ = 12830 nm（α = −0.042 ± 0.087）、Hall n = 5.45×10¹⁷、Curie–Weiss R² = 0.003 照列 C 和 θ。
- **SdH 範圍空白時根本找不到頻率**：從最小的磁場開始，1/B 很長、裡面全是雜訊；振幅是雜訊 20 倍也是 0/100。
- 接觸在 120 K 跳一下 → 「Tc = 120.2 K」；2D 峰頂削平 → 半高寬 28 變 64、「多層」；「找不到峰」表格裡卻有位置和面積比。

改法：
- `core/confidence.py`（新）：`fit_visible`（和一條水平線比的 F 檢定）、`slope`（斜率誤差）、`oscillation`（背景和振盪一起擬合；換高 3 次的背景還在才算）、`verdict`（結果的等級）。
  前後點有關聯時用有效點數（`n_eff`）。門檻是模擬訂的，數字在 `docs/validation.md`；**改門檻要重跑模擬，誤判和漏判都要看**（一開始太嚴，把沒有雜訊的真振盪也擋掉，是 `test_quantum` 抓到的）。
- `quantum.sdh_auto`：範圍空白 → 試 6 個下限挑最清楚的，至少兩段看到同一個頻率才算；其他溫度用同一段。`hln_fit`、`curie_weiss` 多回傳 `visible`、`why`。
- `qd.residual`：低溫端 R 還有正常態 10% 以上 → 提醒（只提醒：兩點量測本來就有）。`peaks.clipped`：原始讀數最高點連續 4 點以上一模一樣 = 削平。
- 可信度：文字結果的小標題（`ButtonFlow.set_badge`）、`result.json` 的 `trust`、整批表的「檢查」欄、樣品頁和報告的數字後面加 ⚠。「✓」只代表這裡的檢查沒抓到問題，不要寫成「保證正確」。
- 介面：蝕刻紀錄的速率搬到第 3 欄、日期不寫秒；`FilesPanel._size_or_name`；`ActionFlow` 從後面一個一個縮。
- M–H：只有雜訊時也給「H_c = 27250 Oe」→ 最高點不到雜訊 6 倍就不算峰。
- 壞檔：303 種組合裡 7 種英文錯誤 → 0；PPMS 的空檔不再說「找不到 Raman shift」。
- **公開檔案裡的擁有者資料**：提示文字、文件、測試裡的真實資料夾和專案名稱換成編的；`tests/test_no_owner_paths.py` 會擋（用樣子判斷，不把真的名字寫進測試）。git 的舊紀錄裡還有，清不掉（不 force push）。
- 真實資料：121 條公開的石墨烯光譜和作者的 lmfit 結果比（`tools/compare_raman_public.py`）。SdH 找過公開的 repo，只有程式、沒有資料，所以**還沒有真實資料核對**。
- 雲端：估計超過門檻的 85% 就提醒，寫在 run 頁面最上面（`cloud_warning`）。只比單次時間不和上一版比：同一版在同一種機器差到四成；元件變多由 `perf_budget.json` 擋。
- 規則：帶進 `claude/rule-no-rerun` 的「通過的不重跑，被打斷只補跑剩下的」。
- 收更新不會問（沒有新的連網、叫別的程式，沒動收更新和檢查）。

## v0.122.0（2026-12-27，「Magic Tool 功能整理」對話）— 收更新時測試視窗被縮小：不會沒過、也不會假的通過；四頁切換變快｜狀態：做完，推 pending（接在還沒收的 v0.111～0.121 後面，一起收）

**v0.121.0 使用者電腦沒收成（12/27 14:24）**，畫面只有「AssertionError:」。`receive.log` 裡看得出來：

- 第一次量切換最慢 227 ms、速度基準 323 ms（平常 110 的 2.9 倍，門檻換算到上限 225 ms）→ 照 v0.112 的規則等電腦變快再整段重量。
- 等的時候測試視窗**還在最上層**（`_foreground_on` 是量之前開的，等待包在裡面，最多擋 5 分鐘）→ 主視窗變成 `iconic`（縮到工作列）。
- 縮小的時候 Tk 什麼都不畫：速度基準 0 ms、切換 21 ms，被當成「第二次很快」；接著蝕刻精靈的 `winfo_ismapped()` 是 0 → 沒過。
- 所以有兩個錯：沒過是冤枉的；而且**流暢度這一關在視窗縮小時等於沒有量**（v0.112 起就有的漏洞，運氣好後面沒過才沒有發佈）。

改法（門檻一個都沒動）：
- `KeepShown`：測試視窗收到 `<Unmap>` 而且狀態是 iconic / withdrawn → `after_idle` 放回來（背景模式放在後面）、記次數。用 bindtag 只收視窗自己的事件。Flake 視窗按 ✕ 本來就是 withdrawn，只管 iconic。`_quick_gui`（先重跑上次沒過的）也有。
- `measure_shown()`：量的途中被縮小過、或根本看不到 → 那次不算，重量；三次都這樣 = 沒通過。`speed_bench` 看不到時回傳 None，不會寫進 `perf_history.csv`（寫進去的話 `usual_bench` 會變成 0，之後永遠放寬到 1.5 倍）。
- `wait_behind()`：等電腦變快時先 `_foreground_off`、重量前才再放到前面。這台電腦最近三次都很慢（`always_slow`）只等 1 分鐘，不等 5 分鐘。
- 模擬過：量到一半把視窗藏起來，v0.121.0 沒過、v0.122.0 重量之後 6 項全過（`_gui_v1220` 在雲端 Windows 是真的 `iconify()`）。
- 訊息：`why_failed()` —— assert 沒寫原因時印出檔名、第幾行、那一行程式。`run_gui`、`_gui_layout` 的每個 assert 都補了原因，`test_v1220` 會擋新的。「等了 0 分鐘」→「30 秒」。
- 精靈「⧉ 複製結果」的檢查以前會蓋掉使用者的剪貼簿（他正在用電腦）、別的程式改了剪貼簿也會沒過 → 改成看放進去的內容，輕量那條路完全不碰剪貼簿。

**切頁變快**：227 ms 本來就壓在 225 的線上，只修視窗下次還是可能不過。使用者的電腦一個元件要 3.2 ms（雲端 0.18 ms），所以少一個元件比什麼都有用：
- `canvas_bars.ActionFlow`：參數區下面那排（繪圖／結果／重做／即時更新／自動重畫／光譜工具）畫在一張畫布上，5～7 個元件 → 1 個。勾選框用 `add(勾選, var=變數)`，變數從別處改也會重畫；放不下先換短的字、再換行（和 `WrapRow` 一樣）。按鈕不排出來，檢查有沒有顯示要用 `page._p_bf.box_of(按鈕)`，選單位置用 `menu_xy(按鈕)`。
- `widgets.LazyColumns`：Tk 的 Treeview 連捲到畫面外的欄位也畫；蝕刻紀錄 16 欄只看得到 6 欄，佔中欄三分之一的時間。只把看得到的＋後面一欄放進 `displaycolumns`，捲軸照全部欄位算。Tk 的 Shift＋滾輪一格只捲 1 點，順便改成 40 點。
- 蝕刻紀錄的「↻」「☁ 同步」搬到標題列。
- 元件數：Etching 54 → 47、Raman 58 → 52、PPMS / SQUID 各少 6；`perf_budget.json` 的上限一起降。本機切到 Etching 16～18 → 14 ms。
- 試過、沒有用的：拿掉縮圖（−0.6 ms）、不用 tag（0）。

- **畫布上的按鈕，說明從來沒有跳出來**（v0.64 起；`_tip_text` 有算，但 `tips` 只綁按鈕類的元件）：`tips.canvas_tips(cv)` 在 `_CanvasRow` 統一綁（<Motion> 之後 `after_idle` 看 `_tip_text` 有沒有變）→
  指到哪一格就跳哪一格的、放在滑鼠下面；按了之後移到別格之前不再跳。標題列、流程格、按鈕列、數字卡片都一起有了。`_base_tip` 不再拿小標題的字當說明。
- 動作列的「▶ 繪圖」計算中照樣轉圈圈（`tips.note_press` ＋ `ActionFlow._spin`）；`motion.Spinner` 在實心按鈕上用字的顏色。

- 收更新會問的：只有 `tools/gate.json`（v0.113.0 加嚴的，累積到現在一起問一次）。這一版沒有新的連網、叫別的程式。
- 測試：`tests/test_v1220.py`、`_gui_v1220`。`_gui_v1030` 單獨跑（`--only`）會停在訊息視窗，v0.121.0 也一樣（要前面的測試先建好本機 CSV），整套跑沒事。

## v0.121.0（2026-12-27，「Magic Tool 功能整理」對話）— 圖卡：圖＋重點數字＋一句話，貼到 LINE、投影片｜狀態：做完，推 pending（接在還沒收的 v0.111～0.120 後面，一起收）

- **圖卡**（`gui/share_card.py`）：`compose(info, 圖, 形狀)` 用 PIL 排版、matplotlib 寫字（中文、μ、上標缺字會自動換字型，三種系統一樣）。
  - 頁面只要給 `card_info()` → `(info, draw(寬, 高))`：量測頁（`page.py`）、AFM、樣品示意圖都接好了；入口是「⇩ 結果 ▾」和共用的存圖小視窗（有 `card_info` 的頁面才有按鈕），主畫面沒有多元件。
  - 橫的（16:9）圖要換比例：`Page._card_fig` 暫時改圖的英寸大小、打開 constrained 排版、存完換回來再 `relayout()` 一次。平常畫完會把版面固定住（`SmoothCanvas._freeze`），不重排的話下面的軸標籤會被切掉。`_gui_v1210` 檢查畫面上那張圖的大小和每個軸的位置都沒變。
  - AFM 橫的：影像和曲線分開畫、左右排（照原樣放會變成窄窄一條）。
  - 名字叫「圖卡」：「結果卡片」（圖上面的數字）和「蝕刻結果卡」已經有人用了。
  - 白話的那一句，只有平常開「簡單」模式的人預設放；勾選和形狀記在 `state["share_card"]`。
  - 隱私：不連網、不寫 log、AI 沒有工具可以叫（`test_v1210` 會擋）；檔名會印在卡片上（「小字」可以改），按「複製」「存成 PNG」才出去。
- ⚙ 設定 → 快捷鍵：`hotkeys.KeySheet` 小抄；Raman 厚度校正沒有點的時候用 `EmptyNote`。
- **字寬不一樣就會被切掉的地方**：v0.120.0 雲端 Windows 的「µm（空白 = 同寬）」在 Linux 看不出來（字型寬度不一樣）。
  把介面的字放大 8% 在 1024×768、1500×900（125%）、2560×1440（150%，和使用者的螢幕一樣）各跑一次排版檢查和 Flake 全部的小視窗，抓到 8 處，都改成換行、縮短或放寬最小寬度
  （匯出 PPT 的說明、AFM「Forward / Backward 都量，取平均」、contact 每條的角度、放大縮小、移到座標、加文字、改快捷鍵、路徑屬性）。改法：複製一份，`theme.font` 回傳負的像素大小 × 1.08。
  - `widgets.fit_window` 沒指定最小大小時是固定的 300×200 px，沒有照螢幕縮放（150% 可以縮到字被切掉）→ 照縮放。
  - 建議路線預覽：圖先排滿、下面的「全部／flake 附近」後排，視窗矮的時候整排被擠掉 → 下面的先排。
- 第二次推（f154334）雲端 7 台過、Mac 沒過：Flake 第 4 步「邊框寬 µm」的框被切掉 13 px（上面的模擬在 1024×768 其實有抓到 5 px，漏看了）→ 那一排改成 `WrapRow`；五步各用 100%、108%、116% 的字量過。
- 第一次推（4eb9acc）雲端 6 台沒過：`_gui_v0410` 寫死「⇩ 結果 ▾」選單的三項，多了圖卡就不對（本機的整套還在跑就推了）。
- 測試：`_gui_v1160` 的「接著上次」——視窗剛改大小，首頁停一下才重畫，測試太早看（v0.120.0 雲端 125%；第一次以為是「多一張卡片」，加了訊息才看到是 0 張）→ 改成等。
- 連網、資料出口：沒有新的。
- 測試：`tests/test_v1210.py`、`_gui_v1210`。

## v0.120.0（2026-12-27，「Magic Tool 功能整理」對話）— 小視窗統一標題列、「套用／取消」回到同一行、數字調整框和輸入框同一種樣子｜狀態：做完，推過 pending；雲端 125% 有一項測試的時間差，v0.121.0 修好（一起收）

接著 v0.119.0：主要的小視窗整理過了，剩下的（大多在 Flake）一個一個拍出來看。

- **「套用」「取消」分成兩行**：`widgets.WrapRow` 算每一行要多寬時，把那一行第一個的左邊距也算進去，但排的時候第一個不留左邊距 → 整排剛好放得下時差 4 點就換行（十幾個視窗都這樣）。
  算寬度和排的規則改成一樣（`_total()` 也是）。
- **標題列**：`dialog_head.add_head(win, 標題, key, sub, icon, before)` 一行就好；`DialogHead` 多了 `icon`。Flake 的對話框統一由 `_Dialog._frame` 加（類別上寫 `ICON`、`SUB`）。
  `tests/test_v1200.py` 會擋：新的 `Toplevel` 沒有標題列、`relief="solid"` 的黑框、直接用 matplotlib 的灰色工具列。不用標題列的列在 `NO_HEAD`。
- **數字調整框**（`TSpinbox`）：以前是 clam 的方框＋兩顆 3D 小按鈕 → 和輸入框同一張底圖，上下箭頭是 `icons` 的圖（`skin.setup_common`）；`canvas_bars` 畫的那種一起改。
- **文字框、清單**：沒寫外框的 Tk 預設是凹下去的灰框 → `app.prepare` 的 `option_add` 一次設好（淡的細框、反白的顏色跟著外觀、字不貼著框）。
- 中文沒有空格，`wrap="word"` 會把「・」後面整句丟到下一行 → 更新說明、訊息、圖上的警告改成照字換行。
- Raman 編修、AFM 的 PSD／自相關用 `navbar.CanvasToolbar`；設定、AI 連線的小標題用 `form.GroupHead`；`samples_edit` 的小視窗、「閘極與幾何」的按鈕固定在最下面。
- 圖層表：`WrapRow` 認得 `_wrap_head`（欄位名稱和它的格子一起換行），這裡的名稱沒有標到。
- **v0.119.0 雲端沒過的兩項**（6 台過、Linux 125% 和 Windows 沒過）：
  - Windows：沒有設底色的視窗，`cget("bg")` 是「SystemButtonFace」不是 `#rrggbb`，圓角方塊、圖示混底色時丟例外 → `icons.hexof`（`winfo_rgb`）。只有測試用的視窗遇到，但以後新的視窗一樣會踩到，改在共用的地方。
  - Linux 125%：「接著上次」要剛好兩張圖才算過；慢的機器上前面還在算的那個檔算完會多一張 → 改成看「這兩個檔有沒有圖」。
  - 本機照那一台的大小（1500×900、125%）重跑又抓到一個：空白鍵打開的預覽剛好跳在滑鼠底下時，焦點閃一下就自己收起來 → `QuickLook._focus_gone`（等 80 ms，焦點真的不在清單上才收）。
- 連網、資料出口：沒有新的。
- 測試：`tests/test_v1200.py`、`_gui_v1200`。

## v0.119.0（2026-12-27，「Magic Tool 功能整理」對話）— 外觀用看的選、小視窗重新排、輸入框同一種字｜狀態：做完，推過 pending；雲端兩台沒過，v0.120.0 修好（一起收）

起因：把每個小視窗打開拍一遍（「所有介面都可以繼續美化創新」），主畫面整理過很多次，小視窗還是各排各的。

- **⚙ 樣品設定的右邊一直在視窗外面**：`ScrollFrame` 不會向外要寬度，視窗打開只有 420 點，欄位寫死 58 個字寬 →「選…」整個看不到、也不能左右捲；底下還有兩組重複的「儲存 / 取消」。
  - 新的 `gui/form.py`：`Form`（一組一組；欄位跟著變寬、說明自己換行）、`GroupHead`、`button_row`（工具靠左、主要的和「關閉」靠右）、`EmptyNote`（清單空的時候）。
  - **為什麼排版檢查一直沒抓到**：共用的 `layoutcheck.in_scroll` 把「在捲動區塊裡」的都當成捲得到，但 `ScrollFrame` 只能上下捲。
    `selftest._side_clipped` 補上左右的檢查（每一次 `_layout_audit` 都會跑）。值得搬進 yeep-core，要發新版本號，這次先放這裡。
    補上之後馬上又抓到一個：樣品步驟的照片固定三欄，視窗小的時候第三張在外面 → `gui/photo_grid.py`（一張畫布，照寬度排；每張照片以前三個元件）。
- **外觀**（`gui/look_cards.py`）：`ThemeCards`、`PaletteCards`。小圖用那個外觀自己的顏色畫（PIL，算一次記著）。值還是 `T.theme_choices()` 的名稱，存檔的程式沒有改。
  換了才出現「儲存並重新開啟」（`app.restart()`，本來更新完就會用到的那一個；沒存檔的工作照平常關掉的流程暫存）。跟著 Yeep Hub 外觀的時候會寫清楚。
- **輸入框、下拉選單改用介面的字**（`app.prepare`）：v0.40 起用等寬字是為了數字對齊，但中文會退到另一種字型，整個畫面像兩個軟體；介面字型的數字本來就等寬。
- **下拉選單右邊框缺一角**：箭頭那張不透明的圖貼著右邊，把框蓋掉 1 px → 箭頭的格子右邊留空（`skin.setup_common`）。
- 待確認：`review_parts` 把同一種的放一起（照 `records.build` 寫的那兩句話分，`test_v1190` 會擋兩邊不一致）；`SamplePage.resolve_many` 一顆樣品只寫一次紀錄檔。
- 灰底上的捲軸 `Page.Vertical.TScrollbar`（樣品看板旁邊那條白的）。
- 測試：`_gui_v1160` 的 `hover` 先捲到看得到（v0.118.0 雲端 125%：清單很短，那一列在外面）。
  `_gui_v1150` 故意讓背景兩件事一直算，偶爾一次切頁超過 8 秒會被當成卡死（v0.118.0 雲端 Windows 3.9）→ 這裡放寬到 60 秒，照舊看中位數。
- 蝕刻精靈欄位右邊的「80.10 ± 0.20（3）」後面被切掉一半 → 拿掉幾個點（左邊的格子看得到）。
- 連網、資料出口：沒有新的。
- 測試：`tests/test_v1190.py`、`_gui_v1190`。

## v0.118.0（2026-12-27，「Magic Tool 功能整理」對話）— ⌕ 我想要… 也找得到樣品和檔案、樣品每一步改了剖面哪裡｜狀態：做完，推 pending（接在還沒收的 v0.111～0.117 後面，一起收）

- `gui/datafind.py`：打「901」→ 樣品 901＋檔名有 901 的檔。每一筆和功能清單的項目同一種格式（標題, 在哪裡, 說明, 頁面, (種類, 目標)），種類是 `sample`／`file`，`Finder` 只多一組「樣品與檔案」。
  - 只看已經在記憶體的清單（`lib.samples`、`data.files`、AFM 的 `files`、`state["recent_work"]`）：不掃硬碟、不讀檔。AFM 清單上濾掉的（只顯示高度）打不開，不列。
  - 先選哪一個：打的像編號、檔名（有數字、底線、副檔名），或功能裡沒有這個字 → 先選資料；「hall」「Tc」→ 先選功能，資料那一組收著。
  - 找到資料就不猜「最接近的功能」（快，也不會記下來）；像編號、檔名的字找不到也不寫進 `search_misses.json`（那份是補同義字用的，不該有樣品編號）。
- 隱私：右邊的圖和檔名只在這個視窗；AI 連線的截圖把整個視窗塗掉（`datafind.cover`，`_gui_v1180` 檢查）；沒有做成 AI 工具。
- **樣品：點一步 → 這一步的剖面**（`sample_hero.StepBand`、`stepart.change`／`step_image`）。以前點一步只有文字和資料夾，剖面要另外切到「示意圖」。
  - `change(rec, i)`：做到 i-1 和做到 i 各算一次剖面，比出新加的材料、有沒有變矮；15 步的樣品每次 2～7 ms，一個元件。
  - 蝕刻掉的用 `_gone`（把兩張剖面的 x 切成同樣的小段逐段比），不能只比「一樣高的一整段」的中點：開窗只有中間一小塊時會漏掉。
  - 剖面沒有變的步驟（AFM、OM、打線）整張照原色，寫「剖面沒有變」。
  - 子步驟的資料夾本來用 ◙ 當記號，看不懂 → 改成「資料夾」。
- 修：快速預覽用空白鍵打開著時，選到的檔捲到清單看不到的地方，預覽會自己收起來（`bbox` 是空的）→ 先 `see` 再畫。
  v0.117.0 雲端 125% 就是這樣沒過（那一台清單只看得到幾列）；`_gui_v1160` 改成固定包含這個情況。
  等預覽的時候清單換了（換資料夾），那一列不在了：收起來就好，以前會丟例外、把小視窗弄丟。
- 測試：選資料夾後要等到清單**真的是那個資料夾的**（`selftest._listed`），只等「有五列」會等到上一個資料夾的清單
  （v0.117.0 雲端 Mac、Windows 3.9 各一項）。
- 連網、資料出口：沒有新的。
- 測試：`tests/test_v1180.py`、`_gui_v1180`。

## v0.117.0（2026-12-27，「Magic Tool 功能整理」對話）— 重點數字放標題右邊、長說明只留第一句、修 v0.115.0 畫圖變慢｜狀態：做完，推 pending（接在還沒收的 v0.111～0.116 後面，一起收）

起因：接著 v0.116.0 做；中途發現 v0.115.0 雲端 8 台全過、但 Windows 上「背景計算時畫面最長停頓」從 280 變成 1170 ms（使用者電腦的門檻是 600，收的時候會被擋下來）。

- **畫圖時的換手間隔**（`core/gilshare.py` 的 `drawing()`、`give_way()`）。v0.115.0 背景有一件事在算時用 0.5 ms，在 Windows 上等於「不等，一直要求換手」：
  - 主執行緒做的是很多 Tk 小動作（切頁）→ 很有用：2100 → 60 ms。
  - 主執行緒在畫圖（幾百 ms 都是 Python 計算）、背景是 numpy 的擬合 → 本來背景自己常常放開鎖、畫圖幾乎不受影響；0.5 ms 讓背景一直把鎖要回去，圖要畫 2～7 倍久。
  - 做法：建圖和 `canvas.draw` 期間用 1 ms（＋計時器 1 ms），畫完換回來；一個檔一個檔做的小圖在主執行緒畫圖時先等一下。
    同一台雲端 Windows、真的自我測試（輕量）：v0.115.0 575 ms → 184 ms。
  - 雲端為什麼沒擋：`MAGIC_PERF_FACTOR=4` 把這一項放寬到 2400 ms。**改成雲端 Windows 這一項不放寬（600 ms，和使用者電腦一樣；超過就再量一次，兩次都超過才算）**。
    v0.114.0 第一次推的 +40% 也是這樣漏掉的。切換、動畫還是放寬的：雲端機器畫元件的速度和使用者電腦差太多，另外有換算。
- **重點數字**（`HeadCanvas.set_cards`）：標題右邊本來是空的，放得下就放那裡，`CardFlow` 那一列收著；放不下 → 補充的字縮短再試 → 還是放不下才用那一列（圖區太矮時照舊收起來）。
  放不放得下跟寬度、標題長度有關，變了由 `on_cards` 通知 `FigurePanel._show_card`。提示（`hint`）放在數字下面，整列都可以用。
  新增 card：`etching/trend`（最近一筆、範圍；**不給平均**，選到的紀錄常常是好幾個配方）、`compare`、`time_fit`、`linewidth`、PPMS／SQUID 的多樣品比較（`qd.best_card`）。
- **長說明**：`widgets.fold_hint`（`first_part`：到第一個「。」「；」，括號裡的不算）。分析的說明記在 `state["long_help"]`，AFM、Flake 的每一個各自打開。
- **Curie–Weiss**：`tendency()`，|θ| < 2σ 且 σ > 1 K 不下結論。
- `WrapRow` 也聽畫布自己的 `height`（以前只聽文字、折行）。
- `_gui_v1150` 的門檻 600／1500 ms 太貼近平常的數字（v0.116.0 雲端 Windows 1742、Mac 1634 沒過）→ 1200／3500。這一項只看 gilshare 有沒有作用（沒有作用是 2100–2700／7300–11000），不是收更新的流暢度門檻。
- `_gui_v1160` 在清單很窄（125%、小圖那一欄收起來）時用空白鍵測。
- 連網、資料出口：沒有新的。
- 測試：`tests/test_v1170.py`、`_gui_v1170`。

## v0.116.0（2026-12-27，「Magic Tool 功能整理」對話）— 快速預覽、首頁有圖、⌕ 我想要… 重新設計、樣品怎麼長出來的、符號全換成圖示｜狀態：做完，推 pending（接在還沒收的 v0.111～0.115 後面，一起收）

起因：使用者 12/26 22:03「所有介面都可以繼續美化創新」、12/27 01:09「繼續優化改良直到早上」。照 v0.114.0 時拍的截圖排的清單做，每一項都是「看得到長相」或「少走一步」，沒有加裝飾。

- **⌕ 我想要…**（`gui/finder.py`，從 `guidebar.py` 搬出來重寫）：`ResultList` 是一張虛擬化的畫布（只畫看得到的列），留著 Treeview 的幾個方法（`get_children`、`item`、`selection_set`…），
  舊的測試、導覽不用改；`PageChips` 只看某一頁；`Preview` 有說明卡片的插圖就用插圖，沒有就用那個分析自己的小圖放大。打開 76 ms、打字 26 ms。
  寫 Tk 元件的子類別**不要把屬性取名 `_w`**：那是 Tk 自己放元件路徑的地方（這次又踩到一次）。
- **快速預覽**（`gui/quicklook.py`）：停在小圖上 320 ms、或按空白鍵。圖和文字在背景算（`look_at`），讀過的留在讀檔快取，之後點開不用再讀。
  事件綁在自己的 bindtag 上：各頁在建好清單之後會再 `tree.bind("<<TreeviewSelect>>")`（沒有 `add`），綁在元件上會被蓋掉。
  不讀的情況：> 20 MB 沒打開過（首頁 4 MB）；省電模式滑過去不跳，按空白鍵才跳（那是使用者自己要的）。
- **首頁「接著上次」**（`welcome._work_card`）：高度 ≥ 690、三欄時才有圖，矮的視窗照舊一行字。關掉清單小圖、省電模式就不為了圖讀檔。
  一起修：首頁開著時視窗縮窄，上面那一列變矮，首頁沒有跟著往上 → 露出一條提示列（`app.header` 的 `<Configure>`）。
- **隱私**：預覽和首頁的圖是還沒打開的檔案。只在記憶體；AI 連線的截圖在 `list_thumbs.cover` 一起塗掉（塗不掉就丟例外，不給圖）。`test_v1160`、`_gui_v1160` 都有檢查。技術上擋得住的是「這個軟體給 AI 的截圖」；別的程式自己拍螢幕擋不住。
- **樣品「怎麼長出來的」**（`stepart.stages`、`sample_hero._growth`）：每一步算一次剖面（15 步 35 ms），排在 30 ms 之後畫，點樣品不會等。寬度 ≥ 960 才有。
- **Flake 右欄**：`canvas_rows.StatTiles`（一個元件，換掉原本那個 Label）。
- **圖表樣式的小圖**（`gui/look_picker.py`）：`FormFlow` 遇到有 `paint()` 的元件就叫它把自己畫在畫布上，平常不多一個元件。樣式列高矮不一的群組改成上下置中；勾選框的底色、勾起來的顏色和滑過去之後一樣。
- **圖示**：`icons.py` 補 33 個，按鈕上的符號字全部有對應（`test_no_button_shows_a_raw_symbol`：新按鈕用了沒有圖示的符號會擋）。文字標籤用 `widgets.iconize`。
- **修正**：mapping 檔第一行就超過 8 KB → `detect` 認不出來（清單灰色「?」、「幫我看」說看不懂），現在開頭是一長串數字的多讀 400 KB 再判斷；
  拖捲軸沒有滾輪事件 → 小圖不補，改成接 `yscrollcommand`；AFM 色條的字（「經典」照舊）；深色外觀三點對位的輸入格白底淺字；蝕刻頁來源選單「範例資料（」被切。
- 連網、資料出口：沒有新的。
- 測試：`tests/test_v1160.py`、`_gui_v1160`。

## v0.115.0（2026-12-27，「Magic Tool 功能整理」對話）— 背景在算東西時畫面不卡、開軟體快一倍｜狀態：做完，推 pending（接在還沒收的 v0.111～0.114 後面，一起收）

起因：使用者 01:09「這個做完後 繼續優化改良直到早上」。先量再改；數字都是同一台雲端 Windows（除非另外寫）。

- **背景在算東西時切頁要好幾秒**（`core/gilshare.py`）。Tk 的每一個小動作都會放開 Python 的鎖（GIL）、做完再拿回來；背景有一條執行緒在算，拿回來就要等它換手。
  Python 預設 5 ms 換手一次，Windows 的計時器又是 15.6 ms 一格。切一頁的中位數：背景沒事 45 ms；一件事 2100–2700 ms（最慢 10.6 秒）；兩件事 7300–11000 ms。
  使用者 v0.111.0 收更新的紀錄裡「App._poll 4048 ms」「建好 Flake 頁 4482 ms」很像就是這個（**沒有在他的電腦上證實**，收了之後看 `logs/startup.log`、`stall.log`）。
  - `sys.setswitchinterval` 調短就好，可是 **Windows 上 < 1 ms 會變成 0（不等，一直要求換手）**：同時兩、三條執行緒在算會互相換手到慢 3～20 倍（純 Python × 3：130 → 2566 ms）。
    1 ms 在 Windows 又和 5 ms 一樣慢（計時器 15.6 ms），要先 `timeBeginPeriod(1)`（Windows 10 2004 以後只影響這個程式）。
  - 做法：背景最多一件事 → 0.5 ms（切頁 70 ms、背景速度不變）；兩件以上 → Windows 用 1 ms＋調準計時器（575 ms、背景速度不變），Linux、Mac 用 0.5 ms。
    `App.submit`、載入 scipy、Flake 繞線用 `with gilshare.working():` 包起來，才知道同時有幾件。**新加的背景執行緒會算東西的也要包**（`test_every_background_job_is_counted` 會提醒）。
    一顆核心的電腦不改。
  - 為什麼一直沒抓到：「背景計算時畫面最長停頓」量的是主執行緒什麼都沒做時的空檔，沒有量「背景在算的時候切頁」。現在 `_gui_v1150` 會量（雲端跑；使用者電腦上的輕量檢查不擋這一項）。
- **開軟體**（`launcher.py`、`app.start_background`）：從開始到看到視窗 1.82 → 0.88 秒；這台 Linux 2.5 → 0.8 秒。
  - scipy（770 ms）只有啟動程式自己多載一次，分析模組本來就寫在函式裡 → 視窗出來、第一張圖畫完之後在背景載入，載完才預先建其他頁（`_libs`）。兩件事一起做的話第一張圖會被拖到 1.2 秒。
  - pandas（210 ms）：分析模組改 `from ..core.lazy import pd`，第一次真的用到才載入。自己寫的分析照舊 `import pandas as pd` 也可以。`customfit` 的 erf 也改成用到才載入。
  - 按鈕樣式（400 ms）：以前七頁一次全部做，現在先做第一頁的，其他的建那一頁、或有元件用到時才做（`theme.need_style`、`LATER`）；字高、element 清單自己記著，不用每一種樣式問 Tk 一次。
  - matplotlib 載入時替每個類別產生給 `help()` 看的說明（95 ms）：載入那一下先換掉 `matplotlib.artist.kwdoc`，載完放回去。
  - 載入時先關記憶體回收，視窗出來之後打開。視窗畫出來之前背景工作先排隊（`App._go`；`hold=True` 只有啟動程式用，測試照舊）。
  - scipy、pandas 沒裝的話還是開軟體時就說（`_check_packages`，只看有沒有、不載入）。
- 連網、資料出口：沒有新的。收更新和 v0.114.0 比不會多問。
- 測試：`tests/test_v1150.py`、`_gui_v1150`。

## v0.114.0（2026-12-26～27，「Magic Tool 功能整理」對話）— 清單小圖、樣品時間軸與剖面、圖的三種樣子、小視窗標題列｜狀態：做完，推 pending（接在還沒收的 v0.111～0.113 後面，一起收）

起因：使用者 22:03「我感覺所有介面都可以繼續美化創新」。先用合成資料把每一頁、十幾個小視窗、四種外觀都拍下來看，再決定改哪些。方向是「每一筆資料看得到長相」，不是再加裝飾。

- **清單小圖**：`core/thumbs.py`（只算、只畫 PIL，不碰 Tk）＋ `gui/list_thumbs.py`（`ListThumbs`：背景、只做看得到的列、`_MADE` 最多 600 張）。
  用在 `files_panel`（曲線）、`afm_page`（影像）、`records_panel`（速率橫條）、`samples_page`（剖面）、`flake_page` 照片清單。做法是 Treeview 的 `#0` 欄放圖，**沒有多元件**。
  `style_for` 建 `Thumb.<頁>.Treeview`（樣式名稱的繼承是拿掉最前面一節，所以 `Thumb.` 要放最前面才會繼承到 `PPMS.Treeview`），Item 的 layout 拿掉展開箭頭。
  不讀的情況：> 4 MB 沒打開過、連續兩個檔讀超過 1.5 秒、舊電腦模式、設定關掉、欄位太窄。正在量的檔 20 秒內只重畫一次。
  小圖是使用者的資料畫的：**只在記憶體，不寫硬碟、不進 AI 工具**（`test_v1140.test_thumbnails_stay_in_memory` 擋；截圖見下面「隱私」）。
  M–T、Hc2、I–V 這種一個檔掃很多次的，X 跳回去的地方要切開（`thumbs.sweeps`），不然是一堆斜線。
- **樣品頁**：`icons.STEP`（每一種步驟一個圖示，`mask("step:rie", …)`）、`stepart.node`（時間軸的一格，線畫到格子的邊，每列接起來就是連續的）、
  `sample_hero.SampleHero`（右欄最上面的剖面，一個元件換掉原本兩個 Label）、`sample_tools.BoardColumn`（看板一欄一張畫布，以前每張卡片 3 個元件）。
  厚度開根號再畫，1 nm 的石墨烯才看得到，所以圖上寫「示意、不照比例」。沒有寫類型的清單，「類型」那一欄收起來。
- **圖的樣子**：`core/figlook.py`（清爽／期刊／經典），`plotstyle.apply_style` 最後套，所以螢幕、存圖、複製、整批都一樣；`runner.run`（notebook）不套。
  第一次套之前把原本的樣子記在 `ax._magic_look0`，換來換去回得去；分析自己藏的框、自己上色的刻度不動。存在 `view["look"]`，每一頁共用。
  **預設換成清爽，存出來的圖會和以前不一樣**：交付時一定要講，要一樣就選「經典」。
  字型：含 `$…$` 的字串 matplotlib 整串只用一種字型、不找備援，沒有的字（⁻、中文）會變方塊 → `figlook.math_fonts` 挑「整串都有」的那一種。
  以前就有的錯也一起修：「應變／摻雜分解」右邊的軸標題中文是方塊（v0.113 以前就這樣）、使用者自己打「臨界電流 $I_c$」也是。
  分析自己的標籤不要把中文和 `$…$` 寫在同一串（`test_no_analysis_mixes_chinese_and_formulas` 擋：notebook 不換字型）。
- **第一次推的 v0.114.0（b1b4959）畫圖變慢，第二次推修掉**（沒有人收過第一次的）：
  - 雲端 8 台全過，但 Windows 上「背景計算時畫面最長停頓」從 v0.113 的 382～436 變成 538～560 ms。**雲端的門檻是放寬過的（`MAGIC_PERF_FACTOR`），使用者電腦照 600 ms**，
    所以雲端過了不代表收得了：每一版都要拿這幾個數字和上一版比。
  - 同一台 Windows 輪流量（v0.113／第一次／第一次選經典／第一次關小圖，各 4 輪、每輪 6 次的中位數）：394／460／390／465 ms → 是圖的樣子，不是小圖。
  - 原因一：畫完才改。同一批刻度改了五、六遍（`tick_params` 每次都跑過每一個刻度），最後 `findobj(Text)` 又把每個字找一遍（順便把用不到的刻度都建出來）。
    → 一個軸的刻度、格線、字的大小一次設定完（`figlook._ticks`）；字型在建座標軸之前就設好，`figlook.mark(fig)` 記下來，畫完不用再找（`figlook.words`）。
    57 個分析合計 2525 → 140 ms。刻度方向、顏色**沒有放進 rcParams**：AFM 剖面、蝕刻速率那些小視窗自己的圖會跟著變、邊緣的字會被切到。
  - 原因二：Windows 上 Arial 排一段字 0.65 ms、DejaVu Sans 0.5 ms。matplotlib 3.11 起每一段字都用 raqm 排，量大小一次、每畫一次又一次，字型高度也每段字重讀一次檔。
    → 新檔 `core/mpltext.py`：同樣的字、字型、大小只排一次（有上限）。用到 matplotlib 內部函式，所以**只在試過的版本換（`TESTED`）**，其他版本照原本的。
    出了新的 matplotlib：跑 `tests/test_mpltext.py`，過了再把版本加進 `TESTED`。
  - 修完同一台 Windows 輪流量：最長停頓 v0.113 **385** → **255 ms**；22 個光譜的總表畫一次 460 → 250、重畫（平移、縮放）400 → 230、改視窗大小 440 → 235 ms。
  - 57 個分析 × 三種樣子逐 pixel 比：「經典」和 v0.113 完全一樣（除了修掉的方塊字）；換過去和直接畫的一樣；`mpltext` 開關前後一樣。
    比的時候抓到換樣子之後有一兩個刻度還是舊字型（matplotlib 留著備用的刻度，`findobj` 找不到）→ 一起換。對數軸的小刻度以前方向和大刻度相反，也一起改。
  - AFM 頁自己畫圖（不是 `FigurePanel`），在別頁換了樣子它不知道 → `AfmPage.restyle` 重套（`_dress`）。
  - 只想跑實驗、不要觸發整套測試：推到 `claude/perf-readme-…` 開頭的分支，在那個分支上改 `perf.yml`。
- **小視窗標題列**：`gui/dialog_head.DialogHead`，二十個視窗換成同一種。畫布的 `winfo_class` 回 "Frame"，排版檢查才會檢查裡面的按鈕。
- 蝕刻精靈：`skin.RoundCard`（當 Frame 用的圓角卡片）、`skin.StageTab`、結果卡；`skin._scale` 滑桿。
- 還沒有資料的頁面放那一頁自己的圖（`art.START`，新增 `_loop` M–H 迴線）；`EmptyHint` 有圖示；分析清單的說明放不下就用 `plain.short` 那一句。
- 順手修的：深色外觀時沒寫顏色的 `Listbox` 是白底、打字的框是黑色粗框（`app.prepare` 用 `option_add`）；AFM 清單檔名太長時 Forward／Backward 看起來一樣。
- 踩到的：在 Tk 元件裡用 `self._w` 會蓋掉元件的路徑名稱；`records_panel._rates` 是「速率總表」視窗，我一開始也用這個名字，整套測試的 `_gui_v0250` 抓到（改成 `_speed`）。
- **隱私**：AI 連線的「截圖」拍的是整個視窗，清單多了小圖等於多給 AI「沒打開的檔案」的內容 → `list_thumbs.cover` 在拍好的圖上把每個清單的小圖塗掉才交出去，
  塗不掉就不給（技術上擋住，不是叫 AI 不要看；`test_ai_screenshot_never_carries_thumbnails`、`_gui_v1140` 擋）。以後在清單放別的內容也要記得這一條。
- 連網：沒有新的資料出口、沒有新網站、沒有多叫別的程式；AI 連線沒有新工具。和 main 比，收更新只會問 v0.113.0 那一項（動到檢查清單）。
- 雲端工作區 12/26 22:09 換過新的：`/opt/tkvenv`（`python3.12 -m venv --system-site-packages`＋apt 的 python3-tk、xvfb、fonts-noto-cjk）、`/opt/tkpy`、`/opt/cjkpy`、`/opt/dpipy <寬x高> <dpi>` 重建了。
- 測試：`tests/test_v1140.py`（`test_styling_a_figure_stays_cheap` 數改了幾次，不看時間）、`tests/test_mpltext.py`、`_gui_v1140`。

## v0.113.0（2026-12-26，Yeep Hub 對話）— AI 連線認發佈私鑰，不認 `.git`｜狀態：做完，推 pending（接在還沒收的 v0.112.0 後面，一起收）

起因：使用者 19:13 要求分享出去的都是使用者介面、不能回溯到擁有者；19:51 同意做這一項。這個 repo 公開，任何人 clone 都有 `.git`，他的 AI 會被當成擁有者的 AI。
- 新檔 `magic/ai/ownerkey.py`：私鑰 → 公鑰（RFC 8032，標準函式庫），和寫在裡面的公鑰（跟 LowTempAnalysis 同一個）一樣才算；檔案沒變就不重算（算一次約 2 ms）。
  只回答 True / False，不存、不印、不給 AI。讀不到、對不上 = 一般使用者。**換發佈金鑰時這裡的 `PUBKEY` 要一起換。**
- `spec.is_owner` 改叫它（`mcp.py`、`ai_link.py` 照舊用 `spec.is_owner`）。`app.check_pending` 也要是擁有者才問 GitHub、才出現「收更新」那一列（在背景執行緒核對）。
- `updater.is_dev_folder` 沒有改：它管的是「這個資料夾要用 git 更新、不要用下載覆蓋」，對別人的 clone 也對。收更新.bat 照舊，發佈本來就要 GitHub 登入。
- `tools/gate.json` 加嚴：`ownerkey.py` 改到要問、`spec.py` 那一行要留著。**所以收這一版會問一次（動到檢查清單）**。
- 擋得住：別人的 AI 用 clone、改設定、放同名假檔案變成擁有者。擋不住：別人自己改程式碼（他自己的電腦，碰不到使用者的東西，也發佈不了）。
- 測試：`tests/test_owner_key.py`，全部用臨時產生的假金鑰。畫面沒有改版面（只有 AI 設定那一句少了「（開發資料夾）」）。

## v0.112.0（2026-12-26，「Magic Tool 功能整理」對話）— 很多檔案時清單會卡（v0.111.0 弄壞的）、大照片背景讀、流暢度重量一次、AFM 變輕、三頁複製圖｜狀態：做完，推 pending（接在沒有發佈的 v0.111.0 後面，一起收；main = v0.110.0）
- 共用規則：隱私那一節加「擁有者和使用者分開」（使用者 2026-12-26 19:13，Yeep Hub 對話放進來）：分享出去的一律是使用者介面，是不是擁有者看發佈私鑰、不看資料夾。只改 `CLAUDE.md`、`AGENTS.md`，程式沒有改、版本號不變。
- （v0.113.0 做了）`magic/ai/spec.py` 的 `is_owner` 只看 `.git`，別人 clone 整個 repo 他的 AI 就能操作他自己的 Magic Tool（碰不到使用者的東西），不符合新規則；要改成認金鑰。

起因：v0.111.0 12/26 15:18 收更新沒過（切 AFM 232 ms，門檻 225，電腦慢 2.8 倍），使用者貼回 4 項建議。做第 2 項時另外量到 v0.111.0 自己的問題，先修。

- **v0.111.0 弄壞的（沒有發佈出去）**：`files_panel._refit_names` 每個檔名用 `font.measure` 整串試 8～9 次。這台 Linux 量一次約 1 ms → 300 個檔 1.9 秒，
  每次 `populate`、欄寬改變都跑一次（開軟體時每個量測頁兩次）。改 `core/panes.char_measure`：每個字只問 Tk 一次、之後相加（實測和整串量的一樣）。300 個檔 → 不到 60 ms。
  **為什麼沒抓到**：範例資料夾最多 22 個檔。現在 `_gui_v1120` 用 400 個檔量，`test_v1120` 數問了 Tk 幾次。Windows 上量一次多久沒有量過。
  以後在清單的每一列做事，都要用幾百列試過。
- **第 2 項「開軟體卡 4.5 秒」查到的**：那幾行是 `logs/startup.log` 的「最近一次開軟體」，**不是收更新當下量的**（我一開始看錯，已跟使用者更正）。
  元件早就分段建了（Linux 上最後一段只要 6 ms）；重現出來是最後的 `restore()` → `open_design` → `_sync_photos` 在主執行緒把設計檔的照片全部讀進來、縮小。
  4 張 5472×3648（兩張 JPG、兩張 TIFF）：1162 ms → 最長 120 ms 左右。使用者那次 4.5 秒是不是這個原因**沒有證實**（要看他開的是哪個設計檔，那是他的資料，沒有去看）。
  - `flake_page`：`_big_photos`（檔案加起來 > `BG_PHOTO_BYTES` 6 MB 才走背景）、`_load_waiting`、`_waited`、`_photo_wait`、`_photo_bad`、`_wait_gen`。
    用流水號認是不是同一次開檔，**不能用 `self.d is d` 認**：復原會把 `self.d` 換成另一份。目前那張最先讀；原尺寸留 `full_keep` 張。
  - `startup_trace.last_summary`：「最長卡住」那一行寫清楚是哪一天、哪一版、不是這次收更新量的。`app._poll`、`app.page` 超過 60 ms 會記是哪一種訊息、哪一頁的還原（以前只看得到 `App._poll`）。
- **第 1 項：量完才發現電腦慢 → 重量一次**（`selftest.remeasure_if_slow`、`wait_pc_better`，`run_gui` 裡的 `measure_switch`）：條件是「超過（換算後的）門檻」而且「速度基準比平常慢 1.5 倍以上」。
  **門檻、1.5 倍上限都沒有動**；第二次直接取代第一次（不挑比較好的），只重量一次，最多等 5 分鐘。電腦不慢卻超過 = 頁面真的變重 → 不重量、照樣擋。雲端沒有「平常的速度」→ 不會走到這裡。
  只管「切換機台」，背景停頓、動畫照舊（那兩項這次沒有出問題）。
  這台電腦 12-22 以後速度基準多半在 195 以上，所以「平常 110」偏樂觀；等的時候「比剛剛快三成」也算恢復，不是一定要回到 1.5 倍以內。
- **第 3 項：AFM 變輕**：`canvas_bars.GroupFlow`（分組小標題＋短的字＋主色）取代 AFM 中欄「送到／匯出」和左欄 Gwyddion 那兩排 WrapRow。元件 60 → 48，`perf_budget.json` 62 → 50。
  代價：中間欄 450 px 時那一排變兩行（高 36 → 58 px），因為按鈕有字、又多一顆「⧉ 複製」。
- **第 4 項：複製圖**：`clip.copy_from`（共用的狀態訊息）、`clip.png_image`。AFM、樣品示意圖用各自存圖的 `render_png`；Flake 用新的 `flake_shot.view_image`
  （照畫布的 `_photo_jobs` 和圖層重畫，**不是擷取螢幕**：不會把別的視窗、通知拍進去；測試擋 `ImageGrab`）。Flake 畫布上的 Ctrl+Shift+C 本來就是複製座標（那裡 return "break"），照舊。
- 隱私、連網：沒有新的資料出口、沒有新網站、沒有多叫別的程式；AI 連線沒有新工具。
- 測試：`tests/test_v1120.py`、`_gui_v1120`。pytest 989 過；輕量 100／125／150% 都過。

## v0.111.0（2026-12-25，「Magic Tool 功能整理」對話）— 只看圖、複製圖、拖放、清單多幾列、樣品頁按鈕有字、穩定版｜狀態：做完，推 pending（main = 41c900b v0.110.0：使用者 12/25 下午已經收了 v0.110.0，v0.108.0 包在裡面）

使用者 11:41「1～10都做」（11:3x 那份評估過的建議清單第 1～10 項）。原本佔 v0.109.0，做到一半 Daybook 對話推了 v0.110.0，照規則接在後面、號碼往上加。

- **只看圖**（`app.toggle_focus`、F11、圖上面工具列的 ⤢）：主視窗 `paned` 的前兩格 `paneconfigure(hide=True)`，圖下面文字結果的分隔線放到最下面；
  記住原本的分隔線位置，再叫一次放回去。切頁（`switch`）自動退出；首頁開著不進。⧉、⤢ 畫在原本的工具列畫布上（`FitToolbar.toolitems`），沒有多元件。
  量到（1366×768）：圖 550×298（視窗的 16%）→ 1326×358（45%）。
- **複製圖**（`magic/gui/clip.py`、`page.copy_figure`、Ctrl+Shift+C）：`fig.savefig` 到記憶體 → CF_DIB → Windows 剪貼簿（ctypes，沒有新套件、不開別的程式）。
  Mac、Linux 回傳「請用存圖」。AFM／樣品／Flake 沒有 `copy_figure`：提示用那一頁的存圖。
- **拖放**（`magic/gui/dropfiles.py`、`app.drop_paths`）：Windows 的 WM_DROPFILES（`DragAcceptFiles`＋接手 WndProc）。主視窗 → `pick_any`／`open_path`；Flake 視窗 → 設計檔、照片。
  - **踩到的（很重要）**：WndProc 裡**不能碰 Tk**（`win.after`、改元件都不行）。那時候 tkinter 正在 `Tcl_DoOneEvent` 裡，從裡面再叫 Tcl，回來時 tkinter 記的
    執行緒狀態（`tcl_tstate`）會被清成空的，同一輪事件裡下一個 Python 回呼就當掉。所以 proc 只把路徑放進清單，另外每 0.3 秒 `poll` 一次拿出來叫 `on_drop`。
    pytest `test_dropfiles_message_handler_never_touches_tk` 用 AST 擋（proc 裡不能出現 `win`、`on_drop`）。
  - 雲端 Windows 用 `dropfiles.fake_drop`（做一份真的 HDROP、`PostMessageW`）走真的那條路；剪貼簿只在 `GITHUB_ACTIONS` 的 Windows 真的放（不動使用者的剪貼簿）。
- **Tab**（`widgets.tab_out`）：文字結果的 Text 把 Tab／Shift+Tab 綁成移到下一個／上一個。以前 60 次 Tab 有 42 次卡在裡面。
- **清單多幾列**（`page._auto_bottom`、`_fit_split`）：完整模式、清單看不到 `LIST_ROWS`（6）列時，參數區 = min(330, 內容高度)，還不夠再縮到 `BOTTOM_FLOOR`（220）為止。
  蝕刻紀錄另外 `RecordsPanel.short_mode`：路徑那一行收起來（完整路徑放 `source_cb._tip_text`）。判斷一律用「路徑那一行還在」的高度，收了不會馬上又放。
  - **誰的位置誰作主**：`Paned.set_sash(i, pos, auto=False)`：不是 `auto=True` 的呼叫會設 `touched`，之後自動讓位不再動它（使用者拖的本來就記在 `SASH_STORE` → `user_placed()`）。
    `Paned` 自己依空間調的三個地方、`page._set_bottom` 都傳 `auto=True`。`_gui_v1050` 用 `vp.set_sash` 模擬「使用者把清單拉到最小」，靠這個才不會被自動改掉。
  - 頁面蓋著的時候量不到列數：`on_show` 也叫 `_fit_split_soon()`（以前只有簡單模式叫）。同樣的 (高度, 目標, 列數) 只放一次（`_auto_sig`）。
  - 量到（1366×768）：Etching 1～3 → 6 筆（共 15）、PPMS 6/6、Raman 4～5 → 6（共 22）；最小視窗 1024×700：PPMS 6、Raman 6、Etching 3、SQUID 4/4。
- **檔案清單**（`files_panel`）：多一欄 `show`（顯示用：`core/panes.fit_middle` 省略中間）；`name` 欄留完整檔名、不顯示（程式和測試照舊 `tree.set(i, "name")`）。
  `displaycolumns` 在每一列種類都一樣時不含 `kind`。修改時間 `_when`：今年「12-25 11:52」、往年只有日期，欄寬 128 → 92。`show` 欄寬 = 剩下的寬度（不會多一條橫向捲軸蓋住最後一列）。
  量到（1366×768）：Raman 22 個範例檔被切掉的 15 → 0 個。
- **樣品頁按鈕**：`WrapRow` 的 compact 從只有圖示改成短的字；「擱置」「放棄」→「◐ 狀態 ▾」（`state_menu`／`build_state_menu`），真的 `hold_btn`、`ab_btn` 還在、不排出來（`_flash_proxy`）。
  六個按鈕一行 416 px（欄內 430 px）。
- **F1 空白**（`featuremap.groups`）：每一組裡沒用過的，主畫面的排在小視窗（`guide.DIALOG_OPEN`）的前面。PPMS 最前面 10 個變成這一頁的分析。
- **功能搜尋**：`EXTRA_SEARCH` 多一種動作 `("app", 方法名)`（直接做給你看）。`TIPS["App"]` 的「只看圖」「複製圖」「把檔案拖進視窗」沒有按鈕可以指（`guide.APP_ACTIONS`），
  索引只列 EXTRA_SEARCH 那一筆；`NEW` 的標籤要在 TIPS 找得到（`tests/test_guide.py`）所以 TIPS 也要有。
- **三個小地方**：開始卡片的圖在卡片寬度變了以後重畫（`start_card._fit`；以前沿用舊寬度，右邊圓角被切）；Raman 處理流程格子不寫「→」（3 行 → 2 行）；
  AFM 影像 `ax.grid(st["img_grid"])` 預設關、「顯示與其他工具」多一個「格線」勾選（**會改變存出來的圖**：以前有格線，現在預設沒有；使用者同意「1～10都做」）。
- **穩定版**（`updater.py`）：`release.json` 可以多一項 `"stable": {"version", "commit"}`。`check(channel=)`：非開發資料夾預設 "stable"（`state["update_channel"]`，
  設定 →「連線與更新」勾「也收還在試用的新版本」= "latest"）；有標就只看那一版，不降版；沒標 = 和以前一樣。開發資料夾一律看最新的（`publish` 要比的是最新版本號）。
  - **沒有放寬發佈的任何一關**（CLAUDE.md 第 7 點要求提出來的改動，所以寫清楚）：
    ① `publish()` 多一關 `stable_problem`：標的 commit 要是 `origin/main` 的祖先、那一份 `release.json` 的版本號要一樣，不對就不發佈；
    ② `apply_update` 安裝穩定版之前 `stable_blocked`：GitHub compare（main 領先或等於它）＋ `ci_status == success`（它自己雲端測試全過），查不到也不裝；
    ③ 只下載 `archive/<commit>.zip`，zip 自己寫的 commit、裡面的版本號和標的不一樣就不裝（還沒動到現在裝的）。
    只看「在 main 上」不夠：一次發佈帶好幾個 commit，中間的不一定測過（v0.108.0 的 ae0a0c5 Mac 沒過）。
  - 現在**沒有標**任何一版（行為和以前一樣）。要標的時候 Claude 在雲端的 clone 找 commit（步驟寫在 `發佈與更新.md`「穩定版」），寫進 `release.json`。
    v0.108.0 是和 v0.110.0 一起收的（沒有單獨在使用者電腦上跑過），不要標；標使用者自己用過幾天的那一版。
  - 原本寫了 `updater.mark_stable`（在開發資料夾跑 git 找 commit）＋ `python -m magic mark-stable`，**拿掉了**：會多一個「叫別的程式」的地方，
    v0.110.0 的舊版檢查新版會為了它停下來問，而這件事 Claude 自己在雲端做就可以（CLAUDE.md「不要讓它常常問」）。
- **舊版檢查新版會問什麼**：用 `updategate.compare` 拿這一版和 `origin/pending`（v0.110.0）比：要問 0 項、只提一下 `magic/updater.py`。
  使用者電腦上現在是 v0.110.0，所以這一版是**第一次**被舊版檢查：預期不會停下來問，只會提一行「更新程式有改」。
  ctypes 的剪貼簿、拖放不在它的清單裡（不是連網、不是叫別的程式、沒有新網站）。
- **隱私**：沒有多給任何資料出口。複製圖是使用者自己按才放進這台電腦的剪貼簿、軟體不讀剪貼簿；拖放只打開拖進來的那些檔（和按「選檔案」一樣，路徑照舊只記在這台電腦的「接著上次」）；
  穩定版多問 GitHub 的兩個網址都在原本就在用的 `api.github.com`，不帶任何使用者的資料。AI 連線沒有新工具。這個 repo 還沒有 `docs/隱私.md`，所以寫在這裡。
- 測試：`tests/test_v1110.py`（18 項）、`magic/selftest.py` `_gui_v1110`（12 段：三種視窗大小的排版也在這裡量）。本機 pytest、輕量自我測試 100／125／150%、整套介面測試見下面「本機結果」。
- **本機結果**（Linux，xvfb 1920×1080）：pytest 全部通過；`selftest --release --light` 100／125／150% 都通過
  （切換最慢 66／116／110 ms、背景計算時停頓 445／485／482 ms、元件數都在上限內：Samples 53/58、Etching 54/57、AFM 60/62、PPMS 51/52、SQUID 52/52、Raman 57/58）；
  整套介面測試（`tools/gui_func_check.py`，10 分鐘）只剩兩項這個環境本來就不會過的（`macOS 支援`：這台沒有裝好套件的系統 Python，還沒改之前也不過；`_gui_fail_shot`）。
  停頓那個數字在這台機器上很飄（同一份程式 125% 跑三次：656、377、317 ms），以雲端和使用者電腦的為準。
  順手修：`flake_modes._fit` 工具列重建後留在視窗上的舊綁定會一直印 `bad window path name`（不影響功能，v0.106 起就有）。
- **雲端第一輪（a7a9d99）5 台沒過，都是 `_gui_v1110` 第 1 段**，抓到兩個小視窗才會出現的真問題（本機 1920×1080 看不到），第二個 commit 修：
  - 只看圖回來時左邊的分隔線沒回原位（1024 寬：207 → 261）：放回兩格之後 Tk 自己已經放對，再照「先左後右」設一次反而被擠掉。
    改成「右邊那條先放、每放一條排一次、位置已經對的不動」。
  - 文字結果的高度回不來：右欄變寬時上面的結果卡片換行數會變，整塊高度跟著變，記分隔線的「位置」沒有用。改成記文字結果的「高度」，回來時再對兩次（200、600 ms，等卡片重新換行）。
  - 測試原本拿圖的畫布寬度比：小視窗時圖有最小大小（比欄寬、用捲的看），不能比；改比右欄的寬度。之後在 7 種螢幕（1024×768～1920×1080、100／125／150%）各跑一次都過。
- 暫存：`/tmp/rv`（我自己的量測腳本、截圖、log）推之前刪掉。
- 還沒做／接手的人要知道：
  - 拖放、複製圖在 Mac／Linux 還沒有（沒有不加套件的做法；Mac 要 pyobjc 或 tkdnd）。
  - `Paned.touched` 是整個執行期間有效（測試用 `set_sash` 之後那一頁不再自動讓位）；真的使用者只會經過拖曳（`SASH_STORE`）。
  - AFM、樣品、Flake 頁還沒有「複製圖」。

## v0.110.0（2026-12-25，Daybook 對話）— 收更新時由現在這一版檢查新版｜狀態：推 pending（接在還沒收的 v0.108.0 後面）

使用者 2026-12-25 要「舊版檢查新版」，所有軟體都要有（11:30 貼回清單）。原因：軟體和檢查都是 AI 寫的，同一次更新可以兩個一起改。
- `magic/updater.py` `gate_check`：`_receive`（雲端通過之後、merge 之前）、`try_pending`（試用也是在這台電腦上跑新版）。用 `yeep_core/updategate.py`；保護清單 `tools/gate.json`。
- yeep-core 1.13 → 1.15.0（多了 `updategate`、`netlock`；`netlock` 只給不用連網的軟體，這裡沒有用）。
- 規則在 `CLAUDE.md`「更新不能自己放寬保護」。測試：`tests/test_receive.py` 三項。介面、分析沒有改。
- 這一版自己是舊的收更新程式收的，下一版開始才會檢查。
- 版本號：v0.109.0 已經有別的對話佔了（`claim/v0.109.0`），所以這裡用 v0.110.0；那邊推的時候接在這版後面、號碼往上加。

## v0.108.0（2026-12-24，「Magic Tool 功能整理」對話）— 樣品頁時間軸多看幾步、Flake 說明卡片分組、步驟小動畫新畫法｜狀態：做完，推 pending（v0.107.0 已發佈，main = 5184e0b）

- 使用者貼回建議清單的第 2、3、4 項。
- **樣品頁「待確認」**（`samples_page._rv_*`）：展開之後時間軸看得到 `ROWS_MIN`（6）步才預設展開，不然收成一行；使用者按過記在 `st["rv_open"]`。
  判斷只看上下兩格加起來的高度，不看現在怎麼分，所以不會來回跳。收起來時 `Paned.hold_memory(True)`：不記、不還原分隔線（那不是使用者拖的）。沒有待確認時也只佔一行（以前留一塊空白）。
  - **踩到的**：`paneconfigure(minsize=)` 每設一次就會再排一次版 → `<Configure>` → 又設 → 停不下來（自我測試卡住 280 秒才發現）。改成有變才設。
  - 量到：150%、最小視窗、簡單模式，時間軸 3 步 → 8 步。
- 左邊清單 `_fit_columns`：窄的時候縮「類型」，不切「狀態」。
- **Flake 說明卡片分組**：`help_cards.GROUPS`（五個步驟＋畫圖工具＋其他，每張剛好在一組；pytest 會檢查，新卡片要加進來）。卡片照分組的順序重新排、重新編號。
  打開先看 `page.step` 那一組；指定某一張就開那一張的組；打字找全部。別的頁要分組，加進 `GROUPS` 就好。
- **步驟小動畫**（`step_demo.py`）：用 `help_art.Ink`（多了 `w / h / ss / base`）。不會動的先畫成底圖，每一格從底圖複製、加會動的、貼到同一張 PhotoImage。
  量到一格最慢 13 ms（門檻 100 ms）。每一步兩個函式：`_b_`（底圖）、`_d_`（每一格）。
- 測試：`tests/test_v1080.py`、`_gui_v1080`；`_gui_samples_mid_fit`、`_gui_help_nav` 照新的行為改。
- 雲端 Mac 第一次沒過：`_gui_v1000`「中途換掉設計」要抓到範例做到一半的瞬間，每一步只停 60 ms，忙的時候會錯過 → 改成 400 ms（檢查內容不變，程式沒改）。
  第二次沒過是真的 bug：`_rv_tried` 沒有在切換時清掉，第二次收起來位置和上次一樣就不移 → 收不下去。修好，測試改成來回三輪（舊的程式會沒過）。
- 沒有做的：請同學試用、拿真的資料對數字（會涉及隱私），要等使用者。
- **隱私規則多四行**（Yeep Hub 對話，2026-12-25 使用者 00:53 要求）：「規則和詢問不算保障」，在 `CLAUDE.md`、`AGENTS.md` 那一節。程式沒有改，併在這一版。

## v0.107.0（2026-12-24，「Magic Tool 功能整理」對話）— 說明卡片插圖重畫、AFM／Flake／樣品頁一句話說結論、提示列按鈕合併｜狀態：已發佈

- 使用者貼回建議清單的第 1、2、3 項 → 三項都做。
- **說明卡片的插圖**：畫法搬出 `help_cards.py`。
  - `gui/help_art.py`（新）：`Ink` = 和 Tk 畫布一樣的寫法（`create_line`…），實際用 PIL 在 220×110 的格子上畫 3 倍大再縮小；顏色統一（`TONE`）、基板和 flake 用 `core/film.py` 算的顏色；
    另外有 `photo / flake / panel / area / pill / dot`。字最後用 Tk 寫，底下顏色太接近時自動換色。以前位置寫死、格子跟著縮放，150% 會歪；現在整張一起放大。
  - `gui/help_pics.py`（新）：60 幾張全部重畫。Flake「整層 Boolean」以前誤用 AFM 台階那張（`_layers`），拆成 `_layers`、`_stairs`。AI 那張不畫任何一家的商標。
  - `HelpCard._paint_some`：一次畫約 25 ms 就讓一下；跳到某一張時那一張先畫；畫過的有快取。
- **一句話說結論**：`core/plain_pages.py`（新，純函式）`afm / flake / sample`；`gui/plain_band.py`（新）`PlainBand` 混進三個頁面，只有簡單模式才建那一塊（完整模式不多元件，元件上限沒動）。
  - AFM：厚度 < 3 倍不確定度或 < 0.3 nm → 看不出來；正反方向差 > max(1 nm, 3%) → 先不要用；< 1.5 nm → 請人用 Raman 確認；層數一定寫「如果是 hBN」。
  - Flake：`page._drc_seen = (_rev, issues)`，`_rev` 變了就不算檢查過；即時檢查用 `_live_seen`。對位可能有錯優先講。線沒接完不說「可以匯出」。
  - 樣品：做到哪一步 = 時間軸最下面那一步（不用日期排，很多步驟沒寫日期）。中欄矮於 640 px（照縮放）只留那一句，地方讓給時間軸。
- **提示列**：`GuideBar.menu_btn`「❏ 說明 ▾」；原本三顆按鈕還在但不排出來（`_flash_proxy`），功能搜尋、導覽照字找得到。「指給我看」移到第幾步旁邊。
- 測試：`tests/test_v1070.py`（句子用已知答案的合成資料逐句檢查；AFM 從合成影像量到句子，高度 20 / 5 / 0 nm）、`_gui_v1070`（每張插圖的字都在圖裡、選單、三頁、最小視窗）。
- 沒有做的：清單第 4 項（請同學試用）、第 5 項（真的資料）要等使用者。插圖和句子沒有給真的新使用者看過。

## v0.106.0（2026-12-24，「Magic Tool 功能整理」對話）— 整個介面重新設計：「薄膜」外觀、自己畫的圖示｜狀態：已發佈（使用者 2026-12-24 21:45 收更新）

- 使用者：「用藝術總監的角度來審視各種功能介面，符合美術生的審美，讓人眼前一亮，一眼就覺得被專業的美術團隊打磨過，而不是很陽春的設定介面跟按鈕操作」。
- **概念**：實驗室每天在顯微鏡下看的 hBN 薄片。`core/film.py` 用傳輸矩陣＋CIE 算 hBN（d）/ SiO₂ 285 nm / Si 的顏色；每一頁的主色 = 某個厚度（`theme.FILM_NM`，色相照以前的，不用重新習慣），
  `theme.page_accent` 調深到白字 ≥ 4.5:1。標題列下面的色帶（`widgets.FilmStrip`）就是這條厚度軸，選到的那一頁最亮。首頁大圖、圖示由 `tools/make_art.py` 產生（不是照片）。
- **`theme.py`**：新外觀 D（預設）；自己選過 A / B / C 的不變（形狀、圖示一樣會換）。多了 BTN / LINE / CHECK_LINE / SCROLL / FOCUS 幾個顏色。
- **`gui/skin.py`**：ttk 樣式用小圖拼（image element）；`SkinButton` 把字最前面的符號換成圖，`cget("text")` 還是原本的字 → 功能搜尋、導覽、測試都不用改。`SkinTree`：欄位名稱跟著內容對齊。
- **`gui/icons.py`**：約 60 個動作圖示＋33 個分析功能的小圖，全部用畫的，沒有圖檔。
- `NavBar` 改成一張畫布（25 個元件 → 1 個）；`Chip`、提示列的「第幾步」改成圓角；`StartCard` 上面有薄片圖（放得下才有）。
- **速度（重要）**：第一版切頁慢了 3～7 倍。原因：半透明的 PhotoImage，Tk 每畫一次都要把畫面讀回來混色，按鈕又是很多小塊拼的。
  改成先和底色混好（不透明）、字寬記著（`canvas_rows.MFont`）、`ButtonFlow` 沒變就不重畫。Linux 上因此比 v0.105.0 快約 3 成，**但 Windows 上還是慢約 15%**（在同一台雲端 Windows 輪流跑兩版才看得出來；兩次分開的雲端測試機器不同，不能直接比）。
  再把按鈕的底圖從 9 塊改成 3 塊（高度固定，`button_style(fixed=)`）、三欄外框不跟著內容重算（`pack_propagate(False)`）→ Windows 上和 v0.105.0 一樣（六頁平均 45.1 / 45.8 ms，各三輪）。
  量法：分支 `claude/perf-ab*` 的 `tools/perf_probe.py` 換成 A/B 腳本（`claude/perf-ab106` 有一份），`perf.yml` 會在真的 Windows 上跑。
  開軟體多約 0.15～0.3 秒（做樣式的圖）。
- 沒有動的：量測圖本身的樣式（會存進論文）、AFM / 樣品 / Flake 的流程。說明卡片的插圖還是舊的畫法。
- 一起修：參數的下拉點了馬上收起來時，清單會自己留在畫面上（`_open_list` 晚 30 ms 才開）→ 下一次點擊被它吃掉。
- 測試：`tests/test_v1060.py`、GUI `_gui_v1060`。

### 追加（2026-12-24，Yeep Hub 對話）— 會涉及使用者隱私的改動先問（只改規則，版本號不變）

使用者 20:39 要求寫進每個 Yeep 軟體的 repo：「如果有任何對話需要更改任何東西 要涉及我的隱私的時候在那個對話提醒『這樣做會涉及我的隱私』再三跟我確認 除非我同意 不然就是忽略不做」。
- `CLAUDE.md`、`AGENTS.md` 多「會涉及使用者隱私的改動」。原稿在 Yeep Hub 的 `CLAUDE.md`，要改先改那裡，再用 Yeep Hub 的 `tools/privacy_rule.py <資料夾> --write` 放過來。程式沒有改。
- 使用者 20:48 補一條（同一節最後）：修改、優化時自己建測試檔把功能測過，用完刪掉。

## v0.105.0（2026-12-24，「Magic Tool 功能整理」對話）— 真實檔案找到的問題（Curie–Weiss θ = 0）、簡單模式一句話說結論、接著上次｜狀態：已推 pending（接在 v0.104.0 後面）

- 使用者：「繼續優化」「用完全沒有理工背景的角度來操作…除了吸睛外也要能留住使用者」。
- **拿 28 個公開 GitHub repo 的 88 個檔跑一遍**（大多是真的量測，少數是別人的示範資料，例如 tanabe0719；`tools/compare_public.py`；檔案不在 repo）：thomasgredig/quantumPPMS、materialsautomated/materialsautomated.github.io、asche1/PyCrystalField、
  charliegodfrey/QD_MPMS3_plotter、jhilgar/qdsquid-dataplot、pranabdas/python-tutorial、paradimdata/project_chameleon、mollyrmcdonough/mcda、X-T-Zeng/vasplib、Logan-TheOlson/PearLabTools_Summer26Conco、
  Brogan8813/strain-cell、stonerlab/Stoner-PythonCode、tanabe0719/MaterialsDataStudio-public、CEA-MetroCarac/SPECTROview、darianSmalley/NanoscoPy、oevictor/python_experimental…。
  結果：23 個有建議（逐一看過都合理），59 個看不出來不建議，6 個不是能分析的檔（說清楚是什麼）。沒有辦法和 lmfit 等套件比（沒有裝）。
- **θ = 0 的錯**：scipy `curve_fit` 有範圍限制時用 trf，`gtol = 1e-8` 是絕對門檻，χ 約 1e-7 時一開始就「收斂」。新的 `core/fitting.py`（`gtol=None`、`x_scale="jac"`），**有範圍的擬合一律走它**，測試會擋。
  換單位比過舊版：受影響的是 Curie–Weiss（實際的檔全部）和振幅 < 1e-6 Ω 的 SdH；Raman 峰、自訂公式、AFM 台階沒有。
- **`columns.fix_params`**：每一個檔都沒有那一欄（或整欄空的、或是 AC）才換；有的有、有的沒有時不換。GUI、`runner.run`、整批都走。`find_col` 認得「Field (Oe)」。`why_missing` 說是什麼檔。
- **`P.parse` 的選項、`materials.get`**：打錯就報錯（`units.match_choice` 會先忽略大小寫、下標、空白）。
- **誤差**：`fit_peak`、`fit_group` 多 `pos_err`；`decompose_errors`、`shift_effect`。± 用重複模擬驗證過（約 68% 包住真值，有測試）。
- **簡單模式**：`core/plain.py`（每個分析的白話，**新的分析要加**，測試會擋；沒把握就回空字串）＋ `gui/answer_band.py`（一張畫布）；`Page.apply_ui_mode`、`ParamPanel.set_simple`、`_fit_split`。
  完整模式沒有多元件（`quick_save` 不排出來）；切回完整和原本一模一樣（`_gui_v1050` 比對）。AFM、Flake、樣品頁還沒有白話。
- **接著上次**：`app.note_work`／`state["recent_work"]`；範例資料、自我測試不記；檔案不見了先不列、不刪紀錄。
- 長檔名：`qd.tidy_legends`（圖例縮短、不參加排版）；`fig_tools.legend_name` 用原本的名字對應線（英文圖點圖例以前也對不到，一起修）。
- Python 3.9 的 Windows：`strftime` 的格式裡不能有中文（首頁「接著上次」當掉），有測試擋。分隔線本身有寬度，`Page._set_bottom` 會補回來。還原時不能另外規定檔案區最小高度（`T.px(160)`）：檔案清單拉得比那更小的人，切一次簡單再切回來會被改掉（雲端 125%／150% 抓到）；最小高度由 `fit_min` 擋。
- 視窗矮（1024×749、125%、150%）時點「詳細數字」沒有反應：最小圖高 220 把文字擠到畫面外。`_fit_details` 讓圖先縮、樣式列先收（第二次推雲端 5 台抓到）。本機跑整套時用 1024×768 的螢幕比較像雲端 Windows。
- 第一次推雲端 7 台沒過：新的說明導覽找不到要指的按鈕（標題列的按鈕要用 `@app.mode_btn`）。本機 `tools/gui_func_check.py` 有抓到，但沒過的是印「@@」，不是「✗」：看最後一行「功能檢查：N 項沒過」。
- 測試：`tests/test_v1050.py`、GUI `_gui_v1050`。

## v0.104.0（2026-12-24，「Magic Tool 功能整理」對話）— 首頁「今天想做什麼？」、看資料建議分析、圖上的字中 / 英、修假的 Tc｜狀態：已推 pending（接在 v0.103.0 後面）

- 使用者：「怎麼說服其他用戶使用…放大優點改善缺點」「用數個專業工程師的角度親自操作…有建議就直接修，讓人眼前一亮、容易上手」「以後的優化建議都要經過專業評估」（規則寫進 CLAUDE.md／AGENTS.md）。
  作法：用全新的設定、合成資料，當成第一次用的人一頁一頁走（1440×900、1366×768、1100×700），看到什麼修什麼。
- **`gui/welcome.py`**：整頁一張 Canvas，用到才建，不影響切頁。第一次用（沒有 gui_state）才自動出現；左上角圖示打開。`app.pick_any()` 認檔 → `open_path` 設 `_auto_suggest`，畫好後直接換到建議的分析。
- **`core/suggest.py` `for_dataset(ds, 機台)`**：看不出來就回 None，不猜。27 個合成檔全部對或 None（`test_v1040.WANT`）；**沒有用真的量測檔試過**。背景執行緒算，記在 `ds._suggest`。
  平常只在「快速檢視」或畫不出來時提，不會自己換掉使用者選的分析。
- **`core/figlang.py`**：畫完後把 Text 換成英文（字典 + 樣式），原文記在物件上，切回中文就還原；所以分析函式完全不用改。新的分析有中文字要加進 `WORDS`，忘了的話 `test_english_figures_have_no_chinese` 會沒過
  （每個分析 × 每個選項）。檔名、自己打的標題用 `protect`／`keep` 保護。介面沒有翻：介面有 12,745 個中文字串，圖上只有一百多個。
- **假的 Tc**：`qd.steady_T`（在 suggest.py）判斷「溫度只是控溫抖動」→ R–T／M–T 不算 Tc、不畫，說明該用哪個分析。很窄的真掃描（1.8–2.2 K、50–120 mK）照算，有測試。
- **`qd.legend_on_top` / `fit_legend_room`**：圖例在座標軸最上面、把 y 範圍加高到剛好放得下；照實際圖高在每次 draw 前重算，使用者自己縮放過就不動。新的圖要這樣放圖例就用它。
- 樣品頁沒有樣品時的按鈕畫在 `SectionHead` 上（元件數和 v0.103 一樣）；第一次推用真的按鈕，雲端 Windows 擋下來（62 個，上限 58），沒有放寬上限。`_main_color` = 用主色填滿的那顆。
- `_gui_v0640` 的「建下一頁前要空 200 ms」改成直接量兩件事中間的時間（以前電腦慢、更新一次畫面超過 200 ms 會誤判；雲端 Linux 遇到一次）。
- 團隊設定碼的視窗：已經有自己的蝕刻紀錄才跳（以前全新的人一開就被問）。`prompts=False`（自我測試）時首頁、自動建議、範例多開的頁都不動。
- 安裝：`magic_env.bat` 本來就會用 winget 裝 Python 3.12，但首頁第一步叫人先裝 Anaconda；改成下載就能裝。只改了訊息的順序和沒有 winget 時的說明，**沒有在一台全新的 Windows 上實際走過**。
- 新文件 `docs/compare.md`／`.en.md`（別的軟體的內容照 2026-12-24 看到的公開網頁寫，沒有實際裝來比）、`CITATION.cff`。
- 還沒做：英文介面、真實資料和別的軟體比、首頁用鍵盤操作。
- 測試：`tests/test_v1040.py`、GUI `_gui_v1040`。

## v0.103.0（2026-12-24，「Magic Tool 功能整理」對話）— 整批填樣品編號、線掃描的應變 / 摻雜、AFM 改參數背景算、審查沒跑就說沒跑｜狀態：已推 pending（接在 v0.102.0 後面）

- 使用者對 v0.102.0 後面的改進清單說「繼續優化 並提供建議」：做了第 2～8 項；第 1 項（真實資料比對）、第 9 項（同學試裝）等他。
- **`store.set_sample(path, rids, label)`**：編號寫在「Raw inputs」JSON；很舊、沒有原始輸入的紀錄寫在備註 `#編號`（寫進 JSON 的話 `record_to_inputs` 會以為有完整輸入，修改視窗就變空白）。
  先全部找到再改，一次寫檔；修改歷史的「改了什麼」多比對樣品編號（Raw inputs 本來不比）。Google Sheet 走 `gsync.update`，離線 / 沒網路進待送清單。
- 紀錄表的「樣品」欄是 `_sample`（`store.sample_text`），只有畫面上有，不是 CSV 的欄位。
- **`raman/series.py`**：`compute()` 在背景逐條擬合 G、2D（`fit_peaks`，和 mapping 的 Lorentz 擬合同一個），係數、原點和「應變 / 摻雜分解」一樣；雷射用 `header["series"]["laser_nm"]`（.wdf 檔頭）。
  注意：`materials.get("石墨烯")` 找不到時會默默回 MoS₂，正確名字是「石墨烯 / 石墨」。
- **AFM `reprocess_soon`**（≥ 30 萬點）：使用者改參數走這條；程式內部照舊叫 `reprocess()`（同步）。`settle()` = 背景還沒算好就要用結果 → 當場算完；新的「拿目前結果去做事」的按鈕都要先叫它。
- **`Page` 也用 `StepBuild`**（PPMS 是第一頁，開軟體時照樣一次建完）。`RamanEditor._hold_draw`：打開後 60 ms 才開始畫，三次變一次。其他小視窗量過，第二次打開都在 0.15 秒內，沒有改。
- **AI 程式審查從來沒有真的跑過**（沒有設定金鑰，job 照樣顯示成功）；v0.102.0 以前的紀錄寫「AI 審查通過」都不對。`review.yml` 分成兩個 job，名字會寫「這次沒有審查」；結論還是 success，
  因為收更新、Yeep Hub 會看這一版全部的檢查（沒有讀過 Yeep Hub 怎麼處理 skipped，不冒險）。要不要設定金鑰由使用者決定。
- 測試：`tests/test_v1030.py`、GUI `_gui_v1030`（`_gui_v0990` 的分段建多測 Raman、Etching）。

## v0.102.0（2026-12-24，「Magic Tool 功能整理」對話）— 樣品 ↔ 蝕刻紀錄、線掃描色圖、大張 AFM 背景開、範例做成簡報、首頁動畫｜狀態：已推 pending（接在 v0.101.0 後面）

- 使用者對 v0.101.0 後面的改進清單說「好 繼續」：做了第 2、3、4、5、7、8 項。第 1 項（真實資料比對）等他給檔案；第 6 項（WITec、力曲線）沒有公開格式或沒有人要，先不做。
- **蝕刻紀錄連到樣品**：`EtchInput.sample` 只存在「Raw inputs」的 JSON 裡，**CSV、Google Sheet 欄位不變**，舊版讀到會忽略（`store.py` 只挑認得的欄位）。`store.for_sample(df, 編號)` = 那一格相同、或備註有 `#編號`。
  重複檢查的 key：沒填樣品的和舊紀錄算一樣。樣品頁 `_etch_section` 在背景找，找不到就什麼都不顯示；優先用 Etching 頁已經讀好的（可能是 Google Sheet）。`records_panel.reload(select_id=[…])` 可以選好幾筆。
- **`raman/series.py`「線掃描 / 序列（色圖）」**：`.wdf` 不是方格時 `header["series"]`（位置 → Z → 溫度 → 時間 → 第幾條，看哪個真的在變）。整條都一樣的光譜留白（公開的 depth.wdf 每隔一條就是空的）。
- **大張 AFM**（`AfmPage.open_soon`，檔案 ≥ 1.5 MB）：背景讀檔 + `PR.process`（正反方向），參數和 `open_file` 會用的一樣才拿來用（`_process` 比對參數，不一樣就重算），所以結果不會用錯。`open_file` 本身照舊是同步的。改校正參數時還是當場算。
- `write_thickness`（afm_page）從「寫入樣品」視窗抽出來，範例也用它。
- 範例的 hBN 改成 48.5 nm：和試算表、時間軸原本的數字一致。最後一步「做成簡報」= `export_ppt(fmt="html")`。
- **首頁動畫** `docs/images/story.gif`：`tools/readme_shots.py` 的 `story_gif`，在雲端 Windows 錄。`claude/perf-readme*` 分支不再觸發整套測試（只拍圖；pending 照樣整套）。
- **錄動畫時才看到的兩個問題**（v0.101.0 的範例就有）：Windows 上 Flake 是另一個視窗，第 4 步以後一直蓋住主視窗，看不到 5～7 步；
  直接收起來的話，掛在它底下的說明小視窗會跟著不見。現在離開電極那一步先把說明換回主視窗、再收 Flake。`_gui_v1010` 會檢查每一步「說明看得到、Flake 沒蓋著」。
- **「反推蝕刻時間」標題重疊**：配方清單很長會蓋到右圖標題，「★ = …」改放在同一塊的最後一行（`test_reverse_titles_do_not_overlap`）。
- 測試：`tests/test_v1020.py`、GUI `_gui_v1020`。

## v0.101.0（2026-12-24，「Magic Tool 功能整理」對話）— 一顆樣品從頭到尾的範例、讀 NanoScope 和 .wdf｜狀態：已推 pending（接在 v0.100.0 後面）

- 使用者對 v0.100.0 後面那份改進清單說「很好 開始製作」。先做不用等他的第 6、7 項；其他的要他給檔案、樣品或決定（真實資料比對、真的樣品計時、同學試用、英文介面、GitHub 簡介、論文）。
- **`gui/story.py`「▶ 一顆樣品從頭到尾」**：`python -m magic story` = 另一個程式，`isolate()` 把 `MAGIC_DATA`、`YEEP_DATA`、`YEEP_NETWORK`、`YEEP_QUEUES`、`YEEP_TELEGRAM` 全指到 `magic_story_` 暫存，離線模式，關掉就刪；只從自己的 gui_state 帶外觀過去。
  為什麼不在原本的視窗做：要換掉樣品根目錄、每一頁的資料夾再放回來，中途當掉就回不去。以後共用模組多了新的環境變數／位置，`isolate()` 要跟著加（`test_story_is_isolated` 列了現在的）。
  每一步是（頁面、標題、進去做什麼、好了沒、說明），說明在算完之後才產生，數字是頁面上真的結果；AFM 量到的厚度帶到「反推蝕刻時間」。`MAGIC_STORY_AUTO=檔名` 會自己走完並寫出每一步（`_gui_v1010` 用）。
  蝕刻紀錄是另外的範例紀錄，不是 901 的，說明裡沒有說是。
- **`afm/nanoscope.py`**：NanoScope 5 以後。9.2 版以後實際存 4 個位元組，但換算照檔頭寫的位元組數（第一版寫錯，差 65536 倍，和 Gwyddion 比才發現）；第一列在最下面；長寬比寫成一個小數時像素是正方形；通道先用 Height Sensor。
  數字副檔名用內容判斷（`AIO.is_afm`）；一個檔好幾個通道的（`AIO.is_multi`）不會被「只顯示高度」濾掉。
- **`readers/renishaw_wdf.py`**：WMAP 的方格 + ORGN 的位置 → 和文字檔 mapping 一樣的 `header["map"]`；X 軸是波長時用雷射換算成 Raman shift。欄位位置參考 py-wdf-reader（MIT），程式自己寫。
- **比對用的公開檔案**（都沒有放進 repo）：AFM-SPM/AFMReader `tests/resources/sample_0.spm`（v9.3）；scholi/pySPM `tests/data/bruker_data_header.000 ~ .003`（只有檔頭，補亂數資料）；alchem0x2A/py-wdf-reader 的 release `spectra_files.zip`。
  `bruker_data_header.001`（5.15 版、16:1）Gwyddion 讀成 16 列，檔案長度算起來是 32 列，pySPM 的測試也是 32 列。
- `tools/compare_formats.py` 可以重跑比對。測試：`tests/test_v1010.py`、GUI `_gui_v1010`。
- 還沒做：WITec .wip（沒有公開的格式說明）、Bruker 力曲線、NanoScope 4 以前。

## v0.100.0（2026-12-23，「Magic Tool 功能整理」對話）— 給第一次來的人看的 README、Flake 範例、準確度的表；修 Flake 視窗第一次打開是空白的｜狀態：已推 pending（接在 v0.99.0 後面）

- 使用者：「市面上這麼多的軟體，我們要怎麼說服其他用戶使用我們的軟體…放大優點改善缺點」。看到的事實：GitHub 0 星、0 fork、14 天 1 個人看過；README 879 行、開頭是檔案樹、沒有截圖、只有中文。
- **Flake 視窗空白（v0.64.0 ~ v0.99.0）**：`page()` 建好會 `grid_remove()`，`switch()` 在獨立視窗（Windows／Linux）那條路沒有再 `grid()`，只有 Mac 有。
  雲端工作區在 v0.93.0（main）和 v0.99.0 都重現得到；**沒有在使用者的電腦上看過**。
  為什麼測試沒抓到：量切換時間的那一項（拆開量每一欄）會 `f.grid_remove()` 再 `f.grid()`，之後 `_gui_flake` 檢查 `winfo_ismapped()` 就一定過；單獨跑 `--only _gui_flake` 會沒過。
  現在 `_gui_v1000` 自己先收起來、再照第一次打開的情況檢查。以後「看不看得到」的檢查要想一下前面的項目有沒有先幫它排好。
- **`gui/flake_demo.py`「▶ 看範例」**：`testdata.flake_scene` 的合成範本＋OM 照片，用和按按鈕同一批函式一步一步做（產生器；yield 一個函式 = 在背景算，繞線用這個）。
  不留痕跡：`KEEP` 裡的設定、`flake_layers`、自動暫存都放回去；`page.demo_keep` 記著看範例之前的範本和圖層表，`new_design`／`_load_d` 時 `_leave_demo()` 放回來。
  為了在背景算，`suggest_routes` 裡的計算抽成 `route_work()`（行為不變）。
- `Page.select_analysis`：清單亮的（`features.selected`）跟著換。以前從樣品頁、別的程式直接叫它時，左邊還亮著上一個。
- **文件**：README 重寫（中、英，各一頁以內），原本的搬到 `docs/manual.md`（連結已改）；規則寫進 CLAUDE.md／AGENTS.md 第 10 條。
  `tools/readme_shots.py` 截圖（推 `claude/perf-readme*` 分支會在雲端 Windows／Linux 截，圖印在 log 裡）；`tools/validation.py` 產生 `docs/validation*.md`，pytest 會重算比對。
- 測試：`tests/test_v1000.py`、GUI `_gui_v1000`。
- 還沒做（要使用者決定）：英文介面、GitHub Release 免安裝版、真實資料和 Origin／Gwyddion 比對、JOSS 之類的論文、GitHub 頁面簡介加英文。

## v0.99.0（2026-12-23，「Magic Tool 功能整理」對話）— 重的頁面分段建、切頁少量字、共用標題列畫在畫布上｜狀態：已推 pending（接在 v0.98.0 後面）

- 使用者「繼續完善」；v0.97.0、v0.98.0 都還沒收。全部是流暢度，沒有新功能、沒有新按鈕。以下數字都是雲端工作區（Linux、Tk 8.6.14）量的，**Windows 上省多少還沒量到**。
- **分段建**（`gui/stepbuild.py` `StepBuild`）：`FlakePage`、`AfmPage` 的 `_build` 改成產生器，每一段 `yield`；`__init__(app, steps=False)` 平常照舊一次建完，
  `App._prebuild_part` 用 `steps=True` 一次只做一段（`PREBUILD_PART_MS` 40 ms 後做下一段，使用者在操作就等，和 v0.83 一樣）。建到一半的放 `app._partial`，**不在 `app.pages`**；
  `App.page()` 遇到半成品就 `finish_build()`。最長一次停頓 1142 → 150 ms，總時間不變。使用者電腦 18:42 的紀錄是 Flake 一次 4482 ms。
  以後在這兩頁的 `_build` 加東西：不用管 yield，但很重的一段前面可以自己加一個。建構途中排的 `after` 要能在頁面還沒建完時安全（現在的都會先看有沒有顯示）。
- **量字**：`core.panes.fit_text`（二分搜尋，結果和一個字一個字試完全一樣，有隨機比對的測試）取代 `canvas_rows._fit`、`FeatureList._layout`、`navbar`、`params_panel` 各自的迴圈。
  `guidebar._set_hint` 每次切頁都對同一句話量 16 次 → 記在 `_hint_cache`（整句＋寬度）。輕量測試的切頁中位數（新舊輪流各兩次）：AFM 53 → 7、Samples 45–52 → 6、其他頁 75–102 → 54–58 ms。
  這裡的字型沒有中文字圖、量字特別慢，Windows 上省得少很多：雲端 Windows v0.98.0 → v0.99.0（除以當次速度基準 17.8 / 13.3 ms）
  Etching 2.61 → 2.38、PPMS 2.13 → 1.96、SQUID 1.97 → 1.77、Raman 2.42 → 2.42、Samples 1.49 → 1.58、AFM 1.43 → 1.51 倍 = **0 到 10%，樣品、AFM 沒有變快**。
  結論：Windows 上切頁的時間主要是元件數，量字不是重點。
- **畫布版標題列**：`SectionHead` 多了小標籤（`chip`）、`set_title`／`set_icon`／`set_tip`、放不下時按鈕換到第二行。`Page` 的參數標題列（`p_head`，取代 `p_icon`、`p_title`）、
  `RecordsPanel` 的標題（`head`，`count` = `head.chip`）和第二排按鈕（`bar2` = `ButtonFlow`）。Etching 76 → 57、PPMS／SQUID 56 → 51、Raman 61 → 57 個，`perf_budget.json` 上限跟著降。
  按鈕畫在畫布上之後，貼著按鈕跳出來的選單要用 `canvas_rows.menu_xy(按鈕)` 算位置（範本、⋯ 更多、最近）。
- **第一次推（6d92ef6）雲端 7 台沒過**：`_gui_v0140` 檢查「↶ 要看得到」用 `winfo_ismapped()`，那顆現在是畫的 → 改看 `p_head.box_of(undo_btn)`。程式沒有改。
  我推之前單獨跑過這一項，但它在這裡先被字型誤報擋下，後面的檢查根本沒跑到，我誤當成「和舊版一樣沒過」。
  第二次推（212e840）Mac、Linux、Linux 舊電腦沒過：`_gui_v0990` 把「窄」寫死 300 px，那裡的字比較窄、還放得下一行 → 改成照實際字寬算。也不是程式的問題。
  新工具 `tools/gui_func_check.py`：關掉排版檢查、某項沒過就記下來繼續，整條照順序跑完（約 8 分鐘）。這一版新舊各跑一次：沒過的是同樣 4 項（字型造成）。
- 測試：`tests/test_v0990.py`；GUI `_gui_v0990`。`_gui_v0970` 裡「標題不能被縮短」放寬成「縮短了說明要有全文」（字型寬的電腦上會誤判）。
  每一項 `_gui_` 測試新舊版各單獨跑過一次：沒有新版才壞的（這裡排版類本來就有約 30 項字型誤報）。

## v0.98.0（2026-12-23，「Daybook」對話）— 樣品概況「▶ 在 Daybook 看紀錄」｜狀態：已推 pending（接在 v0.97.0 後面）

- 使用者 19:17 選的：從研究日誌點樣品編號，直接打開 Daybook 裡同一個 `#編號` 的紀錄。
- `gui/samples_page.py`：`open_in_daybook`＝`yeepmsg.send("daybook", "open", …, {"sample": 編號})`，照 `open_in_lta` 的做法。Daybook v0.1.0 起就認得 `sample`（打開、切回視窗時拿一次），那邊不用改。
  按鈕自己一列（和「✎ 標籤」「▶ 在 LowTempAnalysis 打開」放同一列在窄的右欄會放不下）。不會替使用者把 Daybook 開起來，和 LowTempAnalysis 那顆一樣。
- `gui/app.py`：`open_sample` 的來源名稱多認 `daybook`（之後 Daybook 要反過來打開樣品時用得到）。
- 測試：`tests/test_v0980.py`。

## v0.97.0（2026-12-23，「Magic Tool 功能整理」對話）— 修慢的電腦上換字被誤折行、AFM 標題列畫在畫布上｜狀態：已推 pending

- **起因**：v0.96.0 收更新（12/23 18:42，還是舊 updater 跑的整套，32 分 18 秒）2 項沒過：
  1. 排版：「這個算法怎麼算（動畫）：③ 代入你的數字」高 23 < 需要 36。
  2. 流暢度：切到 AFM 277 ms（門檻 225；速度基準 **259 ms**，平常 110 = 慢 2.4 倍；中欄 133 ms / 49 個元件）。門檻沒有動。
- **1 的原因（重現過）**：新開的小視窗都會被 `App._wrap_toplevel` 套 `auto_wrap` → `fit_label`。`fit_label` 換字後 15 ms 檢查「有沒有被擠到」，
  主執行緒忙的時候計時器比排隊中的重排先跑（Tcl 先做計時器才做空檔工作），拿到換字以前的舊寬度 → 誤折成兩行；`WrapRow` 只看 `text` 有沒有變、不知道 `wraplength` 變了，那一排高度沒跟上 → 被切。
  而且折過之後標題自己變窄，永遠不會放寬回來。**使用者平常用也會遇到。**
- 改法（`gui/widgets.py`）：`fit_label` 的檢查排到空檔工作後面；在 `WrapRow` 裡的字，能用的寬度看整排（放不下時 WrapRow 會換行，不會擠它）、放得下一行就放回一行；`WrapRow._watch` 也看 `wraplength`。
- **2 的改法**：`canvas_bars.SectionHead`（`ButtonFlow` 的子類別：圖示＋標題＋備註＋右邊按鈕畫一張；`set_note`、`on_blank` = 點整列）。AFM 四段標題 17 個元件 → 4 個；
  沒有警告時 `res_warn` 不排出來（`_place_warn`）。AFM 73 → 62 個，`perf_budget.json` 上限 76 → 62。`_fold_parts[...]["lab"]` 沒有了，改讀 `["row"].note`。
  照比例算，速度基準 259 ms 時 AFM 大約 235 ms，**可能還是過不了 225**；195 ms 時大約 175 ms。電腦本身為什麼一直變慢（110 → 165 → 225 → 209 → 195 → 259）還不知道，要重開機量一次才分得出來。
- 測試：GUI `_gui_v0970`（主執行緒故意忙 40 ms 再換字：舊的 `widgets.py` 會沒過、新的會過；標題列點按鈕 / 點標題各切換一次；警告列）。
- **雲端工作區現在可以開視窗測試了**（以前一直寫「雲端沒有 Tk」）：`uv python install 3.12.11 --install-dir /opt/uvpy`（Tk 8.6.14；3.12.12 以後是 Tk 9，3.12.7 以前會當掉），
  建 venv 裝 numpy scipy pandas matplotlib openpyxl pytest pillow，設 `TCL_LIBRARY`／`TK_LIBRARY` 指到它的 `lib/tcl8.6`、`lib/tk8.6`，用 `xvfb-run` 跑 `python -m magic selftest --only _gui_xxx`。
  字型比較寬，**排版類會有誤報**（輕量那條路列出 246 處），排版還是以 CI 為準；功能、競速、元件數可以在這裡先測。

## v0.96.0（2026-12-23，「Magic Tool 功能整理」對話）— 修 AFM 頁還沒選檔時提示超出圖｜狀態：已推 pending

- v0.95.0 記的「待查」：排版檢查說的「AFM：第 1 個子圖跑出圖外（-4 ~ -6 px）」。名稱退到「第 1 個子圖」= `ax_img` 沒有標題、沒有 y 標籤 → 是 `AfmPage._empty()`（還沒選檔）。
  那時 `ax_img` 上只有一段置中的提示，第一行「選一個 AFM 檔（Park 的 TIFF、Gwyddion 的 .gwy）」約 320 px 寬；最小視窗下圖 356 px、影像那一格只有 182 px，
  字對著格子置中（中心在 x ≈ 153）→ 左邊 -7。**推論自雲端紀錄的數字（-4,254–315,453；圖 356×513），沒有看到畫面。**
- `gui/afm_page.py` `_empty`：提示分三行、`transform=self.fig.transFigure`（0.5, 0.70）。
- `selftest.py`：輕量的排版檢查前**不再**先跑 `_gui_afm`（v0.95.0 第三個 commit 加的繞路拿掉）：雲端輕量那一步現在看的就是「還沒選檔」的 AFM，等於這個修正的回歸測試。
  雲端要是又沒過 = 推論錯，再查。
- 測試：`tests/test_v0960.py`。

## v0.95.0（2026-12-23，「Magic Tool 功能整理」對話）— 收更新變輕、沒檔案的資料夾不記住、一直慢就不白等｜狀態：已推 pending

- **使用者的兩個決定**（2026-12-23 16:2x，用選項問的）：收更新「只跑流暢度和排版」；沒有可讀檔案的資料夾「不記住」。
- **收更新變輕**（CLAUDE.md「開發途中的測試」那一條、發佈流程、`發佈與更新.md` 都改了）：
  - `updater.receive_light()`（預設 True；`MAGIC_RECEIVE_FULL=1` / `收更新.bat full` → False）。`_receive` 在「雲端不是全部通過就 return」**之後**才決定，
    用環境變數 `MAGIC_SELFTEST_LIGHT=1` 帶給 `publish` 子行程；`publish` 看到才 `run_selftest(light=True)` → `selftest --release --light`。
    直接跑 publish.bat 沒有這個變數 → 整套。輕量跑過不記「這台電腦完整測過」（`mark_tested`）。publish 發佈前照舊再 `cloud_check` 一次。
  - `selftest.main(light=)`：不跑 `_nongui_checks`、不先重跑上次沒過的、不動 `selftest_last`／`selftest_times`；
    `run_gui` 的 `go()` 量完流暢度（到蝕刻動畫）後只跑 `_gui_layout` 就結束（`_LIGHT`）；不列「提示：每個按鈕都有說明」那一項（沒檢查就不寫）。
    每個功能畫一次那個迴圈留著（「單張圖最久繪製」要靠它）。
  - **輕量這條路雲端實際走一次**：`test.yml` 多兩步（Windows、Linux；`MAGIC_LIGHT_ON_CI=1`），不然第一次執行會在使用者電腦上。原本整套的步驟沒動。
  - 代價（跟使用者講過）：只在使用者那台 4K、慢的電腦才出現、又不在「畫一次＋流暢度＋排版」裡的問題，少一道關卡。
  - **收 v0.95.0 這一次還是整套**：跑收更新的是使用者電腦上舊的 updater（v0.91.0），不認得輕量；下一次才生效。
- `core/panes.keep_folder`＋`files_panel.on_files`：掃完沒有檔案 → 記回這次開軟體以來上一個有檔案的資料夾（沒有就不動）；之後有檔案（邊量邊看）再記。
  `set_folder` 當下照舊先記（別的程式、測試讀 `st["folder"]` 不受影響）。已經停在 logs 的 PPMS 不會自己跳走，使用者選一次有檔案的資料夾之後才有效。
- `perfhist.always_slow`：最近 3 次速度基準都 > 平常 × 1.5 → `wait_pc_normal` 只等一個 step（30 秒）。v0.91.0 那次（195 ms）白等了 5 分鐘。
- **第一次推（7190201）雲端整個沒跑**：我改 `test.yml` 時把「舊電腦」那一步的 `- name:` 那行弄掉了，兩步的 `if`／`run` 疊在一起。本機 `yaml.safe_load` 不會抱怨重複的 key，
  GitHub 直接判這個 workflow 無效。第二個 commit 補回來，`tests/test_v0950.py` 加「workflow 沒有重複的 key」。
- **我在使用者收 v0.93.0 的途中（15:51 ~ 16:19）推了 v0.94.0**：推之前只看了 Yeep Hub 的活動紀錄（只列收完的），沒看 `busy`。v0.93.0 有正常發佈（main = abed1e6），
  但 Yeep Hub 那一筆記成「沒有發佈（沒有認出原因）」。**以後推 pending 前看 `get_state` 的 `busy`／`activity`，不是看活動紀錄。**
- **雲端第二輪（aa960f6）Windows、Linux 沒過，都是新加的輕量那一步**：排版檢查說最小視窗下「AFM：第 1 個子圖跑出圖外」（超出 4–6 px）。
  整套測試裡排版檢查前面有 `_gui_afm`（AFM 頁載入過檔案）；輕量少了它，AFM 頁停在剛開範例資料的樣子。第三個 commit：輕量也先跑 `_gui_afm` 再排版（和整套同一個狀態）。
  **待查（還沒修）**：AFM 頁剛開範例資料、視窗縮到最小時，子圖真的超出圖 4–6 px——這是整套測試從來沒看過的狀態，使用者實際會遇到。
  幸好有加雲端這一步：不然第一次輕量收更新會在使用者電腦上因為這個沒過。
- 測試：`tests/test_v0950.py`（輕量只在雲端通過之後、publish 自己不會開、bat 還是 ASCII、keep_folder、always_slow）。

## v0.94.0（2026-12-23，「Magic Tool 功能整理」對話）— 很高的視窗文字結果預設高一點｜狀態：已推 pending

- **實際看到的**（15:45 用 Yeep Hub `open_app` 把縮在工作列的視窗叫出來，AI 連線截圖）：視窗 **3862×2110**（4K、100% 縮放）。Etching「線寬比較」：
  文字結果區只有約 70 px 高（兩行＋橫向捲軸）；參數區這個分析放得下、▶ 繪圖那一列看得到；待收提示列（v0.93.0、可以收）有出來；
  v0.83 的「畫不出圖的原因寫在圖上」、v0.85 的清單「⚠ 原因」、v0.90 的警告換行都有出來。
  剛叫出來的前兩張截圖有殘影（同一行字出現兩次），第三張（5 秒後）正常 → 是截圖截在重排途中，不是畫面真的重疊。
- `core/panes.py`（新，不碰 tkinter）：`tall_pane(avail, base, frac=0.13, cap=2.5)`。`gui/figure_panel.py`：`FigurePanel._auto_txt_h`，
  vpaned 第一次有高度（≥ 400 px）時算一次：比預設 120 px 多才 `set_sash`，並記在 `_txt_h`（圖區收起來再打開時沿用）。只做一次，之後照使用者拖的。
  1500×900（自我測試、排版檢查的大小）算出來就是 120，不動。使用者的螢幕大約 1500 高 → 195 px。
- 測試：`tests/test_v0940.py`；GUI 檢查在 v0.91 那段後面（假的高度 1600 → 動一次、第二次不動；640 → 不動）。
- **沒做 / 沒看到**：`switch_page("PPMS")` 等使用者按同意逾時（AI 連線是「每次先問我」），所以參數多的分析（PPMS）的參數區、樣品頁示意圖這次沒看到，沒有改。
  建 AFM 頁停 1.1 秒：stall.log 的那一行（Treeview）只是取樣剛好落在那裡，整頁 832 ms 是很多元件加起來的，延後一個表格省不了多少，沒做。
- 等使用者回答的兩個決定（問過兩次，使用者把清單貼回來但那兩條還寫著「等你決定」，我沒有當成同意）：收更新變輕；沒有可讀檔案的資料夾要不要記住。

## v0.93.0（2026-12-23，「Magic Tool 功能整理」對話）— 更新說明清掉已經收過的項目｜狀態：已推 pending

- `release.json`：v0.92.0 的 notes 是在 v0.91.0 還沒收成功時寫的，把 v0.82 ~ v0.91 的項目也帶著；v0.91.0 在 12/23 15:00 發佈了，所以只留 v0.92.0 自己的。程式沒有改。
- **v0.91.0 收成功（15:00，27 分 36 秒，16 項全過）讀到的數字**（`get_diagnostics`）：
  - 速度基準 195 ms（平常 110）、電源「高效能」、插著電、**開機 3.0 天** → 使用者沒有重開機就收過了；「重開機就恢復」這個推論**還沒驗證**。
  - 切換中位數 156、最慢 207 ms（門檻照比例 225）；蝕刻動畫最長一格 16 ms（12:01 是 222）；單張圖最久 169 ms（歷史 79 ~ 231，雜訊很大，不當成變慢）。
  - v0.91.0 實際開軟體（15:23）：預建從 3.5 s 到 14.9 s，每頁中間有空檔了；PPMS 917、SQUID 696、Raman 907、Samples 502、**Flake 2141**、AFM 832 ms。
    SQUID 建好後有一段「Tk 自己忙 1900 ms」（以前被計時器插隊、延到後面才做的排版，現在當場做）；stall.log 還是記到一次停住 1.1 秒（建 AFM 頁）。
  - v0.83 的「畫不出圖時把原因寫在圖上」在真的資料上有出來（Etching 線寬比較）。
- 沒做、等使用者：(1) 文字結果區 / 參數區高度、樣品頁示意圖——15:23 視窗縮在工作列，截不到整個視窗；(2) 收更新變輕、「沒有可讀的檔的資料夾要不要記住」要使用者決定；
  (3) Flake 頁 2 秒：`FlakePage` 321 個方法 5891 行，`_build_center` 258 行、右欄和五個面板都是一開始就建。拆檔本身不會變快，要變快得改成「面板用到才建」，
  但 `_gui_flake_buttons` 等測試假設元件一開始就在，雲端沒有 Tk 只能靠 CI 來回，留成獨立的一版做。

## v0.92.0（2026-12-23，「Magic Tool 功能整理」對話）— 收更新一開始就記電腦狀況、診斷給開頭和重點行｜狀態：已推 pending

- 起因：查 v0.90.0 收更新（13:41）時少兩樣東西：(1) 失敗在量流暢度之前，速度基準、開機多久都沒寫；(2) `get_diagnostics` 的 `selftest_fail` 只給最後 40 行，
  錯誤訊息的開頭和「前半段的呼叫鏈」被切掉，`receive.log` 也只有最後 60 行。動手前查過：這兩樣原本都沒有。
- `selftest.py`：`pc_now_line(bench, power)`；`run_gui` 的 `go()` 開好視窗後（只在使用者電腦：`_PERF_BASE["dir"]` 有值、不是 GitHub Actions）印一行。
  這時頁面還在背景預建，速度基準會偏慢一點（那一行有寫）；量不到、`_upd` 丟 TkStuck 都吞掉，不會讓測試失敗。量完流暢度後原本那一行照舊。
- `ai/devinfo.py`：`_head_tail`（前 30 行＋後 40 行，上限 9000 字）、`_marks`＋`RECEIVE_MARKS`（receive.log 最後 600 行裡含 ✗／TkStuck／速度基準／這台電腦現在／開機／先看這個 的行，最多 40 行）→ `diagnostics()["receive_marks"]`。都還是經過 `redact`。
- 測試：`tests/test_v0920.py`。沒有改任何頁面、沒有新按鈕。
- 沒做（查過，需要先問使用者或太重）：「資料夾裡沒有可讀的檔就不要記住它」——記住哪個資料夾是使用者自己選的，改了可能反而讓人找不到；Flake 頁預建拆小段（Flake 頁建構集中在 `flake_page.py`，要先拆檔）。

## v0.91.0（2026-12-23，「Magic Tool 功能整理」對話）— 預建頁面中間真的留空檔（修 v0.90.0 收更新的 TkStuck）｜狀態：已推 pending

- **起因**：v0.90.0 收更新（12/23 13:41）沒過：「軟體視窗」TkStuck「8 秒內處理了 151 個事件，再看 1.5 秒又處理了 1」。
  8 秒只有 151 個事件 = 每個事件都很久；再看 1.5 秒只有 1 個 = 其實已經停了，不是來回跳。後半段的呼叫鏈是
  `flake_modes.build_toolbar → ToolBar.build → redraw`（Flake 頁**正在被建**）和 `ToolBar._fit → set_short`，當時頁面 PPMS、狀態列「準備好了」
  → 是 `run_gui` 一開始 `pump(所有頁面都建好)` 的那一次 `_upd`。
- **原因（推論，沒辦法在雲端重現：雲端沒有 4K、也沒這麼慢）**：`App._prebuild` 建完一頁就 `after(PREBUILD_STEP_MS=200)` 排下一頁。
  使用者電腦這兩天變慢（速度基準 110 → 209 ms），Tk 排版一頁就超過 200 ms（開機紀錄：AFM 建好後「Tk 自己忙 364 ms、321 ms」），
  計時器在排版做完前就到了，而 Tcl 先做計時器才做空檔工作 → 六頁連著建、佇列從來沒空過，一次 `_drain` 就超過 8 秒。
  真的在用的時候也是同一件事：開軟體後 3.3 s → 10.6 s 幾乎沒空檔（stall.log 12:35「停住 1.3 秒」）。
- **改法**：`gui/app.py` 新的 `App._prebuild_next()`：`after_idle` →（排版、重畫做完）→ `after(PREBUILD_STEP_MS)` → `_prebuild`。
  `_prebuild` 建完一頁改叫它。`UPD_LIMIT`（8 秒）和其他門檻**沒有動**。
- `selftest.py`：一開始那次 pump 的 TkStuck 會加上「開軟體後在背景建其他頁面的時候（建好 n / N 頁：…）」——下次再沒過就知道推論對不對。
  GUI 檢查（v0.83 那段後面）：`_prebuild_next` 要先等空檔工作、再過一段時間才叫 `_prebuild`。pytest：`tests/test_v0910.py`（不開視窗，用假的 root）。
- **還不確定的**：使用者收之前有沒有重新開機、這次的速度基準是多少（失敗在量流暢度之前，perf 紀錄沒有這一筆；完整的 receive.log 我讀不到，
  `get_diagnostics` 只給最後一段）。如果 v0.91.0 還是在同一個地方沒過，新的訊息會寫建到第幾頁，再從那裡查。

## v0.90.0（2026-12-23，「Magic Tool 功能整理」對話）— 警告自動換行、收更新摘要第一行先講電腦慢｜狀態：已推 pending

- `gui/figure_panel.py`：文字結果的 `warn`／`error` tag 加 `wrap="word"`（Text 整體還是 `wrap="none"`，表格那些行不換）。實際操作時看到 Etching「線寬比較」的警告一行很長要橫向捲。
- `selftest.py`：`perf()` 記 `stats["pc_ratio"]`／`["pc_usual"]`（速度基準 ÷ 不忙時的）；`_perf_hint` 有項目沒過而且比 ≥ `PC_SLOW` 時，最前面插一行「先看這個：電腦這次比平常慢…」。
  都過了、或電腦不慢時輸出和以前一樣（`tests/test_v0540.py` 原本的斷言沒動，只加了三行）。門檻沒動。
- 動手前都先查過程式：文字區本來沒有任何換行設定；摘要本來不會講電腦快慢（只有中間的明細會）。

## v0.89.0（2026-12-23，「Magic Tool 功能整理」對話）— 收更新報告寫開機多久了｜狀態：已推 pending

- v0.87.0 收更新（12:01）沒過：蝕刻動畫最長一格 222 ms（門檻 100）。**我一開始跟使用者說錯了**：說「只有一格被打斷、建議改成重播一次」，
  使用者同意後才發現 `measure_anim` 從 v0.63 就會自動重量一次、取兩次裡比較小的（`stats["anim_redo"]`）——這次是**兩次都超過**。所以沒有東西要改。
- 那次的其他數字：速度基準 209 ms（不忙時 110）、別的程式只佔 0.3 顆 CPU、電源「高效能」插著電、整套 20 分 22 秒；最慢那格裡 `time.sleep(0.002)` 花了 42 ms、
  Tk `dooneevent` 147 ms（動畫自己的 `redraw` 才 29 ms）。anim_max 歷史：12–45 → 96（12-23 02:05）→ 222。12:35 開軟體時 Flake 頁要 2024 ms（昨天 1507）。
  結論：這台電腦從 12-22 下午起整體變慢、而且越來越慢，不是 CPU 被佔、不是電源設定、不是程式（AFM 元件數沒變、動畫程式沒動）。**懷疑很久沒重開機**，但沒有證據。
- 這版只加證據：`selftest.uptime_text()`（`GetTickCount64`）接到 `power_info()`，報告多一句「開機 N 天了」。
- 測試：`tests/test_v0850.py::test_uptime_text`。

## v0.88.0（2026-12-23，「Magic Tool 功能整理」對話）— 收更新量流暢度前先確認電腦沒有比平常慢很多｜狀態：已推 pending

- 起因：使用者要我用「想收購的團隊」的角度評估，再「一步一步做到好」。評估裡最拖累開發的一項：最近 8 次收更新 6 次沒發佈，多半是電腦當下太慢
  （速度基準 110 → 165 → 225 ms），報告卻只寫「測試沒過」。這版只做這一件事，其他的一步一步來。
- `selftest.wait_pc_normal(measure, usual, log, …)`：量切換之前（`wait_cpu_quiet` 之後）先 `speed_bench`；> `PC_SLOW`（1.5）× `perfhist.usual_bench`
  → 每 30 秒再量、最多 5 分鐘（等的時候用 `pump`，畫面不會死掉）；`stats["pc_slow"]` = 還是慢的倍數。沒過時的訊息加「重新開機後再收一次」。
  只在使用者電腦的發佈前檢查生效（`_PERF_BASE["dir"]` 有設、不是雲端）。**門檻（150、最多 ×1.5）沒動。**
- `CPU_QUIET` 1.2 → 0.6。
- 接下來（照評估的順序，還沒做）：收更新變輕（完整測試留雲端，電腦上只跑流暢度＋排版；要使用者明確同意才能少跑）、
  不穩的測試修掉、拆 selftest.py／flake_page.py、架構圖、功能清單標「有沒有在真實資料上跑過」、首頁改成以樣品為中心。
- 測試：`tests/test_v0810.py::test_wait_pc_normal`。

## v0.87.0（2026-12-23，「Magic Tool 功能整理」對話）— Flake 分頁不算選取、RRR 進摘要、沒選檔清掉舊結果、範例資料自動選檔｜狀態：已推 pending

- 使用者看了實際操作的回報後選：**乙（「Flake 定位」是開視窗的按鈕，不算選取）**，並要我做文字結果／參數區太矮、舊結果、範例資料、樣品示意圖那幾項。
- **Flake 分頁（Windows／Linux，Flake 在自己的視窗時）**：`App._nav_follow_main()`：`switch()` 切到 full 頁之後、再按一次 Flake、分頁列重建之後，
  `segment` 都選回 `main_page.key`（`notify=False`）。**`self.current` 還是 Flake 頁**（很多程式和測試靠這個：快捷鍵、`page_of_event`、AI 連線），只改看起來的樣子。
  `App.guide_page()`：current 是 Flake 而且焦點在主視窗 → 回 `main_page`；`guidebar.py` 三處 `self.app.current` 改用它；root `<FocusIn>` 時重刷提示列。
  沒有焦點（自我測試）時照舊回 current，所以 Flake 的步驟提示在 Flake 視窗有焦點時還是會顯示在主視窗的提示列。Mac 不變。
- `qd.tc_card(rows, method, rrr=False)`：`rrr=True`（只有 PPMS R–T）多一格 RRR，最多還是 4 格。
- `Page._clear_old_result()`：`plot()` 發現沒有選資料時清 `right.set_text("")`、`set_card([])`、`self.last = None`。
- `App.open_demo`：`DEMO_FIRST`（每頁預設選哪個範例檔）傳給 `set_folder(select=...)`。
- **沒做、原因**
  - 文字結果區（`figure_panel` 的 `vp.add_pane(txtf, size=px(120))`）和參數區（`page.py` `add_pane(bottom, size=px(330))`）太矮：兩個都是可以拖的分隔線，
    預設是固定像素。要改成照視窗高度給預設，得確認拖過的位置有沒有存、收更新的排版檢查（1500×900）不會被切；沒辦法在本機看畫面，等使用者收了 v0.87.0 我用 AI 連線看著調。
  - 樣品頁示意圖兩張疊起來比視窗高、步驟表「內容」欄空白：同上，要看著調；「內容」欄要先查它本來該放什麼。
- 測試：`tests/test_v0870.py`；selftest 狀態列那段加 Flake 分頁、`_clear_old_result`。
- 雲端第一輪（0d8a7ce）6 台沒過：`_gui_v0190`「要切到 Raman 頁」。Flake 視窗裡「疊 Raman mapping」之後程式用 `segment.select("Raman")` 跳頁，
  但分頁已經亮在 Raman（主視窗底下那頁），`Segmented.select` 遇到「已經選著」就直接 return，`current` 還停在 Flake。
  修：`Segmented.select` 遇到已經選著的，呼叫 `self.reselect(key)`（有設的話）；`App._nav_reselect`：目前頁不是它就 `switch(key)`。使用者按亮著的分頁也一樣會切回主視窗那頁。

## v0.86.0（2026-12-23，「Magic Tool 功能整理」對話）— 實際操作七頁找到的兩個錯：Raman 背景扣除矛盾的訊息、狀態列出現別頁的「完成」｜狀態：已推 pending

- 使用者把 AI 連線改成「可以修改（不用問）」。用 Magic Tool v0.81.0（v0.85.0 還沒收成功）實際走：樣品（真實樣品 205，只看）、PPMS、AFM、Raman、Etching（`open_demo_data`）＋截圖。
- **修了**
  - `raman/background.py`：最後一行「低於 0 的點很多：背景太高…」是無條件 append 的 → `neg_max > NEG_MANY`（5%）才寫。
  - `gui/page.py` `_say_done`：畫完圖的「完成」訊息，這一頁不是 `app.current` 就只記到 `_page_status[key]`＋歷史（v0.83 只擋了預建時的訊息，背景畫圖的沒擋）。
- **看到、還沒改（要使用者決定或要看畫面調）**
  - **Flake 在自己的視窗，但主視窗的分頁還是亮「Flake 定位」、提示列也是 Flake 的步驟，底下卻是上一頁（Raman）的內容**（`switch()`：full 頁只 `_show_flake_win()`，
    `current`／`segment`／`_refresh_guide` 都換成 Flake，主視窗的三欄不動）。回到主視窗時看起來像「選了 Flake 卻顯示 Raman」。
    可能的做法：主視窗拿回焦點時把分頁亮回 `main_page`（自我測試很多地方假設切到 Flake 後 `current` 是 Flake，要小心）；或 Flake 分頁做成「開視窗」的按鈕樣式、不算選取。
  - 文字結果區在 4K 上只有約 3 行高，最重要的數字要捲才看得到（PPMS Tc、Raman 峰值都是）；參數區也很矮（Raman 只看得到 5–6 列，其他要捲），中欄大部分給了檔案清單。
  - 換資料夾後還沒選檔時，右邊還留著上一個資料夾的結果文字（Raman 顯示舊檔名的結果）。
  - 開範例資料後每一頁都沒有選任何檔，圖是空的（第一次用的人要自己再點一個檔）。可以自動選第一個。
  - PPMS 的資料夾預設停在 `…\MagicTool\logs`（不是資料）。
  - 樣品頁示意圖：兩張圖疊起來比視窗高，俯視圖要捲才看得到；「內容」欄是空的。
  - AI 連線：`switch_page("Flake")` 之後 `screenshot` 拍到的還是主視窗（Flake 視窗拍不到）；樣品、Flake 兩頁只有截圖沒有狀態。
- `open_demo_data` 會把 PPMS／SQUID／Raman／AFM 的資料夾換成 demo、Etching 換成「範例資料（唯讀）」（真的 CSV 沒動；樣品頁沒動）。已告訴使用者怎麼切回去。
- 測試：`tests/test_v0860.py`；selftest 狀態列那段加 `_say_done`。
- **v0.85.0 收更新 02:46 那次的 TkStuck 是 v0.83 的預建等待造成的（我的錯）**：收更新先重跑上次沒過的項目（quick_rerun，只跑流暢度那幾項，18 秒），
  測試一直送假的輸入事件 → `_input_seen` 是 True、`_last_input` 一直很新 → `_prebuild` 每秒往後延，AFM／Flake 拖到測試在等畫面停下來時才建
  （receive.log 的呼叫鏈：`afm_page.py:129 ← app.py:1275 page ← app.py:1388 _prebuild`；Flake 視窗的 ribbon WrapRow 也在重排）。
  完整跑的時候剛好沒撞到，所以雲端和 02:05 那次沒出現。修：只有 `self.prompts`（真的使用者在用，自我測試是 False）才等。
- 02:05 那次是另一回事：流暢度 230 > 225，速度基準 225 ms（平常 110），電腦本身慢一倍。

## v0.85.0（2026-12-23，「Magic Tool 功能整理」對話）— 分析清單標出畫不出來的功能、寬螢幕預設欄寬、收更新報告印電源計畫｜狀態：已推 pending

- 使用者貼回清單 6 項。其中 3 項要使用者先動（收 v0.84.0 後開一次；AI 連線改「可以操作」才能走其他六頁；拿真實樣品走一遍），這版做另外 3 項：
- **分析清單標出不能跑的**：`Analysis` 沒有「需要什麼資料」的欄位，34 個分析一個一個補條件容易寫錯，所以做成「跑過才知道」：
  `Page._mark_blocked(a, why, items)`（畫完後 `fig.axes` 是空的 → 記 `blank_reason`；畫得出來 → 拿掉；`_data_sig(items)` 變了 → 全部清掉），
  `FeatureList.set_blocked({名稱: 原因})`：名稱 `T.FAINT`、說明行換成「⚠ 原因」（`T.WARNING`）、滑鼠提示前面加原因。出錯（exception）的不標。
  限制：沒點過的功能不會事先標。要做到事先標，得在 `@analysis` 加條件（例如 `needs=("線寬", 3)`），之後再說。
- **寬螢幕**：`app.wide_sashes(total, left, mid)`（三欄總寬 > `px(2200)` → 左、中欄等比例放大，最多 1.6 倍）、`sash_untouched`（關掉時一定會存 sash，
  所以「存的 ≈ 預設 290／470」才當成沒拖過，容許 28 px）。`_restore_sash` 沒拖過才套。**沒有實際在 4K 上看過**，使用者收完看一下比例。
- **電源**：`selftest.power_info()`（`powercfg /getactivescheme` 括號裡的名稱、`GetSystemPowerStatus` 的 AC／省電）印在流暢度報告。只是線索，不影響門檻。
- 測試：selftest 狀態列那段加（清單重畫出「⚠」、清掉、換資料清空、wide_sashes、sash_untouched）；`tests/test_v0850.py`。
- **雲端 Windows（Python 3.12）卡住的原因找到了**（v0.83.0 第一輪、v0.85.0 第一輪 8aaa686 各一次；v0.84.0 加的卡住紀錄印出堆疊）：
  `_gui_v0290_samples` → `samples_page._vis_resize` ← 示意圖捲動區塊的 `<Configure>`。圖的高度跟寬度成正比 → 出現捲軸 → 變窄 → 圖變矮 → 捲軸消失 → 變寬 → …，
  每一輪都 `_vis_draw`（matplotlib 重畫，取樣 1477 次都在 backend_agg）。不是 v0.83 的改動造成的（那段沒動），是本來就有、看寬度剛好卡在邊界才發生；
  使用者的電腦也可能遇到（樣品頁示意圖一直閃、很卡）。修：`_vis_resize` 同樣兩個寬度 2 秒內來回 `VIS_FLIPS`（3）次就鎖在窄的，來了別的寬度才解開。selftest 有測。
- 雲端 Mac `_gui_startup_trace` 的「很多個小回呼」又沒過一次（b84efe3；v0.77、v0.81 也各一次，都和改動無關）：測試靠 25 個 `after(5)` 擠在一起讓心跳晚到，
  Mac 不在最前面時系統把計時器隔開排，怎麼重排都擠不出來。改成：排兩次還是沒有 → 直接把 25 個小回呼和「心跳晚 0.5 秒」塞進 `tr.small`／`tr._expect` 再叫 `_beat()`，
  驗判斷本身（要算成「很多個小回呼」、不能算成「Tk 自己忙」）。以後這一項不用再重跑。

## v0.84.0（2026-12-23，「Magic Tool 功能整理」對話）— 雲端 Windows 卡住時印出卡在哪；頁面和功能沒改｜狀態：已推 pending

- v0.83.0 雲端第一輪 Windows（Python 3.12）在 GUI 自我測試約 1.6 分鐘處卡住 152 秒（「主程式沒有回來等畫面」），沒有任何堆疊；只重跑那一台就過。
  `selftest._py_sampler`（60 秒沒心跳就取樣主執行緒 10 秒）以前只在雲端 Mac 開 → 雲端 Windows 也開；取樣印完再 `faulthandler.dump_traceback(all_threads=True)`。
  下次再卡：看 log 的「卡住時主執行緒在跑的 Python」和「每個執行緒的呼叫堆疊」。如果兩個都沒印出來 = 主執行緒卡在一個不放 GIL 的呼叫裡。
- **更正 v0.83.0 worklog「看到但還沒做」那幾項**（對過程式碼，不是 bug，不用做）：
  - 「沒有圖時圖上方三列控制項還在」：那是「◐ 圖標題與樣式」，平常收著，截圖裡是使用者自己打開的（`sync_style_open`）。
  - 「4K 中欄太窄、表格被切」：三欄是 PanedWindow，分隔線可以拖、位置會記（`state["sash"]`）；表格本來就能橫向捲。可以做的只有「很寬的螢幕預設比例」。
  - 「紀錄上方那排按鈕太淡」：截圖裡沒有選紀錄，按鈕是停用的樣子（推測，沒有實際點過）。
  - 提示列「都做過了」自動收起：要嘛每次切頁版面高度都變（會拖慢切換、畫面跳），要嘛得先建好每一頁才知道是不是全部做過；右邊本來就有 ✕ 可以收。先不做。
- 還是值得做、但要看得到畫面才做：分析清單標出「目前的資料能不能跑」；其他六頁實際走一遍（使用者把 AI 連線改成不用每次問，或人在電腦前）。

## v0.83.0（2026-12-22，「Magic Tool 功能整理」對話）— 開軟體不頓（操作中不預建頁面、背景頁面不畫圖）、畫不出圖寫原因、說明視窗目錄捲軸來回切、狀態列串頁｜狀態：已推 pending

- 起因：使用者要我「以使用者的角度實際操作」。從 Yeep Hub 開 Magic Tool v0.81.0，用 AI 連線看（只看到 Etching 一頁：連線是「每次先問我」，
  切頁的詢問沒人按）＋ `get_diagnostics`。看到的：22:56 開啟後停住 2.1 秒（stall.log；startup.log：建好 Flake 頁 1507 ms、AFM 619 ms、Tk 自己忙 913 ms）；
  app.log 每次開啟都自動跑 Etching／SQUID／Raman 三頁的分析，還有 matplotlib「axes sizes collapsed to zero」；Etching 頁還原「線寬比較」但唯一一筆沒填線寬 → 圖一片空白；
  狀態列在 Etching 頁顯示 AFM 的「已還原上次在這個檔案上的線和框」；v0.82.0 收更新 TkStuck 在 HelpCard（900×640，toc 的 WrapRow pack_forget／pack ×47、toc_sf Map／Unmap ×47）。
- `gui/app.py`：`_prebuild` 建每一頁之前看使用者是不是正在操作（`_input_seen` 且距上次輸入 < `PREBUILD_IDLE_S` 1.5 秒；`PREBUILD_HEAVY`（Flake、AFM）4 秒）→ 1 秒後再看。
  沒有任何輸入（自我測試、開了沒碰）照以前馬上建。建的時候 `self._prebuilding = key`：
  `status()` 這時非錯誤的訊息只記到 `_page_status[key]` 和歷史，不改畫面；`Page.schedule_plot` 這時只記 `_plot_pending`，
  `Page.on_show`（切過去）或 `_warm_pages` 暖身完那一頁時才畫（暖身完版面有大小了，不會再有 collapsed to zero）。直接呼叫 `plot()`（AI 連線、整批、測試）不受影響。
- `gui/page.py`：`blank_reason(text, warnings)`＋`Page._blank_reason(res)`：`fig.axes` 是空的就把原因 `fig.text` 寫在圖上（不加元件）。
- `gui/help_cards.py` `_fit_toc`：視窗大小沒變卻切了 `TOC_FLIPS`（4）次捲軸 → 固定顯示，視窗真的改大小才重新算。
  **雲端重現不了這個**（要使用者電腦的字型寬度剛好卡在邊界），等收更新驗證；還是卡的話看 receive.log 的「一直在改版面的地方」。
- 測試：selftest 狀態列那段加（狀態列串頁、延後畫圖、預建不出錯、blank_reason）；`tests/test_v0830.py`。
- 這次看到但還沒做（要看畫面慢慢調，下一版）：4K 寬螢幕中欄太窄、紀錄表格被切；沒有圖時圖上方三列控制項還在；紀錄上方那排按鈕太淡；
  提示列「都做過了」還佔一列、新版本橫幅文字被截斷；分析清單沒標出「目前的資料能不能跑」。其他六頁還沒實際看（要使用者把 AI 連線改成不用每次問，或人在電腦前）。
- 使用者電腦的流暢度歷史（perf_history）：12-21 最慢 91 ms，12-22 三次 164／161／170（19:11 沒有別人在收也一樣，bench 164.7）；12-18 也有 173／156。
  這台電腦不同天差 1.5–2 倍，原因不明（電源模式？背景程式？），不是只有和 Tallomi 同時收。

## v0.82.0（2026-12-22，Yeep Hub 對話）— 測試防護（yeep-core 1.13.0 testguard）；頁面和功能都沒改｜狀態：已推 pending

- 使用者貼回 Yeep Hub 的清單「測試防護搬進 yeep-core，LowTempAnalysis、Magic Tool 接上；各 repo 的 CLAUDE.md 加開工前先叫 `get_pending_summary`」，19:12 說都收完了（v0.81.0 已發佈）才動。
- `magic/yeep_core/` 重新複製到 yeep-core 1.13.0（整包）：多 `testguard.py`、`telegram.py`（1.11.0 起就在 yeep-core，Magic Tool 沒有用到）；其他檔內容和 1.10.0 那次一樣（比對過，只有版本號和 README）。
- `tests/conftest.py`：`testguard.guard_receivemark(receivemark)`；自己給的 `--basetemp` 放進 `YEEP_TEST_ROOTS`。現有的 pytest 都沒碰到真的資料夾（811 過）。
- `tests/test_testguard.py`（新，依功能命名）：防護有開、暫存裡照常。`tests/test_v0400.py` 的「不用彩色 emoji」跳過 `magic/yeep_core/telegram.py`（複製來的、不是這裡的介面）。
- CLAUDE.md／AGENTS.md：開工前先叫 `get_pending_summary`；pytest 不能碰真的收更新紀錄。`docs/core-modules.md` 加一列。
- 同一版再加（20:00 使用者貼回清單第 2、3 條；v0.82.0 還沒收）：yeep-core 1.14.0 `guard_shared_data`（共用資料也只能在暫存裡；現有的 pytest 本來就都指到 `tmp_path`，814 過）；
  `docs/shared-code.md` 補 `telegram.py`、`testguard.py` 兩列和 12-21、12-22 的紀錄，和 LowTempAnalysis 那份對齊（Magic Tool 自己多的「閘極與幾何」那兩處照舊只在這邊）。
- **沒改**：`magic/selftest.py`、任何頁面。自我測試不套防護（`other_receives()` 要看真的）。

## v0.81.0（2026-12-22，「Magic Tool 功能整理」對話）— 量流暢度前等電腦安靜（看 CPU，不看是哪個軟體）、開機紀錄寫明是幾天前的｜狀態：已推 pending

- 起因：v0.79.0 收更新時 Tallomi 也在收，`other_receives()`（看 D:\ 底下各資料夾的 `.git/yeep-receive.json`）沒有抓到。
  這個對話讀不到 Tallomi 的 repo 和使用者電腦上的資料夾，**沒辦法確認 Tallomi 的收更新有沒有寫 receivemark**（要在 Tallomi 的對話查；
  從資料夾名稱看 D:\ 有 pennyworth、tallomi-pretest、tallomi-site，開發用的 git 資料夾是哪一個也要確認）。
  所以這邊不靠對方配合，直接看 CPU：
- `selftest.py`：`cpu_busy_cores(interval)`（Windows `GetSystemTimes`，量的時候自己在睡 → 只算別的程式；其他系統 None）、
  `wait_cpu_quiet(log, max_wait=240, limit=CPU_QUIET 1.2 顆, need=2)`：接在 `wait_other_receives` 後面、量切換之前；`stats["cpu_busy"]` 印在報告。
  1.2 顆是估的（平常背景 0.3–0.8 顆＋另一個測試約 1 顆）；報告有印實際數字，之後照使用者電腦的數字調。等太久照樣量，不擋。
- `gui/startup_trace.py`：`last_summary` 的紀錄 ≥ 2 天前就寫明（v0.78／v0.79 的報告一直印 12-10 v0.61.0 的 2142 ms，容易被當成現在的問題）；
  `StartupTrace.flush()` ＋ `App.close` 呼叫：開不到 20 秒就關也寫檔。**為什麼 12-10 之後都沒有新紀錄還不知道**：從程式看只有
  「20 秒內關掉」和「不是從啟動器（launcher）開的」兩種會沒紀錄；收完這版後使用者正常開一次再看報告有沒有新的。
- 查過、不做的：切頁時 `grid_remove` 三次合計才 15–17 ms（每次約 5 ms），不是主因（主因是新頁面的元件顯示，約 1.4–2 ms／個）。
- 沒做（要別的 repo 或要使用者決定）：Yeep Hub 收更新排隊（Yeep Hub repo）；fridge log／lock-in／dV/dI／n–D（資料在 LowTempAnalysis）；
  Flake 右欄只換數字（大改，另開一版）；自我測試只在 Flake 有改時跑完整的 Flake 按鈕測試（等於少測，要使用者明確同意）。
- 測試：`tests/test_v0810.py`。

## v0.80.0（2026-12-22，「Magic Tool 功能整理」對話）— 流暢度報告記速度基準（分得出電腦忙／程式變慢）、AFM 上限 90 → 76、切換門檻照速度基準換算（最多 1.5 倍）｜狀態：已推 pending

- 起因：v0.78.0 收更新（12-22 15:41，Yeep Hub 背景收）沒過：切到 AFM 164 ms（門檻 150）。但 v0.78.0 沒加元件（AFM 73 個），
  每一頁都慢（PPMS 139、Samples 137、SQUID 128；v0.77.0 那次最慢 91）、速度基準 160 ms、AFM 中欄 49 個 97 ms（約 2 ms／個；v0.70.0 是 65 個 92 ms）、
  整套跑了 17 分鐘（平常 9–10）。判斷是測試當下電腦在忙，但當時沒有上一次的速度基準可以比 → 這版把它記下來。**門檻沒有動。**
- `core/perfhist.py`：`FIELDS` 多 `bench`（`rep.perf["bench"]` 本來就有，只是沒存）；`_upgrade_header`（舊的 perf_history.csv 沒有這欄：append 前照新欄位重寫）；
  `busy(prev, cur)`（> `BUSY` 1.25 倍 → 倍數）；`compare` 最後多一行速度基準。
- `selftest.py` `_record_perf`：`busy` 時多印一句（關掉其他程式再收一次）；「還在門檻內，所以可以發佈」那句改掉（沒過時也印，會誤導）。
- `perf_budget.json`：AFM 90 → 76（報告建議 73；其他頁也是留 3 個左右）。
- 測試：`tests/test_receive.py::test_perf_history` 加一段。
- 注意：報告最下面「最近一次開軟體 2026-12-10 v0.61.0 … 卡住 2142 ms」是 **12-10 的舊紀錄**（startup.log 之後沒更新，使用者之後可能都從 Yeep Hub 開或沒開過），
  不能當成現在還會卡 2 秒的證據；要先確認為什麼 startup.log 沒有新的紀錄。
- **切換門檻照速度基準換算（使用者 12-22 16:54 選的）**：`perfhist.usual_bench`（這台電腦最近 5 次有量到的中位數）、
  `busy_factor(bench_now, base)` → 這次 ÷ 平常 > 1.25 才放寬，最多 `BUSY_CAP` 1.5；沒有紀錄／差不多／比較快 = 1.0（不會變嚴）。
  `selftest.py`：`_PERF_BASE["dir"]`（發佈前檢查開始時設成真正的設定資料夾；None、雲端、`MAGIC_PERF_FACTOR` ≠ 1 都不換算），只乘在 `lim_sw`
  （背景停頓 600、動畫 100 沒動；「比門檻 8 成慢就重量」那個 150 也沒動）。報告會印算式。CLAUDE.md／AGENTS.md／發佈與更新.md 第 5 點跟著寫。
  殘留的風險：如果有改動讓「所有元件」都變慢（例如全域 bind 很重），速度基準也會跟著變大、被當成電腦在忙，最多放過 1.5 倍；
  這種情況報告的「速度基準 上次 → 這次」會一直偏高，看到連續幾版都偏高要查。**上限和比例不要再放寬。**
- 上面那行「門檻沒有動」指的是第一個 commit（d7cbb17）；第二個 commit 起如上。
- 第三個 commit：v0.79.0 收更新（16:57）又沒過（AFM 161 ms、整套 21 分 32 秒）。Yeep Hub 動態：Tallomi v1.81.73 在 16:59 收完，**和這次同時在收**
  （違反「一次收一個軟體」；`other_receives()` 沒抓到，可能因為 Tallomi 的收更新程式沒寫 `.git/yeep-receive.json`，要查）。
  `perf_baseline.json` 記的使用者電腦速度基準是 110 ms（12-14），今天量到 160 → 電腦今天慢 45%，不是程式。
  `usual_bench` 改成「最近 5 次 + seed（perf_baseline 的 user_bench_ms）裡最小的」：沒過的那幾次也會記 bench，用中位數會被帶偏，之後永遠「差不多」。

## v0.79.0（2026-12-22，「Magic Tool 功能整理」對話）— 複製診斷、設定搬家（狀態列右鍵）、表格排序再接 4 個、快取上限｜狀態：已推 pending

- 使用者貼回第五批建議的「量測環境～效能」幾節說照這份做（要輕量）。逐項看過程式碼後：
- **做了**
  - `gui/status_history.py`：`diag_text(app)`、`open_menu`（狀態列 `<Button-3>`，app.py 綁）、`copy_diag`、`export_settings`／`import_settings`（都可以直接給路徑，自我測試用）。
    `tip_text` 多一行「右鍵：複製診斷、設定搬家」。選單不佔版面、不算按鈕（不用 TIPS）。
  - 新檔 `core/portable.py`：`scrub`（鍵名含 token／secret／password／script_url／service_account／gsheet_key，以及 samples.sheet → 空字串）、
    `merge`（匯入時這些鍵一律留這台電腦的）、`export`／`read`／`apply`（zip 裡要有 `magic_settings.json` 才收；只收白名單檔名；`flake_geo` 不帶）。
    匯入後 `app._skip_state_save = True`：`save_state` 不再寫 gui_state（不然關掉時會用舊的蓋回去）。`filehints.HINTS["settings_pack"]`。
  - `widgets.tree_tools`：欄位名稱改成現讀（`_head`，去掉 ▴▾），不再存 `_head_text`（AFM 量測紀錄會改「結果（nm）」）；只綁一次 Ctrl+C。
    接到 `records_panel.py`（蝕刻紀錄）、`afm_page.py` 的 `htree`、`journal_window.py`（tree headings：同一天裡面排）、`batch_dialog.py`（每次換欄位重設）。
  - `fab/results_index.py`：`_cache` 加 `MAX_CACHE = 4000`。其他快取查過都有上限（縮圖、`_MW_CACHE`、`_TEXT_CACHE`、`_TTF_CACHE`）；`card_tours._CACHE` 是固定內容。
- **沒做（理由，已告訴使用者）**
  - fridge log 對溫度、lock-in 檢查：BlueFors／lock-in 的資料是 LowTempAnalysis 在讀（qcodes），Magic Tool 只讀 PPMS／SQUID 的 .dat 和 Raman，沒有這種檔；該做在 LowTempAnalysis。
  - 結果表打字篩選：分析頁的結果表是文字（`figure_panel.text`），不是表格；整批總表才是 Treeview。要做得加輸入框，先不加元件。
  - 拖放開檔：Tk 內建沒有，要多裝 tkinterdnd2（或自己接 Windows 訊息，風險高）→ 不做。
  - PPT 母片：匯出 PPT 用的是 yeep-core 的 pptx，要先在 yeep-core 改。
  - 每週整理：研究日誌已經能照日期、樣品篩選再 ⧉ 複製；自動產生一頁留到之後。
  - 觸控板兩指縮放：Windows 精確式觸控板的兩指縮放就是送 Ctrl+滾輪，`zoom.py` 本來就接了，請使用者實際試。
- 測試：`tests/test_v0790.py`；selftest 狀態列那段（`_gui_` 「狀態列」之後）加複製診斷、匯出設定、表格排序／複製。

## v0.78.0（2026-12-22，「Magic Tool 功能整理」對話）— RRR、ZFC/FC 分岔溫度、表格排序／複製、上次閃退提示｜狀態：已推 pending

- 使用者 12-22 要了四批建議後說「都做」「要保持輕量化」。先對程式碼查過：第四批大部分已經有了
  （R–H 對稱化、SQUID 扣背景和 emu/g、Raman 石墨烯峰比／mapping／去尖峰、AFM 整平／粗糙度／重開還原線（`afm/history.py`）、
  蝕刻建議時間、分析範本、製程時間軸、`layout/fabrules.py` 的兩次曝光／間距／marker 規則、復原、crash.log…）。這一版只補真的缺的，而且**不加元件**：
- `core/transition.py`：`rrr(T, y, y_n)`（290–310 K 的中位數 / 正常態；沒量到室溫 = nan，不外插）、
  `bifurcation(...)`（ZFC、FC 內插到同一組溫度，從高溫往下第一次相差 > 3% 變化量；最高溫就不一樣 = nan）。
- `core/qd.py`：`tc_compute` 每段多 `res["rrr"]`；`tc_table(value_label="R")` 最後多一欄 RRR（加在最後，`iloc[0, 2]` 這類位置不變）；`tc_text(rrr=True)`。
  `ppms/rt_tc.py` 打開；`squid/mt_tc.py` 多 `irreversibility(rows)`、表格 `ZFC_FC`。
- `gui/widgets.py`：`tree_tools(tree, on_copy)`（heading 的 command 排序、Ctrl+C 複製成 Tab 分隔）、`tree_resort`（清單重填後照上次的欄位再排）、`tree_copy_text`。
  接到 `samples_page.py` 的 `self.tree`、`self.tl`，`flake_page.py` 的 `flake_tree`。選取都用 iid，排序不影響。
- `gui/launcher.py`：`last_crash(path)` 在寫這次的「啟動」之前看 crash.log 最後一段有沒有 Fatal Python error → `LAST_CRASH`；
  `app.py` `_tell_last_crash`（開啟 2.5 秒後狀態列說一次，不跳視窗）。
- 測試：`tests/test_v0780.py`。
- 雲端第一輪（8acacd5）沒過：狀態列那句寫「⚙ 設定 →「回報問題」」，沒有這個分頁（`_gui_help_refs` 擋下）；打包診斷在「連線與更新」，改掉。
- **沒做（理由）**：主視窗大小／位置記住（自我測試和流暢度是在預設視窗大小量的，要先讓測試不吃使用者存的大小）；
  深色跟著 Windows（外觀現在和 Yeep Hub 共用 prefs.json，要兩邊一起改）；其他三批建議（n–D 圖、磁場方向跟樣品座、MAR、fridge log、參數組、批次匯出…）還沒逐項對過程式碼，下一版接著做。

## v0.77.0（2026-12-21，「Magic Tool 功能整理」對話）— 修 v0.70.0 收更新沒過的流暢度（Etching → AFM 156 ms）｜狀態：已推 pending

- 使用者 12-21 貼回「Yeep Hub 與 Magic Tool 改善建議」那份清單：v0.71.0～v0.76.0 已經全部做完（沒做的只有 bat 搬到 scripts/、selftest.py／flake_page.py 拆檔，理由見 v0.75.0）。
  但 Yeep Hub 的收更新紀錄：v0.70.0（12-18 23:36）沒發佈，介面流暢度 ✗「切到 AFM（從 Etching）156 ms（門檻 150）；中 92 ms / 65 個元件」，
  v0.71.0 之後沒有人處理，pending 上的 v0.76.0 收下來大概也會卡在這裡。門檻不放寬，照既有做法讓 AFM 中欄變輕。
- `afm_page.py`：Line profile 的「線寬（取平均）」「平行線 N 條，間距 µm」和間距說明搬進收起來的 `self.lineadv`（改在 wr 之前建），
  按鈕改名 `LINEADV`「▸ 線寬、座標、台階判斷」，`lineadv_summary` 多寫「線寬 5 px；平行線 3 條」；
  ↔ 水平 / ↕ 垂直 / ⇤ 延長到邊從 WrapRow 換成 `canvas_bars.ButtonFlow`（`self.snap_row`）。中欄少 14 個元件（收起來時）。
  `reveal_for`：要指 lineadv 裡的東西（導覽「線寬、台階判斷」「平行線」的 @width_spin / @nlines_spin、功能搜尋）先切到 Line profile、打開那一段。
- guide TIPS / NEW（0.64.0 那筆和 0.77.0）、card_tours 的字跟著改。perf_budget 的 AFM 上限 90 沒動（本機沒有 Tk 量不到實際數字，下次雲端量到再降）。
- 測試：selftest AFM 那段多「收起來時線寬沒畫、摘要寫線寬、reveal_for(nlines_spin) 會打開」。pytest 738 過。
- 雲端第一輪（2ea3650）只有 Mac 沒過：`_gui_startup_trace` 的 25 個 small_one 沒被記成「很多個小回呼」（tr.gaps 空的；當時軟體不在最前面）。
  和這版的改動無關（v0.71～v0.76 Mac 都過）；改成沒抓到就再排一次 25 個（最多兩次），判斷本身沒放寬。

## v0.76.0（2026-12-18，「Yeep Hub 與 Magic Tool 改善建議」對話）— 修好 v0.74.0、v0.75.0 的雲端測試｜狀態：已推 pending

- v0.75.0 雲端 Linux 沒過：`tools/check_version.py` 要 `guide.py` 的 NEW 最上面 = release.json 的版本，v0.75.0 忘了加。
  這一版 NEW 加 0.76.0 一筆（內容是 v0.75.0 的「Yeep Hub 的 AI 連線也看得到 Magic Tool」，v0.75.0 那筆沒加過，直接放這一版）。
  以後每一版推之前都先跑 `python tools/check_version.py`（prepush 不會擋這個）。
- v0.74.0 雲端 Mac 沒過：自我測試真的去 GitHub 看 pending，讀到「有新版本待發佈：v0.74.0（雲端測試沒有通過…）」，
  多出來的提示列把 PPMS 的圖擠到 212 px，「Bridge 1 Resistance」的 y 軸標籤被切掉（版面檢查擋下）。
  `magic/selftest.py` 兩個建 `App` 的地方把 `app.check_pending` 換成什麼都不做；提示列本身另外有測試，不用真的讀 GitHub。
- 檔案：`magic/gui/guide.py`（NEW）、`magic/selftest.py`、`release.json`。

## v0.75.0（2026-12-18，「Yeep Hub 與 Magic Tool 改善建議」對話）— Yeep Hub 的 AI 連線也轉 Magic Tool；繪圖區用到才載入｜狀態：已推 pending（2870d1f）；雲端 Linux 沒過（guide.py NEW 沒加 0.75.0），v0.76.0 修好

- 改善建議 Doc「整合：AI 連線加 Magic Tool」（Yeep Hub v0.24.0 那邊同時做）。
- `magic/ai/link.py` `Server(..., list_tools=)`：要求是 `{"token", "op": "list"}` 時回工具清單（MCP 格式；不算一次呼叫）；
  要求多帶 `"content": true` 時 result 直接換成 MCP 的 content（`mcp.to_content`，文字＋截圖）。token、只接 127.0.0.1 都和原本一樣。
- `magic/gui/ai_link.py` `list_tools`：現在的權限能用的工具（`spec.mcp_tools` ＋ `spec.allowed`）；Yeep Hub 那邊只留 `readOnlyHint` 的，
  呼叫時 Magic Tool 照樣用 `handle` 檢查權限、記紀錄。連線資訊檔還是 `ai_link.json`（Yeep Hub 的 PEERS 指到這裡；Linux 是 ~/.magictool）。
- `magic/gui/page.py`：`FigurePanel` 在 `Page.__init__` 裡才 import。`import magic.gui.app` 0.37 秒 → 0.10 秒。
  但啟動器（launcher）本來就在載入畫面先載 matplotlib，而且量到 numpy＋scipy 已經載好之後 matplotlib＋TkAgg 只要約 0.13 秒，
  所以實際開啟時間幾乎不變：v0.69.0 量到的開啟 2142 ms 大部分不是 matplotlib，原因還沒確定（startup.log 有每一段的時間，下次收更新後看）。
- 沒做（理由）：根目錄的 bat 搬到 scripts/：使用者桌面捷徑、工作列釘選、Yeep Hub 的 apps.json、收更新都指著 run_magic.bat，搬了會斷，
  要先在 Windows 上確認捷徑怎麼改，留到之後；selftest.py／flake_page.py 拆檔：很大，留到之後分幾版做。
- 測試：`tests/test_ai_link.py::test_yeephub_list_and_content`。
- 修 v0.74.0 雲端 Windows 沒過：`tests/test_results_index.py::test_lta_result_dir` 在 Windows 上模擬 Mac 時 `os.path.join` 用反斜線，`endswith("Application Support/…")` 不成立。只是測試的寫法，程式本身沒錯；測試先把反斜線換成 /。

## v0.74.0（2026-12-18，「Yeep Hub 與 Magic Tool 改善建議」對話）— 樣品頁看量測結果、Hub 卡片最近結果、清 claude/* 分支、worklog 整理；修 v0.72.0 雲端 Mac｜狀態：已推 pending（d9159cc）；雲端 3 個 Windows 沒過（測試在 Windows 上模擬 Mac 路徑），v0.75.0 修好

- 改善建議 Doc「整合」「收納整理」項目（使用者：「然後做你給的所有改善建議」）。
- 新 `magic/fab/results_index.py`（只用標準函式庫）：找 Magic Tool 的 `result.json`（輸出資料夾 / 機台 / 時間_分析）和 LowTempAnalysis 的 `*.mtres.json`，
  樣品編號（前後不是英數字）出現在結果檔名、上一層資料夾、來源檔名、LTA 的 db 檔名就算這顆的；讀過的依 mtime 快取。
  `highlights` 認卡片名稱（Tc、RRR、Hc2、ξ、d、γ、n、μ、BKT、Ic、m*、lφ、hBN）各取最新一個。
  要找的資料夾：設定的輸出資料夾、LowTempAnalysis `gui_settings.json` 的 `result_dir`（只讀，路徑同 LTA 的 `core/paths.base_dir`）、
  樣品資料夾、各機台資料夾、`export_dirs` 裡 `result_*`；另外 `app.state["results_log"]`（匯出時記，最多 300 筆）。
- `core/records.export_result`：result.json 多存 `"card"`（[名稱, 數值, 補充]）；舊檔沒有就從 summary 挑純量。
- 樣品頁 `_results_section`：概況「相關量測檔」下面，先放「找…」，背景（app.submit）找完換成粗體一行重要數字 + 最近 5 筆
  （字 + 「↻ 重現」（只有 Magic Tool 的；交給那一頁的 `reproduce`）+「資料夾」）。只在背景結果回來後才建元件（切頁的元件數不變）。
- `page._after_export`：記 results_log；`core/hubcard.update(result=…)` → Yeep Hub 卡片「最近結果」（樣品編號 + 第一個卡片數字）。
- yeep.json 加 `actions`（使用說明 = README.md、GitHub）。即時數據原本就有（hubcard，v0.64.0）。
- `.github/claim_cleanup.py`：claim 的部分不變；加 `claude/*`：分支 tip 是 `origin/main` 的祖先（`merge-base --is-ancestor`，main 用
  `--filter=blob:none` 抓完整歷史）才刪，不確定（抓不到、不是祖先）一律留著。本機 dry-run：90 個裡 67 個會刪。
  其他 repo 的 claim_cleanup.py 還是舊版（只刪 claim），要的話照抄過去。
- CLAUDE.md：「一個版號只給一個對話」；拿掉「併進同一版的更新說明」。
- worklog：新的在最上面、同一個版號併成一段（底下用 ### 分各對話）；內容一行都沒刪（只多合併的標題）。都是 12 月的，還沒有要搬到 worklog-2026-12.md 的。
- 修 v0.72.0 雲端 Mac（run 50330598074）：`_gui_startup_trace` 的 25 個 small_one 在 Mac 每個 160 ms，比 slow_one（120 ms）慢，
  摘要只列前 5 名 → 找不到 slow_one。測試改成列出來的是 slow_one 或 small_one 都算（軟體本身的摘要沒問題）。
- 測試：tests/test_results_index.py、test_claim_cleanup（merged_claude）、test_hubcard（最近結果）；selftest `_gui_v0740`。

## v0.73.0（2026-12-18，「Yeep Hub 與 Magic Tool 改善建議」對話）— 量子傳輸分析（SdH、弱局域化、兩種載子）、Hc2 異向性、Raman 依製程步驟比較｜狀態：已推 pending

- 改善建議 Doc 的「分析」項目第 2 批（使用者：「然後做你給的所有改善建議」）。
- 新 `magic/core/quantum.py`（純函式，numpy / scipy）：SdH（對 1/B 內插 → 去背景 → FFT、找峰、n = g·e·F/h、LK 的 X/sinh X 擬合 m*）、
  HLN（Δσ 用 e²/πh 為單位，擬合 α、Bφ → lφ = √(ħ/4eBφ)）、兩種載子（電導張量 σxx、σxy 同時擬合，電洞為正；μ1 ≤ μ2）。
- 新 PPMS 分析：`ppms/sdh.py`「SdH 量子振盪（FFT、有效質量）」、`ppms/wl_hln.py`「弱局域化 / 反弱局域化（HLN）」、
  `ppms/two_band.py`「兩種載子擬合（ρxx + ρxy）」（要 W/L；ρxx 對稱化、ρxy 反對稱化）、
  `ppms/hc2_aniso.py`「Hc2 異向性（⊥ 與 ∥）」：檔名認 perp / para（或檔名磁場軸 + 樣品座）分兩組，各自用 hc2._compute，
  ⊥ 用 GL 算 ξ(0)、∥ 用薄膜式 Hc2∥² ∝ (1−T/Tc) 算厚度 d = √12 Φ0 /(2π ξ √c)，γ = Hc2∥/Hc2⊥。
- 新 Raman 分析 `raman/steps_compare.py`「依製程步驟比較（同一片）」：檔名認 剝離 / 轉移 / 退火 / 微影 / 蝕刻 / 鍍金屬（中英文，STEP_WORDS），
  照步驟（或檔案時間、檔名）排，畫 G、2D 峰位、FWHM、I(2D)/I(G)；文字列每步的 ΔG、Δ2D 和 Δ2D/ΔG（≈2.2 應變、≈0.7 摻雜）。
- 樣品頁「相關量測檔」：在 Raman 資料夾裡有 ≥ 2 個這顆樣品的光譜 → 多一顆「⇢ Raman 依步驟比較（N 個）」，切到 Raman、選好分析和檔案
  （`samples_page.raman_files` / `open_raman_steps`）。
- `page._check_orient`：分析有「磁場方向」參數（Hc2）時，檔名的 B 軸 + 樣品卡的樣品座算出 ⊥ / ∥，和選的不同就在狀態列提醒（不自動改）。
- guide.py：NEW 0.73.0、EXTRA_SEARCH 5 個、TIPS「⇢ Raman 依步驟比較」。
- 測試：tests/test_quantum.py、tests/test_raman_steps.py；selftest `_check_v0730`（合成資料比對真值：SdH F 30 T、m* 0.05；HLN α −0.5；
  兩種載子 n1 −2e12、μ2 2e4；Hc2 ξ 10 nm、d 5 nm；Raman 步驟順序）、`_gui_v0730`（樣品頁按鈕找檔 / 切頁、磁場方向提醒）。暫存資料用完就刪。

## v0.72.0（2026-12-18，「Yeep Hub 與 Magic Tool 改善建議」對話）— 閘極與幾何卡、PPMS 自動帶 W/L、磁場方向；修 v0.71.0 雲端 Linux 捲軸來回跳｜狀態：已推 pending

- 改善建議 Doc 的「分析」項目第 1 批（使用者：「然後做你給的所有改善建議」）。
- 新 `magic/fab/gate.py`（純函式，只用標準函式庫）：紀錄檔 `"gate"`（`bg`/`tg` 的 material、t_nm、eps、on；`w_um`、`l_um`；`holder` = parallel / vertical）。
  `settings(rec)` 合上預設（底閘 SiO2 280 nm ε3.9；頂閘 hBN ε3.4，厚度空白 = `top_hbn_nm`：最後一次 AFM 的 `hbn_nm`，沒有就第一次轉移最上層 hBN 的厚度；
  頂閘預設開不開看步驟有沒有寫 top gate / 頂閘）。`capacitance` → nF/cm²、cm⁻²/V（SiO2 280 nm = 12.3 nF/cm²、7.7×10¹⁰）。
  `field_axis(holder, axis)`：平行板 y ⊥、垂直板 z ⊥（使用者 2026-12 說的）。`axis_from_name` 認檔名的 By／Hz／field_x。
- 樣品頁 `_show_overview` 概況下面 `_gate_section`：一列標題 + 「✎ 閘極與幾何」+ 一個多行標籤（只多 4 個元件，perf_budget Samples 58 不用改）。
  `edit_gate` → 新 `magic/gui/gate_dialog.py`（GateDialog，ScrollFrame 包著，縮到最小可以捲；數字一改馬上算）；`set_gate` 用 R.save 存回。
- `page.py` `plot()`：`_sample_geometry(p, paths)`：參數有 w_um/l_um 而且都空白、樣品頁清單已讀好、檔名對得上一顆樣品（query.guess_sample）、那顆有填 W、L →
  這次分析用卡上的（參數欄不改，狀態列說用了誰的；有填就照填的）。只有 `source == "files"` 才做（records 的 src 是 DataFrame）。
- yeep.json 加 `"accepts": ["sample"]`（Yeep Hub 的 apps.json 本來就有；Magic Tool 收 open 訊息已經會開樣品）。
- 修 v0.71.0 雲端測試（Linux、Linux 150%）：Flake 右欄 ScrollFrame 的捲軸自動藏起來後變寬 → WrapRow 換行改變高度 → 又要捲 → 無限來回（8 秒 20 萬個事件 / 150% 卡在 update_idletasks）。
  本機有中文字型沒重現。`widgets._may_hide`：1.5 秒內切超過 3 次就固定顯示（auto_scroll 和 ScrollFrame 都用）。
- LowTempAnalysis 讀得到 `"gate"`（樣品資料夾的紀錄檔，只讀）；格式記在 docs/shared-code.md。本來想放 yeep-core 共用，但這個對話拿不到 yeep-core 的推送權限，先放 Magic Tool。
- 測試：tests/test_gate.py（純函式）、selftest `_gui_v0720`（概況那段、小視窗的錯字提示 / 樣品座 / 縮到最小的排版、存回紀錄檔、PPMS 帶 W/L、對不到樣品不動）。

## v0.71.0（2026-12-18，「Yeep Hub 與 Magic Tool 改善建議」對話）— 改善建議第一批：排版整理｜狀態：已推 pending

- 依 Claude Doc「Yeep Hub 與 Magic Tool 改善建議（2026-12-18）」的排版、美觀項目（使用者：「然後做你給的所有改善建議」）。
- 標題列：`theme.py` Header.TButton `padding=(10, 6), width=0`（以前最少 11 個字寬，只有圖示時也拉很開）。
  `app._fit_header` 算需要的寬度時把 pack 的 padx 也算進去（`_padx_of`），以前少算約 90 px、靠 +60 湊。
- 分頁列：`widgets.NavBar` 拿掉 `uniform="seg"`，每個分頁照自己字的寬度分（以前全部一樣寬，「Flake 定位」擠、「AFM」空）。
- 「下一步」提示列收起來後：狀態列右邊多一顆「? 提示列」（`app.guide_btn`，`show_guide_bar` 一起切換；guidebar.hide_bar 的提示也改了）。
  先試過放標題列：1366 寬時標題列放不下，分頁會縮成只剩標題，所以改放狀態列。
- 狀態列跟著頁面：`app.status` 記下是哪一頁發的（`_page_status`、`_last_status`），`switch` 時 `_status_follow_page` 換成那一頁自己的上一則（字是淡的），
  沒有就「準備好了」；1 分鐘內的錯誤留著。歷史紀錄（點狀態列）不受影響。
- 捲軸用到才出現：`widgets.auto_scroll(bar, show)`；`ScrollFrame(auto_hide=True)` 預設開（說明卡片的兩個 ScrollFrame 自己管捲軸，傳 False）。
  藏起來時區塊變寬、內容只會變矮，不會來回跳。也用在 files_panel 的檔案清單（直、橫）、樣品清單、製程時間軸。
- 分析頁還沒選資料夾：`files_panel._fit_empty_now` 在右邊「開始」卡片顯示時只寫一句「在右邊的「開始」選資料夾，或先用範例資料試試看」（不再重複一排按鈕）；
  `page.update_start` 顯示開始卡片後重新排一次。
- 功能清單（`widgets.FeatureList`）：每項多一行簡短說明（截斷加 …），Tc / Rxy / Hc2 這類長圖示用 `_icon_font` 縮小；滑鼠停上去說明照舊。
- 樣品頁：待確認只有一則、清單一行放得下時，下面的字只留操作提示（`_fit_rv_text`）；「紀錄檔」顯示短路徑（`_short_path`，滑鼠停上去全文）；
  清單狀態欄前面加符號 `STATE_DOT`（● ‖ ◐ ✓ ✕）；左下主色按鈕從「⇓ 從試算表匯入」換成「＋ 新樣品」。
- 圖示：「▯」看起來像缺字的方框 → 全部換掉：「◰ 另存 PPT」、「✎ 用編輯器開」、存 / 匯出 CSV 用「▦」（README、guide、help_cards、card_tours、tests 一起改）。
- 雲端 Noto CJK 字型那 12 處排版（見 v0.70.0）也修了：`etch_wizard.py` 播放按鈕列 `side="bottom", before=self.canvas` 先排（縮到最小是示意圖變矮）；
  `repro_diff.py` 差異表最小 440×220（四欄標題放得下）。
- 測試：pytest 774 過；整套自我測試 16 項全過（雲端 1500×900，有中文字型）。NEW 0.71.0。

## v0.70.0（2026-12-18，「Yeep Hub 與 Magic Tool 改善建議」對話）— 修 v0.69.0 收更新沒過的流暢度（切到 Samples 173 ms > 150）｜狀態：已推 pending

- 使用者 2026-12-18 14:01 貼回收更新報告：v0.69.0 沒發佈，介面流暢度 ✗「最慢的是切到 Samples（從 Raman 切過去）173 ms（門檻 150）；左 63 ms / 43 個元件」，
  開機前 20 秒最長卡住 2142 ms「Tk 自己忙，前面是 App._prebuild」。門檻不放寬，照既有做法（多個小元件換成一張畫布）讓樣品頁真的變輕。
- `samples_page.py`：
  - 左上：標題、Chip、根目錄、`br` WrapRow（選資料夾 / ◷ / ↻ / ? / ⚙）和「⋯」更多選單 → `FileHead`（canvas_bars，兩行畫在一張畫布上）；
    `self.head`、`self.count = head.chip`；⚙、◷ 只顯示圖示（`_tip_label` 留完整的字，guide TIPS、find_button 照樣找得到）。
    拿掉 `_fit_left*`、`set_left_compact`、`more_menu`、`post_more`、左欄 `<Configure>`。計數 chip 只放「6 個」（篩選時「3 / 6 個」），有資料夾的數量放 `_tip_text`。
  - 左下：新增 / 試算表 / 檢視三個有小標題的 WrapRow 合成一個 `bf`（`self.b0 = self.b2 = self.tools = bf`），清單多幾列。
  - 中間：拿掉 cbtn 的小標題（開啟 / 輸出 / 狀態）；「‖ 擱置」「✕ 放棄」窄時只留圖示（`_state_btn` 換字時連圖示一起換）。
    製程時間軸的標題＋6 顆按鈕 → `ButtonFlow`（`self.tl_head`）。
  - `_set_line`：s_sub、s_res、prev_lab 沒字就 pack_forget（原位放回）；`_set_rv_empty`：沒有待確認時藏 ✎ 修改這一步、✓ 已確認、文字框和清單。
  - 結果（雲端 1500×900，自我測試量的）：Samples 98 → 58 個（左 23、中 24、右 11），perf_budget.json 的 Samples 上限 101 → 58。
- 開機卡頓 2142 ms：雲端（Xvfb）重現不出來。`startup_trace.py` 現在也記 2–60 ms 的最外層小回呼（`small`，最多 2 萬個、名字有空檔才拆），
  空檔裡小回呼加起來超過 0.25 秒 → 記成「很多個小回呼（N 個；最花時間的 3 個 ×次數 共 ms）」，剩下的才算「Tk 自己忙」。
  下次收更新的流暢度報告就看得出是不是 `_prebuild` 後面一堆小工作（auto_wrap、canvas redraw）。原因還沒確定。
- 測試：`_gui_samples_left_fit`（FileHead 每顆都畫得出來）、`_gui_samples_mid_fit`（沒有待確認時先放一筆假的，不存檔）、
  `_gui_samples_edit`（擱置後比完整的字 `tips.label_of`）、`_gui_startup_trace`（25 個 20 ms 小回呼 → 「很多個小回呼」）、
  heads 測試只剩「送到 / 匯出」；`tests/test_v0690.py` 的版本改成在 version 或 history 裡。NEW 0.70.0。
- 雲端 Linux 裝了 Noto Sans CJK 字型時，整套自我測試的排版有 12 處（Etching 精靈縮到最小、「重現：參數和預設的差異」縮到 300×200）
  被切掉幾 px；v0.69.0 原版一樣，CI（沒裝中文字型）和使用者電腦都沒有。還沒處理。

## v0.69.0（2026-12-18，LowTempAnalysis 45 項改進第 3 批「整合」對話）

- yeep-core 1.10.0 整包重新複製（新的 `pptx.py`）；`magic/fab/pptx_writer.py` 改成轉接到 `magic/yeep_core/pptx.py`（底線開頭的小工具也轉過去），
  `report_ppt.py`、`html_deck.py` 不用改；Deck 預設 author = "Magic Tool"，輸出一模一樣。
- `docs/shared-code.md` 從 LowTempAnalysis 複製（多一列 pptx，兩邊一模一樣）。
- 樣品頁 `_tags_row` 多「▶ 在 LowTempAnalysis 打開」（`open_in_lta`：yeepmsg.send("lowtempanalysis", "open", …, {"sample": 編號})，
  LowTempAnalysis 的 `_handle_message` 本來就會找那個樣品的資料庫）；guide TIPS、NEW 0.69.0。
- LowTempAnalysis v2.82.0 那邊讀這裡的製程紀錄（`lta/core/fabinfo.py`，只讀）：堆疊最上面那層 hBN → 頂部閘極介電層。
- 測試：`tests/test_v0690.py`。

## v0.68.0（2026-12-18，「LowTempAnalysis 介面」對話）— 預設外觀 A、☆ 簡單 / ☰ 完整、樣品標籤和 LowTempAnalysis 共用｜狀態：已推 pending

- 使用者 2026-12-18 13:45（在 LowTempAnalysis 對話）貼回清單：「標籤和 Magic Tool 共用（同一個樣品在兩個軟體看到一樣的標籤）」
  「簡單／完整模式、Magic Tool 照 v2.76.0 的規則整理介面」。
- 共用核心：yeep-core 1.9.0（新 `sampletags`；整包重新 vendor 進 `magic/yeep_core`），`docs/shared-code.md` 加 sampletags 一列（和 LowTempAnalysis 一模一樣）。
- 外觀：`theme.DEFAULT_THEME = "A"`（清爽淺色、白色標題列；LowTempAnalysis v2.76.0 的做法）；`app.py` 開啟時 `gs_.get("theme", T.DEFAULT_THEME)`、
  `settings_dialog` 的預設也改；沒選過外觀的人換成 A，選過 B 的照舊。`yeeplink.look_theme` 不動（Yeep Hub 指定亮色時還是 B）。
- ☆ 簡單 / ☰ 完整：`state["ui_mode"]`（第一次用 → 簡單；原本在用、自我測試（prompts=False）→ 完整）；標題列 `mode_btn`（窄時只剩圖示）；
  `App.ui_simple` / `set_ui_mode` / `apply_ui_mode`：`page.show_aux` 簡單模式不放「輔助：」、`FigurePanel.apply_ui_mode` 藏 ↺ 回到初始、
  切到簡單時每一頁的參數進階設定收起來。圖示不用彩色 emoji（`test_no_color_emoji_in_ui`），所以是 ☆ / ☰ / ＃（LowTempAnalysis 是 🔰 / 🧰 / 🏷）。
- 樣品標籤（`samples_page.py`）：`tags_of` / `set_tags` / `edit_tags` / `_tags_row`（概況「＃ 標籤 … ✎ 標籤」）；清單有標籤的後面加「 ＃」；
  搜尋 `#論文` / `-#壞`（`_filtered` 先把 # 開頭的字拿掉再給 fab.query）。
- 照 v2.76.0 的其他規則：Magic Tool 本來就有 F1「⌕ 我想要…」（提示列上看得到）、圖標題與樣式本來就預設收起、參數本來就有進階設定，所以沒再加標題列的搜尋框、⋯ 更多。
- 測試：pytest `tests/test_v0680.py`；GUI 自我測試 `_gui_v0680`（樣品標籤用 YEEP_DATA 指到暫存）。NEW 0.68.0。

## v0.67.0（2026-12-17，「LowTempAnalysis F1 整理」對話）— 「輔助：」列（預設只看原始的圖）｜狀態：已推 pending

- 使用者 2026-12-17 17:15（在 LowTempAnalysis 對話）：「找 delta 或者是所有軟體裡面其他輔助分析功能可以都改成有功能按鈕讓我手動外加嗎，
  有時候我單純只想看原始圖」；17:37 貼回「Magic Tool 也加同樣的『輔助：』列，要不要做請你決定」→ 做（LowTempAnalysis v2.73.0 / v2.74.0 同一個做法）。
- `magic/core/registry.py`：`P.aux`。
- 改成輔助（新 key，預設關，舊的存檔值不帶過來）：`raman/background.py` `aux_compare`（原 compare）、`raman/material_peaks.py` `aux_db`（原 show_db）、
  `squid/background.py` `aux_tc`（原 find_tc：關著時 summary 的 Tc 是 NaN、沒有 Tc 卡片）、`etching/trend.py` `aux_labels`（原 labels）。
  `raman/_common.py` 的 `legacy`（舊方法 Δ）是寫進紀錄的數值、不是圖上的標記，沒改。
- `magic/gui/figure_panel.py`：`aux_row`（ButtonFlow「輔助：」，卡片列下面、樣式列上面；沒有圖時收起來）、`set_aux(items, on_toggle)`（按鈕 `_tip_text`；開著的用 ToolOn 樣式）。
- `magic/gui/page.py`：`aux_items()`、`show_aux()`（畫完、改參數都更新）、`toggle_aux(key, on=None)`（設參數面板的勾選框 → 照常 Ctrl+Z、重畫）；
  `on_param`：輔助的值寫進 `app.settings["aux_on"]`（存 settings）；`_show_params` 建立面板時沒改過的輔助照 `aux_on`（記住常開的）。
- 測試：`selftest.py` 的扣基板背景（預設沒有 Tc、`aux_tc=True` 才有）、GUI `_gui_v0670_aux`（Raman 背景扣除：輔助列、說明、toggle、記住、按鈕字）；guide.NEW 0.67.0。

## v0.66.0（3 段，來自不同對話；新的在前）

### （2026-12-17，「LowTempAnalysis F1 整理」對話）— 第 3 批：改用 yeep-core 的 findhelp（兩個軟體的 F1、Ctrl+K 一樣）｜狀態：已推 pending

- 使用者 2026-12-17：「Magic Tool 改用 yeep-core 的 findhelp（同義字、用過次數、找不到的字），兩個軟體的 F1、Ctrl+K 一樣」。
  第 1、2 批還沒收，照規則併進同一個 v0.66.0。
- `magic/yeep_core/` 用 yeep-core 的 `tools/vendor.py` 整包重新複製 1.8.0（多 `findhelp.py`）；`docs/shared-code.md` 加 findhelp 一列（LowTempAnalysis 的同一份一起改，兩邊內容一樣）。
- `magic/gui/featuremap.py`：`search` 改呼叫 `findhelp.search`（打錯一個字、同義字、用過次數加分），找不到 → `findhelp.nearest` 最接近的 3 個
  （`app._finder_nearest = True`，Finder 狀態列說「列出最接近的」）並記進 `MissLog`（`search_misses.json`）。
  同義字：一般的在 `findhelp.BASE_SYNONYMS`，這裡的 `SYNONYMS` 只留 Magic Tool 專用的（圖、座標、厚度、對位），再加使用者的 `synonyms.json`。
  次數：`usage_log(app)`＝`findhelp.UseLog`（data 資料夾的 `usage.json`，`MAX = MAX_COUNTS`）；舊版 `app.state["use_n"]` 第一次讀時加進去、存好後從 gui_state 拿掉。
  `counts` / `add_use` / `uses` / `groups` / `export_csv` 介面不變（tips、guidebar、flake_ribbon 不用改）；`add_use` 最多 10 秒存一次，`App.save_state` 也呼叫 `featuremap.flush`。
  假的 app（測試用，沒有 `root`）不碰這台電腦的檔，只記在記憶體。
- 測試：`tests/test_featuremap.py` 加打錯字、最接近、找不到的字、舊次數搬家；selftest `_gui_guide` 改用 UseLog，並測找不到時列最接近的（測完把那個字從 MissLog 拿掉）。
- 雲端修正：打「大照片」第一筆變成「圖層表」（findhelp 把同義字「照片 → 圖」和打的字一樣算分）→ `_literal_first`：
  打的字本身在標題的排最前面（和 v0.66 以前的 1.5 倍一樣）；pytest 的打錯字例子改成「投影比」（英文要 4 個字母以上才容錯）。
- 還沒做：Magic Tool 沒有像 LowTempAnalysis 說明中心的「找不到的字」頁（一鍵加同義字）；之後可以加在 F1 視窗。

### （2026-12-17，「Magic Tool 功能整理」對話）— 第 2 批：設定重新分頁、Flake「★ 照我常用的補滿」、用詞統一｜狀態：已推 pending

- 三層排列：看過現況，Flake（最前面的常用 8 個／分頁／⋯ 更多 ▾）、AFM（主按鈕／「顯示與其他工具」「量測紀錄」收起來）、
  樣品（新增｜試算表｜檢視、開啟｜輸出｜狀態分組）其實已經是三層。這批只加「照使用次數放常用」，
  其他按鈕先不搬：等使用者在盤點表標完，或第 1 批的使用次數累積一陣子再照資料搬（瞎搬反而更難找）。
- `flake_ribbon.Pins`：`all_labels`（含收在 ⋯ 更多 裡的）、`most_used(counts)`、`pin_most_used(counts)`；右鍵選單多「★ 照我常用的補滿」
  （沒用過的不放、已經放的不重複、最多 8 個）。selftest 在 v0.56「☆ 放到最前面」那段後面測。
- `settings_dialog`：「外觀」只留外觀、介面大小、提示列、曲線配色；自動檢查更新、離線模式搬到「連線與更新」（原「更新」，row 3）；
  效能（舊電腦模式、快取、清理暫存）搬到新的 `_perf_tab`「效能與清理」（最後一頁）。`TAB_ALIAS = {"更新": "連線與更新"}`：
  舊名稱打得開。guide `EXTRA_SEARCH`、說明卡片、card_tours、app / updater / launcher / gsync / offline_sync 的「⚙ 設定 → …」字跟著改；
  CLAUDE.md、AGENTS.md「清理暫存」那一句改成「效能與清理」。
- 用詞：刪掉選取的 / 刪掉不用避開的 / 刪掉暫存 → 刪除…；打開試算表 / 結果資料夾 / logs 資料夾 / 快捷鍵設定 / AI 連線 → 開啟…；清掉勾的 → 清除勾的
  （magic、tests、README、release.json 一起換，yeep_core 沒有這些字）。「放回刪掉的」是一般句子沒改。
- 雲端修正：自我測試的同義字改搜「輸出 csv」（「輸出 ppt」第一筆是「另存 PPT」）；guide NEW 0.60.0 三句說明的分頁名稱跟著改
  （`_gui_help_refs` 會比對說明和設定分頁）；功能搜尋視窗的說明自己一行、「⇩ 匯出清單」放搜尋框右邊（Linux 最小視窗放不下）。
  487c129 雲端 8 個平台全過。

### （2026-12-17，「Magic Tool 功能整理」對話）— 第 1 批：F1 功能地圖、使用次數、同義字｜狀態：已推 pending

使用者 00:04 問功能太多怎麼整理；00:05 先做第 1 步「功能盤點表」（Claude Sheets 給使用者標常用 / 偶爾 / 很少 / 可以拿掉，repo 沒改）；
00:09「建議的整理方式都做吧」→ 第 2～4 步：F1 加強和功能地圖 → Flake、樣品、AFM 三層排列 → 統一符號用詞、整理設定。使用者還沒標盤點表，先照 Claude 的判斷做，之後照他的標記調。

- 新的 `magic/gui/featuremap.py`：`add_use` / `uses` / `counts`（`app.state["use_n"]`，最多 1500 個，超過丟用最少的；只存這台電腦）、
  `keys_of`（從說明抓「Ctrl+S」「F1」）、`search`（同義字 `SYNONYMS`，用過的次數加分；取代 Finder 原本的 `YH.search`）、
  `groups`（★ 你最常用的 12 個 → 目前這一頁 → 其他頁；每組裡用過的排前面）、`export_csv`（utf-8-sig）。
- `tips.mark_used`：每按一次都記次數（原本只記「用過沒有」）；`tips.note_click`：canvas_bars 畫出來的按鈕（ButtonFlow、FileHead…）被點也記
  （原本 invoke() 不會觸發 ButtonRelease，canvas 上的按鈕都沒記到「用過」）。
- `guidebar.Finder`：Treeview 改 `show="tree headings"`，#0 = 功能（地圖模式是頁面分組），欄位：在哪裡／快捷鍵／用過／做什麼；
  沒打字 = 功能地圖（`map_mode`），頁名那一列點一下展開 / 收起（`_click_group`；Enter / 雙擊在頁名上也是，不關視窗）、↑↓ 走看得到的列（`_visible`）；
  「⇩ 匯出清單」存到輸出資料夾（`S.output_root`）。
- 測試：`tests/test_featuremap.py`；selftest `_gui_guide` 加同義字、★ 最常用、展開收起、匯出 CSV（用完刪掉）；「✸」新功能改看 #0 的 text。

## v0.65.0（2 段，來自不同對話；新的在前）

### （2026-12-15，Yeep Hub 對話）— 收別的軟體傳來的訊息（帶樣品打開、新版發佈）、跟著 Yeep Hub 的外觀｜狀態：已推 pending

使用者 10:49 貼回 Yeep Hub 對話的改進清單（第 1、3 項）。v0.64.0 已收；接在「切頁變快」對話的 v0.65.0（開發用）後面，版本號不變、說明合在一起。
同一批：yeep-core 1.7.0、Yeep Hub v0.18.0、LowTempAnalysis v2.55.0。

- `magic/yeep_core` 整包重新複製 yeep-core 1.7.0（第一次有 `yeepmsg.py`；其他檔指紋沒變）。`docs/shared-code.md` 加 yeepmsg 那一列（和 LowTempAnalysis 那份一字不差，`tools/check_shared_remote.py` 會比）。
- 新的 `magic/core/yeeplink.py`：`msg_base`（測試：MAGIC_DATA 下的 Yeep\inbox，不碰真的收件匣）、`take`、`announce`、`shared_prefs`、`look_theme`、`sample_of`（只收安全的字）。
- `gui/app.py`：`prepare` 照共用外觀選 A／B／C（深淺色不一樣才換）、字大小乘在介面大小上（存檔的設定不改；`LOOK["t"]` 記這次套用的）。
  `App._check_inbox`（打開 1.5 秒後、root 的 `<FocusIn>`，2 秒最多一次）：`announce` 一次 → `take` → `_handle_message`：
  open → `open_sample`（切到樣品頁、被篩選藏起來就清掉篩選、選那個樣品；清單還在讀就 1 秒後再試、最多 10 次；沒有這個編號就說）；
  updated → 狀態列「關掉再打開就是新版」；note → 狀態列。共用外觀開著時改了 → 說一次「重開才換」（Magic Tool 的外觀要重開）。
- 測試 `tests/test_yeeplink.py`（假的 App：帶樣品打開、被篩選藏起來、找不到、新版、一句話、2 秒最多一次、外觀改了只說一次、關掉的 App 不收）。

### （2026-12-15，「Magic Tool 切頁變快」對話）｜狀態：已推 pending

- 使用者 10:07 收了 v0.64.0（main = d899389，含第 10 批全部）；pending 上多一個 987840b（`perf_budget.json` 降到雲端量到的數字、worklog 拿掉進行中）
  也寫 v0.64.0 → `tools/prepush.py` 擋（main 已經是 v0.64.0）。`tools/check_version.py --bump` 改成 v0.65.0（0.64.0 的說明搬到 history），
  更新說明只寫「開發用：元件數上限再降低，功能沒有改」。可以等下一個有功能的改動一起收。

## v0.64.0（4 段，來自不同對話；新的在前）

### 追加（2026-12-15，Yeep Hub 對話）— 用完的 claim 分支由 GitHub Actions 自動刪｜狀態：已推 pending

使用者 00:10「除了 Tallomi 都加上去吧」：Claude 在雲端刪不了分支（代理擋，HTTP 403），`claim/` 分支一直留著要使用者手動刪。
v0.64.0 還沒發佈，所以併進同一版（只加 CI，不改程式）。

- `.github/workflows/claim-cleanup.yml`、`.github/claim_cleanup.py`（各 Yeep repo 同一份）：每次推 pending／發佈到 main 時，從 commit 第一行找出最大的版本號，
  `claim/<版本>` ≤ 它的刪掉，比較大的（別的對話正在做的）留著；只碰 `claim/x.y.z`，`claude/*`、main、pending 都不動。
- `tests/test_claim_cleanup.py`。CLAUDE.md／AGENTS.md 的多對話規則改成「推上 pending 之後由 Actions 自動刪」。
- 雲端第一次沒過：`test_v0520.py::test_repo_itself_passes_release_scan` 把測試裡一個四段的假版本號當成 IP，改成第四段是字母的寫法（各 repo 的 test_claim_cleanup.py 一起改，保持同一份）。

### 追加（2026-12-14，Yeep Hub 對話）— yeep-core 1.5.0：加進 Claude Desktop 前先檢查、收更新留下最後幾行｜狀態：已推 pending

使用者 20:45 貼回 Yeep Hub 的改進清單第 3、4 項（這兩項在 Magic Tool 的部分）。v0.64.0 還沒發佈，所以併進同一版。

- `magic/yeep_core/` 整包重新複製 yeep-core 1.5.0（多 `mcpconfig.py`，`receivemark.py` 多 `finish(tail=)`、`Capture`、`clean_tail`）；`docs/shared-code.md` 兩個 repo 一起改（指紋、mcpconfig 一列）。
- `magic/ai/clients.py` `add_to_config`：寫完用 `mcpconfig.has_server` 再讀一次確認，沒有就回報沒加成（Claude Desktop 開著會把整份設定存回去）。
- `magic/gui/ai_link.py` `_add_desktop`：先 `mcpconfig.claude_running()`，開著就請使用者先完全結束（`quit_hint`）。
- `magic/updater.receive`：`RM.finish(..., tail=RM.clean_tail(seen))`——在資料夾雙擊收的那次沒發佈，Yeep Hub 卡片和 AI 也看得到原因（Yeep Hub v0.11.0 起讀）。
- 測試：`tests/test_receive_both_sides.py::test_receive_keeps_last_lines_for_yeep_hub`、`tests/test_ai_link.py` 多一段「寫完確認」。

### 追加（2026-12-14，Yeep Hub 對話）— yeep.json、Yeep Hub 卡片的即時數據、yeep-core 1.1.1

- 16:44 追加：推 pending 之前的檢查 `tools/prepush.py`（yeep-core 1.3.0 `prepush` 重新複製）：版本號要比 main 新（收過的版號不再推）、接在最新的 pending 和 main 後面。CLAUDE.md／AGENTS.md 加一條。只給 Claude 推之前用，不影響軟體本身。

- 13:15 追加：yeep-core 1.3.0 receivemark 多一次性標記（Mac 的 Yeep Hub 用 Terminal 開 .command，環境變數傳不過去；`by_now(folder=)` 讀、`start` 用過就刪），重新複製。

- **收更新兩邊互相提醒**（使用者 12:29、12:35）：yeep-core 1.3.0 `receivemark` 重新 vendor；`updater.receive` 開始 `RM.start`（另一邊正在收 → 不開始）、
  印「上次收更新」、結束 `finish`（`state["version"]` 從 pending 的 release.json 讀）／沒東西可收 `cancel`。`docs/shared-code.md` 加一列（和 LTA 一樣）。
- **雲端檢查漏洞**：「測試」和「AI 程式審查」是兩個 workflow；審查先跑完、測試還在排隊（job 還沒建出來）時，check-runs 只看得到審查 → 會當成全部通過。
  `ci_status` 在 check-runs 都跑完時再查 `actions/runs?head_sha=`，有 workflow 沒跑完就是 running。測試：`tests/test_receive_both_sides.py`。
  CLAUDE.md／AGENTS.md 加「收更新兩種收法都要能用，而且互相提醒」。

v0.64.0 還在 pending 沒收，照 CLAUDE.md「好幾批改動還沒收時包在一起」併進同一版（release.json 的 notes 加在後面）；沒有另外佔號。

- 使用者 2026-12-14：每個 Yeep 軟體放一份 `yeep.json`，並寫即時數據給 Yeep Hub 的卡片（Magic Tool：樣品數、最近一次蝕刻速率），
  Yeep Hub 外掛的按鈕帶入樣品編號（`{sample}`）。格式見 Yeep112/YeepHub 的 `docs/integration.md`。
- `yeep.json`（新，repo 最上層）：YeepHub 的 `tools/make_yeep_json.py magictool` 產生。
- **yeep-core 1.1.1**（1.1.0 新模組 `hubstatus.py`，1.1.1 只補說明的「依賴」：`tests/test_v0520.py` 要求）：`python <yeep-core>/tools/vendor.py magic/yeep_core` 整包重新複製（其他檔指紋沒變，README、`__init__` 跟著版本）。
  `docs/shared-code.md` 加 hubstatus 一列和一筆紀錄，**和 LowTempAnalysis v2.52.0 那份一模一樣**（同一個對話一起改）。
- `magic/core/hubcard.py`（新）：樣品頁和蝕刻精靈各知道一半，上次的值存在 Magic Tool 資料夾的 `hub_card.json`，每次只更新知道的那幾項再整份寫出去
  （items：樣品 N 個、製作中 N 個、最近蝕刻速率（蝕穿的寫 ≥）；line：最近一次蝕刻的時間、現在選的樣品；context：`sample`）。
  位置：`YEEPHUB_STATUS_DIR` > `MAGIC_DATA\Yeep\status`（測試，跟 identity.json 的做法一樣）> hubstatus 預設。錯誤一律吞掉。
- 呼叫的地方：`App._sweep_temp`（開啟後的背景工作：讀蝕刻 CSV 最後一筆）、`samples_page.refresh_list`（`_hub_card`：數字有變才寫）、
  `_on_pick_sample`（換樣品才寫）、`etch_wizard` 寫入新紀錄和修改紀錄之後（`app.submit` 背景讀 CSV）。
- 測試：`tests/test_hubcard.py`（位置、三次分開更新會合併、蝕穿、從 CSV 讀最後一筆、錯誤不丟）。
- 本機（Linux + xvfb + Python 3.12）：pytest 731 passed；`selftest --only flake` 6 項過；`--only 樣品,蝕刻` 12 項中 `_gui_flake` 在 1500x480 被抓「Flake 右欄被切掉」——
  在沒改過的 pending（v0.64.0）用同樣的 `--only` 也一樣失敗，只跑 flake 就過，是只跑部分項目時前面的樣品頁測試留下的視窗狀態造成的，和這次的改動無關（雲端整套是過的）。之後可以讓 `_gui_flake` 開頭先把右欄高度還原。
- 追加（使用者 11:14 的清單第 5 項）：`flake_page._fit_right` 都減到最少列還放不下時，每個清單再減到 1 列（可以捲）。
  原因：只跑部分自我測試時，問題清單（live_box）開著，1500x480 時清單最少列數加起來放不下，「照片」標題被擠到 12 px。
  在使用者電腦上視窗很矮、問題清單開著時一樣會發生，所以改程式不改測試。`--only 樣品,蝕刻` 12 項、`--only flake` 6 項、pytest 733 都過。
- 追加（使用者 12:03 收 Yeep Hub 遇到「rate limit exceeded」、同意借用已登入的 GitHub 帳號；11:14 清單第 4 項）：yeep-core 1.2.0（新模組 ghauth）整包重新複製。
  `updater._api`：api.github.com 借用登入（只放記憶體）、401 就不借用再試；`remote_commit`、`ci_status`、`_api_json` 都改用它。
  `ci_status` 認得查詢次數用完 → `ratelimit`（`_RATE["reset"]`）；`wait_cloud` 遇到就等到恢復（超過 timeout + 45 分鐘才停），收更新說幾點再收；
  一開始就 ratelimit 也進等待。`tests/conftest.py` 設 `YEEP_NO_GH_TOKEN=1`。新測試 `tests/test_receive_ratelimit.py`。`docs/shared-code.md` 和 LowTempAnalysis 一樣加 ghauth 一列。


### （整合第 1、2 階段；接在 main 4f84278 = v0.63.0 後面，`claim/v0.64.0` 佔號）

主對話的整合任務（使用者 2026-12-12「開始整合」）。LowTempAnalysis 同時由另一個對話做（v2.51.0），兩邊的 `docs/shared-code.md` 換成一模一樣的內容。

- **yeep-core 1.0.0 複製進來（第 2 階段）**：共用程式的正本搬到獨立的 private repo `Yeep112/yeep-core`（從 v0.63.0 的 `magic/yeep_core/` 原封不動抽出）。
  - `python <yeep-core>/tools/vendor.py magic/yeep_core`：整包複製，多了 `vendor.py`、`_yeep_core.json`（版本 1.0.0、每個檔案的指紋），
    `__init__.py` 多 `__version__ = "1.0.0"`、`__all__` 多列了新模組、`README.md` 前面多一段。其他 17 個模組的指紋都沒變（`docs/shared-code.md` 的指紋照舊）。
  - 檢查 `__all__` 變了有沒有影響：Magic Tool 沒有任何地方 `from magic.yeep_core import *` 或讀 `__all__`（grep 過）。
  - 發佈沒有白名單（收更新 / 自動更新整包複製），`_yeep_core.json` 是 `.json`，`.gitignore` 沒擋，會跟著發佈。
  - pytest `tests/test_v0640.py`：`vendor.verify(magic/yeep_core) == []`（訊息：不要直接改複製來的檔，先改 yeep-core 再 vendor）、
    資料夾裡的檔案和 manifest 列的一樣、版本和 `__version__` 一樣。
  - `docs/shared-code.md` 整份換成主對話給的版本（和 LowTempAnalysis 一模一樣，沒改字）；`docs/core-modules.md` 開頭寫正本在 yeep-core、怎麼 vendor；
    `CLAUDE.md` / `AGENTS.md` 的「共用核心模組」那條改成「複製來的固定版本，要改先改 yeep-core 再 vendor 回來」。
  - `tools/extract_yeep_core.py` 和 `tests/test_journal.py` 的試抽測試保留（還是能證明複製來的 yeep_core 不依賴 magic），說明改成已經抽出去。
- **網路檢查統一、離線開關只存一處（第 2 階段第 5 項，判斷為低風險所以做了）**：
  - `core/offline.online()` 平常改呼叫共用的 `yeep_core/netstate.probe`（HEAD api.github.com、會走 proxy；以前自己 socket 連 Google 443，在要 proxy 的網路會誤判離線）；
    指定 `hosts=` 時照舊（相容）。`is_network_error` 先看 `netstate.is_offline_error`，再加原本的「伺服器忙 5xx / 408 / 429 → 之後再試」。
  - 離線模式開關只讀寫共用的 `%LOCALAPPDATA%\Yeep\network.json`：`core/offline.mode()`（1 秒快取，狀態列一次重畫會問好幾次）/ `set_mode()` / `migrate_mode(state)`
    （`App.__init__` 一開始呼叫：舊的 `gui_state.json` 的 `offline_mode` 拿掉；network.json 還沒有設定而舊的是開著 → 搬過去；network.json 有設定就以它為準）。
    `app.py`（4 處）、`settings_dialog.py`、`offline_sync.py`（`mode()`、`set_mode()`、`_adopt_shared_mode` 用 `_mode_seen` 比對 LowTempAnalysis 有沒有切換）都改讀這個。
  - 沒改 yeep_core 裡的檔。pytest：搬舊設定、以共用的為準、LowTempAnalysis 切換讀得到、`online()` 用 probe、離線模式不連網、錯誤分類；`_gui_v0630` 改成檢查 state 裡沒有 `offline_mode`。
- **固定規則（第 1 階段）**：
  - 輸入框游標放最後：新 `magic/gui/caret.py`，`App.__init__` 呼叫一次 `caret.install(root)`（`bind_class` 套到 Entry / TEntry / TCombobox / TSpinbox / Spinbox / Text）。
    只有「滑鼠按下和拿到焦點都在 0.5 秒內」才動（= 這一下點進來的）：已經在打字的框再點照常放在點的位置；程式自己 `focus_set` + 全選的（改名小視窗、Tab）不動；
    唯讀 / disabled 不動；Text 只有最後一行在畫面上才移（長文字不會一點就跳到最下面）。焦點用 Tcl 的名字比（`focus_get` 碰到 Combobox 的 popdown 會 KeyError）。
  - 展開 / 收起點整列：`widgets.row_toggle(列, 指令)`（列本身和裡面的 Label / Frame 點一下 = 指令，按鈕照常）用在圖上面那一列（圖標題與樣式）、
    蝕刻精靈「▸ 計算方法與過程」那一列、AFM「校正」標題列；參數面板的「▸ 進階設定」用 `grid_location` 判斷點在那一列（不多加元件，切頁速度不變），滑過去游標變手指。
    Flake 圖層群組：點一下就展開 / 收起（`_layer_tree_press`；點小三角形照 Tk 自己的，不切兩次），雙擊的第二下不再切回去。
    「▴ 收起原始圖」是圖上面那一列裡的一顆按鈕（那一列的空白處給「圖標題與樣式」），維持按鈕。
  - 兩條規則寫進 `CLAUDE.md` / `AGENTS.md` 的共用固定規則；`/home/user/multichat_rules.md` 的「好幾個對話同時更新」整節加進兩份（共用固定規則後面）；這份最上面加「## 進行中」。
- **⚡ 快速改善**：
  - 狀態列：新 `magic/gui/status_history.py`（`History` 最近 30 則、連續一樣的合併成 ×N；`StatusLogDialog` 新的在上面、⚠ / ✗ 上色、⧉ 複製全部）。
    `App.status()` 每次記一筆、把全文放進狀態列的滑鼠提示；點狀態列（或前面的小圓點）打開。TIPS / NEW 0.64.0 / 功能搜尋（「最近的訊息」，動作 `status_log`）。
  - matplotlib：`plotstyle.apply()` 設 `path.simplify_threshold = 0.5`、`agg.path.chunksize = 10000`（只影響畫面；計算照用全部資料）。
    存圖不受影響：`install_save_detail()` 包住 `Figure.savefig`，存的時候把圖上每條線的精細度改回 matplotlib 預設 1/9、存完改回來。
    pytest 比對：加速後存的 PNG 和「預設設定」存的逐像素一樣。
  - 自動更新記錯 commit（同事漏收）：`updater.pinned_zip`：先問 GitHub 分支最新的 commit，下載「那個 commit」的 zip（問不到 → 檢查更新時拿到的 commit → 都沒有才用分支 zip）；
    `zip_commit`：GitHub 的 zip 註解就是 commit（實測 commit 和分支 zip 都有），`.installed_commit` 以 zip 本身寫的為準，都不知道就不記（寧可之後多收一次）。
    以前是下載分支 zip 之後才去問最新 commit，中間又推一版就會記成新的 → 那一版永遠收不到。只動 `apply_update`（同事的自動更新），
    收更新 / 發佈的關卡（雲端測試沒過不能發佈）完全沒動；離線時和以前一樣下載失敗、資料夾不動。pytest 4 項。
- 測試：pytest 全部 724 過 5 略過、cp950 模擬（pytest 全部 + `selftest --no-gui` 12 項）、GUI 自我測試（96 / 120 / 144 dpi，`MAGIC_PERF_FACTOR=4`，含排版檢查）。
  - 注意（本機字型）：Claude 的雲端環境只有文泉驛時，排版檢查在**沒改過的 v0.63.0** 也一樣不過（「復原」按鈕在最小 420×300、「重現」對話框表頭、自訂工具列表頭被切掉）；裝了 `fonts-noto-cjk` 反而更多（Etching 精靈的小按鈕、Flake 右欄 1500×560），v0.63.0 也一樣（整套對照跑過）。雲端 test.yml 的 Linux 沒裝這個字型，以雲端為準；本機看「軟體視窗」那項和 v0.64 自己的測試有沒有過，排版只比對和 v0.63.0 一樣的那幾個。
  - 第一次推（69b6f45）雲端 Windows、Mac、Linux（含 125% / 150%）都失敗：「點進輸入框游標要在最後（TEntry：7 / 10）」（本機 Xvfb 沒有視窗管理員，焦點一定給，所以沒抓到）。原因：原本靠「按下滑鼠 + 0.5 秒內 FocusIn」、而且要「焦點真的在這個框」才移；測試視窗不是作用中的視窗時，系統不給焦點、FocusIn 不來，游標留在點的位置。改成在各類別原本的 `<ButtonPress-1>` **前面**插一段（`caret.install` 用 Tcl 的 bind 把自己的指令接在原本的腳本前面），按下之前焦點不在這個框 = 點進來，Tk 放好游標後（after_idle）移到最後；不再需要 FocusIn，也不要求焦點已經換過來（只有焦點跑到下拉清單 popdown 時不動）。「已經在打字再點一下」的測試加上事件時間，避免兩次點被當成雙擊。
  - 第二次推（2f33a44）雲端還是一樣失敗，真正的原因：`caret.install` 用 `str(root)` 記「這個 Tk 套用過了」，可是每個 `tk.Tk()` 的路徑都是 "."；雲端會先跑「先重跑上次沒過的（模擬一次）」（`_check_quick`，只在雲端 `--release` 跑），那裡開過一個 Tk，之後真正測試的 Tk 就被當成已經套用、沒有綁。改成把旗標記在 Tcl 直譯器裡（`::magic_caret_installed`），`installed()` 也會檢查 TEntry 的綁定還在。自我測試沒過時把「點進來、按下時間差、焦點、已套用、綁定、bindtags」一起印出來。本機用 `GITHUB_ACTIONS=1 CI=1 … selftest --release` 整套跑過（照雲端的順序）。自我測試改成真的送 ButtonPress，不再手動補 FocusIn。
  - `selftest --only flake,etch,afm` 這種部分組合裡 `_gui_v0170`（PPMS R–H 範例檔）會因為前面的測試順序失敗，單獨跑和整套跑都會過，v0.63.0 也一樣。
  新的 `_gui_v0640`：游標（Entry、Combobox、Text、唯讀、已經在打字、程式全選）、進階設定那一列的空白處、圖上面那一列的空白處、狀態列（提示全文、30 則、視窗排版、複製）；
  `_gui_v0410` 加 Flake 群組點一下展開 / 收起、雙擊不會切回去。
- 還沒做：LowTempAnalysis 那邊的輸入框 / 整列可點由它的對話做；`magic/yeep_core` 以後要改一律先改 yeep-core。
- 使用者 12-13 01:40 收更新 v0.64.0 沒過「介面流暢度」：SQUID → Raman 192 ms（上一次 169）；這次幾乎每一次切換都在 150–190 ms。
  比對雲端 Windows：v0.63.0（4f84278）和 v0.64.0（be0b14f）每一頁的元件數一模一樣、時間 v0.64 還比較快 → 不是 v0.64 變慢，
  是使用者電腦（1500×900、每個元件約 1 ms；雲端約 0.3 ms）每一頁都在門檻邊緣，正常的 ±20 ms 就會超過。修法（沒放寬門檻）：
  - `widgets.FeatureList` 改成 `tk.Canvas`（分組標題、卡片底色、色條、圖示、名稱、說明都畫在畫布上；`_layout` 跟著欄寬換行、
    高度 = 內容高度給外面的 ScrollFrame 捲；`select` / `selected` / `cards` / `set_items` 不變；滑鼠移過去變色 `_motion`）。
    原本每個功能 6 個元件 → PPMS（左 53）/ SQUID（59）/ Raman（59）/ Etching 的左欄少約 45–50 個元件。
  - 導覽「@features.cards.<名稱>.frame」現在找不到單一卡片，會退回原本就有的「@features」（整份清單閃一下）。
- 使用者 12-14 收更新 v0.64.0（含 FeatureList）還是沒過：最慢 Etching → AFM 161 ms，AFM 中欄 109 ms / 110 個元件；
  另外兩個只是提醒（沒超門檻）：背景計算停頓 144 → 226 ms、蝕刻動畫最長一格 11 → 56 ms。這次（第 3 批，同一版 v0.64.0）：
  - **AFM 中欄**（`afm_page.py`）：Line profile 的起點終點座標（4 個輸入框）、台階判斷、邊緣不算、平台高度取收進
    「▸ 座標、台階判斷」（`lineadv_row` / `lineadv_btn` / `lineadv_lab` 摘要 / `lineadv`；`toggle_lineadv(on, save)` 記在
    `st["lineadv_open"]`；`row_toggle` 點整列；`lineadv_summary()` 在 `measure()`、`_method_changed()` 時更新）。
    ↔ 水平 / ↕ 垂直 / ⇤ 延長到邊照樣看得到（`pack_configure(before=lineadv_row)`）。中欄約少 16 個元件。
    導覽「線寬、台階判斷」多指一個 `@lineadv_btn`；`_gui_afm` 測試收起 / 點整列展開。
  - **圖的工具列**（`magic/gui/navbar.py` 新的 `CanvasToolbar(NavigationToolbar2, tk.Canvas)`，`figure_panel.FitToolbar` 改繼承它）：
    matplotlib 的 NavigationToolbar2Tk 是 7 個按鈕 + 2 分隔 + 2 標籤 = 11 個小視窗，PPMS / SQUID / Raman / Etching 右欄各一條；
    現在是一個 Canvas（圖示用 matplotlib 內建 png 改成主題文字色，讀不到就畫文字；Back / Forward 不能按時變淡；
    Pan / Zoom 開著時底色是機台的淡色；右邊顯示座標，滑鼠停在圖示上改成說明）。框選虛線、子圖間距、存圖直接用 Tk 版的函式。
    `click(name)` 給測試用。raman_editor、afm_tools 的小視窗還是原本的（不在切換機台的路上）。`_gui_v0140` 測試。
  - **雲端用你電腦的速度估**（`selftest.user_pc_estimate`，`USER_PC_RATIO = 2.2`）：雲端 Windows 跑完流暢度後，
    每一頁取「切到這頁的幾次」的中位數 × 2.2，列出「估計在你電腦上」最慢的一頁，超過 150 ms 標 ⚠（只提醒，雲端門檻不變）。
    第一版用每次切換的最大值：雲端第一次切到 AFM / Flake 偶爾 145–167 ms（其他次 55–70），估出 367 ms 沒有意義，改用中位數。
    這一批雲端 Windows（428d4f3）：AFM 中 110 → 94 個元件；PPMS / SQUID / Etching 右欄 39 → 28、Raman 右 52 → 41。
    2.2 的由來：v0.64.0 收更新（12-14）和雲端 049ef1e 逐欄比，AFM 中 109/43、Flake 153/67、Raman 中 76/46 → 1.7–2.5 倍
    （使用者原本說「× 3」，量到的比例沒那麼大，用 3 會每次都喊）。`tests/test_user_pc_estimate.py`。
  - 還沒做：Flake 整頁 155 個元件（工具列 `flake_modes.ToolBar` 每個工具一個 ttk.Button，是下一個要瘦的）；
    Raman 中欄的按鈕列（光譜工具 4 個按鈕被導覽 / 搜尋用文字找，改選單要一起改 `card_tours`、`guide` 的 `DIALOG_OPEN`）。
- 使用者 12-14 11:11 收更新（含上面那批 + 另一個對話的 2e1a119）：**切到 Flake（從 Samples）165 ms** 沒過；整頁 181 ms / 155 個元件，
  左 82 ms / 64、中（工具列＋畫布）61 ms / 63、右 27 ms / 25；左欄每一步：版圖 64、對位 77 / 154（三點打開）、描 flake 146、電極 118、匯出 62。
  這次（第 4 批，同一版 v0.64.0）：
  - **Flake 工具列**（`flake_modes.ToolBar`）：整排畫在一個 Canvas（`tb.cv`）上，原本 11 個工具 ttk.Button + 2 分隔線 + ▾ + ⚙ + WrapRow ≈ 17 個元件 → 2 個。
    按鈕本身還在（`tb.btns`、`tb.gear`、`tb.ruler_btn`，放在不 pack 的 `tb.row` 裡）：`invoke()`、style（ToolOn = 選著的）照舊，
    選單列、快捷鍵、功能搜尋、導覽、`_gui_flake_buttons` 都找得到；要指它時 `_flash_proxy` 閃整排。
    畫法：`redraw()` 照寬度排（放得下圖示 + 字 → 只留圖示 → 換行；⚙ 在第一行最右邊）、高度跟著內容；`_decide(w)` 決定只留圖示（也改按鈕的 compound，
    舊的測試照用）；`box_of(key)` / `popup_xy(key)` 給組合方式、尺的種類、換圖層的選單定位；`click(key)`；滑鼠停在一格上 `cv._tip_text` 換成那個按鈕的說明。
  - **Flake 選單列**（`canvas_rows.MenuStrip`，`flake_menu.build`）：8 個 Menubutton + WrapRow → 1 個 Canvas；`pg.menus[名稱] = (那一排, menu)`；
    點名稱 `post(name)` 從字下面跳出來；放不下換行；滑鼠停上去說明那個選單。
  - **Raman「✎ 光譜工具 ▾」**（`page.py`）：小標題「光譜工具」+ 4 個按鈕 → 1 個按鈕 + 選單（`spec_menu`）；4 個按鈕在不排出來的 `spec_holder`
    （`_flash_proxy = spec_btn`），導覽 / 功能搜尋照樣找得到。`guide.TIPS`、`NEW` 加了。
  - **速度基準**（`selftest.speed_bench`）：每台電腦量「100 個 Label 顯示一次」的中位數，流暢度報告印「速度基準：X ms」（收更新報告也會留這行，
    `updater._REPORT_BLOCKS` 加「速度基準」）。雲端 Windows 的換算倍數 = `magic/perf_baseline.json` 的 `user_bench_ms` ÷ 雲端這台的速度基準
    （`user_pc_ratio`，限制 1.2–4；還沒記錄 → 固定 2.2）。**收到使用者下一份收更新報告後，把「速度基準」的數字寫進 perf_baseline.json**。
  - 測試：`_gui_v0500` 工具列只顯示一個畫布、點畫布那一格切模式、說明；`_gui_v0480` 選單列點「檔案」跳出檔案選單；Raman 光譜工具選單 4 項；
    `tests/test_user_pc_estimate.py` 加倍數換算。
  - 還沒做：Flake 左欄（描 flake 146 個、電極 118 個；對位三點打開 154 個）是切到 Flake 停在那一步時最重的；AFM 量測方式 5 個選項改畫布。
- 第 5 批（使用者 12:53 貼上清單，同一版 v0.64.0；接在另一個對話的 68b9f8e 後面）：
  - **Flake 描 flake / 電極的每一段可以收起來**（`flake_page._make_folds`）：`_sec()` 的小標題記 `_fold_title`；面板建好後
    小標題到下一個小標題之間是一段（`self._folds`：title / head / members（pack_info）/ open / step），點小標題收起 / 打開，
    記在 `st["flake_folds"][標題] = 收起來了嗎`。只套在 `FOLD_STEPS = ("trace", "electrode")`（對位那一步有 `pack(before=…)` 的東西，不動）。
    預設收起來 `FOLD_DEFAULT`：框選找 flake、Raman mapping、外面的 flake（含要避開的東西分級）、髒東西、厚度（OM 顏色）、往外的引線、曝光與間距。
    `toggle_fold(sec 或標題, on, save)`、`open_fold`、`set_all_folds(on)` / `restore_folds`（排版檢查打開全部再檢查）、
    `reveal_for` 會先打開按鈕所在的那一段。打開時跳過 `_fold_skip()` 為真的（自己另外收起來的）。
  - **電極「▸ 新的 contact 陣列」**：數量、寬、間距、長、角度、末端圓角（24 個元件）放進 `na_box`，`toggle_na` / `na_summary`
    （收起來時旁邊寫「6 條、寬 1、間距…」；`_save_new_array` 時更新）；`st["na_open"]`；`row_toggle` 點整列。
  - **AFM 量測方法**：`canvas_rows.RadioFlow`（◉ / ○，放不下換行，trace 變數重畫）；真的 Radiobutton 在不排出來的 `meas_holder`
    （`meas_radios`，`_flash_proxy = meas_flow`），導覽「選 Line profile」照樣找得到。
  - 測試：`_gui_flake` 厚度那一段收起 / 點小標題打開 / reveal_for；電極 contact 陣列收起摘要、點整列打開、往外的引線收起；
    排版檢查前 `set_all_folds(True)`；`_gui_afm` 點畫布選量測方法。
  - 沒做：對位三點的座標表改畫布（點一格才換成輸入框）：三點預設是收起來的，而且對位導覽要一個一個指 `pt_btns`，改起來要一起改導覽，下一批。
    Etching 中欄 64 個元件和 PPMS / SQUID 一樣是共用的參數區 + 按鈕列，不是蝕刻精靈；雲端估的 154 ms 是還沒校正的固定倍數（使用者電腦上 Etching 有過）。
  - Yeep Hub 收更新：Hub 用每個軟體的 `yeep.json`（repo、版本檔）和 `run_magic.bat receive`（= 收更新.bat）收；推完後確認 pending 最新 commit 的雲端測試全綠、
    pending → main 的 PR 開著（`updater.ci_status` / `pending_pr` 看得到），收更新的前提才成立。
- 第 6 批（使用者 20:07 收更新 d8be3ee 沒過：**Etching → AFM 154 ms**，AFM 中欄 98 ms / 87 個元件；速度基準 110.0 ms）：
  - **AFM「顯示與其他工具」「量測紀錄」平常收起來**（`afm_page._fold_body` / `toggle_fold(key)` / `fold_summary`；key = tools / hist，
    記在 `st["fold_tools"]`、`st["fold_hist"]`）：標題那一列右邊「▸ 展開」，`row_toggle` 點整列；收起來時標題旁小字寫「色盤 afmhot」「3 筆」。
    `reveal_for` 會先展開。中欄約少 27 個元件。排版檢查（`_gui_layout` 的 AFM 迴圈，多檢查 line）先全部展開再檢查。
  - **雲端換算成使用者電腦**：`magic/perf_baseline.json` 記使用者速度基準 110.0 ms、`scale` 0.45；
    `user_pc_ratio` = scale × 110 ÷ 雲端這台的速度基準（限制 1.2–8）。校正：d8be3ee 雲端基準 13.8 ms（差 8 倍）、整次切換雲端中位數約 39 ms
    vs 使用者大多 120–150 ms（約 3.5 倍）→ 0.45；只看 AFM 中欄是 5.2 倍（元件多的欄差得比較多）。之後每收一次可以再校正。
  - 多對話：這批開工時 pending 最上面是另一個對話的 d8be3ee（推 pending 之前的檢查），「進行中」是空的；接在它後面做。
- 第 7 批（使用者 20:31 貼上清單；開工時先在「進行中」寫一行推上 pending（bc14c75），推上這批時拿掉）：
  - **速度基準切換前、後各量一次取平均**（`stats["bench_parts"]`）；`page_medians(moves, outlier=3)`：每頁切換的中位數，
    比全部中位數慢 3 倍以上的那幾次（測試機偶發卡住）不算（整頁都慢就照算）；`user_pc_estimate` 改用它。
    流暢度報告多一行「各頁切換中位數：AFM 98、…」，`updater._REPORT_BLOCKS` 加這行 → 收更新報告看得到，可以逐頁對照雲端校正 scale。
  - **量測頁（PPMS / SQUID / Raman / Etching）中欄「結果」「重做」各收成一個選單按鈕**（`page.py`：「⇩ 結果 ▾」= 存圖 / 匯出結果 / ⊤ 寫到樣品，
    「↻ 重做 ▾」= ↻ 重現… / ▥ 整批…；`group_menu("res" | "redo", popup)`）。真的按鈕在不排出來的 `grp_holder`（`save_btn` / `repro_btn` /
    `batch_btn` / `res_btns` / `redo_btns` 照舊，`_flash_proxy` = 選單按鈕）；存圖的「修正後 / 原始 / 對比」選單從「⇩ 結果 ▾」下面跳出來。
    原本小標題「結果」「重做」的收起（`st["fold"]`）拿掉了；`_gui_v0410` 改測選單內容。`guide.TIPS`、`NEW` 加了。
  - **Flake 對位三點的表改畫布**（新的 `magic/gui/point_table.py` `PointTable`）：4 點 × 14 個元件 → 1 個 Canvas；點按鈕那一格 = invoke 那個按鈕，
    點 x / y 那一格才 `create_window` 放原本的 ttk.Entry（Enter / 離開存座標照舊，再收起來；重畫時輸入框不刪、只搬位置，不會失去焦點）。
    `pt_rows` / `pt_btns` / `pt_ref_btns` 照舊（按鈕、pixel 標籤在 `pt_table.holder`，輸入框是 pt_table 的子元件）；`_fill_points` 後 `redraw_soon`。
  - **`tips.flash(w, region=…)`**：被收起來的元件閃代理（`_flash_proxy`）時，代理有 `flash_region(w)` 就只閃那一格：
    PointTable（三點導覽一個一個指）、Flake 工具列（`cv.flash_region`）、`RadioFlow`（AFM 量測方法）。
  - Yeep Hub 的兩項（收更新卡片顯示「Claude 確認過可以收」、AI 連線預設打開）要改 Yeep Hub 的 repo，這個對話沒有權限（加 repo 被擋）。
- 第 8 批（使用者 23:56 收更新 907e776 沒過：**Flake → Etching 490 ms**，Etching 中 289 ms / 60 個元件（平常約 1 ms / 個）；
  蝕刻動畫卡 243 ms、單張圖 198 ms，整個收更新 22 分鐘（上次 11 分鐘）。Yeep Hub 的收更新紀錄：23:31–23:36 LowTempAnalysis 也在收、
  Tallomi 22:23–23:08、23:37 也有 → **別的軟體同時在收更新（也在跑自我測試）**，整台電腦很忙，數字全部慢 2–5 倍，不是程式變慢）：
  - `selftest.other_receives(here)`：看開發資料夾旁邊（D:\ 底下）每個資料夾的 `.git/yeep-receive.json`（yeep-core receivemark.busy），
    別的軟體正在收更新就列出來；`wait_other_receives(log, max_wait=900, poll=10)`：先等它收完（最多 15 分鐘，雲端不等）。
    `run_gui` 一開始、量切換之前各等一次；量完還有人在收 → 報告寫「⚠ 量的時候 X 也在收更新…等它收完再收一次」，
    流暢度沒過的錯誤訊息後面也加這句。`tests/test_other_receives.py`。
- 第 9 批（使用者 12-15 01:22 收更新又沒過：Flake → Etching 328 ms，這次沒有別人在收，但每個元件 2.3 ms（中午 1 ms）——電腦本身比較忙；
  使用者問能不能根除 → 決定四件都做：① 雲端元件數上限 ② 參數區畫布 ③ 右欄 ④ Flake 獨立視窗，加「測切頁時視窗放最前面」）：
  - **每頁元件數上限** `magic/perf_budget.json`（pages：Samples 101、Flake 130、Etching 97、AFM 104、PPMS 93、SQUID 93、Raman 112 = 12-15 的數字）；
    `selftest.load_widget_budget` / `widget_budget_check(panes, budget, slack=3)`：**雲端 Windows** 超過就不通過（`元件數超過上限…`），
    少了 10 個以上報告寫「可以把上限降到 N」→ 瘦下來就把上限改小（只准往下降）。`tests/test_widget_budget.py`。
  - **量切換時視窗放最前面**（使用者 01:32 同意，門檻不變 150 ms）：`_foreground_on(root)`（topmost + lift + focus_force；Windows 優先順序
    ABOVE_NORMAL）、`_foreground_off`（還原、放回後面）。只包住「量切換 + 每欄拆開量 + 速度基準」那一段（約 10–20 秒）。
  - **② 參數區改成一張畫布**（`magic/gui/params_panel.py`）：`ParamPanel` 從 tk.Frame（每個參數「名稱標籤＋輸入框 / 下拉 / 勾選」2 個元件）
    改成 tk.Canvas，整張「名稱｜值」表畫在畫布上（刪重畫只刪 tag "d"）。點值那一格 → `edit(key)` 用 `create_window` 放上真的 Entry / Combobox
    （下拉直接打開選單，游標放最後），Enter / Esc / 離開欄位 / 選好就 `end_edit()` 收起來；Tab / Shift+Tab 跳下一格；開 / 關（bool）點一下切換。
    真的元件都還在：`vars`、`widgets`（Entry / Combobox 是畫布的子元件、平常不排；Checkbutton、名稱 Label、`adv_btn` 放在不排的 `holder`）、
    `labels`、`defs`、`adv_keys`、undo / redo、`set_texts`、`_validate`（照樣設 Bad.TEntry，另外記在 `self.bad` 畫紅框）都照舊。
    新的：`visible_keys()`、`shown(key)`、`box_of(key)`（"_adv" = 進階設定那一列）、`hit`、`flash_region`（導覽只閃那一格）。
    `flow_strip.jump` 改成 `panel.edit(key)`。selftest `_gui_v0140` 的進階設定檢查改用 `shown` / `box_of`，加一段畫布操作測試
    （點值放輸入框、Tab、收起、bool 點一下切換）；整列點擊測試改用 `box_of("_adv")`；`tests/test_v0640.py` 的整列可點檢查跟著改。
  - **③ 右欄改畫布**（新的 `magic/gui/canvas_bars.py`：`ButtonFlow`、`HeadCanvas`、`CardFlow`；`magic/gui/figure_panel.py`）：
    圖的標題 / 副標題 / 提示 / 小標籤（原本 2 個 Frame＋3 個 Label＋Chip）→ `HeadCanvas`（太長自動換行；`set_header` 照舊，
    `header_texts()` 給測試看）；結果卡片（每張 Frame＋2–3 個 Label）→ `CardFlow`（`card_row.texts()`）；
    「◐ 圖標題與樣式 / ↺ 回到初始 / 收起原始圖 / 隱藏標題」那一列（WrapRow＋按鈕）→ `ButtonFlow`：真的 ttk.Button 還在（master 是那個 Canvas、不排出來），
    點畫出來的按鈕 = `invoke()`，按鈕 `configure` / `state` 被包起來、換字或停用自動重畫；`set_visible` / `is_visible` / `box_of` / `flash_region`；
    空白處 `on_blank` = 打開 / 收起樣式列（取代 row_toggle）。「≡ 文字結果｜☰ 複製方法｜複製」也是 ButtonFlow。
    文字結果的兩條捲軸只有內容超出時才排出來（`_auto_bar`）。樣式列（打開時約 55 個元件）沒動：平常收著。
    selftest：Raman 圖上面那一列改用 `is_visible` / `box_of`，加「點畫出來的按鈕會換字」；結果卡片用 `card_row.texts()`。
  - **④ Flake 定位改成獨立視窗**（`magic/gui/app.py`、`hotkeys.py`、`tips.py`）：`App._build_flake_win` 開一個藏著的 Toplevel（`app.flake_win`），
    `app.full_host` 放在裡面（FlakePage 照舊建在 full_host）。`switch("Flake")` = `_show_flake_win()`（第一次照 `state["flake_geo"]` 或主視窗大小、
    deiconify、lift；量 `last_raise_ms`），主視窗的頁面不動；切主視窗的頁面只換 `app.main_page`（新的屬性：主視窗現在那一頁），Flake 視窗開著就 `root.lift()`。
    ✕ = `hide_flake()`（withdraw、記位置、現在操作換回主視窗那一頁）。`app.current` = 現在操作的頁面：`_click_window`（bind_all ButtonPress）
    點 Flake 視窗 → Flake、點主視窗三欄 → main_page；`page_of_event(e)` 讓 F5、Ctrl+S / E、Ctrl+Z / Y、自訂快捷鍵（hotkeys.dispatch）
    給「按鍵所在視窗」的頁面；`_mirror_keys()` 把主視窗的按鍵綁定複製到 Flake 視窗；`is_main_top(top)` 取代 `top is root`
    （Ctrl+Tab、hotkeys）。`tips.reveal` 遇到藏著的 Flake 視窗先打開（導覽、功能搜尋、快捷鍵說明都會先叫出來）。
    啟動時上次停在 Flake：主視窗先放 `state["main_instrument"]`，再打開 Flake 視窗。暖身（_warm_pages）跳過整頁的頁面。
    `perf_budget.json` 拿掉 Flake（不算主視窗切頁）。selftest：`_geo` / `_minsize` 改主視窗大小時 Flake 視窗一起改（最小視窗、縮放的版面檢查照樣包含 Flake）；
    `_gui_warm` 改測主視窗的頁面＋Flake 暖身不開視窗；切回機台頁的檢查改成 `main_page`；新的 `_gui_v0640_flakewin`
    （打開、主視窗不動、快捷鍵複製、page_of_event、點哪個視窗、✕ 藏起來、reveal 自動打開、記位置、主視窗換頁時 Flake 留著）。
    已知：Flake 裡的開檔、另存視窗的 parent 還是主視窗（Windows 會把主視窗一起帶到前面），之後可以改成 flake_win。
  - `_foreground_on` 只在 Windows 做：雲端 Mac 切「最上層」之後，分析筆記小視窗的 Ctrl+Z 收不到（c0692ff 的 Mac 沒過）。
  - a4557a5 雲端沒過三件：① 文字結果的自動捲軸在捲動回呼裡收起來 / 排出來互相擠（Linux 150%、Mac 畫面停不下來，`set_` 一直被叫）→ 改成 `_AutoBar`：
    回呼只會排出來，`set_text` 換新內容時 `reset()` 先收；② Windows「切換後畫面上看到的是這一頁」的檢查時主視窗是最上層、蓋住 Flake 視窗
    → 檢查 Flake 那一下把 Flake 視窗放到最上層；③ `_gui_v0640_flakewin` 設的視窗比最小視窗小（被撐大）→ 用最小視窗 +20 / +10。
  - 588de69 雲端：Mac 一開軟體就停不下來（cjk_wrap 一直重排）：藏著、沒給大小的 Flake 視窗會跟著內容要的大小變 → 換行的字變窄 → 視窗再變窄…；
    `_build_flake_win` 一開始就給 `default_window` 的大小。Windows `_gui_v0440`「矮的時候清單要少幾列」沒過，先在訊息裡多印 Flake 視窗狀態、右欄大小找原因。
  - 0453ad0 雲端：Mac 還是停不下來 → 藏著的時候 `full_host` 不 pack 進 Flake 視窗（和以前 place_forget 一樣完全不排版），`_show_flake_win` 才 pack、
    `hide_flake` 再 pack_forget。Windows 的原因找到了：Flake 自己的視窗沒有主視窗的切換列、狀態列，同樣 480 高右欄有 452 px、清單放得下
    → 測試多量一個 400 高。
  - db13eda 雲端 Windows（三台）、Linux（四台）都過了：每頁元件數 Etching 97→76、PPMS / SQUID 93→69、Raman 112→74（雲端 Windows），
    `perf_budget.json` 跟著降；Flake「切過去」= 拉到前面 2 ms。Mac 一開軟體還是停不下來（cjk_wrap），`_stuck_info` 多印「一直被碰的元件」找是哪一塊。
  - 46ec681 的 Mac 診斷：一直被碰的是中欄「還沒有檔案」那一塊（FilePanel 的說明 Label ×4648、`_fit_empty` ×182）：試排各層時暫時換說明文字，
    按鈕列被挪動位置也收到 <Configure> → after_idle 再排 → 一直來回（以前就有的問題，這次 Mac 的中欄高度剛好落在會試到第 2 層的範圍）。
    `magic/gui/files_panel.py`：`_sized()` 只有大小真的變了才重排、`_fit_busy` 防重入。
  - 107b700 的 Mac 還是停不下來，這次被碰的是左欄、中欄、右欄開始卡片各一個會換行的字＋中欄的 Paned：三欄寬度互相擠。
    原因：③ 新的 Canvas（HeadCanvas、CardFlow、ButtonFlow）沒給寬度，Tk 預設要 10 cm 寬，把右欄要的寬度撐大；
    Mac 視窗只有 1024 寬（三欄最小加起來 1180）時，三欄寬度跟著換行一直重分。→ 三個 Canvas 都 `width=1`（靠 fill="x" 撐開）。
  - c013ace 的 Mac 還是停（其他 7 台都過）；`_stuck_info` 加「一直收到的視窗事件」：中欄 FilePanel 上面幾列每 80 ms 收到一次一樣大小的 <Configure>
    → 是中欄上下分割 `Paned.keep_first_fitting` 在 Mac 1024×680 時一直 `set_sash`（下面那格擋著、移不動），每設一次整欄重排又觸發 <Configure>。
    `magic/gui/widgets.py` `_fit_first` / `_fit_second`：同樣的（目前位置、目標、高度）設過一次就不再設。
  - 之後幾次 Mac 診斷（`_stuck_info` 多了：呼叫鏈、一直收到的視窗事件、大小 / 位置一直在變的元件）：不是無限迴圈，
    是開軟體後「暖身」還沒顯示過的頁面（每 600 ms 一欄）在雲端 Mac 每一步都排很久，事件一直沒停超過 8 秒。
    其中右欄新的畫布在還沒排版時用猜的寬度（200）先畫一次（標題兩行、按鈕兩列），排好後又變一行，多了一輪整欄重排。
    → `canvas_bars` 三個畫布、`ParamPanel` 在 `winfo_width() <= 1`（還沒排版）時不畫，等 <Configure> 再畫。
  - f5f4d91 Mac 還是一樣（一直在動的都是「正在暖身的那一頁」的元件、`update_idletasks` 來自 `_warm_pages`）→ Mac 不暖身
    （`App._warm_pages` 在 aqua 直接 return；`_gui_warm` 測試時用 `app.warm_on_mac = True` 打開測完再關）。暖身是為了 Windows 第一次切頁不用等，Windows / Linux 不變。
  - 028702b Mac 不暖身之後還是停：這次幾乎沒有 Python 在跑、也沒有版面在變，1.5 秒 24000 個 Tk / 系統內部事件 → 是 Mac 上那個藏著的第二個視窗
    （Flake 獨立視窗）。改成：**Mac 的 Flake 還是蓋在主視窗三欄上面**（`App.flake_win = None`、`full_host` 在 body 裡、`_show_full` 放回來、
    暖身照舊），Windows / Linux 才是獨立視窗；`page_of_event` 認得 full_host 裡的元件；`_gui_v0640_flakewin` 在 Mac 只測切過去切回來。
    Mac 不暖身那一段拿掉（恢復原本行為）。
  - f8abcce：Mac 不再停了；剩參數表測試（點值那一格）沒過：雲端 Mac 軟體不在前景，輸入框拿不到焦點 → 60 ms 後當成「離開欄位」收起來。
    `ParamPanel._focus_out`：焦點離開整個軟體（`focus_get()` 是 None，例如切到別的程式）時輸入框留著；測試改成分開檢查、等輸入框排出來。
  - 71f3df6 雲端 8 台全部通過（Mac 也過了）。②③④ 做完，拿掉最上面「進行中」那一行。
  - 2cd78df（只改 worklog）雲端 Mac 偶爾沒過「分析筆記 Ctrl+Z」（c0692ff 也出現過，和這次的改動無關：雲端 Mac 軟體不在前景時焦點沒到小視窗）
    → 測試改成 `focus_force`、等焦點真的到了再按（`_gui_notes`）。
  - 3aaea37 雲端 Mac 又偶爾沒過另一項（點「厚度（OM 顏色）」後「◐ 估厚度」看不到；71f3df6 同樣的程式有過）：Mac 的 `_upd` 不呼叫 update()，
    剛排出來的按鈕要等一下才 mapped → 先確認那一段打開了，再 `pump` 等按鈕排出來。
  - ef3e08d、f951da4：小標題已經 mapped，模擬的點擊還是沒效果（log：「焦點：沒有（軟體不在最前面）」）→ 雲端 Mac 軟體不在前景時 Tk 會丟掉模擬的滑鼠點擊；
    只有在 Mac、而且軟體不在前景時，確認小標題有綁點擊後直接照綁定做（Windows、Linux 照樣用模擬點擊測）。
- **第 10 批（使用者 12/15 09:12 貼回「可改進的地方」整份：v0.64.0 還沒收，併進同一版）**
  - Flake 的小視窗掛在 Flake 視窗上：新的 `magic/gui/dialog_owner.py`（App 建好後 `install(app)`）。不改幾十個呼叫的地方，
    改 tkinter 的 `commondialog.Dialog.show`（messagebox / filedialog / colorchooser）、`simpledialog.Dialog.__init__`、`Wm.transient`：
    parent / master 是主視窗（或沒給）而且焦點在 Flake 視窗（焦點不在軟體時看 `app.current` 是不是 Flake）→ 換成 `app.flake_win`；
    其他情況照原本的。Mac（flake_win None）不做事。`tests/test_dialog_owner.py`、`_gui_v0640_flakewin` 測 transient。
  - 「⇆ 並排」（Flake 左欄最上面，`App.place_side_by_side`）：`monitors(root)`（Windows 用 EnumDisplayMonitors / GetMonitorInfo 拿每個螢幕的工作區）；
    有第二個螢幕 → Flake 放到離主視窗最近的另一個螢幕、填滿；一個螢幕 → 主視窗左半、Flake 右半（比最小寬度 1100 窄就各用最小寬度、疊一點）。
    `_set_outer` 扣掉標題列和邊框。按鈕巡一遍（`_gui_buttons`）把它換成不做事（不然會搬主視窗）。Mac 按了只說明。
  - 參數表改過的值：名稱粗體＋「↺」（`ParamPanel._draw_reset`、`reset_one`、`is_changed`、`reset_box`；hit 的種類 "reset" 放在 boxes 最前面）。
  - 收更新報告：Windows / Linux 的「各頁切換中位數」不含 Flake，另外寫「Flake 拉到前面：N ms（最慢 …）」；`perfhist.LABELS` 加 `flake_raise`（和上一版比較）；
    `updater._REPORT_BLOCKS` 加「Flake 拉到前面」。
  - 「圖標題與樣式」三列改畫布：`canvas_bars.FormFlow`（`figure_panel._build_style_bar`：`bar.row()` 代替原本的 `Flow`，其餘建元件的程式不動）。
    每一組（group）是一個不排出來的 Frame，畫布照組裡元件的樣子畫（Label、Entry / Combobox / Spinbox 的值、勾選、按鈕；大小用 reqwidth、pack 的 padx）。
    滑鼠移到哪一組 → `activate(g)` 把那一組 Frame 用 create_window 放上去（真的元件、說明、Return / 離開欄位都照舊）；移開、沒在打字、沒開選單
    （`_busy_in`：焦點在組裡、有 grab）→ 收回來重畫。一次只有一組真的排出來。變數有 trace → 重畫；`flash_region` 會放上那一組（導覽指 `@right.size_cb`）。
    selftest `_gui_03` 打開樣式列時檢查：每一組都畫出來、平常沒排真的元件、滑鼠移上去才放、一次一組、flash 會放上。
  - 檔案列上面兩行改畫布：`canvas_bars.FileHead`（標題＋圖示、小標籤 `chip`（和 Chip 一樣 set / cget）、按鈕第 1 行 ?、第 2 行
    選資料夾 / 選檔案 / ↻；路徑從前面省略、滑鼠停上去看完整路徑）。用在量測頁的 `FilePanel`（`self.head`、`self.count = head.chip`，
    `folder_lab` / `_folder_tip` 拿掉、`_show_folder` 改成 `head.set_path`）和 AFM 左欄（`afm_page`：含 ◷ 最近）。
    `recent.py` 的彈出選單：按鈕沒排出來時從畫布上畫的位置彈出。selftest `_gui_v0640_filehead`。
    Samples 左欄（樣品清單、搜尋、狀態下拉，45 個）這次沒動：大多是真的要操作的清單和輸入框。
  - 7716d40 雲端：Linux 四台其他都過，只有「介面流暢度」`NameError: app`（`perf()` 裡拿不到 app → 改用 `_CUR["app"]`）；
    1ab37bf 的 Mac 又是模擬點擊被丟掉（Flake「▸ 新的 contact 陣列」那一列）→ 和小標題一樣：先等排出來；Mac 不在前景時照綁定做。
  - d899389 雲端 8 台全部通過。雲端 Windows 每頁元件數：PPMS / SQUID 69 → 59、Raman 74 → 64、AFM 104 → 90（Etching 76、Samples 101 沒變），
    `perf_budget.json` 跟著降；「Flake 拉到前面」2 ms（最慢 20 ms）。第 10 批做完，拿掉「進行中」那一行。

## v0.63.0（接在 pending 522d7a8 = v0.62.0 後面）
使用者 12-11 12:42：照建議做「待送清單＋自動補送＋離線時用本機副本」、沒網路跳過檢查更新、⚙ 設定加「離線模式」
（原因：常在外面網路不穩；軟體分析本來就在本機，會連網的只有檢查更新、Google Sheet / 試算表同步、團隊設定）。
- `magic/core/offline.py`（新，只用標準函式庫）：`online()`（連 Google 443 埠試一下）、`is_network_error(e)`（順著例外原因找：
  URLError、逾時、連線錯誤、5xx / 429、「連不到」這類字）、`set_forced` / `forced`（離線模式，整個軟體共用）、
  `Outbox`（JSON 待送清單，寫到一半當機不會壞）、`flush`（照順序送；網路的錯 → 停下來留著；其他錯 → 標「送不出去」不自動再送）、`Backoff`（1 → 2 → 5 → 10 分鐘）。
- `magic/gui/offline_sync.py`（新）：`OfflineSync`（app.offline）右上角「☁ N 筆待送」（`_tip_label = "☁ 待送"`；窄視窗只顯示 ☁ N）、
  有待送才在背景檢查網路 → 送蝕刻紀錄的待送清單（`%LOCALAPPDATA%\MagicTool\outbox\etch_sheet.json`）→ 樣品頁 `sync_many`（pending / error，衝突的不動）、`sync_journal`；
  `queue_etch`：還沒送的新增之後又修改 → 直接改那一筆，又刪除 → 直接拿掉；`OutboxDialog`（清單、⇪ 現在送出、✕ 移除送不出去的、離線模式勾選）。
- `magic/etching/gsync.py`：`read()` 讀到就存副本（`data_dir()/cache/etch_sheet.json`，同一張表才用）、讀不到或離線模式 → 用副本，
  「從哪裡讀的」寫「離線副本 12/10 15:30」；`read(allow_cache=False)` 給 ☁ 同步比對用（不拿舊副本比對、避免重複上傳）；
  `append_if_missing`：補送前先看 Record ID 在不在（上次其實送到、只是沒收到回應就不重送）。
- 寫 Google Sheet 的三個地方（`etch_wizard` 新增 / 修改、`records_panel` 刪除）：離線模式 → 直接排隊；網路的錯 → 排隊＋狀態列寫「沒有網路：…排進待送清單」；其他錯照舊。
- `samples_page`：離線模式時存檔不馬上寫試算表（留「待寫入」）、日誌不送；`_update_sync_btn` 順便更新右上角 ☁。
- `app.py`：離線模式時不自動檢查更新、不查 pending（手動按檢查更新 / 收更新照樣可以）；`_fit_header` 縮放時 ☁ 跟著換短字。
- `settings_dialog`「外觀」多「離線模式」勾選（和自動檢查更新放同一格）。`guide.py`：TIPS（App「☁ 待送」、OutboxDialog）、NEW 0.63.0、
  功能搜尋「離線模式、待送清單」、DIALOG_OPEN；`help_cards` Etching 加「沒網路的時候（離線）」；README 一段。
- 測試：pytest `tests/test_offline.py`（待送清單、網路錯誤判斷、補送順序、Backoff、離線副本、append_if_missing，全部不連網）；
  GUI 自我測試 `_gui_v0630`（假的網路檢查和送出：排隊合併、沒網路標離線、離線模式不送、關掉馬上送、送不出去可移除、待送清單排版、設定勾選）。
  自我測試開的 App 一律 `app.offline.probe = lambda: False`（不真的連網）。
- 這個雲端環境沒有 tkinter：GUI 測試只在雲端 CI 跑。
- 還沒做：樣品頁沒打開過時不會補送樣品紀錄 / 日誌（要等樣品頁開過）；Sample Tracking 試算表的「從試算表匯入」沒有離線副本。
- 第一次推 pending（c2ea3a0）雲端沒過：① 每張說明卡片都要有「帶我走一次」→ `card_tours.py` 加「沒網路的時候（離線）」三步（☁ 沒顯示時改指 ⚙ 設定）；② 125% / 150% 上方工具列縮起來，☁ 只寫「☁ 1」→ `badge_text(compact=False)` 拿完整的字，自我測試改看完整的字。
- **和 LowTempAnalysis 共用離線模式開關、狀態列常駐網路狀態、檢查更新離線說明、收更新先看網路**（另一個對話，使用者 12-11 12:46
  同一個要求；接在 c2ea3a0 後面，沒有重做待送清單）：
  - 共用 `yeep_core/netstate.py`（正本；LowTempAnalysis 的 `lta/core/netstate.py` 一模一樣）：`is_offline_error`、`probe`、
    `offline_mode` / `set_offline_mode`（`%LOCALAPPDATA%\Yeep\network.json`，只改 offline；`YEEP_NETWORK` 測試用）、`state_text`。
  - `gui/offline_sync.py`：`set_mode(on, share=True)` 也寫共用的開關；開軟體、每次 `tick` 先 `_adopt_shared_mode()`（LowTempAnalysis 改了就跟著）。
    `status_text()` / `refresh()` 更新狀態列右下角常駐的 `app.net_lab`（「☁ 已連線 / 離線 / 離線模式・N 筆待同步」，點一下開待送清單）；
    沒待送時開軟體後 `_probe_once()` 看一次網路（之後不連網，只數數）；檢查更新的結果也會更新 `net`。
  - `app.py`：檢查更新沒網路（`info["offline"]`）→ 狀態列「☁ 離線中，連上網路再自動檢查（檢查更新）」，每分鐘 `_retry_update_when_online`
    （離線模式就不試），回來了自動再檢查；手動按時說「不用再按」。
  - `updater._receive`：origin 在 github.com 上時先 `net_ok`，沒網路 → 「現在離線，連上網路再收」，什麼都不動。
  - selftest `main` / `run_only`、`tests/conftest.py` 把 `YEEP_NETWORK` 指到暫存（不動使用者電腦上的開關）；`_gui_v0630` 加共用開關、
    `net_lab` 的檢查；pytest `tests/test_netstate_shared.py`、`tests/test_shared_code.py`（加 netstate）。
  - LowTempAnalysis 同時做了（v2.49.0）：離線模式、狀態列常駐網路狀態、Telegram 先存本機、收更新先看網路。
- 接在另一個對話的 34937c5（共用離線開關、狀態列常駐 ☁）後面：雲端 Linux 150% 沒過——上方工具列縮起來時已經滿了，右上角 ☁ 被 pack 擠掉（沒顯示）。改成：上方工具列縮起來時不放右上角 ☁（`badge_text` 回空字串），改看狀態列右下角常駐、可以按的 ☁；`_want` 記「應該要有 ☁」，縮起來時才多 / 少 ☁ 就調整 `_full_need`（不會一直縮放切換）。自我測試 `shows()`：縮起來時看狀態列那一句。
- 使用者 12-11 13:52 收更新沒過「介面流暢度」：Samples → Flake 173 ms（門檻 150；重量 4 次取最快還是 173；v0.61 是 135）。
  切換路徑上的程式從 v0.61 以來沒改，是 Flake 頁本來就在邊緣（整頁 131 ms / 199 個元件，每個約 0.6 ms）。沒有放寬門檻，改成少排元件：
  - `magic/gui/canvas_rows.py`（新）：`StepList`（左欄 5 個步驟，原本 Frame + 4 Label × 5 = 25 個元件 → 1 個 Canvas；字放不下副標題自動縮短 …）、
    `TabStrip`（工具列分頁名稱，原本 Frame + Label + 底線 × 5 + 外框 = 16 個 → 1 個；滑鼠停上去說明每一頁有什麼）。
  - `flake_ribbon.Ribbon`：`self.strip = TabStrip`、`self.tabs` 變成 {key: 名稱}；`check_height` 只看 strip。
  - `flake_page`：`step_list.paint()` 取代 `step_btns`；檢視頁 6 個顯示勾選 → 「◉ 顯示 ▾」（`vis_menu`，同一組 `vis_vars`；選單列「顯示」本來就有）。
  - 合計少約 44 個元件（約 25 ms）。TIPS / NEW 加「◉ 顯示 ▾」。這裡沒有 tkinter，實際毫秒數要看雲端和收更新。
- 使用者 12-12 01:15 收更新又沒過「介面流暢度」：這次 Flake 不是最慢了（上一個修正有效），換成 SQUID → Raman 161 ms，中欄 70 ms / 82 個元件。
  雲端剖析切到 Raman 時 Python 只花約 10 ms（三次合計），其他都是 Tk 自己排版、重畫 → 一樣靠少排元件（使用者 01:20 同意）：
  - `params_panel.ParamPanel._row`：bool 參數只建一個 `ttk.Checkbutton(text=名稱)`（跨兩欄），`labels[k]` 就是勾選框本身（`_show_adv` 用 set 去重）。
    Raman 每個分析 3–6 個 bool → 少 3–6 個；PPMS / SQUID 也受惠。
  - `page.py`：Raman「光譜工具」4 個按鈕排進同一個 `bf` WrapRow（新小標題「光譜工具」，一樣可以收起來），不再自己一個 WrapRow（少外框和列）；`_p_tf` 不再設定。
  - `flow_strip.FlowStrip`：「處理流程」標題＋5 格 → `canvas_rows.ChipFlow`（一張畫布，放不下自動換行、點一格跳到設定，滑鼠提示列出每一步）；`refresh_steps` / `jump` / `text` / `save_b` / `load_b` 不變。
  - 註：原本提的「參數表每列少一層外框」不用做——ParamPanel 本來就是標籤和輸入框直接排在同一張表格。
  - 預估 Raman 中欄少約 12–15 個元件（約 10–13 ms）；實際數字看雲端和收更新。
- 使用者 12-12 12:09–12:11：蝕刻計算要一眼看到答案（蝕刻率、有沒有蝕穿、吃穿多少），旁邊可以摺疊的計算方法與過程；
  加上上一輪提的三項（每頁元件數清單、別頁超標照同樣方法修、蝕刻動畫重量）；學 Tallomi「不打斷已經在跑的測試」。
  - `etching/model.py`：EtchResult 多 `through_tol`、`overetch`（蝕穿後往下吃的 nm = 量到的深度 − T）、`t_through_est`、`r_mat_est`
    （有 r_SiO2 才估：多吃的時間 = overetch / r_SiO2 → t* = t − 那段時間 → r ≈ T / t*；只顯示，紀錄還是寫下限）、`is_stack`；
    `_overetch()`、`summary_tiles(res, 材料)`（結果卡三格的字和顏色）、`process_lines(res, 材料)`（①量法 ②數字 ③代入 ④蝕穿 ⑤注意）。
  - `gui/etch_result_card.py`（新）`ResultCard`：精靈下面、`MethodsView`（∑ 計算過程）最上面「答案」都用它；複製全部也多了過程文字。
  - `gui/etch_wizard._build_bottom`：結果卡 ＋ 小字 ＋ 檢查 ＋「▸ 計算方法與過程」（`set_process` / `toggle_process`，
    記在 state `etch_process_open`，打開時放在結果卡右邊不佔填表高度）；`self.big` 指向卡的蝕刻率那格（舊測試、導覽沿用）。
  - TIPS / NEW：EtchWizard「▸ 計算方法與過程」。pytest `tests/test_etch_summary.py`；GUI 自我測試在精靈那段加卡片、打開過程、蝕穿三種排版檢查。
  - `selftest.widget_rank` / `WIDGET_WARN = 150`：報告多「元件最多的 5 頁」（只提醒）；`updater._REPORT_BLOCKS` 收進報告。pytest `tests/test_widget_rank.py`。
  - 蝕刻動畫：第一次最長一格超過 100 ms × 倍數 → 自動重量一次，取比較好的那次（兩次都超過才算沒過，門檻不變；使用者同意）。
  - `test.yml`：`cancel-in-progress: false`（正在跑的不取消，新的排隊）；CLAUDE.md / AGENTS.md 加「不打斷已經在跑的測試」一節。
    收更新先重跑上次沒過的本來就有（v0.46 `quick_rerun`）。
  - 雲端 Linux 125% / 150% 第一次沒過：縮到最小時「計算方法與過程」只分到 12 px（結果卡先排、把寬度吃掉）→ 過程那一塊改成 side=right、`before=左邊` 先分到寬度，標題 fit_label。
  - 雲端 Linux 舊電腦（980×640 最小）沒過：底下變高，左邊「▶ 播放蝕刻」那一列被擠掉 → 底下變矮：SiO2 / 時間那一行拿掉（結果卡已經有；只有量光阻時才出現，沒字就收起來 `_show_small`），檢查只列有問題的（最多 3 條），都過就一行「✓ N 項檢查都通過」。
- 使用者 12-12 13:03 收更新（先重跑上次沒過的那一輪）沒過排版：1101×664 樣品頁「☰ 看板」被切掉（高 16 < 27）、左欄很擠時「✓ 沒有待確認」被切掉（26 < 37）。
  樣品頁從 v0.61 以來沒改；左欄是固定的上半部（標題、根目錄、按鈕、搜尋）＋可以縮的清單＋下面三列按鈕，
  根目錄那一格會把完整路徑換成兩三行（測試用的暫存路徑、實際的 SynologyDrive 路徑都很長）→ 下面的按鈕被擠。修法：
  - `core/pathtext.fit_path`（新，pytest `tests/test_pathtext.py`）：放不下就從前面拿掉幾層 →「…\\01 Name\\00 Samples」；
    `samples_page._fit_root`：根目錄一律一行（跟著欄寬重算），完整路徑放滑鼠提示。
  - 「☰ 看板」加 compact="☰"：左欄窄時只留圖示，不換到第二行。
- 使用者 12-12 13:06（雲端測樣品頁排版修正時，不打斷、同時做）：
  - `etching/store.through_state(row)`：through / ok（有蝕刻前厚度）/ 不知道；`records_panel`「蝕穿」欄移到 # 後面，✓ / ⚠，
    蝕穿那一筆 R_材料寫「≥ …」、整列橘色（tag through）。
  - `etching/rates`：只有蝕穿紀錄的格子 → `bound_cell`（status "bound"：最大下限、`estimate_true_rate` 用 Raw inputs 重算 r_mat_est 取中位數）；
    `cell_text`「≥ 1.33（3，只有下限，估約 …）」、`cell_detail` 建議縮短時間補量；`to_frame` 多「估計」欄；`gui/etch_rates` 說明和計數。
  - `model.result_text` ＋ 精靈「⧉ 複製結果」（TIPS / NEW）；∑ 計算過程的「複製全部」本來就會帶過程。
  - pytest `tests/test_etch_through.py`；GUI 自我測試：精靈複製（剪貼簿）、紀錄表 ✓。
- **離線的後續 6 + 4 項**（另一個對話，使用者 12-12 13:11「可以更新了」；接在 8aa4954 後面，沒動別的功能）：
  - 手動送出規則和 LowTempAnalysis 一樣：離線模式開著按「⇪ 現在送出」也送一次（`core/offline.allow_for(秒)`：這段時間 `forced()` 是 False，
    `online()` 也看 `forced()`；`OfflineSync.send_now` → `allow_for(120)` → `tick(manual=True)`，送完還是離線模式）。以前是「先關掉離線模式才會送出」。
  - ⚙ 設定 → 外觀的「離線模式」：其實 v0.63 一開始就有（上一輪回覆說沒有是看錯了）；這次只把說明改成新的規則、打開時先讀共用開關
    （LowTempAnalysis 剛切換也對得上）。README、help_cards、card_tours、guide 的說法一起改。
  - 共用的待同步摘要 `yeep_core/sharedqueue.py`（新，正本；LowTempAnalysis 一模一樣的 `lta/core/sharedqueue.py`）：每個軟體把還沒送出的寫成
    `%LOCALAPPDATA%\Yeep\queues\<magic|lta>.json`（種類、時間、一句說明，不放內容），另一個軟體讀得到。
    `OfflineSync.summary_items` / `_share`（refresh 時，內容變了才寫）；OutboxDialog 下面列出 LowTempAnalysis 排隊的（只能看）。
  - 恢復連線提示：`_done` 發現上次是離線（或你按的）而且有送出 → `flash("已連線，補送 N 筆")`，狀態列右下角約 8 秒後回到常駐的字。
  - 排太久提醒：蝕刻紀錄排超過 7 天 → 狀態列提醒一次（`sharedqueue.remind_due`，同一批只提醒一次，記在 `queues/magic.remind.json`）、
    清單上面寫「⏰ 有 N 筆排了超過 7 天還沒送出」、右下角 ☁ 變黃。
  - 說明對照介面 `yeep_core/helprefs.py`（新，共用）＋ GUI 自我測試 `_gui_help_refs`：掃 `magic/` 原始碼裡「⚙ 設定 → 分頁 →「選項」」，
    打開設定視窗收集每個分頁的字，分頁不存在或選項找不到就失敗（`selftest.widget_texts`）。
  - CI 互相比對共用指紋：`tools/check_shared_remote.py`（兩個 repo 一模一樣）讀對方 repo main / pending 的 `docs/shared-code.md`，
    自己這份的指紋要和其中一個一樣；對方還沒有這個模組就略過；讀不到只提醒。`test.yml` Linux 那一台跑。
  - 測試：pytest `tests/test_sharedqueue.py`、`test_shared_code.py`（加 sharedqueue、helprefs）；`_gui_v0630` 加：摘要、7 天提醒只一次、
    清單看得到 LowTempAnalysis、離線模式下按現在送出會送且還是離線模式、恢復提示。
  - LowTempAnalysis 同時做了（v2.50.0）：📋 待同步清單、Telegram 最多 200 則（多的合併）、恢復提示、7 天提醒、說明對照介面。
- 使用者 12-12 14:15：研究日誌貼上蝕刻結果、速率總表每一筆的估計、樣品頁左欄矮時收進「⋯」。
  - `fab/journal_link.etch_entry`：kind `etch_result`（KIND_EXTRA「蝕刻結果」；只在 Magic Tool，yeep_core 的日誌格式沒改）：
    raw = 一行摘要、note = `model.result_text` 整段、result = 主要數字、params = 紀錄編號 / Record ID / 日期 / 配方。
  - `gui/journal_window`：「⇣ 貼上蝕刻結果…」→ `PickEtchDialog`（樣品下拉、蝕刻紀錄最新在上、⚠ / ≥）→ `add_etch`（`store.record_result` 重算；
    舊格式說原因）→ `save_note`；`etch_records(app)`：蝕刻頁的 df，沒讀過就讀本機 CSV；雙擊 etch_result → `EtchResultView`（全文、⧉ 複製）；
    種類篩選「狀態 / 結果」含蝕刻結果。TIPS / PARENT / DIALOG_OPEN / NEW。
  - `etching/rates.bound_cell`：`ests`（每一筆的估計，算不出 = None）、`spread`（(最大 − 最小) / 中位數）；`cell_detail` 列每一筆、20% 判斷穩不穩、寫出假設；
    `gui/etch_rates.show_cell` 歷史清單最後一欄寫「≥ 下限；估約 …」。`estimate_true_rate` 改用既有的 `store.record_result`（算不出來回 (None, 原因)）。
  - `gui/samples_page`：`more_btn`「⋯」（標題列）、`_fit_left` / `_left_need`（含藏起來的圖例，避免來回切換）/ `set_left_compact` / `more_menu`
    （選資料夾、最近開過的、重新掃描、樣品設定）。自我測試 `_gui_samples_left_fit` 檢查收起來、選單、放回來；`_gui_v0540` 測貼上蝕刻結果。
  - pytest：`tests/test_etch_through.py` 多每一筆估計、日誌那一筆。
  - 雲端 Windows / Mac 第一次沒過：「⋯」放在標題列會擠到樣品數「9 / 9 個（6 有資料夾）」→ 改放在搜尋那一列（擠的是可以伸縮的搜尋框）。
  - 第二次：「⋯」排在搜尋框後面，被擠到只剩 16 px → 搜尋列改成狀態下拉 side=right、搜尋框最後排（縮的是搜尋框），「⋯」用 before=搜尋框 先分到寬度。

## v0.62.0（接在 main e72d010 = v0.61.0 後面）
使用者 12-11 01:33：自我測試結束列最慢的 5 項；收更新顯示預計還要幾分鐘。（01:29 也說：已經跑過的不用每次重跑 →
同一個 commit 雲端只跑一次，寫進 CLAUDE.md / AGENTS.md 的發佈流程。）
- `magic/selftest.py`：`_ETA`（計時堆疊）、`_timed_gui`（所有 `_gui_xxx(app, …)` 在檔案最後由 `_wrap_gui_tests` 包上計時，
  巢狀的外層扣掉裡面的時間）、`Report.check` 也計時（`rep.timed`；先重跑上次沒過的那個 Report 不算）。
  `slowest(rec, 5)` → 主程式最後印「最花時間的 5 項（不含裡面其他測試的時間）」；測試全過、不是雲端時 `save_times` 存
  `selftest_times.json`（真正的設定資料夾），下次 `load_times` → 開始時寫上次幾分鐘、跑的時候最多每 45 秒印一行
  「…測試進行中（剛做完：…）預計還要約 N 分鐘」（`eta_minutes`：上次總時間扣掉這次做完的那些項目上次花的時間 × 這次的速度，0.5 ～ 2 倍）。
- `updater._REPORT_BLOCKS` 加「最花時間的 5 項」（收更新報告會抄）。
- pytest `tests/test_selftest_times.py`。
- 另一個對話（LowTempAnalysis 那邊）同一時間收到同樣的要求，也寫了一份計時；發現這裡已經做好（efd48ae）就丟掉自己那份，
  只補上這邊沒有的：
  - `selftest.run_only(keywords)` / `python -m magic selftest --only 蝕刻,v0600`：開發途中只跑名字含關鍵字的 `_nongui_checks`
    和 `_rerunnable()` 裡函式名或說明含關鍵字的 `_gui_` 測試（`_quick_gui` 開一次軟體只跑那幾個）；程式載入、合成資料一定跑。
  - CLAUDE.md / AGENTS.md「開發途中的測試」：先跑相關的、一批做完再推、最後一版一定整套跑（和「同一個 commit 雲端只跑一次」一起看）。
  - pytest `tests/test_selftest_only.py`。
- 第二批（v0.62.0 續，接在 pending 57c9fd0 後面；使用者 12-11 01:59）：
  - 自我測試加快：`_sweep_buttons` 每按一下原本 `pump(lambda: False, 0.03)` 固定等 30 ms（Flake 按 335 下 ≈ 10 秒）→ 改 `_upd(root)`；
    按鈕用 `find_one`：第一次找到的按鈕還在、看得到、字沒變就直接用，不然才重找整頁（原本每按一下都 `find()` 走整頁）。
    `_gui_v0430` 第二個視窗的固定 0.4 秒改成等它出現。v0.43（54 秒）大部分是真的在算（即時規則檢查、3D、剖面），沒有亂改。
  - 整個收更新還要多久：`updater.local_test_minutes`（`selftest_times.json` 的 total + 0.5 分鐘發佈）、`cloud_minutes_in`（從
    「還剩 …（約 N 分鐘）」取數字）；`_receive` 查完雲端先寫「預計整個收更新還要約 N 分鐘」，等雲端的每一行加「整個收更新還要…」，
    雲端通過的提醒寫你電腦上的測試約幾分鐘（原本寫死約 3 分鐘）。
  - 同一版不用重測：`publish` 自我測試通過、資料夾乾淨 → `mark_tested(HEAD)` 存 `selftest_passed.json`；下次 `publish` 時
    HEAD 一樣、資料夾乾淨、14 天內 → 跳過自我測試（印出哪一版、哪時候測過）。只認同一個 commit 在同一台電腦測過，沒有放寬「沒測過不能發佈」。
  - pytest：`tests/test_selftest_times.py` 加 `test_already_tested_and_receive_eta`。
- **計時抽成共用的 `yeep_core/testtiming.py`、`--list`**（2026-12-11 02:00 使用者要求，接在 57c9fd0 後面）：
  - efd48ae 寫在 `magic/selftest.py` 裡的計時（`_ETA`、`eta_minutes`、`eta_text`、`slowest`、`load_times` / `save_times`、`_timed_gui`）
    搬到 `magic/yeep_core/testtiming.py`（`new_state` / `reset` / `begin` / `end` / `timed` / `lap` / `summary_lines`…），
    selftest 裡的名字保留成呼叫它的薄包裝（`tests/test_selftest_times.py` 不用改）。結束時的「最花時間的 5 項」改用 `summary_lines`
    （多「佔幾 %」；第一行還是「最花時間的 5 項」開頭，收更新報告照樣抄得到）。
  - LowTempAnalysis 複製成 `lta/core/testtiming.py`（一模一樣）；記在 `docs/shared-code.md`，`tests/test_shared_code.py` 比對指紋。
  - `selftest.list_items()` / `python -m magic selftest --list`：列出 `_nongui_checks` 的名稱和 `_rerunnable()` 的 `_gui_` 測試（附說明、上次花多久）。
  - `docs/core-modules.md` 加一列。pytest `tests/test_selftest_only.py::test_list_items_names`。
  - pending 73429b1 的雲端「Linux」沒過在「Linux 顯示環境」：那一台拿到 Ubuntu 26.04，`apt-get install python3-tk` 找不到套件（其他 Linux 台還是舊映像所以過）。
    `.github/workflows/test.yml`：不裝 python3-tk（系統 Python 用的，我們用 setup-python 的 Python），`tk` → `libtk8.6` → `tk8.6` 依序試，
    最後用 xvfb 實際開一個 Tk 視窗確認。沒有放寬任何測試。

## v0.61.0（分支 claude/v0610，接在 main 4fe9c27 = v0.60.0 後面）
- v0.60.0 發佈時沒有包含上面最後一筆「AI 連線的自我測試挑有電阻欄的檔」（1892f44），所以這筆改成 v0.61.0 送出。只改自我測試。

## v0.60.0（推到 pending，等使用者收更新）

接在 main 的 94d0c75（v0.59.0，已發佈）後面；`claude/*` 分支是之前各版的工作分支，內容都已經在 main。

- **暫存資料用完就刪**（2026-12-10 使用者要求，寫進 repo）：
  - 新增 `magic/yeep_core/tmpfiles.py`（正本；LowTempAnalysis 有一模一樣的 `lta/core/tmpfiles.py`，記在 `docs/shared-code.md`，
    `tests/test_shared_code.py` 比對指紋）：`mkdtemp(prefix)` 記下來、`remove()`、atexit `cleanup()`、
    `sweep_old("magic_")` 清掉超過兩天沒動過的殘留（只動 `magic_` 開頭的）。
  - 以前自我測試每跑一次留下約 30 個 `magic_*` 暫存資料夾（`magic_cal_`、`magic_layout_`、`magic_v0170_`… 只有少數有 rmtree），
    還有幾個沒有 prefix 的 `tmpXXXX`。全部改成 `TMP.mkdtemp(...)`（沒 prefix 的改成 `magic_t_`）；Mac 卡住時的 `magic_hang_<pid>.txt` 看完就刪。
  - `magic/selftest.py` `main()` 最後一項「測試的暫存資料用完都刪掉」：cleanup 刪不掉就失敗，並 `sweep_old("magic_")`；
    「上次沒過的還是沒過」提早結束時也 cleanup。
  - `magic/updater.py`、`magic/fab/report_ppt.py` 的暫存也改用 `TMP.mkdtemp`（本來就會刪，統一做法）。
  - `magic/gui/app.py`：啟動 6 秒後背景 `sweep_old("magic_")`。
  - `pyproject.toml`：`tmp_path_retention_policy = "failed"`（pytest 的 tmp_path 通過的就刪）。
  - `tests/test_tmpfiles.py`：建立 / 刪除 / prefix 一定要給 / 清兩天前殘留只動自己的開頭 / `magic/` 裡不能自己 `tempfile.mkdtemp`、`mkstemp`。
  - `CLAUDE.md`、`AGENTS.md` 加規則（含 Claude 在雲端或使用者電腦上測試留下的東西也要刪）；`docs/core-modules.md` 加一列。
  - LowTempAnalysis 同時記在它的 v2.47.0 worklog。
- **收更新報告另存純文字**（另一個對話，接在上面這筆後面；使用者 12-10 01:22 要求）：`updater.make_report` + `receive()`：收完（沒過或有發佈）把 receive.log 的重點寫到 `logs/收更新報告.txt`（utf-8-sig，記事本不亂碼）：結果 / 原因、每個 ✗ 那行和下面最多 14 行（錯誤訊息、traceback）、「→」「⚠」「‼」行、「和上一次比」「切換時間（ms）」「每一欄重新顯示」「Flake 細分」「切到 …」「最近一次開軟體」區塊、沒過的截圖、完整紀錄路徑。完成提醒改成「把 logs 資料夾的『收更新報告.txt』整份貼給 Claude」。pytest `test_receive_report_v060`。（這個對話也做了一份暫存清理，看到上面已經做好就不重複，只留報告這部分。）
- 雲端「Linux 125%」一次沒過（分支 claude/v0600-c）：Flake 工具列的分頁名稱「檢視 / 畫圖 / 編輯 / 量測 / 匯出」高 16 < 需要 24。前一次一模一樣的程式有過 → 時間差：分頁名稱那一塊（`Ribbon.strip`）裡面還有一層 pack，剛建好時 Tk 還沒算出它要多高，常用按鈕那一排（WrapRow）用了舊的高度，要等寬度改變才會重排。修：`Ribbon.check_height`（建好後 0.3 / 1.5 秒、每次切到 Flake 0.12 秒後檢查，被切掉就重排）；`WrapRow._verify` 發現被切掉、重算高度也沒變時整排重排（最多 3 次）。selftest `_gui_v0570` 檢查 `check_height()` 是 False。沒有放寬排版檢查。
- **⌫ 清理暫存按鈕、空的 tmp、pytest 暫存**（2026-12-10 使用者要求，接在上面兩筆後面）：
  - `magic/yeep_core/tmpfiles.py`（和 LowTempAnalysis 共用，指紋已更新）：`find_old` / `clean`（回傳 found / deleted / failed / bytes）/
    `describe`；`empty_tmp=True` 時也清「空的、名字是 Python 預設 `tmpXXXXXXXX`」的資料夾（舊版 selftest 用 `tempfile.mkdtemp()` 沒給 prefix 留下的；
    用 `os.rmdir`，裡面有東西一定刪不掉，所以不會誤刪別的程式的）。`MANUAL_AGE_S` = 1 小時（按鈕用），自動清理還是兩天。
  - `magic/gui/settings_dialog.py`「外觀」分頁：「⌫ 清理暫存」（快取下面），背景 `app.submit` → `app.post(("call", ...))` 顯示結果，狀態列也寫。
    `guide.py`：TIPS、EXTRA_SEARCH（Ctrl+K 搜「暫存」）、NEW 0.60.0。不能用彩色 emoji（test_v0400），所以用 ⌫。
  - `app._sweep_temp`、selftest 最後的清理都加 `empty_tmp=True`。
  - `tests/conftest.py`：pytest 的 basetemp = `TMP.mkdtemp("magic_pytest_")`（跑完 atexit 刪；不再留 `pytest-of-<使用者>`）。
  - 測試：`tests/test_tmpfiles.py` 加 clean / describe / 空 tmp / 剛建的不動 / pytest 暫存在 magic_pytest_；
    GUI 自我測試：設定 → 外觀按清理（假的暫存資料夾），刪 2 個、有東西的 tmp 和別的程式的留著、排版檢查。
  - 雲端「Linux 舊電腦」一次沒過（d357a44）：即時更新的測試拿「資料夾裡第一個 .dat」，慢電腦上排序不一樣時拿到沒有
    `Bridge 1 Resistance` 欄的 I-V 檔 → ColumnNotFound。改成挑有電阻欄的 .dat（和這次的修改無關，是測試本身不穩）。
- **清理暫存：先顯示有幾個可以清、超過 90 天的舊紀錄 / 舊備份**（2026-12-10 11:00 使用者要求，接在 b425480 後面）：
  - `yeep_core/tmpfiles.py`（共用，指紋更新）：`old_log_blocks` / `trim_log_blocks`（紀錄檔每段開頭是「===== YYYY-MM-DD」或
    「YYYY-MM-DD」「[YYYY-MM-DD」；只刪日期在 90 天前的段落，第一個有日期的行之前的內容留著；原地 r+b 改寫，軟體開著也可以）、
    `old_backups(folder, days, keep_newest=1)`。
  - `core/cleanup.py`：`scan(..., backup_dir=, old_days=90)` 多兩組 `old_logs`、`backups`（`default: False`、`names` 列出檔名）；
    `delete_groups()` 照種類刪（old_logs 只刪舊段落）。`gui/cleanup_dialog.py`：預設不勾的組、列出「會刪：」清單（最多 8 個）、用 `delete_groups`；
    備份資料夾 = `updater.TOOL_ROOT/_backup`（測試可用 `app._backup_dir_override`）。
  - `gui/settings_dialog.py`：按鈕列多一個「目前有 N 個可以清」（`_count_temp` 背景算 `find_old`），清完再算一次。
  - 測試：`tests/test_cleanup.py::test_old_logs_and_backups_listed_for_confirmation`；GUI 自我測試檢查 5 組、舊紀錄 / 舊備份預設不勾、數量標籤。
  - LowTempAnalysis 同時做了一樣的（v2.47.0）。

## v0.59.0（分支 claude/v0590，接在 main c8883f3 = v0.58.0 後面）
使用者 19:42 照「可改進的地方」要的兩件事：
- **範本中心：在範本上點 / 框**：第 1 步「用視野框中心」旁邊加「◎ 在範本上點中心…」→ 模式 `pick_tc`（沒有範本就提醒、取消）。
  按下拖框（沿用 boxfind 的 `_box` 預覽）→ `P.center_in_box`：整個在框裡的範本形狀（不含刪掉的）合起來的外框中心
  （框歪也是 marker 陣列的正中心）；拖不到 8 px 算點一下 → `_snap_design`（頂點 / 小形狀中心，Alt 不吸附）。
  `pick_template_center` → `P.design_to_template`（減掉範本平移）存進 `d["template"]["center"]`，可以復原；
  `_fill_layout` 更新第 1 步欄位、`_update_tips`、`zoom_sample`。範本中心放到樣品位置 → 框的那一點就對到樣品。
- **自動格點粗細**：`auto_grid_px()`（`st["auto_grid_px"]`，2 ～ 50，預設 6）；下拉「自動 3px / 6px / 12px / 24px」，
  也可以自己打「自動 10px」（`_grid_picked` 用 regex 取數字）；顯示 `自動 Npx`；下拉變寬（width 8）。
- 測試：pytest `test_template_center_pick`；selftest `_gui_v0570` 加：自動 12px（格點變粗、≥ 12 px）、換回自動、
  框 marker → 那一點放到樣品位置、第 1 步欄位跟著換、可以復原、用滑鼠在 pick_tc 模式框一次。
- 第二批（v0.59.0 續，分支 claude/v0590-b，接在 pending c39024e 後面；main 0.58.0）：
  - `StageDialog`：選項下面加「◎ 在範本上點中心…」（`apply_and_pick`：算得出位置就 `apply()`（設樣品位置、關視窗），
    再 `start_mode("pick_tc")`）。TIPS 放在 `TIPS["StageDialog"]`。
  - 框範本中心的預覽：`draw_overlay` 畫 `_box` 時，`pick_tc` 模式另外 `_draw_tc_preview`：`tc_box_preview` 用 `placed()`
    已經算好的外框（不重算形狀）找整個在框裡的形狀 → 橘色細框 + 中心十字 + 「中心（N 個）」；結果放在 `_tc_preview`
    （selftest 拿來比 `P.center_in_box`）。拖曳中是 light 重畫（只重畫動態的部分）。
  - pending 的雲端「Linux 舊電腦」排版檢查沒過一次（分支那次有過）：多選的摘要「選了 3 個…」寬 256 < 263。
    原因：總面積在背景算（`area_summary_async`），算好時把「總面積：計算中…」換成比較長的字，`fit_label` 要等下一輪才換行，
    1 顆 CPU 的機器剛好在排版檢查時算完 → 短暫被切掉。修：`flake_select.props` 的 `show_area` 換完字馬上 `lab._fit_check()`。
    沒有放寬任何檢查。
  - 雲端 Mac 一次「蝕刻動畫最多卡住 425 ms（> 400）」（平常 106 ～ 168 ms；那格 dooneevent 自己 264 ms、示意圖重畫 102 ms，
    其中建立物件 88 ms）。沒有放寬門檻，改成真的變快：`etch_schematic.Schematic.redraw` 不再 `delete("all")`，
    文字物件（Mac 上建立最慢）照「內容和設定」留著重複用（`create_text` 覆寫：池子裡有一樣的就 `coords` + `tag_raise`，
    照呼叫順序疊，畫面和整個重建一樣），其他圖形照舊重畫；這一格沒用到的字刪掉。selftest 檢查重畫後文字物件 id 不變。
- 第三批（v0.59.0 續，接在 pending 5f3745a 後面）：使用者收更新沒過「切換機台最慢 180 ms（> 150）」（上一版 127）。
  雲端 Windows（1028×749）切到 Flake 第二、三輪只要 50 ms，使用者是大螢幕（畫布約 1900×1100）。
  - 推測主因：Flake 畫布上「整個畫布大小」的 RGBA 圖（電極填色是半透明 → Tk 的 COMPLEX_ALPHA：每次顯示都 XGetImage +
    逐 pixel 混色 + XPutImage；範本圖 tplimg 也是整個畫布大小）。切回 Flake = 畫布重新顯示 = 每次都混一次整個畫布。
    修：`flake_page.crop_box`（alpha > 0 的範圍；整張透明 → 不建圖；超過 9 成 → 整張）→ 填色圖、範本圖只建有東西的那一塊，
    `create_image` 放在裁切的左上角。快取 `_fill_tk = (img, tk, x0, y0)`、`_tpl_img = (key, tk, x0, y0)`。
    雲端畫面小看不太出差別；要等使用者收更新的數字確認。如果還是慢，下一步是把照片 + 範本 + 填色合成一張不透明的圖。
  - 收更新摘要：`selftest._perf_hint`：流暢度沒過時在「✗ … 項沒有通過」下面接「→ 最慢的是切到 X（從 Y 切過去）N ms；
    那一頁最花時間的一欄：…」、Flake 細分（左欄 / 中間 / 右欄）、背景計算 / 蝕刻動畫超過多少。`stats["switch_moves"]` 記每次從哪切到哪。
    `updater.summarize_failure` 把「→ 最慢的是…」接在完成提醒後面。pytest `test_perf_hint_summary_v059`。
- 第四批（v0.60.0 續，分支 claude/v0600-e，rebase 到 pending 267472a 後面）：使用者 12-10 10:05 要的三件事。另一個對話同時做了「⌫ 清理暫存」（一按就清系統暫存），兩個都留：「⌫ 清理暫存」= 快速；「⌧ 看大小再清…」= 下面這個列表（暫存的部分用同一套 `tmpfiles.find_old` 規則：magic_ 開頭、1 小時沒動過、空的 tmpXXXXXXXX）。
  - **⌧ 清理暫存**：`magic/core/cleanup.py`（純 Python，不碰 Tk）：`scan(data_dir, log_dir, tmp_base, in_use)` 三種
    （系統暫存的 `magic_…`：10 分鐘內有動過的、這次執行 `tmpfiles.tracked()` 的不碰；logs 的 .log / .png / .txt / .zip / .jsonl；
    `demo`、`demo_samples`：各機台正在看的資料夾不碰）→ `delete(items)`（.log 只清空內容、留檔，因為軟體可能開著它）。
    `magic/gui/cleanup_dialog.py`：⚙ 設定 → 外觀「⌧ 看大小再清…」，背景算大小（`app.submit` → `app.post(("call", …))`），
    勾選 → 「⌧ 清掉勾的」，「▢ 打開 logs 資料夾」。TIPS 放 `CleanupDialog`、`SettingsDialog`；功能搜尋加「清理暫存」。
  - **紀錄檔只留最近**：`cleanup.trim_logs`（30 天以上的 png / zip / txt 刪掉；超過 5 MB 的 .log / .jsonl 只留最後 1 MB、
    從一整行開始、.log 前面加一行說明）。`launcher.setup_environment` 一開始（還沒打開 app.log 之前）跑。
  - **收更新前留幾份舊版本**：settings.toml `update_backups`（預設 3，1 ～ 10）；`updater.backups_to_keep()`，
    `_prune_backups(keep=None)` 照設定。⚙ 設定 → 更新加 Spinbox 和「現在有 N 份」。
  - 測試：pytest `tests/test_cleanup.py`（scan / delete 不碰設定、蝕刻紀錄、autosave、別的軟體的暫存；trim_logs；backups_to_keep / prune）；
    selftest（run_gui 的設定視窗）：開清理視窗、排版和提示檢查、只用自己做的合成暫存試「清掉」、留幾份存進設定。
  - pending 的雲端「Linux 150%」一次沒過：AI 連線的自我測試（`_gui_ai_link`）選「第一個 PPMS 檔」去跑 R–T，那台資料夾排序不同時
    第一個是 I–V 檔（沒有電阻欄）。和另一個對話修的即時更新測試同一種問題：改成先選有「Bridge 1 Resistance」欄的檔。

## v0.58.0（分支 claude/v0580，接在 main a1146bb = v0.57.0 後面）
使用者 12-08 18:47 影片：格點 5 µm 時拉近移動矩形一次跳 5 µm（7270 → 7275），想移到任意點；右邊矩形兩個角的欄位沒寫哪個是 x、哪個是 y。
- 格點「自動」：`st["grid"] = "auto"`；`flake_page.grid()` 回 `auto_grid()` = `coords.nice_step(6 px / canvas.s)`
  （1、2、5 × 10ⁿ，最小 1 nm），拉近就變細。工具列格點下拉多「自動」，`_grid_text()` 顯示；`set_grid("auto")`；
  `flake_edit.toggle_grid`（G）記得上次是自動。沒有改使用者現在的設定（還是 5 µm），回覆裡告訴他選「自動」或「關」。
- Alt = 不對齊格點：`grid(snap=True)` 在 `_no_snap`（按住 Alt，`_mods(e)` 每次滑鼠事件設）時回 0。
  拖曳 / 畫點的地方都改用 `grid(snap=True)`：`flake_page._drag`、畫點、`flake_select` 拖曳移動 / 吸附、
  `flake_edit` 局部拖頂點、`flake_more` 量尺點、`flake_extra` 放文字。畫格點、方向鍵距離等還是用 `grid()`。
  移動模式說明加「Alt = 不對齊格點」。
- `flake_shapes.vertex_editor`：每個點、左下 / 右上兩欄上面加 x、y 標題（點的列往下一列）。
- 測試：pytest `test_nice_step_auto_grid`；selftest `_gui_v0570` 加：x、y 標題、自動格點拉近變細（且 ≥ 6 px）、
  Alt 時 `grid(snap=True) == 0`、G 關掉再打開回到自動。
- 同一版（使用者 18:53，附 KLayout 截圖：只看到 0/0、1/1、10/10）：匯出要包含所有圖層，空的也要。
  GDS 沒有圖層表，沒有東西的層存不進去 → `project.empty_layer_texts`：圖層表裡沒有形狀（也沒有文字標籤）的層，
  在 (0, 0) 放一個 TEXT（`層/型 名稱`，名稱非 ASCII 只寫編號），有圖層對應（layer_map）時用換過的編號；
  `export` 和 `flake_page.export_layout_only` 都加。另外 `project.write_lyp` 一起寫 `<檔名>.lyp`（`res["lyp"]`）。
  `fab/cad.command`：用 KLayout 開 .gds / .dxf 而旁邊有同名 .lyp → 加 `-l <lyp> -lx`（-lx：lyp 沒有的層也顯示；Mac 用 `--args`）。
  DXF 的 LAYER 表本來就列全部的層（`dxf.write(…, table)`），沒改，以免 TEXT 實體被當成要曝光的圖形。
  測試：pytest `test_export_keeps_empty_layers`、`test_cad_command_loads_lyp`。

## v0.57.0（分支 claude/v0570，接在 main 5538176 = v0.56.0 後面）
使用者 12-08 17:37 的三件事（附 OM 照片、平台座標表、KLayout Box Properties 截圖、影片）：
- **畫圖的工具都照選的圖層、實心**：工具列的「⬠ 多邊形」以前走 `flake_modes._command` 最後的 `pg.start_mode(key)`，
  `mode_arg = None` → `finish_poly` 走 else 變成 `add_flake`（flake 只畫外框、放 flake 圖層）。
  修：`_direct` 加 `"poly": start_mode("poly", "free")`；`finish_poly`、`flake_draw`、吸附、模式說明都把 `mode_arg None` 當 free
  （描 flake 是第 3 步按鈕明確傳 "flake"，描髒東西傳 "dirt"，不受影響）。矩形 / 路徑本來就用 `new_layer()`；文字也是，
  另外 `FX.text_dialog_follow_layer`：加文字小視窗開著時在圖層表點別層（`layer_click_draw`），新文字跟著換（改舊文字不動）。
  路徑維持「中心線 + 寬度」（使用者說路徑只是描邊）。文字多邊形本來就是封閉有面積的（測試確認）。
- **矩形左下 / 右上**：`flake_shapes.vertex_editor(as_box=)`：沒轉角度的 4 點矩形，標題右邊「⇄ 左下 / 右上」↔「⇄ 每個點」，
  Lower / Upper 的 x、y 四格（Enter / 離開欄位套用，`box_pts` 保持每個點原本的角、順序不變）；看法記在 `pg.st["rect_coord"]`。
  純計算 `is_box / box_corners / box_pts` 放 `magic/layout/coords.py`（pytest 測得到）。`_props_sig` 多一項「是不是沒轉角度」，
  換選轉了角度的矩形會重建右欄；retarget 改用 `vx["sync"]`（每個點 + 左下右上一起換）。
- **樣品位置（平台座標）**：功能本來就有（第 1 步「⊙ 貼上平台座標表…」= `StageDialog`、`magic/layout/stage.py`），
  但 `parse_table` 取每列「最後兩個數字」→ 使用者的表（No. / Objective X2000 / X / Y / Lens Z / Stage Z）會拿到 Lens Z、Stage Z。
  改成：標題列有 X、Y → 照欄；`X=` / `Y=`；帶單位的數字（-4239µm）前兩個；都沒有才用舊的最後兩個。
  `detect_unit`（表裡寫 mm 自動換單位）、`explain`（算式：x = 2948 − (−4239) = 7187 µm）；視窗下面寫算式和
  「範本中心（x, y）會移到這一點」。範例算出 (7187, 5712)，和使用者手算一樣。
- 測試：pytest `test_stage_table_microscope_full`、`test_box_corners`；selftest `_gui_v0570`（工具列多邊形不變 flake、
  在 10/10、封閉；矩形 / 路徑 / 文字的圖層；文字小視窗跟著換層；⇄ 左下 / 右上 改數字、重建後看法還在、換回；
  平台座標整張表 + 視窗排版檢查）。TIPS 加「⇄ 左下 / 右上」「⇄ 每個點」，NEW["0.57.0"] 三筆。
- 還沒做：範本中心目前是「500 µm 視野框中心 / 1/1 外框中心」，使用者紅圈 = 中間 marker 陣列中心；兩者一般相同，
  不同時可以在第 1 步改範本中心。之後可以加「點範本上的一點當中心」。

## v0.54.0（已發佈到 main：58d7171）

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
- 還沒做：LowTempAnalysis 連到樣品寫量測紀錄、編號規則分頁、製程計畫 / 待辦、Telegram。（自由筆記介面：見下一段，已做）

### v0.54.0 續（另一個對話，分支 claude/v0540-more，接在 pending 0fe67ac 後面；版本號一樣是 0.54.0：main 還是 0.53.0）
使用者的三個要求：①Mac 上 Flake 拖曳的自我測試偶爾失敗、②推 pending 前自動檢查版本號、③開放自由筆記介面。

- 自由筆記（想法、組會、文獻）：
  - `magic/fab/journal_link.py`：`NOTE_KINDS`、`split_list`（樣品用 、, 分開；連結也可以用空白）、`check_note`（種類、
    標題或內容至少一個、時間格式）、`note_entry`、`note_changes`；`line()` 筆記顯示「標題 — 內容第一行（連結 n）」。
    資料格式沿用 journal.py 預留的：raw = 標題、note = 內容、links = DOI / 網址、samples 可空、params 不用。
  - `magic/gui/journal_window.py`：按鈕「✎ 寫筆記…」、種類篩選多「自由筆記」、搜尋也找連結、雙擊筆記 = `NoteDialog` 修改；
    狀態文字和「⇩ 匯入舊資料…」移到按鈕上面另一列（按鈕全部一列在 600×380 會切到「✎ 寫筆記…」，雲端排版檢查抓到）。
    `NoteDialog`（DraftMixin：每 8 秒自動暫存，meta dialog = "journal_note"）：種類、時間、樣品、標題、連結、內容；
    儲存 / 刪除這筆筆記（Danger）/ 取消；Ctrl+Enter 儲存。存 = `JournalWindow.save_note` → `journal.add`（outbox，離線可用）+ 背景同步。
    筆記不受「自動記日誌」設定（cfg journal）影響：是使用者自己按儲存的。
  - `magic/gui/app.py`：復原沒存檔的工作認得 "journal_note"（`_recover_journal_note`：打開日誌，接著改原本那一筆或當新的）。
  - guide.py TIPS（✎ 寫筆記…、刪除這筆筆記）、PARENT（NoteDialog）、NEW["0.54.0"]；README、docs/research-log.md、release.json。
  - 測試：`tests/test_v0540_notes.py`；selftest `_gui_v0540` 加一段（寫、格式錯擋、篩選、雙擊修改、刪除、空白擋、排版檢查兩個視窗）。
- 第三批 → **改成 v0.55.0**（分支 claude/v0540-c，接在 58d7171 後面）：做到一半使用者把 58d7171 發佈成 v0.54.0，
  雲端的版本號檢查擋下來（「0.54.0 沒有比 main 的 0.54.0 新」），`check_version.py --bump` 改成 0.55.0；
  release.json 的 0.54.0 說明搬到 history、這一版只留新的；guide.py NEW 的 0.54.0 照 main 的，新的放 0.55.0。
  使用者照「可改進的地方」要做四件事
  - 切換更快：`selftest._switch_profile` 在流暢度報告寫「切換最慢三頁最花時間的函式」（cProfile，只算 Python）。
    雲端結果：Python 只佔每次切換幾 ms，其餘是 Tk 自己重新顯示（Windows 每個元件是一個視窗、圖要重貼）。
    能改的 Python 部分：`Segmented.paint`（上方切換列）記住上次設的顏色，沒變的不再 configure（以前每次 40 次）；
    滑過淡入淡出時清掉那一顆的記錄；`guidebar._set_hint` 截斷改二分搜尋。效果要看使用者電腦的收更新數字。
  - 收更新又沒過（22:41，pending 58d7171）：切到 Flake 還是最慢 159 ms；Flake 整頁重新顯示 146 ms（206 個元件）。
    試了兩種「Flake 建好後一直排著」（**都已經拿掉**，門檻沒有放寬）：
    ① `lower(paned)` 藏在三欄下面：雲端 Windows 切到 Flake 100 → 40 ms，但從 Flake 切回 Etching 55 → 95 ms
       （Windows 連被蓋住的 Flake 一起重畫；和以前「四頁疊在一起用 tkraise」一樣）。
    ② 移到三欄左邊外面（relx=-1）：每一頁都變慢 30 ms 左右（Samples 39 → 67、Raman 57 → 98）：
       Windows 上只要兩百多個子視窗還排著，別的頁面重排、重畫都會多花時間。
    → 還原成原本的 place_forget。改成先量清楚：流暢度報告多「Flake 細分」（`_flake_breakdown`：左 / 中 / 右各自、
       照片藏起來時整頁、元件數）和「切換最慢三頁最花時間的函式」，下一次收更新的輸出就看得出要減哪一塊。
  - 自動對位（使用者 23:12 截圖：20261203_153625 對不到，「照片裡找不到金色的 marker」）：
    `ref_photos` 以前只回傳倍率最高的 2 張已對好的照片，低倍率的照片和它們差 10 倍以上，`register` 的 k 範圍
    （0.1–0.85）配不上，明明 153813（1.31 µm/px）已經對好。現在每一張都試（最多 6 張）取分數最高的（≥ 0.8 就停）；
    兩種方法都失敗時訊息寫出和哪幾張比過、建議「⊙ 全部照片一鍵對位」或三點手動。測試 `test_low_mag_photo_registers_to_any_aligned_photo`。
  - 日誌篩選：`journal_link.PERIODS / period_range / norm_date / filter_entries`；日誌視窗第二排（Flow，窄了會換行）
    樣品下拉（從日誌裡出現過的樣品）、期間、自訂日期、「清除篩選」。日期看不懂 → 那一邊不限，下面寫提醒。
  - 筆記附檔案：`journal_link.sync_base / to_rel / to_abs`、`note_entry(files=)`、`note_changes(files)`；
    NoteDialog「檔案」那一列（清單、＋ 附加檔案…、移除檔案、雙擊打開）；`filehints` 新增 "journal_files"。
    樣品根目錄沒設 → 擋下來請先設。line() 寫「檔案 n」。
  - 版本號檢查加嚴：`check_version.problems()`：NEW 最上面 ≠ 版本、history 已有這一號 → 擋；
    `pinned_lines()` 找測試裡讀 repo release.json 又 assert 目前版本 == 寫死號碼的那幾行 → 提醒（加 `# version-check: ok` 略過）。
  - 測試：`tests/test_v0540_notes.py` 加篩選、期間、附件路徑、版本一致性；selftest `_gui_v0540` 加附件（同步資料夾內 / 外）、
    篩選（樣品、最近 7 天、自訂、看不懂的日期、清除）。
  - 推 pending 後 pending 那一次雲端測試 Windows 偶爾沒過（同一個 commit 在 claude 分支是過的）：`_gui_v0430`「點一下跳到那裡」
    選了問題清單後畫面還沒跳過去。改成等一下（最多 2 秒）、還沒跳就再送一次 <<TreeviewSelect>>，沒過時印出視角、畫布大小、
    pending fit、選取（不放寬判斷）。印出來才知道真正的原因：其實有跳過去，只是畫布 340×97 很扁，
    ±15 µm 放大後寬度 105 µm，被「寬 < 100」判成沒跳 → 改成看短的那一邊。
    接著 `_gui_v0470` 拿掉我之前加的「原本有填色、重畫後也要有」：前一段跳到問題（放大到 ±15 µm）後，
    再拉近 1.2 倍唯一一塊填色本來就會跑出畫面（雲端 1 → 0）；「停下來和同一個畫面整個重畫一樣」那一條還在。
  - pending 的雲端 Windows 又一次沒過：「Flake 自訂工具列（全部按鈕）」排版檢查，畫布下面的模式說明換成 4、5 行
    （高 85 < 需要 90）。工具列按鈕全開、視窗 1028×749 時本來就會切到（是真的排版問題，只是時好時壞）→
    `flake_page._fit_mode_label`：最多兩行，放不下的截掉加「…」，完整的放在滑鼠停上去的說明（_tip_text）；
    mode_lab 不再給 auto_wrap 管（_no_wrap）。
- 第四批（v0.55.0 續，分支 claude/v0550-b，接在 pending 79249de 後面；main 還是 0.54.0）：使用者照「可改進的地方」要做的四件事
  - Flake 左欄：本來就只排目前這一步的面板；對位那一步最大的是三點手動對位（4 個點 × 十幾個元件）。
    `flake_page`：`pts_head`（點一下打開 / 收起，▸ / ▾）+ `pts_body`；`open_points(on)`、`points_open()`，記在 st["pts_open"]（預設收起）。
    `reveal_for` 認得 pts_body（導覽 @pt_btns、功能搜尋要指的時候先打開）；自動對位這張失敗 → `_done_one` 打開（一鍵全部的不打開）。
    「✓ 計算對位」「⟷ 比例尺」在收起來那一段裡；對位檢查（check_box）在外面。
  - 從對好的照片點：`ref_cb`（對照的照片：已經對好、不是目前這張，倍率高的先；用 index 找，同名也不會錯）、
    每一點多「從對好的照片」→ `start_mode("pick_ref", i)`：拉到對照的照片、放大鏡；點在那張照片的範圍裡 → 那一點的 µm =
    點的位置（不吸附範本）；點在外面 → 提醒、不收。`zoom_photo(ph=None)` 可以指定照片。`_sync_photos`：pick_ref 時目前這張不放最上面。
  - `_flake_breakdown`：每一欄改成收起欄裡面直接排著的元件再照原本順序放回去（`unmap_kids`），欄的大小不變。
  - 日誌篩選記住：`JournalWindow.filters / restore_filters / _save_filters`，存在 app.state["journal_filters"]；
    期間是「最近 N 天、今年」的記期間（下次重新算），自訂的記日期。
  - 測試：selftest `_gui_flake` 加收起 / 打開、reveal_for、從對好的照片三點（同一張照片再開一次當新的）、點在外面不收、算出來和真的一樣；
    `_gui_v0540` 加篩選關掉再開（最近 30 天、自訂、清除）。
- 第五批 → **v0.56.0**（分支 claude/v0550-c，接在 d6f572f 後面）：做到一半使用者把 d6f572f 發佈成 v0.55.0，雲端版本號檢查擋下來 →
  `check_version.py --bump` 改 0.56.0；0.55.0 說明搬到 history，guide NEW 的 0.55.0 照 main、新的放 0.56.0
  - 「⋯ 更多 ▾」：`flake_page._MoreMenu`（`_more(row)`，記在 `pg._more_menus[頁]`）。`button()` 的按鈕放在不排出來的
    holder（`_more_holder`）裡：還找得到（tips / hotkeys 的 find_button、選單列、F1、快捷鍵都照舊），
    `_flash_proxy` = 「更多」按鈕（`tips.flash` 看不到時改閃它），`_ribbon_label` 讓 `Pins.find` 找得到（☆ 放到最前面）。
    `combo()` 變成子選單（單選，var 還是存顯示的文字；`field_var`、`grid_kind_var`、`curve_var`、`sym_var` 照舊）。
    檢視：剖面、3D、第二個視窗、參考圖、寫場、格點種類；畫圖：曲線、曲線種類、對稱、區塊、變數、匯入 SVG / PNG；
    編輯：陣列、整層 Boolean、偏移、全部顯示、改快捷鍵。路徑寬 / 端點 / 下一點 / 角度 / 選取篩選 / ◷ 步驟留在外面（常用或測試、導覽會指）。
  - 「Flake 細分」左欄每一步：`show_step(k)` 後 `unmap_kids(左欄)` 量，對位那一步三點收起來 / 打開各量一次，量完回原本那一步。
  - 從對好的照片點吸附：`_snap_ref(ref, x, y)`：螢幕 12 px 內最近的描好 flake 頂點、或對照照片裡的金色 blob（`FL.gold_blobs`）中心；
    Alt = 不吸附（`_no_snap`）。狀態列寫吸到什麼。
  - selftest：`_gui_v0410` 改用「⟲ 旋轉…」測 reveal，另外測收起來的「⊕ Boolean…」找得到、閃「更多」、每頁都有「更多」、
    檢視的選單有「⊟ 剖面」和「寫場：…」；`_gui_flake` 的從對好的照片：第一點點在 marker 旁邊要吸過去、其他用 Alt 點準。
  - 使用者影片（11:14）：在 1/1 marker 範本層用「合併」畫矩形，合併後原本的 marker 還畫成灰色虛線（刪掉的範本形狀）。
    `tpl_delete(pg, idx, absorbed=True)`：被合併 / 組合 / 合併選取的 / 轉成自己畫的吃掉的範本形狀記 `absorbed`；
    `project.placed_template` 帶 meta["absorbed"]；畫面不畫虛線、`tpl_items` 選不到。Delete 刪的照舊畫虛線（可以選了加回來）。
    使用者也說操作有點卡：影片看不出是哪一步；selftest 量「合併畫一個矩形（拖曳 + 合併 + 重畫）」記在 _SWEEP_TIMES，
    請使用者開 Magic Tool 的 AI 連線，讀 stall.log（get_diagnostics）找原因。
  - `check_version.py --bump` 這次只把 NEW 最上面那一段改名，0.55.0 發佈過的那幾筆也跑到 0.56.0（手動分回去）→
    改成 `split_release`（main 發佈過的說明搬到 history、這一版只留 main 沒有的）、`split_new`（NEW 裡 main 發佈過的
    那幾筆留在原本那一版，其他的放新的一版）；讀不到 main 時照舊整段改名。測試 `test_bump_splits_published_notes_and_new`。
- 第六批（v0.56.0 續，分支 claude/v0560-b，接在 pending 310405e 後面；main 0.55.0）：卡頓、Size / 陣列套用、更多選單放到最前面
  - selftest `_profile_print(標題, fn, root)`：cProfile 一個動作（含畫面更新），印總時間和最花時間的函式；
    合併畫矩形拆成 按下 / 拖 / 放開（合併）/ 畫面更新 各多久；長大縮小、複製成陣列的 ✓ 套用也剖析。
  - 雲端「Linux 舊電腦」剖析結果：陣列套用 141 ms 裡 75 ms 是右邊屬性欄的總面積（`area_summary_async` 對 ≤12 塊 / 600 點
    當場算 boolean union）；合併畫矩形 55 ms 裡右邊屬性欄重建兩次（add_shape 一次、apply_combine 一次，每次拆掉重建 ~70 個元件）。
    → 總面積只有一塊（不用聯集）當場算，兩塊以上一律背景算（雲端 Windows：陣列套用後 3 個矩形的聯集要 200 ms）；`add_shape(refresh=)`、`apply_combine(refresh=)`：
    矩形 / 多邊形用組合方式時只填一次右邊。`_draw_tpl_batch` 的 key 從 `_rev`（設計任何地方改都變）改成 `_tpl_gen`
    （placed() 重算才 +1）：範本形狀多於 250 個時，畫一個矩形不用整張範本合成圖重做。
  - pending 的雲端 Mac 偶爾沒過：`_gui_v0510`「量距離滑過頂點要吸到」吸到旁邊範本形狀的中點（和 v0.54 的 v0530 一樣：
    形狀放在目前畫面的固定比例位置）→ 改到所有形狀右邊的空地測，結束拉回原本的畫面。
  - 「⋯ 更多 ▾」最下面「☆ 放到最前面」子選單（`_MoreMenu.toggle_pin`）：選單上按右鍵在 Windows 原生選單裡不可靠，改用子選單。
- 版本號檢查：`tools/check_version.py`（比 origin/main 的 release.json；`--bump` 改 release.json 和 guide.py 的 NEW；
  讀不到 main → 只提醒不擋，離線也能用）。`.github/workflows/test.yml` 在 Linux 那一台、push 到 pending / claude/* 時先
  `git fetch origin main` 再跑它（只加嚴，不放寬）。**推 pending 前先跑 `python tools/check_version.py`。**
- 自我測試更穩（沒有放寬任何門檻）：
  - `_gui_v0530`：在所有形狀右邊找一塊空地、拉到那裡再測（以前 A 放在目前畫面的固定比例位置，Mac 視窗大小不同時
    中心點偶爾剛好在範本形狀的邊上 → `pe.hit` 不是 None）；結束時拉回原本的畫面。
  - `_gui_v0360_flake` 的 drag：拖的距離不到 16 px 先拉近（原本 8 px，剛好在邊緣）。
  - 收更新沒過（使用者電腦 21:27）：切換機台最慢 156 ms > 150 ms。每次最慢的都是切到 Flake（154、153、156），
    其他頁也普遍比 19:02 那次慢（單張圖 100 → 164 ms，電腦當時比較忙）。**沒有放寬門檻**，改成真的讓切換變快：
    `flake_canvas._on_configure`：大小、視角都沒變（切回這一頁）就不排整個重畫（以前每次切回 Flake 都 delete all + 重畫照片、形狀）；
    `flake_page._right_configure`：右欄大小沒變不重算清單列數。selftest `_gui_v0540` 檢查切回 Flake 時 `canvas.serial` 不變。
  - `_gui_v0470`：「停下來要整個重畫回原本的樣子」改成和同一個畫面整個重畫一次比（拉近後畫面外的形狀本來就不畫，
    Windows 有一次因為 fills 數量不同沒過）。

