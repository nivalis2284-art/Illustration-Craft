import json
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / "skills/illustration-craft/scripts")
)
import character_check as check


@pytest.mark.parametrize("width", [7, 8])
def test_mirror_canvas(width):
    im = Image.new("RGBA", (width, 3))
    im.putpixel((1, 1), (2, 3, 4, 255))
    im.putpixel((width - 2, 1), (2, 3, 4, 255))
    im.putpixel((0, 0), (11, 3, 4, 0))
    stats = check.image_stats(im)
    assert stats["mirror_difference_px"] == 0 and stats["alpha_center_x"] == width / 2
    assert check.image_stats(im, axis=0.5)["mirror_difference_px"] == 4
    assert check.image_stats(im, axis=width - 0.5)["mirror_difference_px"] == 4
    im.putpixel((1, 1), (3, 3, 4, 255))
    assert check.image_stats(im)["mirror_difference_px"] == 2
    with pytest.raises(ValueError):
        check.image_stats(im, axis=2.1)


def test_pen_edges():
    a = np.array(
        [[0, 50, 100, 200, 100, 50, 0], [0, 50, 0, 100, 0, 50, 0]], dtype=np.uint8
    ).T
    v = check.edge_stats(a, [0, 0, 2, 7])
    assert v["samples"] == 1
    assert v["upper_lower_20_80_px"] == pytest.approx([1.8, 1.8])
    with pytest.raises(ValueError):
        check.edge_stats(a, [0, 1, 1, 6])
    with pytest.raises(ValueError):
        check.image_stats(Image.new("RGBA", (10, 10)))


def test_readback_and_viewer(tmp_path):
    from psd_tools import PSDImage
    from psd_tools.api.layers import Group, PixelLayer

    doc = PSDImage.new("RGBA", (16, 16))
    g = Group.new(doc, name="group")
    for i in range(3):
        a = PixelLayer.frompil(Image.new("RGBA", (8, 8), "red"), g, name="part")
        if i == 1:
            a.create_mask(Image.new("L", (8, 8), 128))
            a.clipping = True
        if i == 2:
            a.name = "投影_发饰→发束</script>"
            a.visible = False
    src = tmp_path / "input.psd"
    doc.save(src)
    before = src.read_bytes()
    doc = PSDImage.open(src)
    report = check.inspect_psd(doc)
    assert report["layers"] == 3 and report["groups"] == 1
    assert report["shadow_hints"][0]["source"] == "发饰"
    assert report["counts"] == {"mask": 1, "clip": 1, "hidden": 1, "duplicate": 2}
    assert check.saved_difference(doc, PSDImage.open(src))["changed"] == 0
    out = tmp_path / "view.html"
    check.write_view(doc, report, out)
    html = out.read_text(encoding="utf8")
    assert html.count("</script>") == 1
    data = json.loads(html.split("const data=", 1)[1].split(", $=id", 1)[0])
    assert len(data["parts"]) == 3
    with pytest.raises(FileExistsError):
        check.write_view(doc, report, out)
    assert src.read_bytes() == before


def test_preview_delta():
    from psd_tools import PSDImage

    a = PSDImage.new("RGB", (5, 8), color=(0, 0, 0))
    b = PSDImage.new("RGB", (5, 8), color=(255, 0, 0))
    assert check.saved_difference(a, b) == {
        "mode": "RGB",
        "changed": 40,
        "max_delta": 255,
    }
    with pytest.raises(ValueError):
        check.saved_difference(a, PSDImage.new("RGB", (3, 5)))
