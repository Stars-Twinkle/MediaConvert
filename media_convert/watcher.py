"""文件夹监视：发现新文件后自动转换。"""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Callable

from . import core


class FolderWatcher(threading.Thread):
    """轮询监视输入目录，文件大小稳定后自动转换到输出目录。

    on_event(kind, text)：kind 为 start / done / error / warn / info。
    notifier(title, message)：发送系统通知（可为空函数）。
    """

    def __init__(self, input_dir: str, output_dir: str, container: str,
                 tools: core.Tools, options: core.ConvertOptions,
                 interval: float = 2.0, delete_source: bool = False,
                 overwrite: bool = False, from_format: str = "auto",
                 on_event: Callable[[str, str], None] | None = None,
                 notifier: Callable[[str, str], None] | None = None):
        super().__init__(name="folder-watcher", daemon=True)
        self.input_dir = Path(input_dir)
        self.output_dir = Path(output_dir)
        self.container = container
        self.from_format = (from_format or "auto").strip()
        self.tools = tools
        self.options = options
        self.interval = max(0.5, float(interval))
        self.delete_source = delete_source
        self.overwrite = overwrite
        self.on_event = on_event or (lambda kind, text: None)
        self.notifier = notifier or (lambda title, message: None)

        self.processed = 0
        self.failed = 0
        self._stop = threading.Event()
        self._seen: dict[str, tuple[int, int]] = {}
        self._done: set[str] = set()
        self._ext = core.CONTAINERS[container]["exts"][0]
        self.replace_in_place = False
        try:
            self.replace_in_place = self.input_dir.resolve() == self.output_dir.resolve()
        except OSError:
            pass

    # ------------------------------------------------------------------
    def stop(self) -> None:
        self._stop.set()

    def reset(self) -> None:
        self._seen.clear()
        self._done.clear()

    # ------------------------------------------------------------------
    def _emit(self, kind: str, text: str) -> None:
        try:
            self.on_event(kind, text)
        except Exception:  # noqa: BLE001
            pass

    def _notify(self, title: str, message: str) -> None:
        try:
            self.notifier(title, message)
        except Exception:  # noqa: BLE001
            pass

    def _unique_path(self, dst: Path) -> Path:
        if not dst.exists():
            return dst
        i = 2
        while True:
            candidate = dst.with_name(f"{dst.stem} ({i}){dst.suffix}")
            if not candidate.exists():
                return candidate
            i += 1

    # ------------------------------------------------------------------
    def run(self) -> None:
        if not self.input_dir.is_dir():
            self._emit("error", f"监视目录不存在：{self.input_dir}")
            return
        try:
            self.output_dir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            self._emit("error", f"无法创建输出目录：{exc}")
            return

        while not self._stop.is_set():
            try:
                self._scan_once()
            except Exception as exc:  # noqa: BLE001 - 监视循环必须存活
                self._emit("error", f"扫描出错：{exc}")
            self._stop.wait(self.interval)

    def _scan_once(self) -> None:
        out_resolved = self.output_dir.resolve()
        ready: list[Path] = []
        for path in sorted(self.input_dir.iterdir()):
            if not path.is_file():
                continue
            if path.suffix.lower() not in core.EXT_TO_CONTAINER:
                continue
            if self.from_format != "auto":
                try:
                    if core.container_from_path(path) != self.from_format:
                        continue
                except ValueError:
                    continue
            key = str(path)
            if key in self._done:
                continue
            try:
                st = path.stat()
                if self.replace_in_place:
                    # 同目录替换模式：跳过已是指标格式的文件，避免自我循环
                    if path.suffix.lower() == self._ext:
                        continue
                else:
                    if out_resolved == path.parent.resolve() or out_resolved in path.resolve().parents:
                        continue
            except OSError:
                continue
            stamp = (st.st_size, st.st_mtime_ns)
            previous = self._seen.get(key)
            self._seen[key] = stamp
            if previous == stamp and st.st_size > 0:
                ready.append(path)

        if ready:
            self._process_batch(ready)

    def _describe(self, paths: list[Path]) -> str:
        if len(paths) == 1:
            return f"{paths[0].name} → {paths[0].stem}{self._ext}"
        names = "、".join(p.name for p in paths[:3])
        if len(paths) > 3:
            names += f" 等 {len(paths)} 个文件"
        return names

    def _process_batch(self, paths: list[Path]) -> None:
        """一轮扫描到的新文件作为一批：开始一条通知、完成一条通知、失败一条通知。"""
        for path in paths:
            self._done.add(str(path))
        n = len(paths)
        summary = self._describe(paths)
        self._emit("start", f"发现 {n} 个新文件：{summary}")
        self._notify("发现新文件", f"{n} 个文件开始转换\n{summary}" if n > 1
                     else f"开始转换：{summary}")

        ok = fail = 0
        for path in paths:
            if self._process_one(path):
                ok += 1
            else:
                fail += 1

        if ok:
            result = f"成功 {ok} 个" + (f"，失败 {fail} 个" if fail else "")
            self._emit("done", f"本批完成：{result}")
            self._notify("转换完成", result)
        if fail:
            self._notify("转换失败", f"{fail} 个文件转换失败，详见日志")

    def _process_one(self, path: Path) -> bool:
        dst = self.output_dir / (path.stem + self._ext)
        if dst.exists() and not self.overwrite and not self.replace_in_place:
            dst = self._unique_path(dst)
        mode = "（替换原文件）" if self.replace_in_place else ""
        self._emit("start", f"{path.name} → {dst.name}{mode}")
        try:
            core.convert(str(path), str(dst), self.tools, self.options, self.container)
        except Exception as exc:  # noqa: BLE001
            self.failed += 1
            self._emit("error", f"{path.name} 转换失败：{exc}")
            return False

        size = dst.stat().st_size / 1048576 if dst.exists() else 0.0
        self.processed += 1
        self._emit("done", f"{path.name} → {dst.name}（{size:.1f} MB）")

        if (self.delete_source or self.replace_in_place) and dst.exists():
            try:
                path.unlink()
            except OSError as exc:
                self._emit("warn", f"无法删除源文件：{exc}")
        return True
