# CLEC 四种再平衡方式

一支用玻璃量筒和液体演示 QQQ、QLD 与现金调仓规则的竖屏科普动画。当前版本是带音乐的 540×960 审阅片，30 fps，共 7,720 帧（4 分 17.33 秒）。

[播放预览](deliverables/music-review/CLEC-带音乐预览.mp4) · [节拍对齐](deliverables/music-review/节拍对齐.csv) · [音乐段落](deliverables/music-review/音乐段落.csv) · [字幕停留时长](deliverables/music-review/字幕停留时长自查.csv)

## 工程内容

- `numbers.py` 计算金额并执行断言。`film_timing.py` 和 `music_timing.py` 将示例、字幕和实测节拍编入 `timeline.json`。
- `scene/` 保存 Blender 场景与 Cycles 材质生成脚本。`overlay/` 负责排版、剪辑、配乐分析、视频合成和解码核验。
- `assets/` 保存字体及其许可证、音乐测量数据。工程根目录保存提供的原曲，`work/music-review/music.wav` 保存剪辑后的 48 kHz 立体声配乐。`deliverables/` 包含各轮静帧、预览及审阅表格。
- `work/v3r2/anim/` 和 `work/stage3-r3/anim/` 保存当前剪辑使用的 Cycles 图集与投影坐标。`work/stage3-r3/20261204-173025/` 保存高采样静帧底图，`work/music-review/visual/` 保存修改后的总结页。`work/music-review/qa/` 保存成片抽帧与检测记录。

## 复核数字与剪辑

在工程根目录运行以下 PowerShell 命令。只需 Python 3.12 标准库。`-P` 防止本地 `numbers.py` 遮蔽同名标准库。

```powershell
py -3.12 -P numbers.py
py -3.12 -P numbers.py --check-timeline
py -3.12 -P work/music-review/check_timing.py
```

## 重建带音乐预览

原工程使用 Windows、Python 3.12 和 Blender 5.3。以下命令用仓库内现成的图集与音乐剪辑重建审阅片，会覆盖同名预览文件。Blender 可以安装在默认路径，也可以通过环境变量 `BLENDER_EXE` 指定。

```powershell
py -3.12 -m venv .venv
$py = '.\.venv\Scripts\python.exe'
& $py -P -m pip install Pillow==13.0.0 numpy==2.3.5
& $py -P -m pip install --no-deps --target work/stage3/encoding imageio-ffmpeg==0.8.2 opencv-python-headless==5.1.0.95
& $py -P overlay/build_animatic.py chapter 0 1 2 3 4 5 6
& $py -P overlay/build_animatic.py finish
& $py -P overlay/check_animatic.py --require-chapters
```

如需从原曲重新检测节拍，可在上述环境中执行以下命令。流程会重建剪辑后的 WAV、测量 JSON 和音乐段落表，再按实测数据生成对齐表及时间轴。

```powershell
& $py -P -m pip install --target work/music-review/deps librosa==0.11.0 numpy==2.5.5 scipy==1.18.1 soundfile==0.14.0 scikit-learn==1.9.1 numba==0.68.1
& $py -P overlay/analyze_music.py
& $py -P numbers.py --write-alignment
& $py -P numbers.py --write-timeline
```
