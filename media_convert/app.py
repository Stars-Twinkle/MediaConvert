"""统一入口：无参数启动图形界面，有参数走命令行。"""

from __future__ import annotations

import os
import sys

from . import instance


def _hide_console() -> None:
    """双击启动 GUI 时隐藏控制台窗口（命令行模式下不动）。"""
    if os.name != "nt":
        return
    try:
        import ctypes
        hwnd = ctypes.windll.kernel32.GetConsoleWindow()
        if hwnd:
            ctypes.windll.user32.ShowWindow(hwnd, 0)
    except Exception:  # noqa: BLE001
        pass


def _prepare_console() -> None:
    """无控制台打包时，命令行模式接到父控制台，保证输出可见。"""
    if os.name != "nt":
        return
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")
    try:
        import ctypes
        kernel32 = ctypes.windll.kernel32
        if kernel32.GetConsoleWindow() == 0 and kernel32.AttachConsole(-1):
            try:
                sys.stdout = open("CONOUT$", "w", encoding="utf-8", errors="replace", buffering=1)
                sys.stderr = open("CONOUT$", "w", encoding="utf-8", errors="replace", buffering=1)
            except OSError:
                pass
    except Exception:  # noqa: BLE001
        pass


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv

    # --quit：通知已运行实例退出（用于脚本或快捷方式）
    if args and args[0] == "--quit":
        instance.activate_existing(instance.EVENT_QUIT)
        return 0

    # 点击通知：Windows 通过 mediaconvert:// 协议启动本程序
    if args and instance.is_protocol_arg(args[0]):
        if instance.activate_existing():
            return 0
        _hide_console()
        from .gui import main as gui_main
        return gui_main()

    if args:
        _prepare_console()
        from .cli import main as cli_main
        return cli_main(args)

    # 正常启动：已有实例在运行则唤起它，避免开出第二个窗口
    if instance.activate_existing():
        return 0
    _hide_console()
    from .gui import main as gui_main
    return gui_main()


if __name__ == "__main__":
    raise SystemExit(main())
