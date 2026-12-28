"""A small, fully editable pen and light study. No fonts, external assets or Nibelle."""

from illustration_craft import Canvas, gradient
from pathlib import Path
from random import Random


def circle(x, y, r):
    return f"M{x - r} {y}a{r} {r} 0 1 0 {2 * r} 0a{r} {r} 0 1 0 {-2 * r} 0Z"


def study():
    rng = Random(7203)
    c = Canvas(1600, 1000)
    world = c.group("雾海", id="world")
    sky = c.layer("天光", world, id="sky")
    sky.fill(
        "M0 0H1600V1000H0Z",
        gradient([0, 0, 0, 625], "#164158", "#427b89", "#e5c3a0", "#ffc898"),
    )
    sky.light((992, 445), 530, "#fff1b2", 0.68)
    for i in range(49):
        x = rng.uniform(0, 1600)
        y = rng.uniform(0, 295)
        sky.fill(
            circle(x, y, rng.uniform(0.4, 2.2)),
            "#ffefd1",
            opacity=rng.uniform(0.21, 0.7),
        )
    sun = c.layer("日轮", world, id="sun")
    disc = sun.fill(
        circle(986, 391, 147), gradient([986, 244, 986, 540], "#fff8ca", "#ffb765")
    )
    for i in range(8):
        y = 370 + i * 19
        sun.stroke(
            f"M800 {y}q120 -8 377 0",
            "#fff8ce",
            9 + i,
            brush="dry_brush",
            clip=disc["id"],
            opacity=0.47,
            seed=i,
        )
    for i in range(10):
        x = rng.uniform(-120, 1340)
        y = rng.uniform(232, 450)
        sky.stroke(
            f"M{x} {y} q122 -23 511 -41",
            "#ffffce",
            rng.uniform(5, 28),
            brush="paint_brush",
            taper=[0.36, 0.6],
            opacity=0.18,
            seed=i,
        )
    ridges = c.layer("层峦", world, id="ridge")
    for d, col in [
        (
            "M-10 348Q122 314 294 402T641 395T941 453Q1240 541 1420 381L1610 305V665H-10Z",
            "#b8a393",
        ),
        (
            "M-10 222C172 245 213 430 557 440S721 545 1104 498Q1321 369 1610 398V650H-10Z",
            "#6d898b",
        ),
        (
            "M-10 379C312 382 332 488 711 539Q990 597 1220 479T1610 287V655H-10Z",
            "#41717c",
        ),
        (
            "M-10 490Q210 422 450 532T949 578Q1130 538 1360 482T1610 446V660H-10Z",
            "#244e60",
        ),
    ]:
        ridges.fill(d, gradient([0, 358, 0, 628], col, "#ecc395"))
        ridges.stroke(d.split("V")[0], col, 11, "dry_brush", opacity=0.29, seed=14)
    sea = c.layer("水面", world, id="sea")
    sea.fill(
        "M0 621H1600V1000H0Z",
        gradient([0, 620, 0, 1000], "#f3c196", "#658589", "#246075", "#15374d"),
    )
    sea.light((974, 631), 422, "#ffba76", 0.52, clip=sea.doc.objects[-1]["id"])
    flecks = c.layer("落照与波痕", world, id="shine", blend="screen")
    for i in range(204):
        y = 625 + 347 * rng.random() ** 1.9
        span = y - 610
        x = rng.gauss(980, 47 + 0.42 * span) if i % 3 else rng.uniform(0, 1590)
        w = rng.uniform(6, 40 + span * 0.3)
        flecks.stroke(
            f"M{x - w} {y}q{w} -3 {w * 2} 0",
            "#ffdb92",
            rng.uniform(0.5, 1.6 + span / 48),
            pressure=[0, 0.57, 1, 0.84, 0],
            opacity=rng.uniform(0.14, 0.74),
        )
    shore = c.layer("岸影", id="shore")
    shore.fill("M0 499Q164 549 262 583T632 678Q496 688 0 716Z", "#25495a")
    shore.fill("M1600 433Q1460 551 1330 582L1140 638L1600 663Z", "#294e5c")
    # Short tree silhouettes break the far-bank edge without tracing it with a band.
    forest = Random(2407)
    for side in (0, 1):
        for i in range(65):
            x = forest.uniform(0, 355)
            if side:
                xx = 1600 - x
                y = 436 + 0.829 * x - 0.00098 * x * x
                color = "#294e5c"
            else:
                xx = x
                y = 500 + 0.315 * x
                color = "#25495a"
            h = forest.uniform(7, 66) * (1 - x / 395)
            a = forest.uniform(0.09, 0.24) * h
            shore.fill(
                f"M{xx} {y - h}l{a} {h * 0.63}h{-a * 0.3}l{a} {h * 0.65}h{-3.4 * a}l{a} {-h * 0.65}h{-a * 0.3}Z",
                color,
            )
    fg = c.group("近景", id="close")
    boat = c.layer("舟身", fg, id="boat")
    boat.fill("M687 752Q827 775 994 739L945 775Q846 789 731 775Z", "#152f3e")
    boat.stroke(
        "M693 752Q827 773 992 739",
        "#ffc789",
        3.8,
        "dip_pen",
        pressure=[0.1, 0.9, 0.7, 1, 0.1],
    )
    boat.stroke("M827 479L832 757", "#233949", 6.5, pressure=[0.41, 0.81, 1])
    boat.stroke("M834 545L965 730", "#583d39", 1.8)
    boat.stroke("M829 493L713 744", "#583d39", 1.8)
    sail = c.layer("风帆", fg, id="sail")
    shape = "M818 494Q738 607 728 730Q786 704 821 722Q803 608 818 494Z"
    main = sail.fill(
        shape, gradient([745, 541, 832, 600], "#ffcc81", "#eb884e", "#ae4431")
    )
    sail.fill(
        "M818 494Q794 596 781 716L829 741Z", "#852c29", clip=main["id"], opacity=0.41
    )
    sail.fill(
        "M844 554Q921 636 940 721Q899 694 839 711Q855 638 844 554Z",
        gradient([837, 665, 940, 650], "#be6c44", "#ffe7ac", "#f6b579"),
    )
    sail.stitch("M815 507Q744 611 734 723", "#ffe7b8", 1.65, 7, 0.68)
    sail.stroke(
        "M828 482Q802 468 754 487T699 481",
        "#cc5439",
        16,
        "brush_ink",
        pressure=[0.63, 1, 0.52, 0.48, 0],
    )
    mat = c.layer("帆布轮廓", fg, visible=False, id="matte")
    mat.fill(shape, "#ffffff")
    glow = c.layer("帆面透光", fg, blend="screen", mask=mat.id, id="glow")
    glow.light((773, 601), 123, "#ffc451", 0.68)
    wake = c.layer("倒影与微波", fg, id="wake")
    for i in range(23):
        x = rng.uniform(737, 924)
        y = 784 + i**1.48
        wake.stroke(
            f"M{x - 45} {y}q47 2 91 0",
            "#fe905c" if i > 8 else "#14283b",
            rng.uniform(2, 10),
            "dry_brush",
            taper=[0.32, 0.55],
            opacity=0.73,
            seed=i,
        )
    reeds = c.layer("风中芦苇", fg, id="grass")
    for side in (-1, 1):
        for i in range(26):
            x = (1520 if side == 1 else 20) + rng.uniform(-190, 175)
            h = rng.uniform(55, 390)
            dx = rng.uniform(-90, 224)
            shade = rng.choice(["#112d40", "#134256", "#143648", "#183144"])
            reeds.stroke(
                f"M{x} 1021 q{-dx * 0.21} {-h * 0.68} {-dx} {-h}",
                shade,
                rng.uniform(3, 17),
                "fine_ink",
                pressure=[1, 0.88, 0.41, 0],
            )
            if i % 4 == 0:
                reeds.stroke(
                    f"M{x - dx} {1021 - h}q{-dx * 0.23 - 32} {-h * 0.17} {-dx * 0.32 - 56} {-h * 0.16}",
                    shade,
                    22,
                    "dry_brush",
                    pressure=[0.12, 1, 0.85, 0],
                    seed=i,
                )
    birds = c.layer("掠影", id="birds")
    for x, y, s in [
        (510, 234, 1),
        (579, 282, 0.52),
        (667, 245, 0.39),
        (592, 182, 0.31),
        (407, 276, 0.68),
    ]:
        birds.stroke(
            "M-56 -12Q-16 -14 0 13Q13 -16 51 -25",
            "#162e40",
            9,
            "dip_pen",
            x=x,
            y=y,
            scale=s,
            pressure=[0, 0.55, 0.52, 0.7, 1.23, 0.61, 0.47, 0.32, 0],
        )
    c.data["presets"] = [
        dict(
            name=name,
            states={
                l["id"]: [l["visible"] and l["id"] not in off, l["opacity"]]
                for l in c.layers
            },
        )
        for name, off in [
            ("风过湖面", []),
            ("远景", ["close", "birds"]),
            ("帆与倒影", ["world", "shore", "grass", "birds"]),
            ("去除反光", ["glow", "shine"]),
        ]
    ]
    c.data["bookmarks"] = [
        ["帆布缝线", 693, 450, 305, 366],
        ["干笔倒影", 627, 757, 471, 174],
        ["飞鸟笔压", 338, 131, 411, 213],
    ]
    return c


if __name__ == "__main__":
    import sys

    dest = Path(sys.argv[1])
    if dest.exists():
        raise FileExistsError(dest)
    c = study()
    c.save(dest)
    c.export(dest / "preview.png", scale=0.64, supersample=2)
