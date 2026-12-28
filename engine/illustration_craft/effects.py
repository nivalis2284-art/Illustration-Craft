"""Ordered, serializable sRGB paint adjustments. No plug-in code is loaded from a document."""

import math
import numpy as np
from PIL import Image, ImageChops, ImageFilter, ImageColor

KINDS = {
    "grade",
    "curves",
    "map",
    "hsl",
    "blur",
    "sharp",
    "texture",
    "glow",
    "shadow",
    "grain",
    "balance",
}
GRADES = {
    "exposure",
    "contrast",
    "saturation",
    "vibrance",
    "highlights",
    "shadows",
    "whites",
    "blacks",
    "temperature",
    "tint",
}
EXTRA = {
    "grade": GRADES,
    "curves": {"points"},
    "map": {"colors"},
    "hsl": {"hue", "saturation", "lightness"},
    "blur": {"radius"},
    "sharp": {"radius", "amount"},
    "texture": {"radius", "amount"},
    "glow": {"radius", "amount", "color"},
    "shadow": {"radius", "amount", "color", "offset"},
    "grain": {"amount", "seed"},
    "balance": {"rgb"},
}


def number(n, lo, hi):
    if (
        isinstance(n, bool)
        or not isinstance(n, (int, float))
        or not math.isfinite(n)
        or not lo <= n <= hi
    ):
        raise ValueError(f"Expected a number between {lo} and {hi}")


def validate_masks(rows, ids):
    for m in rows:
        if m.get("source") not in ids:
            raise ValueError("Missing mask source")
        if m.get("mode", "intersect") not in (
            "intersect",
            "union",
            "subtract",
            "replace",
        ) or m.get("space", "canvas") not in ("canvas", "local"):
            raise ValueError("Invalid mask combination or space")
        if m.get("channel", "alpha") not in ("alpha", "luma"):
            raise ValueError("Mask channel")
        number(m.get("feather", 0), 0, 512)
        number(m.get("grow", 0), -256, 256)
        number(m.get("opacity", 1), 0, 1)
        for key in ["enabled", "invert", "dynamic"]:
            if key in m and not isinstance(m[key], bool):
                raise ValueError(key)


def expand(row, presets):
    if "preset" not in row:
        return row
    name = row["preset"]
    if name not in presets or "preset" in presets[name]:
        raise ValueError("Missing or nested effect preset")
    return {**presets[name], **row}


def validate_effects(rows, ids, presets):
    for row in rows:
        f = expand(row, presets)
        k = f.get("type")
        if k not in KINDS or f.keys() - EXTRA[k] - {
            "type",
            "enabled",
            "strength",
            "masks",
            "preset",
            "name",
        }:
            raise ValueError(f"Unknown effect or parameter: {k}")
        if not isinstance(f.get("enabled", True), bool):
            raise ValueError("Effect switch")
        number(f.get("strength", 1), 0, 1)
        validate_masks(f.get("masks", []), ids)
        for key in f.keys() & (
            GRADES | {"lightness", "amount", "hue", "radius", "seed"}
        ):
            lo, hi = {
                "exposure": (-10, 10),
                "radius": (0, 512),
                "seed": (0, 2**32 - 1),
                "amount": (0, 10),
                "hue": (-360, 360),
            }.get(key, (-1, 1))
            number(f[key], lo, hi)
        if k == "curves":
            curve = f.get("points", [])
            if (
                len(curve) < 2
                or any(len(pair) != 2 for pair in curve)
                or any(a[0] >= b[0] for a, b in zip(curve, curve[1:]))
            ):
                raise ValueError("Invalid curve")
            for x, y in curve:
                number(x, 0, 1)
                number(y, 0, 1)
        if k == "map":
            if not 2 <= len(f.get("colors", [])) <= 256:
                raise ValueError("Gradient stops")
            for color in f["colors"]:
                ImageColor.getcolor(color, "RGB")
        if k in ("shadow", "glow"):
            ImageColor.getcolor(f.get("color", "white"), "RGB")
        for key, length in [("rgb", 3), ("offset", 2)]:
            if key in f:
                if len(f[key]) != length:
                    raise ValueError(key)
                for n in f[key]:
                    number(n, -1, 1) if key == "rgb" else number(n, -32000, 32000)


def combine(rows, source, scale):
    mask = None
    for spec in rows:
        if not spec.get("enabled", True) or spec.get("opacity", 1) == 0:
            continue
        im = source(spec)
        if im is None:
            continue
        ch = im.getchannel("A")
        if spec.get("channel") == "luma":
            ch = ImageChops.multiply(ch, im.convert("L"))
        n = round(spec.get("grow", 0) * scale)
        if n:
            ch = ch.filter(
                (ImageFilter.MaxFilter if n > 0 else ImageFilter.MinFilter)(
                    2 * abs(n) + 1
                )
            )
        if spec.get("feather"):
            ch = ch.filter(ImageFilter.GaussianBlur(spec["feather"] * scale))
        if spec.get("invert"):
            ch = ImageChops.invert(ch)
        mode = spec.get("mode", "intersect")
        a = spec.get("opacity", 1)
        if mask is None and mode != "subtract":
            mask = Image.blend(Image.new("L", ch.size, 255), ch, a)
            continue
        if mask is None:
            mask = Image.new("L", ch.size, 255)
        if mode == "union":
            result = ImageChops.screen(mask, ch)
        elif mode == "subtract":
            result = ImageChops.multiply(mask, ImageChops.invert(ch))
        elif mode == "intersect":
            result = ImageChops.multiply(mask, ch)
        else:
            result = ch
        mask = Image.blend(mask, result, a) if a != 1 else result
    return mask


