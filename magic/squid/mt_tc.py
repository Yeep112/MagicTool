"""SQUID：M–T 與超導轉變溫度 Tc（ZFC / FC 分開）。"""
from ..core import qd
from ..core.magnet import norm_params
from ..core.registry import Result, analysis


def _compute(items, p, progress):
    return qd.tc_compute(items, p, progress)


def irreversibility(rows):
    """每個檔案：第一段升溫（ZFC）和它後面第一段降溫（FC）開始分開的溫度 → [{檔案, T_irr (K)}]（沒有兩段的檔案不列）。"""
    from ..core.transition import bifurcation
    out, by = [], {}
    for r in rows:
        by.setdefault(id(r["item"]), []).append(r)
    for rs in by.values():
        up = next((r for r in rs if getattr(r["seg"], "direction", 0) > 0), None)
        dn = next((r for r in rs if getattr(r["seg"], "direction", 0) < 0), None)
        if up is None or dn is None:
            continue
        out.append({"檔案": up["item"].label, "ZFC / FC 分岔溫度 T_irr (K)": bifurcation(up["x"], up["y"], dn["x"], dn["y"])})
    return out


@analysis("SQUID", "M–T 與 Tc", group="參數萃取", icon="Tc", order=10,
          params=qd.common_tc_params("Moment (emu)") + norm_params(),
          compute=_compute,
          help="ZFC（升溫）、FC（降溫）分開算 Tc：90%（onset）、50%、10% 與最大斜率 dM/dT。"
               "不會再因為 setpoint 附近溫度幾乎相同的兩點，誤判成斜率最大。"
               "同一個檔案有 ZFC 和 FC 兩段時，多算兩條曲線開始分開的溫度 T_irr。")
def squid_mt_tc(fig, items, p, data=None):
    import pandas as pd
    rows = data or []
    warns = qd.draw_tc(fig, rows, p, "Moment")
    irr = irreversibility(rows)
    text = qd.tc_text(rows, p["method"])
    tables = {"Tc": qd.tc_table(rows, p["method"], "M")}
    if irr:
        text += "\n\nZFC / FC 分岔（兩條曲線相差超過變化量的 3%）：\n" + "\n".join(
            f"  {d['檔案']}：T_irr = {qd.fmt(d['ZFC / FC 分岔溫度 T_irr (K)'])} K" for d in irr)
        tables["ZFC_FC"] = pd.DataFrame(irr)
    return Result(text=text, tables=tables,
                  summary={f"{r['item'].label}｜{r['name']}": r["tc"] for r in rows}, warnings=warns,
                  card=qd.tc_card(rows, p["method"]))
