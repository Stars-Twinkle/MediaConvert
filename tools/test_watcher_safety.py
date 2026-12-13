"""Run with python -m unittest tools.test_watcher_safety, no FFmpeg needed."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from media_convert import core
from media_convert.watcher import FolderWatcher


class WatcherSafety(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.w = FolderWatcher(str(self.root), str(self.root), "mp4", None, core.ConvertOptions())

    def scan(self):
        self.w._scan_once()
        self.w._scan_once()

    @staticmethod
    def copy(src, dst, *_):
        Path(dst).write_bytes(Path(src).read_bytes())

    def test_collisions_and_reused_path(self):
        for ext in ("avi", "mkv", "mp4"):
            (self.root / ("take." + ext)).write_text(ext)
        with patch.object(core, "convert", self.copy):
            self.scan()
            (self.root / "take.avi").write_text("second")
            self.scan()
        self.assertEqual((self.root / "take.mp4").read_text(), "mp4")
        self.assertCountEqual([p.read_text() for p in self.root.iterdir()],
                              ["avi", "mkv", "mp4", "second"])

    def test_failure_preserves_source_then_retries(self):
        src = self.root / "clip.avi"
        src.write_text("source")
        with patch.object(core, "convert", side_effect=OSError("busy")):
            self.scan()
        self.assertEqual(list(self.root.iterdir()), [src])
        with patch("media_convert.watcher.time.monotonic", return_value=float("inf")), \
                patch.object(core, "convert", self.copy):
            self.scan()
        self.assertEqual((self.root / "clip.mp4").read_text(), "source")

    def test_stop_during_batch(self):
        for name in ("a.avi", "b.avi"):
            (self.root / name).write_text("file")

        def first(*args):
            self.copy(*args)
            self.w.stop()

        with patch.object(core, "convert", first):
            self.scan()
        self.assertTrue((self.root / "b.avi").exists())
        self.assertEqual(self.w.processed, 1)

    def test_audio_container(self):
        with patch.object(core, "convert") as convert:
            core.extract_audio("clip.avi", "output", None, container="mp3")
        self.assertEqual(convert.call_args.kwargs["container"], "mp3")
