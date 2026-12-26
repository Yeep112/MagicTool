"""自訂擬合公式：自己打函數（例如 R0 + A*T^2）、設參數初始值與範圍，最小平方擬合（scipy curve_fit）。

安全：公式只用 Python 的語法樹檢查後再算，只允許 數字、變數、+ − × ÷ ^、括號、白名單裡的函數（exp、log、sqrt…）；
不能呼叫其他東西、不能讀檔案、不能用屬性（a.b）或索引（a[0]）。

參數寫法（用分號或換行分開）：
    R0 = 1                初始值 1，不限範圍
    A = 1e-3 [0, 1]       初始值 1e-3，範圍 0 ~ 1
    n = 2 [1, ]           只限下限
    Ea = 100 固定          固定不擬合（也可以寫 fix / fixed）
沒寫到的參數：初始值 1、不限範圍。
"""
from __future__ import annotations

import ast
import math
import re

import numpy as np

FUNCS = {
    "exp": np.exp, "log": np.log, "ln": np.log, "log10": np.log10, "sqrt": np.sqrt, "abs": np.abs,
    "sin": np.sin, "cos": np.cos, "tan": np.tan, "arctan": np.arctan, "atan": np.arctan,
    "sinh": np.sinh, "cosh": np.cosh, "tanh": np.tanh, "arcsinh": np.arcsinh, "coth": lambda v: 1.0 / np.tanh(v),
    "erf": None, "heaviside": lambda v: np.heaviside(v, 0.5), "min": np.minimum, "max": np.maximum,
}
CONSTS = {"pi": math.pi, "e": math.e, "kB": 8.617333262e-5, "kb": 8.617333262e-5}   # kB：eV/K
_OPS = (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Pow, ast.Mod)
FIX_WORDS = ("固定", "fix", "fixed")


def _erf(v):
    try:
        from scipy.special import erf               # 真的用到 erf 才載入 scipy（開軟體時不用等）
    except Exception:                               # pragma: no cover
        erf = np.vectorize(math.erf)
    return erf(v)


FUNCS["erf"] = _erf


class FormulaError(ValueError):
    pass


def _clean(text):
    t = str(text or "").strip()
    t = t.replace("^", "**").replace("×", "*").replace("·", "*").replace("÷", "/").replace("−", "-")
    t = t.replace("（", "(").replace("）", ")").replace("，", ",")
    if "=" in t:                                    # 「y = a*x + b」→ 只要右邊
        t = t.split("=", 1)[1]
    return t.strip()


def parse(text, var="x"):
    """公式 → (編譯好的函式 f(x, **參數), [參數名稱（照出現順序）])。不安全或寫錯時丟 FormulaError（中文說明）。"""
    src = _clean(text)
    if not src:
        raise FormulaError("還沒有打公式")
    try:
        tree = ast.parse(src, mode="eval")
    except SyntaxError as e:
        raise FormulaError(f"公式寫錯了（第 {e.offset or '?'} 個字附近）：{src}") from None
    xs = {"x", str(var or "x").strip() or "x"}
    names = []

    def check(n):
        if isinstance(n, ast.Expression):
            return check(n.body)
        if isinstance(n, ast.Constant):
            if not isinstance(n.value, (int, float)) or isinstance(n.value, bool):
                raise FormulaError(f"公式裡只能有數字，不能有「{n.value!r}」")
            return
        if isinstance(n, ast.Name):
            if n.id in xs or n.id in CONSTS:
                return
            if n.id in FUNCS:
                raise FormulaError(f"「{n.id}」是函數，要寫成 {n.id}(…)")
            if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", n.id):
                raise FormulaError(f"參數名稱「{n.id}」只能用英文字母、數字、底線")
            if n.id not in names:
                names.append(n.id)
            return
        if isinstance(n, ast.BinOp):
            if not isinstance(n.op, _OPS):
                raise FormulaError("只能用 + − × ÷ ^（次方）")
            check(n.left)
            check(n.right)
            return
        if isinstance(n, ast.UnaryOp):
            if not isinstance(n.op, (ast.UAdd, ast.USub)):
                raise FormulaError("只能用 + − × ÷ ^（次方）")
            check(n.operand)
            return
        if isinstance(n, ast.Call):
            if not isinstance(n.func, ast.Name) or n.func.id not in FUNCS or n.keywords:
                fn = getattr(n.func, "id", "這個")
                raise FormulaError(f"不認得的函數「{fn}」；可以用：{', '.join(sorted(k for k in FUNCS if k != 'ln'))}")
            want = 2 if n.func.id in ("min", "max") else 1
            if len(n.args) != want:
                raise FormulaError(f"{n.func.id}(…) 要放 {want} 個東西")
            for a in n.args:
                check(a)
            return
        raise FormulaError("公式裡只能有數字、參數、+ − × ÷ ^、括號和函數（exp、log、sqrt…）")

    check(tree)
    if not (xs & {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}):
        raise FormulaError(f"公式裡沒有自變數「{var}」（X 軸）")
    code = compile(tree, "<公式>", "eval")
    env0 = {"__builtins__": {}}
    env0.update(FUNCS)
    env0.update(CONSTS)

    def f(x, **kw):
        env = dict(env0)
        for v in xs:
            env[v] = x
        env.update(kw)
        with np.errstate(all="ignore"):
            out = eval(code, env)                                  # noqa: S307  語法樹已經檢查過（只有數學）
        return np.broadcast_to(np.asarray(out, float), np.shape(x)).astype(float)
    return f, names


