"""On-canvas queries for artists. All reported positions are source canvas pixels."""

from collections import Counter
from pathlib import Path

import skia as sk
from PIL import Image, ImageChops, ImageDraw, ImageOps

from .document import Canvas
from .render import dependencies_visible, draw, xform


def window(size, region):
    w, h = size
    x, y, a, b = region or (0, 0, w, h)
    if min(x, y) < 0 or min(a, b) < 1 or x + a > w or y + b > h:
        raise ValueError(f"Region outside {w}x{h}")
    return x, y, a, b


def read(source, region=None, *, only=None, revision=None):
    if isinstance(source, (str, Path)) and Path(source).is_dir():
        source = Canvas.open(source, revision)
    if isinstance(source, Canvas):
        window((source.width, source.height), region)
        return source.render(region=region, only=only)
    if only or revision:
        raise ValueError("Layer and revision require a project")
    with Image.open(source) as raw:
        im = ImageOps.exif_transpose(raw)
        x, y, w, h = window(im.size, region)
        return im.crop((x, y, x + w, y + h)).convert("RGBA")


def overview(doc):
    counts = Counter(o["layer"] for o in doc.objects)
    return dict(
        size=[doc.width, doc.height],
        revision=doc.data.get("revision"),
        layers=[dict(layer, objects=counts[layer["id"]]) for layer in doc.layers],
    )


def hits(doc, x, y, radius=0, only=None):
    """Individual marks touching a sample square, including covered candidates.
    Render ink itself, before layer effects, masks, and compositing.
    """
    window((doc.width, doc.height), (x, y, 1, 1))
    doc.validate()
    from .links import resolved
    doc=resolved(doc)
    if not 0 <= radius <= 128:
        raise ValueError("Radius range 0..128")
    layers = {q["id"]: q for q in doc.layers}
    if only and only not in layers:
        raise KeyError(only)
    obs = {q["id"]: q for q in doc.objects}
    tile = sk.Surface(2 * radius + 1, 2 * radius + 1)
    c = tile.getCanvas()
    c.translate(radius - x, radius - y)
    c.clipRect(sk.Rect.MakeWH(doc.width, doc.height))
    out = []
    for q in doc.objects:
        chain = [layers[q["layer"]]]
        while chain[-1].get("parent"):
            chain.append(layers[chain[-1]["parent"]])
        if only:
            index = next((i for i, k in enumerate(chain) if k["id"] == only), None)
            if index is None:
                continue
            visible = chain[:index]
        else:
            visible = chain
        if any(
            not k.get("visible", True)
            or not k.get("opacity", 1)
            or not dependencies_visible(k, layers)
            for k in visible
        ):
            continue
        c.clear(0)
        c.save()
        for k in reversed(chain):
            xform(c, k)
        ink = dict(
            q, blend="normal", kind="stroke" if q["kind"] == "erase" else q["kind"]
        )
        draw(c, ink, 1, obs, doc, True)
        c.restore()
        if tile.makeImageSnapshot().toarray()[:, :, 3].any():
            out.append(
                dict(
                    id=q["id"], layer=q["layer"], name=chain[0]["name"], kind=q["kind"]
                )
            )
    return out


def difference(a, b, origin=(0, 0), tolerance=0):
    """Largest 8-bit change on black, white or alpha. Ignore invisible RGB."""
    if a.size != b.size:
        raise ValueError("Size mismatch. Align the inputs before comparing.")
    if not 0 <= tolerance <= 255:
        raise ValueError("Tolerance range 0..255")
    delta = ImageChops.difference(a.getchannel("A"), b.getchannel("A"))
    for color in ("black", "white"):
        bg = Image.new("RGBA", a.size, color)
        rgb = ImageChops.difference(
            Image.alpha_composite(bg, a), Image.alpha_composite(bg, b)
        )
        for band in ("R", "G", "B"):
            delta = ImageChops.lighter(delta, rgb.getchannel(band))
    hist = delta.histogram()
    box = delta.point([255 if n > tolerance else 0 for n in range(256)]).getbbox()
    if box:
        x, y, x2, y2 = box
        box = [x + origin[0], y + origin[1], x2 - x, y2 - y]
    return delta, dict(
        changed=sum(hist[tolerance + 1 :]), bounds=box, maximum=delta.getextrema()[1]
    )


def proof(im, origin=(0, 0), grid=None, size=None, background=None):
    if grid is not None and size is not None:
        raise ValueError("Use the native resolution for grid coordinates")
    if background:
        if background == "checker":
            block = Image.new("RGBA", (24, 24), "#e7e7e7")
            block.paste("#bdbdbd", (0, 0, 12, 12))
            block.paste("#bdbdbd", (12, 12, 24, 24))
            base = Image.new("RGBA", im.size)
            for y in range(0, im.height, 24):
                for x in range(0, im.width, 24):
                    base.paste(block, (x, y))
        else:
            base = Image.new("RGBA", im.size, background)
        im = Image.alpha_composite(base, im)
    if size is not None:
        if size < 1:
            raise ValueError("Positive preview size required")
        im.thumbnail((size, size), Image.Resampling.LANCZOS)
    if grid is not None:
        if grid < 1:
            raise ValueError("Grid interval must be positive")
        overlay = Image.new("RGBA", im.size)
        pen = ImageDraw.Draw(overlay)
        for i, span in enumerate(im.size):
            offset = origin[i]
            for p in range(-offset % grid, span, grid):
                xy = (0, p) if i else (p, 0)
                pen.line(
                    [xy, (im.width, p) if i else (p, im.height)],
                    fill=(45, 198, 220, 175),
                )
                pen.text(
                    (xy[0] + 2, xy[1] + 2),
                    str(offset + p),
                    fill="white",
                    stroke_width=1,
                    stroke_fill="black",
                )
        im = Image.alpha_composite(im, overlay)
    return im
