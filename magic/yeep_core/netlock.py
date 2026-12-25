"""防火牆鎖：讓一個不需要連網的軟體真的連不出去（yeep-core 1.15.0；使用者 2026-12-25；Windows）。

為什麼：軟體自己說「我不連網」不算數，之後的更新可以改。防火牆規則放在 Windows 裡，要系統管理員才能改，
一般權限跑的軟體和更新都拿不掉。

做法：規則是照「哪一個 exe」擋的，而好幾個軟體共用同一個 python.exe，直接擋會連累別的軟體。所以給它一份自己的 Python
（python.org 官方的嵌入式版本，放在軟體自己的資料位置，不是程式資料夾：更新、搬程式資料夾都不受影響），只擋那一份。
那一份只留 pythonw.exe，沒有第二個 exe 可以繞。這台電腦自己連自己（127.0.0.1）不受影響，所以本機的視窗、`tailscale serve` 照常。

  exe_path(home)                那一份的 pythonw.exe
  handover(script, argv, home)  軟體一打開先叫這個：有鎖好的那一份、而自己不是它 → 用它重開，回傳 True（自己結束就好）
  status(home)                  "on" 鎖著／"off" 沒設定／"broken" 有專用的 Python 但規則不見了或防火牆關著／"" 不是 Windows
  install(data, home)           把嵌入式 Python 的 zip 解開（先放旁邊、好了才換上去）
  add(app, home) / remove(app)  加、拿掉規則：跳一次 Windows 的「是否允許」，按的是使用者自己；提高權限的只有 Windows 的 netsh
  probe(home, ip, port)         真的用那一份連一次外面：True 連得出去、False 被擋、None 看不出來

擋不住的（要老實跟使用者說）：軟體叫別的程式（例如瀏覽器）去傳；查網址的 DNS 由 Windows 代查，不會被擋（極小量的資料可以藏在裡面）；
用系統管理員身分跑的程式。這幾種交給 updategate（舊版檢查新版）看。別家的防火牆軟體接管時，Windows 的規則可能沒有作用，所以設定完一定要 probe。
只適合完全不用連網的軟體；要抓資料、檢查更新的不要用（改用 updategate 看有沒有多出網站）。
- 依賴：只用標準函式庫（ctypes、io、os、shutil、subprocess、sys、zipfile；winreg 只讀）。不連網：下載由軟體自己的工具做，要比對 SHA-256。
"""
from __future__ import annotations

import io
import os
import shutil
import subprocess
import sys
import zipfile

IS_WIN = sys.platform.startswith("win")
RULES = r"SYSTEM\CurrentControlSet\Services\SharedAccess\Parameters\FirewallPolicy"
FOLDER = "python-locked"
PROBE = ("import socket,sys\n"
         "try:\n s=socket.create_connection((sys.argv[1],int(sys.argv[2])),8)\n s.close()\n sys.exit(0)\n"
         "except OSError as e:\n sys.exit(13 if getattr(e,'winerror',0)==10013 else 11)\n")


def exe_path(home):
    return os.path.join(home, FOLDER, "pythonw.exe")


def rule_name(app):
    return f"Yeep lock - {app}"


def _norm(path):
    return os.path.normcase(os.path.realpath(os.path.expandvars(path)))      # realpath：C:\\Users\\LONGNA~1 和長的寫法要算同一個


def parse_rule(text):
    """登錄檔裡的一條規則 "v2.32|Action=Block|Active=TRUE|Dir=Out|App=…|" → dict。"""
    return dict(x.split("=", 1) for x in str(text).split("|") if "=" in x)


def blocks(rule, exe):
    """這條規則是不是把 exe 往外的連線整個擋掉（有限定網址、埠、協定、網路類型的都不算）。"""
    narrow = {"Protocol", "LPort", "RPort", "RA4", "RA6", "LA4", "LA6", "Profile", "IF", "IFType", "Svc", "LUAuth", "AppPkgId"}
    return (rule.get("Action") == "Block" and rule.get("Active", "").upper() == "TRUE" and rule.get("Dir") == "Out"
            and bool(rule.get("App")) and _norm(rule["App"]) == _norm(exe) and not narrow & set(rule))


def _registry():
    """→ (規則的字串清單, 防火牆有開嗎)。讀不到丟 OSError。"""
    import winreg
    rules, on = [], True
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, RULES + r"\FirewallRules") as k:
        for i in range(winreg.QueryInfoKey(k)[1]):
            rules.append(str(winreg.EnumValue(k, i)[1]))
    for profile in ("StandardProfile", "PublicProfile"):
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, RULES + "\\" + profile) as k:
                on = on and bool(winreg.QueryValueEx(k, "EnableFirewall")[0])
        except OSError:
            pass
    return rules, on


