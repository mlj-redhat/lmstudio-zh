"""LM Studio 系统集成辅助：安装目录查找、进程管理、设置项与桌面快捷方式"""
import ctypes
import json
import os
import re
import subprocess
import time
import winreg
from ctypes import wintypes
from pathlib import Path

APP_NAME = "LMStudioZh"
CREATE_NO_WINDOW = 0x08000000
DETACHED_PROCESS = 0x00000008
TH32CS_SNAPPROCESS = 0x00000002


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
        ("th32DefaultHeapID", ctypes.POINTER(ctypes.c_ulong)), ("th32ModuleID", wintypes.DWORD),
        ("cntThreads", wintypes.DWORD), ("th32ParentProcessID", wintypes.DWORD),
        ("pcPriClassBase", wintypes.LONG), ("dwFlags", wintypes.DWORD),
        ("szExeFile", ctypes.c_wchar * 260),
    ]


def config_dir():
    p = Path(os.environ.get("APPDATA", str(Path.home()))) / APP_NAME
    p.mkdir(parents=True, exist_ok=True)
    return p


def load_config():
    cfg_file = config_dir() / "config.json"
    if cfg_file.exists():
        try:
            return json.loads(cfg_file.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}


def save_config(cfg):
    (config_dir() / "config.json").write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")


def _valid_lmstudio_dir(d):
    if not d:
        return None
    p = Path(d)
    if p.is_file() and p.name.lower() == "lm studio.exe":
        p = p.parent
    if (p / "LM Studio.exe").is_file() and (p / "resources" / "app" / ".webpack" / "renderer").is_dir():
        return p
    return None


def _resolve_lnk(lnk_path):
    try:
        ps = f"(New-Object -ComObject WScript.Shell).CreateShortcut('{str(lnk_path).replace(chr(39), chr(39)*2)}').TargetPath"
        r = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, timeout=10, creationflags=CREATE_NO_WINDOW)
        return (r.stdout or "").strip()
    except Exception:
        return ""


