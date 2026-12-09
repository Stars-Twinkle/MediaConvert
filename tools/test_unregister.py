"""验证退出程序时卸载运行期写入的注册表。"""

from __future__ import annotations

import sys
import tkinter as tk
import winreg
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from media_convert import gui, trayicon  # noqa: E402

CLASSES = r"Software\Classes"
AUMID = CLASSES + r"\AppUserModelId\MediaConvert"
PROTOCOL = CLASSES + r"\mediaconvert"


def exists(path: str) -> bool:
    try:
        winreg.OpenKey(winreg.HKEY_CURRENT_USER, path)
        return True
    except OSError:
        return False


def main() -> int:
    exe = str(ROOT / "dist" / "MediaConvert.exe")
    trayicon.register_protocol(exe if Path(exe).exists() else None)

    root = tk.Tk()
    root.withdraw()
    app = gui.App(root)
    root.update()

    aumid_before = exists(AUMID)
    proto_before = exists(PROTOCOL)
    print(f"before quit: aumid={aumid_before} protocol={proto_before}")

    app.quit_app()

    aumid_after = exists(AUMID)
    proto_after = exists(PROTOCOL)
    print(f"after quit : aumid={aumid_after} protocol={proto_after}")

    ok = aumid_before and proto_before and not aumid_after and not proto_after
    print("RESULT:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
