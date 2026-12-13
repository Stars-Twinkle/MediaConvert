"""图形界面：基于 tkinter 的系统原生控件。"""

from __future__ import annotations

import os
import queue
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from . import core, trayicon
from .watcher import FolderWatcher

VIDEO_CODEC_CHOICES = [
    ("auto", "自动（推荐）"),
    ("copy", "直接复制（不重编码）"),
    ("h264", "H.264 / AVC"),
    ("hevc", "H.265 / HEVC"),
    ("av1", "AV1"),
    ("vp9", "VP9"),
    ("vp8", "VP8"),
    ("mpeg4", "MPEG-4 Part 2"),
    ("mpeg2video", "MPEG-2"),
    ("prores", "Apple ProRes"),
    ("dnxhd", "Avid DNxHR"),
    ("wmv2", "WMV2"),
    ("theora", "Theora"),
]

AUDIO_CODEC_CHOICES = [
    ("auto", "自动（推荐）"),
    ("copy", "直接复制（不重编码）"),
    ("aac", "AAC"),
    ("mp3", "MP3"),
    ("opus", "Opus"),
    ("flac", "FLAC（无损）"),
    ("alac", "ALAC（无损）"),
    ("vorbis", "Vorbis"),
    ("ac3", "AC-3"),
    ("eac3", "E-AC-3"),
    ("pcm_s16le", "PCM 16-bit"),
    ("wmav2", "WMA"),
]

COMPAT_CHOICES = [
    (core.COMPAT_UNIVERSAL, "最大兼容（推荐）"),
    (core.COMPAT_NATIVE, "优先复制原编码"),
    (core.COMPAT_REENCODE, "全部重新编码"),
]

VIDEO_CONTAINERS = ["mp4", "mkv", "webm", "mov", "avi", "flv", "ts", "ogv",
                    "wmv", "3gp", "mxf", "mpg"]
AUDIO_CONTAINERS = ["m4a", "mp3", "flac", "wav", "ogg", "opus", "aac", "wma", "aiff"]
ALL_CONTAINERS = VIDEO_CONTAINERS + AUDIO_CONTAINERS

CLOSE_CHOICES = [("tray", "最小化到托盘（默认）"), ("exit", "直接退出程序")]


def _output_suffix(container: str) -> str:
    """容器选择对应的输出扩展名（m4a 等别名保留原扩展名）。"""
    if "." + container in core.EXT_TO_CONTAINER:
        return "." + container
    return core.CONTAINERS[core.container_for(container)]["exts"][0]


def _system_is_dark() -> bool:
    if os.name != "nt":
        return False
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as k:
            return winreg.QueryValueEx(k, "AppsUseLightTheme")[0] == 0
    except OSError:
        return False


def _enable_dpi() -> None:
    if os.name != "nt":
        return
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:  # noqa: BLE001
        pass


