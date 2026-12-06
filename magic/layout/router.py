"""自動建議引線路線：contact 外端 → 範本外圍引線的尖端（U 形）。

‧ 避開：其他 flake（外面的 flake，加安全距離）、已經畫好的引線與 contact（lift-off 的最小間距）、範本的金屬
‧ 轉彎：每次最多 22.5°，兩次轉彎之間至少直走一段（不會急轉；角度太大或兩條太近 lift-off 會黏在一起）
‧ 寬度：引線越往外越寬（漸寬），檢查間距時用的是那個位置實際的寬度
‧ 分配：contact 依角度順序對應到尖端（不會交叉）
‧ marker（v0.48）：可以壓，但是最後手段（成本很高）；一個 marker 只能被一根壓到（marker 是金屬，兩根會 short）
做法：在 µm 座標上做 A*（位置連續、16 個方向），障礙物先畫成 1 µm 的點陣再算距離場（scipy）。
"""
from __future__ import annotations

import heapq
import math

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage

from . import electrodes as E
from . import geom

DEFAULTS = {
    "gap": 2.0,            # 引線之間（同一層金屬）最小間距 µm
    "flake_margin": 5.0,   # 離其他 flake 至少多遠 µm
    "target_margin": 1.0,  # 離被接的 flake（自己的 contact 以外的地方）多遠
    "max_turn": 22.5,      # 每次轉彎最多幾度
    "straight": 8.0,       # 兩次轉彎之間至少直走多長 µm
    "step": 4.0,           # 搜尋的步長 µm
    "approach": 12.0,      # 進入 U 形前要直走的長度 µm
    "escape": 4.0,         # 從 contact 外端先直直出去多長 µm
    "res": 1.0,            # 障礙物點陣的解析度 µm
    "max_nodes": 150000,
    "marker_cost": 10.0,   # v0.48：壓到 marker 每一步多算幾步（最後手段：繞得過去就不壓）
}


class Grid:
    """障礙物點陣與距離場。"""

    def __init__(self, box, res=1.0):
        self.x0, self.y0, x1, y1 = box
        self.res = float(res)
        self.nx = max(8, int(math.ceil((x1 - self.x0) / self.res)) + 1)
        self.ny = max(8, int(math.ceil((y1 - self.y0) / self.res)) + 1)
        self.flake = Image.new("L", (self.nx, self.ny), 0)
        self.metal = Image.new("L", (self.nx, self.ny), 0)
        self.soft = Image.new("L", (self.nx, self.ny), 0)
        self.mark = Image.new("L", (self.nx, self.ny), 0)
        self.d_flake = self.d_metal = None
        self.soft_arr = None
        self.mark_arr = None
        self.d_mark = None

    def _px(self, pts):
        a = geom.arr(pts)
        return [((x - self.x0) / self.res, (y - self.y0) / self.res) for x, y in a]

    def add(self, which, pts):
        if pts is None or len(pts) < 3:
            return
        img = {"flake": self.flake, "metal": self.metal, "soft": self.soft, "mark": self.mark}[which]
        ImageDraw.Draw(img).polygon(self._px(pts), fill=255, outline=255)

    def compute(self, which=("flake", "metal", "soft", "mark")):
        if "flake" in which:
            m = np.asarray(self.flake) > 0
            self.d_flake = ndimage.distance_transform_edt(~m) * self.res if m.any() else np.full(m.shape, 1e9)
        if "metal" in which:
            m = np.asarray(self.metal) > 0
            self.d_metal = ndimage.distance_transform_edt(~m) * self.res if m.any() else np.full(m.shape, 1e9)
        if "soft" in which:
            self.soft_arr = np.asarray(self.soft) > 0
        if "mark" in which:
            m = np.asarray(self.mark) > 0
            self.mark_arr = m
            self.d_mark = ndimage.distance_transform_edt(~m) * self.res if m.any() else None

    def idx(self, x, y):
        i = int(round((x - self.x0) / self.res))
        j = int(round((y - self.y0) / self.res))
        if 0 <= i < self.nx and 0 <= j < self.ny:
            return j, i
        return None

    def clear(self, x, y):
        k = self.idx(x, y)
        if k is None:
            return -1.0, -1.0
        return float(self.d_flake[k]), float(self.d_metal[k])


