# 随附算法与检查工具

使用 Windows 完整安装包时，下面的 `python 脚本.py` 可以换为 `& $craft run 脚本.py`。按[画师速查](workbench.md)定位程序。随包的静态绘图依赖支持 `scripts/selftest.py`。可选的视频检查、编码需要另备 FFmpeg、ffprobe 和相应的 PyAV 环境。

按需选用。命令以 PowerShell 为例，把 `$scripts` 设为本技能下 scripts 的绝对路径。其余变量来自当前项目，输出路径需新建且父目录可写。Python 示例在 scripts 目录运行，或给本次进程加入模块搜索路径。勿用用户母版做测试输出。

| 模块 | 依赖和范围 |
|---|---|
| [curves.py](../scripts/curves.py) | NumPy。解析 SVG 路径另需 fontTools，几何裁线另需 Shapely |
| [relight.py](../scripts/relight.py) | NumPy。已知原色和指定底色的有符号明暗分量 |
| [sequence.py](../scripts/sequence.py) | NumPy。按先后依赖和笔尖位置排笔，重新分配帧内笔印 |
| [pigment.py](../scripts/pigment.py) | NumPy。寻找狭长形状的中线另需 SciPy |
| [art_check.py](../scripts/art_check.py) | NumPy、Pillow。解码至 8 位 RGBA，不执行 ICC 转换 |
| [film.py](../scripts/film.py) | PATH 中需 FFmpeg、ffprobe。倍速需 libx264，局部运动检查需 PyAV、NumPy 和 art_check 的依赖 |
| [character_check.py](../scripts/character_check.py) | [边缘、镜像和重心](edge-quality.md)用 Pillow、NumPy。另装 psd-tools 可用 [PSD 预检、投影索引和独显试移](live2d/import.md) |
| [selftest.py](../scripts/selftest.py) | 合成测试使用前五项依赖，不读作品。运行 `python -B "$scripts/selftest.py"`。视频另以实际候选验证 |

缺什么装什么，优先复用现有解释器或在隔离环境中安装。OpenEXR、浮点、高位深、特殊色彩管理或非标准影片需换对应原生读取和校验方法。不要把降位深结果当作高位深一致的证明。

## 弧长、笔压和遮挡

```python
from curves import svg_runs, clip_runs, sample, dashes, ribbon
from shapely.geometry import box
import numpy as np

run, = svg_runs("M0 5 Q5 1 10 5")
pressure = [(0, .2), (.5, 1), (1, .1)]
for part, (lo, hi) in clip_runs(run, .1, cover=box(4,0,6,10)):
    xy = sample(part, .1)[:, :2]
    f = np.linspace(lo, hi, len(xy))
    width = np.interp(f, *zip(*pressure))
    edges = ribbon(xy, width/2), ribbon(xy, -width/2)
stitches, next_phase = dashes(run, step=.1, pitch=2, duty=.6)
```

- `svg_runs(d, matrix)` 只读 SVG 的 d，输入累计仿射矩阵为 3×3，作用于列向量。视口、实例、样式、裁切链由调用者解析。返回每笔的线段列表，每段包含起终点及其控制点。
- `table(run, step)` 返回累计弧长、段索引加局部 t、坐标。`subpath(run, start, end)` 使用该参数。按弧长定位要先插值反查。`sample` 第三列为相对宽度。`ribbon` 不负责处理尖角、笔帽或自交。
- `clip_runs` 的 inside 和 cover 是同坐标系的几何体。按短弦求交后回切曲线。比较步长减半结果，窄缝、切点和粗笔复查真实笔迹蒙版。`dashes` 的 phase 使用距离单位。遮挡先于下段时要包含隐去的长度。

## 明暗与笔印

```python
import numpy as np
from relight import split, render
from pigment import timed, replay, coverage

base = np.array([.44,.37,.31])
original = np.array([[[.23,.20,.19],[.63,.54,.39]]])
parts = split(original, base, weights=[.2126,.7152,.0722], softness=.04)
np.testing.assert_allclose(render(base, parts), original)
flat = render(base, parts, shadow=0, light=0)

mask = np.zeros((24,64), bool)
mask[9:15,4:60] = True
a = np.full((24,64,3), 240, np.uint8)
b = a.copy()
b[mask] = [126,136,168]
frames = timed([[1,12,6,1],[62,12,6,1]], fps=24, speed=40)
dry = coverage(mask.shape, frames)
for frame in replay(a, b, mask, frames):
    last = frame.copy()
np.testing.assert_array_equal(last, b)
```

这里使用小型合成数据演示接口，数值只用于测试。颜色权重按实际工作空间选择。输入未预乘 RGB，应用覆盖率前只对颜色分量操作，一次合成。`render` 可接新底色或逐像素强度图，最终输出前再处理色域和预乘。

