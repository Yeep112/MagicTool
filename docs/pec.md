# 鄰近效應修正（PEC）劑量——設計文件（這一輪只是文件，還沒實作）

## 條件
- Raith、30 kV、每個 layer 設一個 dose；PMMA 6A 4000 rpm 1 分鐘；280 nm SiO₂/Si；沒有 BEAMER
- 目前手動把 finger 和 pad 分兩個 layer 給不同 dose
- 30 kV 在 Si 上背散射範圍約數 µm（β 常見 2–5 µm，η 約 0.5–0.8，需校正）
- 需要修正的地方：finger 接 pad 處、小 gap、孤立末端、pad 邊緣

## 三條路線
1. **KLayout DRC 腳本規則式分級（優先）**：finger / pad 兩層自動切成 4–6 級（gap 兩側、靠近 pad 過渡區、
   finger 一般區、pad 邊緣、pad 內部），各級用減法切乾淨不重疊，輸出到新 layer、.lyp 顏色檔、劑量對照表
2. **KLayout 巨集用 TilingProcessor 做局部密度 PEC**：dose ≈ (1 + η) / (1 + 2ηρ)
3. **外部輔助程式（Magic Tool PEC 頁）**：雙高斯 PSF、FFT 卷積、反覆求解、量化成等級，含熱圖預覽

## 校正晶片
dose matrix、不同 gap 的 finger 對、密度陣列、doughnut；量線寬後擬合 η、β，
存成「Raith 30 kV / PMMA 6A / 280 nm SiO₂/Si」參數組。

## 待確認
- Raith 匯入 GDS 時 datatype 會不會讀成 dose factor

## 授權與專利
- 自己寫、只參考公開論文
- pecpy（MIT）可當選用套件並引用論文 doi:10.1016/j.mee.2018.07.013
- urpec 沒有授權檔，只參考方法；pecebl 是 GPL-3.0，不整合
- 以後商業化前請智財單位做 FTO

## 這一輪不做
PEC 頁的實作（留到 v0.9.x 規劃的那一輪；版本號照 repo 當時的狀態往下排）。