def parse_params(text):
    """「A = 1e-3 [0, 1]; n = 2 固定」→ {名稱: dict(init, lo, hi, fixed)}。寫錯的那一段丟 FormulaError。"""
    out = {}
    for raw in re.split(r"[;\n；]+", str(text or "")):
        s = raw.strip().replace("（", "(").replace("）", ")").replace("，", ",").replace("−", "-")
        if not s:
            continue
        m = re.fullmatch(r"([A-Za-z_][A-Za-z0-9_]*)\s*(?:(?:=|:)\s*([-+0-9.eE]+)?)?\s*(?:[\[(]\s*([-+0-9.eEinf]*)\s*,"
                         r"\s*([-+0-9.eEinf]*)\s*[\])])?\s*(固定|fixed|fix)?", s, flags=re.I)
        if not m:
            raise FormulaError(f"參數寫法看不懂：「{s}」（例如 A = 1e-3 [0, 1]）")
        name, init, lo, hi, fixed = m.groups()

        def num(v, default):
            if v is None or not v.strip():
                return default
            try:
                return float(v)
            except ValueError:
                raise FormulaError(f"「{s}」裡的數字看不懂") from None
        p = dict(init=num(init, None), lo=num(lo, -np.inf), hi=num(hi, np.inf), fixed=bool(fixed))
        if p["lo"] >= p["hi"]:
            raise FormulaError(f"{name} 的範圍下限要小於上限")
        out[name] = p
    return out


def _start(p):
    """初始值：有寫用寫的；沒寫用範圍中間（或 1），而且一定要在範圍內。"""
    lo, hi, v = p["lo"], p["hi"], p["init"]
    if v is None:
        if np.isfinite(lo) and np.isfinite(hi):
            v = 0.5 * (lo + hi)
        elif np.isfinite(lo):
            v = lo + 1.0 if lo != 0 else 1.0
        elif np.isfinite(hi):
            v = hi - 1.0 if hi != 0 else -1.0
        else:
            v = 1.0
    span = (hi - lo) if np.isfinite(hi - lo) else 1.0
    eps = 1e-9 * max(abs(span), 1.0)
    return float(min(max(v, lo + eps if np.isfinite(lo) else v), hi - eps if np.isfinite(hi) else v))


