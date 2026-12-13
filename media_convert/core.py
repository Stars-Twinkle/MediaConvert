"""核心逻辑：格式矩阵、媒体探测、转换计划、FFmpeg 执行。

设计要点
--------
* 转换 = 尽可能 stream copy（不重编码，快且无损），容器或编码不兼容时才转码。
* "兼容优先"（compat="universal"）：只有编码属于该容器下最通用的组合时才 copy，
  否则转成通用编码，保证产物能被各平台/播放器/剪辑软件打开。
* 音视频可分别指定：视频容器与音频编码解耦，并支持分离输出。
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterable

APP_NAME = "MediaConvert"
APP_VERSION = "1.0.1"

# 无控制台打包（windowed）时，子进程默认会弹黑窗，统一禁止
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000) if os.name == "nt" else 0

# ---------------------------------------------------------------------------
# 容器矩阵
# ---------------------------------------------------------------------------
# video / audio : 容器可容纳的编码（用于判断能否 copy，以及转码目标是否合法）
# universal_*   : 该容器下兼容性最好的编码（"任何平台都能打开"的目标）
# universal_ok_*: 哪些编码 copy 过来仍算通用（命中即可直接 copy）
# decode_only   : 只能读取，不能作为输出容器

CONTAINERS: dict[str, dict] = {
    "mp4": {
        "muxer": "mp4",
        "exts": [".mp4", ".m4v", ".f4v"],
        "video": ["h264", "hevc", "av1", "mpeg4", "vp9", "mjpeg"],
        "audio": ["aac", "mp3", "ac3", "eac3", "alac", "opus", "flac"],
        "subs": ["mov_text", "webvtt"],
        "universal_video": "h264",
        "universal_audio": "aac",
        "universal_ok_video": ["h264"],
        "universal_ok_audio": ["aac"],
        "flags": ["-movflags", "+faststart"],
        "audio_only": False,
        "label": "MP4（最通用，网络传播首选）",
    },
    "m4a": {
        "muxer": "mp4",
        "exts": [".m4a"],
        "video": [],
        "audio": ["aac", "alac", "mp3", "ac3", "eac3", "opus", "flac"],
        "subs": [],
        "universal_video": "",
        "universal_audio": "aac",
        "universal_ok_video": [],
        "universal_ok_audio": ["aac", "alac"],
        "flags": ["-movflags", "+faststart"],
        "audio_only": True,
        "label": "M4A（AAC/ALAC 音频）",
    },
    "mkv": {
        "muxer": "matroska",
        "exts": [".mkv"],
        "video": ["h264", "hevc", "av1", "vp8", "vp9", "mpeg1video", "mpeg2video",
                  "mpeg4", "prores", "dnxhd", "theora", "vc1", "wmv2", "wmv3",
                  "mjpeg", "h263"],
        "audio": ["aac", "mp3", "ac3", "eac3", "dts", "truehd", "flac", "opus",
                  "vorbis", "alac", "wmav2", "pcm_s16le", "pcm_s24le", "pcm_f32le"],
        "subs": ["srt", "ass", "ssa", "webvtt", "mov_text", "subrip"],
        "universal_video": "h264",
        "universal_audio": "aac",
        "universal_ok_video": ["h264"],
        "universal_ok_audio": ["aac"],
        "flags": [],
        "audio_only": False,
        "label": "MKV（多音轨/字幕，高清收藏）",
    },
    "mka": {
        "muxer": "matroska",
        "exts": [".mka"],
        "video": [],
        "audio": ["aac", "mp3", "ac3", "eac3", "dts", "truehd", "flac", "opus",
                  "vorbis", "alac", "wmav2", "pcm_s16le", "pcm_s24le", "pcm_f32le"],
        "subs": [],
        "universal_video": "",
        "universal_audio": "flac",
        "universal_ok_video": [],
        "universal_ok_audio": ["flac", "aac", "mp3", "opus", "vorbis"],
        "flags": [],
        "audio_only": True,
        "label": "MKA（纯音频 Matroska）",
    },
    "webm": {
        "muxer": "webm",
        "exts": [".webm"],
        "video": ["vp8", "vp9", "av1"],
        "audio": ["opus", "vorbis"],
        "subs": ["webvtt"],
        "universal_video": "vp9",
        "universal_audio": "opus",
        "universal_ok_video": ["vp9", "vp8", "av1"],
        "universal_ok_audio": ["opus", "vorbis"],
        "flags": [],
        "audio_only": False,
        "label": "WebM（浏览器原生）",
    },
    "mov": {
        "muxer": "mov",
        "exts": [".mov", ".qt"],
        "video": ["h264", "hevc", "prores", "dnxhd", "mpeg4", "mjpeg", "h263", "av1"],
        "audio": ["aac", "alac", "mp3", "ac3", "eac3", "pcm_s16le", "pcm_s24le",
                  "pcm_s16be"],
        "subs": ["mov_text"],
        "universal_video": "h264",
        "universal_audio": "aac",
        "universal_ok_video": ["h264"],
        "universal_ok_audio": ["aac"],
        "flags": ["-movflags", "+faststart"],
        "audio_only": False,
        "label": "MOV（苹果生态/剪辑）",
    },
    "avi": {
        "muxer": "avi",
        "exts": [".avi"],
        "video": ["mpeg4", "mjpeg", "h264", "mpeg2video", "mpeg1video", "dvvideo",
                  "rawvideo", "msmpeg4v3"],
        "audio": ["mp3", "ac3", "pcm_s16le", "pcm_s16be", "aac", "wmav2"],
        "subs": [],
        "universal_video": "mpeg4",
        "universal_audio": "mp3",
        "universal_ok_video": ["mpeg4"],
        "universal_ok_audio": ["mp3"],
        "flags": [],
        "audio_only": False,
        "label": "AVI（老设备/兼容性好）",
    },
    "flv": {
        "muxer": "flv",
        "exts": [".flv"],
        "video": ["h264", "vp6a", "vp6f", "flv1"],
        "audio": ["aac", "mp3", "pcm_s16le", "adpcm_swf"],
        "subs": [],
        "universal_video": "h264",
        "universal_audio": "aac",
        "universal_ok_video": ["h264"],
        "universal_ok_audio": ["aac"],
        "flags": ["-flvflags", "add_keyframe_index"],
        "audio_only": False,
        "label": "FLV（直播/旧网站）",
    },
    "ts": {
        "muxer": "mpegts",
        "exts": [".ts", ".m2ts", ".mts"],
        "video": ["h264", "hevc", "mpeg2video", "mpeg1video", "av1"],
        "audio": ["aac", "mp2", "mp3", "ac3", "eac3", "dts", "opus", "flac"],
        "subs": [],
        "universal_video": "h264",
        "universal_audio": "aac",
        "universal_ok_video": ["h264"],
        "universal_ok_audio": ["aac", "mp2"],
        "flags": [],
        "audio_only": False,
        "label": "TS（广播电视/HLS 切片）",
    },
    "ogv": {
        "muxer": "ogg",
        "exts": [".ogv"],
        "video": ["theora"],
        "audio": ["vorbis", "opus", "flac", "speex"],
        "subs": [],
        "universal_video": "theora",
        "universal_audio": "vorbis",
        "universal_ok_video": ["theora"],
        "universal_ok_audio": ["vorbis", "opus"],
        "flags": [],
        "audio_only": False,
        "label": "OGV（开源视频）",
    },
    "ogg": {
        "muxer": "ogg",
        "exts": [".ogg", ".oga"],
        "video": [],
        "audio": ["vorbis", "opus", "flac", "speex"],
        "subs": [],
        "universal_video": "",
        "universal_audio": "vorbis",
        "universal_ok_video": [],
        "universal_ok_audio": ["vorbis", "opus", "flac"],
        "flags": [],
        "audio_only": True,
        "label": "OGG（开源音频）",
    },
    "wmv": {
        "muxer": "asf",
        "exts": [".wmv", ".asf"],
        "video": ["wmv1", "wmv2", "wmv3", "mpeg4"],
        "audio": ["wmav1", "wmav2", "mp3", "pcm_s16le", "aac"],
        "subs": [],
        "universal_video": "wmv2",
        "universal_audio": "wmav2",
        "universal_ok_video": ["wmv2"],
        "universal_ok_audio": ["wmav2"],
        "flags": [],
        "audio_only": False,
        "label": "WMV/ASF（Windows 生态）",
    },
    "3gp": {
        "muxer": "3gp",
        "exts": [".3gp", ".3g2"],
        "video": ["h263", "h264", "mpeg4"],
        "audio": ["aac", "amr_nb", "amr_wb"],
        "subs": [],
        "universal_video": "h264",
        "universal_audio": "aac",
        "universal_ok_video": ["h264"],
        "universal_ok_audio": ["aac"],
        "flags": [],
        "audio_only": False,
        "label": "3GP（老式手机）",
    },
    "mxf": {
        "muxer": "mxf",
        "exts": [".mxf"],
        "video": ["mpeg2video", "dnxhd", "prores", "h264"],
        "audio": ["pcm_s16le", "pcm_s24le"],
        "subs": [],
        "universal_video": "mpeg2video",
        "universal_audio": "pcm_s16le",
        "universal_ok_video": ["mpeg2video"],
        "universal_ok_audio": ["pcm_s16le"],
        "flags": [],
        "audio_only": False,
        "label": "MXF（专业广电）",
    },
    "mpg": {
        "muxer": "mpeg",
        "exts": [".mpg", ".mpeg", ".m2v"],
        "video": ["mpeg1video", "mpeg2video"],
        "audio": ["mp2", "mp3", "ac3", "pcm_s16be"],
        "subs": [],
        "universal_video": "mpeg2video",
        "universal_audio": "mp2",
        "universal_ok_video": ["mpeg2video"],
        "universal_ok_audio": ["mp2"],
        "flags": [],
        "audio_only": False,
        "label": "MPG（MPEG-1/2 节目流）",
    },
    "vob": {
        "muxer": "vob",
        "exts": [".vob"],
        "video": ["mpeg1video", "mpeg2video"],
        "audio": ["mp2", "ac3", "pcm_s16be"],
        "subs": [],
        "universal_video": "mpeg2video",
        "universal_audio": "ac3",
        "universal_ok_video": ["mpeg2video"],
        "universal_ok_audio": ["ac3"],
        "flags": [],
        "audio_only": False,
        "label": "VOB（DVD）",
    },
    # ---- 音频 ----
    "wav": {
        "muxer": "wav",
        "exts": [".wav", ".wave"],
        "video": [],
        "audio": ["pcm_s16le", "pcm_s24le", "pcm_s32le", "pcm_f32le", "adpcm_ms"],
        "subs": [],
        "universal_video": "",
        "universal_audio": "pcm_s16le",
        "universal_ok_video": [],
        "universal_ok_audio": ["pcm_s16le", "pcm_s24le", "pcm_s32le", "pcm_f32le"],
        "flags": [],
        "audio_only": True,
        "label": "WAV（未压缩 PCM）",
    },
    "mp3": {
        "muxer": "mp3",
        "exts": [".mp3"],
        "video": [],
        "audio": ["mp3"],
        "subs": [],
        "universal_video": "",
        "universal_audio": "mp3",
        "universal_ok_video": [],
        "universal_ok_audio": ["mp3"],
        "flags": ["-id3v2_version", "3"],
        "audio_only": True,
        "label": "MP3",
    },
    "flac": {
        "muxer": "flac",
        "exts": [".flac"],
        "video": [],
        "audio": ["flac"],
        "subs": [],
        "universal_video": "",
        "universal_audio": "flac",
        "universal_ok_video": [],
        "universal_ok_audio": ["flac"],
        "flags": [],
        "audio_only": True,
        "label": "FLAC（无损）",
    },
    "opus": {
        "muxer": "opus",
        "exts": [".opus"],
        "video": [],
        "audio": ["opus"],
        "subs": [],
        "universal_video": "",
        "universal_audio": "opus",
        "universal_ok_video": [],
        "universal_ok_audio": ["opus"],
        "flags": [],
        "audio_only": True,
        "label": "Opus（低码率最优）",
    },
    "aac": {
        "muxer": "adts",
        "exts": [".aac"],
        "video": [],
        "audio": ["aac"],
        "subs": [],
        "universal_video": "",
        "universal_audio": "aac",
        "universal_ok_video": [],
        "universal_ok_audio": ["aac"],
        "flags": [],
        "audio_only": True,
        "label": "AAC（ADTS）",
    },
    "wma": {
        "muxer": "asf",
        "exts": [".wma"],
        "video": [],
        "audio": ["wmav1", "wmav2"],
        "subs": [],
        "universal_video": "",
        "universal_audio": "wmav2",
        "universal_ok_video": [],
        "universal_ok_audio": ["wmav2"],
        "flags": [],
        "audio_only": True,
        "label": "WMA",
    },
    "amr": {
        "muxer": "amr",
        "exts": [".amr"],
        "video": [],
        "audio": ["amr_nb"],
        "subs": [],
        "universal_video": "",
        "universal_audio": "amr_nb",
        "universal_ok_video": [],
        "universal_ok_audio": ["amr_nb"],
        "flags": [],
        "audio_only": True,
        "label": "AMR（语音）",
    },
    "aiff": {
        "muxer": "aiff",
        "exts": [".aiff", ".aif"],
        "video": [],
        "audio": ["pcm_s16be", "pcm_s24be"],
        "subs": [],
        "universal_video": "",
        "universal_audio": "pcm_s16be",
        "universal_ok_video": [],
        "universal_ok_audio": ["pcm_s16be", "pcm_s24be"],
        "flags": [],
        "audio_only": True,
        "label": "AIFF（苹果未压缩）",
    },
    # ---- 只读 ----
    "rm": {
        "muxer": None,
        "exts": [".rm", ".rmvb"],
        "video": ["rv10", "rv20", "rv30", "rv40"],
        "audio": ["cook", "ra_144", "ra_288", "aac", "ac3"],
        "subs": [],
        "universal_video": "",
        "universal_audio": "",
        "universal_ok_video": [],
        "universal_ok_audio": [],
        "flags": [],
        "audio_only": False,
        "decode_only": True,
        "label": "RM/RMVB（仅可读取）",
    },
    "ape": {
        "muxer": None,
        "exts": [".ape"],
        "video": [],
        "audio": ["ape"],
        "subs": [],
        "universal_video": "",
        "universal_audio": "",
        "universal_ok_video": [],
        "universal_ok_audio": [],
        "flags": [],
        "audio_only": True,
        "decode_only": True,
        "label": "APE（仅可读取）",
    },
    "dsf": {
        "muxer": None,
        "exts": [".dsf", ".dff"],
        "video": [],
        "audio": ["dsd_lsbf", "dsd_msbf"],
        "subs": [],
        "universal_video": "",
        "universal_audio": "",
        "universal_ok_video": [],
        "universal_ok_audio": [],
        "flags": [],
        "audio_only": True,
        "decode_only": True,
        "label": "DSD（仅可读取）",
    },
}

EXT_TO_CONTAINER: dict[str, str] = {}
for _key, _c in CONTAINERS.items():
    for _e in _c["exts"]:
        EXT_TO_CONTAINER[_e] = _key

# 编码 -> 首选 FFmpeg 编码器
VIDEO_ENCODERS: dict[str, list[str]] = {
    "h264": ["libx264"],
    "hevc": ["libx265"],
    "av1": ["libsvtav1", "libaom-av1"],
    "vp9": ["libvpx-vp9"],
    "vp8": ["libvpx"],
    "mpeg4": ["mpeg4"],
    "mpeg2video": ["mpeg2video"],
    "mpeg1video": ["mpeg1video"],
    "prores": ["prores"],
    "dnxhd": ["dnxhd"],
    "theora": ["libtheora"],
    "wmv1": ["wmv1"],
    "wmv2": ["wmv2"],
    "h263": ["h263"],
    "mjpeg": ["mjpeg"],
    "rawvideo": ["rawvideo"],
}

AUDIO_ENCODERS: dict[str, list[str]] = {
    "aac": ["aac"],
    "mp3": ["libmp3lame"],
    "opus": ["libopus"],
    "vorbis": ["libvorbis"],
    "flac": ["flac"],
    "alac": ["alac"],
    "ac3": ["ac3"],
    "eac3": ["eac3"],
    "mp2": ["mp2"],
    "wmav1": ["wmav1"],
    "wmav2": ["wmav2"],
    "amr_nb": ["libopencore_amrnb"],
    "pcm_s16le": ["pcm_s16le"],
    "pcm_s24le": ["pcm_s24le"],
    "pcm_s16be": ["pcm_s16be"],
    "pcm_s24be": ["pcm_s24be"],
    "pcm_s32le": ["pcm_s32le"],
    "pcm_f32le": ["pcm_f32le"],
}

CODEC_LABELS = {
    "h264": "H.264 / AVC", "hevc": "H.265 / HEVC", "av1": "AV1", "vp9": "VP9",
    "vp8": "VP8", "mpeg4": "MPEG-4 Part 2", "mpeg2video": "MPEG-2",
    "mpeg1video": "MPEG-1", "prores": "Apple ProRes", "dnxhd": "Avid DNxHD/HR",
    "theora": "Theora", "wmv2": "WMV2", "wmv1": "WMV1", "wmv3": "WMV3/VC-1",
    "vc1": "VC-1", "h263": "H.263", "mjpeg": "Motion JPEG", "rawvideo": "Raw",
    "aac": "AAC", "mp3": "MP3", "opus": "Opus", "vorbis": "Vorbis",
    "flac": "FLAC", "alac": "ALAC", "ac3": "AC-3", "eac3": "E-AC-3",
    "mp2": "MP2", "dts": "DTS", "truehd": "TrueHD", "wmav1": "WMAv1",
    "wmav2": "WMAv2", "amr_nb": "AMR-NB", "pcm_s16le": "PCM 16-bit LE",
    "pcm_s24le": "PCM 24-bit LE", "pcm_s16be": "PCM 16-bit BE",
    "pcm_s24be": "PCM 24-bit BE", "pcm_f32le": "PCM 32-bit float",
}

# 全局兼容策略
COMPAT_UNIVERSAL = "universal"   # 默认：保证最大兼容
COMPAT_NATIVE = "native"         # 容器支持即 copy，保留原编码
COMPAT_REENCODE = "reencode"     # 全部重编码


# ---------------------------------------------------------------------------
# 工具定位
# ---------------------------------------------------------------------------

def _candidate_dirs() -> list[Path]:
    here = Path(__file__).resolve().parent
    dirs = [
        Path(sys.executable).parent,          # exe 所在目录
        here,                                  # 源码目录
        here.parent,
        here.parent.parent,
        here.parent / "bin",
        here.parent.parent / ".tools" / "ffmpeg" / "bin",
    ]
    if getattr(sys, "_MEIPASS", None):        # PyInstaller onefile 解包目录
        dirs.insert(0, Path(sys._MEIPASS))
    return dirs


def find_tool(name: str, override: str | None = None) -> str:
    """定位 ffmpeg / ffprobe，找不到时抛 FileNotFoundError。"""
    if override:
        p = Path(override)
        if p.is_file():
            return str(p)
        raise FileNotFoundError(f"指定的 {name} 不存在：{override}")

    for env in (f"MEDIA_CONVERT_{name.upper()}", name.upper()):
        val = os.environ.get(env)
        if val and Path(val).is_file():
            return val

    exe = f"{name}.exe" if os.name == "nt" else name
    for d in _candidate_dirs():
        for cand in (d / exe, d / "ffmpeg" / "bin" / exe):
            try:
                if cand.is_file():
                    return str(cand)
            except OSError:
                continue

    found = shutil.which(name)
    if found:
        return found

    raise FileNotFoundError(
        f"未找到 {name}。请安装 FFmpeg 并加入 PATH，"
        f"或用 --ffmpeg / --ffprobe 指定路径，或设置环境变量 MEDIA_CONVERT_{name.upper()}。"
    )


@dataclass
class Tools:
    ffmpeg: str
    ffprobe: str | None = None

    @classmethod
    def discover(cls, ffmpeg: str | None = None, ffprobe: str | None = None) -> "Tools":
        ff = find_tool("ffmpeg", ffmpeg)
        try:
            fp = find_tool("ffprobe", ffprobe)
        except FileNotFoundError:
            if ffprobe:
                raise
            fp = None
        return cls(ff, fp)


# ---------------------------------------------------------------------------
# 探测
# ---------------------------------------------------------------------------

@dataclass
class StreamInfo:
    index: int
    type: str                 # video / audio / subtitle / attachment / data
    codec: str
    width: int = 0
    height: int = 0
    channels: int = 0
    sample_rate: int = 0
    bits: int = 0             # 位深（PCM/FLAC 等）
    bitrate: int = 0
    lang: str = ""
    title: str = ""
    default: bool = False
    attached_pic: bool = False


@dataclass
class MediaInfo:
    path: str
    format_name: str
    format_long: str
    duration: float
    bitrate: int
    size: int
    streams: list[StreamInfo] = field(default_factory=list)

    @property
    def videos(self) -> list[StreamInfo]:
        return [s for s in self.streams if s.type == "video" and not s.attached_pic]

    @property
    def audios(self) -> list[StreamInfo]:
        return [s for s in self.streams if s.type == "audio"]

    @property
    def subtitles(self) -> list[StreamInfo]:
        return [s for s in self.streams if s.type == "subtitle"]

    @property
    def has_video(self) -> bool:
        return bool(self.videos)

    @property
    def has_audio(self) -> bool:
        return bool(self.audios)


def _to_int(v) -> int:
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return 0


def _to_float(v) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def _probe_ffprobe(p: Path, tools: Tools) -> MediaInfo:
    cmd = [tools.ffprobe, "-v", "error", "-print_format", "json",
           "-show_format", "-show_streams", str(p)]
    proc = subprocess.run(cmd, capture_output=True, text=True,
                          encoding="utf-8", errors="replace",
                          creationflags=_NO_WINDOW)
    if proc.returncode != 0:
        raise RuntimeError(f"ffprobe 读取失败：{proc.stderr.strip()[:500]}")
    try:
        data = json.loads(proc.stdout or "{}")
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"ffprobe 输出解析失败：{exc}") from exc

    fmt = data.get("format", {})
    info = MediaInfo(
        path=str(p),
        format_name=fmt.get("format_name", ""),
        format_long=fmt.get("format_long_name", ""),
        duration=_to_float(fmt.get("duration")),
        bitrate=_to_int(fmt.get("bit_rate")),
        size=_to_int(fmt.get("size")) or p.stat().st_size,
    )

    for s in data.get("streams", []):
        stype = s.get("codec_type", "")
        tags = s.get("tags") or {}
        disp = s.get("disposition") or {}
        info.streams.append(StreamInfo(
            index=_to_int(s.get("index")),
            type=stype,
            codec=s.get("codec_name") or "unknown",
            width=_to_int(s.get("width")),
            height=_to_int(s.get("height")),
            channels=_to_int(s.get("channels")),
            sample_rate=_to_int(s.get("sample_rate")),
            bits=_to_int(s.get("bits_per_raw_sample")) or _to_int(s.get("bits_per_sample")),
            bitrate=_to_int(s.get("bit_rate")),
            lang=tags.get("language", ""),
            title=tags.get("title", ""),
            default=bool(disp.get("default")),
            attached_pic=bool(disp.get("attached_pic")),
        ))
    return info


_STREAM_RE = re.compile(
    r"Stream #0:(\d+)(?:\[[^\]]*\])?(?:\((?P<lang>[^)]*)\))?\s*:\s*"
    r"(?P<type>Video|Audio|Subtitle|Data|Attachment)\s*:\s*(?P<codec>[A-Za-z0-9_]+)")
_DURATION_RE = re.compile(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)")
_TOTAL_BITRATE_RE = re.compile(r"Duration:.*?bitrate:\s*(\d+)\s*kb/s")
_FORMAT_RE = re.compile(r"Input #0,\s*([^,\n]+)")
_CHANNEL_MAP = {"mono": 1, "stereo": 2, "2.1": 3, "3.0": 3, "4.0": 4,
                "quad": 4, "5.0": 5, "5.1": 6, "6.1": 7, "7.1": 8}
_TYPE_MAP = {"Video": "video", "Audio": "audio", "Subtitle": "subtitle",
             "Data": "data", "Attachment": "attachment"}


def _probe_ffmpeg(p: Path, tools: Tools) -> MediaInfo:
    """没有 ffprobe 时，从 `ffmpeg -i` 的 stderr 解析媒体信息。"""
    proc = subprocess.run([tools.ffmpeg, "-hide_banner", "-i", str(p)],
                          capture_output=True, text=True,
                          encoding="utf-8", errors="replace",
                          creationflags=_NO_WINDOW)
    text = (proc.stderr or "") + "\n" + (proc.stdout or "")
    info = MediaInfo(path=str(p), format_name="", format_long="",
                     duration=0.0, bitrate=0, size=p.stat().st_size)

    m = _FORMAT_RE.search(text)
    if m:
        info.format_name = m.group(1).strip()
    m = _DURATION_RE.search(text)
    if m:
        info.duration = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    m = _TOTAL_BITRATE_RE.search(text)
    if m:
        info.bitrate = int(m.group(1)) * 1000

    for line in text.splitlines():
        if "Stream #0:" not in line:
            continue
        sm = _STREAM_RE.search(line)
        if not sm:
            continue
        stype = _TYPE_MAP.get(sm.group("type"), "data")
        rest = line[sm.end():]
        s = StreamInfo(index=len(info.streams), type=stype,
                       codec=sm.group("codec"), lang=sm.group("lang") or "")
        if stype == "video":
            rm = re.search(r"(?<![\w.])([1-9]\d{1,4})x([1-9]\d{1,4})(?=[\s,\]]|$)", rest)
            if rm:
                s.width, s.height = int(rm.group(1)), int(rm.group(2))
            if "attached pic" in rest:
                s.attached_pic = True
        elif stype == "audio":
            rm = re.search(r"(\d+) Hz", rest)
            if rm:
                s.sample_rate = int(rm.group(1))
            bm = re.search(r"\bs(16|24|32)\b", rest)
            if bm:
                s.bits = int(bm.group(1))
            bm2 = re.search(r"\((\d+) bit\)", rest)
            if bm2:
                s.bits = int(bm2.group(1))
            cm = re.search(r"\b(mono|stereo|quad|\d+\.\d|\d+ channels)\b", rest)
            if cm:
                val = cm.group(1)
                s.channels = _CHANNEL_MAP.get(val, 0)
                if not s.channels and val.endswith("channels"):
                    s.channels = int(val.split()[0])
        bm = re.search(r"(\d+) kb/s", rest)
        if bm:
            s.bitrate = int(bm.group(1)) * 1000
        if "(default)" in rest:
            s.default = True
        info.streams.append(s)

    if not info.streams:
        raise RuntimeError(f"无法识别媒体格式（可能已损坏或不是音视频文件）：{p}")
    return info


def probe(path: str | os.PathLike, tools: Tools) -> MediaInfo:
    """读取媒体信息：优先 ffprobe（JSON，精确），否则回退到 ffmpeg 解析。"""
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(f"输入文件不存在：{p}")
    if tools.ffprobe:
        try:
            return _probe_ffprobe(p, tools)
        except RuntimeError:
            pass
    return _probe_ffmpeg(p, tools)


# ---------------------------------------------------------------------------
# 容器 / 编码解析
# ---------------------------------------------------------------------------

def container_for(path_or_name: str) -> str:
    """按扩展名或容器名解析容器键。"""
    key = path_or_name.lower().lstrip(".")
    if key in CONTAINERS:
        return key
    ext = "." + key
    if ext in EXT_TO_CONTAINER:
        return EXT_TO_CONTAINER[ext]
    raise ValueError(f"无法识别的容器/扩展名：{path_or_name}")


def container_from_path(path: str | os.PathLike) -> str:
    return container_for(Path(path).suffix)


def output_container(container: str | None, out_path: str | os.PathLike) -> str:
    if container:
        return container_for(container)
    suffix = Path(out_path).suffix
    if not suffix:
        raise ValueError(f"无法从输出路径推断容器，请用 --container 指定：{out_path}")
    return container_from_path(out_path)


def _encoder_available(encoders: set[str], names: Iterable[str]) -> str | None:
    for n in names:
        if n in encoders:
            return n
    return None


class EncoderCache:
    """缓存 ffmpeg 可用编码器列表。"""

    def __init__(self, tools: Tools):
        self.tools = tools
        self._encoders: set[str] | None = None

    def encoders(self) -> set[str]:
        if self._encoders is None:
            out = subprocess.run([self.tools.ffmpeg, "-hide_banner", "-encoders"],
                                 capture_output=True, text=True,
                                 encoding="utf-8", errors="replace",
                                 creationflags=_NO_WINDOW)
            names: set[str] = set()
            for line in (out.stdout or "").splitlines():
                m = re.match(r"^\s*[VAS][\w.]*\s+(\S+)", line)
                if m:
                    names.add(m.group(1))
            self._encoders = names
        return self._encoders

    def pick_video(self, codec: str) -> str | None:
        return _encoder_available(self.encoders(), VIDEO_ENCODERS.get(codec, []))

    def pick_audio(self, codec: str) -> str | None:
        return _encoder_available(self.encoders(), AUDIO_ENCODERS.get(codec, []))


# ---------------------------------------------------------------------------
# 转换计划
# ---------------------------------------------------------------------------

@dataclass
class Action:
    """单条流的处理决定。"""
    kind: str            # video / audio / subtitle
    source_index: int    # 输入流序号（ffprobe 的 index）
    source_codec: str
    map_label: str       # 例如 0:v:0、1:a:0
    copy: bool
    codec: str           # copy 时等于 source_codec
    encoder: str | None = None
    params: list[str] = field(default_factory=list)

    def describe(self) -> str:
        if self.copy:
            return f"copy（{CODEC_LABELS.get(self.source_codec, self.source_codec)}）"
        return f"转码 {CODEC_LABELS.get(self.source_codec, self.source_codec)} → {CODEC_LABELS.get(self.codec, self.codec)}"


@dataclass
class ConvertOptions:
    vcodec: str = "auto"          # auto / copy / 具体编码
    acodec: str = "auto"
    compat: str = COMPAT_UNIVERSAL
    crf: int = 20
    preset: str = "medium"
    vbitrate: str = ""
    abitrate: str = "auto"        # auto = 跟随源码率；也可固定 192k 等
    audio_tracks: str = "all"     # all / 序号
    video_tracks: str = "first"   # first / all
    subtitles: str = "auto"       # auto / drop / copy
    keep_metadata: bool = True
    audio_from: str | None = None
    pcm: str = ""                 # WAV/AIFF 输出位深：s16le / s24le / s32le / f32le
    sample_rate: int = 0          # 0 = 保持原样
    channels: int = 0             # 0 = 保持原样
    keep_bitrate: bool = True     # 转码时沿用源码率（False 则用 CRF / 固定码率）
    ffmpeg_extra: list[str] = field(default_factory=list)


@dataclass
class Plan:
    container: str
    muxer: str
    out_path: str
    video: list[Action]
    audio: list[Action]
    subs: list[Action]
    flags: list[str]
    warnings: list[str]
    duration: float

    @property
    def needs_encode(self) -> bool:
        return any(not a.copy for a in self.video + self.audio)


def _kbps(bitrate: int) -> str:
    """把 bps 转成 ffmpeg 的 kbps 参数值，0 表示无可用码率。"""
    if bitrate <= 0:
        return ""
    return f"{max(1, round(bitrate / 1000))}k"


def _video_params(codec: str, o: ConvertOptions, src_br: int = 0) -> list[str]:
    bitrate = (_kbps(src_br) if o.keep_bitrate and src_br > 0 else "") or o.vbitrate
    if codec == "h264":
        if bitrate:
            return ["-b:v", bitrate, "-preset", o.preset]
        return ["-crf", str(o.crf), "-preset", o.preset]
    if codec == "hevc":
        tag = ["-tag:v", "hvc1"]
        if bitrate:
            return ["-b:v", bitrate, "-preset", o.preset] + tag
        return ["-crf", str(o.crf), "-preset", o.preset] + tag
    if codec == "av1":
        if bitrate:
            return ["-b:v", bitrate, "-preset", "6"]
        return ["-crf", str(min(63, o.crf + 10)), "-preset", "6"]
    if codec == "vp9":
        if bitrate:
            return ["-b:v", bitrate, "-row-mt", "1", "-cpu-used", "2", "-deadline", "good"]
        return ["-crf", str(min(63, o.crf + 8)), "-b:v", "0", "-row-mt", "1",
                "-cpu-used", "2", "-deadline", "good"]
    if codec == "vp8":
        return ["-crf", "10", "-b:v", bitrate or "2M"]
    if codec in ("mpeg4", "mpeg2video", "mpeg1video", "mjpeg"):
        return ["-q:v", "3"]
    if codec == "prores":
        return ["-profile:v", "3"]
    if codec == "dnxhd":
        return ["-profile:v", "dnxhr_hq"]
    if codec == "theora":
        return ["-q:v", "7"]
    if codec in ("wmv2", "h263", "msmpeg4v3"):
        return ["-b:v", bitrate or o.vbitrate or "4M"]
    if codec == "rawvideo":
        return ["-pix_fmt", "yuv420p"]
    return []


_AUDIO_MAX_KBPS = {
    "aac": 512, "mp3": 320, "opus": 512, "wmav2": 192,
    "ac3": 640, "eac3": 1536, "mp2": 384,
}


def _clamp_bitrate(value: str, codec: str) -> str:
    """把超出编码器上限的码率压到上限，避免 ffmpeg 报错。"""
    limit = _AUDIO_MAX_KBPS.get(codec)
    if not limit:
        return value
    try:
        kbps = int(value.rstrip("k"))
    except ValueError:
        return value
    return f"{limit}k" if kbps > limit else value


def _audio_params(codec: str, o: ConvertOptions, src_br: int = 0) -> list[str]:
    """音频参数：abitrate 为 auto 时跟随源码率，否则用指定值。"""
    follow = ""
    if o.abitrate in ("", "auto"):
        if src_br > 0:
            follow = _kbps(src_br)
    else:
        follow = o.abitrate

    if codec == "aac":
        params = ["-b:a", _clamp_bitrate(follow or "192k", codec)]
    elif codec == "mp3":
        params = ["-b:a", _clamp_bitrate(follow or "192k", codec)]
    elif codec == "opus":
        params = ["-b:a", _clamp_bitrate(follow or "192k", codec), "-vbr", "on"]
    elif codec == "vorbis":
        params = ["-q:a", "5"]
    elif codec == "flac":
        params = ["-compression_level", "8"]
    elif codec == "alac":
        params = []
    elif codec == "ac3":
        params = ["-b:a", _clamp_bitrate(follow or "448k", codec)]
    elif codec == "eac3":
        params = ["-b:a", _clamp_bitrate(follow or "448k", codec)]
    elif codec == "mp2":
        params = ["-b:a", _clamp_bitrate(follow or "384k", codec)]
    elif codec == "wmav2":
        params = ["-b:a", _clamp_bitrate(follow or "192k", codec)]
    elif codec == "amr_nb":
        return ["-ar", "8000", "-ac", "1", "-b:a", "12.2k"]
    elif codec.startswith("pcm"):
        params = []
    else:
        params = []
    if o.sample_rate > 0:
        params += ["-ar", str(o.sample_rate)]
    if o.channels > 0:
        params += ["-ac", str(o.channels)]
    return params


def _choose_target(codec_pref: str, source_codec: str, allowed: list[str],
                   universal: str, universal_ok: list[str], compat: str,
                   encoders: EncoderCache, kind: str) -> tuple[bool, str, str | None, list[str]]:
    """返回 (是否 copy, 目标编码, 编码器, 参数)。"""
    # 显式 copy
    if codec_pref == "copy":
        if source_codec not in allowed:
            raise ValueError(f"{source_codec} 无法直接放入目标容器（支持：{', '.join(allowed)}）")
        return True, source_codec, None, []

    # 显式编码
    if codec_pref not in ("auto", ""):
        target = codec_pref
        if target not in allowed:
            raise ValueError(f"目标容器不支持编码 {target}（支持：{', '.join(allowed)}）")
        if source_codec == target and compat != COMPAT_REENCODE:
            return True, target, None, []
        enc = encoders.pick_video(target) if kind == "video" else encoders.pick_audio(target)
        if not enc:
            raise ValueError(f"当前 FFmpeg 缺少 {target} 编码器，无法转码")
        return False, target, enc, []

    # auto：按兼容策略决定
    if compat == COMPAT_REENCODE:
        copy_ok = False
    elif compat == COMPAT_NATIVE:
        copy_ok = source_codec in allowed
    else:  # universal
        copy_ok = source_codec in allowed and source_codec in universal_ok

    if copy_ok:
        return True, source_codec, None, []

    target = universal if universal in allowed else (allowed[0] if allowed else "")
    if not target:
        raise ValueError("目标容器没有可用的编码")
    enc = encoders.pick_video(target) if kind == "video" else encoders.pick_audio(target)
    if not enc:
        raise ValueError(f"当前 FFmpeg 缺少 {target} 编码器，无法转码")
    return False, target, enc, []


LOSSLESS_AUDIO_SOURCES = {"flac", "alac", "wavpack", "ape", "truehd", "mlp", "tta"}
LOSSLESS_TARGETS = {
    "flac": "flac",
    "m4a": "alac",
    "mp4": "alac",
    "mkv": "flac",
    "mka": "flac",
    "ogg": "flac",
    "mxf": "pcm_s16le",
}


def _pcm_for_bits(bits: int, container: str) -> str:
    allowed = CONTAINERS[container]["audio"]
    if container in ("aiff", "mov"):
        want = "pcm_s24be" if bits > 16 else "pcm_s16be"
        if want not in allowed:
            want = "pcm_s24le" if bits > 16 else "pcm_s16le"
    else:
        want = "pcm_s24le" if bits > 16 else "pcm_s16le"
    return want if want in allowed else CONTAINERS[container]["universal_audio"]


def _lossless_target(container: str, bits: int) -> str | None:
    """无损源优先选择目标容器的无损编码，尽量不降质。"""
    if container in ("wav", "aiff"):
        return _pcm_for_bits(bits, container)
    target = LOSSLESS_TARGETS.get(container)
    if target and target in CONTAINERS[container]["audio"]:
        return target
    return None


def build_plan(info: MediaInfo, out_path: str, options: ConvertOptions,
               encoders: EncoderCache, container: str | None = None,
               audio_source: MediaInfo | None = None) -> Plan:
    key = output_container(container, out_path)
    c = CONTAINERS[key]
    if c.get("decode_only") or not c.get("muxer"):
        raise ValueError(f"{c['label']} 只能读取，不能作为输出格式")
    warnings: list[str] = []

    if c.get("audio_only") and info.has_video and not options.audio_from:
        warnings.append("目标为纯音频容器，将丢弃视频流")

    # ---- 视频 ----
    video_actions: list[Action] = []
    if not c.get("audio_only") and info.videos:
        if options.video_tracks == "all":
            selected = info.videos
        else:
            selected = info.videos[:1]
        for vi, st in enumerate(selected):
            copy, target, enc, _ = _choose_target(
                options.vcodec, st.codec, c["video"], c["universal_video"],
                c["universal_ok_video"], options.compat, encoders, "video")
            video_actions.append(Action(
                kind="video", source_index=st.index, source_codec=st.codec,
                map_label=f"0:v:{vi}", copy=copy, codec=target, encoder=enc,
                params=[] if copy else _video_params(target, options, st.bitrate)))

    # ---- 音频 ----
    audio_actions: list[Action] = []
    src_for_audio = audio_source or info
    src_label = "1" if audio_source else "0"
    src_infos = src_for_audio.audios
    if src_infos:
        if options.audio_tracks == "all":
            chosen = list(enumerate(src_infos))
        else:
            try:
                idx = int(options.audio_tracks)
            except ValueError as exc:
                raise ValueError(f"--audio-track 取值无效：{options.audio_tracks}") from exc
            if idx < 0 or idx >= len(src_infos):
                raise ValueError(f"音轨序号越界：{idx}（共 {len(src_infos)} 条）")
            chosen = [(idx, src_infos[idx])]

        audio_pref = options.acodec
        if options.pcm and key in ("wav", "aiff"):
            audio_pref = f"pcm_{options.pcm}"

        for pos, (src_idx, st) in enumerate(chosen):
            copy, target, enc, _ = _choose_target(
                audio_pref, st.codec, c["audio"], c["universal_audio"],
                c["universal_ok_audio"], options.compat, encoders, "audio")
            if (not copy and audio_pref == "auto"
                    and options.compat != COMPAT_REENCODE
                    and st.codec in LOSSLESS_AUDIO_SOURCES):
                lossless = _lossless_target(key, st.bits)
                if lossless and lossless != target:
                    alt = encoders.pick_audio(lossless)
                    if alt:
                        target, enc = lossless, alt
            audio_actions.append(Action(
                kind="audio", source_index=st.index, source_codec=st.codec,
                map_label=f"{src_label}:a:{src_idx}", copy=copy, codec=target,
                encoder=enc, params=[] if copy else _audio_params(target, options, st.bitrate)))

    if not video_actions and not audio_actions:
        raise ValueError("输入既没有可用的视频流也没有音频流")

    # ---- 字幕 ----
    sub_actions: list[Action] = []
    text_subs = {"subrip", "srt", "ass", "ssa", "webvtt", "mov_text", "text"}
    if options.subtitles != "drop" and info.subtitles:
        if not c["subs"]:
            warnings.append(f"目标容器不支持字幕，{len(info.subtitles)} 条字幕已忽略")
        else:
            for si, st in enumerate(info.subtitles):
                codec = st.codec
                if codec in c["subs"]:
                    sub_actions.append(Action(
                        kind="subtitle", source_index=st.index, source_codec=codec,
                        map_label=f"0:s:{si}", copy=True, codec=codec))
                elif codec in text_subs and "mov_text" in c["subs"]:
                    sub_actions.append(Action(
                        kind="subtitle", source_index=st.index, source_codec=codec,
                        map_label=f"0:s:{si}", copy=False, codec="mov_text",
                        encoder="mov_text"))
                else:
                    warnings.append(f"字幕 {codec} 无法放入 {key}，已忽略")

    return Plan(container=key, muxer=c["muxer"], out_path=str(out_path),
                video=video_actions, audio=audio_actions, subs=sub_actions,
                flags=list(c["flags"]), warnings=warnings,
                duration=info.duration)


# ---------------------------------------------------------------------------
# 命令构建与执行
# ---------------------------------------------------------------------------

def build_command(plan: Plan, src: str, tools: Tools, options: ConvertOptions) -> list[str]:
    cmd = [tools.ffmpeg, "-hide_banner", "-nostdin", "-y", "-loglevel", "warning",
           "-progress", "pipe:1", "-nostats"]
    cmd += ["-i", str(src)]
    if options.audio_from:
        cmd += ["-i", str(options.audio_from)]

    for a in plan.video:
        cmd += ["-map", a.map_label]
    for a in plan.audio:
        cmd += ["-map", a.map_label]
    for a in plan.subs:
        cmd += ["-map", a.map_label]

    for i, a in enumerate(plan.video):
        cmd += [f"-c:v:{i}", "copy" if a.copy else a.encoder]
        if not a.copy:
            cmd += a.params

    for i, a in enumerate(plan.audio):
        cmd += [f"-c:a:{i}", "copy" if a.copy else a.encoder]
        if not a.copy:
            cmd += a.params

    if plan.subs:
        for i, a in enumerate(plan.subs):
            cmd += [f"-c:s:{i}", "copy" if a.copy else (a.encoder or "mov_text")]

    if options.keep_metadata:
        cmd += ["-map_metadata", "0"]
        if not options.audio_from:
            cmd += ["-map_chapters", "0"]

    cmd += plan.flags
    cmd += options.ffmpeg_extra
    cmd += ["-f", plan.muxer, plan.out_path]
    return cmd


def format_time(seconds: float) -> str:
    seconds = max(0, int(seconds))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


_ACTIVE_PROCS: "set[subprocess.Popen]" = set()


def terminate_all() -> None:
    """终止所有仍在运行的 ffmpeg 子进程（程序退出时调用）。"""
    for proc in list(_ACTIVE_PROCS):
        try:
            if proc.poll() is None:
                proc.kill()
        except OSError:
            pass
    _ACTIVE_PROCS.clear()


def run_ffmpeg(cmd: list[str], duration: float,
               on_progress: Callable[[float, str], None] | None = None,
               on_log: Callable[[str], None] | None = None) -> tuple[int, str]:
    """执行 ffmpeg，解析进度；返回 (返回码, 日志)。"""
    err_file = tempfile.NamedTemporaryFile(delete=False, suffix=".log")
    err_path = err_file.name
    err_file.close()
    rc = 1
    proc = None
    log = ""
    try:
        with open(err_path, "w+b") as errf:
            proc = subprocess.Popen(
                cmd, stdout=subprocess.PIPE, stderr=errf,
                text=True, encoding="utf-8", errors="replace", bufsize=1,
                creationflags=_NO_WINDOW)
            _ACTIVE_PROCS.add(proc)
            assert proc.stdout is not None
            for line in proc.stdout:
                line = line.strip()
                if line.startswith("out_time_ms=") and duration > 0:
                    try:
                        ms = int(line.split("=", 1)[1])
                        pct = min(100.0, ms / (duration * 1_000_000) * 100.0)
                        if on_progress:
                            on_progress(pct, "")
                    except ValueError:
                        pass
                elif line.startswith("speed=") and on_progress:
                    on_progress(-1.0, line.split("=", 1)[1])
            rc = proc.wait()
        with open(err_path, "r", encoding="utf-8", errors="replace") as f:
            log = f.read()
    finally:
        if proc is not None:
            _ACTIVE_PROCS.discard(proc)
            if proc.poll() is None:
                try:
                    proc.kill()
                    proc.wait(timeout=5)
                except (OSError, subprocess.TimeoutExpired):
                    pass
        try:
            os.unlink(err_path)
        except OSError:
            pass

    if on_log and log.strip():
        for ln in log.strip().splitlines():
            on_log(ln)
    return rc, log


def convert(src: str, dst: str, tools: Tools, options: ConvertOptions | None = None,
            container: str | None = None,
            on_progress: Callable[[float, str], None] | None = None,
            on_log: Callable[[str], None] | None = None,
            dry_run: bool = False) -> Plan:
    """单文件转换。返回执行计划。"""
    options = options or ConvertOptions()
    encoders = EncoderCache(tools)
    info = probe(src, tools)

    audio_info = None
    if options.audio_from:
        audio_info = probe(options.audio_from, tools)
        if not audio_info.has_audio:
            raise ValueError(f"音频源没有音频流：{options.audio_from}")

    plan = build_plan(info, dst, options, encoders, container, audio_info)
    cmd = build_command(plan, src, tools, options)

    if dry_run:
        if on_log:
            on_log("$ " + subprocess.list2cmdline(cmd))
        return plan

    Path(dst).parent.mkdir(parents=True, exist_ok=True)
    started = time.time()
    rc, log = run_ffmpeg(cmd, plan.duration, on_progress, on_log)
    if rc != 0:
        tail = "\n".join(log.strip().splitlines()[-25:])
        raise RuntimeError(f"FFmpeg 转换失败（退出码 {rc}）：\n{tail}")
    if on_progress:
        on_progress(100.0, f"{time.time() - started:.1f}s")
    return plan


def extract_audio(src: str, dst: str, tools: Tools, codec: str = "auto",
                  bitrate: str = "auto", track: int = 0,
                  on_progress: Callable[[float, str], None] | None = None,
                  on_log: Callable[[str], None] | None = None, *,
                  container: str | None = None) -> Plan:
    """单独导出音频，未指定容器时按目标扩展名推断。"""
    opts = ConvertOptions(acodec=codec, abitrate=bitrate,
                          audio_tracks=str(track), video_tracks="first")
    return convert(src, dst, tools, opts, container=container,
                   on_progress=on_progress, on_log=on_log)


# ---------------------------------------------------------------------------
# 展示辅助
# ---------------------------------------------------------------------------

def describe_media(info: MediaInfo) -> str:
    parts = []
    for v in info.videos:
        res = f"{v.width}x{v.height}" if v.width else ""
        parts.append(f"视频 {CODEC_LABELS.get(v.codec, v.codec)} {res}".strip())
    for a in info.audios:
        ch = f"{a.channels}ch" if a.channels else ""
        parts.append(f"音频 {CODEC_LABELS.get(a.codec, a.codec)} {ch}".strip())
    for s in info.subtitles:
        parts.append(f"字幕 {s.codec}")
    return " | ".join(parts) if parts else "（无可用流）"


def describe_plan(plan: Plan) -> str:
    lines = [f"目标容器：{CONTAINERS[plan.container]['label']}（{plan.container}）"]
    for a in plan.video:
        lines.append(f"  视频：{a.describe()}")
    for a in plan.audio:
        lines.append(f"  音频：{a.describe()}")
    for a in plan.subs:
        lines.append(f"  字幕：{a.describe()}")
    for w in plan.warnings:
        lines.append(f"  ! {w}")
    return "\n".join(lines)


class Settings:
    """持久化设置，优先保存在程序所在目录（便携模式）。"""

    def __init__(self):
        self.data: dict = {
            "compat": COMPAT_UNIVERSAL,
            "crf": 20,
            "preset": "medium",
            "abitrate": "auto",
            "keep_bitrate": True,
            "default_container": "mp4",
            "theme": "system",
            "ffmpeg": "",
            "ffprobe": "",
            "overwrite": False,
            # 关闭行为
            "close_to_tray": True,
            # 通知
            "notifications": True,
            # 自动转换
            "watch_enabled": False,
            "watch_input": "",
            "watch_output": "",
            "watch_container": "mp4",
            "watch_from_format": "auto",
            "watch_interval": 2,
            "watch_delete_source": False,
            "watch_overwrite": False,
            "watch_autostart": False,
        }
        self.path = self._pick_path()
        self.load()

    @staticmethod
    def _pick_path() -> Path:
        candidates: list[Path] = []
        if getattr(sys, "frozen", False):
            candidates.append(Path(sys.executable).resolve().parent)
        candidates.append(Path(__file__).resolve().parent.parent)
        appdata = os.environ.get("APPDATA")
        if appdata:
            candidates.append(Path(appdata) / APP_NAME)
        for base in candidates:
            try:
                base.mkdir(parents=True, exist_ok=True)
                probe = base / ".mc-write-test"
                probe.write_text("ok", encoding="utf-8")
                probe.unlink()
                return base / "settings.json"
            except OSError:
                continue
        return Path.home() / f".{APP_NAME.lower()}" / "settings.json"

    def load(self) -> None:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                self.data.update({k: v for k, v in raw.items() if k in self.data})
        except (OSError, json.JSONDecodeError):
            pass

    def save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(self.data, ensure_ascii=False, indent=2),
                                 encoding="utf-8")
        except OSError:
            pass

    def __getitem__(self, key):
        return self.data[key]

    def __setitem__(self, key, value):
        self.data[key] = value
