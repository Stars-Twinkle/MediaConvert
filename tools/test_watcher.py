"""自动转换的独立测试：监视 watch_in，把新文件转换到 watch_out 并发送通知。"""

from __future__ import annotations

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from media_convert import core, trayicon  # noqa: E402
from media_convert.watcher import FolderWatcher  # noqa: E402


def main() -> int:
    tools = core.Tools.discover()
    options = core.ConvertOptions(compat=core.COMPAT_UNIVERSAL)
    trayicon.register_app_id(trayicon.icon_path())
    inp = ROOT / "_test" / "watch_in"
    out = ROOT / "_test" / "watch_out"
    inp.mkdir(parents=True, exist_ok=True)
    out.mkdir(parents=True, exist_ok=True)

    def on_event(kind: str, text: str) -> None:
        print(f"[{kind}] {text}", flush=True)

    def notifier(title: str, message: str) -> None:
        print(f"[notify] {title}: {message}", flush=True)
        trayicon.notify(title, message)

    print(f"watching {inp} -> {out} (webm)", flush=True)
    watcher = FolderWatcher(str(inp), str(out), "webm", tools, options,
                            interval=1.0, on_event=on_event, notifier=notifier)
    watcher.start()

    deadline = time.time() + 40
    while time.time() < deadline and watcher.processed == 0 and watcher.failed == 0:
        time.sleep(0.5)
    time.sleep(1.5)
    watcher.stop()

    outputs = list(out.glob("*"))
    print(f"processed={watcher.processed} failed={watcher.failed} outputs={[p.name for p in outputs]}",
          flush=True)
    return 0 if watcher.processed == 1 else 1


if __name__ == "__main__":
    raise SystemExit(main())
