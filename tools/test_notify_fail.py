"""验证同批中既有成功又有失败时的通知数量：开始 1 + 完成 1 + 失败 1。"""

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
    folder = ROOT / "_test" / "fail_dir"
    out = ROOT / "_test" / "fail_out"
    folder.mkdir(parents=True, exist_ok=True)
    out.mkdir(parents=True, exist_ok=True)
    (folder / "broken.mp4").write_bytes(b"not a real video file" * 100)

    calls: list[tuple[str, str]] = []

    watcher = FolderWatcher(str(folder), str(out), "webm", tools,
                            core.ConvertOptions(), interval=1.0,
                            from_format="mp4",
                            on_event=lambda k, t: print(f"[{k}] {t}", flush=True),
                            notifier=lambda t, m: (calls.append((t, m)), print(f"[notify] {t}: {m}", flush=True)))
    watcher.start()

    deadline = time.time() + 30
    while time.time() < deadline and (watcher.processed + watcher.failed) < 2:
        time.sleep(0.5)
    time.sleep(2)
    watcher.stop()

    print(f"notifications={len(calls)} processed={watcher.processed} failed={watcher.failed}")
    for title, message in calls:
        print(f"  - {title}: {message}")
    titles = [t for t, _ in calls]
    ok = (len(calls) == 3
          and titles == ["发现新文件", "转换完成", "转换失败"]
          and watcher.processed == 1 and watcher.failed == 1)
    print("RESULT:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