def _dirs(n=16):
    return [(math.cos(2 * math.pi * k / n), math.sin(2 * math.pi * k / n)) for k in range(n)]


def _hdg(v, n=16):
    return int(round(math.atan2(v[1], v[0]) / (2 * math.pi / n))) % n


def _angdiff(a, b):
    d = (a - b + 180) % 360 - 180
    return abs(d)


def route_one(grid, start, start_dir, goal, goal_dir, w0, taper, p, gap_near=None):
    """→ 中心線點列（從 contact 外端到 U 形入口），找不到 → None。"""
    step = float(p["step"])
    n_dir = 16
    dirs = _dirs(n_dir)
    max_k = max(1, int(round(float(p["max_turn"]) / (360.0 / n_dir))))
    k_str = max(1, int(math.ceil(float(p["straight"]) / step)))
    gap, fm = float(p["gap"]), float(p["flake_margin"])
    gn = gap if gap_near is None else min(gap, float(gap_near))
    near_len = 30.0
    t = dict(E.DEFAULT_TAPER, **(taper or {}))
    w1, d1, w2, d2 = float(t["w1"]), float(t["d1"]), float(t["w2"]), float(t["d2"])
    x0, y0, inv, nx, ny = grid.x0, grid.y0, 1.0 / grid.res, grid.nx, grid.ny
    F = (grid.d_flake - fm).ravel().tolist()
    M = grid.d_metal.ravel().tolist()
    S = grid.soft_arr.ravel().tolist() if grid.soft_arr is not None else None
    Mk = grid.d_mark.ravel().tolist() if getattr(grid, "d_mark", None) is not None else None    # 離 marker 多遠
    mk_cost = float(p.get("marker_cost", 10.0)) * step

    def half_w(s):
        if s <= 0:
            return w0 / 2
        if s <= d1:
            return (w0 + (w1 - w0) * s / d1) / 2
        if s <= d2:
            return (w1 + (w2 - w1) * (s - d1) / (d2 - d1)) / 2
        return w2 / 2

    def ok(x, y, s, relax=0.0, metal=True):
        i = int((x - x0) * inv + 0.5)
        j = int((y - y0) * inv + 0.5)
        if i < 0 or j < 0 or i >= nx or j >= ny:
            return False
        k = j * nx + i
        h = half_w(s)
        if s < near_len:                          # contact 附近：寬度慢慢算進來（相鄰的 contact 本來就靠很近）
            h = w0 / 2 + (h - w0 / 2) * s / near_len
        h -= relax
        if F[k] < h:
            return False
        if not metal:
            return True
        ge = gap if s >= near_len else gn + (gap - gn) * s / near_len     # contact 附近：間距和 contact 一樣就可以
        return M[k] >= h + ge

    sub = grid.res * 1.5

    def seg_ok(ax, ay, bx, by, s_a, relax=0.0, metal=True):
        dx, dy = bx - ax, by - ay
        L = math.hypot(dx, dy)
        n = max(1, int(L / sub))
        for k in range(1, n + 1):
            f = k / n
            if not ok(ax + dx * f, ay + dy * f, s_a + L * f, relax, metal):
                return False
        return True

    sx_, sy_ = float(start[0]), float(start[1])
    sdx, sdy = float(start_dir[0]), float(start_dir[1])
    sl = math.hypot(sdx, sdy) or 1.0
    sdx, sdy = sdx / sl, sdy / sl
    s_esc = float(p["escape"])
    stx, sty = sx_ + sdx * s_esc, sy_ + sdy * s_esc
    gdx, gdy = float(goal_dir[0]), float(goal_dir[1])
    gl = math.hypot(gdx, gdy) or 1.0
    gdx, gdy = gdx / gl, gdy / gl
    gx, gy = float(goal[0]), float(goal[1])
    app = float(p["approach"])
    px_, py_ = gx - gdx * app, gy - gdy * app
    g_ang = math.degrees(math.atan2(gdy, gdx))
    mt = float(p["max_turn"]) + 6
    h0 = _hdg((sdx, sdy), n_dir)
    istep = 1.0 / step
    key0 = (int(round(stx * istep)), int(round(sty * istep)), h0, k_str)
    openh = [(math.hypot(px_ - stx, py_ - sty), 0.0, 0, stx, sty, h0, k_str, s_esc)]
    came = {key0: None}
    pos = {key0: (stx, sty)}
    best_g = {key0: 0.0}
    cnt = 0
    tie = 1
    found = None
    found_short = False
    reach = step * 1.6
    turn_cost = 0.6 * step
    max_nodes = int(p["max_nodes"])
    while openh:
        f, g, _, x, y, h, ks, s = heapq.heappop(openh)
        key = (int(round(x * istep)), int(round(y * istep)), h, ks)
        if g > best_g.get(key, 1e18) + 1e-9:
            continue
        cnt += 1
        if cnt > max_nodes:
            break
        dvx, dvy = px_ - x, py_ - y
        dl = math.hypot(dvx, dvy)
        if dl <= reach:
            ang_here = h * 360.0 / n_dir
            a_conn = math.degrees(math.atan2(dvy, dvx)) if dl > 1e-6 else ang_here
            short = False
            if dl >= step * 0.5 and _angdiff(a_conn, ang_here) <= mt and _angdiff(a_conn, g_ang) <= mt:
                if seg_ok(x, y, px_, py_, s, 0.5) and seg_ok(px_, py_, gx - gdx * 0.5, gy - gdy * 0.5, s + dl, 1.0, False):
                    found = key
                    found_short = short
                    break
        for dk in range(-max_k, max_k + 1):
            if dk != 0 and ks < k_str:
                continue
            nh = (h + dk) % n_dir
            dx, dy = dirs[nh]
            nx_, ny_ = x + dx * step, y + dy * step
            if not seg_ok(x, y, nx_, ny_, s):
                continue
            nks = 1 if dk != 0 else (ks + 1 if ks < k_str else k_str)
            cost = step + (turn_cost * abs(dk) if dk else 0.0)
            if S is not None or Mk is not None:
                i = int((nx_ - x0) * inv + 0.5)
                j = int((ny_ - y0) * inv + 0.5)
                if 0 <= i < nx and 0 <= j < ny:
                    if S is not None and S[j * nx + i]:
                        cost += 3 * step
                    if Mk is not None and Mk[j * nx + i] < half_w(s + step) + 0.5:     # 引線（含寬度）壓到 marker
                        cost += mk_cost
            ng = g + cost
            nkey = (int(round(nx_ * istep)), int(round(ny_ * istep)), nh, nks)
            if ng + 1e-9 < best_g.get(nkey, 1e18):
                best_g[nkey] = ng
                came[nkey] = key
                pos[nkey] = (nx_, ny_)
                tie += 1
                heapq.heappush(openh, (ng + math.hypot(px_ - nx_, py_ - ny_), ng, tie, nx_, ny_, nh, nks, s + step))
    if found is None:
        return None
    path = []
    k = found
    while k is not None:
        path.append(pos[k])
        k = came[k]
    path.reverse()
    if found_short and len(path) > 1:
        path = path[:-1]                          # 最後一點離入口前的點很近：直接用那一點（不會往回折）
    pts = [np.array([sx_, sy_])] + [np.array(q) for q in path] + [np.array([px_, py_]), np.array([gx, gy])]
    return simplify_path(pts)


