"""A complete bag behind a moving foreground rail. No private files required."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "engine"))
from illustration_craft import Canvas, gradient


def contact(inputs, softness, offset):
    """Shadow on leather from the rail, recorded as an editable derived plate."""
    from PIL import Image, ImageChops, ImageFilter

    rail = inputs["rail"].getchannel("A")
    alpha = Image.new("L", rail.size)
    alpha.paste(rail, (0, offset))
    alpha = ImageChops.multiply(
        alpha.filter(ImageFilter.GaussianBlur(softness)),
        inputs["leather"].getchannel("A"),
    )
    out = Image.new("RGBA", rail.size, "#582730")
    out.putalpha(alpha)
    return out


def study():
    d = Canvas(760, 480)
    bg = d.layer("海风", id="sky")
    bg.fill(
        "M0 0H760V480H0Z",
        gradient([30, 0, 0, 480], "#123f52", "#5ba6aa", "#ffe2ac", "#e79b6a"),
    )
    bg.light((572, 185), 226, "#fff0b1", 0.72)
    bg.fill("M500 180a72 72 0 1 0 144 0a72 72 0 1 0 -144 0", "#fff4c8")
    for x, y, s in [(591, 72, 1), (645, 91, 0.6), (92, 161, 0.84)]:
        bg.fill(
            "M-36 0Q-15 -4 0 8Q12 -5 34 -6Q10 0 1 14Q-12 3 -36 0",
            "#295566",
            x=x,
            y=y,
            scale=s,
        )
    for y, c in [(311, "#67979a"), (348, "#447282"), (377, "#255463")]:
        bg.fill(f"M0 {y}q140 -64 310 2t450 -25V480H0Z", c)
    for x in [80, 669]:
        bg.fill(f"M{x} 89h24v391h-24Z", "#254454")
        bg.fill(f"M{x + 20} 90h4v390h-4Z", "#e8ae70")
    bg.fill("M0 87H760V106H0Z", "#223c4b")
    bg.fill("M0 86H760V90H0Z", "#ffc980")
    strap = d.layer("肩带", id="strap")
    for color, width in [("#402331", 26), ("#a54834", 20), ("#df9550", 3)]:
        strap.stroke("M210 224L284 90Q315 2 395 66L520 216", color, width)
    # Order deliberately puts the rail behind the bag. Only the mask reveals it.
    rail = d.layer("横栏 · 可移动", id="rail")
    rail.fill(
        "M0 305H760V344H0Z",
        gradient([0, 305, 0, 344], "#ffdf9e", "#669391", "#2a515e", "#102d40"),
    )
    rail.fill("M0 306H760V309H0Z", "#ffe1aa")
    bag = d.group(
        "书包 · 保留完整轮廓",
        id="bag",
        masks=[dict(source="rail", dynamic=True, invert=True)],
    )
    body = d.layer("皮革", bag, id="leather")
    shape = "M204 188Q182 188 182 212L170 380Q171 418 202 419L508 428Q546 430 545 392L534 218Q533 191 512 191Z"
    body.fill(
        shape, gradient([0, 185, 0, 428], "#602b35", "#d57339", "#7c342e"), id="case"
    )
    body.stroke(shape, "#432638", 5)
    lid = "M178 206Q177 174 209 174L506 180Q540 180 540 213L543 264Q543 291 514 291L206 286Q173 286 174 257Z"
    body.fill(lid, gradient([185, 177, 491, 303], "#fdc35e", "#cf5735", "#ef9051"))
    body.stroke(lid, "#542534", 4)
    d.brush("edge", brush="dip_pen", pressure=[0.08, 0.87, 1, 0.56, 0.03])
    body.stroke("M181 239Q170 176 211 178L512 184", "#ffde87", 5, preset="edge")
    body.stitch(
        "M187 213L185 258Q185 276 211 276L510 282Q533 282 532 256", "#ffe2a0", 2, 9
    )
    fast = d.layer("黄铜搭扣", bag, id="brass")
    for x in (239, 450):
        tab = f"M{x} 225h30v142l-15 13-15 -13Z"
        fast.fill(tab, "#7f3830")
        fast.stroke(tab, "#482835", 3)
        fast.stroke(f"M{x - 4} 259h38v33h-38Z", "#ffcc75", 6)
        fast.stroke(f"M{x + 15} 270v26", "#ffe7ad", 4)
    fast.fill("M325 212H393V235H325Z", "#ffcc75")
    fast.fill("M336 222H381V225H336Z", "#a05436")
    d.custom_pass(
        "接触影 · 两个输入的快照",
        contact,
        ["rail", "leather"],
        dict(softness=5, offset=10),
        id="shadow",
        opacity=0.48,
        requires=["rail", "bag"],
        masks=[dict(source="rail", invert=True, dynamic=True), dict(source="bag")],
    )
    d.follow("shadow", "rail")
    return d


if __name__ == "__main__":
    root = Path(sys.argv[1])
    root.mkdir()
    doc = study()
    doc.save(root / "project", actor="AI", note="横栏遮挡")
    doc.export(root / "rail.png")
    doc.export(root / "cut.png", only="bag")
    doc.render(mask_for="bag").convert("L").save(root / "mask.png")
    doc.edit("rail", y=-64)
    doc.export(root / "move.png")
    doc.edit("rail", visible=False)
    doc.export(root / "open.png")
    doc.export(root / "whole.png", only="bag")
