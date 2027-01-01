<div align="center">

# Illustration Craft

**从可编辑的第一笔，到能交给下一位创作者的分层原画**

绘画 Skill · Python / Skia 分层引擎 · 离线画室 · Live2D 素材准备

[快速开始](#快速开始) · [角色精绘](#角色精绘) · [Live2D 拆件](#live2d-拆件) · [PSD 检查](#psd-检查) · [开发与验证](#开发与验证)

</div>

![帆船、湖面与天空，使用随附的绘画脚本生成](docs/sail.png)

[查看这幅画的源代码](examples/fundamentals/sail.py) · [试画有动态遮挡的皮包](examples/fundamentals/satchel.py) · [用 JSON 画一片叶子](examples/fundamentals/leaf.json)

Illustration Craft 让人和 AI 围绕同一份画稿协作。你可以在画室圈出需要重画的袖口，保护已经满意的手指，让助手另存一版，再用原尺寸对照检查改动。工程保留笔迹、分层和版本历史，也可以导出 PSD 继续手绘。

**0.2.0 源码新增角色精绘和 Live2D 素材准备。** 需要时才读取对应手册。附带的检查脚本可直接读取现有 PSD，列出蒙版、剪贴与投影，生成离线部件试移页。它不会改写输入文件。模型绑定与实机试动仍在 Live2D Cubism Editor 中完成。

## 快速开始

| 想做什么 | 从哪里开始 |
|---|---|
| 在现有绘画软件里使用方法手册 | 将 [skills/illustration-craft](skills/illustration-craft) 整个目录复制到宿主的技能目录。使用脚本时才需要相应依赖 |
| 在 Windows x64 上使用配套画具和画室 | 从 [Releases](https://github.com/nivalis2284-art/Illustration-Craft/releases) 取对应版本的完整 ZIP 和 SHA256SUMS.txt。自动生成的 Source code 只含源码 |
| 使用主分支新功能或在其他平台运行 | 见[源码运行](#开发与验证)。已发布二进制包的功能以相应版本为准 |

### 交给 AI 安装

复制下面的请求给能运行本机命令的助手。

~~~text
请安装 https://github.com/nivalis2284-art/Illustration-Craft，保留个人作品并先备份同名旧技能。
需要角色精绘和 Live2D 预检功能，请核对下载版本是否包含 scripts/character_check.py。
在 Windows x64 上优先用含此功能的官方完整包，按该版本 SHA256SUMS.txt 验证后解压。
在 Codex 中从解压后的技能根目录运行 bin/windows-x64/runtime/python.exe -I -B -X utf8 scripts/install.py。
若无匹配的完整包，请按仓库 docs/build.md 从源码配置独立环境和技能目录，保留源码工程。
运行 doctor、自检脚本和 --help，告知安装位置、版本及重新加载方法。
~~~

### 手动体验

Windows 完整包内置隔离运行时。核对文件哈希后完整解压，双击 install.cmd 安装至 Codex。默认使用用户目录下的 .codex，设置了 CODEX_HOME 时以它为准。同名旧技能备份到该目录的 backups 下。新开会话后可以这样试用。

> 用 $illustration-craft 在当前工作区运行随附的帆船示例，保存可编辑工程，打开画室供我查看。

也可以直接双击 studio.cmd，或从解压后的技能根目录运行下列 PowerShell 命令。示例工程请用新目录。

~~~powershell
$skill = (Get-Location).Path
$craft = Join-Path $skill 'bin/windows-x64/craft.exe'
$library = Join-Path $HOME 'Illustration Craft/Artwork'
& $craft doctor
& $craft run "$skill/examples/fundamentals/sail.py" "$library/湖面"
& $craft studio --root $library
~~~

## 角色精绘

| 你遇到的问题 | 助手需要核实的证据 | 参考 |
|---|---|---|
| 手指越修越短，袖口成了折线 | 指甲、关节暗阶、遮挡负形、袖口切线 | [角色精绘](skills/illustration-craft/references/character-refinement.md) |
| 书脊扭曲，扣件和皮面看起来一样 | 透视盒、连接轴、反射范围及接触影 | [结构](skills/illustration-craft/references/structure.md) · [材质](skills/illustration-craft/references/surfaces.md) |
| 线条放大有台阶，缩小又发虚 | 对照源层、合成和展示尺寸，分开检查墨线和柔影 | [边缘质量与对称](skills/illustration-craft/references/edge-quality.md) |
| 精修一个局部改变了其他区域 | 先确认通过版本、允许区和保护点，再检查文件回读差分 | [分层复验](skills/illustration-craft/references/layers.md) |

[本地画室](docs/studio.md)支持拉帘对照、框选批注、保护区和版本回顾。画具保存普通工程目录，可通过 Python 脚本或 JSON 调整对象。导出支持 PNG、JPEG、WebP、SVG、ORA、PSD 和工程 ZIP。不同软件对蒙版与混合效果的解释可能有差异，请同时保留母稿与无损合成图。

## Live2D 拆件

例如给助手这样一项任务。

> 这张角色主要做转头、眨眼和说话，外套轻微摆动，握书姿势不变。先读 PSD，列出建议拆件、投影和需要补绘的范围。暂时不改图。

1. [规划运动](skills/illustration-craft/references/live2d/planning.md)。从动作和遮挡决定拆件粒度，固定握姿可整手保留。
2. [复核眼口](skills/illustration-craft/references/live2d/face.md)。给独立睫毛补根部，检查闭眼、微张与口腔边界。
3. [检查遮挡与投影](skills/illustration-craft/references/live2d/overlap.md)。肩带归属包体，按空间顺序遮挡。外套移开多少，衬衫就补到相应范围并留余量。
4. [准备导入副本](skills/illustration-craft/references/live2d/import.md)。保留绘画母稿与可编辑拆件，记录需要在 Cubism 重建的剪贴和驱动关系。把已试过的状态和仍待绑定的动作分开交接。

## PSD 检查

以下示例从源码仓库根目录执行。安装版可在技能目录用上面的 & $craft run 调用 scripts/character_check.py。

~~~powershell
$check = 'skills/illustration-craft/scripts/character_check.py'
python $check psd '角色拆件.psd' --summary
python $check psd '角色拆件.psd' --compare '导入副本.psd' --viewer '部件试移.html'
python $check image '透明唇线.png' --strict
~~~

- **检查 PSD** 会输出 JSON。去掉 --summary 可查看每个组和图层的路径、坐标与待查项。--compare 比较文件保存的合成预览。要验证独立图层和真实渲染，另看[工具手册](skills/illustration-craft/references/tools.md)。
- **部件试移** 允许选择移动层和固定层，拖动查看根部和遮挡余量。页面包含隐藏层原始像素，忽略蒙版、剪贴和组效果，请留在本地。输出使用新文件名。
- **检查镜像** 默认用画布中线，可指定 --axis。严格检查适用于明确要求镜像的部件。头发、持物和偏侧光照仍要结合构图判断。

## 开发与验证

在仓库根目录使用 CPython 3.12。以下为 Windows PowerShell 示例，其他平台可按系统选择虚拟环境解释器和可用的依赖版本。

~~~powershell
python -m venv .venv
$py = '.\.venv\Scripts\python.exe'
& $py -m pip install -r requirements-lock.txt
& $py -m pip install -e . --no-deps
& $py craft.py doctor
& $py craft.py run examples/fundamentals/sail.py '作品库/湖面'
& $py craft.py studio --root '作品库'
~~~

~~~powershell
& $py -m pip install pytest playwright
& $py -B -m pytest -q tests
& $py -m playwright install chromium
& $py -B tools/studio_smoke.py
& $py -B tools/collaboration_smoke.py
~~~

[绘画 Skill](skills/illustration-craft/SKILL.md) · [命令速查](docs/cli.md) · [笔刷与路径](docs/drawing-tools.md) · [蒙版与调色](docs/round2.md) · [协作与演示](docs/collaboration.md) · [Windows 构建与复验](docs/build.md)

## 使用边界与致谢

- 画室默认仅监听本机地址。完整包包含画具和本地画室，AI 能力由宿主提供。craft run 对 Python 脚本使用当前用户权限，只运行审阅过的代码。个人作品和自写脚本保存在安装目录以外。
- 工程回顾来自已保存的版本。根据成图重新编排的绘制演示应注明重建。视频编解码等扩展按需准备。
- 部分绘画方法参考 [Nibelle Studio](https://github.com/luern0313/Nibelle-Studio)，保留其 [MIT 许可](licenses/Nibelle-MIT.txt)。第三方组件及仓库自有部分的许可状态见 [NOTICE](NOTICE.md)。
