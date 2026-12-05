"""變數表與公式（v0.42）。不碰 Tk。

設計檔裡 d["vars"] = {"W": "2", "gap": "W / 2", "L": "10*W"}：名稱 → 公式（字串）。
數字欄位可以打公式：「W*2」「=gap+0.5」「sqrt(2)*W」「L/3」；改了變數，用參數做的形狀全部跟著重新產生。

安全：只認數字、變數名稱、+ - * / // % **、括號、少數數學函式（不會執行任意程式）。
"""
from __future__ import annotations

import ast
import math
import operator
import re

FUNCS = {"sqrt": math.sqrt, "sin": lambda d: math.sin(math.radians(d)), "cos": lambda d: math.cos(math.radians(d)),
         "tan": lambda d: math.tan(math.radians(d)), "abs": abs, "min": min, "max": max, "round": round,
         "floor": math.floor, "ceil": math.ceil, "log": math.log10, "ln": math.log, "exp": math.exp}
CONSTS = {"pi": math.pi, "e": math.e}
_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
        ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod, ast.Pow: operator.pow}
_UNARY = {ast.UAdd: operator.pos, ast.USub: operator.neg}
NAME_RE = re.compile(r"^[A-Za-z_一-鿿][A-Za-z0-9_一-鿿]*$")
MAX_LEN = 200


class FormulaError(ValueError):
    pass


def valid_name(name):
    n = str(name or "").strip()
    return bool(NAME_RE.match(n)) and n not in FUNCS and n not in CONSTS


def _clean(text):
    t = str(text if text is not None else "").strip().replace("，", ",").replace("×", "*").replace("÷", "/")
    t = t.replace("µm", "").replace("um", "") if re.fullmatch(r"[\d.\s]+(µm|um)", t) else t
    if t.startswith("="):
        t = t[1:].strip()
    return t.replace(",", "") if re.fullmatch(r"[\d,]+(\.\d+)?", t) else t


def evaluate(text, values=None):
    """公式 → 數字。values：{名稱: 數字}（已經算好的變數）。看不懂丟 FormulaError。"""
    t = _clean(text)
    if not t:
        raise FormulaError("空白")
    if len(t) > MAX_LEN:
        raise FormulaError("公式太長")
    try:
        return float(t)
    except ValueError:
        pass
    try:
        tree = ast.parse(t, mode="eval")
    except SyntaxError as ex:
        raise FormulaError(f"看不懂「{t}」") from ex
    vals = values or {}

    def ev(n):
        if isinstance(n, ast.Expression):
            return ev(n.body)
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)) and not isinstance(n.value, bool):
            return float(n.value)
        if isinstance(n, ast.BinOp) and type(n.op) in _OPS:
            a, b = ev(n.left), ev(n.right)
            if isinstance(n.op, ast.Pow) and abs(b) > 64:
                raise FormulaError("次方太大")
            try:
                return float(_OPS[type(n.op)](a, b))
            except ZeroDivisionError as ex:
                raise FormulaError("除以 0") from ex
        if isinstance(n, ast.UnaryOp) and type(n.op) in _UNARY:
            return float(_UNARY[type(n.op)](ev(n.operand)))
        if isinstance(n, ast.Name):
            if n.id in vals:
                return float(vals[n.id])
            if n.id in CONSTS:
                return CONSTS[n.id]
            raise FormulaError(f"沒有變數「{n.id}」")
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in FUNCS and not n.keywords:
            try:
                return float(FUNCS[n.func.id](*[ev(a) for a in n.args]))
            except (TypeError, ValueError) as ex:
                raise FormulaError(f"{n.func.id}() 的參數不對") from ex
        raise FormulaError(f"不能用「{ast.dump(n)[:30]}」")
    v = ev(tree)
    if not math.isfinite(v):
        raise FormulaError("不是有限的數字")
    return v


def names_in(text):
    """公式裡用到的變數名稱。"""
    t = _clean(text)
    try:
        tree = ast.parse(t, mode="eval")
    except SyntaxError:
        return set()
    return {n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and n.id not in FUNCS and n.id not in CONSTS}


def resolve(table):
    """變數表 {名稱: 公式} → ({名稱: 數字}, {名稱: 錯誤訊息})。變數可以用其他變數；循環的標成錯誤。"""
    table = {str(k): str(v) for k, v in (table or {}).items()}
    done, errs, busy = {}, {}, set()

    def get(k):
        if k in done:
            return done[k]
        if k in errs:
            raise FormulaError(errs[k])
        if k in busy:
            raise FormulaError("互相用到（循環）")
        busy.add(k)
        try:
            deps = {d: get(d) for d in names_in(table[k]) if d in table}
            v = evaluate(table[k], deps)
        except FormulaError as ex:
            errs[k] = str(ex)
            raise
        finally:
            busy.discard(k)
        done[k] = v
        return v
    for k in table:
        try:
            get(k)
        except FormulaError:
            errs.setdefault(k, "算不出來")
    return done, errs


def num(text, values=None, default=None):
    """欄位 → 數字（可以打公式）；看不懂回傳 default。"""
    try:
        return evaluate(text, values)
    except FormulaError:
        return default


def uses_vars(text):
    return bool(names_in(text)) and not re.fullmatch(r"\s*[-+]?[\d.]+\s*", str(text or ""))
