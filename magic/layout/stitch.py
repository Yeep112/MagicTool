"""OM 照片拼接：好幾張有重疊的照片 → 一張大圖（只有平移，顯微鏡平台移動時照片不會轉）。

做法（不用額外套件）：
  1. 每張縮小成灰階，兩兩用相位相關（phase correlation）找位移；相位相關的結果有正負號的模糊，
     四個可能都在重疊區算相關係數，取最好的。
  2. 相關係數夠高的配對當成邊，取最大生成樹 → 每張照片的位置（連不上的照片會列出來，不放進去）。
  3. 每一條邊在原尺寸的重疊區再算一次相位相關，修正到 1 pixel 以內。
  4. 貼成一張：重疊的地方漸層混合（看不出接縫）；太大時整張等比例縮小（有上限，舊電腦也做得動）。
全部在背景執行緒做（不碰 Tk）。
"""
from __future__ import annotations

import numpy as np

MAX_PIXELS = 60_000_000          # 拼好的圖最多幾個 pixel（超過就整張縮小）
FEATHER = 48                     # 重疊處漸層的寬度（pixel）


def _load(path, scale=1.0):
    from PIL import Image
    with Image.open(path) as im:
        im.load()
        im = im.convert("RGB")
        if scale != 1.0:
            w, h = im.size
            im = im.resize((max(1, int(round(w * scale))), max(1, int(round(h * scale)))), Image.BILINEAR)
        return np.asarray(im)


def _size(path):
    from PIL import Image
    with Image.open(path) as im:
        return im.size


def _gray(a):
    g = np.asarray(a, np.float32)
    if g.ndim == 3:
        g = g[..., 0] * 0.299 + g[..., 1] * 0.587 + g[..., 2] * 0.114
    return g


