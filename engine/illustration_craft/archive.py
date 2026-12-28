"""Portable artwork delivery from an on-disk revision. No executable project imports."""

from pathlib import Path
from tempfile import TemporaryDirectory
import copy
import json
from .document import Canvas
from .exchange import baked
from .effects import expand


def archive(project, destination, psd=False):
    dest = Path(destination).resolve()
    if dest.exists():
        raise FileExistsError(dest)
    doc = Canvas.open(project)
    head = doc.data["revision"]
    dest.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=dest.parent) as tmp:
        root = Path(tmp) / "art"
        root.mkdir()
        doc.export(root / "proof.png")
        doc.pack(root / "project.zip")
        base = copy.copy(doc)
        base.data = dict(doc.data, effects=[], masks=[])
        base.export(root / "layers.ora")
        if psd:
            base.export(root / "layers.psd")
        vector = copy.copy(base)
        vector.data = dict(
            base.data,
            layers=copy.deepcopy(doc.layers),
            objects=copy.deepcopy(doc.objects),
        )
        # Keep unmasked vectors editable even for groups flattened by pixel formats.
        for item in vector.layers + vector.objects:
            for k in ("masks", "mask", "effects"):
                item.pop(k, None)
        vector.export(root / "editable.svg")
        meta = {
            k: doc.data.get(k)
            for k in (
                "width",
                "height",
                "revision",
                "brushes",
                "effectPresets",
                "effects",
                "styles",
                "masks",
                "layers",
            )
        }
        meta["references"] = []
        meta["bakedGroups"] = [
            l["id"] for l in doc.layers if l.get("group") and baked(l)
        ]
        for i, node in enumerate([doc.data, *doc.layers, *doc.objects]):
            key = "@canvas" if i == 0 else node["id"]
            row = {"id": key}
            if recipe := node.get("recipe"):
                # Archived as text. Never execute a recipe implicitly.
                row["source"] = f"recipe-{i}.py.txt"
                (root / row["source"]).write_text(recipe["source"], "utf8")
                row["parameters"] = recipe["parameters"]
                row["render"] = f"recipe-{i}.png"
                doc.render(only=key).save(root / row["render"])
            sets = [node.get("masks", [])]
            if node.get("mask"):
                sets.append([dict(source=node["mask"], space="local")])
            for f in node.get("effects", []):
                sets.append(
                    expand(f, doc.data.get("effectPresets", {})).get("masks", [])
                )
            for j, masks in enumerate(sets):
                if not masks:
                    continue
                name = f"mask-{i}-{j}.png"
                temp = copy.copy(doc)
                temp.data = copy.deepcopy(doc.data)
                owner = temp.data if i == 0 else temp.find(key)
                owner["masks"] = masks
                temp.render(mask_for=key).convert("L").save(root / name)
                row.setdefault("maskFiles", []).append(
                    dict(slot=j, file=name, spec=masks)
                )
            if len(row) > 1:
                meta["references"].append(row)
        (root / "index.json").write_text(
            json.dumps(meta, ensure_ascii=False, indent=2), "utf8"
        )
        (root / "说明.txt").write_text(
            f"工程版本 {head}\n"
            "proof.png 是最终外观。project.zip 是包含存档与笔迹的编辑源。\n"
            "layers.ora 和可选 PSD 保留分层，画布总效果另见成图。带蒙版或效果的组可能合成为单层，见 index.json 的 bakedGroups。\n"
            "editable.svg 便于独立修改曲线，解除层蒙版与新效果，擦除等仍会栅格化。外部工具不会同步跨层依赖。\n"
            "mask 文件是全画布灰度，白色表示保留。自定义效果同时附源码文本、参数与像素结果。打开文件不会执行代码。\n"
            "创作脚本和工程外的素材请另行留档。",
            "utf8",
        )
        if Canvas.open(project).data["revision"] != head:
            raise ValueError("Project updated during archive, retry")
        root.rename(dest)
    return dest
