"""透過 GitHub 自動更新（取自 LowTempAnalysis v2.11.0 的 updater.py，只改了名稱與保留的檔案）。

運作方式
  ‧ 工具資料夾裡的 release.json 記錄：目前版本、GitHub 儲存庫（owner/repo）、分支、更新內容
  ‧ 檢查：讀 https://raw.githubusercontent.com/<repo>/<branch>/release.json，版本比較新就提示
  ‧ 更新：下載 https://github.com/<repo>/archive/refs/heads/<branch>.zip，
          先把目前的程式備份到 _backup\\，再換成新版；使用者自己的檔案不會動
          （設定、紀錄都在 %LOCALAPPDATA%\\MagicTool\\，本來就不在工具資料夾）
  ‧ 開發用資料夾（有 .git）不會被自動更新，請用 git pull

發佈新版（開發者）
  publish.bat（一鍵：自動加版本號、清掉 notebook 輸出、自我測試、commit + push）
"""
from __future__ import annotations

import glob
import json
import os
import shutil
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
import zipfile

from .core.settings import TOOL_ROOT as _ROOT
from .yeep_core import updater_base as UB   # v0.52：版本號、release.json、說明、網址、下載（通用）
from .yeep_core import tmpfiles as TMP     # 暫存資料用完就刪

TOOL_ROOT = str(_ROOT)

RELEASE_FILE = os.path.join(TOOL_ROOT, "release.json")
INSTALLED_FILE = ".installed_commit"     # 目前安裝的是 GitHub 上哪一個 commit（沒改版本號的修改也能更新）
# 不會被更新覆蓋的使用者檔案 / 資料夾（工具資料夾第一層）
PRESERVE = {INSTALLED_FILE, "settings.toml", "_backup", "logs", ".git", "__pycache__", ".ipynb_checkpoints"}
KEEP_BACKUPS = 3


# ---------------------------------------------------------------------------
# 版本資訊
# ---------------------------------------------------------------------------
def read_release(path=RELEASE_FILE):
    return UB.read_release(path)


def write_release(data, path=RELEASE_FILE):
    return UB.write_release(data, path)


parse_version = UB.parse_version


push_history = UB.push_history


all_notes = UB.all_notes


notes_since = UB.notes_since


def disk_version(root=None):
    """資料夾裡 release.json 現在寫的版本（覆蓋新檔案後可能和執行中的程式不同）。"""
    return read_release(os.path.join(root or TOOL_ROOT, "release.json")).get("version", "0")


manifest_url = UB.manifest_url


zip_url = UB.zip_url


def is_dev_folder(root=None):
    return os.path.isdir(os.path.join(root or TOOL_ROOT, ".git"))


def _get(url, timeout=10):
    return UB.http_get(url, timeout, user_agent="MagicTool-updater")


_RATE = {"reset": 0}            # GitHub 每小時查詢次數用完時，幾點恢復（epoch 秒）


def _api(url, timeout=10):
    """api.github.com：借用這台電腦已登入 GitHub 的帳號（v0.64.0，使用者同意；yeep-core ghauth：只放記憶體、
    只加在 api.github.com，一小時 5000 次）。登入過期（401）就不借用再試一次。回傳 bytes。"""
    from .yeep_core import ghauth
    base = {"User-Agent": "MagicTool-updater", "Accept": "application/vnd.github+json"}
    hdr = ghauth.headers(url, base)
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=hdr), timeout=timeout) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        if e.code != 401 or "Authorization" not in hdr:
            raise
        ghauth.forget()
        with urllib.request.urlopen(urllib.request.Request(url, headers=base), timeout=timeout) as r:
            return r.read()


# ---------------------------------------------------------------------------
# 檢查
# ---------------------------------------------------------------------------
def remote_commit(repo, branch="main", timeout=8):
    """GitHub 上最新的 commit → (sha, 第一行說明)；讀不到回傳 (None, "")。"""
    try:
        data = json.loads(_api(f"https://api.github.com/repos/{repo}/commits/{branch}", timeout).decode("utf-8"))
        return data.get("sha"), (data.get("commit", {}).get("message", "") or "").strip()
    except Exception:
        return None, ""


def installed_commit(root=None):
    root = root or TOOL_ROOT
    try:
        with open(os.path.join(root, INSTALLED_FILE), encoding="utf-8") as f:
            return f.read().strip() or None
    except OSError:
        return None


def _write_installed(sha, root=None):
    root = root or TOOL_ROOT
    if sha and not is_dev_folder(root):
        try:
            with open(os.path.join(root, INSTALLED_FILE), "w", encoding="utf-8") as f:
                f.write(sha)
        except OSError:
            pass


# ---------------------------------------------------------------------------
# 穩定版（v0.111.0）：給別人用的版本可以落後幾版，確定沒問題才往前推
# ---------------------------------------------------------------------------
# release.json 可以多寫一項（沒寫 = 和以前一樣，每個人都收最新的）：
#     "stable": {"version": "0.107.0", "commit": "<main 上那一版的 commit，40 個字>"}
# · 一般安裝的人（頻道 "stable"，預設）只會被通知、只會裝到這一版；勾了「也收還在試用的新版本」（"latest"）的人照舊收最新的。
# · 開發用資料夾（有 .git）一律看最新的（發佈要比的是最新的版本號），本來就不會自動更新。
# · 這裡沒有放寬任何一關：能標的只有「已經在 main 上」的 commit（發佈過 = 雲端測試全部通過 ＋ 使用者電腦收更新通過），
#   而且安裝前還會再向 GitHub 確認一次（stable_blocked）；確認不了就不裝。
CHANNELS = ("stable", "latest")


def default_channel(root=None):
    return "latest" if is_dev_folder(root) else "stable"


def stable_of(rel):
    """release.json 的 "stable" → (版本, commit)。沒寫、格式不對、比這份 release.json 的版本還新 → None（當作沒有）。"""
    st = (rel or {}).get("stable")
    if not isinstance(st, dict):
        return None
    ver, sha = str(st.get("version") or "").strip().lstrip("vV"), str(st.get("commit") or "").strip().lower()
    if not ver or not _is_sha(sha):
        return None
    try:
        if parse_version(ver) > parse_version((rel or {}).get("version", "0")):
            return None
    except Exception:
        return None
    return ver, sha


def stable_blocked(repo, branch, sha, timeout=10, get_json=None, ci=None):
    """穩定版標的那個 commit 可不可以裝。→ ""（可以）或原因（不裝）。兩件事都要成立；查不到也算不行（寧可晚一點更新）：
    ① 它在 main 上（發佈過的版本，或它的前身）：GitHub 的 compare，main 要「領先或等於」它；
    ② 它自己通過了雲端測試（Windows / Mac / Linux 每一台）：ci_status 要是 success。
    只看 ① 不夠：一次發佈可能帶好幾個 commit，中間的不一定測過（v0.108.0 就有一個中間的 commit Mac 沒過）。"""
    if not _is_sha(sha):
        return "穩定版的標記寫錯了（不是完整的 commit），先不更新"
    try:
        d = (get_json or _api_json)(f"https://api.github.com/repos/{repo}/compare/{sha}...{branch}", timeout)
        status = str((d or {}).get("status") or "")
    except Exception as e:
        return f"現在確認不了穩定版是不是發佈過的版本（{e}）：先不更新，晚一點再試"
    if status not in ("ahead", "identical"):
        return f"穩定版標的那一份（{sha[:10]}）不在發佈過的版本裡，所以不安裝。請跟維護的人說一聲"
    state, text = (ci or ci_status)(repo, sha, timeout)
    if state == "success":
        return ""
    if state in ("ratelimit", "error"):
        return f"現在確認不了穩定版的雲端測試結果（{text}）：先不更新，晚一點再試"
    return f"穩定版標的那一份（{sha[:10]}）沒有「雲端測試全部通過」的紀錄（{text}），所以不安裝。請跟維護的人說一聲"


def stable_problem(rel, git, branch="main"):
    """發佈前（開發者的電腦）：release.json 有寫 "stable" 的話，那個 commit 要已經在 GitHub 的 main 上、而且那一份的版本號要對。
    git(*args) → 有 returncode、stdout 的結果。→ ""（沒寫或沒問題）或原因（有原因就不發佈）。"""
    if "stable" not in (rel or {}):
        return ""
    st = stable_of(rel)
    if st is None:
        return ('release.json 的 "stable" 要寫成 {"version": "0.107.0", "commit": "40 個字的 commit"}，'
                "而且不能比現在的版本新")
    ver, sha = st
    if git("merge-base", "--is-ancestor", sha, f"origin/{branch}").returncode != 0:
        return f'"stable" 標的 commit {sha[:10]} 不在 GitHub 的 {branch} 上（只能標已經發佈過的版本）'
    out = git("show", f"{sha}:release.json")
    try:
        got = str(json.loads(out.stdout).get("version"))
    except Exception:
        got = ""
    if out.returncode != 0 or not got or parse_version(got) != parse_version(ver):
        return f'"stable" 寫 v{ver}，可是 commit {sha[:10]} 那一份是 v{got or "?"}'
    return ""


def trial_text(info):
    """收穩定版的人：GitHub 上還有比穩定版新的 → 「；最新的 v0.111.0 還在試用，先不給你」；沒有 → ""。"""
    new, st = (info or {}).get("newest"), (info or {}).get("latest")
    try:
        if (info or {}).get("channel") == "stable" and new and parse_version(new) > parse_version(st or "0"):
            return f"；最新的 v{new} 還在試用，確定沒問題才會給你"
    except Exception:
        pass
    return ""


def up_to_date_text(info):
    """手動按「檢查更新」、沒有要更新的時候說的那一句。"""
    cur = (info or {}).get("current")
    if (info or {}).get("channel") != "stable":
        return f"已經是最新版 v{cur}"
    t = trial_text(info)
    if not t:
        return f"已經是最新版 v{cur}（也是穩定版）"
    return (f"目前 v{cur}，穩定版是 v{info.get('latest')}：不用更新{t}。\n\n"
            "想先用新的：⚙ 設定 →「連線與更新」勾「也收還在試用的新版本」。")


