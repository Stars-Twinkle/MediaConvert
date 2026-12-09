"""单实例唤醒：通过命名事件让已运行实例显示主窗口。

点击通知时，Windows 会用 ``MediaConvert.exe mediaconvert://show`` 启动程序；
若已有实例在运行，新进程通过本模块的命名事件通知老实例并立即退出。
"""

from __future__ import annotations

import ctypes
import threading
import time
from ctypes import wintypes

EVENT_SHOW = "Local\\MediaConvert.ShowWindow"
EVENT_QUIT = "Local\\MediaConvert.Quit"
EVENT_MODIFY_STATE = 0x0002
PROTOCOL = "mediaconvert"

IS_WINDOWS = ctypes.windll is not None if hasattr(ctypes, "windll") else False

if IS_WINDOWS:
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _kernel32.CreateEventW.restype = wintypes.HANDLE
    _kernel32.CreateEventW.argtypes = [ctypes.c_void_p, wintypes.BOOL,
                                       wintypes.BOOL, wintypes.LPCWSTR]
    _kernel32.OpenEventW.restype = wintypes.HANDLE
    _kernel32.OpenEventW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
    _kernel32.SetEvent.argtypes = [wintypes.HANDLE]
    _kernel32.SetEvent.restype = wintypes.BOOL
    _kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    _kernel32.WaitForSingleObject.restype = wintypes.DWORD
    _kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    _kernel32.CloseHandle.restype = wintypes.BOOL


def is_protocol_arg(arg: str) -> bool:
    return arg.lower().startswith(f"{PROTOCOL}:")


def activate_existing(event_name: str = EVENT_SHOW, attempts: int = 6,
                      delay: float = 0.25) -> bool:
    """唤醒已运行实例；没有实例返回 False。"""
    if not IS_WINDOWS:
        return False
    for _ in range(max(1, attempts)):
        handle = _kernel32.OpenEventW(EVENT_MODIFY_STATE, False, event_name)
        if handle:
            _kernel32.SetEvent(handle)
            _kernel32.CloseHandle(handle)
            return True
        time.sleep(delay)
    return False


class ShowListener(threading.Thread):
    """等待命名事件，收到后调用 callback。"""

    def __init__(self, callback, event_name: str = EVENT_SHOW):
        super().__init__(name=f"listener-{event_name.rsplit('.', 1)[-1]}", daemon=True)
        self.callback = callback
        self.event_name = event_name
        self.handle = None
        self._stop = threading.Event()
        if IS_WINDOWS:
            self.handle = _kernel32.CreateEventW(None, False, False, event_name)

    def run(self) -> None:
        if not self.handle:
            return
        while not self._stop.is_set():
            result = _kernel32.WaitForSingleObject(self.handle, 400)
            if result == 0:  # WAIT_OBJECT_0
                try:
                    self.callback()
                except Exception:  # noqa: BLE001
                    pass

    def stop(self) -> None:
        self._stop.set()
        if self.is_alive():
            self.join(timeout=2.0)
        if self.handle:
            _kernel32.CloseHandle(self.handle)
            self.handle = None
