"""這台電腦是不是擁有者的電腦：看發佈私鑰對不對得上（v0.113.0，使用者 2026-12-26「擁有者和使用者分開」）。

以前看有沒有 `.git`：這個 repo 是公開的，任何人 clone 下來都有 `.git`，他的 AI 就被當成擁有者的 AI。
現在和 LowTempAnalysis、Yeep Hub 一樣：用同一把發佈私鑰算出公鑰，和下面寫的公鑰一樣才算。
只放一個同名的檔案、改設定、改資料夾名稱都不算；讀不到、算不出來、對不上，一律當一般使用者。

‧ 私鑰只在這台電腦上讀、算完就丟：不存、不印、不寫進紀錄、不給 AI；這裡對外只回答 True / False。
‧ 公鑰本來就是公開的（跟 LowTempAnalysis 的 lta/release_key.pub 同一個）；換金鑰時兩邊要一起換。
‧ 只用標準函式庫、Python 3.9 能跑、不連網。只有「私鑰 → 公鑰」這一步（RFC 8032），不能簽章也不驗章。
"""
from __future__ import annotations

import hashlib
import os
import sys

PUBKEY = "5771017bb548985ddc2c3a6c4ad17385fba73da9735f333fa806ee71b7d0928e"
MAX_BYTES = 4096                       # 金鑰檔只有幾行字；更大的不是

_p = 2 ** 255 - 19
_d = -121665 * pow(121666, _p - 2, _p) % _p
_gx = 15112221349535400772501151409588531511454012693041857206046113283949847762202
_gy = 46316835694926478169428394003475163141307993866256225615783033603165251855960
_G = (_gx, _gy, 1, _gx * _gy % _p)


def _add(P, Q):
    A = (P[1] - P[0]) * (Q[1] - Q[0]) % _p
    B = (P[1] + P[0]) * (Q[1] + Q[0]) % _p
    C = 2 * P[3] * Q[3] * _d % _p
    D = 2 * P[2] * Q[2] % _p
    E, F, G, H = B - A, D - C, D + C, B + A
    return (E * F % _p, G * H % _p, F * G % _p, E * H % _p)


def public_key(secret):
    """32 bytes 的私鑰 → 32 bytes 的公鑰。"""
    if len(secret) != 32:
        raise ValueError("長度不對")
    h = hashlib.sha512(secret).digest()
    s = (int.from_bytes(h[:32], "little") & ((1 << 254) - 8)) | (1 << 254)
    Q, P = (0, 1, 1, 0), _G
    while s:
        if s & 1:
            Q = _add(Q, P)
        P = _add(P, P)
        s >>= 1
    zinv = pow(Q[2], _p - 2, _p)
    x, y = Q[0] * zinv % _p, Q[1] * zinv % _p
    return (y | ((x & 1) << 255)).to_bytes(32, "little")


def key_file(env=None, platform=None, home=None):
    """發佈私鑰放的位置（和 LowTempAnalysis 的 signing.key_path 一樣）。"""
    env = os.environ if env is None else env
    if env.get("LTA_SIGNING_KEY"):
        return env["LTA_SIGNING_KEY"]
    home = home or os.path.expanduser("~")
    if env.get("LOCALAPPDATA"):
        base = env["LOCALAPPDATA"]
    elif (platform or sys.platform) == "darwin":
        base = os.path.join(home, "Library", "Application Support")
    else:
        base = os.path.join(home, ".local", "share")
    return os.path.join(base, "LowTempAnalysis", "release_signing_key.txt")


def _matches(path, pubkey):
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read(MAX_BYTES)
        line = next(ln.strip() for ln in text.splitlines() if ln.strip() and not ln.strip().startswith("#"))
        return public_key(bytes.fromhex(line)) == bytes.fromhex(pubkey)
    except (OSError, ValueError, StopIteration):          # ValueError 也包含不是文字檔
        return False


_SEEN = {}


def verified(path=None):
    """有「真的」發佈私鑰 → True。照檔案的時間和大小記住，不用每次都算。"""
    path = path or key_file()
    try:
        st = os.stat(path)
    except (OSError, ValueError):
        return False
    stamp = (path, st.st_mtime_ns, st.st_size, PUBKEY)
    if _SEEN.get("stamp") != stamp:
        _SEEN.update(stamp=stamp, ok=_matches(path, PUBKEY))
    return _SEEN["ok"]
