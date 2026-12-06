# CLEC 四种再平衡策略

同样持有 QQQ、QLD 与现金，年底该把钱转去哪里？影片从居中的策略标题和提问开始，依次演示四种方法。每种方法先用一张章节卡交代规则，再用量筒演示资金流向。成片为 **1080 × 1920、30 fps**，含 7 章、37 个镜头，共 7,720 帧，时长 4 分 17.33 秒。

[播放高清成片](deliverables/apple-polish-v3/CLEC-四种再平衡策略-1080p.mp4) · [关键静帧](deliverables/apple-polish-v3/stills) · [静帧对应的成片帧号](deliverables/apple-polish-v3/stills.json) · [字幕停留时长](deliverables/apple-polish-v3/字幕停留时长自查.csv) · [成片节拍对齐](deliverables/apple-polish-v3/节拍对齐.csv)

## 片中示例

| 方法 | 观众跟随的决策 |
| --- | --- |
| 1 · 全组合比例再平衡 | 这个例子只持有 QQQ 和现金。年底按总额重算 70/30，超出就卖，低于目标就补。 |
| 2 · 聪明再平衡 | 保留 QQQ 核心仓。上涨年从 QLD 的 15 万利润里取 30%，把 4.5 万转入现金。下跌年拿初始 200 万的 2%，用 4 万现金补 QLD。 |
| 3 · 弹性 1.0 | 留够 15 年生活费，共 75 万。下跌年试扣 4 万，余额仍有 75 万才用现金补 QLD。因此调仓前现金至少要有 79 万，否则卖 QQQ 补 QLD。 |
| 4 · 弹性 2.0 | 下跌年沿用方法 3。上涨年看调仓前的现金。现金达到 75 万，就用抽出的 QLD 利润增持 QQQ。低于底线时，把利润存入现金。 |

金额来源与守恒检查见 [数字验算表](numbers.md)。示例之间独立，QLD 的年末金额是给定的行情输入。确认涨跌看 QQQ 的全年表现，QLD 的两倍目标按单日计算。

## 环境与时间轴

在仓库根目录运行 PowerShell。本机工具版本为 Python 3.12.16、Blender 5.3.0 和 FFmpeg / ffprobe 9.1。下列命令使用 PATH 中的 Blender 与 FFmpeg。自定义安装路径时，将 `$blender` 设为 Blender 的绝对路径，再将 `$env:FFMPEG_EXE` 设为 FFmpeg 的绝对路径。字体和配乐随仓库提供。

```powershell
py -3.12 -m venv .venv
$py = '.\.venv\Scripts\python.exe'
$blender = (Get-Command blender).Source
& $py -P -m pip install Pillow==13.0.0 numpy==2.3.5 fonttools==4.69.1
& $py -P -m pip install --no-deps imageio-ffmpeg==0.8.2 opencv-python-headless==5.1.0.95

& $py -P numbers.py --write-timeline
& $py -P numbers.py --check-timeline
& $py -P numbers.py --write-alignment
& $py -P overlay/movie.py
& $py -P work/music-review/check_timing.py
```

时间轴核对八笔调仓的余额、方向与金额，检查上涨和下跌两条底线的等号，再将剪点吸附到原曲实测节拍。字幕表的有效停留从最后一组文字完全显现开始，到退场前截止。运行 `--write-alignment` 会用时间轴事件重新生成节拍表，成片实测列由最后的验收步骤补齐。

## 重建高清摄影与成片

原生 Cycles 渲染按镜头输出 PNG 与投影坐标至 `work/apple-polish-v3/atlas/`。本版共有 469 张物理采样，每张 32 spp。单栏摄影为 1080×750，双栏中的每个画面为 1000×340，四宫格中的每个画面为 440×320。合成器在相邻采样间插值，并逐帧在最终分辨率绘制字幕。渲染器优先选择 OptiX，在这台 RTX 4090 上使用 GPU。其他机器会依次检测 CUDA、HIP、Metal、oneAPI，随后回退至 CPU。需要指定 CPU 时可设置 `$env:CLEC_CYCLES_DEVICE='CPU'`。