def simplify_path(pts, tol=0.05):
    """把同一直線上的點合併（轉彎的地方留著）。"""
    p = [np.asarray(q, float) for q in pts]
    out = [p[0]]
    for i in range(1, len(p) - 1):
        a, b, c = out[-1], p[i], p[i + 1]
        if np.linalg.norm(b - a) < 1e-9:
            continue
        ab, bc = b - a, c - b
        cr = abs(ab[0] * bc[1] - ab[1] * bc[0]) / (np.linalg.norm(ab) * (np.linalg.norm(bc) or 1) or 1)
        if cr > tol or ab @ bc < 0:
            out.append(b)
    out.append(p[-1])
    return [geom.snap(q) for q in out]


def assign(starts, tips, center):
    """依角度順序（不交叉）把 contact 分配給尖端。starts：[(x, y)]；回傳每個 contact 的尖端 index。"""
    n, m = len(starts), len(tips)
    if n == 0 or m == 0:
        return []
    c = np.asarray(center, float)
    ac = [math.degrees(math.atan2(s[1] - c[1], s[0] - c[0])) for s in starts]
    at = [math.degrees(math.atan2(t["mid"][1] - c[1], t["mid"][0] - c[0])) for t in tips]
    oc = sorted(range(n), key=lambda i: ac[i])
    ot = sorted(range(m), key=lambda j: at[j])
    # 代價 = 直線距離（越短越好）；依角度順序配對 → 引線不會交叉
    cost = [[float(np.hypot(t["mid"][0] - s[0], t["mid"][1] - s[1])) for t in tips] for s in starts]
    if n > m:
        oc = oc[:m]
        n = m
    best = (1e18, None)
    for r in range(m):
        rot = ot[r:] + ot[:r]
        INF = 1e18
        dp = np.full((n + 1, m + 1), INF)
        dp[0, :] = 0
        ch = np.zeros((n + 1, m + 1), dtype=np.int8)
        for i in range(1, n + 1):
            for j in range(i, m + 1):
                skip = dp[i, j - 1]
                take = dp[i - 1, j - 1] + cost[oc[i - 1]][rot[j - 1]]
                if take <= skip:
                    dp[i, j], ch[i, j] = take, 1
                else:
                    dp[i, j], ch[i, j] = skip, 0
        if dp[n, m] < best[0]:
            res = [None] * len(starts)
            i, j = n, m
            while i > 0 and j > 0:
                if ch[i, j]:
                    res[oc[i - 1]] = rot[j - 1]
                    i -= 1
                j -= 1
            best = (dp[n, m], res)
    return best[1]