def fit(x, y, formula, var="x", params="", sigma=None):
    """回傳 dict(ok, note, names, values, errors, fixed, r2, rmse, chi2_red, n, model)。
    errors = 共變異矩陣對角線開根號（照殘差大小縮放）；固定的參數誤差是 0。"""
    out = dict(ok=False, note="", names=[], values={}, errors={}, fixed=[], r2=np.nan, rmse=np.nan,
               chi2_red=np.nan, n=0, model=None, formula=_clean(formula), var=var)
    try:
        f, names = parse(formula, var)
        spec = parse_params(params)
    except FormulaError as e:
        out["note"] = str(e)
        return out
    extra = [k for k in spec if k not in names]
    if extra:
        out["note"] = f"參數 {', '.join(extra)} 沒有出現在公式裡（看看是不是打錯字）"
        return out
    full = {k: spec.get(k, dict(init=None, lo=-np.inf, hi=np.inf, fixed=False)) for k in names}
    free = [k for k in names if not full[k]["fixed"]]
    fixed = {k: (full[k]["init"] if full[k]["init"] is not None else 1.0) for k in names if full[k]["fixed"]}
    out["names"], out["fixed"] = names, list(fixed)
    x = np.asarray(x, float)
    y = np.asarray(y, float)
    m = np.isfinite(x) & np.isfinite(y)
    s = None
    if sigma is not None:
        s = np.asarray(sigma, float)
        m &= np.isfinite(s) & (s > 0)
    x, y = x[m], y[m]
    s = s[m] if s is not None else None
    out["n"] = int(x.size)
    if x.size < len(free) + 1:
        out["note"] = f"資料點太少（{x.size} 點，要擬合 {len(free)} 個參數）"
        return out

    def model(xx, *vals):
        kw = dict(fixed)
        kw.update(zip(free, vals))
        return f(xx, **kw)

    p0 = [_start(full[k]) for k in free]
    if free:
        test = model(x, *p0)
        if not np.all(np.isfinite(test)):
            out["note"] = "用初始值算出來有無限大或 NaN（例如 log 負數、除以 0）：改一下初始值或範圍"
            return out
        from .fitting import curve_fit
        lo = [full[k]["lo"] for k in free]
        hi = [full[k]["hi"] for k in free]
        try:
            popt, pcov = curve_fit(model, x, y, p0=p0, sigma=s,
                                   bounds=(lo, hi), maxfev=20000)
        except Exception as e:
            out["note"] = f"擬合沒有收斂：{e}。試試給參數比較接近的初始值、或限制範圍"
            return out
        with np.errstate(invalid="ignore"):
            err = np.sqrt(np.diag(pcov)) if pcov is not None and np.ndim(pcov) == 2 else np.full(len(free), np.nan)
    else:
        popt, err = [], []
    vals = dict(fixed)
    vals.update(zip(free, map(float, popt)))
    errs = {k: 0.0 for k in fixed}
    errs.update(zip(free, map(float, err)))
    yf = model(x, *popt)
    res = y - yf
    ss = float(np.sum((y - y.mean()) ** 2))
    dof = max(1, x.size - len(free))
    w = res / s if s is not None else res
    out.update(ok=bool(np.all(np.isfinite(yf))), values={k: vals[k] for k in names}, errors={k: errs[k] for k in names},
               r2=1 - float(np.sum(res ** 2)) / ss if ss > 0 else np.nan,
               rmse=float(np.sqrt(np.mean(res ** 2))), chi2_red=float(np.sum(w ** 2) / dof),
               model=lambda xx: model(np.asarray(xx, float), *popt))
    hit = [k for k in free if np.isfinite(full[k]["lo"]) and np.isclose(vals[k], full[k]["lo"], rtol=1e-6, atol=1e-12)
           or np.isfinite(full[k]["hi"]) and np.isclose(vals[k], full[k]["hi"], rtol=1e-6, atol=1e-12)]
    if hit:
        out["note"] = f"{', '.join(hit)} 停在範圍的邊上：範圍可能太窄，或公式不太適合這段資料"
    if not out["ok"]:
        out["note"] = "擬合結果算出無限大或 NaN"
    return out


def params_text(res, nd=4):
    """「R0 = 1.234 ± 0.005；A = …」（固定的參數標「固定」）。"""
    from .qd import nice
    parts = []
    for k in res["names"]:
        v, e = res["values"].get(k, np.nan), res["errors"].get(k, np.nan)
        if k in res["fixed"]:
            parts.append(f"{k} = {nice(v, nd)}（固定）")
        else:
            parts.append(f"{k} = {nice(v, nd)} ± {nice(e, 2)}")
    return "；".join(parts)