def find_lmstudio_dir(manual_path=None):
    # 1. 手动指定
    p = _valid_lmstudio_dir(manual_path)
    if p:
        return p
    # 2. 配置文件
    p = _valid_lmstudio_dir(load_config().get("lmstudio_dir"))
    if p:
        return p
    # 3. 注册表卸载项
    for root, sub in [
        (winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_LOCAL_MACHINE, r"Software\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_LOCAL_MACHINE, r"Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
    ]:
        try:
            with winreg.OpenKey(root, sub) as key:
                for i in range(winreg.QueryInfoKey(key)[0]):
                    try:
                        with winreg.OpenKey(key, winreg.EnumKey(key, i)) as sk:
                            vals = {}
                            for vi in range(winreg.QueryInfoKey(sk)[1]):
                                k, v, _ = winreg.EnumValue(sk, vi)
                                if k in ("DisplayName", "InstallLocation", "DisplayIcon"):
                                    vals[k] = str(v)
                            if "lm studio" in vals.get("DisplayName", "").lower():
                                for f in ("InstallLocation", "DisplayIcon"):
                                    vdir = vals.get(f, "").strip('"').split(",")[0]
                                    res = _valid_lmstudio_dir(vdir)
                                    if res:
                                        return res
                    except OSError:
                        continue
        except OSError:
            continue
    # 4. 开始菜单快捷方式
    for lnk in [
        Path(os.environ.get("PROGRAMDATA", r"C:\ProgramData")) / r"Microsoft\Windows\Start Menu\Programs\LM Studio.lnk",
        Path(os.environ.get("APPDATA", "")) / r"Microsoft\Windows\Start Menu\Programs\LM Studio.lnk",
    ]:
        if lnk.is_file():
            res = _valid_lmstudio_dir(_resolve_lnk(lnk))
            if res:
                return res
    # 5. 常见目录
    local = os.environ.get("LOCALAPPDATA", "")
    for cand in [
        r"D:\LM Studio", r"E:\LM Studio", r"C:\Program Files\LM Studio",
        r"C:\LM Studio", os.path.join(local, "Programs", "LM Studio"),
    ]:
        res = _valid_lmstudio_dir(cand)
        if res:
            return res
    return None


def lmstudio_settings_path():
    return Path.home() / ".lmstudio" / "settings.json"


def ensure_zh_language():
    """把 LM Studio 用户配置 language 设为 zh_CN（先关闭客户端再调用，避免退出时被覆盖）"""
    p = lmstudio_settings_path()
    data = {}
    if p.is_file():
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            data = {}
    old = data.get("language")
    if data.get("language") != "zh_CN":
        data["language"] = "zh_CN"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return old


def enum_process_pids(exe_name):
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    kernel32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
    kernel32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
    snap = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    pids = []
    if snap and snap != ctypes.c_void_p(-1).value:
        try:
            pe = PROCESSENTRY32W()
            pe.dwSize = ctypes.sizeof(PROCESSENTRY32W)
            ok = kernel32.Process32FirstW(snap, ctypes.byref(pe))
            while ok:
                if pe.szExeFile.lower() == exe_name.lower():
                    pids.append(pe.th32ProcessID)
                ok = kernel32.Process32NextW(snap, ctypes.byref(pe))
        finally:
            kernel32.CloseHandle(snap)
    return pids


def is_lmstudio_running():
    return len(enum_process_pids("LM Studio.exe")) > 0


def stop_lmstudio_processes(timeout_sec=12):
    """温和关闭窗口，未退出则强制结束所有 LM Studio.exe 进程"""
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    pids = enum_process_pids("LM Studio.exe")
    if not pids:
        return True
    targets = set(pids)
    EnumWindowsProc = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)

    def cb(hwnd, lparam):
        pid = wintypes.DWORD(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value in targets and user32.IsWindowVisible(hwnd):
            user32.PostMessageW(hwnd, 0x0010, 0, 0)  # WM_CLOSE
        return True

    user32.EnumWindows(EnumWindowsProc(cb), 0)
    deadline = time.time() + 4
    while time.time() < deadline:
        if not enum_process_pids("LM Studio.exe"):
            return True
        time.sleep(0.3)

    for _ in range(3):
        cur = enum_process_pids("LM Studio.exe")
        if not cur:
            return True
        for pid in cur:
            h = kernel32.OpenProcess(0x0001, False, pid)
            if h:
                kernel32.TerminateProcess(h, 0)
                kernel32.CloseHandle(h)
        time.sleep(0.6)
    subprocess.run(["taskkill", "/F", "/IM", "LM Studio.exe", "/T"], capture_output=True, creationflags=CREATE_NO_WINDOW)
    time.sleep(0.5)
    return len(enum_process_pids("LM Studio.exe")) == 0


def launch_lmstudio(lm_dir, extra_args=None):
    exe = Path(lm_dir) / "LM Studio.exe"
    subprocess.Popen(
        [str(exe)] + list(extra_args or []),
        cwd=str(lm_dir),
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        creationflags=DETACHED_PROCESS,
    )


class _GUID(ctypes.Structure):
    _fields_ = [("Data1", ctypes.c_uint32), ("Data2", ctypes.c_uint16), ("Data3", ctypes.c_uint16), ("Data4", ctypes.c_ubyte * 8)]

    def __init__(self, d1, d2, d3, d4bytes):
        super().__init__()
        self.Data1 = d1
        self.Data2 = d2
        self.Data3 = d3
        self.Data4 = (ctypes.c_ubyte * 8)(*d4bytes)


def _com_call_w(obj_ptr, index, argtypes, *values):
    vtable_ptr = ctypes.cast(ctypes.c_void_p.from_address(obj_ptr).value, ctypes.POINTER(ctypes.c_void_p))
    FUNC = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *argtypes)
    return FUNC(vtable_ptr[index])(obj_ptr, *values)


