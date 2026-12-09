"""验证自动转换的起始格式过滤：只转换 from_format 指定的格式。"""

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
    options = core.ConvertOptions()
    trayicon.register_app_id(trayicon.icon_path())
    inp = ROOT / "_test" / "filter_in"
    out = ROOT / "_test" / "filter_out"
    inp.mkdir(parents=True, exist_ok=True)
    out.mkdir(parents=True, exist_ok=True)

    events: list[tuple[str, str]] = []

    def on_event(kind: str, text: str) -> None:
        events.append((kind, text))
        print(f"[{kind}] {text}", flush=True)

    print("watch from_format=mp4 -> webm", flush=True)
    watcher = FolderWatcher(str(inp), str(out), "webm", tools, options,
                            interval=1.0, from_format="mp4",
                            on_event=on_event)
    watcher.start()

    deadline = time.time() + 20
    while time.time() < deadline and watcher.processed == 0:
        time.sleep(0.5)
    time.sleep(5)  # 再等一会，确认 flac 没有被转换
    watcher.stop()

    outputs = sorted(p.name for p in out.glob("*"))
    starts = [t for k, t in events if k == "start"]
    print(f"processed={watcher.processed} outputs={outputs} starts={starts}", flush=True)

    ok = (watcher.processed == 1
          and outputs == ["clip.webm"]
          and all("clip.mp4" in s for s in starts))
    print("RESULT:", "PASS" if ok else "FAIL", flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