# ---------------------------------------------------------------------------------------------- 分析（PPMS、SQUID 共用）
CUSTOM = "自己打公式（下面的「公式」）"


def _lin_guess(x, y):
    o = np.argsort(x)
    x, y = x[o], y[o]
    return float(np.nanmin(y)), float((np.nanmax(y) - np.nanmin(y)) / max(np.nanmax(np.abs(x)), 1e-12))


def _g_quad(x, y):
    y0, s = _lin_guess(x, y)
    return {"R0": y0, "A": s / max(np.nanmax(np.abs(x)), 1e-12)}


def _g_pow(x, y):
    g = _g_quad(x, y)
    g["n"] = 2.0
    return g


def _g_arr(x, y):
    m = (x > 0) & (y > 0)
    if m.sum() >= 2:
        b, a = np.polyfit(1 / x[m], np.log(y[m]), 1)
        return {"R0": float(np.exp(a)), "Ea": float(max(b, 1e-3))}
    return {"R0": 1.0, "Ea": 100.0}


def _g_vrh(x, y):
    m = (x > 0) & (y > 0)
    if m.sum() >= 2:
        b, a = np.polyfit(x[m] ** -0.25, np.log(y[m]), 1)
        return {"R0": float(np.exp(a)), "T0": float(max(b, 1e-3) ** 4)}
    return {"R0": 1.0, "T0": 1e3}


def _g_line(x, y):
    m = np.isfinite(x) & np.isfinite(y)
    if m.sum() >= 2:
        b, a = np.polyfit(x[m], y[m], 1)
        return {"a": float(a), "b": float(b)}
    return {"a": 0.0, "b": 1.0}


def _g_cw(x, y):
    m = (np.abs(y) > 0) & np.isfinite(x)
    if m.sum() >= 2:
        b, a = np.polyfit(x[m], 1 / y[m], 1)                 # 1/χ ≈ (T − θ)/C
        if b > 0:
            return {"C": float(1 / b), "th": float(-a / b), "chi0": 0.0}
    return {"C": float(np.nanmax(np.abs(y)) * max(np.nanmin(x), 1.0)), "th": 0.0, "chi0": 0.0}


def _g_bloch(x, y):
    return {"M0": float(np.nanmax(np.abs(y))), "B": 1e-4}


def _g_lang(x, y):
    return {"Ms": float(np.nanmax(np.abs(y))), "H0": float(max(np.nanmax(np.abs(x)) / 20, 1e-6)), "c": 0.0}


def _g_kondo(x, y):
    y0, _ = _lin_guess(x, y)
    return {"R0": y0, "A": 0.0, "B": 0.0}


# 名稱 → (公式（用 x 代表 X 軸）, 參數設定（範圍、固定）, 自動猜初始值)
PRESETS = {
    "PPMS": {
        "直線：a + b·x": ("a + b*x", "", _g_line),
        "費米液體：R0 + A·x²": ("R0 + A*x^2", "", _g_quad),
        "冪次：R0 + A·xⁿ": ("R0 + A*x^n", "n [0.3, 6]", _g_pow),
        "熱激發（Arrhenius）：R0·exp(Ea/x)": ("R0*exp(Ea/x)", "R0 [0, ]; Ea [0, ]", _g_arr),
        "變程跳躍（Mott VRH）：R0·exp((T0/x)^¼)": ("R0*exp((T0/x)^p)", "R0 [0, ]; T0 [0, ]; p = 0.25 固定", _g_vrh),
        "Kondo：R0 + A·x² − B·ln x": ("R0 + A*x^2 - B*log(x)", "", _g_kondo),
    },
    "SQUID": {
        "直線：a + b·x": ("a + b*x", "", _g_line),
        "Curie–Weiss：C/(x − θ) + χ0": ("C/(x - th) + chi0", "", _g_cw),
        "Bloch T^3/2：M0·(1 − B·x^1.5)": ("M0*(1 - B*x^1.5)", "B [0, ]", _g_bloch),
        "Langevin + 線性：Ms·(coth(x/H0) − H0/x) + c·x": ("Ms*(coth(x/H0) - H0/x) + c*x", "H0 [0, ]", _g_lang),
    },
}


