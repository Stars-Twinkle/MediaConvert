"""Windows 托盘图标与原生 Toast 通知，仅依赖系统自带组件。

托盘使用 Shell_NotifyIcon + 隐藏窗口消息循环，通知使用 Windows.UI.Notifications
（通过 PowerShell 的 WinRT 投影发送），因此不需要任何第三方包。
"""

from __future__ import annotations

import base64
import ctypes
import os
import subprocess
import sys
import threading
from ctypes import wintypes

APP_AUMID = "MediaConvert"
APP_DISPLAY_NAME = "MediaConvert"
APP_PROTOCOL = "mediaconvert"

# ---- Win32 常量 ----------------------------------------------------------
WM_APP = 0x8000
WM_TRAY = WM_APP + 1
WM_CLOSE = 0x0010
WM_DESTROY = 0x0002
WM_COMMAND = 0x0111
WM_LBUTTONUP = 0x0202
WM_RBUTTONUP = 0x0205
WM_CONTEXTMENU = 0x007B

NIM_ADD, NIM_DELETE = 0, 2
NIF_MESSAGE, NIF_ICON, NIF_TIP = 0x1, 0x2, 0x4
IMAGE_ICON = 1
LR_LOADFROMFILE = 0x10
LR_DEFAULTSIZE = 0x40
MF_STRING, MF_SEPARATOR = 0x0, 0x800
TPM_RIGHTBUTTON = 0x2
TPM_RETURNCMD = 0x100
TPM_NONOTIFY = 0x80
CS_HREDRAW = 0x0002
CS_VREDRAW = 0x0001
IDI_APPLICATION = 32512
CREATE_NO_WINDOW = 0x08000000

IS_WINDOWS = os.name == "nt"


class GUID(ctypes.Structure):
    _fields_ = [("Data1", wintypes.DWORD),
                ("Data2", wintypes.WORD),
                ("Data3", wintypes.WORD),
                ("Data4", ctypes.c_ubyte * 8)]


class NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("hWnd", wintypes.HWND),
        ("uID", wintypes.UINT),
        ("uFlags", wintypes.UINT),
        ("uCallbackMessage", wintypes.UINT),
        ("hIcon", wintypes.HANDLE),
        ("szTip", wintypes.WCHAR * 128),
        ("dwState", wintypes.DWORD),
        ("dwStateMask", wintypes.DWORD),
        ("szInfo", wintypes.WCHAR * 256),
        ("uVersion", wintypes.UINT),
        ("szInfoTitle", wintypes.WCHAR * 64),
        ("dwInfoFlags", wintypes.DWORD),
        ("guidItem", GUID),
        ("hBalloonIcon", wintypes.HANDLE),
    ]


LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT,
                             wintypes.WPARAM, wintypes.LPARAM)


class WNDCLASSEXW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.UINT),
        ("style", wintypes.UINT),
        ("lpfnWndProc", WNDPROC),
        ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int),
        ("hInstance", wintypes.HINSTANCE),
        ("hIcon", wintypes.HANDLE),
        ("hCursor", wintypes.HANDLE),
        ("hbrBackground", wintypes.HBRUSH),
        ("lpszMenuName", wintypes.LPCWSTR),
        ("lpszClassName", wintypes.LPCWSTR),
        ("hIconSm", wintypes.HANDLE),
    ]


