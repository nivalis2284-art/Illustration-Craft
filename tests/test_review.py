import json
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine"))
from illustration_craft import PENS, Canvas
from illustration_craft.__main__ import main
from illustration_craft.review import difference, hits, read


def run(cap, *args):
    assert main(list(map(str, args))) == 0
    return json.loads(cap.readouterr().out)


def test_tile_checkpoint_and_move(tmp_path):
    d = Canvas(40, 32)
    ink = d.layer("混合")
    ink.fill("M0 0H40V32H0Z", "#110000")
    tile = Image.new("RGBA", (10, 10), "#224466")
    ink.pixels(tile, x=5, y=6, id="spot")
    tile.putpixel((0, 0), (0, 0, 0, 0))
    assert d.render().getpixel((5, 6)) == (34, 68, 102, 255)
    d.export(tmp_path / "a.svg")
    assert "data:image/png" in (tmp_path / "a.svg").read_text()
    original = tmp_path / "a"
    d.save(original, note="底稿")
    first = d.data["revision"]
    d.patch("spot", Image.new("RGBA", (3, 4)), 2, 3, replace=True)
    d.save(original, note="擦除")
    assert d.data["parentRevision"] == first
    assert len(list((original / "assets").glob("*"))) == 2
    old = Canvas.open(original, first)
    assert difference(old.render(), d.render())[1]["bounds"] == [7, 9, 3, 4]
    d.save(tmp_path / "b")
    moved = Canvas.open(tmp_path / "b")
    assert not moved.data["parentRevision"]
    moved.restore("spot")
    assert moved.render().tobytes() == old.render().tobytes()


def test_unsaved_tile_history(tmp_path):
    d = Canvas(8, 8)
    d.layer("A").pixels(Image.new("RGBA", (6, 6), "white"), id="p")
    d.patch("p", Image.new("RGBA", (4, 4), (255, 0, 0, 128)))
    assert d.render().getpixel((1, 1)) == (255, 127, 127, 255)
    with pytest.raises(ValueError):
        d.patch("p", Image.new("RGBA", (2, 2)), 5, 5)
    d.save(tmp_path)
    loaded = Canvas.open(tmp_path)
    loaded.restore("p")
    assert loaded.render().getpixel((2, 2)) == (255, 255, 255, 255)


def test_missing_external_image_can_retry_without_rebuilding(tmp_path):
    d = Canvas(4, 4)
    d.root = tmp_path
    group = d.layer("素材")
    item = group.image("first.png")
    group.image("second.png")
    Image.new("RGB", (2, 2), "yellow").save(tmp_path / "first.png")
    with pytest.raises(FileNotFoundError):
        d.save(tmp_path / "out")
    assert item["src"] == "first.png"
    assert not (tmp_path / "out" / "project.json").exists()
    Image.new("RGB", (1, 1), "white").save(tmp_path / "second.png")
    d.save(tmp_path / "out")
    assert item["src"].startswith("assets/")
    assert Canvas.open(tmp_path / "out").render().getpixel((1, 1)) == (255, 255, 0, 255)


def test_missing_geometry_caught_before_export(tmp_path):
    d = Canvas(4, 4)
    d.layer("shape").fill("M1 1H2V3Z", "#222222")
    d.save(tmp_path)
    (tmp_path / "scene" / d.data["revision"] / "paths.svg").write_text("<svg/>")
    with pytest.raises(ValueError, match="geometry"):
        Canvas.open(tmp_path)


