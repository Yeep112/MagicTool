"""推 pending 之前檢查版本號：main 上已經發佈的號碼不能再用。

    python tools/check_version.py           # 只檢查：版本號沒有比 main 新就回傳 1（雲端測試也跑這個）
    python tools/check_version.py --bump    # 自動往下一號（release.json、guide.py 的 NEW 一起改）

另外也檢查（v0.54 起）：
  ‧ guide.py 的 NEW 最上面那一版 = release.json 的版本（不然更新後「新」標不出來）→ 擋
  ‧ release.json 的 history 裡不能已經有目前這個版本號（同一號發佈兩次）→ 擋
  ‧ tests/ 裡寫死「目前版本 == 某個號碼」的 assert（往下一號時會壞）→ 只提醒；
    真的要寫死的那一行加註解 `# version-check: ok`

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
TESTS = ROOT / "tests"
_VER = r"\d+\.\d+\.\d+"
# assert 目前版本（release.json 最上面、__version__）等於寫死的號碼；條件式（... if r["version"] == "x" else ...）不算
_PIN = re.compile(r'^\s*assert\b.*?(?:\b(?:r|r0|rel|data|info)\[["\']version["\']\]|__version__)\s*==\s*["\'](' + _VER + r')["\']')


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


def new_keys(text: str | None = None) -> list[str]:
    """guide.py 的 NEW 裡的版本（照順序）。"""
    if text is None:
        text = GUIDE.read_text(encoding="utf-8")
    i = text.find("\nNEW = {")
    if i < 0:
        return []
    j = text.find("\n}", i)
    return re.findall(r'^    "(' + _VER + r')": \[', text[i:j if j > 0 else None], re.M)


def problems(local: str) -> tuple[list[str], list[str]]:
    """(擋下來的, 只提醒的)。"""
    errors, warns = [], []
    keys = new_keys()
    if keys and keys[0] != local:
        errors.append(f"guide.py 的 NEW 最上面是 {keys[0]}，應該是 {local}（更新後的「新」標記看這個）")
    try:
        hist = [str(h.get("version")) for h in json.loads(REL.read_text(encoding="utf-8")).get("history") or []]
    except (OSError, ValueError):
        hist = []
    if local in hist:
        errors.append(f"release.json 的 history 已經有 {local}：同一個號碼不能發佈兩次")
    for f in sorted(TESTS.glob("*.py")) if TESTS.is_dir() else []:
        for i, line in pinned_lines(f.read_text(encoding="utf-8")):
            m = _PIN.search(line)
            warns.append(f"tests/{f.name}:{i} 寫死目前版本 = {m.group(1)}（往下一號時會壞；改成去 history 找那一版）")
    return errors, warns


def pinned_lines(text: str) -> list[tuple[int, str]]:
    """測試檔裡「讀 repo 的 release.json，assert 目前版本 == 寫死的號碼」那幾行 [(行號, 內容)]。
    只看讀真的 release.json 的測試函式（用假的 repo / tmp_path 的不算）；條件式、or 的不算。"""
    out = []
    lines = text.splitlines()
    starts = [i for i, ln in enumerate(lines) if re.match(r"\s*def test_", ln)] + [len(lines)]
    for a, b in zip(starts, starts[1:]):
        body = "\n".join(lines[a:b])
        if "release.json" not in body or "tmp_path" in body or not re.search(r"parents\[1\]|\bROOT\b", body):
            continue
        for i in range(a, b):
            ln = lines[i]
            if _PIN.search(ln) and " if " not in ln and " or " not in ln and "version-check: ok" not in ln:
                out.append((i + 1, ln))
    return out


def _main_file(rel: str, ref: str = "origin/main") -> str | None:
    try:
        out = subprocess.run(["git", "show", f"{ref}:{rel}"], cwd=ROOT, capture_output=True, text=True,
                             encoding="utf-8", timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout if out.returncode == 0 else None


def _new_block(text: str, key: str):
    """guide.py 裡 NEW 的 "key": [ ... ], 那一段 → (開始, 結束, [每一筆的文字]) 或 None。"""
    head = f'    "{key}": [\n'
    i = text.find(head)
    if i < 0:
        return None
    j = text.find("\n    ],\n", i)
    if j < 0:
        return None
    body = text[i + len(head):j]
    items, cur = [], []
    for ln in body.split("\n"):
        if ln.startswith("        (") and cur:
            items.append("\n".join(cur))
            cur = [ln]
        else:
            cur.append(ln)
    if cur:
        items.append("\n".join(cur))
    return i, j + len("\n    ],\n"), [x for x in items if x.strip()]


def split_release(cur: dict, main: dict | None, new: str) -> dict:
    """main 已經發佈的那一版說明搬到 history；這一版只留 main 沒有的說明。"""
    out = dict(cur)
    out["version"] = new
    if not main:
        return out
    old = set(main.get("notes") or [])
    out["notes"] = [n for n in cur.get("notes") or [] if n not in old]
    top = {k: v for k, v in main.items() if k not in ("history",)}
    hist = [{"version": top.get("version"), "date": top.get("date", ""), "notes": top.get("notes") or []}]
    out["history"] = hist + [h for h in (main.get("history") or []) if h.get("version") != top.get("version")]
    return out


def split_new(text: str, main_text: str | None, old: str, new: str) -> str:
    """guide.py 的 NEW：main 已經發佈的 old 那一段照 main 的留著，main 沒有的那幾筆搬到新的 new 那一段。"""
    cur = _new_block(text, old)
    if cur is None:
        return text
    mb = _new_block(main_text or "", old)
    if mb is None:                                       # main 沒有這一版的 NEW：整段改名
        return text.replace(f'    "{old}": [', f'    "{new}": [', 1)
    i, j, items = cur
    keep = mb[2]
    fresh = [x for x in items if x not in keep]
    old_block = f'    "{old}": [\n' + "\n".join(keep) + "\n    ],\n"
    new_block = f'    "{new}": [\n' + "\n".join(fresh) + ("\n" if fresh else "") + "    ],\n"
    return text[:i] + new_block + old_block + text[j:]


def bump(new: str) -> list[str]:
    """往 new 這一號：release.json（main 發佈過的說明搬到 history）、guide.py 的 NEW（發佈過的留在原本那一版）。
    回傳改了哪些檔。"""
    changed = []
    old = local_version()
    if old == new:
        return changed
    try:
        main_rel = json.loads(_main_file("release.json") or "null")
    except ValueError:
        main_rel = None
    if main_rel and str(main_rel.get("version")) == old:
        cur = json.loads(REL.read_text(encoding="utf-8"))
        REL.write_text(json.dumps(split_release(cur, main_rel, new), ensure_ascii=False, indent=2) + "\n",
                       encoding="utf-8")
        changed.append("release.json")
    else:
        text = REL.read_text(encoding="utf-8")
        text2 = text.replace(f'"version": "{old}"', f'"version": "{new}"', 1)
        if text2 != text:
            REL.write_text(text2, encoding="utf-8")
            changed.append("release.json")
    g = GUIDE.read_text(encoding="utf-8")
    g2 = split_new(g, _main_file("magic/gui/guide.py"), old, new)
    if g2 != g:
        GUIDE.write_text(g2, encoding="utf-8")
        changed.append("magic/gui/guide.py")
    return changed


def run(argv: list[str]) -> int:
    local = local_version()
    main = main_version()
    ok, msg = verdict(local, main)
    print(msg)
    if not ok and "--bump" in argv:
        new = next_minor(main)
        files = bump(new)
        print(f"已改成 {new}：{'、'.join(files) or '（沒有檔案要改）'}（main 發佈過的 {main} 說明搬到 history、"
              f"NEW 發佈過的留在 {main}）。docs/worklog.md 記一筆。")
        local, ok = new, True
    errors, warns = problems(local)
    for w in warns:
        print("提醒：" + w)
    for e in errors:
        print("要改：" + e)
    return 0 if ok and not errors else 1


if __name__ == "__main__":
    sys.exit(run(sys.argv[1:]))
