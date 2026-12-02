"""QR code 產生器（純 Python，不用另外裝套件）：byte 模式（UTF-8）、錯誤修正 M、版本 1–10（最多約 213 bytes）。

照 ISO/IEC 18004 的步驟：資料編碼 → Reed–Solomon 錯誤修正碼 → 交錯 → 放進矩陣（定位、對齊、時序、格式資訊）
→ 8 種遮罩算罰分挑最好的。pytest 會用 OpenCV 的 QR 解碼器確認讀得回來（有裝 OpenCV 時）。
"""
from __future__ import annotations

# 版本 1–10、錯誤修正 M：(每塊 EC 字數, [(塊數, 每塊資料字數), ...])
_EC_M = {
    1: (10, [(1, 16)]), 2: (16, [(1, 28)]), 3: (26, [(1, 44)]), 4: (18, [(2, 32)]), 5: (24, [(2, 43)]),
    6: (16, [(4, 27)]), 7: (18, [(4, 31)]), 8: (22, [(2, 38), (2, 39)]), 9: (22, [(3, 36), (2, 37)]),
    10: (26, [(4, 43), (1, 44)]),
}
_ALIGN = {1: [], 2: [6, 18], 3: [6, 22], 4: [6, 26], 5: [6, 30], 6: [6, 34], 7: [6, 22, 38], 8: [6, 24, 42],
          9: [6, 26, 46], 10: [6, 28, 50]}

# GF(256)，本原多項式 0x11D
_EXP = [0] * 512
_LOG = [0] * 256
_x = 1
for _i in range(255):
    _EXP[_i] = _x
    _LOG[_x] = _i
    _x <<= 1
    if _x & 0x100:
        _x ^= 0x11D
for _i in range(255, 512):
    _EXP[_i] = _EXP[_i - 255]


def _mul(a, b):
    return 0 if a == 0 or b == 0 else _EXP[_LOG[a] + _LOG[b]]


def _rs_gen(n):
    g = [1]
    for i in range(n):
        ng = [0] * (len(g) + 1)
        for j, c in enumerate(g):
            ng[j] ^= c
            ng[j + 1] ^= _mul(c, _EXP[i])
        g = ng
    return g


def _rs_ec(data, n):
    gen = _rs_gen(n)
    res = list(data) + [0] * n
    for i in range(len(data)):
        c = res[i]
        if c:
            for j in range(1, len(gen)):
                res[i + j] ^= _mul(gen[j], c)
    return res[len(data):]


def _capacity(v):
    ec, blocks = _EC_M[v]
    return sum(n * k for n, k in blocks)


def _bits(data, v):
    cap = _capacity(v) * 8
    bits = [0, 1, 0, 0]                                       # byte 模式
    nlen = 8 if v <= 9 else 16
    bits += [(len(data) >> i) & 1 for i in range(nlen - 1, -1, -1)]
    for b in data:
        bits += [(b >> i) & 1 for i in range(7, -1, -1)]
    if len(bits) > cap:
        raise ValueError("太長")
    bits += [0] * min(4, cap - len(bits))
    while len(bits) % 8:
        bits.append(0)
    words = [int("".join(map(str, bits[i:i + 8])), 2) for i in range(0, len(bits), 8)]
    pad = [0xEC, 0x11]
    k = 0
    while len(words) < cap // 8:
        words.append(pad[k % 2])
        k += 1
    return words


def _codewords(words, v):
    ec, blocks = _EC_M[v]
    data_blocks, ec_blocks, i = [], [], 0
    for n, k in blocks:
        for _ in range(n):
            blk = words[i:i + k]
            i += k
            data_blocks.append(blk)
            ec_blocks.append(_rs_ec(blk, ec))
    out = []
    for j in range(max(len(b) for b in data_blocks)):
        for b in data_blocks:
            if j < len(b):
                out.append(b[j])
    for j in range(ec):
        for b in ec_blocks:
            out.append(b[j])
    return out


def _version_bits(v):
    """版本 7 以上的版本資訊（18 bits，BCH(18,6)）。"""
    d = v << 12
    g = 0x1F25
    for i in range(17, 11, -1):
        if d & (1 << i):
            d ^= g << (i - 12)
    return (v << 12) | d


def _format_bits(mask):
    """錯誤修正 M（00）+ 遮罩 → 15 bits（BCH(15,5) 再 XOR 101010000010010）。"""
    data = (0b00 << 3) | mask
    d = data << 10
    g = 0b10100110111
    for i in range(14, 9, -1):
        if d & (1 << i):
            d ^= g << (i - 10)
    return ((data << 10) | d) ^ 0b101010000010010