def tone(rgb, f):
    k = f["type"]
    if k == "balance":
        return rgb + np.asarray(f.get("rgb", [0, 0, 0]), np.float32)
    if k == "curves":
        return np.interp(rgb, *zip(*f["points"]))
    l = rgb @ np.array([0.2126, 0.7152, 0.0722], np.float32)
    if k == "map":
        stops = (
            np.array([ImageColor.getcolor(c, "RGB") for c in f["colors"]], np.float32)
            / 255
        )
        t = l * (len(stops) - 1)
        i = np.minimum(t.astype(int), len(stops) - 2)
        return stops[i] + (stops[i + 1] - stops[i]) * (t - i)[..., None]
    if k == "hsl":
        # Hue rotation about the neutral axis, then chroma and lightness.
        a = math.radians(f.get("hue", 0))
        mean = rgb.mean(-1, keepdims=True)
        turn = (np.roll(rgb, 1, axis=2) - np.roll(rgb, -1, axis=2)) / math.sqrt(3)
        rgb = mean + ((rgb - mean) * math.cos(a) + turn * math.sin(a)) * (
            1 + f.get("saturation", 0)
        )
        light = f.get("lightness", 0)
        return rgb * (1 - abs(light)) + max(0, light)
    if f.get("exposure"):
        linear = (
            np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)
            * 2 ** f["exposure"]
        )
        rgb = np.where(
            linear <= 0.0031308, linear * 12.92, 1.055 * linear ** (1 / 2.4) - 0.055
        )
    adjustment = (
        f.get("shadows", 0) * (1 - l) ** 2
        + f.get("highlights", 0) * l**2
        + f.get("whites", 0) * l**6
        + f.get("blacks", 0) * (1 - l) ** 6
    )
    temp, tint = f.get("temperature", 0), f.get("tint", 0)
    rgb = (rgb - 0.5) * (1 + f.get("contrast", 0)) + 0.5 + 0.4 * adjustment[..., None]
    rgb += np.array([temp + tint * 0.4, -tint, -temp + tint * 0.4], np.float32) * 0.22
    if f.get("saturation") or f.get("vibrance"):
        grey = (rgb @ np.array([0.2126, 0.7152, 0.0722], np.float32))[..., None]
        chroma = np.ptp(rgb, axis=2, keepdims=True).clip(0, 1)
        rgb += (rgb - grey) * (
            f.get("saturation", 0) + f.get("vibrance", 0) * (1 - chroma)
        )
    return rgb


def apply(im, f, scale):
    kind = f["type"]
    radius = f.get("radius", 4) * scale
    amount = f.get("amount", 0.5)
    if kind == "blur":
        return (
            im.convert("RGBa").filter(ImageFilter.GaussianBlur(radius)).convert("RGBA")
        )
    if kind in ("shadow", "glow"):
        a = im.getchannel("A")
        if kind == "glow":
            a = ImageChops.multiply(a, im.convert("L"))
        a = a.filter(ImageFilter.GaussianBlur(radius)).point(lambda n: n * amount)
        plate = Image.new(
            "RGBA", im.size, f.get("color", "black" if kind == "shadow" else "white")
        )
        if kind == "shadow":
            dx, dy = f.get("offset", [3, 3])
            shifted = Image.new("L", a.size)
            shifted.paste(a, (round(dx * scale), round(dy * scale)))
            plate.putalpha(shifted)
            return Image.alpha_composite(plate, im)
        plate.putalpha(a)
        return Image.alpha_composite(im, plate)
    if kind in ("sharp", "texture"):
        blurred = apply(
            im,
            dict(type="blur", radius=f.get("radius", 1 if kind == "sharp" else 8)),
            scale,
        )
    result = Image.new("RGBA", im.size)
    rng = np.random.default_rng(int(f.get("seed", 1)))
    for y in range(0, im.height, 128):
        box = (0, y, im.width, min(y + 128, im.height))
        tile = im.crop(box)
        rgb = np.asarray(tile, dtype=np.float32)[:, :, :3] / 255
        if kind == "grain":
            rgb += rng.normal(0, 0.08 * amount, (*rgb.shape[:2], 1))
        elif kind in ("sharp", "texture"):
            rgb += amount * (
                rgb - np.asarray(blurred.crop(box), dtype=np.float32)[:, :, :3] / 255
            )
        else:
            rgb = tone(rgb, f)
        out = Image.fromarray(np.rint(rgb.clip(0, 1) * 255).astype("uint8"))
        out.putalpha(tile.getchannel("A"))
        result.paste(out, box)
    return result


def process(im, node, source, scale, presets):
    for row in node.get("effects", []):
        f = expand(row, presets)
        amount = f.get("strength", 1)
        if not f.get("enabled", True) or not amount:
            continue
        after = apply(im, f, scale)
        mask = combine(f.get("masks", []), source, scale)
        if mask is None and amount == 1:
            im = after
        else:
            if mask is None:
                mask = Image.new("L", im.size, 255)
            if amount != 1:
                mask = mask.point(lambda n: n * amount)
            im = Image.composite(
                after.convert("RGBa"), im.convert("RGBa"), mask
            ).convert("RGBA")
    mask = combine(node.get("masks", []), source, scale)
    if mask is not None:
        im.putalpha(ImageChops.multiply(im.getchannel("A"), mask))
    return im
