# MediaConvert

把视频、音频换成另一种格式的小工具。一个 exe，双击就能用，不用装 Python，也不用装 FFmpeg。

## 下载

到 [Releases](https://github.com/Stars-Twinkle/MediaConvert/releases/latest) 下载 `MediaConvert.exe`，双击打开即可。

系统要求：Windows 10 / 11，64 位。首次启动会解压内置的 FFmpeg，大概几秒，之后就快了。

## 它能帮你做什么

**换个封装格式**
mp4、mkv、mov、avi、webm、flv、ts、wmv、3gp 之间随便换，音频同理：mp3、flac、wav、m4a、ogg、opus、aac、wma……

**只换壳，不重编码**
如果目标格式本来就装得下原来的音视频编码，程序会直接把数据搬过去，几秒钟搞定，画质一点不掉。

**装不下时自动转码**
比如 mp4 想变成 webm，原来的 H.264 放不进去，程序会自动转成 VP9 视频 + Opus 音频，不用你操心参数。

**音视频分开处理**
- 视频和音频可以各选各的编码
- 可以只导出音频，视频留在原文件里
- 也可以用另一个音频文件替换原视频的声音

**无损转换**
flac、alac、wav 之间互转是真正无损的，16-bit 和 24-bit 都能原样保留，解码出来和源文件一个比特不差。

**自动转换**
指定一个文件夹，丢进去的新文件会被自动转换好，适合批量整理素材。

**后台常驻**
关掉窗口程序不会退出，缩在托盘里继续工作。转换开始和完成会弹 Windows 通知，点通知能直接回到窗口。

## 三步上手

1. 双击 `MediaConvert.exe`
2. 点「添加文件」，选你要转换的文件
3. 选好目标格式，点「开始转换」

界面一共三个页签：**转换**（手动转文件）、**自动转换**（盯文件夹）、**设置**（默认格式、码率、主题等）。

## 几个常见场景

| 你想做的事 | 怎么选 |
|---|---|
| 手机拍的视频发微信打不开 | 目标格式 mp4，兼容策略保持默认 |
| mkv 电影想在电视上播 | 转 mp4，或者保持 mkv 直接复制 |
| 无损音乐换个格式收藏 | flac → alac / wav，保持无损 |
| 从视频里提取音频做铃声 | 用「音频」功能导出 mp3 |
| 剪辑软件不认这个文件 | 转 mov，音频选 PCM |

## 自动转换

在「自动转换」页设置好监视文件夹、起始格式、目标格式，点「启动监视」。

- **只转你指定的格式**：起始格式选 `mp4`，那丢进去的 flac、avi 都不会动
- **起始格式选 auto**：所有支持的格式都会处理
- **不用管文件是否写完**：程序会等文件大小稳定后才开始转
- **输出到另一个文件夹**：同名文件会自动加 `(2)` 序号，不会覆盖
- **输出到同一个文件夹**：转换成功后删除源文件，同名输出自动加序号，已有文件不会被覆盖

勾选「启动程序时自动开始」，以后打开程序就自动盯着文件夹。

通知是按批次发的，不会刷屏：发现新文件一条，整批转完一条，有失败再加一条。

## 托盘和通知

- 点窗口右上角的 ×，程序默认缩到托盘，不会退出
- 托盘图标：左键单击回到窗口，右键可以退出
- 想彻底退出用托盘右键菜单的「退出」，也可以在设置里把关闭行为改成「直接退出」
- 通知是 Windows 原生样式，显示为 MediaConvert；点通知会回到主窗口
- 程序只会开一个窗口，重复双击也只是把已有窗口叫出来
- 设置和状态都存在 exe 旁边，换台电脑拷走 exe 就行；退出时不会在系统里留下注册表项

## 支持的格式

| 格式 | 扩展名 | 视频 | 音频 |
|---|---|---|---|
| MP4 | .mp4 .m4v .f4v | H.264 | AAC |
| MKV | .mkv | H.264 | AAC |
| M4A | .m4a | — | AAC |
| WebM | .webm | VP9 | Opus |
| MOV | .mov .qt | H.264 | AAC |
| AVI | .avi | MPEG-4 | MP3 |
| FLV | .flv | H.264 | AAC |
| TS | .ts .m2ts .mts | H.264 | AAC |
| OGV | .ogv | Theora | Vorbis |
| WMV | .wmv .asf | WMV2 | WMA |
| 3GP | .3gp .3g2 | H.264 | AAC |
| MXF | .mxf | MPEG-2 | PCM |
| MPG | .mpg .mpeg | MPEG-2 | MP2 |
| VOB | .vob | MPEG-2 | AC-3 |
| WAV | .wav | — | PCM |
| MP3 | .mp3 | — | MP3 |
| FLAC | .flac | — | FLAC |
| OGG | .ogg .oga | — | Vorbis |
| Opus | .opus | — | Opus |
| AAC | .aac | — | AAC |
| WMA | .wma | — | WMA |
| AIFF | .aiff .aif | — | PCM |
| AMR | .amr | — | AMR |

表格里是每种格式最通用的编码组合，实际能装的更多（比如 MKV 还能装 HEVC、AV1、FLAC、DTS、ProRes）。想要的话可以在设置里把兼容策略改成「优先复制原编码」。

RMVB、APE、DSD 这些只能作为输入，不能转成它们。

## 一些细节

- **码率默认不变**：能复制就复制；必须转码时沿用源文件的码率，输出体积和源差不多。音频也可以指定固定码率（96k 到 320k）
- **字幕**：MKV 会保留原字幕；转 MP4 时文本字幕会转成 MP4 支持的格式；目标格式不支持字幕时会提示并跳过
- **第一次启动慢一点**：要把内置的 FFmpeg 解压到临时目录，几秒钟，之后正常

## 命令行（进阶）

图形界面之外，也可以直接用命令行，适合批处理或脚本：

```powershell
MediaConvert.exe probe input.mkv                          # 看文件信息
MediaConvert.exe convert input.mp4 -o output.mkv          # 转格式
MediaConvert.exe convert input.mp4 -o output.mp4 --vcodec hevc --acodec ac3
MediaConvert.exe convert input.mp4 -o video.mp4 --split-audio audio.flac
MediaConvert.exe convert input.mp4 -o output.mp4 --audio-from music.flac
MediaConvert.exe audio input.mp4 -o out.flac              # 只提取音频
MediaConvert.exe batch D:\videos --to mkv --outdir D:\converted --recursive
MediaConvert.exe list                                     # 查看支持的格式
MediaConvert.exe --quit                                   # 关闭正在运行的程序
```

更细的选项（`--compat`、`--crf`、`--pcm`、`--sample-rate` 等）可以用 `MediaConvert.exe convert -h` 查看。

## 从源码构建

需要 Python 3.10+ 和 FFmpeg。

```powershell
python -m media_convert            # 直接运行
powershell -ExecutionPolicy Bypass -File .\build.ps1   # 打包成单文件 exe
```

打包需要本机有 FFmpeg（默认从 `.tools\ffmpeg\bin\ffmpeg.exe` 读取，可用 `-Ffmpeg` 指定路径）。

## 许可

本项目使用 GPL-3.0。内置的 FFmpeg 是 GPL 构建（含 libx264、libx265 等编码器），分发时需遵守 GPL 条款。
