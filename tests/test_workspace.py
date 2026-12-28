"""Exercise the public APIs on independent projects, including standard readers."""

import sys
from pathlib import Path
from zipfile import ZipFile
import pytest
from PIL import Image
from lxml import etree

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine"))
from illustration_craft import Canvas
from illustration_craft.archive import archive
from illustration_craft.exchange import read_bitmap
from illustration_craft.review import hits
from illustration_craft.__main__ import main


def sheet():
    d = Canvas(90, 64)
    p = d.layer("Paint", id="p")
    p.fill("M0 0H60V60H0Z", "#984021", id="ink")
    m = d.layer("Stencil", visible=False, id="m", x=15)
    m.fill("M0 0H20V60H0Z", "#ffffff")
    return d


def test_clip_inverse_toggle_and_linked_motion():
    d = sheet()
    d.edit("p", masks=[dict(source="m", invert=True, dynamic=True)])
    assert d.render().getpixel((19, 5))[3] == 255
    d.edit("m", visible=True)
    assert d.render(only="p").getpixel((19, 5))[3] == 0
    d.edit("m", x=33)
    assert d.render(only="p").getpixel((19, 5))[3] == 255
    d.edit("p", x=8, masks=[dict(source="m")])
    assert d.render(only="p").getbbox() == (33, 0, 53, 60)
    d.edit("p", masks=[dict(source="m", space="local")])
    assert d.render(only="p").getbbox() == (41, 0, 61, 60)
    assert d.render(only="p", bypass=True).getbbox() == (8, 0, 68, 60)


def test_combined_pixel_vector_mask_and_feather():
    d = sheet()
    d.layer("Bitmap", visible=False, id="b").pixels(Image.new("L", (18, 18), 128), x=24)
    d.edit(
        "p", masks=[dict(source="m"), dict(source="b", channel="luma", mode="subtract")]
    )
    assert d.render().getpixel((25, 5))[3] == 127
    assert d.render(mask_for="p").getpixel((25, 5))[0] == 127
    d.edit("p", masks=[dict(source="m", grow=3), dict(source="b", mode="union")])
    assert d.render().getbbox() == (12, 0, 42, 60)
    d.edit("p", masks=[dict(source="m", grow=-3, feather=1)])
    assert 0 < d.render().getpixel((18, 10))[3] < 255
    with pytest.raises(ValueError, match="cycle"):
        d.edit("m", masks=[dict(source="p")])


def test_follow_under_scaled_parent_and_visibility():
    d = sheet()
    d.group("holder", scale=2, id="g")
    d.edit("p", parent="g")
    d.edit("m", visible=True)
    d.follow("p", "m", (0.5, 0.25))
    d.edit("m", x=35, y=40)
    assert d.render(only="p").getbbox() == (10, 10, 90, 64)
    assert not hits(d, 5, 5)
    with pytest.raises(ValueError, match="cycle"):
        d.follow("m", "p")
    d.edit("m", visible=False)
    assert d.render().getbbox() is None


def test_order_amount_presets_and_mask_on_object(tmp_path):
    d = sheet()
    d.preset("one", type="grade", exposure=1)
    one = dict(preset="one", masks=[dict(source="m")], strength=0.5)
    before = d.render()
    d.edit("ink", effects=[one])
    im = d.render()
    assert im.getpixel((12, 3)) == before.getpixel((12, 3))
    assert 152 < im.getpixel((24, 3))[0] < 200
    d.edit("ink", effects=[dict(one, enabled=False)])
    assert d.render().tobytes() == before.tobytes()
    d.group("holder", id="g")
    d.edit("p", parent="g")
    a, b = dict(type="grade", exposure=-1), dict(type="balance", rgb=[0.2, 0, 0])
    d.edit("g", effects=[a, b])
    first = d.render()
    d.edit("g", effects=[b, a])
    assert d.render().tobytes() != first.tobytes()
    d.style("dusk", [a])
    d.save(tmp_path)
    check = Canvas.open(tmp_path)
    check.style("dusk")
    assert check.render().getpixel((3, 4))[0] < d.render().getpixel((3, 4))[0]


@pytest.mark.parametrize(
    "effect",
    [
        dict(type="curves", points=[[0, 0.2], [1, 1]]),
        dict(type="map", colors=["#123456", "#ffddaa"]),
        dict(type="hsl", hue=130),
        dict(type="blur", radius=3),
        dict(type="shadow", offset=[6, 2]),
        dict(type="glow"),
        dict(type="grain", seed=11),
        dict(type="grade", saturation=-1),
        dict(type="sharp", radius=1),
        dict(type="texture"),
    ],
)
def test_looks_do_not_bake(effect, tmp_path):
    d = sheet()
    d.layer("highlight").fill("M25 13H46V48H25Z", "#ddddef")
    d.data["effects"] = [effect]
    a = d.render()
    assert a.tobytes() != d.render(bypass=True).tobytes()
    d.save(tmp_path)
    assert Canvas.open(tmp_path).render().tobytes() == a.tobytes()