if IS_WINDOWS:
    _user32 = ctypes.WinDLL("user32", use_last_error=True)
    _shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    _user32.DefWindowProcW.restype = LRESULT
    _user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT,
                                       wintypes.WPARAM, wintypes.LPARAM]
    _user32.RegisterClassExW.restype = wintypes.WORD
    _user32.RegisterClassExW.argtypes = [ctypes.POINTER(WNDCLASSEXW)]
    _user32.CreateWindowExW.restype = wintypes.HWND
    _user32.CreateWindowExW.argtypes = [
        wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
        ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID]
    _user32.DestroyWindow.argtypes = [wintypes.HWND]
    _user32.DestroyIcon.restype = wintypes.BOOL
    _user32.DestroyIcon.argtypes = [wintypes.HANDLE]
    _user32.UnregisterClassW.restype = wintypes.BOOL
    _user32.UnregisterClassW.argtypes = [wintypes.LPCWSTR, wintypes.HINSTANCE]
    _user32.PostQuitMessage.argtypes = [ctypes.c_int]
    _user32.GetMessageW.restype = ctypes.c_int
    _user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND,
                                    wintypes.UINT, wintypes.UINT]
    _user32.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
    _user32.DispatchMessageW.restype = LRESULT
    _user32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
    _user32.LoadImageW.restype = wintypes.HANDLE
    _user32.LoadImageW.argtypes = [wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT,
                                   ctypes.c_int, ctypes.c_int, wintypes.UINT]
    _user32.LoadIconW.restype = wintypes.HANDLE
    _user32.LoadIconW.argtypes = [wintypes.HINSTANCE, ctypes.c_void_p]
    _user32.CreatePopupMenu.restype = wintypes.HMENU
    _user32.AppendMenuW.argtypes = [wintypes.HMENU, wintypes.UINT, wintypes.UINT,
                                    wintypes.LPCWSTR]
    _user32.TrackPopupMenu.restype = wintypes.UINT
    _user32.TrackPopupMenu.argtypes = [wintypes.HMENU, wintypes.UINT, ctypes.c_int,
                                       ctypes.c_int, ctypes.c_int, wintypes.HWND,
                                       ctypes.c_void_p]
    _user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    _user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
    _user32.DestroyMenu.argtypes = [wintypes.HMENU]
    _user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT,
                                     wintypes.WPARAM, wintypes.LPARAM]
    _shell32.Shell_NotifyIconW.restype = wintypes.BOOL
    _shell32.Shell_NotifyIconW.argtypes = [wintypes.DWORD,
                                           ctypes.POINTER(NOTIFYICONDATAW)]
    _shell32.ExtractIconExW.argtypes = [wintypes.LPCWSTR, ctypes.c_int,
                                        ctypes.POINTER(wintypes.HANDLE),
                                        ctypes.POINTER(wintypes.HANDLE),
                                        wintypes.UINT]
    _kernel32.GetModuleHandleW.restype = wintypes.HMODULE
    _kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]


def icon_path() -> str | None:
    """在源码目录或打包目录中寻找 app.ico。"""
    candidates = []
    if getattr(sys, "_MEIPASS", None):
        candidates.append(os.path.join(sys._MEIPASS, "assets", "app.ico"))
        candidates.append(os.path.join(sys._MEIPASS, "app.ico"))
    here = os.path.dirname(os.path.abspath(__file__))
    candidates.append(os.path.join(here, "..", "assets", "app.ico"))
    if getattr(sys, "frozen", False):
        candidates.append(os.path.join(os.path.dirname(sys.executable), "assets", "app.ico"))
        candidates.append(os.path.join(os.path.dirname(sys.executable), "app.ico"))
    for c in candidates:
        c = os.path.normpath(c)
        if os.path.exists(c):
            return c
    return None


