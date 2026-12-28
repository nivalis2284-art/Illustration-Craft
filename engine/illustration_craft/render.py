"""Isolated premultiplied sRGB layers with bounded checkpoints."""

import math
from collections import defaultdict
import skia as sk
from PIL import Image
from .brush import path, stroke, paint, ink_geometry, simple_ink

MODES = {
    k: getattr(sk.BlendMode, "k" + v)
    for k, v in dict(
        normal="SrcOver",
        multiply="Multiply",
        screen="Screen",
        overlay="Overlay",
        darken="Darken",
        lighten="Lighten",
        erase="DstOut",
        mask="DstIn",
        add="Plus",
        softlight="SoftLight",
    ).items()
}


def dependencies_visible(layer, layers):
    """Pair occlusion with the actual subjects, respecting ancestor switches."""
    stack = list(layer.get("requires", []))
    seen = set()
    while stack:
        key = stack.pop()
        if key in seen:
            continue
        seen.add(key)
        target = layers[key]
        if not target.get("visible", True) or target.get("opacity", 1) <= 0:
            return False
        if target.get("parent"):
            stack.append(target["parent"])
        stack.extend(target.get("requires", []))
    return True


def ink(q):
    p = sk.Paint(
        Alphaf=float(q.get("opacity", 1)), BlendMode=MODES[q.get("blend", "normal")]
    )
    if q.get("blur"):
        p.setImageFilter(sk.ImageFilters.Blur(q["blur"], q["blur"]))
    if q.get("colorMatrix"):
        p.setColorFilter(sk.ColorFilters.Matrix(q["colorMatrix"]))
    return p


def matrix(q):
    a, b, c, d, x, y = q.get("matrix", (1, 0, 0, 1, 0, 0))
    return sk.Matrix.MakeAll(a, c, x, b, d, y, 0, 0, 1)


def xform(c, q):
    c.translate(q.get("x", 0), q.get("y", 0))
    if q.get("angle"):
        c.rotate(q["angle"])
    if q.get("scale"):
        c.scale(q["scale"], q["scale"])
    if "matrix" in q:
        c.concat(matrix(q))


def draw(c, o, f, obs, doc, cache):
    if f <= 0 or o.get("visible") == False:
        return
    c.save()
    if ref := o.get("clip"):
        src = obs[ref]
        cut = sk.Path(path(src["d"]))
        dummy = sk.Canvas(1, 1)
        xform(dummy, src)
        cut.transform(dummy.getTotalMatrix())
        if src.get("fillRule") == "evenodd":
            cut.setFillType(sk.PathFillType.kEvenOdd)
        c.clipPath(cut, doAntiAlias=True)
    xform(c, o)
    k = o["kind"]
    # Queries may cover just one pixel. Skip distant deterministic curves before
    # sampling their centrelines. Keep filtered, drifting and compositing paths.
    if (
        k in ("fill", "stroke")
        and not any(
            o.get(key)
            for key in ("edge", "blur", "colorMatrix", "blend", "wetness", "wander")
        )
        and (k == "fill" or simple_ink(o))
    ):
        # Fine ink clamps pressure to 4, speed to at least 0.1. Include square caps.
        pad = 5 * o.get("width", 0) + 2
        if c.quickReject(path(o["d"]).getBounds().makeOutset(pad, pad)):
            c.restore()
            return
    isolated = (
        o.get("opacity", 1) != 1
        or "blend" in o
        or k == "erase"
        or o.get("blur")
        or o.get("colorMatrix")
    )
    # Avoid two temporary surfaces per uncomplicated path. Apply alpha directly
    # only to a single shape, so overlaps retain stroke-level opacity.
    if not (o.get("blend") or o.get("blur") or o.get("colorMatrix")):
        if k == "fill":
            isolated = False
        if k == "stroke" and f == 1 and simple_ink(o) and len(o["d"]) < 4096:
            paths = ink_geometry(o)
            if len(paths) == 1:
                flow = o.get("flow", 1) * (1 - o.get("dryness", 0) * 0.66)
                soft = o.get("edge", 0) + o["width"] * 0.08 * o.get("wetness", 0)
                c.drawPath(paths[0], paint(o, flow * o.get("opacity", 1), soft))
                c.restore()
                return
    if isolated:
        bounds = None
        if "d" in o:
            extra = 4 * (o.get("width", 0) + o.get("edge", 0) + o.get("blur", 0)) + 6
            bounds = path(o["d"]).getBounds().makeOutset(extra, extra)
        c.saveLayer(bounds, ink(dict(o, blend="erase") if k == "erase" else o))
    if k == "fill":
        shape = sk.Path(path(o["d"]))
        if o.get("fillRule") == "evenodd":
            shape.setFillType(sk.PathFillType.kEvenOdd)
        c.drawPath(
            shape, paint(o, 1 if isolated else o.get("opacity", 1), o.get("edge", 0))
        )
    elif k == "image":
        p = doc.asset(o["src"])
        key = (
            (str(p), p.stat().st_mtime_ns, p.stat().st_size)
            if hasattr(p, "stat")
            else ("tile", o["src"])
        )
        im = doc.cache.get(key) if cache else None
        if im is None:
            raw = p.read_bytes() if hasattr(p, "read_bytes") else p.getvalue()
            im = sk.Image.MakeFromEncoded(sk.Data.MakeWithCopy(raw))
            if im is None or im.width() * im.height() > 130000000:
                raise ValueError("Invalid image")
            if cache:
                doc.cache[key] = im
                while len(doc.cache) > 100:
                    doc.cache.popitem(last=False)
        if im is None:
            raise ValueError(o["src"])
        c.drawImageRect(
            im,
            sk.Rect.MakeWH(o.get("w", im.width()), o.get("h", im.height())),
            sk.SamplingOptions(sk.FilterMode.kLinear),
        )
    elif k in ("stroke", "erase"):
        stroke(c, o, f)
    else:
        raise ValueError(k)
    if isolated:
        c.restore()
    c.restore()


