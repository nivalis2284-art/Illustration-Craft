# 命令行速查

安装版中，`$skill` 为包含 SKILL.md 的目录，`$craft` 为其下的 `bin/windows-x64/craft.exe`。在用户的作品目录中运行。使用源码时，将 `& $craft` 换为 `python craft.py`。

## 用 JSON 绘制第一片叶子

```powershell
& $craft doctor
& $craft new '作品/叶子' 160 112
& $craft draw '作品/叶子' "$skill/examples/fundamentals/leaf.json" --note '完成色面和叶脉'
& $craft export '作品/叶子' '叶子.png' --scale 4
& $craft inspect '作品/叶子'
& $craft log '作品/叶子'
& $craft studio --root '作品'
```

[leaf.json](../examples/fundamentals/leaf.json) 是一批完整的绘制命令。数组中的操作按顺序执行。分组和绘画层要有独立的 id 和 name。创建子层时用 parent 引用分组。笔迹的 layer 指向已建立的绘画层，d 使用 SVG 路径字符串。支持 group、layer、fill、stroke、erase 和 light。整批通过检查后才保存。

## 用 Python 表达画法

```powershell
& $craft run "$skill/examples/fundamentals/plume.py" '作品/试笔'
& $craft run "$skill/scripts/selftest.py"
```

自写脚本可直接导入 `from illustration_craft import Canvas, gradient`。当前目录保持不变，脚本旁的 Python 模块可导入。示例见[画师速查](../skills/illustration-craft/references/workbench.md)。Windows 完整包的运行库与系统 Python 隔离，未附带 pip。需要其他依赖时可以在独立开发环境中使用源码。

## 继续修改

| 命令 | 用途 |
|---|---|
| `sample`、`proof`、`diff` | 取色、检查局部、比较图像或工程 |
| `inspect`、`feedback` | 查看图层、对象和画室保存的批注 |
| `edit`、`style` | 调整指定对象或应用已存样式 |
| `save` | 用 --note 给磁盘上已有的状态创建检查点 |
| `log`、`restore`、`recover` | 查看真实记录，恢复已存版本并保留旧版本 |
| `render`、`export`、`archive` | 渲染、导出交换文件或完整分层归档 |
| `import`、`check` | 导入新工程、检查画稿数据 |
| `run`、`studio` | 主动运行受信任脚本、打开本机画室 |

```powershell
$old = (& $craft log '作品/叶子' | ConvertFrom-Json)[0].revision
& $craft edit '作品/叶子' shape '{"color":"#345693"}' --expect $old
& $craft restore '作品/叶子' $old
& $craft check '作品/叶子'
& $craft archive '作品/叶子' '叶子交付' --psd
```

部分 PowerShell 版本会处理 JSON 中的引号，可改用 `'@changes.json'` 传递 UTF-8 文件。画室里尚未保存的改动请在画室内保存。多人协作时先读最新批注，并使用 --expect 防止覆盖更新。每个子命令都可用 --help 查看完整选项。
