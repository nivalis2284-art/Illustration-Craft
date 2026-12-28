"""Import aligned independent RGBA renders. Use --difference only for cumulative proofs."""

from pathlib import Path
import numpy as np
from PIL import Image
from illustration_craft import Canvas


def difference(prev, goal):
    if (
        prev.dtype != np.uint8
        or goal.dtype != np.uint8
        or prev.shape != goal.shape
        or prev.ndim != 3
        or prev.shape[2] != 3
    ):
        raise ValueError("Supply two registered RGB 8-bit plates")
    # Minimum coverage of a valid source-over colour in all channels, with
    # extra opacity on large changes. Work in strips to bound peak memory.
    out = np.zeros((*prev.shape[:2], 4), np.uint8)
    for y in range(0, len(prev), 160):
        tile = out[y : y + 160]
        b = prev[y : y + 160].astype(np.float32)
        d = goal[y : y + 160] - b
        minimum = np.max(
            d / np.where(d < 0, np.minimum(-b, -1), np.maximum(255 - b, 1)), axis=2
        )
        a = np.maximum(minimum, np.minimum(1, np.max(abs(d), axis=2) / 40))
        tile[:, :, 3] = np.ceil(a * 255).clip(0, 255).astype("uint8")
        tile[:, :, :3] = (
            np.rint(b + d * 255 / np.maximum(1, tile[:, :, 3:]))
            .clip(0, 255)
            .astype("uint8")
        )
        tile[tile[:, :, 3] == 0] = 0
    return Image.fromarray(out)


def collect_isolated(paths, destination):
    """Place independently rendered layers without estimating coverage from RGB."""
    sources = list(map(Path, paths))
    root = Path(destination)
    if root.exists():
        raise FileExistsError(root)
    if not sources:
        raise ValueError("Missing plates")
    # Validate first, so a mistaken input does not leave a partial project.
    boxes = []
    for i, path in enumerate(sources):
        with Image.open(path) as src:
            if not i:
                size = src.size
            if src.size != size:
                raise ValueError(f"Canvas size mismatch: {path}")
            if src.mode not in ("RGB", "RGBA") or (
                i and (src.mode != "RGBA" or src.getextrema()[3][0] == 255)
            ):
                raise ValueError(
                    f"Expected an isolated RGBA layer with transparency: {path}"
                )
            box = src.getchannel("A").getbbox() if src.mode == "RGBA" else (0, 0, *size)
            if not box:
                raise ValueError(f"Empty layer: {path}")
            boxes.append(box)
    doc = Canvas(*size)
    doc.root = root
    doc.data["source"] = "isolated-native-passes"
    (root / "assets").mkdir(parents=True)
    for i, (path, box) in enumerate(zip(sources, boxes)):
        name = f"assets/pass-{i:04d}.png"
        with Image.open(path) as src:
            src.crop(box).convert("RGBA").save(root / name)
        doc.layer(path.stem).image(name, x=box[0], y=box[1])
    doc.save(root)
    return doc


def collect(paths, destination):
    """Use an opaque base followed by measured cumulative 8-bit RGB renders, in paint order."""
    root = Path(destination)
    if root.exists():
        raise FileExistsError(root)
    if not paths:
        raise ValueError("Missing base plate")
    prev = None
    for i, p in enumerate(map(Path, paths)):
        with Image.open(p) as src:
            if src.mode != "RGB" and not (
                src.mode == "RGBA" and src.getextrema()[3] == (255, 255)
            ):
                raise ValueError("Expected an opaque RGB plate")
            goal = np.array(src.convert("RGB"))
        if prev is None:
            doc = Canvas(goal.shape[1], goal.shape[0])
            doc.root = root
            (root / "assets").mkdir(parents=True)
            doc.data.update(
                source="reconstructed",
                warnings=[
                    "仅限按原顺序合成对照。色差无法恢复真实透明度，独显或换底可能出现缺口。"
                ],
            )
            im = Image.fromarray(goal).convert("RGBA")
        else:
            im = difference(prev, goal)
        box = im.getbbox()
        if box:
            name = f"assets/pass-{i:04d}.png"
            im.crop(box).save(root / name)
            doc.layer(p.stem).image(name, x=box[0], y=box[1])
        prev = goal
    doc.save(root)
    return doc


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("destination", type=Path)
    ap.add_argument("plates", nargs="+", type=Path)
    ap.add_argument(
        "--difference",
        action="store_true",
        help="Approximate cumulative RGB proof only. Unsuitable for independent layers.",
    )
    args = ap.parse_args()
    (collect if args.difference else collect_isolated)(args.plates, args.destination)
