"""验证同目录替换时，已存在的同名输出被覆盖（而不是加序号）。"""

from __future__ import annotations

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from media_convert import core  # noqa: E402
from media_convert.watcher import FolderWatcher  # noqa: E402


def main() -> int:
    tools = core.Tools.discover()
    folder = ROOT / "_test" / "overwrite_dir"
    folder.mkdir(parents=True, exist_ok=True)
    old = folder / "clip.webm"
    old.write_bytes(b"old-placeholder")

    events: list[tuple[str, str]] = []

    def on_event(kind: str, text: str) -> None:
        events.append((kind, text))
        print(f"[{kind}] {text}", flush=True)

    watcher = FolderWatcher(str(folder), str(folder), "webm", tools,
                            core.ConvertOptions(), interval=1.0,
                            from_format="auto", on_event=on_event)
    watcher.start()

    deadline = time.time() + 25
    while time.time() < deadline and watcher.processed == 0:
        time.sleep(0.5)
    time.sleep(3)
    watcher.stop()

    after = sorted(p.name for p in folder.glob("*"))
    size = old.stat().st_size if old.exists() else 0
    print(f"after: {after} clip.webm size={size}", flush=True)
    ok = (watcher.processed == 1
          and "clip.mp4" not in after
          and "clip (2).webm" in after
          and old.read_bytes() == b"old-placeholder"
          and (folder / "clip (2).webm").stat().st_size > 10000)
    print("RESULT:", "PASS" if ok else "FAIL", flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
