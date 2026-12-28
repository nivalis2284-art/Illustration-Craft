"""Regression checks for static artwork, exchange and the local Studio library."""

import json
import sys
from pathlib import Path
from zipfile import ZipFile

from PIL import Image
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "extensions"), str(ROOT / "engine")]
from illustration_craft import Canvas, PENS
from illustration_craft.__main__ import main
from illustration_craft.brush import ribbons
from studio.server import Library, pack_import, changed
from appearance_layers import collect


def source():
    c = Canvas(122, 86)
    g = c.group("角色", x=10, y=5, opacity=0.5, id="group")
    a = c.layer("色块", g, id="paint")
    a.fill("M0 0H83V68H0Z", "#724abc")
    a.fill("M0 0H43V68H0Z", "#724abc")
    return c


def test_local_mask_crop_and_group():
    c = source()
    matte = c.layer("蒙版", visible=False)
    matte.fill("M11 8H50V59H11Z", "#ffffff")
    c.edit("paint", mask=matte.id)
    im = c.render()
    assert im.getpixel((17, 21))[3] == 0
    assert im.getpixel((26, 20))[3] == 128
    assert im.getpixel((55, 20))[3] == 128
    assert im.getpixel((70, 20))[3] == 0
    c.edit("group", visible=False)
    assert c.render().getbbox() is None
    assert c.render(only="paint").getbbox() == (21, 13, 60, 64)


def test_eraser_preserves_lower_layer():
    c = Canvas(80, 60)
    c.layer("底").fill("M0 0H80V60H0Z", "#ff0000")
    p = c.layer("上")
    p.fill("M0 0H80V60H0Z", "#ffffff")
    p.erase("M20 20H60", 9, cap="square")
    assert c.render().getpixel((17, 20)) == (255, 0, 0, 255)
    assert c.render(only=p.id).getpixel((40, 20))[3] == 0


def test_blur_and_adjustment():
    c = source()
    l = c.layer("光")
    l.light((54, 38), 60)
    l.stroke("M8 43Q38 47 104 23", "#ff3482", 14, "soft_brush")
    c.edit(
        l.id, colorMatrix=[1, 0, 0, 0, 0, 0, 0.5, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 1, 0]
    )
    expected = c.render().crop((37, 20, 82, 55))
    got = c.render(region=(37, 20, 45, 35))
    assert np.max(np.abs(np.array(expected, int) - np.array(got, int))) <= 1
    with pytest.raises(ValueError):
        c.edit(l.id, colorMatrix=[1])


@pytest.mark.parametrize("pen", list(PENS))
def test_nibs_are_reproducible(pen):
    c = Canvas(270, 92)
    o = c.layer("ink").stroke(
        "M15 50C75 -8 124 116 242 33",
        "#113345",
        15,
        pen,
        seed=922,
        pressure=[[0, 0], [0.3, 1], [0.6, 0.7], [1, 0]],
        tilt=0.22,
    )
    before = c.render()
    assert before.getbbox() and before.tobytes() == c.render().tobytes()
    full = next(ribbons(o))[0]
    part = next(ribbons(o, 0.44))[0]
    np.testing.assert_allclose(full[:18], part[:18], atol=0.001)


def test_project_copy_history_and_annotations(tmp_path):
    c = source().save(tmp_path / "a")
    lib = Library(tmp_path)
    key = lib.list()[0]["id"]
    meta = lib.state(key)
    orig = c.data["revision"]
    state = json.loads(json.dumps(meta))
    state["annotations"] = [
        dict(region=[0, 2, 11, 13], text="形状不变", layer="paint", protect=True)
    ]
    state["layers"][0]["visible"] = False
    args = dict(id=key, rev=orig, head=orig, state=state)
    assert lib.command("pick", dict(args, x=30, y=30)) == []
    assert lib.command("pick", dict(id=key, x=30, y=30)) == ["paint"]
    after = lib.command("save", args)
    assert after["revision"] != orig and len(after["versions"]) == 2
    assert lib.doc(key, orig).render().getbbox()
    assert not lib.doc(key).render().getbbox()
    with pytest.raises(ValueError):
        lib.command("save", args)
    results = lib.command(
        "export", dict(id=key, jobs=[dict(format="zip"), dict(format="json")])
    )
    new = lib.import_file(results[0]["path"], "copy.zip")
    lib.list()
    assert lib.state(new)["annotations"] == state["annotations"]
    assert (
        json.loads(Path(results[1]["path"]).read_text("utf8"))["annotations"]
        == state["annotations"]
    )


def test_bad_tree_and_pack(tmp_path):
    c = source()
    with pytest.raises(ValueError):
        c.edit("group", mask="group")
    with pytest.raises(ValueError):
        changed(c, dict(layers=[]))
    with ZipFile(tmp_path / "bad.zip", "w") as z:
        z.writestr("assets/../../escape.png", b"bad")
    with pytest.raises(ValueError):
        pack_import(tmp_path / "bad.zip", tmp_path / "in")
    assert not (tmp_path / "escape.png").exists()


def test_transform_revisions_and_raster_import(tmp_path):
    p = tmp_path / "test"
    doc = source().save(p)
    main(
        [
            "export",
            str(p),
            str(tmp_path / "result.png"),
            "--region",
            "12",
            "8",
            "40",
            "25",
            "--ss",
            "2",
            "--only",
            "paint",
        ]
    )
    with Image.open(tmp_path / "result.png") as im:
        assert im.size == (40, 25) and im.getpixel((5, 5))[3] == 255
    main(["import", str(tmp_path / "result.png"), str(tmp_path / "copy")])
    assert Canvas.open(tmp_path / "copy").render().size == (40, 25)
    for fmt in ["webp", "jpg", "png"]:
        dest = tmp_path / ("test." + fmt)
        doc.export(dest, scale=0.555, supersample=3)
        with Image.open(dest) as im:
            assert im.size == (68, 48)