def _marker_hits(poly, markers, mboxes):
    """這個多邊形壓到哪幾個 marker（編號）。"""
    if poly is None or len(poly) < 3:
        return set()
    b = geom.bbox(poly)
    out = set()
    for k, (m, mb) in enumerate(zip(markers, mboxes)):
        if b[0] > mb[2] or mb[0] > b[2] or b[1] > mb[3] or mb[1] > b[3]:
            continue
        if geom.poly_dist(poly, m) <= 1e-9:
            out.add(k)
    return out


def suggest(contacts, tips, others, target=None, metal=(), soft=(), taper=None, landing=None, params=None,
            progress=None, assignment=None, template_metal=(), markers=()):
    """contacts：[{key, seg:(內端, 外端), w}]；tips：find_tips() 的結果；others：其他 flake 多邊形；
    target：被接的 flake；metal：已經有的金屬（已經畫好的引線）；template_metal：[(形狀編號, 多邊形)] 範本的外圍引線；
    soft：盡量不要壓到的（盡量避開的 flake、髒東西）；markers：marker（壓到成本很高；被一根壓過的別根不能再壓）。
    回傳 {routes: {key: {tip, pts, poly, length, turns, clear}}, failed: [key], assignment, keepout: [多邊形]}"""
    p = dict(DEFAULTS, **(params or {}))
    land = dict(E.DEFAULT_LANDING, **(landing or {}))
    if not contacts or not tips:
        return {"routes": {}, "failed": [c["key"] for c in contacts], "assignment": {}, "params": p}
    ends = [np.asarray(c["seg"][1], float) for c in contacts]
    cen = np.mean([np.asarray(c["seg"][0], float) for c in contacts], axis=0)
    if assignment is None:
        idx = assign(ends, tips, cen)
    else:
        idx = [assignment.get(c["key"]) for c in contacts]
    pts_all = [e for e in ends] + [np.asarray(t["mid"]) for t in tips]
    x0, y0 = np.min(pts_all, axis=0) - 80
    x1, y1 = np.max(pts_all, axis=0) + 80
    grid = Grid((x0, y0, x1, y1), p["res"])
    for o in others:
        grid.add("flake", o)
    if target is not None and len(target) >= 3:
        # 被接的 flake：用比較小的距離（contact 本來就在上面）。做法：另外存，檢查時扣掉差額
        pass
    lands = {}
    for k, t in enumerate(tips):
        if k in idx:
            lands[k] = E.make_landing(t, land)
    for m in metal:
        grid.add("metal", m)
    for s in soft:
        grid.add("soft", s)
    markers = [geom.arr(m) for m in (markers or ()) if m is not None and len(m) >= 3]
    mboxes = [geom.bbox(m) for m in markers]
    for m in markers:
        grid.add("mark", m)
    used_fixed = set()                                   # 已經有的金屬（畫好的引線、自己畫的形狀）壓到的 marker
    for m_ in metal:
        used_fixed |= _marker_hits(geom.arr(m_), markers, mboxes)
    # 每個 contact 本身也是金屬（給別條避開）
    cpolys = []
    for c in contacts:
        s0, e0 = np.asarray(c["seg"][0], float), np.asarray(c["seg"][1], float)
        cpolys.append(E.electrode_poly((s0, e0), c["w"], []))
    # 順序：方向最直的先畫（陣列中間那幾條通常直直出去，兩邊的再往旁邊轉開），一樣直的話短的先
    def _dev(i):
        if idx[i] is None:
            return (1e9, 1e9)
        s0, e0 = np.asarray(contacts[i]["seg"][0], float), np.asarray(contacts[i]["seg"][1], float)
        d = e0 - s0
        v = np.asarray(tips[idx[i]]["mid"], float) - e0
        ang = _angdiff(math.degrees(math.atan2(d[1], d[0])), math.degrees(math.atan2(v[1], v[0])))
        return (round(ang / 15.0), float(np.linalg.norm(v)))
    order = sorted(range(len(contacts)), key=_dev)
    routes, failed = {}, []
    tf = target if target is not None and len(target) >= 3 else None

    def _route(i):
        c = contacts[i]
        tip = tips[idx[i]]
        U, entry, ax = lands[idx[i]]
        # 這一條的障礙物：其他 contact、其他尖端的 U、已經畫好的引線（自己的 contact 與自己的 U 不算）
        g = Grid((x0, y0, x1, y1), p["res"])
        g.flake = grid.flake.copy()
        g.metal = grid.metal.copy()
        g.soft = grid.soft
        g.mark = grid.mark
        used = set(used_fixed)                           # v0.48：別根已經壓到的 marker → 這一根不能再壓（當成金屬）
        for j, cp in enumerate(cpolys):
            if j != i:
                used |= _marker_hits(cp, markers, mboxes)
        for key, r in routes.items():
            used |= _marker_hits(r["poly"], markers, mboxes)
        for k_m in used:
            g.add("metal", markers[k_m])
        for j, cp in enumerate(cpolys):
            if j != i:
                g.add("metal", cp)
        for k, (UU, _, _) in lands.items():
            if k != idx[i] and UU is not None:
                g.add("metal", UU)
        for key, r in routes.items():
            g.add("metal", r["poly"])
        for k_shape, poly in template_metal:          # 範本的外圍引線（自己要接的那條不算）
            if k_shape != tip.get("shape"):
                g.add("metal", poly)
        own = c.get("target")                          # v0.49：每組 contact 自己接的那片（graphene、TaS2…）
        own = own if own is not None and len(own) >= 3 else tf
        if own is not None:
            _add_target(g, own, c, p)
        for q in c.get("avoid_soft") or ():           # v0.49：別片要接的材料：盡量不要從上面經過
            g.add("soft", q)
        g.compute()
        s0, e0 = np.asarray(c["seg"][0], float), np.asarray(c["seg"][1], float)
        d = e0 - s0
        d = d / (np.linalg.norm(d) or 1)
        w_end = min(E.width_at(1e9, c["w"], taper), 0.8 * (tip["width"] + 2 * land["b"]))
        path = route_one(g, e0, d, entry, ax, c["w"], taper, p, c.get("gap_near"))
        if path is None:
            return None, None, None
        poly = E.electrode_poly((s0, e0), c["w"], path[1:], taper, (U, entry, ax), end_max=w_end)
        return path, poly, U

    def _nearest_routed(i):
        e = ends[i]
        best = None
        for j, c in enumerate(contacts):
            if j != i and c["key"] in routes:
                d = float(np.linalg.norm(ends[j] - e))
                if best is None or d < best[0]:
                    best = (d, j)
        return best[1] if best else None
    todo = list(order)
    ripped = {}
    done = 0
    guard = 0
    while todo and guard < 6 * len(contacts) + 10:
        guard += 1
        i = todo.pop(0)
        c = contacts[i]
        if idx[i] is None:
            failed.append(c["key"])
            continue
        path, poly, U = _route(i)
        if path is None:
            # 找不到：把離它最近、已經畫好的那條拿掉，先畫這條、再重畫那條（最多兩次）
            near = _nearest_routed(i)
            if near is not None and ripped.get(i, 0) < 1:
                ripped[i] = ripped.get(i, 0) + 1
                j = near
                routes.pop(contacts[j]["key"], None)
                done -= 1
                todo.insert(0, j)
                todo.insert(0, i)
                continue
            # 還是不行：試試其他沒人用的尖端（最近的兩個）
            used = {idx[j] for j in range(len(contacts)) if contacts[j]["key"] in routes}
            free = sorted((k for k in range(len(tips)) if k not in used and k != idx[i]),
                          key=lambda k: float(np.linalg.norm(np.asarray(tips[k]["mid"]) - ends[i])))[:2]
            for k in free:
                old = idx[i]
                idx[i] = k
                if k not in lands:
                    lands[k] = E.make_landing(tips[k], land)
                path, poly, U = _route(i)
                if path is not None:
                    break
                idx[i] = old
            if path is None:
                failed.append(c["key"])
                continue
        tip = tips[idx[i]]
        routes[c["key"]] = {"tip": tip["id"], "tip_index": idx[i], "pts": [q.tolist() for q in path],
                            "poly": poly, "length": geom.path_length(path),
                            "turns": geom.turn_angles(path), "landing": U,
                            "markers": sorted(_marker_hits(poly, markers, mboxes))}
        done += 1
        if progress:
            progress(max(0, done), len(contacts))
    failed += [contacts[i]["key"] for i in todo if contacts[i]["key"] not in failed]
    # 報告：每條離每個外面 flake 多遠
    for key, r in routes.items():
        ds = [(geom.poly_dist(r["poly"], o), j) for j, o in enumerate(others)]
        ds.sort()
        r["clear"] = ds[0] if ds else (math.inf, None)
        r["near"] = ds[:3]
    # 安全距離（給預覽畫虛線）：每個外面 flake 外擴 flake_margin
    keepout = [inflate(o, p["flake_margin"]) for o in others]
    return {"routes": routes, "failed": failed, "params": p,
            "assignment": {c["key"]: (tips[idx[i]]["id"] if idx[i] is not None else None) for i, c in enumerate(contacts)},
            "keepout": keepout, "landings": {tips[k]["id"]: v[0] for k, v in lands.items()}}