def test_sessions_restore_and_conflict(tmp_path):
    d = sheet().save(tmp_path)
    old = d.data["revision"]
    with Canvas.session(tmp_path, actor="user", note="move") as a:
        a.edit("p", x=5)
    assert a.data["author"] == "user"
    mid = a.data["revision"]
    with pytest.raises(ValueError):
        d.save(tmp_path)
    with pytest.raises(RuntimeError):
        with Canvas.session(tmp_path) as c:
            c.edit("p", x=7)
            raise RuntimeError
    with Canvas.session(tmp_path):
        pass
    assert Canvas.open(tmp_path).data["revision"] == mid
    with Canvas.session(tmp_path, revision=old, branch="other") as b:
        b.edit("p", x=15)
    assert b.data["previousHead"] == mid and b.data["parentRevision"] == old
    main(["recover", str(tmp_path), mid])
    assert Canvas.open(tmp_path).render().tobytes() == a.render().tobytes()
    assert Canvas.open(tmp_path, b.data["revision"]).find("p")["x"] == 15


def silhouette(images, color):
    out = Image.new("RGBA", images["p"].size, color)
    out.putalpha(images["p"].getchannel("A"))
    return out


def test_bake_recipe_masks_and_portable(tmp_path):
    d = sheet()
    d.group("test", id="top", x=4)
    d.group("inside", id="sub", parent="top", masks=[dict(source="m")])
    d.edit("p", parent="sub")
    d.custom_pass("colour", silhouette, ["p"], dict(color="#774433"), visible=False)
    d.save(tmp_path / "project")
    before = d.render()
    assert before.getbbox() == (15, 0, 35, 60)
    d.export(tmp_path / "nested.svg")
    assert (
        etree.parse(str(tmp_path / "nested.svg")).xpath("count(//*[@data-rasterized])")
        == 1
    )
    d.data["effects"] = [dict(type="grade", temperature=0.2)]
    d.save(tmp_path / "project")
    a = archive(tmp_path / "project", tmp_path / "out", psd=True)
    with ZipFile(a / "project.zip") as z:
        assert z.testzip() is None
    assert next(a.glob("*.py.txt")).read_text().startswith("def silhouette")
    assert next(a.glob("mask-*.png"))
    assert (
        etree.parse(str(a / "editable.svg")).xpath("count(//*[local-name()='path'])")
        >= 2
    )
    for suffix in ("psd", "ora"):
        imported = read_bitmap(a / f"layers.{suffix}", tmp_path / suffix)
        assert imported.render().getbbox() == before.getbbox()


def test_brush_and_assets(tmp_path):
    d = sheet()
    d.brush("line", brush="dip_pen", pressure=[0, 1, 0])
    l = d.layer("extra")
    l.stroke("M5 4L88 50", preset="line")
    for _ in range(2):
        l.pixels(Image.new("RGBA", (9, 12), "red"))
    d.save(tmp_path)
    assert len(list((tmp_path / "assets").iterdir())) == 1
    check = Canvas.open(tmp_path)
    assert check.objects[-3]["brush"] == "dip_pen"
    assert check.data["brushes"]["line"]["pressure"] == [0, 1, 0]


def test_replace_pixels_and_explicit_recompute(tmp_path):
    d = sheet()
    a = d.layer("two copies")
    for key in ("a", "b"):
        a.pixels(Image.new("RGBA", (4, 4), "white"), id=key)
    d.custom_pass("silhouette", silhouette, ["p"], {"color": "#ff2233"}, id="look")
    d.save(tmp_path)
    old = d.data["revision"]
    with Canvas.session(tmp_path, note="local change") as c:
        c.replace_pixels("a", Image.new("RGBA", (4, 4), "black"))
        c.refresh_pass("look", silhouette, color="#22ff33")
    now = Canvas.open(tmp_path)
    assert now.find("b")["src"] == d.find("a")["src"] != now.find("a")["src"]
    assert now.render().getpixel((18, 18)) == (34, 255, 51, 255)
    assert Canvas.open(tmp_path, old).render().getpixel((18, 18)) == (255, 34, 51, 255)


def test_untrusted_recipe_is_data_only_and_invalid_effect_rejected():
    d = sheet()
    d.find("p")["recipe"] = {"source": "raise AssertionError()"}
    assert d.render().getbbox()
    with pytest.raises(ValueError):
        d.edit("p", effects=[dict(type="arbitrary_code")])
    with pytest.raises(ValueError):
        d.edit("p", effects=[dict(type="grade", exposure=float("nan"))])


def test_studio_proof_cache_handles_canvas_changes(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]))
    from studio.server import Library

    d = sheet()
    d.objects.extend(dict(d.objects[0], id=f"extra{i}", visible=False) for i in range(2000))
    lib = Library(tmp_path)
    original = lib.preview(d, {})[1]
    d.preset("light", type="grade", exposure=1)
    d.data["effects"] = [dict(preset="light")]
    bright = lib.preview(d, {})[1]
    d.preset("light", type="grade", exposure=-1)
    dark = lib.preview(d, {})[1]
    d.data["masks"] = [dict(source="m")]
    clipped = lib.preview(d, {})[1]
    assert len({original, bright, dark, clipped}) == 4
    assert lib.preview(d, {})[1] == clipped