def check(timeout=8, url=None, channel=None):
    """回傳 {current, latest, newer, notes, repo, branch, remote}；沒設定儲存庫時 newer=False。
    channel："stable"（預設；release.json 有標穩定版就只看那一版）/ "latest"（最新的）。開發用資料夾預設看最新的。"""
    local = read_release(os.path.join(TOOL_ROOT, "release.json"))
    repo, branch = local.get("repo", ""), local.get("branch", "main")
    info = {"current": local.get("version", "0"), "latest": None, "newer": False, "notes": [],
            "repo": repo, "branch": branch, "remote": None}
    if not repo and not url:
        info["error"] = "尚未設定 GitHub 儲存庫（release.json 的 repo）"
        return info
    use_github = url is None
    url = url or manifest_url(repo, branch)
    remote = json.loads(_get(url + ("&" if "?" in url else "?") + f"t={int(time.time())}"
                             if url.startswith("http") else url, timeout).decode("utf-8"))
    info.update(latest=remote.get("version", "0"), notes=remote.get("notes", []), remote=remote,
                newer=parse_version(remote.get("version", "0")) > parse_version(info["current"]))
    info["since"] = notes_since(remote, info["current"])
    channel = channel if channel in CHANNELS else default_channel()
    st = stable_of(remote) if channel == "stable" else None
    if st is not None:                                 # 有標穩定版、這個人收穩定版：只看那一版（比它新的還在試用，不通知也不裝）
        ver, sha = st
        since = [x for x in info["since"] if parse_version(x[0]) <= parse_version(ver)]
        info.update(channel="stable", stable={"version": ver, "commit": sha}, newest=info["latest"], latest=ver,
                    commit=sha, since=since, notes=next((list(n) for v, _d, n in since if v == ver), []),
                    newer=parse_version(ver) > parse_version(info["current"]))
        return info
    # 版本號沒變、但 GitHub 上有新的修改（例如直接用 GitHub Desktop 推上去）→ 也算有更新
    if not info["newer"] and use_github and not is_dev_folder():
        sha, msg = remote_commit(repo, branch, timeout)
        info["commit"], info["commit_msg"] = sha, msg
        mine = installed_commit()
        same_version = parse_version(info["latest"]) == parse_version(info["current"])
        if sha and mine is None and same_version:
            _write_installed(sha)                       # 第一次：當作目前就是 GitHub 上這一版
        elif sha and mine and sha != mine and same_version:
            info.update(newer=True, by_commit=True, latest=info["current"],
                        notes=[l for l in msg.splitlines() if l.strip()][:8] or ["GitHub 上有新的修改"])
    return info


# ---------------------------------------------------------------------------
# 更新
# ---------------------------------------------------------------------------
def _find_root(folder):
    """在解壓縮的資料夾裡找含有 magic/__main__.py 的那一層（GitHub 的 zip 會多包一層 repo-branch/）。"""
    for dirpath, dirs, files in os.walk(folder):
        if os.path.isfile(os.path.join(dirpath, "magic", "__main__.py")):
            return dirpath
        if dirpath.count(os.sep) - folder.count(os.sep) > 2:
            dirs[:] = []
    return None


