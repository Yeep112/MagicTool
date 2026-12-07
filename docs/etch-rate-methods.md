# hBN 蝕刻率計算方法（Magic Tool 現行版本）

這份文件整理 Magic Tool 目前（v0.52）程式裡用到的蝕刻率算法，對應的程式在 `magic/etching/`。
介面上的「∑ 計算過程」會把每一個算法代入數字、畫出示意圖，這裡是文字版。

> 所有厚度單位 nm、時間單位 s；Δ 一律定義成「被蝕刻掉的厚度」（正值 = 變薄）。

## 1. 測試片（單層材料，`calc.py`、`model.py`）

### 1.1 基本公式（`calc.py`，和原本的 notebook 相同）

| 量 | 公式 |
|---|---|
| 參考層被蝕刻掉的厚度 d_ref | marker：after − before；SiO₂：before − after |
| R_SiO₂ | d_ref / t |
| R_hBN | (Δ_hBN + d_ref) / t（hBN 高度是相對 SiO₂ 表面量的，SiO₂ 也被蝕刻時要加回來） |

參考層的變化是負值時視為 0（和舊紀錄一致），會在提醒裡寫出來。

### 1.2 依「怎麼量」選公式（`model.py`，v2）

符號：T = 材料蝕刻前厚度、T′ = 蝕刻後沒被光阻蓋住的厚度、S_mat = 光阻保護區 − 蝕刻區的台階、
H_out = 蝕刻後的 SiO₂ 表面 → 材料頂、T_m / T′_m = marker 蝕刻前 / 後厚度、H_m,out = SiO₂ 表面 → marker 頂。

**SiO₂ 被蝕刻的深度 d_SiO₂（四種）**

| 量法 | 公式 |
|---|---|
| AFM 台階 | d = S_SiO₂（光阻保護的 SiO₂ 與蝕刻區之間的台階） |
| 膜厚儀 | d = h − h′（橢偏儀 / 反射式膜厚儀量的絕對厚度） |
| 從 marker | d = H_m,out − T′_m（T′_m 沒填 = T_m，假設 marker 不會被蝕刻） |
| 沒有量 | 不算 SiO₂；材料只能用「圖案內台階」 |

**材料被蝕刻的深度 d_mat（兩種）**

| 量法 | 公式 |
|---|---|
| 圖案內台階 | d = S_mat（= T − T′），直接量 |
| 從基板量 | d = T + d_SiO₂ − H_out，間接算，需要 d_SiO₂ |

- 速率 r = d / t（t = 所有分段的電漿時間加總）
- 誤差：多點量測取平均 ± 標準差；加減法的誤差平方相加；σ_r = σ_d / t
- **蝕穿**：剩下的 T′ ≤ 容許值（0.5 nm 或 2σ）時，只能得到下限 r ≥ T / t
- **交叉檢查**：同一個樣品也用了其他量法時，每一種都算一次，和主要量法差超過 max(1 nm, 2σ) 會提醒
- **光阻**：有光阻蝕刻前 / 後厚度 → r_光阻、選擇比 r_材料 / r_光阻、光阻最多撐多久（h_光阻 / r_光阻）

## 2. 實際樣品（hBN / graphene / hBN 疊層，光阻還在，`methods.py`）

符號（示意圖用同樣的名字）：

| 蝕刻前（顯影後，沿開口掃） | 蝕刻後（光阻還在，同一條線再掃） |
|---|---|
| T_bot：SiO₂ → bottom hBN | H_bot：被吃過的地板 → 露出的 bottom hBN |
| T_top：bottom → top hBN（含 graphene 0.34 nm） | H_tot：地板 → 開口裡的 top hBN |
| T_tot = T_bot + T_top | H_m：地板 → 露出的 marker 頂 |
| T_m：SiO₂ → marker | P_h：光阻頂 → 旁邊露出的 hBN 面 |
| P_h0、P_m0：光阻頂 → 露出面（蝕刻前） | P_m：marker 上，光阻頂 → 露出的 marker 面 |
| | H_res：吃穿後留下的 SiO₂ 殘留台階 |

