# 从源码运行和构建

## 只使用绘画方法

把 [skills/illustration-craft](../skills/illustration-craft) 整个文件夹放进宿主的技能目录即可阅读或使用画法。源码树里的这个目录不含预编译程序。要一次安装画具和画室，请使用 Windows 发布 ZIP。

## 开发环境

以下命令从源码根目录运行。建议在 Windows x64 使用 CPython 3.12，安装时需要网络或本地依赖缓存。

```powershell
python -m venv .venv
$py = '.\.venv\Scripts\python.exe'
& $py -m pip install -r requirements-lock.txt
& $py -m pip install -e . --no-deps
& $py craft.py doctor
& $py craft.py run examples/fundamentals/sail.py '作品库/湖面'
& $py craft.py studio --root '作品库'
```

`craft.py` 从源码根目录定位引擎和画室。单独安装非编辑模式的 Python 包时，仅安装引擎模块。历史格式适配器和视频工具按需查阅各自的说明。

## 构建 Windows 发布包

需要 Windows x64、64 位 CPython 3.12、带 x64 C++ 工具和 Windows SDK 的 Visual Studio 2022 Build Tools。构建脚本用 setuptools 查找 MSVC 和可再分发的 x64 运行库目录。

```powershell
& $py -m pip install setuptools==84.0.0
& $py packaging/build.py
```

脚本下载并校验 Python 3.12.10 嵌入包，按 [哈希锁定清单](../packaging/windows-x64.lock) 取得二进制依赖。它编译 [启动器](../packaging/launcher.c)，按目录清单组装 Skill，完成一次实际绘画自检，然后生成 ZIP 和 SHA256SUMS.txt。默认缓存位置为 build/cache，产物写入 dist。可用 `--cache` 和 `--out` 改变位置。不要把 dist 或开发虚拟环境提交到 Git。

运行时以程序自身位置定位模块。内置解释器通过 python312._pth 隔离系统模块搜索路径。CLI 和画室共用同一份引擎，`run` 仍可导入绘画脚本旁的用户模块。程序不会为打开普通画稿而运行其中的脚本。

## 验证

```powershell
& $py -m pip install pytest playwright
& $py -m playwright install chromium
& $py -B -m pytest -q tests
& $py -B tools/studio_smoke.py
& $py -B tools/collaboration_smoke.py
& $py -B packaging/smoke.py dist/illustration-craft-0.2.0-windows-x64.zip --browser
```

发布包测试使用临时 CODEX_HOME，预置同名旧版，检查备份后移走解压源目录，再用安装结果执行画稿。子进程 PATH 只含系统目录，并故意设置无效的 Python 环境变量。测试包含中文与空格路径、批量绘制、版本恢复、图像导出、PSD / ORA / SVG 回读和本机画室。去掉 --browser 可以只检查网页响应。上述测试不替代其他机器以及 Photoshop、Krita 的实际显示验证。