def status(home, windows=IS_WIN, registry=_registry):
    if not windows:
        return ""
    exe = exe_path(home)
    if not os.path.isfile(exe):
        return "off"
    try:
        rules, on = registry()
    except OSError:
        return "broken"
    return "on" if on and any(blocks(parse_rule(r), exe) for r in rules) else "broken"


def handover(script, argv, home, windows=IS_WIN, me=None, popen=subprocess.Popen):
    """有專用的那一份、而現在不是用它跑 → 用它重開 script，回傳 True。開不起來回傳 False（照舊用現在這個跑，畫面會說沒有鎖住）。"""
    exe = exe_path(home)
    if not windows or not os.path.isfile(exe) or _norm(me or sys.executable) == _norm(exe):
        return False
    try:
        popen([exe, os.path.abspath(script)] + list(argv), cwd=os.path.dirname(os.path.abspath(script)), stdin=subprocess.DEVNULL, creationflags=0x08000000)
        return True
    except OSError:
        return False


def install(data, home):
    """data：嵌入式 Python 的 zip（bytes，呼叫的人已經比對過 SHA-256）。→ pythonw.exe 的位置。"""
    dest, tmp = os.path.join(home, FOLDER), os.path.join(home, FOLDER + ".new")
    shutil.rmtree(tmp, ignore_errors=True)
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        z.extractall(tmp)
    if not os.path.isfile(os.path.join(tmp, "pythonw.exe")):
        shutil.rmtree(tmp, ignore_errors=True)
        raise ValueError("這不是嵌入式的 Python")
    extra = os.path.join(tmp, "python.exe")
    if os.path.isfile(extra):                       # 只留一個 exe：規則只擋得到寫在上面的那一個
        os.remove(extra)
    if os.path.isdir(dest):
        shutil.rmtree(dest)
    os.replace(tmp, dest)
    return exe_path(home)


def add_args(app, exe):
    return f'advfirewall firewall add rule name="{rule_name(app)}" dir=out action=block program="{exe}" enable=yes profile=any'


def remove_args(app):
    return f'advfirewall firewall delete rule name="{rule_name(app)}"'


def _netsh():
    return os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "netsh.exe")


def as_admin(args, wait_ms=5 * 60 * 1000):
    """用系統管理員跑 netsh（Windows 會跳出「是否允許」，按的是使用者）。→ True 做好了、False 失敗、None 使用者按了「否」。"""
    import ctypes
    from ctypes import wintypes

    class Info(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("fMask", ctypes.c_ulong), ("hwnd", wintypes.HWND), ("lpVerb", wintypes.LPCWSTR), ("lpFile", wintypes.LPCWSTR),
                    ("lpParameters", wintypes.LPCWSTR), ("lpDirectory", wintypes.LPCWSTR), ("nShow", ctypes.c_int), ("hInstApp", wintypes.HINSTANCE),
                    ("lpIDList", ctypes.c_void_p), ("lpClass", wintypes.LPCWSTR), ("hkeyClass", wintypes.HKEY), ("dwHotKey", wintypes.DWORD),
                    ("hIcon", wintypes.HANDLE), ("hProcess", wintypes.HANDLE)]
    shell, kernel = ctypes.WinDLL("shell32", use_last_error=True), ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    info = Info(cbSize=ctypes.sizeof(Info), fMask=0x40, lpVerb="runas", lpFile=_netsh(), lpParameters=args, nShow=0)      # SEE_MASK_NOCLOSEPROCESS
    if not shell.ShellExecuteExW(ctypes.byref(info)):
        return None if ctypes.get_last_error() == 1223 else False                                                       # ERROR_CANCELLED
    try:
        code = wintypes.DWORD(1)
        kernel.WaitForSingleObject(info.hProcess, wait_ms)
        kernel.GetExitCodeProcess(info.hProcess, ctypes.byref(code))
        return code.value == 0
    finally:
        kernel.CloseHandle(info.hProcess)


def add(app, home, run=as_admin):
    return run(add_args(app, os.path.realpath(exe_path(home))))               # 規則只認長的路徑，寫 8.3 短檔名會沒有作用


def remove(app, run=as_admin):
    """只拿掉規則；專用的 Python 留著（捷徑、登入時啟動可能指到它）。"""
    return run(remove_args(app))


def probe(home, ip, port=443, run=subprocess.run):
    """用鎖住的那一份真的連一次 ip:port，連上就關、不送任何東西。"""
    try:
        code = run([exe_path(home), "-c", PROBE, ip, str(port)], timeout=30, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode
    except (OSError, subprocess.SubprocessError):
        return None
    return {0: True, 13: False}.get(code)