def schedule(doc, mode="recorded"):
    rows = []
    end = 0
    for a in doc.actions:
        start = (a.get("start", end) if mode == "arranged" else end) + a.get("delay", 0)
        t = start + max(0.00001, a["duration"])
        end = max(end, t)
        rows.append((a["id"], start, t))
    return end, rows


def render(
    doc,
    scale=1,
    only=None,
    progress=None,
    mode="recorded",
    region=None,
    cache=True,
    pose=None,
    mask_for=None,
    bypass=False,
):
    doc.validate()
    from .links import resolved
    from .effects import process, combine

    doc = resolved(doc, pose)
    presets = doc.data.get("effectPresets", {})

    def active(node):
        from .effects import expand

        if bypass:
            return False
        for effect in node.get("effects", []):
            settings = expand(effect, presets)
            if settings.get("enabled", True) and settings.get("strength", 1):
                return True
        return any(
            m.get("enabled", True) and m.get("opacity", 1)
            for m in node.get("masks", [])
        )

    x, y, w, h = region or (0, 0, doc.width, doc.height)
    W, H = round(w * scale), round(h * scale)
    if min(W, H) < 1 or W * H > 130000000:
        raise ValueError("Output size")
    # For small integer-aligned proof crops use exactly the same raster tiles as the full view.
    # Skia can round blurred / unpremultiplied colours differently at another tile origin.
    if (
        region
        and scale == 1
        and (
            doc.width * doc.height <= 2_000_000
            or any(active(n) for n in [doc.data, *doc.layers, *doc.objects])
        )
        and all(int(v) == v for v in region)
        and x >= 0
        and y >= 0
        and x + w <= doc.width
        and y + h <= doc.height
    ):
        return render(
            doc,
            scale=scale,
            only=only,
            progress=progress,
            mode=mode,
            cache=cache,
            pose=pose,
            mask_for=mask_for,
            bypass=bypass,
        ).crop((x, y, x + w, y + h))
    frac = {}
    obs = {o["id"]: o for o in doc.objects}
    if progress is not None and progress < 1:
        total, rows = schedule(doc, mode)
        t = progress * total
        for key, start, end in rows:
            u = max(0, min(1, (t - start) / (end - start)))
            if mode == "recorded" and (samples := obs[key].get("samples")):
                import numpy as np

                u = float(np.interp(u, *zip(*samples)))
            elif mode != "recorded":
                u = u * u * (3 - 2 * u)
            frac[key] = u
    group = defaultdict(list)
    items = defaultdict(list)
    layers = {l["id"]: l for l in doc.layers}
    for l in doc.layers:
        group[l.get("parent")].append(l)
    for q in doc.objects:
        a = frac.get(q["id"], 1)
        if a > 0:
            items[q["layer"]].append((q, a))
    if only and only not in layers:
        raise KeyError(only)
    # Grow the device region for blur kernels before taking a crop.
    pad = 0
    if region and (x or y or w != doc.width or h != doc.height):
        radius = max(
            (
                q.get("edge", 0) + q.get("blur", 0) + q.get("width", 0) * 0.4
                for q in doc.objects
            ),
            default=0,
        )
        pad = (
            int(
                math.ceil(
                    4 * scale * (radius + sum(l.get("blur", 0) for l in doc.layers))
                )
            )
            + 2
        )
        pad = min(pad, max(round(doc.width * scale), round(doc.height * scale)))
    left = min(pad, max(0, round(x * scale)))
    top = min(pad, max(0, round(y * scale)))
    sw = W + left + min(pad, max(0, round((doc.width - w - x) * scale)))
    sh = H + top + min(pad, max(0, round((doc.height - h - y) * scale)))
    if sw * sh > 145000000:
        raise ValueError("Reduce output size or blur padding")
    surface = sk.Surface(sw, sh)
    c = surface.getCanvas()
    c.clear(0)
    c.translate(left, top)
    c.scale(scale, scale)
    c.translate(-x, -y)

    viewport = c.getTotalMatrix()

    def capture(fn, matrix):
        nonlocal c
        previous = c
        tmp = sk.Surface(sw, sh)
        try:
            c = tmp.getCanvas()
            c.clear(0)
            c.setMatrix(matrix)
            fn()
            rgba = tmp.makeImageSnapshot().toarray(
                colorType=sk.kRGBA_8888_ColorType, alphaType=sk.kUnpremul_AlphaType
            )
            return Image.fromarray(rgba)
        finally:
            c = previous

    def parents(layer):
        chain = []
        while layer.get("parent"):
            layer = layers[layer["parent"]]
            chain.append(layer)
        return list(reversed(chain))

    def ancestors(chain):
        for a in chain:
            if pose and a["id"] in pose:
                xform(c, pose[a["id"]])
            xform(c, a)

    def source(spec):
        row = layers[spec["source"]]
        chain = parents(row)
        dynamic = spec.get("dynamic", False)
        if dynamic and not all(
            r.get("visible", True)
            and dependencies_visible(r, layers)
            and r.get("opacity", 1) > 0
            for r in chain + [row]
        ):
            return None
        local = spec.get("space") == "local"

        def paint_source():
            if not local:
                ancestors(chain)
            visit(row, matte=True)

        im = capture(paint_source, c.getTotalMatrix() if local else viewport)
        if dynamic and not local:
            alpha = math.prod(r.get("opacity", 1) for r in chain)
            if alpha != 1:
                im.putalpha(im.getchannel("A").point(lambda n: n * alpha))
        return im

    def output(im, blend="normal"):
        import numpy as np

        pic = sk.Image.fromarray(
            np.asarray(im),
            colorType=sk.kRGBA_8888_ColorType,
            alphaType=sk.kUnpremul_AlphaType,
        )
        c.save()
        c.resetMatrix()
        c.drawImage(pic, 0, 0, sk.SamplingOptions(), ink({"blend": blend}))
        c.restore()

    def visit(l, solo=False, matte=False):
        k = l["id"]
        if not (
            solo
            or matte
            or (l.get("visible", True) and dependencies_visible(l, layers))
        ):
            return
        c.save()
        if pose and k in pose:
            xform(c, pose[k])
        xform(c, l)
        composite = {**l} if not solo else dict(l, opacity=1, blend="normal")
        if matte:
            composite["blend"] = "normal"
        # All paint in an erase layer stays isolated. A group's alpha is applied only once.
        isolated = any(
            [
                l.get("mask"),
                l.get("colorMatrix"),
                composite.get("opacity", 1) != 1,
                composite.get("blend", "normal") != "normal",
                l.get("blur"),
                any(o["kind"] == "erase" or o.get("blend") for o, a in items[k]),
                any(child.get("blend", "normal") != "normal" for child in group[k]),
            ]
        )
        if isolated:
            c.saveLayer(None, ink(composite))

        def body():
            for o, a in items[k]:
                if active(o):
                    paint_obj = dict(
                        o,
                        blend="normal",
                        kind="stroke" if o["kind"] == "erase" else o["kind"],
                    )
                    im = capture(
                        lambda: draw(c, paint_obj, a, obs, doc, cache),
                        c.getTotalMatrix(),
                    )
                    result = process(im, o, source, scale, presets)
                    output(
                        result,
                        "erase" if o["kind"] == "erase" else o.get("blend", "normal"),
                    )
                else:
                    draw(c, o, a, obs, doc, cache)
            for child in group[k]:
                visit(child)
            if mask := l.get("mask"):
                c.saveLayer(None, ink({"blend": "mask"}))
                visit(layers[mask], matte=True)
                c.restore()

        if active(l):
            result = process(
                capture(body, c.getTotalMatrix()), l, source, scale, presets
            )
            output(result)
        else:
            body()
        if isolated:
            c.restore()
        c.restore()

    if mask_for:
        node = doc.data if mask_for == "@canvas" else doc.find(mask_for)
        if node is not doc.data:
            owner = layers[node["layer"]] if "layer" in node else node
            ancestors(parents(owner) + [owner])
        m = combine(node.get("masks", []), source, scale)
        if m is None:
            m = Image.new("L", (sw, sh), 255)
        return m.crop((left, top, left + W, top + H)).convert("RGBA")
    if only:
        ancestors(parents(layers[only]))
        visit(layers[only], solo=True)
    else:
        for layer in group[None]:
            visit(layer)
        if active(doc.data):
            full = Image.fromarray(
                surface.makeImageSnapshot().toarray(
                    colorType=sk.kRGBA_8888_ColorType, alphaType=sk.kUnpremul_AlphaType
                )
            )
            return process(full, doc.data, source, scale, presets).crop(
                (left, top, left + W, top + H)
            )
    im = surface.makeImageSnapshot(sk.IRect.MakeXYWH(left, top, W, H))
    return Image.fromarray(
        im.toarray(colorType=sk.kRGBA_8888_ColorType, alphaType=sk.kUnpremul_AlphaType)
    )