def _com_release(obj_ptr):
    vtable_ptr = ctypes.cast(ctypes.c_void_p.from_address(obj_ptr).value, ctypes.POINTER(ctypes.c_void_p))
    ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(vtable_ptr[2])(obj_ptr)


def _preferred_pythonw():
    import sys
    exe = Path(sys.executable)
    w = exe.with_name("pythonw.exe")
    return str(w if w.is_file() else exe)


def write_lnk_com(lnk_path, target, args, workdir, icon, desc):
    ole32 = ctypes.windll.ole32
    ole32.CoInitialize(None)
    try:
        clsid = _GUID(0x00021401, 0x0000, 0x0000, (0xC0, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x46))
        iid_ishelllink = _GUID(0x000214F9, 0x0000, 0x0000, (0xC0, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x46))
        iid_ipersist = _GUID(0x0000010B, 0x0000, 0x0000, (0xC0, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x46))
        p_sl = ctypes.c_void_p(0)
        ole32.CoCreateInstance(ctypes.byref(clsid), None, 1, ctypes.byref(iid_ishelllink), ctypes.byref(p_sl))
        if not p_sl:
            raise RuntimeError("CoCreateInstance ShellLink 失败")
        try:
            for hr, label in [
                (_com_call_w(p_sl.value, 20, [ctypes.c_wchar_p], os.path.normpath(str(target))), "SetPath"),
                (_com_call_w(p_sl.value, 11, [ctypes.c_wchar_p], str(args)), "SetArguments"),
                (_com_call_w(p_sl.value, 9, [ctypes.c_wchar_p], os.path.normpath(str(workdir))), "SetWorkingDirectory"),
                (_com_call_w(p_sl.value, 7, [ctypes.c_wchar_p], desc), "SetDescription"),
                (_com_call_w(p_sl.value, 17, [ctypes.c_wchar_p, ctypes.c_int], os.path.normpath(str(icon)) if icon else "", 0), "SetIconLocation"),
            ]:
                if hr != 0:
                    raise RuntimeError(f"{label} 失败: HRESULT={hex(hr & 0xFFFFFFFF)}")
            p_pf = ctypes.c_void_p(0)
            hr = _com_call_w(p_sl.value, 0, [ctypes.POINTER(_GUID), ctypes.POINTER(ctypes.c_void_p)], ctypes.byref(iid_ipersist), ctypes.byref(p_pf))
            if hr != 0 or not p_pf:
                raise RuntimeError("QueryInterface IPersistFile 失败")
            try:
                hr = _com_call_w(p_pf.value, 6, [ctypes.c_wchar_p, wintypes.BOOL], str(lnk_path), True)
                if hr != 0:
                    raise RuntimeError("IPersistFile.Save 失败")
            finally:
                _com_release(p_pf.value)
        finally:
            _com_release(p_sl.value)
    finally:
        ole32.CoUninitialize()


def create_desktop_shortcut(lm_dir):
    """桌面“LM Studio（中文）”快捷方式：自动确保汉化补丁生效后启动 LM Studio"""
    desktop = Path(os.environ.get("USERPROFILE", str(Path.home()))) / "Desktop"
    od_desktop = Path(os.environ.get("USERPROFILE", "")) / "OneDrive" / "Desktop"
    if od_desktop.exists() and not desktop.exists():
        desktop = od_desktop
    lnk = desktop / "LM Studio（中文）.lnk"
    script = Path(__file__).resolve().parent / "app_main.py"
    icon = Path(__file__).resolve().parent / "app.ico"
    write_lnk_com(
        str(lnk), _preferred_pythonw(), f'"{script}" --launch', str(script.parent),
        str(icon) if icon.is_file() else str(Path(lm_dir) / "LM Studio.exe"),
        "启动中文界面 LM Studio（如客户端更新覆盖了汉化会自动重新打补丁）",
    )
    return lnk
