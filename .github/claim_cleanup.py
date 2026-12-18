"""清掉用完的 claim 分支（GitHub Actions 跑；Claude 在雲端刪不了分支，使用者 2026-12-15 同意改由這裡自動刪）。

多對話規則：開工前推 `claim/<版本>` 佔版本號，推上 pending 之後就用完了。這支程式在每次推 pending、發佈到 main 時跑：
- 從 main 和 pending 最近的 commit 第一行（「<軟體名稱> <版本>：<重點>」）找出最大的版本號；
- `claim/<版本>` 的版本 ≤ 那個版本 → 這個號碼已經推上 pending 或發佈了 → 刪掉；
- 比較大的（別的對話正在做、還沒推）一律留著。只碰名字是 `claim/<x.y.z>` 的分支，main、pending 都不動。
- v0.74.0（Magic Tool；改善建議「GitHub 上有 93 個分支」）：`claude/*` 分支最後一個 commit 已經在 main 的歷史裡
  （= 內容都發佈了）→ 也刪。還沒進 main 的（沒做完、沒收的）一律留著；抓不到 main 的完整歷史就一個都不刪。

各 Yeep repo 放同一份（`.github/claim_cleanup.py`＋`.github/workflows/claim-cleanup.yml`）。只用標準函式庫、Python 3.9 能跑。
`python3 .github/claim_cleanup.py --dry-run`：只列出會刪哪些。
"""
from __future__ import annotations

import re
import subprocess
import sys

CLAIM = re.compile(r"^claim/v?(\d+)\.(\d+)\.(\d+)$")
# commit 第一行：版本號要在第一個冒號之前（「Magic Tool v0.64.0：…」「v2.53.0 簽章」），後面提到的 yeep-core 1.5.0 之類不算
SUBJECT = re.compile(r"^[^：:\n]{0,60}?(?<![\w.])v?(\d+)\.(\d+)\.(\d+)(?=[：:\s]|$)")
DEPTH = 300


def claim_version(branch):
    m = CLAIM.match(branch.strip())
    return tuple(int(x) for x in m.groups()) if m else None


def subject_version(subject):
    m = SUBJECT.match(subject.strip())
    return tuple(int(x) for x in m.groups()) if m else None


def newest(subjects):
    """commit 第一行裡最大的版本號；一個都沒有 → None。"""
    found = [v for v in (subject_version(s) for s in subjects) if v]
    return max(found) if found else None


def to_delete(branches, subjects):
    """要刪的 claim 分支（照名字排）。找不到任何版本號時一個都不刪。"""
    top = newest(subjects)
    if top is None:
        return []
    return sorted(b for b in branches if claim_version(b) is not None and claim_version(b) <= top)


def _git(*args, check=True):
    r = subprocess.run(["git"] + list(args), stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    out = r.stdout.decode("utf-8", "replace")
    if check and r.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} 失敗：{out.strip()[-300:]}")
    return r.returncode, out


CLAUDE = re.compile(r"^claude/[A-Za-z0-9._/-]+$")


def merged_claude(heads, is_ancestor):
    """heads：[(分支, sha)]；is_ancestor(sha) → True / False / None（不知道）。回傳要刪的 claude/* 分支（照名字排）。
    只有確定在 main 歷史裡（True）的才刪。"""
    return sorted(b for b, sha in heads if CLAUDE.match(b) and sha and is_ancestor(sha) is True)


def _heads(pattern):
    _code, out = _git("ls-remote", "--heads", "origin", pattern)
    rows = []
    for line in out.splitlines():
        if "refs/heads/" in line:
            sha, ref = line.split(None, 1)
            rows.append((ref.split("refs/heads/", 1)[1].strip(), sha.strip()))
    return rows


def _delete(names):
    failed = []
    for b in names:
        code, out = _git("push", "--quiet", "origin", "--delete", b, check=False)
        print(("刪掉 " if code == 0 else "刪不掉 ") + b + ("" if code == 0 else "：" + out.strip()[-200:]))
        if code != 0:
            failed.append(b)
    return failed


def claims(dry):
    branches = [b for b, _sha in _heads("refs/heads/claim/*")]
    if not branches:
        print("沒有 claim 分支")
        return []
    refs = []
    for name in ("main", "pending"):
        code, _o = _git("fetch", "--quiet", f"--depth={DEPTH}", "origin", f"+refs/heads/{name}:refs/remotes/origin/{name}",
                        check=False)
        if code == 0:
            refs.append(f"origin/{name}")
    if not refs:
        print("抓不到 main 也抓不到 pending：什麼都不刪")
        return []
    _code, log = _git("log", "--format=%s", f"-n{DEPTH}", *refs)
    subjects = log.splitlines()
    top = newest(subjects)
    gone = to_delete(branches, subjects)
    keep = [b for b in branches if b not in gone]
    print(f"main／pending 上最新的版本：{'.'.join(map(str, top)) if top else '找不到'}")
    print("留著：" + ("、".join(keep) if keep else "（沒有）"))
    if not gone:
        print("沒有要刪的")
        return []
    if dry:
        print("會刪（--dry-run，沒有真的刪）：" + "、".join(gone))
        return []
    return _delete(gone)


def claude_branches(dry):
    heads = [(b, sha) for b, sha in _heads("refs/heads/claude/*")]
    if not heads:
        print("沒有 claude/* 分支")
        return []
    # main 的完整歷史（不抓檔案內容，很小）；抓不到就不刪
    code, out = _git("fetch", "--quiet", "--filter=blob:none", "--unshallow", "origin",
                     "+refs/heads/main:refs/remotes/origin/main", check=False)
    if code != 0:
        code, out = _git("fetch", "--quiet", "--filter=blob:none", "origin",
                         "+refs/heads/main:refs/remotes/origin/main", check=False)
    if code != 0:
        print("抓不到 main 的歷史：claude/* 一個都不刪")
        return []

    def is_ancestor(sha):
        c, _o = _git("merge-base", "--is-ancestor", sha, "origin/main", check=False)
        return True if c == 0 else False if c == 1 else None
    gone = merged_claude(heads, is_ancestor)
    print(f"claude/* 分支 {len(heads)} 個，已經在 main 裡的 {len(gone)} 個")
    if not gone:
        return []
    if dry:
        print("會刪（--dry-run，沒有真的刪）：" + "、".join(gone))
        return []
    return _delete(gone)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    dry = "--dry-run" in argv
    failed = claims(dry) + claude_branches(dry)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
