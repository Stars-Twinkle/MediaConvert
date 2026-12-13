"""文件夹监视：发现新文件后自动转换。"""

from __future__ import annotations

import os
import tempfile
import threading
import time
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
        self._stop_event = threading.Event()
        self._seen: dict[str, tuple[int, int]] = {}
        self._done: dict[str, tuple[int, int]] = {}
        self._retries: dict[str, tuple[int, float]] = {}
        self._ext = core.CONTAINERS[container]["exts"][0]
        self.replace_in_place = False
        try:
            self.replace_in_place = self.input_dir.resolve() == self.output_dir.resolve()
        except OSError:
            pass

    # ------------------------------------------------------------------
    def stop(self) -> None:
        self._stop_event.set()

    def reset(self) -> None:
        self._seen.clear()
        self._done.clear()
        self._retries.clear()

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

        while not self._stop_event.is_set():
            try:
                self._scan_once()
            except Exception as exc:  # noqa: BLE001 - 监视循环必须存活
                self._emit("error", f"扫描出错：{exc}")
            self._stop_event.wait(self.interval)

    def _scan_once(self) -> None:
        out_resolved = self.output_dir.resolve()
        ready: list[Path] = []
        present = set()
        for path in sorted(self.input_dir.iterdir()):
            if self._stop_event.is_set():
                return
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
            present.add(key)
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
            if previous != stamp:
                self._done.pop(key, None)
                self._retries.pop(key, None)
                continue
            if self._done.get(key) == stamp:
                continue
            attempts, retry_at = self._retries.get(key, (0, 0))
            if st.st_size > 0 and attempts < 4 and time.monotonic() >= retry_at:
                ready.append(path)

        for key in self._seen.keys() - present:
            self._seen.pop(key)
            self._done.pop(key, None)
            self._retries.pop(key, None)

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
        n = len(paths)
        summary = self._describe(paths)
        self._emit("start", f"发现 {n} 个新文件：{summary}")
        self._notify("发现新文件", f"{n} 个文件开始转换\n{summary}" if n > 1
                     else f"开始转换：{summary}")

        ok = fail = 0
        for path in paths:
            if self._stop_event.is_set():
                break
            key = str(path)
            stamp = self._seen[key]
            if self._process_one(path, stamp):
                if path.exists():
                    self._done[key] = stamp
                else:
                    self._seen.pop(key, None)
                self._retries.pop(key, None)
                ok += 1
            else:
                attempts = self._retries.get(key, (0, 0))[0] + 1
                self._retries[key] = (attempts, time.monotonic() + self.interval * 2 ** (attempts - 1))
                fail += 1

        if ok:
            result = f"成功 {ok} 个" + (f"，失败 {fail} 个" if fail else "")
            self._emit("done", f"本批完成：{result}")
            self._notify("转换完成", result)
        if fail:
            self._notify("转换失败", f"{fail} 个文件转换失败，详见日志")

    @staticmethod
    def _unchanged(path: Path, stamp: tuple[int, int]) -> bool:
        st = path.stat()
        return (st.st_size, st.st_mtime_ns) == stamp

    def _process_one(self, path: Path, stamp: tuple[int, int]) -> bool:
        dst = self.output_dir / (path.stem + self._ext)
        # 同目录替换或勾选覆盖时覆盖已有文件，其余情况自动加序号
        can_overwrite = self.overwrite or self.replace_in_place
        if dst.exists() and not can_overwrite:
            dst = self._unique_path(dst)
        self._emit("start", f"{path.name} → {dst.name}")
        try:
            if not self._unchanged(path, stamp):
                raise OSError("文件已变化，等待下一次扫描")
            # 临时文件与目标在同一个卷，转换失败不会截断已有文件。
            with tempfile.TemporaryDirectory(dir=self.output_dir, prefix=".mc-") as tmp:
                staged = Path(tmp) / ("output" + self._ext)
                core.convert(str(path), str(staged), self.tools, self.options, self.container)
                size = staged.stat().st_size
                if not size or not self._unchanged(path, stamp):
                    raise OSError("输出为空或输入已变化，保留源文件")
                if can_overwrite:
                    staged.replace(dst)
                elif os.name == "nt":
                    staged.rename(dst)  # Windows 目标已存在时拒绝覆盖
                else:
                    os.link(staged, dst)
        except Exception as exc:  # noqa: BLE001
            self.failed += 1
            self._emit("error", f"{path.name} 转换失败：{exc}")
            return False

        self.processed += 1
        self._emit("done", f"{path.name} → {dst.name}（{size / 1048576:.1f} MB）")
        if self.delete_source or self.replace_in_place:
            try:
                if dst.stat().st_size == size and self._unchanged(path, stamp):
                    path.unlink()
            except OSError as exc:
                self._emit("warn", f"无法删除源文件：{exc}")
        return True
