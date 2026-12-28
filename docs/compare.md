# 和其他軟體比，什麼時候該用哪一個

[English](compare.en.md)　·　[回首頁](../README.md)

這份是選軟體用的，不是廣告：別的比較好的地方直接寫別的比較好。
別的軟體的內容是 2026-12-24 看它們公開的網頁、論文摘要寫的，**沒有全部裝起來實際比過**；寫錯了請[告訴我們](https://github.com/Yeep112/MagicTool/issues)。

## 先看你要做什麼

| 你要做的事 | 建議 | 為什麼 |
|---|---|---|
| 一個人顧好幾顆樣品，從 flake 做到量測 | **Magic Tool** | 照片、電極、蝕刻、厚度、Raman、電性接在同一個樣品編號上 |
| 一次做很多顆形狀相同的元件，要全自動 | [FlakeForge](https://arxiv.org/abs/2611.29509) | 從光學照片挑 flake、放元件、繞線都自動；這裡是一顆一顆、每步可以自己改 |
| 用顯微鏡掃整片找 flake、排堆疊順序 | [vdW Stack Designer](https://github.com/afylab/flakeid-designer) | 有掃描程式和堆疊設計；Magic Tool 不控制顯微鏡 |
| 很客製的論文圖、沒有現成公式的擬合 | OriginPro、matplotlib | 繪圖和擬合彈性大很多 |
| AFM 深入處理、各種廠牌的檔 | Gwyddion | 讀得到的格式、處理方法多很多；存成 `.gwy` 可以拿回來量厚度 |
| 複雜版圖、DRC | KLayout | 這裡匯出的 GDS / DXF 直接打得開 |
| 大量光譜的去噪、解混、分群 | RamanSPy、儀器附的 WiRE | 這裡只做常用的峰擬合、層數、應變和 mapping |
| 整個單位的實驗紀錄、權限管理 | eLabFTW 這類 | 這裡是個人和小組用的 |

## 畫電極：三個都是 flake → 版圖

| | Magic Tool | FlakeForge | vdW Stack Designer |
|---|---|---|---|
| 輸入 | 一張到多張 OM 照片 + 晶片設計圖 | 有 marker 的晶片照片 + 元件形狀 | 顯微鏡掃描結果 |
| 做到哪裡 | 對位、描 flake、放電極、自動繞線、GDS / DXF | 挑 flake、放元件、繞線、版圖檔 | 挑 flake、排堆疊、檢查重疊和短路、匯到 KLayout |
| 一次幾顆 | 一顆一顆，每一步可以改 | 整片晶片，可以無人看管 | 一個堆疊一個 |
| 蝕刻、AFM、Raman、電性分析 | 有 | 不在它的範圍 | 網頁上沒有提到 |
| 授權 | MIT | 論文說是開源 | MIT |

## Magic Tool 目前比較弱的地方

- 介面只有繁體中文（圖上的字可以切英文）。
- **真實資料**只核對過讀檔、Curie–Weiss 和 121 條公開的石墨烯光譜，還沒有和 Origin 這類軟體比過；[對照表](validation.md)大部分是合成資料。
- 使用的人很少、一個人維護，冷門的檔案和少見的操作比較可能遇到問題。
- 不會自動找 flake，也不控制任何儀器。
