# CLEC 四种再平衡方式

用玻璃量筒演示 QQQ、QLD 和现金在年底如何调仓。新版保留配乐，以中文字幕和贴近液面的标注讲解。成片为 540 × 960、30 fps，共 7,720 帧，时长 4 分 17.33 秒。

[播放新版审阅片](deliverables/readability-v2/CLEC-调仓四法.mp4) · [26 张关键静帧](deliverables/readability-v2/stills) · [字幕停留时长](deliverables/readability-v2/字幕停留时长自查.csv) · [成片节拍对齐](deliverables/readability-v2/节拍对齐.csv) · [上一版审阅片](deliverables/music-review/CLEC-带音乐预览.mp4)

## 片中示例

| 方法 | 观众跟随的决策 |
| --- | --- |
| 1 · 全组合比例再平衡 | 这个例子只持有 QQQ 和现金。年底按总额重算 70/30，超出就卖，低于目标就补。 |
| 2 · 聪明再平衡 | 保留 QQQ 核心仓。上涨年从 QLD 的 15 万利润里取 30%，把 4.5 万转入现金。下跌年拿初始 200 万的 2%，用 4 万现金补 QLD。 |
| 3 · 弹性 1.0 | 先给生活费留 75 万。下跌年试算拿走 4 万后的余额，再决定用现金还是卖 QQQ 补 QLD。 |
| 4 · 弹性 2.0 | 下跌年沿用方法 3。上涨年看调仓前的现金，已达 75 万时用利润买 QQQ，否则存入现金。 |

金额来源与守恒检查见 [数字验算表](numbers.md)。示例之间独立，QLD 的年末金额是给定的行情输入。确认涨跌看 QQQ 的全年表现，QLD 的两倍目标按单日计算。

## 从源码重建

在仓库根目录运行 PowerShell。准备 Python 3.12、Blender 5.3 和带 H.264、AAC 的 FFmpeg。可将 Blender、FFmpeg 加入 PATH，也可设置 `BLENDER_EXE`、`FFMPEG_EXE` 指向可执行文件。本机验收使用 Python 3.12.16、Blender 5.3.0、FFmpeg / ffprobe 9.1。若已激活项目环境，可直接将下方 `$py` 设为其 Python 路径。

```powershell
py -3.12 -m venv .venv
$py = '.\.venv\Scripts\python.exe'
& $py -P -m pip install Pillow==13.0.0 numpy==2.3.5 fonttools==4.69.1
& $py -P -m pip install --no-deps imageio-ffmpeg==0.8.2 opencv-python-headless==5.1.0.95

& $py -P numbers.py --write-timeline
& $py -P numbers.py --check-timeline
& $py -P numbers.py --write-alignment
& $py -P overlay/movie.py
& $py -P work/music-review/check_timing.py

& $py -P overlay/build_animatic.py stills
& $py -P overlay/verify.py
& $py -P overlay/verify_layout.py
& $py -P overlay/build_animatic.py chapter 0 1 2 3 4 5 6
& $py -P overlay/build_animatic.py finish
```

`stills` 与分章编码共用帧合成器。量筒底图来自 `work/v3r2/anim/` 和 `work/stage3-r3/anim/` 的 Cycles 图集，投影标签使用与底图相同的插值进度。Blender VSE 按章叠合摄影轨和透明字幕轨，FFmpeg 封装章节并混入 48 kHz 立体声。改一个镜头时可以只重建它所在的章，再运行 `finish`。临时轨道写入 `work/readability-v2/edit/`，交付写入 `deliverables/readability-v2/`。

如需重算 Cycles 底图，`scene/cycles_device.py` 会依次查找机器支持的 GPU，并在没有可用设备时选择 CPU 和 OpenImageDenoise。设置 `CLEC_CYCLES_DEVICE=CPU` 可以显式测试 CPU 路径。本机使用 RTX 4090 验证了 OptiX，重新渲染的方法 1 采样与仓库投影对齐。

## 从成片验收

```powershell
$video = 'deliverables/readability-v2/CLEC-调仓四法.mp4'
$qa = 'work/readability-v2/qa'
& $py -P overlay/check_animatic.py --require-chapters
& $py -P work/music-review/check_flow_onsets.py timeline.json $video "$qa/flow-onsets.json"
& $py -P work/music-review/check_glyph_onsets.py $video "$qa/glyph-onsets.json"
& $py -P overlay/verify_music_alignment.py
& $py -P work/stage3/subtitle_qa.py --all
```

`check_animatic.py` 逐帧解码并核对音画长度、七个章节、字幕、资金流动和投影标注。两个入点检测从编码画面独立测量液流和字形的首次可见帧。节拍表中的“原预览事件帧”指本版吸附到节拍之前的剪辑位置。[成片解码报告](work/readability-v2/qa/encoded-check.json) · [液流首帧](work/readability-v2/qa/flow-onsets.json) · [字形首帧](work/readability-v2/qa/glyph-onsets.json)

## 配乐与历史交付

`film_timing.py` 根据字数、公式、淡入与淡出预留阅读时间，`music_timing.py` 再将剪点对齐到实测节拍。若原剪辑容纳不下字幕，`score_loop.py` 按完整乐句扩展节拍表和 PCM，并保留原曲尾奏与交叉淡化。本版使用仓库内的 [已剪辑母带](work/music-review/music.wav)，没有额外循环。[实测节拍](assets/music/analysis.json) · [音乐段落](deliverables/music-review/音乐段落.csv)

如要从原曲重新测量，可在单独的 Python 3.12 环境安装 `librosa==0.11.0 numpy==2.5.5 scipy==1.18.1 soundfile==0.14.0 scikit-learn==1.9.1 numba==0.68.1`，再运行 `python -P overlay/analyze_music.py`。此步骤会重写母带、实测数据和音乐段落表。

旧版风格帧、对照图及审阅片保存在原交付目录。运行 `overlay/verify.py --legacy` 和 `overlay/verify.py --v2` 可用原发布 ZIP 核对两个历史版本的 1080 × 1920 静帧。