def test_reconstruction(tmp_path):
    rng = np.random.default_rng(1)
    images = [rng.integers(0, 256, (128, 96, 3), dtype="uint8") for _ in range(2)]
    paths = [tmp_path / f"plate{i}.png" for i in range(2)]
    for arr, p in zip(images, paths):
        Image.fromarray(arr).save(p)
    doc = collect(paths, tmp_path / "converted")
    assert np.abs(np.asarray(doc.render(), int)[:, :, :3] - images[1]).max() <= 1
    doc.layers[-1]["visible"] = False
    assert np.array_equal(np.asarray(doc.render())[:, :, :3], images[0])


def test_svg_named_layers_survive_round_trip(tmp_path):
    from illustration_craft.svg_input import read_svg

    c = Canvas(300, 200)
    g = c.group("山水")
    clouds = c.layer("薄云", g, opacity=0.4, blend="screen")
    for i in range(23):
        clouds.stroke(
            f"M10 {i * 7}q20 30 80 4",
            "#ffeedd",
            6,
            "dip_pen",
            opacity=0.6,
            pressure=[0, 0.95, 0.1],
        )
    c.layer("留白", g, visible=False)
    c.export(tmp_path / "a.svg")
    again = read_svg(tmp_path / "a.svg", tmp_path)
    assert [l["name"] for l in again.layers] == ["山水", "薄云", "留白"]
    assert again.layers[1]["blend"] == "screen" and not again.layers[2]["visible"]
    assert len(again.objects) == 23
    np.testing.assert_array_equal(again.render(), c.render())


def test_isolated_layers_preserve_hidden_same_colour_pixels(tmp_path):
    from appearance_layers import collect_isolated

    base, shoe, paper = [tmp_path / (s + ".png") for s in ("base", "shoe", "paper")]
    Image.new("RGB", (50, 42), "#aa5533").save(base)
    mid = Image.new("RGBA", (50, 42))
    mid.paste("#aa5533", (12, 10, 32, 30))
    mid.putpixel((11, 21), (170, 85, 51, 119))
    mid.save(shoe)
    top = Image.new("RGBA", mid.size)
    top.paste("white", (0, 16, 50, 24))
    top.save(paper)
    out = tmp_path / "isolated"
    with pytest.raises(ValueError, match="isolated RGBA"):
        collect_isolated([base, base], out)
    collect_isolated([base, shoe, paper], out)
    doc = Canvas.open(out)
    assert doc.render().getpixel((20, 20)) == (255, 255, 255, 255)
    assert (
        doc.render(only=doc.layers[1]["id"]).getchannel("A").tobytes()
        == mid.getchannel("A").tobytes()
    )


def test_linked_occlusion_is_portable(tmp_path):
    from illustration_craft.export import exchange_groups
    from illustration_craft.exchange import read_bitmap

    doc = Canvas(50, 42)
    world = doc.group("背景", id="world")
    doc.layer("栏杆", world, id="rail").fill("M0 18H50V23H0Z", "#aa5533")
    figure = doc.group("角色", id="figure")
    doc.layer("书包", figure, id="bag").fill("M10 9H30V33H10Z", "#557799")
    doc.layer("横梁遮挡", id="cap", requires=["rail", "bag"]).fill(
        "M10 18H30V23H10Z", "#aa5533"
    )
    doc.layer("纸", id="paper").fill("M16 0H22V42H16Z", "#ffffff")
    assert doc.render(only="figure").getpixel((19, 20)) == (85, 119, 153, 255)
    assert doc.render().getpixel((14, 20)) == (170, 85, 51, 255)
    doc.edit("world", visible=False)
    assert doc.render().getpixel((14, 20)) == (85, 119, 153, 255)
    doc.edit("world", visible=True)
    copy = exchange_groups(doc)
    assert doc.find("cap")["parent"] is None
    assert copy.find("cap")["parent"] == copy.find("figure")["parent"]
    assert copy.render().tobytes() == doc.render().tobytes()
    # Move the rail sample into a contrasting background in the exchange test.
    doc.edit("rail", x=26)
    for fmt in ("psd", "ora"):
        file = tmp_path / ("portable." + fmt)
        doc.export(file)
        loaded = read_bitmap(file, tmp_path / fmt)
        outer = next(row for row in loaded.layers if row["name"] == "角色")
        assert loaded.render().getpixel((14, 20)) == (170, 85, 51, 255)
        loaded.edit(outer["id"], visible=False)
        assert loaded.render().getpixel((14, 20))[3] == 0

        doc.edit("figure", visible=False)
        hidden = tmp_path / ("hidden." + fmt)
        doc.export(hidden)
        roundtrip = read_bitmap(hidden, tmp_path / ("hidden-" + fmt))
        parent = next(row for row in roundtrip.layers if row["name"] == "角色")
        assert roundtrip.render().getpixel((14, 20))[3] == 0
        roundtrip.edit(parent["id"], visible=True)
        assert roundtrip.render().getpixel((14, 20)) == (170, 85, 51, 255)
        doc.edit("figure", visible=True)
