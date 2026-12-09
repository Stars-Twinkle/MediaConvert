"""验证两条“完全退出”路径都会卸载注册表。"""

from __future__ import annotations

import sys
import tkinter as tk
import winreg
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from media_convert import gui, trayicon  # noqa: E402

EXE = str(ROOT / "dist" / "MediaConvert.exe")
AUMID = r"Software\Classes\AppUserModelId\MediaConvert"
PROTOCOL = r"Software\Classes\mediaconvert"


def exists(path: str) -> bool:
    try:
        winreg.OpenKey(winreg.HKEY_CURRENT_USER, path)
        return True
    except OSError:
        return False


def scenario_tray_quit() -> tuple[bool, bool, bool, bool]:
    trayicon.register_protocol(EXE if Path(EXE).exists() else None)
    root = tk.Tk()
    root.withdraw()
    app = gui.App(root)
    root.update()
    before = (exists(AUMID), exists(PROTOCOL))
    app._handle_tray("quit")  # 托盘菜单「退出」
    after = (exists(AUMID), exists(PROTOCOL))
    return (*before, *after)


def scenario_close_window_exit() -> tuple[bool, bool, bool, bool]:
    trayicon.register_protocol(EXE if Path(EXE).exists() else None)
    root = tk.Tk()
    root.withdraw()
    app = gui.App(root)
    root.update()
    app.settings["close_to_tray"] = False  # 设置为「直接退出程序」
    before = (exists(AUMID), exists(PROTOCOL))
    app.on_close()  # 点窗口关闭按钮
    after = (exists(AUMID), exists(PROTOCOL))
    return (*before, *after)


def main() -> int:
    a1, p1, a1b, p1b = scenario_tray_quit()
    print(f"托盘退出       : before aumid={a1} proto={p1} -> after aumid={a1b} proto={p1b}")
    a2, p2, a2b, p2b = scenario_close_window_exit()
    print(f"关闭窗口(退出模式): before aumid={a2} proto={p2} -> after aumid={a2b} proto={p2b}")
    ok = (a1 and p1 and not a1b and not p1b and
          a2 and p2 and not a2b and not p2b)
    print("RESULT:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
