# 蒙版、效果、版本和开放归档

[画室使用](studio.md) · [画具](drawing-tools.md) · [完整小样](../examples/fundamentals/satchel.py)

在工具根目录运行下面的命令。选未使用的输出目录。小样会从空画布画一个书包，给出遮住、移开、隐藏和单独看蒙版的状态。命令行和画室读取同一个工程。创建和配置联动目前用 Python，画室可以查看结果、切换图层和历史版本。

```powershell
$env:PYTHONPATH = (Resolve-Path ./engine).Path
python examples/fundamentals/satchel.py demo
python craft.py render demo/project mask-check.png --mask-for bag
python craft.py render demo/project bypass.png --bypass
python craft.py log demo/project
python craft.py archive demo/project handoff --psd
```

## 分清遮挡、跟随和重新绘制

- 书包完整保留，包组用 `masks=[dict(source="rail", invert=True, dynamic=True)]`。移动栏杆时遮挡区域跟着走。隐藏栏杆后蒙版停用。专用的隐藏蒙版默认仍起作用。
- source 是层或组的 ID。默认 space="canvas" 按画布位置取样，space="local" 用附着于目标的局部坐标。channel 取 alpha 或 luma。按顺序用 intersect、union、subtract、replace 组合。grow 控制扩张和收缩，feather 控制羽化，opacity 控制强度，enabled 可临时关闭。原有单个 mask 继续保留。--bypass 只跳过新增 masks 和 effects。
- `d.follow("shadow", "rail", gain=(1,1))` 从绑定时的相对位置起算，按画布横纵位移跟随。默认同时依赖显隐。需要独立开关时可在创建联动时加 visibility=False。该方法不计算转动后的反射或投影几何。遮挡形状大幅改变时要检查并重算接触影。
- `d.brush("pen", brush="dip_pen", pressure=[.1,1,.2])` 保存画笔参数。新笔迹使用 preset="pen" 得到独立参数。替换单个图片对象用 `d.replace_pixels(key, image)`，保持其他引用和旧版本使用的资源不变。

## 在保留原画的前提下调色

```python
from illustration_craft import Canvas
with Canvas.session("demo/project", actor="AI", note="皮革暖色和柔光", branch="暖色") as d:
    d.preset("暖", type="grade", temperature=.23, shadows=.09, vibrance=.08)
    d.edit("leather", effects=[dict(preset="暖", strength=.7)])
    d.style("原色", [])
    d.style("晨光", [dict(type="grade", exposure=.12, highlights=-.1)])
    d.style("晨光")
```

画布、组、层及对象上的 effects 按列表顺序处理。已有列表要保留时先取出再追加。单项可以带 masks、strength 和 enabled。命名的效果预设在渲染时读取，修改会影响引用它的项目内各处。style 选取一份整幅效果配置。这里的“原色”只关闭整幅效果，皮革局部效果仍然保留。

grade 调曝光、明暗、对比、色温、色调、饱和度和自然饱和度。还可选 balance、hsl、curves、map、blur、sharp、texture、glow、shadow、grain。参数见 [effects.py](../engine/illustration_craft/effects.py)。这些运算用于 sRGB 插画，不含相机 RAW 解码或相机配置文件。

需要特殊效果时，在可信的 Python 文件定义函数，输入为按层 ID 索引的独显图和具名参数，返回同画布大小的 RGBA 图。参考小样的 contact。用 `d.custom_pass("接触影", contact, ["rail","leather"], dict(softness=5, offset=10), id="shadow")` 新建。输入变化后用 `d.refresh_pass("shadow", contact, softness=7)` 主动重算。保存的是函数文本、输入 ID、参数和像素结果。读取工程不会执行里面的代码。依赖的其他函数、库和素材要另附。

## 真实历史和交换

- session 正常退出且有变更时保存一次。单独用 save 也可以。保留版本、父版本、写入前的当前版、时间、作者、分支和说明。空会话与抛错会话不提交。并发写入冲突会中止过期写入，保留自己的改动并和最新版本核对。只能复原已记录的提交，无法推断两次提交间的全部笔画。
- `python craft.py recover demo/project 版本号 --branch 试改` 会把旧状态另存为当前版。也可以把 revision 传给 session 从旧版继续。分支是版本说明和父子关系，共用一个当前版。没有自动合并。外部软件编辑时需另外保留实际修改记录。
- archive 输出的 project.zip 含普通目录、JSON、SVG 路径和素材与历史。proof.png 用来看成图。layers.ora 和可选 layers.psd 适合继续调像素层，带效果或遮罩的组可能合为一层，画布总效果以成图为准。editable.svg 方便改曲线，解除层蒙版和新增效果，擦除等部分仍为位图。index.json 记录合并组、蒙版和配方索引。灰度蒙版白色为保留。动态关联仅存于原工程。跨软件交付请在目标软件复查混合、文字、颜色及透明边。
