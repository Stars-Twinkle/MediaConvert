# MediaConvert

音视频**封装格式转换**工具：换容器、按需转码、音视频编码可分别指定，输出通用性优先。

交付形态是一个**单文件 EXE**（内嵌 FFmpeg），拷到任意 Windows 机器双击即用，无需安装 Python 或 FFmpeg。

---

## 特性

- **容器互转**：MP4 / MKV / WebM / MOV / AVI / FLV / TS / OGV / WMV / 3GP / MXF / MPG / VOB，以及 WAV / MP3 / FLAC / M4A / OGG / Opus / AAC / WMA / AIFF / AMR。
- **能复制就复制**：编码兼容时直接 stream copy，不重编码、不掉画质，几秒完成。
- **需要时自动转码**：目标容器装不下源编码时，自动转成该容器的通用编码。
- **音视频解耦**：视频编码与音频编码可以分别指定；支持分离导出音频、用外部音频替换原音轨。
- **兼容性把关**：默认"最大兼容"策略，保证产物能被各类播放器、手机、浏览器、剪辑软件打开。
- **自动转换**：监视一个文件夹，新文件进入后按配置自动转换并输出到目标文件夹。
- **系统托盘**：关闭窗口默认最小化到托盘，托盘菜单可恢复窗口或退出。
- **原生通知**：自动转换开始、完成、失败时推送 Windows 11 通知中心样式的 Toast。
- **双形态**：无参数启动图形界面，带参数走命令行，同一份 EXE。

## 直接使用

| 方式 | 操作 |
|---|---|
| 图形界面 | 双击 `MediaConvert.exe` |
| 命令行 | `MediaConvert.exe <子命令> ...` |

图形界面有三个标签页：

- **转换**：添加文件 → 选目标容器 → 选视频/音频编码（默认"自动"）→ 开始转换。
- **自动转换**：设置监视文件夹、输出文件夹、目标容器与扫描间隔，点"启动监视"。
- **设置**：默认容器、兼容策略、CRF、音频码率、关闭行为、系统通知、主题、FFmpeg 路径。

## 自动转换

配置监视文件夹、**起始格式**、**目标格式**后，程序按设定间隔扫描该目录：

1. 只处理起始格式匹配的文件（选 `auto` 表示全部支持的格式），其他格式直接忽略；
2. 等文件大小连续两次扫描不变（确认写入完成）后开始转换；
3. 转换到输出文件夹，文件名不变、扩展名换成目标格式；
4. 输出同名文件默认自动加序号 `(2)`，可改为覆盖；
5. **起始目录与目标目录相同时进入替换模式**：转换结果覆盖同名输出并删除原文件，目录里最终只留转换后的文件；
6. 可选"转换完成后删除源文件"（替换模式下自动生效）。

例如起始格式选 `mp4`、目标格式选 `mkv`，丢进监视目录的 mp4 会自动转成 mkv，而同目录的 flac、avi 不会被动。把输出目录设成同一个目录，则是原位替换：`clip.mp4` 转换完成后变成 `clip.mkv`，原 mp4 不再保留。

通知按「批次」合并，每轮扫描到的新文件算一批，不会逐个刷屏：

- 发现新文件：1 条（本批数量与文件名）
- 转换完成：1 条（成功/失败统计）
- 本批有失败时：额外 1 条失败提示（详情见日志）
- 启动监视：1 条
- 手动批量转换完成：1 条

勾选"启动程序时自动开始"即可开机常驻。

## 托盘与通知

- 点击窗口右上角关闭按钮，默认**最小化到托盘**（可在设置里改成直接退出）。
- 托盘图标：左键单击恢复窗口，右键菜单可显示主窗口、开始/停止自动转换、退出。
- 通知使用 Windows 11 原生 Toast，显示为 **MediaConvert**。程序首次运行会在当前用户注册表写入
  `HKCU\Software\Classes\AppUserModelId\MediaConvert`（仅用于让通知显示正确的应用名与图标，不写系统目录、不需要管理员权限）。
- **点击通知会唤起主窗口**：程序注册了 `mediaconvert://` 协议，点击时由系统调用它；若程序未运行则直接启动。
- 程序为单实例：重复双击 exe 或再次点击通知，只会唤起已有窗口，不会开出第二个进程。
- **退出时自动卸载**：正常退出（托盘菜单「退出」或执行 `MediaConvert.exe --quit`）会删除上述注册表项与协议，不在系统里留下痕迹。
- 通知可在设置里关闭。

## 支持的格式

"通用组合"即该容器下兼容性最好的编码，也是"最大兼容"策略的转码目标。

| 容器 | 扩展名 | 通用视频编码 | 通用音频编码 |
|---|---|---|---|
| MP4 | .mp4 .m4v .f4v | H.264 | AAC |
| MKV | .mkv | H.264 | AAC |
| M4A | .m4a | —（纯音频） | AAC |
| WebM | .webm | VP9 | Opus |
| MOV | .mov .qt | H.264 | AAC |
| AVI | .avi | MPEG-4 Part 2 | MP3 |
| FLV | .flv | H.264 | AAC |
| TS | .ts .m2ts .mts | H.264 | AAC |
| OGV | .ogv | Theora | Vorbis |
| WMV | .wmv .asf | WMV2 | WMAv2 |
| 3GP | .3gp .3g2 | H.264 | AAC |
| MXF | .mxf | MPEG-2 | PCM |
| MPG | .mpg .mpeg | MPEG-2 | MP2 |
| VOB | .vob | MPEG-2 | AC-3 |
| WAV | .wav | — | PCM |
| MP3 | .mp3 | — | MP3 |
| FLAC | .flac | — | FLAC |
| OGG | .ogg .oga | — | Vorbis |
| Opus | .opus | — | Opus |
| AAC | .aac | — | AAC（ADTS） |
| WMA | .wma | — | WMAv2 |
| AIFF | .aiff .aif | — | PCM |
| AMR | .amr | — | AMR-NB |