class TrayIcon:
    """托盘图标。菜单项为 (id, label, callback) 或 None（分隔符）。"""

    def __init__(self, tooltip: str = APP_DISPLAY_NAME, menu=None,
                 on_activate=None, icon_file: str | None = None):
        self.tooltip = (tooltip or APP_DISPLAY_NAME)[:127]
        self.menu = list(menu or [])
        self.on_activate = on_activate
        self.icon_file = icon_file or icon_path()
        self.hwnd = None
        self.hicon = None
        self._nid = None
        self._thread = None
        self._ready = threading.Event()
        self._callbacks = {item[0]: item[2] for item in self.menu if item}
        self._class_name = f"MediaConvertTray_{id(self)}"
        self._proc = WNDPROC(self._handle_message)

    # ------------------------------------------------------------------
    def start(self, timeout: float = 5.0) -> bool:
        if not IS_WINDOWS:
            return False
        self._thread = threading.Thread(target=self._run, name="tray", daemon=True)
        self._thread.start()
        self._ready.wait(timeout)
        return self.hwnd is not None

    def stop(self) -> None:
        if self.hwnd:
            _user32.PostMessageW(self.hwnd, WM_CLOSE, 0, 0)
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=3)
        self.hwnd = None

    # ------------------------------------------------------------------
    def _run(self) -> None:
        hinst = _kernel32.GetModuleHandleW(None)
        try:
            wc = WNDCLASSEXW()
            wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
            wc.style = CS_HREDRAW | CS_VREDRAW
            wc.lpfnWndProc = self._proc
            wc.hInstance = hinst
            wc.lpszClassName = self._class_name
            if not _user32.RegisterClassExW(ctypes.byref(wc)):
                return
            self.hwnd = _user32.CreateWindowExW(
                0, self._class_name, APP_DISPLAY_NAME, 0, 0, 0, 0, 0,
                None, None, hinst, None)
            if not self.hwnd:
                return
            self.hicon = self._load_icon()
            self._add_icon()
            self._ready.set()
            msg = wintypes.MSG()
            while _user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                _user32.TranslateMessage(ctypes.byref(msg))
                _user32.DispatchMessageW(ctypes.byref(msg))
        finally:
            if self.hicon:
                _user32.DestroyIcon(self.hicon)
                self.hicon = None
            _user32.UnregisterClassW(self._class_name, hinst)
            self._ready.set()

    def _load_icon(self):
        if self.icon_file and os.path.exists(self.icon_file):
            handle = _user32.LoadImageW(None, self.icon_file, IMAGE_ICON, 0, 0,
                                        LR_LOADFROMFILE | LR_DEFAULTSIZE)
            if handle:
                return handle
        return _user32.LoadIconW(None, ctypes.c_void_p(IDI_APPLICATION))

    def _add_icon(self) -> None:
        nid = NOTIFYICONDATAW()
        nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
        nid.hWnd = self.hwnd
        nid.uID = 1
        nid.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP
        nid.uCallbackMessage = WM_TRAY
        nid.hIcon = self.hicon
        nid.szTip = self.tooltip
        if _shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(nid)):
            self._nid = nid

    def _remove_icon(self) -> None:
        if self._nid is not None:
            _shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(self._nid))
            self._nid = None

    def _handle_message(self, hwnd, msg, wparam, lparam):
        try:
            if msg == WM_TRAY:
                event = lparam & 0xFFFF
                if event == WM_LBUTTONUP:
                    if self.on_activate:
                        self.on_activate()
                elif event in (WM_RBUTTONUP, WM_CONTEXTMENU):
                    self._show_menu()
                return 0
            if msg == WM_COMMAND:
                cb = self._callbacks.get(wparam & 0xFFFF)
                if cb:
                    cb()
                return 0
            if msg == WM_DESTROY:
                self._remove_icon()
                _user32.PostQuitMessage(0)
                return 0
        except Exception:  # noqa: BLE001 - 托盘回调中的异常不应导致崩溃
            pass
        return _user32.DefWindowProcW(hwnd, msg, wparam, lparam)

    def _show_menu(self) -> None:
        hmenu = _user32.CreatePopupMenu()
        for item in self.menu:
            if item is None:
                _user32.AppendMenuW(hmenu, MF_SEPARATOR, 0, None)
            else:
                _user32.AppendMenuW(hmenu, MF_STRING, item[0], item[1])
        pt = wintypes.POINT()
        _user32.GetCursorPos(ctypes.byref(pt))
        _user32.SetForegroundWindow(self.hwnd)
        cmd = _user32.TrackPopupMenu(
            hmenu, TPM_RIGHTBUTTON | TPM_RETURNCMD | TPM_NONOTIFY,
            pt.x, pt.y, 0, self.hwnd, None)
        _user32.DestroyMenu(hmenu)
        if cmd:
            cb = self._callbacks.get(cmd)
            if cb:
                cb()


# ---------------------------------------------------------------------------
# 通知
# ---------------------------------------------------------------------------

_TOAST_SCRIPT = r'''
$ErrorActionPreference = "Stop"
$null = [Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime]
$null = [Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime]
$xml = "<toast launch=`"mediaconvert://show`" activationType=`"protocol`"><visual><binding template=`"ToastGeneric`"><text>@TITLE@</text><text>@BODY@</text></binding></visual></toast>"
$doc = New-Object Windows.Data.Xml.Dom.XmlDocument
$doc.LoadXml($xml)
$toast = New-Object Windows.UI.Notifications.ToastNotification $doc
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier("@AUMID@").Show($toast)
'''


