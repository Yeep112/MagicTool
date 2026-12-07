"""推 pending 之前檢查版本號：main 上已經發佈的號碼不能再用。

    python tools/check_version.py           # 只檢查：版本號沒有比 main 新就回傳 1（雲端測試也跑這個）
    python tools/check_version.py --bump    # 自動往下一號（release.json、guide.py 的 NEW 一起改）

main 的版本從 origin/main 的 release.json 讀（先 git fetch origin main）。
讀不到 origin/main（沒有網路、還沒 fetch）時只提醒、不擋（離線也能用）。
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REL = ROOT / "release.json"
GUIDE = ROOT / "magic" / "gui" / "guide.py"


def parse(v: str) -> tuple:
    return tuple(int(x) for x in re.findall(r"\d+", str(v))[:3])


def fmt(t: tuple) -> str:
    return ".".join(str(x) for x in t)


def next_minor(v: str) -> str:
    a, b, _c = (parse(v) + (0, 0, 0))[:3]
    return fmt((a, b + 1, 0))


def main_version(ref: str = "origin/main") -> str | None:
    try:
        out = subprocess.run(["git", "show", f"{ref}:release.json"], cwd=ROOT, capture_output=True,
                             text=True, encoding="utf-8", timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    if out.returncode != 0:
        return None
    try:
        return str(json.loads(out.stdout).get("version") or "") or None
    except ValueError:
        return None


def local_version() -> str:
    return str(json.loads(REL.read_text(encoding="utf-8")).get("version") or "")


def verdict(local: str, main: str | None) -> tuple[bool, str]:
    """(可以推嗎, 說明)。main 讀不到 = 可以推（只提醒）。"""
    if not main:
        return True, f"讀不到 main 的版本（離線或沒 fetch），先照 {local} 推；之後再檢查一次。"
    if parse(local) > parse(main):
        return True, f"版本號 {local} 比 main 的 {main} 新，可以推 pending。"
    return False, (f"版本號 {local} 沒有比 main 的 {main} 新：main 已經發佈過這個號碼了。"
                   f"請改成 {next_minor(main)}（python tools/check_version.py --bump）。")


def bump(new: str) -> list[str]:
    """把 release.json 的版本（和最上面那一筆說明）、guide.py 的 NEW 改成 new；回傳改了哪些檔。"""
    changed = []
    old = local_version()
    if old == new:
        return changed
    text = REL.read_text(encoding="utf-8")
    text2 = text.replace(f'"version": "{old}"', f'"version": "{new}"', 1)
    if text2 != text:
        REL.write_text(text2, encoding="utf-8")
        changed.append("release.json")
    g = GUIDE.read_text(encoding="utf-8")
    g2 = g.replace(f'    "{old}": [', f'    "{new}": [', 1)
    if g2 != g:
        GUIDE.write_text(g2, encoding="utf-8")
        changed.append("magic/gui/guide.py")
    return changed


def run(argv: list[str]) -> int:
    local = local_version()
    main = main_version()
    ok, msg = verdict(local, main)
    print(msg)
    if ok or "--bump" not in argv:
        return 0 if ok else 1
    new = next_minor(main)
    files = bump(new)
    print(f"已改成 {new}：{'、'.join(files) or '（沒有檔案要改）'}。測試裡寫死舊版本號的地方要自己再看一下。")
    return 0


if __name__ == "__main__":
    sys.exit(run(sys.argv[1:]))
