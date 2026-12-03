"""實際樣品（hBN / graphene / hBN 疊層，蝕刻後光阻還在）的蝕刻率：每一種算法各自一個區塊，帶完整的計算過程。

符號（示意圖 magic/gui/etch_methods_ui.py 的箭頭用同樣的名字）：

  蝕刻前（顯影後，沿著開口掃）          蝕刻後（光阻還在，同一條線再掃一次）
    T_bot  SiO2 → bottom hBN              H_bot  被吃過的地板 → 露出的 bottom hBN
    T_top  bottom → top hBN（含 graphene） H_tot  地板 → 開口裡的 top hBN
    T_tot  = T_bot + T_top                 H_m    地板 → 露出的 marker 頂
    T_m    SiO2 → marker                   P_h    光阻頂 → 旁邊露出的 hBN 面
    P_h0、P_m0  光阻頂 → 露出面（蝕刻前）   P_m    marker 上：光阻頂 → 露出的 marker 面
                                           H_res  吃穿後留下的 SiO2 殘留台階

  d_h = hBN 被吃掉的深度（要求的），d_S = SiO2 被吃掉的深度，Δ_m = marker 高度的變化（蝕刻後 − 蝕刻前）

  H_tot = T_tot − d_h + d_S     H_bot = T_bot − d_h + d_S     H_m = T_m + Δ_m + d_S
  P_h = P_r + d_h               P_m = P_r − Δ_m               （P_r = 剩下的光阻）

算法：
  R1  marker 當基準（不需要 SiO2）     d_h = (T − T_m) − (H − H_m) − Δ_m          T 用 bottom 或 total 各算一次
  R2  光阻當尺（不需要 SiO2）          d_h = (P_h − P_m) − [(P_h0 − P_m0)] − Δ_m    有蝕刻前的掃描才扣中括號那一項
  R2n 光阻當尺、沒有 marker            d_h = P_h − P_h0 + r_PMMA·t                  需要以前的 r_PMMA
  R3  以前同配方的 r_SiO2              d_h = T + r_SiO2·t − H
  R4  吃穿後的殘留台階                 選擇比 r_hBN / r_SiO2 = T / H_res            再乘 r_SiO2 得到 r_hBN
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

TOL_NM = 0.5
GRAPHENE_NM = 0.34

# 欄位：key → (符號, 名稱, 什麼時候 / 怎麼量, 示意圖的箭頭 (階段, 名字))
FIELDS = {
    "bot_before": ("T_bot", "bottom hBN 厚度", "顯影後、蝕刻前：沿著開口掃，SiO2 → bottom hBN 那一階", ("before", "T_bot")),
    "top_before": ("T_top", "top hBN 厚度（含 graphene）", "顯影後、蝕刻前：同一條線，bottom → top hBN 那一階",
                   ("before", "T_top")),
    "marker_before": ("T_m", "marker 厚度", "蝕刻前：SiO2 → marker 頂", ("before", "T_m")),
    "ph_before": ("P_h0", "hBN 旁的光阻台階（蝕刻前）", "顯影後、蝕刻前：光阻頂 → 開口裡露出的 hBN 面", ("before", "P_h")),
    "pm_before": ("P_m0", "marker 上的光阻台階（蝕刻前）", "顯影後、蝕刻前：marker 上，光阻頂 → 露出的 marker 面",
                  ("before", "P_m")),
    "bot_out": ("H_bot", "地板 → bottom hBN", "蝕刻後（光阻還在）：被吃過的 SiO2 地板 → 露出的 bottom hBN 頂",
                ("after", "H_bot")),
    "tot_out": ("H_tot", "地板 → top hBN", "蝕刻後：被吃過的 SiO2 地板 → 開口裡的 top hBN 頂（= h_hBN(total)）",
                ("after", "H_tot")),
    "marker_out": ("H_m", "地板 → marker", "蝕刻後：被吃過的 SiO2 地板 → 露出的 marker 頂", ("after", "H_m")),
    "ph_after": ("P_h", "hBN 旁的光阻台階（蝕刻後）", "蝕刻後：光阻頂 → 旁邊開口裡露出的 hBN 面（量平台中間，不要量邊緣）",
                 ("after", "P_h")),
    "pm_after": ("P_m", "marker 上的光阻台階（蝕刻後）", "蝕刻後：marker 上，光阻頂 → 露出的 marker 面", ("after", "P_m")),
    "res_step": ("H_res", "殘留台階", "蝕刻後：hBN 被吃完的地方，留下的 SiO2 台階 → 旁邊的地板", ("after", "H_res")),
}
STACK_KEYS = list(FIELDS)
MARKER_RESIST = {"none": "marker 上沒有光阻", "half": "marker 一半蓋著光阻", "full": "marker 整個被光阻蓋住"}
MARKER_MODES = {"fixed": "marker 高度不變（預設）", "delta": "marker 高度會變（我填變了多少）"}
RES_FROM = {"bot": "只有 bottom hBN 的地方（T_bot）", "tot": "整疊的地方（T_tot）"}
PRIMARY = {"auto": "自動選（R1 → R2 → R3）", "R1b": "R1 marker 當基準（bottom）", "R1t": "R1 marker 當基準（total）",
           "R2": "R2 光阻當尺", "R2n": "R2n 光阻當尺（沒有 marker）", "R3b": "R3 以前的 r_SiO2（bottom）",
           "R3t": "R3 以前的 r_SiO2（total）", "R4": "R4 殘留台階"}
AUTO_ORDER = ["R1b", "R1t", "R2", "R3b", "R3t", "R2n", "R4"]
# 每個算法要用的欄位（選了某個算法時，精靈只顯示這些；OPTIONAL = 有的話更好）
METHOD_FIELDS = {
    "R1b": ["bot_before", "marker_before", "bot_out", "marker_out"],
    "R1t": ["bot_before", "top_before", "marker_before", "tot_out", "marker_out"],
    "R2": ["ph_after", "pm_after", "ph_before", "pm_before"],
    "R3b": ["bot_before", "bot_out", "r_sio2_ref"],
    "R3t": ["bot_before", "top_before", "tot_out", "r_sio2_ref"],
    "R2n": ["ph_before", "ph_after", "r_resist_ref"],
    "R4": ["bot_before", "top_before", "res_step", "marker_before", "marker_out", "r_sio2_ref"],
}
METHOD_OPTIONAL = {"R2": ["ph_before", "pm_before"], "R4": ["top_before", "marker_before", "marker_out", "r_sio2_ref"]}
USES_MARKER = {"R1b", "R1t", "R2", "R4"}       # 用到 marker：「marker 上有沒有光阻」「marker 高度會不會變」才要填


def method_arrows(key):
    """這個算法在示意圖上用到的箭頭（含可以選填的）。"""
    return [FIELDS[f][3] for f in METHOD_FIELDS.get(key, []) if f in FIELDS]


# 每個算法「怎麼推導」的動畫腳本：view = 要看哪一步（before 蝕刻前掃描 / etch 蝕刻 / after 蝕刻後掃描 / compare 前後並排），
# hi = 亮起來的量，formula = 這一步得到的式子。最後一步介面會接上代入你的數字的計算過程。
_R1 = lambda T, H, extra="": [                                                     # noqa: E731
    dict(view="before", hi=[("before", "T_bot"), ("before", "T_m")] + ([("before", "T_top")] if T == "T_tot" else []),
         caption=f"蝕刻前（顯影後）沿著開口掃 AFM：從 SiO2 量到 hBN 頂 = {T}{extra}，量到 marker 頂 = T_m。",
         formula=f"蝕刻前：hBN 比 marker 高　{T} − T_m"),
    dict(view="etch", hi=[], caption="蝕刻 t 秒：開口裡的 hBN 被吃掉 d_h（要求的）；旁邊露出的 SiO2 地板也被吃掉 d_S（不知道多少）；"
                                     "marker 不會被吃（高度不變）。",
         formula="未知數：d_h（要的）、d_S（不知道）"),
    dict(view="after", hi=[("after", H), ("after", "H_m")],
         caption=f"蝕刻後同一條線再掃：{H}（地板 → hBN 頂）、H_m（地板 → marker 頂）。兩個都是從同一個被吃過的地板量的，"
                 "所以兩個都多了 d_S。",
         formula=f"{H} = {T} − d_h + d_S　　H_m = T_m + d_S"),
    dict(view="compare", hi=[("before", "T_bot"), ("before", "T_m"), ("after", H), ("after", "H_m")]
         + ([("before", "T_top")] if T == "T_tot" else []),
         caption=f"兩式相減，不知道的 d_S 剛好消掉：hBN 和 marker 的高度差，蝕刻後比蝕刻前少了 d_h。",
         formula=f"{H} − H_m = ({T} − T_m) − d_h　→　d_h = ({T} − T_m) − ({H} − H_m)"),
]
DERIVE = {
    "R1b": _R1("T_bot", "H_bot"),
    "R1t": _R1("T_tot", "H_tot", "（= T_bot + T_top）"),
    "R2": [
        dict(view="before", hi=[("before", "P_h"), ("before", "P_m")],
             caption="蝕刻前：光阻頂 → 開口裡的 hBN = P_h0；marker 上，光阻頂 → 露出的 marker = P_m0（兩處光阻原本的厚度）。"
                     "沒掃蝕刻前也可以，只是要假設兩處光阻原本一樣厚。",
             formula="蝕刻前：兩處光阻的厚度差　P_h0 − P_m0"),
        dict(view="etch", hi=[], caption="蝕刻：光阻被吃掉 d_P（兩處吃得一樣快）；開口裡的 hBN 被吃掉 d_h；marker 不變。"
                                         "光阻剩下多少（P_r）不用知道。",
             formula="光阻剩下 P_r（不用知道）"),
        dict(view="after", hi=[("after", "P_h"), ("after", "P_m")],
             caption="蝕刻後：hBN 旁邊，光阻頂到 hBN 面 = 剩下的光阻 + 被吃掉的 hBN；marker 上只有剩下的光阻。",
             formula="P_h = P_r + d_h　　P_m = P_r"),
        dict(view="compare", hi=[("after", "P_h"), ("after", "P_m"), ("before", "P_h"), ("before", "P_m")],
             caption="相減，P_r 消掉；再扣掉兩處光阻原本的厚度差，就是 hBN 被吃掉的深度。順便：marker 上的光阻變薄多少 = 光阻蝕刻率。",
             formula="d_h = (P_h − P_m) − (P_h0 − P_m0)　　r_PMMA = (P_m0 − P_m) / t"),
    ],
    "R3b": [
        dict(view="before", hi=[("before", "T_bot")], caption="蝕刻前沿著開口掃：SiO2 → bottom hBN = T_bot。",
             formula="蝕刻前：T_bot"),
        dict(view="etch", hi=[], caption="蝕刻 t 秒：hBN 被吃掉 d_h；SiO2 地板被吃掉 d_S。這一片沒有 marker 可以消掉 d_S，"
                                         "改用以前同配方紀錄的 SiO2 蝕刻率估計。",
             formula="d_S = r_SiO2 × t（以前同配方的紀錄）"),
        dict(view="after", hi=[("after", "H_bot")], caption="蝕刻後：地板 → bottom hBN = H_bot，多了 d_S、少了 d_h。",
             formula="H_bot = T_bot − d_h + d_S"),
        dict(view="compare", hi=[("before", "T_bot"), ("after", "H_bot")], caption="移項，把 d_S 換成 r_SiO2 × t。"
                                                                                  "r_SiO2 不準，d_h 就跟著不準（看總表的互相比對）。",
             formula="d_h = T_bot + r_SiO2 × t − H_bot"),
    ],
    "R2n": [
        dict(view="before", hi=[("before", "P_h")], caption="蝕刻前：光阻頂 → 開口裡的 hBN = P_h0（就是光阻原本的厚度）。",
             formula="蝕刻前：P_h0 = 光阻原本的厚度"),
        dict(view="etch", hi=[], caption="蝕刻：光阻被吃掉 r_PMMA × t（用以前同配方紀錄的光阻蝕刻率，R2 會順便算出來）；"
                                         "hBN 被吃掉 d_h。沒有 marker 也可以用。",
             formula="光阻剩下 P_h0 − r_PMMA × t"),
        dict(view="after", hi=[("after", "P_h")], caption="蝕刻後：光阻頂 → hBN 面 = 剩下的光阻 + 被吃掉的 hBN。",
             formula="P_h = (P_h0 − r_PMMA × t) + d_h"),
        dict(view="compare", hi=[("before", "P_h"), ("after", "P_h")], caption="移項就得到 d_h。",
             formula="d_h = P_h − P_h0 + r_PMMA × t"),
    ],
    "R4": [
        dict(view="before", hi=[("before", "T_bot")], caption="蝕刻前：bottom hBN 的厚度 T_bot（只有 bottom 的地方；選「整疊」就用 T_tot）。",
             formula="蝕刻前：T_bot"),
        dict(view="etch", hi=[], caption="蝕刻太久，bottom hBN 被吃完。吃完之前，它下面的 SiO2 被 hBN 保護、一點都沒被吃；"
                                         "旁邊露出的 SiO2 一直在被吃。",
             formula="hBN 吃完花了 T_bot / r_hBN 秒"),
        dict(view="compare", hi=[("before", "T_bot"), ("after", "H_res")],
             caption="所以 hBN 原本在的地方，留下一塊比旁邊高的 SiO2 台階 H_res = 那段時間旁邊的 SiO2 被吃掉的深度。",
             formula="H_res = r_SiO2 × T_bot / r_hBN"),
        dict(view="compare", hi=[("before", "T_bot"), ("after", "H_res")],
             caption="移項：選擇比 r_hBN / r_SiO2 = T_bot / H_res；r_SiO2 用這一片的 marker（或以前的紀錄）。",
             formula="r_hBN = r_SiO2 × T_bot / H_res"),
    ],
}
DERIVE["R3t"] = [dict(d, caption=d["caption"].replace("T_bot", "T_tot").replace("H_bot", "H_tot").replace("bottom hBN", "top hBN"),
                      formula=d["formula"].replace("T_bot", "T_tot").replace("H_bot", "H_tot"),
                      hi=[(a, {"T_bot": "T_bot", "H_bot": "H_tot"}.get(b, b)) for a, b in d["hi"]]
                      + ([("before", "T_top")] if d["view"] in ("before", "compare") else []))
                 for d in DERIVE["R3b"]]


# 測試片（去光阻後量）的量法怎麼推導：stage = 精靈左邊的流程（0 準備樣品 … 4 蝕刻 … 6 量測），hi = 亮的箭頭
DERIVE_TEST_SIO2 = {
    "afm_step": [dict(stage=6, hi=["sio2_step"],
                      caption="去光阻後量 AFM：被光阻保護的 SiO2 和旁邊露出來被吃過的 SiO2 之間的台階，就是 SiO2 被吃掉的深度。",
                      formula="d_SiO2 = SiO2 台階")],
    "ellipsometer": [dict(stage=0, hi=["sio2_before"], caption="蝕刻前用膜厚儀 / 橢偏儀量 SiO2 的厚度 h。",
                          formula="蝕刻前：h"),
                     dict(stage=6, hi=["sio2_after"], caption="蝕刻後在露出來的地方再量一次 h'，少掉的就是被吃掉的深度。",
                          formula="d_SiO2 = h − h'")],
    "marker": [dict(stage=0, hi=["marker_before"], caption="蝕刻前量 marker 的厚度 T_m（SiO2 → marker 頂）。",
                    formula="蝕刻前：T_m"),
               dict(stage=4, hi=[], caption="蝕刻：marker 旁邊露出的 SiO2 被吃掉 d_SiO2；marker 本身（Cr/Au）通常不會被吃。",
                    formula="marker 被吃了才要填 T'_m"),
               dict(stage=6, hi=["marker_out", "marker_after_own"],
                    caption="蝕刻後從被吃過的地板量到 marker 頂 = H_m,out，比 marker 自己的厚度 T'_m（沒被吃 = T_m）多出來的就是 d_SiO2。",
                    formula="d_SiO2 = H_m,out − T'_m　（T'_m 空白 = T_m）")],
    "none": [dict(stage=6, hi=[], caption="沒有量 SiO2：材料只能用「圖案內台階」，也算不出選擇比。", formula="d_SiO2：沒有")],
}
DERIVE_TEST_MAT = {
    "inside": [dict(stage=0, hi=["mat_before"], caption="蝕刻前量材料的厚度 T（建議量：才知道有沒有蝕穿）。", formula="蝕刻前：T"),
               dict(stage=4, hi=[], caption="蝕刻：開口裡的材料被吃掉 d；被光阻蓋住的地方不變。", formula="開口裡剩 T' = T − d"),
               dict(stage=6, hi=["mat_step"], caption="去光阻後，在同一片材料上量「被保護的地方 − 被吃的地方」的台階 S。"
                                                     "兩邊都是材料，SiO2 怎麼被吃都沒關係。",
                    formula="d = S = T − T'")],
    "outside": [dict(stage=0, hi=["mat_before"], caption="蝕刻前量材料的厚度 T（從 SiO2 量到材料頂）。", formula="蝕刻前：T"),
                dict(stage=4, hi=[], caption="蝕刻：材料被吃掉 d；旁邊露出的 SiO2 也被吃掉 d_SiO2（地板變低）。",
                     formula="未知：d（要的）、d_SiO2（上面量的）"),
                dict(stage=6, hi=["mat_out"], caption="蝕刻後從被吃過的地板量到材料頂 = H_out：材料少了 d，地板低了 d_SiO2。",
                     formula="H_out = T − d + d_SiO2　→　d = T + d_SiO2 − H_out")],
}


CAT_FREE = "不需要 SiO2"
CAT_SIO2 = "需要 SiO2 蝕刻率"
CAT_RESIST = "需要光阻蝕刻率"


@dataclass
class Block:
    """一種算法的完整區塊。"""
    key: str
    title: str
    category: str
    ok: bool = False
    missing: list = field(default_factory=list)       # 還缺哪幾格（名稱）
    inputs: list = field(default_factory=list)        # [(符號, 值的文字, 怎麼量的)]
    assumptions: list = field(default_factory=list)
    formula: str = ""
    steps: list = field(default_factory=list)         # 代入數字的每一步
    d: float | None = None
    sd: float | None = None
    r: float | None = None
    sr: float | None = None
    lower_bound: bool = False
    extras: list = field(default_factory=list)        # 順便得到的量
    warnings: list = field(default_factory=list)
    arrows: list = field(default_factory=list)        # [(階段, 箭頭名字)]
    primary: bool = False
    diff: float | None = None                         # 和主要算法差多少 nm
    agree: bool | None = None

    def result_text(self, mat="hBN"):
        if not self.ok:
            return "缺：" + "、".join(self.missing)
        return f"r_{mat} {'≥' if self.lower_bound else '='} {self.r:.4g} ± {self.sr:.2g} nm/s"

    def text(self, mat="hBN", expanded=True):
        head = f"{self.title}　［{self.category}］" + ("　★ 主要" if self.primary else "")
        if not self.ok:
            return head + "\n  還不能算，缺：" + "、".join(self.missing)
        out = [head, f"  結果：{self.result_text(mat)}　（d = {self.d:.2f} ± {self.sd:.2f} nm）"]
        if self.diff is not None:
            out.append(f"  和主要算法差 {self.diff:+.2f} nm {'✓' if self.agree else '⚠ 超過誤差範圍'}")
        for w in self.warnings:
            out.append("  ⚠ " + w)
        if not expanded:
            return "\n".join(out)
        out.append("  用到的量")
        out += [f"    {s:<6}= {v}　{how}" for s, v, how in self.inputs]
        out.append("  假設")
        out += [f"    {a}" for a in self.assumptions]
        out.append("  公式")
        out.append(f"    {self.formula}")
        out.append("  計算")
        out += [f"    {s}" for s in self.steps]
        if self.extras:
            out.append("  順便得到")
            out += [f"    {s}" for s in self.extras]
        return "\n".join(out)


@dataclass
class StackResult:
    blocks: list
    primary: Block | None
    timing: list = field(default_factory=list)        # 吃穿、剩餘時間的提示（文字）
    checks: list = field(default_factory=list)        # [(ok, 文字)]
    warnings: list = field(default_factory=list)
    values: dict = field(default_factory=dict)        # 示意圖用：T_bot、T_top、T_m、d_h、d_S、P_r…
    d_sio2: float | None = None
    s_sio2: float | None = None
    r_resist: float | None = None
    sr_resist: float | None = None
    resist_life: float | None = None
    through: bool = False
    measures: dict = field(default_factory=dict)

    def block(self, key):
        return next((b for b in self.blocks if b.key == key), None)

    def summary_rows(self, mat="hBN"):
        """總表：[(算法, 結果, 狀態)]。"""
        rows = []
        for b in self.blocks:
            if b.ok:
                state = "主要" if b.primary else ("交叉檢查 ✓" if b.agree else "交叉檢查 ⚠ 差太多" if b.agree is False
                                                 else "只是下限" if b.lower_bound else "")
                rows.append((b.title, b.result_text(mat), state))
            else:
                rows.append((b.title, "—", "缺：" + "、".join(b.missing)))
        return rows

    def text(self, mat="hBN", expanded=True):
        out = ["【總表】"]
        out += [f"  {t}：{r}　{s}".rstrip() for t, r, s in self.summary_rows(mat)]
        if self.timing:
            out.append("【吃穿與剩餘時間】")
            out += ["  " + s for s in self.timing]
        out.append("【每個算法】" + ("" if expanded else "（計算過程收起來了）"))
        for b in self.blocks:
            out.append(b.text(mat, expanded))
        return "\n".join(out)


def _q(*s):
    return math.sqrt(sum((x or 0.0) ** 2 for x in s))


def _fmt(m, s):
    return f"{m:.2f} ± {s:.2f} nm"


def compute_stack(inp, t, parse_values, single_sigma=1.0):
    """inp：EtchInput（sample_kind == "stack"）；t：蝕刻時間（秒）。回傳 StackResult。
    多點量測用平均 ± 標準差；只量一點的用 single_sigma（預設 ±1 nm）。"""
    mat = inp.material or "hBN"
    M, S, raw = {}, {}, {}
    for key, (sym, name, how, _) in FIELDS.items():
        m = parse_values(getattr(inp, key, ""), f"{sym}（{name}）")
        if m is not None:
            raw[key] = m
            M[key] = m.mean
            S[key] = m.std if m.n > 1 else single_sigma
    res = StackResult([], None, measures=raw)

    def have(*keys):
        return all(k in M for k in keys)

    def need(*keys):
        return [f"{FIELDS[k][0]}（{FIELDS[k][1]}）" for k in keys if k not in M]

    def row(key):
        sym, name, how, _ = FIELDS[key]
        n = raw[key].n
        return (sym, _fmt(M[key], S[key]) + ("" if n > 1 else "（單點）"), how)

    # ---- marker 高度的變化
    dm, sdm, dm_txt = 0.0, 0.0, ""
    if getattr(inp, "marker_mode", "fixed") == "delta":
        mm = parse_values(getattr(inp, "marker_delta", ""), "marker 高度變化 Δ_m")
        if mm is None:
            res.warnings.append("選了「marker 高度會變」但沒有填 Δ_m：先當作 0")
        else:
            dm, sdm = mm.mean, (mm.std if mm.n > 1 else 0.0)
            dm_txt = f"Δ_m = {dm:+.2f} nm（{'變高' if dm > 0 else '變矮'}）"
    marker_assume = ("marker 高度變了 Δ_m（你填的）" if dm_txt else "marker 沒被吃、也沒變高（Δ_m = 0）")

    # ---- 參考的蝕刻率
    rs = parse_values(getattr(inp, "r_sio2_ref", ""), "以前的 r_SiO2")
    rp = parse_values(getattr(inp, "r_resist_ref", ""), "以前的 r_PMMA")
    T = {}
    if have("bot_before"):
        T["bot"] = (M["bot_before"], S["bot_before"], "T_bot")
    if have("bot_before", "top_before"):
        T["tot"] = (M["bot_before"] + M["top_before"], _q(S["bot_before"], S["top_before"]), "T_tot")
    H = {"bot": "bot_out", "tot": "tot_out"}
    name = {"bot": "bottom", "tot": "total"}

    if have("marker_before", "marker_out"):               # marker 給的 SiO2 深度（R1 順便得到、R4 也要用）
        res.d_sio2 = M["marker_out"] - M["marker_before"] - dm
        res.s_sio2 = _q(S["marker_out"], S["marker_before"], sdm)

    def finish(b, d, sd):
        b.ok = True
        b.d, b.sd = d, sd
        b.r, b.sr = d / t, sd / t
        b.steps.append(f"r_{mat} = d_h / t = {d:.2f} / {t:g} = {b.r:.4f} ± {b.sr:.4f} nm/s")
        if d < -max(TOL_NM, 2 * sd):
            b.warnings.append("算出來是負的：確認蝕刻前、後有沒有填反，或有沒有殘膠")
        return b

    def tot_inputs(which):
        rows = [row("bot_before")]
        if which == "tot":
            rows.append(row("top_before"))
        return rows

    def t_step(which):
        if which == "tot":
            return [f"T_tot = T_bot + T_top = {M['bot_before']:.2f} + {M['top_before']:.2f} = {T['tot'][0]:.2f} nm"]
        return []

    # ================================================================ R1：marker 當基準
    for which in ("bot", "tot"):
        b = Block(f"R1{which[0]}", f"R1　marker 當基準（{name[which]}）", CAT_FREE,
                  arrows=[("before", "T_bot"), ("before", "T_m"), ("after", f"H_{which}"), ("after", "H_m")]
                  + ([("before", "T_top")] if which == "tot" else []))
        keys = ["bot_before"] + (["top_before"] if which == "tot" else []) + ["marker_before", H[which], "marker_out"]
        b.missing = need(*keys)
        if not b.missing:
            Tv, sT, Ts = T[which]
            Hs = FIELDS[H[which]][0]
            b.inputs = tot_inputs(which) + [row("marker_before"), row(H[which]), row("marker_out")]
            b.assumptions = [marker_assume, "hBN 旁邊和 marker 旁邊的 SiO2 吃得一樣深",
                             "各自量到旁邊地板的台階（不直接比兩個離很遠的頂面）"]
            b.formula = f"d_h = ({Ts} − T_m) − ({Hs} − H_m)" + (" − Δ_m" if dm_txt else "")
            d = (Tv - M["marker_before"]) - (M[H[which]] - M["marker_out"]) - dm
            sd = _q(sT, S["marker_before"], S[H[which]], S["marker_out"], sdm)
            b.steps = t_step(which) + [
                f"d_h = ({Tv:.2f} − {M['marker_before']:.2f}) − ({M[H[which]]:.2f} − {M['marker_out']:.2f})"
                + (f" − ({dm:+.2f})" if dm_txt else ""),
                f"    = {Tv - M['marker_before']:.2f} − ({M[H[which]] - M['marker_out']:.2f})"
                + (f" − ({dm:+.2f})" if dm_txt else "") + f" = {d:.2f} nm",
                f"誤差：各個量的誤差平方相加再開根號 → ± {sd:.2f} nm"]
            ds = M["marker_out"] - M["marker_before"] - dm
            sds = _q(S["marker_out"], S["marker_before"], sdm)
            b.extras = [f"d_S = H_m − T_m" + (" − Δ_m" if dm_txt else "") + f" = {ds:.2f} ± {sds:.2f} nm",
                        f"r_SiO2 = d_S / t = {ds / t:.4f} nm/s"]
            if ds > TOL_NM:
                b.extras.append(f"選擇比 r_{mat} / r_SiO2 = {d / ds:.3g}")
            finish(b, d, sd)
            if res.d_sio2 is None:
                res.d_sio2, res.s_sio2 = ds, sds
        res.blocks.append(b)

    # ================================================================ R2：光阻當尺
    b = Block("R2", "R2　光阻當尺", CAT_FREE, arrows=[("after", "P_h"), ("after", "P_m")])
    b.missing = need("ph_after", "pm_after")
    if not b.missing:
        both = have("ph_before", "pm_before")
        b.inputs = [row("ph_after"), row("pm_after")] + ([row("ph_before"), row("pm_before")] if both else [])
        raw_a = M["ph_after"] - M["pm_after"]
        if both:
            b.arrows += [("before", "P_h"), ("before", "P_m")]
            raw_b = M["ph_before"] - M["pm_before"]
            d = raw_a - raw_b - dm
            sd = _q(S["ph_after"], S["pm_after"], S["ph_before"], S["pm_before"], sdm)
            b.assumptions = [marker_assume, "兩處的光阻吃得一樣快（原本不一樣厚沒關係：蝕刻前的掃描已經扣掉）"]
            b.formula = "d_h = (P_h − P_m) − (P_h0 − P_m0)" + (" − Δ_m" if dm_txt else "")
            b.steps = [f"蝕刻後：P_h − P_m = {M['ph_after']:.2f} − {M['pm_after']:.2f} = {raw_a:.2f} nm",
                       f"蝕刻前：P_h0 − P_m0 = {M['ph_before']:.2f} − {M['pm_before']:.2f} = {raw_b:.2f} nm"
                       "（兩處光阻原本的厚度差）",
                       f"d_h = {raw_a:.2f} − ({raw_b:.2f})" + (f" − ({dm:+.2f})" if dm_txt else "") + f" = {d:.2f} nm",
                       f"誤差 → ± {sd:.2f} nm"]
            dp = M["pm_before"] - M["pm_after"] - dm
            sdp = _q(S["pm_before"], S["pm_after"], sdm)
            res.r_resist, res.sr_resist = dp / t, sdp / t
            b.extras = [f"光阻被吃掉 d_P = P_m0 − P_m" + (" − Δ_m" if dm_txt else "") + f" = {dp:.2f} ± {sdp:.2f} nm",
                        f"r_PMMA = d_P / t = {dp / t:.4f} ± {sdp / t:.4f} nm/s（可以存起來，之後沒有 marker 的樣品用）"]
        else:
            d = raw_a - dm
            sd = _q(S["ph_after"], S["pm_after"], sdm)
            b.assumptions = [marker_assume, "hBN 旁和 marker 上的光阻原本一樣厚、吃得一樣快"
                                            "（有顯影後的掃描就能把厚度差扣掉：填 P_h0、P_m0）"]
            b.formula = "d_h = P_h − P_m" + (" − Δ_m" if dm_txt else "")
            b.steps = [f"d_h = {M['ph_after']:.2f} − {M['pm_after']:.2f}" + (f" − ({dm:+.2f})" if dm_txt else "")
                       + f" = {d:.2f} nm", f"誤差 → ± {sd:.2f} nm"]
            b.warnings.append("沒有蝕刻前的光阻台階：兩處光阻原本的厚度差（常見幾 nm）會直接算進 d_h")
        finish(b, d, sd)
    res.blocks.append(b)

    # ================================================================ R3：以前同配方的 r_SiO2
    for which in ("bot", "tot"):
        b = Block(f"R3{which[0]}", f"R3　以前同配方的 r_SiO2（{name[which]}）", CAT_SIO2,
                  arrows=[("before", "T_bot"), ("after", f"H_{which}")] + ([("before", "T_top")] if which == "tot" else []))
        keys = ["bot_before"] + (["top_before"] if which == "tot" else []) + [H[which]]
        b.missing = need(*keys) + ([] if rs is not None else ["以前同配方的 r_SiO2"])
        if not b.missing:
            Tv, sT, Ts = T[which]
            Hs = FIELDS[H[which]][0]
            srs = rs.std if rs.n > 1 else 0.0
            b.inputs = tot_inputs(which) + [row(H[which]),
                                            ("r_SiO2", f"{rs.mean:.4f} ± {srs:.4f} nm/s" + (f"（{rs.n} 筆）" if rs.n > 1 else "（1 筆）"),
                                             "同配方、去光阻量過 SiO2 的紀錄")]
            b.assumptions = ["SiO2 每次吃得一樣快（同配方、同機台狀況）", "不需要 marker"]
            b.formula = f"d_h = {Ts} + r_SiO2 × t − {Hs}"
            ds = rs.mean * t
            d = Tv + ds - M[H[which]]
            sd = _q(sT, S[H[which]], srs * t)
            b.steps = t_step(which) + [f"d_S = r_SiO2 × t = {rs.mean:.4f} × {t:g} = {ds:.2f} nm",
                                       f"d_h = {Tv:.2f} + {ds:.2f} − {M[H[which]]:.2f} = {d:.2f} nm",
                                       f"誤差（含 r_SiO2 的 ± {srs * t:.2f} nm）→ ± {sd:.2f} nm"]
            if rs.n == 1:
                b.warnings.append("r_SiO2 只有 1 筆紀錄：不知道每次差多少，誤差會低估")
            finish(b, d, sd)
            if have("marker_before", "marker_out"):
                est = M["marker_out"] - M["marker_before"] - ds
                tol = max(1.0, 2 * _q(S["marker_out"], S["marker_before"], srs * t))
                b.extras.append(f"反推 marker 高度變化 Δ_m ≈ H_m − T_m − d_S = {est:+.2f} nm"
                                + ("（在誤差內，marker 沒變）" if abs(est) <= tol else "　⚠ marker 可能變了"))
        res.blocks.append(b)

    # ================================================================ R2n：光阻當尺、沒有 marker
    b = Block("R2n", "R2n　光阻當尺（沒有 marker，用以前的 r_PMMA）", CAT_RESIST,
              arrows=[("before", "P_h"), ("after", "P_h")])
    b.missing = need("ph_before", "ph_after") + ([] if rp is not None else ["以前同配方的 r_PMMA"])
    if not b.missing:
        srp = rp.std if rp.n > 1 else 0.0
        b.inputs = [row("ph_before"), row("ph_after"),
                    ("r_PMMA", f"{rp.mean:.4f} ± {srp:.4f} nm/s" + (f"（{rp.n} 筆）" if rp.n > 1 else "（1 筆）"),
                     "同配方、有 marker 的紀錄（R2 順便得到的）")]
        b.assumptions = ["光阻每次吃得一樣快", "同一個開口蝕刻前、後各掃一次"]
        b.formula = "d_h = P_h − P_h0 + r_PMMA × t"
        dp = rp.mean * t
        d = M["ph_after"] - M["ph_before"] + dp
        sd = _q(S["ph_after"], S["ph_before"], srp * t)
        b.steps = [f"光阻被吃掉 d_P = r_PMMA × t = {rp.mean:.4f} × {t:g} = {dp:.2f} nm",
                   f"d_h = {M['ph_after']:.2f} − {M['ph_before']:.2f} + {dp:.2f} = {d:.2f} nm", f"誤差 → ± {sd:.2f} nm"]
        finish(b, d, sd)
    res.blocks.append(b)

    # ================================================================ R4：殘留台階
    which = getattr(inp, "res_from", "bot") or "bot"
    b = Block("R4", "R4　吃穿後的殘留台階", CAT_SIO2, arrows=[("before", "T_bot"), ("after", "H_res")]
              + ([("before", "T_top")] if which == "tot" else []))
    keys = ["bot_before"] + (["top_before"] if which == "tot" else []) + ["res_step"]
    b.missing = need(*keys)
    r_s, sr_s, src = None, 0.0, ""
    if res.d_sio2 is not None and res.d_sio2 > TOL_NM:
        r_s, sr_s, src = res.d_sio2 / t, (res.s_sio2 or 0) / t, "這一片的 marker（d_S / t）"
    elif rs is not None:
        r_s, sr_s, src = rs.mean, (rs.std if rs.n > 1 else 0.0), "以前同配方的紀錄"
    if not b.missing and r_s is None:
        b.missing = ["r_SiO2（marker 的 T_m、H_m，或以前同配方的 r_SiO2）"]
    if not b.missing:
        Tv, sT, Ts = T[which]
        hr, shr = M["res_step"], S["res_step"]
        b.inputs = tot_inputs(which) + [row("res_step"), ("r_SiO2", f"{r_s:.4f} ± {sr_s:.4f} nm/s", src)]
        b.assumptions = ["hBN 吃完之前，它下面的 SiO2 完全沒被吃", f"殘留台階是在{RES_FROM[which]}量的"]
        b.formula = f"H_res = {Ts} × r_SiO2 / r_{mat}　→　r_{mat} = r_SiO2 × {Ts} / H_res"
        if hr <= TOL_NM:
            b.missing = ["H_res 太小（要大於 0.5 nm）"]
        else:
            sel = Tv / hr
            r = r_s * sel
            rel = _q(sT / Tv if Tv else 0, shr / hr, sr_s / r_s if r_s else 0)
            b.steps = t_step(which) + [f"選擇比 r_{mat} / r_SiO2 = {Ts} / H_res = {Tv:.2f} / {hr:.2f} = {sel:.3g}",
                                       f"r_{mat} = {r_s:.4f} × {sel:.3g} = {r:.4f} ± {abs(r) * rel:.4f} nm/s"]
            b.ok = True
            b.r, b.sr = r, abs(r) * rel
            b.d, b.sd = r * t, abs(r) * rel * t
            b.extras = [f"吃穿的時間 t* = {Ts} / r_{mat} = {Tv / r:.0f} s（之後那裡的 SiO2 又被吃了 {max(t - Tv / r, 0):.0f} s）",
                        "d 是「如果 hBN 夠厚會被吃掉多少」= r × t"]
    res.blocks.append(b)

    _pick_primary(res, inp, T, t)
    _consistency(res, M, S, T, mat)
    _timing(res, inp, M, S, T, t, mat, rp, dm)
    res.values = dict(T_bot=M.get("bot_before"), T_top=M.get("top_before"), T_m=M.get("marker_before"),
                      d_h=res.primary.d if res.primary else None, d_S=res.d_sio2, P_r=M.get("pm_after"), dm=dm)
    return res


def _pick_primary(res, inp, T, t):
    want = getattr(inp, "primary_method", "auto") or "auto"
    ok = [b for b in res.blocks if b.ok]
    # 算出來 ≥ 那一層的厚度：那裡已經吃穿，這個算法只剩下限
    for b in ok:
        which = "tot" if b.key.endswith("t") else "bot" if b.key in ("R1b", "R3b") else None
        if which and which in T and b.d >= T[which][0] - max(TOL_NM, 2 * b.sd):
            b.lower_bound = True
            b.warnings.append(f"算出來被吃掉的深度 ≥ {T[which][2]}：這裡已經吃穿，H 量到的不是 hBN 了，只能當下限"
                              + ("；改看 total 那一組" if which == "bot" else ""))
    pick = next((b for b in ok if b.key == want), None)
    if pick is None:
        if want != "auto" and ok:
            res.warnings.append(f"指定的主要算法「{PRIMARY.get(want, want)}」資料不夠，改用自動選的")
        pick = next((res.block(k) for k in AUTO_ORDER if res.block(k) in ok and not res.block(k).lower_bound), None) \
            or next((res.block(k) for k in AUTO_ORDER if res.block(k) in ok), None)
    if pick is not None:
        pick.primary = True
        res.primary = pick
        for b in ok:
            if b is pick:
                continue
            b.diff = b.d - pick.d
            if b.lower_bound:                              # 只是下限：不拿來比
                continue
            b.agree = abs(b.diff) <= max(1.0, 2 * _q(b.sd, pick.sd))
            res.checks.append((b.agree, f"{b.title.split('　')[0]} 和主要算法差 {b.diff:+.2f} nm"))
        bad = [b for b in ok if b.agree is False]
        if bad:
            why = []
            keys = {b.key for b in bad} | {pick.key}
            if keys & {"R3b", "R3t"} and keys & {"R1b", "R1t", "R2"}:
                why.append("marker 高度變了（R1、R2 會一起偏，R3 不會）或這次 SiO2 吃得和以前不一樣快")
            if "R2" in keys and keys & {"R1b", "R1t"}:
                why.append("兩處光阻原本不一樣厚（沒填蝕刻前的 P_h0、P_m0 時）")
            if {"R1b", "R1t"} <= keys or {"R3b", "R3t"} <= keys:
                why.append("bottom 單層區和整疊的地方吃得不一樣深，或其中一處已經吃穿")
            res.warnings.append("算法之間差超過誤差範圍：" + "、".join(b.title.split("　")[0] for b in bad)
                                + ("。可能的原因：" + "；".join(why) if why else ""))


def _consistency(res, M, S, T, mat):
    if "bot_out" in M and "tot_out" in M and "top_before" in M:
        step = M["tot_out"] - M["bot_out"]
        diff = step - M["top_before"]
        tol = max(1.0, 2 * _q(S["tot_out"], S["bot_out"], S["top_before"]))
        ok = abs(diff) <= tol
        res.checks.append((ok, f"蝕刻後 bottom → top 那一階 = H_tot − H_bot = {step:.2f} nm，蝕刻前 T_top = "
                               f"{M['top_before']:.2f} nm，差 {diff:+.2f} nm"
                               + ("（top、bottom 吃得一樣深）" if ok else "")))
        if not ok:
            res.warnings.append(f"H_tot − H_bot（{step:.2f} nm）和 T_top（{M['top_before']:.2f} nm）差 {diff:+.2f} nm："
                                "top、bottom 被吃掉的深度不一樣，或 bottom 單層區已經吃穿")


def _timing(res, inp, M, S, T, t, mat, rp, dm):
    p = res.primary
    if p is None or not p.r or p.r <= 0:
        return
    r, d = p.r, p.d
    out = res.timing
    tol = max(TOL_NM, 2 * p.sd)
    r_s = (res.d_sio2 / t) if res.d_sio2 and res.d_sio2 > 0 else None

    def line(label, thick, what_next):
        left = thick - d
        if left > tol:
            out.append(f"{label}：還剩 {left:.1f} nm → 再 {left / r:.0f} s {what_next}（總共 {thick / r:.0f} s）")
            return False
        over = max(-left, 0.0)
        out.append(f"{label}：已經吃穿（{thick / r:.0f} s 就吃完，多吃了 {over / r:.0f} s）")
        return True
    if "top_before" in M:
        if line("到 graphene（top hBN 吃完）", M["top_before"], "碰到 graphene"):
            out[-1] += f"；已經吃進 bottom hBN {max(d - M['top_before'], 0):.1f} nm"
    thr_bot = thr_tot = False
    if "bot" in T:
        thr_bot = line("只有 bottom hBN 的地方", T["bot"][0], "吃穿")
    if "tot" in T:
        thr_tot = line("整疊（開口裡）", T["tot"][0], "吃穿")
    res.through = thr_tot or (thr_bot and "tot" not in T)
    if thr_bot or thr_tot:
        extra = ""
        if r_s and "bot" in T:
            extra = f"（那裡的 SiO2 已經多被吃約 {r_s * max(t - T['bot'][0] / r, 0):.1f} nm）"
        out.append("吃穿之後：SiO2 開始被吃，地板不平" + extra + "；那裡的 H 不再是 hBN，改用 total 或殘留台階（R4）")
    out.append("繼續蝕刻：吃穿後 contact 要爬的台階變高（金屬要鍍更厚），contact 下的 SiO2 變薄（back gate 容易漏電）")
    # 光阻還能撐多久
    r_p = res.r_resist if res.r_resist and res.r_resist > 0 else (rp.mean if rp is not None and rp.mean > 0 else None)
    left = M.get("pm_after")
    if left is not None:
        left = left + dm                                   # P_m = P_r − Δ_m
    if r_p and left is not None:
        res.resist_life = left / r_p
        out.append(f"光阻：marker 上還剩 {left:.0f} nm，r_PMMA = {r_p:.3g} nm/s → 再 {left / r_p:.0f} s 就吃完"
                   "（被保護的地方也會開始被吃）")
    elif r_p is None:
        out.append("光阻還能撐多久：要有 r_PMMA（填蝕刻前、後的 P_m，或以前同配方的 r_PMMA）")
    lw = str(getattr(inp, "meas_width", "") or "").strip()
    if lw:
        out.append(f"量測位置的開口寬度：{lw}（窄開口吃得比寬的慢；不同寬度的蝕刻率不要直接比）")


def reference_rates(df, inp, exclude_id=None):
    """同配方（機台、氣體、流量、功率、壓力一樣）的紀錄裡的 r_SiO2、r_光阻：dict(sio2=[...], resist=[...])。"""
    out = {"sio2": [], "resist": []}
    if df is None or len(df) == 0:
        return out

    def blank(x):
        return x is None or str(x).strip() in ("", "nan", "None")

    def same(a, b):
        if blank(a) or blank(b):
            return blank(a) and blank(b)
        try:
            return abs(float(a) - float(b)) <= 1e-6 * max(1.0, abs(float(b)))
        except (TypeError, ValueError):
            return str(a).strip() == str(b).strip()
    gases = [(g, f) for g, f in inp.gases if str(g).strip()][:3]
    for _, r in df.iterrows():
        if exclude_id is not None and str(r.get("Record ID", "")) == str(exclude_id):
            continue
        if str(r.get("Method", "")).strip() != str(inp.instrument).strip():
            continue
        ok = True
        for i in range(3):
            g, f = gases[i] if i < len(gases) else ("", "")
            rg = str(r.get(f"Gas {i + 1}", "") or "").strip()
            rg = "" if rg == "nan" else rg
            if rg != str(g).strip() or not same(r.get(f"Flow {i + 1} (sccm)"), f or None):
                ok = False
                break
        if not ok:
            continue
        if not (same(r.get("ICP power (W)"), inp.icp_power or None) and same(r.get("RF power (W)"), inp.rf_power or None)):
            continue
        for col, key in (("R_SiO2(nm/sec)", "sio2"), ("R_resist (nm/sec)", "resist")):
            try:
                v = float(r.get(col))
            except (TypeError, ValueError):
                continue
            if v == v and v > 0:
                out[key].append(v)
    return out


def blocks_for_test(inp, res):
    """測試片（單一材料、去光阻後量）：把原本的計算包成同樣格式的區塊。"""
    mat = inp.material or "材料"
    inside = inp.mat_method == "inside"
    b = Block("T1" if inside else "T2",
              "T1　圖案內台階（去光阻後直接量）" if inside else "T2　從基板量（T + d_SiO2 − H_out）",
              CAT_FREE if inside else CAT_SIO2, ok=True, primary=True)
    names = {"mat_before": ("T", "塗光阻前：SiO2 → 材料頂"), "mat_step": ("S", "去光阻後：材料上 保護區 − 蝕刻區 的台階"),
             "mat_out": ("H_out", "去光阻後：被吃過的 SiO2 → 材料頂"), "marker_before": ("T_m", "蝕刻前：SiO2 → marker 頂"),
             "marker_out": ("H_m", "去光阻後：被吃過的 SiO2 → marker 頂"),
             "marker_after_own": ("T'_m", "去光阻後：marker 自己的厚度"),
             "sio2_step": ("S_SiO2", "去光阻後：SiO2 上 保護區 − 蝕刻區 的台階"),
             "sio2_before": ("h", "膜厚儀：SiO2 蝕刻前厚度"), "sio2_after": ("h'", "膜厚儀：SiO2 蝕刻後厚度")}
    for key, (sym, how) in names.items():
        m = res.measures.get(key)
        if m is not None:
            b.inputs.append((sym, m.text() + " nm", how))
    b.assumptions = (["保護區的材料完全沒被吃（光阻沒有被吃穿）"] if inside else
                     ["SiO2 的蝕刻深度量得準（" + res.sio2_label + "）", "材料旁邊的 SiO2 和量 d_SiO2 的地方吃得一樣深"])
    b.formula = f"d_{mat} = S" if inside else f"d_{mat} = T + d_SiO2 − H_out"
    b.steps = [s.strip() for s in res.explain]
    b.d, b.sd, b.r, b.sr, b.lower_bound = res.d_mat, res.s_mat or 0.0, res.r_mat, res.sr_mat or 0.0, res.lower_bound
    b.warnings = list(res.warnings)
    b.arrows = [("after", "S")] if inside else [("before", "T"), ("after", "H_out")]
    if res.d_sio2 is not None:
        b.arrows += {"marker": [("before", "T_m"), ("after", "H_m")], "afm_step": [("after", "S_SiO2")]}.get(
            inp.sio2_method, [])
    timing = []
    if res.remaining is not None and res.r_mat and res.r_mat > 0 and not res.through:
        timing.append(f"{mat}：還剩 {res.remaining:.1f} nm → 再 {res.remaining / res.r_mat:.0f} s 吃穿")
    elif res.through:
        timing.append(f"{mat}：已經吃穿，蝕刻率只是下限")
    if res.resist_life:
        timing.append(f"光阻：這個厚度最多撐約 {res.resist_life:.0f} s")
    T = res.measures.get("mat_before")
    out = StackResult([b], b, timing=timing, checks=list(res.checks), warnings=list(res.warnings),
                      values=dict(T=T.mean if T else None, d_h=res.d_mat, d_S=res.d_sio2),
                      d_sio2=res.d_sio2, s_sio2=res.s_sio2, through=res.through)
    return out

