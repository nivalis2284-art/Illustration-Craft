# 署名与随附组件

Illustration Craft 的绘画方法参考了 [luern0313 / Nibelle Studio](https://github.com/luern0313/Nibelle-Studio)。随附的 Nibelle MIT 许可全文位于源码和安装包的 `licenses/Nibelle-MIT.txt`。使用本绘画引擎无需 Nibelle。

本仓库尚未为新增代码、示例和文档指定统一对外许可。各第三方材料保留各自的版权与许可。原始私人作品和工程不在发布包内。

## Windows x64 成品包

- CPython 3.12.10 embeddable x64 的许可见 `bin/windows-x64/runtime/LICENSE.txt`。
- 构建时从 Visual Studio Build Tools 的 x64 Redist 目录附带 Microsoft Visual C++ 运行库。对应组件由 Microsoft 提供。
- 围绕绘画和文件交换打包的 Python 依赖列于 `licenses/windows-x64.lock`。各轮子自带的许可与声明保留在 `bin/windows-x64/runtime/site-packages` 下，包含各自的 `*.dist-info/licenses`。
- 源码目录下对应的版本与校验清单位于 `packaging/windows-x64.lock`。视频工具用到的 FFmpeg 和 PyAV 未随包分发。