class App:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.settings = core.Settings()
        self.files: list[Path] = []
        self.tools: core.Tools | None = None
        self.q: queue.Queue = queue.Queue()
        self.running = False
        self.closing = False
        self.dark = False
        self.palette: dict[str, str] = {}
        self.tray: trayicon.TrayIcon | None = None
        self.watcher: FolderWatcher | None = None
        self.show_listener = None
        self.quit_listener = None
        self._poll_id = None

        self._build_tools()
        self._build_ui()
        self._apply_theme()
        self._init_tray()
        self._init_instance_listener()
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self._poll_id = self.root.after(100, self._poll)
        if self.settings["watch_autostart"] and self.tools:
            self.root.after(600, self._autostart_watch)

    # ------------------------------------------------------------------
    def _build_tools(self) -> None:
        try:
            self.tools = core.Tools.discover(
                self.settings["ffmpeg"] or None,
                self.settings["ffprobe"] or None)
        except FileNotFoundError:
            self.tools = None

    def _init_tray(self) -> None:
        if not trayicon.IS_WINDOWS:
            return
        try:
            trayicon.register_app_id(trayicon.icon_path())
            if getattr(sys, "frozen", False):
                trayicon.register_protocol(sys.executable)
        except Exception:  # noqa: BLE001
            pass
        self.tray = trayicon.TrayIcon(
            tooltip="MediaConvert",
            menu=[
                (1, "显示主窗口", lambda: self.q.put(("tray", "show"))),
                (2, "开始 / 停止自动转换", lambda: self.q.put(("tray", "toggle_watch"))),
                None,
                (3, "退出", lambda: self.q.put(("tray", "quit"))),
            ],
            on_activate=lambda: self.q.put(("tray", "show")),
        )
        self.tray.start()

    def _init_instance_listener(self) -> None:
        """监听“显示主窗口”与“退出”事件（供点击通知和 --quit 使用）。"""
        try:
            from .instance import EVENT_QUIT, EVENT_SHOW, ShowListener
            self.show_listener = ShowListener(lambda: self.q.put(("tray", "show")), EVENT_SHOW)
            self.show_listener.start()
            self.quit_listener = ShowListener(lambda: self.q.put(("tray", "quit")), EVENT_QUIT)
            self.quit_listener.start()
        except Exception:  # noqa: BLE001
            self.show_listener = None
            self.quit_listener = None

    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        self.root.title(f"{core.APP_NAME} {core.APP_VERSION} — 音视频封装格式转换")
        width, height = 1060, 800
        self.root.update_idletasks()
        x = max(0, (self.root.winfo_screenwidth() - width) // 2)
        y = max(0, (self.root.winfo_screenheight() - height) // 2 - 30)
        self.root.geometry(f"{width}x{height}+{x}+{y}")
        self.root.minsize(920, 660)

        self.nb = ttk.Notebook(self.root)
        self.nb.pack(fill="both", expand=True, padx=10, pady=8)

        self.page_convert = ttk.Frame(self.nb, padding=10)
        self.page_watch = ttk.Frame(self.nb, padding=10)
        self.page_settings = ttk.Frame(self.nb, padding=10)
        self.nb.add(self.page_convert, text="转换")
        self.nb.add(self.page_watch, text="自动转换")
        self.nb.add(self.page_settings, text="设置")

        self._build_convert_page()
        self._build_watch_page()
        self._build_settings_page()

        self.status_var = tk.StringVar(
            value=(f"就绪｜FFmpeg：{self.tools.ffmpeg}" if self.tools
                   else "未找到 FFmpeg，请在设置中指定路径"))
        ttk.Label(self.root, textvariable=self.status_var, anchor="w").pack(
            fill="x", padx=14, pady=(0, 8))

    # ------------------------------------------------------------------
    def _build_convert_page(self) -> None:
        page = self.page_convert
        page.columnconfigure(0, weight=1)
        page.rowconfigure(2, weight=1)

        files_box = ttk.LabelFrame(page, text="待转换文件", padding=8)
        files_box.grid(row=0, column=0, sticky="nsew")
        files_box.columnconfigure(0, weight=1)
        files_box.rowconfigure(0, weight=1)

        cols = ("name", "format", "duration", "size")
        self.tree = ttk.Treeview(files_box, columns=cols, show="headings", height=6)
        self.tree.heading("name", text="文件名")
        self.tree.heading("format", text="格式 / 编码")
        self.tree.heading("duration", text="时长")
        self.tree.heading("size", text="大小")
        self.tree.column("name", width=340)
        self.tree.column("format", width=280)
        self.tree.column("duration", width=80, anchor="center")
        self.tree.column("size", width=100, anchor="e")
        self.tree.grid(row=0, column=0, sticky="nsew")
        sb = ttk.Scrollbar(files_box, orient="vertical", command=self.tree.yview)
        sb.grid(row=0, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=sb.set)

        bar = ttk.Frame(files_box)
        bar.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        ttk.Button(bar, text="添加文件…", command=self.add_files).pack(side="left")
        ttk.Button(bar, text="移除所选", command=self.remove_selected).pack(side="left", padx=6)
        ttk.Button(bar, text="清空", command=self.clear_files).pack(side="left")
        ttk.Label(bar, text="提示：可同时在下方指定输出目录", foreground="gray").pack(
            side="right")

        opt = ttk.LabelFrame(page, text="输出设置", padding=10)
        opt.grid(row=1, column=0, sticky="ew", pady=8)
        for c in range(4):
            opt.columnconfigure(c, weight=1 if c in (1, 3) else 0)

        ttk.Label(opt, text="目标容器").grid(row=0, column=0, sticky="w", pady=3)
        self.container_var = tk.StringVar(value=self.settings["default_container"])
        self.cb_container = ttk.Combobox(opt, textvariable=self.container_var, width=18,
                                         state="readonly", values=ALL_CONTAINERS)
        self.cb_container.grid(row=0, column=1, sticky="w", pady=3)

        ttk.Label(opt, text="视频编码").grid(row=0, column=2, sticky="w", padx=(16, 4), pady=3)
        self.vcodec_var = tk.StringVar(value="auto")
        self.cb_vcodec = ttk.Combobox(opt, textvariable=self.vcodec_var, width=26,
                                      state="readonly",
                                      values=[f"{v}｜{l}" for v, l in VIDEO_CODEC_CHOICES])
        self.cb_vcodec.current(0)
        self.cb_vcodec.grid(row=0, column=3, sticky="w", pady=3)

        ttk.Label(opt, text="音频编码").grid(row=1, column=0, sticky="w", pady=3)
        self.acodec_var = tk.StringVar(value="auto")
        self.cb_acodec = ttk.Combobox(opt, textvariable=self.acodec_var, width=18,
                                      state="readonly",
                                      values=[f"{v}｜{l}" for v, l in AUDIO_CODEC_CHOICES])
        self.cb_acodec.current(0)
        self.cb_acodec.grid(row=1, column=1, sticky="w", pady=3)

        ttk.Label(opt, text="兼容策略").grid(row=1, column=2, sticky="w", padx=(16, 4), pady=3)
        self.compat_var = tk.StringVar(value=self.settings["compat"])
        self.cb_compat = ttk.Combobox(opt, textvariable=self.compat_var, width=26,
                                      state="readonly",
                                      values=[f"{v}｜{l}" for v, l in COMPAT_CHOICES])
        self.cb_compat.current(self._index_of(COMPAT_CHOICES, self.settings["compat"]))
        self.cb_compat.grid(row=1, column=3, sticky="w", pady=3)

        ttk.Label(opt, text="输出目录").grid(row=2, column=0, sticky="w", pady=3)
        self.outdir_var = tk.StringVar(value="")
        self.entry_outdir = ttk.Entry(opt, textvariable=self.outdir_var)
        self.entry_outdir.grid(row=2, column=1, columnspan=2, sticky="ew", pady=3)
        ttk.Button(opt, text="浏览…", command=self.pick_outdir).grid(
            row=2, column=3, sticky="w", pady=3)
        ttk.Label(opt, text="留空则输出到源文件所在目录", foreground="gray").grid(
            row=3, column=0, columnspan=4, sticky="w")

        run = ttk.Frame(page)
        run.grid(row=2, column=0, sticky="nsew")
        run.columnconfigure(0, weight=1)
        run.rowconfigure(1, weight=1)

        self.progress = ttk.Progressbar(run, mode="determinate", maximum=100)
        self.progress.grid(row=0, column=0, sticky="ew", pady=(4, 6))
        self.progress_var = tk.StringVar(value="")
        ttk.Label(run, textvariable=self.progress_var).grid(row=0, column=0, sticky="e")

        self.start_btn = ttk.Button(run, text="开始转换", command=self.start, width=18)
        self.start_btn.grid(row=0, column=1, padx=(10, 0), pady=(4, 6))

        log_box = ttk.LabelFrame(run, text="日志", padding=6)
        log_box.grid(row=1, column=0, columnspan=2, sticky="nsew")
        log_box.columnconfigure(0, weight=1)
        log_box.rowconfigure(0, weight=1)
        self.log_text = tk.Text(log_box, height=8, wrap="word", relief="flat",
                                state="disabled")
        self.log_text.grid(row=0, column=0, sticky="nsew")
        lsb = ttk.Scrollbar(log_box, orient="vertical", command=self.log_text.yview)
        lsb.grid(row=0, column=1, sticky="ns")
        self.log_text.configure(yscrollcommand=lsb.set)

    # ------------------------------------------------------------------
    def _build_watch_page(self) -> None:
        page = self.page_watch
        page.columnconfigure(0, weight=1)
        page.rowconfigure(3, weight=1)

        head = ttk.Frame(page)
        head.grid(row=0, column=0, sticky="ew")
        self.watch_enabled_var = tk.BooleanVar(value=bool(self.settings["watch_enabled"]))
        ttk.Checkbutton(head, text="启用自动转换（监视文件夹，新文件自动转换）",
                        variable=self.watch_enabled_var).pack(side="left")

        box = ttk.LabelFrame(page, text="监视设置", padding=10)
        box.grid(row=1, column=0, sticky="ew", pady=8)
        box.columnconfigure(1, weight=1)

        ttk.Label(box, text="监视文件夹").grid(row=0, column=0, sticky="w", pady=4)
        self.watch_in_var = tk.StringVar(value=self.settings["watch_input"])
        ttk.Entry(box, textvariable=self.watch_in_var).grid(
            row=0, column=1, sticky="ew", padx=6, pady=4)
        ttk.Button(box, text="浏览…", command=lambda: self._pick_dir(self.watch_in_var)).grid(
            row=0, column=2, sticky="w", pady=4)

        ttk.Label(box, text="输出文件夹").grid(row=1, column=0, sticky="w", pady=4)
        self.watch_out_var = tk.StringVar(value=self.settings["watch_output"])
        ttk.Entry(box, textvariable=self.watch_out_var).grid(
            row=1, column=1, sticky="ew", padx=6, pady=4)
        ttk.Button(box, text="浏览…", command=lambda: self._pick_dir(self.watch_out_var)).grid(
            row=1, column=2, sticky="w", pady=4)

        ttk.Label(box, text="起始格式").grid(row=2, column=0, sticky="w", pady=4)
        self.watch_from_var = tk.StringVar(value=self.settings["watch_from_format"])
        ttk.Combobox(box, textvariable=self.watch_from_var, width=18,
                     state="readonly", values=["auto"] + sorted(ALL_CONTAINERS)).grid(
            row=2, column=1, sticky="w", padx=6, pady=4)
        ttk.Label(box, text="auto = 所有支持的格式", foreground="gray").grid(
            row=2, column=2, sticky="w", pady=4)

        ttk.Label(box, text="目标格式").grid(row=3, column=0, sticky="w", pady=4)
        self.watch_container_var = tk.StringVar(value=self.settings["watch_container"])
        ttk.Combobox(box, textvariable=self.watch_container_var, width=18,
                     state="readonly", values=ALL_CONTAINERS).grid(
            row=3, column=1, sticky="w", padx=6, pady=4)

        ttk.Label(box, text="扫描间隔（秒）").grid(row=4, column=0, sticky="w", pady=4)
        self.watch_interval_var = tk.StringVar(value=str(self.settings["watch_interval"]))
        ttk.Spinbox(box, from_=1, to=60, textvariable=self.watch_interval_var, width=8).grid(
            row=4, column=1, sticky="w", padx=6, pady=4)

        opts = ttk.Frame(box)
        opts.grid(row=5, column=0, columnspan=3, sticky="w", pady=(4, 0))
        self.watch_delete_var = tk.BooleanVar(value=bool(self.settings["watch_delete_source"]))
        self.watch_delete_cb = ttk.Checkbutton(
            opts, text="转换完成后删除源文件", variable=self.watch_delete_var)
        self.watch_delete_cb.pack(side="left")
        self.watch_overwrite_var = tk.BooleanVar(value=bool(self.settings["watch_overwrite"]))
        self.watch_overwrite_cb = ttk.Checkbutton(
            opts, text="同名输出覆盖（否则自动加序号）",
            variable=self.watch_overwrite_var)
        self.watch_overwrite_cb.pack(side="left", padx=14)
        self.watch_autostart_var = tk.BooleanVar(value=bool(self.settings["watch_autostart"]))
        ttk.Checkbutton(opts, text="启动程序时自动开始",
                        variable=self.watch_autostart_var).pack(side="left")

        self.watch_replace_hint = tk.StringVar(value="")
        ttk.Label(box, textvariable=self.watch_replace_hint, foreground="#c07000").grid(
            row=6, column=0, columnspan=3, sticky="w", pady=(2, 0))

        actions = ttk.Frame(page)
        actions.grid(row=2, column=0, sticky="ew", pady=(0, 6))
        self.watch_btn = ttk.Button(actions, text="启动监视", command=self.toggle_watch, width=16)
        self.watch_btn.pack(side="left")
        self.watch_state_var = tk.StringVar(value="未运行")
        ttk.Label(actions, textvariable=self.watch_state_var).pack(side="left", padx=12)

        log_box = ttk.LabelFrame(page, text="自动转换日志", padding=6)
        log_box.grid(row=3, column=0, sticky="nsew")
        log_box.columnconfigure(0, weight=1)
        log_box.rowconfigure(0, weight=1)
        self.watch_log = tk.Text(log_box, height=10, wrap="word", relief="flat",
                                 state="disabled")
        self.watch_log.grid(row=0, column=0, sticky="nsew")
        wsb = ttk.Scrollbar(log_box, orient="vertical", command=self.watch_log.yview)
        wsb.grid(row=0, column=1, sticky="ns")
        self.watch_log.configure(yscrollcommand=wsb.set)

        self.watch_in_var.trace_add("write", lambda *_: self._update_replace_hint())
        self.watch_out_var.trace_add("write", lambda *_: self._update_replace_hint())
        self._update_replace_hint()

    def _update_replace_hint(self) -> None:
        """两目录相同时进入替换模式：删除源文件是必然行为，该选项无意义。"""
        if not hasattr(self, "watch_delete_cb"):
            return
        src = self.watch_in_var.get().strip()
        dst = self.watch_out_var.get().strip()
        same = False
        if src and dst:
            try:
                same = Path(src).resolve() == Path(dst).resolve()
            except OSError:
                same = False
        if same:
            self.watch_delete_cb.state(["disabled"])
            self.watch_overwrite_cb.state(["disabled"])
            self.watch_replace_hint.set(
                "同目录替换模式：输出必然覆盖并替换原文件，删除源文件/同名覆盖选项均无需设置")
        else:
            self.watch_delete_cb.state(["!disabled"])
            self.watch_overwrite_cb.state(["!disabled"])
            self.watch_replace_hint.set("")

    # ------------------------------------------------------------------
    def _build_settings_page(self) -> None:
        page = self.page_settings
        page.columnconfigure(1, weight=1)
        row = 0

        def label(text):
            nonlocal row
            ttk.Label(page, text=text).grid(row=row, column=0, sticky="w", pady=5)

        label("默认目标容器")
        self.set_container_var = tk.StringVar(value=self.settings["default_container"])
        ttk.Combobox(page, textvariable=self.set_container_var, state="readonly", width=20,
                     values=ALL_CONTAINERS).grid(row=row, column=1, sticky="w", pady=5)
        row += 1

        label("默认兼容策略")
        self.set_compat_var = tk.StringVar(value=self.settings["compat"])
        cb_set_compat = ttk.Combobox(page, textvariable=self.set_compat_var,
                                     state="readonly", width=26,
                                     values=[f"{v}｜{l}" for v, l in COMPAT_CHOICES])
        cb_set_compat.current(self._index_of(COMPAT_CHOICES, self.settings["compat"]))
        cb_set_compat.grid(row=row, column=1, sticky="w", pady=5)
        row += 1

        label("视频质量 CRF（越小越清晰）")
        self.set_crf_var = tk.StringVar(value=str(self.settings["crf"]))
        ttk.Spinbox(page, from_=0, to=51, textvariable=self.set_crf_var, width=8).grid(
            row=row, column=1, sticky="w", pady=5)
        row += 1

        label("音频码率")
        br_current = self.settings["abitrate"]
        br_display = ("auto｜跟随源码率（默认）" if br_current in ("", "auto")
                      else br_current)
        self.set_abitrate_var = tk.StringVar(value=br_display)
        cb_br = ttk.Combobox(page, textvariable=self.set_abitrate_var, state="readonly",
                             width=26,
                             values=["auto｜跟随源码率（默认）", "96k", "128k",
                                     "192k", "256k", "320k"])
        cb_br.grid(row=row, column=1, sticky="w", pady=5)
        row += 1

        label("关闭窗口时")
        self.set_close_var = tk.StringVar(value=self.settings["close_to_tray"] and "tray" or "exit")
        cb_close = ttk.Combobox(page, textvariable=self.set_close_var, state="readonly",
                                width=24, values=[f"{v}｜{l}" for v, l in CLOSE_CHOICES])
        cb_close.current(0 if self.settings["close_to_tray"] else 1)
        cb_close.grid(row=row, column=1, sticky="w", pady=5)
        row += 1

        label("系统通知")
        self.set_notify_var = tk.BooleanVar(value=bool(self.settings["notifications"]))
        ttk.Checkbutton(page, text="自动转换开始 / 完成时发送 Windows 通知",
                        variable=self.set_notify_var).grid(row=row, column=1, sticky="w", pady=5)
        row += 1

        label("界面主题")
        self.set_theme_var = tk.StringVar(value=self.settings["theme"])
        cb_theme = ttk.Combobox(page, textvariable=self.set_theme_var, state="readonly",
                                width=12, values=["system", "light", "dark"])
        cb_theme.grid(row=row, column=1, sticky="w", pady=5)
        cb_theme.bind("<<ComboboxSelected>>", lambda e: self._apply_theme())
        row += 1

        label("FFmpeg 路径（留空自动查找）")
        self.set_ffmpeg_var = tk.StringVar(value=self.settings["ffmpeg"])
        ttk.Entry(page, textvariable=self.set_ffmpeg_var, width=60).grid(
            row=row, column=1, sticky="ew", pady=5)
        row += 1

        label("FFprobe 路径（可选）")
        self.set_ffprobe_var = tk.StringVar(value=self.settings["ffprobe"])
        ttk.Entry(page, textvariable=self.set_ffprobe_var, width=60).grid(
            row=row, column=1, sticky="ew", pady=5)
        row += 1

        self.set_overwrite_var = tk.BooleanVar(value=bool(self.settings["overwrite"]))
        ttk.Checkbutton(page, text="手动转换时覆盖已存在的输出文件",
                        variable=self.set_overwrite_var).grid(
            row=row, column=1, sticky="w", pady=5)
        row += 1

        ttk.Button(page, text="保存设置", command=self.save_settings).grid(
            row=row, column=1, sticky="w", pady=12)
        row += 1

        info = (f"{core.APP_NAME} {core.APP_VERSION}\n"
                "换容器时不重编码（copy），编码不兼容时自动转码；\n"
                "音频与视频编码可分别指定，支持分离导出与外部音频替换。")
        ttk.Label(page, text=info, foreground="gray", justify="left").grid(
            row=row, column=0, columnspan=2, sticky="w", pady=(8, 0))

    # ------------------------------------------------------------------
    @staticmethod
    def _index_of(choices, value) -> int:
        for i, (v, _l) in enumerate(choices):
            if v == value:
                return i
        return 0

    @staticmethod
    def _split_choice(text: str) -> str:
        return text.split("｜", 1)[0] if "｜" in text else text

    def _pick_dir(self, var: tk.StringVar) -> None:
        d = filedialog.askdirectory(title="选择文件夹")
        if d:
            var.set(d)

    # ------------------------------------------------------------------
    def _apply_theme(self) -> None:
        mode = self.settings["theme"]
        if mode == "system":
            self.dark = _system_is_dark()
        elif mode == "dark":
            self.dark = True
        else:
            self.dark = False

        if self.dark:
            p = dict(bg="#202020", panel="#2b2b2b", text="#f0f0f0", sub="#a8a8a8",
                     accent="#4cc2ff", border="#3d3d3d", entry="#303030",
                     select="#2d5f8a")
        else:
            p = dict(bg="#f3f3f3", panel="#ffffff", text="#1a1a1a", sub="#605e5c",
                     accent="#0067c0", border="#e1e1e1", entry="#ffffff",
                     select="#cce4f7")
        self.palette = p

        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure(".", background=p["bg"], foreground=p["text"],
                        fieldbackground=p["entry"], bordercolor=p["border"],
                        focuscolor=p["accent"])
        style.configure("TFrame", background=p["bg"])
        style.configure("TLabel", background=p["bg"], foreground=p["text"])
        style.configure("TLabelFrame", background=p["bg"], foreground=p["text"],
                        bordercolor=p["border"])
        style.configure("TLabelFrame.Label", background=p["bg"], foreground=p["sub"])
        style.configure("TButton", background=p["panel"], foreground=p["text"],
                        bordercolor=p["border"], padding=(10, 5))
        style.map("TButton", background=[("active", p["select"])])
        style.configure("TNotebook", background=p["bg"], bordercolor=p["border"])
        style.configure("TNotebook.Tab", background=p["bg"], foreground=p["sub"],
                        padding=(16, 7))
        style.map("TNotebook.Tab", background=[("selected", p["panel"])],
                  foreground=[("selected", p["text"])])
        style.configure("TEntry", fieldbackground=p["entry"], foreground=p["text"])
        style.configure("TCombobox", fieldbackground=p["entry"], foreground=p["text"],
                        background=p["panel"], arrowcolor=p["text"],
                        selectbackground=p["select"], selectforeground=p["text"])
        style.map("TCombobox",
                  fieldbackground=[("readonly", p["entry"]), ("active", p["entry"])],
                  foreground=[("readonly", p["text"]), ("active", p["text"])],
                  background=[("readonly", p["panel"]), ("active", p["panel"])],
                  selectbackground=[("readonly", p["select"])],
                  selectforeground=[("readonly", p["text"])])
        style.configure("TSpinbox", fieldbackground=p["entry"], foreground=p["text"])
        style.configure("TProgressbar", background=p["accent"], troughcolor=p["panel"],
                        bordercolor=p["border"], lightcolor=p["accent"],
                        darkcolor=p["accent"])
        style.configure("Treeview", background=p["panel"], fieldbackground=p["panel"],
                        foreground=p["text"], bordercolor=p["border"], rowheight=24)
        style.configure("Treeview.Heading", background=p["bg"], foreground=p["sub"])
        style.map("Treeview", background=[("selected", p["select"])],
                  foreground=[("selected", p["text"])])
        style.configure("TCheckbutton", background=p["bg"], foreground=p["text"])
        style.configure("Vertical.TScrollbar", background=p["panel"], troughcolor=p["bg"])

        self.root.configure(background=p["bg"])
        for widget in (getattr(self, "log_text", None), getattr(self, "watch_log", None)):
            if widget is not None:
                widget.configure(background=p["panel"], foreground=p["text"],
                                 insertbackground=p["text"])

    # ------------------------------------------------------------------
    def _log(self, text: str, watch: bool = False) -> None:
        widget = self.watch_log if watch else self.log_text
        widget.configure(state="normal")
        widget.insert("end", text + "\n")
        widget.see("end")
        widget.configure(state="disabled")

    def _notify(self, title: str, message: str) -> None:
        if not self.settings["notifications"]:
            return
        try:
            trayicon.notify(title, message)
        except Exception:  # noqa: BLE001
            pass

    def _poll(self) -> None:
        try:
            while True:
                kind, payload = self.q.get_nowait()
                if kind == "progress":
                    pct, _speed = payload
                    if pct >= 0:
                        self.progress["value"] = pct
                        self.progress_var.set(f"{pct:.1f}%")
                elif kind == "log":
                    self._log(payload)
                elif kind == "watch":
                    ev_kind, text = payload
                    self._log(f"[{ev_kind}] {text}", watch=True)
                elif kind == "status":
                    self.status_var.set(payload)
                elif kind == "tray":
                    self._handle_tray(payload)
                elif kind == "done":
                    self.progress["value"] = 100
                    self.progress_var.set("100%")
                    self._set_running(False)
                    self.status_var.set(payload)
                elif kind == "error":
                    self._set_running(False)
                    self.status_var.set("出错")
                    self._log("错误：" + payload)
                    messagebox.showerror("转换失败", payload, parent=self.root)
        except queue.Empty:
            pass
        if not self.closing:
            self._poll_id = self.root.after(80, self._poll)

    def _handle_tray(self, action: str) -> None:
        if action == "show":
            self.show_window()
        elif action == "quit":
            self.quit_app()
        elif action == "toggle_watch":
            self.toggle_watch()

    def show_window(self) -> None:
        try:
            self.root.deiconify()
            self.root.lift()
            self.root.focus_force()
        except tk.TclError:
            pass

    def on_close(self) -> None:
        if self.closing:
            return
        if self.settings["close_to_tray"] and self.tray:
            self.root.withdraw()
            return
        self.quit_app()

    def quit_app(self) -> None:
        if self.closing:
            return
        self.closing = True
        if self._poll_id:
            try:
                self.root.after_cancel(self._poll_id)
            except tk.TclError:
                pass
            self._poll_id = None
        self._stop_watch()
        core.terminate_all()
        trayicon.terminate_pending()
        if self.show_listener:
            self.show_listener.stop()
            self.show_listener = None
        if self.quit_listener:
            self.quit_listener.stop()
            self.quit_listener = None
        if self.tray:
            self.tray.stop()
            self.tray = None
        try:
            trayicon.unregister_all()
        except Exception:  # noqa: BLE001
            pass
        try:
            self.root.destroy()
        except tk.TclError:
            pass

    # ------------------------------------------------------------------
    def _set_running(self, running: bool) -> None:
        self.running = running
        self.start_btn.configure(state="disabled" if running else "normal")

    def _refresh_tree(self) -> None:
        for iid in self.tree.get_children():
            self.tree.delete(iid)
        for f in self.files:
            fmt = dur = size = ""
            try:
                if self.tools:
                    info = core.probe(f, self.tools)
                    fmt = core.describe_media(info)
                    dur = core.format_time(info.duration)
                    size = f"{info.size / 1048576:.1f} MB"
            except Exception as exc:  # noqa: BLE001
                fmt = f"读取失败：{exc}"
            self.tree.insert("", "end", iid=str(f), values=(f.name, fmt, dur, size))

    def add_files(self) -> None:
        paths = filedialog.askopenfilenames(
            title="选择音视频文件",
            filetypes=[("音视频文件", " ".join("*" + e for e in core.EXT_TO_CONTAINER)),
                       ("所有文件", "*.*")])
        if not paths:
            return
        existing = {str(f) for f in self.files}
        for p in paths:
            path = Path(p)
            if str(path) not in existing:
                self.files.append(path)
        self._refresh_tree()
        self.status_var.set(f"已添加 {len(self.files)} 个文件")

    def remove_selected(self) -> None:
        selected = set(self.tree.selection())
        self.files = [f for f in self.files if str(f) not in selected]
        self._refresh_tree()

    def clear_files(self) -> None:
        self.files.clear()
        self._refresh_tree()

    def pick_outdir(self) -> None:
        d = filedialog.askdirectory(title="选择输出目录")
        if d:
            self.outdir_var.set(d)

    # ------------------------------------------------------------------
    def _collect_options(self) -> core.ConvertOptions:
        compat = self._split_choice(self.cb_compat.get()) or self.settings["compat"]
        return core.ConvertOptions(
            vcodec=self._split_choice(self.cb_vcodec.get()) or "auto",
            acodec=self._split_choice(self.cb_acodec.get()) or "auto",
            compat=compat,
            crf=int(self.settings["crf"]),
            preset=self.settings["preset"],
            abitrate=self.settings["abitrate"],
            keep_bitrate=bool(self.settings["keep_bitrate"]),
        )

    def start(self) -> None:
        if self.running:
            return
        if not self.tools:
            messagebox.showerror("缺少 FFmpeg",
                                 "未找到 FFmpeg，请在“设置”页指定路径。", parent=self.root)
            return
        if not self.files:
            messagebox.showinfo("提示", "请先添加文件。", parent=self.root)
            return
        container = self.container_var.get().strip()
        if not container:
            messagebox.showinfo("提示", "请选择目标容器。", parent=self.root)
            return

        outdir = self.outdir_var.get().strip()
        out_base = Path(outdir) if outdir else None
        options = self._collect_options()
        overwrite = bool(self.settings["overwrite"])
        files = list(self.files)
        self._set_running(True)
        self.progress["value"] = 0
        self.progress_var.set("")
        self._log(f"开始转换 {len(files)} 个文件 → {container}")
        threading.Thread(target=self._worker, args=(files, container, options,
                                                   out_base, overwrite),
                         daemon=True).start()

    def _worker(self, files: list[Path], container: str,
                options: core.ConvertOptions, out_base: Path | None,
                overwrite: bool) -> None:
        assert self.tools is not None
        ext = _output_suffix(container)
        ok = fail = 0
        for idx, f in enumerate(files, 1):
            target_dir = out_base if out_base else f.parent
            dst = target_dir / (f.stem + ext)
            if dst.exists() and not overwrite:
                self.q.put(("log", f"[{idx}/{len(files)}] 跳过（已存在）：{dst.name}"))
                continue
            if dst.resolve() == f.resolve():
                self.q.put(("log", f"[{idx}/{len(files)}] 跳过（源文件即目标）：{f.name}"))
                continue
            self.q.put(("status", f"正在转换 {idx}/{len(files)}：{f.name}"))
            self.q.put(("log", f"[{idx}/{len(files)}] {f.name} → {dst.name}"))
            try:
                dst.parent.mkdir(parents=True, exist_ok=True)
                plan = core.convert(str(f), str(dst), self.tools, options, container,
                                    on_progress=lambda p, s: self.q.put(("progress", (p, s))),
                                    on_log=lambda s: self.q.put(("log", "  " + s)))
                for line in core.describe_plan(plan).splitlines()[1:]:
                    self.q.put(("log", "  " + line))
                size = dst.stat().st_size / 1048576 if dst.exists() else 0
                self.q.put(("log", f"  完成（{size:.1f} MB）"))
                ok += 1
            except Exception as exc:  # noqa: BLE001
                fail += 1
                self.q.put(("log", f"  失败：{exc}"))
        self.q.put(("done", f"完成：成功 {ok} 个，失败 {fail} 个"))
        self._notify("批量转换完成", f"成功 {ok} 个，失败 {fail} 个")

    # ------------------------------------------------------------------
    def _watch_config(self) -> tuple[str, str, str, float] | None:
        src = self.watch_in_var.get().strip()
        dst = self.watch_out_var.get().strip()
        container = self.watch_container_var.get().strip()
        try:
            interval = max(1.0, float(self.watch_interval_var.get()))
        except ValueError:
            interval = 2.0
        if not src or not dst:
            messagebox.showinfo("提示", "请先选择监视文件夹和输出文件夹。", parent=self.root)
            return None
        if not Path(src).is_dir():
            messagebox.showerror("错误", f"监视文件夹不存在：{src}", parent=self.root)
            return None
        if not container:
            messagebox.showinfo("提示", "请选择目标容器。", parent=self.root)
            return None
        return src, dst, container, interval

    def toggle_watch(self) -> None:
        if self.watcher and self.watcher.is_alive():
            self._stop_watch()
        else:
            self._start_watch()

    def _start_watch(self) -> None:
        if self.watcher and self.watcher.is_alive():
            return
        if not self.tools:
            messagebox.showerror("缺少 FFmpeg",
                                 "未找到 FFmpeg，请在“设置”页指定路径。", parent=self.root)
            return
        cfg = self._watch_config()
        if not cfg:
            return
        src, dst, container, interval = cfg
        from_format = self.watch_from_var.get() or "auto"
        try:
            same_dir = Path(src).resolve() == Path(dst).resolve()
        except OSError:
            same_dir = False
        if same_dir and from_format == container:
            messagebox.showinfo("提示", "起始格式与目标格式相同，同目录替换没有意义。",
                                parent=self.root)
            return
        self.watch_enabled_var.set(True)
        self.watcher = FolderWatcher(
            src, dst, container, self.tools, self._collect_options(),
            interval=interval,
            delete_source=bool(self.watch_delete_var.get()),
            overwrite=bool(self.watch_overwrite_var.get()),
            from_format=self.watch_from_var.get() or "auto",
            on_event=lambda kind, text: self.q.put(("watch", (kind, text))),
            notifier=self._notify,
        )
        self.watcher.start()
        self.watch_btn.configure(text="停止监视")
        source_desc = "全部格式" if self.watcher.from_format == "auto" else self.watcher.from_format
        if self.watcher.replace_in_place:
            self.watch_state_var.set(f"运行中：{source_desc} → {container}｜同目录替换")
            self._log(f"自动转换已启动：{source_desc} → {container}，"
                      "起始目录与目标目录相同，转换后替换原文件", watch=True)
        else:
            self.watch_state_var.set(f"运行中：{source_desc} → {container}｜{src} → {dst}")
            self._log(f"自动转换已启动：{source_desc} → {container}（{src} → {dst}）", watch=True)
        self._notify("已开始监视", f"{Path(src).name} → {Path(dst).name}（{source_desc} → {container}）")

    def _stop_watch(self) -> None:
        watcher = self.watcher
        if watcher:
            watcher.stop()
            if watcher.is_alive() and not self.closing:
                self.watch_btn.configure(state="disabled")
                self.watch_state_var.set("正在停止，等待当前文件完成")
                self.root.after(200, self._stop_watch)
                return
            self.watcher = None
        if hasattr(self, "watch_btn"):
            self.watch_btn.configure(text="启动监视", state="normal")
            self.watch_state_var.set("未运行")

    def _autostart_watch(self) -> None:
        if not self.watcher:
            src, dst = self.settings["watch_input"], self.settings["watch_output"]
            if src and dst and Path(src).is_dir():
                self._start_watch()

    # ------------------------------------------------------------------
    def save_settings(self) -> None:
        self.settings["default_container"] = self.set_container_var.get()
        self.settings["compat"] = self._split_choice(self.set_compat_var.get())
        try:
            self.settings["crf"] = max(0, min(51, int(self.set_crf_var.get())))
        except ValueError:
            self.settings["crf"] = 20
        self.settings["abitrate"] = self._split_choice(self.set_abitrate_var.get())
        self.settings["close_to_tray"] = self._split_choice(self.set_close_var.get()) != "exit"
        self.settings["notifications"] = bool(self.set_notify_var.get())
        self.settings["theme"] = self.set_theme_var.get()
        self.settings["ffmpeg"] = self.set_ffmpeg_var.get().strip()
        self.settings["ffprobe"] = self.set_ffprobe_var.get().strip()
        self.settings["overwrite"] = bool(self.set_overwrite_var.get())

        # 自动转换
        self.settings["watch_enabled"] = bool(self.watch_enabled_var.get())
        self.settings["watch_input"] = self.watch_in_var.get().strip()
        self.settings["watch_output"] = self.watch_out_var.get().strip()
        self.settings["watch_container"] = self.watch_container_var.get()
        self.settings["watch_from_format"] = self.watch_from_var.get() or "auto"
        try:
            self.settings["watch_interval"] = max(1, int(float(self.watch_interval_var.get())))
        except ValueError:
            self.settings["watch_interval"] = 2
        self.settings["watch_delete_source"] = bool(self.watch_delete_var.get())
        self.settings["watch_overwrite"] = bool(self.watch_overwrite_var.get())
        self.settings["watch_autostart"] = bool(self.watch_autostart_var.get())

        self.settings.save()
        self._build_tools()
        self._apply_theme()
        self.status_var.set("设置已保存" + (f"｜FFmpeg：{self.tools.ffmpeg}" if self.tools
                                            else "｜仍未找到 FFmpeg"))
        messagebox.showinfo("设置", "设置已保存。", parent=self.root)


def main() -> int:
    _enable_dpi()
    root = tk.Tk()
    try:
        root.tk.call("tk", "scaling", 1.3)
    except tk.TclError:
        pass
    import tkinter.font as tkfont
    for name in ("TkDefaultFont", "TkTextFont", "TkHeadingFont", "TkMenuFont"):
        try:
            tkfont.nametofont(name).configure(size=10)
        except tk.TclError:
            pass
    App(root)
    root.mainloop()
    return 0