def choices(instrument):
    return [CUSTOM] + list(PRESETS.get(instrument, {}))


def resolve(instrument, p, x=None, y=None):
    """這次要用的 (公式, 自變數名稱, 參數設定文字)。
    選了範本：用範本的公式和範圍，初始值依資料自動猜（不看下面的「公式」「參數」；想微調就把結果裡的參數設定複製過去、改選自己打）。"""
    preset = p.get("preset") or CUSTOM
    if preset == CUSTOM or preset not in PRESETS.get(instrument, {}):
        return p.get("formula") or "", (p.get("var") or "x").strip() or "x", p.get("pars") or ""
    formula, rng, guess = PRESETS[instrument][preset]
    spec = {}
    for part in [s for s in re.split(r"[;\n；]+", rng) if s.strip()]:
        spec[re.split(r"[\s=\[]", part.strip(), maxsplit=1)[0]] = part.strip()
    g = {}
    if x is not None and len(x):
        try:
            with np.errstate(all="ignore"):
                g = guess(np.asarray(x, float), np.asarray(y, float))
        except Exception:
            g = {}
    lines = []
    _, names = parse(formula, "x")
    for k in names:
        s = spec.get(k, k)
        init = g.get(k)
        if "=" in s or init is None or not np.isfinite(init):
            lines.append(s if "=" in s or s != k else f"{k} = 1")
            continue
        lines.append(f"{k} = {init:.6g} {s[len(k):].strip()}".strip())
    return formula, "x", "; ".join(lines)


def make_params(P, instrument, xcol, ycol, formula, var, pars):
    return [
        P("x", "X 軸", xcol, kind="column"),
        P("y", "Y 軸", ycol, kind="column"),
        P("preset", "公式範本", CUSTOM, choices=choices(instrument),
          tip="選常用的公式：初始值依資料自動猜，不看下面的「公式」「參數」；要自己打就選第一個"),
        P("formula", "公式", formula,
          tip="例如 R0 + A*T^2、R0*exp(Ea/T)；可以用 + - * / ^ ( ) 和 exp log ln log10 sqrt sin cos tanh coth erf…；"
              "常數 pi、e、kB（eV/K）"),
        P("var", "X 軸在公式裡叫", var, tip="公式裡代表 X 軸的字（也可以一律寫 x）"),
        P("pars", "參數（初始值 [範圍]）", pars,
          tip="用分號隔開，例如 A = 1e-3 [0, 1]; n = 2 [1, 5]; Ea = 100 固定；沒寫的參數初始值 1、不限範圍"),
        P("fit_range", "擬合的 X 範圍", "", kind="range", tip="只用這段資料擬合；空白 = 全部"),
        P("resid", "下面畫殘差", True, tip="資料 − 擬合；看得出公式哪裡不合"),
        P("logy", "Y 用對數座標", False, adv=True),
    ]


def compute(instrument):
    def _compute(items, p, progress):
        from . import qd
        from .units import in_range
        rows, warns = [], []
        for k, it in enumerate(items):
            try:
                xc, yc, x, y = qd.get_xy(it.data, p["x"], p["y"], warn=warns.append)
            except Exception as e:
                warns.append(f"{it.label}：{e}")
                continue
            m = in_range(x, p["fit_range"]) & np.isfinite(y)
            try:
                formula, var, pars = resolve(instrument, p, x[m], y[m])
            except FormulaError as e:
                warns.append(str(e))
                formula, var, pars = p.get("formula", ""), p.get("var", "x"), p.get("pars", "")
            res = fit(x[m], y[m], formula, var, pars)
            rows.append(dict(item=it, x=x, y=y, mask=m, res=res, xc=xc, yc=yc, pars=pars))
            progress(k + 1, len(items), it.label)
        return dict(rows=rows, warns=warns)
    return _compute