def _prep(g):
    """帶通：稍微模糊（去雜訊）再扣掉緩慢的亮度變化（照明不均）。不除標準差：每張保持同一個亮度單位，
    重疊區才能直接相減比對（相位相關、相關係數本來就和比例無關）。"""
    from scipy import ndimage
    g = ndimage.gaussian_filter(g, 1.5) - ndimage.uniform_filter(g, size=max(9, min(g.shape) // 12))
    return (g - g.mean()).astype(np.float32)


def _noise(g):
    """雜訊大小（大部分是空白基板：用中位數絕對差，不會被 marker、flake 拉高）。"""
    v = g[::2, ::2]
    return float(1.4826 * np.median(np.abs(v - np.median(v)))) or 1e-3


def _tukey(n, alpha=0.12):
    w = np.ones(n)
    k = max(1, int(alpha * n / 2))
    t = 0.5 * (1 - np.cos(np.pi * np.arange(k) / k))
    w[:k] = t
    w[-k:] = t[::-1]
    return w


def _cross(a, b):
    H, W = a.shape
    win = np.outer(_tukey(H), _tukey(W)).astype(np.float32)   # 只淡化最外圈（重疊區常在邊上，不能整片壓掉）
    return np.fft.rfft2(a * win) * np.conj(np.fft.rfft2(b * win))


def _corr_map(R, shape, power=0.5):
    """power 0.5 = 只白化一半（雜訊多的照片也找得到）；1 = 全白化（峰最尖，週期圖案裡也分得出真正的位移）。"""
    return np.fft.irfft2(R / (np.abs(R) ** power + 1e-9), s=shape)


def _subpix(r, dy, dx):
    """峰附近三點拋物線 → 次 pixel。"""
    H, W = r.shape

    def sub(v0, v1, v2):
        d = v0 - 2 * v1 + v2
        return 0.0 if abs(d) < 1e-12 else 0.5 * (v0 - v2) / d
    fy = sub(r[(dy - 1) % H, dx], r[dy, dx], r[(dy + 1) % H, dx])
    fx = sub(r[dy, (dx - 1) % W], r[dy, dx], r[dy, (dx + 1) % W])
    return dy + fy, dx + fx


def _top(r, k, rad):
    H, W = r.shape
    work = r.copy()
    out = []
    for _ in range(k):
        dy, dx = divmod(int(np.argmax(work)), W)
        if not np.isfinite(work[dy, dx]):
            break
        out.append(_subpix(r, dy, dx))
        work[np.ix_(np.arange(dy - rad, dy + rad + 1) % H, np.arange(dx - rad, dx + rad + 1) % W)] = -np.inf
    return out


def phase_corr(a, b):
    """a(x) ≈ b(x − t) → t = (dy, dx)（循環位移，0 ≤ t < 尺寸），和峰的高度。"""
    r = _corr_map(_cross(a, b), a.shape)
    dy, dx = divmod(int(np.argmax(r)), r.shape[1])
    return _subpix(r, dy, dx), float(r[dy, dx])


def phase_peaks(a, b, k_full=16, k_half=6, rad=8):
    """候選位移 [(dy, dx)]：全白化的前 k_full 個峰 + 半白化的前 k_half 個峰。
    marker 陣列這種週期圖案：最高的峰常常差了一個週期（重疊區比較大），所以多拿幾個，再用重疊區實際比對選。"""
    R = _cross(a, b)
    out = _top(_corr_map(R, a.shape, 1.0), k_full, rad) + _top(_corr_map(R, a.shape, 0.5), k_half, rad)
    seen, uniq = set(), []
    for dy, dx in out:
        key = (int(round(dy)), int(round(dx)))
        if key not in seen:
            seen.add(key)
            uniq.append((dy, dx))
    return uniq


def _edge(shape):
    """_prep 的濾波在照片邊緣不準的寬度（比對重疊區時兩邊各扣掉這麼多）。"""
    return max(9, min(shape) // 12) // 2 + 2


def _half(x):
    """2×2 平均（順便模糊）：不到 1 pixel 的位移誤差在邊緣不會被當成對不上，也比較快。"""
    h, w = (x.shape[0] // 2) * 2, (x.shape[1] // 2) * 2
    x = x[:h, :w]
    return (x[0::2, 0::2] + x[1::2, 0::2] + x[0::2, 1::2] + x[1::2, 1::2]) * 0.25


def _match(a, b, dy, dx, min_frac=0.04, trim=0, noise=None):
    """b 放在 a 的 (dx, dy)：重疊區（扣掉兩張照片邊緣 trim pixel）的
    相關係數 r、有效點數、重疊比例、不一致比例 mis（有東西的地方，兩張差很多的比例）。重疊太少回傳 r = -1。
    mis：真的位移只差雜訊（和不到 1 pixel 的誤差）；差了一個 marker 週期時，重疊區裡不重複的東西（flake、灰塵）對不上。"""
    H, W = a.shape
    h, w = b.shape
    dy, dx = int(round(dy)), int(round(dx))
    y0, y1 = max(0, dy), min(H, dy + h)
    x0, x1 = max(0, dx), min(W, dx + w)
    bad = (-1.0, 1.0, 0.0, 1.0)
    if y1 - y0 < 8 or x1 - x0 < 8:
        return bad
    frac = (y1 - y0) * (x1 - x0) / float(min(H * W, h * w))
    if frac < min_frac:
        return bad[:2] + (frac, 1.0)
    y0, y1 = max(y0, trim, dy + trim), min(y1, H - trim, dy + h - trim)
    x0, x1 = max(x0, trim, dx + trim), min(x1, W - trim, dx + w - trim)
    if y1 - y0 < 8 or x1 - x0 < 8:
        return bad[:2] + (frac, 1.0)
    A = a[y0:y1, x0:x1]
    B = b[y0 - dy:y1 - dy, x0 - dx:x1 - dx]
    Ac = A - A.mean()
    Bc = B - B.mean()
    d = float(np.sqrt((Ac * Ac).sum() * (Bc * Bc).sum())) or 1.0
    r = float((Ac * Bc).sum() / d)
    n_eff = max(1.0, A.size / 30.0)                 # 模糊過的照片：大約 30 個 pixel 才算一個獨立的點
    mis = 0.0
    if noise:
        As, Bs = _half(Ac), _half(Bc)
        m = np.maximum(np.abs(As), np.abs(Bs))
        thr = 6.0 * noise
        st = m > thr
        ns = int(st.sum())
        if ns:
            e = np.abs(As - Bs)
            mis = float(np.sum(st & (e > 0.6 * m) & (e > thr))) / ns
    return r, n_eff, frac, mis


def pair_offset(a, b, noise=None):
    """兩張（同樣大小、已經 _prep）：b 的左上角在 a 座標的哪裡 (dx, dy)、分數、重疊比例。
    候選 = 相位相關的前幾個峰 × 正負號四種；選最像的（r 高、對不上的比例 mis 低，重疊大一點稍微優先）。
    分數 = r 扣掉「純巧合」的程度（重疊越小，雜訊碰巧相關的機會越大）再扣對不上的比例：用來決定這一對算不算有重疊。"""
    H, W = a.shape
    trim = _edge(a.shape)
    if noise is None:
        noise = float(np.hypot(_noise(a), _noise(b)))
    cands = []
    for ty, tx in phase_peaks(a, b):
        for cy in (ty, ty - H):
            for cx in (tx, tx - W):
                r, n_eff, frac, _ = _match(a, b, cy, cx, trim=trim)
                if r > -1.0:
                    cands.append((r - 0.2 / np.sqrt(n_eff), cx, cy))
    cands.sort(key=lambda c: -c[0])
    best = None
    for _, cx, cy in cands[:10]:                     # 最像的 10 個再檢查對不上的比例
        r, n_eff, frac, mis = _match(a, b, cy, cx, trim=trim, noise=noise)
        key = r - 0.2 / np.sqrt(n_eff) - 10.0 * mis
        if best is None or key > best[0]:
            best = (key, r - 4.0 / np.sqrt(n_eff) - 10.0 * mis, cx, cy, frac)
    if best is None:
        return (0.0, 0.0), -1.0, 0.0
    _, sc, cx, cy, frac = best
    return (cx, cy), sc, frac


def _pad_to(g, shape):
    out = np.zeros(shape, np.float32)
    out[:g.shape[0], :g.shape[1]] = g
    return out


def _tree(n, edges):
    """最大生成樹（Prim），從連最多邊的那張開始。edges：{(i, j): 分數}。回傳 [(父, 子)]、根。"""
    if not edges:
        return [], 0
    deg = np.zeros(n)
    for (i, j) in edges:
        deg[i] += 1
        deg[j] += 1
    root = int(np.argmax(deg))
    inside = {root}
    out = []
    while True:
        best = None
        for (i, j), s in edges.items():
            if (i in inside) != (j in inside):
                if best is None or s > best[2]:
                    best = (i, j, s)
        if best is None:
            break
        i, j, _ = best
        par, ch = (i, j) if i in inside else (j, i)
        out.append((par, ch))
        inside.add(ch)
    return out, root


def stitch(paths, progress=None, max_side=700, min_score=0.15, max_pixels=MAX_PIXELS, refine=True):
    """回傳 dict(ok, image (H, W, 3) uint8, pos [每張左上角 (x, y) 或 None], used, excluded, scale, note, pairs)。"""
    say = progress or (lambda *a: None)
    n = len(paths)
    if n < 2:
        raise ValueError("拼接至少要 2 張照片")
    sizes = [_size(p) for p in paths]
    big = max(max(w, h) for w, h in sizes)
    s = min(1.0, max_side / float(big))
    small = []
    for k, p in enumerate(paths):
        small.append(_prep(_gray(_load(p, s))))
        say(k + 1, n * 2, "縮小照片")
    noise = [_noise(g) for g in small]
    shape = (max(g.shape[0] for g in small), max(g.shape[1] for g in small))
    smallp = [_pad_to(g, shape) for g in small]
    edges, offs = {}, {}
    pairs = [(i, j) for i in range(n) for j in range(i + 1, n)]
    for k, (i, j) in enumerate(pairs):
        (dx, dy), sc, frac = pair_offset(smallp[i], smallp[j], float(np.hypot(noise[i], noise[j])))
        if sc >= min_score:
            edges[(i, j)] = sc
            offs[(i, j)] = (dx / s, dy / s)
        if k % 4 == 0:
            say(n + int(n * (k + 1) / max(1, len(pairs))), n * 2, "找重疊")
    tree, root = _tree(n, edges)
    pos = [None] * n
    pos[root] = (0.0, 0.0)
    full_cache = {}

    def full_gray(i):
        if i not in full_cache:
            if len(full_cache) > 3:
                full_cache.pop(next(iter(full_cache)))
            full_cache[i] = _prep(_gray(_load(paths[i])))
        return full_cache[i]
    for par, ch in tree:
        if (par, ch) in offs:
            dx, dy = offs[(par, ch)]
        else:
            dx, dy = offs[(ch, par)]
            dx, dy = -dx, -dy
        if refine and s < 1.0:
            dx, dy = _refine(full_gray(par), full_gray(ch), dx, dy)
        pos[ch] = (pos[par][0] + dx, pos[par][1] + dy)
    used = [i for i in range(n) if pos[i] is not None]
    excluded = [i for i in range(n) if pos[i] is None]
    xs = [pos[i][0] for i in used]
    ys = [pos[i][1] for i in used]
    x0, y0 = min(xs), min(ys)
    for i in used:
        pos[i] = (pos[i][0] - x0, pos[i][1] - y0)
    W = int(np.ceil(max(pos[i][0] + sizes[i][0] for i in used)))
    H = int(np.ceil(max(pos[i][1] + sizes[i][1] for i in used)))
    f = min(1.0, float(np.sqrt(max_pixels / float(W * H))))
    note = ""
    if f < 1.0:
        note = f"拼好的圖太大，整張縮小成 {f * 100:.0f}%（{int(W * f)} × {int(H * f)}）"
    img = _compose(paths, used, pos, sizes, f, (int(np.ceil(H * f)), int(np.ceil(W * f))), say)
    boxes = [(pos[i][0] * f, pos[i][1] * f, sizes[i][0] * f, sizes[i][1] * f) if pos[i] else None for i in range(n)]
    return dict(ok=True, image=img, pos=[(p[0] * f, p[1] * f) if p else None for p in pos], used=used,
                excluded=excluded, scale=f, note=note, pairs=edges, size=(img.shape[1], img.shape[0]), boxes=boxes)


def _refine(A, B, dx, dy, margin=4):
    """原尺寸：只拿預測的重疊區算一次相位相關，修正剩下的小位移。"""
    H, W = A.shape
    h, w = B.shape
    ix, iy = int(round(dx)), int(round(dy))
    y0, y1 = max(0, iy), min(H, iy + h)
    x0, x1 = max(0, ix), min(W, ix + w)
    if y1 - y0 < 32 or x1 - x0 < 32:
        return dx, dy
    a = A[y0:y1, x0:x1]
    b = B[y0 - iy:y1 - iy, x0 - ix:x1 - ix]
    k = 1
    while a.size / (k * k) > 1_500_000:          # 很大的重疊區先縮小一點（夠準了）
        k += 1
    if k > 1:
        a, b = a[::k, ::k], b[::k, ::k]
    (ty, tx), _ = phase_corr(a, b)
    hh, ww = a.shape
    ty = ty - hh if ty > hh / 2 else ty
    tx = tx - ww if tx > ww / 2 else tx
    if abs(tx) * k > 40 or abs(ty) * k > 40:      # 修正太大：不可信，用縮小圖的結果
        return dx, dy
    return ix + tx * k, iy + ty * k


def _compose(paths, used, pos, sizes, f, shape, say):
    H, W = shape
    out = np.zeros((H, W, 3), np.uint8)
    filled = np.zeros((H, W), bool)
    for k, i in enumerate(used):
        a = _load(paths[i], f) if f < 1.0 else _load(paths[i])
        h, w = a.shape[:2]
        x, y = int(round(pos[i][0] * f)), int(round(pos[i][1] * f))
        x, y = min(max(0, x), W - 1), min(max(0, y), H - 1)
        h, w = min(h, H - y), min(w, W - x)
        a = a[:h, :w]
        reg = out[y:y + h, x:x + w]
        have = filled[y:y + h, x:x + w]
        if have.any():
            fe = max(4, int(FEATHER * f))
            wy = np.minimum(np.arange(h), np.arange(h)[::-1])
            wx = np.minimum(np.arange(w), np.arange(w)[::-1])
            wt = np.clip(np.minimum.outer(wy, wx) / float(fe), 0, 1).astype(np.float32)[..., None]
            mix = reg.astype(np.float32) * (1 - wt) + a.astype(np.float32) * wt
            reg[...] = np.where(have[..., None], np.clip(mix, 0, 255).astype(np.uint8), a)
        else:
            reg[...] = a
        filled[y:y + h, x:x + w] = True
        say(k + 1, len(used), "貼成一張")
    return out


def save(img, path):
    """存拼好的圖：.png 不失真；.jpg 用品質 95（大圖檔案小很多）。"""
    from PIL import Image
    im = Image.fromarray(img)
    if path.lower().endswith((".jpg", ".jpeg")):
        im.save(path, quality=95)
    else:
        im.save(path)
    return path