```powershell
& $blender -b --python-exit-code 1 -P scene/film_hd.py
& $py -P scene/verify_hd_atlas.py --pixels
& $py -P overlay/build_animatic.py stills
& $py -P overlay/verify.py --native
& $py -P overlay/verify_layout.py
& $py -P overlay/build_animatic.py chapter 0 1 2 3 4 5 6
& $py -P overlay/build_animatic.py finish
```

图集渲染可以续跑，也可将镜头名加在 `--` 后单独重建，例如 `& $blender -b --python-exit-code 1 -P scene/film_hd.py -- ratio_up`。修改摄影或材质后，用 `-- --force ratio_up` 强制刷新对应镜头。`--pixels` 检查摄影源图的原生尺寸、可解码性、金额和投影匹配。

`stills` 与各章编码使用同一个高清合成器。量筒摄影与标签共享同一时刻的投影坐标，文字、线条及进度轨直接画在 1080 × 1920 画布上。`--native` 用当前图集重新合成对应的静帧，核对交付 PNG。检查静帧 01 的两秒开场、07 与 12 的资金流动，以及 26 的四宫格后，再运行分章编码。仅调整单章时可以只编码该章，再用 `finish` 混入 48 kHz 立体声配乐并封装七个章节。

## 从成片验收

```powershell
$video = 'deliverables/apple-polish-v3/CLEC-四种再平衡策略-1080p.mp4'
$qa = 'work/apple-polish-v3/qa'
& $py -P overlay/verify.py
& $py -P overlay/check_animatic.py --require-chapters
& $py -P work/music-review/check_flow_onsets.py timeline.json $video "$qa/flow-onsets.json"
& $py -P work/music-review/check_glyph_onsets.py $video "$qa/glyph-onsets.json"
& $py -P overlay/verify_music_alignment.py
& $py -P work/music-review/test_flow_images.py
& $py -P work/stage3/subtitle_qa.py --all
& $py -P scene/verify_hd_atlas.py
```

`verify.py` 从 MP4 对应帧核对关键静帧。`check_animatic.py` 解码整片，核对画幅、帧率、音画长度、章节、字幕、资金流动和投影标注。两个入点检测从成片独立测量液流和字形的首次可见帧。节拍表中的“原预览事件帧”指本版吸附到节拍之前的剪辑位置。[成片解码报告](work/apple-polish-v3/qa/encoded-check.json) · [液流首帧](work/apple-polish-v3/qa/flow-onsets.json) · [字形首帧](work/apple-polish-v3/qa/glyph-onsets.json)

完成原生图集与成片验收后，可清理 `work/apple-polish-v3/edit/` 内的分章编码与临时混音、`atlas/<镜头名>/` 内逐采样的 PNG 与同名 JSON，以及 `qa/samples/` 内的抽查图。请保留每个镜头的 `index.json`，用于复检金额、投影和字幕位置。仓库中的成片、静帧、清单和 QA 报告足以进行成片验收。下次从源码渲染时会重新生成缺少的采样。

## 配乐与历史交付

`film_timing.py` 根据字数、公式、淡入与淡出预留阅读时间，`music_timing.py` 再将剪点对齐到实测节拍。若原剪辑容纳不下字幕，`score_loop.py` 按完整乐句扩展节拍表和 PCM，并保留原曲尾奏与交叉淡化。本版使用仓库内的 [已剪辑母带](work/music-review/music.wav)，没有额外循环。[实测节拍](assets/music/analysis.json) · [音乐段落](deliverables/music-review/音乐段落.csv)

如要从原曲重新测量，可在单独的 Python 3.12 环境安装 `librosa==0.11.0 numpy==2.5.5 scipy==1.18.1 soundfile==0.14.0 scikit-learn==1.9.1 numba==0.68.1`，再运行 `python -P overlay/analyze_music.py`。此步骤会重写母带、实测数据和音乐段落表。

历史交付包括 [540 × 960 可读性版](deliverables/readability-v2/CLEC-调仓四法.mp4)、[该版 26 张静帧](deliverables/readability-v2/stills) 和 [音乐审阅版](deliverables/music-review/CLEC-带音乐预览.mp4)。旧版风格帧、对照图及审阅片保存在原交付目录。运行 `overlay/verify.py --legacy` 和 `overlay/verify.py --v2` 可用原发布 ZIP 核对两个历史版本的 1080 × 1920 静帧。
