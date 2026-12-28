<div align="center">

# Illustration Craft

**可编辑、可协作的 AI 插画创作工具**

绘画 Skill · 命令行分层引擎 · 本地离线画室

[快速开始](#快速开始) · [如何工作](#如何工作) · [文档](#文档) · [边界与致谢](#边界与致谢)

</div>

![由随附 Python 绘画脚本从空白画布绘制的帆船与湖面](docs/sail.png)

<p align="center"><sub>由 <a href="examples/fundamentals/sail.py">examples/fundamentals/sail.py</a> 从空白画布直接绘制，所有颜色、曲线、笔压与图层均保留在可编辑工程中。</sub></p>

---

大多数 AI 生图止步于一张扁平像素图：局部画错只能重抽，线条、遮挡与光影无法拆开调，也很难接回常规绘画软件精修。

**Illustration Craft 的目标不是伪造人类绘画过程**，而是探索 AI 作为一种新的艺术生产工具——让普通创作者以更低的成本，得到**分层、可编辑、可局部修改、可追溯版本**的高质量插画。

## 如何工作

项目由三部分组成，可以整套使用，也可以只取其中的绘画方法手册：

| 模块 | 位置 | 做什么 |
|---|---|---|
| **绘画 Skill** | [`skills/illustration-craft/`](skills/illustration-craft/SKILL.md) | 20 份专题方法手册与 7 个辅助脚本，覆盖构图、校形、遮挡、衣褶、光影、分层验收与演示编排 |
| **分层引擎与 CLI** | [`engine/`](engine/illustration_craft) · [`craft.py`](craft.py) | 基于 Python 与 Skia 的命令行画具，通过脚本或 JSON 落笔，以普通文件夹保存工程与版本历史 |
| **本地离线画室** | [`studio/`](studio) | 运行在本机浏览器的工作台，用来看进度、对照参考、框选批注、保护满意区域与导出交付 |

它产出的不是一次性贴图，而是带结构关系的工程。下面这段来自 [satchel.py](examples/fundamentals/satchel.py) 的真实脚本，演示了压感笔触、针脚与动态遮挡蒙版：

```python
from illustration_craft import Canvas, gradient

d = Canvas(760, 480)
rail = d.layer("横栏", id="rail")
rail.fill("M0 305H760V344H0Z", gradient([0, 305, 0, 344], "#ffdf9e", "#102d40"))

# 书包保持完整绘制，用动态蒙版由横栏实时裁切；移动或隐藏横栏时，完整轮廓自动露出
bag = d.group("书包", id="bag", masks=[dict(source="rail", dynamic=True, invert=True)])
body = d.layer("皮革", bag, id="leather")
d.brush("edge", brush="dip_pen", pressure=[0.08, 0.87, 1, 0.56, 0.03])
body.stroke("M181 239Q170 176 211 178L512 184", "#ffde87", 5, preset="edge")
body.stitch("M187 213L185 258Q185 276 211 276L510 282", "#ffe2a0", 2, 9)

d.save("demo/project", actor="AI", note="完成皮革主体与横栏遮挡")
```

除 Python 脚本外，也支持 JSON 批量绘制（见 [leaf.json](examples/fundamentals/leaf.json)）、非破坏性局部调色与整幅风格切换，以及自定义合成 pass。

## 像和画师协作一样改画

打开本地画室后，人和 AI 可以围绕同一份工程目录配合工作：

- **实时跟进画面**：画室每约 1.8 秒检测工程版本，空闲时自动刷新最新画面并尽量保留当前缩放与取景。
- **框选批注与像素级保护区**：拉帘对照原图或旧版，框选需要修改的局部写明意见，AI 用 `craft feedback` 读取坐标与关联对象；对已经满意的区域勾选保护后，AI 提交保存时会自动按原尺寸比对保护区像素，避免改坏已通过的局部。
- **真实版本历史**：每次提交记录版本、父节点、分支、作者与说明，支持随时恢复旧版，也支持合并双方不冲突的属性调整。
- **开放格式交接**：原生工程以普通目录保存（JSON + SVG 路径 + 相对路径资源），并支持导出 `PNG`、`JPEG`、`WebP`、`SVG`、`ORA`、`PSD` 与工程 ZIP，方便随时带入其他软件继续手修。

## 快速开始

### 一键交给 AI 配置（推荐）

如果你正在使用带命令行能力的 AI 客户端（如 Codex、Claude Code、Antigravity、Cursor 等），可以直接复制下面这段指令发给 AI，由它完成下载、校验、安装与自检：

```text
请帮我自动安装并配置 Illustration Craft（仓库：https://github.com/nivalis2284-art/Illustration-Craft）：

1. 检查当前系统环境：
   - Windows x64：从该仓库最新 Release 下载 `illustration-craft-*-windows-x64.zip` 与 `SHA256SUMS.txt`（不要下 GitHub 自动生成的 Source code），校验 SHA-256 后解压到临时目录。
     - 若你当前是 Codex 环境，直接运行解压目录内的 `bin\windows-x64\runtime\python.exe -I -B -X utf8 scripts\install.py`（不要运行带 pause 的 `install.cmd`）。
     - 若你是其他 AI 客户端（如 Claude Code / Antigravity / Cursor 等），先备份已有同名技能目录，再将解压出的整个 `illustration-craft` 文件夹安装到你对应的 skills 目录中。
   - macOS / Linux（或 Release 尚未上传安装包时）：克隆该仓库到本地目录，用 Python 3.12+ 创建虚拟环境并安装 `requirements-lock.txt` 与 `pip install -e . --no-deps`，将 `skills/illustration-craft` 安装到你对应的 skills 目录。
2. 安装完成后执行自检：运行 `craft doctor`，并用随附的 `examples/fundamentals/sail.py` 在 `~/Illustration Craft/Artwork/` 下生成一个新名称的测试工程确认绘制正常。
3. 清理临时下载文件，向我汇报最终安装路径、自检结果、测试工程位置，以及是否需要新开会话才能生效；最后问我是否现在就打开本地画室查看。
```

### 手动安装：Windows x64 完整包

成品包内置隔离的 Python 运行时、绘画依赖与本地画室，**无需预装 Python、Nibelle 或商业绘画软件**，绘画与画室均可离线运行（包内不含 AI 模型，模型由宿主提供）。

1. 从仓库 **Releases** 下载 `illustration-craft-0.1.0-windows-x64.zip`（GitHub 自动生成的 Source code 仅含源码），完整解压到普通目录。
2. 进入解压后的 `illustration-craft` 文件夹，双击 **`install.cmd`**，自动安装至 `%CODEX_HOME%\skills\illustration-craft`（未设置时默认为 `%USERPROFILE%\.codex`），同名旧版会备份至根目录 `backups`。
3. 新开会话，发送指令试画：

```text
用 $illustration-craft 在当前工作区运行随附的帆船示例，保存可编辑工程，打开画室供我查看。
```

只想直接体验画室时，双击 **`studio.cmd`** 即可打开（默认作品库为个人目录下的 `Illustration Craft/Artwork`）。

<details>
<summary>其他方式：命令行直接试跑 / 仅安装 Skill / 从源码运行与测试</summary>

#### 1. 在完整包目录中直接用命令行试跑

```powershell
$skill = (Get-Location).Path
$craft = Join-Path $skill 'bin/windows-x64/craft.exe'
$library = Join-Path $HOME 'Illustration Craft/Artwork'

& $craft doctor
& $craft run "$skill/examples/fundamentals/sail.py" "$library/湖面"
& $craft studio --root $library
```

> 示例需要尚未存在的工程名；请将个人作品与自写脚本放在安装目录之外。

#### 2. 仅使用绘画方法手册（Skill）

把 [`skills/illustration-craft/`](skills/illustration-craft) 整个文件夹放入宿主的技能目录即可单独阅读与使用，不要求配套引擎或特定软件。

#### 3. 从源码运行与验证（Windows x64 / Python 3.12）

```powershell
python -m venv .venv
$py = '.\.venv\Scripts\python.exe'
& $py -m pip install -r requirements-lock.txt
& $py -m pip install -e . --no-deps

& $py craft.py doctor
& $py craft.py run examples/fundamentals/sail.py '作品库/湖面'
& $py craft.py studio --root '作品库'
```

运行单元测试与浏览器冒烟检查：

```powershell
& $py -m pip install -e ".[psd,test]"
& $py -B -m pytest -q tests
& $py -m playwright install chromium
& $py -B tools/studio_smoke.py
& $py -B tools/collaboration_smoke.py
```

重新构建 Windows 发布包见 [docs/build.md](docs/build.md)。

</details>

## 文档

| 文档 | 内容 |
|---|---|
| [SKILL.md](skills/illustration-craft/SKILL.md) | 插画创作、临摹、局部精修与交付验收入口 |
| [docs/cli.md](docs/cli.md) | 命令行速查（`new` / `draw` / `run` / `edit` / `log` / `restore` / `archive`） |
| [docs/drawing-tools.md](docs/drawing-tools.md) | 画笔、路径与绘图脚本参考 |
| [docs/round2.md](docs/round2.md) | 动态蒙版、位移随动、调色预设、自定义 pass 与开放归档 |
| [docs/studio.md](docs/studio.md) | 本地画室操作、图层整理与各导出格式边界 |
| [docs/collaboration.md](docs/collaboration.md) | 实时跟随、批注、保护区、合并冲突、真实回顾与独立演示（[arc.json](examples/fundamentals/arc.json)） |
| [docs/build.md](docs/build.md) | 源码运行、Windows 打包与测试复验 |

## 边界与致谢

- **安全边界**：`craft run` 会以当前用户权限执行 Python 脚本，请仅运行自己编写或审阅过的代码；画室默认仅监听 `127.0.0.1` 随机端口，无外链与上传，请勿转发到公网。
- **真实记录 vs 演示**：画室「回顾」严格对应实际提交的工程历史；逐笔动画「演示」是另行编排的独立数据，不以重建演示冒充未记录的真实手绘过程。
- **跨软件交换**：导出 `SVG / ORA / PSD` 时，不同软件对滤镜、组蒙版和混合模式的解释可能有差异，请保留原工程与合成预览；历史格式适配与视频编解码（如 FFmpeg / PyAV）为可选扩展，需另行准备。
- **致谢与许可**：部分绘画方法参考并致谢 [luern0313 / Nibelle Studio](https://github.com/luern0313/Nibelle-Studio)（[MIT](licenses/Nibelle-MIT.txt)），使用本引擎无需 Nibelle。随附组件说明见 [NOTICE.md](NOTICE.md)；新增代码、文档与示例的对外许可尚未最终指定，发布前请补充 `LICENSE`。