def _copy_item(src, dst):
    if os.path.isdir(src):
        shutil.copytree(src, dst, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"), dirs_exist_ok=True)
    else:
        shutil.copy2(src, dst)


EXEC_PATTERNS = ("*.command", "*.sh")          # macOS / Linux 的啟動檔要有執行權限


def make_executable(root=TOOL_ROOT):
    """解壓縮後的檔案沒有執行權限 → macOS 雙擊 .command 會說「沒有權限」；這裡補上。Windows 不用。"""
    if os.name == "nt":
        return []
    done = []
    for pat in EXEC_PATTERNS:
        for fp in glob.glob(os.path.join(root, pat)):
            try:
                os.chmod(fp, os.stat(fp).st_mode | 0o111)
                done.append(os.path.basename(fp))
            except OSError:
                pass
    return done


def _remove(path):
    if os.path.isdir(path):
        shutil.rmtree(path, ignore_errors=True)
    elif os.path.exists(path):
        os.remove(path)


def _is_sha(s):
    s = str(s or "").strip().lower()
    return len(s) == 40 and all(c in "0123456789abcdef" for c in s)


def pinned_zip(repo, branch="main", info=None, timeout=8):
    """v0.64：要下載哪一個 zip、它是哪一個 commit。先問 GitHub 這個分支現在最新的 commit，下載「那一個 commit」的 zip
    （不是分支的 zip）：下載途中又推了一版，也不會「裝的是新的、記的是舊的」或反過來，同事才不會漏收某一版。
    問不到（API 次數用完、沒網路）→ 用檢查更新時拿到的 commit；也沒有 → 分支的 zip（commit 之後從 zip 本身讀）。
    回傳 (網址, commit 或 None)。"""
    sha = remote_commit(repo, branch, timeout)[0]
    if not _is_sha(sha):
        sha = (info or {}).get("commit")
    if _is_sha(sha):
        return f"https://github.com/{repo}/archive/{sha}.zip", sha
    return zip_url(repo, branch), None


def zip_commit(z):
    """GitHub 的 zip（git archive）在 zip 的註解裡寫著它是哪一個 commit；讀不到回傳 None。"""
    try:
        c = (z.comment or b"").decode("ascii", "ignore").strip()
    except Exception:
        return None
    return c.lower() if _is_sha(c) else None


def apply_update(info=None, log=print, zip_source=None, root=TOOL_ROOT, verify=None):
    """下載並安裝新版。回傳新版本號。zip_source 可以是網址或本機 zip 路徑（測試用）。
    v0.64：記下來的 commit（.installed_commit）一定是「實際裝的那一份」：下載固定 commit 的 zip，再以 zip 本身寫的 commit 為準。
    v0.111：info 是穩定版（check 回傳的 channel == "stable"）→ 只下載標的那一個 commit；下載前先確認它發佈過、
    雲端測試通過（verify，預設 stable_blocked），下載後再核對 commit 和版本號。任何一項不對就不裝（什麼都還沒動）。"""
    if is_dev_folder(root):
        raise RuntimeError("這是開發用資料夾（有 .git），請用 git pull 更新，不會自動覆蓋")
    local = read_release(os.path.join(root, "release.json"))
    want_sha = None
    stable = (info or {}).get("stable") if (info or {}).get("channel") == "stable" else None
    if stable is not None and not (isinstance(stable, dict) and _is_sha(stable.get("commit")) and stable.get("version")):
        raise RuntimeError("穩定版的標記寫錯了，先不更新")
    if zip_source is None:
        if not local.get("repo"):
            raise RuntimeError("尚未設定 GitHub 儲存庫")
        if stable is not None:
            want_sha = str(stable["commit"]).lower()
            log("確認穩定版是發佈過、測過的版本…")
            why = (verify or stable_blocked)(local["repo"], local.get("branch", "main"), want_sha)
            if why:
                raise RuntimeError(why)
            zip_source = f"https://github.com/{local['repo']}/archive/{want_sha}.zip"
        else:
            zip_source, want_sha = pinned_zip(local["repo"], local.get("branch", "main"), info)
    tmp = TMP.mkdtemp(prefix="magic_update_")
    try:
        log("下載新版本…")
        zpath = os.path.join(tmp, "update.zip")
        if os.path.isfile(zip_source):
            shutil.copy2(zip_source, zpath)
        else:
            with open(zpath, "wb") as f:
                f.write(_get(zip_source, timeout=60))
        log("解壓縮…")
        with zipfile.ZipFile(zpath) as z:
            z.extractall(os.path.join(tmp, "x"))
            got_sha = zip_commit(z)
        new_root = _find_root(os.path.join(tmp, "x"))
        if not new_root:
            raise RuntimeError("下載的檔案裡找不到程式（magic\\__main__.py）")
        new_rel = read_release(os.path.join(new_root, "release.json"))
        new_ver = new_rel.get("version", "0")
        if stable is not None:                                 # 穩定版：下載到的要真的是標的那一份（還沒動到現在裝的）
            if want_sha and got_sha and got_sha != want_sha:
                raise RuntimeError("下載到的不是穩定版標的那一份，沒有安裝（晚一點再試）")
            if parse_version(new_ver) != parse_version(stable["version"]):
                raise RuntimeError(f"穩定版寫的是 v{stable['version']}，下載到的卻是 v{new_ver}，沒有安裝。請跟維護的人說一聲")
        if not new_rel.get("repo") and local.get("repo"):
            new_rel["repo"] = local["repo"]                    # 保留更新來源

        # ---- 備份目前版本 ----
        stamp = time.strftime("%Y%m%d-%H%M%S")
        backup = os.path.join(root, "_backup", f"v{local.get('version', '0')}_{stamp}")
        os.makedirs(backup, exist_ok=True)
        entries = [e for e in os.listdir(new_root) if e not in PRESERVE]
        log(f"備份目前版本到 {backup}")
        for e in entries:
            cur = os.path.join(root, e)
            if os.path.exists(cur):
                if e == "magic":
                    try:
                        shutil.move(cur, os.path.join(backup, e))  # 整個搬走，避免留下已刪除的舊模組
                    except OSError:                                # 搬不動（被占用）就複製一份再盡量刪
                        _copy_item(cur, os.path.join(backup, e))
                        shutil.rmtree(cur, ignore_errors=True)
                else:
                    _copy_item(cur, os.path.join(backup, e))

        # ---- 安裝新版 ----
        log(f"安裝 v{new_ver}…")
        for e in entries:
            dst = os.path.join(root, e)
            _remove(dst)
            _copy_item(os.path.join(new_root, e), dst)
        write_release(new_rel, os.path.join(root, "release.json"))
        make_executable(root)
        # 記「實際裝的那一份」：zip 自己寫的 commit → 下載前固定的 commit；都沒有就不記（寧可之後多收一次，也不要記錯而漏收）
        sha = got_sha or want_sha
        if sha:
            _write_installed(sha, root)
        else:
            log("（讀不到這一份是哪一個 commit：下次檢查更新可能會再收一次同一版）")
        _prune_backups(os.path.join(root, "_backup"))
        log(f"完成：已更新到 v{new_ver}")
        return new_ver
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def backups_to_keep(settings=None):
    """v0.60：收更新前留幾份舊版本（⚙ 設定 → 連線與更新；settings.toml 的 update_backups，1 ～ 10，預設 3）。"""
    try:
        if settings is None:
            from .core.settings import load_settings
            settings = load_settings()
        v = int(float(settings.get("update_backups", KEEP_BACKUPS)))
    except Exception:
        v = KEEP_BACKUPS
    return max(1, min(10, v))


def _prune_backups(folder, keep=None):
    keep = backups_to_keep() if keep is None else max(1, int(keep))
    try:
        items = sorted((os.path.join(folder, d) for d in os.listdir(folder)), key=os.path.getmtime)
    except OSError:
        return
    for old in items[:-keep]:
        shutil.rmtree(old, ignore_errors=True)


def list_backups(root=TOOL_ROOT):
    folder = os.path.join(root, "_backup")
    try:
        return sorted((os.path.join(folder, d) for d in os.listdir(folder)), key=os.path.getmtime,
                      reverse=True)
    except OSError:
        return []


def rollback(log=print, root=TOOL_ROOT):
    """還原到最近一次的備份。"""
    backups = list_backups(root)
    if not backups:
        raise RuntimeError("沒有可以還原的備份")
    b = backups[0]
    for e in os.listdir(b):
        dst = os.path.join(root, e)
        _remove(dst)
        _copy_item(os.path.join(b, e), dst)
    shutil.rmtree(b, ignore_errors=True)
    log(f"已還原：{os.path.basename(b)}")
    return os.path.basename(b)


# ---------------------------------------------------------------------------
# 發佈（開發者）
# ---------------------------------------------------------------------------
def release(version=None, notes=None, repo=None, branch=None, push=False, log=print):
    """更新 release.json（版本、更新內容、儲存庫），--push 時用 git commit + push。"""
    rel = read_release()
    if repo:
        rel["repo"] = repo.strip().removeprefix("https://github.com/").strip("/")
    if branch:
        rel["branch"] = branch
    rel.setdefault("branch", "main")
    if version:
        push_history(rel)
        if parse_version(version) <= parse_version(rel.get("version", "0")):
            log(f"注意：新版本 {version} 沒有比目前的 {rel.get('version')} 大，使用者不會收到更新")
        rel["version"] = version.lstrip("vV")
        rel["date"] = time.strftime("%Y-%m-%d")
    if notes is not None:
        rel["notes"] = notes
    write_release(rel)
    log(f"release.json：版本 {rel.get('version')}，儲存庫 {rel.get('repo') or '（未設定）'}，"
        f"分支 {rel.get('branch')}")
    for n in rel.get("notes", []):
        log(f"  ‧ {n}")
    if not push:
        log("\n要發佈給其他人，請把整個資料夾 commit 並 push 到 GitHub（或加上 --push 自動執行）。")
        return rel
    if not is_dev_folder():
        log("\n這個資料夾還不是 git 儲存庫，請先照「發佈與更新.md」第 1 步設定。")
        return rel

    def git(*args):
        log("$ git " + " ".join(args))
        out = subprocess.run([find_git() or "git", *args], cwd=TOOL_ROOT, capture_output=True, text=True)
        if out.stdout.strip():
            log(out.stdout.strip())
        if out.returncode != 0:
            raise RuntimeError(out.stderr.strip() or f"git {args[0]} 失敗")
    git("add", "-A")
    msg = f"v{rel.get('version')}" + (": " + "; ".join(rel.get("notes", [])) if rel.get("notes") else "")
    try:
        git("commit", "-m", msg)
    except RuntimeError as e:
        if "nothing to commit" not in str(e):
            raise
    git("push", "origin", rel.get("branch", "main"))
    log(f"\n已發佈 v{rel.get('version')}。其他人下次開啟軟體就會收到更新通知。")
    return rel


# ---------------------------------------------------------------------------
# 一鍵發佈（publish.bat / 設定 → 連線與更新 → 發佈到 GitHub）
# ---------------------------------------------------------------------------
def find_git():
    """找 git：PATH → Git for Windows → GitHub Desktop 內建的 git。"""
    import glob
    import shutil
    path = shutil.which("git")
    if path:
        return path
    cands = []
    for env in ("ProgramFiles", "ProgramFiles(x86)", "ProgramW6432"):
        base = os.environ.get(env)
        if base:
            cands.append(os.path.join(base, "Git", "cmd", "git.exe"))
    local = os.environ.get("LOCALAPPDATA", "")
    if local:
        cands.append(os.path.join(local, "Programs", "Git", "cmd", "git.exe"))
        cands += sorted(glob.glob(os.path.join(local, "GitHubDesktop", "app-*", "resources", "app", "git",
                                               "cmd", "git.exe")), reverse=True)
    return next((c for c in cands if os.path.isfile(c)), None)


def bump_patch(version):
    parts = list(parse_version(version)) + [0, 0, 0]
    major, minor, patch = parts[:3]
    return f"{major}.{minor}.{patch + 1}"


PERSONAL_FILES = ("settings.toml", "gui_state.json", "service_account.json", "team_sheet_secret.txt")


LIGHT_ENV = "MAGIC_SELFTEST_LIGHT"      # v0.95：收更新確認雲端全部通過之後才設；publish 看到才跑輕量的自我測試
FULL_ENV = "MAGIC_RECEIVE_FULL"         # 收更新.bat full：這次在這台電腦整套跑


def receive_light(env=None):
    """收更新在這台電腦上要不要只跑輕量測試（每個功能畫一次＋流暢度＋排版，約幾分鐘）。
    使用者 2026-12-23 決定：預設輕量，完整測試以雲端為準（雲端沒有全部通過根本走不到這裡）。
    MAGIC_RECEIVE_FULL=1（收更新.bat full）→ 這次整套跑。"""
    env = os.environ if env is None else env
    return str(env.get(FULL_ENV, "")).strip() not in ("1", "true", "yes")


def run_selftest(root, log=print, python=None, light=False):
    """在工具資料夾跑 python -m magic selftest --release（獨立的行程，用的是資料夾裡的新程式）。
    發佈前一定要實際開視窗跑過：每個功能畫一次、量切換機台 / 背景計算 / 動畫的流暢度，沒通過就不上傳。回傳 True/False。"""
    import sys as _sys
    env = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8", MPLBACKEND="Agg")
    env.pop("MAGIC_PERF_FACTOR", None)              # 你電腦上一律用原本的流暢度門檻（不放寬）
    env.setdefault("MAGIC_SELFTEST_BG", "1")        # v0.53：測試視窗放在你正在用的視窗後面（不搶畫面，可以繼續用電腦）
    proc = subprocess.Popen([python or _sys.executable, "-m", "magic", "selftest", "--release"]
                            + (["--light"] if light else []), cwd=root, env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                            errors="replace")
    for line in proc.stdout:
        log(line.rstrip())
    return proc.wait() == 0


TESTED_FILE = "selftest_passed.json"       # v0.62：這台電腦完整測過、通過的 commit（同一版再收一次不用重跑）
TESTED_KEEP_DAYS = 14


def _tested_path():
    from .core.settings import data_dir
    return os.path.join(str(data_dir()), TESTED_FILE)


def already_tested(sha, path=None, now=None):
    """這個 commit 在這台電腦已經完整測過、通過（14 天內）→ 紀錄 dict；沒有 → None。"""
    if not sha:
        return None
    try:
        with open(path or _tested_path(), encoding="utf-8") as f:
            rec = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(rec, dict) or rec.get("sha") != sha:
        return None
    if (now or time.time()) - float(rec.get("ts", 0)) > TESTED_KEEP_DAYS * 86400:
        return None
    return rec


def mark_tested(sha, version="", path=None):
    try:
        with open(path or _tested_path(), "w", encoding="utf-8") as f:
            json.dump({"sha": sha, "version": version, "ts": time.time(),
                       "time": time.strftime("%Y-%m-%d %H:%M")}, f, ensure_ascii=False)
    except OSError:
        pass


def local_test_minutes(data=None):
    """v0.62：在你電腦上的測試大約要幾分鐘（上次通過的完整自我測試花的時間 + 發佈約半分鐘）；沒有紀錄 → None。"""
    try:
        from .core.settings import data_dir
        with open(os.path.join(str(data or data_dir()), "selftest_times.json"), encoding="utf-8") as f:
            tot = float(json.load(f).get("total") or 0)
    except (OSError, ValueError, TypeError, AttributeError):
        return None
    return tot / 60.0 + 0.5 if tot > 0 else None


def publish(log=print, ask=input, root=None, test=True, ci=None, cloud=True, sleep=None):
    """把工具資料夾發佈到 GitHub：不用開 GitHub Desktop、不用打版本號。

    · 每一版都要先通過雲端測試（真的 Windows、Mac、Linux 電腦跑完整測試）才會放到 main 給同事：
      你自己改的程式會先推到 GitHub 的 check 分支、等測試跑完；收更新時那一版已經測過，就直接發佈

    · 版本號用 release.json 的（我給你的更新檔已經改好）
    · 你自己改了程式、版本號沒變 → 自動 +0.0.1，並問一句更新說明（直接 Enter 也可以）
    · notebooks 資料夾裡的 .ipynb 會先清掉輸出（圖、印出的數值可能是真實數據），程式碼保留
    · 不小心被追蹤的個人檔案（settings.toml、金鑰）會停止上傳，但留在你的電腦上
    推送失敗時（例如還沒登入）：變更已經存好，打開 GitHub Desktop 按「Push origin」即可。"""
    root = root or TOOL_ROOT
    if not os.path.isdir(os.path.join(root, ".git")):
        log("這個資料夾不是用 GitHub Desktop 複製（Clone）下來的，沒辦法直接發佈。")
        log("請照「發佈與更新.md」的步驟，用 GitHub Desktop Clone 一份，以後都在那個資料夾裡操作。")
        return False
    git = find_git()
    if not git:
        log("找不到 git。請安裝 GitHub Desktop（https://desktop.github.com）或 Git for Windows（https://git-scm.com）。")
        return False

    def run(*args, check=True, quiet=False, extra=()):
        out = subprocess.run([git, *extra, *args], cwd=root, capture_output=True, text=True,
                             encoding="utf-8", errors="replace")
        if not quiet and out.stdout.strip():
            log(out.stdout.strip())
        if check and out.returncode != 0:
            raise RuntimeError((out.stderr or out.stdout).strip() or f"git {args[0]} 失敗")
        return out

    rel = read_release(os.path.join(root, "release.json"))
    branch = rel.get("branch", "main")
    if run("rev-parse", "--verify", "HEAD", check=False, quiet=True).returncode != 0:
        # 剛 Clone 下來的空儲存庫：第一個 commit 直接放在 main（有些 git 預設叫 master）
        run("symbolic-ref", "HEAD", f"refs/heads/{branch}", check=False, quiet=True)
    log(f"工具資料夾：{root}")
    log(f"使用的 git：{git}")
    run("fetch", "origin", branch, check=False, quiet=True)
    changes = [l for l in run("status", "--porcelain", quiet=True).stdout.splitlines() if l.strip()]
    remote = None
    try:
        remote = check(timeout=8).get("latest")
    except Exception as e:
        log(f"（讀不到 GitHub 上的版本：{e}，照本機 release.json 發佈）")
    local = rel.get("version", "0")
    log(f"本機版本 v{local}　GitHub 上 v{remote or '?'}　有變更的檔案：{len(changes)} 個")

    from .tools_nb import suspicious
    pending = [l[3:].split(" -> ")[-1] for l in run("status", "--porcelain", "-uall", quiet=True).stdout.splitlines()
               if l.strip() and not l.startswith(" D")]
    bad = suspicious(pending)
    if bad:
        log("\n這些檔案看起來像量測資料，公開的 GitHub 不能放，所以沒有上傳：")
        for b in bad[:20]:
            log(f"  ✗ {b}")
        log("請把它們移出工具資料夾（或加進 .gitignore）後再執行 publish.bat。")
        return False

    # v0.52：共用的發佈前檢查（magic/yeep_core/release.py）：任何一項沒過就停下來、說明原因
    from .yeep_core import release as YR
    email = run("config", "user.email", check=False, quiet=True).stdout.strip()
    if not email:
        email = f"{(rel.get('repo') or 'user/x').split('/')[0]}@users.noreply.github.com"   # 沒設定：下面會用這個
    diff = run("diff", "--name-only", f"origin/{branch}...HEAD", check=False, quiet=True)
    files = sorted(set(pending) | set(l.strip() for l in diff.stdout.splitlines() if l.strip()))
    problems = YR.issues(root, files, email)
    if problems:
        log("\n發佈前檢查沒有通過，所以沒有發佈：")
        for b in problems[:30]:
            log(f"  ✗ {b}")
        log("改好之後再執行一次（看不懂哪一項的話，把上面 ✗ 的訊息貼給 Claude）。")
        return False
    log(f"發佈前檢查：通過（{len(files)} 個要發佈的檔案、CLAUDE.md / docs、git email）")
    why = stable_problem(rel, lambda *a: run(*a, check=False, quiet=True), branch)    # v0.111：穩定版只能標已經發佈過的
    if why:
        log("\n穩定版的標記有問題，所以沒有發佈：")
        log(f"  ✗ {why}")
        log("把這一行貼給 Claude 就可以修正（或把 release.json 的 \"stable\" 那一項拿掉 = 每個人都收最新的）。")
        return False


    if remote and parse_version(local) <= parse_version(remote):
        if not changes:
            ahead = run("rev-list", "--count", f"origin/{branch}..HEAD", check=False, quiet=True).stdout.strip()
            if ahead and ahead != "0":
                log("有已經存好但還沒上傳的版本，直接上傳。")
            else:
                log(f"\nGitHub 上已經是 v{remote}，而且沒有新的變更，不需要發佈。")
                return True
        else:
            new = bump_patch(remote)
            note = (ask(f"\n版本號會改成 v{new}。這一版改了什麼？（直接 Enter = 小幅修正）：") or "").strip()
            push_history(rel)
            rel["version"] = new
            rel["date"] = time.strftime("%Y-%m-%d")
            rel["notes"] = [note or "小幅修正"]
            write_release(rel, os.path.join(root, "release.json"))
            log(f"release.json → v{new}")

    try:
        from .tools_nb import strip_folder
        cleaned = strip_folder(os.path.join(root, "notebooks"))
        if cleaned:
            log(f"已清掉 notebook 輸出：{', '.join(cleaned)}")
    except Exception as e:
        log(f"（清除 notebook 輸出失敗：{e}）")
        return False

    if test:
        head = run("rev-parse", "HEAD", check=False, quiet=True).stdout.strip()
        clean = not [l for l in run("status", "--porcelain", quiet=True).stdout.splitlines() if l.strip()]
        rec = already_tested(head) if clean else None
        if rec:                                          # v0.62：同一版（同一個 commit、沒有改過）已經在這台電腦測過
            log(f"\n--- 這一版（commit {head[:7]}）{rec.get('time', '')} 已經在這台電腦完整測過、通過 → 不用再跑自我測試 ---")
        else:
            # v0.95：輕量只有收更新設的（那時雲端已經全部通過）；直接跑 publish.bat 沒有這個環境變數 → 一律整套
            light = os.environ.get(LIGHT_ENV) == "1" and bool(cloud)
            lm = local_test_minutes()
            if light:
                log("\n--- 上傳前自我測試（輕量）：實際開視窗把每個功能畫一次、量切換與動畫的流暢度、檢查排版；"
                    "其他測試以雲端為準（已經全部通過）。期間請不要點視窗 ---")
            else:
                log("\n--- 上傳前自我測試：會實際開視窗操作每個功能、量切換與動畫的流暢度"
                    + (f"（上次大約 {lm:.0f} 分鐘）" if lm else "") + "，期間請不要點視窗 ---")
            if not run_selftest(root, log, light=light):
                log("\n自我測試沒有通過，所以沒有上傳（避免把壞掉的版本推給同事）。")
                log("把上面 ✗ 的錯誤訊息貼給 Claude 就可以修正。")
                return False
            if clean and head and not light:              # 「這台電腦完整測過」只記整套跑過的
                mark_tested(head, str(rel.get("version", "")))
        log("")

    for f in PERSONAL_FILES:
        if run("ls-files", "--error-unmatch", f, check=False, quiet=True).returncode == 0:
            run("rm", "--cached", "--quiet", f, check=False)
            log(f"停止上傳 {f}（檔案仍留在你的電腦）")

    ident = ()
    owner = (rel.get("repo") or "user/x").split("/")[0]
    if run("config", "user.email", check=False, quiet=True).returncode != 0:
        ident += ("-c", f"user.email={owner}@users.noreply.github.com")
    if run("config", "user.name", check=False, quiet=True).returncode != 0:     # 只設了 email 沒設名字也能 commit
        ident += ("-c", f"user.name={owner}")
    run("add", "-A")
    # Windows 的 git 不會記錄「可執行」：.command / .sh 要明確標記，Mac 下載後才能雙擊執行
    execs = [os.path.basename(f) for pat in EXEC_PATTERNS for f in glob.glob(os.path.join(root, pat))]
    if execs:
        run("update-index", "--chmod=+x", *execs, check=False, quiet=True)
    first = next((str(n).strip() for n in rel.get("notes", []) if str(n).strip()), "小幅修正")
    msg = f"Magic Tool v{rel['version']}：{first[:60] + ('…' if len(first) > 60 else '')}"   # GitHub Desktop 看到的 Summary
    body = "\n".join("- " + n for n in rel.get("notes", []))
    out = run("commit", "-m", msg, *(("-m", body) if body else ()), check=False, extra=ident)
    if out.returncode != 0 and "nothing to commit" not in (out.stdout + out.stderr):
        raise RuntimeError(out.stderr.strip() or "commit 失敗")
    log(f"\n已存好：{msg}")
    if cloud:
        sha = run("rev-parse", "HEAD", quiet=True).stdout.strip()
        if not cloud_check(run, rel.get("repo", ""), sha, log, ci=ci, sleep=sleep):
            return False
    try:
        run("push", "origin", branch)
    except RuntimeError as e:
        log(f"\n上傳到 GitHub 失敗：{e}")
        log("→ 變更已經存好了。打開 GitHub Desktop，按上方的「Push origin」就完成（不用再填 Summary）。")
        log("  以後想完全一鍵：安裝 Git for Windows（https://git-scm.com），第一次上傳會跳出瀏覽器登入 GitHub。")
        return False
    log(f"\n✓ 已發佈 v{rel['version']} 到 GitHub（{rel.get('repo')}）。")
    log("  同事開啟軟體時、或執行中每 30 分鐘會檢查到；GitHub 快取約 5 分鐘，最慢幾分鐘內就會跳出更新提示。")
    return True


# ---------------------------------------------------------------------------
# 發佈前的雲端測試（持續整合 CI）：真的 Windows、Mac、Linux 電腦跑完整測試，全部通過才放到 main
# ---------------------------------------------------------------------------
CHECK_BRANCH = "check"
CI_TIMEOUT = 40 * 60          # 最多等 40 分鐘（平常 8–12 分鐘；GitHub 排隊時會久一點）
CI_INTERVAL = 30              # 每 30 秒問一次（沒登入的 GitHub API 一小時只能問 60 次）


def wait_ci(repo, sha, log=print, ci=None, timeout=None, interval=None, sleep=None, clock=None):
    """等雲端測試跑完 → True（全部通過）/ False（有沒通過的）/ None（等太久）。進度有變才印。"""
    ci = ci or ci_status
    sleep = sleep or time.sleep
    clock = clock or time.monotonic
    timeout = CI_TIMEOUT if timeout is None else timeout
    interval = CI_INTERVAL if interval is None else interval
    t0, last = clock(), None
    while True:
        state, msg = ci(repo, sha)
        if state == "success":
            log(f"雲端測試：{msg}")
            return True
        if state == "failure":
            log(f"雲端測試：{msg}")
            return False
        if msg != last:                       # running：還在跑；none：GitHub 還沒開始；error：暫時讀不到（之後再問）
            mins = (clock() - t0) / 60
            log(f"雲端測試（{mins:.0f} 分鐘）：{msg if state != 'none' else 'GitHub 還沒開始跑，排隊中…'}")
            last = msg
        if clock() - t0 > timeout:
            return None
        sleep(interval)


def wait_cloud(repo, sha, log=print, ci=None, sleep=None, clock=None, progress=None, timeout=None, interval=None,
               first=None, moved=None):
    """收更新用：等雲端測試跑完。每 interval 秒問一次，畫面顯示「還剩 Windows（約 2 分鐘）」。
    回傳 (狀態, 說明, sha)：success / failure / none（一直沒有紀錄）/ error（一直讀不到）/ timeout（等太久）。
    moved()：pending 換成新的一版時回傳新的 sha（改等新的、重新計時）。只有 success 才會往下發佈。"""
    ci = ci or ci_status
    sleep = sleep or time.sleep
    clock = clock or time.time
    timeout = RECEIVE_WAIT if timeout is None else timeout
    interval = CI_INTERVAL if interval is None else interval
    progress = progress or (lambda text, changed=True: log(text) if text is not None and changed else None)
    t0, last, errors = clock(), None, 0
    state, msg = first if first is not None else ci(repo, sha)
    log(f"→ 雲端測試還沒跑完：每 {interval} 秒查一次，跑完自動往下（最多等 {timeout // 60} 分鐘）。"
        "可以先把這個視窗縮到工作列，跑完會響一聲、把視窗叫回來。")
    try:
        while True:
            if state in ("success", "failure"):
                return state, msg, sha
            if state == "ratelimit":
                # GitHub 查詢次數用完（v0.64.0）：等得到就等到恢復再查，不然停下來說幾點再收
                left = max(5, _RATE["reset"] - clock() + 5)
                if clock() - t0 + left > timeout + 45 * 60:
                    return state, msg, sha
                progress(f"  {time.strftime('%H:%M:%S')}　{msg}，先等到那時候（資料夾還沒改）", True)
                sleep(left)
                state, msg = ci(repo, sha)
                continue
            errors = errors + 1 if state == "error" else 0
            if errors >= 4:                                  # 連續 2 分鐘讀不到：網路可能斷了
                return state, msg, sha
            mins = (clock() - t0) / 60
            shown = msg if state != "none" else "GitHub 還在排隊，還沒開始跑…"
            key = (state, shown.split("（")[0])
            progress(f"  {time.strftime('%H:%M:%S')}　{shown}　（已等 {mins:.0f} 分鐘）", key != last)
            last = key
            if clock() - t0 >= timeout:
                return "timeout", msg, sha
            sleep(interval)
            if moved is not None:
                new = moved()
                if new and new != sha:
                    progress(None)
                    log(f"Claude 推了新的一版到 pending（{new[:7]}），改等新的那一版的雲端測試。")
                    sha, t0, last = new, clock(), None
            state, msg = ci(repo, sha)
    finally:
        progress(None)


def cloud_check(run, repo, sha, log=print, ci=None, sleep=None, clock=None):
    """這一版（commit）有沒有通過雲端測試；還沒測過就推到 check 分支、等它跑完。通過才回傳 True。"""
    ci = ci or ci_status
    state, msg = ci(repo, sha)
    if state == "success":
        log(f"雲端測試（Windows + Mac + Linux）：這一版已經測過，{msg}")
        return True
    if state == "failure":
        log(f"\n雲端測試沒有通過：{msg}，所以沒有發佈。詳細：{actions_url(repo)}")
        log("把這段訊息貼給 Claude 就可以修正；改好後再執行一次 publish.bat。")
        return False
    log("\n--- 雲端測試：把這一版推到 GitHub 的 check 分支，讓真的 Windows、Mac、Linux 電腦跑完整測試"
        f"（約 8–12 分鐘，可以先做別的事；進度：{actions_url(repo)}）---")
    try:
        run("push", "-f", "origin", f"HEAD:refs/heads/{CHECK_BRANCH}", quiet=True)
    except RuntimeError as e:
        log(f"\n推到 GitHub 失敗：{e}")
        log("→ 變更已經存好了。確認網路、登入 GitHub 後再執行一次 publish.bat（會接著做雲端測試）。")
        return False
    res = wait_ci(repo, sha, log, ci=ci, sleep=sleep, clock=clock)
    if res:
        return True
    if res is None:
        log(f"\n等了 {CI_TIMEOUT // 60} 分鐘雲端測試還沒跑完，這次先不發佈（變更已經存好）。")
        log(f"→ 等一下再執行一次 publish.bat：測試跑完了會直接發佈。進度：{actions_url(repo)}")
    else:
        log(f"\n→ 沒有通過，所以沒有發佈（變更已經存好，同事那邊沒有影響）。詳細：{actions_url(repo)}")
        log("把這段訊息貼給 Claude 就可以修正；改好後再執行一次 publish.bat。")
    return False


# ---------------------------------------------------------------------------
# 收更新（開發者）：Claude 把測試過的更新推到 pending 分支 → 你按「收更新.bat」→ 自動發佈
# ---------------------------------------------------------------------------
PENDING_BRANCH = "pending"


def actions_url(repo):
    return f"https://github.com/{repo}/actions"


def pending_pr(repo, get_json=None, timeout=10):
    """pending → main 的 pull request（AI 審查意見和雲端測試結果都在那一頁）→ {number, url, title}；沒有就 None。"""
    if not repo or "/" not in repo:
        return None
    get_json = get_json or (lambda url: _api_json(url, timeout))
    owner = repo.split("/")[0]
    try:
        prs = get_json(f"https://api.github.com/repos/{repo}/pulls?head={owner}:{PENDING_BRANCH}&state=open")
    except Exception:
        return None
    if not isinstance(prs, list) or not prs:
        return None
    pr = prs[0]
    return {"number": pr.get("number"), "url": pr.get("html_url"), "title": pr.get("title", "")}


def ci_status(repo, sha, timeout=10):
    """GitHub Actions 雲端測試（真的 Windows / Mac）對這個 commit 的結果。
    回傳 (狀態, 說明)；狀態：success / running / failure / none（沒有測試紀錄）/ ratelimit（GitHub 查詢次數用完）
    / error（讀不到）。一次只問 GitHub 一次，還剩多久也從同一份資料算。"""
    try:
        raw = _api(f"https://api.github.com/repos/{repo}/commits/{sha}/check-runs?per_page=100", timeout)
        runs = json.loads(raw.decode("utf-8")).get("check_runs", [])
        if runs and all(r.get("status") == "completed" for r in runs):
            # 看起來都跑完了：再看有沒有整個 workflow 還在排隊（job 還沒建出來，check-runs 看不到）。
            # 「測試」和「AI 程式審查」是兩個 workflow：審查先跑完、測試還在排隊時，不能當成全部通過（2026-12-14）
            wf = json.loads(_api(f"https://api.github.com/repos/{repo}/actions/runs?head_sha={sha}&per_page=50",
                                 timeout).decode("utf-8"))
            runs = runs + [{"name": f"{w.get('name') or 'workflow'}（排隊中）", "status": w.get("status") or "queued"}
                           for w in wf.get("workflow_runs", []) or [] if w.get("status") != "completed"]
    except Exception as e:
        from .yeep_core import ghauth
        reset = ghauth.rate_limited(e)
        if reset:
            _RATE["reset"] = reset
            return "ratelimit", f"GitHub 每小時的查詢次數用完了，{ghauth.reset_text(reset)} 恢復"
        return "error", f"讀不到雲端測試結果（{e}）"
    return summarize_runs(runs)


# 每一台平常要跑多久（分鐘）：同一版在別的分支已經跑過時用實際的時間，沒有才用這個
TYPICAL_MINUTES = {"Windows": 5.0, "Mac": 4.0, "*": 2.5}


def _ts(s):
    """GitHub 的時間（2026-12-01T05:49:59Z）→ 秒；沒有 → None。"""
    if not s:
        return None
    try:
        from datetime import datetime
        return datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def eta_minutes(runs, waiting, now=None):
    """還在跑的那幾台，最慢的那一台大約還要幾分鐘（可能是負的 = 超過平常的時間）。"""
    now = time.time() if now is None else now
    done = {}
    for r in runs:
        if r.get("status") == "completed":
            a, b = _ts(r.get("started_at")), _ts(r.get("completed_at"))
            if a and b and b > a:
                done.setdefault(r.get("name", ""), []).append((b - a) / 60)
    rem = None
    for r in waiting:
        n = r.get("name", "")
        ds = sorted(done.get(n, []))
        typ = ds[len(ds) // 2] if ds else TYPICAL_MINUTES.get(n, TYPICAL_MINUTES["*"])
        a = _ts(r.get("started_at"))
        if r.get("status") == "in_progress" and a:
            left = typ - (now - a) / 60
        else:                                          # 還在排隊：平常的時間再多一點
            left = typ + 0.5
        rem = left if rem is None else max(rem, left)
    return 0.0 if rem is None else rem


def cloud_minutes_in(text):
    """「還剩 Windows（約 3 分鐘）」→ 3；「不到 1 分鐘」→ 1；「快好了」→ 0.25；看不出來 → None。"""
    import re as _re
    t = str(text or "")
    m = _re.search(r"約\s*(\d+(?:\.\d+)?)\s*分鐘", t)
    if m:
        return float(m.group(1))
    if "不到 1 分鐘" in t:
        return 1.0
    if "快好了" in t:
        return 0.25
    return None


def eta_text(minutes):
    if minutes <= 0.25:
        return "快好了"
    if minutes < 1:
        return "不到 1 分鐘"
    import math
    return f"約 {math.ceil(minutes)} 分鐘"


def summarize_runs(runs, now=None):
    """check-runs → (狀態, 說明)。還在跑：「還剩 Windows、Mac（約 2 分鐘）」；
    已經有一台沒通過 → 馬上回報 failure（不用等其他台跑完，反正不會發佈）。"""
    if not runs:
        return "none", "這個版本沒有雲端測試紀錄"
    names = lambda rs: "、".join(sorted({x.get("name", "?") for x in rs}))
    waiting = [x for x in runs if x.get("status") != "completed"]
    bad = [x for x in runs if x.get("status") == "completed"
           and x.get("conclusion") not in ("success", "skipped", "neutral")]
    if bad:
        return "failure", f"沒有通過：{names(bad)}" + ("（其他台還在跑，不用等了）" if waiting else "")
    if waiting:
        return "running", f"還剩 {names(waiting)}（{eta_text(eta_minutes(runs, waiting, now))}）"
    return "success", f"全部通過：{names(runs)}"


def _publish_subprocess(root, log=print, ask=None, test=True):
    """用資料夾裡的「新」程式執行 publish（收更新後程式已經換新，不能用記憶體裡的舊版）。
    輸出一行一行接過來（畫面上照樣看得到），收更新的紀錄檔（logs\\receive.log）才有完整的自我測試結果。"""
    import sys as _sys
    env = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1")
    env.pop("MAGIC_PERF_FACTOR", None)
    proc = subprocess.Popen([_sys.executable, "-m", "magic", "publish"], cwd=root, env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                            errors="replace")
    for line in proc.stdout:
        log(line.rstrip("\r\n"))
    return proc.wait() == 0


RECEIVE_RESULT = "receive_result.json"


def receive_result_path():
    from .core.settings import data_dir
    return os.path.join(str(data_dir()), RECEIVE_RESULT)


def read_receive_result():
    try:
        with open(receive_result_path(), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


# ---------------------------------------------------------------------------
# v0.54：開著的 Magic Tool（每 20 秒寫一次心跳）。收更新量流暢度前，有別的 Magic Tool 開著會比較慢，所以先請你關掉
# ---------------------------------------------------------------------------
HEARTBEAT_DIR = "running"
HEARTBEAT_FRESH = 60            # 心跳多久以內算「還開著」


def _hb_dir():
    from .core.settings import data_dir
    return os.path.join(str(data_dir()), HEARTBEAT_DIR)


def heartbeat_write():
    d = _hb_dir()
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, f"{os.getpid()}.txt"), "w", encoding="utf-8") as f:
        f.write(time.strftime("%Y-%m-%d %H:%M:%S"))


def heartbeat_clear():
    try:
        os.remove(os.path.join(_hb_dir(), f"{os.getpid()}.txt"))
    except OSError:
        pass


def others_running(now=None):
    """還開著的 Magic Tool 有幾個（心跳 60 秒內；舊的心跳檔順便刪掉）。"""
    d = _hb_dir()
    now = time.time() if now is None else now
    n = 0
    try:
        names = os.listdir(d)
    except OSError:
        return 0
    for name in names:
        if not name.endswith(".txt") or name == f"{os.getpid()}.txt":
            continue
        path = os.path.join(d, name)
        try:
            age = now - os.path.getmtime(path)
        except OSError:
            continue
        if age <= HEARTBEAT_FRESH:
            n += 1
        elif age > 24 * 3600:
            try:
                os.remove(path)
            except OSError:
                pass
    return n


def wait_others_closed(log=print, notify=None, sleep=None, clock=None, timeout=45, count=None):
    """有別的 Magic Tool 開著：響一聲、請你關掉，最多等 timeout 秒（關掉了馬上繼續；沒關也照樣測，只是報告會寫）。
    回傳最後還開著幾個。count：測試用（取代 others_running）。"""
    count = count or others_running
    sleep = sleep or time.sleep
    clock = clock or time.time
    n = count()
    if not n:
        return 0
    log(f"\n偵測到還有 {n} 個 Magic Tool 開著：量流暢度時它也會用到 CPU，結果會偏慢。")
    log(f"→ 請先把它關掉（存好正在做的東西），關掉後會自動繼續；{timeout} 秒內沒關就照樣測。")
    try:
        (notify or _notify)("請先關掉 Magic Tool", f"收更新要量流暢度，開著的 Magic Tool 會讓結果偏慢（{timeout} 秒後照樣繼續）",
                            ok=True, popup=True)
    except Exception:
        pass
    t0 = clock()
    while n and clock() - t0 < timeout:
        sleep(3)
        n = count()
    log("✓ 已經關掉了，開始測試" if not n else f"（還有 {n} 個 Magic Tool 開著，照樣測試；流暢度可能偏慢）")
    return n


def summarize_failure(lines):
    """從收更新的輸出找出「哪一項沒過」，給完成時的提醒用（找不到 → ""）。"""
    import re as _re
    for i in range(len(lines) - 1, -1, -1):
        ln = lines[i]
        m = _re.search(r"✗\s*\d+\s*/\s*\d+\s*項沒有通過：(.+)", ln)
        if m:
            extra = ""                                     # v0.59：流暢度沒過 → 接著寫最慢的是哪一頁
            for nx in lines[i + 1:i + 4]:
                t_ = nx.strip()
                if t_.startswith("→ 最慢的是") or t_.startswith("→ 背景計算") or t_.startswith("→ 蝕刻動畫"):
                    extra = "（" + t_.lstrip("→ ").strip() + "）"
                    break
            return "本機測試沒過：" + m.group(1).strip() + extra
        m = _re.search(r"上次沒過的還是沒過：([^。]+)", ln)
        if m:
            return "本機測試沒過：" + m.group(1).strip()
    for ln in reversed(lines):
        s_ = ln.strip()
        if s_.startswith("→") and ("沒有通過" in s_ or "不發佈" in s_ or "不會發佈" in s_ or "不能" in s_):
            return s_.lstrip("→ ").strip()
        if s_.startswith("✗"):
            return s_.lstrip("✗ ").strip()
    return ""


def summarize_success(lines):
    import re as _re
    for ln in reversed(lines):
        m = _re.search(r"✓\s*全部\s*(\d+)\s*項通過", ln)
        if m:
            return f"本機測試全部 {m.group(1)} 項通過"
    return ""


RECEIVE_WAIT = 15 * 60          # 收更新時雲端測試還在跑：最多等 15 分鐘（平常 5 分鐘左右）
NOTIFY_AFTER = 60               # 收更新跑超過這麼久（你可能去做別的事了）：結束時響一聲、跳提醒


def receive(log=print, ask=input, root=None, test=True, ci=ci_status, do_publish=_publish_subprocess, pr_lookup=None,
            sleep=None, clock=None, notify=None, wait=None):
    """收更新（見 _receive）。結束時把結果寫到設定資料夾的 receive_result.json，
    讓開著的 Magic Tool 知道收完了（成功 → 提示重新開啟）；跑比較久時響一聲、跳提醒叫你回來。"""
    import sys as _sys
    root = root or TOOL_ROOT
    # 兩邊收更新互相提醒（yeep-core receivemark）：資料夾雙擊收更新.bat 和 Yeep Hub（同一個 bat，多設 YEEP_RECEIVE_BY=yeephub）
    # 用 .git/yeep-receive.json 知道對方：另一邊正在收就不開始；收完記下誰收了哪一版、有沒有發佈
    from .yeep_core import receivemark as RM
    rm_prev = None
    if os.path.isdir(os.path.join(root, ".git")):
        try:
            rm_prev = RM.start(root)
        except RM.Busy as e:
            log(str(e))
            return False
        if rm_prev and rm_prev.get("state") == "done":
            log(f"（上次收更新：{RM.describe(rm_prev)}）")
    clock = clock or time.time
    t0 = clock()
    ok = False
    screen = log
    fp = [None]
    try:                                          # 整段輸出也存一份（設定資料夾的 logs\receive.log），出問題時可以整份給 Claude 看
        from .core.settings import log_dir
        lp = os.path.join(str(log_dir()), "receive.log")
        fp[0] = open(lp, "w", encoding="utf-8")
        fp[0].write(f"收更新 {time.strftime('%Y-%m-%d %H:%M:%S')}\n")
    except OSError:
        lp = None

    def to_file(*a):
        if fp[0] is None:
            return
        try:
            fp[0].write(" ".join(str(x) for x in a) + "\n")
            fp[0].flush()
        except (OSError, ValueError):
            pass

    seen = []                                     # v0.54：記下輸出，完成時的提醒直接寫「通過 / 沒過哪一項」

    def log(*a, **k):
        screen(*a, **k)
        to_file(*a)
        try:
            seen.extend(" ".join(str(x) for x in a).splitlines())
            del seen[:-400]
        except Exception:
            pass

    # 等雲端測試時的進度：命令列視窗裡同一行一直更新（不會洗版）；紀錄檔只記有變的
    tty = screen is print and getattr(_sys.stdout, "isatty", lambda: False)()
    shown = [False]

    def progress(text, changed=True):
        if text is None:                          # 等完了：換行
            if tty and shown[0]:
                _sys.stdout.write("\n")
                _sys.stdout.flush()
            shown[0] = False
            return
        if tty:
            _sys.stdout.write("\r" + text + " " * 10)
            _sys.stdout.flush()
            shown[0] = True
        elif changed:
            screen(text)
        if changed:
            to_file(text)
    state = {}
    try:
        ok = _receive(log=log, ask=ask, root=root, test=test, ci=ci, do_publish=do_publish,
                      pr_lookup=pending_pr if pr_lookup is None else pr_lookup, sleep=sleep, clock=clock,
                      notify=notify, wait=wait, progress=progress, state=state)
        shots = []
        if not ok:
            shots = fail_shots(since=t0)
            if shots:
                log("（沒過時的畫面也存起來了，紅框 = 被切掉的地方：" + "、".join(shots) + "）")
            if lp:
                log(f"（完整的紀錄存在 {lp}）")
        if lp and (state.get("applied") or not ok or state.get("tested")):
            rp = os.path.join(os.path.dirname(lp), REPORT_NAME)  # v0.60：重點另外存一份純文字（整份貼給 Claude）
            try:
                fp[0].flush()
                with open(lp, encoding="utf-8", errors="replace") as f_:
                    all_lines = f_.read().splitlines()
                with open(rp, "w", encoding="utf-8-sig") as f_:   # 有 BOM：記事本打開不會亂碼
                    f_.write(make_report(all_lines, ok, disk_version(root), full_log=lp, shots=shots))
                log(f"（重點另外存成純文字：{rp}　整份複製貼給 Claude 就好）")
                state["report"] = rp
            except (OSError, ValueError, AttributeError):
                pass
    finally:
        if os.path.isdir(os.path.join(root, ".git")):
            if state.get("version"):
                # 印出來的最後幾行也存（yeep-core 1.5.0）：在資料夾雙擊收的那次沒發佈，Yeep Hub 卡片和 AI 也看得到原因
                RM.finish(root, "published" if ok and state.get("applied") else "not_published", state["version"],
                          tail=RM.clean_tail(seen))
            else:
                RM.cancel(root, rm_prev)              # 沒有東西可收：不蓋掉上一次的紀錄
        if fp[0] is not None:
            try:
                fp[0].close()
            except OSError:
                pass
            fp[0] = None
        try:
            with open(receive_result_path(), "w", encoding="utf-8") as f:
                json.dump({"ok": bool(ok), "version": disk_version(root), "started": t0, "finished": time.time()}, f)
        except OSError:
            pass
    # 跑了比較久（等雲端測試、在你電腦上開視窗測試）：叫你回來看結果
    if state.get("applied") or state.get("waited") or clock() - t0 > NOTIFY_AFTER:
        if ok and state.get("applied"):
            good = summarize_success(seen)
            title, text = "收更新完成 ✓", f"已發佈 v{disk_version(root)}，同事會收到更新。" + (f"（{good}）" if good else "")
        elif ok:
            title, text = "收更新", "不需要收：目前沒有待發佈的更新，或已經發佈過了。"
        else:
            why = summarize_failure(seen)
            title = "收更新沒有完成"
            text = ("這次沒有發佈（同事那邊沒有影響）。" + (f"\n{why[:160]}" if why else "看命令列視窗裡 ✗ 的訊息") +
                    (f"\n把 logs 資料夾的「{REPORT_NAME}」整份貼給 Claude。" if state.get("report")
                     else "\n把命令列視窗的訊息貼給 Claude。"))
        try:
            (notify or _notify)(title, text, ok=ok, popup=True)
        except Exception:
            pass
    return ok


REPORT_NAME = "收更新報告.txt"
_REPORT_BLOCKS = ("和上一次比", "切換時間（ms）", "元件最多的", "每一欄重新顯示", "Flake 細分", "切到 ", "最近一次開軟體",
                  "最花時間的 5 項", "（蝕刻動畫第一次", "速度基準", "各頁切換中位數", "Flake 拉到前面")


def make_report(lines, ok, version="", when=None, full_log=None, shots=()):
    """v0.60：收更新的重點 → 純文字（給使用者整份貼給 Claude）。
    放：結果、沒過的項目（✗ 那一行和下面的錯誤訊息）、「→」提示、⚠ 提醒、流暢度數字和上一版比較；完整紀錄在 receive.log。"""
    when = when or time.strftime("%Y-%m-%d %H:%M:%S")
    lines = [str(x).rstrip() for x in lines]
    out = [f"Magic Tool 收更新報告　{when}",
           f"結果：{'✓ 通過' if ok else '✗ 沒有完成'}" + (f"　版本 v{version}" if version else "")]
    why = summarize_success(lines) if ok else summarize_failure(lines)
    if why:
        out.append(("重點：" if ok else "原因：") + why)
    keep = []                                     # (起點, 終點) 要抄下來的行

    def block(i, n_max, stop_blank=True):
        j = i + 1
        base = len(lines[i]) - len(lines[i].lstrip())
        while j < len(lines) and j - i <= n_max:
            t = lines[j]
            if stop_blank and not t.strip():
                break
            if t.strip() and (len(t) - len(t.lstrip())) <= base and not t.lstrip().startswith(("→", "└", "Traceback",
                                                                                                  "File", "raise")):
                if not lines[i].lstrip().startswith("✗"):
                    break
                if t.lstrip().startswith(("✓", "✗", "⚠")):
                    break
            j += 1
        keep.append((i, j))
    for i, t in enumerate(lines):
        st = t.strip()
        if st.startswith("✗"):
            block(i, 14)
        elif st.startswith(("→", "⚠", "‼")):
            keep.append((i, i + 1))
        elif any(st.startswith(k) for k in _REPORT_BLOCKS):
            block(i, 24)
    if keep:
        out.append("")
        last = -1
        for a_, b_ in sorted(keep):
            a_ = max(a_, last)
            if a_ >= b_:
                continue
            if last >= 0 and a_ > last:
                out.append("  …")
            out.extend(lines[a_:b_])
            last = b_
    if shots:
        out.append("")
        out.append("沒過時的畫面（紅框 = 被切掉的地方）：" + "、".join(shots))
    if full_log:
        out.append("")
        out.append(f"完整紀錄：{full_log}")
    return "\n".join(out) + "\n"


def fail_shots(since=0.0):
    """自我測試沒過時存的截圖（logs\\selftest_fail_*.png），since 之後的。"""
    try:
        from .core.settings import log_dir
        out = [os.path.join(str(log_dir()), n) for n in sorted(os.listdir(str(log_dir())))
               if n.startswith("selftest_fail_") and n.endswith(".png")]
    except OSError:
        return []
    return [p for p in out if os.path.getmtime(p) >= since - 1]


def _notify(title, text, ok=True, popup=True):
    from .notify import attention
    return attention(title, text, ok=ok, popup=popup)


def gate_check(root, old, new, version, log, git="git"):
    """用這台電腦上現在這一版檢查新版（yeep-core updategate；使用者 2026-12-25）。一定要在執行新版的任何東西（包括測試）之前。
    多了會連網、叫別的程式的地方才會停下來問（在背景收時跳視窗）；檢查不了也不能當作沒事。沒有跳過的方法。"""
    try:
        from .yeep_core import updategate
        return updategate.approve(root, old, new, "Magic Tool", version, log=log, git=git)[0]
    except Exception as e:  # noqa: BLE001
        log(f"✗ 檢查新版的程式跑不起來（{type(e).__name__}: {e}），先不收。把這段貼給 Claude。")
        return False


def _receive(log=print, ask=input, root=None, test=True, ci=ci_status, do_publish=_publish_subprocess, pr_lookup=None,
             sleep=None, clock=None, notify=None, wait=None, progress=None, state=None):
    """收更新：抓 GitHub 上的 pending 分支 → 確認雲端測試（Windows + Mac + Linux）全部通過 → 套用到 main →
    在你的電腦上實際開視窗測流暢度（publish 的發佈前檢查）→ 發佈。任何一步沒過就停下來，資料夾恢復原狀。
    雲端測試還在跑：每 30 秒查一次、跑完自動往下（最多等 15 分鐘）；
    沒有通過、等太久、一直沒有紀錄、讀不到，一律不發佈。"""
    root = root or TOOL_ROOT
    state = {} if state is None else state
    progress = progress or (lambda text, changed=True: log(text) if text is not None and changed else None)
    if not os.path.isdir(os.path.join(root, ".git")):
        log("這個資料夾不是用 GitHub Desktop 複製（Clone）下來的開發資料夾，沒辦法收更新。")
        log("請在 D:\\Yeep\\MagicTool（GitHub Desktop Clone 的那一份）裡執行 收更新.bat。")
        return False
    git = find_git()
    if not git:
        log("找不到 git。請安裝 GitHub Desktop（https://desktop.github.com）或 Git for Windows（https://git-scm.com）。")
        return False

    def run(*args, check=True):
        out = subprocess.run([git, *args], cwd=root, capture_output=True, text=True, encoding="utf-8",
                             errors="replace")
        if check and out.returncode != 0:
            raise RuntimeError((out.stderr or out.stdout).strip() or f"git {args[0]} 失敗")
        return out

    def ok(*args):
        return run(*args, check=False).returncode == 0

    rel = read_release(os.path.join(root, "release.json"))
    repo, branch = rel.get("repo", ""), rel.get("branch", "main")
    pend_ref = f"origin/{PENDING_BRANCH}"
    log(f"工具資料夾：{root}")
    if not net_ok(run("remote", "get-url", "origin", check=False).stdout, state.get("net")):
        log("\n現在離線（連不到 GitHub），連上網路再收。這次什麼都沒改，你的資料夾也沒動。")
        return False
    log("向 GitHub 查詢待發佈的更新…")
    out = run("fetch", "origin", branch, PENDING_BRANCH, check=False)
    if out.returncode != 0:
        if not ok("fetch", "origin", branch):
            log(f"連不上 GitHub：{(out.stderr or out.stdout).strip()}")
            return False
        run("update-ref", "-d", f"refs/remotes/{pend_ref}", check=False)     # GitHub 上已經沒有 pending
    if not ok("rev-parse", "--verify", "--quiet", pend_ref):
        log("\n目前沒有待發佈的更新。")
        return True
    pend = run("rev-parse", pend_ref).stdout.strip()
    if ok("merge-base", "--is-ancestor", pend_ref, f"origin/{branch}"):
        log(f"\n待發佈的更新已經發佈過了（GitHub 上是 v{rel.get('version')}），不需要再收。")
        return True
    try:                                                          # 收更新的紀錄要寫是哪一版（receivemark）
        state["version"] = json.loads(run("show", f"{pend_ref}:release.json").stdout).get("version") or "?"
    except Exception:
        state["version"] = "?"

    # ---- 你這台的資料夾要是乾淨的（沒有還沒發佈的修改），才不會把兩邊的東西混在一起 ----
    dirty = [l for l in run("status", "--porcelain").stdout.splitlines() if l.strip()]
    if dirty:
        log("\n你的資料夾有還沒發佈的修改，為了不混在一起，這次先不收更新：")
        for l in dirty[:15]:
            log(f"  {l}")
        log("→ 要保留：先執行 publish.bat 發佈；不要了：在 GitHub Desktop 對檔案按右鍵 → Discard changes。然後再按一次 收更新。")
        return False
    if run("rev-parse", "--abbrev-ref", "HEAD").stdout.strip() != branch:
        run("checkout", branch)
        log(f"已切換到 {branch} 分支")
    if not ok("merge-base", "--is-ancestor", "HEAD", pend_ref) and ok("merge-base", "--is-ancestor", "HEAD",
                                                                     f"origin/{branch}"):
        run("merge", "--ff-only", f"origin/{branch}")          # 本機落後 GitHub：先跟上
    if not ok("merge-base", "--is-ancestor", "HEAD", pend_ref) and _only_old_pending(run, branch):
        # 上次收更新沒有發佈、視窗又被關掉：資料夾停在舊的待發佈版本（只有 Claude 的 commit，沒有你自己的修改）
        run("reset", "--hard", f"origin/{branch}")
        log(f"你的資料夾停在上次沒有發佈的舊更新，已先回到 GitHub 上的 {branch}（你自己的修改不受影響：本來就沒有）")
    if not ok("merge-base", "--is-ancestor", "HEAD", pend_ref):
        log("\n待發佈的更新是接在比較舊的版本上（之後你自己又發佈或修改過），不能直接套用。")
        log("→ 跟 Claude 說：「pending 要重新接在最新的 main 上」。你的資料夾沒有改變。")
        return False

    # ---- 雲端測試（真的 Windows + Mac）要先通過；還在跑就等（每 30 秒查一次，最多 15 分鐘）----
    cstate, msg = ci(repo, pend)
    log(f"雲端測試（Windows + Mac + Linux）：{msg}")
    lm = (0.5 if already_tested(pend) else local_test_minutes()) if test else 0.5   # v0.62：整個收更新還要多久
    cm = cloud_minutes_in(msg) if cstate == "running" else (0.0 if cstate == "success" else None)
    if lm is not None and cm is not None:
        log(f"預計整個收更新還要{eta_text(cm + lm)}" + (f"（雲端還要{eta_text(cm)}，你電腦上的測試約 {lm:.0f} 分鐘）"
                                                    if cm else f"（你電腦上的測試約 {lm:.0f} 分鐘）"))
    if lm is not None:
        base_progress = progress

        def progress(text, changed=True):
            m_ = cloud_minutes_in(text) if text else None
            if m_ is not None:
                text = f"{text}　整個收更新還要{eta_text(m_ + lm)}"
            return base_progress(text, changed)
    pr = pr_lookup(repo) if pr_lookup else None
    if pr and pr.get("url"):
        log(f"AI 審查意見和測試結果：{pr['url']}")
    limit = RECEIVE_WAIT if wait is None else wait
    if cstate in ("running", "none", "error", "ratelimit"):
        state["waited"] = True

        def moved():
            """等的時候 Claude 又推了新的一版到 pending：改等新的那一版（新的也要接在你的資料夾後面）。"""
            out = run("ls-remote", "origin", f"refs/heads/{PENDING_BRANCH}", check=False)
            sha = (out.stdout.split() or [""])[0] if out.returncode == 0 else ""
            if not sha or sha == pend_now[0]:
                return None
            if not ok("fetch", "origin", PENDING_BRANCH) or not ok("merge-base", "--is-ancestor", "HEAD", pend_ref):
                return None
            pend_now[0] = run("rev-parse", pend_ref).stdout.strip()
            return pend_now[0]
        pend_now = [pend]
        cstate, msg, pend = wait_cloud(repo, pend, log=log, ci=ci, sleep=sleep, clock=clock, progress=progress,
                                       timeout=limit, first=(cstate, msg), moved=moved)
        if cstate != "timeout":
            log(f"雲端測試：{msg}")
        if cstate == "success":
            try:                                                  # 等完了：響一聲、把視窗叫回前面（不跳提醒，馬上要開視窗測試）
                (notify or _notify)("雲端測試通過", "接著在你的電腦上開視窗測試" +
                                    (f"（約 {lm:.0f} 分鐘）" if lm else ""), ok=True, popup=False)
            except Exception:
                pass
        elif cstate == "timeout":
            log(f"\n→ 等了 {limit // 60} 分鐘雲端測試還沒跑完（{msg}），這次先不發佈（資料夾沒有改變）。"
                f"等一下再按一次 收更新。進度：{actions_url(repo)}")
            return False
    if cstate == "failure":
        log(f"→ 沒有通過，所以不會發佈。詳細：{actions_url(repo)}（把這段訊息貼給 Claude 就可以修正）")
        return False
    if cstate == "none":
        log(f"→ 這一版一直沒有雲端測試紀錄（GitHub 可能還在排隊），所以不會發佈。等幾分鐘再按一次 收更新。"
            f"進度：{actions_url(repo)}")
        return False
    if cstate == "ratelimit":
        log(f"→ {msg}。這次先不發佈（資料夾沒有改變），那時候以後再按一次 收更新。")
        return False
    if cstate != "success":
        log("→ 讀不到雲端測試結果，沒辦法確認 Windows 和 Mac 都通過，所以這次不發佈（資料夾沒有改變）。"
            "確認網路後再按一次 收更新。")
        return False

    try:
        new = json.loads(run("show", f"{pend}:release.json").stdout)
    except Exception:
        new = {}
    if new.get("version"):
        state["version"] = new["version"]                         # 等的時候換成更新的一版也記對
    log(f"\n待發佈：v{new.get('version', '?')}（目前 v{rel.get('version', '?')}）")
    for n in new.get("notes", [])[:12]:
        log(f"  · {n}")

    old = run("rev-parse", "HEAD").stdout.strip()
    if not gate_check(root, old, pend, new.get("version", "?"), log, git):
        return False
    if test:                                                      # v0.54：量流暢度前，請你先關掉開著的 Magic Tool
        state["others_open"] = wait_others_closed(log=log, notify=notify, sleep=sleep, clock=clock)
    run("merge", "--ff-only", pend)
    state["applied"] = True
    log("\n已套用到你的資料夾。接下來在你的電腦上實際開視窗測試，通過才會發佈給同事：\n")
    # v0.95：走到這裡雲端一定是全部通過（上面 cstate != "success" 都 return 了）→ 這台電腦預設跑輕量的
    light = bool(test) and cstate == "success" and receive_light()
    state["light"] = light
    old_light = os.environ.get(LIGHT_ENV)
    if light:
        os.environ[LIGHT_ENV] = "1"
    else:
        os.environ.pop(LIGHT_ENV, None)
        if test:
            log("（這次在這台電腦整套跑：收更新.bat full）")
    try:
        done = do_publish(root, log=log, ask=ask, test=test)
    finally:
        if old_light is None:
            os.environ.pop(LIGHT_ENV, None)
        else:
            os.environ[LIGHT_ENV] = old_light
    if done:
        return True
    run("fetch", "origin", branch, check=False)
    if ok("merge-base", "--is-ancestor", pend, f"origin/{branch}"):
        return True                                               # 其實已經上傳了
    if run("rev-parse", "HEAD").stdout.strip() == pend:
        run("reset", "--hard", old)                              # 沒有發佈：恢復成收更新之前的樣子
        log("\n這次沒有發佈，資料夾已經恢復成收更新之前的版本（同事那邊完全沒有影響）。")
        log("把上面 ✗ 的訊息貼給 Claude 修正後，再按一次 收更新。")
    return False


def _only_old_pending(run, branch):
    """本機比 GitHub 的 main 多出來的 commit 是不是都是 Claude 做的（= 以前收過、但沒有發佈的待發佈更新）。"""
    out = run("log", "--format=%ae", f"origin/{branch}..HEAD", check=False)
    if out.returncode != 0:
        return False
    emails = [l.strip() for l in out.stdout.splitlines() if l.strip()]
    return bool(emails) and all(e == "noreply@anthropic.com" for e in emails)


def _api_json(url, timeout=10):
    return json.loads(_api(url, timeout).decode("utf-8"))


def pending_info(repo=None, branch=None, timeout=10, get_json=None, ci=None):
    """GitHub 上的 pending 是否比 main 新（有 Claude 準備好、還沒發佈的更新）。只用 GitHub 網頁 API，不需要 git。
    回傳 None（沒有待發佈）或 {ahead, sha, version, notes, ci: (狀態, 說明)}。"""
    rel = read_release()
    repo = repo or rel.get("repo", "")
    branch = branch or rel.get("branch", "main")
    if not repo:
        return None
    get_json = get_json or (lambda url: _api_json(url, timeout))
    try:
        cmp = get_json(f"https://api.github.com/repos/{repo}/compare/{branch}...{PENDING_BRANCH}")
    except urllib.error.HTTPError as e:
        if e.code == 404:                               # 沒有 pending 分支
            return None
        raise
    ahead = int(cmp.get("ahead_by", 0) or 0)
    if ahead <= 0 or cmp.get("status") not in ("ahead", "diverged"):
        return None
    commits = cmp.get("commits") or []
    sha = commits[-1]["sha"] if commits else None
    info = {"ahead": ahead, "sha": sha, "version": None, "notes": [], "diverged": cmp.get("status") == "diverged"}
    try:
        newrel = get_json(f"https://raw.githubusercontent.com/{repo}/{sha or PENDING_BRANCH}/release.json")
        info["version"], info["notes"] = newrel.get("version"), list(newrel.get("notes", []))
    except Exception:
        pass
    info["ci"] = (ci or ci_status)(repo, sha) if sha else ("none", "")
    info["pr"] = pending_pr(repo, get_json=get_json)
    return info


def net_ok(origin_url, probe=None):
    """收更新開始前先看網路：origin 在 GitHub 上才需要（測試用的本機 repo 不用）；沒網路就直接停，不用跑到一半才失敗。"""
    if "github.com" not in (origin_url or ""):
        return True
    from .yeep_core import netstate as NS
    return bool((probe or NS.probe)(timeout=6))


def receive_launcher(root=None):
    """收更新的啟動檔（Windows：收更新.bat；Mac / Linux：收更新.command）。"""
    root = root or TOOL_ROOT
    return os.path.join(root, "收更新.bat" if os.name == "nt" else "收更新.command")


def launch_receive(root=None):
    """在新的命令列視窗執行收更新（它會問問題、開視窗測試，所以要看得到）。回傳 True / 錯誤訊息。"""
    import sys as _sys
    path = receive_launcher(root)
    if not os.path.exists(path):
        return f"找不到 {os.path.basename(path)}"
    try:
        if os.name == "nt":
            os.startfile(path)                                    # 開新的命令列視窗
        elif _sys.platform == "darwin":
            subprocess.Popen(["open", "-a", "Terminal", path])
        else:
            for term in (["x-terminal-emulator", "-e"], ["gnome-terminal", "--"], ["xterm", "-e"]):
                if shutil.which(term[0]):
                    subprocess.Popen([*term, "bash", path])
                    break
            else:
                return "找不到終端機程式，請在終端機執行：bash 收更新.command"
        return True
    except Exception as e:
        return str(e)


# ---------------------------------------------------------------------------
# v0.39：試用 pending（不改你的資料夾、不會發佈）
# ---------------------------------------------------------------------------
def trial_dir():
    from .core.settings import data_dir
    return os.path.join(str(data_dir()), "try_pending")


def try_pending(log=print, root=None, launch=True, run_app=None):
    """把 GitHub 上 pending（Claude 準備好、還沒發佈的那一版）放到另一個資料夾打開來試：
    你的工具資料夾、main、同事都不受影響；設定複製一份給試用版用（試用版改的設定不會寫回來）。
    → 試用資料夾的路徑，或 None（沒辦法試）。"""
    import sys as _sys
    root = root or TOOL_ROOT
    if not os.path.isdir(os.path.join(root, ".git")):
        log("這個資料夾不是用 GitHub Desktop 複製（Clone）下來的開發資料夾，沒辦法試用 pending。")
        return None
    git = find_git()
    if not git:
        log("找不到 git。請安裝 GitHub Desktop（https://desktop.github.com）或 Git for Windows（https://git-scm.com）。")
        return None

    def run(*args, cwd=None, check=True):
        out = subprocess.run([git, *args], cwd=cwd or root, capture_output=True, text=True, encoding="utf-8",
                             errors="replace")
        if check and out.returncode != 0:
            raise RuntimeError((out.stderr or out.stdout).strip() or f"git {args[0]} 失敗")
        return out
    log("向 GitHub 抓待發佈的版本（pending）…")
    if run("fetch", "origin", PENDING_BRANCH, check=False).returncode != 0:
        log("GitHub 上沒有待發佈的版本，或連不上 GitHub。")
        return None
    dest = trial_dir()
    ref = f"origin/{PENDING_BRANCH}"
    try:
        tver = json.loads(run("show", f"{ref}:release.json").stdout).get("version", "?")
    except Exception:
        tver = "?"
    if not gate_check(root, "HEAD", ref, tver, log, git):          # 試用也是在這台電腦上跑新版：一樣先看過
        return None
    if os.path.isdir(os.path.join(dest, "magic")) and os.path.exists(os.path.join(dest, ".git")):
        run("checkout", "--detach", "--force", ref, cwd=dest)
    else:
        if os.path.exists(dest):
            shutil.rmtree(dest, ignore_errors=True)
        run("worktree", "prune", check=False)
        run("worktree", "add", "--detach", "--force", dest, ref)
    rel = read_release(os.path.join(dest, "release.json"))
    log(f"試用版：v{rel.get('version', '?')}（{dest}）")
    for n in rel.get("notes", [])[:12]:
        log(f"  · {n}")
    from .core.settings import data_dir
    tdata = os.path.join(dest, "_trial_data")
    os.makedirs(tdata, exist_ok=True)
    src = str(data_dir())
    for name in os.listdir(src):                   # 設定（.json / .toml）複製一份；暫存、紀錄不複製
        p = os.path.join(src, name)
        if os.path.isfile(p) and name.lower().endswith((".json", ".toml")):
            try:
                shutil.copy2(p, os.path.join(tdata, name))
            except OSError:
                pass
    if launch:
        env = dict(os.environ, MAGIC_DATA=tdata, MAGIC_TRIAL="1")
        exe = _sys.executable
        if os.name == "nt":
            w = os.path.join(os.path.dirname(exe), "pythonw.exe")
            exe = w if os.path.exists(w) else exe
        (run_app or (lambda: subprocess.Popen([exe, "-m", "magic", "app"], cwd=dest, env=env)))()
        log("\n已經打開試用版（視窗標題有「試用」）。試完直接關掉就好；確認沒問題再雙擊 收更新.bat 發佈。")
    return dest