def _xml_escape(text: str) -> str:
    return (str(text).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;").replace("'", "&apos;"))


def register_app_id(icon_file: str | None = None) -> bool:
    """注册应用 ID，使 Toast 显示为 MediaConvert（写入当前用户注册表）。"""
    if not IS_WINDOWS:
        return False
    try:
        import winreg
        with winreg.CreateKeyEx(
                winreg.HKEY_CURRENT_USER,
                rf"Software\Classes\AppUserModelId\{APP_AUMID}",
                0, winreg.KEY_WRITE) as key:
            winreg.SetValueEx(key, "DisplayName", 0, winreg.REG_SZ, APP_DISPLAY_NAME)
            path = icon_file or icon_path()
            if path and os.path.exists(path):
                winreg.SetValueEx(key, "IconUri", 0, winreg.REG_SZ, os.path.abspath(path))
        return True
    except OSError:
        return False


def register_protocol(exe_path: str | None = None) -> bool:
    """注册 mediaconvert:// 协议，使点击通知能唤起程序。"""
    if not IS_WINDOWS:
        return False
    exe = exe_path
    if not exe:
        if getattr(sys, "frozen", False):
            exe = sys.executable
        else:
            return False
    if not os.path.exists(exe):
        return False
    try:
        import winreg
        with winreg.CreateKeyEx(
                winreg.HKEY_CURRENT_USER,
                rf"Software\Classes\{APP_PROTOCOL}", 0, winreg.KEY_WRITE) as key:
            winreg.SetValueEx(key, "", 0, winreg.REG_SZ, "URL:MediaConvert Protocol")
            winreg.SetValueEx(key, "URL Protocol", 0, winreg.REG_SZ, "")
        with winreg.CreateKeyEx(
                winreg.HKEY_CURRENT_USER,
                rf"Software\Classes\{APP_PROTOCOL}\shell\open\command",
                0, winreg.KEY_WRITE) as key:
            winreg.SetValueEx(key, "", 0, winreg.REG_SZ, f'"{exe}" "%1"')
        return True
    except OSError:
        return False


def unregister_protocol() -> None:
    """删除 mediaconvert:// 协议注册（由深到浅删除子键）。"""
    if not IS_WINDOWS:
        return
    try:
        import winreg
    except ImportError:
        return
    base = rf"Software\Classes\{APP_PROTOCOL}"
    for path in (rf"{base}\shell\open\command", rf"{base}\shell\open",
                 rf"{base}\shell", base):
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, path)
        except OSError:
            pass


def unregister_app_id() -> None:
    """删除通知所用的 AppUserModelId 注册。"""
    if not IS_WINDOWS:
        return
    try:
        import winreg
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER,
                         rf"Software\Classes\AppUserModelId\{APP_AUMID}")
    except OSError:
        pass


def unregister_all() -> None:
    """卸载程序运行时写入的全部注册表项。"""
    unregister_protocol()
    unregister_app_id()


_PENDING_PROCS: "set[subprocess.Popen]" = set()


def terminate_pending() -> None:
    """终止仍在运行的通知子进程（程序退出时调用）。"""
    for proc in list(_PENDING_PROCS):
        try:
            if proc.poll() is None:
                proc.kill()
        except OSError:
            pass
    _PENDING_PROCS.clear()


def notify(title: str, message: str) -> bool:
    """发送 Windows 原生 Toast 通知。"""
    if not IS_WINDOWS:
        return False
    script = (_TOAST_SCRIPT
              .replace("@TITLE@", _xml_escape(title))
              .replace("@BODY@", _xml_escape(message))
              .replace("@AUMID@", APP_AUMID))
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    proc = None
    try:
        proc = subprocess.Popen(
            ["powershell.exe", "-NoProfile", "-NonInteractive",
             "-ExecutionPolicy", "Bypass", "-EncodedCommand", encoded],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=CREATE_NO_WINDOW)
        _PENDING_PROCS.add(proc)
        proc.wait(timeout=20)
        return proc.returncode == 0
    except subprocess.TimeoutExpired:
        return False
    except (OSError, subprocess.SubprocessError):
        return False
    finally:
        if proc is not None:
            _PENDING_PROCS.discard(proc)
            if proc.poll() is None:
                try:
                    proc.kill()
                except OSError:
                    pass