坐标为局部像素中心 (x,y)，数组为 [y,x]。`medial(mask, max_radius, start)` 输入单个四连通窄区，可指定偏好的起点。宽面、闭环、多叉用人工导向线。`timed` 每次处理一笔，每行 x、y、半径、流量，后两项必须为正。去除连续重复点，单点可作为点笔。speed 用像素每秒，seconds 可覆盖时长，lift 为笔后停顿秒数。多笔同一效果按顺序拼接帧列表，提笔不可直接串点。`replay` 会复用输出缓冲，保存时复制并读完生成器。分块须保留半径和滤镜外延。遇漏画报错请补笔，见[逐笔重建](replay.md)。

## 运笔排序与调速

```python
from sequence import order, retime

actions = [
    dict(id="dot", start=(0,1), end=(0,1), requires=["arc"], group="eye"),
    dict(id="arc", start=(2,3), end=(6,4), group="eye"),
]
assert order(actions, origin=(0,0), scale=6, group_cost=1, brush_cost=0) == ["arc","dot"]
fast = retime(frames, np.ones(len(frames)), count=5)
np.testing.assert_array_equal(coverage(mask.shape, fast), dry)
```

这里沿用上一段示例的 frames、mask 和 dry。`order` 从依赖已满足的候选中，取起点距离除以局部尺度 scale、切组代价 group_cost 与换笔代价 brush_cost 之和最小者。每项的 group 和 brush 可选。用 requires 指定必需的前置 ID。先区分绘制顺序和合成顺序，依赖错误会导致乱序。启发式结果需复看，避免笔尖距离压过语义。

`retime` 处理单笔中间无空帧的连续笔印。可先试渲染，记录每帧高于噪声的变化面积。给每帧分配正的基础时长，加上与变化面积平方根成比例的时间，并单独照顾视觉关键处。把这些时长作为 weights，按目标帧数重分配笔印，值越大该段相对越慢。保留落笔顺序和总沉积量。停笔、跨笔间隔与图层操作另排。输出帧比笔印多时先提高笔迹采样密度。

## 图像与视频命令

```powershell
python "$scripts/art_check.py" diff $basePng $candidate --strict
python "$scripts/art_check.py" diff $basePng $candidate --allow $allowed --map $changes --strict
python "$scripts/art_check.py" ink $inkPng --forbid $blocked --map $inkMap --strict
python "$scripts/art_check.py" motion $before $middle $after --roi $area --tol $noise
python "$scripts/film.py" audit $movie
python "$scripts/film.py" motion $movie --start $begin --end $end --xywh $x $y $w $h --tol $noise
python "$scripts/film.py" speed $movie $newMp4 --factor $factor --crf $crf
```

- 蒙版均为同网格、不带透明度的灰度图，非零表示选中。可省略蒙版选项。坐标框右、下边界不含在内。`--tol` 以通道码值计，核对精确一致时保留零。`--map` 不覆盖文件。
- diff 默认全图受保护。蓝色是允许区内差异，红色为其余差异。`--strict` 检出超容差的区外变化时返回非零。`raw_rgba_equal` 独立报告解码值是否相等，包含全透明像素下的颜色，不代表文件字节、配置或层结构相同。
- ink 用灰度黑白净线口径检查可见杂色、白色、透明和禁区。橙色为彩色，粉色为近白，黄色为禁区出现笔迹。`--strict` 将空图、无透明或上述疑点作为失败。灰色填块、非意图黑线仍须视觉检查。
- motion 要求单个动作。视频用显示时间秒和编码画幅的像素矩形，窗口内需至少五个独立采样帧。`untouched` 和 `finished` 按进度低于 0.15、高于 0.85 统计，只作诊断。透明画面先在同一衬底合成再测。
- audit 面向单视频轨、每包一帧的恒定帧率文件。默认完整解码。`--packets-only` 只查时间线与元数据。speed 接受零起点、偶数尺寸、无旋转的无声 CFR 视频，倍数可写分数且至少为一。输出 H.264 4:2:0 MP4，检查章节标题和时间。只用于普通 SDR 兼容输出。不保证输出更小，需复核文件大小、标签和画质。详见[视频验收](video.md)。

## 什么情况下应停用这些算法

- 没有可信锚点时，先看图。像素差不能判断原参考里哪处该保留，也不能替代对角色年龄、气质与表情的判断。
- curves 的中心线裁切不包含笔帽和轮廓外扩。对“后线不能穿出”的要求，将笔形与实际遮挡面求差，或在最终分辨率按覆盖率裁切，再独显验证。
- relight 的有符号差量用于保住已知外观。投影属于谁、哪些颜色是腮红或印花，须从原图与层依赖判断。
- pigment 需要已核准的局部终态。画天空、城市、云层或一笔会带起多种材质时，先用真实颜料和几何生成每个独立阶段。拿整张成图当目标会把“揭图”伪装成笔触。见[景物与落色](landscape.md)。
- film 的快速检查不会评估艺术效果或声音。声音时间线、素材范围和主观试听另行检查。
