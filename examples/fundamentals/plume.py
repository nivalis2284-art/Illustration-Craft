"""A layered feather study and calibration card. Uses no external artwork or fonts."""

import argparse
import random
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "engine"))
from illustration_craft import Canvas, gradient


def legend(layer, text, pos, size=18, color="#365660"):
    font = ImageFont.load_default(size=size)
    tile = Image.new("RGBA", (int(font.getlength(text)) + 8, size * 2))
    ImageDraw.Draw(tile).text((2, 2), text, fill=color, font=font)
    layer.pixels(tile, x=pos[0], y=pos[1])


def study():
    doc = Canvas(1120, 800)
    paper = doc.layer("纸色", id="paper")
    paper.fill("M0 0H1120V800H0Z", gradient([240, 0, 730, 800], "#fcf8ef", "#eee9db"))
    type_layer = doc.layer("印记 · 像素", id="labels")
    legend(type_layer, "ILLUSTRATION    /    CRAFT", (44, 32), 17)
    legend(type_layer, "01     PRESSURE    +    GRAIN", (835, 32), 17)
    legend(type_layer, "Plume", (42, 75), 54, "#1a4447")
    legend(type_layer, "STUDY    /    TEAL   &   OCHRE", (45, 151), 13, "#986640")
    paper.stroke("M45 391H1075", "#998265", 1, opacity=0.6)
    feather = doc.group("羽翎", id="plume")
    shade = doc.layer("投影", feather, blur=13, x=7, y=14, opacity=0.25)
    base = doc.layer("羽片", feather)
    upper = "M224 308 C279 302 275 242 372 226 Q452 207 521 172 L482 176 Q583 123 730 107 L656 103 Q827 61 1020 100 Q637 278 224 308Z"
    lower = "M224 308 Q637 278 1020 100 C953 157 901 167 823 190 L884 181 Q832 215 694 239 L735 239 Q604 285 469 291 Q420 311 367 307 L380 314 Q299 311 224 308Z"
    # Individual vanes meet at the curved shaft. Comb marks run away from it.
    for i, shape in enumerate((upper, lower)):
        shade.fill(shape, "#493923")
        base.fill(
            shape,
            gradient(
                [234, 305, 993, 81],
                *(
                    ["#be7542", "#0e454f", "#177e83", "#76bfae", "#154250"]
                    if not i
                    else ["#eab668", "#3c7775", "#185760", "#153945", "#261f36"]
                ),
            ),
            id=f"vane{i}",
        )
    comb = doc.layer("交叠的羽枝", feather, id="barbs")
    rng = random.Random(5)
    for i in range(146):
        t = (i + rng.random()) / 146
        x = 224 + 826 * t - 30 * t * t
        y = 308 - 60 * t - 148 * t * t
        length = 80 + 65 * rng.random()
        for side in (-1, 1):
            dx = length * (0.66 if side == -1 else 0.86)
            dy = length * (-0.96 if side == -1 else 0.46)
            color = rng.choice(["#fff0ae", "#081f33", "#8be0ca", "#003b4a"])
            comb.stroke(
                f"M{x} {y} q{dx * 0.62} {dy * 0.25} {dx} {dy}",
                color,
                rng.uniform(1, 6),
                "fine_ink",
                seed=i,
                opacity=rng.uniform(0.14, 0.6),
                pressure=[0.02, 1, 0.4, 0.02],
                clip="vane0" if side == -1 else "vane1",
            )
    spine = doc.layer("羽轴与绒毛", feather, id="shaft")
    for i in range(32):
        x = rng.randrange(178, 312)
        y = 308 - 0.08 * (x - 224)
        dy = rng.uniform(-62, 56)
        spine.stroke(
            f"M{x} {y} c52 2 48 {dy} {rng.randrange(80, 157)} {dy * 0.86}",
            rng.choice(["#b27f46", "#ecbc81", "#557d75"]),
            rng.uniform(1, 5),
            "dip_pen",
            seed=i,
            pressure=[0.16, 1, 0.26, 0.02],
            opacity=0.75,
        )
    d = "M89 315 Q614 302 1018 101"
    spine.stroke(
        d, "#5c432f", 8, "fine_ink", pressure=[1, 0.67, 0.23, 0.06], id="quill"
    )
    spine.stroke(d, "#ffd58a", 6, "fine_ink", y=-1, pressure=[1, 0.7, 0.36, 0.02])
    spine.stroke("M89 313Q278 308 460 274", "#fff4cf", 2.6, pressure=[0.8, 1, 0.02])
    strokes = doc.group("同一笔路试色", id="pairs")
    pairs = [
        ("fine_ink", 4),
        ("dip_pen", 9),
        ("graphite", 17),
        ("brush_ink", 19),
        ("paint_brush", 32),
        ("dry_brush", 33),
        ("soft_brush", 33),
        ("watercolor", 36),
    ]
    for i, (name, width) in enumerate(pairs):
        x = 47 + 528 * (i % 2)
        y = 439 + 92 * (i // 2)
        legend(type_layer, name.replace("_", " "), (x, y - 12), 17)
        color = ("#22555c", "#a85a36")[i % 2]
        layer = doc.layer(name, strokes, id=name)
        layer.stroke(
            f"M{x + 129} {y + 9} c114 -94 199 78 353 -17",
            color,
            width,
            name,
            pressure=[0.03, 0.62, 1, 0.94, 0.55, 0.03],
            seed=42,
        )
    return doc


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    folder = parser.parse_args().folder
    doc = study()
    doc.save(folder, note="八支笔与羽枝的混合试画")
    doc.export(folder / "plume.png", supersample=2)