def draw(fig, items, p, data, instrument):
    from . import qd
    from .registry import Result
    import pandas as pd
    d = data or {"rows": [], "warns": []}
    resid = bool(p.get("resid")) and any(r["res"]["ok"] for r in d["rows"])
    if resid:
        gs = fig.add_gridspec(2, 1, height_ratios=[3, 1], hspace=0.08)
        ax = fig.add_subplot(gs[0])
        axr = fig.add_subplot(gs[1], sharex=ax)
    else:
        ax, axr = fig.add_subplot(), None
    lines, recs, card = [], [], []
    formula = var = ""
    for r in d["rows"]:
        it, res = r["item"], r["res"]
        o = np.argsort(r["x"])
        ax.plot(r["x"][o], r["y"][o], ".", ms=3, color=it.color, label=it.label, alpha=0.85)
        formula, var = res["formula"], res["var"]
        if not res["ok"]:
            d["warns"].append(f"{it.label}：{res['note'] or '擬合失敗'}")
            continue
        xm = r["x"][r["mask"]]
        xx = np.linspace(np.nanmin(xm), np.nanmax(xm), 400)
        ax.plot(xx, res["model"](xx), "-", color="#e4572e", lw=1.4, gid="nohover")
        if axr is not None:
            om = np.argsort(xm)
            rr = (r["y"][r["mask"]] - res["model"](xm))[om]
            axr.plot(xm[om], rr, ".", ms=2.5, color=it.color)
        lines.append(f"{it.label}：{params_text(res)}　R² = {res['r2']:.5f}　RMSE = {qd.nice(res['rmse'], 3)}"
                     f"（{res['n']} 點）" + (f"\n　⚠ {res['note']}" if res["note"] else ""))
        rec = {"檔案": it.label}
        for k in res["names"]:
            rec[k] = res["values"][k]
            rec[f"σ {k}"] = res["errors"][k]
        rec.update({"R²": res["r2"], "RMSE": res["rmse"], "χ²_red": res["chi2_red"], "點數": res["n"]})
        recs.append(rec)
        if not card:
            for k in res["names"][:5]:
                card.append((k, qd.nice(res["values"][k], 4), "固定" if k in res["fixed"] else
                             f"± {qd.nice(res['errors'][k], 2)}"))
            card.append(("R²", f"{res['r2']:.4f}", it.label if len(d["rows"]) > 1 else ""))
    if axr is not None:
        axr.axhline(0, color="#888", lw=0.8)
        axr.set_ylabel("殘差")
        axr.set_xlabel(d["rows"][0]["xc"] if d["rows"] else p["x"])
        for lab in ax.get_xticklabels():
            lab.set_visible(False)
    else:
        ax.set_xlabel(d["rows"][0]["xc"] if d["rows"] else p["x"])
    ax.set_ylabel(d["rows"][0]["yc"] if d["rows"] else p["y"])
    if p.get("logy"):
        ax.set_yscale("log")
    shown = formula.replace("**", "^")
    ax.set_title(f"y = {shown}（紅線 = 擬合）" if shown else "自訂公式擬合")
    if len(d["rows"]) <= 8 and ax.lines:
        qd.legend(ax, fontsize=8)
    lo, hi = p.get("fit_range") or (None, None)
    summary = {"公式": shown, "X 軸在公式裡叫": var, "範本": p.get("preset") or CUSTOM,
               "參數設定": d["rows"][0]["pars"] if d["rows"] else p.get("pars", ""),
               "擬合範圍": [lo, hi], "X 軸": p["x"], "Y 軸": p["y"], "rows": recs}
    head = f"公式：y = {shown}（{var} = X 軸）\n" if shown else ""
    return Result(text=head + ("\n".join(lines) or "沒有算出結果"), tables={"自訂公式擬合": pd.DataFrame(recs)},
                  summary=summary, warnings=d["warns"], card=card[:6],
                  hint="改「公式」「參數」後按 ▶ 繪圖；參數寫法：A = 1e-3 [0, 1]（初始值 [範圍]）、n = 2 固定")