只读格式（可作输入，不能作输出）：RM/RMVB、APE、DSD（.dsf/.dff）。

每个容器可容纳的编码远不止"通用组合"，例如 MKV 还能装 HEVC、AV1、FLAC、DTS、ProRes 等；用 `--compat native` 或显式 `--vcodec/--acodec` 即可保留。

## 命令行

```powershell
# 查看媒体信息
MediaConvert.exe probe input.mkv

# 转封装（编码兼容时自动 copy）
MediaConvert.exe convert input.mp4 -o output.mkv

# 指定编码（音频可以单独选）
MediaConvert.exe convert input.mp4 -o output.mp4 --vcodec hevc --acodec ac3

# 视频 MP4 + 独立音频 FLAC（两者容器/编码完全不同）
MediaConvert.exe convert input.mp4 -o video.mp4 --split-audio audio.flac

# 用另一个音频替换原音轨
MediaConvert.exe convert input.mp4 -o output.mp4 --audio-from music.flac

# 只保留原编码，不为了兼容性转码
MediaConvert.exe convert input.mp4 -o output.mkv --compat native

# 提取音频
MediaConvert.exe audio input.mp4 -o out.flac
MediaConvert.exe audio input.mp4 -o out.mp3 --bitrate 320k

# 批量：目录里所有文件转 MKV
MediaConvert.exe batch D:\videos --to mkv --outdir D:\converted --recursive

# 查看支持的格式
MediaConvert.exe list

# 只预览计划，不执行
MediaConvert.exe convert input.mp4 -o out.mkv --dry-run
```

### 兼容策略

| 策略 | 行为 | 适用 |
|---|---|---|
| `universal`（默认） | 源编码是该容器的通用编码才 copy，否则转码 | 发给别人、跨平台播放、剪辑导入 |
| `native` | 容器支持源编码就 copy | 自己存档，追求速度与无损 |
| `reencode` | 全部重新编码 | 统一编码、压缩体积 |

### 码率

默认**沿用源码率**：能 copy 时直接复制、码率完全不变；必须转码时视频用源码率（`-b:v`），音频用源码率（`-b:a`），输出体积与源接近。

音频码率在设置页「音频码率」里选：`自动（跟随源码率，默认）` 或固定 `96k / 128k / 192k / 256k / 320k`；命令行用 `--abitrate`。

视频想按质量重新计算，加 `--no-keep-bitrate`，此时走 CRF（默认 20）。

```powershell
MediaConvert.exe convert a.mp4 -o b.webm                    # 视频音频都跟随源码率
MediaConvert.exe convert a.mp4 -o b.webm --abitrate 320k    # 音频固定 320k
MediaConvert.exe convert a.mp4 -o b.webm --no-keep-bitrate  # 视频按 CRF 重算
```

### 音视频"不一样"的三种用法

1. **同一文件内分别指定**：`--vcodec hevc --acodec flac`，MKV 里装 HEVC 视频 + FLAC 音频。
2. **分离输出**：`--split-audio out.flac` 得到 `output.mp4` 与 `out.flac` 两个文件，容器各自独立。
3. **外部音频替换**：`--audio-from music.flac` 把原音轨换成指定文件。

### WAV 与无损音频

- WAV 默认输出 16-bit PCM（`pcm_s16le`），兼容性最好。
- 源本身是 PCM 时自动保留原位深：24-bit WAV 转出来仍是 24-bit，不会降质。
- 需要指定时：

```powershell
MediaConvert.exe convert in.flac -o out.wav --pcm s24le --sample-rate 44100 --channels 2
```

`--pcm` 可选 `s16le` / `s24le` / `s32le` / `f32le`；`--sample-rate`、`--channels` 对任意音频输出生效（AMR 固定 8kHz 单声道除外）。

## 从源码运行

```powershell
python -m media_convert            # 启动 GUI
python -m media_convert probe x.mp4  # 命令行
```

需要 Python 3.10+ 与 FFmpeg（放 PATH、或设置 `MEDIA_CONVERT_FFMPEG`、或用 `--ffmpeg` 指定）。
若环境里同时有 `ffprobe`，探测会更精确；没有 `ffprobe` 时程序解析 `ffmpeg -i` 的输出，功能不受影响。

配置文件 `settings.json` 优先存放在程序所在目录（便携模式），不可写时回退到 `%APPDATA%`。

## 打包

```powershell
powershell -ExecutionPolicy Bypass -File .\build.ps1
```

产物：`dist\MediaConvert.exe`（单文件，内嵌 FFmpeg，带应用图标）。

- 图标素材：`tools\make_icon.ps1` 生成 PNG，`tools\make_ico.py` 组装 `assets\app.ico`。
- 首次启动会把内嵌的 FFmpeg 解压到临时目录，比后续启动稍慢。
- 修改源码后重新执行一次 `build.ps1` 即可。

## 说明

- FFmpeg 使用 GPL 构建（含 libx264、libx265、libvpx、libopus 等编码器）。分发本程序需遵守 GPL 条款。
- 默认 CRF 20（H.264/H.265，越小越清晰）、音频 192 kbps；可在设置页或命令行调整。
- 字幕：MKV 保留原字幕；转 MP4 时文本字幕转为 `mov_text`；不支持字幕的容器会丢弃并提示。
