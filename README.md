# Magic Tool

[English](README.en.md)　·　[完整使用手冊](docs/manual.md)　·　[算得準不準](docs/validation.md)

**給做 2D 材料元件的實驗室：從 flake、電極設計、蝕刻，到 AFM、Raman、PPMS、SQUID 的分析，一顆樣品的資料從頭到尾接在一起。**

免費、開放原始碼（MIT）、資料留在自己的電腦、沒有網路也能用。介面是繁體中文，圖上的字可以切成英文。Windows 和 macOS 都可以。

![Flake 定位：OM 照片疊在設計圖上，自動繞好四條引線](docs/images/flake.png)

*從 OM 照片到可以曝光的電極圖。圖裡全部是合成資料。*

## 一顆樣品從頭到尾（20 秒）

![同一顆合成樣品：時間軸、Raman、AFM 厚度、畫電極、蝕刻時間、Tc、回到時間軸](docs/images/story.gif)

*軟體裡按「▶ 一顆樣品從頭到尾」就是這個，每一步都是當場算的。*

## 它幫你省掉什麼

| 以前 | 用 Magic Tool |
|---|---|
| 描點程式描 flake → 抄座標 → 在 KLayout 一條一條畫引線 | 照片對三個 marker，點一下描出 flake，引線自動繞開旁邊的 flake，匯出 GDS / DXF |
| 蝕刻幾秒靠記憶或翻舊紀錄 | 每次的 AFM 高度累積成蝕刻速率，反推下一次要蝕刻幾秒 |
| 每種儀器一個軟體，各存各的 | PPMS、SQUID、Raman、AFM 同一套操作，切頁就換 |
| 半年後忘記那張圖怎麼算的 | 匯出時附上全部參數、軟體版本、輸入檔的 SHA-256，可以重算 |
| 做簡報前到處找這顆樣品的照片和數據 | 每顆樣品有時間軸和剖面圖，一鍵做成 PPT |

## 五分鐘試試看（不用自己的資料）

1. [下載 Magic Tool（zip）](https://github.com/Yeep112/MagicTool/archive/refs/heads/main.zip)，**解壓縮**到固定的位置。
2. 雙擊 `install.bat`，桌面會出現圖示。電腦裡已經有 Anaconda、Miniconda 或 Python 就直接用；
   什麼都沒有的話，它會問要不要幫你裝免費的 Python 3.12，按 Y 就好。
   （Mac：先裝 [Anaconda](https://www.anaconda.com/download) 或 Python，再到終端機打 `bash`、空一格、把 `install.command` 拖進去按 Enter。[詳細步驟](docs/manual.md#第一次使用mac)）
3. 打開後會問 **「今天想做什麼？」**：選一個自己的量測檔，它會認出是哪一種、挑合適的分析、直接畫出來；
   或點「看一顆樣品從頭到尾」，用同一顆合成樣品走 7 步，從 Raman、AFM 厚度、電極、蝕刻時間一路看到 Tc。
   看不懂圖也沒關係：第一次打開是「簡單」模式，圖上面會用一句話說結論（例如「冷到 7.2 K 附近，電阻突然掉下來」）。

![打開後的第一個畫面：選一個量測檔，或點一張卡片](docs/images/home.png)

更新：軟體裡按「檢查更新」。

## 可以做什麼

| | |
|---|---|
| ![樣品頁](docs/images/samples.png) **樣品**：製程時間軸、剖面和俯視示意圖、一鍵 PPT | ![PPMS](docs/images/ppms.png) **PPMS**：R–T 與 Tc、磁阻與 Hall、Hc2、BKT、SdH、弱局域化 |
| ![AFM](docs/images/afm.png) **AFM**：校正、台階厚度、粗糙度、3D | ![Raman](docs/images/raman.png) **Raman**：石墨烯 G / 2D、TMD、hBN、mapping、應變與摻雜 |
| ![SQUID](docs/images/squid.png) **SQUID**：M–T、M–H、扣基板背景、Curie–Weiss | **蝕刻**：速率趨勢、多時間擬合、管制圖、反推時間<br>**Flake 定位**：對位、描 flake、放電極、自動繞線 |

讀得到的檔案：Quantum Design `.dat`；Raman 兩欄文字檔、Renishaw `.wdf`；AFM 的 Park TIFF、Bruker `.spm`、Gwyddion `.gwy`；設計圖 DXF / GDS；OM 照片。

## 算得準嗎

用已知答案的資料（含雜訊）對過：Tc 差 0.05%、Hall 濃度差不到 0.01%、Raman 峰位差 0.1 cm⁻¹、100 nm 細線的蝕刻速率差 1.5%。
[完整的表](docs/validation.md)可以自己重算。這些是**合成資料**；真實資料核對過讀檔、Curie–Weiss 和 121 條公開的石墨烯光譜，和 Origin 這類軟體的比對還沒有做。

## 適合誰，不適合誰

**適合**：自己剝 flake、自己畫電極、自己做蝕刻，量測用 PPMS / MPMS，一個人要顧好幾顆樣品。

**這些情況用別的比較好**（[和其他軟體的比較](docs/compare.md)）：

- 只要畫很漂亮、很客製的論文圖 → Origin 或 matplotlib。
- AFM 要做很深入的處理，或是 Park、Bruker 以外的檔 → Gwyddion（讀得到的格式多很多；存成 `.gwy` 再拿回來量厚度）。
- 複雜的版圖、DRC → KLayout（這裡匯出的 GDS / DXF 直接打得開）。
- 整個單位要有權限管理的電子實驗紀錄 → eLabFTW 這類。

**目前的限制**：介面只有繁體中文；由一個研究生維護；還沒有論文（要引用軟體本身，用 GitHub 右邊的「Cite this repository」）。

## 遇到問題

軟體裡按 ⚙ 設定 → 更新 →「打包錯誤紀錄」，把檔案附在 [Issues](https://github.com/Yeep112/MagicTool/issues)。附之前先看一下裡面有沒有不想公開的東西：Issues 是公開的。

## 你的資料

沒有帳號、沒有使用統計。什麼時候會連到網路、送出去什麼、不想用了怎麼全部刪掉：[誰看得到你的資料](docs/隱私.md)。

## 給開發者

程式架構、測試、發佈：[docs/README.md](docs/README.md)。分析也可以在 Jupyter 裡呼叫（`magic/`），算出來和軟體一樣。
新增一個分析只要寫一個函式：[怎麼寫](docs/manual.md#新增分析功能)。

授權：[MIT](LICENSE)
