"""GUI 托盘与关闭行为的逻辑测试（不显示窗口）。"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import tkinter as tk  # noqa: E402

from media_convert import gui  # noqa: E402


def main() -> int:
    root = tk.Tk()
    root.withdraw()
    app = gui.App(root)
    root.update()

    tray_ok = app.tray is not None and app.tray.hwnd is not None
    print("tray created:", tray_ok)
    print("close_to_tray setting:", app.settings["close_to_tray"])

    app.on_close()
    root.update()
    state = root.state()
    print("window state after on_close:", state)

    app.quit_app()
    print("tray after quit:", app.tray)
    ok = tray_ok and state == "withdrawn"
    print("RESULT:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
