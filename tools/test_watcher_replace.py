"""验证同目录替换：起始目录 = 目标目录时，转换后替换原文件。"""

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
    options = core.ConvertOptions()
    folder = ROOT / "_test" / "replace_dir"
    folder.mkdir(parents=True, exist_ok=True)
    before = sorted(p.name for p in folder.glob("*"))
    print(f"before: {before}", flush=True)

    events: list[tuple[str, str]] = []

    def on_event(kind: str, text: str) -> None:
        events.append((kind, text))
        print(f"[{kind}] {text}", flush=True)

    watcher = FolderWatcher(str(folder), str(folder), "webm", tools, options,
                            interval=1.0, from_format="mp4", on_event=on_event)
    print("replace_in_place:", watcher.replace_in_place, flush=True)
    watcher.start()

    deadline = time.time() + 25
    while time.time() < deadline and watcher.processed == 0:
        time.sleep(0.5)
    time.sleep(4)  # 确认产物不会被再次转换
    watcher.stop()

    after = sorted(p.name for p in folder.glob("*"))
    print(f"after: {after} processed={watcher.processed}", flush=True)
    ok = (watcher.replace_in_place
          and watcher.processed == 1
          and "clip.webm" in after
          and "clip.mp4" not in after
          and "music.flac" in after)
    print("RESULT:", "PASS" if ok else "FAIL", flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