d_h = hBN 被吃掉的深度（要求的），d_S = SiO₂ 被吃掉的深度，Δ_m = marker 高度的變化（後 − 前）。

幾何關係：H_tot = T_tot − d_h + d_S；H_bot = T_bot − d_h + d_S；H_m = T_m + Δ_m + d_S；
P_h = P_r + d_h；P_m = P_r − Δ_m（P_r = 剩下的光阻）。

| 算法 | 公式 | 需要 |
|---|---|---|
| **R1** marker 當基準（不需要 SiO₂） | d_h = (T − T_m) − (H − H_m) − Δ_m | T 用 bottom（R1b）或 total（R1t）各算一次 |
| **R2** 光阻當尺（不需要 SiO₂） | d_h = (P_h − P_m) − [(P_h0 − P_m0)] − Δ_m | 有蝕刻前的掃描才扣中括號那一項 |
| **R2n** 光阻當尺、沒有 marker | d_h = P_h − P_h0 + r_PMMA·t | 以前量過的 r_PMMA |
| **R3** 以前同配方的 r_SiO₂ | d_h = T + r_SiO₂·t − H | R3b（bottom）/ R3t（total） |
| **R4** 吃穿後的殘留台階 | 選擇比 r_hBN / r_SiO₂ = T / H_res | 再乘 r_SiO₂ 得到 r_hBN |

- **自動選主要算法**：R1b → R1t → R2 → R3b → R3t → R2n → R4（第一個資料夠的）
- **marker 會不會變**：marker 是 R1、R2 的基準尺；它自己變高或變矮，算出來的 d_h 會偏同樣的量，所以要扣 Δ_m
- **各算法互相比對**（`_consistency`）：每一個算得出來的算法都算，彼此差太多會提醒是哪一個可疑
- **線寬檢查**（`_width_check`）：開口線寬太窄時（窗口寬度效應），提醒蝕刻率可能偏低
- **吃穿時間提示**（`_timing`）：用算出來的 r_hBN 估計 bottom hBN 還剩多少、多久會吃穿（含穿過 graphene），
  提醒底閘極短路的風險
- **參考速率**（`reference_rates`）：從同配方的舊紀錄找 r_SiO₂、r_PMMA（R2n、R3、R4 要用）

## 3. 很多筆一起看

| 功能 | 程式 | 方法 |
|---|---|---|
| 多個時間擬合 | `time_fit.py` | d(t) = r·t + c，權重 1/σ²；c < 0 → 起始延遲 t0 = −c / r；分段蝕刻每段都重新點火：d = r·(t − N·t0)；蝕穿的只是下限，不放進擬合 |
| 線寬比較 | `linewidth.py` | 同配方分組；r(w) = r∞·(1 − exp(−w / w₀))；可以用多時間擬合的斜率當蝕刻率 |
| 配方速率總表 | `rates.py` | 每個配方 × 材料：最近幾筆平均、筆數、最近日期、穩定度 |
| 管制圖、反推時間 | `control.py` | I chart：σ = 移動全距平均 / 1.128，±3σ；Western Electric 四條規則；目標深度 → 要蝕刻多久（含不確定度） |
| 趨勢、分組比較 | `trend.py`、`compare.py` | 蝕刻率趨勢（▲ = 蝕穿，下限）、分組平均 ± 標準差與選擇比 |
| RIE / ICP 時間建議 | `magic/fab/etchrate.py` | 蝕刻率 = (hBN + OE) / 時間（樣品紀錄、蝕刻紀錄）；建議時間 = (hBN + OE) / 中位數，範圍用 25%–75% |
| AFM 台階 | `afm.py` | 兩個平台 + 整條傾斜一起擬合 z = a + b·x + h·[高平台]，邊緣附近的點不用 |

## 4. 待確認 / 之後
- 起始延遲 t0 與分段蝕刻的模型，要更多不同 N 的紀錄才分得開
- 光阻當尺量 PMMA 損耗時，光阻蝕刻前厚度最好在同一片上量
