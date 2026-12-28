# 可选绘制工具

遇到重复计算时再取用这些函数。画什么、哪里该留复线、哪条线该收笔、阴影要不要拆分，由画者根据参考与实际预览决定。完整的[帆船小样](../examples/fundamentals/sail.py)可在本机独立生成。

## 用一小块局部先试画

```python
from illustration_craft import Canvas, gradient

doc = Canvas(800, 600)
piece = doc.group("一枚叶片", id="leaf")
paint = doc.layer("色面", piece)
d = "M118 466Q112 142 655 101Q595 509 118 466Z"
base = paint.fill(d, gradient([100,100,510,530], "#e6ba65", "#427e76"))
dark = doc.layer("叶脉暗部", piece, blend="multiply", opacity=.58)
dark.stroke("M125 464Q431 322 591 155", "#244e54", 17, "soft_brush",
            pressure=[.2, 1, .65, .04], clip=base["id"])
lit = doc.layer("透光", piece, blend="screen")
lit.light((465,172), 214, "#ffd588", .74, clip=base["id"])
line = doc.layer("脉络", piece, id="vein")
line.stroke("M68 501Q386 344 654 101", "#253f44", 9, "dip_pen",
            pressure=[[0,.1],[.13,.94],[.58,.61],[1,.03]], seed=17)
doc.save("leaf-study")
doc.export("leaf-proof.png", supersample=2)
doc.export("leaf-outline.svg")
doc.export("leaf-centerline.svg", outline=False)
```

- 笔压曲线的横坐标按整笔弧长归一化。控制点需严格递增。先用起、行、收几处压力检查轮廓，再增加变化。width 是画布上的名义宽度。taper、tilt、rotation、speed、flow、grain、wetness、dryness、seed 各自控制形状或沉积。宽度、供墨和覆盖强度要分开调。
- 细线和勾线可试 fine_ink、dip_pen、brush_ink。干擦和草稿可试 dry_brush、graphite。铺色可试 paint_brush、watercolor、soft_brush。它们是程序笔刷，水彩只模拟沉积和边缘。不同软件会以不同方式显示粒纹。
- 刺绣用 Layer.stitch，按单条连续路径的弧长和相位生成。褶皱上的条带可用 Layer.stripe，在方向一致的两根引导线之间插值。引导线的等弧长位置需对应，遇转折、反面或遮挡请分段重画。跨多段路径时分别传入相位。
- 用 Layer.erase 只擦当前层。对象 clip 使用同坐标系下另一个路径对象的 ID，图层 mask 使用局部坐标下的图层 ID。蒙版层可设 visible=False。半透明和阴影先看片组整体，重复覆盖时组透明度只应该应用一次。组本身不放笔画，给它创建绘制子层。
- Layer.shadow 可以复用封闭形状的变换做偏移模糊投影。投影方向和边缘虚实仍取决于受光面与间隙。Layer.light 可给出局部柔光，宜配合剪裁和独立图层。需要可逆修改时使用图层的 colorMatrix、blur 或 blend，交换文件可能只保留渲染结果。
- 用 doc.edit(id, **changes) 和 doc.restore(id) 修改对象属性或撤回最近一次该对象的属性修改。再次 save 创建新版本。先把整幅与局部在同一网格比较，再独显图层检查透明度和越界。应用在现有工程时先另存。完整操作录制和观赏性重建不在这里验收。

## 命令行

未安装命令入口的源码目录可直接使用 `python craft.py`。参阅[工具速查与可运行小样](../skills/illustration-craft/references/workbench.md)。常用操作包括 proof 生成临时局部、坐标网格或缩图，sample 多点取色，inspect 查层和笔迹，edit 改一个对象，log 查看实际存档，diff 检查改动位置。check 读取工程、验证结构、解析路径并检查当前图像资源，不执行工程脚本，不保证作品画得合理。

使用 `Canvas.save(folder, note="…")` 手动决定何时提交画稿。程序为这次保存自动写入 UTC 时间、同目录父版本和可选简述。旧记录可能缺失字段。另存新工程会从当前状态开始，保留原目录才能保住整个版本链。ZIP 导出打包已经落盘的工程。此阶段尚不能自动捕获任意外部软件改动、未保存的试画或同时写入的冲突。

可用 `python examples/fundamentals/plume.py study` 生成试笔卡。上方羽枝由独立矢量笔迹和轮廓剪裁构成，投影可关闭，文字是透明像素块。下方按同一路径和归一化压力绘制八种笔，名义宽度因媒介而异。plume.png 使用两倍超采样。对照原生层与 ORA 请用相同采样规格，交换时栅格化与逐层合成可能产生舍入差。

安装方法见[画室说明](studio.md)。以下命令在同一目录运行，假设上面的小样已经保存。

```powershell
craft check leaf-study
craft render leaf-study leaf.png --ss 2
craft export leaf-study vein.png --only vein --region 50 60 640 470
craft export leaf-study leaf.svg --centerline
craft export leaf-study leaf.psd
craft export leaf-study leaf.ora
craft import leaf.svg new-study
```

也可把 craft 换成 `python -m illustration_craft`。画室用于树状编辑与检查，修改路径节点需在 Python 或 SVG 编辑器中进行。导出前核对当前版本与目的应用。SVG 或 PSD 都不足以表达所有笔触参数、版本和批注。

## 旧工程适配

`python extensions/nibelle_import.py source.nibl new-paths` 只读解析场景曲线、压力和组信息。请指定新目录。查看 migration.json 里的缺失引用、跳过的着色器和效果。它不执行外来 WGSL。

`python extensions/appearance_layers.py new-plates base.png subject.png paper.png` 按从后到前的顺序导入同尺寸、同坐标系的独立渲染图。第一张可为不透明底图，其余须含真实透明区域。先在源工程中隐藏前景、背景和相邻部位，分别导出 RGBA。保留被遮住的内容，复核关闭邻层后是否出现重算的轮廓光。

只有连续合成图时，显式加 `--difference` 可以估算原顺序下的外观对照。前后同色、前景遮住的部分无法从色差恢复，不可用作独立角色分件。Python 中 `collect_isolated` 接收独立透明图，旧接口 `collect` 仅供合成对照。

同一作品可并存外观稿、路径稿、原生工程和发布图。核对时，先看基准画面的原尺寸合成，再试关人物、隐藏标题、独显线稿和真实图层回读。PSD 合成预览匹配不代表每个图层都正确。
