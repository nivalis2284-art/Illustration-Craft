# 交接到 Cubism

## 先核对交付用途

保留拆件源稿、无损合成预览与部件映射。实际导入只处理新副本。针对目标 Editor 版本核对官方 [素材分割](https://docs.live2d.com/zh-CHS/cubism-editor-manual/divide-the-material/) 和 [PSD 制作注意事项](https://docs.live2d.com/zh-CHS/cubism-editor-manual/precautions-for-psd-data/)。下面将格式要求、建议和需人工判断的项分开。

- **格式**。用 PSD、RGB、每通道 8 位。推荐 sRGB，转换前记录并核对原色彩管理。清理工作路径。为每个可动件保留一个有完整形状的像素层。图层及组名尽量唯一，沿用既有命名与层级以利重新导入。保留画布、像素位置、角色方向约定，另记更名映射。
- **呈现**。处理图层蒙版、填充不透明度、图层样式、智能对象和剪贴关系。静态同动的色面可在副本中按件合成，填充效果烘入预期外观。需要动画的阴影、眼睛裁切与遮挡要保留独立像素，在模型中重建约束。不要将眼白与虹膜整组合并。即使编辑器接受某种混合模式，也要逐项比合成。检查隐藏备选层、白底、草图是否计划导入。不要依据名称自动删层。
- **验收**。保存后重新打开，先逐件核对名称、偏移、透明边缘和遮挡，再对齐相同背景下的实渲。导入副本后检查绘制顺序、混合、裁切 ID、缩放和边缘。重新导入先用可回退的模型副本，比对图层对应、网格与参数。分别记录实际试过的口型、眨眼、转头、物理摆动和组合值。预检不能证明导入或绑定成功。

## 本地预检

从技能根目录调用 [character_check.py](../../scripts/character_check.py)，Windows 完整包可把 python 换成 & ./bin/windows-x64/craft.exe run。源代码环境使用 NumPy、Pillow 和 psd-tools。默认只读，按需指定全新的 HTML 路径。

~~~powershell
python scripts/character_check.py psd 拆分.psd --summary
python scripts/character_check.py psd 拆分.psd --compare 导入.psd --viewer 检查.html
~~~

输出 JSON。rows 按面板由上至下含组编号，path 为逐级名称。counts 汇总待复核项，含重名、隐藏、剪贴、蒙版、混合与非像素层。组也会计入对应的风险数。profile 仅读取 ICC 描述，缺失或名称不像 sRGB 时提示人工确认。shadow_hints 解析「投影_来源→接收面」，只提供名称线索。没有这种命名时手建来源表。--strict 在有待复核项或预览不同的情况下返回 1，不能把风险数当作错误数。

--compare 仅比较画幅和模式相同的 8 位 RGB 或 RGBA 保存预览，忽略 ICC 转换。预览可能过时或有白底。另用实际重合成的透明 PNG 与 [差分工具](../tools.md) 核验。--viewer 会把包括隐藏内容在内的像素层写进本地 HTML，含私有素材时仅内部使用。可指定一个固定层和一个移动层，换衬底、试移或查看根部。忽略蒙版与组效果，不能模拟实际网格。大文件先用 --summary 看规模。