def _add_target(g, target, c, p):
    """被接的 flake 也算障礙物，但 contact 外端附近（逃出去的那一段）不算。"""
    fm = float(p["flake_margin"])
    tm = float(p.get("target_margin", 1.0))
    # 用外擴後再縮的做法太貴：直接把 target 畫進 flake 圖層，但距離要求比較小 → 外擴 (tm - fm)（負的就是內縮）
    # 簡化：用 target 的內縮版本（margin 差值）近似
    shrink = fm - tm
    poly = inflate(target, -shrink) if shrink > 0 else target
    if poly is not None and len(poly) >= 3 and abs(geom.area(poly)) > 1.0:
        g.add("flake", poly)


def inflate(pts, d, n_round=0):
    """多邊形外擴 d µm（負的 = 內縮）。用每條邊平移、相鄰交點的做法（凹的地方可能不完美，只拿來畫圖與近似）。"""
    a = geom.ccw(geom.dedupe(pts))
    n = len(a)
    if n < 3 or d == 0:
        return a
    out = []
    for i in range(n):
        p0, p1, p2 = a[i - 1], a[i], a[(i + 1) % n]
        e1, e2 = p1 - p0, p2 - p1
        l1, l2 = np.linalg.norm(e1) or 1, np.linalg.norm(e2) or 1
        n1 = np.array([e1[1], -e1[0]]) / l1          # 逆時針多邊形：右手邊是外面
        n2 = np.array([e2[1], -e2[0]]) / l2
        m = n1 + n2
        ml = np.linalg.norm(m)
        if ml < 1e-9:
            out.append(p1 + n1 * d)
            continue
        m /= ml
        k = min(1.0 / max(float(m @ n1), 0.2), 4.0)
        out.append(p1 + m * d * k)
    res = np.array(out)
    if d < 0 and geom.area(res) <= 0:
        return None
    return res