def test_review_commands(tmp_path, capsys):
    d = Canvas(80, 60)
    group = d.group("组", x=30, y=5, id="g")
    l = d.layer("近", group, id="l")
    l.stroke("M0 8H30", "#550000", 3, id="stroke")
    l.pixels(Image.new("RGBA", (6, 6), "#abcdff"), x=7, y=6, id="dot")
    d.save(tmp_path)
    rev = d.data["revision"]
    assert run(capsys, "inspect", tmp_path)["layers"][1]["objects"] == 2
    assert run(capsys, "inspect", tmp_path, "--id", "stroke")["width"] == 3
    assert [
        o["id"] for o in run(capsys, "inspect", tmp_path, "--at", 38, 13)["candidates"]
    ] == ["stroke", "dot"]
    assert hits(d, 8, 8) == []
    assert run(capsys, "sample", tmp_path, 38, 13, 0, 0)[0]["rgb"] == "#abcdff"
    run(capsys, "edit", tmp_path, "dot", '{"visible": false}', "--expect", rev)
    with pytest.raises(SystemExit):
        main(["edit", str(tmp_path), "dot", '{"visible":true}', "--expect", rev])
    assert run(capsys, "log", tmp_path)[0]["parent"] == rev
    data = run(
        capsys,
        "diff",
        tmp_path,
        tmp_path,
        "--revision",
        rev,
        "--region",
        30,
        5,
        40,
        30,
        "--map",
        tmp_path / "d.png",
    )
    assert data["bounds"] == [37, 11, 6, 6] and data["changed"] == 36
    assert run(
        capsys,
        "proof",
        tmp_path,
        tmp_path / "a.png",
        "--only",
        "l",
        "--region",
        31,
        8,
        20,
        14,
        "--grid",
        10,
        "--background",
        "checker",
    )["origin"] == [31, 8]
    assert run(capsys, "proof", tmp_path / "a.png", tmp_path / "b.png", "--size", 10)[
        "outputSize"
    ] == [10, 7]
    with pytest.raises(SystemExit):
        main(["sample", str(tmp_path), "-1", "0"])


def test_diff_transparency_and_grid():
    a = Image.new("RGBA", (3, 3), (250, 0, 0, 0))
    b = Image.new("RGBA", (3, 3))
    assert not difference(a, b)[1]["changed"]
    b.putpixel((2, 1), (0, 0, 0, 10))
    assert difference(a, b, (10, 15))[1]["bounds"] == [12, 16, 1, 1]
    assert difference(a, b, tolerance=10)[1]["changed"] == 0
    with pytest.raises(ValueError):
        difference(a, b.resize((4, 4)))


def test_restore_rechecks_parent_and_preserves_failed_edit():
    d = Canvas(100, 100)
    outer = d.group("outer")
    inner = d.group("inner", outer)
    d.edit(inner.id, parent=None)
    d.edit(outer.id, parent=inner.id)
    with pytest.raises(ValueError, match="cycle"):
        d.restore(inner.id)
    assert d.find(inner.id)["parent"] is None
    d.restore(outer.id)
    d.restore(inner.id)
    assert d.find(inner.id)["parent"] == outer.id
    d.edit(inner.id, locked=True)
    d.restore(inner.id)
    assert "locked" not in d.find(inner.id)


def test_hit_transformed_masked_hidden_marks_and_erase():
    d = Canvas(180, 140)
    layer = d.layer("hidden", visible=False, x=130, y=55, angle=90)
    a = layer.fill("M0 0H20V20H0Z", "#ffffff", id="base")
    layer.stroke("M-16 10H90", "#ccbb44", 6, clip=a["id"], id="ink")
    layer.erase("M0 10H20", 2, id="cut")
    assert hits(d, 120, 65) == []
    assert [p["id"] for p in hits(d, 120, 65, only=layer.id)] == ["base", "ink", "cut"]
    assert hits(d, 120, 90, only=layer.id) == []


@pytest.mark.parametrize("pen", PENS)
def test_brush_silhouette_and_roundtrip(tmp_path, pen):
    d = Canvas(250, 110)
    d.layer("试笔").stroke(
        "M12 53H237", "#245276", 23, pen, pressure=[0.04, 1, 0.04], seed=11
    )
    im = d.render()
    alpha = np.asarray(im)[:, :, 3].astype(float)
    assert alpha[:, 105:140].mean() > alpha[:, 15:42].mean() * 1.5 > 0
    d.save(tmp_path)
    assert read(tmp_path).tobytes() == im.tobytes()
