"""命令行入口。"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from . import core
from .core import (
    COMPAT_NATIVE, COMPAT_REENCODE, COMPAT_UNIVERSAL, APP_NAME, APP_VERSION,
    ConvertOptions, Settings, Tools, convert, describe_media, describe_plan,
    extract_audio, probe,
)


def _tools(args) -> Tools:
    return Tools.discover(args.ffmpeg, args.ffprobe)


def _print(msg: str = "") -> None:
    print(msg, flush=True)


def cmd_probe(args) -> int:
    tools = _tools(args)
    for path in args.inputs:
        info = probe(path, tools)
        if args.json:
            _print(json.dumps({
                "path": info.path,
                "format": info.format_name,
                "duration": info.duration,
                "bitrate": info.bitrate,
                "size": info.size,
                "streams": [vars(s) for s in info.streams],
            }, ensure_ascii=False, indent=2))
            continue
        _print(f"文件：{info.path}")
        _print(f"容器：{info.format_name}（{info.format_long}）")
        _print(f"时长：{core.format_time(info.duration)}  体积：{info.size / 1048576:.1f} MB"
               f"  总码率：{info.bitrate // 1000 if info.bitrate else 0} kb/s")
        _print(f"流：{describe_media(info)}")
        for s in info.streams:
            extra = []
            if s.type == "video":
                extra.append(f"{s.width}x{s.height}")
            if s.type == "audio":
                extra.append(f"{s.channels}ch")
                if s.sample_rate:
                    extra.append(f"{s.sample_rate}Hz")
            if s.lang:
                extra.append(s.lang)
            _print(f"  #{s.index} {s.type:8s} {s.codec:12s} {' '.join(extra)}")
        _print()
    return 0


def cmd_convert(args) -> int:
    tools = _tools(args)
    settings = Settings()
    options = ConvertOptions(
        vcodec=args.vcodec,
        acodec=args.acodec,
        compat=args.compat or settings["compat"],
        crf=args.crf if args.crf is not None else settings["crf"],
        preset=args.preset or settings["preset"],
        vbitrate=args.vbitrate or "",
        abitrate=args.abitrate or settings["abitrate"],
        audio_tracks=args.audio_track,
        video_tracks=args.video_track,
        subtitles=args.subtitles,
        audio_from=args.audio_from,
        pcm=args.pcm or "",
        sample_rate=args.sample_rate or 0,
        channels=args.channels or 0,
        keep_bitrate=not args.no_keep_bitrate,
    )

    out = Path(args.output)
    if out.exists() and not (args.overwrite or args.yes):
        _print(f"输出已存在：{out}（加 -y 覆盖）")
        return 2
    if out.is_dir():
        _print(f"输出路径是目录：{out}")
        return 2

    info = probe(args.input, tools)
    _print(f"输入：{info.path}")
    _print(f"      容器 {info.format_name}｜时长 {core.format_time(info.duration)}"
           f"｜体积 {info.size / 1048576:.1f} MB")
    _print(f"      {describe_media(info)}")

    audio_info = None
    if options.audio_from:
        audio_info = probe(options.audio_from, tools)
        _print(f"音频源：{audio_info.path}（{describe_media(audio_info)}）")

    encoders = core.EncoderCache(tools)
    plan = core.build_plan(info, str(out), options, encoders, args.container, audio_info)
    _print()
    _print("转换计划：")
    for line in describe_plan(plan).splitlines()[1:]:
        _print(line)

    if args.dry_run:
        cmd = core.build_command(plan, str(info.path), tools, options)
        _print("\n命令：")
        _print("  " + " ".join(f'"{c}"' if " " in c else c for c in cmd))
        return 0

    _print()
    last = [-1.0]

    def on_progress(pct: float, speed: str) -> None:
        if pct >= 0 and int(pct) != int(last[0]):
            last[0] = pct
            sys.stdout.write(f"\r进度 {pct:6.2f}%  {speed}")
            sys.stdout.flush()

    try:
        convert(str(info.path), str(out), tools, options, args.container,
                on_progress=on_progress, on_log=(lambda s: _print(s)) if args.verbose else None)
    except RuntimeError as exc:
        _print()
        _print(str(exc))
        return 1
    _print()

    # 分离输出
    if args.split_audio:
        sp = Path(args.split_audio)
        if sp.exists() and not (args.overwrite or args.yes):
            _print(f"音频输出已存在：{sp}（加 -y 覆盖）")
            return 2
        _print(f"导出音频：{info.path} → {sp}")
        try:
            extract_audio(str(info.path), str(sp), tools, args.acodec,
                          args.abitrate or "192k", 0,
                          on_progress=on_progress)
        except RuntimeError as exc:
            _print(str(exc))
            return 1
        _print(f"音频完成：{sp}")

    size = Path(args.output).stat().st_size if Path(args.output).exists() else 0
    _print(f"完成：{args.output}（{size / 1048576:.1f} MB）")
    return 0


def cmd_audio(args) -> int:
    tools = _tools(args)
    info = probe(args.input, tools)
    if not info.has_audio:
        _print("输入没有音频流")
        return 1
    out = Path(args.output)
    if out.exists() and not (args.overwrite or args.yes):
        _print(f"输出已存在：{out}（加 -y 覆盖）")
        return 2
    codec = args.codec
    if codec == "auto":
        c = core.output_container(args.container, out)
        codec = core.CONTAINERS[c]["universal_audio"]
    _print(f"提取音频：{info.path} → {out}（{core.CODEC_LABELS.get(codec, codec)}）")
    try:
        extract_audio(str(info.path), str(out), tools, codec,
                      args.bitrate or "192k", args.track, container=args.container,
                      on_progress=lambda p, s: (
                          sys.stdout.write(f"\r进度 {p:6.2f}%  {s}"),
                          sys.stdout.flush()) if p >= 0 else None)
    except (RuntimeError, ValueError) as exc:
        _print()
        _print(str(exc))
        return 1
    _print()
    _print(f"完成：{out}")
    return 0


def _iter_inputs(paths, recursive: bool) -> list[Path]:
    exts = set(core.EXT_TO_CONTAINER)
    files: list[Path] = []
    for p in paths:
        path = Path(p)
        if path.is_dir():
            pattern = "**/*" if recursive else "*"
            for f in sorted(path.glob(pattern)):
                if f.is_file() and f.suffix.lower() in exts:
                    files.append(f)
        elif path.is_file():
            files.append(path)
    return files


def cmd_batch(args) -> int:
    tools = _tools(args)
    files = _iter_inputs(args.inputs, args.recursive)
    if not files:
        _print("没有找到可转换的文件")
        return 1
    target = args.to
    outdir = Path(args.outdir).resolve()
    outdir.mkdir(parents=True, exist_ok=True)
    ext = core.CONTAINERS[target]["exts"][0]
    settings = Settings()
    ok = fail = 0
    for i, f in enumerate(files, 1):
        dst = outdir / (f.stem + ext)
        if dst.exists() and not args.overwrite:
            _print(f"[{i}/{len(files)}] 跳过（已存在）{dst.name}")
            continue
        if dst.resolve() == f.resolve():
            _print(f"[{i}/{len(files)}] 跳过（源与目标相同）{f.name}")
            continue
        opts = ConvertOptions(compat=args.compat or settings["compat"],
                              crf=args.crf, preset=args.preset,
                              abitrate=args.abitrate)
        try:
            plan = convert(str(f), str(dst), tools, opts)
            _print(f"[{i}/{len(files)}] OK  {f.name} → {dst.name}")
            ok += 1
        except Exception as exc:  # noqa: BLE001 - 批量模式继续处理
            _print(f"[{i}/{len(files)}] 失败 {f.name}：{exc}")
            fail += 1
    _print(f"\n完成 {ok} 个，失败 {fail} 个")
    return 0 if fail == 0 else 1


def cmd_list(args) -> int:
    _print(f"{APP_NAME} 支持的目标容器：\n")
    for key, c in core.CONTAINERS.items():
        if c.get("decode_only"):
            _print(f"{key:6s} {c['label']}  [仅读取]")
            continue
        v = c["universal_video"] or "-"
        a = c["universal_audio"] or "-"
        _print(f"{key:6s} {c['label']}")
        _print(f"       通用组合：视频 {core.CODEC_LABELS.get(v, v)} + 音频 {core.CODEC_LABELS.get(a, a)}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--ffmpeg", help="ffmpeg 可执行文件路径")
    common.add_argument("--ffprobe", help="ffprobe 可执行文件路径")

    parser = argparse.ArgumentParser(
        prog="media-convert",
        description=f"{APP_NAME} {APP_VERSION} —— 音视频封装格式转换（FFmpeg 驱动）",
        parents=[common],
    )
    parser.add_argument("-V", "--version", action="version",
                        version=f"{APP_NAME} {APP_VERSION}")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("probe", parents=[common], help="查看媒体信息")
    p.add_argument("inputs", nargs="+")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_probe)

    p = sub.add_parser("convert", parents=[common], help="转换单个文件")
    p.add_argument("input")
    p.add_argument("-o", "--output", required=True)
    p.add_argument("--container", help="目标容器（默认按输出扩展名推断）")
    p.add_argument("--vcodec", default="auto",
                   help="视频编码：auto/copy/h264/hevc/av1/vp9/vp8/mpeg4/...")
    p.add_argument("--acodec", default="auto",
                   help="音频编码：auto/copy/aac/mp3/opus/flac/alac/ac3/pcm_s16le/...")
    p.add_argument("--compat", choices=[COMPAT_UNIVERSAL, COMPAT_NATIVE, COMPAT_REENCODE],
                   help="兼容策略：universal 最大兼容（默认）/native 尽量 copy/reencode 全部重编码")
    p.add_argument("--crf", type=int, help="视频质量（默认 20，越小越清晰）")
    p.add_argument("--preset", help="x264/x265 preset（默认 medium）")
    p.add_argument("--vbitrate", help="视频码率，如 4M")
    p.add_argument("--abitrate", help="音频码率，如 192k（默认 auto，跟随源码率）")
    p.add_argument("--pcm", choices=["s16le", "s24le", "s32le", "f32le"],
                   help="WAV/AIFF 输出位深（默认 s16le；源为 PCM 时自动保留原位深）")
    p.add_argument("--sample-rate", type=int, help="输出采样率，如 44100")
    p.add_argument("--channels", type=int, help="输出声道数，如 2")
    p.add_argument("--no-keep-bitrate", action="store_true",
                   help="转码时不沿用源码率，改用 CRF 质量模式")
    p.add_argument("--audio-track", default="all", help="保留哪些音轨：all 或序号（默认 all）")
    p.add_argument("--video-track", default="first", choices=["first", "all"])
    p.add_argument("--subtitles", default="auto", choices=["auto", "copy", "drop"],
                   help="字幕处理（默认 auto）")
    p.add_argument("--audio-from", help="用另一个文件的音频替换/合并")
    p.add_argument("--split-audio", help="额外导出独立音频文件（容器按该路径扩展名）")
    p.add_argument("--dry-run", action="store_true", help="只打印计划与命令")
    p.add_argument("-y", "--yes", action="store_true", help="不确认")
    p.add_argument("--overwrite", action="store_true", help="覆盖已存在的输出")
    p.add_argument("-v", "--verbose", action="store_true")
    p.set_defaults(func=cmd_convert)

    p = sub.add_parser("audio", parents=[common], help="提取/转换音频")
    p.add_argument("input")
    p.add_argument("-o", "--output", required=True)
    p.add_argument("--codec", default="auto", help="目标音频编码（默认按容器）")
    p.add_argument("--container", help="目标容器（默认按扩展名）")
    p.add_argument("--bitrate", help="音频码率，如 192k（默认 auto，跟随源码率）")
    p.add_argument("--track", type=int, default=0, help="音轨序号（默认 0）")
    p.add_argument("-y", "--yes", action="store_true")
    p.add_argument("--overwrite", action="store_true")
    p.set_defaults(func=cmd_audio)

    p = sub.add_parser("batch", parents=[common], help="批量转换")
    p.add_argument("inputs", nargs="+")
    p.add_argument("--to", required=True, help="目标容器，如 mkv/mp4/webm")
    p.add_argument("--outdir", required=True)
    p.add_argument("--recursive", action="store_true")
    p.add_argument("--compat", choices=[COMPAT_UNIVERSAL, COMPAT_NATIVE, COMPAT_REENCODE])
    p.add_argument("--crf", type=int, default=20)
    p.add_argument("--preset", default="medium")
    p.add_argument("--abitrate", default="192k")
    p.add_argument("--overwrite", action="store_true")
    p.set_defaults(func=cmd_batch)

    p = sub.add_parser("list", parents=[common], help="列出支持的格式")
    p.set_defaults(func=cmd_list)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (FileNotFoundError, ValueError) as exc:
        _print(f"错误：{exc}")
        return 1
    except KeyboardInterrupt:
        _print("\n已取消")
        return 130