_MASKS = [lambda r, c: (r + c) % 2 == 0, lambda r, c: r % 2 == 0, lambda r, c: c % 3 == 0,
          lambda r, c: (r + c) % 3 == 0, lambda r, c: (r // 2 + c // 3) % 2 == 0,
          lambda r, c: (r * c) % 2 + (r * c) % 3 == 0, lambda r, c: ((r * c) % 2 + (r * c) % 3) % 2 == 0,
          lambda r, c: ((r + c) % 2 + (r * c) % 3) % 2 == 0]


def _base(v):
    n = 17 + 4 * v
    m = [[None] * n for _ in range(n)]

    def finder(r0, c0):
        for r in range(-1, 8):
            for c in range(-1, 8):
                rr, cc = r0 + r, c0 + c
                if 0 <= rr < n and 0 <= cc < n:
                    on = 0 <= r <= 6 and 0 <= c <= 6 and (r in (0, 6) or c in (0, 6) or (2 <= r <= 4 and 2 <= c <= 4))
                    m[rr][cc] = on
    finder(0, 0)
    finder(0, n - 7)
    finder(n - 7, 0)
    for i in range(8, n - 8):
        m[6][i] = m[i][6] = i % 2 == 0
    al = _ALIGN[v]
    corners = {(al[0], al[0]), (al[0], al[-1]), (al[-1], al[0])} if al else set()
    for r in al:
        for c in al:
            if (r, c) in corners:                             # 和定位圖案重疊的三個不放（和時序線重疊的要放）
                continue
            for dr in range(-2, 3):
                for dc in range(-2, 3):
                    m[r + dr][c + dc] = max(abs(dr), abs(dc)) != 1
    m[n - 8][8] = True                                        # 永遠是黑的那一點
    for i in range(9):                                        # 保留格式資訊的位置
        if m[8][i] is None:
            m[8][i] = False
        if m[i][8] is None:
            m[i][8] = False
    for i in range(8):
        m[8][n - 1 - i] = False
        m[n - 1 - i][8] = False
    if v >= 7:
        vb = _version_bits(v)
        for i in range(18):
            bit = bool((vb >> i) & 1)
            a, b = i // 3, i % 3 + n - 11
            m[a][b] = bit
            m[b][a] = bit
    return m


def _place(m, cw):
    n = len(m)
    bits = []
    for w in cw:
        bits += [(w >> i) & 1 for i in range(7, -1, -1)]
    func = [[cell is not None for cell in row] for row in m]
    k = 0
    c = n - 1
    up = True
    while c > 0:
        if c == 6:
            c -= 1
        rows = range(n - 1, -1, -1) if up else range(n)
        for r in rows:
            for cc in (c, c - 1):
                if not func[r][cc]:
                    m[r][cc] = bool(bits[k]) if k < len(bits) else False
                    k += 1
        up = not up
        c -= 2
    return func


def _apply(m, func, mask):
    n = len(m)
    out = [row[:] for row in m]
    f = _MASKS[mask]
    for r in range(n):
        for c in range(n):
            if not func[r][c] and f(r, c):
                out[r][c] = not out[r][c]
    fb = _format_bits(mask)
    bits = [(fb >> i) & 1 for i in range(15)]                 # bits[0] = 最低位
    # 左上：沿著第 8 行 / 第 8 列（跳過時序線）
    pos1 = [(8, 0), (8, 1), (8, 2), (8, 3), (8, 4), (8, 5), (8, 7), (8, 8), (7, 8), (5, 8), (4, 8), (3, 8), (2, 8),
            (1, 8), (0, 8)]
    pos2 = [(n - 1 - i, 8) for i in range(7)] + [(8, n - 8 + i) for i in range(8)]
    for i in range(15):
        b = bool(bits[14 - i])                                # 最高位先放
        r, c = pos1[i]
        out[r][c] = b
        r, c = pos2[i]
        out[r][c] = b
    return out


def _penalty(m):
    n = len(m)
    p = 0
    for grid in (m, [list(x) for x in zip(*m)]):
        for row in grid:
            run, prev = 0, None
            for v in row:
                if v == prev:
                    run += 1
                else:
                    if run >= 5:
                        p += run - 2
                    run, prev = 1, v
            if run >= 5:
                p += run - 2
            s = "".join("1" if v else "0" for v in row)
            p += 40 * (s.count("10111010000") + s.count("00001011101"))
    for r in range(n - 1):
        for c in range(n - 1):
            if m[r][c] == m[r + 1][c] == m[r][c + 1] == m[r + 1][c + 1]:
                p += 3
    dark = sum(v for row in m for v in row)
    p += 10 * (abs(dark * 20 - n * n * 10) // (n * n))
    return p


def encode(text):
    """文字 → QR 矩陣（list[list[bool]]，True = 黑）。"""
    data = str(text).encode("utf-8")
    for v in range(1, 11):
        hdr = 4 + (8 if v <= 9 else 16)
        if hdr + 8 * len(data) <= _capacity(v) * 8:
            break
    else:
        raise ValueError(f"內容太長（{len(data)} bytes，最多約 213）")
    cw = _codewords(_bits(data, v), v)
    m = _base(v)
    func = _place(m, cw)
    best = min(range(8), key=lambda k: _penalty(_apply(m, func, k)))
    return _apply(m, func, best)


def to_image(matrix, scale=8, border=4):
    """QR 矩陣 → PIL 灰階影像（白底黑點，四周留白 border 格）。"""
    from PIL import Image
    n = len(matrix)
    size = (n + 2 * border) * scale
    im = Image.new("L", (size, size), 255)
    px = im.load()
    for r in range(n):
        for c in range(n):
            if matrix[r][c]:
                for y in range((r + border) * scale, (r + border + 1) * scale):
                    for x in range((c + border) * scale, (c + border + 1) * scale):
                        px[x, y] = 0
    return im
